"""Render assets/app.ico (orange rounded square + sound-wave bars) with Qt."""
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

ROOT = Path(__file__).resolve().parents[1]


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FF8A3D"))
    r = size * 0.26
    p.drawRoundedRect(QRectF(0, 0, size, size), r, r)
    pen = QPen(QColor("#1C0E02"), size * 0.095, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    s = size / 24
    for x, y0, y1 in ((4, 10, 14), (8, 6, 18), (12, 3.5, 20.5), (16, 7, 17), (20, 10, 14)):
        p.drawLine(int(x * s), int(y0 * s), int(x * s), int(y1 * s))
    p.end()
    return img


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    out = ROOT / "assets" / "app.ico"
    render(256).save(str(out), "ICO")
    render(256).save(str(ROOT / "assets" / "app.png"), "PNG")
    print("wrote", out)
    try:  # multi-resolution .ico for crisp taskbar / tray / explorer icons
        from PIL import Image

        Image.open(ROOT / "assets" / "app.png").save(
            out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        print("multi-size ico via Pillow")
    except ImportError:
        pass
