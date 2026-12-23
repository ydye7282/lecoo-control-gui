from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import sys
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from core.autostart import (
    create_desktop_shortcut,
    deploy_privilege_task,
    get_daemon_service_status,
    get_privilege_status,
    is_autostart_enabled,
    is_windows_admin,
    relaunch_as_standard_user,
    relaunch_elevated_via_task,
    revoke_admin_privileges,
    set_autostart_enabled,
)
from core.cli_runner import get_app_base_dir
from core.workers import DaemonWorkerBase
from ui.icon_factory import export_ico
from ui.widgets import ModernDialog

if TYPE_CHECKING:
    from ui.main_window import MainWindow


class _PrivilegeCheckWorker(DaemonWorkerBase):
    """后台查询管理员状态、计划任务与底层服务安装状态。"""

    status_ready = Signal(bool, bool, bool, bool, str)

    def _run(self) -> None:
        admin_now, task_ok, path_valid, auto_ok = get_privilege_status()
        daemon_status = get_daemon_service_status()
        self._active = False
        self._safe_emit(self.status_ready, admin_now, task_ok, path_valid, auto_ok, daemon_status)


class _PrivilegeActionWorker(DaemonWorkerBase):
    """异步执行权限部署、解除、快捷方式创建与自启修改，并在完成后回传最新状态。"""

    action_finished = Signal(str, bool, str, object, object, str)

    def __init__(
        self,
        action: str,
        fn: Callable[[], tuple[bool, str]],
        payload: object = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._action = action
        self._fn = fn
        self._payload = payload

    def _run(self) -> None:
        ok = False
        detail = ""
        status = None
        daemon_status = "unknown"
        try:
            res = self._fn()
            if isinstance(res, tuple):
                ok = bool(res[0]) if len(res) >= 1 else False
                detail = str(res[1]) if len(res) >= 2 else ""
            if not self._shutdown_event.is_set():
                status = get_privilege_status()
                daemon_status = get_daemon_service_status()
        except Exception as e:
            ok = False
            detail = str(e)
            if not self._shutdown_event.is_set():
                try:
                    status = get_privilege_status()
                    daemon_status = get_daemon_service_status()
                except Exception:
                    status = None
        finally:
            self._active = False
            self._safe_emit(
                self.action_finished,
                self._action,
                ok,
                detail,
                self._payload,
                status,
                daemon_status,
            )


class PrivilegeController(QObject):
    """管理员权限、免 UAC 计划任务、开机自启与桌面快捷方式控制器。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._w = window
        self._priv_state: tuple[bool, bool, bool, bool] = (is_windows_admin(), False, False, False)
        self._daemon_status: str = "unknown"
        self._check_worker: _PrivilegeCheckWorker | None = None
        self._action_worker: _PrivilegeActionWorker | None = None
        self._refresh_pending = False
        self._last_refresh_mono = 0.0

    @property
    def priv_state(self) -> tuple[bool, bool, bool, bool]:
        return self._priv_state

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
        for attr in ("_check_worker", "_action_worker"):
            w = getattr(self, attr, None)
            if w is not None:
                w.shutdown()
                setattr(self, attr, None)

    def _prepare_icon_path(self) -> Path | None:
        """export_ico 使用 Qt 绘图，必须在主线程提前生成供后台线程创建/升级快捷方式使用。"""
        if not getattr(sys, "frozen", False):
            return export_ico(get_app_base_dir() / "assets" / "app.ico")
        return None

    def apply_ui(self) -> None:
        w = self._w
        admin_now, task_ok, path_valid, auto_ok = self._priv_state
        w.settings_page.update_privilege_display(admin_now, task_ok, path_valid, auto_ok, w._theme)
        w.tray_autostart_action.blockSignals(True)
        w.tray_autostart_action.setChecked(auto_ok)
        w.tray_autostart_action.blockSignals(False)

    def _set_busy(self, busy: bool) -> None:
        self._w.settings_page.set_privilege_busy(busy)
        self._w.tray_autostart_action.setEnabled(not busy)

    def refresh(self, force: bool = False) -> None:
        if self._w._force_quit:
            return
        if self._action_worker and self._action_worker.isRunning():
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

    def _on_status_ready(
        self,
        admin_now: bool,
        task_ok: bool,
        path_valid: bool,
        auto_ok: bool,
        daemon_status: str,
    ) -> None:
        self._priv_state = (admin_now, task_ok, path_valid, auto_ok)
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

    def _cleanup_action_worker(self, worker: QObject) -> None:
        if self._action_worker is worker:
            self._action_worker = None
        worker.deleteLater()

    def _run_action(
        self,
        action: str,
        fn: Callable[[], tuple[bool, str]],
        status_msg_key: str | None = None,
        payload: object = None,
    ) -> None:
        if self._w._force_quit:
            return
        if self._action_worker and self._action_worker.isRunning():
            return
        self._set_busy(True)
        if status_msg_key:
            self._w.status_msg.setText(self._w._t(status_msg_key))

        worker = _PrivilegeActionWorker(action=action, fn=fn, payload=payload, parent=self)
        worker.action_finished.connect(self._on_action_finished, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._cleanup_action_worker(wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._action_worker = worker
        worker.start()

    def _relaunch_and_quit(self, launch_fn: Callable[[], bool]) -> bool:
        """重启过渡：先立即隐藏当前窗口与托盘，避免新旧实例在交接瞬间出现双窗口重叠。"""
        w = self._w
        if w._is_kernel_op_running():
            return False

        w.hide()
        w.tray_icon.hide()
        QApplication.processEvents()

        if w._release_mutex_cb:
            w._release_mutex_cb()
        if launch_fn():
            w._skip_low_fan_quit_check = True
            w._quit_app()
            return True

        if w._reacquire_mutex_cb:
            w._reacquire_mutex_cb()
        w.tray_icon.show()
        w.showNormal()
        w.raise_()
        w.activateWindow()
        return False

    def _on_action_finished(
        self,
        action: str,
        ok: bool,
        detail: str,
        payload: object,
        status: object,
        daemon_status: str,
    ) -> None:
        w = self._w
        if isinstance(status, tuple) and len(status) == 4:
            self._priv_state = status
            self._last_refresh_mono = time.monotonic()
        if daemon_status:
            self._daemon_status = daemon_status
        self._set_busy(False)
        self.apply_ui()
        w.settings_page.set_uninstall_available(w._cli_found or self.daemon_installed)

        if action == "deploy":
            if not ok:
                if detail != "cancelled":
                    w._show_info(
                        w._t("dlg_admin_needed_title"),
                        w._t("err_deploy_failed", detail=w._format_action_detail(detail) or w._t("err_unknown")),
                    )
                else:
                    w.status_msg.setText(w._t("status_ready"))
                return

            upgraded = detail == "upgraded_shortcut"
            if not is_windows_admin():
                msg_key = "dlg_acquire_relaunch_upgraded_msg" if upgraded else "dlg_acquire_relaunch_msg"
                relaunch, _ = w._show_confirm(
                    w._t("dlg_acquire_done_title"),
                    w._t(msg_key),
                )
                if relaunch and self._relaunch_and_quit(relaunch_elevated_via_task):
                    return
            else:
                msg_key = "dlg_acquire_ready_upgraded_msg" if upgraded else "dlg_acquire_ready_msg"
                w._show_info(
                    w._t("dlg_acquire_done_title"),
                    w._t(msg_key),
                )
            return

        if action == "revoke":
            clear_reg = bool(payload)
            if ok:
                if clear_reg:
                    w._registry_cleared = True
                    w.status_msg.setText(w._t("msg_revoke_done"))
                    w._quit_app()
                    return

                if is_windows_admin():
                    reopen, _ = ModernDialog(
                        parent=w,
                        title=w._t("dlg_revoke_done_title"),
                        message=w._t("dlg_revoke_relaunch_msg"),
                        is_dark=w._theme.is_dark,
                        font_family=w._font_family,
                        confirm_text=w._t("btn_reopen_standard"),
                        cancel_text=w._t("btn_later_close"),
                    ).run()
                    if reopen:
                        if self._relaunch_and_quit(relaunch_as_standard_user):
                            return
                        w.status_msg.setText(w._t("msg_reopen_standard_failed"))
                        w._show_info(
                            w._t("dlg_revoke_done_title"),
                            w._t("msg_reopen_standard_failed"),
                        )
                    else:
                        w.status_msg.setText(w._t("msg_revoke_done_reopen"))
                else:
                    w.status_msg.setText(w._t("msg_revoke_done"))
            elif detail != "cancelled":
                w._show_info(
                    w._t("dlg_revoke_title"),
                    w._t("err_revoke_failed", detail=w._format_action_detail(detail) or w._t("err_unknown")),
                )
            else:
                w.status_msg.setText(w._t("status_ready"))
            return

        if action == "shortcut":
            _, task_ok, path_valid, _ = self._priv_state
            is_uac_free = bool(task_ok and path_valid)
            title_key = "btn_create_shortcut" if is_uac_free else "btn_create_shortcut_std"
            if ok:
                w.status_msg.setText(w._t("msg_shortcut_created", path=detail))
                msg_key = "dlg_shortcut_created_msg" if is_uac_free else "dlg_shortcut_created_std_msg"
                w._show_info(w._t(title_key), w._t(msg_key, path=detail))
            else:
                w._show_info(
                    w._t(title_key),
                    w._t("err_shortcut_failed", detail=w._format_action_detail(detail) or w._t("err_unknown")),
                )
            return

        if action == "autostart":
            desired = bool(payload)
            if ok:
                w.status_msg.setText(
                    w._t("msg_autostart_enabled" if desired else "msg_autostart_disabled")
                )
            else:
                w._show_info(w._t("cb_autostart"), w._format_action_detail(detail) or w._t("err_op_failed"))
            return

        if action == "start_minimized":
            if not ok and detail != "skipped":
                w._show_info(
                    w._t("cb_start_minimized"),
                    w._format_action_detail(detail) or w._t("err_op_failed"),
                )

    def on_acquire_admin_clicked(self) -> None:
        w = self._w
        if self._action_worker and self._action_worker.isRunning():
            return
        ok_confirm, want_autostart = w._show_confirm(
            w._t("dlg_acquire_confirm_title"),
            w._t("dlg_acquire_confirm_msg"),
            checkbox_text=w._t("dlg_acquire_autostart_cb"),
            checkbox_checked=True,
        )
        if not ok_confirm:
            return

        start_minimized = w.settings_page.start_minimized_cb.isChecked()
        ico_path = self._prepare_icon_path()
        lang = w._lang
        self._run_action(
            "deploy",
            lambda a=want_autostart, m=start_minimized, p=ico_path, lg=lang: deploy_privilege_task(
                also_autostart=a,
                start_minimized=m,
                icon_path=p,
                lang=lg,
            ),
            status_msg_key="msg_priv_deploying",
        )

    def on_revoke_admin_clicked(self) -> None:
        w = self._w
        if self._action_worker and self._action_worker.isRunning():
            return
        confirmed, clear_reg = ModernDialog(
            parent=w,
            title=w._t("dlg_revoke_title"),
            message=w._t("dlg_revoke_msg"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("btn_revoke_confirm"),
            confirm_text_checked=w._t("btn_revoke_and_exit"),
            cancel_text=w._t("dlg_cancel"),
            danger=True,
            checkbox_text=w._t("dlg_revoke_clear_reg"),
            checkbox_note=w._t("dlg_revoke_clear_reg_note"),
        ).run()
        if not confirmed:
            return

        ico_path = self._prepare_icon_path()
        lang = w._lang
        self._run_action(
            "revoke",
            lambda c=clear_reg, p=ico_path, lg=lang: revoke_admin_privileges(
                clear_registry=c,
                icon_path=p,
                lang=lg,
            ),
            status_msg_key="msg_priv_revoking",
            payload=clear_reg,
        )

    def on_create_shortcut_clicked(self) -> None:
        w = self._w
        if self._action_worker and self._action_worker.isRunning():
            return

        ico_path = self._prepare_icon_path()
        lang = w._lang
        self._run_action(
            "shortcut",
            lambda p=ico_path, lg=lang: create_desktop_shortcut(icon_path=p, lang=lg),
            status_msg_key="msg_shortcut_creating",
        )

    def on_toggle_autostart(self, desired: bool) -> None:
        w = self._w
        if self._action_worker and self._action_worker.isRunning():
            self.apply_ui()
            return
        if not is_windows_admin():
            self.apply_ui()
            w._show_info(w._t("dlg_admin_needed_title"), w._t("dlg_admin_autostart_msg"))
            return

        start_minimized = w.settings_page.start_minimized_cb.isChecked()
        self._run_action(
            "autostart",
            lambda d=desired, m=start_minimized: set_autostart_enabled(d, start_minimized=m),
            status_msg_key="msg_autostart_updating",
            payload=desired,
        )

    def on_start_minimized_toggled(self, checked: bool) -> None:
        w = self._w
        w._save_setting("start_minimized", checked, user_action=True)
        if not is_windows_admin():
            return
        if self._action_worker and self._action_worker.isRunning():
            return
        self._run_action(
            "start_minimized",
            lambda c=checked: (
                set_autostart_enabled(True, start_minimized=c)
                if is_autostart_enabled()
                else (True, "skipped")
            ),
        )
