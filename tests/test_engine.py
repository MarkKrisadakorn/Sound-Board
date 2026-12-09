"""Engine mixing tests without audio hardware (callbacks invoked directly)."""
import numpy as np

from soundboard.audio.engine import AudioEngine, StreamStatus
from soundboard.audio.recorder import Recorder, recording_name
from soundboard.audio.voice import KIND_PAD, SINK_CABLE, SINK_MONITOR, Voice


def make_engine():
    e = AudioEngine()
    e.status["cable"] = StreamStatus("ok")
    e.status["monitor"] = StreamStatus("ok")
    return e


def test_voice_cursors_independent():
    v = Voice("a", np.ones((1000, 2), np.float32))
    out = np.zeros((600, 2), np.float32)
    v.mix(SINK_CABLE, out)
    assert v.cursors[SINK_CABLE] == 600 and v.cursors[SINK_MONITOR] == 0
    assert not v.finished({SINK_CABLE, SINK_MONITOR})
    v.mix(SINK_CABLE, np.zeros((600, 2), np.float32))
    assert v.finished({SINK_CABLE})
    assert not v.finished({SINK_CABLE, SINK_MONITOR})
    assert v.finished(set())


def test_mix_gains_and_routing():
    e = make_engine()
    e.gains.update(sfx=0.5, monitor=0.25)
    e._add(Voice("a", np.full((4800, 2), 0.4, np.float32), KIND_PAD))
    out = np.zeros((480, 2), np.float32)
    e._cable_cb(out, 480, None, None)
    assert np.allclose(out, 0.2)
    e._monitor_cb(out, 480, None, None)
    assert np.allclose(out, 0.1)
    e.routing["sfx_to_mic"] = False
    e.routing["monitor_sfx"] = False
    e._cable_cb(out, 480, None, None)
    assert not out.any()
    e._monitor_cb(out, 480, None, None)
    assert not out.any()


def test_play_toggle_single_mode_and_poll(tmp_path):
    import soundfile as sf
    p = tmp_path / "a.wav"
    q = tmp_path / "b.wav"
    sf.write(str(p), np.zeros((48000, 2), np.float32), 48000)
    sf.write(str(q), np.zeros((48000, 2), np.float32), 48000)
    e = make_engine()
    e.play("a", p)
    e.play("b", q)
    assert set(e.poll().playing) == {"a", "b"}
    e.play("a", p)  # pressing a playing pad stops it
    assert set(e.poll().playing) == {"b"}
    e.single_mode = True
    e.play("a", p)
    assert set(e.poll().playing) == {"a"}
    e.stop_all()
    out = np.zeros((480, 2), np.float32)
    e._cable_cb(out, 480, None, None)
    e._monitor_cb(out, 480, None, None)
    assert e.poll().playing == {}


def test_mic_passthrough_and_drift():
    e = make_engine()
    e._mic = object()  # pretend the mic stream is open
    e._mic_channels = 1
    e._mic_cb(np.full((480, 1), 0.3, np.float32), 480, None, None)
    out = np.zeros((480, 2), np.float32)
    e._cable_cb(out, 480, None, None)
    assert np.allclose(out, 0.3)
    for _ in range(10):  # producer far ahead -> trimmed
        e._mic_cb(np.full((480, 1), 0.1, np.float32), 480, None, None)
    e._cable_cb(out, 480, None, None)
    assert e.mic_ring.available <= 2 * 480


def test_recorder(tmp_path):
    import soundfile as sf
    assert recording_name("loop", "wav").startswith("loopback_")
    for fmt in ("wav", "ogg", "mp3"):
        r = Recorder(tmp_path / f"r.{fmt}", fmt)
        r.start()
        for _ in range(50):
            r.push(np.full((480, 2), 0.2, np.float32))
        path = r.stop()
        assert path.exists() and not r.error
        assert abs(r.seconds - 0.5) < 1e-6
        if fmt != "mp3":
            assert abs(sf.info(str(path)).duration - 0.5) < 0.05
    assert not list(tmp_path.glob(".*"))


def test_per_sound_gain(tmp_path):
    import soundfile as sf
    p = tmp_path / "a.wav"
    sf.write(str(p), np.full((4800, 2), 0.25, np.float32), 48000)
    e = make_engine()
    e.gains.update(sfx=1.0)
    e.play("a", p, gain=1.6)
    out = np.zeros((480, 2), np.float32)
    e._cable_cb(out, 480, None, None)
    assert np.allclose(out, 0.4)
    assert np.allclose(e.cache.get(p)[:10], 0.25)  # cached audio is not modified
