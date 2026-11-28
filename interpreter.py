"""
The live pipeline:  your mic -> sentence detection -> Whisper (text + which language you spoke)
                    -> translator (Arabic / Hebrew / English) -> voice -> CABLE Input
Everything is created in start() and destroyed in stop(), so nothing runs while it's off.
"""
import collections
import gc
import glob
import os
import queue
import re
import site
import sys
import threading
import time

import numpy as np
import requests

import config
from languages import (EXAMPLES, LANGS, target_script_share, pick_language, strip_tashkeel, system_prompt,
                       user_message)

SAMPLE_RATE = 16000
OLLAMA_CTX = 2048      # tokens of context for the translator: plenty for a sentence plus 3 of history
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480

# Whisper is known to "hear" these YouTube-outro phrases in silence/noise. Drop them.
HALLUCINATIONS = [
    "ترجمة نانسي قنقر", "نانسي قنقر", "اشتركوا في القناة", "اشترك في القناة",
    "شكرا للمشاهدة", "شكراً للمشاهدة", "موسيقى", "السلام عليكم ورحمة الله وبركاته",
    "Thanks for watching!", "Thanks for watching.", "Thank you for watching.",
    "Please subscribe to my channel.", "Subtitles by the Amara.org community",
    "תודה שצפיתם", "תודה רבה שצפיתם", "כתוביות על ידי",
]


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


