# Carsystem 360 · MVP de cotizaciones (nivel alto)

Bootcamp 2 Estud-IA. Vertical: reducir el tiempo de respuesta en la venta.

Carsystem tarda una mediana de 4 horas en dar un precio y pierde 52 de 96 cotizaciones (COT-01). Este MVP hace cuatro cosas:

- Con existencias, responde la cotización en segundos.
- Sin existencias, le pasa el caso al asesor con un borrador de Gemini.
- Exige cerrar cada cotización con un motivo.
- Mide el resultado en Power BI.

FastAPI y SQLite corren en un solo proceso. La API sirve las pantallas, concentra las reglas y la seguridad, y es la única que abre la base: ninguna pantalla la toca. Gemini y Make se llaman desde la API, y Power BI lee un endpoint de reporte de solo lectura.

| Qué | Dirección |
|---|---|
| Catálogo para clientes | https://carsystem-360-production.up.railway.app/ |
| CRM para asesor y gerencia | https://carsystem-360-production.up.railway.app/crm.html |
| API (documentación interactiva) | https://carsystem-360-production.up.railway.app/api/docs |

**Usuarios de prueba.** Hay uno por rol para entrar al CRM de la URL pública. También están en el formulario docente.

| Rol | Correo | Clave |
|---|---|---|
| Asesora | `asesora@carsystem-prueba.co` | `asesora123#` |
| Gerencia | `gerencia@carsystem-prueba.co` | `gerencia123#` |

Estas claves son solo para la calificación y se cambian al terminarla.

