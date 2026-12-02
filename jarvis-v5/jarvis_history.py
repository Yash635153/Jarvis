"""Persistent chat history for Jarvis v3.

Stores all conversations in a single JSON file at
C:\\Jarvis\\chat_history.json (Windows) or ~/Jarvis/chat_history.json
(anywhere else). History is kept indefinitely; nothing is ever
auto-deleted -- removal happens only through delete_conversation().

v3: a message may also carry "image" (local file path of a generated
picture) and "image_prompt" (the prompt that made it). Old history
files without those keys still load fine. Deleting a conversation
removes it from history only -- image files on disk are never deleted.

Thread-safe: all file access is guarded by a module-level re-entrant
lock. Saves are atomic: data is written to a temp file in the same
directory, then os.replace() moves it onto the history file, so a
crash mid-write can never leave a half-written history behind.
"""

import json
import os
import threading
import uuid
from datetime import datetime

# v4: data dir via jarvis_paths.py (C:\Jarvis from source, else %APPDATA%\JARVIS).
from jarvis_paths import JARVIS_DIR  # noqa: E402
HISTORY_PATH = os.path.join(JARVIS_DIR, "chat_history.json")

_lock = threading.RLock()


def _now_iso():
    return datetime.now().isoformat()


def load_all():
    """Return the whole {"conversations": [...]} structure.

    If the file is missing, unreadable, corrupt JSON, or the wrong
    shape, return an empty history instead of raising.
    """
    with _lock:
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {"conversations": []}
        if not isinstance(data, dict):
            return {"conversations": []}
        conversations = data.get("conversations")
        if not isinstance(conversations, list):
            return {"conversations": []}
        return {"conversations": conversations}


def save_all(data):
    """Write data to HISTORY_PATH atomically.

    Creates JARVIS_DIR if needed, writes to a temp file in the same
    directory, then os.replace()s it onto HISTORY_PATH.
    """
    with _lock:
        os.makedirs(JARVIS_DIR, exist_ok=True)
        tmp_path = HISTORY_PATH + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, HISTORY_PATH)


def new_conversation():
    """Create a new conversation, persist it, and return it."""
    with _lock:
        conversation = {
            "id": str(uuid.uuid4())[:8],
            "title": "New chat",
            "created": _now_iso(),
            "messages": [],
        }
        data = load_all()
        data["conversations"].append(conversation)
        save_all(data)
        return conversation


def add_message(conv_id, role, text, image=None, image_prompt=None,
                file_name=None, file_preview=None, attachment_image=None):
    """Append a message to a conversation and auto-save.

    If the conversation's title is still "New chat" and this is the
    first user message, the title becomes make_title(text).
    image / image_prompt are stored only for Jarvis messages that
    generated or edited a picture; older messages without those keys
    still load fine (readers must use .get("image")).
    v5: file_name / file_preview store an attached file as its name +
    first 200 chars only (history stays small — the full content is
    never stored); attachment_image stores an UPLOADED picture's path
    under its own key so it is never mistaken for a generated image
    when the GUI restores the image-editing context.
    Returns the updated conversation dict, or None if not found.
    """
    with _lock:
        data = load_all()
        for conversation in data["conversations"]:
            if conversation["id"] == conv_id:
                if conversation.get("title") == "New chat" and role == "user":
                    conversation["title"] = make_title(text)
                message = {"role": role, "text": text, "time": _now_iso()}
                if image:
                    message["image"] = image
                if image_prompt:
                    message["image_prompt"] = image_prompt
                if file_name:
                    message["file"] = file_name
                if file_preview:
                    message["file_preview"] = file_preview[:200]
                if attachment_image:
                    message["attachment_image"] = attachment_image
                conversation.setdefault("messages", []).append(message)
                save_all(data)
                return conversation
        return None


def list_conversations():
    """Return all conversations, newest first by "created"."""
    with _lock:
        data = load_all()
        return sorted(
            data["conversations"],
            key=lambda c: c.get("created", ""),
            reverse=True,
        )


def get_conversation(conv_id):
    """Return the conversation with that id, or None."""
    with _lock:
        data = load_all()
        for conversation in data["conversations"]:
            if conversation["id"] == conv_id:
                return conversation
        return None


def delete_conversation(conv_id):
    """Remove a conversation. True if deleted, False if not found."""
    with _lock:
        data = load_all()
        original_len = len(data["conversations"])
        data["conversations"] = [
            c for c in data["conversations"] if c.get("id") != conv_id
        ]
        if len(data["conversations"]) == original_len:
            return False
        save_all(data)
        return True


def make_title(first_user_text):
    """Build a title from the first user message.

    Collapses all whitespace/newlines to single spaces, keeps the
    first 40 characters, appends "..." if it was longer, and falls
    back to "New chat" for empty text.
    """
    collapsed = " ".join((first_user_text or "").split())
    if not collapsed:
        return "New chat"
    if len(collapsed) > 40:
        return collapsed[:40] + "…"
    return collapsed
