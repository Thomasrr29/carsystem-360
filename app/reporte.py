"""Reporte de solo lectura para Power BI (conector Web).

Nunca entrega datos personales: ni nombre, ni correo, ni comentario, ni borrador.
Entra gerencia con su sesión, o Power BI con el encabezado `X-Reporte-Token`
(variable REPORTE_TOKEN). Ambas rutas devuelven una lista, que Power BI convierte
en tabla sin pasos extra.
"""

import hashlib
import hmac
import secrets
import sqlite3
from collections import defaultdict
from datetime import datetime
from statistics import median

from fastapi import APIRouter, Depends, HTTPException, Request

from . import campanas as modulo_campanas
from . import config, db, inventario
from .api import conexion, usuario_opcional

router = APIRouter(prefix="/api/reporte", tags=["reporte"])


def acceso_reporte(request: Request, usuario: dict | None = Depends(usuario_opcional)) -> None:
    if usuario and usuario["rol"] == "gerencia":
        return
    esperado = config.valor("REPORTE_TOKEN")
    recibido = request.headers.get("X-Reporte-Token", "")
    if esperado and recibido and secrets.compare_digest(esperado, recibido):
        return
    raise HTTPException(status_code=403, detail="El reporte es solo para gerencia o para Power BI con su token.")


def _minutos(desde: str | None, hasta: str | None) -> float | None:
    if not desde or not hasta:
        return None
    return round((datetime.fromisoformat(hasta) - datetime.fromisoformat(desde)).total_seconds() / 60, 1)


def _cliente_id(correo: str) -> str:
    """Identificador estable y no reversible del cliente, para contar venta cruzada sin entregar el correo.

    Se firma con SESSION_SECRET (o REPORTE_TOKEN): sin la clave no se puede volver al correo
    ni probar correos conocidos.
    """
    clave = (config.valor("SESSION_SECRET") or config.valor("REPORTE_TOKEN") or "carsystem").encode()
    return "C-" + hmac.new(clave, correo.strip().lower().encode(), hashlib.sha256).hexdigest()[:12]


def _filas(con: sqlite3.Connection) -> list[dict]:
    consulta = """
        SELECT s.id, s.codigo, s.hora_llegada, s.hora_respuesta, s.hora_cierre, s.respuesta_automatica,
               s.canal, s.tipo_cliente, s.codigo_campana, s.sku, r.categoria, s.cantidad,
               s.precio_unitario, s.total, s.estado, s.resultado, s.motivo, s.urgencia,
               s.version_recordatorio, s.segmento, s.correo, s.marca, s.linea, s.anio,
               (SELECT COUNT(*) FROM seguimientos g WHERE g.id_solicitud = s.id AND g.tipo LIKE 'recordatorio%') AS recordatorios
        FROM solicitudes s JOIN referencias r ON r.sku = s.sku
        ORDER BY s.id"""
    filas = []
    for f in con.execute(consulta):
        filas.append({
            "codigo": f["codigo"],
            "fecha": f["hora_llegada"][:10],
            "hora_llegada": f["hora_llegada"],
            "hora_respuesta": f["hora_respuesta"],
            "minutos_respuesta": _minutos(f["hora_llegada"], f["hora_respuesta"]),
            "respuesta_automatica": bool(f["respuesta_automatica"]),
            "canal": f["canal"],
            "tipo_cliente": f["tipo_cliente"],
            "codigo_campana": f["codigo_campana"],
            "sku": f["sku"],
            "categoria": f["categoria"],
            "cantidad": f["cantidad"],
            "precio_unitario": f["precio_unitario"],
            "total": f["total"],
            "estado": f["estado"],
            "resultado": f["resultado"],
            "motivo": f["motivo"],
            "ganada": f["resultado"] == "ganada",
            "cerrada": f["resultado"] in ("ganada", "perdida"),
            "urgencia": f["urgencia"],
            "version_recordatorio": f["version_recordatorio"],
            "segmento": f["segmento"],
            "cliente_id": _cliente_id(f["correo"]),
            "marca": f["marca"],
            "linea": f["linea"],
            "anio": f["anio"],
            "hora_cierre": f["hora_cierre"],
            "minutos_cierre": _minutos(f["hora_llegada"], f["hora_cierre"]),
            "recordatorios": f["recordatorios"],
            "con_recordatorio": f["recordatorios"] > 0,
        })
    return filas


def _proporcion(parte: int, todo: int) -> float | None:
    return round(parte / todo, 4) if todo else None


