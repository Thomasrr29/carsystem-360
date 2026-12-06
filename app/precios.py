"""Regla de precio del frente de E-Commerce. La API es la única que calcula precios; la IA nunca los fija.

precio = precio de lista (CAT-01) × (1 − descuento), redondeado al peso, y nunca por debajo
del piso: costo ÷ (1 − margen mínimo). El margen se mide sobre el precio de venta (margen
bruto): con 20 %, cada peso cobrado deja al menos 20 centavos sobre el costo.

Descuentos por segmento de la cartera (no se suman entre sí ni con el cupón):
- Talleres Aliados: 8 % en pedidos de 2 unidades o más.
- Particulares Frecuentes: 4 % por lealtad.
- Nuevos y una compra: precio de lista; son los únicos que pueden usar el cupón de la
  Oferta de Inauguración (CARSYSTEM6, 6 %) en su primer pedido y dentro de su vigencia.
Se calcula con Decimal para que el redondeo no dependa del punto flotante.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

ALIADOS = "Talleres Aliados"
FRECUENTES = "Particulares Frecuentes"
NUEVOS = "Nuevos y una compra"

# Estado del cupón que devuelve la API (promo_status).
SIN_CUPON = "SIN_CUPON"
ACTIVO = "ACTIVE"
VENCIDO = "EXPIRED"
NO_INICIADO = "NOT_STARTED"
NO_ACUMULABLE = "NOT_STACKABLE"
YA_USADO = "ALREADY_USED"
INVALIDO = "INVALID"


@dataclass(frozen=True)
class Regla:
    margen_minimo: Decimal
    descuento_aliado: Decimal
    aliado_min_unidades: int
    descuento_frecuente: Decimal
    cupon_codigo: str
    cupon_descuento: Decimal
    cupon_desde: date | None
    cupon_hasta: date | None

    @classmethod
    def desde_parametros(cls, parametros: dict[str, str]) -> "Regla":
        def fecha(clave: str) -> date | None:
            valor = parametros.get(clave, "").strip()
            return date.fromisoformat(valor) if valor else None

        regla = cls(
            margen_minimo=Decimal(parametros["margen_minimo"]),
            descuento_aliado=Decimal(parametros["descuento_aliado"]),
            aliado_min_unidades=int(parametros["aliado_min_unidades"]),
            descuento_frecuente=Decimal(parametros["descuento_frecuente"]),
            cupon_codigo=parametros["cupon_codigo"].strip().upper(),
            cupon_descuento=Decimal(parametros["cupon_descuento"]),
            cupon_desde=fecha("cupon_desde"),
            cupon_hasta=fecha("cupon_hasta"),
        )
        if not (Decimal(0) <= regla.margen_minimo < Decimal("0.9")):
            raise ValueError("El margen mínimo va entre 0 y 0,9.")
        for descuento in (regla.descuento_aliado, regla.descuento_frecuente, regla.cupon_descuento):
            if not (Decimal(0) <= descuento <= Decimal("0.5")):
                raise ValueError("Los descuentos van entre 0 y 0,5.")
        if regla.aliado_min_unidades < 1:
            raise ValueError("El mínimo de unidades es 1 o más.")
        if regla.cupon_desde and regla.cupon_hasta and regla.cupon_desde > regla.cupon_hasta:
            raise ValueError("La vigencia del cupón termina antes de empezar.")
        return regla


@dataclass(frozen=True)
class Precio:
    precio: int
    descuento: Decimal
    regla: str
    piso_aplicado: bool
    promo_status: str


def redondear(valor: Decimal) -> int:
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def precio_minimo(costo: int, regla: Regla) -> int:
    """Piso: el precio con el que el margen bruto queda justo en el mínimo."""
    return int((Decimal(costo) / (1 - regla.margen_minimo)).quantize(Decimal(1), rounding=ROUND_CEILING))


def margen(precio: int, costo: int) -> Decimal:
    return (Decimal(precio) - costo) / Decimal(precio)


def precio_con_descuento(precio_lista: int, costo: int, descuento: Decimal, regla: Regla) -> tuple[int, bool]:
    """Precio con un descuento cualquiera, frenado en el piso. Devuelve (precio, si se aplicó el piso)."""
    propuesto = redondear(Decimal(precio_lista) * (1 - descuento))
    piso = precio_minimo(costo, regla)
    return (piso, True) if propuesto < piso else (propuesto, False)


def estado_cupon(regla: Regla, codigo: str | None, hoy: date) -> str:
    if not codigo:
        return SIN_CUPON
    if not regla.cupon_codigo or codigo.strip().upper() != regla.cupon_codigo:
        return INVALIDO
    if regla.cupon_desde and hoy < regla.cupon_desde:
        return NO_INICIADO
    if regla.cupon_hasta and hoy > regla.cupon_hasta:
        return VENCIDO
    return ACTIVO


def cupon_vigente(regla: Regla, hoy: date) -> bool:
    return bool(regla.cupon_codigo) and estado_cupon(regla, regla.cupon_codigo, hoy) == ACTIVO


def cotizar(
    precio_lista: int,
    costo: int,
    cantidad: int,
    segmento: str | None,
    regla: Regla,
    cupon: str = SIN_CUPON,
    cupon_ya_usado: bool = False,
) -> Precio:
    """Precio de una línea de cotización. `cupon` es el estado que dio `estado_cupon`."""
    descuento, nombre, promo = Decimal(0), "Precio de lista", cupon
    if segmento == ALIADOS and cantidad >= regla.aliado_min_unidades:
        descuento, nombre = regla.descuento_aliado, f"{ALIADOS} {porcentaje(regla.descuento_aliado)}"
    elif segmento == FRECUENTES:
        descuento, nombre = regla.descuento_frecuente, f"{FRECUENTES} {porcentaje(regla.descuento_frecuente)}"
    if cupon == ACTIVO:
        if segmento in (ALIADOS, FRECUENTES):
            promo = NO_ACUMULABLE
        elif cupon_ya_usado:
            promo = YA_USADO
        else:
            descuento, nombre = regla.cupon_descuento, f"Cupón {regla.cupon_codigo} {porcentaje(regla.cupon_descuento)}"
    precio, piso = precio_con_descuento(precio_lista, costo, descuento, regla)
    if piso:
        nombre += " (ajustado al piso de margen)"
    return Precio(precio, descuento, nombre, piso, promo)


def porcentaje(valor: Decimal) -> str:
    return f"{(valor * 100).normalize():f} %".replace(".", ",")
