from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from core.updater import (
    DEFAULT_UPDATE_FREQ,
    GITHUB_RELEASES_PAGE,
    AssetDownloadWorker,
    ExtractZipWorker,
    KernelScriptWorker,
    ReleaseInfo,
    UpdateCheckWorker,
    compare_versions,
    extract_version_from_info,
    find_local_kernel_script,
    get_existing_kernel_repo_dir,
    should_auto_check,
)
from ui.widgets import BusyWaitDialog, ModernDialog

if TYPE_CHECKING:
    from ui.main_window import MainWindow

# 安装内核或重启服务后，等待守护进程命名管道就绪的静默重试参数
_POST_INSTALL_PROBE_DELAY_MS = 1200
_POST_INSTALL_PROBE_MAX_RETRIES = 6

# 断网或请求异常时，自动检查更新的阶梯退避冷却（10 分钟 -> 30 分钟 -> 60 分钟封顶）
_AUTO_UPDATE_BACKOFF_SECS: tuple[int, ...] = (600, 1800, 3600)


def reveal_file_in_explorer(file_path: str) -> None:
    p = Path(file_path)
    if sys.platform == "win32" and p.exists():
        if p.is_dir():
            subprocess.Popen(["explorer", str(p)])
        else:
            subprocess.Popen(["explorer", f"/select,{p}"])
    else:
        target = p if p.is_dir() else (p.parent if p.exists() else Path.home() / "Downloads")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))


