"""jarvis_video.py — Video generation for Jarvis (Phase 11 skill 4).

Two ways to make a video, in this order:

1. FAST (online, Pollinations) — the default.
   Say "create a video of a lion in space" and Jarvis calls
   https://gen.pollinations.ai/video/<prompt> with model=wan-fast,
   duration=5 seconds. It takes about 1-3 minutes, saves the MP4 to
   C:\\Jarvis\\videos\\, and opens it in Windows.
   You NEED a Pollinations API key for this:
   - Go to https://enter.pollinations.ai  -> sign up -> API Keys
     -> Create API Key -> copy it
   - In C:\\Jarvis, make a new file called pollinations_key.txt
     (Ctrl+N, paste ONLY the key, Ctrl+S) — never send the key to me.
   - Add pollinations_key.txt to .gitignore (one line, like key.txt).
   Video on Pollinations is PAID per clip (Pollen credits, pay-as-you-
   go) — it is not free and unlimited like the image maker was.
   If the key has no credit left, Jarvis will say so plainly instead
   of pretending it worked. A 402 means "out of credit / busy".

2. FREE + SLOW (local, Wan 2.1-T2V-1.3B via diffusers) — the backup.
   No key, no credits, unlimited. Uses the Wan model on your own GPU.
   BUT: it needs torch + diffusers installed, the Diffusers-format
   model downloaded (about 6 GB, a different download from the
   original-format Wan files already in your Drive), and on your
   RTX 3050 (4 GB VRAM) one 5-second 480p clip takes a LONG time —
   20-30 minutes or more, with CPU offload. Do not close Jarvis
   while it runs. Jarvis calls this only if you ask for it by name:
   "create a video with wan of ..." — otherwise Pollinations is used.
   The official diffusers example needs 11 GB VRAM normally and uses
   WanPipeline.from_pretrained("Wan-AI/Wan2.1-T2V-1.3B-Diffusers")
   with pipe.enable_model_cpu_offload(), 33 frames, fps 16.

The brain (jarvis_brain.py) imports create_video() and
is_video_request() from here. If this file is missing, the brain
falls back to a plain "video maker file is missing" reply and
nothing else breaks. No key is ever printed or logged.
"""

import datetime
import json
import os
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# Paths — C:\Jarvis on Windows, ~/Jarvis anywhere else.
# ---------------------------------------------------------------------------
# v4: data dir via jarvis_paths.py (C:\Jarvis from source, else %APPDATA%\JARVIS).
from jarvis_paths import JARVIS_DIR, APP_DIR  # noqa: E402
VIDEO_DIR = os.path.join(JARVIS_DIR, "videos")
POLLINATIONS_KEY_PATH = os.path.join(JARVIS_DIR, "pollinations_key.txt")

WAN_MODEL_ID = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
WAN_LOCAL_DIRS = (
    os.path.join(APP_DIR, "Wan2.1-T2V-1.3B-Diffusers"),
    os.path.join(JARVIS_DIR, "Wan2.1-T2V-1.3B-Diffusers"),
    os.path.join(JARVIS_DIR, "wan2.1-t2v-1.3b-diffusers"),
)

# ---------------------------------------------------------------------------
# Triggers — "create a video of X" / "make a video of X" / etc.
# ---------------------------------------------------------------------------
_VIDEO_CREATE_TRIGGERS = (
    "create a video of ",
    "make a video of ",
    "generate a video of ",
    "create video of ",
    "make video of ",
    "create me a video of ",
    "make me a video of ",
    "create a video with wan of ",
    "make a video with wan of ",
)
_VIDEO_CREATE_EXACT = (
    "create a video",
    "make a video",
    "generate a video",
    "create video",
    "make video",
)

last_video_info = None


def get_last_video_info():
    """Return the most recent generated video info dict, or None."""
    return dict(last_video_info) if last_video_info else None


