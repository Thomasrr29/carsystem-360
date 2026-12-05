# Carsystem 360 · MVP de cotizaciones (nivel alto)

Bootcamp 2 Estud-IA. Vertical: reducir el tiempo de respuesta en la venta.
FastAPI y SQLite en un solo proceso: la API sirve las pantallas, concentra las reglas y la seguridad, y es la única que abre la base. Gemini y Make se llaman desde la API; Power BI lee un endpoint de reporte de solo lectura.

## Arrancar en un computador (un solo comando)

Requisito: Python 3.12 (https://www.python.org/downloads/).

- Windows: doble clic en `iniciar.bat`, o desde una terminal en esta carpeta: `iniciar.bat`
- macOS o Linux: `./iniciar.sh`

El script crea el entorno, instala las dependencias, crea la base `var/carsystem.db`, carga los CSV de `datos/` y abre la API en http://127.0.0.1:8000. La primera vez copia `.env.example` como `.env`: ahí van las claves (`SESSION_SECRET`, `USUARIOS_PRUEBA`, `GEMINI_API_KEY`, webhooks de Make). Sin ellas el catálogo y la respuesta automática funcionan, pero no hay inicio de sesión, IA ni correos.

Documentación interactiva de la API: http://127.0.0.1:8000/api/docs

## Pruebas

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Publicar en Railway

1. New Project → Deploy from GitHub repo → este repositorio. Railway lee `railway.json`: construye con Railpack, arranca con `python -m app` y revisa `/salud`.
2. En el servicio: agregar un volumen montado en `/data`. Railway entrega la ruta en `RAILWAY_VOLUME_MOUNT_PATH` y la base vive ahí (`/data/carsystem.db`).
3. Variables: `SESSION_SECRET`, `USUARIOS_PRUEBA`, `GEMINI_API_KEY`, `MAKE_WEBHOOK_COTIZACIONES`, `MAKE_WEBHOOK_SEGUIMIENTO`.
4. Settings → Networking → Generate Domain (HTTPS).
5. Revisar que Serverless esté apagado: el seguimiento corre dentro de la API.
6. Si el registro muestra un error de permisos al escribir en `/data`, agregar la variable `RAILWAY_RUN_UID=0`.

Volver a publicar con un volumen deja la API unos segundos sin servicio: no publicar mientras el jurado prueba.

## Carpetas

- `app/` API: regla de precio (`precios.py`), base (`db.py`), seguridad (`seguridad.py`), avisos a Make (`make.py`), endpoints (`api.py`)
- `web/` pantallas que sirve la API
- `datos/` CSV del expediente (INV-01 y demás); se cargan en el primer arranque
- `tests/` pruebas, incluidas las de precio con margen mínimo
- `make/` blueprints exportados de los escenarios
- `gemini/` instrucciones versionadas y casos de prueba
- `correos/` plantillas de correo
- `powerbi/` .pbix y medidas DAX
- `docs/` despliegue, negocio, nota de IA, aportes; `docs/evidencia/` capturas de los 8 controles

Ninguna clave va en este repositorio: viven en `.env` (local) o en las variables de Railway. Los usuarios de prueba por rol se entregan en el formulario docente, nunca aquí.

Plan: https://claude.ai/artifact/UGo5opifBy8Mz6osaRSBjS