class UpdateController(QObject):
    """内核版本检测、多链路下载、后台解压、静默安装/卸载与就绪探测控制器。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._w = window
        self._local_version: str | None = None
        self._latest_release: ReleaseInfo | None = None
        self._has_new_release = False
        self._last_download_failed = False
        self._pending_download_action: str | None = None  # "install" | "uninstall" | None
        self._kernel_repo_dir: Path | None = get_existing_kernel_repo_dir()

        self._awaiting_daemon_ready = False
        self._post_install_probe_retries = 0
        self._auto_check_fail_streak = 0
        self._next_auto_check_mono = 0.0

        self._update_worker: UpdateCheckWorker | None = None
        self._download_worker: AssetDownloadWorker | None = None
        self._extract_worker: ExtractZipWorker | None = None
        self._script_worker: KernelScriptWorker | None = None
        self._wait_dialog: BusyWaitDialog | None = None

        self._update_check_timer = QTimer(self)
        self._update_check_timer.setInterval(3600 * 1000)
        self._update_check_timer.timeout.connect(lambda: self.maybe_auto_check(is_startup=False))
        self._update_check_timer.start()

    @property
    def is_kernel_op_running(self) -> bool:
        return bool(
            (self._script_worker and self._script_worker.isRunning())
            or (self._extract_worker and self._extract_worker.isRunning())
        )

    @property
    def awaiting_daemon_ready(self) -> bool:
        return self._awaiting_daemon_ready

    @property
    def has_new_release(self) -> bool:
        return self._has_new_release

    @property
    def has_latest_release(self) -> bool:
        return self._latest_release is not None

    def set_local_version(self, version: str | None) -> None:
        self._local_version = version
        self.refresh_version_labels()
        self.refresh_update_status_ui()

    def shutdown(self) -> None:
        self._awaiting_daemon_ready = False
        self._update_check_timer.stop()
        self.close_wait_dialog()
        for attr in ("_download_worker", "_extract_worker", "_update_worker", "_script_worker"):
            worker = getattr(self, attr, None)
            if worker is not None:
                worker.shutdown()
                setattr(self, attr, None)

    def _cleanup_worker(self, attr_name: str, worker: QObject) -> None:
        if getattr(self, attr_name, None) is worker:
            setattr(self, attr_name, None)
        worker.deleteLater()

    # ==================== 居中模态读秒等待窗 ====================

    def _show_wait_dialog(self, title: str, message: str) -> None:
        w = self._w
        elapsed_fmt = w._t("dlg_wait_elapsed_fmt")
        if self._wait_dialog is None:
            self._wait_dialog = BusyWaitDialog(
                parent=w,
                title=title,
                message=message,
                elapsed_fmt=elapsed_fmt,
                is_dark=w._theme.is_dark,
                font_family=w._font_family,
            )
            self._wait_dialog.start_waiting()
        else:
            self._wait_dialog.set_content(title, message, elapsed_fmt, reset_timer=True)
            if not self._wait_dialog.isVisible():
                self._wait_dialog.start_waiting()

    def close_wait_dialog(self) -> None:
        if self._wait_dialog is not None:
            dlg = self._wait_dialog
            self._wait_dialog = None
            dlg.finish_and_close()
            dlg.deleteLater()

    # ==================== 版本与界面状态同步 ====================

    def refresh_local_repo_ui(self) -> None:
        w = self._w
        sp = w.settings_page
        repo_dir = get_existing_kernel_repo_dir()
        self._kernel_repo_dir = repo_dir
        has_local_install = find_local_kernel_script("install.bat") is not None

        sp.btn_reveal_download.setVisible(repo_dir is not None)
        sp.set_local_install_button_visible(has_local_install and not w._cli_found)
        sp.set_uninstall_available(w._cli_found or w._priv_ctrl.daemon_installed)

    def refresh_version_labels(self) -> None:
        w = self._w
        local_txt = f"v{self._local_version}" if self._local_version else w._t("ver_unread")
        if self._local_version:
            w.brand_sub.setText(w._t("brand_sub_ver", ver=self._local_version))
        else:
            w.brand_sub.setText(w._t("brand_sub_default"))

        if self._latest_release:
            remote_txt = f"v{self._latest_release.version}"
            if self._latest_release.published_at:
                remote_txt += f" ({self._latest_release.published_at})"
        else:
            remote_txt = w._t("ver_unchecked")

        w.settings_page.version_summary_lbl.setText(
            w._t("ver_summary_fmt", local=local_txt, remote=remote_txt)
        )

    def refresh_update_status_ui(self) -> None:
        """在切换语言、版本号更新或状态变更时，同步刷新内核管理与更新区域文案。"""
        w = self._w
        sp = w.settings_page
        if self.is_kernel_op_running:
            return

        if self._update_worker and self._update_worker.isRunning():
            sp.btn_check_update.setEnabled(False)
            sp.btn_check_update.setText(w._t("btn_checking"))
            sp.update_status_lbl.setText(w._t("upd_checking_msg"))
            return

        if self._download_worker and self._download_worker.isRunning():
            sp.set_download_button_visible(True)
            sp.btn_download_asset.setText(
                w._t("btn_cancel_download" if sp.btn_download_asset.isEnabled() else "btn_cancelling")
            )
            return

        if not self._latest_release:
            sp.set_download_button_visible(False)
            if w.nav_settings_btn:
                w.nav_settings_btn.setText(w._t("nav_settings"))
            return

        info = self._latest_release
        cmp_result = compare_versions(self._local_version, info.version)
        if info.asset_url and info.asset_name:
            size_mb = f" ({info.asset_size / (1024 * 1024):.1f} MB)" if info.asset_size > 0 else ""
            if cmp_result in (0, 1):
                btn_key = "btn_reinstall_named"
            elif w._cli_found:
                btn_key = "btn_upgrade_named"
            else:
                btn_key = "btn_download_named"
            sp.btn_download_asset.setText(w._t(btn_key, tag=info.tag_name, size=size_mb))
            sp.set_download_button_visible(True)
        else:
            sp.set_download_button_visible(False)

        if cmp_result == -1:
            self._has_new_release = True
            sp.update_status_lbl.setText(w._t("upd_found_new", tag=info.tag_name))
            if w.nav_settings_btn:
                w.nav_settings_btn.setText(w._t("nav_settings_new"))
        elif cmp_result in (0, 1):
            self._has_new_release = False
            sp.update_status_lbl.setText(w._t("upd_up_to_date", tag=info.tag_name))
            if w.nav_settings_btn:
                w.nav_settings_btn.setText(w._t("nav_settings"))
        else:
            self._has_new_release = False
            sp.update_status_lbl.setText(w._t("upd_unknown_local", tag=info.tag_name))
            if w.nav_settings_btn:
                w.nav_settings_btn.setText(w._t("nav_settings"))

    # ==================== 检查更新与下载 ====================

    def _confirm_download_and_install(self, is_upgrade: bool) -> bool:
        w = self._w
        confirmed, _ = ModernDialog(
            parent=w,
            title=w._t("dlg_upgrade_guide_title" if is_upgrade else "dlg_install_guide_title"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("dlg_confirm"),
            cancel_text=w._t("dlg_cancel"),
            sections=[
                ("tile", w._t("dlg_install_guide_sec1_title"), w._t("dlg_install_guide_sec1_body")),
                ("warn", w._t("dlg_install_guide_sec2_title"), w._t("dlg_install_guide_sec2_body")),
            ],
            footer_note=w._t("dlg_install_guide_footer"),
        ).run()
        return confirmed

    def on_oneclick_install_clicked(self) -> None:
        w = self._w
        if (self._download_worker and self._download_worker.isRunning()) or self.is_kernel_op_running:
            w._switch_page(3)
            return

        if not self._confirm_download_and_install(is_upgrade=False):
            return

        w._switch_page(3)
        self._pending_download_action = "install"
        if self._latest_release and self._latest_release.asset_url:
            self._start_asset_download()
        else:
            self.start_update_check(silent=False)

    def maybe_auto_check(self, is_startup: bool = False) -> None:
        w = self._w
        if self._update_worker and self._update_worker.isRunning():
            return
        now_mono = time.monotonic()
        if not is_startup and now_mono < self._next_auto_check_mono:
            return

        enabled = w.settings_page.auto_check_update_cb.isChecked()
        fkey = str(w.settings_page.update_freq_combo.currentData() or DEFAULT_UPDATE_FREQ)
        try:
            last_ts = float(w._settings.value("last_update_check_ts", 0.0) or 0.0)
        except (TypeError, ValueError):
            last_ts = 0.0
        if should_auto_check(enabled, fkey, last_ts, is_startup=is_startup):
            self._next_auto_check_mono = now_mono + _AUTO_UPDATE_BACKOFF_SECS[0]
            self.start_update_check(silent=True)

    def start_update_check(self, silent: bool = False) -> None:
        w = self._w
        sp = w.settings_page
        if self._update_worker and self._update_worker.isRunning():
            if not silent:
                self._update_worker.promote_to_interactive()
                sp.btn_check_update.setEnabled(False)
                sp.btn_check_update.setText(w._t("btn_checking"))
                sp.update_status_lbl.setText(w._t("upd_checking_msg"))
                w.status_msg.setText(w._t("upd_checking_msg"))
            return

        sp.btn_check_update.setEnabled(False)
        sp.btn_check_update.setText(w._t("btn_checking"))
        if not silent:
            sp.update_status_lbl.setText(w._t("upd_checking_msg"))
            w.status_msg.setText(w._t("upd_checking_msg"))

        worker = UpdateCheckWorker(
            silent=silent,
            use_mirror=sp.mirror_cb.isChecked(),
            mirror_prefix=sp.mirror_combo.currentText(),
            lang=w._lang,
            parent=self,
        )
        worker.check_succeeded.connect(self._on_update_check_succeeded, Qt.ConnectionType.QueuedConnection)
        worker.check_failed.connect(self._on_update_check_failed, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._cleanup_worker("_update_worker", wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._update_worker = worker
        worker.start()

    def _on_update_check_succeeded(self, info: ReleaseInfo, silent: bool) -> None:
        w = self._w
        sp = w.settings_page
        self._latest_release = info
        self._last_download_failed = False
        self._auto_check_fail_streak = 0
        self._next_auto_check_mono = 0.0
        w._save_setting("last_update_check_ts", time.time())
        sp.btn_check_update.setEnabled(True)
        sp.btn_check_update.setText(w._t("btn_check_update"))
        self.refresh_version_labels()
        self.refresh_update_status_ui()

        cmp_result = compare_versions(self._local_version, info.version)
        if cmp_result == -1:
            w.status_msg.setText(f"lecoo-control {info.tag_name}")
        elif cmp_result in (0, 1):
            if not silent:
                w.status_msg.setText(w._t("upd_up_to_date", tag=info.tag_name))
        elif not silent:
            w.status_msg.setText(f"GitHub: {info.tag_name}")

        if self._pending_download_action:
            if info.asset_url and info.asset_name:
                self._start_asset_download()
            else:
                self._pending_download_action = None
                self.open_release_page()

    def _on_update_check_failed(self, error_msg: str, silent: bool) -> None:
        w = self._w
        self._pending_download_action = None
        sp = w.settings_page
        sp.btn_check_update.setEnabled(True)
        sp.btn_check_update.setText(w._t("btn_check_update"))
        if silent:
            idx = min(self._auto_check_fail_streak, len(_AUTO_UPDATE_BACKOFF_SECS) - 1)
            cooldown = _AUTO_UPDATE_BACKOFF_SECS[idx]
            self._auto_check_fail_streak = min(
                self._auto_check_fail_streak + 1,
                len(_AUTO_UPDATE_BACKOFF_SECS),
            )
            self._next_auto_check_mono = time.monotonic() + cooldown
        else:
            sp.update_status_lbl.setText(error_msg)
            w.status_msg.setText(error_msg)

    def open_release_page(self) -> None:
        url = self._latest_release.html_url if self._latest_release else GITHUB_RELEASES_PAGE
        QDesktopServices.openUrl(QUrl(url))

    def on_download_or_cancel(self) -> None:
        w = self._w
        sp = w.settings_page
        if self._download_worker and self._download_worker.isRunning():
            self._pending_download_action = None
            self._download_worker.cancel()
            sp.btn_download_asset.setEnabled(False)
            sp.btn_download_asset.setText(w._t("btn_cancelling"))
            return

        if self.is_kernel_op_running:
            return

        if not self._latest_release or not self._latest_release.asset_url or not self._latest_release.asset_name:
            self.open_release_page()
            return

        if not self._last_download_failed:
            if not self._confirm_download_and_install(is_upgrade=w._cli_found):
                return

        self._pending_download_action = "install"
        self._start_asset_download()

    def _start_asset_download(self) -> None:
        w = self._w
        sp = w.settings_page
        if self._download_worker and self._download_worker.isRunning():
            return
        if not self._latest_release or not self._latest_release.asset_url or not self._latest_release.asset_name:
            self._pending_download_action = None
            self.open_release_page()
            return

        self._last_download_failed = False
        sp.set_download_button_visible(True)
        sp.download_progress.setRange(0, 100)
        sp.download_progress.setValue(0)
        sp.download_progress.setVisible(True)
        sp.btn_download_asset.setEnabled(True)
        sp.btn_download_asset.setText(w._t("btn_cancel_download"))
        sp.update_status_lbl.setText(w._t("upd_downloading", name=self._latest_release.asset_name))
        w.status_msg.setText(w._t("upd_downloading", name=self._latest_release.asset_name))

        worker = AssetDownloadWorker(
            self._latest_release.asset_url,
            self._latest_release.asset_name,
            use_mirror=sp.mirror_cb.isChecked(),
            mirror_prefix=sp.mirror_combo.currentText(),
            expected_size=self._latest_release.asset_size,
            lang=w._lang,
            parent=self,
        )
        worker.progress_changed.connect(self._on_download_progress, Qt.ConnectionType.QueuedConnection)
        worker.download_finished.connect(self._on_download_finished, Qt.ConnectionType.QueuedConnection)
        worker.download_failed.connect(self._on_download_failed, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._cleanup_worker("_download_worker", wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._download_worker = worker
        worker.start()

    def _on_download_progress(self, downloaded: int, total: int) -> None:
        w = self._w
        sp = w.settings_page
        cur_mb = downloaded / (1024 * 1024)
        if total > 0:
            pct = min(100, int(downloaded * 100 / total))
            sp.download_progress.setRange(0, 100)
            sp.download_progress.setValue(pct)
            sp.update_status_lbl.setText(
                w._t("upd_dl_progress", cur=cur_mb, tot=total / (1024 * 1024), pct=pct)
            )
        else:
            sp.download_progress.setRange(0, 0)
            sp.update_status_lbl.setText(w._t("upd_dl_progress_unk", cur=cur_mb))

    def _on_download_finished(self, zip_path: str) -> None:
        self._last_download_failed = False
        sp = self._w.settings_page
        sp.download_progress.setRange(0, 100)
        sp.download_progress.setValue(100)

        action = self._pending_download_action or ""
        self._pending_download_action = None
        self._launch_extract_zip(zip_path, remove_zip=True, action=action)

    def _on_download_failed(self, error_msg: str) -> None:
        w = self._w
        self._pending_download_action = None
        self._last_download_failed = True
        sp = w.settings_page
        sp.download_progress.setVisible(False)
        sp.btn_download_asset.setEnabled(True)
        if self._latest_release and self._latest_release.asset_name:
            sp.btn_download_asset.setText(
                w._t("btn_retry_download", name=self._latest_release.asset_name)
            )
        else:
            sp.btn_download_asset.setText(w._t("btn_download_asset"))
        sp.update_status_lbl.setText(error_msg)
        w.status_msg.setText(error_msg)

    # ==================== 解压、安装与卸载内核 ====================

    def _launch_extract_zip(self, zip_path: str | Path, remove_zip: bool, action: str) -> None:
        w = self._w
        if self._extract_worker and self._extract_worker.isRunning():
            return

        sp = w.settings_page
        sp.set_kernel_busy(True)
        w.btn_oneclick_install.setEnabled(False)
        sp.update_status_lbl.setText(w._t("upd_extracting"))
        w.status_msg.setText(w._t("upd_extracting"))
        self._show_wait_dialog(w._t("dlg_wait_extract_title"), w._t("dlg_wait_extract_body"))

        worker = ExtractZipWorker(zip_path, remove_zip=remove_zip, action=action, parent=self)
        worker.extract_succeeded.connect(self._on_extract_succeeded, Qt.ConnectionType.QueuedConnection)
        worker.extract_failed.connect(self._on_extract_failed, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._cleanup_worker("_extract_worker", wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._extract_worker = worker
        worker.start()

    def _on_extract_succeeded(
        self,
        action: str,
        target_dir_str: str,
        install_bat_str: str,
        uninstall_bat_str: str,
    ) -> None:
        w = self._w
        sp = w.settings_page
        self._kernel_repo_dir = Path(target_dir_str)
        self.refresh_local_repo_ui()
        sp.download_progress.setVisible(False)
        sp.update_status_lbl.setText(w._t("upd_dl_done", path=target_dir_str))
        w.status_msg.setText(w._t("msg_kernel_repo_saved"))

        if action == "install" and install_bat_str:
            self._launch_kernel_script(Path(install_bat_str), action="install")
            return

        self.close_wait_dialog()
        sp.set_kernel_busy(False)
        w.btn_oneclick_install.setEnabled(True)
        self.refresh_update_status_ui()

        if action == "install":
            w._show_info(
                w._t("btn_download_asset"),
                w._t("install_no_bat_msg", dir=target_dir_str),
            )
            reveal_file_in_explorer(target_dir_str)
            return

        if action == "uninstall":
            if uninstall_bat_str:
                self._confirm_and_run_uninstall(Path(uninstall_bat_str))
            else:
                w._show_info(w._t("btn_uninstall_kernel"), w._t("err_no_uninstall_in_zip"))
                reveal_file_in_explorer(target_dir_str)

    def _on_extract_failed(self, action: str, detail: str) -> None:
        w = self._w
        self.close_wait_dialog()
        sp = w.settings_page
        sp.set_kernel_busy(False)
        w.btn_oneclick_install.setEnabled(True)
        sp.download_progress.setVisible(False)
        self.refresh_update_status_ui()
        title_key = "btn_uninstall_kernel" if action == "uninstall" else "btn_download_asset"
        w._show_info(w._t(title_key), w._t("err_extract_failed", detail=detail))

    def on_install_local_clicked(self) -> None:
        w = self._w
        if self.is_kernel_op_running or (self._download_worker and self._download_worker.isRunning()):
            return
        install_bat = find_local_kernel_script("install.bat")
        if install_bat is None:
            self.refresh_local_repo_ui()
            return

        confirmed, _ = ModernDialog(
            parent=w,
            title=w._t("dlg_local_install_title"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("dlg_confirm"),
            cancel_text=w._t("dlg_cancel"),
            sections=[
                ("tile", w._t("dlg_local_install_sec1_title"), w._t("dlg_local_install_sec1_body")),
                ("warn", w._t("dlg_local_install_sec2_title"), w._t("dlg_local_install_sec2_body")),
            ],
        ).run()
        if not confirmed:
            return
        self._launch_kernel_script(install_bat, action="install")

    def on_uninstall_kernel_clicked(self) -> None:
        w = self._w
        if self.is_kernel_op_running or (self._download_worker and self._download_worker.isRunning()):
            return

        if not w._cli_found and not w._priv_ctrl.daemon_installed:
            self.refresh_local_repo_ui()
            w._show_info(w._t("btn_uninstall_kernel"), w._t("msg_uninstall_not_installed"))
            return

        extra_dirs: list[Path] = []
        if w.runner.resolved_path:
            p = Path(w.runner.resolved_path)
            if p.is_file():
                extra_dirs.append(p.parent)

        uninstall_bat = find_local_kernel_script("uninstall.bat", extra_dirs=extra_dirs)
        if uninstall_bat is not None:
            self._confirm_and_run_uninstall(uninstall_bat)
            return

        choice, _ = ModernDialog(
            parent=w,
            title=w._t("dlg_uninstall_missing_title"),
            message=w._t("dlg_uninstall_missing_msg"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("btn_auto_download_uninstall"),
            extra_text=w._t("btn_browse_local_uninstall"),
            cancel_text=w._t("dlg_cancel"),
        ).run_choice()

        if choice == "confirm":
            self._pending_download_action = "uninstall"
            if self._latest_release and self._latest_release.asset_url:
                self._start_asset_download()
            else:
                self.start_update_check(silent=False)
            return

        if choice == "extra":
            filt = (
                "Uninstall Script / Release ZIP (uninstall.bat *.zip);;Batch Script (*.bat);;ZIP Archive (*.zip);;All Files (*)"
                if sys.platform == "win32"
                else "All Files (*)"
            )
            chosen, _ = QFileDialog.getOpenFileName(
                w,
                w._t("dlg_browse_uninstall_title"),
                "",
                filt,
            )
            if not chosen:
                return
            chosen_path = Path(chosen)
            suffix = chosen_path.suffix.lower()
            if suffix == ".zip":
                self._launch_extract_zip(chosen_path, remove_zip=False, action="uninstall")
                return

            if suffix == ".bat" and chosen_path.name.lower() != "install.bat":
                self._confirm_and_run_uninstall(chosen_path)
                return

            w._show_info(w._t("btn_uninstall_kernel"), w._t("err_invalid_uninstall_file"))

    def _confirm_and_run_uninstall(self, uninstall_bat: Path) -> None:
        w = self._w
        confirmed, _ = ModernDialog(
            parent=w,
            title=w._t("dlg_uninstall_title"),
            is_dark=w._theme.is_dark,
            font_family=w._font_family,
            confirm_text=w._t("dlg_uninstall_confirm_btn"),
            cancel_text=w._t("dlg_cancel"),
            danger=True,
            sections=[
                ("warn", w._t("dlg_uninstall_sec1_title"), w._t("dlg_uninstall_sec1_body")),
                ("tile", w._t("dlg_uninstall_sec2_title"), w._t("dlg_uninstall_sec2_body")),
            ],
            footer_note=w._t("dlg_uninstall_footer"),
        ).run()
        if not confirmed:
            return
        self._launch_kernel_script(uninstall_bat, action="uninstall")

    def _launch_kernel_script(self, bat_path: Path, action: str) -> None:
        w = self._w
        if self._script_worker and self._script_worker.isRunning():
            return

        # 暂停轮询并清空静默队列，避免安装/卸载期间 GUI 拉起 lecoo-ctrl 造成文件占用
        self._awaiting_daemon_ready = False
        w._live_timer.stop()
        w.runner.clear_pending_silent_tasks()

        sp = w.settings_page
        sp.set_kernel_busy(True)
        w.btn_oneclick_install.setEnabled(False)
        busy_msg = w._t("msg_kernel_installing" if action == "install" else "msg_kernel_uninstalling")
        sp.update_status_lbl.setText(busy_msg)
        w.status_msg.setText(busy_msg)

        if action == "install":
            self._show_wait_dialog(w._t("dlg_wait_install_title"), w._t("dlg_wait_install_body"))
        else:
            self._show_wait_dialog(w._t("dlg_wait_uninstall_title"), w._t("dlg_wait_uninstall_body"))

        worker = KernelScriptWorker(bat_path, action=action, parent=self)
        worker.script_finished.connect(self._on_kernel_script_finished, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda wk=worker: self._cleanup_worker("_script_worker", wk),
            Qt.ConnectionType.QueuedConnection,
        )
        self._script_worker = worker
        worker.start()

    def begin_daemon_ready_probe(
        self,
        delay_ms: int = _POST_INSTALL_PROBE_DELAY_MS,
        max_retries: int = _POST_INSTALL_PROBE_MAX_RETRIES,
    ) -> None:
        """静默探测守护进程命名管道就绪，就绪后自动拉齐全部硬件数据并恢复前台轮询。"""
        w = self._w
        if w._force_quit or w._dry_run or not w._cli_found:
            self._awaiting_daemon_ready = False
            w._update_live_timer_state()
            return
        self._awaiting_daemon_ready = True
        self._post_install_probe_retries = max(1, int(max_retries))
        self._schedule_post_install_probe(delay_ms)

    def _schedule_post_install_probe(self, delay_ms: int = _POST_INSTALL_PROBE_DELAY_MS) -> None:
        w = self._w
        if w._force_quit or w._dry_run or not w._cli_found:
            self._awaiting_daemon_ready = False
            return
        QTimer.singleShot(delay_ms, self._run_post_install_probe)

    def _run_post_install_probe(self) -> None:
        w = self._w
        if w._force_quit or not self._awaiting_daemon_ready:
            return
        if w._dry_run or not w._cli_found or self.is_kernel_op_running:
            self._awaiting_daemon_ready = False
            return
        w._exec(["info"], tag="post_install_probe", silent=True, timeout_ms=4000)

    def handle_post_install_probe_result(self, exit_code: int, output: str, is_dry_ok: bool) -> None:
        w = self._w
        if exit_code == 0 and output and not is_dry_ok:
            self._awaiting_daemon_ready = False
            self._post_install_probe_retries = 0
            ver = extract_version_from_info(output)
            if ver:
                self.set_local_version(ver)
            w._refresh_all()
            w._update_live_timer_state()
        elif (
            self._awaiting_daemon_ready
            and self._post_install_probe_retries > 0
            and not w._force_quit
            and w._cli_found
            and not w._dry_run
        ):
            self._post_install_probe_retries -= 1
            self._schedule_post_install_probe(_POST_INSTALL_PROBE_DELAY_MS)
        else:
            self._awaiting_daemon_ready = False
            self._post_install_probe_retries = 0
            if w._cli_found and not w._dry_run:
                w._refresh_all()
                w._update_live_timer_state()

    def _append_kernel_script_log(self, action: str, log_text: str) -> None:
        if not log_text:
            return
        tag = "INSTALL" if action == "install" else "UNINSTALL"
        tp = self._w.terminal_page
        tp.append_log(f"--- [{tag}] lecoo-control ---")
        for line in log_text.splitlines():
            tp.append_log(line)
        tp.append_log(f"--- [{tag} END] ---")

    def _on_kernel_script_finished(self, action: str, ok: bool, detail: str, log_text: str) -> None:
        w = self._w
        self.close_wait_dialog()
        sp = w.settings_page
        sp.set_kernel_busy(False)
        w.btn_oneclick_install.setEnabled(True)
        self._append_kernel_script_log(action, log_text)

        if detail == "cancelled":
            w.status_msg.setText(w._t("status_ready"))
            self.refresh_update_status_ui()
            w._update_live_timer_state()
            return

        low_log = log_text.lower()
        explicit_fail = (
            "[fail]" in low_log
            or "installation failed" in low_log
            or detail == "timeout"
        )

        if action == "install":
            self._awaiting_daemon_ready = True
            w._detect_environment(manual=False)
            w._priv_ctrl.refresh(force=True)
            if (ok or (w._cli_found and not explicit_fail)) and w._cli_found:
                w._priv_ctrl.daemon_installed = True
                sp.download_progress.setVisible(False)
                has_warn = ("[warn]" in low_log) or (not ok)
                msg = w._t("install_done_warn_msg" if has_warn else "install_done_msg")
                w.status_msg.setText(msg)
                self.refresh_local_repo_ui()
                self.refresh_update_status_ui()
                self.begin_daemon_ready_probe(_POST_INSTALL_PROBE_DELAY_MS, _POST_INSTALL_PROBE_MAX_RETRIES)
                w._show_info(w._t("card_update"), msg)
            else:
                self._awaiting_daemon_ready = False
                err_detail = w._format_action_detail(detail) or w._t("err_unknown")
                msg = w._t("install_failed_msg", detail=err_detail)
                w.status_msg.setText(msg)
                sp.update_status_lbl.setText(msg)
                self.refresh_local_repo_ui()
                w._update_live_timer_state()
                w._show_info(w._t("card_update"), msg)
            return

        # action == "uninstall"
        self._awaiting_daemon_ready = False
        w._detect_environment(manual=False)
        w._priv_ctrl.refresh(force=True)

        needs_reboot = (
            "after reboot" in low_log
            or "pending" in low_log
            or "[warn]" in low_log
        )
        if ok or (not w._cli_found and not explicit_fail):
            w._priv_ctrl.daemon_installed = False
            self._local_version = None
            self._has_new_release = False
            self.refresh_version_labels()
            self.refresh_local_repo_ui()
            self.refresh_update_status_ui()
            msg = w._t("uninstall_done_reboot_msg" if needs_reboot else "uninstall_done_msg")
            w.status_msg.setText(msg)
            w._show_info(w._t("btn_uninstall_kernel"), msg)
        else:
            err_detail = w._format_action_detail(detail) or w._t("err_unknown")
            msg = w._t("uninstall_failed_msg", detail=err_detail)
            w.status_msg.setText(msg)
            sp.update_status_lbl.setText(msg)
            self.refresh_local_repo_ui()
            w._show_info(w._t("btn_uninstall_kernel"), msg)

    def reveal_kernel_repo_dir(self) -> None:
        target = get_existing_kernel_repo_dir() or self._kernel_repo_dir
        if target and target.exists():
            reveal_file_in_explorer(str(target))