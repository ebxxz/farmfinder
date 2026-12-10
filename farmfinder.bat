@echo off
REM Doppelklick-Start fuer Windows. Fragt nach dem Level und erzeugt einen HTML-Report.
cd /d "%~dp0"
set /p LEVEL=Dein Charakterlevel: 
python -m tsm_farmfinder --level %LEVEL% --html farm-report.html %*
if exist farm-report.html start "" farm-report.html
pause
