from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.i18n import BREATH_PRESETS, tr
from ui.styles import ThemePalette
from ui.widgets import ModernCheckBox, ModernComboBox, OptionCard, SurfaceCard


class LightingPage(QWidget):
    """键盘背光与电源 LED 环控制页面（上下四卡对齐，实验功能区由高级模式解锁）。"""

    kbd_refresh_requested = Signal()
    kbd_preset_selected = Signal(str)
    led_preset_selected = Signal(str)        # "auto" | "off" | "soft" | "bright"
    led_breath_applied = Signal(str, bool)   # (preset, is_sleep)
    led_flash_previewed = Signal(str, float) # (preset, seconds)
    unlock_advanced_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lang = "zh"
        self._kbd_cards: dict[str, OptionCard] = {}
        self._led_cards: dict[str, OptionCard] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_lbl = QLabel("")
        self.title_lbl.setProperty("pageTitle", True)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setProperty("pageSub", True)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.sub_lbl)
        layout.addLayout(title_col)

        # ---- 键盘背光（四档对齐卡片）----
        kbd_card = SurfaceCard()
        kv = QVBoxLayout(kbd_card)
        kv.setContentsMargins(20, 18, 20, 18)
        kv.setSpacing(14)

        kbd_hdr = QHBoxLayout()
        kbd_hdr.setSpacing(10)
        self.sec_kbd_lbl = QLabel("")
        self.sec_kbd_lbl.setProperty("cardTitle", True)

        self.btn_refresh_kbd = QPushButton("")
        self.btn_refresh_kbd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_kbd.clicked.connect(self.kbd_refresh_requested.emit)

        kbd_hdr.addWidget(self.sec_kbd_lbl)
        kbd_hdr.addStretch()
        kbd_hdr.addWidget(self.btn_refresh_kbd)
        kv.addLayout(kbd_hdr)

        kbd_row = QHBoxLayout()
        kbd_row.setSpacing(10)
        self.kbd_group = QButtonGroup(self)
        self.kbd_group.setExclusive(True)
        for mode in ("off", "low", "medium", "high"):
            card = OptionCard("", mode, "", nested=True)
            card.clicked.connect(lambda _=False, m=mode: self.kbd_preset_selected.emit(m))
            self.kbd_group.addButton(card)
            self._kbd_cards[mode] = card
            kbd_row.addWidget(card)
        kv.addLayout(kbd_row)

        layout.addWidget(kbd_card)

        # ---- 电源 LED 环（自动 / 熄灭 / 柔和 / 最亮 四档对齐卡片）----
        led_card = SurfaceCard()
        lv = QVBoxLayout(led_card)
        lv.setContentsMargins(20, 18, 20, 18)
        lv.setSpacing(14)

        self.sec_led_lbl = QLabel("")
        self.sec_led_lbl.setProperty("cardTitle", True)
        lv.addWidget(self.sec_led_lbl)

        led_row = QHBoxLayout()
        led_row.setSpacing(10)
        self.led_group = QButtonGroup(self)
        self.led_group.setExclusive(True)
        for mode in ("auto", "off", "soft", "bright"):
            card = OptionCard("", mode, "", nested=True)
            card.clicked.connect(lambda _=False, m=mode: self.led_preset_selected.emit(m))
            self.led_group.addButton(card)
            self._led_cards[mode] = card
            led_row.addWidget(card)
        lv.addLayout(led_row)

        # ---- 实验功能区（默认锁定，开启高级模式后解锁编辑）----
        exp_frame = QFrame()
        exp_frame.setProperty("expBox", True)
        ev = QVBoxLayout(exp_frame)
        ev.setContentsMargins(16, 13, 16, 13)
        ev.setSpacing(10)

        exp_top = QHBoxLayout()
        exp_top.setSpacing(8)
        self.led_exp_title_lbl = QLabel("")
        self.led_exp_title_lbl.setProperty("cardTitle", True)
        self.led_exp_badge_lbl = QLabel("")
        self.led_exp_badge_lbl.setProperty("expBadge", True)
        exp_top.addWidget(self.led_exp_title_lbl)
        exp_top.addWidget(self.led_exp_badge_lbl)
        exp_top.addStretch()
        ev.addLayout(exp_top)

        self.exp_lock_bar = QFrame()
        self.exp_lock_bar.setProperty("lockBanner", True)
        lock_h = QHBoxLayout(self.exp_lock_bar)
        lock_h.setContentsMargins(12, 7, 10, 7)
        lock_h.setSpacing(10)

        self.led_exp_locked_lbl = QLabel("")
        self.led_exp_locked_lbl.setProperty("lockBannerText", True)
        self.led_exp_locked_lbl.setWordWrap(True)

        self.btn_goto_unlock = QPushButton("")
        self.btn_goto_unlock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_goto_unlock.clicked.connect(self.unlock_advanced_requested.emit)

        lock_h.addWidget(self.led_exp_locked_lbl, 1)
        lock_h.addWidget(self.btn_goto_unlock)
        ev.addWidget(self.exp_lock_bar)

        self.led_exp_desc_lbl = QLabel("")
        self.led_exp_desc_lbl.setProperty("guideText", True)
        self.led_exp_desc_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.led_exp_desc_lbl.setWordWrap(True)
        ev.addWidget(self.led_exp_desc_lbl)

        self.led_sleep_cb = ModernCheckBox("")
        ev.addWidget(self.led_sleep_cb)

        breath_row = QHBoxLayout()
        breath_row.setSpacing(10)
        self.led_breath_lbl = QLabel("")
        self.led_breath_lbl.setProperty("fieldLabel", True)
        self.led_breath_combo = ModernComboBox()
        self.led_breath_combo.addItems(BREATH_PRESETS)
        self.led_breath_combo.setFixedWidth(140)
        self.btn_apply_breath = QPushButton("")
        self.btn_apply_breath.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_breath.clicked.connect(
            lambda: self.led_breath_applied.emit(
                self.led_breath_combo.currentText(),
                self.led_sleep_cb.isChecked(),
            )
        )

        breath_row.addWidget(self.led_breath_lbl)
        breath_row.addWidget(self.led_breath_combo)
        breath_row.addWidget(self.btn_apply_breath)
        breath_row.addStretch()
        ev.addLayout(breath_row)

        flash_row = QHBoxLayout()
        flash_row.setSpacing(10)
        self.led_flash_lbl = QLabel("")
        self.led_flash_lbl.setProperty("fieldLabel", True)
        self.led_flash_combo = ModernComboBox()
        self.led_flash_combo.addItems(BREATH_PRESETS)
        self.led_flash_combo.setCurrentText("alert")
        self.led_flash_combo.setFixedWidth(140)

        self.led_flash_sec_spin = QDoubleSpinBox()
        self.led_flash_sec_spin.setRange(0.5, 10.0)
        self.led_flash_sec_spin.setSingleStep(0.5)
        self.led_flash_sec_spin.setDecimals(1)
        self.led_flash_sec_spin.setValue(3.0)
        self.led_flash_sec_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.led_flash_sec_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.led_flash_sec_spin.setFixedWidth(54)
        if self.led_flash_sec_spin.lineEdit() is not None:
            self.led_flash_sec_spin.lineEdit().returnPressed.connect(self._on_preview_flash_clicked)

        self.led_flash_sec_lbl = QLabel("")
        self.led_flash_sec_lbl.setProperty("muted", True)

        self.btn_preview_flash = QPushButton("")
        self.btn_preview_flash.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_preview_flash.clicked.connect(self._on_preview_flash_clicked)

        flash_row.addWidget(self.led_flash_lbl)
        flash_row.addWidget(self.led_flash_combo)
        flash_row.addWidget(self.led_flash_sec_spin)
        flash_row.addWidget(self.led_flash_sec_lbl)
        flash_row.addWidget(self.btn_preview_flash)
        flash_row.addStretch()
        ev.addLayout(flash_row)

        lv.addWidget(exp_frame)

        led_guide = QFrame()
        led_guide.setProperty("guideBox", True)
        lg_v = QVBoxLayout(led_guide)
        lg_v.setContentsMargins(14, 11, 14, 11)
        lg_v.setSpacing(6)
        self.guide_labels: list[QLabel] = []
        for _ in range(3):
            lbl = QLabel("")
            lbl.setProperty("guideText", True)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            self.guide_labels.append(lbl)
            lg_v.addWidget(lbl)
        lv.addWidget(led_guide)

        layout.addWidget(led_card)
        layout.addStretch()

        self._exp_controls = (
            self.led_sleep_cb,
            self.led_breath_combo,
            self.btn_apply_breath,
            self.led_flash_combo,
            self.led_flash_sec_spin,
            self.btn_preview_flash,
        )
        self.set_advanced_mode(False)

    def _on_preview_flash_clicked(self) -> None:
        if not self.btn_preview_flash.isEnabled():
            return
        self.led_flash_sec_spin.interpretText()
        self.led_flash_previewed.emit(
            self.led_flash_combo.currentText(),
            self.led_flash_sec_spin.value(),
        )

    def set_advanced_mode(self, enabled: bool) -> None:
        self.exp_lock_bar.setVisible(not enabled)
        for ctrl in self._exp_controls:
            ctrl.setEnabled(enabled)

    def refresh_rich_texts(self, theme: ThemePalette) -> None:
        em, warn = theme.text_primary, theme.warn_soft_text
        self.led_exp_desc_lbl.setText(tr(self._lang, "led_exp_desc", em=em, warn=warn))
        for idx, lbl in enumerate(self.guide_labels, start=1):
            lbl.setText(tr(self._lang, f"led_guide_{idx}", em=em, warn=warn))

    def apply_language(self, lang: str, theme: ThemePalette) -> None:
        self._lang = lang
        self.title_lbl.setText(tr(lang, "lgt_title"))
        self.sub_lbl.setText(tr(lang, "lgt_sub"))
        self.sec_kbd_lbl.setText(tr(lang, "sec_kbd"))
        self.btn_refresh_kbd.setText(tr(lang, "btn_refresh_kbd"))
        for mode, card in self._kbd_cards.items():
            card.set_texts(
                tr(lang, f"kbd_{mode}_title"),
                tr(lang, f"kbd_{mode}_badge"),
                tr(lang, f"kbd_{mode}_desc"),
            )
        self.sec_led_lbl.setText(tr(lang, "sec_led"))
        for mode, card in self._led_cards.items():
            card.set_texts(
                tr(lang, f"led_{mode}_title"),
                tr(lang, f"led_{mode}_badge"),
                tr(lang, f"led_{mode}_desc"),
            )
        self.led_exp_title_lbl.setText(tr(lang, "led_exp_title"))
        self.led_exp_badge_lbl.setText(tr(lang, "led_exp_badge"))
        self.led_exp_locked_lbl.setText(tr(lang, "led_exp_locked_hint"))
        self.btn_goto_unlock.setText(tr(lang, "btn_goto_unlock"))
        self.led_sleep_cb.setText(tr(lang, "led_sleep_target"))
        self.led_breath_lbl.setText(tr(lang, "led_breath_label"))
        self.btn_apply_breath.setText(tr(lang, "btn_apply_breath"))
        self.led_flash_lbl.setText(tr(lang, "led_flash_label"))
        self.led_flash_sec_lbl.setText(tr(lang, "led_flash_sec"))
        self.btn_preview_flash.setText(tr(lang, "btn_preview_flash"))
        self.refresh_rich_texts(theme)

    def select_kbd_card(self, mode: str | None) -> None:
        self.kbd_group.setExclusive(False)
        for m, c in self._kbd_cards.items():
            checked = (m == mode)
            if c.isChecked() != checked:
                c.blockSignals(True)
                c.setChecked(checked)
                c.blockSignals(False)
            c._sync_selected_style(checked)
        self.kbd_group.setExclusive(True)

    def select_led_card(self, mode: str | None) -> None:
        self.led_group.setExclusive(False)
        for m, c in self._led_cards.items():
            checked = (m == mode)
            if c.isChecked() != checked:
                c.blockSignals(True)
                c.setChecked(checked)
                c.blockSignals(False)
            c._sync_selected_style(checked)
        self.led_group.setExclusive(True)
