<p align="center">
  <img src="docs/banner.png" alt="Bridge: speak your language in any call, they hear theirs" width="100%">
</p>

<p align="center">
  <a href="#install"><img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%C2%B7%2011-202021?style=flat-square&labelColor=0f0f10"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-202021?style=flat-square&labelColor=0f0f10">
  <img alt="Runs locally" src="https://img.shields.io/badge/runs-100%25%20locally-4cc38a?style=flat-square&labelColor=0f0f10">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-202021?style=flat-square&labelColor=0f0f10"></a>
</p>

<p align="center">
  A live voice interpreter for calls. Speak Arabic, Hebrew or English in Zoom, WhatsApp or Teams,<br>
  and the other side hears a natural voice in their language a couple of seconds after each sentence.<br>
  Speech recognition, translation and the voice all run on your own PC.
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#how-it-works"><b>How it works</b></a> ·
  <a href="#under-the-hood"><b>Under the hood</b></a> ·
  <a href="#settings"><b>Settings</b></a>
</p>

<br>

<p align="center">
  <img src="docs/demo.gif" width="720" alt="The Bridge island turning on, listening, and showing an Arabic sentence translated to Hebrew, then to English">
</p>

<br>

## Install

Windows 10 or 11. An NVIDIA GPU with 6 GB or more is recommended; without one it runs on the CPU, slower.

**1. Download.** Green **Code** button → **Download ZIP**. Before unzipping, right-click the zip → **Properties** →
tick **Unblock** → **OK**, or Windows' Smart App Control will block the setup. Unzip it somewhere it can stay.

**2. Double-click `Setup.bat`.** It sets up everything on its own in 10 to 20 minutes, mostly downloads:
Python 3.12, Ollama and the translation model, the VB-Cable virtual microphone (Windows asks for permission once),
the speech and voice models, and a **Bridge** shortcut on your desktop.

**3. Pick the microphone.** In your call app, set the microphone to **CABLE Output (VB-Audio Virtual Cable)**.

| App | Where |
|---|---|
| Zoom | Settings → Audio → Microphone |
| WhatsApp Desktop | Settings → Video & voice → Microphone |
| Teams, Meet, Discord | the app's or site's microphone picker |