def is_video_request(command):
    """True for 'create a video of ...' and the exact 'create a video'."""
    low = (command or "").lower().strip()
    if low in _VIDEO_CREATE_EXACT:
        return True
    return any(low.startswith(t) for t in _VIDEO_CREATE_TRIGGERS)


def _parse_video_prompt(command):
    """Return (topic, use_wan, vertical) from a full user command."""
    low = (command or "").lower().strip()
    use_wan = "with wan" in low
    vertical = any(w in low for w in ("vertical", "shorts", "short video"))
    topic = (command or "").strip()
    for trigger in _VIDEO_CREATE_TRIGGERS:
        if low.startswith(trigger):
            topic = command[len(trigger):].strip()
            break
    else:
        if low in _VIDEO_CREATE_EXACT:
            topic = ""
    # Drop a trailing "vertical" / "for shorts" from the prompt itself.
    for junk in (" vertical", " for shorts", " in vertical"):
        if topic.lower().endswith(junk):
            topic = topic[: -len(junk)].strip()
    return topic, use_wan, vertical


# ---------------------------------------------------------------------------
# Pollinations (fast path)
# ---------------------------------------------------------------------------
def _load_pollinations_key():
    try:
        with open(POLLINATIONS_KEY_PATH, "r", encoding="utf-8") as f:
            key = f.read().strip()
        return key or None
    except Exception:
        return None


def _download_pollinations_video(prompt_text, filename, vertical=False):
    """Download one Pollinations video.

    Returns (path, error) where error is None on success, else one of
    'no_key' / 'no_credit' / 'busy' / 'refused' / 'empty' / 'save' /
    'unreachable'. The key is never logged.
    """
    api_key = _load_pollinations_key()
    if not api_key:
        return None, "no_key"
    try:
        os.makedirs(VIDEO_DIR, exist_ok=True)
    except Exception:
        pass
    path = os.path.join(VIDEO_DIR, filename)
    aspect = "9:16" if vertical else "16:9"
    url = (
        "https://gen.pollinations.ai/video/%s"
        "?model=wan-fast&duration=5&aspectRatio=%s"
        % (urllib.parse.quote(prompt_text), aspect)
    )
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + api_key,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis",
        },
    )
    try:
        # Video generation takes a while — give it 5 minutes.
        with urllib.request.urlopen(req, timeout=300) as resp:
            content_type = resp.headers.get("Content-Type", "")
            data = resp.read()
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "ignore")
        except Exception:
            body = ""
        if e.code in (401, 403):
            return None, "no_key"
        if e.code == 402 or "insufficient" in body.lower() or "credit" in body.lower():
            return None, "no_credit"
        if e.code in (429, 503):
            return None, "busy"
        return None, "refused"
    except Exception:
        return None, "unreachable"
    if "application/json" in content_type or data[:1] == b"{":
        return None, "refused"
    if len(data) < 10000:
        return None, "empty"
    try:
        with open(path, "wb") as f:
            f.write(data)
    except Exception:
        return None, "save"
    return path, None


def _video_error_reply(error):
    if error == "no_key":
        return (
            "I don't have a video key yet, sir. Go to enter.pollinations.ai, "
            "make an API key, and save it in a file called "
            "pollinations_key.txt in C:\\Jarvis. Then say it again."
        )
    if error == "no_credit":
        return (
            "Sorry, the video maker says I am out of credit, sir. "
            "Please add Pollen credit at enter.pollinations.ai and try again."
        )
    if error == "busy":
        return (
            "Sorry, the video maker is busy right now, sir. "
            "Please wait a bit and try again."
        )
    if error == "refused":
        return (
            "Sorry, the video maker said no, sir. "
            "Please try again with a different description."
        )
    if error == "empty":
        return (
            "Sorry, the video came back empty, sir. "
            "Please try again with a different description."
        )
    if error == "save":
        return "Sorry, I made the video but I couldn't save it, sir."
    return (
        "Sorry, I couldn't reach the video maker, sir. "
        "Please check your internet and try again."
    )


