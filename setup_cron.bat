@echo off
:: Setup Windows Task Scheduler for Talenta Auto Attendance
:: Run this script as Administrator

set "PROJECT_DIR=%~dp0"
set "PYTHONW=%PROJECT_DIR%venv\Scripts\pythonw.exe"
set "SCHEDULER=%PROJECT_DIR%scheduler.py"

echo ============================================
echo  Talenta Auto Attendance - Task Scheduler
echo ============================================
echo.

if not exist "%PYTHONW%" (
    echo [ERROR] %PYTHONW% tidak ditemukan. Buat venv dulu: python -m venv venv
    pause
    exit /b 1
)

echo Runner: %PYTHONW%
echo Script: %SCHEDULER%
echo.

:: Delete existing tasks if any
schtasks /delete /tn "TalentaClockIn" /f >nul 2>&1
schtasks /delete /tn "TalentaClockOut" /f >nul 2>&1
schtasks /delete /tn "TalentaClockInStartup" /f >nul 2>&1
schtasks /delete /tn "TalentaAttendance" /f >nul 2>&1

:: pythonw.exe has no console, so no cmd window pops up. Output goes to cron.log.
schtasks /create /tn "TalentaAttendance" /tr "\"%PYTHONW%\" \"%SCHEDULER%\" --once" /sc minute /mo 15 /rl highest /it /f
echo [OK] TalentaAttendance scheduled every 15 minutes

schtasks /create /tn "TalentaClockInStartup" /tr "\"%PYTHONW%\" \"%SCHEDULER%\" --once" /sc onlogon /rl highest /it /f
echo [OK] TalentaClockInStartup scheduled at logon

echo.
echo ============================================
echo  Done! Scheduled tasks:
echo   - TalentaAttendance    : every 15 minutes
echo   - TalentaClockInStartup: at logon
echo  Log: %PROJECT_DIR%cron.log
echo ============================================
echo.
echo To verify: schtasks /query /tn "TalentaAttendance"
echo To remove:
echo   schtasks /delete /tn "TalentaAttendance" /f
echo   schtasks /delete /tn "TalentaClockInStartup" /f
echo.
pause
