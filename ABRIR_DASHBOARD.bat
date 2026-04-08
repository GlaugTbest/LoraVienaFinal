@echo off
setlocal EnableExtensions EnableDelayedExpansion
title LoRaDash
chcp 65001 >nul 2>&1
cd /d "%~dp0"

set "WEB_PORT=8000"
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%a in (`findstr /b /i "PORT=" ".env"`) do (
        if /i "%%a"=="PORT" set "WEB_PORT=%%b"
    )
)
set "APP_URL=http://127.0.0.1:%WEB_PORT%"

set "PYTHON_CMD="
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_CMD=%~dp0.venv\Scripts\python.exe"
if not defined PYTHON_CMD if exist "%~dp0venv\Scripts\python.exe" set "PYTHON_CMD=%~dp0venv\Scripts\python.exe"

if not defined PYTHON_CMD (
    where python >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=python"
    )
)

if not defined PYTHON_CMD (
    where py >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3"
    )
)

if not defined PYTHON_CMD (
    cls
    echo ==================================================
    echo  LoRaDash
    echo ==================================================
    echo.
    echo Python nao foi encontrado neste computador.
    echo Instale o Python ou crie um ambiente virtual em ".venv".
    echo.
    pause
    exit /b 1
)

if not exist "logs" mkdir "logs" >nul 2>&1
set "LOG_FILE=%~dp0logs\dashboard.log"

call :check_server
if not errorlevel 1 goto open_browser

cls
echo ==================================================
echo  LoRaDash
echo ==================================================
echo.
echo Python: %PYTHON_CMD%
echo Porta: %WEB_PORT%
echo URL: %APP_URL%
echo.
echo Verificando dependencias...

call :check_dependencies
if errorlevel 1 goto end

echo.
echo Iniciando o servidor do dashboard...
echo O log sera salvo em:
echo %LOG_FILE%
echo.

start "LoRaDash Server" cmd /k "cd /d ""%~dp0"" && %PYTHON_CMD% run.py 1>>""%LOG_FILE%"" 2>>&1"

for /l %%i in (1,1,45) do (
    call :check_server
    if not errorlevel 1 goto open_browser
    timeout /t 1 >nul
)

cls
echo ==================================================
echo  LoRaDash
echo ==================================================
echo.
echo O servidor nao respondeu a tempo.
echo.
echo URL esperada:
echo %APP_URL%
echo.
echo Ultimas linhas do log:
powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Test-Path '%LOG_FILE%') { Get-Content '%LOG_FILE%' -Tail 25 } else { Write-Host 'Log ainda nao foi criado.' }"
echo.
pause
goto end

:open_browser
start "" "%APP_URL%"
goto end

:check_server
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%APP_URL%/healthz' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
exit /b %errorlevel%

:check_dependencies
%PYTHON_CMD% -c "import fastapi, uvicorn, serial, dotenv, jinja2" >nul 2>&1
if errorlevel 1 (
    echo.
    echo Dependencias ausentes no Python selecionado.
    echo Instale com:
    echo pip install -r requirements.txt
    echo.
    exit /b 1
)
exit /b 0

:end
endlocal
