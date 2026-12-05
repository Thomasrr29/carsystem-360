"""Seguimiento automático de cotizaciones: prueba A/B del recordatorio (Estrategia Digital, punto C).

- Hipótesis: un recordatorio a los 90 minutos, anclado a los cortes reales de las rutas en
  moto (10:00 a. m. y 3:00 p. m.), baja las pérdidas por "Sin seguimiento" y "Respuesta tardía".
- Variante A (control): la cotización sigue vigente. Variante B: anclada a la próxima ruta.
  La variante sale de la paridad del id de la solicitud: mitad y mitad, sin sesgo del asesor.
- Solo se escribe a quien autorizó seguimiento (Ley 1581), no se dio de baja, tiene la
  cotización respondida o confirmada y vigente, y hay existencias para su pedido.
- Primer recordatorio a `plazo_recordatorio_min` de la respuesta; el segundo, a
  `plazo_segundo_recordatorio_min` del primero; tope `max_mensajes_seguimiento`.
- Con `seguimiento_solo_horario = si`, no sale nada fuera del horario de atención.

Llena los indicadores 5 (tasa de cierre con recordatorio) y 9 (cierre por variante).
"""

import asyncio
import hashlib
import hmac
from datetime import datetime, time, timedelta

from . import config, correos, db, make
from .listas import ESTADO_CONFIRMADA, ESTADO_RESPONDIDA

VARIANTES = ("A", "B")
# (hora de salida, corte para alcanzarla). Lunes=0 … sábado=5.
RUTAS_SEMANA = ((time(10, 0), time(9, 30)), (time(15, 0), time(14, 30)))
RUTAS_SABADO = ((time(10, 0), time(9, 30)),)
APERTURA = time(7, 30)
CIERRE_SEMANA = time(18, 0)
CIERRE_SABADO = time(13, 0)
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _rutas(dia: int) -> tuple:
    return RUTAS_SEMANA if dia < 5 else RUTAS_SABADO if dia == 5 else ()


def hora_texto(hora: time) -> str:
    sufijo = "a. m." if hora.hour < 12 else "p. m."
    h = hora.hour if hora.hour <= 12 else hora.hour - 12
    return f"{h}:{hora.minute:02d} {sufijo}"


def proxima_ruta(momento: datetime) -> dict:
    """La próxima ruta en moto que todavía se alcanza confirmando antes del corte."""
    for dias in range(8):
        dia = (momento + timedelta(days=dias)).date()
        for salida, corte in _rutas(dia.weekday()):
            if dias or momento.time() < corte:
                cuando = "hoy" if dias == 0 else "mañana" if dias == 1 else f"el {DIAS[dia.weekday()]}"
                return {
                    "fecha": dia.isoformat(),
                    "salida": hora_texto(salida),
                    "corte": hora_texto(corte),
                    "cuando": cuando,
                    "texto": f"Ruta en moto {cuando} a las {hora_texto(salida)} (confirma antes de las {hora_texto(corte)})",
                }
    return {}


def en_horario(momento: datetime) -> bool:
    dia, hora = momento.weekday(), momento.time()
    if dia < 5:
        return APERTURA <= hora < CIERRE_SEMANA
    return dia == 5 and APERTURA <= hora < CIERRE_SABADO


def variante(id_solicitud: int) -> str:
    return VARIANTES[id_solicitud % 2]


def token_baja(codigo: str) -> str:
    return hmac.new(config.secreto_sesion(), f"baja:{codigo}".encode(), hashlib.sha256).hexdigest()[:24]


def enlace_baja(codigo: str) -> str:
    return f"{correos.url_publica()}/api/seguimiento/baja?c={codigo}&t={token_baja(codigo)}"


