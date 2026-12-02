import pyttsx3

engine = pyttsx3.init()
engine.setProperty("rate", 175)
engine.say("Hello, I am JARVIS. I can speak now.")
engine.runAndWait()
print("Done speaking!")