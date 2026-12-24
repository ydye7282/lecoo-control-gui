from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePalette:
    name: str
    is_dark: bool

    bg_canvas: str
    bg_sidebar: str
    bg_card: str
    bg_card_hover: str
    bg_card_selected: str
    bg_tile: str
    bg_input: str
    bg_segment: str

    border: str
    border_subtle: str
    border_hover: str
    border_selected: str

    text_primary: str
    text_secondary: str
    text_muted: str

    accent: str
    accent_hover: str
    accent_text_on_solid: str
    nav_active_bg: str
    nav_active_text: str
    nav_icon_normal: str
    nav_icon_active: str

    badge_bg: str
    badge_text: str
    badge_selected_bg: str
    badge_selected_text: str

    eco: str
    eco_soft_bg: str
    eco_soft_border: str
    eco_soft_text: str
    warn_soft_bg: str
    warn_soft_border: str
    warn_soft_text: str
    danger_bg: str
    danger_hover: str
    danger_border: str
    danger_text: str

    ring_track: str
    scrollbar: str
    btn_bg: str
    btn_hover: str
    btn_pressed: str


DARK_THEME = ThemePalette(
    name="dark",
    is_dark=True,
    bg_canvas="#101114",
    bg_sidebar="#15161B",
    bg_card="#1A1B21",
    bg_card_hover="#20222A",
    bg_card_selected="#1C2030",
    bg_tile="#131419",
    bg_input="#121318",
    bg_segment="#101114",
    border="#262832",
    border_subtle="#21232C",
    border_hover="#373A48",
    border_selected="#6C80EC",
    text_primary="#ECEEF3",
    text_secondary="#A2A7B5",
    text_muted="#6E7382",
    accent="#586DE0",
    accent_hover="#4B60D2",
    accent_text_on_solid="#F8FAFC",
    nav_active_bg="#21232D",
    nav_active_text="#E4E8FF",
    nav_icon_normal="#7C8294",
    nav_icon_active="#8DA0F8",
    badge_bg="#252731",
    badge_text="#9BA1B2",
    badge_selected_bg="#2C355E",
    badge_selected_text="#C8D3FF",
    eco="#4FB88E",
    eco_soft_bg="#172822",
    eco_soft_border="#284A3E",
    eco_soft_text="#79D2AE",
    warn_soft_bg="#262015",
    warn_soft_border="#493A1E",
    warn_soft_text="#ECC67A",
    danger_bg="#2C1B1F",
    danger_hover="#3B2228",
    danger_border="#662E38",
    danger_text="#F09BA8",
    ring_track="#252731",
    scrollbar="#3E4252",
    btn_bg="#21232B",
    btn_hover="#292C36",
    btn_pressed="#191B21",
)

LIGHT_THEME = ThemePalette(
    name="light",
    is_dark=False,
    bg_canvas="#EBEEF3",
    bg_sidebar="#F6F7FA",
    bg_card="#FFFFFF",
    bg_card_hover="#FAFBFD",
    bg_card_selected="#F4F6FF",
    bg_tile="#F6F8FB",
    bg_input="#F5F7FA",
    bg_segment="#E5E8F0",
    border="#DDE1EB",
    border_subtle="#E8ECF3",
    border_hover="#C5CCDC",
    border_selected="#4B5FD0",
    text_primary="#171921",
    text_secondary="#4B5160",
    text_muted="#7E8596",
    accent="#4B5FD0",
    accent_hover="#3E51BE",
    accent_text_on_solid="#FFFFFF",
    nav_active_bg="#FFFFFF",
    nav_active_text="#394BB3",
    nav_icon_normal="#7A8193",
    nav_icon_active="#4B5FD0",
    badge_bg="#EEF0F5",
    badge_text="#5E6575",
    badge_selected_bg="#4B5FD0",
    badge_selected_text="#FFFFFF",
    eco="#26966D",
    eco_soft_bg="#E4F4EE",
    eco_soft_border="#B7E1D1",
    eco_soft_text="#1D7554",
    warn_soft_bg="#FDF2D8",
    warn_soft_border="#E4C585",
    warn_soft_text="#9C5708",
    danger_bg="#FCEFF1",
    danger_hover="#FADFE4",
    danger_border="#E7B4BE",
    danger_text="#B22E44",
    ring_track="#E5E8F0",
    scrollbar="#BCC3D4",
    btn_bg="#FFFFFF",
    btn_hover="#F4F6FA",
    btn_pressed="#EAEEF5",
)

