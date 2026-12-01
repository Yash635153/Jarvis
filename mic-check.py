import wave
import numpy as np

with wave.open("test-voice.wav", "rb") as f:
    frames = f.readframes(f.getnframes())

audio = np.frombuffer(frames, dtype=np.int16)
loudest = int(np.max(np.abs(audio)))
print("Loudest sound:", loudest)

if loudest < 100:
    print("The mic recorded almost silence.")
else:
    print("The mic IS hearing sound.")