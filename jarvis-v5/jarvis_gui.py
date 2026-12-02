"""jarvis_gui.py — Jarvis v5 desktop app (CustomTkinter, hacker theme).

v5 (2 Dec 2026): sensitive wake word (x3 mic gain, peak 80, Vosk
partial results), better STT (Whisper temperature 0.0 / language en /
prompt, Vosk text as last resort, 1.4s silence endpoint), conversation
memory (last 8 turns sent to the brain), file/image/PDF attach button.

v3 desktop app (CustomTkinter, hacker theme).

- Launches straight into passive listening. No greeting on startup.
- Wake word "Jarvis" (Vosk, offline) activates voice input.
- Voice mode: replies are spoken (edge-tts) with live word-by-word text.
- Chat mode: text-only replies.
- Persistent chat history in C:\\Jarvis\\chat_history.json (sidebar).
- All UI updates from background threads go through after().

v3:
- Continuous listening: the Vosk guard thread loops forever after every
  turn; the app only closes on "Close Jarvis" (or "shutdown") or the
  window X button. "bye" only goes back to passive listening.
v3.6 (5-second listen window, 2 Dec 2026):
- After "Jarvis", if he says nothing for 5 seconds, Jarvis stops
  listening and goes back to "Listening for 'Jarvis'...". Speaking
  still extends the window normally (1.0s of silence ends a command,
  7s cap for long commands) — the 5s only applies when he is not
  speaking at all.
Groq edition (2 Dec 2026):
- Voice commands are transcribed by Groq Whisper
  (whisper-large-v3-turbo, key in C:\\Jarvis\\groq_key.txt) first —
  much faster and more accurate than Google's free recognizer.
  On ANY Groq failure (no key, no `groq` package, API error, empty
  result) it falls back silently to the old SpeechRecognition +
  Google path. The Vosk wake-word guard, 5s timeout, status flow,
  ack stripping and all v3.6 behaviour are unchanged. TTS and the
  wake word are NOT changed here (still edge-tts/pyttsx3 and Vosk).
v3.5 (wake + status fix, 2 Dec 2026):
- Status now follows the real workflow, instantly: "Listening for
  'Jarvis'..." -> "Listening..." the moment the wake word lands ->
  "Processing..." while transcribing/thinking -> "Speaking..." ->
  back to standby. No 2-3s freeze on the idle text, no flash back
  to idle mid-turn.
- Recording starts the instant the wake word lands (no ack wait, no
  audio thrown away), so the beginning of the sentence is never cut
  off. The ack plays over the recording and its words are stripped
  from the transcription. Soft speech counts now (peak 150, not 300).
- Wake rule: a variant must be one of the first two words — "at your
  service" (his own reply, a video) can no longer false-trigger, but
  "hey Jarvis" still wakes him. False wakes give up after 3s of
  silence instead of recording 7s of nothing.
- UI: the sidebar no longer rebuilds on every message (that was the
  freeze); it only rebuilds when a conversation actually changes.
v3.4 (speed + polish, 2 Dec 2026):
- Wake debounce: one wake per utterance (2s cooldown), no wake on his own
  voice while speaking (only "stop" interrupts), 1.2s echo settle after
  every turn — the repeated "Yes, sir?" is gone.
- Varied acks ("Yes?", "I'm listening.", "How can I help?", "Go ahead.",
  "What can I do for you?", "Ready.") cycled, or a short beep half the
  time (instant, no network, can't be misheard as a word).
- Faster turns: command recording ends after 1.0s of silence (was 1.5s),
  7s cap (was 8s), ack wait capped at 1.5s; scroll throttled to once
  per 0.3s so the live reveal can't spam the UI thread.
- Duplicate guard: stutters and repeated commands are collapsed and the
  same command within 10s runs only once.
v3.3 (reply-text fix, 2 Dec 2026):
- The chat sometimes showed no text while the voice kept working: the
  scroll used one internal canvas name that can silently fail, hiding
  new messages below the fold, and the live word reveal appended text
  (fragile if a callback fired twice). Now scrolling tries every
  known canvas/scrollbar and retries after layout, the reveal SETS the
  text instead of appending, and a 5s safety net shows the full reply
  text even if the live reveal stalls.
v3.2 (wake-word variants, 2 Dec 2026):
- Vosk often hears "Jarvis" as "service"/"harvis"/"jarvish", so the wake
  word now accepts those near-misses too. Every non-empty thing Vosk
  hears is logged to C:\\Jarvis\\wake-log.txt so a still-missed wake
  word can be diagnosed from the real heard word.
v3.1 (wake-word fix, 2 Dec 2026):
- On wake Jarvis now says "Yes, sir?" first (the cue to speak), and the
  command is recorded until you stop speaking (up to 8s), not a fixed
  5s window. The Vosk recognizer is rebuilt fresh after every turn.
- Images in chat: generated/edited pictures appear inside chat bubbles
  (max 380px wide), stay in history, click to enlarge, Save button to
  keep a copy. Image generation runs in a background thread with a
  "Generating image..." placeholder so the window never freezes.
- Image editing: follow-ups like "make it black and gold" edit the most
  recent image (brain re-generates with the combined prompt; see
  jarvis_brain.py for the honest limit). The new version appears below
  the previous one.

Run:  .\\venv\\Scripts\\python.exe jarvis_gui.py   (from C:\\Jarvis)
"""

import datetime
import os
import queue
import shutil
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import argparse
import sys

import customtkinter as ctk

from jarvis_paths import DATA_DIR, MODEL_DIR
from jarvis_tray import (
    create_tray_icon,
    ensure_startup_shortcut,
    is_startup_enabled,
    set_startup_enabled,
    stop_tray_icon,
)

try:
    from PIL import Image
except Exception:  # pragma: no cover - Pillow ships with customtkinter
    Image = None

from jarvis_brain import (
    JARVIS_DIR,
    ask_jarvis,
    ask_jarvis_with_media,
    describe_uploaded_image,
    extract_pdf_text,
    get_voice_mode,
    is_image_request,
    is_shutdown_command,
    is_speaking,
    reset_image_context,
    set_alarm_callback,
    set_last_image_info,
    set_voice_mode,
    speak_async,
    start_alarm_thread,
    stop_speaking,
)
from jarvis_history import (
    add_message,
    delete_conversation,
    get_conversation,
    list_conversations,
    new_conversation,
)

# ---------------------------------------------------------------------------
# Hacker theme
# ---------------------------------------------------------------------------
BG = "#050505"
PANEL = "#0d0d0d"
PANEL2 = "#0a0a0a"
TEXT = "#00ff41"
DIM = "#00aa2e"
ACCENT = "#00ff66"
BORDER = "#003300"
FADE = ["#005511", "#00801e", "#00aa2e", "#00cc33", "#00ff41"]

FONT_CHAT = ("Consolas", 13)
FONT_HEADER = ("Consolas", 12, "bold")
FONT_STATUS = ("Consolas", 11)
FONT_SMALL = ("Consolas", 10)
FONT_TITLE = ("Consolas", 16, "bold")

# MODEL_DIR already IS the model folder itself (jarvis_paths.get_model_dir
# returns .../vosk-model-small-en-us-0.15), so do NOT join the folder name
# again — the old line built a doubled path that can never exist.
VOSK_MODEL_PATH = MODEL_DIR

# v5 — sensitive wake word / soft speech.
# _amplify() boosts quiet mic audio x3 (int16, clamped so loud sounds
# never clip) BEFORE Vosk hears it and BEFORE the recorded wav is sent
# to Whisper, so a whisper or soft "Jarvis" is heard at all. It is used
# in exactly two places: the wake-word check and the command recording
# (both consume the same mic stream), never twice on the same chunk.
# SPEECH_PEAK 150 -> 80: soft speech now counts as speech. Honest
# limit: gain helps a lot in a quiet room, but no offline wake word is
# as reliable as a premium assistant in a noisy room.
def _amplify(chunk, gain=3.0):
    """Amplify one int16 mono audio chunk by `gain`, clamped to the
    int16 range. Silence stays silence (0 * gain == 0)."""
    if not chunk:
        return chunk
    import array as _array
    samples = _array.array("h")
    samples.frombytes(chunk)
    out = _array.array("h")
    for s in samples:
        v = int(s * gain)
        if v > 32767:
            v = 32767
        elif v < -32768:
            v = -32768
        out.append(v)
    return out.tobytes()


