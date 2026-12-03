@echo off
rem Wardrobe VII (FF7 Costume Manager): double-click to open the window; or pass arguments for the command line, e.g.
rem   WardrobeVII.bat convert "%USERPROFILE%\Downloads\mod.zip" --install
rem   WardrobeVII.bat setup      (sets up what the features you use need; also on the Setup page)
rem   WardrobeVII.bat costumes   /   WardrobeVII.bat update --all
cd /d "%~dp0py"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3 was not found. Wardrobe VII needs it.
  where winget >nul 2>nul
  if errorlevel 1 (
    echo Install Python 3.12 from https://www.python.org/downloads/ and run this again.
    pause
    exit /b 1
  )
  choice /m "Install Python 3.12 now with winget"
  if errorlevel 2 exit /b 1
  winget install -e --id Python.Python.3.12 --scope user
  echo Python is installed. Close this window and double-click WardrobeVII.bat again.
  pause
  exit /b 0
)
if "%~1"=="" (
  start "" pythonw wardrobe.py gui || python wardrobe.py gui
) else (
  python wardrobe.py %*
)
