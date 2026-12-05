"""Avisos a Make por webhook. Las direcciones viven en variables de entorno, nunca en el navegador."""

import httpx

from . import config, correos, db

TIEMPO_LIMITE_S = 8


def avisar(variable: str, carga: dict) -> str:
    url = config.valor(variable)
    if not url:
        return "sin_configurar"
    try:
        respuesta = httpx.post(url, json=carga, timeout=TIEMPO_LIMITE_S)
        respuesta.raise_for_status()
        return "enviado"
    except httpx.HTTPError as error:
        config.log.warning("Make no recibió el aviso %s: %s", carga.get("evento"), type(error).__name__)
        return "fallido"


def carga_solicitud(fila, evento: str) -> dict:
    """Solo lo que el correo necesita: primer nombre, correo de contacto y la cotización.

    Incluye el correo ya armado (destinatario, asunto, html); Make solo lo entrega.
    """
    return correos.componer(fila, evento) | {
        "evento": evento,
        "codigo": fila["codigo"],
        "primer_nombre": fila["cliente"].split()[0],
        "correo": fila["correo"],
        "tipo_cliente": fila["tipo_cliente"],
        "canal": fila["canal"],
        "codigo_campana": fila["codigo_campana"],
        "sku": fila["sku"],
        "producto": fila["producto"],
        "cantidad": fila["cantidad"],
        "precio_unitario": fila["precio_unitario"],
        "total": fila["total"],
        "vigencia_hasta": fila["vigencia_hasta"],
        "estado": fila["estado"],
        "borrador_final": fila["borrador_final"],
        "urgencia": fila["urgencia"],
    }


def avisar_solicitud(id_solicitud: int, evento: str, variable: str = "MAKE_WEBHOOK_COTIZACIONES") -> None:
    """Corre después de responder al navegador: el aviso no frena la pantalla."""
    conexion = db.conectar()
    try:
        fila = conexion.execute(
            """SELECT s.*, r.producto, r.existencias FROM solicitudes s JOIN referencias r ON r.sku = s.sku
               WHERE s.id = ?""",
            (id_solicitud,),
        ).fetchone()
        if fila is None:
            return
        estado = avisar(variable, carga_solicitud(fila, evento))
        with conexion:
            conexion.execute("UPDATE solicitudes SET aviso_make = ? WHERE id = ?", (f"{evento}:{estado}", id_solicitud))
    finally:
        conexion.close()


def avisar_roas_bajo(campanas: list[dict], variable: str = "MAKE_WEBHOOK_COTIZACIONES") -> None:
    """Alerta de Marketing por el mismo escenario: va por la ruta del aviso interno."""
    for campana in campanas:
        carga = correos.componer_alerta_roas(campana) | {
            "evento": "roas_bajo",
            "codigo_campana": campana["codigo"],
            "roas": campana["roas"],
            "umbral": campana["umbral"],
        }
        avisar(variable, carga)
