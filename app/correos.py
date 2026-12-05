"""Contenido de los correos que Make entrega.

Las plantillas viven en `correos/` para que el equipo de contenidos las edite sin tocar
Python; el asunto es el <title> de cada plantilla. Make solo elige el destinatario y
envía: así el texto queda versionado en el repositorio y probado.

Todo valor que viene de una persona (nombre, comentario, borrador) se escapa antes de
entrar al HTML.
"""

import html
import re
from datetime import date
from string import Template

from . import config

CARPETA = config.RAIZ / "correos"
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre")

# Evento de la API -> (plantilla, destinatario). El escenario de Make enruta por destinatario.
PLANTILLAS = {
    "respuesta_automatica": ("cotizacion.html", "cliente"),
    "confirmada": ("cotizacion_confirmada.html", "cliente"),
    "sin_existencias": ("aviso_asesor.html", "asesor"),
}


def pesos(valor: int | None) -> str:
    return "Por confirmar" if valor is None else "$ " + f"{valor:,}".replace(",", ".")


def fecha_larga(iso: str | None) -> str:
    if not iso:
        return "Por confirmar"
    dia = date.fromisoformat(iso[:10])
    return f"{dia.day} de {MESES[dia.month - 1]} de {dia.year}"


def url_publica() -> str:
    explicita = config.valor("URL_PUBLICA").rstrip("/")
    if explicita:
        return explicita
    dominio = config.valor("RAILWAY_PUBLIC_DOMAIN")
    if dominio:
        return f"https://{dominio}"
    return f"http://127.0.0.1:{config.valor('PORT', '8000')}"


def _texto(valor) -> str:
    return html.escape("" if valor is None else str(valor))


def _parrafos(texto: str | None) -> str:
    return "<br>".join(_texto(linea) for linea in (texto or "").splitlines())


def componer(fila, evento: str) -> dict:
    """Asunto, cuerpo y destinatario del correo de un evento; vacío si el evento no lleva correo."""
    if evento not in PLANTILLAS:
        return {}
    archivo, destinatario = PLANTILLAS[evento]
    valores = {
        "primer_nombre": _texto(fila["cliente"].split()[0]),
        "codigo": _texto(fila["codigo"]),
        "producto": _texto(fila["producto"]),
        "sku": _texto(fila["sku"]),
        "cantidad": _texto(fila["cantidad"]),
        "existencias": _texto(fila["existencias"]),
        "precio_unitario": pesos(fila["precio_unitario"]),
        "total": pesos(fila["total"]),
        "vigencia": fecha_larga(fila["vigencia_hasta"]),
        "mensaje": _parrafos(fila["borrador_final"]),
        "tipo_cliente": _texto(fila["tipo_cliente"]),
        "canal": _texto(fila["canal"]),
        "urgencia": _texto(fila["urgencia"] or "sin clasificar"),
        "motivo_urgencia": _texto(fila["motivo_urgencia"] or ""),
        "comentario": _parrafos(fila["comentario"]) or "Sin comentario",
        "enlace_crm": _texto(f"{url_publica()}/crm.html#cotizaciones/{fila['codigo']}"),
    }
    plantilla = (CARPETA / archivo).read_text(encoding="utf-8")
    cuerpo = Template(plantilla).substitute(valores)
    asunto = re.search(r"<title>(.*?)</title>", cuerpo, re.S).group(1).strip()
    return {"destinatario": destinatario, "asunto": html.unescape(asunto), "html": cuerpo}


def componer_alerta_roas(campana: dict) -> dict:
    """Aviso interno a gerencia cuando una campaña queda por debajo del umbral de ROAS.

    Solo lleva cifras de la campaña: ningún dato de clientes."""
    valores = {
        "codigo": _texto(campana["codigo"]),
        "nombre": _texto(campana["nombre"] or campana["codigo"]),
        "roas": _texto(campana["roas"]),
        "umbral": _texto(campana["umbral"]),
        "inversion": pesos(campana["inversion_cop"]),
        "ingresos": pesos(campana["ingresos"]),
        "ganadas": _texto(campana["ganadas"]),
        "cerradas": _texto(campana["cerradas"]),
        "enlace_crm": _texto(f"{url_publica()}/crm.html#campanas"),
    }
    cuerpo = Template((CARPETA / "alerta_roas.html").read_text(encoding="utf-8")).substitute(valores)
    asunto = re.search(r"<title>(.*?)</title>", cuerpo, re.S).group(1).strip()
    return {"destinatario": "asesor", "asunto": html.unescape(asunto), "html": cuerpo}
