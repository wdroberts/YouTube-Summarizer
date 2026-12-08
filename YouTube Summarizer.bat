@echo off
setlocal
title YouTube Summarizer

rem Make sure the standard Windows folders are on PATH, even if this PC's PATH is damaged.
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%PATH%"

rem Folder where the project is. Falls back to the folder this file is in.
set "PROJECT_DIR=D:\Documents\Software_Projects\YouTube Summarizer"
if not exist "%PROJECT_DIR%\src\main.py" set "PROJECT_DIR=%~dp0"

cd /d "%PROJECT_DIR%"
if errorlevel 1 goto nofolder
if not exist "src\main.py" goto nofolder

echo [1/4] Looking for Python...
set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto pyfound
python --version >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto pyfound
rem Not on PATH: look in the usual install folders.
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%ProgramFiles(x86)%\Python3*") do if exist "%%~D\python.exe" set PY="%%~D\python.exe"
if not defined PY goto nopython
:pyfound
%PY% --version

echo [2/4] Checking your API keys in the .env file...
if exist ".env" goto envok
echo No .env file yet. Creating one from the template.
echo Add your OPENAI_API_KEY and SEARCH_API_KEY, save, and close Notepad.
copy ".env.example" ".env" >nul
notepad ".env"
:envok

echo [3/4] Preparing packages...
if exist "venv\.deps_installed" goto venvok
if exist "venv\Scripts\activate.bat" goto haveenv
echo Creating the virtual environment...
%PY% -m venv venv
if errorlevel 1 goto failed
:haveenv
call "venv\Scripts\activate.bat"
echo Installing packages. First time only: several GB, can take 10 to 20 minutes. Please wait...
python -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo done> "venv\.deps_installed"
goto run
:venvok
call "venv\Scripts\activate.bat"

:run
where ffmpeg >nul 2>&1
if errorlevel 1 echo WARNING: ffmpeg was not found on PATH. Install it with: winget install Gyan.FFmpeg

echo [4/4] Starting YouTube Summarizer...
echo.
echo Your browser will open at http://localhost:8000/docs in a few seconds.
echo Close this window or press Ctrl+C to stop the program.
echo.
start "" cmd /c "timeout /t 8 /nobreak >nul & start http://localhost:8000/docs"
python -m uvicorn src.main:app --host 127.0.0.1 --port 8000
echo.
echo The program stopped. Any error is shown above this line.
goto end

:nofolder
echo ERROR: Could not find the YouTube Summarizer project folder.
echo Edit PROJECT_DIR at the top of this file to point at it.
goto end

:nopython
echo ERROR: Python was not found. Tried the py launcher, python, and the usual install folders.
echo Install Python 3.10 or newer from python.org and tick Add Python to PATH.
goto end

:failed
echo.
echo ERROR: Setup failed. Take a screenshot of the messages above and send it for help.

:end
echo.
pause