# ── helpers ───────────────────────────────────────────────────────────
def add_cuda_dll_paths():
    """faster-whisper on Windows needs cuBLAS/cuDNN DLLs. If they were installed with
    pip (nvidia-cublas-cu12, nvidia-cudnn-cu12), make Windows find them."""
    if sys.platform != "win32":
        return
    roots = site.getsitepackages() + [site.getusersitepackages()]
    if getattr(sys, "frozen", False):          # inside the .exe, PyInstaller unpacks here
        roots.insert(0, sys._MEIPASS)
    for root in roots:
        for bin_dir in glob.glob(os.path.join(root, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(bin_dir)
                os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
            except OSError:
                pass


def find_device(name, kind):
    """Return a sounddevice index for a name substring (None -> system default)."""
    import sounddevice as sd

    if name is None:
        return None
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, dev in enumerate(sd.query_devices()):
        # hostapi 0 is MME on Windows: it resamples for us, so any sample rate works
        if name.lower() in dev["name"].lower() and dev[key] > 0 and dev["hostapi"] == 0:
            return i
    for i, dev in enumerate(sd.query_devices()):
        if name.lower() in dev["name"].lower() and dev[key] > 0:
            return i
    raise RuntimeError(f'No {kind} device matching "{name}". Run:  python main.py --devices')


def mic_level(frame: np.ndarray) -> float:
    """0..1 loudness of one frame, on a -50..-10 dBFS scale (what a voice actually spans)."""
    rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) + 1e-9
    db = 20 * np.log10(rms / 32768)
    return float(min(1.0, max(0.0, (db + 50) / 40)))


def clean_transcript(text: str) -> str:
    text = text.strip()
    for h in HALLUCINATIONS:
        text = text.replace(h, "")
    text = text.strip(" .،,؟?!-")
    # anything with no actual letters (just "..." or "؟") is noise
    if not re.search(r"[؀-ۿ֐-׿A-Za-z]", text):
        return ""
    return text


# ── sentence detection ────────────────────────────────────────────────
class Segmenter:
    """Feeds 30 ms frames through a VAD and returns whole utterances."""

    def __init__(self, is_speech):
        self.is_speech = is_speech
        self.pre_roll = collections.deque(maxlen=10)      # 300 ms kept before speech starts
        self.recent = collections.deque(maxlen=10)        # for start detection
        self.frames = []
        self.in_speech = False
        self.silence_frames = 0
        self.speech_frames = 0
        self.end_frames = config.END_OF_SPEECH_MS // FRAME_MS
        self.max_frames = config.MAX_SEGMENT_SECONDS * 1000 // FRAME_MS

    def push(self, frame: np.ndarray):
        """frame: int16, FRAME_SAMPLES long. Returns float32 audio when an utterance ends."""
        speech = self.is_speech(frame)
        if not self.in_speech:
            self.pre_roll.append(frame)
            self.recent.append(speech)
            if sum(self.recent) >= 4:                     # ~120 ms of speech in the last 300 ms
                self.in_speech = True
                self.frames = list(self.pre_roll)
                self.silence_frames = 0
                self.speech_frames = sum(self.recent)
            return None

        self.frames.append(frame)
        self.silence_frames = 0 if speech else self.silence_frames + 1
        self.speech_frames += speech
        if self.silence_frames >= self.end_frames or len(self.frames) >= self.max_frames:
            audio = np.concatenate(self.frames).astype(np.float32) / 32768.0
            self.in_speech = False
            self.frames = []
            self.pre_roll.clear()
            self.recent.clear()
            if self.speech_frames * FRAME_MS < 400:       # under 0.4 s of actual speech: a cough
                return None
            return audio
        return None


# ── translation ───────────────────────────────────────────────────────
def _looks_like_a_reply(said: str, out: str) -> bool:
    """A translation keeps statements as statements. A question mark that wasn't there is the usual sign
    that a small model started talking back ("explain to me" -> "what do you want me to explain?")."""
    asked = "?" in said or "؟" in said
    return "?" in out and not asked


class Translator:
    def __init__(self):
        self.history = collections.deque(maxlen=config.CONTEXT_SENTENCES)
        self.pair = None

    def _messages(self, text):
        src, dst = self.pair
        msgs = []
        for ex in EXAMPLES:      # worked examples first: they show "translate, never answer"
            msgs.append({"role": "user", "content": user_message(ex[src], src, dst)})
            msgs.append({"role": "assistant", "content": ex[dst]})
        earlier = [said for said, _ in self.history]
        msgs.append({"role": "user", "content": user_message(text, src, dst, earlier)})
        return msgs

    def translate(self, text: str, src: str, dst: str) -> str:
        if (src, dst) != self.pair:          # context from another language pair would only confuse it
            self.history.clear()
            self.pair = (src, dst)
        prompt = system_prompt(src, dst, config.ARABIC_STYLE)
        out = self._ask(text, prompt)
        if self.history and _looks_like_a_reply(text, out):
            log("  the translator answered instead of translating, retrying without context")
            self.history.clear()
            out = self._ask(text, prompt)
        # small models sometimes copy an earlier answer from the context instead of translating:
        # same output, different input -> ask again without any history
        if out and any(out == old_out and text != old_in for old_in, old_out in self.history):
            log("  the translator repeated an earlier answer, retrying without context")
            self.history.clear()
            out = self._ask(text, prompt)
        if out:
            self.history.append((text, out))
        return out

    def _ask(self, text, prompt):
        out = self._claude(text, prompt) if config.TRANSLATOR == "claude" else self._ollama(text, prompt)
        out = out.strip().splitlines()[0] if out.strip() else ""
        out = re.sub(r"</?text>", "", out)
        return out.strip().strip('"').strip()

    def _ollama(self, text, prompt):
        r = requests.post(f"{config.OLLAMA_URL}/api/chat", timeout=60, json={
            "model": config.OLLAMA_MODEL,
            "messages": [{"role": "system", "content": prompt}] + self._messages(text),
            "stream": False,
            "keep_alive": "30m",
            # one sentence in, one sentence out: a small context keeps the model (and its memory)
            # small enough to stay fully on a 6 GB GPU next to Whisper, which is what makes it fast
            "options": {"temperature": 0, "num_ctx": OLLAMA_CTX, "num_predict": 160},
        })
        r.raise_for_status()
        return r.json()["message"]["content"]

    def _claude(self, text, prompt):
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("Set the ANTHROPIC_API_KEY environment variable to use TRANSLATOR='claude'")
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=30, headers={
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }, json={
            "model": config.CLAUDE_MODEL,
            "max_tokens": 400,
            "system": prompt,
            "messages": self._messages(text),
        })
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])

    def warm_up(self):
        if config.TRANSLATOR == "ollama":
            # loads the model into VRAM now (with the same small context), instead of on your first sentence
            requests.post(f"{config.OLLAMA_URL}/api/generate", timeout=120,
                          json={"model": config.OLLAMA_MODEL, "keep_alive": "30m",
                                "options": {"num_ctx": OLLAMA_CTX}})
            try:   # where did it load? anything not on the GPU makes translation slow
                for m in requests.get(f"{config.OLLAMA_URL}/api/ps", timeout=5).json().get("models", []):
                    total, vram = m.get("size", 0), m.get("size_vram", 0)
                    if total:
                        log(f"Translator {m.get('name')}: {total / 1e9:.1f} GB, {100 * vram / total:.0f}% on the GPU"
                            + ("" if vram >= total * 0.98 else "  <- partly on the CPU, translations will be slow"))
            except Exception as e:
                log("Could not read Ollama's memory use:", e)

    def unload(self):
        if config.TRANSLATOR == "ollama":
            try:
                requests.post(f"{config.OLLAMA_URL}/api/generate", timeout=10,
                              json={"model": config.OLLAMA_MODEL, "keep_alive": 0})
            except requests.RequestException:
                pass


