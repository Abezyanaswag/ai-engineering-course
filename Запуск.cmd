@echo off
cd /d "%~dp0"
if not exist "data\equipment_registry.json" powershell -NoProfile -Command "Expand-Archive examples.zip -DestinationPath ."
if exist "%USERPROFILE%\AppData\Local\Python\bin\python.exe" (
  "%USERPROFILE%\AppData\Local\Python\bin\python.exe" app.py
) else (
  python app.py
)
pause
