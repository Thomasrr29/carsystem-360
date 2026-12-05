# Carsystem 360 · MVP de cotizaciones (nivel alto)

Bootcamp 2 Estud-IA. Vertical: reducir el tiempo de respuesta en la venta.
FastAPI y SQLite en un solo proceso: la API sirve las pantallas, concentra las reglas y la seguridad, y es la única que abre la base. Gemini y Make se llaman desde la API; Power BI lee un endpoint de reporte de solo lectura.

## Arrancar en un computador (un solo comando)

Requisito: Python 3.12 (https://www.python.org/downloads/).

- Windows: doble clic en `iniciar.bat`, o desde una terminal en esta carpeta: `iniciar.bat`
- macOS o Linux: `./iniciar.sh`

El script crea el entorno, instala las dependencias, crea la base `var/carsystem.db`, carga los CSV de `datos/` y abre la API en http://127.0.0.1:8000. La primera vez copia `.env.example` como `.env`: ahí van las claves (`SESSION_SECRET`, `USUARIOS_PRUEBA`, `GEMINI_API_KEY`, webhooks de Make). Sin ellas el catálogo y la respuesta automática funcionan, pero no hay inicio de sesión, IA ni correos.

- Catálogo para clientes: http://127.0.0.1:8000/ (cotiza y muestra la respuesta en pantalla). Para medir una campaña, el enlace lleva su código: `/?c=WA-CMP01` guarda la solicitud con canal "Campaña" y ese código. Cada conexión puede enviar hasta 8 solicitudes cada 10 minutos sin sesión.
- CRM para asesores y gerencia: http://127.0.0.1:8000/crm.html
- Documentación interactiva de la API: http://127.0.0.1:8000/api/docs

## Pruebas

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Publicar en Railway

1. New Project → Deploy from GitHub repo → este repositorio (o, desde la carpeta, `railway init` y `railway up` con el CLI de Railway). Railway construye con Railpack: `railpack.json` le da el comando de arranque (`python -m app`), que Railpack no encuentra solo, y `railway.json` revisa `/salud` y reinicia si falla.
2. En el servicio: agregar un volumen montado en `/data`. Railway entrega la ruta en `RAILWAY_VOLUME_MOUNT_PATH` y la base vive ahí (`/data/carsystem.db`).
3. Variables: `SESSION_SECRET`, `USUARIOS_PRUEBA`, `GEMINI_API_KEY`, `MAKE_WEBHOOK_COTIZACIONES`, `REPORTE_TOKEN` (y `MAKE_WEBHOOK_SEGUIMIENTO` cuando exista el seguimiento). Railway entrega el dominio en `RAILWAY_PUBLIC_DOMAIN`, que se usa para los enlaces de los correos.
4. Settings → Networking → Generate Domain (HTTPS).
5. Revisar que Serverless esté apagado: el seguimiento corre dentro de la API.
6. Si el registro muestra un error de permisos al escribir en `/data`, agregar la variable `RAILWAY_RUN_UID=0`.

Volver a publicar con un volumen deja la API unos segundos sin servicio: no publicar mientras el jurado prueba.

## Correos (Make)

La API arma cada correo con las plantillas de `correos/` y lo entrega a un webhook de Make, que solo lo envía: al cliente desde la cuenta Outlook del equipo o al asesor como miembro del equipo. Railway bloquea el correo saliente en sus planes de prueba y Hobby, por eso el envío sale por Make. Detalle y blueprint en `make/README.md`.

## Tablero (Power BI)

`/api/reporte/solicitudes` y `/api/reporte/indicadores` son de solo lectura y no llevan datos personales. Entra gerencia con su sesión o Power BI con el encabezado `X-Reporte-Token`. Paso a paso y medidas DAX en `powerbi/README.md`.

## Frente de negocio en el CRM

Cuatro secciones con lo que entregan Marketing, Contenidos y E-Commerce. Las reglas viven en la API y los cortes, umbrales y descuentos se cambian en Precios y márgenes (solo gerencia, con auditoría).

- **Campañas** (gerencia): por código de campaña, embudo (visitas → solicitudes → respondidas → ganadas), costo por venta, margen por venta, ROAS, escenario con 20 % menos de inversión y costo máximo por venta con INV-01. Si una campaña con cierres queda bajo `umbral_roas`, la API avisa a gerencia por el mismo escenario de Make (ruta del aviso interno).
- **Cartera** (gerencia): recencia, frecuencia y valor por cliente; segmentos Recurrente, Una compra y Dormido; valor por segmento. Al cotizar, la API aplica el descuento del segmento (el mayor entre ese y la oferta, nunca bajo el margen mínimo).
- **Conocimiento** (asesor lee, gerencia carga): la base que Gemini recibe con cada solicitud sin existencias.
- **Prueba de la IA** (gerencia): corre los casos de Contenidos con una versión de instrucciones (`gemini/instrucciones-vN.md`) y mide urgencia acertada, precisión en PQR y ataques resistidos.
- **Referencias**: punto de reorden = venta diaria jul–sep × días de reposición + mínimo.

CSV que se importan desde el CRM (coma o punto y coma, con encabezado):

- Conocimiento: `pregunta,respuesta,categoria,fuente`
- Casos de la IA: `tipo,tipo_cliente,sku,cantidad,comentario,esperado` (tipo: `caso` con urgencia esperada, `pqr` con la respuesta correcta, `ataque` con lo que no debe pasar)

Las campañas se registran en el CRM con su código, nombre e inversión.

## Respaldo y restauración

- `respaldar.bat` (o `./respaldar.sh`): guarda una copia consistente de la base en `respaldos/`, aunque la app esté encendida.
- `restaurar.bat` (o `./restaurar.sh`): vuelve al respaldo más reciente, o al que se indique (`restaurar.bat respaldos\carsystem-AAAAMMDD-HHMMSS.db`). Pide confirmación, revisa que el archivo sea un respaldo válido y antes guarda el estado actual como `antes-de-restaurar-...db`, así que también se puede deshacer. Cerrar la app antes de restaurar.

`respaldos/` no se sube al repositorio.

## Carpetas

- `app/` API: regla de precio (`precios.py`), base (`db.py`), seguridad (`seguridad.py`), endpoints (`api.py`), IA (`gemini.py`), correos (`correos.py`) y avisos a Make (`make.py`), reporte para Power BI (`reporte.py`), respaldo (`respaldo.py`)
- `web/` pantallas que sirve la API
- `datos/` CSV del expediente (INV-01 y demás); se cargan en el primer arranque
- `tests/` pruebas, incluidas las de precio con margen mínimo
- `make/` blueprint del escenario y cómo montarlo
- `gemini/` instrucciones versionadas y casos de prueba
- `correos/` plantillas de correo
- `powerbi/` conexión, medidas DAX y el .pbix
- `docs/` despliegue, negocio, nota de IA, aportes; `docs/evidencia/` capturas de los 8 controles

Ninguna clave va en este repositorio: viven en `.env` (local) o en las variables de Railway. Los usuarios de prueba por rol se entregan en el formulario docente, nunca aquí.

Plan: https://claude.ai/artifact/UGo5opifBy8Mz6osaRSBjS
