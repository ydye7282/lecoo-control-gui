from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)


from ui.styles import DARK_THEME, LIGHT_THEME, ThemePalette


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def apply_windows_frameless_frame(hwnd: int) -> None:
    """启用 Win32 原生无标题栏扩展帧：保留 Win11 圆角/阴影、贴边分屏与截图软件窗口识别。"""
    if sys.platform != "win32":
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        margins = _MARGINS(0, 0, 0, 1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
        # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2 (Windows 11)
        corner_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))
        SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_FLAGS)
    except Exception:
        pass


def apply_windows_border_color(hwnd: int, color_hex: str) -> None:
    """在 Windows 11 上同步 1px 原生窗口边框颜色，与当前深/浅色主题融为一体。"""
    if sys.platform != "win32":
        return
    try:
        c = QColor(color_hex)
        if not c.isValid():
            return
        colorref = ctypes.c_uint32(c.red() | (c.green() << 8) | (c.blue() << 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 34, ctypes.byref(colorref), ctypes.sizeof(colorref)
        )
    except Exception:
        pass


def apply_windows_dialog_frame(hwnd: int, border_hex: str) -> None:
    """为无边框弹窗启用 Win11 原生圆角与主题边框色。"""
    if sys.platform != "win32":
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        corner_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))
        apply_windows_border_color(hwnd, border_hex)
    except Exception:
        pass


def _center_dialog_on_parent(dialog: QDialog) -> None:
    """按当前屏幕高 DPI 工作区精准居中弹窗，避免贴边或被任务栏遮挡。"""
    parent = dialog.parentWidget()
    screen = None
    if parent is not None and parent.windowHandle() is not None:
        screen = parent.windowHandle().screen()
    if screen is None and dialog.windowHandle() is not None:
        screen = dialog.windowHandle().screen()
    if screen is None:
        screen = QGuiApplication.primaryScreen()

    avail = screen.availableGeometry() if screen is not None else None
    if parent is not None and parent.isVisible() and not parent.isMinimized():
        anchor = parent.frameGeometry().center()
    elif avail is not None:
        anchor = avail.center()
    else:
        return

    x = anchor.x() - dialog.width() // 2
    y = anchor.y() - dialog.height() // 2
    if avail is not None:
        margin = 8
        max_x = max(avail.left() + margin, avail.right() - dialog.width() - margin)
        max_y = max(avail.top() + margin, avail.bottom() - dialog.height() - margin)
        x = max(avail.left() + margin, min(x, max_x))
        y = max(avail.top() + margin, min(y, max_y))
    dialog.move(x, y)


