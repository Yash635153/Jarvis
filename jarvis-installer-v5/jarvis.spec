# -*- mode: python ; coding: utf-8 -*-
# jarvis.spec — PyInstaller spec for JARVIS v5 (one-folder, windowed).
# Run from the jarvis-installer-v5 folder:  pyinstaller jarvis.spec
# Canonical source is ../jarvis-v5/ (do NOT keep a second copy here).
# The Vosk model is bundled IF the folder exists next to the spec's
# source tree; otherwise build.bat / the GitHub workflow downloads it
# first. Keys, history and settings are NEVER bundled (see README).

import os

SPECPATH_DIR = globals().get("SPECPATH", os.getcwd())
SRC_DIR = os.path.normpath(os.path.join(SPECPATH_DIR, "..", "jarvis-v5"))
ICON = os.path.join(SRC_DIR, "jarvis.ico")
VOSK_DIR = os.path.join(SRC_DIR, "vosk-model-small-en-us-0.15")

datas = []
if os.path.isdir(VOSK_DIR):
    datas.append((VOSK_DIR, "vosk-model-small-en-us-0.15"))
else:
    print("WARNING: Vosk model folder not found at", VOSK_DIR,
          "- the built app will report 'Wake-word model missing' "
          "until the model is downloaded. Run build.bat first.")

# customtkinter ships theme files that PyInstaller must collect.
try:
    from PyInstaller.utils.hooks import collect_data_files
    datas += collect_data_files("customtkinter")
except Exception:
    pass

# Vosk MUST be collected whole (collect_all), not just hiddenimported.
# Its __init__.py loads libvosk.dll from the folder next to itself
# (os.add_dll_directory + cffi dlopen at import time). A plain
# hiddenimport leaves vosk's code inside the PYZ archive, where that
# folder does not exist on disk, so `import vosk` fails in the frozen
# app with WinError 2 on '...\_internal\vosk' and the wake word dies
# ("Voice unavailable"). collect_all copies the package files
# (including libvosk.dll + its MinGW runtime DLLs) as loose files
# under _internal/vosk/, so the folder exists and the DLL loads.
# (v4.0.0 shipped without this and broke voice on first install.)
try:
    from PyInstaller.utils.hooks import collect_all
    _vosk_datas, _vosk_binaries, _vosk_hidden = collect_all("vosk")
    datas += _vosk_datas
    _vosk_binaries_list = _vosk_binaries
except Exception:
    _vosk_binaries_list = []
    _vosk_hidden = []

a = Analysis(
    [os.path.join(SRC_DIR, "jarvis_gui.py")],
    pathex=[SRC_DIR],
    binaries=_vosk_binaries_list,
    datas=datas,
    hiddenimports=[
        "customtkinter",
        "PIL",
        "PIL.Image",
        "pystray",
        "sounddevice",
        "speech_recognition",
        "vosk",
    ] + _vosk_hidden + [
        "groq",
        "google.genai",
        "googleapiclient",
        "google_auth_oauthlib",
        "google.auth.transport.requests",
        "edge_tts",
        "pygame",
        "pyttsx3",
        "pyautogui",
        "wikipedia",
        "jarvis_brain",
        "jarvis_history",
        "jarvis_skills",
        "pypdf",
        "jarvis_voice",
        "jarvis_video",
        "jarvis_paths",
        "jarvis_tray",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # torch/diffusers are excluded on purpose: they are only for the
    # optional local Wan video path and would add gigabytes to the
    # installer. That path fails gracefully with install instructions.
    excludes=["torch", "diffusers", "transformers", "matplotlib", "scipy"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JARVIS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="JARVIS",
)
