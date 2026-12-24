from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

DAEMON_SERVICE_NAME = "LecooControlDaemon"

RUN_REGISTRY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "LecooControlCenter"

_INTERACTIVE_BAT_RE = re.compile(r"(?:^|[&|(\s])(?:set\s+/p\b|choice\b)", re.IGNORECASE)
_PAUSE_LINE_RE = re.compile(r"^\s*@?pause(?:\s+.*)?$", re.IGNORECASE)
_FAIL_LABEL_RE = re.compile(r"^\s*:fail\s*$", re.IGNORECASE)
_ENDLOCAL_LINE_RE = re.compile(r"^\s*endlocal\s*$", re.IGNORECASE)
_TIMEOUT_LINE_RE = re.compile(
    r"^(\s*)@?timeout\s+(?:(?:/nobreak\s+)?/t\s+(\d+)|/t\s+(\d+)(?:\s+/nobreak)?)(?:\s*>.*)?$",
    re.IGNORECASE,
)
_SC_STATE_RE = re.compile(
    r":\s*(\d)\s+(STOPPED|START_PENDING|STOP_PENDING|RUNNING|CONTINUE_PENDING|PAUSE_PENDING|PAUSED)",
    re.IGNORECASE,
)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _decode_cmd_output(raw: bytes) -> str:
    """兼容 UTF-16 / UTF-8 / Windows 本地编码（如 GBK），正确解码命令行输出。"""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace").lstrip("\ufeff").strip()
    if b"\x00" in raw[:64]:
        try:
            return raw.decode("utf-16-le").lstrip("\ufeff").strip()
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "mbcs", "gb18030"):
        try:
            return raw.decode(enc).lstrip("\ufeff").strip()
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="ignore").lstrip("\ufeff").strip()


def _read_text_auto(path: Path) -> tuple[str, str]:
    """兼容读取 Windows 批处理脚本或输出日志，返回 (文本内容, 写入兼容编码)。"""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "mbcs", "gb18030"):
        try:
            text = raw.decode(enc)
            write_enc = "utf-8" if enc == "utf-8-sig" else enc
            return text, write_enc
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def get_daemon_service_status() -> str:
    """查询 LecooControlDaemon 系统服务状态，返回 'running' | 'stopped' | 'not_installed' | 'unknown'。"""
    if sys.platform != "win32":
        return "not_installed"
    try:
        res = subprocess.run(
            ["sc", "query", DAEMON_SERVICE_NAME],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=5,
        )
        raw_out = (res.stdout or b"") + b"\n" + (res.stderr or b"")
        text = _decode_cmd_output(raw_out)
        if res.returncode == 1060 or "1060" in text:
            return "not_installed"
        if res.returncode != 0:
            return "unknown"

        m = _SC_STATE_RE.search(text)
        if m:
            code = m.group(1)
            if code in ("4", "2", "5"):
                return "running"
            if code in ("1", "3", "6", "7"):
                return "stopped"
        low = text.lower()
        if "running" in low:
            return "running"
        if "stopped" in low:
            return "stopped"
        return "unknown"
    except Exception:
        return "unknown"


def is_autostart_enabled() -> bool:
    if sys.platform != "win32" or winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REGISTRY_PATH, 0, winreg.KEY_READ) as key:
            val, _reg_type = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return bool(str(val or "").strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def _resolve_launch_command(minimized: bool = False) -> tuple[str, str, str]:
    extra = "--minimized" if minimized else ""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return str(exe), extra, str(exe.parent)

    py_exe = Path(sys.executable).resolve()
    pyw_exe = py_exe.with_name("pythonw.exe")
    runner = pyw_exe if pyw_exe.exists() else py_exe
    main_py = (Path(__file__).resolve().parent.parent / "main.py").resolve()
    args = f'"{main_py}" {extra}'.strip()
    return str(runner), args, str(main_py.parent)


def _run_elevated_and_wait(
    executable: str,
    parameters: str,
    timeout_ms: int = 20000,
    work_dir: str | None = None,
    show_window: bool = False,
) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_HIDE = 0
    SW_SHOWNORMAL = 1

    sei = _SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = executable
    sei.lpParameters = parameters
    sei.lpDirectory = work_dir
    sei.nShow = SW_SHOWNORMAL if show_window else SW_HIDE

    ctypes.set_last_error(0)
    ok = shell32.ShellExecuteExW(ctypes.byref(sei))
    if not ok:
        err_code = ctypes.get_last_error()
        if err_code == 1223:
            return False, "cancelled"
        return False, f"ShellExecuteExW error {err_code}"

    if sei.hProcess:
        try:
            wait_res = kernel32.WaitForSingleObject(sei.hProcess, timeout_ms)
            if wait_res == 0x00000102:  # WAIT_TIMEOUT
                try:
                    kernel32.TerminateProcess(sei.hProcess, 1)
                    kernel32.WaitForSingleObject(sei.hProcess, 2000)
                except Exception:
                    pass
                return False, "timeout"
            exit_code = wintypes.DWORD(1)
            kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(exit_code))
            return exit_code.value == 0, "" if exit_code.value == 0 else f"exit_code={exit_code.value}"
        finally:
            kernel32.CloseHandle(sei.hProcess)
    return True, ""


