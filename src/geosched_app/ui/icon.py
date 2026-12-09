"""The GeoSched icon: an SPT drilling tripod on soil layers, in the app's field (blue) and lab
(orange) colours. The tripod has a crown pulley, the SPT hammer on the rods and a blunt split-spoon
sampler at the bottom (user choice "B", 09-Dec-26).

Used for the window and taskbar (``app_icon``) and, by ``packaging/build.py``, for the exe file.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

WHITE = QColor("#ffffff")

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
    p.setPen(QPen(WHITE, 13, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))  # tripod legs on the ground
    p.drawLine(QPointF(128, 40), QPointF(56, 110))
    p.drawLine(QPointF(128, 40), QPointF(200, 110))
    p.setPen(Qt.NoPen)
    p.setBrush(WHITE)
    p.drawEllipse(QPointF(128, 40), 15, 15)  # crown pulley
    p.drawRoundedRect(QRectF(121, 40, 14, 150), 5, 5)  # drill rods
    p.drawRoundedRect(QRectF(110, 76, 36, 26), 6, 6)  # SPT hammer
    p.drawRoundedRect(QRectF(114, 172, 28, 52), 9, 9)  # split-spoon sampler
    p.setBrush(QColor("#257de0"))
    p.drawEllipse(QPointF(128, 40), 6, 6)
    p.end()
    return img


def app_icon() -> QIcon:
    """The window/taskbar icon, drawn at each common size so small sizes stay sharp."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(draw_icon(size)))
    return icon
