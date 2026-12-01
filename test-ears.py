import sounddevice as sd
import wave
import speech_recognition as sr

print("Speak now... recording for 5 seconds!")
audio = sd.rec(int(5 * 16000), samplerate=16000, channels=1, dtype="int16")
sd.wait()
print("Done recording, saving...")

with wave.open("test-voice.wav", "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(16000)
    f.writeframes(audio.tobytes())

print("Saved! Now understanding what you said...")
r = sr.Recognizer()
with sr.AudioFile("test-voice.wav") as source:
    data = r.record(source)
    text = r.recognize_google(data)
print(f"You said: {text}")