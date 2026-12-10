@echo off
rem Baut dist\TSM-Farmfinder.exe - eine einzelne Datei, die ohne installiertes Python laeuft.
rem Nur auf dem Rechner, der baut, wird Python gebraucht (python.org, mit tcl/tk).
cd /d "%~dp0"
set PY=py
where py >nul 2>nul || set PY=python
%PY% -m pip install --upgrade pyinstaller || goto :err
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name TSM-Farmfinder ^
  --add-data "tsm_farmfinder\data;tsm_farmfinder\data" farmfinder_gui.py || goto :err
echo.
echo Fertig: %~dp0dist\TSM-Farmfinder.exe
pause
exit /b 0
:err
echo.
echo Build fehlgeschlagen.
pause
exit /b 1
