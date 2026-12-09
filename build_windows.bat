@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo       BDP BSS Macro - Windows Build
echo ==========================================
echo.

if not exist "main.py" (
    echo ERROR: main.py was not found. Run this script from the project folder.
    if not defined CI pause
    exit /b 1
)
if not exist "icon.ico" (
    echo ERROR: icon.ico was not found.
    if not defined CI pause
    exit /b 1
)
if not exist "update_config.json" (
    echo ERROR: update_config.json was not found.
    if not defined CI pause
    exit /b 1
)

echo [1/3] Installing build dependencies...
py -m pip install --upgrade pip
if errorlevel 1 goto :error
py -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo [2/3] Building the Windows application...
py -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --windowed ^
    --onefile ^
    --name "BDP BSS Macro" ^
    --icon "icon.ico" ^
    --version-file "version_info.txt" ^
    --add-data "icon.ico;." ^
    --add-data "update_config.json;." ^
    --collect-all pynput ^
    --hidden-import "pynput.keyboard._win32" ^
    --hidden-import "pynput.mouse._win32" ^
    "main.py"
if errorlevel 1 goto :error

echo.
echo [3/3] Build complete.
echo EXE: %CD%\dist\BDP BSS Macro.exe
echo.
echo Next: run build_installer.bat to create the Windows setup installer.
if not defined CI pause
exit /b 0

:error
echo.
echo BUILD FAILED. Review the error above.
if not defined CI pause
exit /b 1
