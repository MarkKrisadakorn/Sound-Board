"""WASAPI loopback capture of an output device through PyAudioWPatch."""
from __future__ import annotations

import time
from typing import Callable

import numpy as np

from .dsp import SAMPLE_RATE


class LoopbackCapture:
    """Captures what is playing on `device_name` and calls on_block(float32 (N,2) @48k)
    from the PortAudio thread."""

    def __init__(self, device_name: str, on_block: Callable[[np.ndarray], None], blocksize: int = 480):
        self.device_name = device_name
        self.on_block = on_block
        self.blocksize = blocksize
        self._pa = None
        self._stream = None
        self._channels = 2
        self._resampler = None
        self._stereo = np.zeros((8192, 2), dtype=np.float32)
        self.last_callback = 0.0

    def start(self) -> None:
        import pyaudiowpatch as pyaudio

        self._pa = pyaudio.PyAudio()
        try:
            dev = None
            for d in self._pa.get_loopback_device_info_generator():
                if d["name"].startswith(self.device_name):
                    dev = d
                    break
            if dev is None:
                raise RuntimeError(f"ไม่พบ loopback ของ {self.device_name}")
            self._channels = max(1, int(dev["maxInputChannels"]))
            rate = int(dev["defaultSampleRate"])
            if rate != SAMPLE_RATE:
                import soxr

                self._resampler = soxr.ResampleStream(rate, SAMPLE_RATE, 2, dtype="float32")
            frames = max(64, int(self.blocksize * rate / SAMPLE_RATE))
            self.last_callback = time.monotonic()
            self._stream = self._pa.open(
                format=pyaudio.paFloat32, channels=self._channels, rate=rate, input=True,
                input_device_index=dev["index"], frames_per_buffer=frames,
                stream_callback=self._callback,
            )
        except Exception:
            self.stop()
            raise

    def _callback(self, in_data, frame_count, time_info, status):
        import pyaudiowpatch as pyaudio

        self.last_callback = time.monotonic()
        if in_data:
            raw = np.frombuffer(in_data, dtype=np.float32)
            ch = self._channels
            n = len(raw) // ch
            n = min(n, len(self._stereo))
            frames = raw[: n * ch].reshape(n, ch)
            st = self._stereo[:n]
            if ch == 1:
                st[:, 0] = frames[:, 0]
                st[:, 1] = frames[:, 0]
            else:
                st[:] = frames[:, :2]
            if self._resampler is not None:
                st = self._resampler.resample_chunk(st)
            if len(st):
                self.on_block(st)
        return (None, pyaudio.paContinue)

    @property
    def active(self) -> bool:
        try:
            return bool(self._stream and self._stream.is_active())
        except Exception:
            return False

    def stop(self) -> None:
        try:
            if self._stream is not None:
                self._stream.stop_stream()
                self._stream.close()
        except Exception:
            pass
        self._stream = None
        try:
            if self._pa is not None:
                self._pa.terminate()
        except Exception:
            pass
        self._pa = None
