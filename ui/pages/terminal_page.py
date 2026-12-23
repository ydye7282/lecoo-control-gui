from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.i18n import COMMAND_CHEATSHEET, tr
from ui.styles import ThemePalette
from ui.widgets import CommandLineEdit, SurfaceCard


def _wrap_scroll(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)
    return scroll


class _CheatItemButton(QPushButton):
    """按内部子布局真实高度自适应的速查条目按钮，避免 QPushButton 默认固定高度裁切文字。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("cheatItem", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def hasHeightForWidth(self) -> bool:
        lay = self.layout()
        return lay.hasHeightForWidth() if lay else super().hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:
        lay = self.layout()
        if lay and lay.hasHeightForWidth():
            return lay.heightForWidth(width) + 2
        return super().heightForWidth(width)

    def sizeHint(self) -> QSize:
        lay = self.layout()
        if lay:
            sz = lay.sizeHint()
            return QSize(sz.width(), sz.height() + 2)
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        lay = self.layout()
        if lay:
            sz = lay.minimumSize()
            return QSize(sz.width(), sz.height() + 2)
        return super().minimumSizeHint()


class TerminalPage(QWidget):
    """日志与终端页面：默认只读日志与诊断导出；开启高级模式后解锁内部终端、外部终端、模拟模式与页内锁定。"""

    advanced_toggle_requested = Signal(bool)
    keepalive_toggle_requested = Signal(bool)
    command_submitted = Signal(str)
    copy_log_requested = Signal()
    export_log_requested = Signal()
    external_terminal_requested = Signal()
    restore_telemetry_requested = Signal()
    dry_run_toggled = Signal(bool)
    locked_item_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lang = "zh"
        self._advanced_enabled = False
        self._keepalive_enabled = False
        self._remaining_min = 15
        self._cheatsheet_visible = True
        self._cat_labels: list[tuple[QLabel, str]] = []
        self._desc_labels: list[tuple[QLabel, str, str]] = []
        self._cheat_buttons: list[_CheatItemButton] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 18)
        layout.setSpacing(14)

        # ---- 顶栏：日志与终端 + 右上角锁定开关与高级模式开关 ----
        header = QHBoxLayout()
        header.setSpacing(10)
        self.title_lbl = QLabel("")
        self.title_lbl.setProperty("pageTitle", True)

        self.btn_keepalive = QPushButton("")
        self.btn_keepalive.setCheckable(True)
        self.btn_keepalive.setChecked(False)
        self.btn_keepalive.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_keepalive.setProperty("termToggle", True)
        self.btn_keepalive.setVisible(False)
        self.btn_keepalive.clicked.connect(self._on_keepalive_toggle_clicked)

        self.btn_adv_toggle = QPushButton("")
        self.btn_adv_toggle.setCheckable(True)
        self.btn_adv_toggle.setChecked(False)
        self.btn_adv_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_adv_toggle.setProperty("termToggle", True)
        self.btn_adv_toggle.clicked.connect(self._on_adv_toggle_clicked)

        header.addWidget(self.title_lbl)
        header.addStretch()
        header.addWidget(self.btn_keepalive)
        header.addWidget(self.btn_adv_toggle)
        layout.addLayout(header)

        self.sub_lbl = QLabel("")
        self.sub_lbl.setProperty("pageSub", True)
        self.sub_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.sub_lbl.setWordWrap(True)
        layout.addWidget(self.sub_lbl)

        body = QHBoxLayout()
        body.setSpacing(14)

        # ---- 左侧日志与命令区 ----
        left_card = SurfaceCard(elevated=False)
        lv = QVBoxLayout(left_card)
        lv.setContentsMargins(16, 14, 16, 14)
        lv.setSpacing(10)

        tools = QHBoxLayout()
        tools.setSpacing(8)

        self.btn_copy_log = QPushButton("")
        self.btn_copy_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_log.clicked.connect(self.copy_log_requested.emit)

        self.btn_export_log = QPushButton("")
        self.btn_export_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_log.clicked.connect(self.export_log_requested.emit)

        self.btn_clear_log = QPushButton("")
        self.btn_clear_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_log.clicked.connect(lambda: self.log_view.clear())

        self.btn_toggle_cheat = QPushButton("")
        self.btn_toggle_cheat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_cheat.clicked.connect(self._toggle_cheatsheet)

        tools.addWidget(self.btn_copy_log)
        tools.addWidget(self.btn_export_log)
        tools.addWidget(self.btn_clear_log)
        tools.addStretch()
        tools.addWidget(self.btn_toggle_cheat)
        lv.addLayout(tools)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1500)
        lv.addWidget(self.log_view, 1)

        # ---- 底部工具条：模拟模式（106px）+ 外部终端（左边缘与下方文本框对齐）+ 右侧条件显示的恢复遥测按钮 ----
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)

        self.btn_dry_run = QPushButton("")
        self.btn_dry_run.setCheckable(True)
        self.btn_dry_run.setChecked(False)
        self.btn_dry_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dry_run.setProperty("dryRunPill", True)
        self.btn_dry_run.setFixedSize(106, 32)
        self.btn_dry_run.toggled.connect(self._on_dry_run_toggled)

        self.btn_ext_term = QPushButton("")
        self.btn_ext_term.setFixedHeight(32)
        self.btn_ext_term.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ext_term.clicked.connect(self.external_terminal_requested.emit)

        self.btn_restore_telemetry = QPushButton("")
        self.btn_restore_telemetry.setFixedHeight(32)
        self.btn_restore_telemetry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_restore_telemetry.setVisible(False)
        self.btn_restore_telemetry.clicked.connect(self.restore_telemetry_requested.emit)

        action_row.addWidget(self.btn_dry_run, alignment=Qt.AlignmentFlag.AlignVCenter)
        action_row.addWidget(self.btn_ext_term, alignment=Qt.AlignmentFlag.AlignVCenter)
        action_row.addStretch(1)
        action_row.addWidget(self.btn_restore_telemetry, alignment=Qt.AlignmentFlag.AlignVCenter)
        lv.addLayout(action_row)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(8)

        prefix_pill = QLabel("lecoo-control >")
        prefix_pill.setProperty("pill", True)
        prefix_pill.setFixedSize(106, 32)
        prefix_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.term_input = CommandLineEdit()
        self.term_input.returnPressed.connect(self._emit_command)

        self.btn_run_cmd = QPushButton("")
        self.btn_run_cmd.setProperty("primary", True)
        self.btn_run_cmd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_cmd.clicked.connect(self._emit_command)

        input_row.addWidget(prefix_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        input_row.addWidget(self.term_input, 1)
        input_row.addWidget(self.btn_run_cmd)
        lv.addLayout(input_row)

        body.addWidget(left_card, 3)

        # ---- 右侧精选常用速查表（窄窗可弹性收缩，常规宽保持 286px）----
        self.cheatsheet_panel = SurfaceCard()
        self.cheatsheet_panel.setMinimumWidth(248)
        self.cheatsheet_panel.setMaximumWidth(286)
        cv = QVBoxLayout(self.cheatsheet_panel)
        cv.setContentsMargins(14, 14, 10, 14)
        cv.setSpacing(6)

        self.cheatsheet_title_lbl = QLabel("")
        self.cheatsheet_title_lbl.setProperty("cardTitle", True)
        self.cheatsheet_hint_lbl = QLabel("")
        self.cheatsheet_hint_lbl.setProperty("muted", True)
        self.cheatsheet_hint_lbl.setWordWrap(True)
        cv.addWidget(self.cheatsheet_title_lbl)
        cv.addWidget(self.cheatsheet_hint_lbl)

        self._cheat_inner = QWidget()
        cheat_v = QVBoxLayout(self._cheat_inner)
        cheat_v.setContentsMargins(0, 4, 6, 12)
        cheat_v.setSpacing(6)

        last_cat = None
        for cat_key, cmd_str, zh_desc, en_desc, ru_desc in COMMAND_CHEATSHEET:
            if cat_key != last_cat:
                last_cat = cat_key
                cat_lbl = QLabel("")
                cat_lbl.setProperty("sectionTitle", True)
                cheat_v.addSpacing(4)
                cheat_v.addWidget(cat_lbl)
                self._cat_labels.append((cat_lbl, cat_key))

            item_btn = _CheatItemButton()
            iv = QVBoxLayout(item_btn)
            iv.setContentsMargins(10, 8, 10, 8)
            iv.setSpacing(4)

            cmd_lbl = QLabel(cmd_str)
            cmd_lbl.setProperty("cheatCmd", True)
            cmd_lbl.setWordWrap(True)
            cmd_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            cmd_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            desc_lbl = QLabel("")
            desc_lbl.setProperty("cheatDesc", True)
            desc_lbl.setWordWrap(True)
            desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._desc_labels.append((desc_lbl, zh_desc, en_desc, ru_desc))

            iv.addWidget(cmd_lbl)
            iv.addWidget(desc_lbl)
            item_btn.clicked.connect(lambda _=False, c=cmd_str: self._fill_command(c))
            self._cheat_buttons.append(item_btn)
            cheat_v.addWidget(item_btn)

        cheat_v.addStretch()
        cv.addWidget(_wrap_scroll(self._cheat_inner), 1)

        body.addWidget(self.cheatsheet_panel, 2)
        layout.addLayout(body, 1)

        self.set_advanced_mode(False)

    def _on_adv_toggle_clicked(self, desired: bool) -> None:
        self.btn_adv_toggle.blockSignals(True)
        self.btn_adv_toggle.setChecked(self._advanced_enabled)
        self.btn_adv_toggle.blockSignals(False)
        self.advanced_toggle_requested.emit(desired)

    def _on_keepalive_toggle_clicked(self, desired: bool) -> None:
        self.btn_keepalive.blockSignals(True)
        self.btn_keepalive.setChecked(self._keepalive_enabled)
        self.btn_keepalive.blockSignals(False)
        if not self._advanced_enabled:
            return
        self.keepalive_toggle_requested.emit(desired)

    def _on_dry_run_toggled(self, checked: bool) -> None:
        self._refresh_dry_run_text()
        self.dry_run_toggled.emit(checked)

    def _emit_command(self) -> None:
        if not self._advanced_enabled:
            return
        self.command_submitted.emit(self.term_input.text())

    def _fill_command(self, cmd: str) -> None:
        self.term_input.setText(cmd)
        if self._advanced_enabled:
            self.term_input.setFocus()
            self.term_input.setCursorPosition(len(cmd))
        else:
            self.locked_item_clicked.emit()

    def _toggle_cheatsheet(self) -> None:
        self._cheatsheet_visible = not self._cheatsheet_visible
        self.cheatsheet_panel.setVisible(self._cheatsheet_visible)
        self.btn_toggle_cheat.setText(
            tr(self._lang, "btn_toggle_guide_hide" if self._cheatsheet_visible else "btn_toggle_guide_show")
        )

    def set_telemetry_disabled_state(self, disabled: bool) -> None:
        """触发 5 连击彩蛋禁用匿名遥测后，在右侧留白区显示「恢复匿名遥测」按钮。"""
        self.btn_restore_telemetry.setVisible(bool(disabled))

    def set_advanced_mode(
        self,
        enabled: bool,
        remaining_minutes: int = 15,
        keepalive: bool = False,
    ) -> None:
        self._advanced_enabled = enabled
        self._remaining_min = max(1, remaining_minutes)
        self._keepalive_enabled = bool(enabled and keepalive)

        self.btn_adv_toggle.blockSignals(True)
        self.btn_adv_toggle.setChecked(enabled)
        self.btn_adv_toggle.blockSignals(False)

        self.btn_keepalive.blockSignals(True)
        self.btn_keepalive.setChecked(self._keepalive_enabled)
        self.btn_keepalive.blockSignals(False)
        self.btn_keepalive.setVisible(enabled)

        self.btn_ext_term.setEnabled(enabled)
        self.btn_dry_run.setEnabled(enabled)
        self.term_input.setEnabled(enabled)
        self.btn_run_cmd.setEnabled(enabled)
        self._refresh_toggle_texts()

    def set_dry_run_checked(self, checked: bool) -> None:
        self.btn_dry_run.blockSignals(True)
        self.btn_dry_run.setChecked(checked)
        self.btn_dry_run.blockSignals(False)
        self._refresh_dry_run_text()

    def _refresh_dry_run_text(self) -> None:
        key = "btn_dry_run_on" if self.btn_dry_run.isChecked() else "btn_dry_run_off"
        self.btn_dry_run.setText(tr(self._lang, key))

    def _refresh_toggle_texts(self) -> None:
        if self._advanced_enabled:
            if self._keepalive_enabled:
                self.btn_adv_toggle.setText(tr(self._lang, "term_switch_on_keepalive"))
            else:
                self.btn_adv_toggle.setText(tr(self._lang, "term_switch_on_fmt", m=self._remaining_min))
            self.term_input.setPlaceholderText(tr(self._lang, "term_input_unlocked"))
            self.btn_ext_term.setToolTip(tr(self._lang, "btn_ext_term_tip"))
        else:
            self.btn_adv_toggle.setText(tr(self._lang, "term_switch_off"))
            self.term_input.setPlaceholderText(tr(self._lang, "term_input_locked"))
            self.btn_ext_term.setToolTip(tr(self._lang, "btn_ext_term_locked_tip"))

        self.btn_keepalive.setText(
            tr(self._lang, "term_keepalive_on" if self._keepalive_enabled else "term_keepalive_off")
        )
        self.btn_keepalive.setToolTip(tr(self._lang, "term_keepalive_tip"))
        self._refresh_dry_run_text()

    def refresh_rich_texts(self, theme: ThemePalette) -> None:
        self.sub_lbl.setText(
            tr(self._lang, "term_sub", em=theme.text_primary, warn=theme.warn_soft_text)
        )

    def apply_language(self, lang: str, theme: ThemePalette) -> None:
        self._lang = lang
        self.title_lbl.setText(tr(lang, "term_title"))
        self.btn_run_cmd.setText(tr(lang, "btn_run_cmd"))
        self.btn_copy_log.setText(tr(lang, "btn_copy_log"))
        self.btn_export_log.setText(tr(lang, "btn_export_log"))
        self.btn_export_log.setToolTip(tr(lang, "btn_export_log_tip"))
        self.btn_clear_log.setText(tr(lang, "btn_clear_log"))
        self.btn_ext_term.setText(tr(lang, "btn_ext_term"))
        self.btn_restore_telemetry.setText(tr(lang, "btn_restore_telemetry"))
        self.btn_restore_telemetry.setToolTip(tr(lang, "btn_restore_telemetry_tip"))
        self.btn_toggle_cheat.setText(
            tr(lang, "btn_toggle_guide_hide" if self._cheatsheet_visible else "btn_toggle_guide_show")
        )
        self.btn_dry_run.setToolTip(tr(lang, "cb_dry_run_tip"))
        self.cheatsheet_title_lbl.setText(tr(lang, "cheatsheet_title"))
        self.cheatsheet_hint_lbl.setText(tr(lang, "cheatsheet_hint"))

        for lbl, cat_key in self._cat_labels:
            lbl.setText(tr(lang, cat_key))
        for lbl, zh_d, en_d, ru_d in self._desc_labels:
            lbl.setText(zh_d if lang == "zh" else (ru_d if lang == "ru" else en_d))
        for btn in self._cheat_buttons:
            btn.updateGeometry()
        self._cheat_inner.updateGeometry()
        self._cheat_inner.adjustSize()

        self._refresh_toggle_texts()
        self.refresh_rich_texts(theme)

    def append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def get_log_text(self) -> str:
        return self.log_view.toPlainText()

    def clear_input_and_push_history(self, cmd: str) -> None:
        self.term_input.push_history(cmd)
        self.term_input.clear()