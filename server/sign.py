"""Full-screen LIVE sign for the camera laptop, so anyone in the room knows they're on camera.
Esc hides it for 10 minutes."""
import ctypes, threading, time, tkinter as tk, urllib.error, urllib.request

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED: keep the screen on
ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
live = False


def check():
    global live
    while True:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8090/frame.jpg", timeout=5) as r:
                live = r.status == 200
        except urllib.error.HTTPError as e:
            live = e.code == 429                # busy with many viewers is still live
        except Exception:
            live = False
        time.sleep(3)


root = tk.Tk()
root.title("Plant cam LIVE sign")
root.configure(bg="white", cursor="none")
root.attributes("-fullscreen", True)
root.attributes("-topmost", True)
W, H = root.winfo_screenwidth(), root.winfo_screenheight()
c = tk.Canvas(root, bg="white", highlightthickness=0)
c.pack(fill="both", expand=True)
RED = "#e00000"
size = int(H * 0.42)
text = c.create_text(W * 0.44, H / 2, text="LIVE", fill=RED, font=("Arial", -size, "bold"))
x1, y1, x2, y2 = c.bbox(text)
r = size * 0.13
dot = c.create_oval(x2 + r * 0.8, H / 2 - r, x2 + r * 2.8, H / 2 + r, fill=RED, outline="")
on = True


def blink():
    global on
    on = not on
    c.itemconfigure(text, text="LIVE" if live else "CAMERA OFF", fill=RED if live else "#777777",
                    font=("Arial", -size if live else -size // 3, "bold"))
    c.itemconfigure(dot, state="normal" if live and on else "hidden")
    root.after(600, blink)


def show():
    root.deiconify()
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)


def hide(_):
    root.withdraw()
    root.after(600_000, show)


root.bind("<Escape>", hide)
threading.Thread(target=check, daemon=True).start()
root.after(1500, blink)
root.mainloop()
