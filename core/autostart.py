from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

TASK_LAUNCH = "LecooControlCenter_Launch"
TASK_AUTOSTART = "LecooControlCenter_AutoStart"
LEGACY_TASK_NAME = "LecooControlCenter"
DAEMON_SERVICE_NAME = "LecooControlDaemon"

SHORTCUT_FILENAME = "Lecoo Control Center.lnk"
SHORTCUT_FILENAME_ZH = SHORTCUT_FILENAME
SHORTCUT_FILENAME_EN = SHORTCUT_FILENAME
_LEGACY_SHORTCUT_FILENAMES = (
    "Lecoo Control Center (免UAC).lnk",
    "Lecoo Control Center (Admin).lnk",
)
REGISTRY_KEY_PATH = r"Software\LecooControlGUI"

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


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _decode_task_xml(raw: bytes) -> str:
    """兼容 UTF-16 / UTF-8 / Windows 本地编码（如 GBK），避免中文用户名路径解码乱码。"""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace").lstrip("\ufeff").strip()
    if b"\x00" in raw[:64]:
        try:
            txt = raw.decode("utf-16-le").lstrip("\ufeff").strip()
            if "<Task" in txt or "<Command>" in txt:
                return txt
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "mbcs", "gb18030"):
        try:
            txt = raw.decode(enc).lstrip("\ufeff").strip()
            if "<Task" in txt or "<Command>" in txt:
                return txt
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


def is_windows_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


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
        text = _decode_task_xml(raw_out)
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


def is_daemon_service_installed() -> bool:
    """检查官方底层服务 LecooControlDaemon 是否已注册在 Windows SCM 中。"""
    return get_daemon_service_status() in ("running", "stopped")


