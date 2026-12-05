#!/usr/bin/env sh
# Carsystem 360: guarda una copia de la base en la carpeta respaldos.
set -e
cd "$(dirname "$0")"
.venv/bin/python -m app.respaldo respaldar
