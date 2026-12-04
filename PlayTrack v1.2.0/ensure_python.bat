@echo off
setlocal EnableExtensions DisableDelayedExpansion

rem PlayTrack build helper: use a local Python 3.13 if present; otherwise
rem install Python only into a temporary, private build directory.
set "PT_PYTHON="
set "PT_TEMP_PYTHON=0"
set "PT_PY_HOME="

rem First check the common per-user and machine-wide Python 3.13 locations.
call :check_python "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
call :check_python "%ProgramFiles%\Python313\python.exe"
if exist "%ProgramFiles(x86)%\Python313\python.exe" call :check_python "%ProgramFiles(x86)%\Python313\python.exe"
call :check_python "C:\Python313\python.exe"
if defined PT_PYTHON goto :found

rem Try executable names on PATH. A Microsoft Store alias is ignored unless it
rem actually starts Python 3.13 and returns the expected version.
for %%N in (python.exe python3.exe) do (
    for /f "delims=" %%P in ('where %%N 2^>nul') do call :check_python "%%P"
)
if defined PT_PYTHON goto :found

rem Python Launcher is optional. Resolve the real python.exe path rather than
rem passing the fragile "py -3" command to later batch files.
for /f "delims=" %%P in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do call :check_python "%%P"
if defined PT_PYTHON goto :found

echo Python 3.13 bulunamadi. Resmi Python kurulum dosyasi indiriliyor...

set "PT_ARCH=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "PT_ARCH=%PROCESSOR_ARCHITEW6432%"
if /i "%PT_ARCH%"=="ARM64" (
    set "PT_PY_URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17-arm64.exe"
) else if /i "%PT_ARCH%"=="AMD64" (
    set "PT_PY_URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe"
) else (
    set "PT_PY_URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17.exe"
)

set "PT_SUFFIX=%RANDOM%_%RANDOM%"
set "PT_PY_HOME=%TEMP%\PlayTrack_Python313_%PT_SUFFIX%"
set "PT_INSTALLER=%TEMP%\PlayTrack_PythonSetup_%PT_SUFFIX%.exe"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri $env:PT_PY_URL -OutFile $env:PT_INSTALLER"
if errorlevel 1 goto :download_error
if not exist "%PT_INSTALLER%" goto :download_error

echo Python gecici derleme alanina kuruluyor...
start "" /wait "%PT_INSTALLER%" /quiet InstallAllUsers=0 TargetDir="%PT_PY_HOME%" Include_pip=1 Include_launcher=0 Include_test=0 PrependPath=0 Shortcuts=0 Include_doc=0
if errorlevel 1 goto :install_error

call :check_python "%PT_PY_HOME%\python.exe"
if not defined PT_PYTHON goto :install_error
set "PT_TEMP_PYTHON=1"

del /q "%PT_INSTALLER%" >nul 2>&1

goto :found

:check_python
if defined PT_PYTHON exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3,13) else 1)" >nul 2>&1
if not errorlevel 1 set "PT_PYTHON=%~f1"
exit /b 0

:download_error
echo Python.org adresinden Python indirilemedi.
echo Internet baglantisini, guvenlik duvari ve proxy ayarlarini kontrol edin.
exit /b 1

:install_error
echo Python 3.13 gecici klasore kurulamadi.
echo Kurulum dosyasi: %PT_INSTALLER%
if exist "%PT_INSTALLER%" del /q "%PT_INSTALLER%" >nul 2>&1
if defined PT_PY_HOME if exist "%PT_PY_HOME%" rmdir /s /q "%PT_PY_HOME%" >nul 2>&1
exit /b 1

:found
echo Kullanilacak Python: %PT_PYTHON%
"%PT_PYTHON%" --version
if errorlevel 1 exit /b 1
endlocal & set "PLAYTRACK_PYTHON=%PT_PYTHON%" & set "PLAYTRACK_TEMP_PYTHON=%PT_TEMP_PYTHON%" & set "PLAYTRACK_PYTHON_HOME=%PT_PY_HOME%"
exit /b 0
