"""Panel de campañas de Marketing: embudo, costo por venta, ROAS, escenario y alerta.

- Ingresos de una campaña: total de sus cotizaciones ganadas.
- ROAS = ingresos / inversión. Costo por venta = inversión / ventas ganadas.
- Margen por venta: lo que dejó en promedio cada venta ganada de la campaña (total menos
  costo). Es lo máximo que se puede pagar por conseguir una venta sin perder plata: si el
  costo por venta lo supera, la campaña pierde.
- Escenario de recorte: quita el 20 % de la inversión total empezando por las campañas con
  peor ROAS y supone que las ventas de cada campaña bajan en la misma proporción que su
  inversión. Es un supuesto simple y explícito para que Marketing decida qué pausar.
- Alerta: cuando una campaña con inversión y al menos una cotización cerrada queda por
  debajo del umbral de ROAS, se avisa una sola vez; si se recupera, se puede volver a avisar.
"""

import sqlite3
from collections import defaultdict
from datetime import date
from decimal import Decimal

from . import db, precios

RECORTE = Decimal("0.20")
ESTADO_BAJO = "bajo"


def _umbral(parametros: dict[str, str]) -> Decimal:
    return Decimal(parametros["umbral_roas"])


def costo_maximo_referencia(con: sqlite3.Connection, regla: precios.Regla) -> dict[str, int]:
    """Margen promedio por unidad vendida con los precios de lista de hoy, ponderado por lo
    vendido de julio a septiembre (INV-01). Sirve de guía antes de que haya ventas reales."""
    salida = {}
    for tipo in ("Taller", "Particular"):
        unidades = margen = 0
        for r in con.execute("SELECT costo_promedio_cop, unidades_vendidas_jul_sep FROM referencias"):
            precio = precios.precio_unitario(r["costo_promedio_cop"], tipo, regla, Decimal(0), date.min)
            unidades += r["unidades_vendidas_jul_sep"]
            margen += (precio - r["costo_promedio_cop"]) * r["unidades_vendidas_jul_sep"]
        salida[tipo] = round(margen / unidades) if unidades else 0
    return salida


def calcular(con: sqlite3.Connection) -> list[dict]:
    parametros = db.leer_parametros(con)
    umbral = _umbral(parametros)
    registradas = {f["codigo"]: dict(f) for f in con.execute("SELECT * FROM campanas")}
    visitas = {f["codigo"]: f["v"] for f in con.execute("SELECT codigo, SUM(visitas) AS v FROM visitas_campana GROUP BY codigo")}
    datos: dict[str, dict] = defaultdict(lambda: {"solicitudes": 0, "respondidas": 0, "ganadas": 0, "cerradas": 0, "ingresos": 0, "margen": 0})
    for f in con.execute(
        """SELECT s.codigo_campana AS codigo, s.hora_respuesta, s.resultado, s.total, s.cantidad, r.costo_promedio_cop
           FROM solicitudes s JOIN referencias r ON r.sku = s.sku WHERE s.codigo_campana IS NOT NULL"""
    ):
        d = datos[f["codigo"]]
        d["solicitudes"] += 1
        d["respondidas"] += f["hora_respuesta"] is not None
        if f["resultado"] in ("ganada", "perdida"):
            d["cerradas"] += 1
        if f["resultado"] == "ganada":
            d["ganadas"] += 1
            d["ingresos"] += f["total"] or 0
            d["margen"] += (f["total"] or 0) - f["costo_promedio_cop"] * f["cantidad"]

    salida = []
    for codigo in sorted(set(registradas) | set(datos) | set(visitas)):
        d = datos[codigo]
        campana = registradas.get(codigo)
        inversion = campana["inversion_cop"] if campana else None
        ganadas = d["ganadas"]
        roas = round(d["ingresos"] / inversion, 2) if inversion else None
        costo_por_venta = round(inversion / ganadas) if inversion and ganadas else None
        margen_por_venta = round(d["margen"] / ganadas) if ganadas else None
        if campana is None:
            estado = "sin registrar"
        elif ganadas == 0:
            estado = "sin ventas"
        elif costo_por_venta is not None and costo_por_venta > margen_por_venta:
            estado = "pierde"
        else:
            estado = "rentable"
        salida.append({
            "codigo": codigo,
            "nombre": campana["nombre"] if campana else "",
            "registrada": campana is not None,
            "inversion_cop": inversion,
            "visitas": visitas.get(codigo, 0),
            **{k: d[k] for k in ("solicitudes", "respondidas", "ganadas", "cerradas", "ingresos")},
            "roas": roas,
            "costo_por_venta": costo_por_venta,
            "margen_por_venta": margen_por_venta,
            "estado": estado,
            "bajo_umbral": bool(inversion and d["cerradas"] and roas is not None and roas < umbral),
            "alerta_roas": campana["alerta_roas"] if campana else None,
        })
    return salida


def escenario_recorte(campanas: list[dict], recorte: Decimal = RECORTE) -> dict:
    con_inversion = [c for c in campanas if c["inversion_cop"]]
    total = sum(c["inversion_cop"] for c in con_inversion)
    por_recortar = Decimal(total) * recorte
    filas = []
    # Primero las de peor ROAS; una campaña sin ventas cuenta como ROAS 0.
    for c in sorted(con_inversion, key=lambda c: (c["roas"] or 0, c["codigo"])):
        quitar = min(Decimal(c["inversion_cop"]), por_recortar)
        por_recortar -= quitar
        nueva = Decimal(c["inversion_cop"]) - quitar
        ventas = Decimal(c["ingresos"]) * nueva / c["inversion_cop"]
        filas.append({
            "codigo": c["codigo"],
            "inversion_actual": c["inversion_cop"],
            "inversion_nueva": round(nueva),
            "ingresos_actuales": c["ingresos"],
            "ingresos_estimados": round(ventas),
        })
    ingresos = sum(f["ingresos_actuales"] for f in filas)
    estimados = sum(f["ingresos_estimados"] for f in filas)
    nueva_total = sum(f["inversion_nueva"] for f in filas)
    return {
        "recorte": str(recorte),
        "inversion_actual": total,
        "inversion_nueva": nueva_total,
        "ingresos_actuales": ingresos,
        "ingresos_estimados": estimados,
        "roas_actual": round(ingresos / total, 2) if total else None,
        "roas_estimado": round(estimados / nueva_total, 2) if nueva_total else None,
        "campanas": filas,
    }


def revisar_alertas(con: sqlite3.Connection) -> list[dict]:
    """Marca las campañas que cruzaron el umbral y devuelve las que hay que avisar.

    Debe llamarse dentro de una transacción; el aviso a Make sale después de guardar."""
    por_avisar = []
    umbral = _umbral(db.leer_parametros(con))
    for c in calcular(con):
        if not c["registrada"]:
            continue
        if c["bajo_umbral"] and c["alerta_roas"] != ESTADO_BAJO:
            con.execute("UPDATE campanas SET alerta_roas = ? WHERE codigo = ?", (ESTADO_BAJO, c["codigo"]))
            db.auditar(con, "API", "alerta de ROAS", "campanas", c["codigo"], f"ROAS {c['roas']} < {umbral}")
            por_avisar.append(c | {"umbral": str(umbral)})
        elif not c["bajo_umbral"] and c["alerta_roas"] == ESTADO_BAJO:
            con.execute("UPDATE campanas SET alerta_roas = 'ok' WHERE codigo = ?", (c["codigo"],))
    return por_avisar
