"""Endpoints. Toda regla y todo control de rol vive aquí: ninguna pantalla toca la base."""

import re
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from decimal import Decimal
from typing import Iterator

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import campanas, cartera, config, db, gemini, inventario, make, precios, seguimiento, seguridad
from .listas import (
    CANALES,
    ESTADO_CONFIRMADA,
    ESTADO_ESPERANDO,
    ESTADO_RESPONDIDA,
    MOTIVOS_GANADA,
    MOTIVOS_PERDIDA,
    Canal,
    Resultado,
    TipoCliente,
)

router = APIRouter(prefix="/api")

PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PATRON_CAMPANA = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,29}$")

# El formulario público dispara correos: se limita por conexión para que no sirva para
# mandar correos en masa. Los asesores con sesión no tienen límite.
LIMITE_WEB = 8
VENTANA_WEB_S = 600
_solicitudes_web: dict[str, deque] = defaultdict(deque)
_candado_web = threading.Lock()


def _permitir_solicitud_web(origen: str) -> bool:
    ahora = time.monotonic()
    with _candado_web:
        recientes = _solicitudes_web[origen]
        while recientes and ahora - recientes[0] > VENTANA_WEB_S:
            recientes.popleft()
        if len(recientes) >= LIMITE_WEB:
            return False
        recientes.append(ahora)
        return True


# ---------- dependencias ----------

def conexion() -> Iterator[sqlite3.Connection]:
    con = db.conectar()
    try:
        yield con
    finally:
        con.close()


def usuario_opcional(request: Request, con: sqlite3.Connection = Depends(conexion)) -> dict | None:
    usuario_id = seguridad.leer_sesion(request.cookies.get(seguridad.COOKIE_SESION))
    if usuario_id is None:
        return None
    fila = con.execute(
        "SELECT id, correo, nombre, rol FROM usuarios WHERE id = ? AND activo = 1", (usuario_id,)
    ).fetchone()
    return dict(fila) if fila else None


def usuario_actual(usuario: dict | None = Depends(usuario_opcional)) -> dict:
    if usuario is None:
        raise HTTPException(status_code=401, detail="Inicia sesión para continuar.")
    return usuario


def requiere_rol(*roles: str):
    def verificar(usuario: dict = Depends(usuario_actual)) -> dict:
        if usuario["rol"] not in roles:
            raise HTTPException(status_code=403, detail="Tu rol no permite esta acción.")
        return usuario

    return verificar


# ---------- sesión ----------

