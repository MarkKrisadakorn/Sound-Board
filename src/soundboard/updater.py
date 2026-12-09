"""Update check / download / install via GitHub Releases (no Qt here, so it is testable).

A release is "newer" when its tag (e.g. "v1.2.0") is greater than __version__. The
installer asset is the .exe whose name contains "Setup"; if the release also has
"<asset>.sha256", the download is verified against it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "MarkKrisadakorn/Sound-Board"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
USER_AGENT = "SoundBoard-Updater"


class UpdateError(Exception):
    pass


@dataclass
class ReleaseInfo:
    version: str  # normalized, without leading "v"
    tag: str
    notes: str
    page_url: str
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0
    sha256_url: str = ""

    @property
    def installable(self) -> bool:
        return bool(self.asset_url)


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.10' -> (1, 2, 10); ignores suffixes like '-beta'. Unparseable -> ()."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def is_newer(remote: str, local: str = __version__) -> bool:
    r, l_ = parse_version(remote), parse_version(local)
    if not r:
        return False
    n = max(len(r), len(l_))
    return r + (0,) * (n - len(r)) > l_ + (0,) * (n - len(l_))


def parse_release(data: dict) -> ReleaseInfo:
    tag = str(data.get("tag_name") or "")
    info = ReleaseInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        notes=str(data.get("body") or "").strip(),
        page_url=str(data.get("html_url") or RELEASES_PAGE),
    )
    assets = data.get("assets") or []
    exe = [a for a in assets if str(a.get("name", "")).lower().endswith(".exe")]
    exe.sort(key=lambda a: "setup" not in str(a.get("name", "")).lower())  # prefer *Setup*.exe
    if exe:
        a = exe[0]
        info.asset_name = str(a["name"])
        info.asset_url = str(a.get("browser_download_url") or "")
        info.asset_size = int(a.get("size") or 0)
        sha = next((x for x in assets if str(x.get("name", "")).lower() == info.asset_name.lower() + ".sha256"), None)
        if sha:
            info.sha256_url = str(sha.get("browser_download_url") or "")
    return info


def _request(url: str, accept: str = "application/octet-stream") -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})


def fetch_latest(timeout: float = 10.0) -> ReleaseInfo | None:
    """Latest published release, or None if the repository has no releases yet."""
    try:
        with urllib.request.urlopen(_request(API_LATEST, "application/vnd.github+json"), timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        if exc.code == 403:
            raise UpdateError("GitHub จำกัดจำนวนครั้งการตรวจ ลองใหม่ภายหลัง") from exc
        raise UpdateError(f"เซิร์ฟเวอร์ตอบกลับผิดพลาด ({exc.code})") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("เชื่อมต่ออินเทอร์เน็ตไม่ได้") from exc
    except ValueError as exc:
        raise UpdateError("ข้อมูลอัพเดทไม่ถูกต้อง") from exc
    return parse_release(data)


def download_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "SoundBoard-Update"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download(info: ReleaseInfo, progress: Callable[[int, int], None] | None = None,
             cancel: threading.Event | None = None, timeout: float = 30.0) -> Path:
    """Download the installer (verifying size and optional SHA-256). Returns its path."""
    if not info.installable:
        raise UpdateError("รุ่นนี้ไม่มีไฟล์ติดตั้ง")
    dest = download_dir() / info.asset_name
    part = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(_request(info.asset_url), timeout=timeout) as r, open(part, "wb") as fh:
            total = int(r.headers.get("Content-Length") or info.asset_size or 0)
            done = 0
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("ยกเลิกแล้ว")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if info.asset_size and done != info.asset_size:
            raise UpdateError("ดาวน์โหลดไม่ครบ ลองใหม่อีกครั้ง")
        if info.sha256_url:
            with urllib.request.urlopen(_request(info.sha256_url), timeout=timeout) as r:
                expected = r.read().decode("utf-8", "replace").split()[0].strip().lower()
            if expected != h.hexdigest():
                raise UpdateError("ไฟล์ติดตั้งไม่ตรงกับ checksum — ยกเลิกการติดตั้ง")
        os.replace(part, dest)
    except UpdateError:
        _unlink(part)
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        _unlink(part)
        raise UpdateError(f"ดาวน์โหลดไม่สำเร็จ: {exc}") from exc
    return dest


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass


def can_self_update() -> bool:
    """Only the installed (PyInstaller) build can replace itself with the installer."""
    return bool(getattr(sys, "frozen", False))


def launch_installer(path: Path) -> None:
    """Start the Inno Setup installer silently (it shows a progress window, closes the
    running app if needed and relaunches it when done). Caller must quit right after."""
    subprocess.Popen(
        [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
        close_fds=True,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
