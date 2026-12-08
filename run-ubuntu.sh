#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ -x ./SD-Flash ]]; then
    command=("$PWD/SD-Flash")
else
    command=("$PWD/.venv/bin/python" "$PWD/app.py")
fi
if [[ " ${*} " == *' --demo '* || "$EUID" == 0 ]]; then
    exec "${command[@]}" "$@"
fi
exec pkexec env DISPLAY="${DISPLAY:-:0}" XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}" QT_QPA_PLATFORM=xcb "${command[@]}" "$@"
