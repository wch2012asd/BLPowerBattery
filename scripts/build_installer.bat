@echo off
setlocal
cd /d "%~dp0.."

rem Builds the onedir app first, then wraps dist\BLPowerBattery\ into an installer.
set "PYTHON_EXE="
if exist "%CD%\.venv\Scripts\python.exe" set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
if not defined PYTHON_EXE for %%I in (python.exe) do set "PYTHON_EXE=%%~$PATH:I"
if not defined PYTHON_EXE (
    echo Python was not found in PATH.
    exit /b 1
)

for %%I in ("%PYTHON_EXE%") do set "PYTHON_DIR=%%~dpI"
set "PATH=%PYTHON_DIR%;%PYTHON_DIR%Scripts;%SystemRoot%\System32;%SystemRoot%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUSERBASE=%CD%\.build-userbase"

"%PYTHON_EXE%" -m PyInstaller --noconfirm --clean blpower_battery.spec %*
if errorlevel 1 exit /b 1

rem Locate the Inno Setup command-line compiler.
set "ISCC="
if exist "%LOCALAPPDATA%\Programs\InnoSetup6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\InnoSetup6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC for %%I in (ISCC.exe) do if exist "%%~$PATH:I" set "ISCC=%%~$PATH:I"
if not defined ISCC (
    echo Inno Setup 6 was not found.
    echo Install it with:  winget install --id JRSoftware.InnoSetup -e
    exit /b 1
)

"%ISCC%" scripts\installer.iss
