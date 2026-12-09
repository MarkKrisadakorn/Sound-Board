"""AudioEngine: owns all streams, mixes voices + mic + loopback, records.

Threads:
  * PortAudio callback threads (mic_in, cable_out, monitor_out, loopback) — no Qt, no
    big allocations; they talk to the rest only through ring buffers, a lock-protected
    voice list and plain attribute reads.
  * a supervisor thread that restarts dead streams and notices hot-plugged devices.
  * the GUI calls the public methods and polls `poll()` ~30 times per second.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import sounddevice as sd

from . import devices as devmod
from .dsp import SAMPLE_RATE, make_tone, soft_clip
from .fileio import AudioCache
from .loopback import LoopbackCapture
from .recorder import Recorder, recording_path
from .ringbuffer import RingBuffer
from .voice import KIND_PAD, KIND_PREVIEW, KIND_TEST, SINK_CABLE, SINK_MONITOR, Voice

BLOCK = 480  # 10 ms at 48 kHz
MAX_FRAMES = 8192  # largest callback block we preallocate for
RING_FRAMES = SAMPLE_RATE // 4  # 250 ms
DRIFT_HIGH = 4 * BLOCK  # above this, drop old frames…
DRIFT_TARGET = 2 * BLOCK  # …down to this
STALE_SECONDS = 1.5  # no callback for this long = stream considered dead
RETRY_SECONDS = 2.0


@dataclass
class StreamStatus:
    state: str = "off"  # off | ok | missing | error
    device: str = ""
    message: str = ""


@dataclass
class EngineState:
    playing: dict[str, float] = field(default_factory=dict)  # pad sound_id -> progress 0..1
    preview_seconds: float | None = None  # trim preview playhead (seconds into the clip)
    recording: dict[str, float] = field(default_factory=dict)  # source -> seconds
    status: dict[str, StreamStatus] = field(default_factory=dict)


class _Mixbufs:
    """Preallocated scratch for one output callback."""

    def __init__(self):
        z = lambda: np.zeros((MAX_FRAMES, 2), dtype=np.float32)  # noqa: E731
        self.pad, self.direct, self.tmp, self.s1, self.s2 = z(), z(), z(), z(), z()


class AudioEngine:
    def __init__(self, cache: AudioCache | None = None):
        self.cache = cache or AudioCache()
        self.routing = {"sfx_to_mic": True, "mix_mic": True, "loopback_to_mic": False, "monitor_sfx": True}
        self.gains = {"sfx": 0.72, "monitor": 0.45, "mic": 1.0, "loop": 0.8}
        self.single_mode = False
        self.device_names = {"mic": "", "headphones": "", "cable": ""}

        self._voices: list[Voice] = []
        self._vlock = threading.Lock()

        self.mic_ring = RingBuffer(RING_FRAMES)
        self.loop_ring = RingBuffer(RING_FRAMES)
        self._cable_bufs = _Mixbufs()
        self._mon_bufs = _Mixbufs()
        self._mic_stereo = np.zeros((MAX_FRAMES, 2), dtype=np.float32)
        self._mic_channels = 2

        self._smgr = threading.RLock()  # guards stream objects
        self._mic: sd.InputStream | None = None
        self._cable: sd.OutputStream | None = None
        self._monitor: sd.OutputStream | None = None
        self._loop: LoopbackCapture | None = None
        self._last_cb = {"mic": 0.0, "cable": 0.0, "monitor": 0.0, "loop": 0.0}
        self.status = {k: StreamStatus() for k in ("mic", "cable", "monitor", "loop")}
        self._resolved: dict[str, devmod.DeviceInfo | None] = {}

        self._recorders: dict[str, Recorder | None] = {"mic": None, "loop": None}

        self._running = False
        self._supervisor: threading.Thread | None = None
        self._wake = threading.Event()
        self._known_names: set[str] = set()

    # ------------------------------------------------------------------ lifecycle
    def start(self, device_names: dict[str, str]) -> None:
        self.device_names = dict(device_names)
        self._running = True
        with self._smgr:
            self._open_all()
        self._supervisor = threading.Thread(target=self._supervise, name="audio-supervisor", daemon=True)
        self._supervisor.start()

    def shutdown(self) -> list[Path]:
        """Stop recordings (files are finalized), voices and all streams."""
        paths = []
        for src in ("mic", "loop"):
            p = self.stop_recording(src)
            if p:
                paths.append(p)
        self._running = False
        self._wake.set()
        with self._smgr:
            self._close_all()
        return paths

    def set_devices(self, device_names: dict[str, str]) -> None:
        """Change devices; restarts all streams (PortAudio rescans devices)."""
        self.device_names = dict(device_names)
        with self._smgr:
            self._close_all()
            try:
                devmod.reinitialize()
            except Exception:
                pass
            self._open_all()

    def resolved_devices(self) -> dict[str, devmod.DeviceInfo | None]:
        return dict(self._resolved)

    # ------------------------------------------------------------------ settings
    def set_routing(self, key: str, value: bool) -> None:
        self.routing[key] = bool(value)
        self._wake.set()  # supervisor opens/closes mic / loopback as needed

    def set_gain(self, key: str, value: float) -> None:
        self.gains[key] = float(value)

    # ------------------------------------------------------------------ playback
    def play(self, sound_id: str, path: str | Path, gain: float = 1.0) -> None:
        """Start a pad. Raises on decode errors. Pressing a playing pad stops it.

        gain is the per-sound volume; it is applied here (one scaled copy on the
        caller's thread) so the audio callbacks stay allocation-free."""
        if self.is_playing(sound_id):
            self.stop(sound_id)
            return
        data = self.cache.get(path)
        if abs(gain - 1.0) > 1e-6:
            data = np.multiply(data, np.float32(max(gain, 0.0)), dtype=np.float32)
        if self.single_mode:
            self.stop_all()
        self._add(Voice(sound_id, data, KIND_PAD, (SINK_CABLE, SINK_MONITOR)))

    def preview(self, data: np.ndarray) -> None:
        """Play audio on the monitor only (trim dialog)."""
        self.stop_preview()
        self._add(Voice("__preview__", np.ascontiguousarray(data, dtype=np.float32), KIND_PREVIEW, (SINK_MONITOR,)))

    def stop_preview(self) -> None:
        with self._vlock:
            for v in self._voices:
                if v.kind == KIND_PREVIEW:
                    v.stopping = True

    def test_tone(self) -> bool:
        """Beep into the virtual mic. Returns False if the cable is not running."""
        if self.status["cable"].state != "ok":
            return False
        self._add(Voice("__test__", make_tone(), KIND_TEST, (SINK_CABLE,)))
        return True

    def _add(self, v: Voice) -> None:
        with self._vlock:
            self._voices.append(v)

    def stop(self, sound_id: str) -> None:
        with self._vlock:
            for v in self._voices:
                if v.sound_id == sound_id:
                    v.stopping = True

    def stop_all(self) -> None:
        with self._vlock:
            for v in self._voices:
                if v.kind == KIND_PAD:
                    v.stopping = True

    def is_playing(self, sound_id: str) -> bool:
        with self._vlock:
            return any(v.sound_id == sound_id and not v.stopping for v in self._voices)

    def rename_sound(self, old_id: str, new_id: str) -> None:
        with self._vlock:
            for v in self._voices:
                if v.sound_id == old_id:
                    v.sound_id = new_id

    # ------------------------------------------------------------------ recording
    def start_recording(self, source: str, folder: str | Path, fmt: str) -> Path:
        if self._recorders.get(source):
            raise RuntimeError("กำลังอัดอยู่แล้ว")
        if not folder or not Path(folder).is_dir():
            raise RuntimeError("ยังไม่ได้เลือกโฟลเดอร์")
        dev = self._resolved.get("mic" if source == "mic" else "headphones")
        if dev is None:
            raise RuntimeError("ไม่พบอุปกรณ์ไมค์" if source == "mic" else "ไม่พบอุปกรณ์หูฟัง")
        rec = Recorder(recording_path(folder, source, fmt), fmt)
        rec.start()
        self._recorders[source] = rec
        with self._smgr:
            self._ensure_optional_streams()
        st = self.status["mic" if source == "mic" else "loop"]
        if st.state != "ok":
            self._recorders[source] = None
            path = rec.stop()
            try:
                path.unlink()
            except OSError:
                pass
            raise RuntimeError(st.message or "เปิดสตรีมไม่ได้")
        return rec.path

    def stop_recording(self, source: str) -> Path | None:
        rec = self._recorders.get(source)
        if rec is None:
            return None
        self._recorders[source] = None
        path = rec.stop()
        with self._smgr:
            self._ensure_optional_streams()
        return path

    def is_recording(self, source: str) -> bool:
        return self._recorders.get(source) is not None

    # ------------------------------------------------------------------ polling
    def active_sinks(self) -> set[str]:
        s = set()
        if self.status["cable"].state == "ok":
            s.add(SINK_CABLE)
        if self.status["monitor"].state == "ok":
            s.add(SINK_MONITOR)
        return s

    def poll(self) -> EngineState:
        sinks = self.active_sinks()
        st = EngineState()
        with self._vlock:
            keep = []
            for v in self._voices:
                if v.finished(sinks):
                    continue
                keep.append(v)
                if v.kind == KIND_PAD and not v.stopping:
                    st.playing[v.sound_id] = max(st.playing.get(v.sound_id, 0.0), v.progress(sinks))
                elif v.kind == KIND_PREVIEW and not v.stopping:
                    st.preview_seconds = v.position(sinks) / SAMPLE_RATE
            self._voices[:] = keep
        for src, rec in self._recorders.items():
            if rec is not None:
                st.recording[src] = rec.seconds
        st.status = {k: StreamStatus(v.state, v.device, v.message) for k, v in self.status.items()}
        return st

    # ------------------------------------------------------------------ callbacks
    def _mic_cb(self, indata, frames, time_info, status) -> None:
        self._last_cb["mic"] = time.monotonic()
        n = min(frames, MAX_FRAMES)
        st = self._mic_stereo[:n]
        if self._mic_channels == 1:
            st[:, 0] = indata[:n, 0]
            st[:, 1] = indata[:n, 0]
        else:
            st[:] = indata[:n, :2]
        self.mic_ring.write(st)
        rec = self._recorders["mic"]
        if rec is not None:
            rec.push(st)

    def _loop_block(self, block: np.ndarray) -> None:
        self._last_cb["loop"] = time.monotonic()
        self.loop_ring.write(block)
        rec = self._recorders["loop"]
        if rec is not None:
            rec.push(block)

    def _mix_voices(self, sink: str, pad: np.ndarray, direct: np.ndarray) -> None:
        pad.fill(0.0)
        direct.fill(0.0)
        with self._vlock:
            for v in self._voices:
                v.mix(sink, pad if v.kind == KIND_PAD else direct)

    @staticmethod
    def _take_ring(ring: RingBuffer, enabled: bool, gain: float, out: np.ndarray, tmp: np.ndarray) -> None:
        if not enabled:
            ring.trim_to(0)  # keep it empty so enabling doesn't add latency
            return
        if ring.available > DRIFT_HIGH:
            ring.trim_to(DRIFT_TARGET)
        ring.read_into(tmp)
        tmp *= gain
        out += tmp

    def _cable_cb(self, outdata, frames, time_info, status) -> None:
        self._last_cb["cable"] = time.monotonic()
        n = min(frames, MAX_FRAMES)
        b = self._cable_bufs
        out = outdata[:n]
        out.fill(0.0)
        r, g = self.routing, self.gains
        self._take_ring(self.mic_ring, r["mix_mic"] and self._mic is not None, g["mic"], out, b.tmp[:n])
        self._take_ring(self.loop_ring, r["loopback_to_mic"] and self._loop is not None, g["loop"], out, b.tmp[:n])
        pad, direct = b.pad[:n], b.direct[:n]
        self._mix_voices(SINK_CABLE, pad, direct)
        if r["sfx_to_mic"]:
            pad *= g["sfx"]
            out += pad
        out += direct
        soft_clip(out, b.s1[:n], b.s2[:n])
        if frames > n:
            outdata[n:] = 0

    def _monitor_cb(self, outdata, frames, time_info, status) -> None:
        self._last_cb["monitor"] = time.monotonic()
        n = min(frames, MAX_FRAMES)
        b = self._mon_bufs
        out = outdata[:n]
        pad, direct = b.pad[:n], b.direct[:n]
        self._mix_voices(SINK_MONITOR, pad, direct)
        if self.routing["monitor_sfx"]:
            pad *= self.gains["monitor"]
            np.add(pad, direct, out=out)
        else:
            out[:] = direct
        soft_clip(out, b.s1[:n], b.s2[:n])
        if frames > n:
            outdata[n:] = 0

    # ------------------------------------------------------------------ stream management
    def _wasapi(self):
        return sd.WasapiSettings(auto_convert=True)

    def _open_output(self, key: str, dev: devmod.DeviceInfo | None, cb) -> sd.OutputStream | None:
        st = self.status[key]
        if dev is None:
            st.state, st.device = "missing", ""
            st.message = "ไม่พบ VB-CABLE" if key == "cable" else "ไม่พบอุปกรณ์"
            return None
        st.device = dev.name
        try:
            s = sd.OutputStream(device=dev.index, samplerate=SAMPLE_RATE, channels=2, dtype="float32",
                                blocksize=BLOCK, latency="low", callback=cb, extra_settings=self._wasapi())
            self._last_cb[key] = time.monotonic()
            s.start()
            st.state, st.message = "ok", ""
            return s
        except Exception as exc:
            st.state, st.message = "error", str(exc)
            return None

    def _open_all(self) -> None:
        self._close_all()
        try:
            self._resolved = devmod.resolve(self.device_names)
        except Exception:
            self._resolved = {"mic": None, "headphones": None, "cable": None}
        hp = self._resolved.get("headphones")
        cable = self._resolved.get("cable")
        if hp is not None and cable is not None and hp.name == cable.name:
            hp = None
        self._cable = self._open_output("cable", cable, self._cable_cb)
        self._monitor = self._open_output("monitor", hp, self._monitor_cb)
        self._ensure_optional_streams()

    def _want_mic(self) -> bool:
        return self._recorders["mic"] is not None or (self.routing["mix_mic"] and self._cable is not None)

    def _want_loop(self) -> bool:
        return self._recorders["loop"] is not None or (self.routing["loopback_to_mic"] and self._cable is not None)

    def _ensure_optional_streams(self) -> None:
        """Open/close mic and loopback capture according to routing / recording."""
        # --- mic
        if self._want_mic() and self._mic is None:
            dev = self._resolved.get("mic")
            st = self.status["mic"]
            if dev is None:
                st.state, st.device, st.message = "missing", "", "ไม่พบไมค์"
            else:
                st.device = dev.name
                try:
                    ch = 1 if dev.max_input == 1 else 2
                    s = sd.InputStream(device=dev.index, samplerate=SAMPLE_RATE, channels=ch, dtype="float32",
                                       blocksize=BLOCK, latency="low", callback=self._mic_cb,
                                       extra_settings=self._wasapi())
                    self._mic_channels = ch
                    self.mic_ring.clear()
                    self._last_cb["mic"] = time.monotonic()
                    s.start()
                    self._mic = s
                    st.state, st.message = "ok", ""
                except Exception as exc:
                    st.state, st.message = "error", str(exc)
        elif not self._want_mic() and self._mic is not None:
            self._close_stream("mic")
        # --- loopback
        if self._want_loop() and self._loop is None:
            dev = self._resolved.get("headphones")
            st = self.status["loop"]
            if dev is None:
                st.state, st.device, st.message = "missing", "", "ไม่พบหูฟัง"
            else:
                st.device = dev.name
                cap = LoopbackCapture(dev.name, self._loop_block, BLOCK)
                try:
                    self.loop_ring.clear()
                    self._last_cb["loop"] = time.monotonic()
                    cap.start()
                    self._loop = cap
                    st.state, st.message = "ok", ""
                except Exception as exc:
                    st.state, st.message = "error", str(exc)
        elif not self._want_loop() and self._loop is not None:
            self._close_stream("loop")

    def _close_stream(self, key: str) -> None:
        attr = {"mic": "_mic", "cable": "_cable", "monitor": "_monitor", "loop": "_loop"}[key]
        s = getattr(self, attr)
        setattr(self, attr, None)
        if s is not None:
            try:
                if key == "loop":
                    s.stop()
                else:
                    s.abort()
                    s.close()
            except Exception:
                pass
        self.status[key].state = "off"
        self.status[key].message = ""

    def _close_all(self) -> None:
        for key in ("mic", "loop", "cable", "monitor"):
            self._close_stream(key)

    def _stream_dead(self, key: str) -> bool:
        s = {"mic": self._mic, "cable": self._cable, "monitor": self._monitor, "loop": self._loop}[key]
        if s is None:
            return False
        if key == "loop":
            # WASAPI loopback delivers nothing while the endpoint is silent; our monitor
            # stream keeps it fed, so only treat it dead if PortAudio says so.
            return not s.active
        if not s.active:
            return True
        return time.monotonic() - self._last_cb[key] > STALE_SECONDS

    def _supervise(self) -> None:
        last_names_check = 0.0
        while self._running:
            self._wake.wait(RETRY_SECONDS / 4)
            self._wake.clear()
            if not self._running:
                break
            with self._smgr:
                if not self._running:
                    break
                # routing changes: open/close optional streams
                self._ensure_optional_streams()
                dead = [k for k in ("mic", "cable", "monitor", "loop") if self._stream_dead(k)]
                for k in dead:
                    self._close_stream(k)
                    self.status[k].state = "error"
                    self.status[k].message = "อุปกรณ์หลุด"
            now = time.monotonic()
            if now - last_names_check < RETRY_SECONDS:
                continue
            last_names_check = now
            # Something missing / broken? See whether the device list changed.
            problem = any(st.state in ("missing", "error") for st in self.status.values())
            if not problem:
                continue
            try:
                names = devmod.fresh_device_names()
            except Exception:
                continue
            if names != self._known_names or any(st.state == "error" for st in self.status.values()):
                self._known_names = names
                if not self._wanted_devices_present(names):
                    continue
                with self._smgr:
                    if not self._running:
                        break
                    self._restart_preserving_recorders()

    def _wanted_devices_present(self, names: set[str]) -> bool:
        """True if restarting could fix at least one broken stream."""
        for key, dkey in (("cable", "cable"), ("monitor", "headphones"), ("mic", "mic"), ("loop", "headphones")):
            st = self.status[key]
            if st.state not in ("missing", "error"):
                continue
            want = self.device_names.get(dkey) or ""
            if key == "cable" and not want:
                if any(n.startswith(devmod.CABLE_INPUT_PREFIX) for n in names):
                    return True
            elif not want or want in names:
                return True
        return False

    def _restart_preserving_recorders(self) -> None:
        self._close_all()
        try:
            devmod.reinitialize()
        except Exception:
            pass
        self._open_all()