def _query_task_exists(task_name: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/query", "/tn", task_name],
            capture_output=True,
            text=True,
            creationflags=_no_window_flags(),
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def _inspect_launch_task() -> tuple[bool, bool]:
    """单次 schtasks /xml 查询，同时确认免 UAC 计划任务是否存在及路径是否仍与当前程序一致。"""
    if sys.platform != "win32":
        return False, False
    try:
        res = subprocess.run(
            ["schtasks", "/query", "/tn", TASK_LAUNCH, "/xml"],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=5,
        )
        if res.returncode != 0:
            return False, False
        if not res.stdout:
            return True, True

        xml_txt = _decode_task_xml(res.stdout)
        root = ET.fromstring(xml_txt)
        recorded_cmd = ""
        recorded_args = ""
        for elem in root.iter():
            tag_name = elem.tag.rsplit("}", 1)[-1]
            if tag_name == "Command" and elem.text and not recorded_cmd:
                recorded_cmd = elem.text.strip().strip('"')
            elif tag_name == "Arguments" and elem.text and not recorded_args:
                recorded_args = elem.text.strip()

        if not recorded_cmd:
            return True, True

        expected_cmd, expected_args, _wd = _resolve_launch_command(minimized=False)
        if os.path.normcase(os.path.abspath(recorded_cmd)) != os.path.normcase(os.path.abspath(expected_cmd)):
            return True, False

        if not getattr(sys, "frozen", False) and expected_args:
            exp_script = expected_args.strip().strip('"')
            rec_script = recorded_args.strip().strip('"')
            if not rec_script:
                return True, False
            path_ok = os.path.normcase(os.path.abspath(rec_script)) == os.path.normcase(os.path.abspath(exp_script))
            return True, path_ok

        return True, True
    except Exception:
        exists = _query_task_exists(TASK_LAUNCH)
        return exists, exists


def is_privilege_task_deployed() -> bool:
    return _query_task_exists(TASK_LAUNCH)


def is_autostart_enabled() -> bool:
    return _query_task_exists(TASK_AUTOSTART) or _query_task_exists(LEGACY_TASK_NAME)


def get_privilege_status() -> tuple[bool, bool, bool, bool]:
    """合并查询权限与计划任务状态，返回 (admin_now, task_ok, path_valid, auto_ok)，适合在后台线程调用。"""
    admin_now = is_windows_admin()
    task_ok, path_valid = _inspect_launch_task()
    auto_ok = is_autostart_enabled()
    return admin_now, task_ok, path_valid, auto_ok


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


def _build_task_xml(command: str, arguments: str, work_dir: str, with_logon_trigger: bool) -> str:
    triggers_block = (
        """  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
    </LogonTrigger>
  </Triggers>"""
        if with_logon_trigger
        else "  <Triggers />"
    )
    args_line = f"      <Arguments>{escape(arguments)}</Arguments>\n" if arguments else ""
    desc = (
        "Lecoo Control Center - UAC-Free Autostart (Highest Privileges)"
        if with_logon_trigger
        else "Lecoo Control Center - On-Demand UAC-Free Admin Launch"
    )
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{escape(desc)}</Description>
  </RegistrationInfo>
{triggers_block}
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(command)}</Command>
{args_line}      <WorkingDirectory>{escape(work_dir)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _run_elevated_and_wait(
    executable: str,
    parameters: str,
    timeout_ms: int = 20000,
    work_dir: str | None = None,
    show_window: bool = False,
) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"

    if is_windows_admin():
        try:
            flags = subprocess.CREATE_NEW_CONSOLE if show_window else _no_window_flags()
            cmd_line = f'"{executable}" {parameters}' if parameters else f'"{executable}"'
            res = subprocess.run(
                cmd_line,
                shell=False,
                cwd=work_dir,
                capture_output=not show_window,
                text=not show_window,
                creationflags=flags,
                timeout=timeout_ms / 1000.0,
            )
            detail = (
                (f"exit_code={res.returncode}" if res.returncode != 0 else "")
                if show_window
                else (res.stderr or res.stdout or "").strip()
            )
            return res.returncode == 0, detail
        except subprocess.TimeoutExpired:
            return False, "timeout"
        except Exception as e:
            return False, str(e)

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


def _register_task_from_xml(task_name: str, xml_content: str, allow_uac: bool) -> tuple[bool, str]:
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-16", suffix=".xml", delete=False) as f:
            f.write(xml_content)
            tmp_path = Path(f.name)

        if allow_uac:
            return _run_elevated_and_wait(
                "schtasks.exe",
                f'/create /tn "{task_name}" /xml "{tmp_path}" /f',
            )

        res = subprocess.run(
            ["schtasks", "/create", "/tn", task_name, "/xml", str(tmp_path), "/f"],
            capture_output=True,
            text=True,
            creationflags=_no_window_flags(),
            timeout=10,
        )
        return res.returncode == 0, (res.stderr or res.stdout or "").strip()
    except Exception as e:
        return False, str(e)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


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


_get_windows_desktop_dir = get_windows_desktop_dir


def get_desktop_shortcut_path(lang: str = "zh") -> Path:
    _ = lang
    return get_windows_desktop_dir() / SHORTCUT_FILENAME


def _desktop_search_dirs() -> list[Path]:
    primary = get_windows_desktop_dir()
    fallback = Path.home() / "Desktop"
    dirs = [primary]
    if os.path.normcase(str(fallback)) != os.path.normcase(str(primary)):
        dirs.append(fallback)
    return dirs


def _find_existing_desktop_shortcuts() -> list[Path]:
    found: list[Path] = []
    names = (SHORTCUT_FILENAME, *_LEGACY_SHORTCUT_FILENAMES)
    for d in _desktop_search_dirs():
        for fname in names:
            p = d / fname
            try:
                if p.is_file():
                    found.append(p)
            except OSError:
                continue
    return found


def _cleanup_legacy_shortcuts() -> None:
    for d in _desktop_search_dirs():
        for fname in _LEGACY_SHORTCUT_FILENAMES:
            try:
                (d / fname).unlink(missing_ok=True)
            except OSError:
                pass


def _remove_all_desktop_shortcuts() -> None:
    names = (SHORTCUT_FILENAME, *_LEGACY_SHORTCUT_FILENAMES)
    for d in _desktop_search_dirs():
        for fname in names:
            try:
                (d / fname).unlink(missing_ok=True)
            except OSError:
                pass


def _create_shortcut_via_com(
    shortcut_path: Path,
    target_path: str,
    arguments: str,
    icon_path: str,
    icon_index: int,
    description: str,
    working_dir: str = "",
    show_cmd: int = 7,
) -> tuple[bool, str]:
    """纯 ctypes 调用 Windows 原生 COM (IShellLinkW + IPersistFile) 毫秒级生成 .lnk，不拉起 PowerShell。"""
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long

    # CLSID_ShellLink = {00021401-0000-0000-C000-000000000046}
    clsid_shell_link = _GUID(
        0x00021401, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46)
    )
    # IID_IShellLinkW = {000214F9-0000-0000-C000-000000000046}
    iid_shell_link_w = _GUID(
        0x000214F9, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46)
    )
    # IID_IPersistFile = {0000010B-0000-0000-C000-000000000046}
    iid_persist_file = _GUID(
        0x0000010B, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46)
    )

    COINIT_APARTMENTTHREADED = 0x2
    CLSCTX_INPROC_SERVER = 0x1
    RPC_E_CHANGED_MODE = -2147417850  # 0x80010106

    hr_init = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    need_uninit = hr_init in (0, 1)
    if hr_init < 0 and hr_init != RPC_E_CHANGED_MODE:
        return False, f"CoInitializeEx 0x{hr_init & 0xFFFFFFFF:08X}"

    def _vtable(ptr: ctypes.c_void_p):
        return ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

    def _release(ptr: ctypes.c_void_p) -> None:
        if ptr.value:
            vtbl = _vtable(ptr)
            fn_release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[2])
            fn_release(ptr)

    psl = ctypes.c_void_p()
    ppf = ctypes.c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(clsid_shell_link),
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(iid_shell_link_w),
            ctypes.byref(psl),
        )
        if hr < 0 or not psl.value:
            return False, f"CoCreateInstance 0x{hr & 0xFFFFFFFF:08X}"

        sl_vtbl = _vtable(psl)
        fn_qi = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)
        )(sl_vtbl[0])
        fn_set_desc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR)(sl_vtbl[7])
        fn_set_wd = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR)(sl_vtbl[9])
        fn_set_args = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR)(sl_vtbl[11])
        fn_set_show = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int)(sl_vtbl[15])
        fn_set_icon = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_int
        )(sl_vtbl[17])
        fn_set_path = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR)(sl_vtbl[20])

        steps = [
            fn_set_path(psl, target_path),
            fn_set_args(psl, arguments),
            fn_set_desc(psl, description),
            fn_set_show(psl, show_cmd),
            fn_set_icon(psl, icon_path, icon_index),
        ]
        if working_dir:
            steps.append(fn_set_wd(psl, working_dir))
        for step_hr in steps:
            if step_hr < 0:
                return False, f"IShellLinkW 0x{step_hr & 0xFFFFFFFF:08X}"

        hr = fn_qi(psl, ctypes.byref(iid_persist_file), ctypes.byref(ppf))
        if hr < 0 or not ppf.value:
            return False, f"QueryInterface 0x{hr & 0xFFFFFFFF:08X}"

        pf_vtbl = _vtable(ppf)
        fn_save = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.BOOL
        )(pf_vtbl[6])
        hr = fn_save(ppf, str(shortcut_path), True)
        if hr < 0:
            return False, f"IPersistFile::Save 0x{hr & 0xFFFFFFFF:08X}"

        return shortcut_path.exists(), "" if shortcut_path.exists() else "Failed to create shortcut"
    except Exception as e:
        return False, str(e)
    finally:
        _release(ppf)
        _release(psl)
        if need_uninit:
            ole32.CoUninitialize()


