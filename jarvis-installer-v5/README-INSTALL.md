# JARVIS v5 — installer project (Windows)

## HONEST LIMIT — read this first

**There is no `Setup-JARVIS-5.0.0.exe` in this folder, and none can be
produced on the Linux machine that wrote this code.** A Windows `.exe`
can only be compiled on Windows. The real installer is produced in
one of two ways, both fully set up here:

1. **GitHub Actions (recommended):** push this repo to GitHub, run the
   workflow in `.github/workflows/build-windows.yml` (or push a tag
   like `v5.0.0`), then download `Setup-JARVIS-5.0.0.exe` from the
   Actions run's artifacts.
2. **On your own Windows PC:** double-click `build.bat` in this folder.
   It installs the dependencies, downloads the Vosk model, builds
   `JARVIS.exe` with PyInstaller, then builds the installer with
   Inno Setup. Output: `Output\Setup-JARVIS-5.0.0.exe`.

## Install (once you have the installer)

1. Download `Setup-JARVIS-5.0.0.exe`.
2. Double-click it.
3. Click **Next**, choose the install location if you want (default is
   `C:\Program Files\JARVIS`), click **Next**.
4. Leave **"Start JARVIS automatically when Windows starts"** ticked
   (recommended) and tick **Desktop icon** if you want one.
5. Click **Install**, wait for the progress bar, click **Finish**.
6. JARVIS launches (ticked by default on the Finish page).

## What the installer does

- Installs JARVIS to `C:\Program Files\JARVIS` (or the folder you pick).
- Bundles Python and every library Jarvis needs — you do **not** need
  to install Python or any library yourself.
- Creates Start Menu shortcuts (JARVIS + Uninstall) and, if ticked, a
  Desktop icon.
- Creates a Startup shortcut (`JARVIS.exe --tray`) so Jarvis starts
  with Windows, silently, in the tray.
- Uninstall works like any normal app: Windows Settings → Apps →
  JARVIS → Uninstall. Uninstall removes Program Files only — it
  **does not** delete your keys, chat history or settings (see below).

## First launch

- Jarvis starts **hidden in the system tray** (small green "J" icon
  near the clock). No window pops up, no greeting.
- It is already listening. Say **"Jarvis"**, wait for the short ack
  ("Yes?" / a beep), then speak your command.
- Right-click the tray icon for: **Open Jarvis, Pause Listening,
  Resume Listening, Settings, View Chat History, Exit Jarvis**.
- **Open Jarvis** shows the chat window. **Exit Jarvis** (or saying
  **"Close Jarvis"**) closes it completely.
- While paused, Jarvis will not wake or run commands; the status
  says "Paused — right-click the tray icon to resume".

## API keys — NOT bundled, and never in the repo

The installer contains **no API keys**. After installing, put your
keys in the data folder:

- **Data folder:** `%APPDATA%\JARVIS` — press `Win+R`, type
  `%APPDATA%\JARVIS`, press Enter. (In the app: tray → Settings →
  "Open Jarvis folder".)
- `key.txt` — Gemini key (fallback brain)
- `groq_key.txt` — Groq key (fast brain + Whisper voice)
- `pollinations_key.txt` — Pollinations key (video generation only)

If you already had Jarvis in `C:\Jarvis`, the installed app copies
those key files (plus facts, memory, chat history and settings) into
`%APPDATA%\JARVIS` **once, on first run** — you do not have to
re-enter them. It never overwrites files already there.

Why `%APPDATA%` and not Program Files? Program Files is read-only
for a normal user, so keys, history, settings, images and videos
cannot be written there. The exe and the Vosk model live in Program
Files; **all user data lives in `%APPDATA%\JARVIS`**. When you run
Jarvis from source in `C:\Jarvis`, it still uses `C:\Jarvis` exactly
as before — that dev layout is unchanged (see `jarvis_paths.py`).

## What's new in v5

- **Sensitive wake word:** mic audio is boosted x3 and the speech
  threshold is lower, so a whisper or soft "Jarvis" is heard. Vosk
  partial results are checked too, so the wake word is caught
  mid-utterance. The false-trigger guards are unchanged (wake word
  must be the first word, or second after "hey"/"ok", 2s cooldown,
  only "stop" interrupts while speaking).
- **Better speech recognition:** Groq Whisper now runs with
  temperature 0.0, language English and a prompt about Indian
  English, so whispers, soft speech, pauses and accents are
  understood better. Vosk's own words are the last resort before
  "I didn't catch that". Short pauses (up to 1.4s) no longer cut a
  sentence in half.
- **Conversation memory:** Jarvis remembers the last 8 turns of the
  current chat, so follow-up questions work without repeating the
  context ("and what about tomorrow?" just works).
- **Attach files:** the **Attach** button sends a text file, picture
  or PDF. Ask about it in your next message — pictures are described
  by Gemini vision, PDFs and text files are read and answered from.
- **Code / translate / summarise / writing:** just ask — "write a
  Python function to...", "explain this code", "translate ... to
  Hindi", "summarise this", "help me write an email". No new setup
  needed; the brain already does these.
- **Modular skills:** every command skill now lives behind a small
  registry (`jarvis_skills.py`) — adding a new skill is one dict
  entry, no rewrite of the brain.

## Honest whisper limit

The v5 gain + lower threshold help soft speech a lot in a quiet
room, but offline Vosk + software gain cannot *guarantee* premium
wake-word reliability in noise — a loud TV or background conversation
can still beat it. If that ever matters enough, the planned future
option is Porcupine (Picovoice): it has a built-in `jarvis` keyword,
is far more sensitive, and needs a free Picovoice access key to set
up. It is NOT in v5 — Vosk is still the wake word here.

## If something goes wrong

- **"Wake-word model missing"** — the Vosk model folder was not
  bundled. Re-run `build.bat` (it downloads the model) or download
  `vosk-model-small-en-us-0.15.zip` from alphacephei.com/vosk/models
  and unzip it into the install folder.
- **Jarvis says "I don't have a video key yet"** — add
  `pollinations_key.txt` to `%APPDATA%\JARVIS` (see above).
- **Jarvis answers slowly** — Groq is the fast brain; if
  `groq_key.txt` is missing it silently falls back to Gemini.
- **"I couldn't read that PDF"** — the PDF may be a scanned
  image (no text inside). Try a text-based PDF, or attach a
  screenshot of the page as a picture instead.
- **Jarvis still misses a whispered "Jarvis"** — say it a little
  louder, or click the **Mic** button in the window (that always
  works). See "Honest whisper limit" above.
- **No tray icon** — pystray is bundled; if it still does not appear,
  launch `JARVIS.exe` normally (no `--tray`) and use the window.

## For developers (build layout)

- Canonical source: `../jarvis-v5/` (8 `.py` files + `jarvis.ico`).
- `requirements.txt` — pinned versions (Python 3.14).
- `jarvis.spec` — PyInstaller one-folder, windowed build.
- `setup.iss` — Inno Setup 6 script, version 5.0.0.
- `build.bat` — one-click local Windows build.
- `.github/workflows/build-windows.yml` — cloud Windows build.
- Vosk model is downloaded at build time (~40 MB); it is not in git.
- `torch` / `diffusers` are excluded from the installer on purpose
  (gigabytes, only needed for the optional local Wan video path).
