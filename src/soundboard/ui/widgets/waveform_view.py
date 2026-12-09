from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...audio.dsp import SAMPLE_RATE
from .. import theme

HANDLE_W = 14
HANDLE_H = 22
GRAB_PX = 8
BAR_W = 3  # bar width incl. 1 px gap
PAD_X = 12


class WaveformView(QWidget):
    """Waveform with a draggable selection, a playhead and horizontal zoom.

    Positions are in frames (48 kHz). Emits selection_changed(start, end) and
    playhead_moved(frame).
    """

    selection_changed = Signal(int, int)
    playhead_moved = Signal(int)
    view_changed = Signal(int, int)  # first frame, frames visible

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self._mono = np.zeros(1, dtype=np.float32)
        self.length = 1
        self.sel_start = 0
        self.sel_end = 1
        self.playhead = 0
        self.view_start = 0
        self.view_len = 1
        self._drag: str | None = None  # "start" | "end" | "new" | "pan"
        self._press_x = 0.0
        self._press_frame = 0
        self._moved = False
        self._peaks_key = None
        self._peaks = (np.zeros(0), np.zeros(0))
        theme.manager().changed.connect(lambda *_: self.update())

    # ---------------------------------------------------------------- data
    def set_data(self, data: np.ndarray) -> None:
        self._mono = np.ascontiguousarray(data.mean(axis=1) if data.ndim == 2 else data, dtype=np.float32)
        if len(self._mono) == 0:
            self._mono = np.zeros(1, dtype=np.float32)
        self.length = len(self._mono)
        self.sel_start, self.sel_end = 0, self.length
        self.view_start, self.view_len = 0, self.length
        self.playhead = 0
        self._peaks_key = None
        self.update()

    def set_selection(self, a: int, b: int, emit: bool = True) -> None:
        a = int(min(max(a, 0), self.length))
        b = int(min(max(b, 0), self.length))
        if b < a:
            a, b = b, a
        if (a, b) != (self.sel_start, self.sel_end):
            self.sel_start, self.sel_end = a, b
            self.update()
            if emit:
                self.selection_changed.emit(a, b)

    def set_playhead(self, frame: int, emit: bool = False) -> None:
        frame = int(min(max(frame, 0), self.length))
        if frame != self.playhead:
            self.playhead = frame
            self.update()
            if emit:
                self.playhead_moved.emit(frame)

    # ---------------------------------------------------------------- zoom
    def zoom(self, factor: float, anchor_frame: int | None = None) -> None:
        if anchor_frame is None:
            anchor_frame = self.view_start + self.view_len // 2
        rel = (anchor_frame - self.view_start) / max(self.view_len, 1)
        min_len = max(int(SAMPLE_RATE * 0.05), 64)
        new_len = int(min(max(self.view_len / factor, min_len), self.length))
        start = int(anchor_frame - rel * new_len)
        self._set_view(start, new_len)

    def scroll_frames(self, delta: int) -> None:
        self._set_view(self.view_start + delta, self.view_len)

    def _set_view(self, start: int, length: int) -> None:
        length = max(1, min(length, self.length))
        start = max(0, min(start, self.length - length))
        if (start, length) != (self.view_start, self.view_len):
            self.view_start, self.view_len = start, length
            self._peaks_key = None
            self.update()
            self.view_changed.emit(start, length)

    # ---------------------------------------------------------------- geometry
    def _inner(self) -> QRectF:
        return QRectF(PAD_X, 0, max(1, self.width() - 2 * PAD_X), self.height())

    def frame_to_x(self, f: float) -> float:
        r = self._inner()
        return r.left() + (f - self.view_start) / self.view_len * r.width()

    def x_to_frame(self, x: float) -> int:
        r = self._inner()
        f = self.view_start + (x - r.left()) / r.width() * self.view_len
        return int(min(max(f, 0), self.length))

    # ---------------------------------------------------------------- paint
    def _get_peaks(self, bins: int):
        key = (self.view_start, self.view_len, bins)
        if key != self._peaks_key:
            seg = self._mono[self.view_start:self.view_start + self.view_len]
            if len(seg) == 0:
                seg = np.zeros(1, np.float32)
            starts = np.minimum(np.linspace(0, len(seg), bins + 1)[:-1].astype(np.int64), len(seg) - 1)
            mins = np.minimum.reduceat(seg, starts)
            maxs = np.maximum.reduceat(seg, starts)
            self._peaks = (mins, maxs)
            self._peaks_key = key
        return self._peaks

    def paintEvent(self, _):  # noqa: N802
        m = theme.manager()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._inner()
        bins = max(1, int(r.width() // BAR_W))
        mins, maxs = self._get_peaks(bins)
        peak = max(float(np.max(np.abs(self._mono))) if self.length else 0.0, 1e-6)
        scale = (r.height() * 0.42) / max(peak, 0.25)
        mid = r.center().y()
        on, off = m.c("waveOn"), m.c("waveOff")
        x0s, x1s = self.frame_to_x(self.sel_start), self.frame_to_x(self.sel_end)
        p.setPen(Qt.NoPen)
        bw = r.width() / bins
        for i in range(bins):
            x = r.left() + i * bw
            top = mid - max(float(maxs[i]), 0.0) * scale
            bot = mid - min(float(mins[i]), 0.0) * scale
            h = max(bot - top, 2.0)
            cx = x + bw / 2
            p.setBrush(on if x0s <= cx <= x1s else off)
            p.drawRoundedRect(QRectF(x, mid - h / 2 if h <= 2.0 else top, max(bw - 1, 1), h), 1, 1)

        # selection
        sel = QRectF(QPointF(x0s, 0), QPointF(x1s, self.height()))
        p.setBrush(theme.color(m.t["selectionFill"]))
        p.drawRect(sel)
        pen = QPen(m.c("accent"), 2)
        p.setPen(pen)
        p.drawLine(QPointF(x0s, 0), QPointF(x0s, self.height()))
        p.drawLine(QPointF(x1s, 0), QPointF(x1s, self.height()))
        p.setPen(Qt.NoPen)
        p.setBrush(m.c("accent"))
        for x in (x0s, x1s):
            path_r = QRectF(x - HANDLE_W / 2, -6, HANDLE_W, HANDLE_H + 6)
            p.drawRoundedRect(path_r, 5, 5)

        # playhead
        xp = self.frame_to_x(self.playhead)
        if r.left() - 1 <= xp <= r.right() + 1:
            p.setPen(QPen(m.c("text"), 2))
            p.drawLine(QPointF(xp, 0), QPointF(xp, self.height()))

    # ---------------------------------------------------------------- mouse
    def _hit(self, x: float, y: float) -> str | None:
        xs, xe = self.frame_to_x(self.sel_start), self.frame_to_x(self.sel_end)
        ds, de = abs(x - xs), abs(x - xe)
        lim = HANDLE_W if y <= HANDLE_H else GRAB_PX
        if min(ds, de) <= lim:
            return "start" if ds <= de else "end"
        return None

    def mousePressEvent(self, e):  # noqa: N802
        x, y = e.position().x(), e.position().y()
        self._press_x = x
        self._press_frame = self.x_to_frame(x)
        self._moved = False
        if e.button() == Qt.MiddleButton:
            self._drag = "pan"
        elif e.button() == Qt.LeftButton:
            self._drag = self._hit(x, y) or "new"
        e.accept()

    def mouseMoveEvent(self, e):  # noqa: N802
        x, y = e.position().x(), e.position().y()
        if self._drag is None:
            self.setCursor(Qt.SizeHorCursor if self._hit(x, y) else Qt.IBeamCursor)
            return
        if abs(x - self._press_x) > 3:
            self._moved = True
        f = self.x_to_frame(x)
        if self._drag == "start":
            self.set_selection(min(f, self.sel_end), self.sel_end)
        elif self._drag == "end":
            self.set_selection(self.sel_start, max(f, self.sel_start))
        elif self._drag == "new" and self._moved:
            self.set_selection(self._press_frame, f)
        elif self._drag == "pan":
            r = self._inner()
            delta = int((self._press_x - x) / r.width() * self.view_len)
            self._press_x = x
            self.scroll_frames(delta)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._drag == "new" and not self._moved:
            self.set_playhead(self._press_frame, emit=True)
        self._drag = None

    def wheelEvent(self, e):  # noqa: N802
        dy = e.angleDelta().y() or e.angleDelta().x()
        if not dy:
            return
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.25 if dy > 0 else 0.8, self.x_to_frame(e.position().x()))
        else:
            self.scroll_frames(int(-dy / 120 * self.view_len * 0.15))
        e.accept()


class TimeRuler(QWidget):
    """Time labels under the waveform, following its zoom."""

    def __init__(self, wave: WaveformView, parent=None):
        super().__init__(parent)
        self.wave = wave
        self.setFixedHeight(18)
        wave.view_changed.connect(lambda *_: self.update())
        theme.manager().changed.connect(lambda *_: self.update())

    def paintEvent(self, _):  # noqa: N802
        m = theme.manager()
        p = QPainter(self)
        f = QFont(theme.tokens()["fonts"]["mono"])
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(m.c("muted"))
        w = self.wave
        secs = w.view_len / SAMPLE_RATE
        width = max(w.width() - 2 * PAD_X, 1)
        target = secs / max(width / 90, 1)  # ~ one label per 90 px
        step = next((s for s in (0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300)
                     if s >= target), 600)
        t0 = w.view_start / SAMPLE_RATE
        t = (int(t0 / step) + (1 if t0 % step > 1e-9 else 0)) * step
        decimals = 0 if step >= 1 else (1 if step >= 0.1 else 2)
        while t <= t0 + secs + 1e-9:
            x = w.frame_to_x(t * SAMPLE_RATE)
            mm, ss = divmod(t, 60)
            label = f"{int(mm)}:{ss:0{3 + decimals if decimals else 2}.{decimals}f}"
            tw = p.fontMetrics().horizontalAdvance(label)
            p.drawText(QPointF(min(max(x - tw / 2, 0), self.width() - tw), 13), label)
            t += step
