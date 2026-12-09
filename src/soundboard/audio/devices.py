"""WASAPI device discovery (by name; PortAudio indices are not stable)."""
from __future__ import annotations

from dataclasses import dataclass

import sounddevice as sd

CABLE_INPUT_PREFIX = "CABLE Input"
CABLE_OUTPUT_PREFIX = "CABLE Output"
VB_CABLE_URL = "https://vb-audio.com/Cable/"


@dataclass(frozen=True)
class DeviceInfo:
    index: int
    name: str
    max_input: int
    max_output: int
    default_samplerate: float


def is_cable(name: str) -> bool:
    return name.startswith(CABLE_INPUT_PREFIX) or name.startswith(CABLE_OUTPUT_PREFIX)


def wasapi_index() -> int | None:
    for i, api in enumerate(sd.query_hostapis()):
        if "WASAPI" in api["name"]:
            return i
    return None


def _all() -> list[DeviceInfo]:
    api = wasapi_index()
    if api is None:
        return []
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["hostapi"] != api:
            continue
        out.append(DeviceInfo(i, d["name"], int(d["max_input_channels"]),
                              int(d["max_output_channels"]), float(d["default_samplerate"])))
    return out


def list_inputs() -> list[DeviceInfo]:
    return [d for d in _all() if d.max_input > 0]


def list_outputs() -> list[DeviceInfo]:
    return [d for d in _all() if d.max_output > 0]


def find_input(name: str) -> DeviceInfo | None:
    return next((d for d in list_inputs() if d.name == name), None) if name else None


def find_output(name: str) -> DeviceInfo | None:
    return next((d for d in list_outputs() if d.name == name), None) if name else None


def find_cable() -> DeviceInfo | None:
    return next((d for d in list_outputs() if d.name.startswith(CABLE_INPUT_PREFIX)), None)


def _default(kind: str) -> DeviceInfo | None:
    api = wasapi_index()
    if api is None:
        return None
    idx = sd.query_hostapis(api)[f"default_{kind}_device"]
    devs = list_inputs() if kind == "input" else list_outputs()
    d = next((d for d in devs if d.index == idx), None)
    if d is None or is_cable(d.name):
        d = next((x for x in devs if not is_cable(x.name)), None)
    return d


def default_input() -> DeviceInfo | None:
    return _default("input")


def default_output() -> DeviceInfo | None:
    return _default("output")


def resolve(devices: dict[str, str]) -> dict[str, DeviceInfo | None]:
    """Map configured names to present devices; empty names fall back to defaults."""
    mic = find_input(devices.get("mic", "")) if devices.get("mic") else default_input()
    hp = find_output(devices.get("headphones", "")) if devices.get("headphones") else default_output()
    cable = find_output(devices.get("cable", "")) if devices.get("cable") else find_cable()
    return {"mic": mic, "headphones": hp, "cable": cable}


def reinitialize() -> None:
    """Re-scan devices. All sounddevice streams must be closed first."""
    sd._terminate()
    sd._initialize()


def fresh_device_names() -> set[str]:
    """Device names from a fresh PortAudio instance (PyAudioWPatch), without disturbing
    the running sounddevice streams. Used to notice hot-plugged devices."""
    import pyaudiowpatch as pyaudio

    pa = pyaudio.PyAudio()
    try:
        api = pa.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
        names = set()
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if d["hostApi"] == api and not d.get("isLoopbackDevice", False):
                names.add(d["name"])
        return names
    finally:
        pa.terminate()
