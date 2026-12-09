import numpy as np
import soundfile as sf

from soundboard.audio.fileio import AudioCache, load_audio, save_audio
from soundboard.library import format_duration, scan_folder, unique_path


def write(path, seconds=0.5, sr=44100, ch=1):
    sf.write(str(path), np.zeros((int(sr * seconds), ch), np.float32), sr)


def test_scan(tmp_path):
    write(tmp_path / "b.wav")
    write(tmp_path / "A.WAV", 1.0)
    write(tmp_path / "เสียงหัวเราะ ไทย.flac", sr=48000, ch=2)
    write(tmp_path / "mic_2026-12-09_220400.wav")
    write(tmp_path / "loopback_2026-12-09_220400.wav")
    (tmp_path / "broken.mp3").write_bytes(b"not audio at all")
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    write(tmp_path / "sub" / "nested.wav")
    items = scan_folder(tmp_path)
    names = [i.file_name for i in items]
    assert names == ["A.WAV", "b.wav", "broken.mp3", "loopback_2026-12-09_220400.wav",
                     "mic_2026-12-09_220400.wav", "เสียงหัวเราะ ไทย.flac"]
    by = {i.file_name: i for i in items}
    assert abs(by["A.WAV"].duration - 1.0) < 1e-3
    assert by["broken.mp3"].error and not by["broken.mp3"].ok
    assert by["mic_2026-12-09_220400.wav"].kind == "mic"
    assert by["loopback_2026-12-09_220400.wav"].kind == "loop"
    assert by["b.wav"].kind == "file"
    assert by["เสียงหัวเราะ ไทย.flac"].channels == 2


def test_scan_missing_folder(tmp_path):
    assert scan_folder(tmp_path / "gone") == []


def test_scan_cache(tmp_path):
    write(tmp_path / "a.wav")
    cache = {}
    first = scan_folder(tmp_path, cache)
    assert scan_folder(tmp_path, cache)[0] is first[0]


def test_load_resamples_to_48k_stereo(tmp_path):
    p = tmp_path / "ไทย.wav"
    write(p, 1.0, 44100, 1)
    d = load_audio(p)
    assert d.shape[1] == 2 and abs(len(d) - 48000) <= 2 and d.dtype == np.float32


def test_save_formats_and_cache(tmp_path):
    data = np.random.default_rng(0).uniform(-0.5, 0.5, (4800, 2)).astype(np.float32)
    for ext in ("wav", "flac", "ogg", "mp3"):
        p = save_audio(tmp_path / f"out.{ext}", data)
        assert p.exists() and p.stat().st_size > 100
    assert not list(tmp_path.glob(".sb-*"))
    cache = AudioCache()
    a = cache.get(tmp_path / "out.wav")
    assert cache.get(tmp_path / "out.wav") is a
    assert len(a) == 4800


def test_helpers(tmp_path):
    assert format_duration(3.2) == "0:03"
    assert format_duration(75) == "1:15"
    p = tmp_path / "x_trim.wav"
    assert unique_path(p) == p
    p.write_bytes(b"")
    assert unique_path(p).name == "x_trim (2).wav"
