"""Jarvis's voice + text loop. The brain lives in jarvis_brain.py."""
import os
import sounddevice as sd
import wave
import speech_recognition as sr
from jarvis_brain import (
    speak, speak_async, stop_speaking, is_speaking,
    greet, ask_jarvis, start_alarm_thread,
)

# Memory: if Jarvis already knows your name, greet you back.
# If not, ask once and write it in his notebook (memory.txt).
if os.path.exists("memory.txt"):
    greeting = greet()
    print(greeting)
    speak(greeting)
else:
    name = input("Hello, I am JARVIS. What is your name? ")
    with open("memory.txt", "w") as f:
        f.write(name)
    print(f"Nice to meet you, {name}. I'll remember you now.")

# Start the background clock (it keeps running while Jarvis listens).
start_alarm_thread()

def listen():
    """Listen to the mic for 5 seconds and return what you said as text."""
    print("Listening... speak now!")
    audio = sd.rec(int(5 * 16000), samplerate=16000, channels=1, dtype="int16")
    sd.wait()
    with wave.open("voice.wav", "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(audio.tobytes())
    r = sr.Recognizer()
    with sr.AudioFile("voice.wav") as source:
        data = r.record(source)
        try:
            text = r.recognize_google(data)
            print(f"You said: {text}")
            return text
        except sr.UnknownValueError:
            print("Sorry, I didn't catch that.")
            return ""
        except sr.RequestError:
            print("Sorry, I couldn't reach the speech service.")
            return ""

# Voice or text? Type 1 to talk, 2 to type.
mode = input("Voice or text? Type 1 for voice, 2 for text: ").strip()
TEXT_MODE = (mode == "2")
if TEXT_MODE:
    print("Text mode on, sir. Type your commands.")
else:
    print("Voice mode on, sir. Speak your commands.")

while True:
    if TEXT_MODE:
        command = input("You: ")
    else:
        command = listen()
    if command == "":
        continue
    command = command.strip()
    low = command.lower()
    if "assist me in voice" in low or "switch to voice" in low or "voice mode" in low:
        stop_speaking()
        TEXT_MODE = False
        reply = "Voice mode on, sir. Speak your commands."
        print(reply)
        speak_async(reply)
        continue
    if "assist me in text" in low or "switch to text" in low or "text mode" in low:
        stop_speaking()
        TEXT_MODE = True
        reply = "Text mode on, sir. Type your commands."
        print(reply)
        speak_async(reply)
        continue
    if is_speaking() and len(low.split()) <= 3 and ("stop" in low or "quiet" in low or "enough" in low):
        stop_speaking()
        print("Stopped, sir.")
        continue
    if is_speaking():
        continue
    if low.strip() in ("stop", "stop jarvis", "quiet", "enough", "please stop"):
        print("I'm not speaking right now, sir.")
        continue
    if "bye" in low or "shutdown" in low:
        print("Goodbye, sir. Shutting down.")
        speak("Goodbye, sir. Shutting down.")
        break
    reply = ask_jarvis(command)
    print(f"JARVIS: {reply}")
    speak_async(reply)