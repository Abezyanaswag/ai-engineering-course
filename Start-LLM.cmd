@echo off
cd /d "%~dp0"
if not exist "data\equipment_registry.json" powershell -NoProfile -Command "Expand-Archive examples.zip -DestinationPath ."
if not exist model.gguf (
  echo Run setup-llm.ps1 first
  pause
  exit /b 1
)
if exist "%USERPROFILE%\AppData\Local\Python\bin\python.exe" (
  "%USERPROFILE%\AppData\Local\Python\bin\python.exe" -u app.py --model model.gguf
) else (
  python -u app.py --model model.gguf
)
pause