def create_desktop_shortcut(
    icon_path: str | Path | None = None,
    lang: str = "zh",
    force_mode: str = "auto",
) -> tuple[bool, str]:
    """
    在桌面生成统一的 Lecoo Control Center.lnk：
    - 已部署有效免 UAC 任务（或 force_mode='uac_free'）：生成免 UAC 管理员快捷方式；
    - 未部署（或 force_mode='standard'）：生成直接启动程序本体的普通快捷方式。
    """
    if sys.platform != "win32":
        return False, "Windows only"

    if force_mode == "uac_free":
        use_uac_free = True
    elif force_mode == "standard":
        use_uac_free = False
    else:
        task_ok, path_valid = _inspect_launch_task()
        use_uac_free = bool(task_ok and path_valid)

    shortcut_path = get_desktop_shortcut_path(lang=lang)
    if getattr(sys, "frozen", False):
        icon_file = str(Path(sys.executable).resolve())
        icon_idx = 0
        icon_loc = f"{icon_file},0"
    elif icon_path and Path(icon_path).exists():
        icon_file = str(Path(icon_path).resolve())
        icon_idx = 0
        icon_loc = icon_file
    else:
        icon_file = str(Path(sys.executable).resolve())
        icon_idx = 0
        icon_loc = f"{icon_file},0"

    if use_uac_free:
        schtasks_exe = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "schtasks.exe")
        target_path = schtasks_exe if Path(schtasks_exe).is_file() else "schtasks.exe"
        args_str = f'/run /tn "{TASK_LAUNCH}"'
        work_dir = ""
        desc_str = "Lecoo Control Center (UAC-Free Admin)"
        show_cmd = 7
    else:
        cmd, args_str, work_dir = _resolve_launch_command(minimized=False)
        target_path = cmd
        desc_str = "Lecoo Control Center"
        show_cmd = 1

    ok_com, _com_err = _create_shortcut_via_com(
        shortcut_path=shortcut_path,
        target_path=target_path,
        arguments=args_str,
        icon_path=icon_file,
        icon_index=icon_idx,
        description=desc_str,
        working_dir=work_dir,
        show_cmd=show_cmd,
    )
    if ok_com:
        _cleanup_legacy_shortcuts()
        return True, str(shortcut_path)

    # 兜底回退：若精简版系统 COM 不可用，则退回 PowerShell 创建
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$sc = $ws.CreateShortcut($env:LCC_LNK); "
        "$sc.TargetPath = $env:LCC_TARGET; "
        "$sc.Arguments = $env:LCC_ARGS; "
        "$sc.WindowStyle = [int]$env:LCC_SHOW; "
        "$sc.IconLocation = $env:LCC_ICON; "
        "$sc.Description = $env:LCC_DESC; "
        "if ($env:LCC_WD) { $sc.WorkingDirectory = $env:LCC_WD }; "
        "$sc.Save()"
    )
    env = os.environ.copy()
    env["LCC_LNK"] = str(shortcut_path)
    env["LCC_TARGET"] = target_path
    env["LCC_ARGS"] = args_str
    env["LCC_SHOW"] = str(show_cmd)
    env["LCC_ICON"] = icon_loc
    env["LCC_DESC"] = desc_str
    env["LCC_WD"] = work_dir

    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            env=env,
            creationflags=_no_window_flags(),
            timeout=10,
        )
        if res.returncode == 0 and shortcut_path.exists():
            _cleanup_legacy_shortcuts()
            return True, str(shortcut_path)
        return False, (res.stderr or res.stdout or "Failed to create shortcut").strip()
    except Exception as e:
        return False, str(e)


