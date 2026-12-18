"""Draws the app icon (plan-packaging.md §9, Q7 A): a rounded square in the channel blue of the dark theme with
two overlapping white speech bubbles; writes the 10 PNGs of an .iconset and turns them into an .icns with
``iconutil``. Run by build.py; by hand:

    uv run python macos_app/make_icon.py build/icon

Paths only, no text: QPainter on a QImage needs no QApplication then.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

ACCENT = "#3A67B5"  # gui_theme THEMES["dark"]["accent"], the selected-channel colour
ACCENT_TOP = "#4C7BC8"  # a lighter top for the gradient, as macOS icons have
INK = "#2A4F8F"  # the lines inside the bubbles, the accent a little darker
# icon_<n>x<n>[@2x].png: the 10 files iconutil expects
SIZES = [(n, scale) for n in (16, 32, 128, 256, 512) for scale in (1, 2)]

# Geometry on the 1024 px canvas of Apple's icon grid: the body is 824 px with a 100 px margin, corner 185 px.
CANVAS, MARGIN, CORNER = 1024.0, 100.0, 185.0


def iconset_name(n: int, scale: int) -> str:
    return f"icon_{n}x{n}{'@2x' if scale == 2 else ''}.png"


def _bubble(x: float, y: float, w: float, h: float, tail_left: bool) -> QPainterPath:
    """A rounded bubble with a tail under one bottom corner."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), h * 0.32, h * 0.32)
    tail = QPainterPath()
    if tail_left:
        bx = x + w * 0.22
        tail.moveTo(bx, y + h - 2)
        tail.lineTo(bx - w * 0.10, y + h + h * 0.30)
        tail.lineTo(bx + w * 0.14, y + h - 2)
    else:
        bx = x + w * 0.78
        tail.moveTo(bx, y + h - 2)
        tail.lineTo(bx + w * 0.10, y + h + h * 0.30)
        tail.lineTo(bx - w * 0.14, y + h - 2)
    tail.closeSubpath()
    return path.united(tail)


def draw(size: int) -> QImage:
    """The icon at ``size`` px, drawn on the 1024 grid and scaled."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / CANVAS, size / CANVAS)

    body = QRectF(MARGIN, MARGIN, CANVAS - 2 * MARGIN, CANVAS - 2 * MARGIN)
    grad = QLinearGradient(body.topLeft(), body.bottomLeft())
    grad.setColorAt(0.0, QColor(ACCENT_TOP))
    grad.setColorAt(1.0, QColor(ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(body, CORNER, CORNER)

    back = _bubble(210, 250, 430, 290, tail_left=True)  # the speaker
    front = _bubble(390, 470, 430, 290, tail_left=False)  # the translation
    white = QColor("#FFFFFF")
    p.setBrush(white)
    p.drawPath(back)
    # A ring of the background around the front bubble keeps the two apart where they overlap.
    p.setPen(QPen(QBrush(grad), 28, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(front)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(front)

    # Two lines of "text" in each bubble (left out below 32 px, where they would be a smudge).
    if size >= 32:
        p.setPen(QPen(QColor(INK), 34, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for (x0, x1, y) in ((285, 560, 360), (285, 470, 430), (470, 745, 580), (470, 655, 650)):
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
    p.end()
    return img


def make_iconset(directory: Path) -> Path:
    iconset = directory / "AppIcon.iconset"
    iconset.mkdir(parents=True, exist_ok=True)
    for n, scale in SIZES:
        path = iconset / iconset_name(n, scale)
        if not draw(n * scale).save(str(path), "PNG"):
            raise RuntimeError(f"không ghi được {path}")
    return iconset


def make_icns(directory: Path) -> Path:
    """``directory``/AppIcon.icns (the .iconset next to it)."""
    iconset = make_iconset(directory)
    icns = directory / "AppIcon.icns"
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns)], check=True)
    return icns


if __name__ == "__main__":
    print(make_icns(Path(sys.argv[1] if len(sys.argv) > 1 else "build/icon")))
