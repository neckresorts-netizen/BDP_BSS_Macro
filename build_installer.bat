@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   BDP BSS Macro - Installer Builder
echo ==========================================
echo.

echo Building the application from the current source files...
call build_windows.bat
if errorlevel 1 exit /b 1

set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo ERROR: Inno Setup 6 was not found.
    echo Install Inno Setup 6 from https://jrsoftware.org/isinfo.php
    echo Then run this file again.
    if not defined CI pause
    exit /b 1
)

echo Compiling installer...
if defined APP_VERSION (
    "%ISCC%" "/DAppVersion=%APP_VERSION%" "installer.iss"
) else (
    "%ISCC%" "installer.iss"
)
if errorlevel 1 goto :error

echo.
echo SUCCESS. Installer created in:
echo %CD%\installer_output
if not defined CI pause
exit /b 0

:error
echo.
echo INSTALLER BUILD FAILED. Review the compiler output above.
if not defined CI pause
exit /b 1