def sync_existing_desktop_shortcut(
    icon_path: str | Path | None = None,
    lang: str = "zh",
    force_mode: str = "auto",
) -> bool:
    """若桌面已存在本软件快捷方式（含旧版命名），原地升级或降级为对应模式；若桌面原本没有则不新建。"""
    if sys.platform != "win32":
        return False
    if not _find_existing_desktop_shortcuts():
        return False
    ok, _detail = create_desktop_shortcut(icon_path=icon_path, lang=lang, force_mode=force_mode)
    return ok


def deploy_privilege_task(
    also_autostart: bool = False,
    start_minimized: bool = True,
    icon_path: str | Path | None = None,
    lang: str = "zh",
) -> tuple[bool, str]:
    """部署免 UAC 最高权限任务；可选一并开启开机自启，并将桌面已有普通快捷方式自动升级为免 UAC 版本。"""
    if sys.platform != "win32":
        return False, "Windows only"

    cmd, args, work_dir = _resolve_launch_command(minimized=False)
    launch_xml = _build_task_xml(cmd, args, work_dir, with_logon_trigger=False)

    if not also_autostart:
        ok, detail = _register_task_from_xml(TASK_LAUNCH, launch_xml, allow_uac=True)
        if ok and is_privilege_task_deployed():
            upgraded = sync_existing_desktop_shortcut(icon_path=icon_path, lang=lang, force_mode="uac_free")
            return True, "upgraded_shortcut" if upgraded else "ok"
        return False, detail

    auto_cmd, auto_args, auto_wd = _resolve_launch_command(minimized=start_minimized)
    auto_xml = _build_task_xml(auto_cmd, auto_args, auto_wd, with_logon_trigger=True)

    tmp_launch: Path | None = None
    tmp_auto: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-16", suffix=".xml", delete=False) as f1:
            f1.write(launch_xml)
            tmp_launch = Path(f1.name)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-16", suffix=".xml", delete=False) as f2:
            f2.write(auto_xml)
            tmp_auto = Path(f2.name)

        batch_cmd = (
            f'/s /c "schtasks /create /tn "{TASK_LAUNCH}" /xml "{tmp_launch}" /f && '
            f'(schtasks /delete /tn "{LEGACY_TASK_NAME}" /f >nul 2>&1 & '
            f'schtasks /create /tn "{TASK_AUTOSTART}" /xml "{tmp_auto}" /f)"'
        )
        ok, detail = _run_elevated_and_wait("cmd.exe", batch_cmd)
        if ok and is_privilege_task_deployed():
            upgraded = sync_existing_desktop_shortcut(icon_path=icon_path, lang=lang, force_mode="uac_free")
            return True, "upgraded_shortcut" if upgraded else "ok"
        return False, detail
    except Exception as e:
        return False, str(e)
    finally:
        if tmp_launch is not None:
            tmp_launch.unlink(missing_ok=True)
        if tmp_auto is not None:
            tmp_auto.unlink(missing_ok=True)


