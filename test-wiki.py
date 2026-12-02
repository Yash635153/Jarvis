import wikipedia

wikipedia.set_user_agent("JarvisAssistant/1.0")

try:
    print(wikipedia.summary("APJ Abdul Kalam", sentences=2))
except Exception as e:
    print("ERROR:", type(e).__name__, e)
    import wikipedia

wikipedia.set_user_agent("JarvisAssistant/1.0")

try:
    results = wikipedia.search("APJ Abdul Kalam")
    print("Found:", results)
    print(wikipedia.summary(results[0], sentences=2, auto_suggest=False))
except Exception as e:
    print("ERROR:", type(e).__name__, e)