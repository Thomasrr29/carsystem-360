"""Punto de reorden con los datos de INV-01.

punto de reorden = demanda diaria × días de reposición + stock mínimo, donde la demanda
diaria sale de las unidades vendidas de julio a septiembre (92 días). Cuando la existencia
llega a ese punto hay que pedir, porque lo que queda alcanza justo para cubrir la espera.
"""

import math
from decimal import Decimal

DIAS_JUL_SEP = 92


def punto_reorden(unidades_vendidas_jul_sep: int, tiempo_reposicion_dias: int, stock_minimo: int) -> int:
    demanda_diaria = Decimal(unidades_vendidas_jul_sep) / DIAS_JUL_SEP
    return math.ceil(demanda_diaria * tiempo_reposicion_dias) + stock_minimo