class _DialogCloseButton(QPushButton):
    """弹窗右上角极简矢量关闭按钮。"""

    def __init__(self, is_dark: bool, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self._theme = DARK_THEME if is_dark else LIGHT_THEME
        self._hovered = False
        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = self._theme

        if self.isDown() or self._hovered:
            bg = QColor(255, 255, 255, 22 if self.isDown() else 14) if t.is_dark else QColor(0, 0, 0, 18 if self.isDown() else 10)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(QRectF(0.0, 0.0, float(self.width()), float(self.height())), 6.0, 6.0)

        fg = QColor(t.text_primary) if (self._hovered or self.isDown()) else QColor(t.text_muted)
        painter.setPen(QPen(fg, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = 4.2
        painter.drawLine(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
        painter.drawLine(QPointF(cx + r, cy - r), QPointF(cx - r, cy + r))
        painter.end()


def make_smooth_font(family: str, pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont(family, int(pt), weight)
    f.setPointSizeF(pt)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
    return f



class NoWheelEventFilter(QObject):
    """全局拦截下拉框、数字输入框与滑块的鼠标滚轮改值，并将滚轮事件透传给外层滚动容器。"""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(
            watched, (QComboBox, QAbstractSpinBox, QSlider)
        ):
            event.ignore()
            parent = watched.parentWidget()
            while parent is not None:
                if isinstance(parent, QScrollArea):
                    QCoreApplication.sendEvent(parent.viewport(), event)
                    break
                parent = parent.parentWidget()
            return True
        return super().eventFilter(watched, event)


class ModernComboBox(QComboBox):
    """极简下拉框：禁用滚轮误触，右侧自绘极淡细竖分隔线与矢量向下箭头 ⌄。"""

    _theme: ThemePalette = DARK_THEME

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @classmethod
    def set_theme(cls, theme: ThemePalette) -> None:
        cls._theme = theme

    def setEditable(self, editable: bool) -> None:
        super().setEditable(editable)
        self.setCursor(
            Qt.CursorShape.ArrowCursor if editable else Qt.CursorShape.PointingHandCursor
        )

    def wheelEvent(self, event) -> None:
        event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        t = self._theme
        w = float(self.width())
        h = float(self.height())
        if w < 36.0 or h < 16.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        div_x = w - 27.5
        div_color = QColor(t.border if self.isEnabled() else t.border_subtle)
        div_color.setAlpha(175 if self.isEnabled() else 110)
        painter.setPen(QPen(div_color, 1.0))
        painter.drawLine(QPointF(div_x, 6.0), QPointF(div_x, h - 6.0))

        if not self.isEnabled():
            arrow_color = QColor(t.text_muted)
            arrow_color.setAlpha(120)
        elif self.underMouse() or self.hasFocus():
            arrow_color = QColor(t.text_primary)
        else:
            arrow_color = QColor(t.text_secondary)

        arrow_pen = QPen(
            arrow_color,
            1.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(arrow_pen)
        cx = w - 14.0
        cy = h / 2.0
        path = QPainterPath()
        path.moveTo(cx - 3.6, cy - 1.7)
        path.lineTo(cx, cy + 2.0)
        path.lineTo(cx + 3.6, cy - 1.7)
        painter.drawPath(path)
        painter.end()


class ModernCheckBox(QCheckBox):
    """矢量自绘白色对勾复选框。"""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return

        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(
            QColor("#FFFFFF"),
            1.8,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)

        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        path = QPainterPath()
        path.moveTo(x + w * 0.23, y + h * 0.52)
        path.lineTo(x + w * 0.43, y + h * 0.72)
        path.lineTo(x + w * 0.78, y + h * 0.30)
        painter.drawPath(path)
        painter.end()


class ModernDialog(QDialog):
    """极简自定义弹窗：完全替代 QMessageBox，支持纯文本、结构化分块排版、复选框联动按钮文案及可选第三按钮。"""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str = "",
        is_dark: bool = True,
        font_family: str = "HarmonyOS Sans SC",
        confirm_text: str = "OK",
        confirm_text_checked: str | None = None,
        cancel_text: str | None = None,
        extra_text: str | None = None,
        danger: bool = False,
        checkbox_text: str | None = None,
        checkbox_note: str | None = None,
        sections: list[tuple[str, str, str]] | None = None,  # (kind: "tile"|"warn", heading, body)
        footer_note: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._is_dark = is_dark
        self._result_choice = "cancel"
        self._drag_offset: QPoint | None = None
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(480 if extra_text else 440)
        self.setMaximumWidth(580 if extra_text else 520)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setProperty("framelessDlg", True)

        smooth_body = make_smooth_font(font_family, 9.2, QFont.Weight.Normal)
        smooth_title = make_smooth_font(font_family, 11.5, QFont.Weight.Bold)
        smooth_sec = make_smooth_font(font_family, 9.5, QFont.Weight.Medium)
        smooth_note = make_smooth_font(font_family, 8.8, QFont.Weight.Normal)
        smooth_btn = make_smooth_font(font_family, 9.5, QFont.Weight.Medium)
        self.setFont(smooth_body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(10)
        title_lbl = QLabel(title)
        title_lbl.setProperty("dlgTitle", True)
        title_lbl.setFont(smooth_title)
        title_lbl.setWordWrap(True)
        btn_x = _DialogCloseButton(is_dark, self)
        btn_x.clicked.connect(self.reject)
        title_row.addWidget(title_lbl, 1)
        title_row.addWidget(btn_x, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(title_row)

        if message:
            body_lbl = QLabel(message)
            body_lbl.setProperty("dlgBody", True)
            body_lbl.setFont(smooth_body)
            body_lbl.setWordWrap(True)
            body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(body_lbl)

        if sections:
            for kind, heading, body in sections:
                box = QFrame()
                is_warn = kind == "warn"
                box.setProperty("dlgWarnBox" if is_warn else "metricTile", True)
                bv = QVBoxLayout(box)
                bv.setContentsMargins(14, 12, 14, 12)
                bv.setSpacing(6)

                if heading:
                    h_lbl = QLabel(heading)
                    h_lbl.setProperty("dlgWarnTitle" if is_warn else "dlgSecTitle", True)
                    h_lbl.setFont(smooth_sec)
                    bv.addWidget(h_lbl)

                body_lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
                for ln in body_lines:
                    b_lbl = QLabel(ln)
                    b_lbl.setProperty("dlgWarnBody" if is_warn else "guideText", True)
                    b_lbl.setFont(smooth_body)
                    b_lbl.setWordWrap(True)
                    b_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    bv.addWidget(b_lbl)

                layout.addWidget(box)

        if footer_note:
            note_lbl = QLabel(footer_note)
            note_lbl.setProperty("muted", True)
            note_lbl.setFont(smooth_note)
            note_lbl.setWordWrap(True)
            layout.addWidget(note_lbl)

        self._checkbox: ModernCheckBox | None = None
        if checkbox_text:
            cb_box = QVBoxLayout()
            cb_box.setContentsMargins(0, 0, 0, 0)
            cb_box.setSpacing(4)
            self._checkbox = ModernCheckBox(checkbox_text)
            self._checkbox.setFont(make_smooth_font(font_family, 9.0, QFont.Weight.Normal))
            cb_box.addWidget(self._checkbox)
            if checkbox_note:
                cb_note_lbl = QLabel(checkbox_note)
                cb_note_lbl.setProperty("muted", True)
                cb_note_lbl.setFont(smooth_note)
                cb_note_lbl.setWordWrap(True)
                cb_note_lbl.setContentsMargins(24, 0, 0, 0)
                cb_box.addWidget(cb_note_lbl)
            layout.addLayout(cb_box)

        layout.addSpacing(4)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        if cancel_text:
            btn_cancel = QPushButton(cancel_text)
            btn_cancel.setFont(smooth_btn)
            btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cancel.clicked.connect(self.reject)
            btn_row.addWidget(btn_cancel)

        if extra_text:
            btn_extra = QPushButton(extra_text)
            btn_extra.setFont(smooth_btn)
            btn_extra.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_extra.clicked.connect(self._on_extra_clicked)
            btn_row.addWidget(btn_extra)

        btn_confirm = QPushButton(confirm_text)
        btn_confirm.setFont(smooth_btn)
        btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_confirm.setProperty("danger" if danger else "primary", True)
        btn_confirm.setDefault(True)
        btn_confirm.clicked.connect(self._on_confirm_clicked)
        btn_row.addWidget(btn_confirm)

        if self._checkbox is not None and confirm_text_checked:
            self._checkbox.toggled.connect(
                lambda checked, b=btn_confirm, t_on=confirm_text_checked, t_off=confirm_text: b.setText(
                    t_on if checked else t_off
                )
            )

        layout.addLayout(btn_row)

    def _on_confirm_clicked(self) -> None:
        self._result_choice = "confirm"
        self.accept()

    def _on_extra_clicked(self) -> None:
        self._result_choice = "extra"
        self.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        theme = DARK_THEME if self._is_dark else LIGHT_THEME
        apply_windows_dialog_frame(int(self.winId()), theme.border_hover)
        self.adjustSize()
        _center_dialog_on_parent(self)
        QTimer.singleShot(0, lambda: _center_dialog_on_parent(self))

    def run(self) -> tuple[bool, bool]:
        accepted = self.exec() == QDialog.DialogCode.Accepted
        checked = bool(self._checkbox.isChecked()) if self._checkbox else False
        return (accepted and self._result_choice == "confirm"), checked

    def run_choice(self) -> tuple[str, bool]:
        """返回 ('confirm' | 'extra' | 'cancel', checkbox_checked)。"""
        accepted = self.exec() == QDialog.DialogCode.Accepted
        checked = bool(self._checkbox.isChecked()) if self._checkbox else False
        choice = self._result_choice if accepted else "cancel"
        return choice, checked


class BusyWaitDialog(QDialog):
    """居中模态读秒等待弹窗：固定内容宽度并随文本行数自动调整高度，避免切换文案时文字被裁切。"""

    _CONTENT_WIDTH = 412

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        elapsed_fmt: str,
        is_dark: bool = True,
        font_family: str = "HarmonyOS Sans SC",
    ) -> None:
        super().__init__(parent)
        self._is_dark = is_dark
        self._elapsed_fmt = elapsed_fmt
        self._elapsed_sec = 0
        self._allow_close = False
        self._drag_offset: QPoint | None = None

        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setProperty("framelessDlg", True)

        smooth_title = make_smooth_font(font_family, 11.5, QFont.Weight.Bold)
        smooth_body = make_smooth_font(font_family, 9.2, QFont.Weight.Normal)
        smooth_elapsed = make_smooth_font(font_family, 9.2, QFont.Weight.Medium)
        self.setFont(smooth_body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        self._title_lbl = QLabel(title)
        self._title_lbl.setProperty("dlgTitle", True)
        self._title_lbl.setFont(smooth_title)
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setFixedWidth(self._CONTENT_WIDTH)
        layout.addWidget(self._title_lbl)

        self._body_lbl = QLabel(message)
        self._body_lbl.setProperty("dlgBody", True)
        self._body_lbl.setFont(smooth_body)
        self._body_lbl.setWordWrap(True)
        self._body_lbl.setFixedWidth(self._CONTENT_WIDTH)
        self._body_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.MinimumExpanding)
        layout.addWidget(self._body_lbl)

        status_box = QFrame()
        status_box.setProperty("metricTile", True)
        status_box.setFixedWidth(self._CONTENT_WIDTH)
        sv = QVBoxLayout(status_box)
        sv.setContentsMargins(14, 10, 14, 10)
        self._elapsed_lbl = QLabel("")
        self._elapsed_lbl.setProperty("dlgSecTitle", True)
        self._elapsed_lbl.setFont(smooth_elapsed)
        sv.addWidget(self._elapsed_lbl)
        layout.addWidget(status_box)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)
        self._update_elapsed_text()

    def _update_elapsed_text(self) -> None:
        try:
            self._elapsed_lbl.setText(self._elapsed_fmt.format(sec=self._elapsed_sec))
        except Exception:
            self._elapsed_lbl.setText(f"{self._elapsed_sec}s")

    def _on_tick(self) -> None:
        self._elapsed_sec += 1
        self._update_elapsed_text()

    def _recenter_on_parent(self) -> None:
        _center_dialog_on_parent(self)

    def _fit_size(self) -> None:
        self._title_lbl.adjustSize()
        self._body_lbl.adjustSize()
        lay = self.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        self.adjustSize()
        if self.isVisible():
            self._recenter_on_parent()

    def set_content(self, title: str, message: str, elapsed_fmt: str, reset_timer: bool = True) -> None:
        self.setWindowTitle(title)
        self._title_lbl.setText(title)
        self._body_lbl.setText(message)
        self._elapsed_fmt = elapsed_fmt
        if reset_timer:
            self._elapsed_sec = 0
        self._update_elapsed_text()
        self._fit_size()

    def start_waiting(self) -> None:
        self._allow_close = False
        self._elapsed_sec = 0
        self._update_elapsed_text()
        self._fit_size()
        self._timer.start()
        self.open()

    def finish_and_close(self) -> None:
        self._timer.stop()
        self._allow_close = True
        self.accept()

    def reject(self) -> None:
        if self._allow_close:
            super().reject()

    def closeEvent(self, event) -> None:
        if not self._allow_close:
            event.ignore()
            return
        self._timer.stop()
        super().closeEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        theme = DARK_THEME if self._is_dark else LIGHT_THEME
        apply_windows_dialog_frame(int(self.winId()), theme.border_hover)
        self._recenter_on_parent()
        QTimer.singleShot(0, self._recenter_on_parent)


class CommandLineEdit(QLineEdit):
    """支持 ↑ / ↓ 键翻阅命令历史的极简终端输入框。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history: list[str] = []
        self._index: int = 0

    def push_history(self, cmd: str) -> None:
        clean = cmd.strip()
        if not clean:
            return
        if not self._history or self._history[-1] != clean:
            self._history.append(clean)
        if len(self._history) > 50:
            self._history = self._history[-50:]
        self._index = len(self._history)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Up and self._history:
            self._index = max(0, self._index - 1)
            self.setText(self._history[self._index])
            self.setCursorPosition(len(self.text()))
            return
        if event.key() == Qt.Key.Key_Down and self._history:
            self._index = min(len(self._history), self._index + 1)
            if self._index == len(self._history):
                self.clear()
            else:
                self.setText(self._history[self._index])
                self.setCursorPosition(len(self.text()))
            return
        super().keyPressEvent(event)


class BatteryRingWidget(QWidget):
    """自绘抗锯齿环形电量仪表盘。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._percent: int | None = None
        self._subtitle: str = ""
        self._tone: str = "eco"
        self._palette: ThemePalette = DARK_THEME
        self._font_family: str = "HarmonyOS Sans SC"
        self.setFixedSize(164, 164)

    @property
    def percent(self) -> int | None:
        return self._percent

    def apply_theme(self, palette: ThemePalette, font_family: str | None = None) -> None:
        self._palette = palette
        if font_family:
            self._font_family = font_family
        self.update()

    def set_data(self, percent: int | None, subtitle: str = "", tone: str | None = None) -> None:
        self._percent = max(0, min(100, percent)) if percent is not None else None
        if subtitle:
            self._subtitle = subtitle
        if tone in ("eco", "accent"):
            self._tone = tone
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        size = min(self.width(), self.height())
        margin = 14
        rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)

        track_pen = QPen(
            QColor(self._palette.ring_track),
            8.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(track_pen)
        painter.drawArc(rect, 0, 360 * 16)

        if self._percent is not None:
            arc_color = self._palette.eco if self._tone == "eco" else self._palette.accent
            arc_pen = QPen(
                QColor(arc_color),
                8.5,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
            painter.setPen(arc_pen)
            span_angle = -int((self._percent / 100.0) * 360 * 16)
            painter.drawArc(rect, 90 * 16, span_angle)

        painter.setPen(QColor(self._palette.text_primary))
        painter.setFont(make_smooth_font(self._font_family, 24.0, QFont.Weight.Medium))
        percent_text = f"{self._percent}%" if self._percent is not None else "--%"
        painter.drawText(
            QRectF(0, size * 0.27, size, size * 0.31),
            Qt.AlignmentFlag.AlignCenter,
            percent_text,
        )

        painter.setPen(QColor(self._palette.text_muted))
        painter.setFont(make_smooth_font(self._font_family, 9.0, QFont.Weight.Normal))
        painter.drawText(
            QRectF(14, size * 0.61, size - 28, 22),
            Qt.AlignmentFlag.AlignCenter,
            self._subtitle,
        )


class SurfaceCard(QFrame):
    """通用圆角内容卡片容器。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("surface", True)


class MetricTile(QFrame):
    """结构化参数数据格。"""

    def __init__(self, label: str, value: str = "--", sub: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("metricTile", True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)

        self._label = QLabel(label)
        self._label.setProperty("tileLabel", True)

        self._value = QLabel(value)
        self._value.setProperty("tileValue", True)

        self._sub = QLabel(sub)
        self._sub.setProperty("tileSub", True)
        self._sub.setVisible(bool(sub))

        layout.addWidget(self._label)
        layout.addWidget(self._value)
        layout.addWidget(self._sub)
        layout.addStretch()

    def set_label(self, label: str) -> None:
        self._label.setText(label)

    def set_value(self, value: str, sub: str = "") -> None:
        self._value.setText(value or "--")
        self._sub.setText(sub)
        self._sub.setVisible(bool(sub))


class OptionCard(QPushButton):
    """现代交互式选择卡片：支持选中外边框高亮、只读锁定、高 DPI 自适应高度与动态双语刷新。"""

    locked_clicked = Signal()

    def __init__(
        self,
        title: str,
        badge: str,
        desc: str,
        parent: QWidget | None = None,
        nested: bool = False,
    ) -> None:
        super().__init__(parent)
        self._locked = False
        self._nested = nested
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("optionCard", True)
        self.setProperty("nested", nested)
        self.setProperty("selected", False)
        self.setProperty("locked", False)
        self.setMinimumHeight(84)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

        self._title_lbl = QLabel(title)
        self._title_lbl.setProperty("cardTitle", True)
        self._title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._badge_lbl = QLabel(badge)
        self._badge_lbl.setProperty("badge", True)
        self._badge_lbl.setProperty("selected", False)
        self._badge_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        top.addWidget(self._title_lbl)
        top.addStretch()
        top.addWidget(self._badge_lbl)

        self._desc_lbl = QLabel(desc)
        self._desc_lbl.setProperty("cardDesc", True)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        layout.addLayout(top)
        layout.addWidget(self._desc_lbl)
        layout.addStretch()

        self.toggled.connect(self._sync_selected_style)

    def hasHeightForWidth(self) -> bool:
        lay = self.layout()
        return lay.hasHeightForWidth() if lay else super().hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:
        lay = self.layout()
        if lay and lay.hasHeightForWidth():
            return max(self.minimumHeight(), lay.heightForWidth(width) + 4)
        return max(self.minimumHeight(), super().heightForWidth(width))

    def sizeHint(self) -> QSize:
        lay = self.layout()
        if lay:
            sz = lay.sizeHint()
            return QSize(sz.width(), max(self.minimumHeight(), sz.height() + 4))
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        lay = self.layout()
        if lay:
            sz = lay.minimumSize()
            return QSize(sz.width(), max(self.minimumHeight(), sz.height() + 4))
        return super().minimumSizeHint()

    def set_texts(self, title: str, badge: str, desc: str) -> None:
        self._title_lbl.setText(title)
        self._badge_lbl.setText(badge)
        self._desc_lbl.setText(desc)
        self.updateGeometry()

    def set_locked(self, locked: bool) -> None:
        if self._locked == locked:
            return
        self._locked = locked
        self.setProperty("locked", locked)
        self.setCursor(Qt.CursorShape.ArrowCursor if locked else Qt.CursorShape.PointingHandCursor)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        if self._locked:
            self.locked_clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if self._locked and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.locked_clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _sync_selected_style(self, checked: bool) -> None:
        if (
            bool(self.property("selected")) == checked
            and bool(self._badge_lbl.property("selected")) == checked
        ):
            return
        self.setProperty("selected", checked)
        self._badge_lbl.setProperty("selected", checked)
        for w in (self, self._badge_lbl):
            w.style().unpolish(w)
            w.style().polish(w)
            w.update()



class FanControlRow(QFrame):
    """独立风扇双轨行组件：支持 自动 / 全速 一键生效，及 手动 PWM 滑轨微调。"""

    command_requested = Signal(str, str, int)

    def __init__(self, target: str, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.target = target
        self.setProperty("metricTile", True)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)

        self._name_lbl = QLabel(title)
        self._name_lbl.setProperty("cardTitle", True)

        self.rpm_pill = QLabel("-- RPM")
        self.rpm_pill.setProperty("pill", True)

        seg_frame = QFrame()
        seg_frame.setProperty("segmentBar", True)
        seg_h = QHBoxLayout(seg_frame)
        seg_h.setContentsMargins(2, 2, 2, 2)
        seg_h.setSpacing(2)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_btns: dict[str, QPushButton] = {}
        for mode_key, text in [("auto", "Auto"), ("full", "Full"), ("custom", "Manual")]:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("segmentBtn", True)
            if mode_key == "auto":
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, m=mode_key: self._on_mode_clicked(m))
            self._mode_group.addButton(btn)
            self._mode_btns[mode_key] = btn
            seg_h.addWidget(btn)

        top.addWidget(self._name_lbl)
        top.addWidget(self.rpm_pill)
        top.addStretch()
        top.addWidget(seg_frame)
        root.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        pwm_lbl = QLabel("PWM")
        pwm_lbl.setProperty("fieldLabel", True)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 255)
        self.slider.setValue(150)

        self.spin = QSpinBox()
        self.spin.setRange(0, 255)
        self.spin.setValue(150)
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin.setFixedWidth(56)
        if self.spin.lineEdit() is not None:
            self.spin.lineEdit().returnPressed.connect(self._on_apply_custom)

        self.pct_lbl = QLabel("59%")
        self.pct_lbl.setProperty("muted", True)
        self.pct_lbl.setFixedWidth(36)

        self.btn_apply = QPushButton("Apply")
        self.btn_apply.setProperty("primary", True)
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.clicked.connect(self._on_apply_custom)

        self.slider.valueChanged.connect(self._on_value_changed)
        self.spin.valueChanged.connect(self._on_value_changed)

        bottom.addWidget(pwm_lbl)
        bottom.addWidget(self.slider, 1)
        bottom.addWidget(self.spin)
        bottom.addWidget(self.pct_lbl)
        bottom.addWidget(self.btn_apply)
        root.addLayout(bottom)

        self._set_manual_controls_enabled(False)

    def set_i18n(self, title: str, auto_txt: str, full_txt: str, custom_txt: str, apply_txt: str) -> None:
        self._name_lbl.setText(title)
        self._mode_btns["auto"].setText(auto_txt)
        self._mode_btns["full"].setText(full_txt)
        self._mode_btns["custom"].setText(custom_txt)
        self.btn_apply.setText(apply_txt)

    def _on_value_changed(self, value: int) -> None:
        if self.slider.value() != value:
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)
        if self.spin.value() != value:
            self.spin.blockSignals(True)
            self.spin.setValue(value)
            self.spin.blockSignals(False)
        pct = round(value * 100 / 255)
        self.pct_lbl.setText(f"{pct}%")

    def _set_manual_controls_enabled(self, enabled: bool) -> None:
        self.slider.setEnabled(enabled)
        self.spin.setEnabled(enabled)
        self.btn_apply.setEnabled(enabled)

    def _on_mode_clicked(self, mode: str) -> None:
        is_custom = mode == "custom"
        self._set_manual_controls_enabled(is_custom)
        if not is_custom:
            self.command_requested.emit(self.target, mode, self.spin.value())

    def _on_apply_custom(self) -> None:
        if not self.btn_apply.isEnabled():
            return
        self.spin.interpretText()
        self.command_requested.emit(self.target, "custom", self.spin.value())

    def set_rpm(self, rpm_text: str) -> None:
        self.rpm_pill.setText(rpm_text or "-- RPM")

    def set_state(self, mode: str, pwm: int) -> None:
        safe_mode = mode if mode in self._mode_btns else "auto"
        for k, btn in self._mode_btns.items():
            btn.blockSignals(True)
            btn.setChecked(k == safe_mode)
            btn.blockSignals(False)
        self._on_value_changed(max(0, min(255, pwm)))
        self._set_manual_controls_enabled(safe_mode == "custom")


class _TitleBarButton(QPushButton):
    """矢量自绘 Windows 11 风格窗口控制按钮（最小化 / 最大化还原 / 关闭）。"""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self._kind = kind
        self._maximized = False
        self._theme: ThemePalette = DARK_THEME
        self._hovered = False
        self.setFixedSize(46, 34)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")

    def apply_theme(self, theme: ThemePalette) -> None:
        self._theme = theme
        self.update()

    def set_maximized(self, maximized: bool) -> None:
        if self._maximized != maximized:
            self._maximized = maximized
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        t = self._theme

        bg: QColor | None = None
        if self._kind == "close":
            if self.isDown():
                bg = QColor("#B32618")
            elif self._hovered:
                bg = QColor("#C42B1C")
            fg = QColor("#FFFFFF") if (self._hovered or self.isDown()) else QColor(t.text_secondary)
        else:
            if self.isDown():
                bg = QColor(255, 255, 255, 26) if t.is_dark else QColor(0, 0, 0, 22)
            elif self._hovered:
                bg = QColor(255, 255, 255, 16) if t.is_dark else QColor(0, 0, 0, 13)
            fg = QColor(t.text_primary) if (self._hovered or self.isDown()) else QColor(t.text_secondary)

        if bg is not None:
            painter.fillRect(self.rect(), bg)

        cx = w / 2.0
        cy = h / 2.0
        pen = QPen(fg, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)

        if self._kind == "min":
            painter.drawLine(QPointF(cx - 5.0, cy), QPointF(cx + 5.0, cy))
        elif self._kind == "max":
            if self._maximized:
                painter.drawRect(QRectF(cx - 4.5, cy - 2.5, 7.2, 7.2))
                path = QPainterPath()
                path.moveTo(cx - 2.5, cy - 2.5)
                path.lineTo(cx - 2.5, cy - 4.5)
                path.lineTo(cx + 4.7, cy - 4.5)
                path.lineTo(cx + 4.7, cy + 2.7)
                path.lineTo(cx + 2.7, cy + 2.7)
                painter.drawPath(path)
            else:
                painter.drawRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0))
        elif self._kind == "close":
            r = 4.4
            painter.drawLine(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
            painter.drawLine(QPointF(cx + r, cy - r), QPointF(cx - r, cy + r))

        painter.end()


class WindowTitleBar(QFrame):
    """极简无边框窗口顶部拖拽条与右上角控制按钮。"""

    minimize_requested = Signal()
    maximize_toggle_requested = Signal()
    close_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("customTitleBar")
        self.setFixedHeight(34)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addStretch(1)

        self.btn_min = _TitleBarButton("min", self)
        self.btn_max = _TitleBarButton("max", self)
        self.btn_close = _TitleBarButton("close", self)

        self.btn_min.clicked.connect(self.minimize_requested.emit)
        self.btn_max.clicked.connect(self.maximize_toggle_requested.emit)
        self.btn_close.clicked.connect(self.close_requested.emit)

        row.addWidget(self.btn_min)
        row.addWidget(self.btn_max)
        row.addWidget(self.btn_close)

    def apply_theme(self, theme: ThemePalette) -> None:
        self.btn_min.apply_theme(theme)
        self.btn_max.apply_theme(theme)
        self.btn_close.apply_theme(theme)

    def set_maximized(self, maximized: bool) -> None:
        self.btn_max.set_maximized(maximized)

    def is_drag_point(self, local_pos: QPoint) -> bool:
        for btn in (self.btn_min, self.btn_max, self.btn_close):
            if btn.geometry().contains(local_pos):
                return False
        return True
