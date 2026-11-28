"""
A global hotkey (works while Zoom or WhatsApp has focus) using the Windows API directly,
so it needs no extra package and no admin rights.
"""
import sys
import threading

MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+b' -> (modifier flags, virtual-key code)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    *mods, key = parts
    flags = MOD_NOREPEAT
    for m in mods:
        if m not in MODIFIERS:
            raise ValueError(f"unknown modifier '{m}' in hotkey '{spec}'")
        flags |= MODIFIERS[m]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key == "space":
        vk = 0x20
    else:
        raise ValueError(f"unsupported key '{key}' in hotkey '{spec}'")
    return flags, vk


def listen(spec: str, callback, on_error=None):
    """Calls callback() every time the hotkey is pressed. Runs in its own thread."""
    if sys.platform != "win32":
        return

    def run():
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.windll.user32
        try:
            flags, vk = parse_hotkey(spec)
        except ValueError as e:
            if on_error:
                on_error(str(e))
            return
        # hWnd=None ties the hotkey to this thread's message queue
        if not user32.RegisterHotKey(None, 1, flags, vk):
            if on_error:
                on_error(f"{spec} is already used by another app, change HOTKEY in settings.json")
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                callback()

    threading.Thread(target=run, daemon=True, name="hotkey").start()
