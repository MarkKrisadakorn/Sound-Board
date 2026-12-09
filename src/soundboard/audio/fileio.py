"""Decode / resample / cache audio files and write audio files."""
from __future__ import annotations

import os
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
import soundfile as sf

from .dsp import SAMPLE_RATE, to_stereo


def resample(data: np.ndarray, sr_in: int, sr_out: int = SAMPLE_RATE) -> np.ndarray:
    if sr_in == sr_out or len(data) == 0:
        return data
    import soxr

    return np.ascontiguousarray(soxr.resample(data, sr_in, sr_out, quality="HQ"), dtype=np.float32)


def load_audio(path: str | Path) -> np.ndarray:
    """Decode a whole file to float32 (N, 2) at 48 kHz."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    data = to_stereo(data)
    data = resample(data, int(sr), SAMPLE_RATE)
    return np.ascontiguousarray(data, dtype=np.float32)


class AudioCache:
    """Thread-safe LRU cache of decoded audio keyed by path + mtime + size."""

    def __init__(self, max_bytes: int = 500 * 1024 * 1024):
        self.max_bytes = max_bytes
        self._items: OrderedDict[tuple, np.ndarray] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    @staticmethod
    def _key(path: Path) -> tuple:
        st = path.stat()
        return (str(path.resolve()).casefold(), st.st_mtime_ns, st.st_size)

    def get(self, path: str | Path) -> np.ndarray:
        path = Path(path)
        key = self._key(path)
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        data = load_audio(path)
        data.setflags(write=False)
        with self._lock:
            if key not in self._items:
                self._items[key] = data
                self._bytes += data.nbytes
                while self._bytes > self.max_bytes and len(self._items) > 1:
                    _, old = self._items.popitem(last=False)
                    self._bytes -= old.nbytes
        return data

    def invalidate(self, path: str | Path) -> None:
        p = str(Path(path).resolve()).casefold()
        with self._lock:
            for key in [k for k in self._items if k[0] == p]:
                self._bytes -= self._items.pop(key).nbytes

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._bytes = 0


def encode_mp3(data: np.ndarray, sr: int = SAMPLE_RATE, kbps: int = 192) -> bytes:
    import lameenc

    pcm = (np.clip(to_stereo(data), -1.0, 1.0) * 32767.0).astype("<i2")
    enc = lameenc.Encoder()
    enc.set_bit_rate(kbps)
    enc.set_in_sample_rate(sr)
    enc.set_channels(2)
    enc.set_quality(2)
    return bytes(enc.encode(pcm.tobytes()) + enc.flush())


def _write(path: Path, data: np.ndarray, sr: int) -> None:
    ext = path.suffix.lower()
    if ext == ".mp3":
        path.write_bytes(encode_mp3(data, sr))
    elif ext == ".wav":
        sf.write(str(path), data, sr, subtype="PCM_16", format="WAV")
    elif ext == ".flac":
        sf.write(str(path), data, sr, subtype="PCM_16", format="FLAC")
    elif ext == ".ogg":
        sf.write(str(path), data, sr, subtype="VORBIS", format="OGG")
    else:
        raise ValueError(f"unsupported format: {ext}")


def save_audio(path: str | Path, data: np.ndarray, sr: int = SAMPLE_RATE) -> Path:
    """Write data atomically (temp file in same folder + os.replace). Format from extension."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".sb-", suffix=path.suffix, dir=str(path.parent))
    os.close(fd)
    tmp_path = Path(tmp)
    try:
        _write(tmp_path, data, sr)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return path
