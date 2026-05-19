@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

REM ============================================================
REM  GRK Disk Master Pro v2 - launcher
REM
REM  Usage:
REM    run_as_admin.bat                   Launch the v2 shell silently
REM    run_as_admin.bat /debug            Keep console open with stdout/stderr
REM    run_as_admin.bat --classic         Launch the legacy v1 UI
REM    run_as_admin.bat /debug --classic  Debug + classic
REM    run_as_admin.bat /clean            Wipe __pycache__ and old logs, then exit
REM
REM  The v2 shell handles graceful shutdown (Ctrl+W / Ctrl+Q / Alt+F4 / [X]):
REM  active workers are signalled to cancel and given a brief grace period
REM  before the process terminates.
REM ============================================================

set "DEBUG_MODE=0"
set "CLEAN_MODE=0"
set "APP_ARGS="
:argloop
if "%~1"=="" goto argdone
if /I "%~1"=="/debug"    ( set "DEBUG_MODE=1" & shift & goto argloop )
if /I "%~1"=="--debug"   ( set "DEBUG_MODE=1" & shift & goto argloop )
if /I "%~1"=="-d"        ( set "DEBUG_MODE=1" & shift & goto argloop )
if /I "%~1"=="/clean"    ( set "CLEAN_MODE=1" & shift & goto argloop )
if /I "%~1"=="--clean"   ( set "CLEAN_MODE=1" & shift & goto argloop )
set "APP_ARGS=!APP_ARGS! %~1"
shift
goto argloop
:argdone

if "%CLEAN_MODE%"=="1" (
    echo Limpiando __pycache__ y logs antiguos...
    if exist __pycache__ rd /s /q __pycache__ 2>nul
    if exist logs (
        del /q logs\*.log 2>nul
    )
    echo Hecho.
    exit /b 0
)

REM --- 1) Self-elevate if not admin ---------------------------
NET SESSION >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    if "%DEBUG_MODE%"=="1" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '/debug%APP_ARGS%' -Verb RunAs"
    ) else (
        REM Elevated window kept visible so startup errors / pause are reachable.
        REM On a clean launch it closes in ~3s after the GUI process detaches.
        if defined APP_ARGS (
            powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%APP_ARGS%' -Verb RunAs -WindowStyle Minimized"
        ) else (
            powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs -WindowStyle Minimized"
        )
    )
    exit /b
)

REM --- 2) Locate Python interpreter (prefer venv) -------------
set "PY_GUI="
set "PY_CON="
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    set "PY_GUI=%~dp0.venv\Scripts\pythonw.exe"
    set "PY_CON=%~dp0.venv\Scripts\python.exe"
)
if not defined PY_CON (
    where python  >nul 2>&1 && for /f "delims=" %%P in ('where python')  do if not defined PY_CON set "PY_CON=%%P"
)
if not defined PY_GUI (
    where pythonw >nul 2>&1 && for /f "delims=" %%P in ('where pythonw') do if not defined PY_GUI set "PY_GUI=%%P"
)
if not defined PY_CON (
    where py >nul 2>&1 && set "PY_CON=py -3"
)
if not defined PY_GUI if defined PY_CON set "PY_GUI=%PY_CON%"

if not exist logs mkdir logs >nul 2>&1

if not defined PY_CON (
    echo.
    echo ============================================================
    echo  ERROR: Python no encontrado.
    echo ============================================================
    echo  Crea el entorno virtual y dependencias:
    echo    py -3 -m venv .venv
    echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

REM --- 3) Verify dependencies ---------------------------------
"%PY_CON%" -c "import customtkinter, psutil, wmi, win32api, PIL" 1>nul 2> "logs\import_check.log"
if errorlevel 1 (
    echo.
    echo ============================================================
    echo  ERROR: Faltan dependencias de Python
    echo ============================================================
    type "logs\import_check.log"
    echo.
    echo  Instala con:
    echo    "%PY_CON%" -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

REM --- 4) Launch ----------------------------------------------
if "%DEBUG_MODE%"=="1" (
    echo === GRK Disk Master [DEBUG] ===
    echo  Python : %PY_CON%
    echo  Path   : %CD%
    echo  Logs   : %CD%\logs\
    echo  Args   :%APP_ARGS%
    echo.
    "%PY_CON%" main.py%APP_ARGS%
    set "RC=!ERRORLEVEL!"
    echo.
    echo --- App finalizada con codigo !RC! ---
    pause
    exit /b !RC!
)

REM Silent GUI launch: pythonw detached, stderr captured for post-mortem.
REM If the GUI never appears, run with /debug or check logs\launch_error.log
del "logs\launch_error.log" >nul 2>&1
start "GRK" /B "%PY_GUI%" "%~dp0main.py"%APP_ARGS% 2> "logs\launch_error.log"

REM Give the process a moment; if it died immediately, surface the error.
ping -n 3 127.0.0.1 >nul 2>&1
for %%F in ("logs\launch_error.log") do if %%~zF GTR 0 (
    echo.
    echo ============================================================
    echo  La aplicacion se cerro inmediatamente. Detalles:
    echo ============================================================
    type "logs\launch_error.log"
    echo.
    echo  Reintenta con:  run_as_admin.bat /debug
    echo.
    pause
    exit /b 1
)
exit /b 0
