@echo off
setlocal
cd /d "%~dp0"

rem Carsystem 360: instala, crea la base, carga los CSV y levanta la API.
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3.12") else (set "PY=python")

if not exist .venv (
  echo Creando el entorno de Python...
  %PY% -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat || goto :error
echo Instalando dependencias...
python -m pip install -q -r requirements.txt || goto :error
if not exist .env (
  copy .env.example .env >nul
  echo Se creo .env desde .env.example: completa las claves antes de usar la IA y los correos.
)
echo Abriendo http://127.0.0.1:8000
python -m app
goto :eof

:error
echo.
echo No se pudo arrancar. Revisa que Python 3.12 este instalado: https://www.python.org/downloads/
pause
exit /b 1
