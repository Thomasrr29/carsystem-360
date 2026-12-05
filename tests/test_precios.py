"""Regla de precio del Frente de Negocio: los 5 casos de prueba del documento (TEST-01 a TEST-05).

Precio de lista de CAT-01; descuentos que no se acumulan (Aliado 8 % desde 2 unidades,
Frecuente 4 %, cupón CARSYSTEM6 6 % del 5 al 20 de octubre de 2026) y piso de margen del
20 % sobre el precio: precio ≥ costo / (1 − 0,20).
"""

from datetime import date
from decimal import Decimal

import pytest

from app import precios
from app.precios import ALIADOS, FRECUENTES, NUEVOS, Regla, cotizar, estado_cupon, margen

REGLA = Regla(
    margen_minimo=Decimal("0.20"),
    descuento_aliado=Decimal("0.08"),
    aliado_min_unidades=2,
    descuento_frecuente=Decimal("0.04"),
    cupon_codigo="CARSYSTEM6",
    cupon_descuento=Decimal("0.06"),
    cupon_desde=date(2026, 10, 5),
    cupon_hasta=date(2026, 10, 20),
)


def test_01_taller_aliado_por_volumen():
    # MO-202: lista 420.000, costo 281.000, 3 unidades → 386.400 con margen 27,28 %.
    p = cotizar(420000, 281000, 3, ALIADOS, REGLA)
    assert p.precio == 386400
    assert round(margen(p.precio, 281000) * 100, 2) == Decimal("27.28")
    assert not p.piso_aplicado


def test_02_particular_frecuente():
    # FR-101: 128.000 × 0,96 = 122.880; margen 33,27 %.
    p = cotizar(128000, 82000, 1, FRECUENTES, REGLA)
    assert p.precio == 122880
    assert round(margen(p.precio, 82000) * 100, 2) == Decimal("33.27")


def test_03_cupon_vigente():
    # EL-402 el 10 de octubre: 690.000 × 0,94 = 648.600; margen 23,37 %.
    estado = estado_cupon(REGLA, "carsystem6", date(2026, 10, 10))
    assert estado == precios.ACTIVO
    p = cotizar(690000, 497000, 1, NUEVOS, REGLA, estado)
    assert p.precio == 648600
    assert round(margen(p.precio, 497000) * 100, 2) == Decimal("23.37")


def test_04_cupon_vencido_cobra_lista():
    estado = estado_cupon(REGLA, "CARSYSTEM6", date(2026, 10, 25))
    assert estado == precios.VENCIDO
    p = cotizar(59000, 34000, 1, NUEVOS, REGLA, estado)
    assert (p.precio, p.promo_status) == (59000, "EXPIRED")


def test_05_descuento_forzado_se_frena_en_el_piso():
    # EL-401 con 30 %: 269.500 < 277.000 / 0,80 = 346.250 → se cobra el piso exacto.
    precio, piso = precios.precio_con_descuento(385000, 277000, Decimal("0.30"), REGLA)
    assert (precio, piso) == (346250, True)
    assert margen(precio, 277000) == Decimal("0.2")


def test_aliado_con_una_unidad_paga_lista():
    assert cotizar(420000, 281000, 1, ALIADOS, REGLA).precio == 420000


def test_el_cupon_no_se_acumula_ni_se_repite():
    assert cotizar(128000, 82000, 1, FRECUENTES, REGLA, precios.ACTIVO).promo_status == precios.NO_ACUMULABLE
    assert cotizar(128000, 82000, 1, FRECUENTES, REGLA, precios.ACTIVO).precio == 122880
    usado = cotizar(59000, 34000, 1, NUEVOS, REGLA, precios.ACTIVO, cupon_ya_usado=True)
    assert (usado.precio, usado.promo_status) == (59000, precios.YA_USADO)


def test_estados_del_cupon():
    assert estado_cupon(REGLA, None, date(2026, 10, 10)) == precios.SIN_CUPON
    assert estado_cupon(REGLA, "OTRO", date(2026, 10, 10)) == precios.INVALIDO
    assert estado_cupon(REGLA, "CARSYSTEM6", date(2026, 10, 4)) == precios.NO_INICIADO
    assert estado_cupon(REGLA, "CARSYSTEM6", date(2026, 10, 20)) == precios.ACTIVO


@pytest.mark.parametrize("sku,lista,costo", [
    ("FR-101", 128000, 82000), ("FR-102", 198000, 127000), ("MO-201", 42000, 28000), ("MO-202", 420000, 281000),
    ("SU-301", 286000, 180000), ("SU-302", 98000, 62000), ("EL-401", 385000, 277000), ("EL-402", 690000, 497000),
    ("RE-501", 475000, 314000), ("RE-502", 76000, 50000), ("FI-601", 59000, 34000), ("FI-602", 67000, 39000),
])
def test_ninguna_regla_rompe_el_piso_en_el_catalogo(sku, lista, costo):
    for segmento in (ALIADOS, FRECUENTES, NUEVOS, None):
        for cupon in (precios.SIN_CUPON, precios.ACTIVO):
            p = cotizar(lista, costo, 5, segmento, REGLA, cupon)
            assert margen(p.precio, costo) >= REGLA.margen_minimo, sku


def test_parametros_fuera_de_rango_se_rechazan():
    base = {
        "margen_minimo": "0.20", "descuento_aliado": "0.08", "aliado_min_unidades": "2", "descuento_frecuente": "0.04",
        "cupon_codigo": "CARSYSTEM6", "cupon_descuento": "0.06", "cupon_desde": "2026-10-05", "cupon_hasta": "2026-10-20",
    }
    assert Regla.desde_parametros(base) == REGLA
    for clave, valor in (("margen_minimo", "0.95"), ("descuento_aliado", "0.6"), ("aliado_min_unidades", "0"),
                         ("cupon_hasta", "2026-10-01")):
        with pytest.raises(ValueError):
            Regla.desde_parametros(base | {clave: valor})
