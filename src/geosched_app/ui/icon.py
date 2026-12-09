"""The GeoSched icon: soil layers and a borehole, in the app's field (blue) and lab (orange) colours.

Used for the window and taskbar (``app_icon``) and, by ``packaging/build.py``, for the exe file.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPixmap, QPolygonF

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def draw_icon(size: int = 256) -> QImage:
    """Draw the icon at ``size`` × ``size`` pixels (drawn on a 256 grid, then scaled)."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 256, size / 256)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
    p.setClipPath(clip)
    p.fillRect(QRectF(8, 8, 240, 240), QColor("#257de0"))
    for i, color in enumerate(("#9dc8f7", "#f9b48f", "#f47230")):
        p.fillRect(QRectF(8, 112 + i * 46, 240, 46), QColor(color))
    p.setClipping(False)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(114, 40, 28, 170), 8, 8)
    p.drawPolygon(QPolygonF([QPointF(108, 200), QPointF(148, 200), QPointF(128, 232)]))
    p.end()
    return img


def app_icon() -> QIcon:
    """The window/taskbar icon, drawn at each common size so small sizes stay sharp."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(draw_icon(size)))
    return icon
