"""Voice engine for Jarvis v2 (Windows 11, Python 3.14).

Speaks text out loud and reports word-by-word progress so the GUI can
highlight each word as it is spoken.

Speech chain (first working path wins):

1. Primary -- edge-tts (voice ``en-GB-RyanNeural``, rate ``-5%``,
   pitch ``-10Hz`` -- deep, calm, British, like the Iron Man JARVIS
   startup voice) streamed to a temp .mp3 file, played with pygame.
   Word timings come from the stream's ``WordBoundary`` chunks.
2. Fallback -- pyttsx3 (fresh engine per call, rate 175 wpm) with a
   timer thread that reveals words at ~2.9 words/second.
3. Last resort -- silent timed reveal at the same ~2.9 words/second,
   so ``on_word`` / ``on_done`` still fire and the GUI never hangs.

Only ``speak_async`` / ``stop`` / ``is_speaking`` are public. All worker
threads are daemons. Every ``speak_async`` call results in exactly one
``on_done`` call -- on natural completion, on ``stop()``, or immediately
for empty text.

This module must also import cleanly on Linux (``python3 -m py_compile``):
no Windows-only API is touched at import time, ``edge_tts`` and
``pygame`` are imported behind ``try/except`` / lazily.
"""

import asyncio
import bisect
import os
import re
import sys
import tempfile
import threading
import time

try:
    import edge_tts
except Exception:  # edge-tts not installed -> fall back to pyttsx3
    edge_tts = None

_EDGE_VOICE = "en-GB-RyanNeural"
_EDGE_RATE = "-5%"
_EDGE_PITCH = "-10Hz"
_PYTTSX3_RATE = 175  # words per minute
_WORDS_PER_SECOND = _PYTTSX3_RATE / 60.0  # ~2.9 words/second
_SECONDS_PER_WORD = 1.0 / _WORDS_PER_SECOND  # ~0.343 s per word
_TICKS_PER_SECOND = 10_000_000  # edge-tts durations are 100-ns ticks


