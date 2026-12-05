"""Atribución y ROAS de las campañas del piloto (Módulo 01 del Frente de Negocio).

- Cada campaña tiene un código (WA-CMP01…) que viaja en el enlace `?c=` y queda en la
  solicitud. Lo que no trae código queda como SIN_ATRIBUCION y no cuenta para ninguna.
- Ventas e ingresos = línea base del piloto (antes del CRM, datos/campanas.csv) + las
  cotizaciones ganadas en el CRM con ese código.
- ROAS = ingresos / inversión. CPA = inversión / ventas (sin decimales, como el informe).
- Alerta: con inversión y al menos una venta o cotización cerrada, si ROAS < umbral_roas
  O CPA > cpa_maximo. Se avisa una vez; si se recupera, se puede volver a avisar.
- Escenario del informe: −20 % de inversión en cada campaña manteniendo las ventas
  (el tiempo de respuesta < 15 min sostiene el cierre). Es el supuesto del documento.
"""

import sqlite3
from collections import defaultdict
from decimal import Decimal

from . import config, db

RECORTE = Decimal("0.20")
ESTADO_BAJO = "bajo"
SIN_ATRIBUCION = "SIN_ATRIBUCION"
ACCION_RECOMENDADA = "Revisar embudo de respuesta o pausar conjunto de anuncios"


def _limites(parametros: dict[str, str]) -> tuple[Decimal, int]:
    return Decimal(parametros["umbral_roas"]), int(parametros["cpa_maximo"])


def roas(ingresos: int, inversion: int) -> float | None:
    return float(round(Decimal(ingresos) / Decimal(inversion), 2)) if inversion else None


def cpa(inversion: int, ventas: int) -> int | None:
    return inversion // ventas if inversion and ventas else None


def fuera_de_umbral(r: float | None, c: int | None, umbral: Decimal, cpa_maximo: int) -> bool:
    return (r is not None and Decimal(str(r)) < umbral) or (c is not None and c > cpa_maximo)


def calcular(con: sqlite3.Connection) -> list[dict]:
    umbral, cpa_maximo = _limites(db.leer_parametros(con))
    registradas = {f["codigo"]: dict(f) for f in con.execute("SELECT * FROM campanas")}
    visitas = {f["codigo"]: f["v"] for f in con.execute("SELECT codigo, SUM(visitas) AS v FROM visitas_campana GROUP BY codigo")}
    datos: dict[str, dict] = defaultdict(lambda: {"solicitudes": 0, "respondidas": 0, "ganadas": 0, "cerradas": 0, "ingresos_crm": 0})
    for f in con.execute(
        "SELECT codigo_campana AS codigo, hora_respuesta, resultado, total FROM solicitudes WHERE codigo_campana IS NOT NULL"
    ):
        d = datos[f["codigo"]]
        d["solicitudes"] += 1
        d["respondidas"] += f["hora_respuesta"] is not None
        if f["resultado"] in ("ganada", "perdida"):
            d["cerradas"] += 1
        if f["resultado"] == "ganada":
            d["ganadas"] += 1
            d["ingresos_crm"] += f["total"] or 0

    salida = []
    for codigo in sorted(set(registradas) | set(datos) | set(visitas)):
        d = datos[codigo]
        campana = registradas.get(codigo)
        inversion = campana["inversion_cop"] if campana else None
        ventas_base = campana["ventas_base"] if campana else 0
        ingresos_base = campana["ingresos_base"] if campana else 0
        ventas = ventas_base + d["ganadas"]
        ingresos = ingresos_base + d["ingresos_crm"]
        r, c = roas(ingresos, inversion or 0), cpa(inversion or 0, ventas)
        con_resultados = bool(inversion) and (ventas > 0 or d["cerradas"] > 0)
        alerta = con_resultados and fuera_de_umbral(r, c, umbral, cpa_maximo)
        if campana is None:
            estado = "sin registrar"
        elif not inversion:
            estado = "sin inversión"
        elif not con_resultados:
            estado = "sin ventas"
        else:
            estado = "bajo umbral" if alerta else "óptimo"
        salida.append({
            "codigo": codigo,
            "nombre": campana["nombre"] if campana else "",
            "canal": campana["canal"] if campana else "",
            "registrada": campana is not None,
            "inversion_cop": inversion,
            "visitas": visitas.get(codigo, 0),
            **{k: d[k] for k in ("solicitudes", "respondidas", "ganadas", "cerradas", "ingresos_crm")},
            "ventas_base": ventas_base,
            "ingresos_base": ingresos_base,
            "ventas": ventas,
            "ingresos": ingresos,
            "roas": r,
            "cpa": c,
            "estado": estado,
            "bajo_umbral": alerta,
            "alerta_roas": campana["alerta_roas"] if campana else None,
        })
    return salida


