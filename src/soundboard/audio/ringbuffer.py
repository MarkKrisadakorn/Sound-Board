"""Fixed-size frame ring buffer for passing audio between streams with different clocks.

Single producer / single consumer. Storage is preallocated; read/write do not allocate
numpy arrays (only cheap slice views). On overflow the oldest frames are dropped so
latency stays bounded; on underflow the reader is padded with silence.
"""
from __future__ import annotations

import threading

import numpy as np


class RingBuffer:
    def __init__(self, capacity: int, channels: int = 2, dtype=np.float32):
        if capacity <= 0:
            raise ValueError("capacity must be > 0")
        self.capacity = int(capacity)
        self.channels = int(channels)
        self._buf = np.zeros((self.capacity, self.channels), dtype=dtype)
        self._read = 0  # index of oldest frame
        self._count = 0  # frames stored
        self._lock = threading.Lock()
        self.overflows = 0  # frames dropped because the buffer was full
        self.underflows = 0  # frames padded with silence

    @property
    def available(self) -> int:
        return self._count

    def clear(self) -> None:
        with self._lock:
            self._read = 0
            self._count = 0

    def write(self, data: np.ndarray) -> int:
        """Append frames. Returns the number of old frames dropped to make room."""
        n = len(data)
        if n == 0:
            return 0
        with self._lock:
            cap = self.capacity
            dropped = 0
            if n >= cap:
                # only the newest `cap` frames survive
                dropped = self._count + (n - cap)
                data = data[n - cap:]
                n = cap
                self._read = 0
                self._count = 0
            elif self._count + n > cap:
                dropped = self._count + n - cap
                self._read = (self._read + dropped) % cap
                self._count -= dropped
            w = (self._read + self._count) % cap
            first = min(n, cap - w)
            self._buf[w:w + first] = data[:first]
            if first < n:
                self._buf[:n - first] = data[first:]
            self._count += n
            self.overflows += dropped
            return dropped

    def read_into(self, out: np.ndarray) -> int:
        """Fill out with the oldest frames; pads with zeros. Returns frames actually read."""
        n = len(out)
        with self._lock:
            k = min(n, self._count)
            if k:
                cap = self.capacity
                first = min(k, cap - self._read)
                out[:first] = self._buf[self._read:self._read + first]
                if first < k:
                    out[first:k] = self._buf[:k - first]
                self._read = (self._read + k) % cap
                self._count -= k
            if k < n:
                out[k:] = 0
                self.underflows += n - k
            return k

    def discard(self, n: int) -> int:
        """Drop up to n oldest frames. Returns frames dropped."""
        with self._lock:
            k = min(max(n, 0), self._count)
            self._read = (self._read + k) % self.capacity
            self._count -= k
            return k

    def trim_to(self, target: int) -> int:
        """If more than target frames are buffered, drop the oldest down to target
        (clock-drift correction for a faster producer)."""
        with self._lock:
            extra = self._count - max(target, 0)
            if extra <= 0:
                return 0
            self._read = (self._read + extra) % self.capacity
            self._count -= extra
            return extra
