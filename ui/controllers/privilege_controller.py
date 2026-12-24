from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal

from core.autostart import (
    get_daemon_service_status,
    is_autostart_enabled,
    set_autostart_enabled,
)
from core.workers import DaemonWorkerBase

if TYPE_CHECKING:
    from ui.main_window import MainWindow


class _PrivilegeCheckWorker(DaemonWorkerBase):
    """后台查询开机自启状态与底层服务安装状态。"""

    status_ready = Signal(bool, str)

    def _run(self) -> None:
        auto_ok = is_autostart_enabled()
        daemon_status = get_daemon_service_status()
        self._active = False
        self._safe_emit(self.status_ready, auto_ok, daemon_status)


class PrivilegeController(QObject):
    """开机自启与底层服务状态控制器。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._w = window
        self._autostart_enabled: bool = is_autostart_enabled()
        self._daemon_status: str = "unknown"
        self._check_worker: _PrivilegeCheckWorker | None = None
        self._refresh_pending = False
        self._last_refresh_mono = 0.0

    @property
    def autostart_enabled(self) -> bool:
        return self._autostart_enabled

    @property
    def daemon_status(self) -> str:
        return self._daemon_status

    @property
    def daemon_installed(self) -> bool:
        return self._daemon_status in ("running", "stopped")

    @daemon_installed.setter
    def daemon_installed(self, value: bool) -> None:
        self._daemon_status = "running" if value else "not_installed"
        self.apply_ui()

    def shutdown(self) -> None:
        if self._check_worker is not None:
            self._check_worker.shutdown()
            self._check_worker = None

    def apply_ui(self) -> None:
        w = self._w
        w.settings_page.set_autostart_checked(self._autostart_enabled)
        w.tray_autostart_action.blockSignals(True)
        w.tray_autostart_action.setChecked(self._autostart_enabled)
        w.tray_autostart_action.blockSignals(False)

    def refresh(self, force: bool = False) -> None:
        if self._w._force_quit:
            return
        now = time.monotonic()
        if not force and (now - self._last_refresh_mono) < 3.0:
            return
        if self._check_worker and self._check_worker.isRunning():
            if force:
                self._refresh_pending = True
            return

        self._refresh_pending = False
        self._last_refresh_mono = now
        worker = _PrivilegeCheckWorker(parent=self)
        worker.status_ready.connect(self._on_status_ready, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._on_check_worker_finished(wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._check_worker = worker
        worker.start()

    def _on_status_ready(self, auto_ok: bool, daemon_status: str) -> None:
        self._autostart_enabled = auto_ok
        self._daemon_status = daemon_status
        self.apply_ui()
        self._w.settings_page.set_uninstall_available(self._w._cli_found or self.daemon_installed)

    def _on_check_worker_finished(self, worker: QObject) -> None:
        if self._check_worker is worker:
            self._check_worker = None
        worker.deleteLater()
        if self._refresh_pending and not self._w._force_quit:
            self._refresh_pending = False
            self.refresh(force=True)

    def on_toggle_autostart(self, desired: bool) -> None:
        w = self._w
        start_minimized = w.settings_page.start_minimized_cb.isChecked()
        ok, detail = set_autostart_enabled(desired, start_minimized=start_minimized)
        self._autostart_enabled = is_autostart_enabled()
        self._last_refresh_mono = time.monotonic()
        self.apply_ui()
        if ok:
            w.status_msg.setText(
                w._t("msg_autostart_enabled" if desired else "msg_autostart_disabled")
            )
        else:
            w._show_info(w._t("cb_autostart"), w._format_action_detail(detail) or w._t("err_op_failed"))

    def on_start_minimized_toggled(self, checked: bool) -> None:
        w = self._w
        w._save_setting("start_minimized", checked)
        if not is_autostart_enabled():
            return
        ok, detail = set_autostart_enabled(True, start_minimized=checked)
        self._autostart_enabled = is_autostart_enabled()
        self._last_refresh_mono = time.monotonic()
        self.apply_ui()
        if not ok:
            w._show_info(
                w._t("cb_start_minimized"),
                w._format_action_detail(detail) or w._t("err_op_failed"),
            )
