"""jarvis_brain.py — Jarvis v5 brain (Groq edition).

v5 (2 Dec 2026): conversation memory (ask_jarvis takes history + file
context), natural-conversation system prompt, file/image upload support
(describe_uploaded_image, extract_pdf_text), and all command skills moved
behind the jarvis_skills.py registry — same triggers, same replies.

v3 brain (Groq edition).

All skills live here: Gemini chat, memory, weather, Wikipedia, fashion,
research, screen vision, reminders, alarms, app/site opening, Google
Calendar/Gmail (read-only), plus voice/text mode handling.

Groq edition (2 Dec 2026): Groq (openai/gpt-oss-120b, key in
C:\\Jarvis\\groq_key.txt) is the PRIMARY brain for plain chat — it is
much faster than Gemini. Gemini (gemini-3.5-flash-lite, key in key.txt)
is the fallback: if Groq has no key, no package, or any error, the
same prompt goes to Gemini and the reply is identical in shape.
If both fail, the usual "couldn't reach my brain" reply is returned.
All other skills are unchanged and still use their old paths.

v3 adds image generation AND editing (Pollinations.ai, free, no key):
ask_jarvis_with_media() returns (reply, image_path, image_prompt) for the
GUI, which shows images inside the chat. ask_jarvis() still returns a
plain string for the terminal/Telegram paths.

The GUI (jarvis_gui.py) and the terminal (main.py) both use ask_jarvis(),
which always returns a plain reply string. Voice output is handled through
speak_async(), which delegates to jarvis_voice.VoiceEngine (edge-tts first,
pyttsx3 fallback). If jarvis_voice cannot be imported, a small built-in
pyttsx3 fallback is used instead so the brain never breaks.
"""

import datetime
import json
import os
import threading
import time
import webbrowser

# Skill registry (v5) — dispatch only; the brain owns the skill code.
try:
    from jarvis_skills import dispatch as _dispatch_skills
    from jarvis_skills import new_registry, register
except Exception:  # pragma: no cover - jarvis_skills.py missing: use a
    # tiny inline copy of the same registry so the brain still works.
    def new_registry():
        return []

    def register(registry, name, triggers, handler):
        registry.append({"name": name, "triggers": triggers,
                         "handler": handler})
        return registry

    def _dispatch_skills(registry, command):
        low = (command or "").lower().strip()
        for skill in registry:
            try:
                matched = skill["triggers"](low, command)
            except Exception:
                matched = False
            if not matched:
                continue
            try:
                reply = skill["handler"](command)
            except Exception:
                reply = None
            if reply is not None:
                return reply
        return None

# Video generation (jarvis_video.py) — guarded, brain never breaks if missing.
try:
    from jarvis_video import create_video, is_video_request
except Exception:
    create_video = None

    def is_video_request(command):
        return False

# ---------------------------------------------------------------------------
# Paths — C:\Jarvis on Windows, ~/Jarvis anywhere else (dev/test machines).
# ---------------------------------------------------------------------------
# v4: JARVIS_DIR is the writable per-user data folder — see jarvis_paths.py.
# Dev layout (C:\Jarvis from source) still works; an installed app uses
# %APPDATA%\JARVIS. Re-exported here so other modules keep working.
from jarvis_paths import JARVIS_DIR, APP_DIR, MODEL_DIR, DATA_DIR  # noqa: E402
KEY_PATH = os.path.join(JARVIS_DIR, "key.txt")
GROQ_KEY_PATH = os.path.join(JARVIS_DIR, "groq_key.txt")
FACTS_PATH = os.path.join(JARVIS_DIR, "facts.txt")
MEMORY_PATH = os.path.join(JARVIS_DIR, "memory.txt")
REMINDERS_PATH = os.path.join(JARVIS_DIR, "reminders.txt")
SETTINGS_PATH = os.path.join(JARVIS_DIR, "jarvis_settings.json")
CREDENTIALS_PATH = os.path.join(JARVIS_DIR, "credentials.json")
TOKEN_PATH = os.path.join(JARVIS_DIR, "token.json")
SCREENSHOT_PATH = os.path.join(JARVIS_DIR, "screenshot.png")

MODEL = "gemini-3.5-flash-lite"
GROQ_MODEL = "openai/gpt-oss-120b"

# ---------------------------------------------------------------------------
# Optional imports — everything is guarded so a missing package degrades
# gracefully instead of breaking the whole brain.
# ---------------------------------------------------------------------------
try:
    from google import genai
    from google.genai import types
except Exception:  # pragma: no cover
    genai = None
    types = None

try:
    import wikipedia
except Exception:  # pragma: no cover
    wikipedia = None

try:
    import pyautogui
except Exception:  # pragma: no cover
    pyautogui = None

try:
    from googleapiclient.discovery import build
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
except Exception:  # pragma: no cover
    build = None
    InstalledAppFlow = None
    Request = None
    Credentials = None

# ---------------------------------------------------------------------------
# Voice engine — jarvis_voice.VoiceEngine if available, else a small inline
# pyttsx3 fallback with the same interface.
# ---------------------------------------------------------------------------
try:
    from jarvis_voice import VoiceEngine

    _voice = VoiceEngine()
except Exception:  # pragma: no cover
    _voice = None


