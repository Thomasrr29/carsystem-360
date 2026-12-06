# Sincronización con Google Sheets (Apps Script)

El script lee el reporte de la API cada hora y lo deja en una hoja de Google. Power BI lee esa hoja. Así:

- **Hay historial.** La API calcula los indicadores en el momento; la hoja `historial_indicadores` guarda una foto por hora y el tablero puede mostrar cómo baja el tiempo de respuesta día a día.
- **Gerencia ve los datos sin entrar al CRM**, en una hoja que se puede compartir solo con quien la necesite.
- **El token nunca sale de Google**: vive en las propiedades del script y viaja solo por HTTPS.

```
API (Railway) ──/api/reporte/todo──► Apps Script (cada hora) ──► Google Sheets ──CSV──► Power BI
                X-Reporte-Token                                   5 hojas + registro
```

El reporte no trae datos personales: ni nombre, ni correo, ni comentario, ni borrador. Para contar la venta cruzada, cada cliente llega como `cliente_id`, un código firmado con `SESSION_SECRET` del que no se puede sacar el correo.

## Hojas que escribe

| Hoja | Una fila por | Para qué |
|---|---|---|
| `solicitudes` | solicitud | Indicadores 1 a 7 y 9: tiempos, automáticas, cierre, canal, recordatorios, segmento, versión A/B |
| `indicadores` | indicador (y segmento) | Los 9 ya calculados por la API, con línea base y meta: sirven para cuadrar las medidas DAX |
| `referencias` | referencia de INV-01 | Existencias, stock registrado y su diferencia, punto de reorden |
| `campanas` | código de campaña | Inversión y visitas: el ROAS (indicador 8) y el embudo |
| `historial_indicadores` | indicador por hora | La tendencia de cada indicador |
| `sincronizacion` | corrida | Hora, resultado y filas; las últimas 500 |

Si la API no responde, el script no borra nada: deja los datos de la última corrida buena y anota el error en `sincronizacion`.

## Montarlo (una vez, unos 10 minutos)

1. **En Railway**: crear la variable `REPORTE_TOKEN` (un texto largo al azar) si aún no existe:
   `python -c "import secrets; print(secrets.token_urlsafe(24))"`
2. **Crear la hoja**: una hoja de cálculo nueva en Google Drive, por ejemplo *Carsystem 360 · Tablero*.
3. **Pegar el script**: en la hoja, *Extensiones → Apps Script*. Reemplazar el contenido de `Código.gs` por el de [`Codigo.gs`](Codigo.gs). En *Configuración del proyecto*, marcar *Mostrar el archivo de manifiesto "appsscript.json"* y pegar el de [`appsscript.json`](appsscript.json).
4. **Propiedades del script** (*Configuración del proyecto → Propiedades del script*):

   | Propiedad | Valor |
   |---|---|
   | `API_URL` | `https://<dominio-de-railway>` (sin barra al final) |
   | `REPORTE_TOKEN` | el mismo valor de Railway |
   | `CLAVE_PUBLICACION` | otro texto largo al azar, distinto del token |

5. **Primera corrida**: elegir la función `sincronizar` y pulsar *Ejecutar*. Google pide permisos la primera vez: leer y escribir hojas y conectarse a un servicio externo. Revisar que aparezcan las hojas y que `sincronizacion` diga `ok`.
6. **Cada hora**: recargar la hoja y usar el menú *Carsystem → Activar sincronización cada hora*.
7. **Publicar el CSV para Power BI**: *Implementar → Nueva implementación → Aplicación web*. Ejecutar como: *Yo*. Quién tiene acceso: *Cualquier usuario*. Copiar la dirección que termina en `/exec`.

Probar en el navegador: `https://script.google.com/macros/s/<ID>/exec?hoja=indicadores&clave=<CLAVE_PUBLICACION>` debe descargar un CSV. Sin la clave responde *Acceso denegado*.

## Seguridad

- El token de la API y la clave del CSV están en las propiedades del script, no en el código ni en el repositorio.
- La aplicación web solo entrega las cinco hojas del reporte y solo con la clave. Como Apps Script no lee encabezados, la clave va en la dirección: no la pegues en chats ni en capturas. Si se filtra, cambia `CLAVE_PUBLICACION` y actualízala en Power BI.
- Para no publicar nada, Power BI Desktop también puede leer la hoja con su conector *Google Sheets*, iniciando sesión con la cuenta de Google. Ver [`powerbi/README.md`](../powerbi/README.md).
- Cuando una corrida programada falla, Google le escribe al dueño del script.
