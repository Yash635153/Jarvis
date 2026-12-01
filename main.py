import os
from google import genai

# Read the secret key from key.txt (never put the key in the code)
with open("key.txt") as f:
    api_key = f.read().strip()

client = genai.Client(api_key=api_key)

# Memory: if Jarvis already knows your name, greet you back.
# If not, ask once and write it in his notebook (memory.txt).
if os.path.exists("memory.txt"):
    with open("memory.txt") as f:
        name = f.read().strip()
    print(f"Welcome back, {name}!")
else:
    name = input("Hello, I am JARVIS. What is your name? ")
    with open("memory.txt", "w") as f:
        f.write(name)
    print(f"Nice to meet you, {name}. I'll remember you now.")

while True:
    command = input("What can I do for you? (type 'bye' to exit) ")
    if command.lower() == "bye":
        print("Goodbye, sir. Shutting down.")
        break
    else:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"You are JARVIS, a helpful AI assistant. Keep answers short and simple. User says: {command}"
        )
        print(f"JARVIS: {response.text}")