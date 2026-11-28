"""Downloads each language's voice the first time it's used. The app calls this itself."""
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
        paths[key] = path
    return paths


if __name__ == "__main__":
    import config
    for lang in VOICES:
        ensure_voice(lang, config.MODELS_DIR)
    print("done")