THEMES: dict[str, ThemePalette] = {
    "dark": DARK_THEME,
    "light": LIGHT_THEME,
}


def build_stylesheet(t: ThemePalette, font_family: str = "HarmonyOS Sans SC") -> str:
    font_stack = f'"{font_family}", "Microsoft YaHei UI", "Segoe UI", sans-serif'
    log_font_stack = f'"{font_family}", "Cascadia Mono", "Consolas", sans-serif'

    return f"""
* {{
    font-family: {font_stack};
    outline: none;
}}

QMainWindow, QDialog, QWidget#rootContainer {{
    background-color: {t.bg_canvas};
    color: {t.text_primary};
}}

QLabel {{
    color: {t.text_primary};
    background: transparent;
}}

QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}

/* 左侧导航栏与居中品牌头 */
QFrame#sidebar {{
    background-color: {t.bg_sidebar};
    border-right: 1px solid {t.border};
}}

QLabel#brandTitle {{
    color: {t.text_primary};
    font-size: 16.5pt;
    font-weight: 700;
    letter-spacing: 3px;
    padding-left: 3px;
}}

QLabel#brandSub {{
    color: {t.text_muted};
    font-size: 8pt;
    font-weight: 400;
}}

QFrame#brandDivider {{
    background-color: {t.border_subtle};
    max-height: 1px;
    min-height: 1px;
}}

QFrame[vDivider="true"] {{
    background-color: {t.border};
    max-width: 1px;
    min-width: 1px;
    margin: 2px 4px;
}}

QPushButton[navBtn="true"] {{
    background-color: transparent;
    color: {t.text_secondary};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 9px 13px;
    text-align: left;
    font-size: 9.5pt;
    font-weight: 400;
}}

QPushButton[navBtn="true"]:hover {{
    background-color: {t.bg_card_hover};
    color: {t.text_primary};
}}

QPushButton[navBtn="true"]:checked {{
    background-color: {t.nav_active_bg};
    color: {t.nav_active_text};
    border: 1px solid {t.border};
    font-weight: 500;
}}

/* 自定义极简无边框顶栏 */
QFrame#customTitleBar {{
    background: transparent;
    border: none;
}}

/* 未检测到 lecoo-control 顶部安装引导横幅 */
QFrame#missingCliBanner {{
    background-color: {t.warn_soft_bg};
    border-bottom: 1px solid {t.warn_soft_border};
}}

QLabel[missingTitle="true"] {{
    color: {t.warn_soft_text};
    font-size: 9.5pt;
    font-weight: 700;
}}

QLabel[missingDesc="true"] {{
    color: {t.text_secondary};
    font-size: 9pt;
    font-weight: 400;
}}

/* 通用分段切换器 */
QFrame[segmentBar="true"] {{
    background-color: {t.bg_segment};
    border: 1px solid {t.border};
    border-radius: 9px;
    padding: 2px;
}}

QPushButton[segmentBtn="true"] {{
    background-color: transparent;
    color: {t.text_muted};
    border: none;
    border-radius: 6px;
    padding: 5px 6px;
    font-size: 9pt;
    font-weight: 400;
}}

QPushButton[segmentBtn="true"]:hover {{
    color: {t.text_primary};
}}

QPushButton[segmentBtn="true"]:checked {{
    background-color: {t.bg_card};
    color: {t.text_primary};
    font-weight: 500;
}}

/* 紧凑型刷新间隔控件 */
QSpinBox[compactSpin="true"] {{
    padding: 3px 6px;
    border-radius: 7px;
    font-size: 9pt;
}}

/* 页面文字层级 */
QLabel[pageTitle="true"] {{
    font-size: 16pt;
    font-weight: 700;
    color: {t.text_primary};
}}

QLabel[pageSub="true"] {{
    font-size: 9.5pt;
    font-weight: 400;
    color: {t.text_muted};
}}

QLabel[sectionTitle="true"] {{
    font-size: 10pt;
    font-weight: 500;
    color: {t.text_secondary};
}}

QLabel[muted="true"] {{
    color: {t.text_muted};
    font-size: 9pt;
    font-weight: 400;
}}

QLabel[creditText="true"] {{
    color: {t.text_muted};
    font-size: 8.5pt;
    font-weight: 400;
}}

QLabel[fieldLabel="true"] {{
    color: {t.text_secondary};
    font-size: 9.5pt;
    font-weight: 500;
}}

/* 卡片容器 */
QFrame[surface="true"] {{
    background-color: {t.bg_card};
    border: 1px solid {t.border};
    border-radius: 14px;
}}

QFrame[metricTile="true"] {{
    background-color: {t.bg_tile};
    border: 1px solid {t.border_subtle};
    border-radius: 10px;
}}

QFrame[metricTile="true"] QSpinBox,
QFrame[metricTile="true"] QComboBox {{
    background-color: {t.bg_card};
}}

QFrame[metricTile="true"] QSpinBox:disabled,
QFrame[metricTile="true"] QComboBox:disabled {{
    background-color: {t.bg_tile};
}}

QFrame[guideBox="true"] {{
    background-color: {t.bg_tile};
    border: 1px solid {t.border_subtle};
    border-radius: 10px;
}}

QLabel[guideText="true"] {{
    color: {t.text_secondary};
    font-size: 9pt;
    font-weight: 400;
}}

/* 冲突锁定横幅 */
QFrame[lockBanner="true"] {{
    background-color: {t.warn_soft_bg};
    border: 1px solid {t.warn_soft_border};
    border-radius: 11px;
}}

QLabel[lockBannerText="true"] {{
    color: {t.warn_soft_text};
    font-size: 9pt;
    font-weight: 500;
}}

/* 实验功能分组卡片 */
QFrame[expBox="true"] {{
    background-color: {t.bg_tile};
    border: 1px dashed {t.border_hover};
    border-radius: 11px;
}}

QLabel[expBadge="true"] {{
    background-color: {t.warn_soft_bg};
    color: {t.warn_soft_text};
    border: 1px solid {t.warn_soft_border};
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 500;
}}

QLabel[tileLabel="true"] {{
    color: {t.text_muted};
    font-size: 8.5pt;
    font-weight: 400;
}}

QLabel[tileValue="true"] {{
    color: {t.text_primary};
    font-size: 10.5pt;
    font-weight: 500;
}}

QFrame[sensorCard="true"] QLabel[tileValue="true"] {{
    font-size: 13.5pt;
    font-weight: 700;
}}

QLabel[tileSub="true"] {{
    color: {t.text_muted};
    font-size: 8.5pt;
    font-weight: 400;
}}

QLabel[tileSub="true"][pending="true"] {{
    color: {t.accent};
    font-weight: 500;
}}

/* 交互式选项卡片 */
QPushButton[optionCard="true"] {{
    background-color: {t.bg_card};
    border: 1px solid {t.border};
    border-radius: 13px;
    text-align: left;
}}

QPushButton[optionCard="true"]:hover {{
    background-color: {t.bg_card_hover};
    border-color: {t.border_hover};
}}

QPushButton[optionCard="true"][selected="true"] {{
    background-color: {t.bg_card_selected};
    border: 1.5px solid {t.border_selected};
}}

QPushButton[optionCard="true"][nested="true"] {{
    background-color: {t.bg_tile};
    border: 1px solid {t.border_subtle};
}}

QPushButton[optionCard="true"][nested="true"]:hover {{
    background-color: {t.bg_card_hover};
    border-color: {t.border_hover};
}}

QPushButton[optionCard="true"][nested="true"][selected="true"] {{
    background-color: {t.bg_card_selected};
    border: 1.5px solid {t.border_selected};
}}

QPushButton[optionCard="true"][locked="true"]:hover {{
    background-color: {t.bg_card};
    border-color: {t.border};
}}

QPushButton[optionCard="true"][selected="true"][locked="true"]:hover {{
    background-color: {t.bg_card_selected};
    border-color: {t.border_selected};
}}

QPushButton[optionCard="true"][nested="true"][locked="true"]:hover {{
    background-color: {t.bg_tile};
    border-color: {t.border_subtle};
}}

QPushButton[optionCard="true"][nested="true"][selected="true"][locked="true"]:hover {{
    background-color: {t.bg_card_selected};
    border-color: {t.border_selected};
}}

QLabel[cardTitle="true"] {{
    font-size: 10pt;
    font-weight: 500;
    color: {t.text_primary};
}}

QLabel[cardDesc="true"] {{
    font-size: 9pt;
    font-weight: 400;
    color: {t.text_secondary};
}}

QLabel[badge="true"] {{
    background-color: {t.badge_bg};
    color: {t.badge_text};
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 500;
}}

QLabel#guiVerBadge {{
    padding: 1px 8px 2px 8px;
    margin-bottom: 1px;
}}

QLabel[badge="true"][selected="true"] {{
    background-color: {t.badge_selected_bg};
    color: {t.badge_selected_text};
    font-weight: 500;
}}

QLabel[pill="true"] {{
    background-color: {t.badge_bg};
    color: {t.text_secondary};
    border-radius: 7px;
    padding: 3px 10px;
    font-size: 8.5pt;
    font-weight: 500;
}}

QPushButton[dryRunPill="true"] {{
    background-color: {t.badge_bg};
    color: {t.text_secondary};
    border: 1px solid {t.border};
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: 500;
}}

QPushButton[dryRunPill="true"]:hover {{
    border-color: {t.border_hover};
    color: {t.text_primary};
}}

QPushButton[dryRunPill="true"]:checked {{
    background-color: {t.warn_soft_bg};
    color: {t.warn_soft_text};
    border: 1px solid {t.warn_soft_border};
}}

QPushButton[dryRunPill="true"]:disabled {{
    background-color: {t.bg_tile};
    color: {t.text_muted};
    border-color: {t.border_subtle};
}}

/* 第五页高级模式开关（稳定渲染光滑圆角，避免半径超半高退化为直角） */
QPushButton[termToggle="true"] {{
    background-color: {t.badge_bg};
    color: {t.text_secondary};
    border: 1px solid {t.border_hover};
    border-radius: 12px;
    min-height: 24px;
    padding: 5px 15px;
    font-size: 9pt;
    font-weight: 500;
}}

QPushButton[termToggle="true"]:hover {{
    border-color: {t.border_selected};
}}

QPushButton[termToggle="true"]:checked {{
    background-color: {t.eco_soft_bg};
    color: {t.eco_soft_text};
    border: 1px solid {t.eco_soft_border};
    font-weight: 500;
}}

/* 命令速查列表项（边距完全交由内部布局管理，避免与 QSS padding 叠加裁切） */
QPushButton[cheatItem="true"] {{
    background-color: {t.bg_tile};
    border: 1px solid {t.border_subtle};
    border-radius: 9px;
    padding: 0px;
    text-align: left;
}}

QPushButton[cheatItem="true"]:hover {{
    background-color: {t.bg_card_hover};
    border-color: {t.border_hover};
}}

QLabel[cheatCmd="true"] {{
    font-family: {log_font_stack};
    font-size: 9pt;
    font-weight: 500;
    color: {t.text_primary};
}}

QLabel[cheatDesc="true"] {{
    font-size: 8.5pt;
    font-weight: 400;
    color: {t.text_muted};
}}

/* 通用按钮 */
QPushButton {{
    background-color: {t.btn_bg};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 9px;
    padding: 6px 14px;
    font-size: 9.5pt;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t.btn_hover};
    border-color: {t.border_hover};
}}

QPushButton:pressed {{
    background-color: {t.btn_pressed};
}}

QPushButton:disabled {{
    color: {t.text_muted};
    background-color: {t.bg_tile};
    border-color: {t.border_subtle};
}}

QPushButton[primary="true"] {{
    background-color: {t.accent};
    border: 1px solid {t.accent};
    color: {t.accent_text_on_solid};
    font-weight: 500;
}}

QPushButton[primary="true"]:hover {{
    background-color: {t.accent_hover};
    border-color: {t.accent_hover};
}}

QPushButton[primary="true"]:disabled {{
    background-color: {t.bg_tile};
    border-color: {t.border_subtle};
    color: {t.text_muted};
}}

QPushButton[danger="true"] {{
    background-color: {t.danger_bg};
    border: 1px solid {t.danger_border};
    color: {t.danger_text};
}}

QPushButton[danger="true"]:hover {{
    background-color: {t.danger_hover};
}}

QPushButton[compactBtn="true"] {{
    padding: 4px 12px;
    border-radius: 7px;
    font-size: 9pt;
}}

/* 输入框、下拉框、无箭头数字框与日志区 */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background-color: {t.bg_input};
    border: 1px solid {t.border};
    border-radius: 8px;
    padding: 5px 10px;
    color: {t.text_primary};
    font-size: 9.5pt;
    font-weight: 400;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t.border_selected};
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {t.text_muted};
    background-color: {t.bg_tile};
    border-color: {t.border_subtle};
}}

QComboBox {{
    padding: 5px 32px 5px 10px;
}}

QComboBox QLineEdit {{
    border: none;
    background: transparent;
    padding: 0px;
}}

QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 28px;
    border: none;
    background: transparent;
}}

QComboBox::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
}}

QComboBox QAbstractItemView {{
    background-color: {t.bg_card};
    color: {t.text_primary};
    border: 1px solid {t.border_hover};
    border-radius: 8px;
    selection-background-color: {t.bg_card_selected};
    selection-color: {t.text_primary};
    padding: 4px;
}}

QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0px;
    height: 0px;
    border: none;
}}

QPlainTextEdit {{
    font-family: {log_font_stack};
    font-size: 9pt;
    padding: 10px;
}}

/* 完整正圆滑块 */
QSlider {{
    min-height: 28px;
    background: transparent;
}}

QSlider::groove:horizontal {{
    height: 6px;
    background: {t.ring_track};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {t.accent};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal:disabled {{
    background: {t.border_hover};
}}

QSlider::handle:horizontal {{
    background: {t.bg_card};
    border: 2px solid {t.accent};
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 8px;
}}

QSlider::handle:horizontal:hover {{
    border-color: {t.accent_hover};
}}

QSlider::handle:horizontal:disabled {{
    background: {t.bg_card};
    border: 2px solid {t.border_hover};
    border-radius: 8px;
}}

/* 复选框 */
QCheckBox {{
    spacing: 8px;
    color: {t.text_secondary};
    font-size: 9pt;
    font-weight: 400;
    background: transparent;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid {t.border_hover};
    background-color: {t.bg_input};
}}

QCheckBox::indicator:checked {{
    background-color: {t.accent};
    border-color: {t.accent};
}}

/* 自定义平滑弹窗 */
QDialog[framelessDlg="true"] {{
    background-color: {t.bg_card};
    border: 1px solid {t.border_hover};
}}
QLabel[dlgTitle="true"] {{
    font-size: 11.5pt;
    font-weight: 700;
    color: {t.text_primary};
}}

QLabel[dlgBody="true"] {{
    font-size: 9.5pt;
    font-weight: 400;
    color: {t.text_secondary};
}}

QLabel[dlgSecTitle="true"] {{
    font-size: 9.5pt;
    font-weight: 700;
    color: {t.text_primary};
}}

QFrame[dlgWarnBox="true"] {{
    background-color: transparent;
    border: 1px solid {t.border};
    border-radius: 10px;
}}

QLabel[dlgWarnTitle="true"] {{
    font-size: 9pt;
    font-weight: 500;
    color: {t.text_secondary};
}}

QLabel[dlgWarnBody="true"] {{
    font-size: 8.8pt;
    font-weight: 400;
    color: {t.text_secondary};
}}

/* 底部微状态栏 */
QFrame#statusBarFrame {{
    background-color: {t.bg_sidebar};
    border-top: 1px solid {t.border};
}}

/* 滚动条 */
QAbstractScrollArea::corner {{
    background: transparent;
    border: none;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 1px;
    border: none;
}}

QScrollBar::handle:vertical {{
    background: {t.scrollbar};
    border-radius: 2px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {t.text_muted};
}}

QScrollBar::handle:vertical:pressed {{
    background: {t.text_secondary};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: none;
    border: none;
}}

QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    border: none;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 7px;
    margin: 1px;
    border: none;
}}

QScrollBar::handle:horizontal {{
    background: {t.scrollbar};
    border-radius: 2px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {t.text_muted};
}}

QScrollBar::handle:horizontal:pressed {{
    background: {t.text_secondary};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: none;
    border: none;
}}

QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    border: none;
}}

/* 系统托盘右键菜单 */
QMenu {{
    background-color: {t.bg_card};
    color: {t.text_primary};
    border: 1px solid {t.border_hover};
    border-radius: 10px;
    padding: 6px;
}}

QMenu::item {{
    padding: 8px 26px 8px 14px;
    border-radius: 6px;
    font-size: 9.5pt;
    font-weight: 400;
}}

QMenu::item:selected {{
    background-color: {t.bg_card_selected};
    color: {t.text_primary};
}}

QMenu::separator {{
    height: 1px;
    background: {t.border};
    margin: 5px 8px;
}}

/* 下载进度条 */
QProgressBar {{
    background-color: {t.ring_track};
    border: none;
    border-radius: 4px;
    height: 7px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {t.accent};
    border-radius: 4px;
}}
"""
