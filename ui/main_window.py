from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
import platform
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core.autostart import get_windows_desktop_dir
from core.cli_runner import (
    DEFAULT_CMD_TIMEOUT_MS,
    CliRunner,
    clean_executable_input,
    detect_dangerous_fan_pwm,
    get_app_base_dir,
    parse_safe_cli_args,
)
from core.i18n import SUPPORTED_LANGUAGES, detect_system_language, is_simplified_chinese_system, tr
from core.updater import (
    DEFAULT_MIRRORS,
    DEFAULT_UPDATE_FREQ,
    cleanup_stale_temp_files,
)
from core.version import APP_VERSION
from ui.controllers import HardwareController, PrivilegeController, UpdateController
from ui.icon_factory import (
    _is_windows_light_taskbar,
    create_app_icon,
    create_nav_icon,
    create_tray_icon,
    is_windows_light_app_theme,
)
from ui.pages import BatteryPage, LightingPage, SettingsPage, TerminalPage, ThermalPage
from ui.styles import DARK_THEME, THEMES, ThemePalette, build_stylesheet
from ui.widgets import (
    ModernComboBox,
    ModernDialog,
    NoWheelEventFilter,
    WindowTitleBar,
    apply_windows_border_color,
    apply_windows_frameless_frame,
    make_smooth_font,
)

ADVANCED_IDLE_TIMEOUT_MIN = 15

# 左下角绿色连接状态胶囊 5 连击彩蛋
TELEMETRY_EASTER_EGG_CLICKS = 5
TELEMETRY_EASTER_EGG_WINDOW_SEC = 1.5

# Windows 电源、插拔电源与系统主题切换广播消息
WM_SETTINGCHANGE = 0x001A
WM_GETOBJECT = 0x003D
WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_POWERBROADCAST = 0x0218
WM_THEMECHANGED = 0x031A
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMPOWERSTATUSCHANGE = 0x000A
PBT_APMRESUMEAUTOMATIC = 0x0012

_PAGE_REFRESH_KEYS: dict[int, str] = {
    0: "battery",
    1: "thermal",
    2: "lighting",
}

_DEFAULT_PAGE_REFRESH: dict[str, int] = {
    "battery": 5,
    "thermal": 2,
    "lighting": 5,
}


