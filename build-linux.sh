#!/bin/sh
# Baut dist/TSM-Farmfinder - eine einzelne ausführbare Datei für Linux (Python + tk nur zum Bauen nötig).
set -e
cd "$(dirname "$0")"
python3 -m pip install --user --upgrade pyinstaller
python3 -m PyInstaller --noconfirm --clean --onefile --windowed --name TSM-Farmfinder \
  --add-data "tsm_farmfinder/data:tsm_farmfinder/data" farmfinder_gui.py
echo "Fertig: $(pwd)/dist/TSM-Farmfinder"