def set_autostart_enabled(enable: bool, start_minimized: bool = True) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"
    if not is_windows_admin():
        return False, "admin_required"

    if enable:
        subprocess.run(
            ["schtasks", "/delete", "/tn", LEGACY_TASK_NAME, "/f"],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=5,
        )
        cmd, args, work_dir = _resolve_launch_command(minimized=start_minimized)
        xml = _build_task_xml(cmd, args, work_dir, with_logon_trigger=True)
        return _register_task_from_xml(TASK_AUTOSTART, xml, allow_uac=False)

    for name in (TASK_AUTOSTART, LEGACY_TASK_NAME):
        subprocess.run(
            ["schtasks", "/delete", "/tn", name, "/f"],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=6,
        )
    return (not is_autostart_enabled()), ""


def clear_local_registry() -> tuple[bool, str]:
    if sys.platform != "win32":
        return True, ""
    try:
        import winreg

        def _delete_tree(root, subkey: str) -> None:
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_ALL_ACCESS) as key:
                    while True:
                        try:
                            child = winreg.EnumKey(key, 0)
                            _delete_tree(root, f"{subkey}\\{child}")
                        except OSError:
                            break
                winreg.DeleteKey(root, subkey)
            except FileNotFoundError:
                pass

        _delete_tree(winreg.HKEY_CURRENT_USER, REGISTRY_KEY_PATH)
        return True, ""
    except Exception as e:
        return False, str(e)


