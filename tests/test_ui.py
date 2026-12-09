"""UI behaviour tests on the offscreen Qt platform (no audio streams are opened)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtWidgets import QApplication, QMessageBox

from soundboard.audio.engine import AudioEngine, StreamStatus
from soundboard.audio.fileio import AudioCache
from soundboard.config import Config
from soundboard.hotkeys import parse, vk_to_name


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    from soundboard.ui import theme
    theme.load_fonts()
    theme.manager().apply("dark")
    return a


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SOUNDBOARD_CONFIG", str(tmp_path / "cfg.json"))
    folder = tmp_path / "sounds"
    folder.mkdir()
    t = np.arange(48000) / 48000
    x = (np.sin(2 * np.pi * 440 * t) * 0.5).astype(np.float32)
    sf.write(str(folder / "Airhorn.wav"), np.stack([x, x], 1), 48000)
    sf.write(str(folder / "ตบมือ.wav"), np.stack([x, x], 1), 48000)
    cfg = Config(folder=str(folder), first_run_done=True)
    cfg.global_hotkeys = False
    cfg.check_updates = False
    cache = AudioCache()
    engine = AudioEngine(cache)
    engine.status["monitor"] = StreamStatus("ok")
    from soundboard.ui.main_window import MainWindow
    w = MainWindow(cfg, engine, cache)
    yield w
    w._poll_timer.stop()
    w.watcher.stop()
    w.hotkeys.shutdown()
    w.tray.hide()
    w.deleteLater()


def test_pads_and_filter(window):
    assert set(window.pads) == {"Airhorn.wav", "ตบมือ.wav"}
    assert window.cfg.hotkeys["Airhorn.wav"] == "F1"
    window.search.setText("ตบ")
    assert window.grid._pads == [window.pads["ตบมือ.wav"]]
    window.search.setText("")
    assert len(window.grid._pads) == 2


def test_feedback_rule(window):
    assert window.cfg.routing["monitor_sfx"] is True
    window.routing_panel.switches["loopback_to_mic"].setChecked(True)
    assert window.cfg.routing["monitor_sfx"] is False
    assert window.engine.routing["monitor_sfx"] is False
    assert not window.routing_panel.switches["monitor_sfx"].isChecked()
    assert not window.routing_panel.banner.isHidden()
    window.routing_panel.switches["monitor_sfx"].setChecked(True)  # user may re-enable
    assert window.engine.routing["monitor_sfx"] is True
    window.routing_panel.switches["loopback_to_mic"].setChecked(False)
    assert window.routing_panel.banner.isHidden()


def test_play_and_poll(window):
    window.play("Airhorn.wav")
    window._poll()
    assert window.pads["Airhorn.wav"].property("playing") is True
    window.engine.stop_all()


def test_trim_save_new_and_overwrite(window, monkeypatch):
    from soundboard.ui.trim_dialog import TrimDialog
    item = window.item("Airhorn.wav")
    dlg = TrimDialog(item, window.engine, window.cache, window)
    dlg.start_edit.setText("0:00.25")
    dlg.end_edit.setText("0:00.75")
    dlg._on_time_edited()
    assert dlg.len_label.text() == "0.50 s"
    dlg.norm_cb.setChecked(True)
    dlg.save_new()
    out = item.path.with_name("Airhorn_trim.wav")
    assert dlg.saved_path == out and out.exists()
    d, sr = sf.read(str(out))
    assert sr == 48000 and abs(len(d) - 24000) <= 1
    assert abs(np.max(np.abs(d)) - 10 ** (-1 / 20)) < 0.01
    assert d[0, 0] == 0.0  # fade in

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dlg2 = TrimDialog(item, window.engine, window.cache, window)
    dlg2.wave.set_selection(0, 12000)
    dlg2.save_overwrite()
    assert sf.info(str(item.path)).frames == 12000
    backup = item.path.parent / ".soundboard_backup" / "Airhorn.wav"
    assert backup.exists() and sf.info(str(backup)).frames == 48000
    window.refresh()
    assert "Airhorn_trim.wav" in window.pads


def test_time_format():
    from soundboard.ui.trim_dialog import fmt_time, parse_time
    assert fmt_time(int(2.27 * 48000)) == "0:02.27"
    assert fmt_time(75 * 48000) == "1:15.00"
    assert parse_time("0:02.27") == pytest.approx(2.27)
    assert parse_time("1.5") == pytest.approx(1.5)
    assert parse_time("1:05,5") == pytest.approx(65.5)
    assert parse_time("abc") is None


def test_hotkey_parse(app):
    assert parse("F1") == (frozenset(), "F1")
    assert parse("Esc") == (frozenset(), "Esc")
    assert parse("Ctrl+Shift+a") == (frozenset({"Ctrl", "Shift"}), "A")
    assert parse("") is None
    assert vk_to_name(0x70) == ("F1", False)
    assert vk_to_name(0x41) == ("A", False)
    assert vk_to_name(0x61) == ("1", True)
    assert vk_to_name(0x1B) == ("Esc", False)


def test_volume_dialog_and_persist(window, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from soundboard.ui import volume_dialog
    item = window.item("Airhorn.wav")  # sine with peak 0.5
    dlg = volume_dialog.VolumeDialog(item, window.cfg.volume(item.file_name), window.engine, window)
    assert dlg.gain() == 1.0
    dlg.slider.setValue(150)
    assert dlg.gain() == 1.5 and "150%" in dlg.value.text()
    assert "แตก" not in dlg.hint.text()  # 0.5 * 1.5 stays below 0 dBFS
    dlg._auto()  # peak -> -1 dBFS: 0.891 / 0.5 = 178 %
    assert dlg.slider.value() == 178
    dlg.close()

    def fake_exec(self):
        self.slider.setValue(130)
        return QDialog.Accepted
    monkeypatch.setattr(volume_dialog.VolumeDialog, "exec", fake_exec)
    window.set_volume(item)
    assert window.cfg.volume("Airhorn.wav") == 1.3
    from soundboard.config import Config
    assert Config.load().volume("Airhorn.wav") == 1.3  # saved to disk
    pad = window.pads["Airhorn.wav"]
    assert pad.vol.text() == "130%" and not pad.vol.isHidden()
