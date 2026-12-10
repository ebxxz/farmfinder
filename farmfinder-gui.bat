@echo off
rem Startet die Farmfinder-Oberflaeche ohne Konsolenfenster.
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw -m tsm_farmfinder.gui
) else (
  py -m tsm_farmfinder.gui
  if errorlevel 1 pause
)
