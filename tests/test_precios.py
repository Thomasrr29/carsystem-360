"""Casos de precio que la API debe pasar (reto de E-Commerce: margen mínimo en toda regla y oferta)."""

from datetime import date
from decimal import Decimal

from app.precios import Regla, precio_minimo, precio_unitario

HOY = date(2026, 12, 5)
SIN_OFERTA = Regla(Decimal("0.35"), Decimal("0.25"), Decimal("0.15"), None)
CON_OFERTA = Regla(Decimal("0.35"), Decimal("0.25"), Decimal("0.15"), date(2026, 12, 31))


def test_particular_lleva_su_margen():
    # FR-101: 82.000 × 1,35 = 110.700
    assert precio_unitario(82000, "Particular", SIN_OFERTA, Decimal(0), HOY) == 110700


def test_taller_lleva_su_margen():
    # FR-101: 82.000 × 1,25 = 102.500
    assert precio_unitario(82000, "Taller", SIN_OFERTA, Decimal(0), HOY) == 102500


def test_redondea_hacia_arriba_a_centenas():
    # FR-102: 127.000 × 1,25 = 158.750 → 158.800
    assert precio_unitario(127000, "Taller", SIN_OFERTA, Decimal(0), HOY) == 158800


def test_oferta_vigente_nunca_baja_del_margen_minimo():
    # EL-402 con 30 %: 497.000 × 1,35 × 0,70 = 469.665, menor que el piso 497.000 × 1,15 = 571.550 → 571.600
    precio = precio_unitario(497000, "Particular", CON_OFERTA, Decimal("0.30"), HOY)
    assert precio == precio_minimo(497000, CON_OFERTA) == 571600


def test_oferta_vigente_aplica_si_respeta_el_margen():
    # FR-101 con 10 %: 82.000 × 1,35 × 0,90 = 99.630 → 99.700 (sobre el piso de 94.300)
    assert precio_unitario(82000, "Particular", CON_OFERTA, Decimal("0.10"), HOY) == 99700


def test_oferta_vencida_no_aplica():
    vencida = Regla(Decimal("0.35"), Decimal("0.25"), Decimal("0.15"), date(2026, 12, 4))
    assert precio_unitario(82000, "Particular", vencida, Decimal("0.10"), HOY) == 110700


def test_ningun_precio_del_catalogo_queda_bajo_el_minimo():
    costos = [82000, 127000, 28000, 281000, 180000, 62000, 277000, 497000, 314000, 50000, 34000, 39000]
    for costo in costos:
        for tipo in ("Taller", "Particular"):
            for descuento in ("0", "0.1", "0.3", "0.5"):
                precio = precio_unitario(costo, tipo, CON_OFERTA, Decimal(descuento), HOY)
                assert precio >= costo * Decimal("1.15")
