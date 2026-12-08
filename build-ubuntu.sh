#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt 'pyinstaller>=6.11,<7'
.venv/bin/python -m PyInstaller --noconfirm --clean --windowed --onedir --name SD-Flash --add-data "packaging/sd-flash.svg:packaging" app.py
cp run-ubuntu.sh dist/SD-Flash/
cp README.md dist/SD-Flash/
.venv/bin/python packaging/collect_licenses.py dist/SD-Flash
printf 'Build ready: %s/dist/SD-Flash\n' "$PWD"
