from __future__ import annotations

import re
import shutil
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from ..audio import dsp
from ..audio.dsp import SAMPLE_RATE
from ..audio.engine import AudioEngine, EngineState
from ..audio.fileio import AudioCache, save_audio
from ..library import SoundItem, unique_path
from . import theme
from .widgets.waveform_view import TimeRuler, WaveformView

BACKUP_DIR = ".soundboard_backup"
_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(\d+(?:\.\d*)?)\s*$")


def fmt_time(frames: int) -> str:
    """frames -> 'm:ss.cc'"""
    cs = int(round(frames / SAMPLE_RATE * 100))
    m, rest = divmod(cs, 6000)
    return f"{m}:{rest // 100:02d}.{rest % 100:02d}"


def parse_time(text: str) -> float | None:
    """'m:ss.cc' / 'ss.cc' -> seconds"""
    mt = _TIME_RE.match(text.replace(",", "."))
    if not mt:
        return None
    return int(mt.group(1) or 0) * 60 + float(mt.group(2))


class TrimDialog(QDialog):
    def __init__(self, item: SoundItem, engine: AudioEngine, cache: AudioCache, parent=None):
        super().__init__(parent)
        self.item = item
        self.engine = engine
        self.cache = cache
        self.data = cache.get(item.path)
        self.saved_path: Path | None = None
        self._preview_offset = 0  # frame where the current preview started
        self._previewing = False

        self.setWindowTitle(f"ตัดเสียง — {item.file_name}")
        self.resize(960, 620)
        self.setMinimumSize(760, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        body = QWidget(objectName="DialogBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 20, 20, 20)
        bl.setSpacing(8)

        box = QFrame(objectName="WaveBox")
        box.setFixedHeight(210)
        boxl = QVBoxLayout(box)
        boxl.setContentsMargins(1, 1, 1, 1)
        self.wave = WaveformView()
        self.wave.set_data(self.data)
        boxl.addWidget(self.wave)
        bl.addWidget(box)
        self.ruler = TimeRuler(self.wave)
        bl.addWidget(self.ruler)
        bl.addSpacing(8)

        # start / end / length / play / zoom
        row = QHBoxLayout()
        row.setSpacing(12)
        self.start_edit = self._time_field(row, "เริ่ม")
        self.end_edit = self._time_field(row, "จบ")
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(QLabel("ความยาว", objectName="Muted"))
        self.len_label = QLabel(objectName="Mono")
        self.len_label.setMinimumHeight(38)
        col.addWidget(self.len_label)
        row.addLayout(col)
        row.addStretch(1)
        self.play_btn = QPushButton(objectName="Primary")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.clicked.connect(self.toggle_play)
        row.addWidget(self.play_btn, 0, Qt.AlignBottom)
        zo = QPushButton("−", objectName="Square")
        zo.setToolTip("ซูมออก (Ctrl + ล้อเมาส์)")
        zo.clicked.connect(lambda: self.wave.zoom(0.66))
        zi = QPushButton("+", objectName="Square")
        zi.setToolTip("ซูมเข้า (Ctrl + ล้อเมาส์)")
        zi.clicked.connect(lambda: self.wave.zoom(1.5))
        row.addWidget(zo, 0, Qt.AlignBottom)
        row.addWidget(zi, 0, Qt.AlignBottom)
        bl.addLayout(row)
        bl.addSpacing(8)

        # options
        opts = QFrame(objectName="Card")
        ol = QHBoxLayout(opts)
        ol.setContentsMargins(14, 8, 14, 8)
        ol.setSpacing(16)
        self.fade_in_cb, self.fade_in_ms = self._fade_opt(ol, "Fade in", 50)
        self.fade_out_cb, self.fade_out_ms = self._fade_opt(ol, "Fade out", 150)
        self.norm_cb = QCheckBox("Normalize ความดัง (−1 dBFS)")
        ol.addWidget(self.norm_cb)
        ol.addStretch(1)
        bl.addWidget(opts)
        bl.addWidget(QLabel("ลากแถบส้มเพื่อเลือกช่วง · คลิก = ตั้ง playhead · Space = เล่น/หยุด · "
                            "I / O = ตั้งจุดเริ่ม/จบที่ playhead · Ctrl + ล้อเมาส์ = ซูม", objectName="Muted"))
        bl.addStretch(1)
        root.addWidget(body, 1)
        root.addWidget(self._build_footer())

        self.wave.selection_changed.connect(self._on_selection)
        self.wave.playhead_moved.connect(lambda f: self._stop_preview())
        self._on_selection(self.wave.sel_start, self.wave.sel_end)
        self._set_play_label()

        for key, fn in (("Space", self.toggle_play), ("I", self.mark_in), ("O", self.mark_out)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        theme.manager().changed.connect(self._on_theme)
        self._on_theme()

    # ---------------------------------------------------------------- build helpers
    def _build_header(self) -> QWidget:
        h = QFrame(objectName="DialogHeader")
        lay = QHBoxLayout(h)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(12)
        self.scissors = QLabel()
        lay.addWidget(self.scissors)
        title = QLabel(objectName="DialogTitle")
        title.setTextFormat(Qt.RichText)
        it = self.item
        ch = {1: "mono", 2: "stereo"}.get(it.channels, f"{it.channels} ch")
        mono = theme.tokens()["fonts"]["mono"]
        self._title_html = (
            f'ตัดเสียง — <span style="font-family:\'{mono}\'; font-weight:500">{it.file_name}</span> '
            f'<span style="color:{{muted}}; font-weight:400; font-size:13px">· {fmt_time(len(self.data))} · '
            f"{it.samplerate / 1000:g} kHz {ch}</span>"
        )
        self.title = title
        lay.addWidget(title, 1)
        self.theme_btn = QPushButton(objectName="ThemeSmall")
        self.theme_btn.setToolTip("สลับธีม")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)
        close = QPushButton(objectName="IconButton")
        close.setToolTip("ปิด")
        theme.manager().bind_icon(close, "close", "text", 16)
        close.clicked.connect(self.reject)
        lay.addWidget(close)
        return h

    def _build_footer(self) -> QWidget:
        f = QFrame(objectName="DialogFooter")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(10)
        lay.addStretch(1)
        cancel = QPushButton("ยกเลิก", objectName="Ghost")
        cancel.clicked.connect(self.reject)
        save_new = QPushButton("บันทึกเป็นไฟล์ใหม่", objectName="Outline")
        save_new.clicked.connect(self.save_new)
        save_over = QPushButton("บันทึกทับไฟล์เดิม", objectName="Primary")
        save_over.clicked.connect(self.save_overwrite)
        for b in (cancel, save_new, save_over):
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False)
            lay.addWidget(b)
        return f

    def _time_field(self, row, label) -> QLineEdit:
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(QLabel(label, objectName="Muted"))
        e = QLineEdit(objectName="TimeEdit")
        e.setFixedWidth(110)
        e.editingFinished.connect(self._on_time_edited)
        col.addWidget(e)
        row.addLayout(col)
        return e

    def _fade_opt(self, lay, label, ms):
        cb = QCheckBox(label)
        cb.setChecked(True)
        sp = QSpinBox()
        sp.setRange(0, 10000)
        sp.setSingleStep(10)
        sp.setValue(ms)
        sp.setSuffix(" ms")
        sp.setButtonSymbols(QSpinBox.NoButtons)
        sp.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sp.setFixedWidth(84)
        cb.toggled.connect(sp.setEnabled)
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addWidget(cb)
        h.addWidget(sp)
        lay.addLayout(h)
        return cb, sp

    # ---------------------------------------------------------------- theme
    def _toggle_theme(self) -> None:
        m = theme.manager()
        m.toggle()
        p = self.parent()
        if p is not None and hasattr(p, "cfg"):
            p.cfg.theme = m.mode
            p.cfg.save()

    def _on_theme(self, *_):
        m = theme.manager()
        self.scissors.setPixmap(theme.pixmap("scissors", m.t["accent"], 18))
        self.title.setText(self._title_html.replace("{muted}", m.t["muted"]))
        self.theme_btn.setText("Dark" if m.is_dark else "Light")

    # ---------------------------------------------------------------- selection
    def _on_selection(self, a: int, b: int) -> None:
        self.start_edit.setText(fmt_time(a))
        self.end_edit.setText(fmt_time(b))
        self.len_label.setText(f"{(b - a) / SAMPLE_RATE:.2f} s")

    def _on_time_edited(self) -> None:
        a = parse_time(self.start_edit.text())
        b = parse_time(self.end_edit.text())
        fa = int(round(a * SAMPLE_RATE)) if a is not None else self.wave.sel_start
        fb = int(round(b * SAMPLE_RATE)) if b is not None else self.wave.sel_end
        self.wave.set_selection(fa, fb)
        self._on_selection(self.wave.sel_start, self.wave.sel_end)

    def mark_in(self) -> None:
        self.wave.set_selection(min(self.wave.playhead, self.wave.sel_end), self.wave.sel_end)

    def mark_out(self) -> None:
        self.wave.set_selection(self.wave.sel_start, max(self.wave.playhead, self.wave.sel_start))

    # ---------------------------------------------------------------- processing
    def processed(self) -> np.ndarray:
        a, b = self.wave.sel_start, self.wave.sel_end
        out = np.array(self.data[a:b], dtype=np.float32, copy=True)
        if self.fade_in_cb.isChecked():
            dsp.fade_in(out, self.fade_in_ms.value())
        if self.fade_out_cb.isChecked():
            dsp.fade_out(out, self.fade_out_ms.value())
        if self.norm_cb.isChecked():
            dsp.normalize(out, -1.0)
        return out

    # ---------------------------------------------------------------- preview
    def toggle_play(self) -> None:
        if self._previewing:
            self._stop_preview()
            return
        if self.wave.sel_end - self.wave.sel_start < 10:
            return
        if "monitor" not in self.engine.active_sinks():
            QMessageBox.warning(self, "เล่นช่วงที่เลือก", "ไม่พบอุปกรณ์หูฟัง/ลำโพง — ตรวจสอบในหน้าตั้งค่า")
            return
        self._preview_offset = self.wave.sel_start
        self.engine.preview(self.processed())
        self._previewing = True
        self._set_play_label()

    def _stop_preview(self) -> None:
        if self._previewing:
            self.engine.stop_preview()
            self._previewing = False
            self._set_play_label()

    def _set_play_label(self) -> None:
        m = theme.manager()
        self.play_btn.setText("  หยุด" if self._previewing else "  เล่นช่วงที่เลือก")
        self.play_btn.setIcon(theme.icon("stop" if self._previewing else "play", m.t["onAccent"], 12))

    def on_engine_state(self, st: EngineState) -> None:
        if not self._previewing:
            return
        if st.preview_seconds is None:
            self._previewing = False
            self._set_play_label()
            return
        self.wave.set_playhead(self._preview_offset + int(st.preview_seconds * SAMPLE_RATE))

    # ---------------------------------------------------------------- save
    def _check_selection(self) -> bool:
        if self.wave.sel_end - self.wave.sel_start < SAMPLE_RATE // 100:
            QMessageBox.warning(self, "ตัดเสียง", "ช่วงที่เลือกสั้นเกินไป")
            return False
        return True

    def save_new(self) -> None:
        if not self._check_selection():
            return
        p = self.item.path
        target = unique_path(p.with_name(f"{p.stem}_trim.wav"))
        try:
            save_audio(target, self.processed())
        except Exception as exc:
            QMessageBox.warning(self, "บันทึกไม่สำเร็จ", str(exc))
            return
        self.saved_path = target
        self._stop_preview()
        self.accept()

    def save_overwrite(self) -> None:
        if not self._check_selection():
            return
        p = self.item.path
        ans = QMessageBox.question(
            self, "บันทึกทับไฟล์เดิม",
            f"บันทึกทับ “{p.name}”?\nไฟล์เดิมจะถูกสำรองไว้ใน {BACKUP_DIR}\\",
        )
        if ans != QMessageBox.Yes:
            return
        data = self.processed()
        try:
            bdir = p.parent / BACKUP_DIR
            bdir.mkdir(exist_ok=True)
            _hide(bdir)
            shutil.copy2(p, unique_path(bdir / p.name))
            self.engine.stop(p.name)
            save_audio(p, data)
        except Exception as exc:
            QMessageBox.warning(self, "บันทึกไม่สำเร็จ", str(exc))
            return
        self.saved_path = p
        self._stop_preview()
        self.accept()

    def reject(self) -> None:
        self._stop_preview()
        super().reject()


def _hide(path: Path) -> None:
    """Mark a folder hidden on Windows (best effort)."""
    try:
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
    except Exception:
        pass
