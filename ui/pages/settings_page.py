from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QEvent, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.i18n import UPDATE_INTERVAL_OPTIONS, tr
from core.updater import DEFAULT_MIRRORS, DEFAULT_UPDATE_FREQ
from ui.styles import ThemePalette
from ui.widgets import ModernCheckBox, ModernComboBox, SurfaceCard

class SettingsPage(QWidget):
    """设置与更新页面：内核更新、权限/启动/托盘、供电场景联动、按页自动刷新、CLI 路径配置。"""

    language_selected = Signal(str)
    check_update_requested = Signal()
    download_or_cancel_requested = Signal()
    install_downloaded_requested = Signal()
    uninstall_kernel_requested = Signal()
    reveal_downloaded_requested = Signal()
    open_release_page_requested = Signal()
    auto_update_toggled = Signal(bool)
    update_freq_changed = Signal(str)
    mirror_toggled = Signal(bool)
    mirror_url_changed = Signal(str)
    acquire_admin_requested = Signal()
    revoke_admin_requested = Signal()
    create_shortcut_requested = Signal()
    autostart_toggled = Signal(bool)
    start_minimized_toggled = Signal(bool)
    minimize_to_tray_toggled = Signal(bool)
    page_refresh_interval_changed = Signal(str, int)
    cli_path_edited = Signal(str)
    browse_cli_requested = Signal()
    redetect_cli_requested = Signal()

    def __init__(
        self,
        auto_update: bool,
        update_freq: str,
        use_mirror: bool,
        mirror_url: str,
        start_minimized: bool,
        minimize_to_tray: bool,
        cli_path: str,
        refresh_battery: int = 5,
        refresh_thermal: int = 2,
        refresh_lighting: int = 5,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._lang = "zh"
        self._pulse_anim: QVariantAnimation | None = None
        self._pulse_target: QWidget | None = None
        self._priv_busy = False
        self._can_revoke_admin = False
        self._kernel_busy = False
        self._can_uninstall_kernel = False
        self._download_btn_visible = False
        self._install_btn_visible = False
        self._last_emitted_mirror = (mirror_url or DEFAULT_MIRRORS[0]).strip()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(16)

        # ---- 顶栏 + 右上角中英文切换 ----
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_lbl = QLabel("")
        self.title_lbl.setProperty("pageTitle", True)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setProperty("pageSub", True)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.sub_lbl)

        lang_frame = QFrame()
        lang_frame.setProperty("segmentBar", True)
        lang_frame.setCursor(Qt.CursorShape.PointingHandCursor)
        lang_frame.installEventFilter(self)
        self._lang_frame = lang_frame

        lang_h = QHBoxLayout(lang_frame)
        lang_h.setContentsMargins(2, 2, 2, 2)
        lang_h.setSpacing(2)

        self.lang_group = QButtonGroup(self)
        self.lang_group.setExclusive(True)

        self.btn_lang_zh = QPushButton("中文")
        self.btn_lang_zh.setCheckable(True)
        self.btn_lang_zh.setProperty("segmentBtn", True)
        self.btn_lang_zh.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.btn_lang_zh.clicked.connect(self._toggle_language)

        self.btn_lang_en = QPushButton("EN")
        self.btn_lang_en.setCheckable(True)
        self.btn_lang_en.setProperty("segmentBtn", True)
        self.btn_lang_en.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.btn_lang_en.clicked.connect(self._toggle_language)

        self.lang_group.addButton(self.btn_lang_zh)
        self.lang_group.addButton(self.btn_lang_en)
        lang_h.addWidget(self.btn_lang_zh)
        lang_h.addWidget(self.btn_lang_en)

        header.addLayout(title_col, 1)
        header.addWidget(lang_frame, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        # ---- 卡片 1：lecoo-control 内核与更新（含进度条动态更新，关闭软渲染投影）----
        upd_card = SurfaceCard(elevated=False)
        uv = QVBoxLayout(upd_card)
        uv.setContentsMargins(20, 16, 20, 16)
        uv.setSpacing(11)

        self.card_update_lbl = QLabel("")
        self.card_update_lbl.setProperty("sectionTitle", True)
        uv.addWidget(self.card_update_lbl)

        upd_top = QHBoxLayout()
        upd_top.setSpacing(12)

        ver_col = QVBoxLayout()
        ver_col.setSpacing(3)
        self.version_summary_lbl = QLabel("")
        self.version_summary_lbl.setProperty("cardTitle", True)
        self.update_status_lbl = QLabel("")
        self.update_status_lbl.setProperty("muted", True)
        self.update_status_lbl.setWordWrap(True)
        ver_col.addWidget(self.version_summary_lbl)
        ver_col.addWidget(self.update_status_lbl)

        self.btn_check_update = QPushButton("")
        self.btn_check_update.setProperty("primary", True)
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_update.clicked.connect(self.check_update_requested.emit)

        upd_top.addLayout(ver_col, 1)
        upd_top.addWidget(self.btn_check_update)
        uv.addLayout(upd_top)

        self.download_progress = QProgressBar()
        self.download_progress.setRange(0, 100)
        self.download_progress.setValue(0)
        self.download_progress.setTextVisible(False)
        self.download_progress.setVisible(False)
        uv.addWidget(self.download_progress)

        # 主操作行（按需显隐：一键下载安装/升级、使用本地源安装）
        self.upd_primary_row = QWidget()
        primary_h = QHBoxLayout(self.upd_primary_row)
        primary_h.setContentsMargins(0, 0, 0, 0)
        primary_h.setSpacing(10)

        self.btn_download_asset = QPushButton("")
        self.btn_download_asset.setProperty("primary", True)
        self.btn_download_asset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_asset.setVisible(False)
        self.btn_download_asset.clicked.connect(self.download_or_cancel_requested.emit)

        self.btn_install_now = QPushButton("")
        self.btn_install_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install_now.setVisible(False)
        self.btn_install_now.clicked.connect(self.install_downloaded_requested.emit)

        primary_h.addWidget(self.btn_download_asset)
        primary_h.addWidget(self.btn_install_now)
        primary_h.addStretch()
        self.upd_primary_row.setVisible(False)
        uv.addWidget(self.upd_primary_row)

        # 工具与卸载行（左：本地内核目录 / GitHub 下载页；右：卸载内核）
        upd_util_row = QHBoxLayout()
        upd_util_row.setSpacing(10)

        self.btn_reveal_download = QPushButton("")
        self.btn_reveal_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reveal_download.setVisible(False)
        self.btn_reveal_download.clicked.connect(self.reveal_downloaded_requested.emit)

        self.btn_open_release_page = QPushButton("")
        self.btn_open_release_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_release_page.clicked.connect(self.open_release_page_requested.emit)

        self.btn_uninstall_kernel = QPushButton("")
        self.btn_uninstall_kernel.setProperty("danger", True)
        self.btn_uninstall_kernel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_uninstall_kernel.setEnabled(False)
        self.btn_uninstall_kernel.clicked.connect(self.uninstall_kernel_requested.emit)

        upd_util_row.addWidget(self.btn_reveal_download)
        upd_util_row.addWidget(self.btn_open_release_page)
        upd_util_row.addStretch()
        upd_util_row.addWidget(self.btn_uninstall_kernel)
        uv.addLayout(upd_util_row)

        freq_row = QHBoxLayout()
        freq_row.setSpacing(12)

        self.auto_check_update_cb = ModernCheckBox("")
        self.auto_check_update_cb.setChecked(auto_update)
        self.auto_check_update_cb.toggled.connect(self._on_auto_update_toggled)

        self.lbl_update_freq = QLabel("")
        self.lbl_update_freq.setProperty("fieldLabel", True)

        self.update_freq_combo = ModernComboBox()
        self.update_freq_combo.setMinimumWidth(155)
        self.update_freq_combo.setSizeAdjustPolicy(ModernComboBox.SizeAdjustPolicy.AdjustToContents)
        matched_idx = -1
        default_idx = 0
        for i, (fkey, _days) in enumerate(UPDATE_INTERVAL_OPTIONS):
            self.update_freq_combo.addItem("", fkey)
            if fkey == update_freq:
                matched_idx = i
            if fkey == DEFAULT_UPDATE_FREQ:
                default_idx = i
        self.update_freq_combo.setCurrentIndex(matched_idx if matched_idx >= 0 else default_idx)
        self.update_freq_combo.setEnabled(auto_update)
        self.update_freq_combo.currentIndexChanged.connect(
            lambda idx: self.update_freq_changed.emit(
                str(self.update_freq_combo.itemData(idx) or DEFAULT_UPDATE_FREQ)
            )
        )

        freq_row.addWidget(self.auto_check_update_cb)
        freq_row.addSpacing(8)
        freq_row.addWidget(self.lbl_update_freq)
        freq_row.addWidget(self.update_freq_combo)
        freq_row.addStretch()
        uv.addLayout(freq_row)

        mirror_row = QHBoxLayout()
        mirror_row.setSpacing(10)

        self.mirror_cb = ModernCheckBox("")
        self.mirror_cb.setChecked(use_mirror)
        self.mirror_cb.toggled.connect(self._on_mirror_toggled)

        self.mirror_combo = ModernComboBox()
        self.mirror_combo.setEditable(True)
        self.mirror_combo.addItems(DEFAULT_MIRRORS)
        self.mirror_combo.setCurrentText(self._last_emitted_mirror)
        self.mirror_combo.setEnabled(use_mirror)
        self.mirror_combo.activated.connect(self._emit_mirror_url_if_changed)
        if self.mirror_combo.lineEdit() is not None:
            self.mirror_combo.lineEdit().editingFinished.connect(self._emit_mirror_url_if_changed)

        mirror_row.addWidget(self.mirror_cb)
        mirror_row.addWidget(self.mirror_combo, 1)
        uv.addLayout(mirror_row)

        layout.addWidget(upd_card)

        # ---- 卡片 2：权限、启动与托盘（统一左对齐 + 细竖分隔线）----
        self.priv_card = SurfaceCard()
        pv = QVBoxLayout(self.priv_card)
        pv.setContentsMargins(20, 16, 20, 16)
        pv.setSpacing(11)

        priv_hdr = QHBoxLayout()
        priv_hdr.setSpacing(8)
        self.card_priv_lbl = QLabel("")
        self.card_priv_lbl.setProperty("sectionTitle", True)
        self.priv_runtime_pill = QLabel("")
        self.priv_task_pill = QLabel("")
        priv_hdr.addWidget(self.card_priv_lbl)
        priv_hdr.addStretch()
        priv_hdr.addWidget(self.priv_runtime_pill)
        priv_hdr.addWidget(self.priv_task_pill)
        pv.addLayout(priv_hdr)

        self.priv_desc_lbl = QLabel("")
        self.priv_desc_lbl.setProperty("muted", True)
        self.priv_desc_lbl.setWordWrap(True)
        pv.addWidget(self.priv_desc_lbl)

        priv_btns = QHBoxLayout()
        priv_btns.setSpacing(10)

        self.btn_acquire_admin = QPushButton("")
        self.btn_acquire_admin.setProperty("primary", True)
        self.btn_acquire_admin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_acquire_admin.clicked.connect(self.acquire_admin_requested.emit)

        self.btn_revoke_admin = QPushButton("")
        self.btn_revoke_admin.setProperty("danger", True)
        self.btn_revoke_admin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_revoke_admin.clicked.connect(self.revoke_admin_requested.emit)

        self.btn_create_shortcut = QPushButton("")
        self.btn_create_shortcut.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create_shortcut.clicked.connect(self.create_shortcut_requested.emit)

        priv_btns.addWidget(self.btn_acquire_admin)
        priv_btns.addWidget(self.btn_revoke_admin)
        priv_btns.addWidget(self.btn_create_shortcut)
        priv_btns.addStretch()
        pv.addLayout(priv_btns)

        startup_row = QHBoxLayout()
        startup_row.setSpacing(16)

        self.autostart_cb = ModernCheckBox("")
        self.autostart_cb.clicked.connect(self.autostart_toggled.emit)

        self.start_minimized_cb = ModernCheckBox("")
        self.start_minimized_cb.setChecked(start_minimized)
        self.start_minimized_cb.toggled.connect(self.start_minimized_toggled.emit)

        v_div = QFrame()
        v_div.setProperty("vDivider", True)
        v_div.setFixedHeight(16)

        self.minimize_to_tray_cb = ModernCheckBox("")
        self.minimize_to_tray_cb.setChecked(minimize_to_tray)
        self.minimize_to_tray_cb.toggled.connect(self.minimize_to_tray_toggled.emit)

        startup_row.addWidget(self.autostart_cb)
        startup_row.addWidget(self.start_minimized_cb)
        startup_row.addWidget(v_div)
        startup_row.addWidget(self.minimize_to_tray_cb)
        startup_row.addStretch()
        pv.addLayout(startup_row)

        layout.addWidget(self.priv_card)

        # ---- 卡片 3：页面自动刷新（三列三层微结构卡片：标题 / 当前状态 / 输入 + 确认）----
        refresh_card = SurfaceCard()
        rv = QVBoxLayout(refresh_card)
        rv.setContentsMargins(20, 16, 20, 16)
        rv.setSpacing(10)

        self.card_refresh_lbl = QLabel("")
        self.card_refresh_lbl.setProperty("sectionTitle", True)
        rv.addWidget(self.card_refresh_lbl)

        self.refresh_desc_lbl = QLabel("")
        self.refresh_desc_lbl.setProperty("muted", True)
        self.refresh_desc_lbl.setWordWrap(True)
        rv.addWidget(self.refresh_desc_lbl)

        refresh_row = QHBoxLayout()
        refresh_row.setSpacing(10)

        self._applied_refresh: dict[str, int] = {
            "battery": max(0, min(300, int(refresh_battery))),
            "thermal": max(0, min(300, int(refresh_thermal))),
            "lighting": max(0, min(300, int(refresh_lighting))),
        }
        self._refresh_labels: dict[str, QLabel] = {}
        self._refresh_status_labels: dict[str, QLabel] = {}
        self._refresh_unit_labels: dict[str, QLabel] = {}
        self._refresh_spins: dict[str, QSpinBox] = {}
        self._refresh_confirm_btns: dict[str, QPushButton] = {}

        for page_key, init_val in self._applied_refresh.items():
            tile = QFrame()
            tile.setProperty("metricTile", True)
            tv = QVBoxLayout(tile)
            tv.setContentsMargins(12, 10, 12, 10)
            tv.setSpacing(6)

            name_lbl = QLabel("")
            name_lbl.setProperty("fieldLabel", True)
            tv.addWidget(name_lbl)

            status_lbl = QLabel("")
            status_lbl.setProperty("tileSub", True)
            status_lbl.setProperty("pending", False)
            tv.addWidget(status_lbl)

            tv.addSpacing(2)

            input_row = QHBoxLayout()
            input_row.setSpacing(6)

            spin = QSpinBox()
            spin.setRange(0, 300)
            spin.setValue(init_val)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setFixedSize(80, 28)
            spin.setProperty("compactSpin", True)
            spin.valueChanged.connect(
                lambda _val, pk=page_key: self._sync_refresh_card_state(pk)
            )
            spin.editingFinished.connect(
                lambda pk=page_key: self._sync_refresh_card_state(pk)
            )
            if spin.lineEdit() is not None:
                spin.lineEdit().textChanged.connect(
                    lambda _txt, pk=page_key: self._sync_refresh_card_state(pk)
                )
                spin.lineEdit().returnPressed.connect(
                    lambda pk=page_key: self._on_refresh_confirm_clicked(pk)
                )

            unit_lbl = QLabel("")
            unit_lbl.setProperty("muted", True)

            btn_confirm = QPushButton("")
            btn_confirm.setProperty("primary", True)
            btn_confirm.setProperty("compactBtn", True)
            btn_confirm.setFixedHeight(28)
            btn_confirm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_confirm.setEnabled(False)
            btn_confirm.clicked.connect(
                lambda _=False, pk=page_key: self._on_refresh_confirm_clicked(pk)
            )

            input_row.addWidget(spin)
            input_row.addWidget(unit_lbl)
            input_row.addStretch()
            input_row.addWidget(btn_confirm)
            tv.addLayout(input_row)

            refresh_row.addWidget(tile, 1)
            self._refresh_labels[page_key] = name_lbl
            self._refresh_status_labels[page_key] = status_lbl
            self._refresh_unit_labels[page_key] = unit_lbl
            self._refresh_spins[page_key] = spin
            self._refresh_confirm_btns[page_key] = btn_confirm

        rv.addLayout(refresh_row)
        layout.addWidget(refresh_card)

        # ---- 卡片 4：CLI 程序配置 ----
        self.cfg_card = SurfaceCard()
        cv = QVBoxLayout(self.cfg_card)
        cv.setContentsMargins(20, 16, 20, 16)
        cv.setSpacing(10)

        self.card_general_lbl = QLabel("")
        self.card_general_lbl.setProperty("sectionTitle", True)
        cv.addWidget(self.card_general_lbl)

        self.cli_path_hint_lbl = QLabel("")
        self.cli_path_hint_lbl.setProperty("muted", True)
        self.cli_path_hint_lbl.setWordWrap(True)
        cv.addWidget(self.cli_path_hint_lbl)

        init_cli = (cli_path or "lecoo-ctrl").strip() or "lecoo-ctrl"
        is_custom_cli = init_cli.lower() != "lecoo-ctrl"

        self.custom_cli_cb = ModernCheckBox("")
        self.custom_cli_cb.setChecked(is_custom_cli)
        self.custom_cli_cb.toggled.connect(self._on_custom_cli_toggled)
        cv.addWidget(self.custom_cli_cb)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.cli_lbl = QLabel("")
        self.cli_lbl.setProperty("fieldLabel", True)

        self.cli_edit = QLineEdit(init_cli)
        self.cli_edit.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.cli_edit.editingFinished.connect(
            lambda: self.cli_path_edited.emit(self.cli_edit.text())
            if self.custom_cli_cb.isChecked()
            else None
        )

        self.btn_browse_cli = QPushButton("")
        self.btn_browse_cli.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.btn_browse_cli.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse_cli.clicked.connect(self.browse_cli_requested.emit)

        self.btn_detect = QPushButton("")
        self.btn_detect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detect.clicked.connect(self.redetect_cli_requested.emit)

        row1.addWidget(self.cli_lbl)
        row1.addWidget(self.cli_edit, 1)
        row1.addWidget(self.btn_browse_cli)
        row1.addWidget(self.btn_detect)
        cv.addLayout(row1)

        self.cli_custom_warn_lbl = QLabel("")
        self.cli_custom_warn_lbl.setProperty("lockBannerText", True)
        self.cli_custom_warn_lbl.setWordWrap(True)
        cv.addWidget(self.cli_custom_warn_lbl)

        layout.addWidget(self.cfg_card)
        self._sync_cli_custom_state()

        self.font_credit_lbl = QLabel("")
        self.font_credit_lbl.setProperty("creditText", True)
        self.font_credit_lbl.setWordWrap(True)
        layout.addWidget(self.font_credit_lbl)
        layout.addStretch()

    def _emit_mirror_url_if_changed(self, *_args) -> None:
        val = self.mirror_combo.currentText().strip()
        if val != self._last_emitted_mirror:
            self._last_emitted_mirror = val
            self.mirror_url_changed.emit(val)

    def pulse_button(
        self,
        target: QWidget,
        color_hex: str,
        pulses: int = 2,
        duration_ms: int = 3500,
    ) -> None:
        """为目标按钮播放柔和的主题色呼吸高亮（不依赖 QGraphicsEffect，避免浅色卡片阴影嵌套闪烁）。"""
        if self._pulse_anim is not None:
            self._pulse_anim.stop()
            self._pulse_anim.deleteLater()
            self._pulse_anim = None
        if self._pulse_target is not None:
            self._pulse_target.setStyleSheet("")
            self._pulse_target = None

        base = QColor(color_hex)
        is_primary = bool(target.property("primary"))
        self._pulse_target = target

        anim = QVariantAnimation(self)
        anim.setDuration(duration_ms)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.Linear)

        def _on_val(val) -> None:
            t = float(val)
            intensity = 0.5 * (1.0 - math.cos(2.0 * math.pi * pulses * t))
            if is_primary:
                mix = 0.42 * intensity
                r = int(base.red() + (255 - base.red()) * mix)
                g = int(base.green() + (255 - base.green()) * mix)
                b = int(base.blue() + (255 - base.blue()) * mix)
                target.setStyleSheet(
                    f"background-color: rgb({r}, {g}, {b}); border-color: rgb({r}, {g}, {b});"
                )
            else:
                alpha_bg = int(65 * intensity)
                alpha_bd = int(220 * intensity)
                target.setStyleSheet(
                    f"background-color: rgba({base.red()}, {base.green()}, {base.blue()}, {alpha_bg}); "
                    f"border-color: rgba({base.red()}, {base.green()}, {base.blue()}, {alpha_bd});"
                )

        def _on_done() -> None:
            if self._pulse_target is target:
                target.setStyleSheet("")
                self._pulse_target = None
            if self._pulse_anim is anim:
                self._pulse_anim = None
            anim.deleteLater()

        anim.valueChanged.connect(_on_val)
        anim.finished.connect(_on_done)
        self._pulse_anim = anim
        anim.start()

    def set_download_button_visible(self, visible: bool) -> None:
        self._download_btn_visible = visible
        self.btn_download_asset.setVisible(visible)
        self.upd_primary_row.setVisible(self._download_btn_visible or self._install_btn_visible)

    def set_local_install_button_visible(self, visible: bool) -> None:
        self._install_btn_visible = visible
        self.btn_install_now.setVisible(visible)
        self.upd_primary_row.setVisible(self._download_btn_visible or self._install_btn_visible)

    def set_uninstall_available(self, available: bool) -> None:
        self._can_uninstall_kernel = available
        self.btn_uninstall_kernel.setEnabled((not self._kernel_busy) and available)

    def set_kernel_busy(self, busy: bool) -> None:
        """后台运行安装或卸载脚本时，临时禁用内核相关按钮防止并发冲突。"""
        self._kernel_busy = busy
        enabled = not busy
        self.btn_check_update.setEnabled(enabled)
        self.btn_download_asset.setEnabled(enabled)
        self.btn_install_now.setEnabled(enabled)
        self.btn_uninstall_kernel.setEnabled(enabled and self._can_uninstall_kernel)

    def set_privilege_busy(self, busy: bool) -> None:
        """后台执行 UAC/计划任务/快捷方式操作时临时锁定相关控件，防止重复点击。"""
        self._priv_busy = busy
        enabled = not busy
        self.btn_acquire_admin.setEnabled(enabled)
        self.btn_revoke_admin.setEnabled(enabled and self._can_revoke_admin)
        self.btn_create_shortcut.setEnabled(enabled)
        self.autostart_cb.setEnabled(enabled)
        self.start_minimized_cb.setEnabled(enabled)

    def _on_auto_update_toggled(self, checked: bool) -> None:
        self.update_freq_combo.setEnabled(checked)
        self.auto_update_toggled.emit(checked)

    def eventFilter(self, obj, event) -> bool:
        if (
            obj is self._lang_frame
            and event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._toggle_language()
            return True
        return super().eventFilter(obj, event)

    def _toggle_language(self) -> None:
        self.language_selected.emit("en" if self._lang == "zh" else "zh")

    def _on_mirror_toggled(self, checked: bool) -> None:
        self.mirror_combo.setEnabled(checked)
        self.mirror_toggled.emit(checked)

    def _sync_cli_custom_state(self) -> None:
        custom = self.custom_cli_cb.isChecked()
        self.cli_edit.setEnabled(custom)
        self.btn_browse_cli.setEnabled(custom)
        self.cli_custom_warn_lbl.setVisible(custom)
        tip = "" if custom else tr(self._lang, "cli_locked_tip")
        self.cli_edit.setToolTip(tip)
        self.btn_browse_cli.setToolTip(tip)

    def _on_custom_cli_toggled(self, checked: bool) -> None:
        self._sync_cli_custom_state()
        if not checked:
            current = self.cli_edit.text().strip()
            self.cli_edit.setText("lecoo-ctrl")
            if current.lower() != "lecoo-ctrl":
                self.cli_path_edited.emit("lecoo-ctrl")

    @staticmethod
    def _set_pending_style(label: QLabel, pending: bool) -> None:
        if bool(label.property("pending")) != pending:
            label.setProperty("pending", pending)
            label.style().unpolish(label)
            label.style().polish(label)
            label.update()

    def _parse_spin_input(self, spin: QSpinBox) -> int | None:
        le = spin.lineEdit()
        if le is None:
            return spin.value()
        raw = le.text().strip()
        if not raw or not raw.isdigit():
            return None
        val = int(raw)
        if 0 <= val <= 300:
            return val
        return None

    def _sync_refresh_card_state(self, page_key: str) -> None:
        spin = self._refresh_spins.get(page_key)
        status_lbl = self._refresh_status_labels.get(page_key)
        btn = self._refresh_confirm_btns.get(page_key)
        if not spin or not status_lbl or not btn:
            return

        applied = self._applied_refresh[page_key]
        parsed = self._parse_spin_input(spin)
        if parsed is None:
            status_lbl.setText(tr(self._lang, "refresh_invalid_input"))
            self._set_pending_style(status_lbl, True)
            btn.setEnabled(False)
            return

        is_dirty = parsed != applied
        if is_dirty:
            if parsed <= 0:
                status_lbl.setText(tr(self._lang, "refresh_pending_off"))
            else:
                status_lbl.setText(tr(self._lang, "refresh_pending_sec", sec=parsed))
        else:
            if applied <= 0:
                status_lbl.setText(tr(self._lang, "refresh_cur_off"))
            else:
                status_lbl.setText(tr(self._lang, "refresh_cur_sec", sec=applied))

        self._set_pending_style(status_lbl, is_dirty)
        btn.setEnabled(is_dirty)

    def _on_refresh_confirm_clicked(self, page_key: str) -> None:
        spin = self._refresh_spins.get(page_key)
        if not spin:
            return
        parsed = self._parse_spin_input(spin)
        if parsed is None:
            self._sync_refresh_card_state(page_key)
            return

        spin.interpretText()
        new_val = max(0, min(300, parsed))
        if spin.value() != new_val:
            spin.blockSignals(True)
            spin.setValue(new_val)
            spin.blockSignals(False)

        if spin.lineEdit() is not None:
            spin.lineEdit().deselect()
            spin.lineEdit().clearFocus()
        spin.clearFocus()

        if new_val == self._applied_refresh[page_key]:
            self._sync_refresh_card_state(page_key)
            return

        self._applied_refresh[page_key] = new_val
        self._sync_refresh_card_state(page_key)
        self.page_refresh_interval_changed.emit(page_key, new_val)

    def apply_language(self, lang: str, has_release: bool) -> None:
        self._lang = lang
        self.btn_lang_zh.blockSignals(True)
        self.btn_lang_en.blockSignals(True)
        self.btn_lang_zh.setChecked(lang == "zh")
        self.btn_lang_en.setChecked(lang == "en")
        self.btn_lang_zh.blockSignals(False)
        self.btn_lang_en.blockSignals(False)

        self.title_lbl.setText(tr(lang, "set_title"))
        self.sub_lbl.setText(tr(lang, "set_sub"))
        self.card_update_lbl.setText(tr(lang, "card_update"))
        if not has_release:
            self.update_status_lbl.setText(tr(lang, "upd_idle_hint"))
        self.btn_check_update.setText(tr(lang, "btn_check_update"))
        self.btn_install_now.setText(tr(lang, "btn_install_now"))
        self.btn_uninstall_kernel.setText(tr(lang, "btn_uninstall_kernel"))
        self.btn_reveal_download.setText(tr(lang, "btn_reveal_file"))
        self.btn_open_release_page.setText(tr(lang, "btn_open_github"))
        self.auto_check_update_cb.setText(tr(lang, "cb_auto_update"))
        self.lbl_update_freq.setText(tr(lang, "lbl_update_freq"))

        cur_idx = self.update_freq_combo.currentIndex()
        self.update_freq_combo.blockSignals(True)
        for i, (fkey, _days) in enumerate(UPDATE_INTERVAL_OPTIONS):
            self.update_freq_combo.setItemText(i, tr(lang, f"freq_{fkey}"))
        if cur_idx >= 0:
            self.update_freq_combo.setCurrentIndex(cur_idx)
        self.update_freq_combo.blockSignals(False)

        self.mirror_cb.setText(tr(lang, "cb_mirror"))
        if self.mirror_combo.lineEdit():
            self.mirror_combo.lineEdit().setPlaceholderText(tr(lang, "mirror_placeholder"))

        self.card_priv_lbl.setText(tr(lang, "card_priv"))
        self.priv_desc_lbl.setText(tr(lang, "priv_desc"))
        self.btn_revoke_admin.setText(tr(lang, "btn_revoke_admin"))
        self.autostart_cb.setText(tr(lang, "cb_autostart"))
        self.start_minimized_cb.setText(tr(lang, "cb_start_minimized"))
        self.minimize_to_tray_cb.setText(tr(lang, "cb_min_tray"))

        self.card_refresh_lbl.setText(tr(lang, "card_refresh"))
        self.refresh_desc_lbl.setText(tr(lang, "refresh_desc"))
        confirm_txt = tr(lang, "btn_confirm")
        unit_txt = tr(lang, "sec_unit")
        for page_key in ("battery", "thermal", "lighting"):
            self._refresh_labels[page_key].setText(tr(lang, f"refresh_{page_key}_lbl"))
            self._refresh_unit_labels[page_key].setText(unit_txt)
            self._refresh_confirm_btns[page_key].setText(confirm_txt)
            self._sync_refresh_card_state(page_key)

        self.card_general_lbl.setText(tr(lang, "card_general"))
        self.custom_cli_cb.setText(tr(lang, "cb_custom_cli"))
        self.cli_lbl.setText(tr(lang, "lbl_cli_path"))
        self.btn_browse_cli.setText(tr(lang, "btn_browse"))
        self.btn_detect.setText(tr(lang, "btn_redetect"))
        self.cli_path_hint_lbl.setText(tr(lang, "cli_path_hint"))
        self.cli_custom_warn_lbl.setText(tr(lang, "cli_custom_warn"))
        self._sync_cli_custom_state()
        self.font_credit_lbl.setText(tr(lang, "font_credit"))

    def update_privilege_display(
        self,
        admin_now: bool,
        task_ok: bool,
        path_valid: bool,
        auto_ok: bool,
        theme: ThemePalette,
    ) -> None:
        self.priv_runtime_pill.setText(
            tr(self._lang, "priv_runtime_admin" if admin_now else "priv_runtime_user")
        )
        if admin_now:
            bg1, bd1, fg1 = theme.eco_soft_bg, theme.eco_soft_border, theme.eco_soft_text
        else:
            bg1, bd1, fg1 = theme.warn_soft_bg, theme.warn_soft_border, theme.warn_soft_text
        self.priv_runtime_pill.setStyleSheet(
            f"background-color: {bg1}; color: {fg1}; border: 1px solid {bd1}; "
            f"border-radius: 7px; padding: 3px 10px; font-size: 8.5pt; font-weight: 500;"
        )

        if task_ok and path_valid:
            self.priv_task_pill.setText(tr(self._lang, "priv_task_yes"))
            bg2, bd2, fg2 = theme.eco_soft_bg, theme.eco_soft_border, theme.eco_soft_text
            self.btn_acquire_admin.setText(tr(self._lang, "btn_redeploy_admin"))
            self.btn_create_shortcut.setText(tr(self._lang, "btn_create_shortcut"))
        elif task_ok and not path_valid:
            self.priv_task_pill.setText(tr(self._lang, "priv_task_moved"))
            bg2, bd2, fg2 = theme.warn_soft_bg, theme.warn_soft_border, theme.warn_soft_text
            self.btn_acquire_admin.setText(tr(self._lang, "btn_redeploy_admin"))
            self.btn_create_shortcut.setText(tr(self._lang, "btn_create_shortcut_std"))
        else:
            self.priv_task_pill.setText(tr(self._lang, "priv_task_no"))
            bg2, bd2, fg2 = theme.badge_bg, theme.border, theme.badge_text
            self.btn_acquire_admin.setText(tr(self._lang, "btn_acquire_admin"))
            self.btn_create_shortcut.setText(tr(self._lang, "btn_create_shortcut_std"))

        self.priv_task_pill.setStyleSheet(
            f"background-color: {bg2}; color: {fg2}; border: 1px solid {bd2}; "
            f"border-radius: 7px; padding: 3px 10px; font-size: 8.5pt; font-weight: 500;"
        )

        self._can_revoke_admin = task_ok or auto_ok
        self.btn_revoke_admin.setEnabled((not self._priv_busy) and self._can_revoke_admin)
        self.autostart_cb.blockSignals(True)
        self.autostart_cb.setChecked(auto_ok)
        self.autostart_cb.blockSignals(False)
