from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSlider, QVBoxLayout

from .toggle_switch import ToggleSwitch

ROUTES = [
    ("sfx_to_mic", "ยิงซาวด์เข้าไมค์", "เสียงจาก pad ส่งเข้า Virtual Mic"),
    ("mix_mic", "ผสมเสียงพูดจริง", "ไมค์จริงผ่านไปด้วย (คนอื่นยังได้ยินเรา)"),
    ("loopback_to_mic", "ส่งเสียงจากหูฟังเข้าไมค์", "สิ่งที่กำลังได้ยิน (WASAPI loopback)"),
    ("monitor_sfx", "ให้ฉันได้ยินซาวด์ด้วย", "เล่นซ้ำออกหูฟังของเรา"),
]

FEEDBACK_WARNING = (
    "เปิดส่งเสียงจากหูฟังแล้ว — ปิด “ให้ฉันได้ยินซาวด์” ให้อัตโนมัติ "
    "เพื่อกันเสียงซาวด์เข้าไมค์ซ้ำ 2 รอบ และเสียงเพื่อนในสายจะถูกส่งกลับไปด้วย (เปิดกลับเองได้)"
)


class RoutingPanel(QFrame):
    """Section "ส่งเสียงเข้าไมค์ (ROUTING)": four switches + two level sliders."""

    route_changed = Signal(str, bool)
    gain_changed = Signal(str, float)  # "sfx" | "monitor"

    def __init__(self, routing: dict, gains: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        lay.addWidget(QLabel("ส่งเสียงเข้าไมค์ (ROUTING)", objectName="PanelTitle"))

        self.switches: dict[str, ToggleSwitch] = {}
        for key, label, desc in ROUTES:
            row = QHBoxLayout()
            row.setSpacing(12)
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(QLabel(label, objectName="RowLabel"))
            d = QLabel(desc, objectName="RowDesc")
            d.setWordWrap(True)
            texts.addWidget(d)
            row.addLayout(texts, 1)
            sw = ToggleSwitch(checked=bool(routing.get(key)))
            sw.setFixedSize(50, 30)
            sw.setAccessibleName(label)
            sw.toggled.connect(lambda on, k=key: self.route_changed.emit(k, on))
            self.switches[key] = sw
            row.addWidget(sw, 0, Qt.AlignVCenter)
            lay.addLayout(row)

        self.banner = QFrame(objectName="Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(10, 8, 10, 8)
        bt = QLabel(FEEDBACK_WARNING, objectName="BannerText")
        bt.setWordWrap(True)
        bl.addWidget(bt)
        self.banner.setVisible(False)
        lay.addWidget(self.banner)

        self.sfx_slider, self.sfx_value = self._slider_row(lay, "ระดับเข้าไมค์", gains.get("sfx", 0.72), "sfx", "")
        self.mon_slider, self.mon_value = self._slider_row(lay, "ระดับหูฟัง", gains.get("monitor", 0.45), "monitor",
                                                           "MonitorSlider")

    def _slider_row(self, lay, label, value, key, obj):
        row = QHBoxLayout()
        row.setSpacing(10)
        lbl = QLabel(label, objectName="Muted")
        lbl.setFixedWidth(92)
        s = QSlider(Qt.Horizontal)
        if obj:
            s.setObjectName(obj)
        s.setRange(0, 100)
        s.setValue(int(round(value * 100)))
        s.setCursor(Qt.PointingHandCursor)
        s.setAccessibleName(label)
        val = QLabel(f"{s.value()}%", objectName="Mono")
        val.setFixedWidth(40)
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        def changed(v):
            val.setText(f"{v}%")
            self.gain_changed.emit(key, v / 100.0)

        s.valueChanged.connect(changed)
        row.addWidget(lbl)
        row.addWidget(s, 1)
        row.addWidget(val)
        lay.addLayout(row)
        return s, val

    def set_route(self, key: str, on: bool) -> None:
        sw = self.switches[key]
        if sw.isChecked() != on:
            sw.blockSignals(True)
            sw.setChecked(on)
            sw._animate(on)
            sw.blockSignals(False)

    def show_feedback_banner(self, show: bool) -> None:
        self.banner.setVisible(show)