def _open_video(path):
    if os.name == "nt":
        try:
            os.startfile(path)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Wan local (free + slow backup, diffusers)
# ---------------------------------------------------------------------------
def create_video_wan_local(prompt_text, vertical=False):
    """Generate a video with the local Wan 1.3B diffusers model.

    Returns a plain reply string. Only runs when torch + diffusers
    are installed. First run downloads the Diffusers-format model
    (about 6 GB) — that is a different download from the original
    Wan files already in your Drive.
    """
    global last_video_info
    topic = (prompt_text or "").strip()
    if not topic:
        return "What should the video be about, sir?"
    try:
        import torch
        from diffusers import WanPipeline
        from diffusers.utils import export_to_video
    except Exception:
        return (
            "Wan is not installed yet, sir. In the VS Code terminal run: "
            ".\\venv\\Scripts\\python.exe -m pip install torch diffusers "
            "transformers accelerate imageio imageio-ffmpeg ftfy "
            "— then say it again. It is a big install, so it will take a while."
        )
    # Prefer a local copy if he already downloaded the Diffusers model.
    model_path = WAN_MODEL_ID
    for cand in WAN_LOCAL_DIRS:
        if os.path.isdir(cand):
            model_path = cand
            break
    try:
        os.makedirs(VIDEO_DIR, exist_ok=True)
    except Exception:
        pass
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    filename = "video-%s.mp4" % stamp
    path = os.path.join(VIDEO_DIR, filename)
    try:
        pipe = WanPipeline.from_pretrained(
            model_path, torch_dtype=torch.bfloat16
        )
        # CPU offload: the only way this fits on a 4 GB card.
        # It is SLOW — 20-30 minutes or more for one 5-second clip.
        pipe.enable_model_cpu_offload()
        if vertical:
            height, width = 832, 480
        else:
            height, width = 480, 832
        negative_prompt = (
            "Bright tones, overexposed, static, blurred details, subtitles, "
            "worst quality, low quality, still picture, messy background"
        )
        frames = pipe(
            prompt=topic,
            negative_prompt=negative_prompt,
            height=height,
            width=width,
            num_frames=33,
            guidance_scale=5.0,
            num_inference_steps=30,
        ).frames[0]
        export_to_video(frames, path, fps=16)
    except Exception:
        return (
            "Sorry, Wan could not make the video, sir. It may have run out "
            "of memory — on a 4 GB card this is the slow, fragile way. "
            "Try the fast Pollinations way instead, with a key in "
            "pollinations_key.txt."
        )
    last_video_info = {"path": path, "prompt": topic, "time": stamp}
    _open_video(path)
    return (
        "I made the video with Wan, sir. It took a while — that is normal "
        "on this laptop. Saved as %s, and I opened it for you." % filename
    )


# ---------------------------------------------------------------------------
# Main entry point used by the brain
# ---------------------------------------------------------------------------
def create_video(command):
    """Generate a video from a full user command.

    'create a video with wan of ...' forces the local Wan path.
    Everything else uses Pollinations (fast) if a key exists.
    Returns a plain reply string.
    """
    global last_video_info
    topic, use_wan, vertical = _parse_video_prompt(command)
    if not topic:
        return (
            "What should the video be about, sir? Say, for example, "
            "create a video of a lion in space."
        )
    if use_wan:
        return create_video_wan_local(topic, vertical=vertical)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    filename = "video-%s.mp4" % stamp
    path, error = _download_pollinations_video(topic, filename, vertical)
    if error:
        return _video_error_reply(error)
    last_video_info = {"path": path, "prompt": topic, "time": stamp}
    _open_video(path)
    return (
        "I made the video, sir. Saved as %s, and I opened it for you."
        % filename
    )


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        print(create_video(" ".join(sys.argv[1:])))
    else:
        print("Usage: python jarvis_video.py create a video of a lion in space")
