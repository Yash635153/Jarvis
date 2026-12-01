name = input("Hello, I am JARVIS. What is your name? ")
print(f"Nice to meet you, {name}.")

while True:
    command = input("What can I do for you? (type 'bye' to exit) ")
    if command.lower() == "bye":
        print("Goodbye, sir. Shutting down.")
        break
    else:
        print(f"You said: {command}. I'm still learning, so I can't do that yet!")