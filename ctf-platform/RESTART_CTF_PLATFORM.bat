@echo off
title AVENGERS CTF // PLATFORM RESTART
cd /d "%~dp0"

echo ============================================================
echo   RESTARTING CTF PLATFORM...
echo ============================================================
call .\STOP_CTF_PLATFORM.bat
ping 127.0.0.1 -n 2 >nul 2>&1
call .\START_CTF_PLATFORM.bat
