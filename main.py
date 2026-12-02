import os
import webbrowser
import urllib.request
import urllib.parse
import json
import datetime
import threading
import time
import sounddevice as sd
import wave
import speech_recognition as sr
import pyttsx3
import wikipedia
import pyautogui
from google import genai
from google.genai import types
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Wikipedia needs a proper name tag, or it turns us away.
wikipedia.set_user_agent("JarvisAssistant/1.0")

# Read the secret key from key.txt (never put the key in the code)
with open("key.txt") as f:
    api_key = f.read().strip()

client = genai.Client(api_key=api_key)

# Google Calendar + Gmail (read-only for now).
SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
]

# Apps Jarvis is allowed to open (the safety lock — only these).
APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "chrome": "chrome",
    "paint": "mspaint",
}

# Websites Jarvis can open.
SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "gmail": "https://mail.google.com",
}

# Alarms Jarvis has set (hour, minute). Only lives while Jarvis is running.
alarms = []

# Google services, built once and reused.
_google_services = None

# Is Jarvis speaking right now, and which voice engine is it?
speech_engine = None
speaking = False

def speak(text):
    """Say the text out loud (fresh voice each time, so it never goes quiet)."""
    global speech_engine, speaking
    speaking = True
    engine = pyttsx3.init()
    speech_engine = engine
    engine.setProperty("rate", 175)
    engine.say(text)
    engine.runAndWait()
    speaking = False
    speech_engine = None

def speak_async(text):
    """Speak in the background, so Jarvis keeps listening while he talks."""
    threading.Thread(target=speak, args=(text,), daemon=True).start()

def stop_speaking():
    """Stop Jarvis mid-sentence."""
    global speaking
    if speech_engine is not None:
        try:
            speech_engine.stop()
        except Exception:
            pass
    speaking = False

def load_facts():
    """Read everything Jarvis remembers from facts.txt (or nothing yet)."""
    if os.path.exists("facts.txt"):
        with open("facts.txt") as f:
            return f.read().strip()
    return ""

def get_weather(city):
    """Ask wttr.in for the current weather in a city."""
    try:
        url = "https://wttr.in/" + urllib.parse.quote(city) + "?format=j1"
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.load(response)
        now = data["current_condition"][0]
        temp = now["temp_C"]
        desc = now["weatherDesc"][0]["value"]
        return f"In {city}, it is {temp} degrees with {desc}."
    except Exception:
        return None

def search_wiki(topic):
    """Read 2 sentences about a topic from Wikipedia (search first, then read)."""
    try:
        results = wikipedia.search(topic)
        if not results:
            return None
        return wikipedia.summary(results[0], sentences=2, auto_suggest=False)
    except Exception:
        return None

def fashion_advice(command):
    """Suggest a complete outfit for an occasion, using live weather and your taste."""
    low = command.lower()
    occasion = "everyday"
    for word in ["college", "party", "wedding", "date", "gym", "interview", "festival", "travel"]:
        if word in low:
            occasion = word
            break
    city = "Delhi"
    if " in " in low:
        city = low.split(" in ", 1)[1].strip()
        city = " ".join(city.split()[:2])
    weather = get_weather(city)
    weather_line = f" The weather in {city} is: {weather}." if weather else ""
    facts = load_facts()
    facts_line = f" Things you remember about the user:\n{facts}." if facts else ""
    prompt = (
        "You are a fashion designer helping a college student in India. "
        f"Suggest ONE complete outfit for {occasion}.{weather_line}{facts_line} "
        "Keep it practical and budget-friendly. Include: top, bottom, shoes, colours that go together, and one accessory. "
        "Keep the answer short — 4 to 5 lines max."
    )
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt
    )
    return response.text

def research_topic(topic):
    """Research a topic: Wikipedia + Gemini summary, and save the full notes to a file."""
    wiki_text = None
    try:
        results = wikipedia.search(topic)
        if results:
            wiki_text = wikipedia.summary(results[0], sentences=5, auto_suggest=False)
    except Exception:
        wiki_text = None
    prompt = "You are JARVIS, a research assistant. "
    if wiki_text:
        prompt += f"Here is what Wikipedia says about {topic}:\n{wiki_text}\n\n"
    prompt += (
        f"Write a short, clear research summary about {topic} for a college student. "
        "Use simple words. Structure: 1) What it is (2 lines), 2) Key facts (3 bullet points), 3) Why it matters (1 line). "
        "Keep it under 150 words."
    )
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt
    )
    summary = response.text
    safe_name = "".join(ch for ch in topic.lower() if ch.isalnum() or ch in (" ", "-")).strip().replace(" ", "-")
    filename = f"research-{safe_name}.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"Research: {topic}\n\n")
        if wiki_text:
            f.write("From Wikipedia:\n" + wiki_text + "\n\n")
        f.write("Jarvis summary:\n" + summary + "\n")
    return summary, filename

