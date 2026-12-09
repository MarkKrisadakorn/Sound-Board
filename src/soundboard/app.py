"""Application bootstrap: QApplication, config, theme, engine, main window."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from .audio import devices as devmod
from .audio.engine import AudioEngine
from .audio.fileio import AudioCache
from .config import Config
from .ui import theme
from .ui.main_window import MainWindow

INSTANCE_KEY = "SoundBoard-single-instance"


def _already_running() -> bool:
    """If another instance runs, ask it to show its window and return True."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def _first_run(win: MainWindow, cfg: Config, engine: AudioEngine) -> None:
    if cfg.first_run_done:
        return
    cfg.first_run_done = True
    cfg.save()
    if engine.status["cable"].state == "ok":
        return
    box = QMessageBox(win)
    box.setWindowTitle("ยังไม่พบไมค์เสมือน (VB-CABLE)")
    box.setText(
        "SoundBoard ส่งเสียงเข้าแอปอื่น (Discord / Zoom / OBS / เกม) ผ่าน VB-CABLE ซึ่งต้องติดตั้งแยก (ฟรี)\n\n"
        "1. ดาวน์โหลดและติดตั้ง VB-CABLE แล้วรีสตาร์ทเครื่อง\n"
        "2. ในแอปปลายทาง เลือกไมค์เป็น “CABLE Output”\n\n"
        "ระหว่างนี้ยังเล่นซาวด์ออกหูฟังและอัดเสียงได้ตามปกติ"
    )
    dl = box.addButton("เปิดหน้าดาวน์โหลด VB-CABLE", QMessageBox.AcceptRole)
    box.addButton("ไว้ทีหลัง", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is dl:
        QDesktopServices.openUrl(QUrl(devmod.VB_CABLE_URL))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("SoundBoard")
    app.setOrganizationName("SoundBoard")
    app.setQuitOnLastWindowClosed(False)  # the tray keeps us alive

    if _already_running():
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)
    server.listen(INSTANCE_KEY)

    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SoundBoard.App")
    except Exception:
        pass

    theme.load_fonts()
    app.setFont(QFont(theme.tokens()["fonts"]["ui"], 10))
    cfg = Config.load()
    tm = theme.manager()
    tm.apply(cfg.theme)

    cache = AudioCache()
    engine = AudioEngine(cache)
    engine.routing.update(cfg.routing)
    engine.gains.update(cfg.gains)
    engine.single_mode = cfg.playback_mode == "single"
    engine.start(cfg.devices)

    win = MainWindow(cfg, engine, cache)

    def on_new_connection():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(win.show_normal)
            win.show_normal()

    server.newConnection.connect(on_new_connection)

    selftest = os.environ.get("SOUNDBOARD_SELFTEST")
    if selftest:  # used by build checks: dump status as JSON and quit
        def dump():
            import json

            from PySide6.QtGui import QFontDatabase

            report = {
                "frozen": bool(getattr(sys, "frozen", False)),
                "pads": sorted(win.pads),
                "broken": sorted(n for n, p in win.pads.items() if not p.item.ok),
                "status": {k: [v.state, v.device, v.message] for k, v in engine.status.items()},
                "fonts": [f for f in theme.tokens()["fonts"].values() if f in QFontDatabase.families()],
                "theme_tokens": "dark" in theme.tokens(),
            }
            try:
                for i in win.items:
                    if i.ok:
                        cache.get(i.path)
                report["decode"] = "ok"
            except Exception as exc:
                report["decode"] = repr(exc)
            try:
                from . import updater

                rel = updater.fetch_latest()
                report["update_check"] = rel.version if rel else "no releases"
            except Exception as exc:
                report["update_check"] = repr(exc)
            with open(selftest, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=1)
            win.quit()

        QTimer.singleShot(2500, dump)

    if "--minimized" not in argv:
        win.show()
        _first_run(win, cfg, engine)
    rc = app.exec()
    server.close()
    return rc
