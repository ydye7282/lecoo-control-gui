from __future__ import annotations

import ctypes
from ctypes import wintypes
import gc
from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from ui.icon_factory import create_app_icon
from ui.main_window import MainWindow
from ui.widgets import make_smooth_font

NEEDED_WEIGHT_KEYWORDS = ("regular", "medium", "bold")
SINGLE_INSTANCE_MUTEX = "Local\\LecooControlCenter_SingleInstance_v1"
WAKE_MESSAGE_NAME = "LecooControlCenter_WakeUp_v1"


class SingleInstanceGuard:
    """基于 Win32 Mutex 与自定义消息的单实例守卫（零额外依赖、崩溃自动释放）。"""

    def __init__(self) -> None:
        self._handle: int | None = None
        self.wake_msg_id: int = 0
        self.already_running: bool = False

        if sys.platform != "win32":
            return

        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT
            self.wake_msg_id = int(user32.RegisterWindowMessageW(WAKE_MESSAGE_NAME))
        except Exception:
            pass

        self._acquire_mutex()

    def _acquire_mutex(self) -> bool:
        if sys.platform != "win32":
            return True
        if self._handle:
            return True
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            ctypes.set_last_error(0)
            handle = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
            err = ctypes.get_last_error()
            if handle:
                self._handle = handle
                if err == 183:  # ERROR_ALREADY_EXISTS
                    self.already_running = True
                    return False
                self.already_running = False
                return True
            if err == 5:  # ERROR_ACCESS_DENIED（已有管理员权限实例持有同名 Mutex）
                self.already_running = True
                return False
        except Exception:
            pass
        return False

    def reacquire(self) -> bool:
        """提权重启失败时重新拿回单实例互斥锁，防止后续允许重复启动。"""
        return self._acquire_mutex()

    def notify_existing_instance(self) -> None:
        if sys.platform != "win32" or not self.wake_msg_id:
            return
        try:
            user32 = ctypes.windll.user32
            user32.PostMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            user32.PostMessageW.restype = wintypes.BOOL
            HWND_BROADCAST = wintypes.HWND(0xFFFF)
            user32.PostMessageW(HWND_BROADCAST, self.wake_msg_id, 0, 0)
        except Exception:
            pass

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            try:
                kernel32 = ctypes.windll.kernel32
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(wintypes.HANDLE(self._handle))
            except Exception:
                pass
            self._handle = None


def get_resource_root() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


def select_essential_font_files(font_dir: Path) -> list[Path]:
    all_fonts = [
        p
        for ext in ("*.ttf", "*.otf")
        for p in sorted(font_dir.rglob(ext))
    ]
    if not all_fonts:
        return []

    picked = [
        p
        for p in all_fonts
        if any(k in p.stem.lower() for k in NEEDED_WEIGHT_KEYWORDS)
        and "semibold" not in p.stem.lower()
    ]
    return picked or all_fonts


def load_bundled_harmony_font() -> str:
    font_dir = get_resource_root() / "HarmonyOS_Sans_SC"
    loaded_families: list[str] = []

    if font_dir.is_dir():
        for font_file in select_essential_font_files(font_dir):
            fid = QFontDatabase.addApplicationFont(str(font_file))
            if fid != -1:
                loaded_families.extend(QFontDatabase.applicationFontFamilies(fid))

    for fam in loaded_families:
        if "harmony" in fam.lower():
            return fam
    if loaded_families:
        return loaded_families[0]

    for fam in QFontDatabase.families():
        if "harmonyos sans sc" in fam.lower():
            return fam
    return "Microsoft YaHei UI"


def trim_windows_memory() -> None:
    gc.collect()
    if sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetProcessWorkingSetSize.argtypes = [
            wintypes.HANDLE,
            ctypes.c_size_t,
            ctypes.c_size_t,
        ]
        kernel32.SetProcessWorkingSetSize.restype = wintypes.BOOL
        kernel32.SetProcessWorkingSetSize(
            kernel32.GetCurrentProcess(),
            ctypes.c_size_t(-1),
            ctypes.c_size_t(-1),
        )
    except Exception:
        pass


class TrayMemoryTrimmer(QObject):
    def _trim_if_still_hidden(self, watched: QObject) -> None:
        try:
            is_visible = getattr(watched, "isVisible", None)
            if callable(is_visible) and is_visible():
                return
        except RuntimeError:
            return
        trim_windows_memory()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Hide:
            QTimer.singleShot(350, lambda w=watched: self._trim_if_still_hidden(w))
        return super().eventFilter(watched, event)


def set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lecoo.ControlCenter.GUI")
        except Exception:
            pass


def main() -> None:
    guard = SingleInstanceGuard()
    if guard.already_running:
        guard.notify_existing_instance()
        guard.release()
        sys.exit(0)

    set_windows_app_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Lecoo Control Center")
    app.setWindowIcon(create_app_icon())
    app.setQuitOnLastWindowClosed(False)

    font_family = load_bundled_harmony_font()
    base_font = make_smooth_font(font_family, 9.5, QFont.Weight.Normal)
    app.setFont(base_font)
    app.setFont(base_font, "QMenu")
    app.setFont(base_font, "QDialog")
    app.setFont(base_font, "QMessageBox")

    window = MainWindow(
        font_family=font_family,
        debug_dry_run="--dry-run" in sys.argv,
        disable_thermal_guard="--no-thermal-guard" in sys.argv,
        wake_msg_id=guard.wake_msg_id,
        release_mutex_cb=guard.release,
        reacquire_mutex_cb=guard.reacquire,
    )
    trimmer = TrayMemoryTrimmer(window)
    window.installEventFilter(trimmer)

    if "--minimized" in sys.argv:
        QTimer.singleShot(2500, trim_windows_memory)
    else:
        window.show()

    try:
        exit_code = app.exec()
    finally:
        guard.release()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()