# ── voices ────────────────────────────────────────────────────────────
class HebrewVoice:
    """Hebrew needs vowels added first (Phonikud), then its own pronunciation rules."""

    def __init__(self, paths):
        from phonikud import phonemize
        from phonikud_onnx import Phonikud
        from piper_onnx import Piper

        self._phonemize = phonemize
        self.nikud = Phonikud(paths["phonikud"])
        self.piper = Piper(paths["model"], paths["config"])

    def speak(self, text: str):
        phonemes = self._phonemize(self.nikud.add_diacritics(text))
        return _synth(self.piper, phonemes)


class PiperVoice:
    """Arabic and English: standard Piper voices, pronounced with espeak-ng."""

    def __init__(self, paths):
        from piper_onnx import Piper   # also points phonemizer at the espeak-ng bundled with it
        from phonemizer import phonemize

        self._phonemize = phonemize
        self.piper = Piper(paths["model"], paths["config"])
        self.espeak_voice = self.piper.config.get("espeak", {}).get("voice", "en-us")

    def speak(self, text: str):
        phonemes = self._phonemize(text, language=self.espeak_voice, backend="espeak",
                                   preserve_punctuation=True, with_stress=True, njobs=1)
        return _synth(self.piper, phonemes)


def _synth(piper, phonemes):
    base = piper.config["inference"]["length_scale"]
    samples, sr = piper.create(phonemes, is_phonemes=True, length_scale=base * config.TTS_SPEED)
    return np.asarray(samples, dtype=np.float32), sr


class Voices:
    """Loads each language's voice the first time it's needed (CPU only, ~1-2 s each)."""

    def __init__(self):
        self._loaded = {}
        self._lock = threading.Lock()

    def get(self, lang):
        with self._lock:
            if lang not in self._loaded:
                from download_models import ensure_voice
                log(f"Loading {LANGS[lang]['name']} voice...")
                paths = ensure_voice(lang, config.MODELS_DIR)   # downloads on first use
                self._loaded[lang] = HebrewVoice(paths) if lang == "he" else PiperVoice(paths)
            return self._loaded[lang]


