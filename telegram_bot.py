import os
import urllib.request
import urllib.parse
import json
import wikipedia
from google import genai
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes, CommandHandler

# Wikipedia needs a proper name tag, or it turns us away.
wikipedia.set_user_agent("JarvisAssistant/1.0")

# Read the two secret keys (never put them in the code).
with open("key.txt") as f:
    api_key = f.read().strip()
with open("telegram_key.txt") as f:
    bot_token = f.read().strip()

client = genai.Client(api_key=api_key)

# SAFETY LOCK: only this Telegram user ID is allowed to talk to Jarvis.
# 8805166996 is you, sir.
MY_ID = 8805166996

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

def ask_jarvis(command):
    """Jarvis's phone brain: chat, weather, Wikipedia.
    For the laptop-only skills, he says so honestly instead of faking it."""
    low = command.lower()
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
            return result
        return "Sorry, I couldn't reach the weather service."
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
            return answer
        return "Sorry, I couldn't find that on Wikipedia."
    if "alarm" in low or "calendar" in low or "schedule" in low or "email" in low or "gmail" in low or "remind me to" in low or "my reminders" in low or low.startswith("open "):
        return "I can't do that from Telegram yet, sir — please ask me on the laptop. From here I can chat, check the weather, and look things up on Wikipedia."
    facts = load_facts()
    prompt = "You are JARVIS, a helpful AI assistant. Keep answers short and simple."
    if facts:
        prompt += f"\nThings you remember about the user:\n{facts}"
    prompt += f"\nUser says: {command}"
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt
    )
    return response.text

async def start(update, context):
    """When you tap /start, Jarvis greets you (only you)."""
    if update.effective_user.id != MY_ID:
        return
    await update.message.reply_text("Hello, sir. JARVIS online. How can I assist you today?")

async def handle_message(update, context):
    """When you send a message, Jarvis answers it (only you)."""
    if update.effective_user.id != MY_ID:
        return
    reply = ask_jarvis(update.message.text)
    await update.message.reply_text(reply)

app = Application.builder().token(bot_token).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

print("Jarvis is online on Telegram. Send him a message from your phone!")
app.run_polling()