from __future__ import annotations

import codecs
from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import shutil
import sys

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

INTERACTIVE_SUBCOMMANDS = frozenset({"monitoring", "hwtest"})
FAN_LOW_PWM_THRESHOLD = 76  # PWM 0–75 对应低于 30%，需开启高级模式并二次确认
DEFAULT_CMD_TIMEOUT_MS = 10000
_SHELL_METACHARS_RE = re.compile(r"(?:&&|\|\||[;|<>`]|\$\()")


@dataclass(frozen=True)
class CommandTask:
    args: list[str]
    tag: str = ""
    dry_run: bool = False
    silent: bool = False
    timeout_ms: int = DEFAULT_CMD_TIMEOUT_MS


def get_app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def clean_executable_input(raw: str) -> str:
    cleaned = raw.strip().strip('"').strip("'").strip()
    return cleaned or "lecoo-ctrl"


def _read_fresh_windows_path_dirs() -> list[Path]:
    """直接从 Windows 注册表读取最新系统/用户 PATH，解决一键安装后当前进程未继承新 PATH 的问题。"""
    if sys.platform != "win32":
        return []
    dirs: list[Path] = []
    seen: set[str] = set()
    try:
        import winreg

        reg_targets = (
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER, r"Environment"),
        )
        for root, subkey in reg_targets:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
            except OSError:
                continue
            if not isinstance(val, str):
                continue
            for entry in val.split(os.pathsep):
                expanded = os.path.expandvars(entry.strip().strip('"'))
                if not expanded:
                    continue
                norm = os.path.normcase(expanded)
                if norm not in seen:
                    seen.add(norm)
                    dirs.append(Path(expanded))
    except Exception:
        return []
    return dirs


def _is_installer_package_dir(directory: Path) -> bool:
    """判断目录是否为含 install.bat / uninstall.bat 的安装源仓库目录，避免卸载后被误判为已安装内核。"""
    if sys.platform != "win32":
        return False
    try:
        return (directory / "install.bat").is_file() or (directory / "uninstall.bat").is_file()
    except OSError:
        return False


def auto_discover_cli(configured: str = "lecoo-ctrl") -> str | None:
    """
    智能探测已安装的 lecoo-ctrl 可执行文件：
    1) 用户手动填写的绝对/相对路径或当前进程 PATH；
    2) Windows 官方默认安装目录（Program Files / Program Files (x86)）与最新注册表 PATH；
    3) 本软件同级目录、上级目录及其含 lecoo 关键词的子目录（自动跳过未安装/仅作仓库用的安装源目录）。
    """
    exe_name = "lecoo-ctrl.exe" if sys.platform == "win32" else "lecoo-ctrl"
    cleaned = clean_executable_input(configured)

    p = Path(cleaned)
    if p.is_file():
        return str(p.resolve())
    found_in_path = shutil.which(cleaned)
    if found_in_path:
        return found_in_path

    if cleaned.lower() not in ("lecoo-ctrl", "lecoo-ctrl.exe", "lecoo-control"):
        return None

    search_roots: list[Path] = []
    if sys.platform == "win32":
        for env_var in ("ProgramFiles", "ProgramFiles(x86)"):
            pf = os.environ.get(env_var)
            if pf:
                search_roots.append(Path(pf) / "LecooControlCenter")
        search_roots.extend(_read_fresh_windows_path_dirs())

    for root in search_roots:
        try:
            if not root.is_dir():
                continue
            direct = root / exe_name
            if direct.is_file():
                return str(direct.resolve())
        except OSError:
            continue

    app_dir = get_app_base_dir()
    local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "LecooControlCenter" / "lecoo-control"

    # 优先检查同级及上级目录直放的可执行文件（不把含 install.bat 的安装源仓库误当成已安装内核）
    for root in (app_dir, app_dir.parent, app_dir / "lecoo-control", app_dir.parent / "lecoo-control", local_app):
        try:
            if not root.is_dir():
                continue
            direct = root / exe_name
            if direct.is_file() and not _is_installer_package_dir(root):
                return str(direct.resolve())
        except OSError:
            continue

    # 仅扫描上级目录中名称含 lecoo 的子目录，避免软件放在「下载」等大目录下造成启动遍历卡顿
    try:
        if app_dir.parent.is_dir():
            for sub in app_dir.parent.iterdir():
                if not sub.is_dir() or "lecoo" not in sub.name.lower():
                    continue
                nested = sub / exe_name
                if nested.is_file() and not _is_installer_package_dir(sub):
                    return str(nested.resolve())
    except OSError:
        pass

    return None


