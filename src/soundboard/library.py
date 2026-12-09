"""Sound folder scanning and watching."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import soundfile as sf

AUDIO_EXTS = (".wav", ".mp3", ".ogg", ".flac")


@dataclass
class SoundItem:
    path: Path
    duration: float = 0.0  # seconds
    samplerate: int = 0
    channels: int = 0
    error: str = ""

    @property
    def file_name(self) -> str:
        return self.path.name

    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def ext(self) -> str:
        return self.path.suffix.lower()

    @property
    def kind(self) -> str:
        """'mic' / 'loop' for files produced by the recorder, else 'file'."""
        stem = self.path.stem.lower()
        if stem.startswith("mic_"):
            return "mic"
        if stem.startswith("loopback_"):
            return "loop"
        return "file"

    @property
    def ok(self) -> bool:
        return not self.error


def is_audio_file(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTS and not path.name.startswith(".")


def probe(path: Path) -> SoundItem:
    item = SoundItem(path=path)
    try:
        info = sf.info(str(path))
        item.samplerate = int(info.samplerate)
        item.channels = int(info.channels)
        if info.frames > 0 and info.samplerate > 0:
            item.duration = info.frames / info.samplerate
        else:
            item.duration = float(info.duration or 0.0)
    except Exception as exc:  # corrupt / unsupported file
        item.error = str(exc) or exc.__class__.__name__
    return item


def scan_folder(folder: str | Path, cache: dict | None = None) -> list[SoundItem]:
    """Return audio files at the top level of folder, sorted by name (case-insensitive).

    cache maps path -> (mtime, size, SoundItem) and is reused/updated to avoid re-probing.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return []
    items: list[SoundItem] = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    for p in entries:
        try:
            if not p.is_file() or not is_audio_file(p):
                continue
            st = p.stat()
        except OSError:
            continue
        key = str(p)
        if cache is not None and key in cache and cache[key][:2] == (st.st_mtime, st.st_size):
            items.append(cache[key][2])
            continue
        item = probe(p)
        if cache is not None:
            cache[key] = (st.st_mtime, st.st_size, item)
        items.append(item)
    items.sort(key=lambda i: i.file_name.casefold())
    return items


def format_duration(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}:{s:02d}"


def unique_path(path: Path) -> Path:
    """path, or path with ' (2)', ' (3)'… appended to the stem if it exists."""
    if not path.exists():
        return path
    n = 2
    while True:
        cand = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not cand.exists():
            return cand
        n += 1


class FolderWatcher:
    """Calls on_change() (from a background thread) when audio files in folder change."""

    def __init__(self, on_change: Callable[[], None]):
        self._on_change = on_change
        self._observer = None
        self._lock = threading.Lock()

    def watch(self, folder: str | Path | None) -> None:
        self.stop()
        if not folder or not Path(folder).is_dir():
            return
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        cb = self._on_change

        class Handler(FileSystemEventHandler):
            def on_any_event(self, event):
                if event.is_directory and event.event_type not in ("deleted", "moved"):
                    return
                paths = [getattr(event, "src_path", ""), getattr(event, "dest_path", "")]
                if event.event_type in ("deleted", "moved") or any(
                    str(p).lower().endswith(AUDIO_EXTS) for p in paths if p
                ):
                    cb()

        with self._lock:
            obs = Observer()
            obs.schedule(Handler(), str(folder), recursive=False)
            obs.daemon = True
            try:
                obs.start()
            except Exception:
                return
            self._observer = obs

    def stop(self) -> None:
        with self._lock:
            if self._observer is not None:
                try:
                    self._observer.stop()
                    self._observer.join(timeout=2)
                except Exception:
                    pass
                self._observer = None