def revoke_admin_privileges(
    clear_registry: bool = False,
    icon_path: str | Path | None = None,
    lang: str = "zh",
) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"

    delete_cmd = (
        f'/c schtasks /delete /tn "{TASK_LAUNCH}" /f & '
        f'schtasks /delete /tn "{TASK_AUTOSTART}" /f & '
        f'schtasks /delete /tn "{LEGACY_TASK_NAME}" /f & exit 0'
    )
    if is_privilege_task_deployed() or is_autostart_enabled():
        ok, detail = _run_elevated_and_wait("cmd.exe", delete_cmd)
        if detail == "cancelled":
            return False, "cancelled"
        if not ok and (is_privilege_task_deployed() or is_autostart_enabled()):
            return False, detail

    downgraded = False
    if clear_registry:
        _remove_all_desktop_shortcuts()
        clear_local_registry()
    else:
        # 解除免 UAC 任务后，将桌面已有快捷方式原地降级为普通版本，防止变成无法打开的死链
        downgraded = sync_existing_desktop_shortcut(icon_path=icon_path, lang=lang, force_mode="standard")

    still_exists = is_privilege_task_deployed() or is_autostart_enabled()
    return (not still_exists), ("downgraded_shortcut" if (not still_exists and downgraded) else "")


def relaunch_elevated_via_task() -> bool:
    if sys.platform != "win32" or not is_privilege_task_deployed():
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/run", "/tn", TASK_LAUNCH],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=6,
        )
        return res.returncode == 0
    except Exception:
        return False


def relaunch_as_standard_user() -> bool:
    """从管理员进程以当前桌面普通用户权限重新打开本软件（复制 Explorer 普通令牌，不继承管理员权限）。"""
    if sys.platform != "win32":
        return False

    cmd, args, work_dir = _resolve_launch_command(minimized=False)
    cmd_line = f'"{cmd}" {args}' if args else f'"{cmd}"'

    if not is_windows_admin():
        try:
            subprocess.Popen(cmd_line, cwd=work_dir)
            return True
        except Exception:
            return False

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    user32.GetShellWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.DuplicateTokenEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.DuplicateTokenEx.restype = wintypes.BOOL
    advapi32.CreateProcessWithTokenW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(_STARTUPINFOW),
        ctypes.POINTER(_PROCESS_INFORMATION),
    ]
    advapi32.CreateProcessWithTokenW.restype = wintypes.BOOL

    PROCESS_QUERY_INFORMATION = 0x0400
    TOKEN_DUPLICATE = 0x0002
    TOKEN_PRIMARY_ACCESS = 0x0000018B
    SECURITY_IMPERSONATION = 2
    TOKEN_PRIMARY = 1

    h_shell_proc = None
    h_shell_token = wintypes.HANDLE()
    h_primary_token = wintypes.HANDLE()
    try:
        shell_hwnd = user32.GetShellWindow()
        if shell_hwnd:
            shell_pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(shell_hwnd, ctypes.byref(shell_pid))
            if shell_pid.value:
                h_shell_proc = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, shell_pid.value)
                if h_shell_proc and advapi32.OpenProcessToken(
                    h_shell_proc, TOKEN_DUPLICATE, ctypes.byref(h_shell_token)
                ):
                    if advapi32.DuplicateTokenEx(
                        h_shell_token,
                        TOKEN_PRIMARY_ACCESS,
                        None,
                        SECURITY_IMPERSONATION,
                        TOKEN_PRIMARY,
                        ctypes.byref(h_primary_token),
                    ):
                        si = _STARTUPINFOW()
                        si.cb = ctypes.sizeof(_STARTUPINFOW)
                        pi = _PROCESS_INFORMATION()
                        cmd_buf = ctypes.create_unicode_buffer(cmd_line)
                        ok = advapi32.CreateProcessWithTokenW(
                            h_primary_token,
                            0,
                            cmd,
                            cmd_buf,
                            0,
                            None,
                            work_dir,
                            ctypes.byref(si),
                            ctypes.byref(pi),
                        )
                        if ok:
                            if pi.hProcess:
                                kernel32.CloseHandle(pi.hProcess)
                            if pi.hThread:
                                kernel32.CloseHandle(pi.hThread)
                            return True
    except Exception:
        pass
    finally:
        if h_primary_token.value:
            kernel32.CloseHandle(h_primary_token)
        if h_shell_token.value:
            kernel32.CloseHandle(h_shell_token)
        if h_shell_proc:
            kernel32.CloseHandle(h_shell_proc)

    if getattr(sys, "frozen", False):
        try:
            subprocess.Popen(["explorer.exe", cmd], cwd=work_dir)
            return True
        except Exception:
            return False
    return False
