from __future__ import annotations

import os
import shutil
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QKeySequenceEdit, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from ..audio import devices as devmod
from ..audio.engine import AudioEngine, EngineState
from ..audio.fileio import AudioCache
from ..config import STOP_ALL_KEY, Config
from ..hotkeys import HotkeyManager
from ..library import AUDIO_EXTS, FolderWatcher, SoundItem, scan_folder, unique_path
from . import theme
from .widgets.record_panel import RecordPanel
from .widgets.routing_panel import RoutingPanel
from .widgets.sound_pad import PAD_MIN_W, SoundPad

GAP = 12


class PadGrid(QWidget):
    """Auto-fill grid: as many columns of ≥190 px cards as fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("GridHost")
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 4, 0)
        self._grid.setSpacing(GAP)
        self._grid.setAlignment(Qt.AlignTop)
        self._pads: list[QWidget] = []
        self._cols = 0
        self.empty = QLabel(objectName="EmptyHint")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setMinimumHeight(220)

    def set_pads(self, pads: list[QWidget]) -> None:
        self._pads = pads
        self._cols = 0
        self._relayout()

    def _relayout(self) -> None:
        avail = max(self.width() - 4, PAD_MIN_W)
        cols = max(1, (avail + GAP) // (PAD_MIN_W + GAP))
        while self._grid.count():
            self._grid.takeAt(0)  # widgets stay children of the grid host
        for c in range(max(self._cols, cols) + 1):
            self._grid.setColumnStretch(c, 0)
        self._cols = cols
        if not self._pads:
            self._grid.addWidget(self.empty, 0, 0, 1, cols)
            self.empty.show()
        else:
            self.empty.hide()
            for i, p in enumerate(self._pads):
                self._grid.addWidget(p, i // cols, i % cols)
                p.show()
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        avail = max(self.width() - 4, PAD_MIN_W)
        if max(1, (avail + GAP) // (PAD_MIN_W + GAP)) != self._cols:
            self._relayout()


class HotkeyDialog(QDialog):
    def __init__(self, name: str, current: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ตั้งปุ่มลัด")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)
        lay.addWidget(QLabel(f"กดปุ่มลัดสำหรับ <b>{name}</b> (เช่น F1, Ctrl+1)"))
        self.edit = QKeySequenceEdit(QKeySequence(current))
        self.edit.setMaximumSequenceLength(1)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        clear = QPushButton("ล้างปุ่มลัด", objectName="Ghost")
        clear.clicked.connect(self.edit.clear)
        row.addWidget(clear)
        row.addStretch(1)
        bb = QDialogButtonBox()
        ok = bb.addButton("ตกลง", QDialogButtonBox.AcceptRole)
        ok.setObjectName("Primary")
        cancel = bb.addButton("ยกเลิก", QDialogButtonBox.RejectRole)
        cancel.setObjectName("Ghost")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        lay.addLayout(row)

    def key(self) -> str:
        return self.edit.keySequence().toString(QKeySequence.PortableText)


class MainWindow(QMainWindow):
    folder_changed = Signal()

    def __init__(self, cfg: Config, engine: AudioEngine, cache: AudioCache):
        super().__init__()
        self.cfg = cfg
        self.engine = engine
        self.cache = cache
        self.items: list[SoundItem] = []
        self.pads: dict[str, SoundPad] = {}
        self._probe_cache: dict = {}
        self._quitting = False
        self._tray_hint_shown = False
        self._last_state = EngineState()
        self._trim_dialog = None

        self.setWindowTitle("SoundBoard")
        self.setWindowIcon(QIcon(str(_app_icon_path())))
        self.resize(cfg.window.get("w", 1280), cfg.window.get("h", 820))
        self.setMinimumSize(900, 600)
        self.setAcceptDrops(True)

        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._build_header())
        v.addWidget(self._build_body(), 1)
        v.addWidget(self._build_footer())

        self.hotkeys = HotkeyManager(self)
        self.hotkeys.triggered.connect(self._on_hotkey)

        self.watcher = FolderWatcher(self.folder_changed.emit)
        self._rescan_timer = QTimer(self, singleShot=True, interval=400)
        self._rescan_timer.timeout.connect(self.refresh)
        self.folder_changed.connect(self._rescan_timer.start)

        self._poll_timer = QTimer(self, interval=33)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()
        self._hint_timer = QTimer(self, interval=1000)
        self._hint_timer.timeout.connect(lambda: self.record_panel.update_hint(self.cfg.record_format))
        self._hint_timer.start()
        self.record_panel.update_hint(cfg.record_format)

        from .update_dialog import UpdateChecker

        self._update_info = None  # newer ReleaseInfo found by the background check
        self.update_checker = UpdateChecker(self)
        self.update_checker.finished.connect(self._on_update_checked)
        if cfg.check_updates:
            QTimer.singleShot(5000, self.update_checker.start)

        self._setup_tray()
        theme.manager().changed.connect(self._on_theme_changed)
        self._on_theme_changed()
        self.set_folder(cfg.folder, save=False)
        self.routing_panel.show_feedback_banner(cfg.routing.get("loopback_to_mic", False))

    # ================================================================ build
    def _build_header(self) -> QWidget:
        m = theme.manager()
        h = QFrame(objectName="Header")
        h.setFixedHeight(68)
        lay = QHBoxLayout(h)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(12)

        self.logo = QLabel(objectName="Logo")
        self.logo.setFixedSize(34, 34)
        self.logo.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.logo)
        title = QLabel("SoundBoard", objectName="AppTitle")
        lay.addWidget(title)
        lay.addSpacing(8)

        box = QFrame(objectName="FolderBox")
        box.setFixedHeight(40)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(12, 0, 6, 0)
        bl.setSpacing(8)
        self.folder_icon = QLabel()
        bl.addWidget(self.folder_icon)
        bl.addWidget(QLabel("โฟลเดอร์:", objectName="Muted"))
        self.folder_label = QLabel(objectName="FolderPath")
        self.folder_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bl.addWidget(self.folder_label, 1)
        change = QPushButton("เปลี่ยนโฟลเดอร์…", objectName="SmallButton")
        change.setCursor(Qt.PointingHandCursor)
        change.clicked.connect(self.choose_folder)
        bl.addWidget(change)
        lay.addWidget(box, 3)

        sbox = QFrame(objectName="SearchBox")
        sbox.setFixedHeight(40)
        sbox.setMinimumWidth(170)
        sbox.setMaximumWidth(260)
        sl = QHBoxLayout(sbox)
        sl.setContentsMargins(12, 0, 12, 0)
        sl.setSpacing(8)
        self.search_icon = QLabel()
        sl.addWidget(self.search_icon)
        self.search = QLineEdit(objectName="SearchEdit")
        self.search.setPlaceholderText("ค้นหาเสียง…")
        self.search.setAccessibleName("ค้นหาเสียง")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._apply_filter())
        sl.addWidget(self.search, 1)
        lay.addWidget(sbox, 1)

        self.theme_btn = QPushButton(objectName="HeaderButton")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("สลับธีม Light/Dark")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)

        self.update_btn = QPushButton(objectName="IconButton")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setToolTip("ตรวจหาอัพเดท")
        self.update_btn.setAccessibleName("ตรวจหาอัพเดท")
        self.update_btn.clicked.connect(self.open_update)
        lay.addWidget(self.update_btn)

        gear = QPushButton(objectName="IconButton")
        gear.setCursor(Qt.PointingHandCursor)
        gear.setToolTip("ตั้งค่าอุปกรณ์เสียง")
        m.bind_icon(gear, "gear", "text", 18)
        gear.clicked.connect(self.open_settings)
        lay.addWidget(gear)
        return h

    def _build_body(self) -> QWidget:
        body = QWidget()
        lay = QHBoxLayout(body)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(20)

        main = QVBoxLayout()
        main.setSpacing(12)
        head = QHBoxLayout()
        self.section_title = QLabel(objectName="SectionTitle")
        self.section_title.setTextFormat(Qt.RichText)
        head.addWidget(self.section_title)
        head.addStretch(1)
        head.addWidget(QLabel("คลิกเพื่อเล่น · คลิกขวา = เปลี่ยนชื่อ / ตั้งปุ่มลัด / ลบ", objectName="Muted"))
        main.addLayout(head)

        self.grid = PadGrid()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.grid)
        self.scroll = scroll
        main.addWidget(scroll, 1)

        self.choose_btn = QPushButton("เลือกโฟลเดอร์เสียง…", objectName="Primary")
        self.choose_btn.setCursor(Qt.PointingHandCursor)
        self.choose_btn.clicked.connect(self.choose_folder)
        self.choose_btn.hide()
        main.addWidget(self.choose_btn, 0, Qt.AlignHCenter)
        lay.addLayout(main, 1)

        side_host = QWidget()
        side_host.setMinimumWidth(320)
        side_host.setMaximumWidth(380)
        side = QVBoxLayout(side_host)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(16)
        self.routing_panel = RoutingPanel(self.cfg.routing, self.cfg.gains)
        self.routing_panel.route_changed.connect(self._on_route)
        self.routing_panel.gain_changed.connect(self._on_gain)
        side.addWidget(self.routing_panel)
        self.record_panel = RecordPanel()
        self.record_panel.toggle_requested.connect(self.toggle_recording)
        side.addWidget(self.record_panel)
        side.addStretch(1)
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_scroll.setWidget(side_host)
        side_scroll.setMinimumWidth(330)
        side_scroll.setMaximumWidth(390)
        side_host.setObjectName("GridHost")
        lay.addWidget(side_scroll)
        return body

    def _build_footer(self) -> QWidget:
        f = QFrame(objectName="Footer")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(20, 12, 20, 12)
        lay.setSpacing(16)
        self.stop_btn = QPushButton(objectName="StopAll")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.clicked.connect(self.engine.stop_all)
        self.stop_btn.setIcon(theme.icon("stop", "#FFFFFF", 12))
        self.stop_btn.setIconSize(QSize(12, 12))
        lay.addWidget(self.stop_btn)
        self.now_playing = QLabel()
        self.now_playing.setTextFormat(Qt.RichText)
        self.now_playing.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.now_playing, 1)
        self.status_label = QLabel(objectName="StatusLink")
        self.status_label.setTextFormat(Qt.RichText)
        self.status_label.setOpenExternalLinks(False)
        self.status_label.linkActivated.connect(self._on_status_link)
        lay.addWidget(self.status_label)
        self._set_now_playing([])
        return f

    # ================================================================ theme
    def _toggle_theme(self) -> None:
        theme.manager().toggle()
        self.cfg.theme = theme.manager().mode
        self.cfg.save()

    def _on_theme_changed(self, *_):
        m = theme.manager()
        self.update_btn.setIcon(theme.icon("update", m.t["accent"] if self._has_update() else m.t["text"], 18))
        self.update_btn.setIconSize(QSize(18, 18))
        self.logo.setPixmap(theme.pixmap("wave", m.t["onAccent"], 18))
        self.folder_icon.setPixmap(theme.pixmap("folder", m.t["muted"], 16))
        self.search_icon.setPixmap(theme.pixmap("search", m.t["muted"], 15))
        self.theme_btn.setText("Dark" if m.is_dark else "Light")
        self.theme_btn.setIcon(theme.icon("moon" if m.is_dark else "sun", m.t["text"], 16))
        self.theme_btn.setIconSize(QSize(16, 16))
        self._update_status(self._last_state)
        self._set_stop_text()

    def _set_stop_text(self) -> None:
        key = self.cfg.hotkeys.get(STOP_ALL_KEY, "")
        self.stop_btn.setText(f"  หยุดทั้งหมด   {key}" if key else "  หยุดทั้งหมด")

    # ================================================================ folder / library
    def choose_folder(self) -> None:
        start = self.cfg.folder if Path(self.cfg.folder or "").is_dir() else str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "เลือกโฟลเดอร์เสียง", start)
        if d:
            self.set_folder(os.path.normpath(d))

    def set_folder(self, folder: str, save: bool = True) -> None:
        self.cfg.folder = folder or ""
        if save:
            self.cfg.save()
        self._probe_cache.clear()
        self.watcher.watch(folder if folder and Path(folder).is_dir() else None)
        self.refresh()

    def refresh(self) -> None:
        folder = self.cfg.folder
        self._elide_folder()
        self.folder_label.setToolTip(folder)
        if folder and not Path(folder).is_dir():
            self.items = []
            self.grid.empty.setText(f"ไม่พบโฟลเดอร์ “{folder}”\nอาจถูกลบหรือย้ายไปแล้ว — กรุณาเลือกโฟลเดอร์ใหม่")
            self.choose_btn.show()
        elif not folder:
            self.items = []
            self.grid.empty.setText("ยังไม่ได้เลือกโฟลเดอร์เสียง\nเลือกโฟลเดอร์ที่มีไฟล์ wav, mp3, ogg หรือ flac")
            self.choose_btn.show()
        else:
            self.items = scan_folder(folder, self._probe_cache)
            self.choose_btn.hide()
            self.grid.empty.setText("โฟลเดอร์นี้ยังไม่มีไฟล์เสียง\nลากไฟล์เสียงจาก Explorer มาวางที่นี่ หรือกดอัดเสียงทางขวา")
        names = [i.file_name for i in self.items]
        if self.cfg.apply_default_hotkeys(names):
            self.cfg.save()

        alive = set(names)
        for name in list(self.pads):
            if name not in alive:
                self.pads.pop(name).deleteLater()
        for item in self.items:
            key = self.cfg.hotkeys.get(item.file_name, "")
            pad = self.pads.get(item.file_name)
            if pad is None:
                pad = SoundPad(item, key, self.grid)
                pad.play_clicked.connect(self.play)
                pad.trim_clicked.connect(self.open_trim)
                pad.context_requested.connect(self._pad_menu)
                self.pads[item.file_name] = pad
            else:
                pad.set_item(item, key)
            pad.set_volume(self.cfg.volume(item.file_name))
        self.section_title.setText(
            f'เสียงในโฟลเดอร์ <span style="color:{theme.manager().t["muted"]}; font-weight:400">'
            f"· {len(self.items)} ไฟล์ (wav, mp3, ogg, flac)</span>"
        )
        self._apply_filter()
        self._configure_hotkeys()
        self._preload()

    def _elide_folder(self) -> None:
        text = self.cfg.folder or "— ยังไม่ได้เลือก —"
        fm = self.folder_label.fontMetrics()
        self.folder_label.setText(fm.elidedText(text, Qt.ElideMiddle, max(60, self.folder_label.width())))

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        QTimer.singleShot(0, self._elide_folder)

    def _apply_filter(self) -> None:
        q = self.search.text().strip().casefold()
        shown = []
        for item in self.items:
            pad = self.pads[item.file_name]
            if not q or q in item.file_name.casefold():
                shown.append(pad)
            else:
                pad.hide()
        if not shown and self.items and q:
            self.grid.empty.setText(f"ไม่พบเสียงที่ตรงกับ “{self.search.text()}”")
        self.grid.set_pads(shown)

    def _preload(self) -> None:
        """Decode short sounds in the background so the first click is instant."""
        items = [i for i in self.items if i.ok and i.duration < 30][:60]
        cache = self.cache

        def run():
            for i in items:
                try:
                    cache.get(i.path)
                except Exception:
                    pass

        threading.Thread(target=run, name="preload", daemon=True).start()

    def item(self, file_name: str) -> SoundItem | None:
        return next((i for i in self.items if i.file_name == file_name), None)

    # ================================================================ playback
    def play(self, file_name: str) -> None:
        item = self.item(file_name)
        if item is None or not item.ok:
            return
        try:
            self.engine.play(file_name, item.path, self.cfg.volume(file_name))
        except Exception as exc:
            item.error = str(exc) or "เปิดไฟล์ไม่ได้"
            self.pads[file_name].set_item(item, self.cfg.hotkeys.get(file_name, ""))

    def _on_hotkey(self, target: str) -> None:
        if target == STOP_ALL_KEY:
            self.engine.stop_all()
        else:
            self.play(target)

    def _configure_hotkeys(self) -> None:
        present = {i.file_name for i in self.items}
        bindings = {k: v for k, v in self.cfg.hotkeys.items() if v and (k in present or k == STOP_ALL_KEY)}
        self.hotkeys.configure(bindings, self.cfg.global_hotkeys)
        self._set_stop_text()

    def _poll(self) -> None:
        st = self.engine.poll()
        self._last_state = st
        for name, pad in self.pads.items():
            prog = st.playing.get(name)
            pad.set_state(prog is not None, prog or 0.0)
        names = [self.item(n).name if self.item(n) else n for n in st.playing]
        self._set_now_playing(names)
        self.record_panel.set_state(st.recording)
        self._update_status(st)
        if self._trim_dialog is not None:
            self._trim_dialog.on_engine_state(st)

    def _set_now_playing(self, names: list[str]) -> None:
        txt = ", ".join(names) if names else "—"
        if getattr(self, "_np_text", None) != txt:
            self._np_text = txt
            fm = self.now_playing.fontMetrics()
            el = fm.elidedText(txt, Qt.ElideRight, max(100, self.now_playing.width() - 80))
            self.now_playing.setText(f"กำลังเล่น: <b>{_esc(el)}</b>")

    def _update_status(self, st: EngineState) -> None:
        m = theme.manager().t
        status = st.status or self.engine.status
        cable = status.get("cable")
        parts = []
        if cable and cable.state == "ok":
            parts.append(f'<span style="color:{m["live"]}">●</span>&nbsp; Virtual Mic: {_esc(_short(cable.device))} · เชื่อมต่อแล้ว')
        elif cable and cable.state == "error":
            parts.append(f'<span style="color:{m["rec"]}">●</span>&nbsp; Virtual Mic: {_esc(cable.message)} · '
                         f'<a href="settings" style="color:{m["accent"]}">ตั้งค่า</a>')
        else:
            parts.append(f'<span style="color:{m["rec"]}">●</span>&nbsp; ไม่พบ VB-CABLE · '
                         f'<a href="install" style="color:{m["accent"]}">ติดตั้ง</a>')
        problems = []
        labels = {"monitor": "หูฟัง", "mic": "ไมค์", "loop": "loopback"}
        for k, lbl in labels.items():
            s = status.get(k)
            if s and s.state in ("error", "missing"):
                problems.append(f"{lbl}: {s.message or 'ไม่พร้อม'}")
        if problems:
            parts.insert(0, f'<span style="color:{m["rec"]}">{_esc(" · ".join(problems))}</span>')
        html = "&nbsp;&nbsp;&nbsp;".join(parts)
        if html != getattr(self, "_status_html", None):
            self._status_html = html
            self.status_label.setText(html)

    def _on_status_link(self, link: str) -> None:
        if link == "install":
            QDesktopServices.openUrl(QUrl(devmod.VB_CABLE_URL))
        else:
            self.open_settings()

    # ================================================================ routing
    def _on_route(self, key: str, on: bool) -> None:
        self.cfg.routing[key] = on
        self.engine.set_routing(key, on)
        if key == "loopback_to_mic":
            if on and self.cfg.routing.get("monitor_sfx"):
                # feedback rule (DESIGN §2.3)
                self.cfg.routing["monitor_sfx"] = False
                self.engine.set_routing("monitor_sfx", False)
                self.routing_panel.set_route("monitor_sfx", False)
            self.routing_panel.show_feedback_banner(on)
        self.cfg.save()

    def _on_gain(self, key: str, value: float) -> None:
        self.cfg.gains[key] = value
        self.engine.set_gain(key, value)
        self._save_later()

    def _save_later(self) -> None:
        if not hasattr(self, "_save_timer"):
            self._save_timer = QTimer(self, singleShot=True, interval=500)
            self._save_timer.timeout.connect(self.cfg.save)
        self._save_timer.start()

    # ================================================================ recording
    def toggle_recording(self, source: str) -> None:
        if self.engine.is_recording(source):
            path = self.engine.stop_recording(source)
            self.refresh()
            if path is not None and path.suffix.lower() != f".{self.cfg.record_format}":
                QMessageBox.warning(self, "บันทึกไฟล์", f"เข้ารหัสเป็น {self.cfg.record_format.upper()} ไม่สำเร็จ "
                                    f"จึงบันทึกเป็น WAV แทน:\n{path.name}")
            return
        if not self.cfg.folder or not Path(self.cfg.folder).is_dir():
            QMessageBox.information(self, "อัดเสียง", "กรุณาเลือกโฟลเดอร์สำหรับบันทึกไฟล์ก่อน")
            self.choose_folder()
            if not self.cfg.folder or not Path(self.cfg.folder).is_dir():
                return
        try:
            self.engine.start_recording(source, self.cfg.folder, self.cfg.record_format)
        except Exception as exc:
            QMessageBox.warning(self, "อัดเสียงไม่ได้", str(exc))

    # ================================================================ pad context menu
    def _pad_menu(self, file_name: str, pos) -> None:
        item = self.item(file_name)
        if item is None:
            return
        menu = QMenu(self)
        a_rename = menu.addAction("เปลี่ยนชื่อ…")
        a_key = menu.addAction("ตั้งปุ่มลัด…")
        a_vol = menu.addAction(f"ปรับระดับเสียง… ({round(self.cfg.volume(file_name) * 100)}%)")
        a_vol.setEnabled(item.ok)
        a_trim = menu.addAction("ตัดเสียง…")
        a_trim.setEnabled(item.ok)
        a_open = menu.addAction("เปิดใน Explorer")
        menu.addSeparator()
        a_del = menu.addAction("ลบ (ย้ายไปถังขยะ)")
        act = menu.exec(pos)
        if act is a_rename:
            self.rename(item)
        elif act is a_vol:
            self.set_volume(item)
        elif act is a_key:
            self.set_hotkey(item)
        elif act is a_trim:
            self.open_trim(file_name)
        elif act is a_open:
            subprocess.Popen(["explorer", "/select,", str(item.path)])
        elif act is a_del:
            self.delete(item)

    def rename(self, item: SoundItem) -> None:
        text, ok = QInputDialog.getText(self, "เปลี่ยนชื่อ", "ชื่อใหม่:", QLineEdit.Normal, item.name)
        text = (text or "").strip()
        if not ok or not text or text == item.name:
            return
        if any(c in text for c in '\\/:*?"<>|'):
            QMessageBox.warning(self, "เปลี่ยนชื่อ", 'ชื่อไฟล์ห้ามมีอักขระ \\ / : * ? " < > |')
            return
        new_path = item.path.with_name(text + item.path.suffix)
        if new_path.exists() and new_path.name.casefold() != item.path.name.casefold():
            QMessageBox.warning(self, "เปลี่ยนชื่อ", "มีไฟล์ชื่อนี้อยู่แล้ว")
            return
        try:
            item.path.rename(new_path)
        except OSError as exc:
            QMessageBox.warning(self, "เปลี่ยนชื่อไม่ได้", str(exc))
            return
        self.cfg.rename_hotkey(item.file_name, new_path.name)
        self.cfg.save()
        self.engine.rename_sound(item.file_name, new_path.name)
        self.cache.invalidate(item.path)
        self.refresh()

    def set_volume(self, item: SoundItem) -> None:
        from .volume_dialog import VolumeDialog

        dlg = VolumeDialog(item, self.cfg.volume(item.file_name), self.engine, self)
        self.hotkeys.paused = True
        try:
            ok = dlg.exec() == QDialog.Accepted
        finally:
            self.hotkeys.paused = False
            self.engine.stop(item.file_name)
        if ok:
            self.cfg.set_volume(item.file_name, dlg.gain())
            self.cfg.save()
            pad = self.pads.get(item.file_name)
            if pad is not None:
                pad.set_volume(self.cfg.volume(item.file_name))

    def set_hotkey(self, item: SoundItem) -> None:
        self.hotkeys.paused = True
        try:
            dlg = HotkeyDialog(item.name, self.cfg.hotkeys.get(item.file_name, ""), self)
            if dlg.exec() != QDialog.Accepted:
                return
            key = dlg.key()
        finally:
            self.hotkeys.paused = False
        if key and key == self.cfg.hotkeys.get(STOP_ALL_KEY):
            QMessageBox.warning(self, "ตั้งปุ่มลัด", f"ปุ่ม {key} ใช้สำหรับ “หยุดทั้งหมด” อยู่แล้ว")
            return
        self.cfg.assign_hotkey(item.file_name, key)
        self.cfg.save()
        for name, pad in self.pads.items():
            pad.set_hotkey(self.cfg.hotkeys.get(name, ""))
        self._configure_hotkeys()

    def delete(self, item: SoundItem) -> None:
        if QMessageBox.question(self, "ลบเสียง", f"ย้าย “{item.file_name}” ไปถังขยะ?") != QMessageBox.Yes:
            return
        self.engine.stop(item.file_name)
        from PySide6.QtCore import QFile

        if not QFile.moveToTrash(str(item.path)):
            QMessageBox.warning(self, "ลบไม่ได้", "ไม่สามารถย้ายไฟล์ไปถังขยะได้ (ไฟล์อาจถูกใช้งานอยู่)")
            return
        self.cache.invalidate(item.path)
        self.cfg.forget_sound(item.file_name)
        self.cfg.save()
        self.refresh()

    # ================================================================ drag & drop
    @staticmethod
    def _audio_urls(mime) -> list[Path]:
        if not mime.hasUrls():
            return []
        out = []
        for u in mime.urls():
            if u.isLocalFile():
                p = Path(u.toLocalFile())
                if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
                    out.append(p)
        return out

    def dragEnterEvent(self, e):  # noqa: N802
        if self._audio_urls(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):  # noqa: N802
        if self._audio_urls(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):  # noqa: N802
        files = self._audio_urls(e.mimeData())
        if not files:
            return
        if not self.cfg.folder or not Path(self.cfg.folder).is_dir():
            QMessageBox.information(self, "เพิ่มไฟล์", "กรุณาเลือกโฟลเดอร์ก่อน")
            return
        dest = Path(self.cfg.folder)
        errors = []
        for f in files:
            try:
                if f.parent.resolve() == dest.resolve():
                    continue
                shutil.copy2(f, unique_path(dest / f.name))
            except OSError as exc:
                errors.append(f"{f.name}: {exc}")
        e.acceptProposedAction()
        self.refresh()
        if errors:
            QMessageBox.warning(self, "คัดลอกไม่สำเร็จ", "\n".join(errors))

    # ================================================================ dialogs
    def open_trim(self, file_name: str) -> None:
        item = self.item(file_name)
        if item is None or not item.ok:
            return
        from .trim_dialog import TrimDialog

        try:
            dlg = TrimDialog(item, self.engine, self.cache, self)
        except Exception as exc:
            QMessageBox.warning(self, "ตัดเสียง", f"เปิดไฟล์ไม่ได้:\n{exc}")
            return
        self._trim_dialog = dlg
        self.hotkeys.paused = True
        try:
            dlg.exec()
        finally:
            self.hotkeys.paused = False
            self._trim_dialog = None
            self.engine.stop_preview()
        if dlg.saved_path is not None:
            self.cache.invalidate(dlg.saved_path)
            self.refresh()

    # ================================================================ updates
    def _has_update(self) -> bool:
        return getattr(self, "_update_info", None) is not None

    def _on_update_checked(self, info, err: str) -> None:
        from .. import updater

        was = self._has_update()
        if not err:  # on a network error keep whatever we knew before
            self._update_info = info if info is not None and updater.is_newer(info.version) else None
        has = self._has_update()
        self.update_btn.setProperty("badge", has)
        theme.repolish(self.update_btn)
        self.update_btn.setToolTip(f"มีอัพเดทใหม่ {self._update_info.version} — คลิกเพื่ออัพเดท" if has
                                   else "ตรวจหาอัพเดท")
        self._on_theme_changed()
        if has and not was:
            self.tray.showMessage("SoundBoard", f"มีอัพเดทใหม่ เวอร์ชัน {self._update_info.version}",
                                  QSystemTrayIcon.Information, 4000)

    def open_update(self) -> None:
        from .update_dialog import UpdateDialog

        self.show_normal()
        dlg = UpdateDialog(self.update_checker, self)
        dlg.install_requested.connect(self._install_update)
        dlg.exec()

    def _install_update(self, path) -> None:
        from .. import updater

        if self.engine.is_recording("mic") or self.engine.is_recording("loop"):
            ans = QMessageBox.question(self, "อัพเดท", "กำลังอัดเสียงอยู่ — หยุดอัด (บันทึกไฟล์) แล้วอัพเดทเลย?")
            if ans != QMessageBox.Yes:
                return
        try:
            updater.launch_installer(path)
        except OSError as exc:
            QMessageBox.warning(self, "อัพเดทไม่สำเร็จ", f"เปิดตัวติดตั้งไม่ได้:\n{exc}")
            return
        self.quit()  # closeEvent finalizes recordings and stops audio

    def open_settings(self) -> None:
        from .settings_dialog import SettingsDialog

        self.hotkeys.paused = True
        try:
            dlg = SettingsDialog(self.cfg, self.engine, self)
            ok = dlg.exec() == QDialog.Accepted
        finally:
            self.hotkeys.paused = False
        if ok:
            self.apply_settings(dlg.result_values())

    def apply_settings(self, vals: dict) -> None:
        from .. import autostart

        devices_changed = vals["devices"] != self.cfg.devices
        self.cfg.devices = vals["devices"]
        self.cfg.record_format = vals["record_format"]
        self.cfg.playback_mode = vals["playback_mode"]
        self.cfg.global_hotkeys = vals["global_hotkeys"]
        self.cfg.minimize_to_tray = vals["minimize_to_tray"]
        self.cfg.check_updates = vals["check_updates"]
        if vals["start_with_windows"] != self.cfg.start_with_windows:
            try:
                autostart.set_enabled(vals["start_with_windows"])
                self.cfg.start_with_windows = vals["start_with_windows"]
            except OSError as exc:
                QMessageBox.warning(self, "เปิดพร้อม Windows", str(exc))
        self.cfg.save()
        self.engine.single_mode = self.cfg.playback_mode == "single"
        self.record_panel.update_hint(self.cfg.record_format)
        self._configure_hotkeys()
        if devices_changed:
            if self.engine.is_recording("mic") or self.engine.is_recording("loop"):
                for src in ("mic", "loop"):
                    self.engine.stop_recording(src)
                self.refresh()
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.engine.set_devices(self.cfg.devices)
            finally:
                QApplication.restoreOverrideCursor()

    # ================================================================ tray / close
    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(QIcon(str(_app_icon_path())), self)
        self.tray.setToolTip("SoundBoard")
        menu = QMenu()
        a_show = QAction("แสดง SoundBoard", menu)
        a_show.triggered.connect(self.show_normal)
        a_upd = QAction("ตรวจหาอัพเดท…", menu)
        a_upd.triggered.connect(self.open_update)
        a_stop = QAction("หยุดทั้งหมด", menu)
        a_stop.triggered.connect(self.engine.stop_all)
        a_quit = QAction("ออกจากโปรแกรม", menu)
        a_quit.triggered.connect(self.quit)
        menu.addAction(a_show)
        menu.addAction(a_stop)
        menu.addAction(a_upd)
        menu.addSeparator()
        menu.addAction(a_quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda r: self.show_normal() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None
        )
        self.tray.show()

    def show_normal(self) -> None:
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.raise_()
        self.activateWindow()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, e):  # noqa: N802
        if not self._quitting and self.cfg.minimize_to_tray and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage("SoundBoard", "ยังทำงานอยู่ที่ System Tray · คลิกขวาที่ไอคอนเพื่อออก",
                                      QSystemTrayIcon.Information, 3000)
            return
        if not self.isMaximized():
            self.cfg.window = {"w": self.width(), "h": self.height()}
        self.cfg.save()
        self._poll_timer.stop()
        self.hotkeys.shutdown()
        self.watcher.stop()
        self.engine.shutdown()  # finalizes any recording in progress
        self.tray.hide()
        e.accept()
        QApplication.quit()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _short(name: str) -> str:
    return name.replace("(VB-Audio Virtual Cable)", "(VB-Audio)")


def _app_icon_path() -> Path:
    from .. import resources

    return resources.asset("app.ico")
