"""Light/Dark theme: QSS generated from design/theme.json, recolored SVG icons."""
from __future__ import annotations

import json
import weakref
from functools import lru_cache

from PySide6.QtCore import QByteArray, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from .. import resources

FALLBACK = {
    "fonts": {"ui": "IBM Plex Sans Thai", "mono": "JetBrains Mono"},
    "radius": {"card": 12, "panel": 14, "button": 10, "input": 8, "pill": 99},
}


@lru_cache(maxsize=1)
def tokens() -> dict:
    try:
        data = json.loads(resources.theme_json().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    for k, v in FALLBACK.items():
        data.setdefault(k, v)
    return data


def load_fonts() -> None:
    for f in sorted(resources.asset("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def color(c: str) -> QColor:
    """QColor from '#RRGGBB' or 'rgba(r,g,b,a)' (a in 0..1)."""
    c = c.strip()
    if c.startswith("rgba"):
        r, g, b, a = [x.strip() for x in c[c.index("(") + 1:c.index(")")].split(",")]
        return QColor(int(r), int(g), int(b), int(float(a) * 255))
    return QColor(c)


@lru_cache(maxsize=64)
def _svg(name: str) -> str:
    try:
        return resources.asset("icons", f"{name}.svg").read_text(encoding="utf-8")
    except OSError:
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"/>'


def pixmap(name: str, col: str, size: int, ratio: float = 2.0) -> QPixmap:
    svg = _svg(name).replace("currentColor", col)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = QPixmap(int(size * ratio), int(size * ratio))
    px.fill(Qt.transparent)
    p = QPainter(px)
    renderer.render(p, QRectF(0, 0, px.width(), px.height()))
    p.end()
    px.setDevicePixelRatio(ratio)
    return px


def icon(name: str, col: str, size: int = 16) -> QIcon:
    return QIcon(pixmap(name, col, size))


QSS = """
* {{ font-family: "{ui}"; font-size: 13px; color: {text}; }}
QMainWindow, QDialog {{ background: {bg}; }}
QWidget#Root, QWidget#DialogBody {{ background: {bg}; }}
QScrollArea, QScrollArea > QWidget > QWidget#GridHost {{ background: transparent; border: 0; }}
QToolTip {{ background: {panel2}; color: {text}; border: 1px solid {border}; padding: 4px 8px; border-radius: 6px; }}
QLabel {{ background: transparent; }}
QLabel#Muted {{ color: {muted}; font-size: 12px; }}
QLabel#Mono {{ font-family: "{mono}"; }}
QLabel#MonoMuted {{ font-family: "{mono}"; color: {muted}; font-size: 12px; }}

/* header / footer */
QFrame#Header, QFrame#Footer, QFrame#DialogHeader, QFrame#DialogFooter {{ background: {panel}; border: 0; }}
QFrame#Header, QFrame#DialogHeader {{ border-bottom: 1px solid {border}; }}
QFrame#Footer, QFrame#DialogFooter {{ border-top: 1px solid {border}; }}
QLabel#Logo {{ background: {accent}; border-radius: 9px; }}
QLabel#AppTitle {{ font-size: 18px; font-weight: 700; }}
QLabel#DialogTitle {{ font-size: 16px; font-weight: 600; }}
QFrame#FolderBox, QFrame#SearchBox {{ background: {panel2}; border: 1px solid {border}; border-radius: {r_button}px; }}
QLabel#FolderPath {{ font-family: "{mono}"; }}
QLineEdit#SearchEdit {{ border: 0; background: transparent; font-size: 14px; padding: 0; }}
QPushButton#SmallButton {{ background: {panel}; border: 1px solid {border}; border-radius: 7px; padding: 6px 12px; }}
QPushButton#SmallButton:hover, QPushButton#HeaderButton:hover, QPushButton#Ghost:hover, QToolButton#PadTrim:hover {{ border-color: {muted}; }}
QPushButton#HeaderButton {{ background: {panel2}; border: 1px solid {border}; border-radius: {r_button}px; padding: 0 14px; font-weight: 500; min-height: 38px; }}
QPushButton#IconButton {{ background: {panel2}; border: 1px solid {border}; border-radius: {r_button}px; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; }}
QPushButton#IconButton:hover {{ border-color: {muted}; }}
QPushButton#IconButton[badge="true"] {{ background: {accentSoft}; border-color: {accent}; }}

/* sound grid */
QLabel#SectionTitle {{ font-size: 16px; font-weight: 600; }}
QFrame#SoundPad {{ background: {panel}; border: 1px solid {border}; border-radius: {r_card}px; }}
QFrame#SoundPad:hover {{ border-color: {muted}; }}
QFrame#SoundPad[playing="true"] {{ background: {accentSoft}; border-color: {accent}; }}
QFrame#SoundPad[broken="true"] {{ background: {panel2}; }}
QLabel#PadTag {{ font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 9px; background: {panel2}; color: {muted}; }}
QLabel#PadTag[rec="true"] {{ background: {recSoft}; color: {rec}; }}
QLabel#PadKey {{ font-family: "{mono}"; font-size: 11px; padding: 1px 6px; border-radius: 5px; border: 1px solid {border}; color: {muted}; }}
QLabel#PadVol {{ font-family: "{mono}"; font-size: 11px; padding: 1px 6px; border-radius: 5px; background: {accentSoft}; color: {accent}; }}
QLabel#PadName {{ font-size: 15px; font-weight: 600; }}
QFrame#SoundPad[broken="true"] QLabel#PadName {{ color: {muted}; }}
QLabel#PadDur {{ font-family: "{mono}"; font-size: 12px; color: {muted}; }}
QPushButton#PadPlay {{ background: {panel2}; border: 0; border-radius: 20px; min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px; padding: 0; }}
QPushButton#PadPlay[playing="true"] {{ background: {accent}; }}
QPushButton#PadPlay:disabled {{ background: {panel2}; }}
QToolButton#PadTrim {{ background: transparent; border: 1px solid {border}; border-radius: 8px; padding: 0; min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; }}
QLabel#EmptyHint {{ color: {muted}; font-size: 14px; }}

/* side panels */
QFrame#Panel {{ background: {panel}; border: 1px solid {border}; border-radius: {r_panel}px; }}
QLabel#PanelTitle {{ font-size: 14px; font-weight: 600; color: {muted}; }}
QLabel#RowLabel {{ font-size: 14px; font-weight: 500; }}
QLabel#RowDesc {{ font-size: 12px; color: {muted}; }}
QFrame#Banner {{ background: {recSoft}; border: 1px solid {rec}; border-radius: 10px; }}
QLabel#BannerText {{ font-size: 12px; }}
QPushButton#RecButton {{ background: {panel2}; border: 1px solid {border}; border-radius: {r_card}px; min-height: 60px; text-align: left; }}
QPushButton#RecButton:hover {{ border-color: {muted}; }}
QPushButton#RecButton[recording="true"] {{ background: {recSoft}; border-color: {rec}; }}
QLabel#RecLabel {{ font-size: 14px; font-weight: 600; }}
QLabel#RecTime {{ font-family: "{mono}"; font-size: 13px; color: {muted}; }}
QLabel#RecTime[recording="true"] {{ color: {rec}; }}
QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {panel2}; }}
QSlider::sub-page:horizontal {{ height: 6px; border-radius: 3px; background: {accent}; }}
QSlider#MonitorSlider::sub-page:horizontal {{ background: {muted}; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -4px 0; border-radius: 7px; background: {text}; }}

/* footer */
QPushButton#StopAll {{ background: {rec}; color: #FFFFFF; border: 0; border-radius: {r_button}px; padding: 0 16px; min-height: 40px; font-weight: 600; }}
QPushButton#StopAll:hover {{ background: {recHover}; }}
QLabel#StatusLink {{ color: {muted}; font-size: 12px; }}

/* dialogs & generic controls */
QFrame#Card {{ background: {panel}; border: 1px solid {border}; border-radius: {r_panel}px; }}
QFrame#AccentCard {{ background: {accentSoft}; border: 1px solid {accent}; border-radius: {r_panel}px; }}
QFrame#WaveBox {{ background: {panel}; border: 1px solid {border}; border-radius: {r_card}px; }}
QPushButton#Primary {{ background: {accent}; color: {onAccent}; border: 0; border-radius: {r_button}px; padding: 0 18px; min-height: 40px; font-weight: 600; }}
QPushButton#Primary:disabled {{ background: {border}; color: {muted}; }}
QPushButton#Outline {{ background: transparent; color: {accent}; border: 1px solid {accent}; border-radius: {r_button}px; padding: 0 18px; min-height: 40px; font-weight: 600; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid {border}; border-radius: {r_button}px; padding: 0 18px; min-height: 40px; }}
QPushButton#Square {{ background: {panel}; border: 1px solid {border}; border-radius: {r_button}px; min-width: 40px; max-width: 40px; min-height: 40px; padding: 0; font-size: 18px; }}
QPushButton#ThemeSmall {{ background: {panel2}; border: 1px solid {border}; border-radius: 8px; padding: 0 12px; min-height: 32px; font-size: 12px; }}
QPushButton {{ background: {panel2}; border: 1px solid {border}; border-radius: 8px; padding: 6px 14px; }}
QPushButton:focus {{ outline: none; }}
QLineEdit, QSpinBox, QKeySequenceEdit {{ background: {panel}; border: 1px solid {border}; border-radius: {r_input}px; padding: 0 10px; min-height: 36px; selection-background-color: {accent}; selection-color: {onAccent}; }}
QLineEdit#TimeEdit {{ font-family: "{mono}"; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {accent}; }}
QSpinBox {{ min-width: 70px; }}
QComboBox {{ background: {panel2}; border: 1px solid {border}; border-radius: {r_input}px; padding: 0 10px; min-height: 38px; }}
QComboBox::drop-down {{ border: 0; width: 28px; }}
QComboBox::down-arrow {{ image: url({chevron_svg}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {border}; selection-background-color: {accentSoft}; selection-color: {text}; outline: 0; padding: 4px; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {border}; background: {panel2}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url({check_svg}); }}
QMenu {{ background: {panel}; border: 1px solid {border}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accentSoft}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: 0; width: 0; height: 0; }}
QMessageBox, QInputDialog {{ background: {panel}; }}
QMessageBox QLabel {{ font-size: 13px; }}
QProgressBar {{ background: {panel2}; border: 1px solid {border}; border-radius: 9px; text-align: center; font-size: 11px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 8px; }}
QTextBrowser#Notes {{ background: {panel}; border: 1px solid {border}; border-radius: {r_input}px; padding: 8px; }}
"""


class ThemeManager(QObject):
    changed = Signal(str)

    def __init__(self, mode: str = "dark"):
        super().__init__()
        self.mode = mode if mode in ("dark", "light") else "dark"
        self._icons: list[tuple[weakref.ref, str, str, int]] = []
        self._check_dir = None

    # colors -----------------------------------------------------------
    @property
    def t(self) -> dict:
        return tokens()[self.mode]

    def c(self, key: str) -> QColor:
        return color(self.t[key])

    @property
    def is_dark(self) -> bool:
        return self.mode == "dark"

    # icons ------------------------------------------------------------
    def bind_icon(self, widget, name: str, role: str = "text", size: int = 16) -> None:
        """Set an icon on a button now and re-color it whenever the theme changes."""
        self._icons.append((weakref.ref(widget), name, role, size))
        self._apply_icon(widget, name, role, size)

    def _apply_icon(self, widget, name, role, size):
        widget.setIcon(icon(name, self.t[role], size))
        widget.setIconSize(QSize(size, size))

    # apply ------------------------------------------------------------
    def _svg_file(self, name: str, col: str, path_d: str, width: float) -> str:
        """QSS image: url() needs a file, so write small recolored SVGs to a temp dir."""
        import tempfile
        from pathlib import Path

        if self._check_dir is None:
            self._check_dir = Path(tempfile.mkdtemp(prefix="soundboard-"))
        p = self._check_dir / f"{name}-{self.mode}.svg"
        if not p.exists():
            p.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{col}" stroke-width="{width}" stroke-linecap="round" '
                f'stroke-linejoin="round"><path d="{path_d}"/></svg>', encoding="utf-8")
        return p.as_posix()

    def qss(self) -> str:
        tk = tokens()
        t = dict(self.t)
        rec = color(t["rec"])
        t["recHover"] = rec.lighter(112).name() if self.is_dark else rec.darker(110).name()
        return QSS.format(
            ui=tk["fonts"]["ui"], mono=tk["fonts"]["mono"],
            r_card=tk["radius"]["card"], r_panel=tk["radius"]["panel"],
            r_button=tk["radius"]["button"], r_input=tk["radius"]["input"],
            check_svg=self._svg_file("check", t["onAccent"], "M5 12.5l4.5 4.5L19 7.5", 3.2),
            chevron_svg=self._svg_file("chevron", t["muted"], "M6 9l6 6 6-6", 2.4), **t,
        )

    def apply(self, mode: str | None = None) -> None:
        if mode:
            self.mode = mode
        app = QApplication.instance()
        app.setStyleSheet(self.qss())
        alive = []
        for ref, name, role, size in self._icons:
            w = ref()
            if w is not None:
                self._apply_icon(w, name, role, size)
                alive.append((ref, name, role, size))
        self._icons = alive
        self.changed.emit(self.mode)

    def toggle(self) -> None:
        self.apply("light" if self.is_dark else "dark")


_manager: ThemeManager | None = None


def manager() -> ThemeManager:
    global _manager
    if _manager is None:
        _manager = ThemeManager()
    return _manager


def repolish(w) -> None:
    """Re-evaluate QSS after changing a dynamic property."""
    st = w.style()
    st.unpolish(w)
    st.polish(w)
    w.update()
