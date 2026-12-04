@echo off
chcp 65001 >nul
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "BUILD_DIR=%TEMP%\PlayTrackManualBuild_%RANDOM%_%RANDOM%"
set "REMOVE_PYTHON_HOME="

cls
echo ======================================
echo          PLAYTRACK - DERLEME
echo ======================================
echo.
call "%~dp0ensure_python.bat"
if errorlevel 1 goto :error
if "%PLAYTRACK_TEMP_PYTHON%"=="1" set "REMOVE_PYTHON_HOME=%PLAYTRACK_PYTHON_HOME%"

mkdir "%BUILD_DIR%" >nul 2>&1
if errorlevel 1 goto :error
"%PLAYTRACK_PYTHON%" -m venv "%BUILD_DIR%\venv"
if errorlevel 1 goto :error
set "BUILD_PY=%BUILD_DIR%\venv\Scripts\python.exe"
"%BUILD_PY%" -m pip install --disable-pip-version-check --quiet --upgrade pip
if errorlevel 1 goto :error
"%BUILD_PY%" -m pip install --disable-pip-version-check --quiet -r requirements.txt
if errorlevel 1 goto :error
"%BUILD_PY%" -m PyInstaller --noconfirm --clean --windowed --onefile --name PlayTrack ^
  --distpath "%~dp0dist" --workpath "%BUILD_DIR%\work" --specpath "%BUILD_DIR%" ^
  --collect-all psutil --collect-all pystray --collect-all PIL "%~dp0PlayTrack.py"
if errorlevel 1 goto :error

echo.
echo Derleme tamamlandi: dist\PlayTrack.exe
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%" >nul 2>&1
if defined REMOVE_PYTHON_HOME if exist "%REMOVE_PYTHON_HOME%" rmdir /s /q "%REMOVE_PYTHON_HOME%" >nul 2>&1
pause
exit /b 0

:error
echo.
echo Derleme basarisiz. Internet baglantisini ve hata mesajlarini kontrol edin.
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%" >nul 2>&1
if defined REMOVE_PYTHON_HOME if exist "%REMOVE_PYTHON_HOME%" rmdir /s /q "%REMOVE_PYTHON_HOME%" >nul 2>&1
pause
exit /b 1
