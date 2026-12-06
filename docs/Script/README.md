https://carsystem.up.railway.app

# Tablero en Power BI

Power BI lee la API con el conector **Web**. Hay dos fuentes, y las dos devuelven una lista que se convierte en tabla directo:

| Dirección                   | Qué trae                                                                                                                                                               |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/api/reporte/solicitudes` | Una fila por solicitud, sin datos personales: fecha, minutos de respuesta, si fue automática, canal, segmento, campaña, referencia, total, estado, resultado y motivo |
| `/api/reporte/indicadores` | Los 9 indicadores del reto, ya calculados, con su línea base y su meta (sirve para revisar las medidas)                                                                |

## Conectar

1. En Railway, crear la variable `REPORTE_TOKEN` (un texto largo al azar) y anotarla.
2. Power BI Desktop → **Obtener datos → Web → Avanzado**.
3. Partes de la dirección: `https://<dominio-de-railway>/api/reporte/solicitudes`.
4. Parámetros de encabezado de solicitud HTTP: `X-Reporte-Token` = el token.
5. Acceso **anónimo** (el token ya va en el encabezado) → **A tabla** → expandir las columnas.
6. Repetir con `/api/reporte/indicadores`.

O en el editor avanzado de Power Query:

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

Al darle **Actualizar**, el tablero trae las solicitudes nuevas: así se ve bajar el tiempo de respuesta.

## Medidas DAX (tabla `solicitudes`)

```
Mediana de respuesta (min) = MEDIAN ( solicitudes[minutos_respuesta] )

Respuestas automáticas = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[respuesta_automatica] = TRUE () ), COUNTROWS ( solicitudes ) )

Tasa de cierre = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[ganada] = TRUE () ), CALCULATE ( COUNTROWS ( solicitudes ), solicitudes[cerrada] = TRUE () ) )

Cotizaciones con canal = DIVIDE ( CALCULATE ( COUNTROWS ( solicitudes ), NOT ISBLANK ( solicitudes[canal] ) ), COUNTROWS ( solicitudes ) )

Ventas ganadas = CALCULATE ( SUM ( solicitudes[total] ), solicitudes[ganada] = TRUE () )
```

Conversión por segmento: `Tasa de cierre` con `tipo_cliente` en el eje. Por campaña: `Ventas ganadas` con `codigo_campana`.

## Líneas base

| # | Indicador                                     | Línea base         | Meta                        |
| - | --------------------------------------------- | ------------------- | --------------------------- |
| 1 | Tiempo de respuesta (mediana)                 | 4 h (240 min)       | Menor                       |
| 2 | Respuestas automáticas                       | 0 %                 | La define la mesa           |
| 3 | Tasa de cierre                                | 45,8 %              | Igual o mayor               |
| 4 | Cotizaciones con canal                        | Histórico (COT-01) | 100 %                       |
| 5 | Recuperadas tras recordatorio                 | Sin registro        | La define E-Commerce        |
| 6 | Venta cruzada                                 | Sin registro        | La define E-Commerce        |
| 7 | Conversión por segmento                      | Histórico (COT-01) | La define la mesa           |
| 8 | ROAS por campaña                             | Expediente          | La define Marketing         |
| 9 | Conversión por versión A/B del recordatorio | Solo en el alto     | Gana la que convierte mejor |

El ROAS necesita la inversión de Marketing en `datos/campanas.csv` (columnas `codigo,nombre,inversion_cop`). Los indicadores 5 y 9 se llenan cuando el seguimiento y su A/B estén activos.

Se cambió power BI por Script.google.com

Enlace: [script.google.com/macros/s/AKfycbx_gKNNlMKPVYNQHb4_zB9KhXiOdtvjaJ62gjC1eLx4QTvOTOfnf0MrBRQgl2Z8Ncrf-Q/exec](https://script.google.com/macros/s/AKfycbx_gKNNlMKPVYNQHb4_zB9KhXiOdtvjaJ62gjC1eLx4QTvOTOfnf0MrBRQgl2Z8Ncrf-Q/exec)
