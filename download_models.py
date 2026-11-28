"""Downloads each language's voice the first time it's used. The app calls this itself."""
import json
import os
import urllib.request

PHONIKUD = "https://huggingface.co/thewh1teagle"
PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

# name on disk -> url
VOICES = {
    "he": {   # ~100 MB. Phonikud adds vowels, then a Piper voice trained on Hebrew
        "phonikud": ("phonikud-1.0.int8.onnx", f"{PHONIKUD}/phonikud-onnx/resolve/main/phonikud-1.0.int8.onnx"),
        "model": ("he-shaul.onnx", f"{PHONIKUD}/phonikud-tts-checkpoints/resolve/main/shaul.onnx"),
        "config": ("he-shaul.onnx.json", f"{PHONIKUD}/phonikud-tts-checkpoints/resolve/main/model.config.json"),
    },
    "ar": {   # ~60 MB. Jordanian speaker, close to Palestinian
        "model": ("ar_JO-kareem-medium.onnx", f"{PIPER}/ar/ar_JO/kareem/medium/ar_JO-kareem-medium.onnx"),
        "config": ("ar_JO-kareem-medium.onnx.json", f"{PIPER}/ar/ar_JO/kareem/medium/ar_JO-kareem-medium.onnx.json"),
    },
    "en": {   # ~60 MB
        "model": ("en_US-lessac-medium.onnx", f"{PIPER}/en/en_US/lessac/medium/en_US-lessac-medium.onnx"),
        "config": ("en_US-lessac-medium.onnx.json", f"{PIPER}/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"),
    },
}


def ensure_voice(lang: str, models_dir: str) -> dict:
    os.makedirs(models_dir, exist_ok=True)
    paths = {}
    for key, (name, url) in VOICES[lang].items():
        path = os.path.join(models_dir, name)
        if not os.path.exists(path):
            print("downloading", name, "...", flush=True)
            urllib.request.urlretrieve(url, path + ".part")
            os.replace(path + ".part", path)
        if path.endswith(".json"):
            make_ascii(path)
        paths[key] = path
    return paths


def make_ascii(path: str):
    """Voice configs hold IPA symbols (ʃ, ʔ, ...). piper-onnx opens them without an encoding, so on
    Windows they're read as cp1252 and fail. Rewriting them with \\u escapes makes them pure ASCII,
    which reads the same in any encoding and decodes to exactly the same JSON."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        raw.decode("ascii")
        return                                  # already fine
    except UnicodeDecodeError:
        pass
    data = json.loads(raw.decode("utf-8"))
    with open(path, "w", encoding="ascii") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)


if __name__ == "__main__":
    import config
    for lang in VOICES:
        ensure_voice(lang, config.MODELS_DIR)
    print("done")
