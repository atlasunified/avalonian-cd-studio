@echo off
setlocal
cd /d "%~dp0"
title AVALONian CD Studio
where py >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3"
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Python is required. Download Python for Windows from https://www.python.org/downloads/windows/
    echo During installation, enable Add python.exe to PATH.
    pause
    exit /b 1
  )
  set "PY=python"
)
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating the private environment...
  %PY% -m venv ".venv"
  if errorlevel 1 (echo Failed to create Python environment & pause & exit /b 1)
)
if not exist ".venv\setup.ok" (
  echo First run: installing the video/audio components...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary -r requirements.txt
  if errorlevel 1 (echo Dependency installation failed. Check Internet connection and retry. & pause & exit /b 1)
  echo ok> ".venv\setup.ok"
)
".venv\Scripts\python.exe" -c "import mutagen" >nul 2>&1
if errorlevel 1 (
  echo Installing improved audio tag reader...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary "mutagen>=1.47.0"
  if errorlevel 1 (echo Metadata dependency installation failed. & pause & exit /b 1)
)
".venv\Scripts\python.exe" -c "import ytmusicapi" >nul 2>&1
if errorlevel 1 (
  echo Installing YouTube Music discovery adapter...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check "ytmusicapi>=1.12.0,<2"
  if errorlevel 1 echo Optional YouTube Music adapter unavailable. Local library remains usable.
)
".venv\Scripts\python.exe" -c "import reportlab, PIL" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check "reportlab>=4.0" "Pillow>=10.0"
  if errorlevel 1 (echo PDF dependency installation failed. & pause & exit /b 1)
)
echo.
echo Opening AVALONian CD Studio in your browser...
echo Keep this window open while using the studio.
".venv\Scripts\python.exe" "app\server.py"
if errorlevel 1 (echo Studio exited unexpectedly. & pause)
