@echo off
setlocal enabledelayedexpansion
title AVENGERS CTF // PLATFORM SHUTDOWN

cd /d "%~dp0"

echo ============================================================
echo   AVENGERS // LOSTHALF CTF PLATFORM SHUTDOWN
echo ============================================================
echo.

set "STOPPED_COUNT=0"

:: 1. Find process listening on port 4002
for /f "usebackq tokens=*" %%p in (`powershell -NoProfile -Command "(Get-NetTCPConnection -LocalPort 4002 -State Listen -ErrorAction SilentlyContinue).OwningProcess"`) do (
    set "TARGET_PID=%%p"
    if not "!TARGET_PID!"=="" (
        echo [*] Stopping CTF server process on Port 4002 ^(PID: !TARGET_PID!^)...
        taskkill /PID !TARGET_PID! /F >nul 2>&1
        set /a STOPPED_COUNT+=1
    )
)

:: 2. Stop any lingering python.exe processes running app.py from this directory
for /f "usebackq tokens=*" %%p in (`powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*ctf-platform*app.py*' -or $_.CommandLine -like '*venv\Scripts\python.exe*app.py*' } | Select-Object -ExpandProperty ProcessId"`) do (
    set "APP_PID=%%p"
    if not "!APP_PID!"=="" (
        echo [*] Stopping background process ^(PID: !APP_PID!^)...
        taskkill /PID !APP_PID! /F >nul 2>&1
        set /a STOPPED_COUNT+=1
    )
)

:: 3. Close any orphaned server console window
powershell -NoProfile -Command "Get-Process cmd -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like '*AVENGERS CTF SERVER*' } | Stop-Process -Force" >nul 2>&1

:: Verify port is clean
ping 127.0.0.1 -n 2 >nul 2>&1
set "REMAINING="
for /f "usebackq tokens=*" %%p in (`powershell -NoProfile -Command "(Get-NetTCPConnection -LocalPort 4002 -State Listen -ErrorAction SilentlyContinue).OwningProcess"`) do set "REMAINING=%%p"

echo.
if "%REMAINING%"=="" (
    echo ============================================================
    echo   [+] CTF PLATFORM HAS BEEN SAFELY STOPPED
    echo ============================================================
    echo   Port 4002 is now completely free.
    echo ============================================================
) else (
    echo [!] Warning: Process %REMAINING% is still bound to port 4002.
    taskkill /PID %REMAINING% /F >nul 2>&1
)

echo.
echo Closing in 3 seconds...
ping 127.0.0.1 -n 4 >nul 2>&1
