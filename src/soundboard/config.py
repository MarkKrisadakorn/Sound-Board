"""Persistent user configuration stored at %APPDATA%\\SoundBoard\\config.json."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

CONFIG_VERSION = 1
STOP_ALL_KEY = "__stop_all__"


def default_config_path() -> Path:
    override = os.environ.get("SOUNDBOARD_CONFIG")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "SoundBoard" / "config.json"


def _default_devices() -> dict[str, str]:
    return {"mic": "", "headphones": "", "cable": ""}


def _default_routing() -> dict[str, bool]:
    return {"sfx_to_mic": True, "mix_mic": True, "loopback_to_mic": False, "monitor_sfx": True}


def _default_gains() -> dict[str, float]:
    return {"sfx": 0.72, "monitor": 0.45, "mic": 1.0, "loop": 0.8}


def _default_hotkeys() -> dict[str, str]:
    return {STOP_ALL_KEY: "Esc"}


def _default_window() -> dict[str, int]:
    return {"w": 1280, "h": 820}


@dataclass
class Config:
    folder: str = ""
    theme: str = "dark"
    devices: dict[str, str] = field(default_factory=_default_devices)
    routing: dict[str, bool] = field(default_factory=_default_routing)
    gains: dict[str, float] = field(default_factory=_default_gains)
    playback_mode: str = "multi"  # "multi" | "single"
    record_format: str = "wav"  # "wav" | "mp3" | "ogg"
    hotkeys: dict[str, str] = field(default_factory=_default_hotkeys)
    global_hotkeys: bool = True
    start_with_windows: bool = False
    minimize_to_tray: bool = True
    check_updates: bool = True
    window: dict[str, int] = field(default_factory=_default_window)
    first_run_done: bool = False
    version: int = CONFIG_VERSION

    # ---- persistence -------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        """Build a config from (possibly old / partial / corrupt) data, filling defaults."""
        cfg = cls()
        if not isinstance(data, dict):
            return cfg
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            default = getattr(cfg, f.name)
            if isinstance(default, dict):
                if isinstance(value, dict):
                    merged = dict(default)
                    for k, v in value.items():
                        # keep the default's type for known keys
                        if k in default and default[k] is not None and not isinstance(v, type(default[k])):
                            if isinstance(default[k], float) and isinstance(v, int) and not isinstance(v, bool):
                                v = float(v)
                            else:
                                continue
                        merged[str(k)] = v
                    setattr(cfg, f.name, merged)
            elif isinstance(default, bool):
                if isinstance(value, bool):
                    setattr(cfg, f.name, value)
            elif isinstance(default, int):
                if isinstance(value, int) and not isinstance(value, bool):
                    setattr(cfg, f.name, value)
            elif isinstance(default, str):
                if isinstance(value, str):
                    setattr(cfg, f.name, value)
        cfg._sanitize()
        cfg.version = CONFIG_VERSION
        return cfg

    def _sanitize(self) -> None:
        if self.theme not in ("dark", "light"):
            self.theme = "dark"
        if self.playback_mode not in ("multi", "single"):
            self.playback_mode = "multi"
        if self.record_format not in ("wav", "mp3", "ogg"):
            self.record_format = "wav"
        for k in list(self.gains):
            self.gains[k] = float(min(max(self.gains[k], 0.0), 2.0))
        if STOP_ALL_KEY not in self.hotkeys:
            self.hotkeys[STOP_ALL_KEY] = "Esc"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = Path(path) if path else default_config_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        return cls.from_dict(data)

    def save(self, path: Path | None = None) -> None:
        path = Path(path) if path else default_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ---- hotkey helpers ----------------------------------------------
    def rename_hotkey(self, old_name: str, new_name: str) -> None:
        if old_name in self.hotkeys:
            self.hotkeys[new_name] = self.hotkeys.pop(old_name)

    def assign_hotkey(self, file_name: str, key: str) -> None:
        """Bind key to file_name. An empty key marks the file as explicitly unbound
        (so default F-key assignment will not re-bind it). A key has one target only."""
        for k, v in list(self.hotkeys.items()):
            if k != file_name and key and v == key:
                self.hotkeys[k] = ""
        self.hotkeys[file_name] = key

    def apply_default_hotkeys(self, file_names: list[str]) -> bool:
        """Give F1..F12 to the first files that have no entry yet. Returns True if changed."""
        used = {v for v in self.hotkeys.values() if v}
        free = [f"F{i}" for i in range(1, 13) if f"F{i}" not in used]
        changed = False
        for name in file_names[:12]:
            if not free:
                break
            if name not in self.hotkeys:
                self.hotkeys[name] = free.pop(0)
                changed = True
        return changed
