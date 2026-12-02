import pyautogui

shot = pyautogui.screenshot()
shot.save("screenshot.png")
print("Screenshot saved! Size:", shot.size)