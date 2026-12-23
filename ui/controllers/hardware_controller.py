from __future__ import annotations

import ctypes
from ctypes import wintypes
import re
import sys
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QSystemTrayIcon

from core.autostart import is_windows_admin
from core.cli_runner import (
    DEFAULT_CMD_TIMEOUT_MS,
    FAN_LOW_PWM_THRESHOLD,
    is_permission_error,
)
from core.parsers import (
    extract_charge_percent,
    get_windows_power_status,
    infer_charge_mode,
    infer_kbd_state,
    infer_power_mode,
    parse_battery_info,
    parse_fans_pairs,
    parse_temps_pairs,
)
from core.updater import extract_version_from_info
from ui.pages.thermal_page import DEFAULT_FAN_PWM
from ui.widgets import ModernDialog

if TYPE_CHECKING:
    from ui.main_window import MainWindow

# 停转/低速风扇恢复自动前先给一个轻柔起转脉冲，绕过 EC 停转死区
FAN_KICKSTART_PWM = 80
FAN_KICKSTART_DELAY_MS = 850
FAN_STALL_RPM_THRESHOLD = 50

# 低速手动风扇后台高温安全看门狗（连续 2 次达到 90°C 自动唤醒并恢复 EC 自动温控）
THERMAL_GUARD_TEMP_C = 90.0
THERMAL_GUARD_CONSECUTIVE_HITS = 2
THERMAL_GUARD_INTERVAL_MS = 4000

# 睡眠/休眠唤醒与插拔电源的防抖时间
_POWER_RESUME_SYNC_DELAY_MS = 2200
_POWER_STATUS_DEBOUNCE_MS = 450

# PowerModeUtility 进程快照节流间隔（秒）与散热页 power 轮询抽稀步长
_POWER_LOCK_CHECK_MIN_INTERVAL_SEC = 10.0
_THERMAL_POWER_POLL_STRIDE = 5

_LED_PRESET_PWM: dict[str, int] = {
    "off": 0,
    "soft": 85,
    "bright": 255,
}

_PWM_TO_LED_PRESET: dict[int, str] = {v: k for k, v in _LED_PRESET_PWM.items()}


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def is_power_mode_utility_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        TH32CS_SNAPPROCESS = 0x00000002
        INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == INVALID_HANDLE_VALUE:
            return False

        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if "powermodeutility" in entry.szExeFile.lower():
                    return True
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return False
    return False


