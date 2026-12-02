import os
import sounddevice as sd
import wave
import speech_recognition as sr
import pyttsx3
from google import genai

# Read the secret key from key.txt (never put the key in the code)
with open("key.txt") as f:
    api_key = f.read().strip()

client = genai.Client(api_key=api_key)

# Voice: Windows' built-in voice. 175 = a calm speaking speed.
voice = pyttsx3.init()
voice.setProperty("rate", 175)

def speak(text):
    """Say the text out loud."""
    voice.say(text)
    voice.runAndWait()

# Memory: if Jarvis already knows your name, greet you back.
# If not, ask once and write it in his notebook (memory.txt).
if os.path.exists("memory.txt"):
    with open("memory.txt") as f:
        name = f.read().strip()
    print(f"Welcome back, {name}!")
    speak(f"Welcome back, {name}!")
else:
    name = input("Hello, I am JARVIS. What is your name? ")
    with open("memory.txt", "w") as f:
        f.write(name)
    print(f"Nice to meet you, {name}. I'll remember you now.")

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

while True:
    command = listen()
    if command == "":
        continue
    if "bye" in command.lower():
        print("Goodbye, sir. Shutting down.")
        speak("Goodbye, sir. Shutting down.")
        break
    else:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"You are JARVIS, a helpful AI assistant. Keep answers short and simple. User says: {command}"
        )
        print(f"JARVIS: {response.text}")
        speak(response.text)