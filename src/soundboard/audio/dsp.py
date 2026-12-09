"""Pure numpy DSP helpers (trim, fades, normalize, waveform peaks, limiter)."""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 48000
CHANNELS = 2


def to_stereo(data: np.ndarray) -> np.ndarray:
    """Return float32 (N, 2). Mono is duplicated; >2 channels keep the first two."""
    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 1:
        data = data[:, None]
    if data.shape[1] == 1:
        return np.repeat(data, 2, axis=1)
    if data.shape[1] > 2:
        return np.ascontiguousarray(data[:, :2])
    return data


def seconds_to_frames(seconds: float, sr: int = SAMPLE_RATE) -> int:
    return int(round(max(0.0, seconds) * sr))


def trim(data: np.ndarray, start_s: float, end_s: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Copy of data between start_s and end_s (clamped, order-independent)."""
    n = len(data)
    a = min(seconds_to_frames(start_s, sr), n)
    b = min(seconds_to_frames(end_s, sr), n)
    if b < a:
        a, b = b, a
    return data[a:b].copy()


def fade_in(data: np.ndarray, ms: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Linear fade-in applied in place; returns data."""
    n = min(len(data), int(sr * max(ms, 0) / 1000))
    if n > 0:
        ramp = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
        data[:n] *= ramp[:, None] if data.ndim == 2 else ramp
    return data


def fade_out(data: np.ndarray, ms: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Linear fade-out applied in place (last sample reaches 0); returns data."""
    n = min(len(data), int(sr * max(ms, 0) / 1000))
    if n > 0:
        ramp = np.linspace(1.0, 0.0, n, endpoint=True, dtype=np.float32)
        data[-n:] *= ramp[:, None] if data.ndim == 2 else ramp
    return data


def db_to_gain(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def normalize(data: np.ndarray, peak_db: float = -1.0) -> np.ndarray:
    """Scale in place so the absolute peak equals peak_db dBFS. Silence is untouched."""
    if len(data) == 0:
        return data
    peak = float(np.max(np.abs(data)))
    if peak > 1e-9:
        data *= np.float32(db_to_gain(peak_db) / peak)
    return data


def peaks(data: np.ndarray, bins: int) -> tuple[np.ndarray, np.ndarray]:
    """Per-bin (min, max) of the channel-mixed signal, for drawing a waveform.

    Returns two float32 arrays of length `bins` (zeros for empty input).
    """
    bins = max(int(bins), 1)
    mins = np.zeros(bins, dtype=np.float32)
    maxs = np.zeros(bins, dtype=np.float32)
    n = len(data)
    if n == 0:
        return mins, maxs
    mono = data.mean(axis=1) if data.ndim == 2 else data
    starts = np.minimum(np.linspace(0, n, bins + 1)[:-1].astype(np.int64), n - 1)
    mins[:] = np.minimum.reduceat(mono, starts)
    maxs[:] = np.maximum.reduceat(mono, starts)
    return mins, maxs


KNEE = 0.8


def soft_clip(buf: np.ndarray, s1: np.ndarray | None = None, s2: np.ndarray | None = None) -> np.ndarray:
    """In-place limiter: identity for |x| <= 0.8, tanh knee above, output stays < 1.0.

    s1/s2 are optional preallocated scratch arrays of buf's shape (audio callbacks pass
    them so nothing is allocated).
    """
    if s1 is None:
        s1 = np.empty_like(buf)
    if s2 is None:
        s2 = np.empty_like(buf)
    width = 1.0 - KNEE
    np.abs(buf, out=s1)
    np.subtract(s1, KNEE, out=s1)
    np.maximum(s1, 0.0, out=s1)  # excess over the knee
    np.multiply(s1, 1.0 / width, out=s2)
    np.tanh(s2, out=s2)
    np.multiply(s2, width, out=s2)  # compressed excess
    np.subtract(s1, s2, out=s1)  # amount to remove (>= 0)
    np.sign(buf, out=s2)
    np.multiply(s1, s2, out=s1)
    np.subtract(buf, s1, out=buf)
    return buf


def make_tone(freq: float = 880.0, seconds: float = 0.6, sr: int = SAMPLE_RATE, level: float = 0.4) -> np.ndarray:
    """Short stereo sine beep with fades, for the "test virtual mic" button."""
    t = np.arange(int(sr * seconds), dtype=np.float32) / sr
    mono = (np.sin(2 * np.pi * freq * t) * level).astype(np.float32)
    data = to_stereo(mono).copy()
    fade_in(data, 20, sr)
    fade_out(data, 80, sr)
    return data
