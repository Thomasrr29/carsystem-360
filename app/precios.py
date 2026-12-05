"""Regla de precio. La API es la única que calcula precios; la IA nunca los fija.

precio = costo × (1 + margen del tipo de cliente) × (1 − descuento),
redondeado hacia arriba a centenas y nunca por debajo de costo × (1 + margen mínimo).

El descuento es el mayor entre la oferta vigente de la referencia y el del segmento del
cliente (cartera RFM): no se suman, para que dos reglas no se coman el margen entre las dos.
Se calcula con Decimal para que el redondeo no dependa del punto flotante.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

PASO_REDONDEO = 100


@dataclass(frozen=True)
class Regla:
    margen_particular: Decimal
    margen_taller: Decimal
    margen_minimo: Decimal
    oferta_hasta: date | None

    @classmethod
    def desde_parametros(cls, parametros: dict[str, str]) -> "Regla":
        oferta = parametros.get("oferta_hasta", "").strip()
        return cls(
            margen_particular=Decimal(parametros["margen_particular"]),
            margen_taller=Decimal(parametros["margen_taller"]),
            margen_minimo=Decimal(parametros["margen_minimo"]),
            oferta_hasta=date.fromisoformat(oferta) if oferta else None,
        )


def redondear_arriba(valor: Decimal, paso: int = PASO_REDONDEO) -> int:
    pesos = int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -(-pesos // paso) * paso


def oferta_vigente(regla: Regla, hoy: date) -> bool:
    return regla.oferta_hasta is not None and hoy <= regla.oferta_hasta


def precio_minimo(costo: int, regla: Regla) -> int:
    return redondear_arriba(Decimal(costo) * (1 + regla.margen_minimo))


def precio_unitario(
    costo: int,
    tipo_cliente: str,
    regla: Regla,
    descuento_oferta: Decimal,
    hoy: date,
    descuento_segmento: Decimal = Decimal(0),
) -> int:
    margen = regla.margen_taller if tipo_cliente == "Taller" else regla.margen_particular
    oferta = descuento_oferta if oferta_vigente(regla, hoy) else Decimal(0)
    descuento = max(oferta, descuento_segmento)
    propuesto = redondear_arriba(Decimal(costo) * (1 + margen) * (1 - descuento))
    return max(propuesto, precio_minimo(costo, regla))
