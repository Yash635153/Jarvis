# src/ — read this first

There is NO source code copy in this folder on purpose.

**Canonical source is `../jarvis-v5/`** — that is the only copy of
`jarvis_gui.py`, `jarvis_brain.py`, `jarvis_history.py`,
`jarvis_skills.py`, `jarvis_voice.py`, `jarvis_video.py`,
`jarvis_paths.py`, `jarvis_tray.py`, `jarvis.ico` and `jarvis.png`.

`jarvis.spec` points at `../jarvis-v5/`, `setup.iss` points at
`../jarvis-v5/jarvis.ico`, and `build.bat` checks that
`../jarvis-v5/jarvis_gui.py` exists before building.

Do not paste a second copy of the .py files here — two copies will
drift, and the installer would silently ship the stale one.
