from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from ..audio.engine import AudioEngine
from ..config import MAX_VOLUME
from ..library import SoundItem
from . import theme

def gain_to_db(g: float) -> float:
    return 20 * math.log10(g) if g > 1e-6 else float("-inf")


class VolumeDialog(QDialog):
    """Per-sound volume (0–200 %), saved in the config by the caller."""

    def __init__(self, item: SoundItem, gain: float, engine: AudioEngine, parent=None):
        super().__init__(parent)
        self.item = item
        self.engine = engine
        try:
            data = engine.cache.get(item.path)
            self.peak = float(np.max(np.abs(data))) if len(data) else 0.0
        except Exception:
            self.peak = 0.0
        self.setWindowTitle(f"ระดับเสียง — {item.name}")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        body = QWidget(objectName="DialogBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 20, 20, 20)
        bl.setSpacing(12)
        title = QLabel(f"ระดับเสียงของ “{item.name}”", objectName="DialogTitle")
        title.setWordWrap(True)
        bl.addWidget(title)
        bl.addWidget(QLabel("ใช้ทุกครั้งที่เล่นเสียงนี้ ทั้งที่ส่งเข้าไมค์และที่ออกหูฟัง (บันทึกถาวร)", objectName="Muted"))

        row = QHBoxLayout()
        row.setSpacing(12)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, int(MAX_VOLUME * 100))
        self.slider.setSingleStep(5)
        self.slider.setPageStep(10)
        self.slider.setValue(int(round(gain * 100)))
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setAccessibleName("ระดับเสียง")
        self.value = QLabel(objectName="Mono")
        self.value.setFixedWidth(120)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.slider, 1)
        row.addWidget(self.value)
        bl.addLayout(row)

        quick = QHBoxLayout()
        quick.setSpacing(8)
        for pct in (50, 100, 150):
            b = QPushButton(f"{pct}%", objectName="Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, p=pct: self.slider.setValue(p))
            quick.addWidget(b)
        self.auto_btn = QPushButton("ดังพอดีอัตโนมัติ", objectName="Ghost")
        self.auto_btn.setToolTip("ตั้งระดับให้จุดที่ดังที่สุดของเสียงนี้อยู่ที่ −1 dBFS")
        self.auto_btn.setCursor(Qt.PointingHandCursor)
        self.auto_btn.setEnabled(self.peak > 1e-6)
        self.auto_btn.clicked.connect(self._auto)
        quick.addWidget(self.auto_btn)
        quick.addStretch(1)
        bl.addLayout(quick)

        self.hint = QLabel(objectName="Muted")
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.RichText)
        self.hint.setMinimumHeight(self.hint.fontMetrics().lineSpacing() * 3 + 4)  # room for the warning
        self.hint.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        bl.addWidget(self.hint)
        root.addWidget(body, 1)

        foot = QFrame(objectName="DialogFooter")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 14, 20, 14)
        fl.setSpacing(10)
        self.play_btn = QPushButton("ทดลองฟัง", objectName="Outline")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.clicked.connect(self._toggle_preview)
        fl.addWidget(self.play_btn)
        fl.addStretch(1)
        cancel = QPushButton("ยกเลิก", objectName="Ghost")
        cancel.clicked.connect(self.reject)
        save = QPushButton("บันทึก", objectName="Primary")
        save.clicked.connect(self.accept)
        save.setDefault(True)
        for b in (cancel, save):
            b.setCursor(Qt.PointingHandCursor)
            fl.addWidget(b)
        root.addWidget(foot)

        self.slider.valueChanged.connect(self._on_change)
        self.slider.sliderReleased.connect(self._restart_if_playing)
        self._restart = QTimer(self, singleShot=True, interval=250)  # debounce keyboard / quick buttons
        self._restart.timeout.connect(self._restart_if_playing)
        self._poll = QTimer(self, interval=150)
        self._poll.timeout.connect(self._sync_play_label)
        self._poll.start()
        self._on_change(self.slider.value())

    def gain(self) -> float:
        return self.slider.value() / 100.0

    # ---------------------------------------------------------------- ui
    def _on_change(self, v: int) -> None:
        g = v / 100.0
        db = gain_to_db(g)
        self.value.setText(f"{v}%  ({'−∞' if db == float('-inf') else f'{db:+.1f}'} dB)")
        if self.peak > 1e-6 and g * self.peak > 1.0:
            rec = theme.manager().t["rec"]
            self.hint.setText(f'<span style="color:{rec}">ดังเกินจนอาจแตก</span> — จุดที่ดังที่สุดจะเกิน 0 dBFS '
                              f"(ตัวจำกัดเสียงจะช่วยลดให้ แต่เสียงอาจเพี้ยน) · แนะนำไม่เกิน {int(100 / self.peak)}%")
        elif v == 0:
            self.hint.setText("ปิดเสียงนี้ (0%)")
        else:
            self.hint.setText("ระดับเสียงรวมยังปรับได้ที่ “ระดับเข้าไมค์” และ “ระดับหูฟัง” ในหน้าหลัก")
        if not self.slider.isSliderDown():
            self._restart.start()

    def _auto(self) -> None:
        if self.peak > 1e-6:
            target = 10 ** (-1 / 20) / self.peak
            self.slider.setValue(int(min(target, MAX_VOLUME) * 100))

    # ---------------------------------------------------------------- preview
    def _playing(self) -> bool:
        return self.engine.is_playing(self.item.file_name)

    def _toggle_preview(self) -> None:
        if self._playing():
            self.engine.stop(self.item.file_name)
        else:
            try:
                self.engine.play(self.item.file_name, self.item.path, self.gain())
            except Exception:
                return
        self._sync_play_label()

    def _restart_if_playing(self) -> None:
        """Hear the new level immediately: restart the test playback with the new gain."""
        if self._playing():
            self.engine.stop(self.item.file_name)  # fades out; is_playing() is now False
            try:
                self.engine.play(self.item.file_name, self.item.path, self.gain())
            except Exception:
                pass

    def _sync_play_label(self) -> None:
        self.play_btn.setText("หยุด" if self._playing() else "ทดลองฟัง")

    def done(self, r: int) -> None:  # noqa: D401 (Qt API)
        self._poll.stop()
        self._restart.stop()
        super().done(r)