SPEECH_PEAK = 80          # v5: was 150 — soft speech counts now
SILENCE_ENDPOINT = 1.4    # v5: was 1.0s — short pauses no longer cut a sentence
COMMAND_CAP = 7.0         # unchanged: longest a command can run
NO_SPEECH_TIMEOUT = 5.0   # unchanged: wake with no speech gives up after 5s

# Groq Whisper (voice commands). Key file follows the same pattern as
# the brain's key.txt / groq_key.txt — never hardcoded, never logged.
# If the file or the `groq` package is missing, transcription falls
# back to SpeechRecognition + Google, exactly as before.
GROQ_KEY_PATH = os.path.join(JARVIS_DIR, "groq_key.txt")
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"

# Wake-word variants: the offline Vosk model often hears "Jarvis" as
# "service" / "harvis" / "jarvish" (same thing happened with Google's
# speech-to-text in Lesson 14). Accepting the near-misses makes the wake
# word work with his real pronunciation. A false wake is harmless — the
# app just says "Yes, sir?" and listens for a command that never comes.
WAKE_VARIANTS = ("jarvis", "service", "harvis", "jarvish", "javis",
                 "darvis", "garvis", "travis", "jarvis.")

# Wake ack phrases, cycled so "Yes, sir?" never repeats back-to-back.
# Half the time the ack is a short beep instead (see _wake_ack).
WAKE_ACKS = ("Yes?", "I'm listening.", "How can I help?", "Go ahead.",
             "What can I do for you?", "Ready.")

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


def _now_time():
    return datetime.datetime.now().strftime("%H:%M")


# The ack phrases _wake_ack can speak. The ack plays over the command
# recording now, so Google hears it at the start of the command.
_ACK_PHRASES = (
    ("yes",), ("yes", "sir"), ("i'm", "listening"),
    ("how", "can", "i", "help"), ("go", "ahead"),
    ("what", "can", "i", "do", "for", "you"), ("ready",),
)


def _normalize_command(text, strip_ack=True):
    """Clean up a heard command so one command runs once.

    Drops a leading wake word, strips ONE leading ack phrase (the ack
    plays over the recording, so Google hears it first), collapses
    consecutive duplicate words (stutters / double hears), and cuts a
    whole command that repeats itself back-to-back in half. Used for
    the dedupe key and for the command actually sent to the brain.
    Pass strip_ack=False for typed text (no ack was spoken).
    """
    words = (text or "").strip().split()
    while words and words[0].lower().rstrip(".") in (
            "jarvis", "service", "harvis", "jarvish", "javis",
            "darvis", "garvis", "travis"):
        words = words[1:]
    if strip_ack:
        # One phrase only: the ack is a single phrase, and the user's
        # own first words must survive (e.g. his "yes" after "Yes?").
        low = [w.lower().rstrip("?.!") for w in words]
        for phrase in _ACK_PHRASES:
            k = len(phrase)
            if low[:k] == list(phrase):
                words = words[k:]
                break
    out = []
    for w in words:
        if not out or out[-1].lower() != w.lower():
            out.append(w)
    n = len(out)
    if n >= 4 and n % 2 == 0:
        half = n // 2
        if [w.lower() for w in out[:half]] == [w.lower() for w in out[half:]]:
            out = out[:half]
    return " ".join(out)


