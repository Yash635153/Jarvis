"""jarvis_paths.py — Jarvis v4 path resolution (NEW in v4).

The problem this solves: the old code hardcoded ``C:\\Jarvis`` for
everything. That is fine when running from source in C:\\Jarvis, but
an installed app lives in ``C:\\Program Files\\JARVIS`` — a folder a
normal user cannot write to. Keys, chat history, settings, images
and videos must therefore live in a writable per-user folder.

Rules (in order):
1. ``JARVIS_DATA_DIR`` env var wins, if set (tests / power users).
2. Dev layout (running from source, NOT frozen): if ``C:\\Jarvis``
   exists on Windows and looks like a dev folder (it contains
   ``jarvis_brain.py`` or a key file), use ``C:\\Jarvis``.
   This keeps the existing C:\\Jarvis workflow working unchanged.
3. Frozen / installed (PyInstaller, ``sys.frozen`` is set): use
   ``%APPDATA%\\JARVIS`` on Windows, ``~/Jarvis`` elsewhere.
4. Otherwise on Windows: ``%APPDATA%\\JARVIS``; elsewhere ``~/Jarvis``.

``APP_DIR`` is where the code / exe lives (``sys._MEIPASS`` for a
one-folder PyInstaller build is the exe folder; otherwise the folder
containing this file). ``MODEL_DIR`` is where the Vosk model lives:
``APP_DIR/vosk-model-small-en-us-0.15`` first, then
``DATA_DIR/vosk-model-small-en-us-0.15``.

First-run migration (frozen only, guarded, never overwrites): if the
per-user data folder has no key files yet but ``C:\\Jarvis`` does,
copy ``key.txt``, ``groq_key.txt``, ``pollinations_key.txt``,
``facts.txt``, ``memory.txt``, ``chat_history.json`` and
``jarvis_settings.json`` across once, so an existing user does not
have to re-enter keys after installing.

No secrets are ever printed or logged here.
"""

import os
import shutil
import sys

_DEV_DIR_WINDOWS = r"C:\Jarvis"
_MIGRATE_FILES = (
    "key.txt",
    "groq_key.txt",
    "pollinations_key.txt",
    "facts.txt",
    "memory.txt",
    "chat_history.json",
    "jarvis_settings.json",
    "credentials.json",
    "token.json",
)


def _is_frozen():
    return bool(getattr(sys, "frozen", False))


def get_app_dir():
    """Folder containing the running exe / script."""
    if _is_frozen():
        # One-folder PyInstaller: exe sits next to the bundled files.
        # _MEIPASS is the temp extraction dir for one-file builds.
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _appdata_dir():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Roaming"
        )
        return os.path.join(base, "JARVIS")
    return os.path.join(os.path.expanduser("~"), "Jarvis")


def _looks_like_dev_dir(path):
    try:
        return os.path.isdir(path) and (
            os.path.exists(os.path.join(path, "jarvis_brain.py"))
            or os.path.exists(os.path.join(path, "key.txt"))
            or os.path.exists(os.path.join(path, "groq_key.txt"))
        )
    except Exception:
        return False


def get_data_dir():
    """Writable per-user data folder (keys, history, settings, media)."""
    env = os.environ.get("JARVIS_DATA_DIR", "").strip()
    if env:
        return env
    if os.name == "nt" and not _is_frozen():
        if _looks_like_dev_dir(_DEV_DIR_WINDOWS):
            return _DEV_DIR_WINDOWS
    return _appdata_dir()


def _maybe_migrate_dev_data(data_dir):
    """Frozen first run: copy existing C:\\Jarvis keys/history once.

    Only copies files that are missing in the new data folder.
    Never overwrites, never raises.
    """
    if not _is_frozen() or os.name != "nt":
        return
    try:
        if not _looks_like_dev_dir(_DEV_DIR_WINDOWS):
            return
        os.makedirs(data_dir, exist_ok=True)
        for name in _MIGRATE_FILES:
            src = os.path.join(_DEV_DIR_WINDOWS, name)
            dst = os.path.join(data_dir, name)
            if os.path.exists(src) and not os.path.exists(dst):
                shutil.copyfile(src, dst)
    except Exception:
        pass


APP_DIR = get_app_dir()
DATA_DIR = get_data_dir()
# Backwards-compatible name used all over the old code: JARVIS_DIR is
# now the *data* dir, not the code dir. Anything that reads/writes
# user data (keys, history, settings, images, videos, wake-log)
# must use JARVIS_DIR. Anything that needs the exe/model must use
# APP_DIR / MODEL_DIR.
JARVIS_DIR = DATA_DIR
_maybe_migrate_dev_data(DATA_DIR)


def get_model_dir():
    """Folder containing vosk-model-small-en-us-0.15, if present."""
    # PyInstaller one-folder builds put bundled data files under
    # _internal/ (sys._MEIPASS), NOT next to the exe — the model lives
    # at APP_DIR/_internal/vosk-model-small-en-us-0.15 there.
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(os.path.join(meipass, "vosk-model-small-en-us-0.15"))
    candidates.extend((
        os.path.join(APP_DIR, "vosk-model-small-en-us-0.15"),
        os.path.join(APP_DIR, "_internal", "vosk-model-small-en-us-0.15"),
        os.path.join(DATA_DIR, "vosk-model-small-en-us-0.15"),
    ))
    candidates = tuple(candidates)
    for cand in candidates:
        if os.path.isdir(cand):
            return cand
    # Default: the app folder location (build.bat / the installer put
    # the model there; the GUI reports "model missing" if it is not).
    return candidates[0]


MODEL_DIR = get_model_dir()


def ensure_data_dir():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except Exception:
        pass
    return DATA_DIR


def key_status():
    """Return {filename: bool-present} for the three API key files.

    Values are booleans only — key contents are never returned.
    """
    out = {}
    for name in ("key.txt", "groq_key.txt", "pollinations_key.txt"):
        try:
            path = os.path.join(DATA_DIR, name)
            out[name] = os.path.exists(path) and os.path.getsize(path) > 0
        except Exception:
            out[name] = False
    return out
