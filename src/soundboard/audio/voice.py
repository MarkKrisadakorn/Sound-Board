"""A playing sound. Keeps an independent cursor per output sink (sinks run on different clocks)."""
from __future__ import annotations

import itertools

import numpy as np

SINK_CABLE = "cable"
SINK_MONITOR = "monitor"

KIND_PAD = "pad"  # sound pad: routed by sfx_to_mic / monitor_sfx and their gains
KIND_PREVIEW = "preview"  # trim dialog preview: monitor only, unity gain
KIND_TEST = "test"  # settings test tone: cable only, unity gain

_STOP_RAMP = np.linspace(1.0, 0.0, 480, dtype=np.float32)  # 10 ms fade on stop
_ids = itertools.count(1)


class Voice:
    __slots__ = ("vid", "sound_id", "data", "kind", "length", "cursors", "stopping", "done_sinks")

    def __init__(self, sound_id: str, data: np.ndarray, kind: str = KIND_PAD,
                 sinks: tuple[str, ...] = (SINK_CABLE, SINK_MONITOR)):
        self.vid = next(_ids)
        self.sound_id = sound_id
        self.data = data
        self.kind = kind
        self.length = len(data)
        self.cursors = {s: 0 for s in sinks}
        self.stopping = False
        self.done_sinks: set[str] = set()

    def mix(self, sink: str, out: np.ndarray) -> None:
        """Add the next len(out) frames of this voice for `sink` into out."""
        if sink in self.done_sinks:
            return
        cur = self.cursors.get(sink)
        if cur is None:
            return
        n = len(out)
        k = min(n, self.length - cur)
        if k <= 0:
            self.done_sinks.add(sink)
            return
        src = self.data[cur:cur + k]
        if self.stopping:
            r = min(k, len(_STOP_RAMP))
            out[:r] += src[:r] * _STOP_RAMP[:r, None]
            self.done_sinks.add(sink)
            return
        out[:k] += src
        self.cursors[sink] = cur + k
        if cur + k >= self.length:
            self.done_sinks.add(sink)

    def finished(self, active_sinks: set[str]) -> bool:
        live = [s for s in self.cursors if s in active_sinks]
        return all(s in self.done_sinks for s in live)

    def position(self, active_sinks: set[str]) -> int:
        """Frames played (furthest active sink)."""
        vals = [c for s, c in self.cursors.items() if s in active_sinks]
        return max(vals) if vals else 0

    def progress(self, active_sinks: set[str]) -> float:
        return self.position(active_sinks) / self.length if self.length else 1.0
