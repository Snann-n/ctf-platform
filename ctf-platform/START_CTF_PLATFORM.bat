@echo off
setlocal enabledelayedexpansion
title AVENGERS CTF SERVER (PORT 4002)

cd /d "%~dp0"

echo ============================================================
echo   AVENGERS // LOSTHALF CTF PLATFORM
echo ============================================================
echo.

:: Get LAN IPv4 address
for /f "usebackq tokens=*" %%i in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notlike '*Loopback*' -and $_.IPAddress -notlike '169.254*' -and $_.IPAddress -notlike '192.168.56*' } | Select-Object -First 1).IPAddress"`) do set "LAN_IP=%%i"
if "%LAN_IP%"=="" set "LAN_IP=127.0.0.1"

:: Check if port 4002 is already running
set "RUNNING_PID="
for /f "usebackq tokens=*" %%p in (`powershell -NoProfile -Command "(Get-NetTCPConnection -LocalPort 4002 -State Listen -ErrorAction SilentlyContinue).OwningProcess"`) do set "RUNNING_PID=%%p"

if not "%RUNNING_PID%"=="" (
    echo [*] CTF Platform is ALREADY RUNNING ^(PID: %RUNNING_PID%^)!
    echo.
    echo   Local URL : http://127.0.0.1:4002
    echo   LAN URL   : http://%LAN_IP%:4002
    echo.
    echo [*] Opening arena in browser...
    start http://127.0.0.1:4002
    ping 127.0.0.1 -n 3 >nul 2>&1
    exit /b 0
)

echo [*] Initializing Avengers CTF Platform on Port 4002...
echo.
echo ============================================================
echo   Local Arena URL : http://127.0.0.1:4002
echo   LAN Network URL : http://%LAN_IP%:4002
echo ============================================================
echo   [!] To stop the platform, close this window or run 'Stop CTF Platform'
echo ============================================================
echo.

if not exist ".\venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment python not found at .\venv\Scripts\python.exe!
    pause
    exit /b 1
)

:: Automatically open browser once server is live
start "" /b powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:4002'"

:: Run Flask server (stays active in this console, streaming live traffic)
.\venv\Scripts\python.exe app.py
