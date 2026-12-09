from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from ..audio import devices as devmod
from ..audio.engine import AudioEngine
from ..config import Config
from . import theme

FORMATS = [("wav", "WAV · 48 kHz · 16-bit"), ("mp3", "MP3 · 192 kbps"), ("ogg", "OGG")]
MODES = [("multi", "หลายเสียงพร้อมกัน"), ("single", "ทีละเสียง (ตัดเสียงเก่า)")]

DEVICE_ROWS = [
    ("mic", "ไมค์จริง (เสียงพูดของเรา)", "ใช้ตอน “อัดเสียงไมค์” และผสมเข้า Virtual Mic", "mic"),
    ("headphones", "หูฟัง / ลำโพง (สิ่งที่เราได้ยิน)", "ใช้ฟังซาวด์ และเป็นแหล่งเสียงสำหรับ loopback", "monitor"),
    ("cable", "ไมค์เสมือน (ปลายทางส่งเสียง)", "ทุกอย่างที่ “ยิงเข้าไมค์” จะออกทางนี้", "cable"),
]


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, engine: AudioEngine, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.engine = engine
        self.setWindowTitle("ตั้งค่าอุปกรณ์เสียง")
        self.resize(960, 720)
        self.setMinimumSize(820, 600)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        body = QWidget(objectName="DialogBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 20, 20, 20)
        bl.setSpacing(16)

        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(self._build_devices(), 115)
        top.addWidget(self._build_explainer(), 100)
        bl.addLayout(top)
        bl.addWidget(self._build_options())
        notes = QLabel(
            "ถ้า Discord เปิด Krisp / Noise Suppression อาจกรองซาวด์ทิ้ง ควรปิดไว้ · "
            "Windows Settings → Privacy & security → Microphone ต้องอนุญาต “Let desktop apps access your microphone”",
            objectName="Muted",
        )
        notes.setWordWrap(True)
        bl.addWidget(notes)
        bl.addStretch(1)
        root.addWidget(body, 1)
        root.addWidget(self._build_footer())

        theme.manager().changed.connect(self._on_theme)
        self._on_theme()
        self._status_timer = QTimer(self, interval=500)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start()
        self._refresh_status()

    # ---------------------------------------------------------------- sections
    def _build_header(self) -> QWidget:
        h = QFrame(objectName="DialogHeader")
        lay = QHBoxLayout(h)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(12)
        lay.addWidget(QLabel("ตั้งค่าอุปกรณ์เสียง", objectName="DialogTitle"), 1)
        self.theme_btn = QPushButton(objectName="ThemeSmall")
        self.theme_btn.setToolTip("สลับธีม")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)
        close = QPushButton(objectName="IconButton")
        close.setToolTip("ปิด")
        theme.manager().bind_icon(close, "close", "text", 16)
        close.clicked.connect(self.reject)
        lay.addWidget(close)
        return h

    def _build_devices(self) -> QWidget:
        card = QFrame(objectName="Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)
        try:
            inputs = [d.name for d in devmod.list_inputs()]
            outputs = [d.name for d in devmod.list_outputs()]
        except Exception:
            inputs, outputs = [], []
        self.combos: dict[str, QComboBox] = {}
        self.status_labels: dict[str, QLabel] = {}
        for key, label, hint, skey in DEVICE_ROWS:
            box = QVBoxLayout()
            box.setSpacing(6)
            t = QLabel(label)
            t.setStyleSheet("font-weight: 600;")
            box.addWidget(t)
            row = QHBoxLayout()
            row.setSpacing(8)
            cb = QComboBox()
            cb.setMinimumWidth(200)
            if key == "mic":
                cb.addItem("ค่าเริ่มต้นของ Windows", "")
                names = [n for n in inputs if not devmod.is_cable(n)]
            elif key == "headphones":
                cb.addItem("ค่าเริ่มต้นของ Windows", "")
                names = [n for n in outputs if not devmod.is_cable(n)]
            else:
                cb.addItem("อัตโนมัติ (CABLE Input)", "")
                names = outputs
            for n in names:
                cb.addItem(n, n)
            current = self.cfg.devices.get(key, "")
            if current and cb.findData(current) < 0:
                cb.addItem(f"{current} (ไม่พบ)", current)
            cb.setCurrentIndex(max(cb.findData(current), 0))
            self.combos[key] = cb
            row.addWidget(cb, 1)
            st = QLabel(objectName="Muted")
            st.setTextFormat(Qt.RichText)
            st.setFixedWidth(110)
            self.status_labels[skey] = st
            row.addWidget(st)
            box.addLayout(row)
            box.addWidget(QLabel(hint, objectName="Muted"))
            lay.addLayout(box)
        lay.addStretch(1)
        return card

    def _build_explainer(self) -> QWidget:
        card = QFrame(objectName="AccentCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        h = QLabel("ยิงเสียงเข้าไมค์ทำงานยังไง")
        h.setStyleSheet("font-size: 14px; font-weight: 600;")
        lay.addWidget(h)
        mono = theme.tokens()["fonts"]["mono"]
        steps = [
            f'ติดตั้ง <b>VB-CABLE</b> (ไมค์เสมือน ฟรี) จาก <a href="{devmod.VB_CABLE_URL}" style="color:{{accent}}">vb-audio.com</a> ถ้ายังไม่มี',
            f'โปรแกรมผสม <b>ไมค์จริง + ซาวด์ + เสียงจากหูฟัง</b> แล้วส่งออกไปที่ '
            f'<span style="font-family:\'{mono}\'">CABLE Input</span>',
            f'ใน Discord / Zoom / OBS / เกม ให้เลือกไมค์เป็น <span style="font-family:\'{mono}\'">CABLE Output</span>',
        ]
        for i, s in enumerate(steps, 1):
            row = QHBoxLayout()
            row.setSpacing(8)
            n = QLabel(f"{i}.")
            n.setAlignment(Qt.AlignTop)
            n.setFixedWidth(16)
            t = QLabel(s.replace("{accent}", theme.manager().t["accent"]))
            t.setTextFormat(Qt.RichText)
            t.setWordWrap(True)
            t.setOpenExternalLinks(True)
            t.setStyleSheet("line-height: 150%;")
            row.addWidget(n)
            row.addWidget(t, 1)
            lay.addLayout(row)
        lay.addStretch(1)
        self.test_btn = QPushButton("ทดสอบเสียงเข้าไมค์", objectName="Primary")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.clicked.connect(self._test)
        lay.addWidget(self.test_btn, 0, Qt.AlignLeft)
        return card

    def _build_options(self) -> QWidget:
        card = QFrame(objectName="Card")
        g = QGridLayout(card)
        g.setContentsMargins(16, 16, 16, 16)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(6)
        for c in range(3):
            g.setColumnStretch(c, 1)

        def labeled(col, text, items, current):
            lbl = QLabel(text)
            lbl.setStyleSheet("font-weight: 600;")
            g.addWidget(lbl, 0, col)
            cb = QComboBox()
            for k, v in items:
                cb.addItem(v, k)
            cb.setCurrentIndex(max(cb.findData(current), 0))
            g.addWidget(cb, 1, col, Qt.AlignTop)
            return cb

        self.format_cb = labeled(0, "รูปแบบไฟล์ที่อัด", FORMATS, self.cfg.record_format)
        self.mode_cb = labeled(1, "เล่นซ้อนกันได้สูงสุด", MODES, self.cfg.playback_mode)
        checks = QVBoxLayout()
        checks.setSpacing(8)
        self.global_cb = QCheckBox("ปุ่มลัดทำงานแม้โปรแกรมไม่อยู่หน้าสุด")
        self.global_cb.setChecked(self.cfg.global_hotkeys)
        self.autostart_cb = QCheckBox("เปิดพร้อม Windows")
        self.autostart_cb.setChecked(self.cfg.start_with_windows)
        self.tray_cb = QCheckBox("ปิดแล้วย่อไปที่ System Tray")
        self.tray_cb.setChecked(self.cfg.minimize_to_tray)
        self.updates_cb = QCheckBox("ตรวจหาอัพเดทอัตโนมัติเมื่อเปิดโปรแกรม")
        self.updates_cb.setChecked(self.cfg.check_updates)
        for cb in (self.global_cb, self.autostart_cb, self.tray_cb, self.updates_cb):
            checks.addWidget(cb)
        g.addLayout(checks, 0, 2, 2, 1, Qt.AlignTop)
        return card

    def _build_footer(self) -> QWidget:
        f = QFrame(objectName="DialogFooter")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(10)
        lay.addStretch(1)
        cancel = QPushButton("ยกเลิก", objectName="Ghost")
        cancel.clicked.connect(self.reject)
        save = QPushButton("บันทึก", objectName="Primary")
        save.clicked.connect(self.accept)
        save.setDefault(True)
        for b in (cancel, save):
            b.setCursor(Qt.PointingHandCursor)
            lay.addWidget(b)
        return f

    # ---------------------------------------------------------------- behaviour
    def _toggle_theme(self) -> None:
        m = theme.manager()
        m.toggle()
        self.cfg.theme = m.mode
        self.cfg.save()

    def _on_theme(self, *_):
        self.theme_btn.setText("Dark" if theme.manager().is_dark else "Light")
        self._refresh_status()

    def _refresh_status(self) -> None:
        m = theme.manager().t
        for skey, lbl in self.status_labels.items():
            st = self.engine.status.get(skey)
            if st is None:
                continue
            if st.state == "ok":
                col, text = m["live"], "เชื่อมต่อ" if skey == "cable" else "พร้อม"
            elif st.state == "off":
                col, text = m["muted"], "ไม่ได้ใช้งาน"
            elif st.state == "missing":
                col, text = m["rec"], "ไม่พบ"
            else:
                col, text = m["rec"], "ผิดพลาด"
            html = f'<span style="color:{col}">●</span>&nbsp; {text}'
            if lbl.text() != html:
                lbl.setText(html)
                lbl.setToolTip(st.message or st.device)

    def _test(self) -> None:
        if self.engine.test_tone():
            self.test_btn.setText("กำลังเล่นเสียงทดสอบ…")
            QTimer.singleShot(900, lambda: self.test_btn.setText("ทดสอบเสียงเข้าไมค์"))
            return
        box = QMessageBox(self)
        box.setWindowTitle("ทดสอบเสียงเข้าไมค์")
        box.setText("ไม่พบ VB-CABLE (CABLE Input) หรือยังไม่ได้เชื่อมต่อ\n"
                    "ติดตั้ง VB-CABLE แล้วรีสตาร์ทเครื่อง จากนั้นกด “บันทึก” ในหน้านี้อีกครั้ง")
        dl = box.addButton("เปิดหน้าดาวน์โหลด", QMessageBox.AcceptRole)
        box.addButton("ปิด", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is dl:
            QDesktopServices.openUrl(QUrl(devmod.VB_CABLE_URL))

    def result_values(self) -> dict:
        return {
            "devices": {k: cb.currentData() or "" for k, cb in self.combos.items()},
            "record_format": self.format_cb.currentData(),
            "playback_mode": self.mode_cb.currentData(),
            "global_hotkeys": self.global_cb.isChecked(),
            "start_with_windows": self.autostart_cb.isChecked(),
            "minimize_to_tray": self.tray_cb.isChecked(),
            "check_updates": self.updates_cb.isChecked(),
        }
