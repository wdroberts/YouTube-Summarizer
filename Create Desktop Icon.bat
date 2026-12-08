@echo off
rem Creates a "YouTube Summarizer" icon on your Desktop that starts the program.
set "PATH=%SystemRoot%\System32;%SystemRoot%;%PATH%"
set "TARGET=%~dp0YouTube Summarizer.bat"
set "VBS=%TEMP%\make_yts_shortcut.vbs"
if not exist "%TARGET%" goto notfound

> "%VBS%" echo Set sh = CreateObject("WScript.Shell")
>> "%VBS%" echo desk = sh.SpecialFolders("Desktop")
>> "%VBS%" echo Set lnk = sh.CreateShortcut(desk ^& "\YouTube Summarizer.lnk")
>> "%VBS%" echo lnk.TargetPath = "%TARGET%"
>> "%VBS%" echo lnk.WorkingDirectory = "%~dp0"
>> "%VBS%" echo lnk.IconLocation = "shell32.dll,13"
>> "%VBS%" echo lnk.Description = "Start YouTube Summarizer"
>> "%VBS%" echo lnk.Save
"%SystemRoot%\System32\cscript.exe" //nologo "%VBS%"
if errorlevel 1 goto failed
del "%VBS%" >nul 2>&1
echo.
echo Done. Look for "YouTube Summarizer" on your Desktop and double-click it to start.
goto end

:notfound
echo ERROR: Could not find "YouTube Summarizer.bat" next to this file.
echo Keep both files in the same folder.
goto end

:failed
echo ERROR: Could not create the shortcut. Take a screenshot of the messages above.

:end
echo.
pause
