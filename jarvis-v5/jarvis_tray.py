"""jarvis_tray.py — Jarvis v4 system-tray + Windows Startup (NEW in v4).

Two jobs, both guarded so the app still runs if anything here fails:

1. Startup shortcut: create/remove a ``JARVIS.lnk`` in the Windows
   Startup folder that launches the app with ``--tray``. Uses only
   the standard library + a PowerShell / WScript.Shell call — no new
   package. No-op on non-Windows. Never raises.
2. System tray: a pystray icon (green "J" on black, drawn with
   Pillow) with exactly six right-click items:
   Open Jarvis / Pause Listening / Resume Listening / Settings /
   View Chat History / Exit Jarvis.
   If pystray is not installed, ``create_tray_icon`` returns None
   and the app runs windowed as before — it must never crash.

Callbacks passed to ``create_tray_icon`` are plain functions; the
tray thread calls them, so each one should hop onto the Tk UI thread
with ``app.after(0, ...)`` inside the GUI, not here.
"""

import os
import subprocess
import threading

STARTUP_SHORTCUT_NAME = "JARVIS.lnk"


def _is_windows():
    return os.name == "nt"


def get_startup_folder():
    if not _is_windows():
        return None
    appdata = os.environ.get("APPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Roaming"
    )
    return os.path.join(
        appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )


def get_startup_shortcut_path():
    folder = get_startup_folder()
    if folder is None:
        return None
    return os.path.join(folder, STARTUP_SHORTCUT_NAME)


def is_startup_enabled():
    """True if the Startup shortcut exists."""
    try:
        path = get_startup_shortcut_path()
        return bool(path and os.path.exists(path))
    except Exception:
        return False


def _powershell_create_shortcut(target, arguments, working_dir, shortcut_path):
    # Single PowerShell command; paths are passed as arguments, not
    # interpolated into a script, to avoid quoting bugs.
    ps = (
        "$WshShell = New-Object -ComObject WScript.Shell; "
        "$Shortcut = $WshShell.CreateShortcut($args[3]); "
        "$Shortcut.TargetPath = $args[0]; "
        "$Shortcut.Arguments = $args[1]; "
        "$Shortcut.WorkingDirectory = $args[2]; "
        "$Shortcut.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps,
         target, arguments, working_dir, shortcut_path],
        check=True, capture_output=True, timeout=30,
    )


def set_startup_enabled(enabled, target=None, arguments="--tray"):
    """Create or remove the Startup shortcut. Returns True on success.

    ``target`` defaults to the running exe (frozen) or python + gui
    (source). No-op / False on non-Windows. Never raises.
    """
    if not _is_windows():
        return False
    try:
        path = get_startup_shortcut_path()
        if path is None:
            return False
        if not enabled:
            if os.path.exists(path):
                os.remove(path)
            return True
        import sys
        if target is None:
            if bool(getattr(sys, "frozen", False)):
                target = sys.executable
                working_dir = os.path.dirname(sys.executable)
            else:
                # Source run: launch pythonw with the GUI script so no
                # console window flashes at login.
                import sysconfig
                pythonw = os.path.join(
                    os.path.dirname(sys.executable), "pythonw.exe")
                target = pythonw if os.path.exists(pythonw) else sys.executable
                gui = os.path.join(
                    os.path.dirname(os.path.abspath(__file__)),
                    "jarvis_gui.py")
                arguments = '"%s" %s' % (gui, arguments)
                working_dir = os.path.dirname(gui)
                _powershell_create_shortcut(
                    target, arguments, working_dir, path)
                return True
        else:
            working_dir = os.path.dirname(target)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _powershell_create_shortcut(target, arguments, working_dir, path)
        return True
    except Exception:
        return False


def ensure_startup_shortcut():
    """Create the Startup shortcut if it is missing. No-op if already
    present, on non-Windows, or on any error. Returns True if the
    shortcut exists afterwards."""
    try:
        if not _is_windows():
            return False
        if is_startup_enabled():
            return True
        return set_startup_enabled(True)
    except Exception:
        return False


def remove_startup_shortcut():
    return set_startup_enabled(False)


# ---------------------------------------------------------------------------
# Tray icon image (Pillow, green "J" on black — matches the hacker theme)
# ---------------------------------------------------------------------------
def make_tray_image(size=64):
    """Return a PIL Image for the tray icon, or None if Pillow fails."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (size, size), "#050505")
        draw = ImageDraw.Draw(img)
        draw.rectangle([2, 2, size - 3, size - 3], outline="#00ff41",
                       width=max(2, size // 16))
        try:
            font = ImageFont.truetype("consola.ttf", size // 2)
        except Exception:
            try:
                font = ImageFont.load_default(size=size // 2)
            except Exception:
                font = ImageFont.load_default()
        draw.text((size // 2, size // 2 - 2), "J", fill="#00ff41",
                  font=font, anchor="mm")
        return img
    except Exception:
        return None


def create_tray_icon(on_open, on_pause, on_resume, on_settings,
                     on_history, on_exit):
    """Start the tray icon in a daemon thread.

    Returns the pystray Icon, or None if pystray is unavailable.
    The icon runs ``Icon.run()`` in its own thread; call
    ``icon.stop()`` (from ``stop_tray_icon``) to remove it.
    Menu items are exactly: Open Jarvis, Pause Listening,
    Resume Listening, Settings, View Chat History, Exit Jarvis.
    """
    try:
        import pystray
    except Exception:
        return None
    image = make_tray_image()
    if image is None:
        return None
    try:
        menu = pystray.Menu(
            pystray.MenuItem("Open Jarvis", lambda: on_open(), default=True),
            pystray.MenuItem("Pause Listening", lambda: on_pause()),
            pystray.MenuItem("Resume Listening", lambda: on_resume()),
            pystray.MenuItem("Settings", lambda: on_settings()),
            pystray.MenuItem("View Chat History", lambda: on_history()),
            pystray.MenuItem("Exit Jarvis", lambda: on_exit()),
        )
        icon = pystray.Icon("JARVIS", image, "JARVIS", menu)
        threading.Thread(target=icon.run, daemon=True).start()
        return icon
    except Exception:
        return None


def stop_tray_icon(icon):
    """Remove the tray icon. Never raises."""
    if icon is None:
        return
    try:
        icon.stop()
    except Exception:
        pass