class Credenciales(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correo: str = Field(min_length=3, max_length=120)
    clave: str = Field(min_length=1, max_length=200)


@router.post("/sesion")
def iniciar_sesion(datos: Credenciales, response: Response, con: sqlite3.Connection = Depends(conexion)):
    fila = con.execute(
        "SELECT id, correo, nombre, rol, hash_clave FROM usuarios WHERE correo = ? AND activo = 1",
        (datos.correo.strip().lower(),),
    ).fetchone()
    if fila is None or not seguridad.verificar(datos.clave, fila["hash_clave"]):
        raise HTTPException(status_code=401, detail="Correo o clave incorrectos.")
    response.set_cookie(
        seguridad.COOKIE_SESION,
        seguridad.crear_sesion(fila["id"]),
        max_age=seguridad.DURACION_SESION_S,
        httponly=True,
        samesite="lax",
        secure=config.en_railway(),
    )
    with con:
        db.auditar(con, fila["correo"], "inicio de sesión", "usuarios", fila["id"])
    return {"correo": fila["correo"], "nombre": fila["nombre"], "rol": fila["rol"]}


@router.get("/sesion")
def sesion_actual(usuario: dict = Depends(usuario_actual)):
    return {"correo": usuario["correo"], "nombre": usuario["nombre"], "rol": usuario["rol"]}


@router.delete("/sesion")
def cerrar_sesion(response: Response):
    response.delete_cookie(seguridad.COOKIE_SESION)
    return {"ok": True}


# ---------- catálogo ----------

def _regla(con: sqlite3.Connection) -> tuple[precios.Regla, dict[str, str]]:
    parametros = db.leer_parametros(con)
    return precios.Regla.desde_parametros(parametros), parametros


def precio_lista(fila: sqlite3.Row, regla: precios.Regla) -> int:
    """Precio de lista de CAT-01. Si una referencia nueva aún no lo tiene, se cobra el piso de margen."""
    return fila["precio_lista_cop"] or precios.precio_minimo(fila["costo_promedio_cop"], regla)


@router.get("/referencias")
def listar_referencias(
    tipo_cliente: TipoCliente = "Particular",
    q: str = "",
    marca: str = "",
    linea: str = "",
    anio: int | None = None,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict | None = Depends(usuario_opcional),
):
    regla, parametros = _regla(con)
    hoy = config.ahora().date()
    consulta = "SELECT * FROM referencias r WHERE 1 = 1"
    argumentos: list = []
    if q.strip():
        consulta += " AND (r.sku LIKE ? OR r.producto LIKE ? OR r.categoria LIKE ? OR r.marca_comercial LIKE ?)"
        patron = f"%{q.strip()}%"
        argumentos += [patron, patron, patron, patron]
    filtro_vehiculo = bool(marca or linea or anio)
    if filtro_vehiculo:
        # Las referencias sin vehículos confirmados también salen, marcadas "por validar" con el asesor.
        consulta += """ AND (NOT EXISTS (SELECT 1 FROM compatibilidad c WHERE c.sku = r.sku)
                        OR EXISTS (SELECT 1 FROM compatibilidad c WHERE c.sku = r.sku
                        AND (? = '' OR c.marca = ?) AND (? = '' OR c.linea = ?)
                        AND (? IS NULL OR ? BETWEEN c.anio_desde AND c.anio_hasta)))"""
        argumentos += [marca, marca, linea, linea, anio, anio]
    consulta += " ORDER BY r.sku"
    confirmadas = {f[0] for f in con.execute("SELECT DISTINCT sku FROM compatibilidad")}
    cupon_activo = precios.cupon_vigente(regla, hoy)
    es_gerencia = usuario is not None and usuario["rol"] == "gerencia"
    referencias = []
    for fila in con.execute(consulta, argumentos):
        lista, costo = precio_lista(fila, regla), fila["costo_promedio_cop"]
        aliado = precios.cotizar(lista, costo, regla.aliado_min_unidades, precios.ALIADOS, regla)
        item = {
            "sku": fila["sku"],
            "producto": fila["producto"],
            "categoria": fila["categoria"],
            "existencias": fila["existencias"],
            "precio": lista,
            "precio_aliado": aliado.precio,
            "precio_frecuente": precios.cotizar(lista, costo, 1, precios.FRECUENTES, regla).precio,
            "precio_cupon": precios.cotizar(lista, costo, 1, precios.NUEVOS, regla, precios.ACTIVO).precio if cupon_activo else None,
            "marca_comercial": fila["marca_comercial"],
            "ref_fabricante": fila["ref_fabricante"],
            "garantia_meses": fila["garantia_meses"],
            "vehiculos": fila["vehiculos"],
            "advertencia": fila["advertencia"],
            "compatibilidad": "confirmada" if fila["sku"] in confirmadas else "por_validar",
        }
        if usuario is not None:
            reorden = inventario.punto_reorden(
                fila["unidades_vendidas_jul_sep"], fila["tiempo_reposicion_dias"], fila["stock_minimo"]
            )
            item |= {
                "ubicacion": fila["ubicacion"],
                "stock_minimo": fila["stock_minimo"],
                "stock_registrado": fila["stock_registrado"],
                "diferencia_registro": fila["stock_registrado"] - fila["existencias"],
                "critico": fila["existencias"] <= fila["stock_minimo"],
                "punto_reorden": reorden,
                "pedir": fila["existencias"] <= reorden,
                "tiempo_reposicion_dias": fila["tiempo_reposicion_dias"],
            }
        if es_gerencia:
            item |= {
                "costo_promedio_cop": costo,
                "precio_minimo": precios.precio_minimo(costo, regla),
                "margen_lista": float(round(precios.margen(lista, costo), 4)),
            }
        referencias.append(item)
    return {
        "tipo_cliente": tipo_cliente,
        "filtro_vehiculo_aplicado": filtro_vehiculo,
        "cupon": {"codigo": regla.cupon_codigo, "descuento": float(regla.cupon_descuento),
                  "hasta": regla.cupon_hasta.isoformat() if regla.cupon_hasta else None} if cupon_activo else None,
        "descuento_aliado": float(regla.descuento_aliado),
        "aliado_min_unidades": regla.aliado_min_unidades,
        "domicilio_cop": int(parametros.get("domicilio_cop") or 0),
        "proxima_ruta": seguimiento.proxima_ruta(config.ahora()),
        "referencias": referencias,
    }


# ---------- solicitudes ----------

class SolicitudEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    cliente: str = Field(min_length=2, max_length=80)
    correo: str = Field(max_length=120)
    tipo_cliente: TipoCliente
    canal: Canal | None = None
    codigo_campana: str | None = Field(default=None, max_length=30)
    marca: str | None = Field(default=None, max_length=40)
    linea: str | None = Field(default=None, max_length=40)
    anio: int | None = Field(default=None, ge=1980, le=2030)
    sku: str = Field(min_length=3, max_length=20)
    cantidad: int = Field(ge=1, le=100)
    comentario: str | None = Field(default=None, max_length=500)
    ley_1581: bool
    autoriza_seguimiento: bool = False
    cupon: str | None = Field(default=None, max_length=20)

    @field_validator("correo")
    @classmethod
    def correo_valido(cls, valor: str) -> str:
        if not PATRON_CORREO.match(valor):
            raise ValueError("Escribe un correo válido.")
        return valor.lower()

    @field_validator("codigo_campana")
    @classmethod
    def campana_valida(cls, valor: str | None) -> str | None:
        if valor in (None, ""):
            return None
        valor = valor.upper()
        if not PATRON_CAMPANA.match(valor):
            raise ValueError("Código de campaña inválido.")
        return valor

    @field_validator("ley_1581")
    @classmethod
    def exige_ley_1581(cls, valor: bool) -> bool:
        if not valor:
            raise ValueError("Sin la autorización de tratamiento de datos (Ley 1581) no se puede registrar la solicitud.")
        return valor


@router.post("/solicitudes", status_code=201)
def crear_solicitud(
    datos: SolicitudEntrada,
    tareas: BackgroundTasks,
    request: Request,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict | None = Depends(usuario_opcional),
):
    if usuario is None:
        if not _permitir_solicitud_web(request.client.host if request.client else "desconocido"):
            raise HTTPException(
                status_code=429,
                detail="Recibimos varias solicitudes desde tu conexión. Intenta de nuevo en unos minutos.",
            )
        # El cliente que entra por la web no elige canal: lo fija la API.
        canal = "Campaña" if datos.codigo_campana else "Web"
        registrado_por = "cliente (web)"
    else:
        if datos.canal is None:
            raise HTTPException(status_code=422, detail="Indica el canal por el que llegó la solicitud.")
        canal = datos.canal
        registrado_por = usuario["correo"]
    assert canal in CANALES

    referencia = con.execute("SELECT * FROM referencias WHERE sku = ?", (datos.sku.upper(),)).fetchone()
    if referencia is None:
        raise HTTPException(status_code=404, detail="La referencia no existe en el catálogo.")

    regla, parametros = _regla(con)
    llegada = config.ahora()
    # Regla de precio del Frente de Negocio: segmento del cliente + cupón, nunca por debajo del piso.
    cortes = cartera.Cortes.desde_parametros(parametros)
    segmento = cartera.segmento_de(con, datos.correo, datos.tipo_cliente, cortes)
    estado_cupon = precios.estado_cupon(regla, datos.cupon, llegada.date())
    if estado_cupon == precios.INVALIDO:
        raise HTTPException(status_code=422, detail="Ese cupón no existe.")
    ya_usado = estado_cupon == precios.ACTIVO and con.execute(
        "SELECT 1 FROM solicitudes WHERE lower(correo) = ? AND promo_status = ? AND resultado = 'ganada'",
        (datos.correo, precios.ACTIVO),
    ).fetchone() is not None
    lista = precio_lista(referencia, regla)
    cotizacion = precios.cotizar(lista, referencia["costo_promedio_cop"], datos.cantidad, segmento, regla, estado_cupon, ya_usado)
    precio = cotizacion.precio
    hay_existencias = referencia["existencias"] >= datos.cantidad
    vigencia = (llegada.date() + timedelta(days=int(parametros["vigencia_dias"]))).isoformat()

    with con:
        cursor = con.execute(
            """INSERT INTO solicitudes (hora_llegada, registrado_por, cliente, correo, tipo_cliente, canal,
                   codigo_campana, marca, linea, anio, sku, cantidad, comentario, ley_1581,
                   autoriza_seguimiento, estado, respuesta_automatica, precio_unitario, total,
                   vigencia_hasta, hora_respuesta, version_instrucciones, segmento,
                   precio_lista, regla_precio, cupon, promo_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                llegada.isoformat(),
                registrado_por,
                datos.cliente,
                datos.correo,
                datos.tipo_cliente,
                canal,
                datos.codigo_campana,
                datos.marca,
                datos.linea,
                datos.anio,
                referencia["sku"],
                datos.cantidad,
                datos.comentario,
                int(datos.autoriza_seguimiento),
                ESTADO_RESPONDIDA if hay_existencias else ESTADO_ESPERANDO,
                int(hay_existencias),
                precio,
                precio * datos.cantidad,
                vigencia if hay_existencias else None,
                config.ahora().isoformat() if hay_existencias else None,
                parametros["version_instrucciones"],
                segmento or "Prospecto",
                lista,
                cotizacion.regla,
                datos.cupon.upper() if datos.cupon else None,
                cotizacion.promo_status,
            ),
        )
        id_solicitud = cursor.lastrowid
        codigo = f"COT-{id_solicitud:04d}"
        con.execute("UPDATE solicitudes SET codigo = ? WHERE id = ?", (codigo, id_solicitud))
        db.auditar(
            con,
            registrado_por,
            "crear solicitud",
            "solicitudes",
            codigo,
            "respuesta automática" if hay_existencias else "sin existencias: pasa al asesor",
        )

    if not hay_existencias:
        tareas.add_task(gemini.atender_sin_existencias, id_solicitud)
    if hay_existencias:
        tareas.add_task(make.avisar_solicitud, id_solicitud, "respuesta_automatica")
        return {
            "codigo": codigo,
            "estado": ESTADO_RESPONDIDA,
            "precio_lista": lista,
            "precio_unitario": precio,
            "total": precio * datos.cantidad,
            "regla_precio": cotizacion.regla,
            "promo_status": cotizacion.promo_status,
            "segmento": segmento or "Prospecto",
            "vigencia_hasta": vigencia,
            "mensaje": "Te enviamos la cotización a tu correo.",
        }
    return {
        "codigo": codigo,
        "estado": ESTADO_ESPERANDO,
        "promo_status": cotizacion.promo_status,
        "mensaje": "Un asesor revisa la disponibilidad y te responde por correo.",
    }


@router.get("/solicitudes")
def listar_solicitudes(
    estado: str = "",
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(requiere_rol("asesor", "gerencia")),
):
    consulta = """SELECT s.*, r.producto, r.existencias FROM solicitudes s
                  JOIN referencias r ON r.sku = s.sku"""
    argumentos: list = []
    if estado:
        consulta += " WHERE s.estado = ?"
        argumentos.append(estado)
    consulta += " ORDER BY s.id DESC LIMIT 500"
    return {"solicitudes": [dict(fila) for fila in con.execute(consulta, argumentos)]}


def _solicitud(con: sqlite3.Connection, codigo: str) -> sqlite3.Row:
    fila = con.execute(
        """SELECT s.*, r.producto, r.existencias, r.tiempo_reposicion_dias, r.categoria
           FROM solicitudes s JOIN referencias r ON r.sku = s.sku WHERE s.codigo = ?""",
        (codigo.upper(),),
    ).fetchone()
    if fila is None:
        raise HTTPException(status_code=404, detail="No existe esa solicitud.")
    return fila


@router.get("/solicitudes/{codigo}")
def ver_solicitud(
    codigo: str,
    con: sqlite3.Connection = Depends(conexion),
    _: dict = Depends(requiere_rol("asesor", "gerencia")),
):
    fila = _solicitud(con, codigo)
    historial = con.execute(
        """SELECT fecha_hora, usuario, accion, detalle FROM auditoria
           WHERE tabla = 'solicitudes' AND id_registro = ? ORDER BY id DESC""",
        (fila["codigo"],),
    ).fetchall()
    return {"solicitud": dict(fila), "historial": [dict(h) for h in historial]}


class Confirmacion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    borrador_final: str = Field(min_length=20, max_length=2000)


@router.post("/solicitudes/{codigo}/confirmar")
def confirmar_solicitud(
    codigo: str,
    datos: Confirmacion,
    tareas: BackgroundTasks,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(requiere_rol("asesor", "gerencia")),
):
    """La IA propone; el asesor revisa, corrige y confirma. El precio lo pone la API, no el texto."""
    fila = _solicitud(con, codigo)
    _, parametros = _regla(con)
    momento = config.ahora()
    texto = datos.borrador_final.replace("{nombre}", fila["cliente"].split()[0])
    vigencia = (momento.date() + timedelta(days=int(parametros["vigencia_dias"]))).isoformat()
    with con:
        cambio = con.execute(
            """UPDATE solicitudes SET estado = ?, borrador_final = ?, asesor = ?, hora_respuesta = ?,
                   vigencia_hasta = ? WHERE id = ? AND estado = ?""",
            (ESTADO_CONFIRMADA, texto, usuario["correo"], momento.isoformat(), vigencia, fila["id"], ESTADO_ESPERANDO),
        )
        if cambio.rowcount == 0:
            raise HTTPException(status_code=409, detail="Esta solicitud ya no está esperando al asesor.")
        db.auditar(con, usuario["correo"], "confirmar y enviar", "solicitudes", fila["codigo"])
    tareas.add_task(make.avisar_solicitud, fila["id"], "confirmada")
    return {"codigo": fila["codigo"], "estado": ESTADO_CONFIRMADA, "vigencia_hasta": vigencia}


class Cierre(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    resultado: Resultado
    motivo: str = Field(min_length=2, max_length=60)


@router.post("/solicitudes/{codigo}/cerrar")
def cerrar_solicitud(
    codigo: str,
    datos: Cierre,
    tareas: BackgroundTasks,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(requiere_rol("asesor", "gerencia")),
):
    motivos = MOTIVOS_GANADA if datos.resultado == "ganada" else MOTIVOS_PERDIDA
    if datos.motivo not in motivos:
        raise HTTPException(status_code=422, detail=f"Elige un motivo de la lista: {', '.join(motivos)}.")
    fila = _solicitud(con, codigo)
    with con:
        cambio = con.execute(
            """UPDATE solicitudes SET estado = ?, resultado = ?, motivo = ?, hora_cierre = ?,
                   asesor = COALESCE(asesor, ?) WHERE id = ? AND estado IN (?, ?)""",
            (
                datos.resultado,
                datos.resultado,
                datos.motivo,
                config.ahora().isoformat(),
                usuario["correo"],
                fila["id"],
                ESTADO_RESPONDIDA,
                ESTADO_CONFIRMADA,
            ),
        )
        if cambio.rowcount == 0:
            raise HTTPException(status_code=409, detail="Solo se cierra una cotización respondida o confirmada.")
        if datos.resultado == "ganada":
            # La venta descuenta existencias en la misma transacción; nunca deja existencias negativas.
            descuento = con.execute(
                "UPDATE referencias SET existencias = existencias - ? WHERE sku = ? AND existencias >= ?",
                (fila["cantidad"], fila["sku"], fila["cantidad"]),
            )
            if descuento.rowcount == 0:
                raise HTTPException(
                    status_code=409,
                    detail="No hay existencias suficientes para registrar la venta. Ciérrala cuando llegue la reposición.",
                )
            db.auditar(con, usuario["correo"], "descontar existencias", "referencias", fila["sku"], f"-{fila['cantidad']}")
        db.auditar(con, usuario["correo"], f"cerrar como {datos.resultado}", "solicitudes", fila["codigo"], datos.motivo)
    if fila["codigo_campana"]:
        _revisar_roas(con, tareas)
    return {"codigo": fila["codigo"], "estado": datos.resultado}


def _revisar_roas(con: sqlite3.Connection, tareas: BackgroundTasks) -> None:
    """Después de guardar: si una campaña quedó bajo el umbral de ROAS, Make avisa a gerencia."""
    with con:
        por_avisar = campanas.revisar_alertas(con)
    if por_avisar:
        tareas.add_task(make.avisar_roas_bajo, por_avisar)


@router.get("/tablero")
def tablero(_: dict = Depends(usuario_actual)):
    """Dirección del tablero comercial que el CRM muestra en la sección Tablero."""
    return {"url": config.tablero_url()}


@router.get("/listas")
def listas():
    return {
        "canales": list(CANALES),
        "motivos_ganada": list(MOTIVOS_GANADA),
        "motivos_perdida": list(MOTIVOS_PERDIDA),
    }


# ---------- parámetros (solo gerencia) ----------

class CambioParametro(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valor: str = Field(max_length=40)


@router.get("/parametros")
def ver_parametros(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(requiere_rol("gerencia"))):
    return {"parametros": [dict(fila) for fila in con.execute("SELECT * FROM parametros ORDER BY clave")]}


@router.put("/parametros/{clave}")
def cambiar_parametro(
    clave: str,
    cambio: CambioParametro,
    tareas: BackgroundTasks,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(requiere_rol("gerencia")),
):
    anterior = con.execute("SELECT valor FROM parametros WHERE clave = ?", (clave,)).fetchone()
    if anterior is None:
        raise HTTPException(status_code=404, detail="Ese parámetro no existe.")
    propuestos = db.leer_parametros(con) | {clave: cambio.valor.strip()}
    try:
        precios.Regla.desde_parametros(propuestos)
        cartera.Cortes.desde_parametros(propuestos)
        enteros = ("vigencia_dias", "plazo_recordatorio_min", "plazo_segundo_recordatorio_min",
                   "max_mensajes_seguimiento", "cpa_maximo", "domicilio_cop")
        if any(int(propuestos[c]) < 0 for c in enteros) or int(propuestos["vigencia_dias"]) < 1:
            raise ValueError("entero fuera de rango")
        if Decimal(propuestos["umbral_roas"]) < 0:
            raise ValueError("umbral negativo")
        if propuestos["seguimiento_solo_horario"] not in ("si", "no"):
            raise ValueError("si o no")
    except (ValueError, ArithmeticError, KeyError):
        raise HTTPException(status_code=422, detail="Valor inválido para ese parámetro.") from None
    if propuestos["version_instrucciones"] not in gemini.versiones():
        raise HTTPException(status_code=422, detail="Esa versión de instrucciones no existe en gemini/.")
    with con:
        con.execute("UPDATE parametros SET valor = ? WHERE clave = ?", (cambio.valor.strip(), clave))
        db.auditar(con, usuario["correo"], "cambiar parámetro", "parametros", clave, f"{anterior['valor']} -> {cambio.valor.strip()}")
    if clave in ("umbral_roas", "cpa_maximo"):
        _revisar_roas(con, tareas)
    return {"clave": clave, "valor": cambio.valor.strip()}