def _cierre(filas: list[dict]) -> float | None:
    cerradas = [f for f in filas if f["cerrada"]]
    return _proporcion(sum(f["ganada"] for f in cerradas), len(cerradas))


def _fila(numero, indicador, valor, unidad, linea_base, linea_base_texto, meta, nota="", segmento=None) -> dict:
    return {
        "numero": numero, "indicador": indicador, "segmento": segmento, "valor": valor, "unidad": unidad,
        "linea_base": linea_base, "linea_base_texto": linea_base_texto, "meta": meta, "nota": nota,
    }


def calcular_indicadores(con: sqlite3.Connection) -> list[dict]:
    filas = _filas(con)
    total = len(filas)
    tiempos = [f["minutos_respuesta"] for f in filas if f["minutos_respuesta"] is not None]
    salida = [
        _fila(1, "Tiempo de respuesta (mediana)", round(median(tiempos), 1) if tiempos else None, "minutos",
              240, "4 h", "Menor que 4 h", "En Power BI se calcula con MEDIAN sobre minutos_respuesta."),
        _fila(2, "Respuestas automáticas", _proporcion(sum(f["respuesta_automatica"] for f in filas), total),
              "proporción", 0, "0 %", "La define la mesa"),
        _fila(3, "Tasa de cierre", _cierre(filas), "proporción", 0.458, "45,8 %", "Igual o mayor a 45,8 %",
              "Ganadas sobre cerradas (ganadas más perdidas)."),
        _fila(4, "Cotizaciones con canal", _proporcion(sum(bool(f["canal"]) for f in filas), total),
              "proporción", None, "Histórico (COT-01)", "100 %"),
    ]

    # 5. Recuperadas tras recordatorio: solicitudes con recordatorio que terminaron ganadas.
    con_recordatorio = {
        fila["id_solicitud"]
        for fila in con.execute("SELECT DISTINCT id_solicitud FROM seguimientos WHERE tipo LIKE 'recordatorio%'")
    }
    ganadas_tras = con.execute(
        "SELECT COUNT(*) FROM solicitudes WHERE resultado = 'ganada' AND id IN (SELECT id_solicitud FROM seguimientos WHERE tipo LIKE 'recordatorio%')"
    ).fetchone()[0]
    salida.append(_fila(5, "Recuperadas tras recordatorio", _proporcion(ganadas_tras, len(con_recordatorio)),
                        "proporción", 0.458, "45,8 % sin recordatorio", "Mayor a 58 %",
                        "Recordatorio a los 90 min (prueba A/B)." if con_recordatorio else "Se mide cuando salga el primer recordatorio."))

    # 6. Venta cruzada: clientes con ventas ganadas de dos o más referencias distintas.
    # El correo solo se usa aquí para agrupar; no sale del servidor.
    por_cliente = defaultdict(set)
    for fila in con.execute("SELECT lower(correo) AS c, sku FROM solicitudes WHERE resultado = 'ganada'"):
        por_cliente[fila["c"]].add(fila["sku"])
    salida.append(_fila(6, "Venta cruzada", _proporcion(sum(len(s) > 1 for s in por_cliente.values()), len(por_cliente)),
                        "proporción", None, "Sin registro", "La define E-Commerce",
                        "Clientes con compras de dos o más referencias sobre clientes con alguna compra."))

    # 7. Conversión por segmento.
    for segmento in ("Taller", "Particular"):
        salida.append(_fila(7, "Conversión por segmento", _cierre([f for f in filas if f["tipo_cliente"] == segmento]),
                            "proporción", None, "Histórico (COT-01)", "La define la mesa", segmento=segmento))

    # 8. ROAS por campaña: línea base del piloto + ventas ganadas en el CRM, sobre la inversión de Marketing.
    parametros_roas = db.leer_parametros(con)
    lista = [c for c in modulo_campanas.calcular(con) if c["inversion_cop"] or not c["registrada"]]
    for c in lista:
        nota = f"Ventas {c['ventas']} · ingresos {c['ingresos']}"
        nota += f" · CPA {c['cpa']} (máx. {parametros_roas['cpa_maximo']})" if c["cpa"] is not None else ""
        nota += "" if c["inversion_cop"] else "; falta la inversión en datos/campanas.csv"
        salida.append(_fila(8, "ROAS por campaña", c["roas"], "veces", float(parametros_roas["umbral_roas"]),
                            "Umbral " + parametros_roas["umbral_roas"].replace(".", ",") + "x", "Igual o mayor al umbral",
                            nota, segmento=c["codigo"]))
    if not lista:
        salida.append(_fila(8, "ROAS por campaña", None, "veces", None, "Expediente", "La define Marketing",
                            "Aún no hay campañas con inversión."))

    # 9. Conversión por versión A/B del recordatorio.
    versiones = sorted({f["version_recordatorio"] for f in filas if f["version_recordatorio"]})
    for version in versiones:
        salida.append(_fila(9, "Conversión por versión A/B", _cierre([f for f in filas if f["version_recordatorio"] == version]),
                            "proporción", None, "Solo en el alto", "Gana la que convierte mejor", segmento=version))
    if not versiones:
        salida.append(_fila(9, "Conversión por versión A/B", None, "proporción", None, "Solo en el alto",
                            "Gana la que convierte mejor", "Se mide cuando el A/B del recordatorio esté activo."))
    return salida


