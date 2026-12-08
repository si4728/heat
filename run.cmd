@echo off
if "%~1"=="?" goto usage
cd /d "%~dp0"
rem run.ps1 checks the local MariaDB instance and starts it if needed.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
exit /b %errorlevel%

:usage
echo USAGE
echo   run.cmd                    Use [server] settings from hx_configuration.conf
echo   run.cmd -ListenHost 127.0.0.1 -Port 4824
echo   run.cmd -HealthCheck       Check MariaDB readiness and exit
echo   run.cmd -UsageMonitor on   Start with console monitoring ON
echo   run.cmd -UsageMonitor off  Start with console monitoring OFF
echo   run.cmd ?                  Show this help
exit /b 0
