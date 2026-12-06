"""Cartera RFM del frente de E-Commerce: recencia, frecuencia y valor según las compras ganadas.

Tres segmentos operativos, con cortes que E-Commerce cambia en Parámetros:
- Talleres Aliados: taller con `aliado_compras_min` compras o más, o más de `aliado_valor_min`
  en compras, o con crédito aprobado por gerencia (15 o 30 días). 8 % desde 2 unidades.
- Particulares Frecuentes: particular con `frecuente_compras_min` compras o más. 4 % de lealtad.
- Nuevos y una compra: el resto de clientes con compras (en riesgo de fuga). Precio de lista
  y el cupón de la Oferta de Inauguración.
Quien aún no compra es un prospecto: precio de lista y puede usar el cupón; si es un taller
con crédito aprobado, ya es Taller Aliado.
El cliente se identifica por su correo; la cartera solo la ve gerencia.
"""

import csv
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from . import config
from .precios import ALIADOS, FRECUENTES, NUEVOS, Regla, porcentaje

SEGMENTOS = (ALIADOS, FRECUENTES, NUEVOS)
DIAS_CREDITO = (15, 30)


@dataclass(frozen=True)
class Cortes:
    aliado_compras: int
    aliado_valor: int
    frecuente_compras: int

    @classmethod
    def desde_parametros(cls, parametros: dict[str, str]) -> "Cortes":
        cortes = cls(
            aliado_compras=int(parametros["aliado_compras_min"]),
            aliado_valor=int(parametros["aliado_valor_min"]),
            frecuente_compras=int(parametros["frecuente_compras_min"]),
        )
        if cortes.aliado_compras < 2 or cortes.frecuente_compras < 2 or cortes.aliado_valor < 0:
            raise ValueError("Cortes de la cartera fuera de rango.")
        return cortes


def segmento(tipo_cliente: str, compras: int, valor: int, credito: bool, cortes: Cortes) -> str | None:
    if tipo_cliente == "Taller" and (credito or compras >= cortes.aliado_compras or valor > cortes.aliado_valor):
        return ALIADOS
    if compras == 0:
        return None
    if tipo_cliente == "Particular" and compras >= cortes.frecuente_compras:
        return FRECUENTES
    return NUEVOS


def beneficio(seg: str, regla: Regla) -> str:
    if seg == ALIADOS:
        return f"{porcentaje(regla.descuento_aliado)} desde {regla.aliado_min_unidades} unidades · crédito 15/30 días · despacho prioritario"
    if seg == FRECUENTES:
        return f"{porcentaje(regla.descuento_frecuente)} de lealtad · contado"
    return f"Precio de lista · cupón {regla.cupon_codigo} ({porcentaje(regla.cupon_descuento)}) en el primer pedido web"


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


def creditos(con: sqlite3.Connection) -> dict[str, int]:
    return {f["correo"]: f["dias"] for f in con.execute("SELECT correo, dias FROM creditos")}


def segmento_de(con: sqlite3.Connection, correo: str, tipo_cliente: str, cortes: Cortes) -> str | None:
    """Segmento del cliente en el momento de cotizar: lo usa la regla de precio."""
    compras = _compras(con, correo).get(correo.lower(), [])
    credito = con.execute("SELECT 1 FROM creditos WHERE correo = ?", (correo.lower(),)).fetchone() is not None
    tipo = compras[-1]["tipo_cliente"] if compras else tipo_cliente
    return segmento(tipo, len(compras), sum(c["total"] or 0 for c in compras), credito, cortes)


def expediente() -> list[dict]:
    """Cartera del expediente al 30 de septiembre (informe de E-Commerce): la línea base."""
    archivo = config.CARPETA_DATOS / "cartera-expediente.csv"
    if not archivo.exists():
        return []
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        return [f | {"ventas_cop": int(f["ventas_cop"])} for f in csv.DictReader(entrada)]


def calcular(con: sqlite3.Connection, hoy: date, cortes: Cortes, regla: Regla) -> dict:
    credito = creditos(con)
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
        tipo = compras[-1]["tipo_cliente"]
        seg = segmento(tipo, len(compras), valor, correo in credito, cortes)
        clientes.append({
            "cliente": compras[-1]["cliente"],
            "correo": correo,
            "tipo_cliente": tipo,
            "compras": len(compras),
            "valor": valor,
            "ticket": round(valor / len(compras)),
            "ultima_compra": fechas[-1].isoformat(),
            "dias_desde_ultima": recencia,
            "proxima_recompra": proxima,
            "segmento": seg,
            "credito_dias": credito.get(correo),
        })
    # Talleres con crédito aprobado que aún no compran: ya son aliados.
    for correo, dias in credito.items():
        if correo not in {c["correo"] for c in clientes}:
            fila = con.execute(
                "SELECT cliente FROM solicitudes WHERE lower(correo) = ? ORDER BY id DESC LIMIT 1", (correo,)
            ).fetchone()
            clientes.append({
                "cliente": fila["cliente"] if fila else correo, "correo": correo, "tipo_cliente": "Taller",
                "compras": 0, "valor": 0, "ticket": None, "ultima_compra": None, "dias_desde_ultima": None,
                "proxima_recompra": None, "segmento": ALIADOS, "credito_dias": dias,
            })
    clientes.sort(key=lambda c: (-c["valor"], c["dias_desde_ultima"] if c["dias_desde_ultima"] is not None else 10**6))

    total = sum(c["valor"] for c in clientes)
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
            "participacion": round(valor / total, 4) if total else None,
            "ticket": round(valor / compras) if compras else None,
            "beneficio": beneficio(seg, regla),
        })
    prospectos = con.execute(
        """SELECT COUNT(DISTINCT lower(correo)) FROM solicitudes WHERE lower(correo) NOT IN
           (SELECT lower(correo) FROM solicitudes WHERE resultado = 'ganada')
           AND lower(correo) NOT IN (SELECT correo FROM creditos)"""
    ).fetchone()[0]
    return {
        "cortes": {"aliado_compras": cortes.aliado_compras, "aliado_valor": cortes.aliado_valor, "frecuente_compras": cortes.frecuente_compras},
        "resumen": resumen,
        "prospectos": prospectos,
        "clientes": clientes,
        "expediente": expediente(),
    }