def escenario_recorte(campanas: list[dict], parametros: dict[str, str], recorte: Decimal = RECORTE) -> dict:
    """Escenario 2 del informe: cada campaña con inversión baja 20 % y conserva sus ventas."""
    umbral, cpa_maximo = _limites(parametros)
    filas = []
    for c in campanas:
        if not c["inversion_cop"]:
            continue
        nueva = int(Decimal(c["inversion_cop"]) * (1 - recorte))
        r, k = roas(c["ingresos"], nueva), cpa(nueva, c["ventas"])
        filas.append({
            "codigo": c["codigo"],
            "nombre": c["nombre"],
            "inversion_actual": c["inversion_cop"],
            "inversion_nueva": nueva,
            "ventas": c["ventas"],
            "ingresos": c["ingresos"],
            "roas_actual": c["roas"],
            "roas_nuevo": r,
            "cpa_actual": c["cpa"],
            "cpa_nuevo": k,
            "estado": "bajo umbral" if c["ventas"] and fuera_de_umbral(r, k, umbral, cpa_maximo) else ("óptimo" if c["ventas"] else "sin ventas"),
        })
    actual = sum(f["inversion_actual"] for f in filas)
    nueva = sum(f["inversion_nueva"] for f in filas)
    ingresos = sum(f["ingresos"] for f in filas)
    return {
        "recorte": str(recorte),
        "inversion_actual": actual,
        "inversion_nueva": nueva,
        "ahorro": actual - nueva,
        "ingresos": ingresos,
        "roas_actual": roas(ingresos, actual),
        "roas_estimado": roas(ingresos, nueva),
        "campanas": filas,
    }


def carga_alerta(campana: dict, parametros: dict[str, str]) -> dict:
    """Carga de la alerta con la forma exacta del Módulo 01 (Rama 2 de Make)."""
    umbral, cpa_maximo = _limites(parametros)
    return {
        "modulo": "marketing_atribucion",
        "evento": "ALERTA_ROAS_UMBRAL",
        "timestamp": config.ahora().isoformat(timespec="seconds"),
        "campana_id": campana["codigo"],
        "metricas": {
            "inversion_cop": campana["inversion_cop"],
            "ingresos_cop": campana["ingresos"],
            "ventas_cerradas": campana["ventas"],
            "cpa_actual_cop": campana["cpa"],
            "cpa_maximo_cop": cpa_maximo,
            "roas_actual": campana["roas"],
            "roas_umbral": float(umbral),
        },
        "estado_alerta": "CRITICO",
        "accion_recomendada": ACCION_RECOMENDADA,
    }


def revisar_alertas(con: sqlite3.Connection) -> list[dict]:
    """Marca las campañas que cruzaron el umbral y devuelve las cargas que hay que avisar.

    Debe llamarse dentro de una transacción; el aviso a Make sale después de guardar."""
    por_avisar = []
    parametros = db.leer_parametros(con)
    for c in calcular(con):
        if not c["registrada"]:
            continue
        if c["bajo_umbral"] and c["alerta_roas"] != ESTADO_BAJO:
            con.execute("UPDATE campanas SET alerta_roas = ? WHERE codigo = ?", (ESTADO_BAJO, c["codigo"]))
            db.auditar(con, "API", "alerta de ROAS", "campanas", c["codigo"], f"ROAS {c['roas']} · CPA {c['cpa']}")
            por_avisar.append(c | {"alerta": carga_alerta(c, parametros)})
        elif not c["bajo_umbral"] and c["alerta_roas"] == ESTADO_BAJO:
            con.execute("UPDATE campanas SET alerta_roas = 'ok' WHERE codigo = ?", (c["codigo"],))
    return por_avisar
