from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...audio.recorder import recording_name
from .. import theme

SOURCES = {
    "mic": ("อัดเสียงไมค์", "เสียงที่เราพูด"),
    "loop": ("อัดเสียงจากหูฟัง", "เสียงที่ได้ยินตอนนี้"),
}


class _Dot(QWidget):
    """Red dot (idle) that becomes a rounded square while recording."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(14, 14)
        self.recording = False
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.manager().c("rec"))
        r = 3 if self.recording else 7
        p.drawRoundedRect(QRectF(0, 0, 14, 14), r, r)


class RecButton(QPushButton):
    def __init__(self, source: str):
        super().__init__()
        self.setObjectName("RecButton")
        self.setCursor(Qt.PointingHandCursor)
        self.source = source
        self.label_text, self.sub_text = SOURCES[source]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        self.dot = _Dot()
        lay.addWidget(self.dot)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.label = QLabel(self.label_text, objectName="RecLabel")
        self.sub = QLabel(self.sub_text, objectName="RowDesc")
        for w in (self.label, self.sub):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            texts.addWidget(w)
        lay.addLayout(texts, 1)
        self.time = QLabel("00:00", objectName="RecTime")
        self.time.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.time)
        self.setMinimumHeight(64)
        self.setAccessibleName(self.label_text)
        self._recording = False
        theme.manager().changed.connect(lambda *_: self.dot.update())

    def set_recording(self, on: bool, seconds: float = 0.0) -> None:
        if on != self._recording:
            self._recording = on
            self.label.setText(("หยุดอัด · " + self.label_text) if on else self.label_text)
            self.sub.setText("กำลังอัด… คลิกเพื่อหยุดและบันทึก" if on else self.sub_text)
            self.dot.recording = on
            self.dot.update()
            for w in (self, self.time):
                w.setProperty("recording", on)
                theme.repolish(w)
        s = int(seconds) if on else 0
        self.time.setText(f"{s // 60:02d}:{s % 60:02d}")


class RecordPanel(QFrame):
    toggle_requested = Signal(str)  # "mic" | "loop"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        lay.addWidget(QLabel("อัดเสียง (บันทึกลงโฟลเดอร์ที่เลือก)", objectName="PanelTitle"))
        self.buttons: dict[str, RecButton] = {}
        for src in ("mic", "loop"):
            b = RecButton(src)
            b.clicked.connect(lambda _=False, s=src: self.toggle_requested.emit(s))
            self.buttons[src] = b
            lay.addWidget(b)
        self.hint = QLabel(objectName="Muted")
        self.hint.setTextFormat(Qt.RichText)
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

    def update_hint(self, fmt: str) -> None:
        mono = theme.tokens()["fonts"]["mono"]
        self.hint.setText(f'ชื่อไฟล์อัตโนมัติ: <span style="font-family:\'{mono}\'">{recording_name("mic", fmt)}</span>')

    def set_state(self, recording: dict[str, float]) -> None:
        for src, b in self.buttons.items():
            b.set_recording(src in recording, recording.get(src, 0.0))