def play(samples, sr, device):
    """Play audio on one device and wait until it's done (used for the optional headphones monitor)."""
    import sounddevice as sd

    with sd.OutputStream(samplerate=sr, channels=1, dtype="float32", device=device) as s:
        s.write(np.ascontiguousarray(samples.reshape(-1, 1)))


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Linear resampling. Plenty for speech, and it needs no extra library."""
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    n = max(1, int(round(len(x) * sr_out / sr_in)))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def take(chunks: collections.deque, n: int) -> np.ndarray:
    """Pop up to n samples from a queue of arrays; the result is zero-padded to exactly n."""
    out = np.zeros(n, np.float32)
    filled = 0
    while chunks and filled < n:
        head = chunks[0]
        k = min(n - filled, len(head))
        out[filled:filled + k] = head[:k]
        filled += k
        if k == len(head):
            chunks.popleft()
        else:
            chunks[0] = head[k:]
    return out


class CableMixer:
    """One continuous stream into the virtual cable: the translation, plus (optionally)
    your real voice quietly underneath, like a TV interpreter. ORIGINAL_VOICE_VOLUME
    is read on every block, so switching it from the island takes effect instantly."""

    RATE = 22050                 # the voices' native rate, so speech needs no resampling
    MAX_MIC_BACKLOG = 0.25       # seconds; older mic audio is dropped so your voice never lags behind

    def __init__(self, device):
        import sounddevice as sd

        self.lock = threading.Lock()
        self.speech = collections.deque()
        self.mic = collections.deque()
        self.mic_len = 0
        self.stream = sd.OutputStream(samplerate=self.RATE, channels=1, dtype="float32",
                                      device=device, callback=self._fill, latency="low")
        self.stream.start()

    def add_mic(self, frame_int16: np.ndarray):
        if config.ORIGINAL_VOICE_VOLUME <= 0:
            return
        x = resample(frame_int16.astype(np.float32) / 32768.0, SAMPLE_RATE, self.RATE)
        with self.lock:
            self.mic.append(x)
            self.mic_len += len(x)
            while self.mic_len > self.RATE * self.MAX_MIC_BACKLOG:
                self.mic_len -= len(self.mic.popleft())

    def add_speech(self, samples: np.ndarray, sr: int):
        with self.lock:
            self.speech.append(resample(samples, sr, self.RATE))

    def _fill(self, outdata, frames, t, status):
        with self.lock:
            voice = take(self.mic, frames)
            self.mic_len = sum(len(c) for c in self.mic)    # a handful of 30 ms chunks at most
            speech = take(self.speech, frames)
        outdata[:, 0] = np.clip(speech + voice * float(config.ORIGINAL_VOICE_VOLUME), -1.0, 1.0)

    def close(self):
        self.stream.stop()
        self.stream.close()


# ── the whole thing ───────────────────────────────────────────────────
class Interpreter:
    def __init__(self):
        self.running = False
        self.whisper = None
        self.voices = Voices()
        self.translator = Translator()
        self._threads = []
        self._stream = None
        self._mixer = None
        self._deaf_until = 0.0        # ignore the mic until then: our own voice is playing on the speakers
        self._play_end = 0.0          # when the last queued translation finishes playing
        self.last_src = None          # language of the last sentence you spoke (for Swap in auto mode)
        self.on_event = lambda event, data=None: None   # the island listens here

    def _load_models(self):
        if self.whisper is None:
            add_cuda_dll_paths()
            from faster_whisper import WhisperModel
            log(f"Loading Whisper {config.WHISPER_MODEL} on {config.WHISPER_DEVICE}...")
            self.whisper = WhisperModel(config.WHISPER_MODEL, device=config.WHISPER_DEVICE,
                                        compute_type=config.WHISPER_COMPUTE)
        self.voices.get(config.THEY_HEAR)
        log(f"Loading translator ({config.TRANSLATOR})...")
        self.translator.warm_up()

    def start(self):
        if self.running:
            return
        import sounddevice as sd
        import webrtcvad

        self.on_event("loading")
        self._load_models()
        mic = find_device(config.MIC_DEVICE, "input")
        cable = find_device(config.CALL_OUTPUT_DEVICE, "output")
        monitor = find_device(config.MONITOR_DEVICE, "output") if config.MONITOR_DEVICE else None
        self._mixer = CableMixer(cable)
        import sounddevice as _sd
        name = lambda i, kind: _sd.query_devices(i if i is not None else _sd.default.device[0 if kind == "in" else 1])["name"]
        log(f"Mic: {name(mic, 'in')} | call output: {name(cable, 'out')}"
            + (f" | monitor: {name(monitor, 'out')}" if monitor is not None else " | monitor: off"))

        vad = webrtcvad.Vad(config.VAD_AGGRESSIVENESS)
        segmenter = Segmenter(lambda f: vad.is_speech(f.tobytes(), SAMPLE_RATE))
        self._frames = queue.Queue()
        self._utterances = queue.Queue()
        self._speech = queue.Queue()
        self.translator.history.clear()
        self.running = True

        def on_audio(indata, frames, t, status):
            frame = indata[:, 0].copy()
            self._frames.put(frame)
            self._mixer.add_mic(frame)      # your real voice under the translation, if switched on

        def vad_loop():
            last_level = 0.0
            peak, quiet_since = 0.0, time.monotonic()
            while self.running:
                try:
                    frame = self._frames.get(timeout=0.5)
                except queue.Empty:
                    continue
                if time.monotonic() < self._deaf_until:
                    # Bridge itself is talking out loud: don't let the mic hear it and translate it again
                    if segmenter.in_speech:
                        segmenter.in_speech = False
                        segmenter.frames = []
                    segmenter.pre_roll.clear()
                    segmenter.recent.clear()
                    quiet_since = time.monotonic()
                    continue
                was_speaking = segmenter.in_speech
                lvl = mic_level(frame)
                peak = max(peak, lvl)
                if not segmenter.in_speech and time.monotonic() - quiet_since > 15:
                    # nothing for 15 s: say whether the mic hears anything at all
                    log(f"No speech in the last 15 s (loudest mic level {peak:.2f}; "
                        f"{'the mic seems silent or muted' if peak < 0.15 else 'sound but no speech detected'})")
                    peak, quiet_since = 0.0, time.monotonic()
                audio = segmenter.push(frame)
                if segmenter.in_speech and not was_speaking:
                    self.on_event("listening")
                if segmenter.in_speech and time.monotonic() - last_level > 0.06:
                    last_level = time.monotonic()
                    self.on_event("level", mic_level(frame))
                if audio is not None:
                    log(f"Heard {len(audio) / SAMPLE_RATE:.1f} s of speech, recognizing...")
                    quiet_since = time.monotonic()
                    self.on_event("thinking")
                    self._utterances.put((audio, time.monotonic()))
                elif was_speaking and not segmenter.in_speech:
                    quiet_since = time.monotonic()
                    self.on_event("idle")              # it was just a cough

        def work_loop():
            while self.running:
                try:
                    audio, heard_at = self._utterances.get(timeout=0.5)
                except queue.Empty:
                    continue
                try:
                    dst = config.THEY_HEAR            # read every sentence: you can switch mid-call
                    t0 = time.perf_counter()
                    src, said = self._transcribe(audio)
                    if src:
                        self.last_src = src
                    if not said:
                        log("  dropped: nothing understandable in it")
                        self.on_event("idle")
                        continue
                    if src != dst and target_script_share(said, dst) > 0.3:
                        log("  dropped: mixed scripts, that's Bridge hearing its own voice (echo)")
                        self.on_event("idle")
                        continue
                    if src == dst:
                        log(f"Heard {LANGS[src]['name']}, which is already the target. Nothing to translate.")
                        self.on_event("idle")
                        continue
                    t1 = time.perf_counter()
                    log(f"  translating to {LANGS[dst]['name']}...")
                    translated = self.translator.translate(said, src, dst)
                    log(f"  translated in {time.perf_counter() - t1:.1f} s: {strip_tashkeel(translated)[:120]}")
                    if not translated:
                        log("  dropped: the translator returned nothing")
                        self.on_event("idle")
                        continue
                    t2 = time.perf_counter()
                    samples, sr = self.voices.get(dst).speak(translated)
                    t3 = time.perf_counter()
                    if not self.running:
                        log("  (finished after Bridge was turned off, not played)")
                        continue
                    shown = strip_tashkeel(translated)   # diacritics help the voice, not the reader
                    log(f"{src.upper()}: {said}")
                    log(f"{dst.upper()}: {shown}   [stt {t1-t0:.1f}s  translate {t2-t1:.1f}s  voice {t3-t2:.1f}s]")
                    self._speech.put((samples, sr))
                    # seconds from the moment you stopped talking until the translation is ready to play
                    self.on_event("result", (src, said, dst, shown, time.monotonic() - heard_at))
                except Exception as e:  # keep the call going even if one sentence fails
                    log("  Error on this sentence:", type(e).__name__, str(e)[:300])
                    self.on_event("idle")

        def speak_loop():
            while self.running:
                try:
                    samples, sr = self._speech.get(timeout=0.5)
                except queue.Empty:
                    continue
                self._mixer.add_speech(samples, sr)
                start = max(time.monotonic(), self._play_end)
                self._play_end = start + len(samples) / sr
                self.on_event("speaking", (start, self._play_end))      # the island shows the progress
                if monitor is not None:
                    # it's audible in the room now: stop listening until it's done, plus a short tail
                    self._deaf_until = time.monotonic() + len(samples) / sr + 0.6
                    play(samples, sr, monitor)
                    self._deaf_until = time.monotonic() + 0.6

        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                      blocksize=FRAME_SAMPLES, device=mic, callback=on_audio)
        self._stream.start()
        self._threads = [threading.Thread(target=f, daemon=True) for f in (vad_loop, work_loop, speak_loop)]
        for t in self._threads:
            t.start()
        log(f"Interpreter ON. I speak: {config.I_SPEAK}, they hear: {config.THEY_HEAR}")
        self.on_event("on")

    def _transcribe(self, audio):
        """Returns (language code, text). In auto mode Whisper detects the language,
        limited to our three. A wrong guess (Arabic heard as Persian) gets one re-run."""
        forced = config.I_SPEAK if config.I_SPEAK in LANGS else None
        opts = dict(beam_size=1, condition_on_previous_text=False, vad_filter=False)
        segs, info = self.whisper.transcribe(audio, language=forced, **opts)
        lang = pick_language(info.language, getattr(info, "all_language_probs", None), forced)
        if lang is None:
            log(f"  dropped: Whisper heard '{info.language}', not Arabic, Hebrew or English")
            return None, ""
        if lang != info.language:
            segs, info = self.whisper.transcribe(audio, language=lang, **opts)
        raw = " ".join(s.text for s in segs)
        log(f"  Whisper ({lang}, {info.language_probability:.0%} sure): {raw.strip()[:120]}")
        return lang, clean_transcript(raw)

    def stop(self):
        if not self.running and self._mixer is None and self._stream is None:
            return
        was_running = self.running
        self.running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if self._mixer is not None:
            self._mixer.close()
            self._mixer = None
        for t in self._threads:
            t.join(timeout=3)
        self._threads = []
        if config.UNLOAD_MODELS_WHEN_OFF:
            self.whisper = None
            self.voices = Voices()          # the voices hold ~0.5 GB of RAM; let them go too
            self.translator.unload()
            gc.collect()
            log("Models unloaded, GPU and RAM freed.")
        if was_running:
            log("Interpreter OFF.")
            self.on_event("off")
