"""
Default settings for the call interpreter.

You don't edit this file in the .exe version: on first run the app writes settings.json
next to the .exe. Change values there (tray menu -> "Open settings") and restart the app.
"""
import json
import os
import sys

# Folder of the .exe (frozen) or of this file (running from source)
BASE_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))

# ── Turning it on and off ─────────────────────────────────────────────
HOTKEY = "ctrl+alt+b"     # works from any app, even mid-call. Modifiers: ctrl, alt, shift, win

# Free the GPU memory when you turn it off (models reload next time, ~5-15 s).
UNLOAD_MODELS_WHEN_OFF = True

# ── Audio devices ─────────────────────────────────────────────────────
# None = Windows default microphone (your real mic). Or a name substring, e.g. "Headset".
MIC_DEVICE = None
# Where the Hebrew voice goes. The call app must use "CABLE Output" as its microphone.
CALL_OUTPUT_DEVICE = "CABLE Input"
# Your real voice, quietly under the translation (like a TV interpreter), so the other side
# hears your tone and knows you're talking. 0 = off (they hear only the translation), 0.3 = quiet.
ORIGINAL_VOICE_VOLUME = 0.0
# Also play the translated voice to your headphones so you hear what was said?
# None = off, or a device name substring like "Headphones" / "Speakers".
MONITOR_DEVICE = None

# ── Languages: "ar" Arabic, "he" Hebrew, "en" English ─────────────────
I_SPEAK = "auto"          # "auto" detects which of the three you're speaking, sentence by sentence
THEY_HEAR = "he"
ARABIC_STYLE = "palestinian"   # when they hear Arabic: "palestinian" (spoken) or "msa" (formal)

# ── Speech recognition ────────────────────────────────────────────────
WHISPER_MODEL = "large-v3-turbo"     # smaller/faster: "medium", "small"
WHISPER_DEVICE = "cuda"              # "cpu" if CUDA gives you trouble (much slower)
WHISPER_COMPUTE = "int8_float16"     # fits easily in 6 GB; on cpu use "int8"

# Voice activity detection: 0 (lenient) .. 3 (strict)
VAD_AGGRESSIVENESS = 2
END_OF_SPEECH_MS = 700    # this much silence = you finished a sentence
MAX_SEGMENT_SECONDS = 12  # long monologues get cut here so the delay stays short

# ── Translation ───────────────────────────────────────────────────────
# "ollama" = fully local (free, offline)   |   "claude" = cloud (better with dialect)
TRANSLATOR = "ollama"

OLLAMA_URL = "http://127.0.0.1:11434"   # not localhost: that can resolve to IPv6, Ollama listens on IPv4
OLLAMA_MODEL = "gemma3:4b"           # ~3.3 GB VRAM. Run once:  ollama pull gemma3:4b

CLAUDE_MODEL = "claude-haiku-5-5"    # needs env var ANTHROPIC_API_KEY

# How many previous sentences to give the translator as context (helps pronouns, names)
CONTEXT_SENTENCES = 3

# ── Voices (Piper on CPU; Hebrew adds Phonikud for vowels) ────────────
MODELS_DIR = os.path.join(BASE_DIR, "models")
TTS_SPEED = 1.0           # >1 = slower, <1 = faster (Piper length_scale)


# ── The island (Dynamic Island-style pill at the top of the screen) ───
SHOW_ISLAND = True
ISLAND_SHOW_TEXT = True        # False = status only, never shows what you said
ISLAND_RESULT_SECONDS = 5      # how long a translation stays expanded

# ── settings.json overrides ───────────────────────────────────────────
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")
_EDITABLE = [k for k in list(globals()) if k.isupper() and k not in ("BASE_DIR", "MODELS_DIR", "SETTINGS_FILE")]


def load_settings():
    g = globals()
    if not os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({k: g[k] for k in _EDITABLE}, f, indent=2, ensure_ascii=False)
        return
    with open(SETTINGS_FILE, encoding="utf-8") as f:
        for k, v in json.load(f).items():
            if k in _EDITABLE:
                g[k] = v


def save(**changes):
    """Change settings from the app (e.g. the island's language menu) and keep them for next time."""
    g = globals()
    for k, v in changes.items():
        if k in _EDITABLE:
            g[k] = v
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({k: g[k] for k in _EDITABLE}, f, indent=2, ensure_ascii=False)


try:
    load_settings()
except Exception as e:  # a typo in settings.json shouldn't stop the app from starting
    print("settings.json could not be read, using defaults:", e)
