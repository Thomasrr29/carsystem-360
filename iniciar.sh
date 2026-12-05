#!/usr/bin/env sh
# Carsystem 360: instala, crea la base, carga los CSV y levanta la API.
set -e
cd "$(dirname "$0")"
PY=$(command -v python3.12 || command -v python3)
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
python -m pip install -q -r requirements.txt
[ -f .env ] || { cp .env.example .env; echo "Se creó .env desde .env.example: completa las claves antes de usar la IA y los correos."; }
echo "Abriendo http://127.0.0.1:8000"
python -m app