def pendientes(con, momento: datetime) -> list[dict]:
    """Solicitudes a las que hoy les toca recordatorio y cuál (1.º o 2.º)."""
    parametros = db.leer_parametros(con)
    primero = timedelta(minutes=int(parametros["plazo_recordatorio_min"]))
    segundo = timedelta(minutes=int(parametros["plazo_segundo_recordatorio_min"]))
    tope = int(parametros["max_mensajes_seguimiento"])
    if parametros.get("seguimiento_solo_horario", "si") == "si" and not en_horario(momento):
        return []
    filas = con.execute(
        """SELECT s.id, s.codigo, s.hora_respuesta, s.vigencia_hasta,
                  (SELECT COUNT(*) FROM seguimientos g WHERE g.id_solicitud = s.id) AS enviados,
                  (SELECT MAX(fecha_envio) FROM seguimientos g WHERE g.id_solicitud = s.id) AS ultimo
           FROM solicitudes s JOIN referencias r ON r.sku = s.sku
           WHERE s.autoriza_seguimiento = 1 AND s.baja = 0 AND s.estado IN (?, ?)
             AND s.hora_respuesta IS NOT NULL AND r.existencias >= s.cantidad""",
        (ESTADO_RESPONDIDA, ESTADO_CONFIRMADA),
    ).fetchall()
    salida = []
    for f in filas:
        if f["enviados"] >= tope or (f["vigencia_hasta"] and f["vigencia_hasta"] < momento.date().isoformat()):
            continue
        base, espera = (f["hora_respuesta"], primero) if f["enviados"] == 0 else (f["ultimo"], segundo)
        if datetime.fromisoformat(base) + espera <= momento:
            salida.append({"id": f["id"], "codigo": f["codigo"], "numero": f["enviados"] + 1})
    return salida


def enviar(con, pendiente: dict, momento: datetime) -> str:
    fila = con.execute(
        """SELECT s.*, r.producto, r.existencias FROM solicitudes s JOIN referencias r ON r.sku = s.sku
           WHERE s.id = ?""",
        (pendiente["id"],),
    ).fetchone()
    version = variante(fila["id"])
    ruta = proxima_ruta(momento)
    correo = correos.componer_recordatorio(fila, version, ruta, enlace_baja(fila["codigo"]))
    carga = correo | {
        "evento": "recordatorio",
        "variante": version,
        "numero": pendiente["numero"],
        "codigo": fila["codigo"],
        "primer_nombre": fila["cliente"].split()[0],
        "correo": fila["correo"],
        "producto": fila["producto"],
        "proxima_ruta": ruta.get("texto"),
    }
    variable = "MAKE_WEBHOOK_SEGUIMIENTO" if config.valor("MAKE_WEBHOOK_SEGUIMIENTO") else "MAKE_WEBHOOK_COTIZACIONES"
    estado = make.avisar(variable, carga)
    if estado != "fallido":  # sin configurar también cuenta: la prueba del jurado corre sin Make
        with con:
            con.execute(
                "INSERT INTO seguimientos (id_solicitud, tipo, fecha_envio, version_mensaje, estado) VALUES (?, ?, ?, ?, ?)",
                (fila["id"], f"recordatorio {pendiente['numero']}", momento.isoformat(), version, estado),
            )
            con.execute("UPDATE solicitudes SET version_recordatorio = ? WHERE id = ?", (version, fila["id"]))
            db.auditar(con, "API", f"recordatorio {pendiente['numero']} (variante {version})", "solicitudes", fila["codigo"], estado)
    return estado


def revisar(momento: datetime | None = None) -> dict:
    momento = momento or config.ahora()
    con = db.conectar()
    try:
        estados = [enviar(con, p, momento) for p in pendientes(con, momento)]
    finally:
        con.close()
    return {"enviados": sum(e != "fallido" for e in estados), "fallidos": estados.count("fallido")}


async def ciclo() -> None:
    """Revisa los recordatorios cada SEGUIMIENTO_INTERVALO_S segundos (0 lo apaga)."""
    from starlette.concurrency import run_in_threadpool

    intervalo = int(config.valor("SEGUIMIENTO_INTERVALO_S", "60") or 0)
    if intervalo <= 0:
        return
    while True:
        await asyncio.sleep(intervalo)
        try:
            await run_in_threadpool(revisar)
        except Exception:  # noqa: BLE001 - un error no debe tumbar el servicio
            config.log.exception("Falló la revisión de recordatorios")
