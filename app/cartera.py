"""Cartera RFM: recencia, frecuencia y valor de cada cliente según sus compras ganadas.

Tres segmentos, con cortes que define E-Commerce en Parámetros:
- Recurrente: tiene al menos `rfm_compras_recurrente` compras y la última fue hace
  `rfm_dias_activo` días o menos (el taller que vuelve).
- Dormido: su última compra fue hace más de `rfm_dias_activo` días.
- Una compra: el resto de clientes con compras (el particular típico).
Quien aún no compra es un prospecto: no entra a la cartera ni recibe descuento de segmento.
El cliente se identifica por su correo; la cartera solo la ve gerencia.
"""

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

SEGMENTOS = ("Recurrente", "Una compra", "Dormido")


@dataclass(frozen=True)
class Cortes:
    dias_activo: int
    compras_recurrente: int
    descuentos: dict[str, Decimal]

    @classmethod
    def desde_parametros(cls, parametros: dict[str, str]) -> "Cortes":
        cortes = cls(
            dias_activo=int(parametros["rfm_dias_activo"]),
            compras_recurrente=int(parametros["rfm_compras_recurrente"]),
            descuentos={
                "Recurrente": Decimal(parametros["descuento_recurrente"]),
                "Dormido": Decimal(parametros["descuento_dormido"]),
                "Una compra": Decimal(0),
            },
        )
        if cortes.dias_activo < 1 or cortes.compras_recurrente < 2:
            raise ValueError("Cortes de la cartera fuera de rango.")
        if any(not (0 <= d < 1) for d in cortes.descuentos.values()):
            raise ValueError("Los descuentos van entre 0 y 1.")
        return cortes


def segmento(compras: int, dias_desde_ultima: int, cortes: Cortes) -> str | None:
    if compras == 0:
        return None
    if dias_desde_ultima > cortes.dias_activo:
        return "Dormido"
    if compras >= cortes.compras_recurrente:
        return "Recurrente"
    return "Una compra"


def _dia(iso: str) -> date:
    return datetime.fromisoformat(iso).date()


def _compras(con: sqlite3.Connection, correo: str | None = None) -> dict[str, list[sqlite3.Row]]:
    consulta = """SELECT lower(correo) AS correo, cliente, tipo_cliente, total,
                         COALESCE(hora_cierre, hora_llegada) AS fecha
                  FROM solicitudes WHERE resultado = 'ganada'"""
    argumentos: tuple = ()
    if correo is not None:
        consulta += " AND lower(correo) = ?"
        argumentos = (correo.lower(),)
    por_cliente: dict[str, list] = defaultdict(list)
    for fila in con.execute(consulta + " ORDER BY fecha", argumentos):
        por_cliente[fila["correo"]].append(fila)
    return por_cliente


def segmento_de(con: sqlite3.Connection, correo: str, hoy: date, cortes: Cortes) -> str | None:
    """Segmento del cliente en el momento de cotizar: lo usa la regla de precio."""
    compras = _compras(con, correo).get(correo.lower(), [])
    if not compras:
        return None
    return segmento(len(compras), (hoy - _dia(compras[-1]["fecha"])).days, cortes)


def calcular(con: sqlite3.Connection, hoy: date, cortes: Cortes) -> dict:
    clientes = []
    for correo, compras in _compras(con).items():
        fechas = [_dia(c["fecha"]) for c in compras]
        valor = sum(c["total"] or 0 for c in compras)
        recencia = (hoy - fechas[-1]).days
        proxima = None
        if len(fechas) >= 2:
            intervalo = (fechas[-1] - fechas[0]).days / (len(fechas) - 1)
            if intervalo >= 1:  # compras del mismo día no dicen cada cuánto vuelve
                proxima = (fechas[-1] + timedelta(days=round(intervalo))).isoformat()
        seg = segmento(len(compras), recencia, cortes)
        clientes.append({
            "cliente": compras[-1]["cliente"],
            "correo": correo,
            "tipo_cliente": compras[-1]["tipo_cliente"],
            "compras": len(compras),
            "valor": valor,
            "ticket": round(valor / len(compras)),
            "ultima_compra": fechas[-1].isoformat(),
            "dias_desde_ultima": recencia,
            "proxima_recompra": proxima,
            "segmento": seg,
            "descuento": str(cortes.descuentos[seg]),
        })
    clientes.sort(key=lambda c: (-c["valor"], c["dias_desde_ultima"]))

    resumen = []
    for seg in SEGMENTOS:
        grupo = [c for c in clientes if c["segmento"] == seg]
        compras = sum(c["compras"] for c in grupo)
        valor = sum(c["valor"] for c in grupo)
        resumen.append({
            "segmento": seg,
            "clientes": len(grupo),
            "compras": compras,
            "valor": valor,
            "ticket": round(valor / compras) if compras else None,
            "descuento": str(cortes.descuentos[seg]),
        })
    prospectos = con.execute(
        """SELECT COUNT(DISTINCT lower(correo)) FROM solicitudes WHERE lower(correo) NOT IN
           (SELECT lower(correo) FROM solicitudes WHERE resultado = 'ganada')"""
    ).fetchone()[0]
    return {
        "cortes": {"dias_activo": cortes.dias_activo, "compras_recurrente": cortes.compras_recurrente},
        "resumen": resumen,
        "prospectos": prospectos,
        "clientes": clientes,
    }
