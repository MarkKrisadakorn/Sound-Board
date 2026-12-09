from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from ...library import SoundItem, format_duration
from .. import theme

TAGS = {"file": "ไฟล์", "mic": "อัดจากไมค์", "loop": "อัดจากหูฟัง"}
PAD_MIN_W = 190
PAD_H = 136


class _Progress(QWidget):
    """3 px accent bar along the card's bottom edge (clipped to the rounded corners)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.value = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _):  # noqa: N802
        if self.value <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QPainterPath()
        card.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.setClipPath(card)
        h = 3
        p.fillRect(QRectF(0, self.height() - h, self.width() * min(self.value, 1.0), h), theme.manager().c("accent"))


class SoundPad(QFrame):
    play_clicked = Signal(str)
    trim_clicked = Signal(str)
    context_requested = Signal(str, object)  # file_name, global QPoint

    def __init__(self, item: SoundItem, hotkey: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("SoundPad")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(PAD_H)
        self.setMinimumWidth(PAD_MIN_W)
        self._playing = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.tag = QLabel(objectName="PadTag")
        self.key = QLabel(objectName="PadKey")
        self.vol = QLabel(objectName="PadVol")
        self.vol.setToolTip("ระดับเสียงของเสียงนี้ (คลิกขวา → ปรับระดับเสียง)")
        self.vol.hide()
        top.addWidget(self.tag)
        top.addStretch(1)
        top.addWidget(self.vol)
        top.addWidget(self.key)
        lay.addLayout(top)

        self.name = QLabel(objectName="PadName")
        self.name.setMinimumWidth(10)
        lay.addWidget(self.name)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.play_btn = QPushButton(objectName="PadPlay")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.setToolTip("เล่น / หยุด")
        self.play_btn.clicked.connect(lambda: self.play_clicked.emit(self.item.file_name))
        self.dur = QLabel(objectName="PadDur")
        self.trim_btn = QToolButton(objectName="PadTrim")
        self.trim_btn.setCursor(Qt.PointingHandCursor)
        self.trim_btn.setToolTip("ตัดเสียง")
        self.trim_btn.clicked.connect(lambda: self.trim_clicked.emit(self.item.file_name))
        theme.manager().bind_icon(self.trim_btn, "scissors", "muted", 16)
        row.addWidget(self.play_btn)
        row.addWidget(self.dur, 1)
        row.addWidget(self.trim_btn)
        lay.addLayout(row)

        self.progress = _Progress(self)
        theme.manager().changed.connect(self._on_theme)
        self.set_item(item, hotkey)

    # -- data
    def set_item(self, item: SoundItem, hotkey: str = "") -> None:
        self.item = item
        self.tag.setText(TAGS.get(item.kind, "ไฟล์"))
        self.tag.setProperty("rec", item.kind != "file")
        theme.repolish(self.tag)
        self.set_hotkey(hotkey)
        self._full_name = item.name
        self._elide()
        self.dur.setText(format_duration(item.duration) if item.ok else "เสียหาย")
        self.setProperty("broken", not item.ok)
        self.play_btn.setEnabled(item.ok)
        self.trim_btn.setEnabled(item.ok)
        self.setToolTip(f"ไฟล์เสียหายหรือไม่รองรับ:\n{item.error}" if not item.ok else item.file_name)
        theme.repolish(self)
        self._update_play_icon()

    def set_volume(self, gain: float) -> None:
        pct = round(gain * 100)
        self.vol.setText(f"{pct}%")
        self.vol.setVisible(pct != 100)

    def set_hotkey(self, key: str) -> None:
        self.key.setText(key or "—")

    def set_state(self, playing: bool, progress: float) -> None:
        if playing != self._playing:
            self._playing = playing
            self.setProperty("playing", playing)
            self.play_btn.setProperty("playing", playing)
            theme.repolish(self)
            theme.repolish(self.play_btn)
            self._update_play_icon()
        value = progress if playing else 0.0
        if abs(value - self.progress.value) > 0.002 or (value == 0) != (self.progress.value == 0):
            self.progress.value = value
            self.progress.update()

    def _update_play_icon(self) -> None:
        m = theme.manager()
        col = m.t["onAccent"] if self._playing else (m.t["text"] if self.item.ok else m.t["muted"])
        self.play_btn.setIcon(theme.icon("stop" if self._playing else "play", col, 14))

    def _on_theme(self, *_):
        self._update_play_icon()
        self.progress.update()

    def _elide(self) -> None:
        fm = self.name.fontMetrics()
        self.name.setText(fm.elidedText(self._full_name, Qt.ElideRight, max(20, self.width() - 28)))

    # -- events
    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self.progress.setGeometry(self.rect())
        self.progress.raise_()
        self._elide()

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()) and self.item.ok:
            self.play_clicked.emit(self.item.file_name)
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):  # noqa: N802
        self.context_requested.emit(self.item.file_name, e.globalPos())
