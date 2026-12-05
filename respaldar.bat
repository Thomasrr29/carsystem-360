@echo off
setlocal
cd /d "%~dp0"
rem Carsystem 360: guarda una copia de la base en la carpeta respaldos.
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecuta iniciar.bat una vez.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.respaldo respaldar
pause