def _prepare_silent_bat_copy(bat_path: Path) -> tuple[Path | None, bool]:
    """
    检查批处理脚本是否包含交互提问；若无交互提问，则在同目录生成免 pause、兼容无控制台延时的临时副本。
    返回 (临时副本路径或 None, 是否检测到交互命令)。
    """
    try:
        text, write_enc = _read_text_auto(bat_path)
    except OSError:
        return None, False

    lines = text.splitlines()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("::") or stripped.lower().startswith("rem "):
            continue
        if _INTERACTIVE_BAT_RE.search(stripped):
            return None, True

    transformed: list[str] = []
    for line in lines:
        if _PAUSE_LINE_RE.match(line):
            transformed.append("rem [LCC-GUI] pause skipped")
            continue

        m_to = _TIMEOUT_LINE_RE.match(line)
        if m_to:
            indent = m_to.group(1) or ""
            sec_str = m_to.group(2) or m_to.group(3) or "1"
            sec = max(1, int(sec_str))
            transformed.append(f"{indent}ping -n {sec + 1} 127.0.0.1 >nul")
            continue

        if _FAIL_LABEL_RE.match(line):
            transformed.append(line)
            transformed.append('set "_LCC_FAILED=1"')
            continue

        if _ENDLOCAL_LINE_RE.match(line):
            transformed.append("if defined _LCC_FAILED (endlocal & exit /b 1)")
            transformed.append(line)
            continue

        transformed.append(line)

    temp_bat = bat_path.parent / f".lcc_auto_{bat_path.stem}_{os.getpid()}.bat"
    try:
        temp_bat.write_text(
            "\r\n".join(transformed) + "\r\n",
            encoding=write_enc,
            errors="replace",
            newline="",
        )
        return temp_bat, False
    except OSError:
        return None, False


def _extract_bat_failure_reason(log_text: str) -> str | None:
    if not log_text:
        return None
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if "[fail]" in line.lower():
            return line
    if "installation failed" in log_text.lower():
        return "INSTALLATION FAILED"
    return None


def run_kernel_bat_script(bat_path: Path) -> tuple[bool, str, str]:
    """
    智能运行官方 install.bat / uninstall.bat：
    - 无交互命令且目录可写：静默自动执行（跳过 pause、保留延时并捕获完整日志）；
    - 检测到交互提问或目录只读：回退为可见终端窗口。
    返回 (ok, detail, log_text)。
    """
    if sys.platform != "win32":
        return False, "Windows only", ""
    bat = bat_path.resolve()
    if not bat.is_file():
        return False, f"{bat.name} not found", ""

    temp_bat, is_interactive = _prepare_silent_bat_copy(bat)
    if is_interactive or temp_bat is None:
        ok, detail = _run_elevated_and_wait(
            "cmd.exe",
            f'/s /c ""{bat}""',
            timeout_ms=300000,
            work_dir=str(bat.parent),
            show_window=True,
        )
        return ok, detail, ""

    log_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            prefix="lcc_bat_",
            suffix=".log",
            delete=False,
        ) as lf:
            log_path = Path(lf.name)

        ok, detail = _run_elevated_and_wait(
            "cmd.exe",
            f'/s /c ""{temp_bat}" > "{log_path}" 2>&1"',
            timeout_ms=180000,
            work_dir=str(bat.parent),
            show_window=False,
        )

        log_text = ""
        if log_path.is_file():
            try:
                log_text, _enc = _read_text_auto(log_path)
                log_text = log_text.strip()
            except OSError:
                log_text = ""

        fail_reason = _extract_bat_failure_reason(log_text)
        if fail_reason:
            ok = False
            detail = fail_reason

        return ok, detail, log_text
    finally:
        try:
            temp_bat.unlink(missing_ok=True)
        except OSError:
            pass
        if log_path is not None:
            try:
                log_path.unlink(missing_ok=True)
            except OSError:
                pass


def get_windows_desktop_dir() -> Path:
    """读取系统真实桌面路径（兼容 OneDrive 桌面同步与自定义桌面目录）。"""
    fallback = Path.home() / "Desktop"
    if sys.platform != "win32":
        return fallback

    try:
        # FOLDERID_Desktop = {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
        desktop_guid = _GUID(
            0xB4BFCC3A,
            0xDB2C,
            0x424C,
            (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41),
        )
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None

        path_ptr = ctypes.c_void_p()
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(desktop_guid), 0, None, ctypes.byref(path_ptr))
        if hr == 0 and path_ptr.value:
            try:
                desktop = Path(ctypes.wstring_at(path_ptr.value))
                if desktop.is_dir():
                    return desktop
            finally:
                ole32.CoTaskMemFree(path_ptr)
    except Exception:
        pass
    return fallback



def set_autostart_enabled(enable: bool, start_minimized: bool = True) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"
    if winreg is None:
        return False, "winreg unavailable"

    try:
        if enable:
            cmd, args, _work_dir = _resolve_launch_command(minimized=start_minimized)
            cmd_line = f'"{cmd}" {args}' if args else f'"{cmd}"'
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                RUN_REGISTRY_PATH,
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd_line)
            return True, ""

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                RUN_REGISTRY_PATH,
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.DeleteValue(key, RUN_VALUE_NAME)
        except FileNotFoundError:
            return True, ""
        return True, ""
    except Exception as e:
        return False, str(e)
