from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.i18n import tr
from core.parsers import BatterySnapshot
from ui.styles import ThemePalette
from ui.widgets import (
    BatteryRingWidget,
    MetricTile,
    ModernCheckBox,
    ModernComboBox,
    OptionCard,
    SurfaceCard,
)

_POWER_AUTO_PROFILE_OPTS: tuple[tuple[str, str], ...] = (
    ("unchanged", "opt_unchanged"),
    ("silent", "power_silent_title"),
    ("default", "power_default_title"),
    ("perf", "power_perf_title"),
)

_POWER_AUTO_KBD_OPTS: tuple[tuple[str, str], ...] = (
    ("unchanged", "opt_unchanged"),
    ("off", "kbd_off_title"),
    ("low", "kbd_low_title"),
    ("medium", "kbd_medium_title"),
    ("high", "kbd_high_title"),
)

_POWER_AUTO_LED_OPTS: tuple[tuple[str, str], ...] = (
    ("unchanged", "opt_unchanged"),
    ("auto", "led_auto_title"),
    ("off", "led_off_title"),
    ("soft", "led_soft_title"),
    ("bright", "led_bright_title"),
)

class BatteryPage(QWidget):
    """电池与充电保护页面。"""

    refresh_requested = Signal()
    charge_mode_selected = Signal(str)
    power_auto_toggled = Signal(bool)
    power_auto_rule_changed = Signal(str, str, str)  # (source: "ac"|"dc", target: "power"|"kbd"|"led", value)
    power_auto_recheck_lock_requested = Signal()

    def __init__(
        self,
        power_auto_enabled: bool = False,
        power_auto_ac_power: str = "default",
        power_auto_ac_kbd: str = "unchanged",
        power_auto_ac_led: str = "unchanged",
        power_auto_dc_power: str = "silent",
        power_auto_dc_kbd: str = "off",
        power_auto_dc_led: str = "unchanged",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._lang = "zh"
        self._theme: ThemePalette | None = None
        self._power_locked = False
        self._power_source_ac: int | None = None
        self._kbd_status_mode: str | None = None
        self._current_charge_mode: str | None = None
        self._current_charge_range: str | None = None
        self._state_key: str | None = None
        self._raw_state: str | None = None
        self._raw_cycles: str | None = None
        self._raw_voltage_main: str | None = None
        self._raw_voltage_sub: str = ""
        self._charge_cards: dict[str, OptionCard] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_lbl = QLabel("")
        self.title_lbl.setProperty("pageTitle", True)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setProperty("pageSub", True)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.sub_lbl)

        self.btn_refresh = QPushButton("")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)

        header.addLayout(title_col, 1)
        header.addWidget(self.btn_refresh)
        layout.addLayout(header)

        hero = SurfaceCard()
        hero_h = QHBoxLayout(hero)
        hero_h.setContentsMargins(22, 18, 22, 18)
        hero_h.setSpacing(24)

        self.battery_ring = BatteryRingWidget()
        hero_h.addWidget(self.battery_ring, alignment=Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setSpacing(12)

        top_meta = QHBoxLayout()
        top_meta.setSpacing(10)
        self.active_mode_title = QLabel("")
        self.active_mode_title.setProperty("cardTitle", True)

        self.state_pill = QLabel("")
        self.state_pill.setProperty("pill", True)

        top_meta.addWidget(self.active_mode_title)
        top_meta.addStretch()
        top_meta.addWidget(self.state_pill)
        info_col.addLayout(top_meta)

        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(10)

        self.tile_capacity = MetricTile("")
        self.tile_energy = MetricTile("")
        self.tile_voltage = MetricTile("")
        self.tile_health = MetricTile("")
        self.tile_cycles = MetricTile("")
        self.tile_limit = MetricTile("")

        for idx, tile in enumerate([
            self.tile_capacity,
            self.tile_energy,
            self.tile_voltage,
            self.tile_health,
            self.tile_cycles,
            self.tile_limit,
        ]):
            metrics_grid.addWidget(tile, idx // 3, idx % 3)
        info_col.addLayout(metrics_grid)

        self.reset_note_lbl = QLabel("")
        self.reset_note_lbl.setProperty("muted", True)
        self.reset_note_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.reset_note_lbl.setWordWrap(True)
        info_col.addWidget(self.reset_note_lbl)

        hero_h.addLayout(info_col, 1)
        layout.addWidget(hero)

        charge_card = SurfaceCard()
        ccv = QVBoxLayout(charge_card)
        ccv.setContentsMargins(20, 16, 20, 16)
        ccv.setSpacing(12)

        self.select_sec_lbl = QLabel("")
        self.select_sec_lbl.setProperty("sectionTitle", True)
        ccv.addWidget(self.select_sec_lbl)

        grid = QGridLayout()
        grid.setSpacing(12)

        self.charge_group = QButtonGroup(self)
        self.charge_group.setExclusive(True)

        for idx, mode in enumerate(("desk", "lifespan", "balanced", "high", "full")):
            card = OptionCard("", "", "", nested=True)
            card.clicked.connect(lambda _=False, m=mode: self.charge_mode_selected.emit(m))
            self.charge_group.addButton(card)
            self._charge_cards[mode] = card
            grid.addWidget(card, idx // 3, idx % 3)

        for col in range(3):
            grid.setColumnStretch(col, 1)

        ccv.addLayout(grid)
        layout.addWidget(charge_card)

        # ---- 底部卡片：供电场景联动（AC / DC 自动切换电源档位、键盘背光与电源 LED 环）----
        power_auto_card = SurfaceCard()
        pav = QVBoxLayout(power_auto_card)
        pav.setContentsMargins(20, 16, 20, 16)
        pav.setSpacing(10)

        pa_hdr = QHBoxLayout()
        pa_hdr.setSpacing(8)
        self.card_power_auto_lbl = QLabel("")
        self.card_power_auto_lbl.setProperty("sectionTitle", True)
        self.power_auto_src_pill = QLabel("")
        self.power_auto_kbd_pill = QLabel("")
        self.power_auto_kbd_pill.setProperty("pill", True)
        pa_hdr.addWidget(self.card_power_auto_lbl)
        pa_hdr.addStretch()
        pa_hdr.addWidget(self.power_auto_src_pill)
        pa_hdr.addWidget(self.power_auto_kbd_pill)
        pav.addLayout(pa_hdr)

        self.power_auto_desc_lbl = QLabel("")
        self.power_auto_desc_lbl.setProperty("muted", True)
        self.power_auto_desc_lbl.setWordWrap(True)
        pav.addWidget(self.power_auto_desc_lbl)

        self.power_auto_lock_bar = QFrame()
        self.power_auto_lock_bar.setProperty("lockBanner", True)
        pa_lock_h = QHBoxLayout(self.power_auto_lock_bar)
        pa_lock_h.setContentsMargins(12, 7, 10, 7)
        pa_lock_h.setSpacing(10)

        self.power_auto_locked_lbl = QLabel("")
        self.power_auto_locked_lbl.setProperty("lockBannerText", True)
        self.power_auto_locked_lbl.setWordWrap(True)

        self.btn_power_auto_recheck = QPushButton("")
        self.btn_power_auto_recheck.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_power_auto_recheck.clicked.connect(self.power_auto_recheck_lock_requested.emit)

        pa_lock_h.addWidget(self.power_auto_locked_lbl, 1)
        pa_lock_h.addWidget(self.btn_power_auto_recheck)
        self.power_auto_lock_bar.setVisible(False)
        pav.addWidget(self.power_auto_lock_bar)

        self.power_auto_cb = ModernCheckBox("")
        self.power_auto_cb.setChecked(power_auto_enabled)
        self.power_auto_cb.toggled.connect(self._on_power_auto_toggled)
        pav.addWidget(self.power_auto_cb)

        pa_row = QHBoxLayout()
        pa_row.setSpacing(10)

        self._pa_title_labels: dict[str, QLabel] = {}
        self._pa_field_labels: list[tuple[QLabel, str]] = []
        self._pa_combos: dict[tuple[str, str], ModernComboBox] = {}

        pa_specs = (
            ("ac", power_auto_ac_power, power_auto_ac_kbd, power_auto_ac_led),
            ("dc", power_auto_dc_power, power_auto_dc_kbd, power_auto_dc_led),
        )
        for src, init_power, init_kbd, init_led in pa_specs:
            tile = QFrame()
            tile.setProperty("metricTile", True)
            tv = QVBoxLayout(tile)
            tv.setContentsMargins(12, 10, 12, 10)
            tv.setSpacing(8)

            t_lbl = QLabel("")
            t_lbl.setProperty("cardTitle", True)
            tv.addWidget(t_lbl)
            self._pa_title_labels[src] = t_lbl

            pa_grid = QGridLayout()
            pa_grid.setContentsMargins(0, 0, 0, 0)
            pa_grid.setHorizontalSpacing(10)
            pa_grid.setVerticalSpacing(8)

            lbl_prof = QLabel("")
            lbl_prof.setProperty("fieldLabel", True)
            cmb_prof = self._make_rule_combo(_POWER_AUTO_PROFILE_OPTS, init_power, src, "power")
            self._pa_field_labels.append((lbl_prof, "power_auto_lbl_profile"))
            self._pa_combos[(src, "power")] = cmb_prof

            lbl_kbd = QLabel("")
            lbl_kbd.setProperty("fieldLabel", True)
            cmb_kbd = self._make_rule_combo(_POWER_AUTO_KBD_OPTS, init_kbd, src, "kbd")
            self._pa_field_labels.append((lbl_kbd, "power_auto_lbl_kbd"))
            self._pa_combos[(src, "kbd")] = cmb_kbd

            lbl_led = QLabel("")
            lbl_led.setProperty("fieldLabel", True)
            cmb_led = self._make_rule_combo(_POWER_AUTO_LED_OPTS, init_led, src, "led")
            self._pa_field_labels.append((lbl_led, "power_auto_lbl_led"))
            self._pa_combos[(src, "led")] = cmb_led

            pa_grid.addWidget(lbl_prof, 0, 0)
            pa_grid.addWidget(cmb_prof, 0, 1)
            pa_grid.addWidget(lbl_kbd, 1, 0)
            pa_grid.addWidget(cmb_kbd, 1, 1)
            pa_grid.addWidget(lbl_led, 2, 0)
            pa_grid.addWidget(cmb_led, 2, 1)
            pa_grid.setColumnStretch(1, 1)
            tv.addLayout(pa_grid)

            pa_row.addWidget(tile, 1)

        pav.addLayout(pa_row)
        layout.addWidget(power_auto_card)
        layout.addStretch()

        self._sync_power_auto_controls_enabled()

    @property
    def battery_percent(self) -> int | None:
        return self.battery_ring.percent

    @property
    def current_charge_mode(self) -> str | None:
        return self._current_charge_mode

    @property
    def current_charge_range(self) -> str | None:
        return self._current_charge_range

    def _make_rule_combo(
        self,
        options: tuple[tuple[str, str], ...],
        initial_val: str,
        src: str,
        target: str,
    ) -> ModernComboBox:
        combo = ModernComboBox()
        matched_idx = 0
        for i, (val, _tr_key) in enumerate(options):
            combo.addItem("", val)
            if val == initial_val:
                matched_idx = i
        combo.setCurrentIndex(matched_idx)
        combo.currentIndexChanged.connect(
            lambda idx, c=combo, s=src, t=target: self.power_auto_rule_changed.emit(
                s, t, str(c.itemData(idx) or "unchanged")
            )
        )
        return combo

    def _sync_power_auto_controls_enabled(self) -> None:
        enabled = self.power_auto_cb.isChecked()
        locked_tip = tr(self._lang, "power_auto_profile_locked_tip") if self._power_locked else ""
        for (_src, target), combo in self._pa_combos.items():
            if target == "power":
                combo.setEnabled(enabled and not self._power_locked)
                combo.setToolTip(locked_tip)
            else:
                combo.setEnabled(enabled)
                combo.setToolTip("")

    def _refresh_power_auto_pills(self) -> None:
        if self._power_source_ac == 1:
            src_txt = tr(self._lang, "power_auto_pill_src_ac")
        elif self._power_source_ac == 0:
            src_txt = tr(self._lang, "power_auto_pill_src_dc")
        else:
            src_txt = tr(self._lang, "power_auto_pill_src_unknown")
        self.power_auto_src_pill.setText(src_txt)

        if self._theme is not None:
            t = self._theme
            if self._power_source_ac == 1:
                bg, bd, fg = t.eco_soft_bg, t.eco_soft_border, t.eco_soft_text
            elif self._power_source_ac == 0:
                bg, bd, fg = t.warn_soft_bg, t.warn_soft_border, t.warn_soft_text
            else:
                bg, bd, fg = t.badge_bg, t.border, t.badge_text
            self.power_auto_src_pill.setStyleSheet(
                f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
                f"border-radius: 7px; padding: 3px 10px; font-size: 8.5pt; font-weight: 500;"
            )

        if self._kbd_status_mode in ("off", "low", "medium", "high", "custom"):
            val = tr(self._lang, f"kbd_{self._kbd_status_mode}_title")
            self.power_auto_kbd_pill.setText(tr(self._lang, "power_auto_pill_kbd_fmt", val=val))
        else:
            self.power_auto_kbd_pill.setText(tr(self._lang, "power_auto_pill_kbd_unknown"))

    def set_power_source_status(self, ac_status: int | None) -> None:
        self._power_source_ac = ac_status
        self._refresh_power_auto_pills()

    def set_kbd_status(self, kbd_mode: str | None) -> None:
        self._kbd_status_mode = kbd_mode
        self._refresh_power_auto_pills()

    def set_power_locked(self, locked: bool) -> None:
        self._power_locked = bool(locked)
        self.power_auto_lock_bar.setVisible(self._power_locked)
        self._sync_power_auto_controls_enabled()

    def _on_power_auto_toggled(self, checked: bool) -> None:
        self._sync_power_auto_controls_enabled()
        self.power_auto_toggled.emit(checked)

    def apply_theme(self, theme: ThemePalette, font_family: str) -> None:
        self._theme = theme
        self.battery_ring.apply_theme(theme, font_family)
        self.refresh_rich_texts(theme)
        self._refresh_power_auto_pills()

    def refresh_rich_texts(self, theme: ThemePalette) -> None:
        self.reset_note_lbl.setText(
            tr(self._lang, "bat_reset_note", em=theme.text_primary, warn=theme.warn_soft_text)
        )

    def _refresh_state_pill(self) -> None:
        if self._state_key:
            self.state_pill.setText(tr(self._lang, self._state_key))
        elif self._raw_state:
            self.state_pill.setText(self._raw_state)
        else:
            self.state_pill.setText(tr(self._lang, "bat_state_waiting"))

    def _refresh_limit_tile(self) -> None:
        if self._current_charge_range:
            self.tile_limit.set_value(self._current_charge_range)
        elif self._current_charge_mode == "full":
            self.tile_limit.set_value(tr(self._lang, "bat_limit_unlimited"))
        elif self._current_charge_mode:
            self.tile_limit.set_value(tr(self._lang, f"charge_{self._current_charge_mode}_badge"))
        else:
            self.tile_limit.set_value("--")

    def _refresh_localized_metrics(self) -> None:
        if self._raw_cycles:
            m_cycles = re.search(r"\d+", self._raw_cycles)
            display_val = (
                tr(self._lang, "cycles_fmt", n=m_cycles.group(0))
                if m_cycles
                else self._raw_cycles
            )
            self.tile_cycles.set_value(display_val)

        if self._raw_voltage_main:
            sub = self._raw_voltage_sub
            if sub:
                if self._lang == "zh":
                    sub = sub.replace("/cell", "/节").replace("/яч.", "/节")
                elif self._lang == "ru":
                    sub = sub.replace("/节", "/яч.").replace("/cell", "/яч.")
                else:
                    sub = sub.replace("/节", "/cell").replace("/яч.", "/cell")
            self.tile_voltage.set_value(self._raw_voltage_main, sub)

        self._refresh_limit_tile()

    def apply_language(self, lang: str, theme: ThemePalette) -> None:
        self._lang = lang
        self.title_lbl.setText(tr(lang, "bat_title"))
        self.sub_lbl.setText(tr(lang, "bat_sub"))
        self.btn_refresh.setText(tr(lang, "btn_read_latest"))

        self._refresh_state_pill()
        self._refresh_policy_header()
        self._refresh_localized_metrics()

        self.tile_capacity.set_label(tr(lang, "tile_capacity"))
        self.tile_energy.set_label(tr(lang, "tile_energy"))
        self.tile_voltage.set_label(tr(lang, "tile_voltage"))
        self.tile_health.set_label(tr(lang, "tile_health"))
        self.tile_cycles.set_label(tr(lang, "tile_cycles"))
        self.tile_limit.set_label(tr(lang, "tile_limit"))
        self.select_sec_lbl.setText(tr(lang, "bat_select_section"))

        for mode, card in self._charge_cards.items():
            card.set_texts(
                tr(lang, f"charge_{mode}_title"),
                tr(lang, f"charge_{mode}_badge"),
                tr(lang, f"charge_{mode}_desc"),
            )

        self._theme = theme
        self.card_power_auto_lbl.setText(tr(lang, "card_power_auto"))
        self.power_auto_desc_lbl.setText(tr(lang, "power_auto_desc"))
        self.power_auto_locked_lbl.setText(tr(lang, "power_auto_locked_hint"))
        self.btn_power_auto_recheck.setText(tr(lang, "btn_recheck"))
        self.power_auto_cb.setText(tr(lang, "cb_power_auto"))
        self._pa_title_labels["ac"].setText(tr(lang, "power_auto_ac_title"))
        self._pa_title_labels["dc"].setText(tr(lang, "power_auto_dc_title"))
        for lbl, tr_key in self._pa_field_labels:
            lbl.setText(tr(lang, tr_key))
        opts_map = {
            "power": _POWER_AUTO_PROFILE_OPTS,
            "kbd": _POWER_AUTO_KBD_OPTS,
            "led": _POWER_AUTO_LED_OPTS,
        }
        for (_src, target), combo in self._pa_combos.items():
            opts = opts_map[target]
            c_idx = combo.currentIndex()
            combo.blockSignals(True)
            for i, (_val, opt_key) in enumerate(opts):
                combo.setItemText(i, tr(lang, opt_key))
            if c_idx >= 0:
                combo.setCurrentIndex(c_idx)
            combo.blockSignals(False)
        self._sync_power_auto_controls_enabled()
        self._refresh_power_auto_pills()

        self.refresh_rich_texts(theme)

    def _refresh_policy_header(self) -> None:
        if self._current_charge_mode:
            label = tr(self._lang, f"charge_{self._current_charge_mode}_title")
            title_txt = tr(self._lang, "bat_policy_fmt", label=label)
            suffix = self._current_charge_range or tr(self._lang, f"charge_{self._current_charge_mode}_badge")
            if suffix:
                title_txt += f" ({suffix})"
            self.active_mode_title.setText(title_txt)
            tone = "eco" if self._current_charge_mode in ("desk", "lifespan") else "accent"
            self.battery_ring.set_data(self.battery_ring.percent, label, tone)
        else:
            self.active_mode_title.setText(tr(self._lang, "bat_policy_reading"))
            self.battery_ring.set_data(self.battery_ring.percent, tr(self._lang, "ring_waiting"))

    def set_charge_percent(self, percent: int | None) -> None:
        sub = (
            tr(self._lang, f"charge_{self._current_charge_mode}_title")
            if self._current_charge_mode
            else tr(self._lang, "ring_current")
        )
        self.battery_ring.set_data(percent, sub)

    def set_charge_mode(self, mode: str | None, range_text: str | None = None) -> None:
        self._current_charge_mode = mode if mode in self._charge_cards else None
        self._current_charge_range = range_text

        self.charge_group.setExclusive(False)
        for m, c in self._charge_cards.items():
            checked = self._current_charge_mode is not None and m == self._current_charge_mode
            if c.isChecked() != checked:
                c.blockSignals(True)
                c.setChecked(checked)
                c.blockSignals(False)
            c._sync_selected_style(checked)
        self.charge_group.setExclusive(True)

        self._refresh_limit_tile()
        self._refresh_policy_header()

    def set_limit_text(self, range_text: str) -> None:
        self._current_charge_range = range_text
        self.tile_limit.set_value(range_text)
        self._refresh_policy_header()

    def apply_battery_snapshot(self, snap: BatterySnapshot) -> None:
        if snap.state_key or snap.state:
            self._state_key = snap.state_key
            self._raw_state = snap.state
            self._refresh_state_pill()
        if snap.voltage_main:
            self._raw_voltage_main = snap.voltage_main
            self._raw_voltage_sub = snap.voltage_sub
        if snap.percent is not None:
            self.set_charge_percent(snap.percent)
        if snap.capacity_main:
            self.tile_capacity.set_value(snap.capacity_main)
        if snap.energy:
            self.tile_energy.set_value(snap.energy)
        if snap.health:
            self.tile_health.set_value(snap.health)
        if snap.cycles:
            self._raw_cycles = snap.cycles
        self._refresh_localized_metrics()