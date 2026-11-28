# Bridge: live interpreter for calls in Arabic, Hebrew and English

**Speak one language in a call. The other person hears another.** Any direction between Arabic, Hebrew and English.
Runs 100% locally on a Windows laptop (built for an RTX 3050, 6 GB) and works with Zoom, WhatsApp Desktop, Teams,
Discord, Google Meet, or any app where you can pick the microphone.

<!-- Record a short demo (Win+Alt+R) and put the GIF here: it's the first thing people look at. -->
<!-- ![demo](docs/demo.gif) -->

## The island

Bridge lives in a small pill at the top of your screen. Click it, or press **Ctrl+Alt+B** from any app, to turn it on or off.

<p align="center"><img src="docs/island.png" width="600" alt="Bridge island states"></p>

- The status dot: grey when off, amber while starting or translating, green when it's on. While you talk, the green
  dot grows with your **real mic level**, so its motion always means something.
- The `א—ع` mark in the expanded view is the bridge between the two scripts. Both read right to left, so it flows from the right.
- After each sentence it expands to show what you said and what they heard, then shrinks back.
- Right-click for the menu: on/off, **I speak** (auto-detect or a fixed language), **They hear**, **They also hear my
  voice, quietly**, status only (hides your text), settings, log, quit. Every change applies right away, even mid-call.

<p align="center"><img src="docs/languages.png" width="600" alt="Bridge in Arabic, Hebrew and English"></p>

## How it works

```mermaid
flowchart LR
    A[🎙️ Your mic] --> B[Voice activity detection<br/>webrtcvad]
    B -->|one sentence| C[Speech-to-text + language ID<br/>Whisper large-v3-turbo · GPU]
    C -->|text in ar / he / en| D[Translation<br/>Gemma 3 4B via Ollama · GPU]
    D -->|text in the target language| E[Voice<br/>Piper · CPU]
    E --> F[VB-Cable virtual mic]
    F --> G[📞 Zoom / WhatsApp / Teams…]
```

The call app uses the virtual cable as its microphone, so by default the other side hears only the translation. Turn on
**They also hear my voice, quietly** and your real voice plays at 30% underneath, like a TV interpreter, so they hear
your tone and know you're talking.

### Engineering highlights

- **Fits a 6 GB GPU.** Whisper runs in int8 (~2 GB), the translator is a 4B model (~3 GB), and Hebrew TTS runs on CPU.
  When you turn Bridge off, Whisper is released and Ollama is told to unload (`keep_alive: 0`), so the VRAM comes back.
- **Language detection limited to three.** In auto mode Whisper identifies the language of every sentence. When it
  mistakes Arabic for Persian or Urdu, Bridge takes the most likely of its own three languages and re-runs only that sentence.