def see_screen():
    """Take a screenshot, send it to Gemini's eyes, and return the description."""
    shot = pyautogui.screenshot()
    shot.save("screenshot.png")
    with open("screenshot.png", "rb") as f:
        image_data = f.read()
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=image_data, mime_type="image/png"),
            "Describe what you see on this screen in 2-3 short sentences. If there is text, read the important parts."
        ]
    )
    return response.text

def parse_time(text):
    """Turn words like '640', '6:40 am' or '7 pm' into (hour, minute)."""
    low_text = text.lower()
    pm = " pm" in low_text
    am = " am" in low_text
    t = low_text.replace(":", "").replace(" ", "")
    t = t.replace("am", "").replace("pm", "")
    digits = "".join(ch for ch in t if ch.isdigit())
    if not digits:
        return None
    if len(digits) <= 2:
        hour = int(digits)
        minute = 0
    elif len(digits) == 3:
        hour = int(digits[0])
        minute = int(digits[1:])
    else:
        hour = int(digits[:2])
        minute = int(digits[2:4])
    if pm and hour < 12:
        hour += 12
    if am and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return (hour, minute)

def alarm_checker():
    """Background clock: every 30 seconds, ring any alarm whose time is now."""
    while True:
        now = datetime.datetime.now()
        for alarm in list(alarms):
            if now.hour == alarm[0] and now.minute == alarm[1]:
                msg = f"Alarm! It is {alarm[0]}:{alarm[1]:02d}, sir. Time to wake up!"
                print(msg)
                speak(msg)
                alarms.remove(alarm)
        time.sleep(30)

def get_google_services():
    """Sign in to Google once, then reuse the saved token."""
    global _google_services
    if _google_services is not None:
        return _google_services
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as f:
            f.write(creds.to_json())
    calendar = build("calendar", "v3", credentials=creds)
    gmail = build("gmail", "v1", credentials=creds)
    _google_services = (calendar, gmail)
    return _google_services

def todays_events(calendar):
    """List today's events from the primary calendar."""
    today = datetime.date.today()
    start = datetime.datetime.combine(today, datetime.time.min).astimezone().isoformat()
    end = datetime.datetime.combine(today, datetime.time.max).astimezone().isoformat()
    result = calendar.events().list(calendarId="primary", timeMin=start, timeMax=end, singleEvents=True, orderBy="startTime").execute()
    events = result.get("items", [])
    lines = []
    for e in events:
        start_info = e.get("start", {})
        if "dateTime" in start_info:
            dt = datetime.datetime.fromisoformat(start_info["dateTime"])
            when = dt.strftime("%I:%M %p").lstrip("0")
        else:
            when = "All day"
        lines.append(f"{when} - {e.get('summary', 'No title')}")
    return lines

def latest_emails(gmail):
    """Read the 3 newest emails (sender + subject)."""
    result = gmail.users().messages().list(userId="me", maxResults=3).execute()
    messages = result.get("messages", [])
    lines = []
    for m in messages:
        msg = gmail.users().messages().get(userId="me", id=m["id"], format="metadata", metadataHeaders=["Subject", "From"]).execute()
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        sender = headers.get("From", "Unknown")
        subject = headers.get("Subject", "(no subject)")
        lines.append(f"From {sender}: {subject}")
    return lines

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