Restart once if setup asks (that's for VB-Cable), open **Bridge** from your desktop, and press **Ctrl+Alt+B** in a call.
Running `Setup.bat` again is always safe: it skips what's done and updates the rest.

## How it works

<p align="center"><img src="docs/pipeline.png" alt="You speak, Whisper hears it, Gemma 3 translates it, Piper speaks it, they hear it through VB-Cable"></p>

Your call app listens to the virtual mic instead of your real one, so the other side hears the translation. You can let
them also hear your own voice quietly underneath, like a TV interpreter, from the island's menu.

Bridge lives in a small pill at the top of your screen. **Click it or press Ctrl+Alt+B** to turn it on or off,
and **right-click** it to pick the languages.

| The dot | Means |
|---|---|
| Grey | Off. Nothing is loaded and the microphone is closed |
| Amber | Starting, or translating your sentence |
| Green | On. While you talk it grows with your real voice level |

After each sentence the pill expands to show what you said, what they heard and how many seconds it took. While the
translation plays, a thin line along its bottom edge shows the progress, so you know when to talk. **Hover** the pill
for a **Swap** button that flips the direction in one click.


## Under the hood

- **Fits a 6 GB laptop GPU.** Whisper in int8 takes about 2 GB, the 4B translator about 3 GB, and the voices run on the
  CPU. Turning Bridge off releases Whisper and tells Ollama to unload (`keep_alive: 0`), so the memory comes back.
- **Language detection limited to three.** In auto mode Whisper identifies each sentence's language. When it mistakes
  Arabic for Persian or Urdu, Bridge picks the most likely of its own three and re-runs only that sentence.
- **Scripts written without vowels.** Hebrew gets nikud from [Phonikud](https://github.com/thewh1teagle/phonikud) before
  Piper speaks it. For Arabic, the translator writes full tashkeel so espeak-ng pronounces it right, and the island
  strips it again for reading.
- **Dialect-aware prompts.** The translator expects Palestinian Arabic mixed with Hebrew words and speech-recognition
  slips, answers in spoken Palestinian Arabic (or formal Arabic) when that's the target, and keeps the last few
  sentences as context.
- **A live mixer into the call.** One continuous stream feeds the virtual cable: the translated speech plus, if you
  want, your mic resampled to 22.05 kHz underneath, with the backlog capped at 250 ms so your voice never lags.
- **Pipelined threads.** Capture, sentence detection, recognition and translation, and playback run in parallel, so
  you can keep talking while the last sentence is still being spoken.
- **A global hotkey with no dependencies.** `RegisterHotKey` through `ctypes` on its own message-loop thread, with no
  admin rights and no keyboard hook.
- **A Dynamic Island in plain tkinter.** A borderless, always-on-top window with a transparent color key and an
  anti-aliased pill. The window never resizes: the pill is built from four corner images rendered once per radius plus
  rectangles that only get new coordinates, so a frame costs microseconds. It animates on a CSS
  `cubic-bezier(0.22, 1, 0.36, 1)` curve solved with Newton's method, on a 1 ms Windows timer (`timeBeginPeriod`), loads
  its bundled fonts privately through `AddFontResourceExW`, and drops to a slow tick when nothing moves.
- **Whisper hallucination filter.** It drops the phantom phrases Whisper is known to "hear" in silence, like
  "ترجمة نانسي قنقر" or "Thanks for watching!".

## Settings

Right-click the island to change the languages, let them hear your voice underneath, or hide the text. Everything else
is in `settings.json` (right-click → **Settings**); restart Bridge after editing it.

<details>
<summary><b>All settings</b></summary>

| Key | Default | Notes |
|---|---|---|
| `I_SPEAK` | `"auto"` | `"auto"`, `"ar"`, `"he"` or `"en"`. Also in the menu |
| `THEY_HEAR` | `"he"` | `"ar"`, `"he"` or `"en"`. Also in the menu |
| `ARABIC_STYLE` | `"palestinian"` | when they hear Arabic: `"palestinian"` (spoken) or `"msa"` (formal) |
| `ORIGINAL_VOICE_VOLUME` | `0.0` | your real voice under the translation: `0` off, `0.3` quiet. Also in the menu |
| `HOTKEY` | `"ctrl+alt+b"` | ctrl, alt, shift or win plus a letter, digit or F1–F24 |
| `TRANSLATOR` | `"ollama"` | `"claude"` for cloud translation, better with slang; needs `ANTHROPIC_API_KEY` |
| `MONITOR_DEVICE` | `null` | e.g. `"Headphones"`, to hear the translated voice yourself |
| `END_OF_SPEECH_MS` | `700` | silence that ends a sentence; lower is faster but may cut you off |
| `WHISPER_MODEL` | `"large-v3-turbo"` | `"medium"` if you're short on GPU memory |
| `UNLOAD_MODELS_WHEN_OFF` | `true` | `false` turns on instantly but keeps GPU memory busy |
| `ISLAND_SHOW_TEXT` | `true` | `false` shows status only, never what you said |

</details>

<details>
<summary><b>Troubleshooting</b></summary>

The island names the common problems itself: VB-Cable missing, Ollama not running, GPU libraries missing. Running
`Setup.bat` again fixes most of them.

- **"Smart App Control blocked a file":** unblock the zip (Properties → Unblock), extract it again over the old folder,
  and run setup again.
- **CUDA errors or "cublas64_12.dll not found":** update your NVIDIA driver and run `Setup.bat` again. Last resort:
  set `"WHISPER_DEVICE": "cpu"` and `"WHISPER_COMPUTE": "int8"`.
- **Odd Arabic in the log:** Whisper is weaker on spoken dialect than on formal Arabic. `"TRANSLATOR": "claude"` repairs
  recognition slips better.
- **It translates itself over and over:** that's the mic hearing the translation from your speakers. Bridge stops
  listening while it talks and drops sentences that sound like its own voice, but for `MONITOR_DEVICE` headphones are
  best. It also translates any speech near the mic, so pause videos while you use it.
- **Nothing happens when you open Bridge:** look at `bridge.log` in its folder (or right-click the island → Log).
- **You moved the folder:** run `Setup.bat` again so the shortcut points to the new place.

</details>

<details>
<summary><b>Development</b></summary>

Python 3.12 (3.13 isn't supported by the Hebrew phonemizer yet), [Ollama](https://ollama.com) with
`ollama pull gemma3:4b`, and [VB-Cable](https://vb-audio.com/Cable/).

```powershell
git clone https://github.com/mohamad-mhajna/bridge
cd bridge
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-gpu.txt   # NVIDIA only
python prefetch.py                    # download all models now (optional)
python app.py                         # the island
python main.py                        # console only: prints what it hears and says
python main.py --devices              # list audio devices
pip install -r requirements-dev.txt; pytest
```

The tests cover sentence detection, transcript cleaning, language selection, the prompts, the language menu, the mixer
and the hotkey parser, so they need no GPU, microphone or Windows. `build.bat` packages a standalone
`dist\Bridge\Bridge.exe` with PyInstaller, and `python docs/render.py` re-renders the images on this page.

</details>

## Limitations

- About 2 to 4 seconds after you finish a sentence. It translates sentence by sentence, not word by word.
- Only your voice gets translated; the other side's audio reaches you as is.
- Whisper is weaker on spoken dialect than on formal Arabic.
- The Arabic voice sounds more robotic than the Hebrew and English ones.

## Roadmap

- [ ] Turn on by itself when a call starts
- [ ] Two-way: the other side's speech as subtitles in your language
- [ ] Streaming translation that starts speaking before the sentence ends
- [ ] Voice cloning, so the translation sounds like you

## Credits

Code: MIT © Mohamad Mahajna. Interface design follows [unslop](https://github.com/heydamir/unslop) by
Damir Sokolovsky ([@heydamir](https://x.com/heydamir)), CC BY 4.0.
Built on [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com),
[Phonikud](https://github.com/thewh1teagle/phonikud), [piper-onnx](https://github.com/thewh1teagle/piper-onnx) and the
[Piper voices](https://huggingface.co/rhasspy/piper-voices) ar_JO-kareem and en_US-lessac.
Fonts: Noto Sans, Noto Sans Arabic and Noto Sans Hebrew under the SIL Open Font License (`fonts/OFL.txt`); the Arabic
and Hebrew faces are merged with Noto Sans as "Bridge Arabic" and "Bridge Hebrew" so digits and punctuation render
inside sentences. The Hebrew voice model downloaded at runtime is licensed **non-commercial**, and each Piper voice has
its own license on its model card; check them before any commercial use.