def parse_safe_cli_args(raw_text: str) -> tuple[list[str], str | None, str]:
    text = raw_text.strip()
    if not text:
        return [], "empty", ""

    if _SHELL_METACHARS_RE.search(text):
        return [], "shell_blocked", text

    try:
        tokens = shlex.split(text)
    except ValueError as e:
        return [], "syntax_error", str(e)

    if not tokens:
        return [], "empty", ""

    first_low = tokens[0].lower()
    if first_low in ("lecoo-ctrl", "lecoo-ctrl.exe", "lecoo-control", "lecoo-control.exe"):
        tokens = tokens[1:]

    if not tokens:
        return [], "empty", ""

    if tokens[0].lower() in INTERACTIVE_SUBCOMMANDS:
        return [], "interactive_blocked", tokens[0].lower()

    return tokens, None, ""


def detect_dangerous_fan_pwm(args: list[str]) -> tuple[str, int] | None:
    """检测低于 30%（PWM < 76）的高风险风扇手动转速指令。"""
    if len(args) >= 4 and args[0].lower() == "fan" and args[2].lower() == "custom":
        try:
            pwm = int(args[3])
        except ValueError:
            return None
        if pwm < FAN_LOW_PWM_THRESHOLD:
            return args[1].upper(), max(0, pwm)
    return None


def is_permission_error(stderr_text: str, stdout_text: str = "") -> bool:
    combined = f"{stderr_text}\n{stdout_text}".lower()
    patterns = (
        "access is denied",
        "permission denied",
        "requires elevation",
        "administrator",
        "privilege",
        "os error 5",
        "error 5",
        "拒绝访问",
        "权限不足",
        "需要管理员",
        "提权",
    )
    return any(p in combined for p in patterns)