class HardwareController(QObject):
    """硬件状态机控制器：统一管理电池/充电、电源档位、供电场景联动、风扇起转唤醒、90°C 看门狗、灯光与命令回调。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._w = window
        self._power_locked = False
        self._last_power_lock_check_mono = 0.0
        self._thermal_poll_counter = 0
        self._last_ac_status: int | None = get_windows_power_status()[0]

        # 仅追踪真实硬件状态，不受模拟模式污染，用于写入失败或超时时精确回滚
        self._prev_charge_mode: str | None = None
        self._prev_charge_range: str | None = None
        self._prev_power_mode: str = str(window._settings.value("last_power_mode", "default") or "default")
        self._prev_kbd_mode: str = str(window._settings.value("last_kbd_mode", "off") or "off")
        self._prev_led_mode: str | None = self._load_saved_led_mode()
        self._fan_states: dict[str, tuple[str, int]] = {
            "cpu": (
                str(window._settings.value("fan_cpu_mode", "auto") or "auto"),
                window._load_int_setting("fan_cpu_pwm", DEFAULT_FAN_PWM, 0, 255),
            ),
            "gpu": (
                str(window._settings.value("fan_gpu_mode", "auto") or "auto"),
                window._load_int_setting("fan_gpu_pwm", DEFAULT_FAN_PWM, 0, 255),
            ),
        }
        self._fan_rpms: dict[str, int | None] = {"cpu": None, "gpu": None}
        self._fan_kick_seq: dict[str, int] = {"cpu": 0, "gpu": 0}
        self._fan_reset_had_error = False
        self._fan_kick_failed_targets: set[str] = set()
        self._fan_kick_succeeded_any = False
        self._fan_reset_expected_seqs: dict[str, int] = {"cpu": 0, "gpu": 0}
        self._fan_recovery_retried: set[str] = set()
        self._fan_reset_reason = "user"
        self._high_temp_hits = 0

        self._thermal_guard_timer = QTimer(self)
        self._thermal_guard_timer.setInterval(THERMAL_GUARD_INTERVAL_MS)
        self._thermal_guard_timer.timeout.connect(self._on_thermal_guard_tick)

        self._resume_sync_timer = QTimer(self)
        self._resume_sync_timer.setSingleShot(True)
        self._resume_sync_timer.setInterval(_POWER_RESUME_SYNC_DELAY_MS)
        self._resume_sync_timer.timeout.connect(self._on_power_resume_sync)

        self._power_status_timer = QTimer(self)
        self._power_status_timer.setSingleShot(True)
        self._power_status_timer.setInterval(_POWER_STATUS_DEBOUNCE_MS)
        self._power_status_timer.timeout.connect(self._on_power_status_changed)

    def _load_saved_led_mode(self) -> str | None:
        raw_mode = str(self._w._settings.value("led_mode", "auto") or "auto")
        if raw_mode in ("auto", "off", "soft", "bright"):
            return raw_mode
        if raw_mode == "breath":
            return None
        if raw_mode == "custom":
            val = self._w._load_int_setting("led_value", 85, 0, 255)
            if val <= 0:
                return "off"
            if val >= 200:
                return "bright"
            return "soft"
        return "auto"

    def shutdown(self) -> None:
        self._thermal_guard_timer.stop()
        self._resume_sync_timer.stop()
        self._power_status_timer.stop()

    def diagnostic_lines(self) -> list[str]:
        w = self._w
        cpu_m, cpu_p = self._fan_states["cpu"]
        gpu_m, gpu_p = self._fan_states["gpu"]
        ac_txt = {1: "AC", 0: "Battery"}.get(self._last_ac_status, "Unknown")
        rules = w._power_auto_rules
        auto_summary = (
            f"enabled (AC: power={rules[('ac', 'power')]}, kbd={rules[('ac', 'kbd')]}, led={rules[('ac', 'led')]}; "
            f"DC: power={rules[('dc', 'power')]}, kbd={rules[('dc', 'kbd')]}, led={rules[('dc', 'led')]})"
            if w._power_auto_enabled
            else "disabled"
        )
        return [
            f"Power Source            : {ac_txt}",
            f"Power Source Automation : {auto_summary}",
            f"PowerModeUtility Locked : {self._power_locked}",
            f"Charge Policy           : {self._prev_charge_mode or 'unknown'} ({self._prev_charge_range or '-'})",
            f"Power Profile           : {self._prev_power_mode}",
            f"Keyboard Backlight      : {self._prev_kbd_mode}",
            f"Power LED Ring          : {self._prev_led_mode or 'custom/breath'}",
            f"CPU Fan State / RPM     : {cpu_m} (PWM {cpu_p}) / {self._fan_rpms['cpu']}",
            f"GPU Fan State / RPM     : {gpu_m} (PWM {gpu_p}) / {self._fan_rpms['gpu']}",
        ]

    # ==================== 状态恢复、轮询、插拔电源联动与唤醒同步 ====================

    def restore_saved_control_states(self) -> None:
        w = self._w
        saved_power = str(w._settings.value("last_power_mode", "default") or "default")
        self._prev_power_mode = saved_power
        w.thermal_page.select_power_card(saved_power)

        saved_kbd = str(w._settings.value("last_kbd_mode", "off") or "off")
        self._prev_kbd_mode = saved_kbd
        w.lighting_page.select_kbd_card(saved_kbd if saved_kbd in ("off", "low", "medium", "high") else None)

        cpu_mode, cpu_pwm = self._fan_states["cpu"]
        gpu_mode, gpu_pwm = self._fan_states["gpu"]
        w.thermal_page.set_fan_states(cpu_mode, cpu_pwm, gpu_mode, gpu_pwm)

        saved_led = self._load_saved_led_mode()
        self._prev_led_mode = saved_led
        w.lighting_page.select_led_card(saved_led)
        w.battery_page.set_power_source_status(self._last_ac_status)
        w.battery_page.set_kbd_status(saved_kbd)

    def restore_real_ui_after_dry_run(self) -> None:
        w = self._w
        cpu_mode, cpu_pwm = self._fan_states["cpu"]
        gpu_mode, gpu_pwm = self._fan_states["gpu"]
        w.thermal_page.set_fan_states(cpu_mode, cpu_pwm, gpu_mode, gpu_pwm)
        w.thermal_page.select_power_card(self._prev_power_mode)
        w.lighting_page.select_kbd_card(
            self._prev_kbd_mode if self._prev_kbd_mode in ("off", "low", "medium", "high") else None
        )
        w.lighting_page.select_led_card(self._prev_led_mode)
        w.battery_page.set_charge_mode(self._prev_charge_mode, self._prev_charge_range)
        w.battery_page.set_power_source_status(self._last_ac_status)
        w.battery_page.set_kbd_status(self._prev_kbd_mode)

    def refresh_power_lock_state(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_power_lock_check_mono) < _POWER_LOCK_CHECK_MIN_INTERVAL_SEC:
            return
        self._last_power_lock_check_mono = now
        running = is_power_mode_utility_running()
        self._power_locked = running
        self._w.thermal_page.set_power_locked(running)
        self._w.battery_page.set_power_locked(running)

    def schedule_power_status_check(self) -> None:
        if self._w._force_quit:
            return
        self._power_status_timer.start()

    def _on_power_status_changed(self) -> None:
        """响应 Windows 插拔电源变化（自动过滤普通电量百分比变动），按设置执行供电联动预设。"""
        w = self._w
        if w._force_quit:
            return

        ac_status, _flag = get_windows_power_status()
        if ac_status is None:
            return

        prev_ac = self._last_ac_status
        self._last_ac_status = ac_status
        w.battery_page.set_power_source_status(ac_status)
        if prev_ac is None or ac_status == prev_ac:
            return

        can_exec = (
            w._cli_found
            and not w._dry_run
            and not w._upd_ctrl.awaiting_daemon_ready
            and not w._is_kernel_op_running()
        )
        if not can_exec:
            return

        if w._power_auto_enabled:
            src = "ac" if ac_status == 1 else "dc"
            rule_power = w._power_auto_rules.get((src, "power"), "unchanged")
            rule_kbd = w._power_auto_rules.get((src, "kbd"), "unchanged")
            rule_led = w._power_auto_rules.get((src, "led"), "unchanged")

            applied_any = False
            if rule_power in ("silent", "default", "perf"):
                self.refresh_power_lock_state(force=True)
                if not self._power_locked:
                    w.thermal_page.select_power_card(rule_power)
                    w._exec(["power", rule_power], tag=f"power_set:{rule_power}", silent=True)
                    applied_any = True

            if rule_kbd in ("off", "low", "medium", "high"):
                w.lighting_page.select_kbd_card(rule_kbd)
                w._exec(["kbd", rule_kbd], tag=f"kbd_set:{rule_kbd}", silent=True)
                applied_any = True

            if rule_led == "auto":
                w.lighting_page.select_led_card("auto")
                w._exec(["led", "auto"], tag="led_set:auto", silent=True)
                applied_any = True
            elif rule_led in _LED_PRESET_PWM:
                w.lighting_page.select_led_card(rule_led)
                w._exec(
                    ["led", "custom", str(_LED_PRESET_PWM[rule_led])],
                    tag=f"led_set:{rule_led}",
                    silent=True,
                )
                applied_any = True

            if applied_any:
                src_label = w._t("src_ac" if src == "ac" else "src_dc")
                msg = w._t("msg_power_auto_applied", source=src_label)
                w.status_msg.setText(msg)
                w.terminal_page.append_log(f"[POWER-AUTO] {msg}")

        # 电池页展开时顺带立刻同步一次充放电状态，消除拔插瞬间显示滞后
        if w.isVisible() and not w.isMinimized() and w.pages.currentIndex() == 0:
            w._exec(["charge"], tag="charge_status", silent=True)
            w._exec(["battery"], tag="battery_status", silent=True)

    def schedule_power_resume_sync(self) -> None:
        w = self._w
        if w._force_quit or w._dry_run or not w._cli_found:
            return
        self._resume_sync_timer.start()

    def _on_power_resume_sync(self) -> None:
        """系统从睡眠/休眠唤醒后静默拉齐硬件状态与托盘提示，避免 EC 状态重置造成漂移。"""
        w = self._w
        if (
            w._force_quit
            or w._dry_run
            or not w._cli_found
            or w._upd_ctrl.awaiting_daemon_ready
            or w._is_kernel_op_running()
        ):
            return
        self.refresh_power_lock_state(force=True)
        self._on_power_status_changed()
        w._exec(["charge"], tag="charge_status", silent=True)
        w._exec(["battery"], tag="battery_status", silent=True)
        w._exec(["temps"], tag="temps_status", silent=True)
        w._exec(["fans"], tag="fans_status", silent=True)
        w._exec(["power"], tag="power_probe", silent=True)
        w._exec(["kbd"], tag="kbd_probe", silent=True)
        w._upd_ctrl.maybe_auto_check(is_startup=False)

    def refresh_all(self) -> None:
        w = self._w
        self.refresh_power_lock_state(force=True)
        self.refresh_battery(include_kbd=False)
        w._exec(["info"], tag="info_sync")
        self.refresh_thermals()
        w._exec(["kbd"], tag="kbd_probe", silent=True)

    def refresh_battery(self, include_kbd: bool = True) -> None:
        ac_status, _flag = get_windows_power_status()
        if ac_status is not None:
            self._last_ac_status = ac_status
            self._w.battery_page.set_power_source_status(ac_status)
        self._w._exec(["charge"], tag="charge_status")
        self._w._exec(["battery"], tag="battery_status")
        if include_kbd:
            self._w._exec(["kbd"], tag="kbd_probe", silent=True)

    def refresh_thermals(self) -> None:
        self.refresh_power_lock_state(force=True)
        self._w._exec(["temps"], tag="temps_status")
        self._w._exec(["fans"], tag="fans_status")
        self._w._exec(["power"], tag="power_probe", silent=True)

    def refresh_kbd(self) -> None:
        self._w._exec(["kbd"], tag="kbd_status")

    def sync_active_page_silent(self, force_full: bool = False) -> None:
        w = self._w
        if (
            not w._cli_found
            or w._dry_run
            or w._upd_ctrl.awaiting_daemon_ready
            or w.runner.is_busy
            or w._is_kernel_op_running()
        ):
            return
        idx = w.pages.currentIndex()

        if idx == 0:
            ac_status, _flag = get_windows_power_status()
            if ac_status is not None:
                self._last_ac_status = ac_status
                w.battery_page.set_power_source_status(ac_status)
            w._exec(["charge"], tag="charge_status", silent=True)
            w._exec(["battery"], tag="battery_status", silent=True)
            if force_full:
                self.refresh_power_lock_state(force=True)
                w._exec(["kbd"], tag="kbd_probe", silent=True)
        elif idx == 1:
            self.refresh_power_lock_state(force=force_full)
            w._exec(["temps"], tag="temps_status", silent=True)
            w._exec(["fans"], tag="fans_status", silent=True)
            self._thermal_poll_counter = 0 if force_full else (self._thermal_poll_counter + 1)
            if force_full or (self._thermal_poll_counter % _THERMAL_POWER_POLL_STRIDE == 0):
                w._exec(["power"], tag="power_probe", silent=True)
        elif idx == 2:
            w._exec(["kbd"], tag="kbd_probe", silent=True)

    # ==================== 低速风扇后台高温安全看门狗 ====================

    def has_real_low_speed_fans(self) -> list[tuple[str, int]]:
        low_fans: list[tuple[str, int]] = []
        for target in ("cpu", "gpu"):
            mode, pwm = self._fan_states.get(target, ("auto", DEFAULT_FAN_PWM))
            if mode == "custom" and pwm < FAN_LOW_PWM_THRESHOLD:
                low_fans.append((target, pwm))
        return low_fans

    def update_thermal_guard_timer(self) -> None:
        w = self._w
        need_guard = (
            not w._force_quit
            and not w._thermal_guard_disabled
            and not w._dry_run
            and w._cli_found
            and bool(self.has_real_low_speed_fans())
        )
        if need_guard:
            if not self._thermal_guard_timer.isActive():
                self._thermal_guard_timer.start()
        else:
            self._high_temp_hits = 0
            if self._thermal_guard_timer.isActive():
                self._thermal_guard_timer.stop()

    def _on_thermal_guard_tick(self) -> None:
        w = self._w
        if (
            w._force_quit
            or w._thermal_guard_disabled
            or w._dry_run
            or not w._cli_found
            or w._upd_ctrl.awaiting_daemon_ready
            or w._is_kernel_op_running()
            or not self.has_real_low_speed_fans()
        ):
            self.update_thermal_guard_timer()
            return
        if (
            w.isVisible()
            and not w.isMinimized()
            and w.pages.currentIndex() == 1
            and w._live_timer.isActive()
            and w._current_page_refresh_interval() <= 5
        ):
            return
        if w.runner.is_busy:
            return
        w._exec(["temps"], tag="thermal_guard_temps", silent=True)

    @staticmethod
    def _extract_cpu_temp_c(pairs: list[tuple[str, str]]) -> float | None:
        if not pairs:
            return None
        chosen_val = pairs[0][1]
        for label, val in pairs:
            if "cpu" in label.lower():
                chosen_val = val
                break
        m = re.search(r"(-?\d+(?:\.\d+)?)", chosen_val)
        if not m:
            return None
        try:
            return float(m.group(1))
        except ValueError:
            return None

    def _check_thermal_guard_pairs(self, pairs: list[tuple[str, str]]) -> None:
        w = self._w
        if (
            w._thermal_guard_disabled
            or w._dry_run
            or not w._cli_found
            or not self.has_real_low_speed_fans()
        ):
            self._high_temp_hits = 0
            return

        cpu_temp = self._extract_cpu_temp_c(pairs)
        if cpu_temp is None:
            return

        if cpu_temp >= THERMAL_GUARD_TEMP_C:
            self._high_temp_hits += 1
            if self._high_temp_hits >= THERMAL_GUARD_CONSECUTIVE_HITS:
                self._high_temp_hits = 0
                msg = w._t("msg_thermal_guard_triggered", temp=cpu_temp)
                w.status_msg.setText(msg)
                w.terminal_page.append_log(f"[THERMAL-GUARD] {msg}")
                if QSystemTrayIcon.isSystemTrayAvailable():
                    w.tray_icon.showMessage(
                        w._t("tray_thermal_guard_title"),
                        msg,
                        QSystemTrayIcon.MessageIcon.Warning,
                        4500,
                    )
                self.restore_all_fans_auto(reason="thermal_guard")
        else:
            self._high_temp_hits = 0

    # ==================== 硬件写入动作 ====================

    def set_charge_mode(self, mode: str) -> None:
        w = self._w
        self._prev_charge_mode = w.battery_page.current_charge_mode
        self._prev_charge_range = w.battery_page.current_charge_range
        w._exec(["charge", mode], tag=f"charge_set:{mode}")

    def set_power_mode(self, mode: str) -> None:
        w = self._w
        if self._power_locked:
            w.status_msg.setText(w._t("msg_power_locked"))
            return
        w.thermal_page.select_power_card(mode)
        w._exec(["power", mode], tag=f"power_set:{mode}")

    def _bump_fan_kick_seq(self, target: str) -> int:
        seq = self._fan_kick_seq.get(target, 0) + 1
        self._fan_kick_seq[target] = seq
        return seq

    def _is_fan_in_low_or_stalled_state(self, target: str) -> bool:
        rpm = self._fan_rpms.get(target)
        if rpm is not None and rpm <= FAN_STALL_RPM_THRESHOLD:
            return True
        prev_mode, prev_pwm = self._fan_states.get(target, ("auto", DEFAULT_FAN_PWM))
        return prev_mode == "custom" and prev_pwm < FAN_LOW_PWM_THRESHOLD

    def _needs_fan_kickstart(self, target: str) -> bool:
        if self._w._dry_run or not self._w._cli_found:
            return False
        return self._is_fan_in_low_or_stalled_state(target)

    def _update_fan_rpms(self, pairs: list[tuple[str, str]]) -> None:
        if not pairs:
            self._fan_rpms = {"cpu": None, "gpu": None}
            return
        updated: dict[str, int | None] = {"cpu": None, "gpu": None}
        unmatched: list[int] = []
        for label, val_str in pairs:
            m = re.search(r"(\d+)", val_str)
            if not m:
                continue
            rpm = int(m.group(1))
            low = label.lower()
            if "cpu" in low and updated["cpu"] is None:
                updated["cpu"] = rpm
            elif "gpu" in low and updated["gpu"] is None:
                updated["gpu"] = rpm
            else:
                unmatched.append(rpm)
        for rpm in unmatched:
            if updated["cpu"] is None:
                updated["cpu"] = rpm
            elif updated["gpu"] is None:
                updated["gpu"] = rpm
        self._fan_rpms = updated

    def _schedule_settled_fans_refresh(self) -> None:
        if self._w._dry_run or not self._w._cli_found:
            return
        QTimer.singleShot(1500, self._on_settled_fans_refresh)

    def _on_settled_fans_refresh(self) -> None:
        w = self._w
        if (
            w._force_quit
            or w._dry_run
            or not w._cli_found
            or w._upd_ctrl.awaiting_daemon_ready
            or not w.isVisible()
            or w.isMinimized()
            or w.pages.currentIndex() != 1
            or w.runner.is_busy
            or w._is_kernel_op_running()
        ):
            return
        w._exec(["fans"], tag="fans_status", silent=True)

    def on_fan_row_command(self, target: str, mode: str, pwm: int) -> None:
        w = self._w
        if mode == "custom":
            if pwm < FAN_LOW_PWM_THRESHOLD and not w._dry_run:
                pct = round(pwm * 100 / 255)
                if not w._advanced_mode:
                    go_unlock, _ = w._show_confirm(
                        w._t("dlg_fan_need_adv_title"),
                        w._t("dlg_fan_need_adv_msg", target=target.upper(), pwm=pwm, pct=pct),
                        danger=True,
                    )
                    if go_unlock:
                        w._on_jump_unlock_advanced()
                    return

                w._touch_advanced_activity()
                ok, _ = w._show_confirm(
                    w._t("dlg_fan_warn_title"),
                    w._t("dlg_fan_warn_msg", target=target.upper(), pwm=pwm, pct=pct),
                    danger=True,
                )
                if not ok:
                    return

        self._fan_recovery_retried.discard(target)
        seq = self._bump_fan_kick_seq(target)

        if mode == "auto" and self._needs_fan_kickstart(target):
            w.status_msg.setText(
                w._t("msg_fan_kickstarting", target=target.upper(), pwm=FAN_KICKSTART_PWM)
            )
            w._exec(
                ["fan", target, "custom", str(FAN_KICKSTART_PWM)],
                tag=f"fan_kick_single:{target}:{seq}:{pwm}",
            )
            return

        args = ["fan", target, mode]
        if mode == "custom":
            args.append(str(pwm))
        w._exec(args, tag=f"fan_set:{target}:{mode}:{pwm}")

    def _finish_single_fan_kickstart(self, target: str, seq: int, pwm: int) -> None:
        if self._w._force_quit or self._fan_kick_seq.get(target) != seq:
            return
        self._w._exec(["fan", target, "auto"], tag=f"fan_set:{target}:auto:{pwm}")

    def restore_all_fans_auto(self, reason: str = "user") -> None:
        w = self._w
        safe_reason = reason if isinstance(reason, str) else "user"
        self._fan_reset_reason = safe_reason
        self._fan_reset_had_error = False
        self._fan_kick_failed_targets.clear()
        self._fan_kick_succeeded_any = False

        kick_targets = [t for t in ("cpu", "gpu") if self._needs_fan_kickstart(t)]
        self._fan_reset_expected_seqs = {
            "cpu": self._bump_fan_kick_seq("cpu"),
            "gpu": self._bump_fan_kick_seq("gpu"),
        }
        w.thermal_page.reset_fans_ui_to_auto()

        if not kick_targets:
            w._exec(["fan", "cpu", "auto"], tag="fan_reset:cpu:more")
            w._exec(["fan", "gpu", "auto"], tag="fan_reset:gpu:last")
            return

        if safe_reason != "thermal_guard":
            w.status_msg.setText(w._t("msg_fans_kickstarting", pwm=FAN_KICKSTART_PWM))
        for idx, target in enumerate(kick_targets):
            pos = "last" if idx == len(kick_targets) - 1 else "more"
            seq = self._fan_reset_expected_seqs[target]
            w._exec(
                ["fan", target, "custom", str(FAN_KICKSTART_PWM)],
                tag=f"fan_kick_all:{target}:{seq}:{pos}",
            )

    def _finish_all_fans_kickstart(self, expected_seqs: dict[str, int]) -> None:
        w = self._w
        if w._force_quit and not w._quitting_after_fan_restore:
            return
        remaining = [
            t
            for t in ("cpu", "gpu")
            if t not in self._fan_kick_failed_targets
            and self._fan_kick_seq.get(t) == expected_seqs.get(t)
        ]
        if not remaining:
            if self._fan_reset_had_error:
                self._fan_reset_had_error = False
                w.status_msg.setText(w._t("msg_fans_partial_fail"))
            if w._cli_found and not w._dry_run:
                w._exec(["fans"], tag="fans_status", silent=True)
            if w._quitting_after_fan_restore:
                w._finalize_quit_after_fan_restore()
            return

        for idx, target in enumerate(remaining):
            pos = "last" if idx == len(remaining) - 1 else "more"
            w._exec(["fan", target, "auto"], tag=f"fan_reset:{target}:{pos}")

    def _handle_high_risk_fan_recovery_failure(self, tag: str) -> bool:
        """低速/停转风扇尝试提速或恢复自动失败时的故障安全处理：首次自动重试，再败则高危告警。"""
        w = self._w
        if w._dry_run or not w._cli_found:
            return False

        parts = tag.split(":")
        if len(parts) < 2 or parts[1] not in ("cpu", "gpu"):
            return False
        target = parts[1]

        if not self._is_fan_in_low_or_stalled_state(target):
            return False

        is_recovery_cmd = False
        if tag.startswith(("fan_reset:", "fan_kick_single:", "fan_kick_all:")):
            is_recovery_cmd = True
        elif tag.startswith("fan_set:") and len(parts) >= 4:
            mode = parts[2]
            try:
                pwm = int(parts[3])
            except ValueError:
                pwm = 0
            if mode in ("auto", "full") or (mode == "custom" and pwm >= FAN_LOW_PWM_THRESHOLD):
                is_recovery_cmd = True

        if not is_recovery_cmd:
            return False

        if target not in self._fan_recovery_retried:
            self._fan_recovery_retried.add(target)
            seq = self._bump_fan_kick_seq(target)
            w.status_msg.setText(w._t("msg_fan_retry_auto", target=target.upper()))
            w._exec(
                ["fan", target, "custom", str(FAN_KICKSTART_PWM)],
                tag=f"fan_kick_single:{target}:{seq}:{DEFAULT_FAN_PWM}",
            )
            return True

        self._fan_recovery_retried.discard(target)
        w._exec(["fans"], tag="fans_status", silent=True)
        retry, _ = ModernDialog(
            parent=w,
            title=w._t("dlg_fan_fail_danger_title"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("btn_retry_fan_auto"),
            cancel_text=w._t("dlg_ok"),
            danger=True,
            sections=[
                ("warn", w._t("dlg_fan_fail_danger_sec1_title"), w._t("dlg_fan_fail_danger_sec1_body", target=target.upper())),
                ("tile", w._t("dlg_fan_fail_danger_sec2_title"), w._t("dlg_fan_fail_danger_sec2_body")),
            ],
        ).run()
        if retry:
            self.on_fan_row_command(target, "auto", DEFAULT_FAN_PWM)
        return True

    def set_kbd_preset(self, mode: str) -> None:
        self._w.lighting_page.select_kbd_card(mode)
        self._w._exec(["kbd", mode], tag=f"kbd_set:{mode}")

    def set_led_preset(self, mode: str) -> None:
        w = self._w
        w.lighting_page.select_led_card(mode)
        if mode == "auto":
            w._exec(["led", "auto"], tag="led_set:auto")
        elif mode in _LED_PRESET_PWM:
            w._exec(["led", "custom", str(_LED_PRESET_PWM[mode])], tag=f"led_set:{mode}")

    def apply_led_breath(self, preset: str, is_sleep: bool) -> None:
        w = self._w
        if not w._advanced_mode:
            return
        w._touch_advanced_activity()
        prefix = ["led", "sleep"] if is_sleep else ["led"]
        scope = "sleep" if is_sleep else "active"
        w._exec([*prefix, "breath", preset], tag=f"led_set:breath:{scope}:{preset}")

    def preview_led_flash(self, preset: str, seconds: float) -> None:
        w = self._w
        if not w._advanced_mode:
            return
        w._touch_advanced_activity()
        timeout_ms = max(DEFAULT_CMD_TIMEOUT_MS, int((seconds + 5.0) * 1000))
        w._exec(
            ["led", "flash", preset, "--for", f"{seconds:.1f}"],
            tag=f"led_set:flash:{preset}",
            timeout_ms=timeout_ms,
        )

    @staticmethod
    def classify_terminal_command_tag(args: list[str]) -> str:
        """为终端手动输入的状态变更命令打上同步标记，执行成功后自动同步对应界面状态。"""
        if not args:
            return "terminal_custom"
        sub = args[0].lower()
        is_help = any(a.lower() in ("-h", "--help", "help") for a in args[1:])
        if is_help:
            return "terminal_custom"

        if sub == "fan" and len(args) >= 3:
            t_arg, m_arg = args[1].lower(), args[2].lower()
            if t_arg in ("cpu", "gpu", "all") and m_arg in ("auto", "full", "custom"):
                pwm_str = (
                    args[3]
                    if (m_arg == "custom" and len(args) >= 4 and args[3].isdigit())
                    else str(DEFAULT_FAN_PWM)
                )
                return f"terminal_fan:{t_arg}:{m_arg}:{pwm_str}"
        elif sub == "charge" and len(args) >= 2:
            return "terminal_charge"
        elif sub == "power" and len(args) >= 2:
            return "terminal_power"
        elif sub == "kbd" and len(args) >= 2:
            return "terminal_kbd"
        elif sub == "led" and len(args) >= 2:
            lmode = args[1].lower()
            if lmode == "auto":
                return "terminal_led:auto"
            if lmode == "breath":
                return "terminal_led:breath"
            if lmode == "custom" and len(args) >= 3 and args[2].isdigit():
                mapped = _PWM_TO_LED_PRESET.get(int(args[2]), "custom")
                return f"terminal_led:{mapped}"
        elif sub == "daemon" and len(args) >= 3 and args[1].lower() == "telemetry":
            act = args[2].lower()
            if act == "disable":
                return "telemetry_disable"
            if act == "enable":
                return "telemetry_enable"
        elif sub == "info" and len(args) == 1:
            return "terminal_info"
        return "terminal_custom"

    # ==================== 统一任务结果分发与失败回滚 ====================

    def _apply_detected_charge_mode(
        self,
        mode: str | None,
        range_text: str | None = None,
        update_real: bool = True,
    ) -> None:
        w = self._w
        if update_real:
            self._prev_charge_mode = mode
            self._prev_charge_range = range_text
        w.battery_page.set_charge_mode(mode, range_text)
        if mode and mode in w._tray_charge_actions:
            w._tray_charge_actions[mode].setChecked(True)
        w._update_tray_tooltip(mode)

    def _rollback_failed_write(self, tag: str) -> bool:
        """硬件写入命令失败或超时时，精确回滚对应控件状态并返回是否发生了回滚。"""
        w = self._w
        if tag.startswith("charge_set:"):
            self._apply_detected_charge_mode(self._prev_charge_mode, self._prev_charge_range, update_real=False)
            if w._cli_found and not w._dry_run:
                w._exec(["charge"], tag="charge_status", silent=True)
            return True

        if tag.startswith("power_set:"):
            w.thermal_page.select_power_card(self._prev_power_mode)
            if w._cli_found and not w._dry_run:
                w._exec(["power"], tag="power_probe", silent=True)
            return True

        if tag.startswith("kbd_set:"):
            w.lighting_page.select_kbd_card(
                self._prev_kbd_mode if self._prev_kbd_mode in ("off", "low", "medium", "high") else None
            )
            w.battery_page.set_kbd_status(self._prev_kbd_mode)

            if w._cli_found and not w._dry_run:
                w._exec(["kbd"], tag="kbd_probe", silent=True)
            return True

        if tag in ("led_set:auto", "led_set:off", "led_set:soft", "led_set:bright"):
            w.lighting_page.select_led_card(self._prev_led_mode)
            return True

        if tag.startswith(("fan_set:", "fan_reset:", "fan_kick_single:", "fan_kick_all:")):
            parts = tag.split(":")
            if len(parts) >= 2 and parts[1] in self._fan_states:
                target = parts[1]
                prev_mode, prev_pwm = self._fan_states[target]
                w.thermal_page.set_single_fan_state(target, prev_mode, prev_pwm)
                return True
            return False

        return False

    def on_task_finished(self, tag: str, exit_code: int, output: str, stderr: str, silent: bool) -> None:
        w = self._w
        is_dry_ok = (exit_code == 0 and output == "[DRY-RUN OK]")

        if tag == "post_install_probe":
            w._upd_ctrl.handle_post_install_probe_result(exit_code, output, is_dry_ok)
            return

        if tag in ("power_probe", "kbd_probe"):
            if exit_code == 0 and output and not is_dry_ok:
                if tag == "power_probe":
                    mode = infer_power_mode(output)
                    if mode:
                        self._prev_power_mode = mode
                        w._save_setting("last_power_mode", mode)
                        w.thermal_page.select_power_card(mode)
                elif tag == "kbd_probe":
                    kmode, _kpwm = infer_kbd_state(output)
                    if kmode in ("off", "low", "medium", "high"):
                        self._prev_kbd_mode = kmode
                        w._save_setting("last_kbd_mode", kmode)
                        w.lighting_page.select_kbd_card(kmode)
                    elif kmode == "custom":
                        self._prev_kbd_mode = "custom"
                        w._save_setting("last_kbd_mode", "custom")
                        w.lighting_page.select_kbd_card(None)
                        w.battery_page.set_kbd_status("custom")
            return

        if tag == "thermal_guard_temps":
            if exit_code == 0 and output and not is_dry_ok:
                pairs = parse_temps_pairs(output)
                self._check_thermal_guard_pairs(pairs)
            return

        if tag == "telemetry_disable":
            if exit_code == 0:
                if not is_dry_ok:
                    w._set_telemetry_disabled_state(True)
                w.status_msg.setText(w._t("msg_telemetry_disabled"))
            else:
                w.status_msg.setText(w._t("msg_telemetry_failed", code=exit_code))
            return

        if tag == "telemetry_enable":
            if exit_code == 0:
                if not is_dry_ok:
                    w._set_telemetry_disabled_state(False)
                w.status_msg.setText(w._t("msg_telemetry_enabled"))
            else:
                w.status_msg.setText(w._t("msg_telemetry_enable_failed", code=exit_code))
            return

        if exit_code == -2 or exit_code != 0:
            is_timeout = exit_code == -2
            is_batch_kick = tag.startswith("fan_kick_all:")
            is_batch_reset = tag.startswith("fan_reset:")
            batch_pos = tag.split(":")[-1] if (is_batch_kick or is_batch_reset) else ""
            suppress_perm_dlg = (is_batch_kick or is_batch_reset) and self._fan_reset_had_error

            if is_batch_kick:
                parts = tag.split(":")
                if len(parts) >= 3 and self._fan_kick_seq.get(parts[1]) != int(parts[2]):
                    return
                if len(parts) >= 2:
                    self._fan_kick_failed_targets.add(parts[1])
                self._fan_reset_had_error = True
            elif is_batch_reset:
                self._fan_reset_had_error = True

            reverted = self._rollback_failed_write(tag)

            if is_batch_kick and batch_pos == "last":
                expected = dict(self._fan_reset_expected_seqs)
                if self._fan_kick_succeeded_any:
                    QTimer.singleShot(
                        FAN_KICKSTART_DELAY_MS,
                        lambda e=expected: self._finish_all_fans_kickstart(e),
                    )
                else:
                    self._finish_all_fans_kickstart(expected)
            elif is_batch_reset and batch_pos == "last":
                self._fan_reset_had_error = False
                if not silent:
                    w.status_msg.setText(w._t("msg_fans_partial_fail"))
                if w._cli_found and not w._dry_run:
                    w._exec(["fans"], tag="fans_status", silent=True)
                if w._quitting_after_fan_restore:
                    w._finalize_quit_after_fan_restore()
                    return
            elif not silent:
                if is_timeout:
                    w.status_msg.setText(
                        w._t("msg_cmd_timeout_reverted" if reverted else "msg_cmd_timeout")
                    )
                else:
                    msg_key = "msg_cmd_failed_reverted" if reverted else "msg_cmd_failed"
                    w.status_msg.setText(w._t(msg_key, code=exit_code))

            if (
                not silent
                and not is_timeout
                and not suppress_perm_dlg
                and is_permission_error(stderr, output)
                and not is_windows_admin()
            ):
                w._show_info(w._t("dlg_admin_needed_title"), w._t("dlg_admin_cmd_fail_msg"))
                return

            if (
                not w._force_quit
                and not w._quitting_after_fan_restore
                and tag.startswith(("fan_set:", "fan_kick_single:", "fan_kick_all:", "fan_reset:"))
            ):
                self._handle_high_risk_fan_recovery_failure(tag)
            return

        if tag in ("info_sync", "terminal_info"):
            if output and not is_dry_ok:
                ver = extract_version_from_info(output)
                if ver:
                    w._upd_ctrl.set_local_version(ver)
            if tag == "terminal_info" and not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag.startswith("power_set:"):
            mode = tag.split(":", 1)[1]
            if not is_dry_ok:
                self._prev_power_mode = mode
                w._save_setting("last_power_mode", mode)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag.startswith("kbd_set:"):
            mode = tag.split(":", 1)[1]
            if not is_dry_ok:
                self._prev_kbd_mode = mode
                w._save_setting("last_kbd_mode", mode)
                w.battery_page.set_kbd_status(mode)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            if w._cli_found and not w._dry_run and not is_dry_ok:
                w._exec(["kbd"], tag="kbd_probe", silent=True)
            return

        if tag in ("led_set:auto", "led_set:off", "led_set:soft", "led_set:bright"):
            mode = tag.split(":", 1)[1]
            if not is_dry_ok:
                self._prev_led_mode = mode
                w._save_setting("led_mode", mode)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag.startswith("led_set:breath:active:"):
            if not is_dry_ok:
                self._prev_led_mode = None
                w._save_setting("led_mode", "breath")
            w.lighting_page.select_led_card(None)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag.startswith("charge_set:"):
            mode = tag.split(":", 1)[1]
            w.status_msg.setText(f"✓ {w._t(f'charge_{mode}_title')}")
            if is_dry_ok or w._dry_run:
                fake_pct = 60 if mode == "lifespan" else (48 if mode == "desk" else 80)
                fake_range = "55% – 60%" if mode == "lifespan" else ("40% – 50%" if mode == "desk" else None)
                w.battery_page.set_charge_percent(fake_pct)
                self._apply_detected_charge_mode(mode, fake_range, update_real=False)
            elif w._cli_found:
                self._prev_charge_mode = mode
                w._exec(["charge"], tag="charge_status", silent=True)
                w._exec(["battery"], tag="battery_status", silent=True)
            return

        if tag.startswith("fan_kick_single:"):
            parts = tag.split(":")
            if len(parts) >= 4:
                target, seq, pwm = parts[1], int(parts[2]), int(parts[3])
                if self._fan_kick_seq.get(target) == seq:
                    QTimer.singleShot(
                        FAN_KICKSTART_DELAY_MS,
                        lambda t=target, s=seq, p=pwm: self._finish_single_fan_kickstart(t, s, p),
                    )
            return

        if tag.startswith("fan_kick_all:"):
            parts = tag.split(":")
            if len(parts) >= 3 and self._fan_kick_seq.get(parts[1]) != int(parts[2]):
                return
            self._fan_kick_succeeded_any = True
            if len(parts) >= 4 and parts[3] == "last":
                expected = dict(self._fan_reset_expected_seqs)
                QTimer.singleShot(
                    FAN_KICKSTART_DELAY_MS,
                    lambda e=expected: self._finish_all_fans_kickstart(e),
                )
            return

        if tag.startswith("fan_reset:"):
            parts = tag.split(":")
            target = parts[1]
            pos = parts[2] if len(parts) >= 3 else "last"
            if not is_dry_ok:
                self._fan_recovery_retried.discard(target)
                self._fan_states[target] = ("auto", DEFAULT_FAN_PWM)
                w._save_setting(f"fan_{target}_mode", "auto")
                w._save_setting(f"fan_{target}_pwm", DEFAULT_FAN_PWM)
                self.update_thermal_guard_timer()
            if pos == "last":
                had_err = self._fan_reset_had_error
                self._fan_reset_had_error = False
                if self._fan_reset_reason != "thermal_guard":
                    w.status_msg.setText(w._t("msg_fans_partial_fail" if had_err else "msg_fans_restored"))
                self._fan_reset_reason = "user"
                if w._quitting_after_fan_restore:
                    w._finalize_quit_after_fan_restore()
                    return
                if w._cli_found and not w._dry_run and not is_dry_ok:
                    w._exec(["fans"], tag="fans_status", silent=True)
                    self._schedule_settled_fans_refresh()
            return

        if tag.startswith("fan_set:"):
            parts = tag.split(":")
            if not is_dry_ok and len(parts) >= 4 and parts[1] in self._fan_states:
                target, mode, pwm = parts[1], parts[2], int(parts[3])
                self._fan_recovery_retried.discard(target)
                self._fan_states[target] = (mode, pwm)
                w._save_setting(f"fan_{target}_mode", mode)
                w._save_setting(f"fan_{target}_pwm", pwm)
                self.update_thermal_guard_timer()
            w.status_msg.setText(w._t("msg_cmd_done"))
            if w._cli_found and not w._dry_run and not is_dry_ok:
                w._exec(["fans"], tag="fans_status", silent=True)
                self._schedule_settled_fans_refresh()
            return

        if tag.startswith("terminal_fan:"):
            parts = tag.split(":")
            if not is_dry_ok and len(parts) >= 4:
                t_arg, mode, pwm = parts[1], parts[2], max(0, min(255, int(parts[3])))
                targets = ("cpu", "gpu") if t_arg == "all" else (t_arg,)
                for target in targets:
                    if target in self._fan_states:
                        keep_pwm = pwm if mode == "custom" else self._fan_states[target][1]
                        self._fan_states[target] = (mode, keep_pwm)
                        w._save_setting(f"fan_{target}_mode", mode)
                        w._save_setting(f"fan_{target}_pwm", keep_pwm)
                        w.thermal_page.set_single_fan_state(target, mode, keep_pwm)
                self.update_thermal_guard_timer()
                if w._cli_found and not w._dry_run:
                    w._exec(["fans"], tag="fans_status", silent=True)
                    self._schedule_settled_fans_refresh()
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag == "terminal_charge":
            if not is_dry_ok and w._cli_found and not w._dry_run:
                w._exec(["charge"], tag="charge_status", silent=True)
                w._exec(["battery"], tag="battery_status", silent=True)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag == "terminal_power":
            if not is_dry_ok and w._cli_found and not w._dry_run:
                w._exec(["power"], tag="power_probe", silent=True)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag == "terminal_kbd":
            if not is_dry_ok and w._cli_found and not w._dry_run:
                w._exec(["kbd"], tag="kbd_probe", silent=True)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag.startswith("terminal_led:"):
            mode = tag.split(":", 1)[1]
            if not is_dry_ok:
                if mode in ("auto", "off", "soft", "bright"):
                    self._prev_led_mode = mode
                    w._save_setting("led_mode", mode)
                    w.lighting_page.select_led_card(mode)
                else:
                    self._prev_led_mode = None
                    w._save_setting("led_mode", mode)
                    w.lighting_page.select_led_card(None)
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
            return

        if tag == "charge_status" and output and not is_dry_ok:
            detected_mode, range_text = infer_charge_mode(output)
            pct = extract_charge_percent(output)
            if pct is not None:
                w.battery_page.set_charge_percent(pct)
            if detected_mode:
                self._apply_detected_charge_mode(detected_mode, range_text, update_real=True)
            elif range_text:
                self._prev_charge_range = range_text
                w.battery_page.set_limit_text(range_text)
                w._update_tray_tooltip()
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
        elif tag == "battery_status" and output and not is_dry_ok:
            snap = parse_battery_info(output)
            w.battery_page.apply_battery_snapshot(snap)
            if snap.limit_raw:
                mode, range_text = infer_charge_mode(snap.limit_raw)
                if mode:
                    self._apply_detected_charge_mode(mode, range_text or snap.limit_raw, update_real=True)
                else:
                    self._prev_charge_range = range_text or snap.limit_raw
                    w.battery_page.set_limit_text(range_text or snap.limit_raw)
            else:
                w._update_tray_tooltip()
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
        elif tag == "temps_status" and output and not is_dry_ok:
            pairs = parse_temps_pairs(output)
            w.thermal_page.apply_temps(pairs)
            self._check_thermal_guard_pairs(pairs)
        elif tag == "fans_status" and output and not is_dry_ok:
            pairs = parse_fans_pairs(output)
            self._update_fan_rpms(pairs)
            w.thermal_page.apply_fans(pairs)
        elif tag == "kbd_status" and output:
            if not is_dry_ok:
                kmode, _kpwm = infer_kbd_state(output)
                if kmode in ("off", "low", "medium", "high"):
                    self._prev_kbd_mode = kmode
                    w._save_setting("last_kbd_mode", kmode)
                    w.lighting_page.select_kbd_card(kmode)
                elif kmode == "custom":
                    self._prev_kbd_mode = "custom"
                    w._save_setting("last_kbd_mode", "custom")
                    w.lighting_page.select_kbd_card(None)
                    w.battery_page.set_kbd_status("custom")
            if not silent:
                w.status_msg.setText(w._t("msg_cmd_done"))
        elif tag and not silent:
            w.status_msg.setText(w._t("msg_cmd_done"))
