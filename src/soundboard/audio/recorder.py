"""Records blocks from an audio callback to a file via a writer thread."""
from __future__ import annotations

import datetime as _dt
import os
import queue
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

from .dsp import SAMPLE_RATE
from .fileio import encode_mp3

PREFIX = {"mic": "mic", "loop": "loopback"}


def recording_name(source: str, fmt: str, when: _dt.datetime | None = None) -> str:
    when = when or _dt.datetime.now()
    return f"{PREFIX[source]}_{when:%Y-%m-%d_%H%M%S}.{fmt}"


def recording_path(folder: str | Path, source: str, fmt: str) -> Path:
    folder = Path(folder)
    path = folder / recording_name(source, fmt)
    n = 2
    while path.exists():
        path = folder / f"{path.stem.split(' (')[0]} ({n}).{fmt}"
        n += 1
    return path


class Recorder:
    """push() is called from the audio callback (copies the block, never blocks);
    a writer thread appends to the file. stop() finalizes and returns the final path."""

    def __init__(self, path: str | Path, fmt: str = "wav", samplerate: int = SAMPLE_RATE):
        self.path = Path(path)
        self.fmt = fmt
        self.samplerate = samplerate
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self.frames = 0  # frames pushed (drives the on-screen timer)
        self.error: str = ""
        self._active = False
        # MP3 is written as a temporary WAV first and encoded when stopping.
        self._write_path = self.path.with_name(f".{self.path.stem}.rec.wav") if fmt == "mp3" else self.path

    @property
    def seconds(self) -> float:
        return self.frames / self.samplerate

    def start(self) -> None:
        if self.fmt == "ogg":
            sfh = sf.SoundFile(str(self._write_path), "w", self.samplerate, 2, subtype="VORBIS", format="OGG")
        else:
            sfh = sf.SoundFile(str(self._write_path), "w", self.samplerate, 2, subtype="PCM_16", format="WAV")
        self._active = True
        self._thread = threading.Thread(target=self._run, args=(sfh,), name="recorder", daemon=True)
        self._thread.start()

    def push(self, block: np.ndarray) -> None:
        if self._active:
            self._q.put(block.copy())
            self.frames += len(block)

    def _run(self, sfh: sf.SoundFile) -> None:
        try:
            while True:
                block = self._q.get()
                if block is None:
                    break
                sfh.write(np.clip(block, -1.0, 1.0))
        except Exception as exc:
            self.error = str(exc)
        finally:
            sfh.close()

    def stop(self) -> Path:
        if not self._active:
            return self.path
        self._active = False
        self._q.put(None)
        if self._thread:
            self._thread.join()
        if self.fmt == "mp3":
            try:
                data, sr = sf.read(str(self._write_path), dtype="float32", always_2d=True)
                tmp = self.path.with_name(f".{self.path.stem}.rec.mp3")
                tmp.write_bytes(encode_mp3(data, sr))
                os.replace(tmp, self.path)
            except Exception as exc:
                self.error = str(exc)
                # keep the WAV so nothing is lost
                fallback = self.path.with_suffix(".wav")
                os.replace(self._write_path, fallback)
                return fallback
            try:
                self._write_path.unlink()
            except OSError:
                pass
        return self.path
