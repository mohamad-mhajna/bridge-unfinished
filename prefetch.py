"""
Downloads everything Bridge needs ahead of time, so the first time you turn it on
it starts in seconds instead of downloading mid-call. setup.ps1 runs this.

    python prefetch.py
"""
import config
from download_models import VOICES, ensure_voice


def main():
    from faster_whisper import download_model

    print(f"Speech recognition model ({config.WHISPER_MODEL}), about 1.6 GB...", flush=True)
    download_model(config.WHISPER_MODEL)          # same cache WhisperModel() reads from later
    for lang in VOICES:
        print(f"Voice: {lang}...", flush=True)
        ensure_voice(lang, config.MODELS_DIR)
    print("All models downloaded.", flush=True)


if __name__ == "__main__":
    main()
