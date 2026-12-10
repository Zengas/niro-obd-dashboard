# PyInstaller spec for NiroDash (portable one-folder build). Build with: .\scripts\build.ps1
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
datas = collect_data_files("nirodash")          # i18n JSON, PID YAML, DTC table, simulator templates, icon

# Optional personal icon: assets/local/nirodash.ico (git-ignored) replaces the default icon in YOUR build only.
LOCAL_ICON = ROOT / "assets" / "local" / "nirodash.ico"
ICON = LOCAL_ICON if LOCAL_ICON.is_file() else ROOT / "assets" / "nirodash.ico"
if LOCAL_ICON.is_file():
    datas = [d for d in datas if not d[0].replace("\\", "/").endswith("assets/nirodash.ico")]
    datas.append((str(LOCAL_ICON), "nirodash/assets"))

EXCLUDES = [
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest", "hypothesis", "pytestqt",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuick3D", "PySide6.Qt3DCore",
    "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech", "PySide6.QtHttpServer", "PySide6.QtWebSockets", "PySide6.QtGraphs",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=["bleak.backends.winrt.scanner", "bleak.backends.winrt.client"],
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NiroDash",
    icon=str(ICON),
    version=str(ROOT / "packaging" / "version_info.txt"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="NiroDash", upx=False)
