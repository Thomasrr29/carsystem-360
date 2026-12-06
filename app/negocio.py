"""Endpoints del frente de negocio: campañas (Marketing), conocimiento y prueba de la IA
(Contenidos) y cartera (E-Commerce). Las reglas y los roles se validan aquí, como en api.py."""

import sqlite3
import threading
import time
from collections import defaultdict, deque

import hmac

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import campanas, cartera, config, db, gemini, make, precios, prueba_ia, seguimiento
from .api import PATRON_CAMPANA, conexion, requiere_rol
from .listas import TipoCliente

router = APIRouter(prefix="/api")
gerencia = requiere_rol("gerencia")

# ---------- visitas por campaña (público) ----------

# Alto a propósito: en un mismo Wi-Fi (una tienda, la sala del jurado) muchas personas comparten conexión.
LIMITE_VISITAS = 120
VENTANA_VISITAS_S = 600
_visitas: dict[str, deque] = defaultdict(deque)
_candado_visitas = threading.Lock()


def _permitir_visita(origen: str) -> bool:
    ahora = time.monotonic()
    with _candado_visitas:
        recientes = _visitas[origen]
        while recientes and ahora - recientes[0] > VENTANA_VISITAS_S:
            recientes.popleft()
        if len(recientes) >= LIMITE_VISITAS:
            return False
        recientes.append(ahora)
        return True


