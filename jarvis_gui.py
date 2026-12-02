"""Jarvis's window: talk to him in a chat window instead of the terminal.
Built with Tkinter (already inside Python — no install needed)."""
import threading
import tkinter as tk
from tkinter import scrolledtext
from jarvis_brain import ask_jarvis, greet, speak_async, stop_speaking, start_alarm_thread

# Start the background clock (alarms still work from the window).
start_alarm_thread()

root = tk.Tk()
root.title("JARVIS")
root.geometry("500x620")
root.configure(bg="#121212")

chat = scrolledtext.ScrolledText(root, wrap=tk.WORD, state=tk.DISABLED, bg="#121212", fg="#e0e0e0", font=("Segoe UI", 11))
chat.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

entry = tk.Entry(root, bg="#1e1e1e", fg="white", font=("Segoe UI", 11), insertbackground="white")
entry.pack(padx=10, pady=(0, 5), fill=tk.X)

def show(text):
    """Add a line to the chat window."""
    chat.config(state=tk.NORMAL)
    chat.insert(tk.END, text + "\n\n")
    chat.config(state=tk.DISABLED)
    chat.see(tk.END)

def answer_in_background(text):
    """Think in the background, so the window never freezes."""
    low = text.lower()
    if "bye" in low or "shutdown" in low:
        root.after(0, lambda: show("JARVIS: Goodbye, sir. Shutting down."))
        speak_async("Goodbye, sir. Shutting down.")
        root.after(2000, root.destroy)
        return
    reply = ask_jarvis(text)
    root.after(0, lambda: show("JARVIS: " + reply))
    speak_async(reply)

def send():
    """Send your typed message to Jarvis."""
    text = entry.get().strip()
    if not text:
        return
    show("You: " + text)
    entry.delete(0, tk.END)
    threading.Thread(target=answer_in_background, args=(text,), daemon=True).start()

def stop_button():
    """Stop Jarvis mid-sentence."""
    stop_speaking()
    show("Stopped, sir.")

buttons = tk.Frame(root, bg="#121212")
buttons.pack(pady=(0, 10))

send_btn = tk.Button(buttons, text="Send", bg="#0d47a1", fg="white", font=("Segoe UI", 11), command=send)
send_btn.pack(side=tk.LEFT, padx=5)

stop_btn = tk.Button(buttons, text="Stop", bg="#b71c1c", fg="white", font=("Segoe UI", 11), command=stop_button)
stop_btn.pack(side=tk.LEFT, padx=5)

# Pressing Enter sends the message too.
entry.bind("<Return>", lambda e: send())

greeting = greet()
show("JARVIS: " + greeting)
speak_async(greeting)

root.mainloop()