class VoiceEngine:
    """Non-blocking text-to-speech with per-word progress callbacks.

    ``on_word(word_index)`` indexes ``text.split()``; ``on_done()`` fires
    exactly once per ``speak_async`` call.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._gen = 0  # generation counter: stale callbacks check this
        self._stop_event = threading.Event()
        self._active = False  # an utterance is currently in progress
        self._speaking = False
        self._done_called = False  # on_done already fired for this utterance
        self._on_word = None
        self._on_done = None
        self._engine = None  # current pyttsx3 engine, if any
        self._player_gen = None  # generation that currently owns playback

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def speak_async(self, text, on_word=None, on_done=None):
        """Speak ``text`` without blocking. Returns immediately.

        Stops any speech already in progress first. ``on_word(i)`` fires
        as word ``i`` of ``text.split()`` starts; ``on_done()`` fires
        exactly once when speaking finishes or is stopped. Empty or
        whitespace-only text fires ``on_done()`` at once, with no words.
        """
        if text is None:
            text = ""
        if not text.strip():
            self.stop()
            if on_done is not None:
                try:
                    on_done()
                except Exception:
                    pass
            return

        self.stop()  # a new utterance always replaces the current one
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._stop_event.clear()
            self._active = True
            self._speaking = True
            self._done_called = False
            self._on_word = on_word
            self._on_done = on_done
            self._engine = None
        worker = threading.Thread(
            target=self._run, args=(text, gen), daemon=True
        )
        worker.start()

    def stop(self):
        """Halt speech immediately; thread-safe and idempotent.

        Stops pygame playback (or the pyttsx3 engine), cancels all pending
        ``on_word`` callbacks, and fires ``on_done()`` exactly once for
        the utterance that was in progress (if any).
        """
        with self._lock:
            if not self._active:
                return
            self._active = False
            self._speaking = False
            self._stop_event.set()
            self._gen += 1  # invalidates every stale callback / worker
            on_done = self._on_done
            engine = self._engine
            self._on_done = None
            self._on_word = None
            already_done = self._done_called
            self._done_called = True
        # Halt audio outside the lock. Halt is generation-blind here:
        # stop() always owns whatever is playing right now.
        self._pygame_halt(gen=None)
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
        if on_done is not None and not already_done:
            try:
                on_done()
            except Exception:
                pass

    def is_speaking(self):
        """True while an utterance is in progress."""
        with self._lock:
            return self._speaking

    # ------------------------------------------------------------------
    # Utterance driver: edge-tts -> pyttsx3 -> silent reveal
    # ------------------------------------------------------------------

    def _run(self, text, gen):
        try:
            self._speak_edge(text, gen)
            return
        except Exception:
            if self._is_cancelled(gen):
                return
        try:
            self._speak_pyttsx3(text, gen)
            return
        except Exception:
            if self._is_cancelled(gen):
                return
        try:
            self._speak_silent(text, gen)
        except Exception:
            # Even the silent path must never swallow on_done.
            self._finish(gen)

    # ------------------------------------------------------------------
    # Primary path: edge-tts + pygame playback
    # ------------------------------------------------------------------

    def _speak_edge(self, text, gen):
        if edge_tts is None:
            raise RuntimeError("edge-tts is not available")
        try:
            import pygame
        except Exception as exc:
            raise RuntimeError("pygame is not available") from exc

        audio, boundaries = asyncio.run(self._stream_edge(text, gen))
        if self._is_cancelled(gen):
            return
        if not audio:
            raise RuntimeError("edge-tts returned no audio")

        start_times = self._word_start_times(text, boundaries)

        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        try:
            tmp.write(audio)
            tmp.close()
            path = tmp.name
            try:
                pygame.mixer.init()
            except Exception:
                # Already initialised, or init is noisy -- try playing anyway.
                pass
            try:
                pygame.mixer.music.load(path)
            except Exception as exc:
                raise RuntimeError("pygame load failed: %s" % exc)
            with self._lock:
                self._player_gen = gen
            try:
                pygame.mixer.music.play()
                t0 = time.monotonic()
                scheduler = threading.Thread(
                    target=self._edge_scheduler,
                    args=(start_times, t0, gen),
                    daemon=True,
                )
                scheduler.start()
                try:
                    while True:
                        if self._is_cancelled(gen):
                            break
                        try:
                            busy = pygame.mixer.music.get_busy()
                        except Exception:
                            busy = False
                        if not busy:
                            break
                        time.sleep(0.1)
                finally:
                    scheduler.join(timeout=1.0)
            finally:
                self._pygame_halt(gen=gen)
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
        if self._is_cancelled(gen):
            return
        self._finish(gen)

    async def _stream_edge(self, text, gen):
        """Stream edge-tts audio bytes and WordBoundary timings."""
        audio = bytearray()
        boundaries = []  # list of (char offset, duration in 100-ns ticks)
        communicate = edge_tts.Communicate(
            text, voice=_EDGE_VOICE, rate=_EDGE_RATE, pitch=_EDGE_PITCH
        )
        async for chunk in communicate.stream():
            if self._is_cancelled(gen):
                break
            chunk_type = chunk.get("type")
            if chunk_type == "audio" or chunk_type == "Audio":
                data = chunk.get("data")
                if data:
                    audio.extend(data)
            elif chunk_type == "WordBoundary":
                boundaries.append((chunk["offset"], chunk["duration"]))
        return bytes(audio), boundaries

    @staticmethod
    def _word_start_times(text, boundaries):
        """Map WordBoundary chunks to per-word start times (seconds).

        Each boundary gives a character ``offset`` and a ``duration`` in
        100-ns ticks. The offset is mapped to the word containing it
        (words located with ``re.finditer(r"\\S+", text)``), and a word's
        start time is the cumulative sum of the durations of all previous
        words, converted ticks -> seconds. Words with no boundary (should
        not normally happen) fall back to the ~0.343 s average word length.
        """
        spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        words = text.split()
        starts = [start for start, _ in spans]
        durations = {}  # word index -> duration in seconds
        for offset, duration_ticks in boundaries:
            idx = bisect.bisect_right(starts, offset) - 1
            if idx < 0:
                idx = 0
            elif idx >= len(words):
                idx = len(words) - 1
            if idx not in durations:
                durations[idx] = duration_ticks / _TICKS_PER_SECOND
        start_times = []
        cumulative = 0.0
        for i in range(len(words)):
            start_times.append(cumulative)
            cumulative += durations.get(i, _SECONDS_PER_WORD)
        return start_times

    def _edge_scheduler(self, start_times, t0, gen):
        """Fire on_word(i) when playback reaches word i's start time."""
        for i, start in enumerate(start_times):
            target = t0 + start
            while True:
                if self._is_cancelled(gen):
                    return
                remaining = target - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 0.02))
            self._fire_word(gen, i)

    # ------------------------------------------------------------------
    # Fallback path: pyttsx3 (fresh engine per call)
    # ------------------------------------------------------------------

    def _speak_pyttsx3(self, text, gen):
        try:
            import pyttsx3
        except Exception as exc:
            raise RuntimeError("pyttsx3 is not available") from exc

        error = {}

        def _engine_main():
            # Engine is created AND run in this one thread: pyttsx3/SAPI
            # wants its COM objects used from the thread that made them.
            try:
                engine = pyttsx3.init()
            except Exception as exc:  # noqa: BLE001 - report to caller
                error["exc"] = exc
                return
            with self._lock:
                if self._is_cancelled(gen):
                    try:
                        engine.stop()
                    except Exception:
                        pass
                    return
                self._engine = engine
            try:
                engine.setProperty("rate", _PYTTSX3_RATE)
                engine.say(text)
                engine.runAndWait()
            except Exception as exc:  # noqa: BLE001 - report to caller
                error["exc"] = exc
            finally:
                with self._lock:
                    if self._engine is engine:
                        self._engine = None

        engine_thread = threading.Thread(target=_engine_main, daemon=True)
        engine_thread.start()
        t0 = time.monotonic()
        # Timed reveal runs in this worker thread while the engine speaks
        # in its own thread; it stops early if the engine finishes first.
        self._timed_reveal(text, gen, t0, engine_thread)
        engine_thread.join()
        if "exc" in error:
            raise RuntimeError("pyttsx3 failed: %s" % error["exc"])
        if self._is_cancelled(gen):
            return
        self._finish(gen)

    # ------------------------------------------------------------------
    # Last-resort path: silent timed reveal (no audio at all)
    # ------------------------------------------------------------------

    def _speak_silent(self, text, gen):
        t0 = time.monotonic()
        self._timed_reveal(text, gen, t0, None)
        if self._is_cancelled(gen):
            return
        self._finish(gen)

    def _timed_reveal(self, text, gen, t0, engine_thread=None):
        """Fire on_word(i) every ~0.343 s (175 wpm) from ``t0``.

        Used by the pyttsx3 fallback and the silent last resort. Returns
        early if the utterance is cancelled (or, when ``engine_thread``
        is given, if the speech engine finishes first).
        """
        words = text.split()
        for i in range(len(words)):
            target = t0 + i * _SECONDS_PER_WORD
            while True:
                if self._is_cancelled(gen):
                    return
                if engine_thread is not None and not engine_thread.is_alive():
                    return
                remaining = target - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 0.02))
            self._fire_word(gen, i)

    # ------------------------------------------------------------------
    # pygame helpers -- every call guarded, never raises
    # ------------------------------------------------------------------

    def _pygame_halt(self, gen=None):
        """Stop pygame music playback and release the file.

        When ``gen`` is given, only halts if that generation still owns
        playback -- so a finishing old utterance can never kill a new
        one's playback. ``gen=None`` (used by ``stop()``) halts whatever
        is playing right now.
        """
        with self._lock:
            if gen is not None and self._player_gen != gen:
                return
            self._player_gen = None
        try:
            import pygame
        except Exception:
            return
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        try:
            pygame.mixer.music.unload()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Callback plumbing: generation-checked, exactly-once on_done
    # ------------------------------------------------------------------

    def _is_cancelled(self, gen):
        with self._lock:
            return self._stop_event.is_set() or gen != self._gen

    def _fire_word(self, gen, word_index):
        with self._lock:
            if gen != self._gen or self._done_called:
                return
            callback = self._on_word
        if callback is not None:
            try:
                callback(word_index)
            except Exception:
                pass

    def _finish(self, gen):
        """Fire on_done exactly once for generation ``gen`` (if current)."""
        with self._lock:
            if gen != self._gen or self._done_called:
                return
            self._done_called = True
            self._active = False
            self._speaking = False
            callback = self._on_done
            self._on_done = None
            self._on_word = None
        if callback is not None:
            try:
                callback()
            except Exception:
                pass


if __name__ == "__main__":
    # Quick manual test: python jarvis_voice.py [words to speak]
    _engine = VoiceEngine()
    _text = " ".join(sys.argv[1:]) or "Hello buddy, the Jarvis voice engine is ready."
    _words = _text.split()
    _done = threading.Event()
    _engine.speak_async(
        _text,
        on_word=lambda i: print("word %d: %s" % (i, _words[i])),
        on_done=_done.set,
    )
    _done.wait(timeout=180)
    print("done, speaking:", _engine.is_speaking())
