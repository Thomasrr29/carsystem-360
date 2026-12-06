# Tablero en Power BI

El tablero muestra los 9 indicadores del reto frente a su línea base y su meta, más la diferencia de inventario de INV-01. Los datos salen de la API (endpoints de solo lectura, sin datos personales) por una de dos rutas:

| Ruta | Cómo | Cuándo usarla |
|---|---|---|
| **A. Google Sheets (Apps Script)** | La API → Apps Script cada hora → hoja de Google → Power BI | La recomendada: trae el historial por hora de cada indicador. Montaje en [`appsscript/README.md`](../appsscript/README.md) |
| **B. Directo a la API** | Power BI → `https://<dominio>/api/reporte/...` con `X-Reporte-Token` | Respaldo si no se usa Google, o para revisar al instante |

## Tablas

| Tabla | Ruta A (hoja) | Ruta B (endpoint) |
|---|---|---|
| `solicitudes` | `solicitudes` | `/api/reporte/solicitudes` |
| `indicadores` | `indicadores` | `/api/reporte/indicadores` |
| `referencias` | `referencias` | `/api/reporte/referencias` |
| `campanas` | `campanas` | `/api/reporte/campanas` |
| `historial_indicadores` | `historial_indicadores` | (solo en la ruta A) |

Columnas de `solicitudes`: `codigo`, `fecha`, `hora_llegada`, `hora_respuesta`, `minutos_respuesta`, `respuesta_automatica`, `canal`, `tipo_cliente`, `codigo_campana`, `sku`, `categoria`, `cantidad`, `precio_unitario`, `total`, `estado`, `resultado`, `motivo`, `ganada`, `cerrada`, `urgencia`, `version_recordatorio`, `segmento`, `cliente_id`, `marca`, `linea`, `anio`, `hora_cierre`, `minutos_cierre`, `recordatorios`, `con_recordatorio`.

## Ruta A · Conectar a la hoja de Google

### Con la aplicación web (CSV)

1. Power BI Desktop → **Obtener datos → Consulta en blanco → Editor avanzado**. Pegar esto y llamar la consulta `LeerHoja`:

```
let
    Base = "https://script.google.com/macros/s/<ID>/exec",
    Clave = "<CLAVE_PUBLICACION>",
    LeerHoja = (hoja as text) as table =>
        let
            Contenido = Web.Contents(Base, [Query = [hoja = hoja, clave = Clave]]),
            Csv = Csv.Document(Contenido, [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
            Encabezados = Table.PromoteHeaders(Csv, [PromoteAllScalars = true]),
            SinVacios = Table.TransformColumns(Encabezados, {}, each if _ = "" then null else _)
        in
            SinVacios
in
    LeerHoja
```

2. Una consulta en blanco por tabla. `solicitudes`:

```
let
    Fuente = LeerHoja("solicitudes"),
    Tipos = Table.TransformColumnTypes(Fuente, {
        {"fecha", type date}, {"hora_llegada", type datetime}, {"hora_respuesta", type datetime}, {"hora_cierre", type datetime},
        {"minutos_respuesta", type number}, {"minutos_cierre", type number},
        {"respuesta_automatica", type logical}, {"ganada", type logical}, {"cerrada", type logical}, {"con_recordatorio", type logical},
        {"cantidad", Int64.Type}, {"precio_unitario", Int64.Type}, {"total", Int64.Type}, {"recordatorios", Int64.Type}, {"anio", Int64.Type}
    }, "en-US")
in
    Tipos
```

`referencias`, `campanas`, `indicadores` e `historial_indicadores` igual, con `LeerHoja("referencias")`, etc., y sus tipos: números enteros en existencias, inversión y visitas; `valor`, `linea_base` como número decimal; `fecha_corte` como fecha y hora. El `"en-US"` del final es a propósito: el CSV usa punto decimal y fechas ISO, así que se lee igual en un Power BI en español.

3. Si Power BI pregunta por el acceso: **Anónimo** (la clave ya va en la dirección).

### Sin publicar nada (conector Google Sheets)

**Obtener datos → Google Sheets**, pegar la dirección de la hoja e iniciar sesión con la cuenta de Google que tiene acceso. Se eligen las cinco hojas y se aplican los mismos tipos. Es la opción más cerrada: nadie sin acceso a la hoja puede leer los datos.

## Ruta B · Directo a la API

1. Power BI Desktop → **Obtener datos → Web → Avanzado**.
2. Dirección: `https://<dominio-de-railway>/api/reporte/solicitudes`.
3. Encabezado de solicitud HTTP: `X-Reporte-Token` = el token de Railway.
4. Acceso **anónimo** → **A tabla** → expandir las columnas. Repetir con `indicadores`, `referencias` y `campanas`.

```
let
    Fuente = Json.Document(Web.Contents(
        "https://<dominio-de-railway>/api/reporte/solicitudes",
        [Headers = [#"X-Reporte-Token" = "<token>"]]
    )),
    Tabla = Table.FromRecords(Fuente)
in
    Tabla
```

## Modelo

