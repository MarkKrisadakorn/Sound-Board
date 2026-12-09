import json

from soundboard.config import STOP_ALL_KEY, Config


def test_defaults_roundtrip(tmp_path):
    p = tmp_path / "sub" / "config.json"
    c = Config()
    c.folder = "D:\\เสียง\\บอร์ด"
    c.theme = "light"
    c.save(p)
    c2 = Config.load(p)
    assert c2.folder == c.folder
    assert c2.theme == "light"
    assert c2.routing["loopback_to_mic"] is False
    assert json.loads(p.read_text(encoding="utf-8"))["folder"] == c.folder


def test_missing_and_corrupt(tmp_path):
    assert Config.load(tmp_path / "nope.json").theme == "dark"
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert Config.load(bad).playback_mode == "multi"
    bad.write_text("[1,2]", encoding="utf-8")
    assert Config.load(bad).record_format == "wav"


def test_migrate_partial_and_wrong_types(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({
        "theme": "purple", "gains": {"sfx": 1, "monitor": "loud", "extra": 0.3},
        "routing": {"mix_mic": False}, "global_hotkeys": "yes", "window": {"w": 900},
        "unknown_key": 1,
    }), encoding="utf-8")
    c = Config.load(p)
    assert c.theme == "dark"
    assert c.gains["sfx"] == 1.0 and isinstance(c.gains["sfx"], float)
    assert c.gains["monitor"] == 0.45
    assert c.routing == {"sfx_to_mic": True, "mix_mic": False, "loopback_to_mic": False, "monitor_sfx": True}
    assert c.global_hotkeys is True
    assert c.window == {"w": 900, "h": 820}
    assert c.hotkeys[STOP_ALL_KEY] == "Esc"


def test_hotkeys():
    c = Config()
    names = [f"s{i}.wav" for i in range(14)]
    assert c.apply_default_hotkeys(names)
    assert c.hotkeys["s0.wav"] == "F1" and c.hotkeys["s11.wav"] == "F12"
    assert "s12.wav" not in c.hotkeys
    c.assign_hotkey("s12.wav", "F1")  # steals F1
    assert c.hotkeys["s12.wav"] == "F1" and c.hotkeys["s0.wav"] == ""
    assert not c.apply_default_hotkeys(names)  # explicit unbind is respected
    c.rename_hotkey("s12.wav", "new.wav")
    assert c.hotkeys["new.wav"] == "F1" and "s12.wav" not in c.hotkeys


def test_volumes(tmp_path):
    c = Config()
    assert c.volume("a.wav") == 1.0
    c.set_volume("a.wav", 1.5)
    c.set_volume("b.wav", 9.0)  # clamped to 200%
    c.set_volume("c.wav", 1.0)  # default is not stored
    assert c.volumes == {"a.wav": 1.5, "b.wav": 2.0}
    c.rename_hotkey("a.wav", "เสียงใหม่.wav")
    assert c.volume("เสียงใหม่.wav") == 1.5 and "a.wav" not in c.volumes
    c.forget_sound("b.wav")
    assert "b.wav" not in c.volumes
    p = tmp_path / "c.json"
    c.save(p)
    assert Config.load(p).volume("เสียงใหม่.wav") == 1.5
    p.write_text('{"volumes": {"x.wav": "loud", "y.wav": -1, "z.wav": 0.5, "t.wav": true}}', encoding="utf-8")
    assert Config.load(p).volumes == {"y.wav": 0.0, "z.wav": 0.5}
