"""
Bridge v1: the island is the whole app.

  Click the island, or press Ctrl+Alt+B, to turn the interpreter on or off.
  Right-click the island for the menu.

Run from source:  python app.py      Build the .exe: build.bat
"""
import os
import sys

# A --noconsole .exe has no stdout, so print() would crash. Send everything to a log file.
_base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(_base, "bridge.log")
if getattr(sys, "frozen", False) or sys.stdout is None:
    _log = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

# Windows defaults to the cp1252 encoding for files; some libraries assume UTF-8 (Arabic, Hebrew,
# IPA symbols). Restart once in Python's UTF-8 mode so every open() reads them correctly.
if (sys.platform == "win32" and not sys.flags.utf8_mode and not getattr(sys, "frozen", False)
        and not os.environ.get("BRIDGE_NO_UTF8_RESTART")):
    os.environ["BRIDGE_NO_UTF8_RESTART"] = "1"
    import subprocess as _sp
    _sp.Popen([sys.executable, "-X", "utf8", *sys.argv], close_fds=True)
    sys.exit(0)

import subprocess
import threading
import tkinter as tk
import traceback

import config
import hotkey
from interpreter import Interpreter, log
from island import Island


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.island = Island(self.root, on_toggle=self.toggle, on_quit=self.quit,
                             on_open=lambda p: subprocess.Popen(["notepad.exe", p]),
                             files={"Settings": config.SETTINGS_FILE, "Log": LOG_FILE},
                             hotkey=config.HOTKEY, on_language=self.set_language,
                             on_voice_under=self.set_voice_under, on_swap=self.swap)
        self.interp = Interpreter()
        self.interp.on_event = self.island.post
        self.busy = threading.Lock()   # one start/stop at a time

    def set_language(self, side, value):
        """From the island menu. Takes effect on your next sentence, no restart needed."""
        from languages import resolve_pair
        speak, hear = resolve_pair(config.I_SPEAK, config.THEY_HEAR, side, value)
        config.save(I_SPEAK=speak, THEY_HEAR=hear)
        log(f"Languages: I speak {speak}, they hear {hear}")
        self.island.post("languages")
        if self.interp.running:
            # load the new voice now, in the background, so the next sentence doesn't wait for it
            threading.Thread(target=self.interp.voices.get, args=(hear,), daemon=True).start()

    def swap(self):
        """Flip the direction, e.g. Arabic to Hebrew becomes Hebrew to Arabic. In auto mode the new
        target is the language you spoke last (or the most likely other one)."""
        from languages import CODES, LANGS
        speak, hear = config.I_SPEAK, config.THEY_HEAR
        if speak in LANGS:
            new_speak, new_hear = hear, speak
        else:
            fallback = next(c for c in CODES if c != hear)
            new_speak, new_hear = hear, (self.interp.last_src if self.interp.last_src not in (None, hear) else fallback)
        config.save(I_SPEAK=new_speak, THEY_HEAR=new_hear)
        log(f"Swapped: I speak {new_speak}, they hear {new_hear}")
        self.island.post("languages")
        if self.interp.running:
            threading.Thread(target=self.interp.voices.get, args=(new_hear,), daemon=True).start()

    def set_voice_under(self, on):
        """Your real voice quietly under the translation. Applies instantly, even mid-sentence."""
        config.save(ORIGINAL_VOICE_VOLUME=0.3 if on else 0.0)
        log("They also hear my voice:", "on" if on else "off")

    def toggle(self):
        threading.Thread(target=self._toggle, daemon=True).start()

    def _toggle(self):
        if not self.busy.acquire(blocking=False):
            return                      # still loading or stopping, ignore the extra press
        try:
            if self.interp.running:
                self.interp.stop()
            else:
                try:
                    self.interp.start()
                except Exception as e:
                    log("Could not start:", type(e).__name__, str(e)[:300])
                    log(traceback.format_exc(limit=6)[-2000:])
                    self.interp.stop()
                    self.island.post("error", friendly(e))
        finally:
            self.busy.release()

    def quit(self):
        def worker():
            with self.busy:
                self.interp.stop()
            self.root.after(0, self.root.destroy)
        threading.Thread(target=worker, daemon=True).start()

    def run(self):
        log("Bridge started. Click the island or press", config.HOTKEY, "to turn it on.")
        hotkey.listen(config.HOTKEY, self.toggle, on_error=lambda m: self.island.post("error", m))
        self.island.post("off")
        self.root.mainloop()


def friendly(e: Exception) -> str:
    """Turn the common setup mistakes into a short message for the island."""
    text = str(e)
    if "CABLE" in text:
        return "VB-Cable not found, install it and restart"
    if "11434" in text or "Connection refused" in text or "ConnectionError" in type(e).__name__:
        return "Ollama isn't running, start it and try again"
    if "cublas" in text.lower() or "cudnn" in text.lower() or "CUDA" in text:
        return "GPU libraries missing, see README"
    return "Couldn't start, see the log"


if __name__ == "__main__":
    App().run()