- `referencias[sku]` 1 → * `solicitudes[sku]`
- `campanas[codigo_campana]` 1 → * `solicitudes[codigo_campana]`
- `indicadores` e `historial_indicadores` van sueltas: son de consulta y para la tendencia.

## Medidas DAX

```
-- 1. Tiempo de respuesta (línea base 4 h = 240 min; meta: menor)
Mediana de respuesta (min) = MEDIAN ( solicitudes[minutos_respuesta] )
Línea base respuesta (min) = 240
Mejora en respuesta = 1 - DIVIDE ( [Mediana de respuesta (min)], [Línea base respuesta (min)] )

-- 2. Respuestas automáticas (línea base 0 %)
Respuestas automáticas = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[respuesta_automatica] = TRUE () ), COUNTROWS ( solicitudes ) )

-- 3. Tasa de cierre (línea base 45,8 %; meta: igual o mayor)
Tasa de cierre = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[ganada] = TRUE () ), CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[cerrada] = TRUE () ) )
Línea base cierre = 0.458
Cumple cierre = IF ( [Tasa de cierre] >= [Línea base cierre], "Cumple", "Por debajo" )

-- 4. Cotizaciones con canal (meta 100 %)
Cotizaciones con canal = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), NOT ISBLANK ( solicitudes[canal] ) ), COUNTROWS ( solicitudes ) )

-- 5. Recuperadas tras recordatorio
Recuperadas tras recordatorio =
DIVIDE (
    CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[con_recordatorio] = TRUE (), solicitudes[ganada] = TRUE () ),
    CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[con_recordatorio] = TRUE () )
)

-- 6. Venta cruzada: clientes con compras de 2 o más referencias sobre clientes con alguna compra
Venta cruzada =
VAR Compradores = CALCULATETABLE ( VALUES ( solicitudes[cliente_id] ), solicitudes[ganada] = TRUE () )
VAR ConDosOMas = FILTER ( Compradores, CALCULATE ( DISTINCTCOUNT ( solicitudes[sku] ), solicitudes[ganada] = TRUE () ) > 1 )
RETURN DIVIDE ( COUNTROWS ( ConDosOMas ), COUNTROWS ( Compradores ) )

-- 7. Conversión por segmento: [Tasa de cierre] con solicitudes[tipo_cliente] en el eje

-- 8. ROAS por campaña: [ROAS] con campanas[codigo_campana] en el eje
Ventas ganadas = CALCULATE ( SUM ( solicitudes[total] ), solicitudes[ganada] = TRUE () )
ROAS = DIVIDE ( [Ventas ganadas], SUM ( campanas[inversion_cop] ) )
Conversión de visitas = DIVIDE ( COUNTROWS ( solicitudes ), SUM ( campanas[visitas] ) )

-- 9. Conversión por versión A/B: [Tasa de cierre] con solicitudes[version_recordatorio] en el eje

-- Inventario de INV-01: registrado frente a físico
Stock registrado = SUM ( referencias[stock_registrado] )
Stock físico = SUM ( referencias[existencias] )
Diferencia de inventario = [Stock físico] - [Stock registrado]
Referencias por pedir = CALCULATE ( COUNTROWS ( referencias ), referencias[pedir] = TRUE () )
```

Para cuadrar: cada medida debe dar lo mismo que la columna `valor` de la tabla `indicadores` (la calcula la API con la misma regla).

## Páginas sugeridas

1. **Resumen**: 9 tarjetas, una por indicador, con su línea base debajo; la mediana de respuesta en grande.
2. **Tendencia**: línea de `historial_indicadores[valor]` por `fecha_corte`, con un filtro por indicador (ruta A).
3. **Cierre**: tasa de cierre por `tipo_cliente`, por `canal` y por `motivo` de pérdida.
4. **Campañas**: ROAS y embudo visitas → solicitudes → ganadas por `codigo_campana`.
5. **Inventario**: stock registrado frente a físico por referencia, y las que hay que pedir.

## Líneas base

| # | Indicador | Línea base | Meta |
|---|---|---|---|
| 1 | Tiempo de respuesta (mediana) | 4 h (240 min) | Menor |
| 2 | Respuestas automáticas | 0 % | La define la mesa |
| 3 | Tasa de cierre | 45,8 % | Igual o mayor |
| 4 | Cotizaciones con canal | Histórico (COT-01) | 100 % |
| 5 | Recuperadas tras recordatorio | Sin registro | La define E-Commerce |
| 6 | Venta cruzada | Sin registro | La define E-Commerce |
| 7 | Conversión por segmento | Histórico (COT-01) | La define la mesa |
| 8 | ROAS por campaña | Expediente | La define Marketing |
| 9 | Conversión por versión A/B del recordatorio | Solo en el alto | Gana la que convierte mejor |

El ROAS necesita la inversión de Marketing: se registra en el CRM (sección Campañas) o en `datos/campanas.csv` (columnas `codigo,nombre,inversion_cop`). Los indicadores 5 y 9 se llenan cuando el seguimiento y su A/B estén activos.

El `.pbix` va en `docs/`, como pide la tabla de entrega del README.