# Start the background clock (it keeps running while Jarvis listens).
threading.Thread(target=alarm_checker, daemon=True).start()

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
    if speaking and len(low.split()) <= 3 and ("stop" in low or "quiet" in low or "enough" in low):
        stop_speaking()
        print("Stopped, sir.")
        continue
    if speaking:
        continue
    if low.strip() in ("stop", "stop jarvis", "quiet", "enough", "please stop"):
        print("I'm not speaking right now, sir.")
        continue
    if "bye" in command.lower() or "shutdown" in command.lower():
        print("Goodbye, sir. Shutting down.")
        speak("Goodbye, sir. Shutting down.")
        break
    fact = None
    if low.startswith("remember that "):
        fact = command[14:].strip()
    elif low.endswith(" remember that"):
        fact = command[:-14].strip()
    if fact:
        with open("facts.txt", "a") as f:
            f.write(fact + "\n")
        print("Got it. I'll remember that.")
        speak_async("Got it. I'll remember that.")
        continue
    if low.startswith("remind me to "):
        reminder = command[13:].strip()
        with open("reminders.txt", "a") as f:
            f.write(reminder + "\n")
        reply = f"I'll remind you to {reminder}, sir."
        print(reply)
        speak_async(reply)
        continue
    if "clear my reminders" in low or "delete my reminders" in low:
        if os.path.exists("reminders.txt"):
            os.remove("reminders.txt")
        reply = "All reminders cleared, sir."
        print(reply)
        speak_async(reply)
        continue
    if "my reminders" in low:
        if os.path.exists("reminders.txt"):
            with open("reminders.txt") as f:
                items = [line.strip() for line in f if line.strip()]
        else:
            items = []
        if items:
            reply = "Here are your reminders, sir: "
            for i, item in enumerate(items, 1):
                reply += f"{i}. {item}. "
        else:
            reply = "You have no reminders, sir."
        print(reply)
        speak_async(reply)
        continue
    if "alarm" in low:
        if "clear" in low or "cancel" in low:
            alarms.clear()
            reply = "All alarms cleared, sir."
        elif "my alarms" in low or "show" in low:
            if alarms:
                reply = "Your alarms, sir: " + ", ".join(f"{h}:{m:02d}" for h, m in alarms)
            else:
                reply = "You have no alarms set, sir."
        else:
            when = parse_time(command)
            if when:
                alarms.append(when)
                hour, minute = when
                suffix = "AM" if hour < 12 else "PM"
                show_hour = hour % 12
                if show_hour == 0:
                    show_hour = 12
                reply = f"Alarm set for {show_hour}:{minute:02d} {suffix}, sir."
            else:
                reply = "For what time, sir? Say something like 'set alarm for 6:40 am'."
        print(reply)
        speak_async(reply)
        continue
    if low.startswith("open "):
        app = low[5:].strip()
        if app.startswith("the "):
            app = app[4:]
        if app in APPS:
            try:
                os.startfile(APPS[app])
                reply = f"Opening {app}, sir."
            except Exception:
                reply = f"Sorry, I couldn't open {app}."
        elif app in SITES:
            webbrowser.open(SITES[app])
            reply = f"Opening {app}, sir."
        else:
            reply = "I don't know how to open that yet, sir."
        print(reply)
        speak_async(reply)
        continue
    if "weather" in low:
        if " in " in low:
            city = low.split(" in ", 1)[1].strip()
        elif " of " in low:
            city = low.split(" of ", 1)[1].strip()
        else:
            city = "Delhi"
        city = " ".join(city.split()[:2])
        result = get_weather(city)
        if result:
            reply = result
        else:
            reply = "Sorry, I couldn't reach the weather service."
        print(reply)
        speak_async(reply)
        continue
    topic = None
    if low.startswith("who is "):
        topic = command[7:].strip()
    elif low.startswith("who was "):
        topic = command[8:].strip()
    elif low.startswith("search for "):
        topic = command[11:].strip()
    if topic:
        answer = search_wiki(topic)
        if answer:
            reply = answer
        else:
            reply = "Sorry, I couldn't find that on Wikipedia."
        print(f"JARVIS: {reply}")
        speak_async(reply)
        continue
    if "outfit" in low or "what should i wear" in low or "fashion" in low or "design an outfit" in low or "what to wear" in low:
        try:
            reply = fashion_advice(command)
        except Exception:
            reply = "Sorry, I couldn't come up with an outfit right now."
        print(f"JARVIS: {reply}")
        speak_async(reply)
        continue
    if low.startswith("research "):
        topic = command[9:].strip()
        try:
            summary, filename = research_topic(topic)
            reply = summary + f" I saved the full notes in {filename}, sir."
        except Exception:
            reply = "Sorry, I couldn't research that right now."
        print(f"JARVIS: {reply}")
        speak_async(reply)
        continue
    if "what's on my screen" in low or "what do you see" in low or "look at my screen" in low:
        try:
            reply = see_screen()
        except Exception:
            reply = "Sorry, I couldn't see your screen."
        print(f"JARVIS: {reply}")
        speak_async(reply)
        continue
    if "calendar" in low or "schedule" in low:
        try:
            calendar, gmail = get_google_services()
            events = todays_events(calendar)
            if events:
                reply = "Here is your schedule for today, sir: " + ". ".join(events) + "."
            else:
                reply = "You have nothing on your calendar today, sir."
        except Exception:
            reply = "Sorry, I couldn't reach your calendar."
        print(reply)
        speak_async(reply)
        continue
    if "email" in low or "gmail" in low:
        try:
            calendar, gmail = get_google_services()
            emails = latest_emails(gmail)
            if emails:
                reply = "Here are your latest emails, sir: " + ". ".join(emails) + "."
            else:
                reply = "You have no emails, sir."
        except Exception:
            reply = "Sorry, I couldn't reach your email."
        print(reply)
        speak_async(reply)
        continue
    facts = load_facts()
    prompt = "You are JARVIS, a helpful AI assistant. Keep answers short and simple."
    if facts:
        prompt += f"\nThings you remember about the user:\n{facts}"
    prompt += f"\nUser says: {command}"
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt
    )
    print(f"JARVIS: {response.text}")
    speak_async(response.text)