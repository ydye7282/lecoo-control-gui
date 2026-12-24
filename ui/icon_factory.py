from __future__ import annotations

from pathlib import Path
import struct
import sys

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def _is_windows_light_taskbar() -> bool:
    """检测 Windows 系统任务栏/托盘是否处于浅色模式（SystemUsesLightTheme == 1）。"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(val) == 1
    except Exception:
        return False


def is_windows_light_app_theme() -> bool:
    """检测 Windows 应用主题是否处于浅色模式（AppsUseLightTheme == 1）。"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 1
    except Exception:
        return False


def render_icon_pixmap(size: int) -> QPixmap:
    """绘制极简耐看风格的应用图标：哑光黑曜石圆角方块 + 平衡开口环 + 鼠尾草绿圆点。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    pad = size * 0.06
    bg_rect = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    radius = size * 0.24

    grad = QLinearGradient(bg_rect.topLeft(), bg_rect.bottomLeft())
    grad.setColorAt(0.0, QColor("#242630"))
    grad.setColorAt(1.0, QColor("#15161B"))

    painter.setBrush(grad)
    border_pen = QPen(QColor(255, 255, 255, 28), max(1.0, size * 0.016))
    painter.setPen(border_pen)
    painter.drawRoundedRect(bg_rect, radius, radius)

    ring_margin = size * 0.275
    ring_rect = QRectF(ring_margin, ring_margin, size - 2 * ring_margin, size - 2 * ring_margin)
    stroke_w = max(1.8, size * 0.095)

    ring_pen = QPen(
        QColor("#EEF0F6"),
        stroke_w,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
    )
    painter.setPen(ring_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(ring_rect, 130 * 16, 280 * 16)

    dot_r = stroke_w * 0.58
    dot_center = QPointF(size / 2.0, ring_margin)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#63C29B"))
    painter.drawEllipse(dot_center, dot_r, dot_r)

    painter.end()
    return pixmap


def render_tray_pixmap(size: int, light_taskbar: bool = False) -> QPixmap:
    """绘制专为 Windows 系统托盘优化的无底框满幅图标：开口环与圆点撑满槽位，并自适应深/浅色任务栏。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    stroke_w = max(2.0, size * 0.145)
    dot_r = stroke_w * 0.60
    margin = dot_r + max(0.6, size * 0.03)
    ring_rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)

    ring_color = QColor("#1E222D") if light_taskbar else QColor("#F3F5FA")
    dot_color = QColor("#1F9D6E") if light_taskbar else QColor("#63C29B")

    ring_pen = QPen(
        ring_color,
        stroke_w,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
    )
    painter.setPen(ring_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(ring_rect, 130 * 16, 280 * 16)

    dot_center = QPointF(size / 2.0, margin)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(dot_color)
    painter.drawEllipse(dot_center, dot_r, dot_r)

    painter.end()
    return pixmap


def _render_nav_pixmap(kind: str, color_hex: str, size: int) -> QPixmap:
    """绘制统一极简线框风格的 5 枚侧边栏导航图标（24x24 矢量坐标系）。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24.0, size / 24.0)

    pen = QPen(
        QColor(color_hex),
        1.75,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "battery":
        painter.drawRoundedRect(QRectF(2.5, 6.5, 16.5, 11.0), 2.5, 2.5)
        painter.drawLine(QPointF(21.2, 10.0), QPointF(21.2, 14.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color_hex))
        painter.drawRoundedRect(QRectF(5.2, 9.2, 7.6, 5.6), 1.2, 1.2)

    elif kind == "thermal":
        painter.drawArc(QRectF(3.5, 4.5, 17.0, 17.0), -30 * 16, 240 * 16)
        painter.drawLine(QPointF(12.0, 13.5), QPointF(16.0, 9.5))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color_hex))
        painter.drawEllipse(QPointF(12.0, 13.5), 1.6, 1.6)

    elif kind in ("lighting", "sun"):
        painter.drawEllipse(QPointF(12.0, 12.0), 3.8, 3.8)
        rays = [
            ((12.0, 3.2), (12.0, 5.2)),
            ((12.0, 18.8), (12.0, 20.8)),
            ((3.2, 12.0), (5.2, 12.0)),
            ((18.8, 12.0), (20.8, 12.0)),
            ((5.8, 5.8), (7.2, 7.2)),
            ((16.8, 16.8), (18.2, 18.2)),
            ((18.2, 5.8), (16.8, 7.2)),
            ((7.2, 16.8), (5.8, 18.2)),
        ]
        for (x1, y1), (x2, y2) in rays:
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    elif kind == "settings":
        painter.drawLine(QPointF(4.0, 8.0), QPointF(8.5, 8.0))
        painter.drawLine(QPointF(13.5, 8.0), QPointF(20.0, 8.0))
        painter.drawEllipse(QPointF(11.0, 8.0), 2.4, 2.4)

        painter.drawLine(QPointF(4.0, 16.0), QPointF(12.5, 16.0))
        painter.drawLine(QPointF(17.5, 16.0), QPointF(20.0, 16.0))
        painter.drawEllipse(QPointF(15.0, 16.0), 2.4, 2.4)

    elif kind == "terminal":
        painter.drawRoundedRect(QRectF(3.0, 4.5, 18.0, 15.0), 2.8, 2.8)
        painter.drawLine(QPointF(7.2, 9.5), QPointF(10.2, 12.0))
        painter.drawLine(QPointF(10.2, 12.0), QPointF(7.2, 14.5))
        painter.drawLine(QPointF(12.2, 14.5), QPointF(16.6, 14.5))

    
    elif kind == "moon":
        cx, cy, r = 12.4, 11.7, 7.0
        outer_rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        inner_r = (r / 2.0) * (2 ** 0.5)
        inner_rect = QRectF(
            cx + r / 2.0 - inner_r,
            cy - r / 2.0 - inner_r,
            2 * inner_r,
            2 * inner_r,
        )
        path = QPainterPath()
        path.arcMoveTo(outer_rect, 90.0)
        path.arcTo(outer_rect, 90.0, 270.0)
        path.arcTo(inner_rect, 315.0, -180.0)
        path.closeSubpath()
        painter.drawPath(path)
    

    elif kind == "theme_auto":
        r = 6.5
        circle = QRectF(12.0 - r, 12.0 - r, 2 * r, 2 * r)
        painter.drawEllipse(circle)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color_hex))
        half_path = QPainterPath()
        half_path.moveTo(12.0, 12.0 - r)
        half_path.arcTo(circle, 90.0, 180.0)
        half_path.closeSubpath()
        painter.drawPath(half_path)


    else:
        path = QPainterPath()
        path.addEllipse(QPointF(12.0, 12.0), 5.0, 5.0)
        painter.drawPath(path)

    painter.end()
    return pixmap


def create_nav_icon(kind: str, color_hex: str) -> QIcon:
    icon = QIcon()
    for sz in (14, 16, 20, 24, 32, 48):
        icon.addPixmap(_render_nav_pixmap(kind, color_hex, sz))
    return icon


def create_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_icon_pixmap(sz))
    return icon


def create_tray_icon(light_taskbar: bool | None = None) -> QIcon:
    """生成覆盖 100%~400% Windows DPI 缩放的系统托盘专用图标。"""
    is_light = _is_windows_light_taskbar() if light_taskbar is None else light_taskbar
    icon = QIcon()
    for sz in (16, 20, 24, 32, 40, 48, 64):
        icon.addPixmap(render_tray_pixmap(sz, light_taskbar=is_light))
    return icon


def export_ico(output_path: str | Path = "assets/icons/app.ico") -> Path:
    """将多尺寸 PNG 直接封装为标准 Windows 多分辨率 .ico 文件。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    sizes = (16, 24, 32, 48, 64, 128, 256)
    png_payloads: list[tuple[int, bytes]] = []

    for sz in sizes:
        pix = render_icon_pixmap(sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "PNG")
        png_payloads.append((sz, bytes(buf.data())))

    header = struct.pack("<HHH", 0, 1, len(png_payloads))
    entries = bytearray()
    offset = 6 + 16 * len(png_payloads)

    for sz, data in png_payloads:
        dim = 0 if sz == 256 else sz
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)

    with out.open("wb") as f:
        f.write(header)
        f.write(entries)
        for _, data in png_payloads:
            f.write(data)

    return out


if __name__ == "__main__":
    _app = QGuiApplication(sys.argv)
    saved = export_ico()
    print(f"已导出极简图标至: {saved.resolve()}")