@router.get("/solicitudes", dependencies=[Depends(acceso_reporte)])
def reporte_solicitudes(con: sqlite3.Connection = Depends(conexion)) -> list[dict]:
    """Una fila por solicitud, sin datos personales."""
    return _filas(con)


@router.get("/indicadores", dependencies=[Depends(acceso_reporte)])
def reporte_indicadores(con: sqlite3.Connection = Depends(conexion)) -> list[dict]:
    """Los 9 indicadores del reto con su línea base y su meta."""
    return calcular_indicadores(con)


def _referencias(con: sqlite3.Connection) -> list[dict]:
    """INV-01 con la diferencia entre lo registrado en la hoja y el conteo físico."""
    salida = []
    for f in con.execute("SELECT * FROM referencias ORDER BY sku"):
        reorden = inventario.punto_reorden(f["unidades_vendidas_jul_sep"], f["tiempo_reposicion_dias"], f["stock_minimo"])
        salida.append({
            "sku": f["sku"],
            "producto": f["producto"],
            "categoria": f["categoria"],
            "existencias": f["existencias"],
            "stock_registrado": f["stock_registrado"],
            "diferencia_registro": f["existencias"] - f["stock_registrado"],
            "stock_minimo": f["stock_minimo"],
            "critico": f["existencias"] <= f["stock_minimo"],
            "precio_lista_cop": f["precio_lista_cop"],
            "punto_reorden": reorden,
            "pedir": f["existencias"] <= reorden,
            "tiempo_reposicion_dias": f["tiempo_reposicion_dias"],
            "unidades_vendidas_jul_sep": f["unidades_vendidas_jul_sep"],
            "costo_promedio_cop": f["costo_promedio_cop"],
            "fecha_conteo_fisico": f["fecha_conteo_fisico"],
        })
    return salida


def _campanas(con: sqlite3.Connection) -> list[dict]:
    """Por campaña: inversión, línea base, ventas del CRM, ROAS, CPA y visitas (Power BI)."""
    return [
        {
            "codigo_campana": c["codigo"],
            "nombre": c["nombre"],
            "canal": c["canal"],
            "inversion_cop": c["inversion_cop"],
            "visitas": c["visitas"],
            "ventas_base": c["ventas_base"],
            "ingresos_base": c["ingresos_base"],
            "ventas": c["ventas"],
            "ingresos": c["ingresos"],
            "roas": c["roas"],
            "cpa": c["cpa"],
            "bajo_umbral": c["bajo_umbral"],
        }
        for c in modulo_campanas.calcular(con)
    ]


@router.get("/referencias", dependencies=[Depends(acceso_reporte)])
def reporte_referencias(con: sqlite3.Connection = Depends(conexion)) -> list[dict]:
    """Una fila por referencia de INV-01, con la diferencia registrado frente a físico."""
    return _referencias(con)


@router.get("/campanas", dependencies=[Depends(acceso_reporte)])
def reporte_campanas(con: sqlite3.Connection = Depends(conexion)) -> list[dict]:
    """Una fila por código de campaña: inversión y visitas."""
    return _campanas(con)


@router.get("/todo", dependencies=[Depends(acceso_reporte)])
def reporte_todo(con: sqlite3.Connection = Depends(conexion)) -> dict:
    """Todo el reporte en una sola llamada, para la sincronización con Google Apps Script."""
    return {
        "generado": config.ahora().isoformat(),
        "solicitudes": _filas(con),
        "indicadores": calcular_indicadores(con),
        "referencias": _referencias(con),
        "campanas": _campanas(con),
    }