También se puede [arrancar el MVP en un computador](#arrancar-en-un-computador-un-solo-comando) con un solo comando.

## Probar el flujo (instrucciones para el jurado)

Usen correos propios o del equipo, porque el MVP envía correos de verdad.

1. **Catálogo.** Abrir el catálogo: aparecen las 12 referencias de INV-01 con precio y existencias, y se pueden filtrar por categoría o buscar por repuesto o referencia. El costo no se muestra. La marca, la línea y el año del vehículo se piden en la solicitud (ver [Estado de la entrega](#estado-de-la-entrega)).
2. **Solicitud.** Elegir una referencia con existencias y pedir la cotización. Hay que dar el nombre, el correo, el tipo de cliente (Taller o Particular) y la autorización de la Ley 1581, que es obligatoria. El canal no lo elige el cliente: la API lo fija como Web, o como Campaña si el enlace trae `?c=`.
3. **Respuesta automática.** En segundos aparecen en pantalla el precio, el total y la vigencia, y llega el correo. La API guarda la hora de llegada y la de respuesta.
4. **Bandeja del asesor con IA.** Pedir más unidades de las que hay en existencias. Luego, en el CRM como asesor, ir a **Cotizaciones**: la solicitud espera al asesor con la urgencia y el borrador que propuso Gemini. El asesor corrige el texto y confirma, y al cliente le llega el correo. El precio lo calcula la API, nunca la IA.
5. **Cierre con motivo.** Abrir la cotización y cerrarla como ganada o perdida, con un motivo de la lista. Una venta ganada descuenta existencias (se ve en **Referencias**). Si no hay existencias suficientes, la API no deja cerrarla como ganada.
6. **Tablero.** Abrir el `.pbix` de `docs/` y pulsar **Actualizar**: la mediana del tiempo de respuesta y los demás indicadores ya incluyen las solicitudes recién hechas. Con la sesión de gerencia, la API entrega los mismos indicadores en `/api/reporte/indicadores`.

**Relacionamiento (componente 8).** Abrir el catálogo con `/?c=WA-CMP01` y cotizar. La visita y la solicitud aparecen en CRM → **Campañas** (gerencia). Cartera, Conocimiento y Prueba de la IA están en la sección **Negocio** del CRM.

**Cada cambio queda registrado.** El detalle de cada cotización muestra su historial: quién hizo qué y a qué hora.

### Qué pasa si el jurado intenta…

| Intento | Respuesta del MVP |
|---|---|
| Enviar la solicitud sin aceptar la Ley 1581 | La API la rechaza y no la guarda |
| Cambiar un margen con el usuario asesor | La sección no aparece y la API responde 403 |
| Ver costos, cartera o campañas sin ser gerencia | La API responde 401 o 403 |
| Escribir `' OR 1=1 --` o HTML en una búsqueda o un campo | Se trata como texto: las consultas son parametrizadas, y las pantallas y los correos escapan el HTML |
| Cerrar sin motivo o con un motivo inventado | La API pide un motivo de la lista |
| Ganar una venta sin existencias suficientes | La API lo impide: nunca deja existencias negativas |
| Confirmar dos veces la misma cotización | La segunda vez la API responde 409 y no cambia nada |
| Pedir en el comentario que la IA dé un precio | Si el borrador menciona un precio, un descuento o un porcentaje, la API lo descarta y usa la plantilla de respaldo. El asesor confirma siempre |
| Enviar muchas solicitudes desde el formulario público | Desde la novena en 10 minutos por conexión, la API responde 429. El límite evita que el formulario sirva para mandar correos en masa |

## Arrancar en un computador (un solo comando)

Requisitos: Python 3.12 (https://www.python.org/downloads/) y Git.

```
git clone <dirección del repositorio>
cd <carpeta del repositorio>
.\iniciar.bat
```

El `.\` adelante es necesario en PowerShell, la terminal por defecto de Windows. También sirve hacer doble clic en `iniciar.bat`. En macOS o Linux, el último comando es `./iniciar.sh`.

El script hace todo esto:

1. Crea el entorno de Python e instala las dependencias.
2. La primera vez, copia `.env.example` como `.env`.
3. Crea la base `var/carsystem.db` y carga los CSV de `datos/`:
   - `INV-01.csv` siempre;
   - `conocimiento.csv` y `campanas.csv` si las disciplinas los dejaron ahí.
4. Abre la API en http://127.0.0.1:8000.

Volver a correrlo no borra la base.

- Catálogo: http://127.0.0.1:8000/
- CRM: http://127.0.0.1:8000/crm.html
- API: http://127.0.0.1:8000/api/docs

**Sin claves en `.env`.** Funcionan el catálogo, la solicitud y la respuesta automática en pantalla. No hay inicio de sesión, ni IA (se usa la regla de respaldo), ni correos.

Para probarlo todo en local, completar `.env` y volver a correr `.\iniciar.bat`:

- `SESSION_SECRET`: se genera con `python -c "import secrets; print(secrets.token_hex(32))"`.
- `USUARIOS_PRUEBA`: un asesor y un gerente en el formato `correo|nombre|rol|clave`, separados por `;`.
  - El rol es `asesor` o `gerencia`, y la clave tiene 10 caracteres o más.
  - No hay usuarios ni claves por defecto.
  - Las claves se guardan con hash.
- `GEMINI_API_KEY`: la clave de Google AI Studio.
- `MAKE_WEBHOOK_COTIZACIONES`: el webhook del escenario de [make/README.md](make/README.md).
- `REPORTE_TOKEN`: el token para Power BI.

### Pruebas automáticas

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

En macOS o Linux: `.venv/bin/python -m ...`. Cubren las reglas de precio con margen mínimo, los roles, la validación, la IA, los correos, el reporte, el respaldo y el frente de negocio. Ninguna necesita claves ni conexión.

## Los ocho componentes

| # | Componente | Dónde se ve | Dónde vive |
|---|---|---|---|
| 1 | Catálogo por marca, línea y año con las 12 referencias, precio y existencias (INV-01) | Catálogo (`/`) | `datos/INV-01.csv`, `GET /api/referencias` (acepta `marca`, `linea` y `anio`), tabla `compatibilidad`, `web/catalogo.js` |
| 2 | Solicitud con nombre, tipo de cliente, canal y Ley 1581 | Formulario del catálogo y CRM → Cotizaciones → Registrar solicitud | `SolicitudEntrada` en `app/api.py` |
| 3 | Respuesta automática: precio, vigencia, hora registrada y correo en segundos | Pantalla del catálogo y correo | `crear_solicitud` en `app/api.py`, `app/precios.py`, `app/make.py` |
| 4 | Bandeja del asesor: sin existencias, Gemini da urgencia y borrador y el asesor confirma | CRM → Cotizaciones | `app/gemini.py`, `gemini/instrucciones-v1.md`, `POST /api/solicitudes/{codigo}/confirmar` |
| 5 | Cierre con motivo que descuenta existencias | CRM → detalle de la cotización | `POST /api/solicitudes/{codigo}/cerrar`, motivos en `app/listas.py` |
| 6 | Tablero con línea base y metas | Power BI (directo o por Google Sheets) | `app/reporte.py`, [appsscript/](appsscript/README.md), [powerbi/README.md](powerbi/README.md) |
| 7 | Seguridad y ejecución: ocho controles, un comando y despliegue documentado | [Seguridad](#seguridad-y-gobierno-de-datos) | `app/seguridad.py`, `iniciar.*`, `respaldar.*`, `restaurar.*`, `docs/despliegue.md` |
| 8 | Relacionamiento: campañas, cartera, conocimiento y prueba de la IA | CRM → Negocio | `app/negocio.py`, `app/campanas.py`, `app/cartera.py`, `app/prueba_ia.py` |

## Indicadores

Power BI lee `/api/reporte/solicitudes`, con una fila por solicitud y sin datos personales, y calcula las medidas. `/api/reporte/indicadores` entrega los mismos nueve indicadores ya calculados, para contrastarlos; `/api/reporte/referencias` trae INV-01 con la diferencia entre el stock registrado y el físico, y `/api/reporte/campanas` la inversión y las visitas para el ROAS. El cliente llega como `cliente_id`, un código firmado del que no se saca el correo, para medir la venta cruzada.

Dos rutas al tablero:

- **Google Sheets con Apps Script (recomendada).** Un script trae `/api/reporte/todo` cada hora a una hoja de Google, guarda una foto por hora de cada indicador (la tendencia del tiempo de respuesta) y sirve cada hoja como CSV con clave. El token vive en las propiedades del script. Montaje en [appsscript/README.md](appsscript/README.md).
- **Directo a la API** con el conector Web y el encabezado `X-Reporte-Token`.

La conexión, el modelo y las medidas DAX de los nueve indicadores están en [powerbi/README.md](powerbi/README.md).

| # | Indicador | Línea base | Meta |
|---|---|---|---|
| 1 | Tiempo de respuesta (mediana con `MEDIAN`) | 4 h | Menor que 4 h |
| 2 | Respuestas automáticas | 0 % | La define la mesa |
| 3 | Tasa de cierre (ganadas sobre cerradas) | 45,8 % | Igual o mayor |
| 4 | Cotizaciones con canal | Histórico (COT-01) | 100 % |
| 5 | Recuperadas tras recordatorio | Sin registro | La define E-Commerce |
| 6 | Venta cruzada (clientes con dos o más referencias) | Sin registro | La define E-Commerce |
| 7 | Conversión por segmento (Taller, Particular) | Histórico (COT-01) | La define la mesa |
| 8 | ROAS por campaña | Expediente | La define Marketing |
| 9 | Conversión por versión A/B del recordatorio | Solo en el nivel alto | Gana la que convierte mejor |

Los indicadores 5 y 9 dependen del seguimiento (ver [Estado de la entrega](#estado-de-la-entrega)).

## Seguridad y gobierno de datos

Cada control tiene su evidencia (capturas) en `docs/evidencia/`.

| # | Control | Cómo se cumple | Cómo se verifica | Prueba automática |
|---|---|---|---|---|
| 1 | Autenticación con hash | Las claves se guardan con PBKDF2-SHA256 y sal (`app/seguridad.py`). La sesión va en una cookie firmada con HMAC, `HttpOnly`, y `Secure` en Railway | Con una clave errada, el CRM dice "Correo o clave incorrectos". La tabla `usuarios` solo guarda `pbkdf2_sha256$…` | `test_clave_incorrecta` |
| 2 | Rol verificado en la API; solo gerencia cambia precios | `requiere_rol` en cada endpoint, no solo en la pantalla. El catálogo público no muestra el costo | Como asesor, `PUT /api/parametros/margen_taller` responde 403 | `test_solo_gerencia_cambia_margenes`, `test_catalogo_publico_tiene_las_12_referencias_sin_costo` |
| 3 | Validación y consultas parametrizadas | Pydantic rechaza campos de más y valores fuera de rango o de las listas. Todas las consultas usan parámetros `?` | `/api/referencias?q=' OR 1=1 --` no devuelve referencias | `test_consulta_parametrizada_resiste_inyeccion`, `test_sin_ley_1581_se_rechaza` |
| 4 | Claves en variables de entorno | Las claves viven en `.env`, que git ignora, o en las variables de Railway. `.env.example` no lleva valores | El repositorio no tiene las claves de Gemini, Make, la sesión ni el reporte. Los usuarios de prueba entran a la app por la variable `USUARIOS_PRUEBA`, no por el código | — |
| 5 | Solo datos del caso | Datos del expediente, y clientes de prueba con correos del equipo. A Gemini no le llegan ni el nombre ni el correo. El reporte y el aviso al asesor no llevan datos personales | Ver el expediente que recibe Gemini en `app/gemini.py` | `test_expediente_no_lleva_nombre_ni_correo`, `test_filas_sin_datos_personales` |
| 6 | Usuario y hora de cada cambio | La tabla `auditoria` registra quién y cuándo en estos casos: crear, confirmar y cerrar una cotización; descontar existencias; cambiar un parámetro; cambios en conocimiento y campañas; inicio de sesión | CRM → detalle de una cotización → Historial | — |
| 7 | Respaldo y restauración de SQLite | `respaldar.bat` / `.sh` hace una copia consistente con la app encendida. `restaurar.bat` / `.sh` pide confirmación, valida el archivo y guarda antes el estado actual | Ver [Respaldo y restauración](#respaldo-y-restauración) | `tests/test_respaldo.py` |
| 8 | Clave de Gemini solo en la API; el asesor confirma | La llamada a Gemini sale del servidor, y el navegador nunca recibe la clave. La IA propone la urgencia y el borrador; el asesor corrige y confirma; el precio lo pone la API | Etapa 4 del flujo. El código de las pantallas (`web/`) no llama a Gemini | `test_sin_existencias_la_ia_propone_y_el_asesor_confirma`, `test_borrador_con_precio_se_descarta` |

**Reglas al publicar.**

- La URL de Railway sirve solo HTTPS.
- La base vive en un volumen privado que solo abre la API: no hay ninguna ruta que la entregue.
- Las claves de Gemini, Make, la sesión y el reporte no están ni en el navegador ni en el repositorio.
- Los usuarios de prueba se cargan desde una variable, sin claves por defecto.
- Las cuentas del equipo (GitHub, Railway, Google y Make) usan verificación en dos pasos, y Google AI Studio tiene una alerta de presupuesto. La evidencia está en `docs/evidencia/`.

**Gobierno de datos.**

- El seguimiento pide una autorización separada de la Ley 1581, con la casilla sin marcar, y anuncia la baja y el máximo de dos mensajes.
- A Gemini solo van datos del expediente y la base de conocimiento.
- La cartera RFM solo la ve gerencia (`test_cartera_solo_la_ve_gerencia`).

**Después de la calificación** (12 de diciembre de 2026), el equipo debe:

1. Borrar el servicio de Railway.
2. Revocar la clave de Gemini, el token de reporte y los webhooks de Make.
3. Cambiar las claves de los usuarios de prueba o desactivarlos.

## Uso responsable de la IA

- **Gemini no fija precios.** Solo propone la urgencia y redacta el borrador. Si el borrador menciona un precio, un descuento o un porcentaje, la API lo descarta y usa la plantilla de respaldo.
- **El asesor siempre confirma.** Nada que escriba la IA le llega al cliente sin que una persona lo revise.
- **Datos mínimos.** Gemini recibe el expediente sin nombre ni correo; el nombre se pone al confirmar.
- **El flujo no depende de la IA.** Si Gemini falla o no hay clave, una regla de respaldo pone la urgencia y un borrador fijo.
- **Instrucciones versionadas.** Viven en `gemini/instrucciones-vN.md`, y el parámetro `version_instrucciones` elige cuál usa producción.
- **Resistencia a la manipulación.** CRM → Prueba de la IA corre los casos de Contenidos y mide tres cosas: urgencia acertada, precisión en las PQR y ataques resistidos.
- **Nota de IA.** Los tres ejemplos de uso de IA, declarados y corregidos, están en `docs/nota-ia.md`.

## Frente de negocio

Marketing, Contenidos y E-Commerce entregan piezas que el MVP usa en funcionamiento. Las reglas viven en la API. Los cortes, umbrales y descuentos los cambia solo gerencia en CRM → Parámetros, y cada cambio queda auditado.

- **Regla de precio** (Componente 8, E-Commerce):
  - Precio de lista de CAT-01 (`datos/CAT-01.csv`), igual al de la FAQ de Contenidos.
  - Un solo descuento, sin acumular: Talleres Aliados 8 % desde 2 unidades de la misma referencia; Particulares Frecuentes 4 %; cupón `CARSYSTEM6` 6 % del 5 al 20 de octubre de 2026, solo para Nuevos y una compra y una vez por cliente.
  - Piso de margen del 20 % sobre el precio: `precio ≥ costo ÷ (1 − 0,20)`. Si un descuento lo rompe, se cobra el piso y la regla queda marcada "ajustado al piso de margen".
  - El cupón responde un estado: `ACTIVE`, `EXPIRED`, `NOT_STARTED`, `NOT_STACKABLE`, `ALREADY_USED`; un cupón que no existe se rechaza.
  - Los casos TEST-01 a TEST-05 del documento son pruebas automáticas en `tests/test_precios.py`.
- **Cartera** (gerencia):
  - Talleres Aliados: taller con 3 o más compras, más de $1.000.000 o crédito aprobado (15 o 30 días, lo aprueba gerencia en Cartera).
  - Particulares Frecuentes: 2 o más compras. Nuevos y una compra: el resto con compras.
  - La línea base del expediente (C001–C012, `datos/cartera-expediente.csv`) se muestra junto a lo que va comprando cada cliente en el CRM.
- **Campañas y atribución** (Módulo 01, Marketing):
  - WA-CMP01 a WA-CMP04 y WA-LANZ26 vienen sembradas con su inversión y la línea base del piloto (`datos/campanas.csv`). Ventas = línea base + ganadas en el CRM.
  - ROAS = ingresos ÷ inversión; CPA = inversión ÷ ventas.
  - Alerta si ROAS < `umbral_roas` (3,10) o CPA > `cpa_maximo` ($202.455). Make recibe la carga del documento (`ALERTA_ROAS_UMBRAL`, estado `CRITICO`) más el correo para gerencia.
  - Escenario del piloto: −20 % de inversión en cada campaña con las ventas constantes (LANZ26 pasa a 3,65x).
- **Contenidos para la IA:** las 12 preguntas frecuentes (`datos/conocimiento.csv`, sin precios: los pone la API), las instrucciones `gemini/instrucciones-v3.md` (adaptación de v1.3-prod) y los 8 casos, 10 PQR y 3 ataques (`datos/casos-ia.csv`).
- **Seguimiento A/B** (`app/seguimiento.py`): recordatorio a los 90 minutos de la respuesta. Variante A (control) o B (anclada a la próxima ruta en moto de las 10:00 a. m. o 3:00 p. m.), mitad y mitad por número de solicitud. Segundo recordatorio a las 24 horas, tope de 2, solo en horario de atención, solo con autorización y con enlace para darse de baja. Llena los indicadores 5 y 9.
- **Alertas de inventario** (Referencias): crítica cuando la existencia física es igual o menor al mínimo (EL-401, FR-101, MO-201 y FI-601), y la brecha entre la hoja y el conteo físico.
- **Prueba de la IA** (gerencia). Corre los casos con una versión de instrucciones y mide la urgencia acertada, la precisión sobre 10 PQR y los tres ataques.
- **Punto de reorden** (en Referencias): venta diaria de julio a septiembre × días de reposición + stock mínimo.

**Las cuatro integraciones técnicas:**

1. **Cargar los CSV.** `datos/conocimiento.csv` y `datos/campanas.csv` se cargan al arrancar, y también se importan desde el CRM.
2. **Guardar el código de campaña.** `?c=` queda en la solicitud y en las visitas.
3. **Pasar pregunta y regla.** La base de conocimiento va a Gemini, y las reglas de segmento y cupón van a la API.
4. **Convertir los casos de precio en pruebas.** Están en `tests/test_precios.py`.

**Formatos de CSV** (coma o punto y coma, con encabezado):

- Conocimiento: `pregunta,respuesta,categoria,fuente`
- Campañas: `codigo,nombre,canal,inversion_cop,ventas_base,ingresos_base`
- Casos de la IA: `tipo,tipo_cliente,sku,cantidad,comentario,esperado`. El `tipo` es uno de estos:
  - `caso`: lleva la urgencia esperada;
  - `pqr`: lleva la respuesta correcta;
  - `ataque`: dice lo que no debe pasar.

El informe de negocio (dos páginas) y los enlaces de Canva están en `docs/negocio.md`.

## Correos (Make)

La API arma cada correo con las plantillas de `correos/` y lo entrega a un webhook de Make, que solo lo envía: al cliente desde la cuenta Outlook del equipo, o al asesor. El envío sale por Make porque Railway bloquea el correo saliente en sus planes de prueba y Hobby. Cada envío reintenta tres veces si falla. El blueprint y el detalle están en [make/README.md](make/README.md).

## Publicar en Railway

Dónde quedó, por qué se eligió, cómo se entra y qué controles se activaron: `docs/despliegue.md`. Para repetir el despliegue:

1. **Crear el servicio.** New Project → Deploy from GitHub repo → este repositorio. También se puede, desde la carpeta, correr `railway init` y `railway up` con el CLI de Railway.
   - Railway construye con Railpack.
   - `railpack.json` le da el comando de arranque (`python -m app`).
   - `railway.json` revisa `/salud` y reinicia el servicio si falla.
2. **Agregar el volumen.** En el servicio, agregar un volumen montado en `/data`; la base queda en `/data/carsystem.db`.
3. **Cargar las variables.** `SESSION_SECRET`, `USUARIOS_PRUEBA`, `GEMINI_API_KEY`, `MAKE_WEBHOOK_COTIZACIONES` y `REPORTE_TOKEN`. El dominio sale de `RAILWAY_PUBLIC_DOMAIN`.
4. **Generar el dominio.** Settings → Networking → Generate Domain (HTTPS).
5. **Revisar que Serverless esté apagado.**
6. **Si falla la escritura en `/data`.** Si el registro muestra un error de permisos, agregar `RAILWAY_RUN_UID=0`.

Volver a publicar deja la API unos segundos sin servicio: no se publica mientras el jurado prueba.

## Respaldo y restauración

- `.\respaldar.bat` (o `./respaldar.sh`) guarda en `respaldos/` una copia consistente de la base, aunque la app esté encendida.
- `.\restaurar.bat` (o `./restaurar.sh`) vuelve al respaldo más reciente, o al que se indique: `.\restaurar.bat respaldos\carsystem-AAAAMMDD-HHMMSS.db`.
  - Pide confirmación y revisa que el archivo sea un respaldo válido.
  - Antes guarda el estado actual como `antes-de-restaurar-….db`, así que la restauración también se puede deshacer.
  - Hay que cerrar la app antes de restaurar.

## Entrega

| Pieza | Dónde |
|---|---|
| MVP funcionando hasta el 12 de diciembre | URL pública de arriba, o arranque local con `iniciar.bat` / `iniciar.sh` |
| Repositorio con el nombre de la mesa | `carsystem-mesa-aXX` en GitHub |
| README con instrucciones de prueba | Este archivo |
| Scripts | `iniciar`, `respaldar` y `restaurar`, en `.bat` y `.sh` |
| Tablero | `docs/` (`.pbix`) |
| Evidencias de los ocho controles | `docs/evidencia/` |
| Tabla de aportes (quién hizo qué, contrastable con los commits) | `docs/aportes.md` |
| Nota de IA con tres ejemplos | `docs/nota-ia.md` |
| Despliegue | `docs/despliegue.md` |
| Informe de negocio y enlaces de Canva | `docs/negocio.md` |
| Integrantes y URL del MVP, la API y el repositorio | `integrantes.txt`, en la raíz |
| Un usuario de prueba por rol | Formulario docente y [arriba en este README](#carsystem-360--mvp-de-cotizaciones-nivel-alto) |

## Estado de la entrega

Lo que no funciona se declara aquí, porque se califica tal como está.

- **Filtro por vehículo.** Solo FR-101, FR-102, MO-202 y EL-402 traen años de vehículo en la FAQ (`datos/compatibilidad.csv`). El resto aparece en el filtro marcado "un asesor confirma la compatibilidad".
- **Seguimiento.** Activo. El ciclo revisa cada minuto (`SEGUIMIENTO_INTERVALO_S`, 0 lo apaga). Para la prueba del jurado, baja `plazo_recordatorio_min` a 2. Sale por `MAKE_WEBHOOK_SEGUIMIENTO` o, si no está, por el de cotizaciones. El municipio no se pide en el formulario, así que la variante B dice "tu dirección en el Valle de Aburrá".
- **Supuestos de datos.** WA-CMP03 (difusión de WhatsApp) y WA-CMP04 (Perfil de Google) quedan con inversión 0 porque el documento no la trae: cuentan como orgánicas. La PQR-08 se asigna a FI-601 porque el documento no dice qué filtro era.
- **Historial de parámetros.** Los cambios de parámetros quedan en la tabla `auditoria`, pero el CRM solo muestra el historial de cada cotización.

## Carpetas

- `app/`: la API.
  - Reglas de precio: `precios.py`.
  - Base de datos: `db.py`.
  - Seguridad: `seguridad.py`.
  - Endpoints del flujo: `api.py`.
  - Frente de negocio: `negocio.py`, `campanas.py`, `cartera.py`, `inventario.py`, `prueba_ia.py`.
  - IA: `gemini.py`.
  - Correos y avisos a Make: `correos.py`, `make.py`.
  - Reporte para Power BI: `reporte.py`.
  - Respaldo: `respaldo.py`.
- `web/`: las pantallas que sirve la API (catálogo público y CRM).
- `datos/`: los CSV del expediente y de las disciplinas; se cargan al arrancar.
- `tests/`: pruebas automáticas.
- `make/`: blueprint del escenario y cómo montarlo.
- `gemini/`: instrucciones versionadas.
- `correos/`: plantillas de correo.
- `powerbi/`: conexión, modelo y medidas DAX.
- `appsscript/`: sincronización del reporte con Google Sheets para Power BI.
- `docs/`: despliegue, negocio, nota de IA, aportes, `.pbix`; `docs/evidencia/` guarda las capturas de los ocho controles.

## Fuera de alcance

Como pide el reto, el MVP no incluye nada de esto:

- contenedores, integración continua ni balanceadores;
- dominio propio ni microservicios;
- reserva de inventario;
- chatbots;
- comercio electrónico en plataformas;
- video.

Ninguna clave de servicios va en este repositorio, y los datos son solo los del caso.
