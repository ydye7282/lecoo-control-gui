from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.i18n import tr
from ui.styles import ThemePalette
from ui.widgets import FanControlRow, MetricTile, OptionCard, SurfaceCard

DEFAULT_FAN_PWM = 150


class ThermalPage(QWidget):
    """性能、温控与独立风扇控制页面。"""

    refresh_requested = Signal()
    recheck_lock_requested = Signal()
    power_mode_selected = Signal(str)
    locked_power_clicked = Signal()
    fan_command_requested = Signal(str, str, int)
    restore_all_fans_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lang = "zh"
        self._power_cards: dict[str, OptionCard] = {}
        self._raw_temp_labels: list[str] = []
        self._raw_fan_labels: list[str | None] = [None, None]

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

        # ---- 卡片 1：实时监测（高频刷新容器关闭软渲染投影，避免浅色主题卡顿）----
        sensor_card = SurfaceCard(elevated=False)
        sensor_card.setProperty("sensorCard", True)
        sv = QVBoxLayout(sensor_card)
        sv.setContentsMargins(20, 16, 20, 16)
        sv.setSpacing(12)

        self.card_sensors_lbl = QLabel("")
        self.card_sensors_lbl.setProperty("cardTitle", True)
        sv.addWidget(self.card_sensors_lbl)

        sensor_tiles = QHBoxLayout()
        sensor_tiles.setSpacing(10)
        self.tile_temp_1 = MetricTile("", "-- °C")
        self.tile_temp_2 = MetricTile("", "-- °C")
        self.tile_fan_1 = MetricTile("", "-- RPM")
        self.tile_fan_2 = MetricTile("", "-- RPM")
        sensor_tiles.addWidget(self.tile_temp_1, 1)
        sensor_tiles.addWidget(self.tile_temp_2, 1)
        sensor_tiles.addWidget(self.tile_fan_1, 1)
        sensor_tiles.addWidget(self.tile_fan_2, 1)
        sv.addLayout(sensor_tiles)

        layout.addWidget(sensor_card)

        # ---- 卡片 2：EC 电源 / TDP 档位（统一收进 SurfaceCard，内嵌模式卡）----
        power_card = SurfaceCard()
        pv = QVBoxLayout(power_card)
        pv.setContentsMargins(20, 16, 20, 16)
        pv.setSpacing(12)

        self.sec_power_lbl = QLabel("")
        self.sec_power_lbl.setProperty("cardTitle", True)
        pv.addWidget(self.sec_power_lbl)

        self.power_lock_banner = QFrame()
        self.power_lock_banner.setProperty("lockBanner", True)
        lb_h = QHBoxLayout(self.power_lock_banner)
        lb_h.setContentsMargins(14, 9, 12, 9)
        lb_h.setSpacing(10)
        self.lock_banner_lbl = QLabel("")
        self.lock_banner_lbl.setProperty("lockBannerText", True)
        self.lock_banner_lbl.setWordWrap(True)
        self.btn_recheck_pm = QPushButton("")
        self.btn_recheck_pm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recheck_pm.clicked.connect(self.recheck_lock_requested.emit)
        lb_h.addWidget(self.lock_banner_lbl, 1)
        lb_h.addWidget(self.btn_recheck_pm)
        self.power_lock_banner.setVisible(False)
        pv.addWidget(self.power_lock_banner)

        power_row = QHBoxLayout()
        power_row.setSpacing(12)
        self.power_group = QButtonGroup(self)
        self.power_group.setExclusive(True)
        for mode in ("silent", "default", "perf"):
            card = OptionCard("", mode, "", nested=True)
            card.clicked.connect(lambda _=False, m=mode: self.power_mode_selected.emit(m))
            card.locked_clicked.connect(self.locked_power_clicked.emit)
            self.power_group.addButton(card)
            self._power_cards[mode] = card
            power_row.addWidget(card)
        pv.addLayout(power_row)

        layout.addWidget(power_card)

        # ---- 卡片 3：独立风扇控制（包含滑块高频重绘，关闭软渲染投影保证拖动丝滑）----
        fan_ctrl = SurfaceCard(elevated=False)
        fc_v = QVBoxLayout(fan_ctrl)
        fc_v.setContentsMargins(20, 16, 20, 16)
        fc_v.setSpacing(12)

        fan_hdr = QHBoxLayout()
        self.sec_fan_ctrl_lbl = QLabel("")
        self.sec_fan_ctrl_lbl.setProperty("cardTitle", True)

        self.btn_fans_reset_auto = QPushButton("")
        self.btn_fans_reset_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fans_reset_auto.clicked.connect(self.restore_all_fans_requested.emit)

        fan_hdr.addWidget(self.sec_fan_ctrl_lbl)
        fan_hdr.addStretch()
        fan_hdr.addWidget(self.btn_fans_reset_auto)
        fc_v.addLayout(fan_hdr)

        guide_box = QFrame()
        guide_box.setProperty("guideBox", True)
        gv = QVBoxLayout(guide_box)
        gv.setContentsMargins(14, 11, 14, 11)
        gv.setSpacing(6)
        self.guide_labels: list[QLabel] = []
        for _ in range(4):
            lbl = QLabel("")
            lbl.setProperty("guideText", True)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            self.guide_labels.append(lbl)
            gv.addWidget(lbl)
        fc_v.addWidget(guide_box)

        self.cpu_fan_row = FanControlRow("cpu", "CPU")
        self.cpu_fan_row.command_requested.connect(self.fan_command_requested.emit)

        self.gpu_fan_row = FanControlRow("gpu", "GPU")
        self.gpu_fan_row.command_requested.connect(self.fan_command_requested.emit)

        fc_v.addWidget(self.cpu_fan_row)
        fc_v.addWidget(self.gpu_fan_row)

        layout.addWidget(fan_ctrl)
        layout.addStretch()

    def _format_temp_label(self, raw_label: str) -> str:
        low = raw_label.lower()
        if "cpu" in low:
            return tr(self._lang, "tile_cpu_temp")
        if (
            "系统" in raw_label
            or "主板" in raw_label
            or "机身" in raw_label
            or any(k in low for k in ("sys", "system", "board", "chassis", "mb"))
        ):
            return tr(self._lang, "tile_board_temp")
        return raw_label

    def _format_fan_label(self, raw_label: str) -> str:
        low = raw_label.lower()
        if "cpu" in low:
            return tr(self._lang, "tile_cpu_fan")
        if "gpu" in low:
            return tr(self._lang, "tile_gpu_fan")
        return raw_label

    def _refresh_sensor_labels(self) -> None:
        if len(self._raw_temp_labels) >= 1:
            self.tile_temp_1.set_label(self._format_temp_label(self._raw_temp_labels[0]))
        else:
            self.tile_temp_1.set_label(tr(self._lang, "tile_cpu_temp"))

        if len(self._raw_temp_labels) >= 2:
            self.tile_temp_2.set_label(self._format_temp_label(self._raw_temp_labels[1]))
        else:
            self.tile_temp_2.set_label(tr(self._lang, "tile_board_temp"))
        self.tile_temp_2.setToolTip(tr(self._lang, "tile_board_temp_tip"))

        cpu_raw = self._raw_fan_labels[0] if len(self._raw_fan_labels) >= 1 else None
        gpu_raw = self._raw_fan_labels[1] if len(self._raw_fan_labels) >= 2 else None
        self.tile_fan_1.set_label(
            self._format_fan_label(cpu_raw) if cpu_raw else tr(self._lang, "tile_cpu_fan")
        )
        self.tile_fan_2.set_label(
            self._format_fan_label(gpu_raw) if gpu_raw else tr(self._lang, "tile_gpu_fan")
        )

    def refresh_rich_texts(self, theme: ThemePalette) -> None:
        for idx, lbl in enumerate(self.guide_labels, start=1):
            lbl.setText(tr(self._lang, f"fan_guide_{idx}", em=theme.text_primary, warn=theme.warn_soft_text))

    def apply_language(self, lang: str, theme: ThemePalette) -> None:
        self._lang = lang
        self.title_lbl.setText(tr(lang, "thm_title"))
        self.sub_lbl.setText(tr(lang, "thm_sub"))
        self.btn_refresh.setText(tr(lang, "btn_refresh_sensors"))
        self.card_sensors_lbl.setText(tr(lang, "card_sensors"))
        self._refresh_sensor_labels()
        self.sec_power_lbl.setText(tr(lang, "sec_power"))
        self.lock_banner_lbl.setText(tr(lang, "lock_banner_text"))
        self.btn_recheck_pm.setText(tr(lang, "btn_recheck"))

        for mode, card in self._power_cards.items():
            card.set_texts(
                tr(lang, f"power_{mode}_title"),
                mode,
                tr(lang, f"power_{mode}_desc"),
            )

        self.sec_fan_ctrl_lbl.setText(tr(lang, "sec_fan_ctrl"))
        self.btn_fans_reset_auto.setText(tr(lang, "btn_fans_reset_auto"))
        self.cpu_fan_row.set_i18n(
            tr(lang, "tile_cpu_fan"),
            tr(lang, "fan_mode_auto"),
            tr(lang, "fan_mode_full"),
            tr(lang, "fan_mode_custom"),
            tr(lang, "btn_apply"),
        )
        self.gpu_fan_row.set_i18n(
            tr(lang, "tile_gpu_fan"),
            tr(lang, "fan_mode_auto"),
            tr(lang, "fan_mode_full"),
            tr(lang, "fan_mode_custom"),
            tr(lang, "btn_apply"),
        )
        self.refresh_rich_texts(theme)

    def set_power_locked(self, locked: bool) -> None:
        self.power_lock_banner.setVisible(locked)
        for card in self._power_cards.values():
            card.set_locked(locked)

    def select_power_card(self, mode: str) -> None:
        if mode not in self._power_cards:
            return
        self.power_group.setExclusive(False)
        for m, c in self._power_cards.items():
            checked = (m == mode)
            if c.isChecked() != checked:
                c.blockSignals(True)
                c.setChecked(checked)
                c.blockSignals(False)
            c._sync_selected_style(checked)
        self.power_group.setExclusive(True)

    def set_fan_states(self, cpu_mode: str, cpu_pwm: int, gpu_mode: str, gpu_pwm: int) -> None:
        self.cpu_fan_row.set_state(cpu_mode, cpu_pwm)
        self.gpu_fan_row.set_state(gpu_mode, gpu_pwm)

    def set_single_fan_state(self, target: str, mode: str, pwm: int) -> None:
        if target == "cpu":
            self.cpu_fan_row.set_state(mode, pwm)
        elif target == "gpu":
            self.gpu_fan_row.set_state(mode, pwm)

    def reset_fans_ui_to_auto(self) -> None:
        """恢复双风扇为自动模式，并将手动 PWM 复位到初始值 150。"""
        self.cpu_fan_row.set_state("auto", DEFAULT_FAN_PWM)
        self.gpu_fan_row.set_state("auto", DEFAULT_FAN_PWM)

    def apply_temps(self, pairs: list[tuple[str, str]]) -> None:
        if not pairs:
            self._raw_temp_labels = []
            self._refresh_sensor_labels()
            self.tile_temp_1.set_value("-- °C")
            self.tile_temp_2.set_value("-- °C")
            return
        self._raw_temp_labels = [p[0] for p in pairs[:2]]
        self._refresh_sensor_labels()
        self.tile_temp_1.set_value(pairs[0][1])
        if len(pairs) >= 2:
            self.tile_temp_2.set_value(pairs[1][1])
        else:
            self.tile_temp_2.set_value("-- °C")

    def apply_fans(self, pairs: list[tuple[str, str]]) -> None:
        if not pairs:
            self._raw_fan_labels = [None, None]
            self._refresh_sensor_labels()
            self.tile_fan_1.set_value("-- RPM")
            self.tile_fan_2.set_value("-- RPM")
            self.cpu_fan_row.set_rpm("-- RPM")
            self.gpu_fan_row.set_rpm("-- RPM")
            return

        cpu_entry: tuple[str, str] | None = None
        gpu_entry: tuple[str, str] | None = None
        unmatched: list[tuple[str, str]] = []

        for label, val in pairs:
            low = label.lower()
            if "cpu" in low and cpu_entry is None:
                cpu_entry = (label, val)
            elif "gpu" in low and gpu_entry is None:
                gpu_entry = (label, val)
            else:
                unmatched.append((label, val))

        for item in unmatched:
            if cpu_entry is None:
                cpu_entry = item
            elif gpu_entry is None:
                gpu_entry = item

        self._raw_fan_labels = [
            cpu_entry[0] if cpu_entry else None,
            gpu_entry[0] if gpu_entry else None,
        ]
        self._refresh_sensor_labels()

        cpu_val = cpu_entry[1] if cpu_entry else "-- RPM"
        gpu_val = gpu_entry[1] if gpu_entry else "-- RPM"
        self.tile_fan_1.set_value(cpu_val)
        self.cpu_fan_row.set_rpm(cpu_val)
        self.tile_fan_2.set_value(gpu_val)
        self.gpu_fan_row.set_rpm(gpu_val)