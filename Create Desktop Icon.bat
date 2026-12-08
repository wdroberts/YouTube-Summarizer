@echo off
rem Creates a "YouTube Summarizer" icon on your Desktop that starts the program.
set "TARGET=%~dp0YouTube Summarizer.bat"
if not exist "%TARGET%" (
  echo Could not find "YouTube Summarizer.bat" next to this file.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($d+'\YouTube Summarizer.lnk'); $s.TargetPath='%TARGET%'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='shell32.dll,13'; $s.Description='Start YouTube Summarizer'; $s.Save()"
if errorlevel 1 (
  echo Could not create the shortcut.
  pause
  exit /b 1
)
echo Done. Look for "YouTube Summarizer" on your Desktop and double-click it to start.
pause