class CliRunner(QObject):
    """基于 QProcess 的异步串行命令执行器：自动路径探测、无 Shell 防注入、防重入调度、增量解码与可配超时熔断。"""

    log_emitted = Signal(str)
    task_finished = Signal(str, int, str, str, bool)
    busy_changed = Signal(bool)

    def __init__(self, executable: str = "lecoo-ctrl", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._executable = clean_executable_input(executable)
        self.lang = "zh"
        self._resolved_executable: str | None = None
        self._queue: deque[CommandTask] = deque()
        self._current: CommandTask | None = None
        self._stdout_buf: list[str] = []
        self._stderr_buf: list[str] = []
        self._stdout_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stderr_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stdout_line_buf = ""
        self._stderr_line_buf = ""
        self._timed_out = False
        self._shutting_down = False

        self._proc = QProcess(self)
        self._proc.readyReadStandardOutput.connect(self._on_stdout)
        self._proc.readyReadStandardError.connect(self._on_stderr)
        self._proc.finished.connect(self._on_finished)
        self._proc.errorOccurred.connect(self._on_error)

        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(DEFAULT_CMD_TIMEOUT_MS)
        self._watchdog.timeout.connect(self._on_timeout)

        # 统一通过事件循环下一拍派发，彻底杜绝 task_finished 回调同步入队引发 QProcess::start 重入
        self._dispatch_timer = QTimer(self)
        self._dispatch_timer.setSingleShot(True)
        self._dispatch_timer.setInterval(0)
        self._dispatch_timer.timeout.connect(self._run_next)

    @property
    def executable(self) -> str:
        return self._executable

    @executable.setter
    def executable(self, value: str) -> None:
        cleaned = clean_executable_input(value)
        if cleaned != self._executable:
            self._executable = cleaned
            self._resolved_executable = None

    @property
    def is_busy(self) -> bool:
        return (
            self._current is not None
            or bool(self._queue)
            or self._proc.state() != QProcess.ProcessState.NotRunning
        )

    @property
    def resolved_path(self) -> str | None:
        return self._resolved_executable

    def resolve_executable(self) -> str | None:
        self._resolved_executable = auto_discover_cli(self._executable)
        return self._resolved_executable

    def clear_pending_silent_tasks(self) -> None:
        if self._queue:
            self._queue = deque(t for t in self._queue if not t.silent)

    def _schedule_next(self) -> None:
        if not self._shutting_down and not self._dispatch_timer.isActive():
            self._dispatch_timer.start()

    def _reset_stream_state(self) -> None:
        self._stdout_buf.clear()
        self._stderr_buf.clear()
        self._stdout_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stderr_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stdout_line_buf = ""
        self._stderr_line_buf = ""

    def shutdown(self, grace_ms: int = 300, kill_wait_ms: int = 1000) -> None:
        """程序退出前清空任务队列并安全结束正在运行的子进程，避免 QProcess 析构报错。"""
        self._shutting_down = True
        self._dispatch_timer.stop()
        self._watchdog.stop()
        self._queue.clear()
        self._current = None

        if self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.blockSignals(True)
            try:
                if not self._proc.waitForFinished(grace_ms):
                    self._proc.kill()
                    self._proc.waitForFinished(kill_wait_ms)
            finally:
                self._proc.blockSignals(False)

    def enqueue(
        self,
        args: list[str],
        tag: str = "",
        dry_run: bool = False,
        silent: bool = False,
        timeout_ms: int = DEFAULT_CMD_TIMEOUT_MS,
    ) -> None:
        if self._shutting_down:
            return

        if not silent:
            self.clear_pending_silent_tasks()
        elif tag and (
            (self._current and self._current.tag == tag and self._current.silent)
            or any(t.tag == tag and t.silent for t in self._queue)
        ):
            return

        safe_timeout = max(1000, int(timeout_ms))
        self._queue.append(
            CommandTask(
                args=args,
                tag=tag,
                dry_run=dry_run,
                silent=silent,
                timeout_ms=safe_timeout,
            )
        )
        if self._current is None and self._proc.state() == QProcess.ProcessState.NotRunning:
            self._schedule_next()

    def _run_next(self) -> None:
        if self._shutting_down:
            return
        if self._current is not None or self._proc.state() != QProcess.ProcessState.NotRunning:
            return

        if not self._queue:
            self.busy_changed.emit(False)
            return

        self._current = self._queue.popleft()
        self._reset_stream_state()
        self._timed_out = False
        if not self._current.silent:
            self.busy_changed.emit(True)

        target_bin = self._resolved_executable or self._executable
        cmd_preview = " ".join(["lecoo-ctrl", *self._current.args])

        if self._current.dry_run:
            if not self._current.silent:
                self.log_emitted.emit(f"[DRY-RUN] {cmd_preview}")
            tag = self._current.tag
            silent = self._current.silent
            self._current = None
            self.task_finished.emit(tag, 0, "[DRY-RUN OK]", "", silent)
            self._schedule_next()
            return

        if not self._current.silent:
            self.log_emitted.emit(f"$ {cmd_preview}")
        self._watchdog.start(max(1000, self._current.timeout_ms))
        self._proc.start(target_bin, self._current.args)

    def _on_timeout(self) -> None:
        if self._shutting_down or self._proc.state() == QProcess.ProcessState.NotRunning:
            return
        self._timed_out = True
        task = self._current
        if task and not task.silent:
            sec = max(1, round(task.timeout_ms / 1000.0))
            if self.lang == "zh":
                msg = f"[TIMEOUT] 命令超过 {sec} 秒未响应，已安全终止。"
            elif self.lang == "ru":
                msg = f"[TIMEOUT] Команда не ответила за {sec} с и была безопасно прервана."
            else:
                msg = f"[TIMEOUT] Command did not respond within {sec}s and was terminated safely."
            self.log_emitted.emit(msg)
        self._proc.kill()

    def _consume_stream(self, raw: bytes, is_stderr: bool, final: bool = False) -> None:
        decoder = self._stderr_decoder if is_stderr else self._stdout_decoder
        text = decoder.decode(raw, final=final)

        if text:
            if is_stderr:
                self._stderr_buf.append(text)
            else:
                self._stdout_buf.append(text)

        should_log = bool(self._current and not self._current.silent)
        if not should_log:
            if final:
                if is_stderr:
                    self._stderr_line_buf = ""
                else:
                    self._stdout_line_buf = ""
            return

        prefix = "[ERR] " if is_stderr else ""
        buf = (self._stderr_line_buf if is_stderr else self._stdout_line_buf) + text

        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            self.log_emitted.emit(f"{prefix}{line.rstrip(chr(13))}")

        if final:
            rem = buf.rstrip("\r")
            if rem:
                self.log_emitted.emit(f"{prefix}{rem}")
            buf = ""

        if is_stderr:
            self._stderr_line_buf = buf
        else:
            self._stdout_line_buf = buf

    def _on_stdout(self) -> None:
        raw = bytes(self._proc.readAllStandardOutput())
        if raw:
            self._consume_stream(raw, is_stderr=False, final=False)

    def _on_stderr(self) -> None:
        raw = bytes(self._proc.readAllStandardError())
        if raw:
            self._consume_stream(raw, is_stderr=True, final=False)

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._watchdog.stop()
        if self._shutting_down:
            self._current = None
            return

        self._consume_stream(bytes(self._proc.readAllStandardOutput()), is_stderr=False, final=True)
        self._consume_stream(bytes(self._proc.readAllStandardError()), is_stderr=True, final=True)

        task = self._current
        if task is None:
            self._schedule_next()
            return

        tag = task.tag
        silent = task.silent
        full_stdout = "".join(self._stdout_buf).strip()
        full_stderr = "".join(self._stderr_buf).strip()
        final_code = -2 if self._timed_out else exit_code

        if final_code not in (0, -2) and not silent:
            if self.lang == "zh":
                msg = f"[退出码 {final_code}] 命令未成功执行。"
            elif self.lang == "ru":
                msg = f"[Код выхода {final_code}] Ошибка выполнения команды."
            else:
                msg = f"[Exit code {final_code}] Command failed."
            self.log_emitted.emit(msg)

        self._current = None
        self.task_finished.emit(tag, final_code, full_stdout, full_stderr, silent)
        self._schedule_next()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if self._shutting_down:
            self._current = None
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._watchdog.stop()
            task = self._current
            if task is None:
                self._schedule_next()
                return
            silent = task.silent
            if not silent:
                if self.lang == "zh":
                    msg = f"[启动失败] 找不到可执行文件 '{self._executable}'，请安装 lecoo-control 或检查路径配置。"
                elif self.lang == "ru":
                    msg = f"[Ошибка запуска] Исполняемый файл '{self._executable}' не найден. Установите lecoo-control или проверьте путь к CLI."
                else:
                    msg = f"[Launch failed] Executable '{self._executable}' not found. Install lecoo-control or check CLI path."
                self.log_emitted.emit(msg)
            tag = task.tag
            self._current = None
            self.task_finished.emit(tag, -1, "", "FailedToStart", silent)
            self._schedule_next()