@echo off
REM Builds dist\Bridge\Bridge.exe
REM Run Setup.bat first (it creates .venv with everything installed), then this.

call .venv\Scripts\activate || (echo Create the venv first, see README & pause & exit /b 1)
pip install pyinstaller

set PYTHONUTF8=1
pyinstaller app.py ^
  --name Bridge ^
  --noconsole ^
  --onedir ^
  --noconfirm ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-all nvidia ^
  --collect-all phonikud ^
  --collect-all phonikud_onnx ^
  --collect-all piper_onnx ^
  --collect-all espeakng_loader ^
  --collect-all phonemizer ^
  --collect-all onnxruntime ^
  --collect-all tokenizers ^
  --add-data "fonts;fonts" ^
  --hidden-import webrtcvad

echo.
echo Done. Your app is in: dist\Bridge\Bridge.exe
echo Keep the whole Bridge folder together (the .exe needs the _internal folder next to it).
pause
