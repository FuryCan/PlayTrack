@echo off
chcp 65001 >nul
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"

set "LOG=%TEMP%\PlayTrack_Kurulum.log"
set "INSTALL_DIR=%LOCALAPPDATA%\Programs\PlayTrack"
set "BUILD_DIR=%TEMP%\PlayTrackBuild_%RANDOM%_%RANDOM%"
set "REMOVE_PYTHON_HOME="
>"%LOG%" echo PlayTrack setup log - %DATE% %TIME%

cls
echo ==============================================
echo          PLAYTRACK - WINDOWS KURULUMU
echo ==============================================
echo.
echo Bu kurulum Windows 10 ve Windows 11 icindir.
echo Oyun listen ve sure kayitlarin guncelleme sirasinda korunur.
echo.

echo [1/4] Python 3.13 ortami kontrol ediliyor...
call "%~dp0ensure_python.bat"
if errorlevel 1 goto :error
if not defined PLAYTRACK_PYTHON goto :error
if "%PLAYTRACK_TEMP_PYTHON%"=="1" set "REMOVE_PYTHON_HOME=%PLAYTRACK_PYTHON_HOME%"

if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%" >nul 2>&1
mkdir "%BUILD_DIR%" >nul 2>&1
if errorlevel 1 goto :error

echo.
echo [2/4] Izole derleme ortami hazirlaniyor...
"%PLAYTRACK_PYTHON%" -m venv "%BUILD_DIR%\venv" >>"%LOG%" 2>&1
if errorlevel 1 goto :error
set "BUILD_PY=%BUILD_DIR%\venv\Scripts\python.exe"
if not exist "%BUILD_PY%" goto :error
"%BUILD_PY%" -m pip install --disable-pip-version-check --quiet --upgrade pip >>"%LOG%" 2>&1
if errorlevel 1 goto :error
"%BUILD_PY%" -m pip install --disable-pip-version-check --quiet -r "%~dp0requirements.txt" >>"%LOG%" 2>&1
if errorlevel 1 goto :error

echo.
echo [3/4] PlayTrack.exe olusturuluyor...
"%BUILD_PY%" -m PyInstaller --noconfirm --clean --windowed --onefile --name PlayTrack ^
  --distpath "%BUILD_DIR%\dist" --workpath "%BUILD_DIR%\work" --specpath "%BUILD_DIR%" ^
  --collect-all psutil --collect-all pystray --collect-all PIL "%~dp0PlayTrack.py" >>"%LOG%" 2>&1
if errorlevel 1 goto :error
if not exist "%BUILD_DIR%\dist\PlayTrack.exe" goto :error

echo.
echo [4/4] PlayTrack bilgisayara kopyalaniyor...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%" >nul 2>&1
if errorlevel 1 goto :error

taskkill /im PlayTrack.exe /t /f >nul 2>&1
timeout /t 2 /nobreak >nul
copy /y "%BUILD_DIR%\dist\PlayTrack.exe" "%INSTALL_DIR%\PlayTrack.exe" >nul
if errorlevel 1 goto :error
copy /y "%~dp0uninstall_windows.bat" "%INSTALL_DIR%\Uninstall_PlayTrack.bat" >nul
if errorlevel 1 goto :error

set "PLAYTRACK_INSTALL_DIR=%INSTALL_DIR%"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0create_shortcuts.ps1" -InstallDir "%INSTALL_DIR%" >>"%LOG%" 2>&1
if errorlevel 1 goto :error

rem Remove only the temporary build environment. Existing Python installations
rem are never changed, and no Python path is added to the user's PATH.
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%" >nul 2>&1
if defined REMOVE_PYTHON_HOME if exist "%REMOVE_PYTHON_HOME%" rmdir /s /q "%REMOVE_PYTHON_HOME%" >nul 2>&1

cls
echo ==============================================
echo       PLAYTRACK BASARIYLA KURULDU
echo ==============================================
echo.
echo Program: %INSTALL_DIR%\PlayTrack.exe
echo Kisayollar: Masaustu ve Baslat Menusu
echo.
echo Oyun listen, sure gecmisin ve tema tercihin korundu.
echo PlayTrack EXE olarak calisir; Python kurulu kalmak zorunda degildir.
echo.
choice /c EH /n /m "PlayTrack simdi baslatilsin mi? [E/H] "
if errorlevel 2 goto :done
start "" "%INSTALL_DIR%\PlayTrack.exe"

:done
echo.
echo Kurulum tamamlandi.
timeout /t 3 /nobreak >nul
exit /b 0

:error
echo.
echo Kurulum tamamlanamadi.
echo Ayrinti kaydi: %LOG%
if exist "%LOG%" (
    echo.
    echo Son hata kaydi:
    powershell.exe -NoLogo -NoProfile -Command "Get-Content -LiteralPath $env:TEMP\PlayTrack_Kurulum.log -Tail 18"
)
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%" >nul 2>&1
if defined REMOVE_PYTHON_HOME if exist "%REMOVE_PYTHON_HOME%" rmdir /s /q "%REMOVE_PYTHON_HOME%" >nul 2>&1
if defined PLAYTRACK_PYTHON_HOME if exist "%PLAYTRACK_PYTHON_HOME%" rmdir /s /q "%PLAYTRACK_PYTHON_HOME%" >nul 2>&1
pause
exit /b 1
