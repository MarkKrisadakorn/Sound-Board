# PyInstaller spec — run from the repo root:  pyinstaller build/soundboard.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "design" / "theme.json"), "design"),
]
datas += collect_data_files("sounddevice")
datas += collect_data_files("soundfile")
binaries = collect_dynamic_libs("pyaudiowpatch") + collect_dynamic_libs("soxr") + collect_dynamic_libs("lameenc")

a = Analysis(
    [str(ROOT / "src" / "soundboard" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "pynput.keyboard._win32", "pynput.mouse._win32", "pynput._util.win32",
        "watchdog.observers.read_directory_changes", "pyaudiowpatch", "lameenc", "soxr",
        "PySide6.QtSvg", "PySide6.QtNetwork",
    ],
    excludes=[
        "tkinter", "matplotlib", "PIL", "pytest",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick", "PySide6.QtQml",
        "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtMultimedia",
        "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SoundBoard",
    icon=str(ROOT / "assets" / "app.ico"),
    console=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="SoundBoard")
