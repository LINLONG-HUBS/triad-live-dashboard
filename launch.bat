@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw "%~dp0triad_dashboard.pyw"
) else (
  start "" python "%~dp0triad_dashboard.pyw"
)