class JarvisApp(ctk.CTk):
    def __init__(self, start_hidden=False):
        super().__init__()
        self._start_hidden = bool(start_hidden)
        self._paused = threading.Event()
        self._tray_icon = None
        self._settings_win = None
        self.title("JARVIS")
        self.geometry("950x680")
        self.minsize(800, 550)
        self.configure(fg_color=BG)

        # --- state ---
        self.current_conv = None
        self._busy = False
        self._queue = []            # typed/voice commands waiting their turn
        self._pending_replies = []  # fixed replies (alarms) waiting their turn
        self._thinking_frame = None
        self._thinking_label = None
        self._thinking_token = None
        self._image_loading_frame = None
        self._image_loading_label = None
        self._image_loading_token = None
        self._image_cache = {}      # path -> CTkImage (kept alive on purpose)
        self._live = None           # live-reveal state while speaking
        self._interrupted = False
        self._closing = False
        self._status_text = "Listening for 'Jarvis'..."
        self._dot_on = True
        self._stop_guard = threading.Event()
        self._manual_wake = threading.Event()
        self._last_wake_time = 0.0   # debounce: one wake per utterance
        self._last_speak_end = 0.0   # speaker-echo settle after a turn
        self._last_command_key = ""  # duplicate-command guard
        self._last_command_time = 0.0
        self._ack_index = 0          # cycles the varied wake acks
        self._last_ack_spoken = False  # was the last ack spoken (not a beep)?
        self._sidebar_sig = None     # skip sidebar rebuilds when unchanged
        self._last_scroll_time = 0.0 # scroll throttle (live reveal)
        self._turn_file_context = None  # v5: attached file for this turn
        self._turn_image_path = None    # v5: attached image for this turn
        self._pending_file = None       # v5: file waiting for a question
        self._pending_image_path = None # v5: image waiting for a question

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=0)

        self._build_sidebar()
        self._build_main()
        self._build_status_bar()
        self._build_bottom_bar()

        # --- history: open the most recent conversation, or start fresh ---
        convs = list_conversations()
        if convs:
            self.current_conv = convs[0]
            self._render_conversation(convs[0])
        else:
            self.current_conv = new_conversation()
        self._refresh_sidebar()
        self._refresh_mode_ui()
        self._set_status("Listening for 'Jarvis'...")
        self.after(600, self._pulse_dot)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # v4: silent tray start — no window, no greeting, guard listens
        # at once. Both calls are guarded and never crash the app.
        try:
            ensure_startup_shortcut()
        except Exception:
            pass
        try:
            self._start_tray()
        except Exception:
            pass
        if self._start_hidden:
            try:
                self.withdraw()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0,
                                    width=230)
        self.sidebar.grid(row=0, column=0, rowspan=3, sticky="nsew")
        self.sidebar.grid_propagate(False)

        title = ctk.CTkLabel(self.sidebar, text="J.A.R.V.I.S.",
                             font=FONT_TITLE, text_color=TEXT)
        title.pack(padx=12, pady=(14, 0), anchor="w")
        sub = ctk.CTkLabel(self.sidebar, text="> desktop assistant_",
                           font=FONT_SMALL, text_color=DIM)
        sub.pack(padx=12, pady=(0, 10), anchor="w")

        new_btn = ctk.CTkButton(
            self.sidebar, text="+ New Chat", command=self._new_chat,
            fg_color=PANEL2, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER, height=34)
        new_btn.pack(padx=12, pady=(0, 10), fill="x")

        chats_lbl = ctk.CTkLabel(self.sidebar, text="CHATS",
                                 font=FONT_SMALL, text_color=DIM)
        chats_lbl.pack(padx=12, anchor="w")

        self.chat_list = ctk.CTkScrollableFrame(
            self.sidebar, fg_color=PANEL, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=DIM)
        self.chat_list.pack(fill="both", expand=True, padx=4, pady=4)

    def _build_main(self):
        self.chat_frame = ctk.CTkScrollableFrame(
            self, fg_color=BG, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=DIM)
        self.chat_frame.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)

    def _build_status_bar(self):
        bar = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, height=30)
        bar.grid(row=1, column=1, sticky="ew")
        bar.grid_propagate(False)
        self.dot_label = ctk.CTkLabel(bar, text="\u25cf", font=FONT_STATUS,
                                      text_color=ACCENT, width=20)
        self.dot_label.pack(side="left", padx=(10, 2))
        self.status_label = ctk.CTkLabel(bar, text=self._status_text,
                                         font=FONT_STATUS, text_color=DIM,
                                         anchor="w")
        self.status_label.pack(side="left", fill="x", expand=True)
        self.mode_label = ctk.CTkLabel(bar, text="VOICE", font=FONT_HEADER,
                                       text_color=ACCENT)
        self.mode_label.pack(side="right", padx=12)

    def _build_bottom_bar(self):
        bar = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        bar.grid(row=2, column=1, sticky="ew", padx=6, pady=(0, 10))
        bar.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            bar, placeholder_text="Type a message... (no wake word needed)",
            font=FONT_CHAT, fg_color=PANEL2, border_color=BORDER,
            text_color=TEXT, placeholder_text_color=DIM, corner_radius=8,
            height=40)
        self.entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.entry.bind("<Return>", lambda e: self._send_typed())

        send_btn = ctk.CTkButton(
            bar, text="Send", command=self._send_typed, width=70, height=40,
            fg_color=PANEL, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER)
        send_btn.grid(row=0, column=1, padx=(0, 6))

        mic_btn = ctk.CTkButton(
            bar, text="Mic", command=self._mic_pressed, width=60, height=40,
            fg_color=PANEL, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER)
        mic_btn.grid(row=0, column=2, padx=(0, 6))

        attach_btn = ctk.CTkButton(
            bar, text="Attach", command=self._attach_file, width=70,
            height=40, fg_color=PANEL, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER)
        attach_btn.grid(row=0, column=3, padx=(0, 6))

        self.mode_btn = ctk.CTkButton(
            bar, text="MODE: VOICE", command=self._toggle_mode,
            width=120, height=40, fg_color=PANEL, hover_color=BORDER,
            text_color=TEXT, border_color=ACCENT, border_width=1,
            corner_radius=8, font=FONT_HEADER)
        self.mode_btn.grid(row=0, column=4)

    # ------------------------------------------------------------------
    # Status / animation helpers
    # ------------------------------------------------------------------
    def _set_status(self, text):
        self._status_text = text
        try:
            self.status_label.configure(text=text)
        except Exception:
            pass

    def _pulse_dot(self):
        try:
            if not self.winfo_exists():
                return
            if self._status_text.startswith("Listening"):
                col = ACCENT if self._dot_on else "#005511"
                self._dot_on = not self._dot_on
                self.dot_label.configure(text_color=col)
            else:
                self.dot_label.configure(text_color=ACCENT)
        except Exception:
            pass
        try:
            self.after(600, self._pulse_dot)
        except Exception:
            pass

    def _scroll_to_bottom(self):
        """Scroll the chat to the newest message.

        Tries every way CustomTkinter exposes the scroll position, because
        the internal canvas name differs between versions and a silent
        failure here hides every new message below the fold (the chat
        looks frozen while the voice keeps working). Retries once after
        layout settles.
        """
        # Throttle: at most once per 0.3s — the live reveal calls this
        # on every word, and each call also schedules a retry.
        now = time.monotonic()
        if now - self._last_scroll_time < 0.3:
            return
        self._last_scroll_time = now
        try:
            self.chat_frame.update_idletasks()
        except Exception:
            pass
        scrolled = False
        for target in (getattr(self.chat_frame, "_parent_canvas", None),
                       getattr(self.chat_frame, "_canvas", None),
                       self.chat_frame):
            try:
                if target is not None and hasattr(target, "yview_moveto"):
                    target.yview_moveto(1.0)
                    scrolled = True
                    break
            except Exception:
                continue
        if not scrolled:
            try:
                sb = getattr(self.chat_frame, "_scrollbar", None)
                if sb is not None:
                    sb.set(1.0, 1.0)
            except Exception:
                pass
        # Layout can shift after images/widgets settle — try once more.
        try:
            self.after(300, self._scroll_to_bottom_once)
        except Exception:
            pass

    def _scroll_to_bottom_once(self):
        try:
            self.chat_frame.update_idletasks()
            canvas = getattr(self.chat_frame, "_parent_canvas", None)
            if canvas is not None:
                canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _fade_in(self, label, step=0):
        try:
            if not label.winfo_exists():
                return
            if step < len(FADE):
                label.configure(text_color=FADE[step])
                self.after(50, lambda: self._fade_in(label, step + 1))
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Sidebar / history
    # ------------------------------------------------------------------
    def _refresh_sidebar(self):
        # Rebuilding the whole list on every message freezes the UI for
        # a beat. Skip it unless a conversation (or the selection)
        # actually changed.
        try:
            convs = list_conversations()
        except Exception:
            return
        current_id = (self.current_conv or {}).get("id")
        sig = (current_id, tuple((c.get("id"), c.get("title"))
                                 for c in convs))
        if sig == self._sidebar_sig:
            return
        self._sidebar_sig = sig
        try:
            for child in self.chat_list.winfo_children():
                child.destroy()
        except Exception:
            return
        for conv in convs:
            self._sidebar_item(conv)

    def _sidebar_item(self, conv):
        current = (self.current_conv is not None
                   and conv.get("id") == self.current_conv.get("id"))
        item = ctk.CTkFrame(
            self.chat_list, fg_color=PANEL2,
            border_color=ACCENT if current else BORDER, border_width=1,
            corner_radius=8)
        item.pack(fill="x", padx=4, pady=4)

        title = (conv.get("title") or "New chat")[:28]
        title_lbl = ctk.CTkLabel(item, text=title, font=FONT_CHAT,
                                 text_color=TEXT, anchor="w")
        title_lbl.pack(side="left", padx=8, pady=6, fill="x", expand=True)

        created = (conv.get("created") or "")[:10]
        date_lbl = ctk.CTkLabel(item, text=created, font=FONT_SMALL,
                                text_color=DIM)
        date_lbl.pack(side="left", padx=2)

        del_btn = ctk.CTkButton(
            item, text="\u00d7", width=24, height=24,
            fg_color="transparent", hover_color="#330000", text_color=DIM,
            font=FONT_HEADER, corner_radius=6,
            command=lambda cid=conv["id"]: self._delete_conversation(cid))
        del_btn.pack(side="right", padx=4)

        for widget in (item, title_lbl, date_lbl):
            widget.bind("<Button-1>",
                        lambda e, cid=conv["id"]: self._open_conversation(cid))

    def _open_conversation(self, conv_id):
        conv = get_conversation(conv_id)
        if conv is None:
            return
        self.current_conv = conv
        self._render_conversation(conv)
        self._refresh_sidebar()
        # Restore which image this conversation was discussing, so a
        # follow-up like "make it red" edits the right picture.
        last = None
        for msg in conv.get("messages", []):
            if msg.get("image"):
                last = {"path": msg["image"],
                        "prompt": msg.get("image_prompt") or "",
                        "url": "", "time": msg.get("time", "")}
        if last:
            set_last_image_info(last)
        else:
            reset_image_context()

    def _new_chat(self):
        reset_image_context()
        self.current_conv = new_conversation()
        self._clear_chat_area()
        self._refresh_sidebar()
        self._set_status("Listening for 'Jarvis'...")

    def _delete_conversation(self, conv_id):
        if not messagebox.askyesno(
                "Delete chat",
                "Delete this conversation? This cannot be undone."):
            return
        was_current = (self.current_conv is not None
                       and self.current_conv.get("id") == conv_id)
        delete_conversation(conv_id)
        if was_current:
            convs = list_conversations()
            if convs:
                self.current_conv = convs[0]
                self._render_conversation(convs[0])
            else:
                self.current_conv = new_conversation()
                self._clear_chat_area()
        self._refresh_sidebar()

    def _clear_chat_area(self):
        try:
            for child in self.chat_frame.winfo_children():
                child.destroy()
        except Exception:
            pass

    def _render_conversation(self, conv):
        self._clear_chat_area()
        for msg in conv.get("messages", []):
            when = ""
            try:
                when = datetime.datetime.fromisoformat(
                    msg.get("time", "")).strftime("%H:%M")
            except Exception:
                pass
            self._add_bubble(msg.get("role", "jarvis"),
                             msg.get("text", ""), when,
                             image=msg.get("image")
                             or msg.get("attachment_image"),
                             image_prompt=msg.get("image_prompt"),
                             file_name=msg.get("file"))
        self._scroll_to_bottom()

    # ------------------------------------------------------------------
    # Chat bubbles
    # ------------------------------------------------------------------
    def _add_bubble(self, role, text, time_str, image=None,
                    image_prompt=None, file_name=None):
        """Render one message bubble. Returns (frame, text_label).

        If image is a local file path, the picture is shown INSIDE the
        bubble (max 380px wide, aspect kept), with its prompt and a Save
        button below it. Click the picture to see it larger. A missing
        image file shows a graceful note instead of crashing.
        """
        is_user = (role == "user")
        frame = ctk.CTkFrame(self.chat_frame, fg_color=PANEL,
                             border_color=ACCENT if is_user else BORDER,
                             border_width=1, corner_radius=12)
        frame.pack(anchor="e" if is_user else "w", padx=12, pady=4)
        if image:
            self._add_image_to_bubble(frame, image, image_prompt)
        if file_name:
            attach_lbl = ctk.CTkLabel(frame, text="Attached: " + file_name,
                                      font=FONT_SMALL, text_color=DIM)
            attach_lbl.pack(padx=10, pady=(8, 0), anchor="w")
        label = ctk.CTkLabel(frame, text=text, font=FONT_CHAT,
                             text_color=TEXT, wraplength=520, justify="left",
                             anchor="w")
        label.pack(padx=10, pady=(8, 2), anchor="w")
        if time_str:
            stamp = ctk.CTkLabel(frame, text=time_str, font=FONT_SMALL,
                                 text_color=DIM)
            stamp.pack(padx=10, pady=(0, 6),
                       anchor="e" if is_user else "w")
        self._fade_in(label)
        self.after(30, self._scroll_to_bottom)
        return frame, label

    def _add_image_to_bubble(self, frame, image_path, image_prompt):
        """Insert a picture (or a graceful fallback) into a bubble."""
        if Image is None:
            note = ctk.CTkLabel(frame, text="Image preview unavailable",
                                font=FONT_CHAT, text_color=DIM)
            note.pack(padx=10, pady=(8, 2), anchor="w")
            return
        try:
            pil = Image.open(image_path)
        except Exception:
            note = ctk.CTkLabel(frame, text="Image file not found",
                                font=FONT_CHAT, text_color=DIM)
            note.pack(padx=10, pady=(8, 2), anchor="w")
            return
        max_w = 380
        w, h = pil.size
        if w > max_w:
            h = int(h * max_w / w)
            w = max_w
        try:
            thumb = pil.resize((w, h), Image.LANCZOS)
        except Exception:
            thumb = pil
        ctk_img = ctk.CTkImage(light_image=thumb, dark_image=thumb,
                               size=(w, h))
        # Keep a reference so tkinter does not garbage-collect the image.
        self._image_cache[image_path] = ctk_img
        img_label = ctk.CTkLabel(frame, text="", image=ctk_img)
        img_label.pack(padx=10, pady=(8, 2), anchor="w")
        img_label.bind("<Button-1>",
                       lambda e, p=image_path, pr=image_prompt:
                       self._show_image_full(p, pr))
        if image_prompt:
            cap = ctk.CTkLabel(frame, text=image_prompt, font=FONT_SMALL,
                               text_color=DIM, wraplength=380, justify="left",
                               anchor="w")
            cap.pack(padx=10, pady=(0, 2), anchor="w")
        save_btn = ctk.CTkButton(
            frame, text="Save image",
            command=lambda p=image_path: self._save_image_copy(p),
            fg_color=PANEL2, hover_color=BORDER, text_color=DIM,
            border_color=BORDER, border_width=1, corner_radius=8,
            font=FONT_SMALL, height=26, width=90)
        save_btn.pack(padx=10, pady=(0, 6), anchor="w")

    def _show_image_full(self, image_path, image_prompt=None):
        """Open a larger view of the image in a popup window."""
        if Image is None:
            messagebox.showinfo("Jarvis", "Sorry, I can't show images.")
            return
        try:
            pil = Image.open(image_path)
        except Exception:
            messagebox.showinfo("Jarvis", "Sorry, that image file is gone.")
            return
        top = ctk.CTkToplevel(self)
        top.title((image_prompt or "Image")[:60])
        top.configure(fg_color=BG)
        sw = top.winfo_screenwidth() - 80
        sh = top.winfo_screenheight() - 140
        w, h = pil.size
        scale = min(1.0, min(900, sw) / w, min(900, sh) / h)
        if scale < 1.0:
            pil = pil.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
            w, h = pil.size
        top.geometry("%dx%d" % (w + 24, h + 110))
        ctk_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(w, h))
        self._image_cache["full:" + image_path] = ctk_img
        lbl = ctk.CTkLabel(top, text="", image=ctk_img)
        lbl.pack(padx=12, pady=12)
        btn_row = ctk.CTkFrame(top, fg_color=BG)
        btn_row.pack(pady=(0, 12))
        save_btn = ctk.CTkButton(
            btn_row, text="Save a copy",
            command=lambda: self._save_image_copy(image_path),
            fg_color=PANEL, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER, height=34)
        save_btn.pack(side="left", padx=6)
        close_btn = ctk.CTkButton(
            btn_row, text="Close", command=top.destroy,
            fg_color=PANEL, hover_color=BORDER, text_color=TEXT,
            border_color=ACCENT, border_width=1, corner_radius=8,
            font=FONT_HEADER, height=34)
        close_btn.pack(side="left", padx=6)

    def _save_image_copy(self, image_path):
        """Save a copy of a generated image where the user chooses."""
        if not image_path or not os.path.exists(image_path):
            messagebox.showinfo("Jarvis", "Sorry, that image file is gone.")
            return
        dest = filedialog.asksaveasfilename(
            initialfile=os.path.basename(image_path),
            initialdir=os.path.join(os.path.expanduser("~"), "Downloads"),
            defaultextension=".jpg",
            filetypes=[("JPEG image", "*.jpg"),
                       ("PNG image", "*.png"),
                       ("All files", "*.*")])
        if not dest:
            return
        try:
            shutil.copyfile(image_path, dest)
        except Exception:
            messagebox.showinfo("Jarvis",
                                "Sorry, I couldn't save that image.")
            return
        self._set_status("Image saved.")
        self.after(2500, lambda: self._set_status(
            "Listening for 'Jarvis'..."))

    def _add_user_message(self, text, file_name=None, file_preview=None,
                          attachment_image=None):
        self._add_bubble("user", text, _now_time(),
                         image=attachment_image, file_name=file_name)
        if self.current_conv is not None:
            add_message(self.current_conv["id"], "user", text,
                        file_name=file_name, file_preview=file_preview,
                        attachment_image=attachment_image)
            self._refresh_sidebar()

    # ------------------------------------------------------------------
    # Thinking indicator
    # ------------------------------------------------------------------
    def _show_thinking(self):
        self._hide_thinking()
        frame, label = self._add_bubble("jarvis", "Processing...", "")
        self._thinking_frame = frame
        self._thinking_label = label
        token = object()
        self._thinking_token = token
        self._animate_thinking(token, 0)

    def _animate_thinking(self, token, n):
        if token is not self._thinking_token or self._thinking_label is None:
            return
        try:
            if not self._thinking_label.winfo_exists():
                return
            self._thinking_label.configure(
                text="Processing" + "." * (1 + (n % 3)))
        except Exception:
            return
        self.after(400, lambda: self._animate_thinking(token, n + 1))

    def _hide_thinking(self):
        self._thinking_token = None
        if self._thinking_frame is not None:
            try:
                self._thinking_frame.destroy()
            except Exception:
                pass
            self._thinking_frame = None
            self._thinking_label = None

    # ------------------------------------------------------------------
    # Image loading placeholder ("Generating image..." while the
    # background thread downloads the picture — the window never freezes)
    # ------------------------------------------------------------------
    def _show_image_loading(self):
        self._hide_image_loading()
        frame, label = self._add_bubble("jarvis", "Generating image...", "")
        self._image_loading_frame = frame
        self._image_loading_label = label
        token = object()
        self._image_loading_token = token
        self._animate_image_loading(token, 0)

    def _animate_image_loading(self, token, n):
        if (token is not self._image_loading_token
                or self._image_loading_label is None):
            return
        try:
            if not self._image_loading_label.winfo_exists():
                return
            self._image_loading_label.configure(
                text="Generating image" + "." * (1 + (n % 3)))
        except Exception:
            return
        self.after(400, lambda: self._animate_image_loading(token, n + 1))

    def _hide_image_loading(self):
        self._image_loading_token = None
        if self._image_loading_frame is not None:
            try:
                self._image_loading_frame.destroy()
            except Exception:
                pass
            self._image_loading_frame = None
            self._image_loading_label = None

    # ------------------------------------------------------------------
    # Mode UI
    # ------------------------------------------------------------------
    def _refresh_mode_ui(self):
        voice = get_voice_mode()
        try:
            self.mode_label.configure(text="VOICE" if voice else "CHAT")
            self.mode_btn.configure(
                text="MODE: VOICE" if voice else "MODE: CHAT")
        except Exception:
            pass

    def _toggle_mode(self):
        set_voice_mode(not get_voice_mode())
        self._refresh_mode_ui()
        self._set_status("Voice mode on." if get_voice_mode()
                         else "Chat mode on.")
        self.after(2500, lambda: self._set_status(
            "Listening for 'Jarvis'..."))

    # ------------------------------------------------------------------
    # Input handling
    # ------------------------------------------------------------------
    def _send_typed(self):
        try:
            text = self.entry.get().strip()
        except Exception:
            return
        if not text:
            return
        self.entry.delete(0, "end")
        # v5: a file/image attached just before this message rides along.
        _fc = self._pending_file
        _ip = self._pending_image_path
        self._pending_file = None
        self._pending_image_path = None
        self._handle_user_text(text, source="typed", file_context=_fc,
                               image_path=_ip)

    # ------------------------------------------------------------------
    # v5 — Attach: text / image / PDF upload (GUI only).
    # Text files (.txt/.md/.py/.json/.csv) are read as text, truncated
    # to 8000 chars. Images (.png/.jpg/.jpeg/.webp) are shown in the
    # chat and described by Gemini vision when asked about. PDFs are
    # read with pypdf (pure Python). Only filename + first 200 chars
    # are stored in history, so history stays small; the full content
    # goes to the brain only for the turn that asks about it.
    # ------------------------------------------------------------------
    def _attach_file(self):
        path = filedialog.askopenfilename(
            title="Attach a file for Jarvis",
            filetypes=[("Text files", "*.txt *.md *.py *.json *.csv"),
                       ("Images", "*.png *.jpg *.jpeg *.webp"),
                       ("PDF files", "*.pdf"),
                       ("All files", "*.*")])
        if not path:
            return
        name = os.path.basename(path)
        lower = path.lower()
        try:
            if lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
                self._pending_image_path = path
                self._add_bubble("user", "What is in this image?",
                                 _now_time(), image=path, file_name=name)
                self._add_bubble("jarvis",
                                 "I can see the picture, sir. What do you "
                                 "want to know about it?",
                                 _now_time())
                return
            if lower.endswith(".pdf"):
                text = extract_pdf_text(path)
                if not text:
                    messagebox.showinfo(
                        "Jarvis",
                        "Sorry, I couldn't read any text from that PDF.")
                    return
                self._pending_file = {"filename": name, "content": text}
                self._add_bubble(
                    "user", "I attached %s. What is in it?" % name,
                    _now_time(), file_name=name)
                return
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                content = fh.read(8000)
            if not content.strip():
                messagebox.showinfo(
                    "Jarvis", "That file looks empty, sir.")
                return
            self._pending_file = {"filename": name, "content": content}
            self._add_bubble(
                "user", "I attached %s. What is in it?" % name,
                _now_time(), file_name=name)
        except Exception:
            messagebox.showinfo(
                "Jarvis", "Sorry, I couldn't read that file, sir.")

    def _mic_pressed(self):
        if is_speaking():
            self._barge_in()
            return
        self._manual_wake.set()
        self._set_status("Listening...")

    def _barge_in(self):
        if is_speaking():
            self._interrupted = True
            stop_speaking()
            self._set_status("Stopped. Listening for 'Jarvis'...")

    def _wake_ack(self):
        """One varied wake ack — or a short beep. Never more than one.

        Half the time it's a beep (instant, no network, and it can never
        be misheard as a word), half the time a short spoken phrase that
        cycles so it never repeats the same "Yes, sir?" twice in a row.
        In CHAT mode there is no ack; recording starts at once.
        """
        if not get_voice_mode():
            self._last_ack_spoken = False
            return
        import random
        if random.random() < 0.5:
            self._last_ack_spoken = False
            try:
                import winsound
                winsound.Beep(880, 120)
            except Exception:
                pass
            return
        self._last_ack_spoken = True
        ack = WAKE_ACKS[self._ack_index % len(WAKE_ACKS)]
        self._ack_index += 1
        try:
            speak_async(ack)
        except Exception:
            pass

    def _handle_user_text(self, text, source="typed", file_context=None,
                          image_path=None):
        text = (text or "").strip()
        if not text:
            return
        # "Close Jarvis" (or "shutdown") is the ONLY voice/typed command
        # that closes the app. "bye" only goes back to passive listening.
        if is_shutdown_command(text):
            self._shutdown_sequence()
            return
        # Duplicate guard: the same command twice within 10s is a
        # stutter / double trigger, not a new request. Skip it quietly.
        key = _normalize_command(text, strip_ack=False).lower()
        now = time.time()
        if key and key == self._last_command_key and now - self._last_command_time < 10.0:
            self._set_status("Heard that one already, sir.")
            self.after(2000, lambda: self._set_status(
                "Listening for 'Jarvis'..."))
            return
        if key:
            self._last_command_key = key
            self._last_command_time = now
        # v5: an attached file / image rides with THIS turn only. Set
        # here — after the duplicate guard — so a skipped duplicate
        # can never leave a stale file riding on the next turn.
        self._turn_file_context = file_context
        self._turn_image_path = image_path
        _fname = (file_context or {}).get("filename") if file_context else None
        _fprev = (file_context or {}).get("content", "")[:200] \
            if file_context else None
        self._add_user_message(text, file_name=_fname,
                               file_preview=_fprev,
                               attachment_image=image_path)
        self._queue.append(text)
        self._pump()

    def _conversation_history(self):
        """v5: the current conversation as [(role, text)] turns for the
        brain, newest last, excluding the just-added user message (that
        message IS the command). Old messages without text are skipped."""
        try:
            conv = None
            if self.current_conv is not None:
                conv = get_conversation(self.current_conv["id"])
            if conv is None:
                return []
            msgs = conv.get("messages", [])
            turns = [(m.get("role", "jarvis"), m.get("text", ""))
                     for m in msgs if m.get("text")]
            # Drop the trailing user message — it is this turn's command.
            if turns and turns[-1][0] == "user":
                turns = turns[:-1]
            return turns
        except Exception:
            return []

    def _pump(self):
        """Start the next queued turn (command or fixed reply)."""
        if self._busy:
            return
        if self._pending_replies:
            reply = self._pending_replies.pop(0)
            self._busy = True
            self._deliver_reply(reply)
            return
        if not self._queue:
            return
        self._busy = True
        text = self._queue.pop(0)
        # Image requests take 10-30s: show the loading placeholder NOW
        # and generate in the background thread so the window never freezes.
        image_request = is_image_request(text)
        if image_request:
            self._show_image_loading()
            self._set_status("Generating image...")
        else:
            self._show_thinking()
            self._set_status("Processing...")

        # v5: capture this turn's file/image context now — the next
        # turn must not reuse it. History is the current conversation's
        # messages (excluding the just-added user message, which is the
        # command itself), so follow-ups work without repeating context.
        _file_context = self._turn_file_context
        _image_path = self._turn_image_path
        self._turn_file_context = None
        self._turn_image_path = None
        _history = self._conversation_history()

        def _work():
            try:
                if "bye" in text.lower():
                    reply, img, img_prompt = "Goodbye, sir.", None, None
                elif _image_path and not image_request:
                    # Uploaded picture + a question about it: Gemini
                    # vision answers it (honest failure if unavailable).
                    reply = describe_uploaded_image(_image_path, text,
                                                    history=_history)
                    img, img_prompt = None, None
                elif image_request:
                    reply, img, img_prompt = ask_jarvis_with_media(
                        text, history=_history, file_context=_file_context)
                else:
                    reply = ask_jarvis(text, history=_history,
                                       file_context=_file_context)
                    img, img_prompt = None, None
            except Exception:
                reply = "Sorry, something went wrong, sir."
                img, img_prompt = None, None
            self.after(0, lambda: self._deliver_reply(reply, img, img_prompt))

        threading.Thread(target=_work, daemon=True).start()

    # ------------------------------------------------------------------
    # Reply delivery + live word-by-word text
    # ------------------------------------------------------------------
    def _deliver_reply(self, reply, image=None, image_prompt=None):
        self._hide_thinking()
        self._hide_image_loading()
        self._refresh_mode_ui()
        if self.current_conv is not None:
            add_message(self.current_conv["id"], "jarvis", reply,
                        image=image, image_prompt=image_prompt)
        if get_voice_mode():
            _frame, label = self._add_bubble("jarvis", "", _now_time(),
                                             image=image,
                                             image_prompt=image_prompt)
            self._live = {"label": label, "words": reply.split(), "next": 0,
                          "full": reply}
            self._set_status("Speaking...")
            speak_async(reply, on_word=self._voice_word,
                        on_done=self._voice_done)
            # Safety net: if the live word reveal stalls, show the full
            # reply text anyway after 5s (see _ensure_reply_text).
            self.after(5000, self._ensure_reply_text)
        else:
            self._add_bubble("jarvis", reply, _now_time(),
                             image=image, image_prompt=image_prompt)
            self._finish_turn()
        self._refresh_sidebar()

    def _voice_word(self, index):
        # Called from the voice thread — hop onto the UI thread.
        self.after(0, lambda i=index: self._reveal_to(i))

    def _reveal_to(self, index):
        live = self._live
        if not live:
            return
        label = live["label"]
        words = live["words"]
        try:
            if not label.winfo_exists():
                return
            # SET the text (don't append): safe if a word callback fires
            # twice or out of order, and the full text is never duplicated.
            upto = min(index + 1, len(words))
            if upto > live["next"]:
                live["next"] = upto
            label.configure(text=" ".join(words[:live["next"]]))
        except Exception:
            pass
        self._scroll_to_bottom()

    def _ensure_reply_text(self):
        """Safety net: if the live word reveal stalled, show the full
        reply text anyway. Never touches _busy/_live — the normal
        on_done path still finishes the turn."""
        live = self._live
        if not live:
            return
        try:
            label = live["label"]
            if label.winfo_exists() and live.get("full"):
                label.configure(text=live["full"])
        except Exception:
            pass
        self._scroll_to_bottom()

    def _voice_done(self):
        # Called from the voice thread (natural end AND stop).
        self.after(0, self._finish_speech)

    def _finish_speech(self):
        if not self._interrupted:
            live = self._live
            if live:
                try:
                    label = live["label"]
                    if label.winfo_exists():
                        label.configure(
                            text=live.get("full", " ".join(live["words"])))
                except Exception:
                    pass
        self._interrupted = False
        self._live = None
        self._finish_turn()

    def _standby_status(self):
        if self._paused.is_set():
            return "Paused — right-click the tray icon to resume"
        return "Listening for 'Jarvis'..."

    def _finish_turn(self):
        self._busy = False
        self._last_speak_end = time.time()
        self._set_status(self._standby_status())
        self._pump()

    # ------------------------------------------------------------------
    # v4: tray, pause/resume, settings
    # ------------------------------------------------------------------
    def _start_tray(self):
        """Start the tray icon (guarded: None if pystray is missing)."""
        try:
            self._tray_icon = create_tray_icon(
                on_open=lambda: self.after(0, self._show_window),
                on_pause=lambda: self.after(0, self._pause_listening),
                on_resume=lambda: self.after(0, self._resume_listening),
                on_settings=lambda: self.after(0, self._open_settings),
                on_history=lambda: self.after(0, self._view_history),
                on_exit=lambda: self.after(0, self._shutdown_sequence),
            )
        except Exception:
            self._tray_icon = None

    def _show_window(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass
        self._set_status(self._standby_status())

    def _pause_listening(self):
        self._paused.set()
        self._set_status("Paused — right-click the tray icon to resume")

    def _resume_listening(self):
        self._paused.clear()
        self._set_status("Listening for 'Jarvis'...")

    def _view_history(self):
        """Show the window focused on the chat history (sidebar)."""
        self._show_window()
        try:
            self.sidebar.focus_set()
        except Exception:
            pass

    def _open_settings(self):
        """Small Settings window: mode, key presence (never values),
        Startup on/off, Open Jarvis folder."""
        self._show_window()
        try:
            if (self._settings_win is not None
                    and self._settings_win.winfo_exists()):
                self._settings_win.lift()
                self._settings_win.focus_force()
                return
        except Exception:
            self._settings_win = None
        try:
            from jarvis_paths import key_status
            top = ctk.CTkToplevel(self)
            self._settings_win = top
            top.title("JARVIS Settings")
            top.configure(fg_color=BG)
            top.geometry("420x360")
            ctk.CTkLabel(top, text="JARVIS Settings", font=FONT_TITLE,
                         text_color=TEXT).pack(padx=16, pady=(16, 4),
                                               anchor="w")
            mode = "VOICE" if get_voice_mode() else "CHAT"
            ctk.CTkLabel(top, text="Mode: %s (use the MODE button or say "
                         "'speak to me' / 'chat with me')" % mode,
                         font=FONT_CHAT, text_color=DIM,
                         wraplength=380, justify="left").pack(
                             padx=16, pady=4, anchor="w")
            ctk.CTkLabel(top, text="Data folder: %s" % DATA_DIR,
                         font=FONT_SMALL, text_color=DIM,
                         wraplength=380, justify="left").pack(
                             padx=16, pady=4, anchor="w")
            for name, present in sorted(key_status().items()):
                ctk.CTkLabel(
                    top, text="%s: %s" % (name, "present" if present
                                          else "MISSING — add it to the "
                                          "data folder above"),
                    font=FONT_CHAT,
                    text_color=TEXT if present else "#ff5555").pack(
                        padx=16, pady=2, anchor="w")
            startup_var = tk.BooleanVar(value=is_startup_enabled())
            def _on_startup_toggle():
                try:
                    set_startup_enabled(bool(startup_var.get()))
                except Exception:
                    pass
            ctk.CTkCheckBox(top, text="Start Jarvis with Windows (tray)",
                            variable=startup_var,
                            command=_on_startup_toggle,
                            font=FONT_CHAT, text_color=TEXT,
                            fg_color=ACCENT, border_color=BORDER).pack(
                                padx=16, pady=10, anchor="w")
            def _open_folder():
                try:
                    if os.name == "nt":
                        os.startfile(DATA_DIR)
                    else:
                        import webbrowser as _wb
                        _wb.open("file://" + DATA_DIR)
                except Exception:
                    pass
            ctk.CTkButton(top, text="Open Jarvis folder",
                          command=_open_folder, fg_color=PANEL,
                          hover_color=BORDER, text_color=TEXT,
                          border_color=ACCENT, border_width=1,
                          corner_radius=8, font=FONT_HEADER,
                          height=34).pack(padx=16, pady=4, anchor="w")
            ctk.CTkButton(top, text="Close",
                          command=top.destroy, fg_color=PANEL,
                          hover_color=BORDER, text_color=TEXT,
                          border_color=ACCENT, border_width=1,
                          corner_radius=8, font=FONT_HEADER,
                          height=34).pack(padx=16, pady=8, anchor="w")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Alarms + shutdown + window close
    # ------------------------------------------------------------------
    def _on_alarm(self, message):
        # Called from the alarm thread — hop onto the UI thread.
        self.after(0, lambda: self._alarm_arrived(message))

    def _alarm_arrived(self, message):
        self._pending_replies.append(message)
        self._pump()

    def _shutdown_sequence(self):
        self._set_status("Closing Jarvis...")
        try:
            stop_speaking()
        except Exception:
            pass
        msg = "Goodbye, sir. Shutting down."
        self._add_bubble("jarvis", msg, _now_time())
        if self.current_conv is not None:
            add_message(self.current_conv["id"], "jarvis", msg)
        if get_voice_mode():
            try:
                speak_async(msg)
            except Exception:
                pass
        self.after(2500, self._on_close)

    def _on_close(self):
        if self._closing:
            return
        self._closing = True
        try:
            stop_tray_icon(self._tray_icon)
        except Exception:
            pass
        try:
            self._stop_guard.set()
        except Exception:
            pass
        try:
            stop_speaking()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Wake-word guard thread (Vosk, offline). Owns the single mic stream.
    # Wake -> 5s of audio from the same stream -> SpeechRecognition.
    # While speaking, "jarvis" or "stop" stops the speech (barge-in).
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Wake-word guard thread (Vosk, offline). Owns the single mic stream.
    # Wake -> spoken "Yes, sir?" ack -> record the command until the
    # user stops speaking (Vosk endpoint) or 8s -> SpeechRecognition.
    # While speaking, "jarvis" or "stop" stops the speech (barge-in).
    #
    # v3.1 wake fix: v3 collected a fixed 5 seconds with NO spoken ack,
    # so if you said "Jarvis" and waited for a reply before speaking,
    # the 5s window had already closed and nothing was heard — it only
    # ever worked on the very first try. Now Jarvis answers "Yes, sir?"
    # first (the cue to speak), and recording runs until you actually
    # stop speaking, up to 8s. The Vosk recognizer is also rebuilt fresh
    # after every turn, and any Vosk error is caught and retried, so one
    # bad turn can never leave wake-word detection stuck.
    # ------------------------------------------------------------------
    def _guard_loop(self):
        try:
            import array
            import json as _json
            # Frozen (installed) app: vosk loads libvosk.dll from the
            # folder next to its own __init__.py. In a PyInstaller
            # one-folder build that folder is _internal/vosk/ (bundled
            # via collect_all in jarvis.spec). Make sure Windows can
            # find those DLLs before importing vosk, or the import dies
            # with WinError 2 on '...\_internal\vosk' (v4.0.0 bug).
            if getattr(sys, "frozen", False):
                _meipass = getattr(sys, "_MEIPASS", None) or os.path.join(
                    os.path.dirname(sys.executable), "_internal")
                _vosk_dll_dir = os.path.join(_meipass, "vosk")
                if os.path.isdir(_vosk_dll_dir) and hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(_vosk_dll_dir)
                    except Exception:
                        pass
            import sounddevice as sd
            import speech_recognition as sr
            from vosk import KaldiRecognizer, Model
        except Exception as exc:  # pragma: no cover
            self.after(0, lambda: self._set_status(
                "Voice unavailable: %s" % exc))
            return
        try:
            model = Model(VOSK_MODEL_PATH)
        except Exception as exc:  # pragma: no cover
            self.after(0, lambda: self._set_status(
                "Wake-word model missing: %s" % exc))
            return

        audio_q = queue.Queue()

        def _callback(indata, frames, time_info, status):
            try:
                audio_q.put(bytes(indata))
            except Exception:
                pass

        try:
            stream = sd.InputStream(samplerate=16000, channels=1,
                                    dtype="int16", callback=_callback)
            stream.start()
        except Exception as exc:  # pragma: no cover
            self.after(0, lambda: self._set_status(
                "Microphone unavailable: %s" % exc))
            return

        def _new_recognizer():
            return KaldiRecognizer(model, 16000)

        def _peak(data):
            if not data:
                return 0
            samples = array.array("h")
            samples.frombytes(data)
            peak = 0
            for value in samples:
                if abs(value) > peak:
                    peak = abs(value)
            return peak

        def _drain():
            while not audio_q.empty():
                try:
                    audio_q.get_nowait()
                except queue.Empty:
                    break

        def _log_wake(text, woke):
            """Append what Vosk heard to wake-log.txt (debug aid).

            If the wake word still fails, this file shows exactly what
            Vosk heard when you said "Jarvis", so the variants above can
            be extended with the real word. Logging never breaks the loop.
            """
            try:
                import datetime as _dt
                line = "%s heard=%r woke=%s\n" % (
                    _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    text, woke)
                with open(os.path.join(JARVIS_DIR, "wake-log.txt"),
                          "a", encoding="utf-8") as fh:
                    fh.write(line)
            except Exception:
                pass

        def _listen_for_command(recognizer):
            """Collect one command after the wake word.

            Recording starts IMMEDIATELY — no waiting for the ack, no
            throwing audio away — so the beginning of the sentence is
            never cut off. The ack plays over the recording; its words
            are stripped from the transcription later. Stops when the
            user stops speaking (Vosk finalises the utterance, but not
            before 1.2s, so the ack itself can't end the recording),
            after 7 seconds, or after 5s with no speech at all (he
            called the name but said nothing — stop listening and go
            back to waiting for "Jarvis").
            Returns the raw audio bytes.
            """
            self.after(0, lambda: self._set_status("Listening..."))
            frames = []
            vosk_texts = []  # v5: Vosk's own words, last-resort STT
            heard_speech = False
            silence_since_speech = 0.0
            started = time.time()
            end = started + COMMAND_CAP
            while time.time() < end and not self._stop_guard.is_set():
                try:
                    chunk = audio_q.get(timeout=0.2)
                except queue.Empty:
                    chunk = None
                elapsed = time.time() - started
                if chunk is None:
                    if heard_speech:
                        silence_since_speech += 0.2
                        if (silence_since_speech >= SILENCE_ENDPOINT
                                and elapsed >= 1.2):
                            break
                    elif elapsed >= NO_SPEECH_TIMEOUT:
                        # He called the name but said nothing for 5s.
                        # Stop listening, back to waiting for "Jarvis".
                        break
                    continue
                # v5: amplify BEFORE Vosk and BEFORE the recorded wav,
                # so whispers are heard at all.
                chunk = _amplify(chunk)
                frames.append(chunk)
                if _peak(chunk) >= SPEECH_PEAK:
                    heard_speech = True
                    silence_since_speech = 0.0
                elif heard_speech:
                    silence_since_speech += 0.2
                    if (silence_since_speech >= SILENCE_ENDPOINT
                            and elapsed >= 1.2):
                        break
                elif elapsed >= NO_SPEECH_TIMEOUT:
                    # Quiet for 5s and still no speech — stop listening.
                    break
                # Vosk endpoint: the user stopped speaking. Not before
                # 1.2s, so the ack itself can't end the recording.
                try:
                    if (heard_speech and elapsed >= 1.2
                            and recognizer.AcceptWaveform(chunk)):
                        try:
                            _t = _json.loads(
                                recognizer.Result()).get("text", "")
                            if _t:
                                vosk_texts.append(_t)
                        except Exception:
                            pass
                        break
                except Exception:
                    pass
            # Any words Vosk finalised at the end of the utterance.
            try:
                _t = _json.loads(
                    recognizer.FinalResult()).get("text", "")
                if _t:
                    vosk_texts.append(_t)
            except Exception:
                pass
            return b"".join(frames), " ".join(vosk_texts).strip()

        sr_recognizer = sr.Recognizer()

        # Groq Whisper client cache for this guard thread. "tried" only
        # gates client creation (missing key/package = don't retry the
        # file read every turn); a working client is retried on every
        # command, and an API failure just falls back to Google.
        _groq = {"client": None, "tried": False}

        def _transcribe_audio(audio):
            """Transcribe recorded 16kHz mono int16 audio bytes.

            Groq Whisper first (fast, accurate); on ANY failure return
            None and the caller falls back to SpeechRecognition +
            Google. Never raises — a transcription error must never
            kill the guard loop, and the key is never logged.
            """
            try:
                if _groq["tried"] and _groq["client"] is None:
                    return None
                if _groq["client"] is None:
                    _groq["tried"] = True
                    try:
                        from groq import Groq
                    except Exception:
                        return None
                    try:
                        with open(GROQ_KEY_PATH, "r",
                                  encoding="utf-8") as fh:
                            api_key = fh.read().strip()
                    except Exception:
                        return None
                    if not api_key:
                        return None
                    _groq["client"] = Groq(api_key=api_key)
                result = _groq["client"].audio.transcriptions.create(
                    model=GROQ_WHISPER_MODEL,
                    file=("voice.wav", audio),
                    # v5: deterministic, English, and a hint about who
                    # is speaking — much better on whispers, soft
                    # speech and his Indian-English accent.
                    temperature=0.0,
                    language="en",
                    prompt="Indian English conversation with an AI "
                           "assistant named Jarvis.",
                )
                text = getattr(result, "text", None)
                if text is None:
                    return None
                text = text.strip()
                return text or None
            except Exception:
                return None

        recognizer = _new_recognizer()
        vosk_errors = 0
        while not self._stop_guard.is_set():
            if self._paused.is_set():
                # Paused: do not wake or run commands. Drain the mic
                # queue so it cannot grow while paused, then wait.
                self._manual_wake.clear()
                try:
                    while not audio_q.empty():
                        audio_q.get_nowait()
                except Exception:
                    pass
                if self._status_text != ("Paused — right-click the tray "
                                         "icon to resume"):
                    self.after(0, lambda: self._set_status(
                        "Paused — right-click the tray icon to resume"))
                time.sleep(0.2)
                continue
            woke = False
            if self._manual_wake.is_set():
                self._manual_wake.clear()
                woke = True
            else:
                try:
                    data = audio_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                # v5: amplify BEFORE Vosk so a whispered "Jarvis" is
                # heard. Partial results are already checked below, so
                # a soft wake word is caught mid-utterance, not only
                # when Vosk finalises it.
                try:
                    data = _amplify(data)
                except Exception:
                    pass
                try:
                    if recognizer.AcceptWaveform(data):
                        text = _json.loads(
                            recognizer.Result()).get("text", "").lower()
                    else:
                        text = _json.loads(
                            recognizer.PartialResult()).get("partial",
                                                            "").lower()
                    vosk_errors = 0
                except Exception:
                    vosk_errors += 1
                    text = ""
                    if vosk_errors >= 5:
                        # Vosk is stuck — rebuild it and carry on.
                        try:
                            recognizer = _new_recognizer()
                        except Exception:
                            pass
                        vosk_errors = 0
                        self.after(0, lambda: self._set_status(
                            "Wake-word restarted. Listening for 'Jarvis'..."))
                if not text:
                    continue
                now = time.time()
                speaking = is_speaking()
                # Debounce: one wake per utterance. While Jarvis is
                # speaking, only "stop" can interrupt — his own voice
                # (e.g. "at your service") must never re-trigger a wake.
                # And right after a turn ends, the speaker echo needs a
                # moment to die down before listening for a wake again.
                if speaking:
                    _woke = "stop" in text
                elif now - self._last_wake_time < 2.0:
                    _woke = False
                elif now - self._last_speak_end < 1.2:
                    _woke = False
                else:
                    # Wake only when a variant is the first word, or the
                    # second word after "hey"/"ok": "at your service"
                    # (his own reply, or a video playing) and "the
                    # service is down" must never wake him, but "hey
                    # Jarvis" still counts. Substring matching caused
                    # the false triggers.
                    _words = text.split()
                    _first = _words[0].rstrip(".") if _words else ""
                    _second = _words[1].rstrip(".") if len(_words) > 1 else ""
                    _woke = (_first in WAKE_VARIANTS
                             or (_first in ("hey", "ok", "okay")
                                 and _second in WAKE_VARIANTS))
                _log_wake(text, _woke)
                if _woke:
                    woke = True
                    self._last_wake_time = now
            if not woke:
                continue

            # Status changes the instant the wake word lands — before
            # the ack, before recording. The user must SEE it heard him.
            self.after(0, lambda: self._set_status("Listening..."))

            if is_speaking():
                self.after(0, self._barge_in)
                # Give the stop a moment so the ack is not drowned out.
                time.sleep(0.3)

            # Fresh recognizer for the command: no stale state can
            # carry over from the wake word.
            try:
                cmd_recognizer = _new_recognizer()
            except Exception:
                cmd_recognizer = recognizer
            # One varied ack (or a short beep) — the cue to speak.
            # Recording starts at once, over the ack; the ack's words
            # are stripped from the transcription. In CHAT mode no ack.
            self._wake_ack()
            audio, vosk_heard = _listen_for_command(cmd_recognizer)
            # Fresh recognizer for the next wake word, too.
            try:
                recognizer = _new_recognizer()
            except Exception:
                pass
            _drain()
            if _peak(audio) < 100 or not audio:
                # Nothing but silence — back to standby.
                self.after(0, lambda: self._set_status(
                    "Listening for 'Jarvis'..."))
                continue
            # We have speech: transcribing now, then the brain. No
            # flash back to idle in between — straight to Processing.
            self.after(0, lambda: self._set_status("Processing..."))
            # Groq Whisper first; on ANY failure (no key/package, API
            # error, empty result) fall back to the old Google path;
            # Vosk's own final text is the LAST resort before giving up.
            heard = _transcribe_audio(audio)
            if heard is None:
                try:
                    heard = sr_recognizer.recognize_google(
                        sr.AudioData(audio, 16000, 2))
                except Exception:
                    heard = ""
            if not heard and vosk_heard:
                heard = vosk_heard
            if heard:
                heard = _normalize_command(
                    heard, strip_ack=self._last_ack_spoken)
            if heard:
                self.after(0, lambda h=heard: self._handle_user_text(
                    h, source="voice"))
            else:
                self.after(0, lambda: self._set_status(
                    "Listening for 'Jarvis'..."))
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass

def main():
    parser = argparse.ArgumentParser(description="JARVIS desktop assistant")
    parser.add_argument("--tray", action="store_true",
                        help="start hidden, tray icon only")
    parser.add_argument("--startup", action="store_true",
                        help="start hidden (used by the Startup shortcut)")
    parser.add_argument("--minimized", action="store_true",
                        help="start hidden, tray icon only")
    args = parser.parse_args()
    start_hidden = bool(args.tray or args.startup or args.minimized)
    app = JarvisApp(start_hidden=start_hidden)
    start_alarm_thread()
    set_alarm_callback(app._on_alarm)
    threading.Thread(target=app._guard_loop, daemon=True).start()
    app.mainloop()


if __name__ == "__main__":
    main()