class _Pyttsx3Voice:
    """Minimal fallback voice: fresh pyttsx3 engine per call + timed reveal."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._speaking = False

    def speak_async(self, text, on_word=None, on_done=None):
        self.stop()
        if not text or not text.strip():
            if on_done:
                on_done()
            return
        self._stop_event.clear()
        with self._lock:
            self._speaking = True
        words = text.split()
        interval = 1.0 / (175.0 / 60.0)

        def _timer():
            for i in range(len(words)):
                if self._stop_event.wait(interval):
                    break
                if on_word:
                    try:
                        on_word(i)
                    except Exception:
                        pass

        def _speak():
            try:
                import pyttsx3

                engine = pyttsx3.init()
                engine.setProperty("rate", 175)
                engine.say(text)
                engine.runAndWait()
            except Exception:
                # Audio failed entirely: keep the timed reveal going so the
                # GUI still shows the words, then finish normally.
                self._stop_event.wait(len(words) * interval)
            finally:
                with self._lock:
                    self._speaking = False
                if on_done:
                    try:
                        on_done()
                    except Exception:
                        pass

        threading.Thread(target=_timer, daemon=True).start()
        threading.Thread(target=_speak, daemon=True).start()

    def stop(self):
        self._stop_event.set()
        with self._lock:
            self._speaking = False

    def is_speaking(self):
        with self._lock:
            return self._speaking


if _voice is None:  # pragma: no cover
    _voice = _Pyttsx3Voice()


def speak_async(text, on_word=None, on_done=None):
    """Speak in the background. on_word(i) fires per spoken word (index into
    text.split()); on_done() fires once when speech ends or is stopped."""
    _voice.speak_async(text, on_word=on_word, on_done=on_done)


def speak(text):
    """Blocking speak (used by the terminal loop and alarms)."""
    done = threading.Event()
    speak_async(text, on_done=lambda: done.set())
    timeout = max(15.0, len(text.split()) / 2.0 + 15.0)
    done.wait(timeout=timeout)


def stop_speaking():
    """Stop any speech immediately."""
    _voice.stop()


def is_speaking():
    """True while Jarvis is speaking."""
    return _voice.is_speaking()


# ---------------------------------------------------------------------------
# Voice / chat mode — persisted in jarvis_settings.json.
# ---------------------------------------------------------------------------
VOICE_MODE = True

VOICE_TRIGGERS = ("speak to me", "switch to voice", "voice mode",
                  "assist me in voice")
CHAT_TRIGGERS = ("chat with me", "switch to text", "text mode", "chat mode",
                 "assist me in text")


def _load_settings():
    global VOICE_MODE
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        VOICE_MODE = bool(data.get("voice_mode", True))
    except Exception:
        VOICE_MODE = True


def get_voice_mode():
    return VOICE_MODE


def set_voice_mode(value):
    global VOICE_MODE
    VOICE_MODE = bool(value)
    try:
        data = {}
        if os.path.exists(SETTINGS_PATH):
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        data["voice_mode"] = VOICE_MODE
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


_load_settings()

# ---------------------------------------------------------------------------
# Gemini client (lazy — the key is read only when first needed).
# ---------------------------------------------------------------------------
_client = None


def _get_client():
    global _client
    if _client is None:
        if genai is None:
            raise RuntimeError("google-genai is not installed")
        with open(KEY_PATH, "r", encoding="utf-8") as f:
            api_key = f.read().strip()
        _client = genai.Client(api_key=api_key)
    return _client


def _ask_gemini(prompt):
    client = _get_client()
    response = client.models.generate_content(model=MODEL, contents=prompt)
    return response.text


# ---------------------------------------------------------------------------
# Groq client (lazy — the key is read only when first needed, same
# pattern as Gemini's key.txt. No key is ever hardcoded or logged.
# If groq_key.txt is missing/empty, or the `groq` package is not
# installed, Groq is simply unavailable and Gemini takes over.)
# ---------------------------------------------------------------------------
_groq_client = None
_groq_client_tried = False


def _get_groq_client():
    """Return a Groq client, or None if Groq cannot be set up."""
    global _groq_client, _groq_client_tried
    if _groq_client is not None:
        return _groq_client
    if _groq_client_tried:
        return None
    _groq_client_tried = True
    try:
        from groq import Groq
    except Exception:
        return None
    try:
        with open(GROQ_KEY_PATH, "r", encoding="utf-8") as f:
            api_key = f.read().strip()
        if not api_key:
            return None
        _groq_client = Groq(api_key=api_key)
    except Exception:
        return None
    return _groq_client


def _ask_groq(prompt, system_text=None):
    """Ask Groq for a plain-chat reply. Returns text, or None on ANY
    failure (no key, no package, rate limit, network) so the caller
    can fall back to Gemini. Never raises, never logs the key.
    `prompt` is the user message; `system_text` (v5) is the system
    prompt — conversation memory, facts and file context live there."""
    try:
        client = _get_groq_client()
        if client is None:
            return None
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system",
                 "content": system_text or
                 "You are JARVIS, a helpful AI assistant."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            # gpt-oss-120b is a reasoning model: keep reasoning low so
            # it answers fast, and count output with
            # max_completion_tokens (plain max_tokens can be eaten by
            # the hidden reasoning and return a clipped reply).
            reasoning_effort="low",
            max_completion_tokens=512,
        )
        text = response.choices[0].message.content
        if text is None:
            return None
        text = text.strip()
        return text or None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Memory — facts.txt
# ---------------------------------------------------------------------------
def load_facts():
    try:
        with open(FACTS_PATH, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _save_fact(fact):
    fact = fact.strip()
    if not fact:
        return
    try:
        os.makedirs(JARVIS_DIR, exist_ok=True)
    except Exception:
        pass
    with open(FACTS_PATH, "a", encoding="utf-8") as f:
        f.write(fact + "\n")


# ---------------------------------------------------------------------------
# Weather — wttr.in, no key needed.
# ---------------------------------------------------------------------------
def get_weather(city="Delhi"):
    import urllib.parse
    import urllib.request

    url = "https://wttr.in/%s?format=j1" % urllib.parse.quote(city)
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.load(resp)
    cond = data["current_condition"][0]
    temp = cond["temp_C"]
    desc = cond["weatherDesc"][0]["value"]
    return "In %s, it is %s degrees with %s." % (city, temp, desc)


def _parse_city(low, default="Delhi"):
    """City after ' in <city>' or ' of <city>', max 2 words."""
    city = default
    if " in " in low:
        city = low.split(" in ", 1)[1].strip()
    elif " of " in low:
        city = low.split(" of ", 1)[1].strip()
    city = " ".join(city.split()[:2]).strip("?.!,")
    return city or default


# ---------------------------------------------------------------------------
# Wikipedia
# ---------------------------------------------------------------------------
def search_wiki(topic):
    if wikipedia is None:
        return None
    try:
        wikipedia.set_user_agent("JarvisAssistant/1.0")
        results = wikipedia.search(topic)
        if not results:
            return None
        return wikipedia.summary(results[0], sentences=2, auto_suggest=False)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Fashion advice (Phase 11 skill 1)
# ---------------------------------------------------------------------------
def fashion_advice(command):
    low = command.lower()
    occasions = ["college", "party", "wedding", "date", "gym",
                 "interview", "festival", "travel"]
    occasion = next((o for o in occasions if o in low), "college")
    city = _parse_city(low)
    try:
        weather = get_weather(city)
    except Exception:
        weather = "Weather unknown."
    facts = load_facts()
    prompt = (
        "Suggest a practical, budget-friendly outfit for a college student "
        "going to a %s. Weather: %s. The user's style preferences: %s. "
        "Give top, bottom, shoes, colours and one accessory in 4-5 short "
        "lines. Use simple words." % (occasion, weather, facts or "none")
    )
    try:
        return _ask_gemini(prompt)
    except Exception:
        return "Sorry, I couldn't come up with an outfit right now, sir."


# ---------------------------------------------------------------------------
# Research (Phase 11 skill 2)
# ---------------------------------------------------------------------------
def research_topic(topic):
    topic_clean = topic.strip()
    summary = None
    if wikipedia is not None:
        try:
            wikipedia.set_user_agent("JarvisAssistant/1.0")
            results = wikipedia.search(topic_clean)
            if results:
                summary = wikipedia.summary(results[0], sentences=5,
                                            auto_suggest=False)
        except Exception:
            summary = None
    prompt = (
        "Explain %s for a college student in simple words, under 150 words. "
        "Structure: what it is, 3 key facts, why it matters. "
        "Use this reference: %s." % (topic_clean, summary or "none")
    )
    try:
        notes = _ask_gemini(prompt)
    except Exception:
        notes = summary or "Sorry, I couldn't research that right now, sir."
    safe = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else ""
                   for ch in topic_clean).strip().replace(" ", "-").lower()
    path = os.path.join(JARVIS_DIR, "research-%s.txt" % (safe or "topic"))
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(notes)
    except Exception:
        pass
    return notes


# ---------------------------------------------------------------------------
# Images — creation + editing (Phase 11 skill 3, v3).
# Free Pollinations.ai Classic API, no key needed. Free tier: 1 image per
# 45 seconds per IP, so a 402/503 means "wait a bit and try again".
#
# HONEST LIMIT, TESTED 2 Dec 2026: the free API does NOT offer true
# pixel-level editing. model=kontext returns HTTP 403 ("kontext isn't
# part of the Classic API. Use it with a Pollinations API key"), and the
# `image` parameter on the free models is not a supported edit path.
# So edit_image() RE-GENERATES the picture with a combined prompt:
#   original prompt + " — " + edit instruction
# The new picture keeps the same subject and style, but it is a fresh
# generation, not the same pixels edited. Every version is saved and
# shown in the chat, so the full history is preserved.
#
# last_image_info tracks the most recent generated image for this
# session: {"path", "prompt", "url", "time"}. The GUI restores it when
# opening an old conversation, and resets it on a new chat.
# ---------------------------------------------------------------------------
last_image_info = None


def get_last_image_info():
    """Return the most recent generated image info dict, or None."""
    return dict(last_image_info) if last_image_info else None


def set_last_image_info(info):
    global last_image_info
    last_image_info = dict(info) if info else None


def reset_image_context():
    """Forget the image being discussed (new chat)."""
    global last_image_info
    last_image_info = None


def _download_pollinations(prompt_text, filename):
    """Download one Pollinations image. Returns (path, url, error) where
    error is None on success, else one of 'busy' / 'refused' / 'empty' /
    'save' / 'unreachable'."""
    import urllib.parse
    import urllib.request

    images_dir = os.path.join(JARVIS_DIR, "images")
    try:
        os.makedirs(images_dir, exist_ok=True)
    except Exception:
        pass
    path = os.path.join(images_dir, filename)
    url = ("https://image.pollinations.ai/prompt/%s"
           "?width=1024&height=1024&nologo=true"
           % urllib.parse.quote(prompt_text))
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            content_type = resp.headers.get("Content-Type", "")
            data = resp.read()
    except Exception as _e:
        import urllib.error
        if isinstance(_e, urllib.error.HTTPError):
            try:
                _body = _e.read().decode("utf-8", "ignore")
            except Exception:
                _body = ""
            if _e.code == 402 or "FREE_LIMIT" in _body:
                return None, url, "busy"
            if _e.code == 503:
                return None, url, "busy"
            return None, url, "refused"
        return None, url, "unreachable"
    if "application/json" in content_type or data[:1] == b"{":
        return None, url, "busy"
    if len(data) < 10000:
        return None, url, "empty"
    try:
        with open(path, "wb") as f:
            f.write(data)
    except Exception:
        return None, url, "save"
    return path, url, None


def _image_error_reply(error):
    if error == "busy":
        return ("Sorry, the free image maker is busy right now, sir. "
                "Please wait 45 seconds and try again.")
    if error == "refused":
        return ("Sorry, the image maker said no, sir. "
                "Please try again with a different description.")
    if error == "empty":
        return ("Sorry, the image came back empty, sir. "
                "Please try again with a different description.")
    if error == "save":
        return "Sorry, I made the image but I couldn't save it, sir."
    return ("Sorry, I couldn't reach the image maker, sir. "
            "Please check your internet and try again.")


def create_image(prompt):
    """Generate a fresh image. Returns a plain reply string (terminal-safe).

    NOTE: no os.startfile here — v3 shows the image inside the chat.
    Use open_last_image() if the user explicitly asks to open it.
    """
    global last_image_info
    topic = (prompt or "").strip()
    if not topic:
        return "What should I draw, sir?"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    filename = "image-%s.jpg" % stamp
    path, url, error = _download_pollinations(topic, filename)
    if error:
        return _image_error_reply(error)
    last_image_info = {"path": path, "prompt": topic, "url": url,
                       "time": stamp}
    return ("I made the image, sir. Here it is. Saved as %s." % filename)


def edit_image(instruction):
    """Edit the most recently generated image (re-generation with a
    combined prompt — see the honest-limit note above). Returns a plain
    reply string. Chained edits accumulate: each edit's prompt becomes
    the base for the next one."""
    global last_image_info
    instruction = (instruction or "").strip()
    if not last_image_info:
        return ("I don't have an image to edit yet, sir. "
                "Say, for example, create an image of a lion in space first.")
    if not instruction:
        return "What should I change about the image, sir?"
    new_prompt = "%s — %s" % (last_image_info["prompt"], instruction)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    filename = "image-%s.jpg" % stamp
    path, url, error = _download_pollinations(new_prompt, filename)
    if error:
        return _image_error_reply(error)
    last_image_info = {"path": path, "prompt": new_prompt, "url": url,
                       "time": stamp}
    return "Done, sir. Here is the edited version."


def open_last_image():
    """Open the most recent image in the external viewer — ONLY when the
    user explicitly asks ('open the image')."""
    info = last_image_info
    if not info:
        return "I haven't made an image yet, sir."
    if os.name == "nt":
        try:
            os.startfile(info["path"])
        except Exception:
            return "Sorry, I couldn't open the image, sir."
    return "I opened the image for you, sir."


# ---------------------------------------------------------------------------
# Vision — describe the screen (Phase 10)
# ---------------------------------------------------------------------------
def see_screen():
    if pyautogui is None:
        return "Sorry, I can't see the screen right now, sir."
    try:
        shot = pyautogui.screenshot()
        shot.save(SCREENSHOT_PATH)
        with open(SCREENSHOT_PATH, "rb") as f:
            img_bytes = f.read()
        prompt = "Describe what is on this screen in 2-3 simple sentences."
        response = _get_client().models.generate_content(
            model=MODEL,
            contents=[types.Part.from_bytes(data=img_bytes,
                                            mime_type="image/png"), prompt])
        return response.text
    except Exception:
        return "Sorry, I couldn't see the screen, sir."


# ---------------------------------------------------------------------------
# Reminders — reminders.txt (one per line)
# ---------------------------------------------------------------------------
def _load_reminders():
    try:
        with open(REMINDERS_PATH, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    except Exception:
        return []


def _save_reminders(items):
    try:
        os.makedirs(JARVIS_DIR, exist_ok=True)
    except Exception:
        pass
    with open(REMINDERS_PATH, "w", encoding="utf-8") as f:
        for item in items:
            f.write(item + "\n")


# ---------------------------------------------------------------------------
# Alarms — in-memory list of (hour, minute); a daemon thread rings them.
# ---------------------------------------------------------------------------
alarms = []
_alarm_callback = None
_alarm_thread_started = False


def set_alarm_callback(fn):
    """Register fn(message) to be called (from the alarm thread) when an
    alarm rings. If no callback is set, the alarm is spoken instead."""
    global _alarm_callback
    _alarm_callback = fn


def parse_time(text):
    """Digits-based time parser: '638' -> 6:38, '0640' -> 6:40, '6' -> 6:00.
    am/pm only count with a leading space (' am' / ' pm'), so the 'am' in
    'alarm' can never false-match. Returns (hour, minute) or None."""
    low = text.lower()
    is_pm = " pm" in low
    is_am = " am" in low
    digits = "".join(ch for ch in low if ch.isdigit())
    if not digits:
        return None
    if len(digits) <= 2:
        hour, minute = int(digits), 0
    elif len(digits) == 3:
        hour, minute = int(digits[0]), int(digits[1:])
    elif len(digits) == 4:
        hour, minute = int(digits[:2]), int(digits[2:])
    else:
        return None
    if is_pm and hour < 12:
        hour += 12
    if is_am and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return (hour, minute)


def _format_alarm(h, m):
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return "%d:%02d %s" % (h12, m, suffix)


def alarm_checker():
    while True:
        now = datetime.datetime.now()
        due = [(h, m) for (h, m) in alarms
               if h == now.hour and m == now.minute]
        for h, m in due:
            alarms.remove((h, m))
            msg = "Alarm! It is %s, sir. Time to wake up!" % _format_alarm(h, m)
            if _alarm_callback is not None:
                try:
                    _alarm_callback(msg)
                except Exception:
                    pass
            else:
                try:
                    speak(msg)
                except Exception:
                    pass
        time.sleep(30)


def start_alarm_thread():
    global _alarm_thread_started
    if _alarm_thread_started:
        return
    _alarm_thread_started = True
    threading.Thread(target=alarm_checker, daemon=True).start()


# ---------------------------------------------------------------------------
# Hands — open apps and websites (Phase 6). The dicts are the safety lock:
# Jarvis can only open things listed here.
# ---------------------------------------------------------------------------
APPS = {"notepad": "notepad", "calculator": "calc",
        "chrome": "chrome", "paint": "mspaint"}
SITES = {"youtube": "https://www.youtube.com",
         "google": "https://www.google.com",
         "calendar": "https://calendar.google.com",
         "google calendar": "https://calendar.google.com",
         "gmail": "https://mail.google.com"}


# ---------------------------------------------------------------------------
# Google Calendar + Gmail (read-only, Phase 8)
# ---------------------------------------------------------------------------
SCOPES = ["https://www.googleapis.com/auth/calendar.readonly",
          "https://www.googleapis.com/auth/gmail.readonly"]
_google_services = None


def get_google_services():
    global _google_services
    if _google_services is not None:
        return _google_services
    if build is None:
        raise RuntimeError("Google API client is not installed")
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
    calendar = build("calendar", "v3", credentials=creds)
    gmail = build("gmail", "v1", credentials=creds)
    _google_services = (calendar, gmail)
    return _google_services


def todays_events(calendar):
    now = datetime.datetime.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    events = calendar.events().list(
        calendarId="primary",
        timeMin=start.astimezone().isoformat(),
        timeMax=end.astimezone().isoformat(),
        singleEvents=True, orderBy="startTime").execute().get("items", [])
    if not events:
        return "You have nothing on your calendar today, sir."
    lines = []
    for e in events:
        start_info = e["start"]
        if "dateTime" in start_info:
            dt = datetime.datetime.fromisoformat(start_info["dateTime"])
            when = dt.strftime("%I:%M %p").lstrip("0")
        else:
            when = "All day"
        lines.append("%s - %s" % (when, e.get("summary", "No title")))
    return "Here is your schedule for today, sir:\n" + "\n".join(lines)


def latest_emails(gmail):
    results = gmail.users().messages().list(
        userId="me", maxResults=3).execute()
    msgs = results.get("messages", [])
    if not msgs:
        return "You have no emails, sir."
    lines = []
    for m in msgs:
        full = gmail.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject"]).execute()
        headers = {h["name"]: h["value"]
                   for h in full.get("payload", {}).get("headers", [])}
        lines.append("From %s: %s" % (headers.get("From", "Unknown"),
                                      headers.get("Subject", "(no subject)")))
    return "Here are your latest emails, sir:\n" + "\n".join(lines)


# ---------------------------------------------------------------------------
# Greeting (terminal only — the GUI never greets on launch).
# ---------------------------------------------------------------------------
def greet():
    """Return 'Welcome back, <name>!' if memory.txt exists, else None."""
    try:
        with open(MEMORY_PATH, "r", encoding="utf-8") as f:
            name = f.read().strip()
        if name:
            return "Welcome back, %s!" % name
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Help text
# ---------------------------------------------------------------------------
HELP_TEXT = (
    "Here is what I can do, sir:\n"
    "- Talk: just say 'Jarvis' and then speak, or type any question.\n"
    "- Modes: say 'speak to me' for voice replies, or 'chat with me' for "
    "text-only replies. You can also switch with the Mode button.\n"
    "- Remember: say 'remember that ...' and I will never forget it.\n"
    "- Weather: ask 'what is the weather in Ahmedabad'.\n"
    "- Wikipedia: ask 'who was APJ Abdul Kalam'.\n"
    "- Open apps: say 'open notepad', 'open calculator', 'open chrome'.\n"
    "- Open sites: say 'open youtube', 'open google calendar', 'open gmail'.\n"
    "- Alarms: say 'set alarm for 6:42 AM'. Ask 'my alarms' to list them.\n"
    "- Reminders: say 'remind me to call mom'. Ask 'my reminders' to see them.\n"
    "- Calendar: ask 'what is on my calendar today'.\n"
    "- Emails: ask 'show my latest emails'.\n"
    "- Vision: ask 'what is on my screen'.\n"
    "- Fashion: ask 'suggest an outfit for college'.\n"
    "- Research: say 'research black holes' and I save notes for you.\n"
    "- Pictures: say 'create an image of a lion in space'. Then say "
    "'make it black and gold' to edit it.\n"
    "- Code: ask 'write a Python function to sort a list', 'explain this "
    "code', or 'find the bug in this code'.\n"
    "- Translate: ask 'translate good morning to Hindi'.\n"
    "- Summarise: ask 'summarise this in 3 lines' (paste the text, or "
    "attach the file).\n"
    "- Writing: ask 'help me write a short email to my teacher'.\n"
    "- Files: tap Attach to send a text file, picture, or PDF, then ask "
    "about it — for example 'what is in this file'.\n"
    "- Videos: say 'create a video of a lion in space'.\n"
    "- Stop me: say 'Jarvis' or 'stop' while I am talking.\n"
    "- Bye: say 'bye' to go back to listening. Say 'close Jarvis' to "
    "close me."
)

HELP_TRIGGERS = ("help", "what can you do", "what can you do jarvis",
                 "show commands", "commands", "your skills",
                 "what are your skills", "list your skills")


# ---------------------------------------------------------------------------
# v5 — natural conversation: system prompt, history, file context.
# ---------------------------------------------------------------------------
# One system prompt for BOTH brains (Groq system message and the top of
# the Gemini prompt): natural, short, ask one clarifying question when
# genuinely ambiguous instead of guessing, suggest one follow-up only
# when it genuinely helps. For code: complete runnable code in ONE code
# block, then a 2-line explanation.
_SYSTEM_PROMPT = (
    "You are JARVIS, a helpful AI assistant. Answer naturally, in 1-2 "
    "short sentences, like talking to a friend. Keep it quick. If a "
    "request is genuinely ambiguous, ask ONE short clarifying question "
    "instead of guessing. Suggest ONE helpful follow-up only when it "
    "genuinely helps — never on every reply. For code, give the complete "
    "runnable code in ONE code block, then a 2-line explanation."
)

_MAX_HISTORY_TURNS = 8


def _format_history(history):
    """Format the last 8 (role, text) turns as a short 'Recent
    conversation:' block. history entries are (role, text) tuples with
    role 'user' or 'jarvis'. Each turn is capped at 300 chars so the
    prompt stays small. Returns '' when there is no history."""
    if not history:
        return ""
    turns = list(history)[-_MAX_HISTORY_TURNS:]
    lines = []
    for role, text in turns:
        who = "User" if (role or "").lower() == "user" else "Jarvis"
        snippet = " ".join(str(text or "").split())[:300]
        if snippet:
            lines.append("%s: %s" % (who, snippet))
    if not lines:
        return ""
    return "Recent conversation:\n" + "\n".join(lines)


def _build_chat_parts(command, history=None, file_context=None):
    """Build (system_prompt, user_text) for a plain-chat turn.

    The system prompt carries the conversation instruction, remembered
    facts, the last 8 turns of history, and any attached file content.
    Both Groq (as its system message) and Gemini (as the top of its
    prompt) receive exactly the same context.
    file_context is {"filename": ..., "content": ...} or None.
    """
    system = _SYSTEM_PROMPT
    facts = load_facts()
    if facts:
        system += "\nThings you remember about the user:\n" + facts
    hist = _format_history(history)
    if hist:
        system += "\n" + hist
    if file_context:
        name = file_context.get("filename") or "attached file"
        content = (file_context.get("content") or "")[:8000]
        system += ("\nAttached file %s — the user is asking about "
                   "this file. Its content:\n%s" % (name, content))
    return system, command


# ---------------------------------------------------------------------------
# v5 — uploaded files: PDF text extraction + image vision.
# ---------------------------------------------------------------------------
def extract_pdf_text(path):
    """Extract the text of a PDF (pypdf, pure Python). Returns the text
    truncated to 8000 chars, or None when it cannot be read."""
    try:
        from pypdf import PdfReader
    except Exception:
        return None
    try:
        reader = PdfReader(path)
        parts = []
        for page in reader.pages:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                continue
        text = "\n".join(parts).strip()
        return text[:8000] if text else None
    except Exception:
        return None


def describe_uploaded_image(image_path, question, history=None):
    """Answer a question about an uploaded picture using Gemini vision
    (google-genai client, inline image bytes). If Gemini is unavailable
    the failure is reported honestly — never a faked description."""
    question = (question or "").strip()
    if not question:
        return "What do you want to know about this image, sir?"
    try:
        with open(image_path, "rb") as f:
            img_bytes = f.read()
    except Exception:
        return "Sorry, I couldn't open that image, sir."
    lower = image_path.lower()
    mime = "image/png"
    if lower.endswith((".jpg", ".jpeg")):
        mime = "image/jpeg"
    elif lower.endswith(".webp"):
        mime = "image/webp"
    try:
        client = _get_client()
        system, _user = _build_chat_parts(question, history=history)
        prompt = (system + "\nDescribe or answer about the attached "
                  "image. Answer in 1-2 short sentences.\nUser: " + question)
        response = client.models.generate_content(
            model=MODEL,
            contents=[types.Part.from_bytes(data=img_bytes,
                                            mime_type=mime), prompt])
        return response.text
    except Exception:
        return ("Sorry, I couldn't see that image right now, sir — "
                "Gemini is not reachable.")


# ---------------------------------------------------------------------------
# Image request detection (used by the GUI for the loading placeholder
# and by ask_jarvis for edit routing).
# ---------------------------------------------------------------------------
_IMAGE_CREATE_TRIGGERS = ("create an image of ", "create a image of ",
                          "create image of ", "make an image of ",
                          "make a image of ", "generate an image of ",
                          "generate a image of ",
                          "create a picture of ", "make a picture of ",
                          "create a new image of ", "make a new image of ",
                          "generate a new image of ",
                          "create another image of ",
                          "make another image of ",
                          "draw ")
_IMAGE_CREATE_EXACT = ("create an image", "create a image", "make an image",
                       "make a image", "generate an image",
                       "generate a image", "draw something")
_IMAGE_EDIT_PREFIXES = ("make it ", "make the ", "change it ",
                        "change the ", "add ", "remove ", "delete ",
                        "give it ", "give the ", "put ", "turn it ",
                        "make it more ", "make it look ", "edit it",
                        "edit the image", "change the image")
_IMAGE_EDIT_EXACT = ("make it more realistic", "make it realistic",
                     "remove the background", "add wings")


def is_image_create_request(command):
    low = (command or "").lower().strip()
    if low in _IMAGE_CREATE_EXACT:
        return True
    return any(low.startswith(t) for t in _IMAGE_CREATE_TRIGGERS)


def is_image_edit_request(command):
    """True when the command is an edit of the last image: a last image
    exists, the command is a short imperative about it, and it is NOT a
    fresh-create request. Without a last image, such phrases fall through
    to normal Gemini chat."""
    if not last_image_info:
        return False
    low = (command or "").lower().strip()
    if is_image_create_request(command):
        return False
    if "new image" in low or "another image" in low:
        return False
    # Guard against lookalikes: "add a reminder" / "change the alarm"
    # are not image edits.
    if "reminder" in low or "alarm" in low:
        return False
    if low in _IMAGE_EDIT_EXACT:
        return True
    return any(low.startswith(p) for p in _IMAGE_EDIT_PREFIXES)


def is_image_request(command):
    """True for any image generation or edit request."""
    return is_image_create_request(command) or is_image_edit_request(command)


def is_shutdown_command(command):
    """True only for an explicit close: 'close jarvis' or 'shutdown'.
    'bye' is NOT a shutdown — it only goes back to passive listening."""
    low = (command or "").lower().strip()
    return "close jarvis" in low or "shutdown" in low


def ask_jarvis_with_media(command, history=None, file_context=None):
    """GUI entry point. Returns (reply_text, image_path_or_None,
    image_prompt_or_None). The image is set only when this turn generated
    or edited an image; the GUI shows it in the chat bubble and stores
    it in history. The terminal/Telegram path keeps using ask_jarvis().
    history is a list of (role, text) turns; file_context is
    {"filename", "content"} for an attached file, or None.
    """
    before = dict(last_image_info) if last_image_info else None
    reply = ask_jarvis(command, history=history, file_context=file_context)
    after = last_image_info
    if after and after != before:
        return reply, after["path"], after["prompt"]
    return reply, None, None


# ---------------------------------------------------------------------------
# v5 — command skills, behind the jarvis_skills.py registry.
#
# Each skill below is the SAME branch body ask_jarvis() used to run
# inline, with the SAME trigger and the SAME reply — only the shape
# changed. Priority order is the registry order (mode first, help
# last); the first matching skill wins. A handler returning None falls
# through to the next skill. Plain chat (Groq, then Gemini) runs only
# when no skill matched.
# ---------------------------------------------------------------------------

def _skill_mode(command):
    low = command.lower().strip()
    if any(t in low for t in VOICE_TRIGGERS):
        set_voice_mode(True)
        return "Voice mode on, sir. I will speak my replies."
    if any(t in low for t in CHAT_TRIGGERS):
        set_voice_mode(False)
        return "Chat mode on, sir. I will reply by text only."
    return None


def _skill_remember(command):
    low = command.lower().strip()
    if low.startswith("remember that "):
        _save_fact(command[len("remember that "):])
        return "Got it. I'll remember that."
    if low.endswith(" remember that"):
        _save_fact(command[:-len(" remember that")])
        return "Got it. I'll remember that."
    return None


def _skill_reminders(command):
    low = command.lower().strip()
    if low.startswith("remind me to "):
        task = command[len("remind me to "):].strip()
        if task:
            items = _load_reminders()
            items.append(task)
            try:
                _save_reminders(items)
            except Exception:
                return "Sorry, I couldn't save that reminder, sir."
            return "I'll remind you to %s, sir." % task
        return "Remind you to do what, sir?"
    if "clear my reminders" in low or "delete my reminders" in low:
        try:
            if os.path.exists(REMINDERS_PATH):
                os.remove(REMINDERS_PATH)
        except Exception:
            pass
        return "Your reminders are cleared, sir."
    if "my reminders" in low:
        items = _load_reminders()
        if not items:
            return "You have no reminders, sir."
        lines = ["%d. %s" % (i + 1, item) for i, item in enumerate(items)]
        return "Here are your reminders, sir:\n" + "\n".join(lines)
    return None


def _skill_alarms(command):
    low = command.lower().strip()
    if "clear" in low or "cancel" in low:
        alarms.clear()
        return "All alarms cleared, sir."
    if "my alarms" in low or "show" in low:
        if not alarms:
            return "You have no alarms set, sir."
        lines = ["%d. %s" % (i + 1, _format_alarm(h, m))
                 for i, (h, m) in enumerate(alarms)]
        return "Your alarms, sir:\n" + "\n".join(lines)
    parsed = parse_time(command)
    if parsed is None:
        return ("Sorry, I didn't catch the alarm time, sir. Try saying, "
                "for example, set alarm for 6:42 AM.")
    alarms.append(parsed)
    return "Alarm set for %s, sir." % _format_alarm(*parsed)


def _skill_open(command):
    low = command.lower().strip()
    app = low[5:].strip()
    if app.startswith("the "):
        app = app[4:]
    if app in APPS:
        try:
            os.startfile(APPS[app])
            return "Opening %s, sir." % app
        except Exception:
            return "Sorry, I couldn't open %s, sir." % app
    if app in SITES:
        try:
            webbrowser.open(SITES[app])
        except Exception:
            pass
        return "Opening %s, sir." % app
    return "I don't know how to open that yet, sir."


def _skill_weather(command):
    low = command.lower().strip()
    city = _parse_city(low)
    try:
        return get_weather(city)
    except Exception:
        return "Sorry, I couldn't reach the weather service, sir."


def _skill_wiki(command):
    low = command.lower().strip()
    if low.startswith("who is "):
        topic = command[7:].strip()
    elif low.startswith("who was "):
        topic = command[8:].strip()
    else:
        topic = command[11:].strip()
    result = search_wiki(topic)
    if result:
        return result
    return "Sorry, I couldn't find that on Wikipedia."


def _skill_fashion(command):
    return fashion_advice(command)


def _skill_research(command):
    topic = command[len("research "):].strip()
    if not topic:
        return "What should I research, sir?"
    return research_topic(topic)


def _skill_video(command):
    if create_video is None:
        return "Sorry, the video maker file is missing, sir. Please add jarvis_video.py to C:\\Jarvis first."
    return create_video(command)


def _skill_image_create(command):
    low = command.lower().strip()
    for _trigger in _IMAGE_CREATE_TRIGGERS:
        if low.startswith(_trigger):
            topic = command[len(_trigger):].strip()
            return create_image(topic)
    if low in ("create an image", "create a image", "make an image",
               "make a image", "generate an image", "generate a image",
               "draw something"):
        return "What should I draw, sir? Say, for example, create an image of a lion in space."
    return None


def _skill_image_edit(command):
    return edit_image(command)


def _skill_open_image(command):
    return open_last_image()


def _skill_screen(command):
    return see_screen()


def _skill_calendar(command):
    try:
        calendar, _gmail = get_google_services()
        return todays_events(calendar)
    except Exception:
        return "Sorry, I couldn't reach your calendar, sir."


def _skill_email(command):
    try:
        _calendar, gmail = get_google_services()
        return latest_emails(gmail)
    except Exception:
        return "Sorry, I couldn't reach your emails, sir."


def _skill_help(command):
    return HELP_TEXT


def _build_skills():
    """Build the skill registry in priority order. To add a skill,
    add one register() line here (see jarvis_skills.py)."""
    registry = new_registry()
    register(registry, "mode",
             lambda low, cmd: any(t in low for t in VOICE_TRIGGERS)
             or any(t in low for t in CHAT_TRIGGERS),
             _skill_mode)
    register(registry, "remember",
             lambda low, cmd: low.startswith("remember that ")
             or low.endswith(" remember that"),
             _skill_remember)
    register(registry, "reminders",
             lambda low, cmd: low.startswith("remind me to ")
             or "clear my reminders" in low
             or "delete my reminders" in low
             or "my reminders" in low,
             _skill_reminders)
    register(registry, "alarms",
             lambda low, cmd: "alarm" in low,
             _skill_alarms)
    register(registry, "open",
             lambda low, cmd: low.startswith("open "),
             _skill_open)
    register(registry, "weather",
             lambda low, cmd: "weather" in low,
             _skill_weather)
    register(registry, "wiki",
             lambda low, cmd: low.startswith("who is ")
             or low.startswith("who was ")
             or low.startswith("search for "),
             _skill_wiki)
    register(registry, "fashion",
             lambda low, cmd: ("outfit" in low
                               or "what should i wear" in low
                               or "fashion" in low
                               or "design an outfit" in low
                               or "what to wear" in low),
             _skill_fashion)
    register(registry, "research",
             lambda low, cmd: low.startswith("research "),
             _skill_research)
    register(registry, "video",
             lambda low, cmd: is_video_request(cmd),
             _skill_video)
    register(registry, "image_create",
             lambda low, cmd: is_image_create_request(cmd),
             _skill_image_create)
    register(registry, "image_edit",
             lambda low, cmd: is_image_edit_request(cmd),
             _skill_image_edit)
    register(registry, "open_image",
             lambda low, cmd: ("open the image" in low
                               or "open this image" in low),
             _skill_open_image)
    register(registry, "screen",
             lambda low, cmd: ("what's on my screen" in low
                               or "what do you see" in low
                               or "look at my screen" in low),
             _skill_screen)
    register(registry, "calendar",
             lambda low, cmd: "calendar" in low or "schedule" in low,
             _skill_calendar)
    register(registry, "email",
             lambda low, cmd: "email" in low or "gmail" in low,
             _skill_email)
    register(registry, "help",
             lambda low, cmd: any(t in low for t in HELP_TRIGGERS),
             _skill_help)
    return registry


SKILLS = _build_skills()


# ---------------------------------------------------------------------------
# The brain — ask_jarvis(command, history=None, file_context=None).
# Skills first (registry order above), then Groq, then Gemini.
# history: list of (role, text) turns, last 8 used as context.
# file_context: {"filename", "content"} for an attached file, or None.
# Bye/shutdown are loop-level, NOT handled here.
# ---------------------------------------------------------------------------
def ask_jarvis(command, history=None, file_context=None):
    low = (command or "").lower().strip()
    if not low:
        return "Yes, sir?"

    if _dispatch_skills is not None:
        reply = _dispatch_skills(SKILLS, command)
        if reply is not None:
            return reply

    # --- Groq first (fast), Gemini fallback — plain chat only ---
    system_prompt, user_text = _build_chat_parts(
        command, history=history, file_context=file_context)
    groq_reply = _ask_groq(user_text, system_text=system_prompt)
    if groq_reply:
        return groq_reply
    try:
        return _ask_gemini(system_prompt + "\nUser: " + user_text)
    except Exception:
        return "Sorry, I couldn't reach my brain right now, sir."
