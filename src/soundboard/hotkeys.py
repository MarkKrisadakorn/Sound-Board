"""Hotkeys: global (pynput low-level hook, works while a game has focus) or window-only
(QShortcut). Keys are stored as Qt portable strings, e.g. "F1", "Esc", "Ctrl+Shift+A"."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut

MODS = ("Ctrl", "Alt", "Shift", "Meta", "Num")

_VK_NAMES = {
    0x1B: "Esc", 0x20: "Space", 0x0D: "Return", 0x08: "Backspace", 0x09: "Tab", 0x2E: "Del",
    0x2D: "Ins", 0x24: "Home", 0x23: "End", 0x21: "PgUp", 0x22: "PgDown", 0x25: "Left",
    0x26: "Up", 0x27: "Right", 0x28: "Down", 0x13: "Pause", 0x2C: "Print", 0x91: "ScrollLock",
    0x6A: "*", 0x6B: "+", 0x6D: "-", 0x6E: ".", 0x6F: "/",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
_VK_MODS = {
    0x10: "Shift", 0xA0: "Shift", 0xA1: "Shift",
    0x11: "Ctrl", 0xA2: "Ctrl", 0xA3: "Ctrl",
    0x12: "Alt", 0xA4: "Alt", 0xA5: "Alt",
    0x5B: "Meta", 0x5C: "Meta",
}


def parse(key: str) -> tuple[frozenset, str] | None:
    """'Ctrl+Shift+A' -> ({'Ctrl','Shift'}, 'A'). Case-insensitive for the main key."""
    if not key:
        return None
    key = QKeySequence(key).toString(QKeySequence.PortableText) or key
    key = key.split(",")[0].strip()
    parts = key.split("+")
    # a literal '+' key shows up as an empty last part ("Ctrl++")
    if key.endswith("++"):
        parts = parts[:-2] + ["+"]
    mods = frozenset(p for p in parts[:-1] if p in MODS)
    main = parts[-1].strip()
    if not main:
        return None
    if main == "Escape":
        main = "Esc"
    return mods, main.upper() if len(main) == 1 else main


def vk_to_name(vk: int) -> tuple[str | None, bool]:
    """Windows virtual-key code -> (Qt-style key name, is_numpad)."""
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk), False
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}", False
    if 0x60 <= vk <= 0x69:
        return str(vk - 0x60), True
    if vk in (0x6A, 0x6B, 0x6D, 0x6E, 0x6F):
        return _VK_NAMES[vk], True
    return _VK_NAMES.get(vk), False


class HotkeyManager(QObject):
    """Emits triggered(target) where target is a file name or "__stop_all__"."""

    triggered = Signal(str)

    def __init__(self, window):
        super().__init__()
        self._window = window
        self._map: dict[tuple[frozenset, str], str] = {}
        self._global = False
        self._listener = None
        self._shortcuts: list[QShortcut] = []
        self._pressed: set[int] = set()
        self._lock = threading.Lock()
        self.paused = False  # e.g. while the "set hotkey" dialog captures keys

    def configure(self, bindings: dict[str, str], global_mode: bool) -> None:
        """bindings: target -> key string."""
        m = {}
        for target, key in bindings.items():
            parsed = parse(key)
            if parsed:
                m[parsed] = target
        with self._lock:
            self._map = m
        self._clear_shortcuts()
        if global_mode:
            self._start_listener()
        else:
            self._stop_listener()
            for (mods, main), target in m.items():
                seq = "+".join([x for x in MODS if x in mods and x != "Num"] + [main])
                sc = QShortcut(QKeySequence(seq), self._window)
                sc.setContext(Qt.ApplicationShortcut)
                sc.activated.connect(lambda t=target: (not self.paused) and self.triggered.emit(t))
                self._shortcuts.append(sc)
        self._global = global_mode

    def _clear_shortcuts(self) -> None:
        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts.clear()

    # ---- pynput
    def _start_listener(self) -> None:
        if self._listener is not None:
            return
        try:
            from pynput import keyboard
        except Exception:
            return
        self._pressed.clear()
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._listener.daemon = True
        self._listener.start()

    def _stop_listener(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    @staticmethod
    def _vk(key) -> int | None:
        vk = getattr(key, "vk", None)
        if vk is None:
            value = getattr(key, "value", None)
            vk = getattr(value, "vk", None)
        return vk

    def _on_press(self, key) -> None:
        vk = self._vk(key)
        if vk is None:
            return
        if vk in self._pressed:  # auto-repeat
            return
        self._pressed.add(vk)
        if vk in _VK_MODS or self.paused:
            return
        name, numpad = vk_to_name(vk)
        if not name:
            return
        mods = {_VK_MODS[v] for v in self._pressed if v in _VK_MODS}
        if numpad:
            mods.add("Num")
        with self._lock:
            target = self._map.get((frozenset(mods), name))
            if target is None and numpad:
                mods.discard("Num")
                target = self._map.get((frozenset(mods), name))
        if target is not None:
            self.triggered.emit(target)

    def _on_release(self, key) -> None:
        vk = self._vk(key)
        if vk is not None:
            self._pressed.discard(vk)

    def shutdown(self) -> None:
        self._stop_listener()
        self._clear_shortcuts()
