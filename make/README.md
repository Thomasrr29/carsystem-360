# Escenarios de Make

Make es el cartero: la API decide qué correo sale, lo arma con las plantillas de `correos/` y se lo entrega a un webhook. Make solo elige a quién va y lo envía.

## Carsystem 360 · Cotizaciones

```
Webhook ──► Router ──► [destinatario = cliente] ──► Outlook al cliente (Microsoft 365 Email)
                   └─► [destinatario = asesor]  ──► Correo al asesor (miembro del equipo de Make)
```

| Evento de la API | Cuándo pasa | Destinatario | Plantilla |
|---|---|---|---|
| `respuesta_automatica` | La solicitud tiene existencias: precio, total y vigencia en segundos | cliente | `correos/cotizacion.html` |
| `sin_existencias` | No hay existencias; la IA ya propuso urgencia y borrador | asesor | `correos/aviso_asesor.html` |
| `confirmada` | El asesor revisó y confirmó el borrador | cliente | `correos/cotizacion_confirmada.html` |

Lo que llega al webhook (además de los campos de la cotización): `destinatario`, `correo`, `asunto` y `html`. Todo lo que escribe una persona (nombre, comentario, borrador) llega escapado, así que no se cuela como HTML.

El aviso al asesor no lleva el correo ni el apellido del cliente: solo el pedido, la urgencia y el enlace al detalle en el CRM.

## Montarlo en otra cuenta

1. Crear un webhook personalizado y copiar su dirección en la variable `MAKE_WEBHOOK_COTIZACIONES` (en `.env` o en Railway). La dirección es un secreto: quien la tenga puede pedir correos.
2. Crear la conexión de correo desde el módulo **Microsoft 365 Email → Send an Email** e iniciar sesión con la cuenta Outlook del equipo en la ventana de Microsoft. En Make no se escribe ninguna contraseña. No sirve una conexión con usuario y contraseña: Microsoft ya no deja que apps externas entren así a cuentas Outlook personales. Tampoco Gmail por OAuth, porque para cuentas @gmail.com vence a los 7 días.
3. Importar `cotizaciones.blueprint.json` y elegir el webhook, la conexión de Microsoft y el miembro del equipo que recibe los avisos (los valores `ELEGIR_..._AL_IMPORTAR`).
4. Activar el escenario.

## Costo

Cada correo gasta 2 créditos (webhook y envío). El plan gratis trae 1.000 al mes, unos 500 correos, y permite 2 escenarios activos: este y el de seguimiento.

## Cómo saber si salió

La API guarda en cada solicitud `aviso_make` = `evento:estado`. `enviado` quiere decir que Make recibió el aviso; si el correo falló después, se ve en el historial del escenario en Make.
