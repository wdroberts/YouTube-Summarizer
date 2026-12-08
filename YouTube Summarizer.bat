@echo off
setlocal
title YouTube Summarizer

rem Folder where the project is cloned. Falls back to the folder this file is in.
set "PROJECT_DIR=D:\Documents\Software_Projects\YouTube Summarizer"
if not exist "%PROJECT_DIR%\src\main.py" set "PROJECT_DIR=%~dp0"

cd /d "%PROJECT_DIR%"
if errorlevel 1 goto nofolder
if not exist "src\main.py" goto nofolder

rem Find Python: try the py launcher first, then python. The --version check also skips the Microsoft Store stub.
set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto pyfound
python --version >nul 2>&1
if not errorlevel 1 set "PY=python"
if not defined PY goto nopython
:pyfound

rem --- API keys ---
if exist ".env" goto envok
echo No .env file yet. Creating one from the template.
echo Add your OPENAI_API_KEY and SEARCH_API_KEY, save, and close Notepad.
copy ".env.example" ".env" >nul
notepad ".env"
:envok

rem --- first-run setup ---
if exist "venv\Scripts\activate.bat" goto venvok
echo First run: creating the virtual environment and installing packages.
echo This downloads several GB and can take a while. Please wait...
%PY% -m venv venv
if errorlevel 1 goto failed
call "venv\Scripts\activate.bat"
python -m pip install -r requirements.txt
if errorlevel 1 goto failed
goto run
:venvok
call "venv\Scripts\activate.bat"

:run
where ffmpeg >nul 2>&1
if errorlevel 1 echo WARNING: ffmpeg was not found on PATH. Install it with: winget install Gyan.FFmpeg

echo.
echo Starting YouTube Summarizer at http://localhost:8000/docs
echo Close this window or press Ctrl+C to stop the server.
echo.
start "" cmd /c "timeout /t 8 /nobreak >nul & start http://localhost:8000/docs"
python -m uvicorn src.main:app --host 127.0.0.1 --port 8000
goto end

:nofolder
echo Could not find the YouTube Summarizer project folder.
echo Edit PROJECT_DIR at the top of this file to point at it.
goto end

:nopython
echo Python was not found. Tried the py launcher and python. Install Python 3.10 or newer from python.org and tick Add Python to PATH.
goto end

:failed
echo Setup failed. See the messages above.

:end
echo.
pause
