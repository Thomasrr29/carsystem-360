#!/usr/bin/env sh
# Carsystem 360: vuelve la base al estado de un respaldo (el más reciente o el que indiques).
set -e
cd "$(dirname "$0")"
echo "Detén la aplicación antes de restaurar."
.venv/bin/python -m app.respaldo restaurar "$@"
