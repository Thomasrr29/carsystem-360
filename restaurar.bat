@echo off
setlocal
cd /d "%~dp0"
rem Carsystem 360: vuelve la base al estado de un respaldo.
rem Uso: restaurar.bat            (usa el respaldo mas reciente)
rem      restaurar.bat archivo.db (usa ese respaldo)
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecuta iniciar.bat una vez.
  pause
  exit /b 1
)
echo Cierra la ventana de iniciar.bat antes de restaurar.
".venv\Scripts\python.exe" -m app.respaldo restaurar %*
pause
