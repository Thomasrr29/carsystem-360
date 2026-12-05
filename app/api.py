"""Endpoints. Toda regla y todo control de rol vive aquí: ninguna pantalla toca la base."""

import re
import sqlite3
from datetime import timedelta
from decimal import Decimal
from typing import Iterator

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import config, db, make, precios, seguridad
from .listas import CANALES, ESTADO_ESPERANDO, ESTADO_RESPONDIDA, Canal, TipoCliente

router = APIRouter(prefix="/api")

PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PATRON_CAMPANA = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,29}$")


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
    regla, _ = _regla(con)
    hoy = config.ahora().date()
    consulta = "SELECT * FROM referencias r WHERE 1 = 1"
    argumentos: list = []
    if q.strip():
        consulta += " AND (r.sku LIKE ? OR r.producto LIKE ? OR r.categoria LIKE ?)"
        patron = f"%{q.strip()}%"
        argumentos += [patron, patron, patron]
    hay_compatibilidad = con.execute("SELECT COUNT(*) FROM compatibilidad").fetchone()[0] > 0
    filtro_vehiculo = hay_compatibilidad and bool(marca or linea or anio)
    if filtro_vehiculo:
        consulta += """ AND EXISTS (SELECT 1 FROM compatibilidad c WHERE c.sku = r.sku
                        AND (? = '' OR c.marca = ?) AND (? = '' OR c.linea = ?)
                        AND (? IS NULL OR ? BETWEEN c.anio_desde AND c.anio_hasta))"""
        argumentos += [marca, marca, linea, linea, anio, anio]
    consulta += " ORDER BY r.sku"
    es_gerencia = usuario is not None and usuario["rol"] == "gerencia"
    referencias = []
    for fila in con.execute(consulta, argumentos):
        descuento = Decimal(fila["oferta_descuento"])
        item = {
            "sku": fila["sku"],
            "producto": fila["producto"],
            "categoria": fila["categoria"],
            "existencias": fila["existencias"],
            "precio": precios.precio_unitario(fila["costo_promedio_cop"], tipo_cliente, regla, descuento, hoy),
            "en_oferta": precios.oferta_vigente(regla, hoy) and descuento > 0,
        }
        if usuario is not None:
            item |= {"ubicacion": fila["ubicacion"], "stock_minimo": fila["stock_minimo"]}
        if es_gerencia:
            item |= {
                "costo_promedio_cop": fila["costo_promedio_cop"],
                "precio_minimo": precios.precio_minimo(fila["costo_promedio_cop"], regla),
                "oferta_descuento": fila["oferta_descuento"],
            }
        referencias.append(item)
    return {"tipo_cliente": tipo_cliente, "filtro_vehiculo_aplicado": filtro_vehiculo, "referencias": referencias}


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
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict | None = Depends(usuario_opcional),
):
    if usuario is None:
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
    precio = precios.precio_unitario(
        referencia["costo_promedio_cop"], datos.tipo_cliente, regla, Decimal(referencia["oferta_descuento"]), llegada.date()
    )
    hay_existencias = referencia["existencias"] >= datos.cantidad
    vigencia = (llegada.date() + timedelta(days=int(parametros["vigencia_dias"]))).isoformat()

    with con:
        cursor = con.execute(
            """INSERT INTO solicitudes (hora_llegada, registrado_por, cliente, correo, tipo_cliente, canal,
                   codigo_campana, marca, linea, anio, sku, cantidad, comentario, ley_1581,
                   autoriza_seguimiento, estado, respuesta_automatica, precio_unitario, total,
                   vigencia_hasta, hora_respuesta, version_instrucciones)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)""",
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

    if hay_existencias:
        tareas.add_task(make.avisar_solicitud, id_solicitud, "respuesta_automatica")
        return {
            "codigo": codigo,
            "estado": ESTADO_RESPONDIDA,
            "precio_unitario": precio,
            "total": precio * datos.cantidad,
            "vigencia_hasta": vigencia,
            "mensaje": "Te enviamos la cotización a tu correo.",
        }
    return {
        "codigo": codigo,
        "estado": ESTADO_ESPERANDO,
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
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(requiere_rol("gerencia")),
):
    anterior = con.execute("SELECT valor FROM parametros WHERE clave = ?", (clave,)).fetchone()
    if anterior is None:
        raise HTTPException(status_code=404, detail="Ese parámetro no existe.")
    propuestos = db.leer_parametros(con) | {clave: cambio.valor.strip()}
    try:
        regla = precios.Regla.desde_parametros(propuestos)
        int(propuestos["vigencia_dias"])
        int(propuestos["plazo_recordatorio_min"])
    except (ValueError, ArithmeticError):
        raise HTTPException(status_code=422, detail="Valor inválido para ese parámetro.") from None
    if not (0 <= regla.margen_minimo <= regla.margen_taller and regla.margen_minimo <= regla.margen_particular):
        raise HTTPException(status_code=422, detail="Los márgenes no pueden quedar por debajo del margen mínimo.")
    with con:
        con.execute("UPDATE parametros SET valor = ? WHERE clave = ?", (cambio.valor.strip(), clave))
        db.auditar(con, usuario["correo"], "cambiar parámetro", "parametros", clave, f"{anterior['valor']} -> {cambio.valor.strip()}")
    return {"clave": clave, "valor": cambio.valor.strip()}
