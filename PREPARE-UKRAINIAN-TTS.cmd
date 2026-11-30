@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-ukrainian-tts\Scripts\python.exe" (
    py -3.10 -m venv .venv-ukrainian-tts
    if errorlevel 1 exit /b 1
)
".venv-ukrainian-tts\Scripts\python.exe" -m pip install -r requirements-ukrainian-tts.txt
if errorlevel 1 exit /b 1
".venv-ukrainian-tts\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1
".venv-ukrainian-tts\Scripts\python.exe" -c "from ukrainian_tts.tts import TTS"
if errorlevel 1 exit /b 1
echo Ukrainian TTS dependencies installed. Model synthesis still needs testing.