- **Pronunciation in scripts written without vowels.** Hebrew gets nikud from
  [Phonikud](https://github.com/thewh1teagle/phonikud) before Piper speaks it. For Arabic, the translator writes full
  tashkeel so espeak-ng pronounces it correctly, and the island strips it again for reading.
- **Dialect-aware translation.** The prompt expects Palestinian/Levantine Arabic with Hebrew code-switching and
  speech-recognition errors, and answers in spoken Palestinian Arabic (or MSA) when Arabic is the target. It gets the
  last few sentences of the same language pair as context.
- **Whisper hallucination filter.** It drops the phantom phrases Whisper is known to "hear" in Arabic silence
  (e.g. "ترجمة نانسي قنقر").
- **A live mixer into the call.** One continuous stream feeds the virtual cable: translated speech plus, optionally,
  your mic resampled to 22.05 kHz underneath. Mic backlog is capped at 250 ms, so your voice never drifts behind you.
- **Pipelined threads.** Capture → VAD → STT/translate → playback run in separate threads, so you can keep talking while
  the previous sentence is still being translated.
- **Global hotkey with zero dependencies.** `RegisterHotKey` through `ctypes`, on its own message-loop thread. No admin
  rights and no keyboard-hook package.
- **Dynamic Island UI in plain tkinter.** A borderless, always-on-top window with a transparent color key and an
  anti-aliased pill drawn with Pillow. Resizes are timed with a CSS-style `cubic-bezier(0.22, 1, 0.36, 1)` curve solved
  with Newton's method. Bundled fonts load privately for the process through `AddFontResourceExW`, so nothing gets
  installed, and the window skips the redraw when nothing changed.

## Install

You need Windows 10 or 11. An NVIDIA GPU with 6 GB+ is recommended; without one it runs on the CPU, slower.

1. **Download** this repo: the green **Code** button → **Download ZIP**. Before unzipping, right-click the zip →
   **Properties** → tick **Unblock** → **OK**. Otherwise Windows' Smart App Control blocks `Setup.bat`, because it
   came from the internet. Then unzip it somewhere it can stay (moving the folder later means running setup again).
2. **Double-click `Setup.bat`.** It installs and sets up everything, about 10-20 minutes the first time:
   Python 3.12, Ollama and the translation model, the VB-Cable virtual microphone (Windows asks for permission once),
   the speech and voice models, and a **Bridge** shortcut on your desktop.
   If Windows says "Windows protected your PC", click **More info → Run anyway**. If it says **"Smart App Control
   blocked a file"**, you skipped the Unblock step: unblock the zip, extract it again (replace the files), and rerun.
3. **In your call app, set the microphone to `CABLE Output (VB-Audio Virtual Cable)`**:
   Zoom: Settings → Audio → Microphone · WhatsApp Desktop: Settings → Video & voice → Microphone ·
   browser calls: the site's mic picker.

Restart your PC if setup tells you to (only the first time, for VB-Cable). Then open **Bridge** from your desktop and
press **Ctrl+Alt+B** in a call.

Running `Setup.bat` again is safe: it skips what's done and updates the rest.

<details>
<summary>Manual install (for developers)</summary>

Python 3.12 (3.13 isn't supported by the Hebrew phonemizer yet), [Ollama](https://ollama.com) with
`ollama pull gemma3:4b`, and [VB-Cable](https://vb-audio.com/Cable/).

```powershell
git clone https://github.com/mohamad-mhajna/bridge
cd bridge
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-gpu.txt   # NVIDIA only
python prefetch.py                    # optional: download all models now
python app.py                         # the island
python main.py                        # console only, prints what it hears and says
python main.py --devices              # list audio devices
```

`build.bat` packages it as a standalone `dist\Bridge\Bridge.exe` with PyInstaller.
</details>

## Configuration

On first run, `settings.json` is created next to the app (right-click the island → Settings). Restart Bridge after editing it.

| Key | Default | Notes |
|---|---|---|
| `I_SPEAK` | `"auto"` | `"auto"`, `"ar"`, `"he"` or `"en"`. Also in the island's right-click menu |
| `THEY_HEAR` | `"he"` | `"ar"`, `"he"` or `"en"`. Also in the island's right-click menu |
| `ARABIC_STYLE` | `"palestinian"` | when they hear Arabic: `"palestinian"` (spoken) or `"msa"` (formal) |
| `HOTKEY` | `"ctrl+alt+b"` | any of ctrl, alt, shift, win plus a letter, digit or F1–F24 |
| `TRANSLATOR` | `"ollama"` | `"claude"` for cloud translation (better with slang; needs `ANTHROPIC_API_KEY`) |
| `ORIGINAL_VOICE_VOLUME` | `0.0` | your real voice under the translation: `0` off, `0.3` quiet. Also in the menu |
| `MONITOR_DEVICE` | `null` | e.g. `"Headphones"`, to also hear the Hebrew voice yourself |
| `END_OF_SPEECH_MS` | `700` | silence that ends a sentence; lower = faster but may cut you off |
| `WHISPER_MODEL` | `"large-v3-turbo"` | `"medium"` if you're short on VRAM |
| `UNLOAD_MODELS_WHEN_OFF` | `true` | `false` = instant on, but keeps VRAM busy |
| `ISLAND_SHOW_TEXT` | `true` | `false` = status only, never shows what you said |

## Troubleshooting

The island tells you the common problems directly: VB-Cable missing, Ollama not running, GPU libraries missing.
Most of them are fixed by running `Setup.bat` again.

- **"cublas64_12.dll not found" / CUDA errors:** run `pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"` again and
  update your NVIDIA driver. Last resort: set `"WHISPER_DEVICE": "cpu"` and `"WHISPER_COMPUTE": "int8"` (slower).
- **Weird Arabic in the log:** Whisper is weaker on spoken dialect. Try `"TRANSLATOR": "claude"`, which repairs
  recognition mistakes better.
- **Nothing happens when I open Bridge:** check `bridge.log` in the Bridge folder (or right-click the island → Log).

## Tests

```powershell
pip install -r requirements-dev.txt
pytest
```

They cover sentence segmentation, transcript cleaning, language selection, prompts, the language menu and hotkey
parsing, so they need no GPU, mic or Windows.

## Limitations

- Latency is about 2–4 s after you finish a sentence. It translates sentence by sentence, not word by word.
- One direction at a time: your voice gets translated, the other side's audio doesn't.
- Whisper is weaker on spoken dialect than on Modern Standard Arabic.
- The Arabic voice (Piper, Jordanian speaker) sounds more robotic than the Hebrew and English ones.

## Roadmap

- [ ] v2: turn on automatically when a call starts (Windows' microphone-in-use registry)
- [ ] Two-way mode: the other side's speech as subtitles in your language (WASAPI loopback)
- [ ] Streaming translation, to start speaking before the sentence ends
- [ ] Voice cloning, so the Hebrew comes out in your own voice

## Credits & licenses

Code: MIT © Mohamad Mahajna.
Island design follows [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky ([@heydamir](https://x.com/heydamir)), CC BY 4.0.
Uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com),
[Phonikud](https://github.com/thewh1teagle/phonikud), [piper-onnx](https://github.com/thewh1teagle/piper-onnx) and
[Piper voices](https://huggingface.co/rhasspy/piper-voices) (ar_JO-kareem, en_US-lessac).
Fonts: Noto Sans, Noto Sans Arabic and Noto Sans Hebrew, SIL Open Font License (`fonts/OFL.txt`). The Arabic and Hebrew
faces are merged with Noto Sans (as "Bridge Arabic" and "Bridge Hebrew") so digits and punctuation render inside sentences.
**Note:** the Hebrew voice model downloaded at runtime is licensed **non-commercial**, and each Piper voice has its own
license on its model card. Check them before any commercial use.
