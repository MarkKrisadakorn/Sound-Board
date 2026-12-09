import hashlib
import io
import threading

import pytest

from soundboard import updater


def test_versions():
    assert updater.parse_version("v1.2.10") == (1, 2, 10)
    assert updater.parse_version("1.0") == (1, 0)
    assert updater.parse_version("garbage") == ()
    assert updater.is_newer("v1.0.1", "1.0.0")
    assert updater.is_newer("1.1", "1.0.9")
    assert updater.is_newer("v1.10.0", "1.9.0")
    assert not updater.is_newer("v1.0.0", "1.0.0")
    assert not updater.is_newer("1.0", "1.0.0")
    assert not updater.is_newer("v0.9.9", "1.0.0")
    assert not updater.is_newer("nightly", "1.0.0")


def release(assets):
    return {"tag_name": "v1.2.0", "body": "- แก้บั๊ก", "html_url": "https://x/r", "assets": assets}


def test_parse_release_prefers_setup_and_finds_sha():
    info = updater.parse_release(release([
        {"name": "other.exe", "browser_download_url": "u0", "size": 1},
        {"name": "SoundBoard-Setup.exe", "browser_download_url": "u1", "size": 42},
        {"name": "SoundBoard-Setup.exe.sha256", "browser_download_url": "u2", "size": 80},
    ]))
    assert info.version == "1.2.0" and info.notes == "- แก้บั๊ก"
    assert info.asset_name == "SoundBoard-Setup.exe" and info.asset_url == "u1" and info.asset_size == 42
    assert info.sha256_url == "u2" and info.installable
    assert not updater.parse_release(release([])).installable


class FakeResp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@pytest.fixture
def fake_net(monkeypatch, tmp_path):
    payload = b"MZ" + b"x" * 600_000
    files = {"https://h/u1": payload, "https://h/u2": (hashlib.sha256(payload).hexdigest() + "  SoundBoard-Setup.exe").encode()}
    monkeypatch.setattr(updater, "download_dir", lambda: tmp_path)
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, timeout=0: FakeResp(files[req.full_url]))
    return files, payload


def info(size, sha=True):
    return updater.ReleaseInfo("1.2.0", "v1.2.0", "", "", "SoundBoard-Setup.exe", "https://h/u1", size, "https://h/u2" if sha else "")


def test_download_ok_with_progress(fake_net, tmp_path):
    files, payload = fake_net
    seen = []
    path = updater.download(info(len(payload)), lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == payload
    assert seen[-1] == (len(payload), len(payload))
    assert not list(tmp_path.glob("*.part"))


def test_download_bad_checksum(fake_net, tmp_path):
    files, payload = fake_net
    files["https://h/u2"] = b"0" * 64
    with pytest.raises(updater.UpdateError):
        updater.download(info(len(payload)))
    assert not list(tmp_path.iterdir())


def test_download_size_mismatch_and_cancel(fake_net, tmp_path):
    files, payload = fake_net
    with pytest.raises(updater.UpdateError):
        updater.download(info(len(payload) + 1, sha=False))
    ev = threading.Event()
    ev.set()
    with pytest.raises(updater.UpdateError, match="ยกเลิก"):
        updater.download(info(len(payload)), cancel=ev)
    assert not list(tmp_path.iterdir())


def test_fetch_latest_no_releases(monkeypatch):
    def raise404(req, timeout=0):
        raise updater.urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
    monkeypatch.setattr(updater.urllib.request, "urlopen", raise404)
    assert updater.fetch_latest() is None

    def offline(req, timeout=0):
        raise updater.urllib.error.URLError("no net")
    monkeypatch.setattr(updater.urllib.request, "urlopen", offline)
    with pytest.raises(updater.UpdateError):
        updater.fetch_latest()