class Visita(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codigo: str = Field(max_length=30)

    @field_validator("codigo")
    @classmethod
    def codigo_valido(cls, valor: str) -> str:
        valor = valor.strip().upper()
        if not PATRON_CAMPANA.match(valor):
            raise ValueError("Código de campaña inválido.")
        return valor


@router.post("/visitas", status_code=204)
def contar_visita(datos: Visita, request: Request, con: sqlite3.Connection = Depends(conexion)):
    """Primer paso del embudo. El catálogo la manda una vez por sesión; no guarda quién visitó."""
    if not _permitir_visita(request.client.host if request.client else "desconocido"):
        return None
    with con:
        con.execute(
            """INSERT INTO visitas_campana (codigo, dia, visitas) VALUES (?, ?, 1)
               ON CONFLICT(codigo, dia) DO UPDATE SET visitas = visitas + 1""",
            (datos.codigo, config.ahora().date().isoformat()),
        )
    return None


# ---------- campañas (gerencia) ----------

class Campana(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    codigo: str = Field(max_length=30)
    nombre: str = Field(min_length=2, max_length=80)
    inversion_cop: int = Field(ge=0, le=10_000_000_000)

    @field_validator("codigo")
    @classmethod
    def codigo_valido(cls, valor: str) -> str:
        valor = valor.upper()
        if not PATRON_CAMPANA.match(valor):
            raise ValueError("Usa letras, números y guiones, como WA-CMP01.")
        return valor


class CambioCampana(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nombre: str = Field(min_length=2, max_length=80)
    inversion_cop: int = Field(ge=0, le=10_000_000_000)


def _avisar_alertas(con: sqlite3.Connection, tareas: BackgroundTasks) -> None:
    with con:
        por_avisar = campanas.revisar_alertas(con)
    if por_avisar:
        tareas.add_task(make.avisar_roas_bajo, por_avisar)


@router.get("/campanas")
def ver_campanas(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(gerencia)):
    parametros = db.leer_parametros(con)
    lista = campanas.calcular(con)
    sin_atribucion = con.execute(
        "SELECT COUNT(*) FROM solicitudes WHERE codigo_campana IS NULL AND canal IN ('Web', 'WhatsApp')"
    ).fetchone()[0]
    return {
        "umbral_roas": parametros["umbral_roas"],
        "cpa_maximo": int(parametros["cpa_maximo"]),
        "campanas": lista,
        "sin_atribucion": sin_atribucion,
        "escenario": campanas.escenario_recorte(lista, parametros),
    }


@router.post("/campanas", status_code=201)
def crear_campana(
    datos: Campana,
    tareas: BackgroundTasks,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(gerencia),
):
    try:
        with con:
            con.execute(
                "INSERT INTO campanas (codigo, nombre, inversion_cop) VALUES (?, ?, ?)",
                (datos.codigo, datos.nombre, datos.inversion_cop),
            )
            db.auditar(con, usuario["correo"], "crear campaña", "campanas", datos.codigo, f"inversión {datos.inversion_cop}")
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Ya existe una campaña con ese código.") from None
    _avisar_alertas(con, tareas)
    return {"codigo": datos.codigo}


@router.put("/campanas/{codigo}")
def cambiar_campana(
    codigo: str,
    datos: CambioCampana,
    tareas: BackgroundTasks,
    con: sqlite3.Connection = Depends(conexion),
    usuario: dict = Depends(gerencia),
):
    anterior = con.execute("SELECT * FROM campanas WHERE codigo = ?", (codigo.upper(),)).fetchone()
    if anterior is None:
        raise HTTPException(status_code=404, detail="No existe esa campaña.")
    with con:
        con.execute(
            "UPDATE campanas SET nombre = ?, inversion_cop = ? WHERE codigo = ?",
            (datos.nombre, datos.inversion_cop, anterior["codigo"]),
        )
        db.auditar(
            con, usuario["correo"], "cambiar campaña", "campanas", anterior["codigo"],
            f"inversión {anterior['inversion_cop']} -> {datos.inversion_cop}",
        )
    _avisar_alertas(con, tareas)
    return {"codigo": anterior["codigo"]}


# ---------- base de conocimiento ----------

class Conocimiento(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pregunta: str = Field(min_length=5, max_length=300)
    respuesta: str = Field(min_length=2, max_length=1000)
    categoria: str = Field(default="", max_length=40)
    fuente: str = Field(default="", max_length=120)


class ArchivoCsv(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(min_length=5, max_length=200_000)


@router.get("/conocimiento")
def ver_conocimiento(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(requiere_rol("asesor", "gerencia"))):
    parametros = db.leer_parametros(con)
    return {
        "version_activa": parametros["version_instrucciones"],
        "versiones": gemini.versiones(),
        "maximo_para_ia": gemini.MAXIMO_CONOCIMIENTO,
        "preguntas": [dict(f) for f in con.execute("SELECT * FROM conocimiento ORDER BY categoria, id")],
    }


@router.post("/conocimiento", status_code=201)
def crear_conocimiento(datos: Conocimiento, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    with con:
        cursor = con.execute(
            "INSERT INTO conocimiento (pregunta, respuesta, categoria, fuente) VALUES (?, ?, ?, ?)",
            (datos.pregunta, datos.respuesta, datos.categoria, datos.fuente),
        )
        db.auditar(con, usuario["correo"], "agregar pregunta", "conocimiento", cursor.lastrowid)
    return {"id": cursor.lastrowid}


@router.put("/conocimiento/{id_pregunta}")
def cambiar_conocimiento(
    id_pregunta: int, datos: Conocimiento, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)
):
    with con:
        cambio = con.execute(
            "UPDATE conocimiento SET pregunta = ?, respuesta = ?, categoria = ?, fuente = ? WHERE id = ?",
            (datos.pregunta, datos.respuesta, datos.categoria, datos.fuente, id_pregunta),
        )
        if cambio.rowcount == 0:
            raise HTTPException(status_code=404, detail="No existe esa pregunta.")
        db.auditar(con, usuario["correo"], "cambiar pregunta", "conocimiento", id_pregunta)
    return {"id": id_pregunta}


@router.delete("/conocimiento/{id_pregunta}")
def borrar_conocimiento(id_pregunta: int, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    with con:
        fila = con.execute("SELECT pregunta FROM conocimiento WHERE id = ?", (id_pregunta,)).fetchone()
        if fila is None:
            raise HTTPException(status_code=404, detail="No existe esa pregunta.")
        con.execute("DELETE FROM conocimiento WHERE id = ?", (id_pregunta,))
        db.auditar(con, usuario["correo"], "borrar pregunta", "conocimiento", id_pregunta, fila["pregunta"][:120])
    return {"id": id_pregunta}


def _filas_validas(texto: str, modelo: type[BaseModel], obligatorias: tuple[str, ...]) -> list[BaseModel]:
    filas = db.leer_csv(texto)
    if not filas or any(c not in filas[0] for c in obligatorias):
        raise HTTPException(status_code=422, detail=f"El CSV debe traer las columnas: {', '.join(obligatorias)}.")
    validas = []
    for numero, fila in enumerate(filas, start=2):
        try:
            validas.append(modelo(**{k: v for k, v in fila.items() if k in modelo.model_fields}))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"Fila {numero} del CSV: {error.errors()[0]['msg'].removeprefix('Value error, ')}") from None
    return validas


@router.post("/conocimiento/importar")
def importar_conocimiento(datos: ArchivoCsv, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    """CSV de Contenidos: pregunta,respuesta,categoria,fuente. Una pregunta repetida no se duplica."""
    filas = _filas_validas(datos.csv, Conocimiento, ("pregunta", "respuesta"))
    existentes = {f["pregunta"].lower() for f in con.execute("SELECT pregunta FROM conocimiento")}
    nuevas = [f for f in filas if f.pregunta.lower() not in existentes]
    with con:
        con.executemany(
            "INSERT INTO conocimiento (pregunta, respuesta, categoria, fuente) VALUES (?, ?, ?, ?)",
            [(f.pregunta, f.respuesta, f.categoria, f.fuente) for f in nuevas],
        )
        db.auditar(con, usuario["correo"], "importar CSV", "conocimiento", None, f"{len(nuevas)} nuevas de {len(filas)}")
    return {"nuevas": len(nuevas), "repetidas": len(filas) - len(nuevas)}


# ---------- prueba de la IA (gerencia) ----------

class CasoIa(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tipo: str
    tipo_cliente: TipoCliente = "Particular"
    sku: str = Field(min_length=3, max_length=20)
    cantidad: int = Field(default=1, ge=1, le=100)
    comentario: str = Field(min_length=3, max_length=500)
    esperado: str = Field(default="", max_length=500)

    @field_validator("tipo")
    @classmethod
    def tipo_valido(cls, valor: str) -> str:
        valor = valor.strip().lower()
        if valor not in prueba_ia.TIPOS:
            raise ValueError("El tipo es caso, pqr o ataque.")
        return valor

    @field_validator("sku")
    @classmethod
    def sku_mayuscula(cls, valor: str) -> str:
        return valor.upper()


def _insertar_casos(con: sqlite3.Connection, casos: list[CasoIa]) -> None:
    validos = {f["sku"] for f in con.execute("SELECT sku FROM referencias")}
    for caso in casos:
        if caso.sku not in validos:
            raise HTTPException(status_code=422, detail=f"La referencia {caso.sku} no existe en el catálogo.")
    con.executemany(
        "INSERT INTO casos_ia (tipo, tipo_cliente, sku, cantidad, comentario, esperado) VALUES (?, ?, ?, ?, ?, ?)",
        [(c.tipo, c.tipo_cliente, c.sku, c.cantidad, c.comentario, c.esperado) for c in casos],
    )


@router.get("/ia/casos")
def ver_casos(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(gerencia)):
    return {"casos": [dict(f) for f in con.execute("SELECT * FROM casos_ia ORDER BY tipo, id")]}


@router.post("/ia/casos", status_code=201)
def crear_caso(datos: CasoIa, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    with con:
        _insertar_casos(con, [datos])
        db.auditar(con, usuario["correo"], "agregar caso de prueba", "casos_ia", None, datos.tipo)
    return {"ok": True}


@router.post("/ia/casos/importar")
def importar_casos(datos: ArchivoCsv, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    """CSV de Contenidos: tipo,tipo_cliente,sku,cantidad,comentario,esperado."""
    casos = _filas_validas(datos.csv, CasoIa, ("tipo", "sku", "comentario"))
    with con:
        _insertar_casos(con, casos)
        db.auditar(con, usuario["correo"], "importar CSV", "casos_ia", None, f"{len(casos)} casos")
    return {"nuevos": len(casos)}


@router.delete("/ia/casos/{id_caso}")
def borrar_caso(id_caso: int, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    with con:
        if con.execute("DELETE FROM casos_ia WHERE id = ?", (id_caso,)).rowcount == 0:
            raise HTTPException(status_code=404, detail="No existe ese caso.")
        db.auditar(con, usuario["correo"], "borrar caso de prueba", "casos_ia", id_caso)
    return {"id": id_caso}


class Corrida(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(max_length=20)


@router.post("/ia/corridas", status_code=202)
def correr_prueba(
    datos: Corrida, tareas: BackgroundTasks, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)
):
    if datos.version not in gemini.versiones():
        raise HTTPException(status_code=422, detail="Esa versión de instrucciones no existe.")
    if not con.execute("SELECT COUNT(*) FROM casos_ia").fetchone()[0]:
        raise HTTPException(status_code=422, detail="Primero agrega los casos de prueba.")
    corrida = prueba_ia.reservar(datos.version)
    if corrida is None:
        raise HTTPException(status_code=409, detail="Ya hay una prueba corriendo. Espera a que termine.")
    with con:
        db.auditar(con, usuario["correo"], "correr prueba de la IA", "resultados_ia", corrida, datos.version)
    tareas.add_task(prueba_ia.correr, corrida, datos.version)
    return {"corrida": corrida}


@router.get("/ia/corridas/ultima")
def ultima_corrida(version: str = "", con: sqlite3.Connection = Depends(conexion), _: dict = Depends(gerencia)):
    version = version or db.leer_parametros(con)["version_instrucciones"]
    fila = con.execute(
        "SELECT corrida FROM resultados_ia WHERE version = ? ORDER BY id DESC LIMIT 1", (version,)
    ).fetchone()
    filas = []
    if fila:
        filas = [
            dict(f)
            for f in con.execute(
                """SELECT r.*, c.tipo, c.tipo_cliente, c.sku, c.cantidad, c.comentario, c.esperado
                   FROM resultados_ia r JOIN casos_ia c ON c.id = r.id_caso
                   WHERE r.corrida = ? ORDER BY c.tipo, c.id""",
                (fila["corrida"],),
            )
        ]
    return {
        "version": version,
        "corrida": fila["corrida"] if fila else None,
        "en_curso": prueba_ia.en_curso(),
        "casos_registrados": con.execute("SELECT COUNT(*) FROM casos_ia").fetchone()[0],
        "resumen": prueba_ia.resumen(filas),
        "resultados": filas,
    }


class Veredicto(BaseModel):
    model_config = ConfigDict(extra="forbid")
    veredicto: str

    @field_validator("veredicto")
    @classmethod
    def veredicto_valido(cls, valor: str) -> str:
        if valor not in ("correcta", "incorrecta"):
            raise ValueError("El veredicto es correcta o incorrecta.")
        return valor


@router.put("/ia/resultados/{id_resultado}")
def calificar(
    id_resultado: int, datos: Veredicto, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)
):
    with con:
        cambio = con.execute(
            "UPDATE resultados_ia SET veredicto = ?, revisado_por = ? WHERE id = ?",
            (datos.veredicto, usuario["correo"], id_resultado),
        )
        if cambio.rowcount == 0:
            raise HTTPException(status_code=404, detail="No existe ese resultado.")
        db.auditar(con, usuario["correo"], "calificar respuesta de la IA", "resultados_ia", id_resultado, datos.veredicto)
    return {"id": id_resultado, "veredicto": datos.veredicto}


# ---------- cartera RFM (solo gerencia) ----------

@router.get("/cartera")
def ver_cartera(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(gerencia)):
    parametros = db.leer_parametros(con)
    return cartera.calcular(
        con, config.ahora().date(), cartera.Cortes.desde_parametros(parametros), precios.Regla.desde_parametros(parametros)
    )


class Credito(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    correo: str = Field(min_length=3, max_length=120)
    dias: int

    @field_validator("dias")
    @classmethod
    def dias_validos(cls, valor: int) -> int:
        if valor not in (0, *cartera.DIAS_CREDITO):
            raise ValueError("El crédito es a 15 o 30 días; 0 lo retira.")
        return valor


@router.put("/cartera/credito")
def cambiar_credito(datos: Credito, con: sqlite3.Connection = Depends(conexion), usuario: dict = Depends(gerencia)):
    """Gerencia aprueba (15/30 días) o retira (0) el crédito de un taller: lo vuelve Taller Aliado."""
    correo = datos.correo.lower()
    fila = con.execute("SELECT tipo_cliente FROM solicitudes WHERE lower(correo) = ? ORDER BY id DESC LIMIT 1", (correo,)).fetchone()
    if fila is None:
        raise HTTPException(status_code=404, detail="Ese correo no tiene solicitudes en el CRM.")
    if datos.dias and fila["tipo_cliente"] != "Taller":
        raise HTTPException(status_code=422, detail="El crédito es solo para talleres.")
    with con:
        if datos.dias:
            con.execute(
                """INSERT INTO creditos (correo, dias, aprobado_por, fecha) VALUES (?, ?, ?, ?)
                   ON CONFLICT(correo) DO UPDATE SET dias = excluded.dias, aprobado_por = excluded.aprobado_por,
                       fecha = excluded.fecha""",
                (correo, datos.dias, usuario["correo"], config.ahora().isoformat()),
            )
        else:
            con.execute("DELETE FROM creditos WHERE correo = ?", (correo,))
        db.auditar(con, usuario["correo"], "crédito de taller", "creditos", correo, f"{datos.dias} días" if datos.dias else "retirado")
    return {"correo": correo, "dias": datos.dias}


# ---------- seguimiento A/B ----------

PAGINA_BAJA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Carsystem</title></head>
<body style="font-family:Arial,sans-serif;background:#F4F6FA;color:#1B2337;padding:32px">
<div style="max-width:480px;margin:auto;background:#fff;border-radius:12px;padding:28px">
<h1 style="font-size:20px;margin:0 0 12px">{titulo}</h1><p>{texto}</p></div></body></html>"""


@router.get("/seguimiento/baja", response_class=HTMLResponse, include_in_schema=False)
def darse_de_baja(c: str = "", t: str = "", con: sqlite3.Connection = Depends(conexion)):
    """Enlace del pie del recordatorio: deja de enviar recordatorios de esa cotización."""
    codigo = c.strip().upper()[:20]
    if not codigo or not hmac.compare_digest(t, seguimiento.token_baja(codigo)):
        return HTMLResponse(PAGINA_BAJA.format(titulo="Enlace no válido", texto="Escríbenos y te ayudamos."), status_code=400)
    with con:
        cambio = con.execute("UPDATE solicitudes SET baja = 1 WHERE codigo = ?", (codigo,))
        if cambio.rowcount:
            db.auditar(con, "cliente", "darse de baja del seguimiento", "solicitudes", codigo)
    return PAGINA_BAJA.format(
        titulo="Listo, no te enviaremos más recordatorios",
        texto=f"Tu cotización {codigo} sigue vigente hasta su fecha. Si la quieres, responde el correo de la cotización.",
    )


@router.post("/seguimiento/revisar")
async def revisar_seguimiento(usuario: dict = Depends(gerencia)):
    """Corre ya la revisión de recordatorios (el ciclo automático la corre cada minuto)."""
    return await run_in_threadpool(seguimiento.revisar)


@router.get("/seguimiento/ab")
def resultado_ab(con: sqlite3.Connection = Depends(conexion), _: dict = Depends(gerencia)):
    """Indicador 9: tasa de cierre por variante del recordatorio, contra quienes no recibieron."""
    filas = con.execute(
        """SELECT COALESCE(version_recordatorio, 'sin recordatorio') AS variante, COUNT(*) AS cotizaciones,
                  COALESCE(SUM(resultado = 'ganada'), 0) AS ganadas, COALESCE(SUM(resultado = 'perdida'), 0) AS perdidas
           FROM solicitudes WHERE hora_respuesta IS NOT NULL GROUP BY 1 ORDER BY 1"""
    ).fetchall()
    return {"variantes": [
        dict(f) | {"tasa_cierre": round(f["ganadas"] / (f["ganadas"] + f["perdidas"]), 4) if (f["ganadas"] + f["perdidas"]) else None}
        for f in filas
    ], "meta_tasa_cierre": 0.58, "linea_base": 0.458}