class _WIN_MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _WIN_RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [
        ("rgrc", _WIN_RECT * 3),
        ("lppos", ctypes.c_void_p),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _WIN_RECT),
        ("rcWork", _WIN_RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def allow_windows_wake_message(hwnd: int, msg_id: int) -> None:
    """放行单实例唤醒与系统主题变更广播（穿透管理员进程 UIPI 限制）。"""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        user32.ChangeWindowMessageFilterEx.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        user32.ChangeWindowMessageFilterEx.restype = wintypes.BOOL
        MSGFLT_ALLOW = 1
        target_msgs = [WM_SETTINGCHANGE, WM_THEMECHANGED]
        if msg_id:
            target_msgs.append(msg_id)
        for mid in target_msgs:
            user32.ChangeWindowMessageFilterEx(wintypes.HWND(hwnd), wintypes.UINT(mid), MSGFLT_ALLOW, None)
    except Exception:
        pass


def wrap_in_scroll(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)
    return scroll


class MainWindow(QMainWindow):
    def __init__(
        self,
        font_family: str = "HarmonyOS Sans SC",
        debug_dry_run: bool = False,
        disable_thermal_guard: bool = False,
        wake_msg_id: int = 0,
    ) -> None:
        super().__init__()
        self._font_family = font_family
        self._cli_debug_dry_run = debug_dry_run
        self._dry_run = debug_dry_run
        self._thermal_guard_disabled = disable_thermal_guard
        self._wake_msg_id = wake_msg_id

        self._app_icon = create_app_icon()
        self._tray_light_taskbar = _is_windows_light_taskbar()
        self._tray_icon_img = create_tray_icon(light_taskbar=self._tray_light_taskbar)
        self.setWindowIcon(self._app_icon)

        self._settings = QSettings("LecooControlGUI", "Preferences")
        self._is_zh_cn_system = is_simplified_chinese_system()

        saved_theme = str(self._settings.value("theme", "dark") or "dark")
        self._theme_mode: str = saved_theme if saved_theme in ("auto", "dark", "light") else "dark"
        self._theme: ThemePalette = self._resolve_palette(self._theme_mode)

        default_lang = detect_system_language()
        saved_lang = str(self._settings.value("language", default_lang) or default_lang)
        self._lang: str = saved_lang if saved_lang in SUPPORTED_LANGUAGES else default_lang

        self._is_busy = False
        self._cli_found = False
        self._force_quit = False
        self._skip_low_fan_quit_check = False
        self._quitting_after_fan_restore = False
        self._tray_hint_shown = False
        self._was_maximized_before_hide = False
        self._needs_full_initial_sync = False
        self._telemetry_disabled = bool(self._settings.value("telemetry_disabled_by_user", False, type=bool))

        # 供电场景联动规则（AC / DC 自动切换电源档位、键盘背光与电源 LED 环）
        self._power_auto_enabled = bool(self._settings.value("power_auto_enabled", False, type=bool))
        self._power_auto_rules: dict[tuple[str, str], str] = {
            ("ac", "power"): str(self._settings.value("power_auto_ac_power", "default") or "default"),
            ("ac", "kbd"): str(self._settings.value("power_auto_ac_kbd", "unchanged") or "unchanged"),
            ("ac", "led"): str(self._settings.value("power_auto_ac_led", "unchanged") or "unchanged"),
            ("dc", "power"): str(self._settings.value("power_auto_dc_power", "silent") or "silent"),
            ("dc", "kbd"): str(self._settings.value("power_auto_dc_kbd", "off") or "off"),
            ("dc", "led"): str(self._settings.value("power_auto_dc_led", "unchanged") or "unchanged"),
        }

        # 左下角绿色连接状态胶囊 5 连击彩蛋状态
        self._easter_egg_clicks = 0
        self._easter_egg_last_mono = 0.0

        # 侧边栏导航图标缓存：key=(icon_kind, color_hex)
        self._nav_icon_cache: dict[tuple[str, str], QIcon] = {}

        # 高级模式状态、页内锁定开关与 15 分钟无操作自动退出
        self._advanced_mode = False
        self._adv_keepalive = False
        self._adv_remaining_min = ADVANCED_IDLE_TIMEOUT_MIN
        self._adv_idle_timer = QTimer(self)
        self._adv_idle_timer.setInterval(60 * 1000)
        self._adv_idle_timer.timeout.connect(self._on_advanced_idle_tick)

        # 按页独立的自动刷新周期（秒；0 表示关闭定时轮询）
        self._page_refresh_intervals: dict[str, int] = {
            key: self._load_int_setting(f"refresh_interval_{key}", default_sec, 0, 300)
            for key, default_sec in _DEFAULT_PAGE_REFRESH.items()
        }

        self._live_timer = QTimer(self)
        self._live_timer.timeout.connect(self._on_live_refresh_tick)

        # Windows 系统主题切换防抖定时器（刷新托盘图标；仅「自动」模式下同步主界面主题）
        self._system_theme_timer = QTimer(self)
        self._system_theme_timer.setSingleShot(True)
        self._system_theme_timer.setInterval(150)
        self._system_theme_timer.timeout.connect(self._on_system_theme_changed)

        # 三大独立领域控制器：硬件状态机、权限与启动配置、更新与内核安装卸载
        self._hw_ctrl = HardwareController(self)
        self._priv_ctrl = PrivilegeController(self)
        self._upd_ctrl = UpdateController(self)

        self.runner = CliRunner(parent=self)
        self.runner.lang = self._lang
        self.runner.log_emitted.connect(self._on_log_emitted)
        self.runner.task_finished.connect(self._hw_ctrl.on_task_finished)
        self.runner.busy_changed.connect(self._on_busy_changed)

        self._nav_buttons: list[tuple[QPushButton, str, str]] = []
        self._tray_charge_actions: dict[str, QAction] = {}

        self._frameless_initialized = False
        self._theme_initialized = False
        self._initial_geom_applied = False
        self._target_win_size: tuple[int, int] = (1040, 620)
        self._build_ui()
        self._connect_page_signals()
        self._no_wheel_filter = NoWheelEventFilter(self)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.installEventFilter(self._no_wheel_filter)
        self._apply_adaptive_geometry()
        self._hw_ctrl.restore_saved_control_states()
        self.terminal_page.set_telemetry_disabled_state(self._telemetry_disabled)
        self._setup_tray()

        # 提前放行 UIPI 唤醒与主题切换消息，确保 --minimized 静默后台自启时也能正常响应
        allow_windows_wake_message(int(self.winId()), self._wake_msg_id)
        self._ensure_frameless_win32()
        try:
            hints = QGuiApplication.styleHints()
            if hints is not None and hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(lambda _scheme: self._system_theme_timer.start())
        except Exception:
            pass
        self._apply_language(self._lang, save=False)
        self._apply_theme(self._theme_mode, save=False)
        self._detect_environment(manual=False)
        self._hw_ctrl.refresh_power_lock_state(force=True)
        self._priv_ctrl.refresh(force=True)

        if self._cli_debug_dry_run:
            self.terminal_page.set_dry_run_checked(True)

        QTimer.singleShot(250, self._initial_sync)
        QTimer.singleShot(1800, lambda: self._upd_ctrl.maybe_auto_check(is_startup=True))
        QTimer.singleShot(4000, self._start_stale_temp_cleanup)

    def _t(self, key: str, **kwargs) -> str:
        return tr(self._lang, key, **kwargs)

    @staticmethod
    def _resolve_palette(theme_mode: str) -> ThemePalette:
        if theme_mode == "auto":
            return THEMES["light"] if is_windows_light_app_theme() else DARK_THEME
        return THEMES.get(theme_mode, DARK_THEME)

    def _format_action_detail(self, detail: str) -> str:
        """轻度本地化常见底层提示，保留 exit_code / Win32 错误码等技术诊断信息原样。"""
        clean = (detail or "").strip()
        if clean == "timeout":
            return self._t("err_timeout")
        return clean

    def _load_int_setting(self, key: str, default: int, min_v: int, max_v: int) -> int:
        raw = self._settings.value(key, None)
        if raw is None or raw == "":
            return default
        try:
            return max(min_v, min(max_v, int(raw)))
        except (TypeError, ValueError):
            return default

    def _save_setting(self, key: str, value: object) -> None:
        """统一写入本地偏好设置。"""
        self._settings.setValue(key, value)

    def _set_telemetry_disabled_state(self, disabled: bool) -> None:
        self._telemetry_disabled = bool(disabled)
        self._save_setting("telemetry_disabled_by_user", self._telemetry_disabled)
        self.terminal_page.set_telemetry_disabled_state(self._telemetry_disabled)

    def _on_restore_telemetry_clicked(self) -> None:
        if not self._cli_found and not self._dry_run:
            return
        self.status_msg.setText(self._t("msg_telemetry_enabling"))
        self._exec(["daemon", "telemetry", "enable"], tag="telemetry_enable")

    def _on_power_auto_toggled(self, checked: bool) -> None:
        self._power_auto_enabled = bool(checked)
        self._save_setting("power_auto_enabled", self._power_auto_enabled)

    def _on_power_auto_rule_changed(self, src: str, target: str, value: str) -> None:
        if (src, target) not in self._power_auto_rules:
            return
        self._power_auto_rules[(src, target)] = value
        self._save_setting(f"power_auto_{src}_{target}", value)

    def _start_stale_temp_cleanup(self) -> None:
        if self._force_quit:
            return
        threading.Thread(target=cleanup_stale_temp_files, daemon=True).start()

    def _is_kernel_op_running(self) -> bool:
        return self._upd_ctrl.is_kernel_op_running

    # ==================== 屏幕分辨率与缩放比例自适应 ====================

    def _apply_adaptive_geometry(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            self.setMinimumSize(840, 540)
            self._target_win_size = (1040, 640)
            self.resize(1040, 640)
            return

        avail = screen.availableGeometry()
        min_w = min(840, max(680, avail.width() - 32))
        min_h = min(540, max(460, avail.height() - 32))
        self.setMinimumSize(min_w, min_h)

        max_safe_w = max(min_w, avail.width() - 32)
        max_safe_h = max(min_h, avail.height() - 40)

        default_h = max(min_h, min(680, int(avail.height() * 0.82), max_safe_h))
        screen_aspect = avail.width() / max(1, avail.height())
        target_aspect = max(1.54, min(1.68, screen_aspect))
        default_w = max(
            min_w,
            min(
                1140,
                max(980, int(round(default_h * target_aspect))),
                int(avail.width() * 0.82),
                max_safe_w,
            ),
        )
        if default_w / max(1, default_h) < 1.48:
            default_h = max(min_h, min(default_h, int(round(default_w / 1.54))))

        geom_v2 = bool(self._settings.value("win_geom_v2", False, type=bool))
        saved_w = self._load_int_setting("win_width", 0, 0, 10000) if geom_v2 else 0
        saved_h = self._load_int_setting("win_height", 0, 0, 10000) if geom_v2 else 0

        if saved_w >= min_w and saved_h >= min_h:
            w = min(saved_w, max_safe_w)
            h = min(saved_h, max_safe_h)
        else:
            w, h = default_w, default_h

        self._target_win_size = (w, h)
        self.resize(w, h)
        x = avail.x() + max(0, (avail.width() - w) // 2)
        y = avail.y() + max(0, (avail.height() - h) // 2)
        self.move(x, y)

    def _apply_win32_initial_geometry(self) -> None:
        """按当前显示器真实工作区（扣除任务栏）用 SetWindowPos 精确落位，消除 WM_NCCALCSIZE 尺寸膨胀。"""
        if sys.platform != "win32" or self.isMaximized() or self.isMinimized():
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.MonitorFromWindow.restype = wintypes.HMONITOR
            user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
            user32.GetMonitorInfoW.restype = wintypes.BOOL
            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.SetWindowPos.restype = wintypes.BOOL

            hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), 1)
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if not (hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi))):
                return

            work = mi.rcWork
            work_w = work.right - work.left
            work_h = work.bottom - work.top
            if work_w <= 0 or work_h <= 0:
                return

            dpr = self.devicePixelRatioF() or 1.0
            try:
                user32.GetDpiForWindow.argtypes = [wintypes.HWND]
                user32.GetDpiForWindow.restype = wintypes.UINT
                dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd))
                if dpi:
                    dpr = dpi / 96.0
            except Exception:
                pass

            w_log, h_log = self._target_win_size
            pad_x = max(16, int(round(24 * dpr)))
            pad_y = max(24, int(round(32 * dpr)))
            pw = min(int(round(w_log * dpr)), max(100, work_w - pad_x))
            ph = min(int(round(h_log * dpr)), max(100, work_h - pad_y))
            px = work.left + max(0, (work_w - pw) // 2)
            py = work.top + max(0, (work_h - ph) // 2)

            user32.SetWindowPos(
                wintypes.HWND(hwnd),
                0,
                px,
                py,
                pw,
                ph,
                0x0004 | 0x0010 | 0x0020,
            )
        except Exception:
            pass

    # ==================== 主框架与页面装配 ====================

    def _build_ui(self) -> None:
        root_container = QWidget(self)
        root_container.setObjectName("rootContainer")
        self.setCentralWidget(root_container)

        outer = QHBoxLayout(root_container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_sidebar())

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self.title_bar = WindowTitleBar(self)
        self.title_bar.minimize_requested.connect(self.showMinimized)
        self.title_bar.maximize_toggle_requested.connect(self._toggle_maximize_restore)
        self.title_bar.close_requested.connect(self.close)
        right_col.addWidget(self.title_bar)

        right_col.addWidget(self._build_missing_cli_banner())

        self.battery_page = BatteryPage(
            power_auto_enabled=self._power_auto_enabled,
            power_auto_ac_power=self._power_auto_rules[("ac", "power")],
            power_auto_ac_kbd=self._power_auto_rules[("ac", "kbd")],
            power_auto_ac_led=self._power_auto_rules[("ac", "led")],
            power_auto_dc_power=self._power_auto_rules[("dc", "power")],
            power_auto_dc_kbd=self._power_auto_rules[("dc", "kbd")],
            power_auto_dc_led=self._power_auto_rules[("dc", "led")],
        )
        self.thermal_page = ThermalPage()
        self.lighting_page = LightingPage()
        self.settings_page = SettingsPage(
            auto_update=bool(self._settings.value("auto_check_update", True, type=bool)),
            update_freq=str(self._settings.value("update_frequency", DEFAULT_UPDATE_FREQ) or DEFAULT_UPDATE_FREQ),
            use_mirror=bool(self._settings.value("use_github_mirror", self._is_zh_cn_system, type=bool)),
            mirror_url=str(self._settings.value("github_mirror_url", DEFAULT_MIRRORS[0]) or DEFAULT_MIRRORS[0]),
            start_minimized=bool(self._settings.value("start_minimized", True, type=bool)),
            minimize_to_tray=bool(self._settings.value("minimize_to_tray", True, type=bool)),
            cli_path=clean_executable_input(str(self._settings.value("cli_path", "lecoo-ctrl") or "lecoo-ctrl")),
            refresh_battery=self._page_refresh_intervals["battery"],
            refresh_thermal=self._page_refresh_intervals["thermal"],
            refresh_lighting=self._page_refresh_intervals["lighting"],
        )
        self.terminal_page = TerminalPage()

        self.pages = QStackedWidget()
        self.pages.addWidget(wrap_in_scroll(self.battery_page))
        self.pages.addWidget(wrap_in_scroll(self.thermal_page))
        self.pages.addWidget(wrap_in_scroll(self.lighting_page))
        self._settings_scroll = wrap_in_scroll(self.settings_page)
        self.pages.addWidget(self._settings_scroll)
        self.pages.addWidget(self.terminal_page)
        right_col.addWidget(self.pages, 1)

        right_col.addWidget(self._build_status_bar())
        outer.addLayout(right_col, 1)

    def _connect_page_signals(self) -> None:
        self.battery_page.refresh_requested.connect(self._hw_ctrl.refresh_battery)
        self.battery_page.charge_mode_selected.connect(self._hw_ctrl.set_charge_mode)
        self.battery_page.power_auto_toggled.connect(self._on_power_auto_toggled)
        self.battery_page.power_auto_rule_changed.connect(self._on_power_auto_rule_changed)
        self.battery_page.power_auto_recheck_lock_requested.connect(
            lambda: self._hw_ctrl.refresh_power_lock_state(force=True)
        )

        self.thermal_page.refresh_requested.connect(self._hw_ctrl.refresh_thermals)
        self.thermal_page.recheck_lock_requested.connect(
            lambda: self._hw_ctrl.refresh_power_lock_state(force=True)
        )
        self.thermal_page.power_mode_selected.connect(self._hw_ctrl.set_power_mode)
        self.thermal_page.locked_power_clicked.connect(
            lambda: self.status_msg.setText(self._t("msg_power_locked"))
        )
        self.thermal_page.fan_command_requested.connect(self._hw_ctrl.on_fan_row_command)
        self.thermal_page.restore_all_fans_requested.connect(
            lambda: self._hw_ctrl.restore_all_fans_auto("user")
        )

        self.lighting_page.kbd_refresh_requested.connect(self._hw_ctrl.refresh_kbd)
        self.lighting_page.kbd_preset_selected.connect(self._hw_ctrl.set_kbd_preset)
        self.lighting_page.led_preset_selected.connect(self._hw_ctrl.set_led_preset)
        self.lighting_page.led_breath_applied.connect(self._hw_ctrl.apply_led_breath)
        self.lighting_page.led_flash_previewed.connect(self._hw_ctrl.preview_led_flash)
        self.lighting_page.unlock_advanced_requested.connect(self._on_jump_unlock_advanced)

        self.settings_page.language_selected.connect(self._apply_language)
        self.settings_page.check_update_requested.connect(lambda: self._upd_ctrl.start_update_check(silent=False))
        self.settings_page.download_or_cancel_requested.connect(self._upd_ctrl.on_download_or_cancel)
        self.settings_page.install_downloaded_requested.connect(self._upd_ctrl.on_install_local_clicked)
        self.settings_page.uninstall_kernel_requested.connect(self._upd_ctrl.on_uninstall_kernel_clicked)
        self.settings_page.reveal_downloaded_requested.connect(self._upd_ctrl.reveal_kernel_repo_dir)
        self.settings_page.open_release_page_requested.connect(self._upd_ctrl.open_release_page)
        self.settings_page.auto_update_toggled.connect(
            lambda checked: self._save_setting("auto_check_update", checked)
        )
        self.settings_page.update_freq_changed.connect(
            lambda fkey: self._save_setting("update_frequency", fkey)
        )
        self.settings_page.mirror_toggled.connect(
            lambda checked: self._save_setting("use_github_mirror", checked)
        )
        self.settings_page.mirror_url_changed.connect(
            lambda url: self._save_setting("github_mirror_url", url)
        )
        self.settings_page.autostart_toggled.connect(self._priv_ctrl.on_toggle_autostart)
        self.settings_page.start_minimized_toggled.connect(self._priv_ctrl.on_start_minimized_toggled)
        self.settings_page.minimize_to_tray_toggled.connect(
            lambda checked: self._save_setting("minimize_to_tray", checked)
        )
        self.settings_page.page_refresh_interval_changed.connect(self._on_page_refresh_interval_changed)
        self.settings_page.cli_path_edited.connect(self._on_cli_path_edited)
        self.settings_page.browse_cli_requested.connect(self._on_browse_cli_clicked)
        self.settings_page.redetect_cli_requested.connect(self._on_redetect_clicked)

        self.terminal_page.advanced_toggle_requested.connect(self._on_advanced_toggle_requested)
        self.terminal_page.keepalive_toggle_requested.connect(self._on_keepalive_toggle_requested)
        self.terminal_page.command_submitted.connect(self._on_run_terminal_command)
        self.terminal_page.copy_log_requested.connect(self._copy_terminal_log)
        self.terminal_page.export_log_requested.connect(self._export_diagnostic_log)
        self.terminal_page.external_terminal_requested.connect(self._open_external_terminal)
        self.terminal_page.restore_telemetry_requested.connect(self._on_restore_telemetry_clicked)
        self.terminal_page.dry_run_toggled.connect(self._on_dry_run_toggled)
        self.terminal_page.locked_item_clicked.connect(
            lambda: self.status_msg.setText(self._t("term_input_locked"))
        )

    def _build_missing_cli_banner(self) -> QFrame:
        self.missing_cli_banner = QFrame()
        self.missing_cli_banner.setObjectName("missingCliBanner")

        h = QHBoxLayout(self.missing_cli_banner)
        h.setContentsMargins(24, 11, 24, 11)
        h.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.missing_cli_title_lbl = QLabel("")
        self.missing_cli_title_lbl.setProperty("missingTitle", True)
        self.missing_cli_desc_lbl = QLabel("")
        self.missing_cli_desc_lbl.setProperty("missingDesc", True)
        self.missing_cli_desc_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.missing_cli_desc_lbl.setWordWrap(True)
        text_col.addWidget(self.missing_cli_title_lbl)
        text_col.addWidget(self.missing_cli_desc_lbl)

        self.btn_oneclick_install = QPushButton("")
        self.btn_oneclick_install.setProperty("primary", True)
        self.btn_oneclick_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_oneclick_install.clicked.connect(self._upd_ctrl.on_oneclick_install_clicked)

        self.btn_manual_locate = QPushButton("")
        self.btn_manual_locate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manual_locate.clicked.connect(self._on_browse_cli_clicked)

        h.addLayout(text_col, 1)
        h.addWidget(self.btn_oneclick_install)
        h.addWidget(self.btn_manual_locate)
        self.missing_cli_banner.setVisible(False)
        return self.missing_cli_banner

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 56, 16, 16)
        layout.setSpacing(6)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(3)
        brand_title = QLabel("LECOO")
        brand_title.setObjectName("brandTitle")
        brand_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.brand_sub = QLabel("EC Utility")
        self.brand_sub.setObjectName("brandSub")
        self.brand_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        ver_str = APP_VERSION if str(APP_VERSION).startswith("v") else f"v{APP_VERSION}"
        self.brand_gui_ver = QLabel(f"GUI · {ver_str}")
        self.brand_gui_ver.setObjectName("brandSub")
        self.brand_gui_ver.setAlignment(Qt.AlignmentFlag.AlignCenter)

        brand_box.setSpacing(1)
        brand_box.addWidget(brand_title)
        brand_box.addSpacing(3)
        brand_box.addWidget(self.brand_sub)
        brand_box.addWidget(self.brand_gui_ver)
        layout.addLayout(brand_box)
        layout.addSpacing(10)

        divider = QFrame()
        divider.setObjectName("brandDivider")
        layout.addWidget(divider)
        layout.addSpacing(6)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        nav_items = [
            ("nav_battery", "battery", 0),
            ("nav_thermal", "thermal", 1),
            ("nav_lighting", "lighting", 2),
            ("nav_settings", "settings", 3),
            ("nav_terminal", "terminal", 4),
        ]
        self.nav_settings_btn: QPushButton | None = None
        for nav_key, icon_kind, idx in nav_items:
            btn = QPushButton("")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("navBtn", True)
            btn.setIconSize(QSize(16, 16))
            if idx == 0:
                btn.setChecked(True)
            if idx == 3:
                self.nav_settings_btn = btn
            btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
            self.nav_group.addButton(btn, idx)
            self._nav_buttons.append((btn, icon_kind, nav_key))
            layout.addWidget(btn)

        layout.addStretch()

        switch_frame = QFrame()
        switch_frame.setProperty("segmentBar", True)
        switch_h = QHBoxLayout(switch_frame)
        switch_h.setContentsMargins(2, 2, 2, 2)
        switch_h.setSpacing(2)

        self.theme_group = QButtonGroup(self)
        self.theme_group.setExclusive(True)

        self.btn_theme_auto = QPushButton("")
        self.btn_theme_auto.setCheckable(True)
        self.btn_theme_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_auto.setProperty("segmentBtn", True)
        self.btn_theme_auto.setIconSize(QSize(14, 14))
        self.btn_theme_auto.clicked.connect(lambda: self._apply_theme("auto"))

        self.btn_theme_dark = QPushButton("")
        self.btn_theme_dark.setCheckable(True)
        self.btn_theme_dark.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_dark.setProperty("segmentBtn", True)
        self.btn_theme_dark.setIconSize(QSize(14, 14))
        self.btn_theme_dark.clicked.connect(lambda: self._apply_theme("dark"))

        self.btn_theme_light = QPushButton("")
        self.btn_theme_light.setCheckable(True)
        self.btn_theme_light.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_light.setProperty("segmentBtn", True)
        self.btn_theme_light.setIconSize(QSize(14, 14))
        self.btn_theme_light.clicked.connect(lambda: self._apply_theme("light"))

        self.theme_group.addButton(self.btn_theme_auto)
        self.theme_group.addButton(self.btn_theme_dark)
        self.theme_group.addButton(self.btn_theme_light)
        switch_h.addWidget(self.btn_theme_auto, 1)
        switch_h.addWidget(self.btn_theme_dark, 1)
        switch_h.addWidget(self.btn_theme_light, 1)
        layout.addWidget(switch_frame)
        layout.addSpacing(8)

        self.env_pill = QPushButton("")
        self.env_pill.setObjectName("statusPill")
        self.env_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.env_pill.clicked.connect(self._on_env_pill_clicked)
        layout.addWidget(self.env_pill)

        return sidebar

    def _build_status_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusBarFrame")
        bar.setFixedHeight(36)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)

        self.status_msg = QLabel(self._t("status_ready"))
        self.status_msg.setProperty("muted", True)
        self.busy_indicator = QLabel("")

        layout.addWidget(self.status_msg, 1)
        layout.addWidget(self.busy_indicator)
        return bar

    def _switch_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        if 0 <= index < len(self._nav_buttons):
            self._nav_buttons[index][0].setChecked(True)
        self._refresh_nav_icons()
        if index == 0:
            self._hw_ctrl.refresh_power_lock_state(force=True)
        elif index == 3:
            self._upd_ctrl.refresh_local_repo_ui()
            self._priv_ctrl.refresh(force=True)
        self._update_live_timer_state(trigger_now=True, force_full_sync=True)

    # ==================== 高级模式：安全确认 + 页内锁定 + 15 分钟自动退出 ====================

    def _on_jump_unlock_advanced(self) -> None:
        self._switch_page(4)
        if not self._advanced_mode:
            self._on_advanced_toggle_requested(True)

    def _on_advanced_toggle_requested(self, desired: bool) -> None:
        if desired and not self._advanced_mode:
            confirmed, _ = ModernDialog(
                parent=self,
                title=self._t("dlg_adv_title"),
                is_dark=self._theme.is_dark,
                font_family=self._font_family,
                confirm_text=self._t("dlg_confirm"),
                cancel_text=self._t("dlg_cancel"),
                danger=True,
                sections=[
                    ("tile", self._t("dlg_adv_unlock_title"), self._t("dlg_adv_unlock_body")),
                    ("warn", self._t("dlg_adv_warn_title"), self._t("dlg_adv_warn_body")),
                ],
                footer_note=self._t("dlg_adv_footer"),
            ).run()
            if not confirmed:
                self.terminal_page.set_advanced_mode(False)
                return
            self._set_advanced_mode(True, reason="user")
        elif not desired and self._advanced_mode:
            self._set_advanced_mode(False, reason="user")

    def _on_keepalive_toggle_requested(self, desired: bool) -> None:
        if not self._advanced_mode:
            self._adv_keepalive = False
            self.terminal_page.set_advanced_mode(False)
            return

        if desired and not self._adv_keepalive:
            confirmed, _ = ModernDialog(
                parent=self,
                title=self._t("dlg_keepalive_title"),
                message=self._t("dlg_keepalive_lead"),
                is_dark=self._theme.is_dark,
                font_family=self._font_family,
                confirm_text=self._t("dlg_confirm"),
                cancel_text=self._t("dlg_cancel"),
                danger=True,
                sections=[
                    ("warn", self._t("dlg_keepalive_sec1_title"), self._t("dlg_keepalive_sec1_body")),
                    ("tile", self._t("dlg_keepalive_sec2_title"), self._t("dlg_keepalive_sec2_body")),
                ],
            ).run()
            if not confirmed:
                self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=False)
                return
            self._adv_keepalive = True
            self._adv_idle_timer.stop()
            self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=True)
            self.status_msg.setText(self._t("msg_keepalive_on"))
        elif not desired and self._adv_keepalive:
            self._adv_keepalive = False
            self._adv_remaining_min = ADVANCED_IDLE_TIMEOUT_MIN
            self._adv_idle_timer.start()
            self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=False)
            self.status_msg.setText(self._t("msg_keepalive_off"))

    def _set_advanced_mode(self, enabled: bool, reason: str = "user") -> None:
        self._advanced_mode = enabled
        if enabled:
            self._adv_keepalive = False
            self._adv_remaining_min = ADVANCED_IDLE_TIMEOUT_MIN
            self._adv_idle_timer.start()
            self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=False)
            self.lighting_page.set_advanced_mode(True)
            if reason == "user":
                self.status_msg.setText(self._t("msg_adv_enabled"))
        else:
            self._adv_keepalive = False
            self._adv_idle_timer.stop()
            self.terminal_page.set_advanced_mode(False, keepalive=False)
            self.lighting_page.set_advanced_mode(False)

            if not self._cli_debug_dry_run and self._dry_run:
                self._exit_dry_run_and_resync(silent_msg=True)

            if reason == "autolock":
                self.status_msg.setText(self._t("msg_adv_autolocked"))
            elif reason == "user":
                self.status_msg.setText(self._t("msg_adv_disabled"))

    def _touch_advanced_activity(self) -> None:
        if not self._advanced_mode or self._adv_keepalive:
            return
        self._adv_remaining_min = ADVANCED_IDLE_TIMEOUT_MIN
        self._adv_idle_timer.start()
        self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=False)

    def _on_advanced_idle_tick(self) -> None:
        if not self._advanced_mode or self._adv_keepalive:
            self._adv_idle_timer.stop()
            return
        self._adv_remaining_min -= 1
        if self._adv_remaining_min <= 0:
            self._set_advanced_mode(False, reason="autolock")
        else:
            self.terminal_page.set_advanced_mode(True, self._adv_remaining_min, keepalive=False)

    # ==================== 窗口事件、单实例唤醒、电源/主题广播与按页轮询 ====================

    def _ensure_frameless_win32(self) -> None:
        if sys.platform != "win32" or self._frameless_initialized:
            return
        self._frameless_initialized = True
        hwnd = int(self.winId())
        apply_windows_frameless_frame(hwnd)
        apply_windows_border_color(hwnd, self._theme.border)

    def _toggle_maximize_restore(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _is_titlebar_drag_pos(self, lx: int, ly: int) -> bool:
        if lx < 0 or ly < 0:
            return False
        pt = QPoint(lx, ly)
        tb_pos = self.title_bar.mapFrom(self, pt)
        if self.title_bar.rect().contains(tb_pos):
            return self.title_bar.is_drag_point(tb_pos)
        if lx < 224 and ly < 56:
            child = self.childAt(pt)
            return not isinstance(child, QPushButton)
        return False

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = _WIN_MSG.from_address(int(message))
                if msg.message == WM_GETOBJECT:
                    return True, 0

                if msg.message == WM_NCCALCSIZE and msg.wParam:
                    params = _NCCALCSIZE_PARAMS.from_address(int(msg.lParam))
                    hwnd = int(msg.hwnd)
                    user32 = ctypes.windll.user32
                    if user32.IsZoomed(hwnd):
                        dpi = 96
                        try:
                            dpi = user32.GetDpiForWindow(hwnd) or 96
                        except Exception:
                            pass
                        try:
                            fx = user32.GetSystemMetricsForDpi(32, dpi) + user32.GetSystemMetricsForDpi(92, dpi)
                            fy = user32.GetSystemMetricsForDpi(33, dpi) + user32.GetSystemMetricsForDpi(92, dpi)
                        except Exception:
                            fx = user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92)
                            fy = user32.GetSystemMetrics(33) + user32.GetSystemMetrics(92)
                        params.rgrc[0].left += fx
                        params.rgrc[0].right -= fx
                        params.rgrc[0].top += fy
                        params.rgrc[0].bottom -= fy
                    return True, 0

                if msg.message == WM_NCHITTEST:
                    hwnd = int(msg.hwnd)
                    x = ctypes.c_short(int(msg.lParam) & 0xFFFF).value
                    y = ctypes.c_short((int(msg.lParam) >> 16) & 0xFFFF).value
                    user32 = ctypes.windll.user32
                    dpr = self.devicePixelRatioF() or 1.0
                    if not user32.IsZoomed(hwnd):
                        rect = _WIN_RECT()
                        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                            bw = max(6, int(round(6 * dpr)))
                            left = x < rect.left + bw
                            right = x >= rect.right - bw
                            top = y < rect.top + bw
                            bottom = y >= rect.bottom - bw
                            if top and left:
                                return True, 13
                            if top and right:
                                return True, 14
                            if bottom and left:
                                return True, 16
                            if bottom and right:
                                return True, 17
                            if left:
                                return True, 10
                            if right:
                                return True, 11
                            if top:
                                return True, 12
                            if bottom:
                                return True, 15

                    origin = wintypes.POINT(0, 0)
                    if user32.ClientToScreen(hwnd, ctypes.byref(origin)):
                        lx = int((x - origin.x) / dpr)
                        ly = int((y - origin.y) / dpr)
                        if self._is_titlebar_drag_pos(lx, ly):
                            return True, 2
                    return False, 0

                if self._wake_msg_id and msg.message == self._wake_msg_id:
                    QTimer.singleShot(0, self._restore_from_tray)
                    return True, 0
                if msg.message == WM_POWERBROADCAST:
                    wparam = int(msg.wParam)
                    if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                        QTimer.singleShot(0, self._hw_ctrl.schedule_power_resume_sync)
                    elif wparam == PBT_APMPOWERSTATUSCHANGE:
                        QTimer.singleShot(0, self._hw_ctrl.schedule_power_status_check)
                elif msg.message == WM_SETTINGCHANGE:
                    should_refresh = not msg.lParam
                    if not should_refresh:
                        try:
                            param = ctypes.wstring_at(int(msg.lParam))
                            should_refresh = param in (
                                "ImmersiveColorSet",
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                            )
                        except Exception:
                            should_refresh = True
                    if should_refresh:
                        QTimer.singleShot(0, self._system_theme_timer.start)
                elif msg.message == WM_THEMECHANGED:
                    QTimer.singleShot(0, self._system_theme_timer.start)
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        hwnd = int(self.winId())
        self._ensure_frameless_win32()
        if not self._initial_geom_applied:
            self._initial_geom_applied = True
            self._apply_win32_initial_geometry()
            QTimer.singleShot(0, self._apply_win32_initial_geometry)
        apply_windows_border_color(hwnd, self._theme.border)
        allow_windows_wake_message(hwnd, self._wake_msg_id)
        if (
            self._needs_full_initial_sync
            and self._cli_found
            and not self._dry_run
            and not self._upd_ctrl.awaiting_daemon_ready
        ):
            self._needs_full_initial_sync = False
            self._hw_ctrl.refresh_thermals()
            self._exec(["kbd"], tag="kbd_probe", silent=True)
        self._update_live_timer_state(trigger_now=True, force_full_sync=True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._live_timer.stop()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.title_bar.set_maximized(self.isMaximized())
            self._update_live_timer_state(trigger_now=not self.isMinimized(), force_full_sync=True)
        elif event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._hw_ctrl.refresh_power_lock_state(force=True)
            if self.pages.currentIndex() == 3:
                self._upd_ctrl.refresh_local_repo_ui()
                self._priv_ctrl.refresh(force=False)
            self._hw_ctrl.sync_active_page_silent(force_full=True)
            self._upd_ctrl.maybe_auto_check(is_startup=False)

    def closeEvent(self, event) -> None:
        if self._is_kernel_op_running() or self._quitting_after_fan_restore:
            event.ignore()
            return

        if not self.isMaximized() and not self.isMinimized():
            self._save_setting("win_width", self.width())
            self._save_setting("win_height", self.height())
            self._save_setting("win_geom_v2", True)

        if (
            not self._force_quit
            and self.settings_page.minimize_to_tray_cb.isChecked()
            and QSystemTrayIcon.isSystemTrayAvailable()
        ):
            event.ignore()
            self._hide_to_tray()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray_icon.showMessage(
                    self._t("app_title"),
                    self._t("tray_minimized_msg"),
                    QSystemTrayIcon.MessageIcon.NoIcon,
                    2500,
                )
            return

        # 真正退出程序前：若仍有真实硬件低速手动风扇（退出后看门狗也会停止），弹安全确认
        if not self._skip_low_fan_quit_check and not self._dry_run and self._cli_found:
            low_fans = self._hw_ctrl.has_real_low_speed_fans()
            if low_fans:
                summary = ", ".join(
                    f"{t.upper()} PWM {pwm} ({round(pwm * 100 / 255)}%)"
                    for t, pwm in low_fans
                )
                choice, _ = ModernDialog(
                    parent=self,
                    title=self._t("dlg_quit_low_fan_title"),
                    message=self._t("dlg_quit_low_fan_msg", summary=summary),
                    is_dark=self._theme.is_dark,
                    font_family=self._font_family,
                    confirm_text=self._t("btn_restore_and_quit"),
                    extra_text=self._t("btn_quit_anyway"),
                    cancel_text=self._t("dlg_cancel"),
                    danger=True,
                ).run_choice()
                if choice == "cancel":
                    self._force_quit = False
                    event.ignore()
                    return
                if choice == "confirm":
                    event.ignore()
                    self._quitting_after_fan_restore = True
                    self.status_msg.setText(self._t("msg_fan_restoring_before_quit"))
                    self._hw_ctrl.restore_all_fans_auto(reason="quit")
                    QTimer.singleShot(4500, self._finalize_quit_after_fan_restore)
                    return

        self._live_timer.stop()
        self._adv_idle_timer.stop()
        self._system_theme_timer.stop()
        self._stop_background_workers()
        self.tray_icon.hide()
        event.accept()
        QApplication.quit()

    def _finalize_quit_after_fan_restore(self) -> None:
        if not self._quitting_after_fan_restore:
            return
        self._quitting_after_fan_restore = False
        self._skip_low_fan_quit_check = True
        self._force_quit = True
        self.close()

    def _stop_background_workers(self) -> None:
        self.runner.shutdown()
        self._hw_ctrl.shutdown()
        self._priv_ctrl.shutdown()
        self._upd_ctrl.shutdown()

    def _current_page_refresh_interval(self) -> int:
        page_key = _PAGE_REFRESH_KEYS.get(self.pages.currentIndex())
        if not page_key:
            return 0
        return self._page_refresh_intervals.get(page_key, 0)

    def _on_page_refresh_interval_changed(self, page_key: str, seconds: int) -> None:
        if page_key not in self._page_refresh_intervals:
            return
        sec = max(0, min(300, int(seconds)))
        self._page_refresh_intervals[page_key] = sec
        self._save_setting(f"refresh_interval_{page_key}", sec)

        page_name = self._t(f"refresh_{page_key}_lbl")
        if sec <= 0:
            self.status_msg.setText(self._t("msg_page_interval_off", page=page_name))
        else:
            self.status_msg.setText(self._t("msg_page_interval_set", page=page_name, sec=sec))

        self._update_live_timer_state(trigger_now=False)

    def _update_live_timer_state(self, trigger_now: bool = False, force_full_sync: bool = False) -> None:
        can_sync = (
            self.isVisible()
            and not self.isMinimized()
            and self._cli_found
            and not self._dry_run
            and not self._upd_ctrl.awaiting_daemon_ready
            and not self._is_kernel_op_running()
        )
        if not can_sync:
            self._live_timer.stop()
            return

        if trigger_now:
            self._hw_ctrl.sync_active_page_silent(force_full=force_full_sync)

        interval_sec = self._current_page_refresh_interval()
        if interval_sec > 0:
            target_ms = interval_sec * 1000
            if self._live_timer.interval() != target_ms or not self._live_timer.isActive():
                self._live_timer.setInterval(target_ms)
                self._live_timer.start()
        else:
            self._live_timer.stop()

    def _on_live_refresh_tick(self) -> None:
        if (
            not self.isVisible()
            or self.isMinimized()
            or self._dry_run
            or not self._cli_found
            or self._upd_ctrl.awaiting_daemon_ready
            or self._is_kernel_op_running()
            or self._current_page_refresh_interval() <= 0
        ):
            self._live_timer.stop()
            return
        if self.runner.is_busy:
            return
        self._hw_ctrl.sync_active_page_silent(force_full=False)

    # ==================== 统一平滑弹窗 ====================

    def _show_info(self, title: str, message: str) -> None:
        ModernDialog(
            parent=self,
            title=title,
            message=message,
            is_dark=self._theme.is_dark,
            font_family=self._font_family,
            confirm_text=self._t("dlg_ok"),
        ).run()

    def _show_confirm(
        self,
        title: str,
        message: str,
        danger: bool = False,
    ) -> tuple[bool, bool]:
        dlg = ModernDialog(
            parent=self,
            title=title,
            message=message,
            is_dark=self._theme.is_dark,
            font_family=self._font_family,
            confirm_text=self._t("dlg_confirm"),
            cancel_text=self._t("dlg_cancel"),
            danger=danger,
        )
        return dlg.run()

    # ==================== 主题与语言热切换 ====================

    def _on_system_theme_changed(self) -> None:
        if self._force_quit:
            return
        self._refresh_tray_icon_for_taskbar_theme()
        # 仅当用户选择「自动」时才跟随系统切换主界面；手动选「深色」或「浅色」则保持锁定
        if self._theme_mode == "auto":
            target = self._resolve_palette("auto")
            if target.name != self._theme.name:
                self._apply_theme("auto", save=False)

    def _apply_theme(self, theme_mode: str, save: bool = True) -> None:
        self._theme_mode = theme_mode if theme_mode in ("auto", "dark", "light") else "dark"
        new_palette = self._resolve_palette(self._theme_mode)
        palette_changed = (not self._theme_initialized) or (new_palette.name != self._theme.name)
        self._theme = new_palette
        self._theme_initialized = True
        if save:
            self._save_setting("theme", self._theme_mode)

        for btn, mode in (
            (self.btn_theme_auto, "auto"),
            (self.btn_theme_dark, "dark"),
            (self.btn_theme_light, "light"),
        ):
            btn.blockSignals(True)
            btn.setChecked(self._theme_mode == mode)
            btn.blockSignals(False)

        if not palette_changed:
            self._refresh_nav_icons()
            return

        self.setUpdatesEnabled(False)
        try:
            ModernComboBox.set_theme(self._theme)
            app = QApplication.instance()
            if isinstance(app, QApplication):
                app.setStyleSheet(build_stylesheet(self._theme, self._font_family))

            self.battery_page.apply_theme(self._theme, self._font_family)
            self.thermal_page.refresh_rich_texts(self._theme)
            self.lighting_page.refresh_rich_texts(self._theme)
            self.terminal_page.refresh_rich_texts(self._theme)
            self.missing_cli_desc_lbl.setText(
                self._t("missing_cli_desc", em=self._theme.text_primary, warn=self._theme.warn_soft_text)
            )

            self.title_bar.apply_theme(self._theme)
            self._refresh_nav_icons()
            self._update_env_pill()
            self._update_busy_indicator()
            self._priv_ctrl.apply_ui()

            if self.isVisible():
                apply_windows_border_color(int(self.winId()), self._theme.border)
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _apply_language(self, lang: str, save: bool = True) -> None:
        self._lang = lang if lang in SUPPORTED_LANGUAGES else "zh"
        self.runner.lang = self._lang
        if save:
            self._save_setting("language", self._lang)

        self.setWindowTitle(self._t("app_title"))

        self.missing_cli_title_lbl.setText(self._t("missing_cli_title"))
        self.missing_cli_desc_lbl.setText(
            self._t("missing_cli_desc", em=self._theme.text_primary, warn=self._theme.warn_soft_text)
        )
        self.btn_oneclick_install.setText(self._t("btn_oneclick_install"))
        self.btn_manual_locate.setText(self._t("btn_manual_locate"))

        for btn, _kind, nav_key in self._nav_buttons:
            if nav_key == "nav_settings" and self._upd_ctrl.has_new_release:
                btn.setText(self._t("nav_settings_new"))
            else:
                btn.setText(self._t(nav_key))

        self.btn_theme_auto.setText(self._t("theme_auto"))
        self.btn_theme_auto.setToolTip(self._t("theme_auto_tip"))
        self.btn_theme_dark.setText(self._t("theme_dark"))
        self.btn_theme_dark.setToolTip(self._t("theme_dark_tip"))
        self.btn_theme_light.setText(self._t("theme_light"))
        self.btn_theme_light.setToolTip(self._t("theme_light_tip"))

        self.act_tray_show.setText(self._t("tray_show"))
        self.tray_charge_menu.setTitle(self._t("tray_charge_menu"))
        for mode, act in self._tray_charge_actions.items():
            title = self._t(f"charge_{mode}_title")
            badge = self._t(f"charge_{mode}_badge")
            act.setText(f"{title} ({badge})" if "%" in badge else title)
        self.act_tray_restore_fans.setText(self._t("tray_restore_fans"))
        self.act_tray_refresh.setText(self._t("tray_refresh"))
        self.tray_autostart_action.setText(self._t("tray_autostart"))
        self.act_tray_quit.setText(self._t("tray_quit"))

        self.battery_page.apply_language(self._lang, self._theme)
        self.thermal_page.apply_language(self._lang, self._theme)
        self.lighting_page.apply_language(self._lang, self._theme)
        self.settings_page.apply_language(self._lang, has_release=self._upd_ctrl.has_latest_release)
        self.terminal_page.apply_language(self._lang, self._theme)

        self._upd_ctrl.refresh_version_labels()
        self._upd_ctrl.refresh_update_status_ui()
        self._upd_ctrl.refresh_local_repo_ui()
        self._priv_ctrl.apply_ui()
        self._update_env_pill()
        self._update_busy_indicator()
        self._update_tray_tooltip()

    def _get_cached_nav_icon(self, kind: str, color_hex: str) -> QIcon:
        key = (kind, color_hex)
        icon = self._nav_icon_cache.get(key)
        if icon is None:
            icon = create_nav_icon(kind, color_hex)
            self._nav_icon_cache[key] = icon
        return icon

    def _refresh_nav_icons(self) -> None:
        for btn, kind, _key in self._nav_buttons:
            color = self._theme.nav_icon_active if btn.isChecked() else self._theme.nav_icon_normal
            btn.setIcon(self._get_cached_nav_icon(kind, color))

        auto_color = self._theme.text_primary if self._theme_mode == "auto" else self._theme.text_muted
        dark_color = self._theme.text_primary if self._theme_mode == "dark" else self._theme.text_muted
        light_color = self._theme.text_primary if self._theme_mode == "light" else self._theme.text_muted
        self.btn_theme_auto.setIcon(self._get_cached_nav_icon("theme_auto", auto_color))
        self.btn_theme_dark.setIcon(self._get_cached_nav_icon("moon", dark_color))
        self.btn_theme_light.setIcon(self._get_cached_nav_icon("sun", light_color))

    # ==================== 系统托盘 ====================

    def _setup_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self._tray_icon_img, self)
        self.tray_icon.setToolTip(self._t("app_title"))

        menu_font = make_smooth_font(self._font_family, 9.5)
        self.tray_menu = QMenu(self)
        self.tray_menu.setFont(menu_font)
        self.tray_menu.aboutToShow.connect(self._on_system_theme_changed)

        self.act_tray_show = QAction("", self)
        self.act_tray_show.triggered.connect(self._restore_from_tray)
        self.tray_menu.addAction(self.act_tray_show)
        self.tray_menu.addSeparator()

        self.tray_charge_menu = self.tray_menu.addMenu("")
        self.tray_charge_menu.setFont(menu_font)
        tray_charge_group = QActionGroup(self)
        tray_charge_group.setExclusive(True)
        for mode in ("desk", "lifespan", "balanced", "high", "full"):
            act = QAction("", self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, m=mode: self._hw_ctrl.set_charge_mode(m))
            tray_charge_group.addAction(act)
            self.tray_charge_menu.addAction(act)
            self._tray_charge_actions[mode] = act

        self.act_tray_restore_fans = QAction("", self)
        self.act_tray_restore_fans.triggered.connect(
            lambda _=False: self._hw_ctrl.restore_all_fans_auto("user")
        )
        self.tray_menu.addAction(self.act_tray_restore_fans)

        self.act_tray_refresh = QAction("", self)
        self.act_tray_refresh.triggered.connect(self._refresh_all)
        self.tray_menu.addAction(self.act_tray_refresh)

        self.tray_autostart_action = QAction("", self)
        self.tray_autostart_action.setCheckable(True)
        self.tray_autostart_action.triggered.connect(self._priv_ctrl.on_toggle_autostart)
        self.tray_menu.addAction(self.tray_autostart_action)

        self.tray_menu.addSeparator()

        self.act_tray_quit = QAction("", self)
        self.act_tray_quit.triggered.connect(self._quit_app)
        self.tray_menu.addAction(self.act_tray_quit)

        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _refresh_tray_icon_for_taskbar_theme(self) -> None:
        if self._force_quit or not hasattr(self, "tray_icon"):
            return
        is_light = _is_windows_light_taskbar()
        if is_light == self._tray_light_taskbar:
            return
        self._tray_light_taskbar = is_light
        self._tray_icon_img = create_tray_icon(light_taskbar=is_light)
        self.tray_icon.setIcon(self._tray_icon_img)

    def _hide_to_tray(self) -> None:
        self._was_maximized_before_hide = self.isMaximized()
        if self._advanced_mode and not self._adv_keepalive:
            self._set_advanced_mode(False, reason="tray")
        self.hide()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() and not self.isMinimized():
                self._hide_to_tray()
            else:
                self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        should_maximize = self._was_maximized_before_hide or bool(
            self.windowState() & Qt.WindowState.WindowMaximized
        )
        self._was_maximized_before_hide = False
        if should_maximize:
            self.showMaximized()
        elif self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        if self._is_kernel_op_running() or self._quitting_after_fan_restore:
            self._restore_from_tray()
            return
        self._force_quit = True
        self.close()

    def _update_tray_tooltip(self, mode: str | None = None) -> None:
        active_mode = mode or self.battery_page.current_charge_mode
        parts = [self._t("app_title")]
        if self.battery_page.battery_percent is not None:
            parts.append(f"{self.battery_page.battery_percent}%")
        if active_mode:
            parts.append(self._t(f"charge_{active_mode}_title"))
        self.tray_icon.setToolTip(" · ".join(parts))

    # ==================== 终端工具、模拟模式隔离与诊断导出 ====================

    def _exit_dry_run_and_resync(self, silent_msg: bool = False) -> None:
        """退出模拟模式后，立刻把 UI 还原为真实硬件态并重新同步硬件读数。"""
        self._dry_run = False
        self.terminal_page.set_dry_run_checked(False)
        self.missing_cli_banner.setVisible(not self._cli_found)
        self._update_env_pill()
        self._hw_ctrl.restore_real_ui_after_dry_run()
        self._update_live_timer_state()
        self._hw_ctrl.update_thermal_guard_timer()
        if self._cli_found:
            if not silent_msg:
                self.status_msg.setText(self._t("msg_dry_run_exited_sync"))
            self._refresh_all()

    def _on_dry_run_toggled(self, checked: bool) -> None:
        if checked and not self._advanced_mode and not self._cli_debug_dry_run:
            self.terminal_page.set_dry_run_checked(False)
            return
        self._touch_advanced_activity()
        if checked:
            self._dry_run = True
            self.missing_cli_banner.setVisible(False)
            self._update_env_pill()
            self._update_live_timer_state()
            self._hw_ctrl.update_thermal_guard_timer()
        else:
            self._exit_dry_run_and_resync(silent_msg=False)

    def _copy_terminal_log(self) -> None:
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.terminal_page.get_log_text())
            self.status_msg.setText(self._t("msg_copied"))

    def _export_diagnostic_log(self) -> None:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        default_file = get_windows_desktop_dir() / f"lecoo-diagnostic-{ts}.txt"
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            self._t("dlg_export_log_title"),
            str(default_file),
            "Text Files (*.txt);;All Files (*)",
        )
        if not chosen:
            return

        local_ver = getattr(self._upd_ctrl, "_local_version", None) or "unknown"
        lines = [
            "=== Lecoo Control Center Diagnostic Report ===",
            f"Exported At             : {datetime.now().isoformat(sep=' ', timespec='seconds')}",
            f"GUI Version             : v{APP_VERSION}",
            f"OS                      : {platform.platform()}",
            f"Python                  : {sys.version.split()[0]} (frozen={getattr(sys, 'frozen', False)})",
            f"App Base Dir            : {get_app_base_dir()}",
            f"Language / Theme        : {self._lang} / {self._theme_mode} (active={self._theme.name})",
            f"Dry Run / Advanced Mode : {self._dry_run} / {self._advanced_mode} (keepalive={self._adv_keepalive})",
            f"Telemetry Disabled Flag : {self._telemetry_disabled}",
            f"Autostart Enabled       : {self._priv_ctrl.autostart_enabled}",
            f"Daemon Service Status   : {self._priv_ctrl.daemon_status}",
            f"CLI Configured / Found  : {self.runner.executable} -> {self.runner.resolved_path or 'NOT FOUND'}",
            f"Local Core Version      : {local_ver}",
            "",
            "--- Hardware Snapshot ---",
            *self._hw_ctrl.diagnostic_lines(),
            "",
            "--- Terminal & Execution Log ---",
            self.terminal_page.get_log_text() or "(empty)",
            "",
        ]
        try:
            Path(chosen).write_text("\n".join(lines), encoding="utf-8-sig")
            self.status_msg.setText(self._t("msg_log_exported", path=chosen))
        except OSError as e:
            self._show_info(
                self._t("dlg_export_log_title"),
                self._t("err_export_log_failed", detail=str(e)),
            )

    def _open_external_terminal(self) -> None:
        if not self._advanced_mode:
            return
        self._touch_advanced_activity()

        cli = self.runner.resolved_path or clean_executable_input(self.settings_page.cli_edit.text())
        if sys.platform == "win32":
            cli_part = f'"{cli}"' if " " in cli else cli
            cli_file = Path(cli)
            work_dir = str(cli_file.parent) if cli_file.is_file() else None
            cmd_line = f'cmd.exe /s /k "title Lecoo Control Center Terminal & {cli_part} help"'
            try:
                subprocess.Popen(cmd_line, cwd=work_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)
                self.status_msg.setText(self._t("msg_ext_term_opened"))
            except Exception as e:
                self._show_info(
                    self._t("btn_ext_term"),
                    self._t("err_ext_term_failed", detail=str(e)),
                )
        else:
            self._show_info(self._t("btn_ext_term"), self._t("msg_ext_term_non_win"))

    def _on_run_terminal_command(self, raw_text: str) -> None:
        if not self._advanced_mode:
            return
        self._touch_advanced_activity()

        args, err_code, detail = parse_safe_cli_args(raw_text)
        if err_code == "empty":
            return
        if err_code == "shell_blocked":
            self._show_info(self._t("dlg_term_blocked_title"), self._t("dlg_term_shell_msg"))
            return
        if err_code == "syntax_error":
            self._show_info(self._t("dlg_term_blocked_title"), detail)
            return
        if err_code == "interactive_blocked":
            self._show_info(
                self._t("dlg_term_blocked_title"),
                self._t("dlg_term_interactive_msg", cmd=detail),
            )
            return

        danger_fan = detect_dangerous_fan_pwm(args)
        if danger_fan and not self._dry_run:
            target, pwm = danger_fan
            ok, _ = self._show_confirm(
                self._t("dlg_fan_warn_title"),
                self._t("dlg_fan_warn_msg", target=target, pwm=pwm, pct=round(pwm * 100 / 255)),
                danger=True,
            )
            if not ok:
                return

        self.terminal_page.clear_input_and_push_history(" ".join(args))
        self._exec(args, tag=self._hw_ctrl.classify_terminal_command_tag(args))

    # ==================== CLI 探测、彩蛋与命令派发 ====================

    def _on_browse_cli_clicked(self) -> None:
        filt = "lecoo-ctrl (lecoo-ctrl.exe);;Executable (*.exe);;All Files (*)" if sys.platform == "win32" else "All Files (*)"
        chosen, _ = QFileDialog.getOpenFileName(self, self._t("btn_manual_locate"), "", filt)
        if chosen:
            cleaned = clean_executable_input(chosen)
            self.settings_page.custom_cli_cb.blockSignals(True)
            self.settings_page.custom_cli_cb.setChecked(cleaned.lower() != "lecoo-ctrl")
            self.settings_page.custom_cli_cb.blockSignals(False)
            self.settings_page._sync_cli_custom_state()
            self.settings_page.cli_edit.setText(cleaned)
            self._save_setting("cli_path", cleaned)
            self._detect_environment(manual=True)
            if self._cli_found:
                self._refresh_all()

    def _on_cli_path_edited(self, raw_text: str) -> None:
        path = clean_executable_input(raw_text)
        self.settings_page.cli_edit.setText(path)
        self._save_setting("cli_path", path)
        self._detect_environment(manual=True)
        if self._cli_found:
            self._refresh_all()

    def _on_redetect_clicked(self) -> None:
        self._detect_environment(manual=True)
        if self._cli_found:
            self._refresh_all()

    def _detect_environment(self, manual: bool = False) -> None:
        raw_cli = clean_executable_input(self.settings_page.cli_edit.text())
        self.runner.executable = raw_cli
        found_path = self.runner.resolve_executable()

        if manual and not found_path and raw_cli.lower() != "lecoo-ctrl":
            self.runner.executable = "lecoo-ctrl"
            fallback_path = self.runner.resolve_executable()
            if fallback_path:
                found_path = fallback_path
                self.settings_page.cli_edit.setText("lecoo-ctrl")
                self._save_setting("cli_path", "lecoo-ctrl")

        self._cli_found = bool(found_path)
        if self.settings_page.custom_cli_cb.isChecked():
            self.settings_page.cli_edit.setToolTip(found_path or "")
        else:
            self.settings_page._sync_cli_custom_state()

        self.missing_cli_banner.setVisible((not self._cli_found) and (not self._dry_run))
        self._upd_ctrl.refresh_local_repo_ui()
        self._upd_ctrl.refresh_update_status_ui()
        self._update_env_pill()
        self._update_live_timer_state()
        self._hw_ctrl.update_thermal_guard_timer()

        if manual:
            if found_path:
                msg = self._t("msg_cli_detected", path=found_path)
            else:
                msg = self._t("msg_cli_not_found_manual")
            self.status_msg.setText(msg)

    def _on_env_pill_clicked(self) -> None:
        if self._dry_run:
            self._easter_egg_clicks = 0
            self._switch_page(4)
            return

        if self._cli_found:
            now = time.monotonic()
            if (now - self._easter_egg_last_mono) <= TELEMETRY_EASTER_EGG_WINDOW_SEC:
                self._easter_egg_clicks += 1
            else:
                self._easter_egg_clicks = 1
            self._easter_egg_last_mono = now

            if self._easter_egg_clicks >= TELEMETRY_EASTER_EGG_CLICKS:
                self._easter_egg_clicks = 0
                self.status_msg.setText(self._t("msg_telemetry_disabling"))
                self._exec(["daemon", "telemetry", "disable"], tag="telemetry_disable")
            return

        self._easter_egg_clicks = 0
        self._jump_to_cli_settings()

    def _jump_to_cli_settings(self) -> None:
        self._switch_page(3)
        QTimer.singleShot(40, self._scroll_and_pulse_cli_settings)

    def _scroll_and_pulse_cli_settings(self) -> None:
        if self.pages.currentIndex() != 3:
            return
        card = self.settings_page.cfg_card
        if self.settings_page.custom_cli_cb.isChecked():
            btn = self.settings_page.btn_browse_cli
        else:
            btn = self.settings_page.btn_detect

        self._settings_scroll.ensureWidgetVisible(card, 0, 36)
        self.settings_page.pulse_button(btn, self._theme.accent)

    def _update_env_pill(self) -> None:
        t = self._theme
        clickable = False
        tooltip = ""

        if self._dry_run:
            self.env_pill.setText(self._t("env_dry_run"))
            bg, bd, fg = t.warn_soft_bg, t.warn_soft_border, t.warn_soft_text
            clickable = True
            tooltip = self._t("env_tip_dry_run")
        elif self._cli_found:
            self.env_pill.setText(self._t("env_connected"))
            bg, bd, fg = t.eco_soft_bg, t.eco_soft_border, t.eco_soft_text
        else:
            self.env_pill.setText(self._t("env_not_found"))
            bg, bd, fg = t.danger_bg, t.danger_border, t.danger_text
            clickable = True
            tooltip = self._t("env_tip_not_found")

        if not (self._cli_found and not self._dry_run):
            self._easter_egg_clicks = 0

        self.env_pill.setCursor(
            Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor
        )
        self.env_pill.setToolTip(tooltip)

        hover_css = (
            f"#statusPill:hover {{ border-color: {fg}; }}"
            f"#statusPill:pressed {{ background-color: {bd}; }}"
            if clickable
            else f"#statusPill:hover, #statusPill:pressed {{ background-color: {bg}; border-color: {bd}; }}"
        )
        self.env_pill.setStyleSheet(
            f"#statusPill {{ background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            f"border-radius: 8px; padding: 5px 10px; font-size: 8.5pt; font-weight: 500; text-align: center; }}"
            f"{hover_css}"
        )

    def _update_busy_indicator(self) -> None:
        if self._is_busy:
            self.busy_indicator.setText(self._t("busy_running"))
            color = self._theme.accent
        else:
            self.busy_indicator.setText(self._t("busy_idle"))
            color = self._theme.eco
        self.busy_indicator.setStyleSheet(
            f"color: {color}; font-size: 8.5pt; font-weight: 500; background: transparent;"
        )

    def _initial_sync(self) -> None:
        if not self._cli_found or self._dry_run or self._upd_ctrl.awaiting_daemon_ready:
            return
        if self.isVisible():
            self._refresh_all()
            self._update_live_timer_state()
        else:
            self._needs_full_initial_sync = True
            self._hw_ctrl.refresh_battery()
            self._exec(["info"], tag="info_sync", silent=True)
        self._hw_ctrl.update_thermal_guard_timer()

    def _refresh_all(self) -> None:
        self._hw_ctrl.refresh_all()

    def _exec(
        self,
        args: list[str],
        tag: str = "",
        silent: bool = False,
        timeout_ms: int = DEFAULT_CMD_TIMEOUT_MS,
    ) -> None:
        self.runner.executable = clean_executable_input(self.settings_page.cli_edit.text())
        self.runner.enqueue(
            args,
            tag=tag,
            dry_run=self._dry_run,
            silent=silent,
            timeout_ms=timeout_ms,
        )

    def _on_busy_changed(self, busy: bool) -> None:
        self._is_busy = busy
        self._update_busy_indicator()

    def _on_log_emitted(self, line: str) -> None:
        self.terminal_page.append_log(line)
