"""Locate bundled files both from source and inside a PyInstaller build."""
from __future__ import annotations

import sys
from pathlib import Path


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def asset(*parts: str) -> Path:
    return base_dir().joinpath("assets", *parts)


def theme_json() -> Path:
    return base_dir() / "design" / "theme.json"
