#!/bin/sh
# Startet die Farmfinder-Oberfläche (braucht Tkinter: Arch "tk", Debian/Ubuntu "python3-tk").
cd "$(dirname "$0")" || exit 1
exec python3 -m tsm_farmfinder.gui "$@"
