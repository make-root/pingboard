"""Small windows with messages in the corner of the screen (tkinter)."""

import sys
import tkinter as tk

SECONDS = 10
MOST = 5  # windows at once; the oldest gives way
WIDTH = 340
GAP = 10
COLORS = {True: "#1a7f37", False: "#b3261e"}


class Popups:
    def __init__(self, root, on_click):
        self.root, self._on_click = root, on_click
        self.windows = []

    def show(self, popup):
        while len(self.windows) >= MOST:
            self.close(self.windows[0])
        window = tk.Toplevel(self.root, background=COLORS[popup.ok])
        window.withdraw()
        window.title("Pingboard")
        window.overrideredirect(True)  # no title bar, and the keyboard stays where it was
        frame = tk.Frame(window, background=COLORS[popup.ok], padx=14, pady=10)
        frame.pack(fill="both", expand=True)
        cross = tk.Label(frame, text="✕", foreground="white", background=COLORS[popup.ok])
        cross.pack(side="right", anchor="n")
        cross.bind("<Button-1>", lambda _: self.close(window))
        parts = [frame]
        for i, text in enumerate((popup.title, *popup.lines)):
            label = tk.Label(frame, text=text, foreground="white", background=COLORS[popup.ok],
                             justify="left", anchor="w", wraplength=WIDTH - 60,
                             font="TkCaptionFont" if i == 0 else "TkDefaultFont")
            label.pack(fill="x")
            parts.append(label)
        for part in parts:
            part.bind("<Button-1>", lambda _: self._clicked(window))
        self.windows.append(window)
        self._arrange()
        window.deiconify()
        window.update_idletasks()  # macOS forgets the next line if the window is not shown yet
        window.attributes("-topmost", True)
        window.after(SECONDS * 1000, lambda: self.close(window))

    def _arrange(self):
        """The newest is nearest to the corner, away from the system's own messages."""
        screen, tall = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        top = sys.platform == "win32"
        for window in self.windows:
            window.update_idletasks()
        heights = {window: window.winfo_reqheight() for window in self.windows}
        while len(self.windows) > 1 and sum(heights.values()) + GAP * len(heights) > tall - 120:
            heights.pop(self.windows[0])
            self.windows.pop(0).destroy()
        y = 20 if top else tall - 90
        for window in reversed(self.windows):
            height = heights[window]
            if not top:
                y -= height
            window.geometry(f"{WIDTH}x{height}+{screen - WIDTH - 20}+{y}")
            y += height + GAP if top else -GAP

    def _clicked(self, window):
        self.close(window)
        self._on_click()

    def close(self, window):
        if window in self.windows:  # otherwise closed already
            self.windows.remove(window)
            window.destroy()
            self._arrange()
