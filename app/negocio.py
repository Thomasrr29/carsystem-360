"""Endpoints del frente de negocio: campañas (Marketing), conocimiento y prueba de la IA
(Contenidos) y cartera (E-Commerce). Las reglas y los roles se validan aquí, como en api.py."""

import sqlite3
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import campanas, cartera, config, db, gemini, make, precios, prueba_ia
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
    regla = precios.Regla.desde_parametros(parametros)
    return {
        "umbral_roas": parametros["umbral_roas"],
        "costo_maximo_referencia": campanas.costo_maximo_referencia(con, regla),
        "campanas": lista,
        "escenario": campanas.escenario_recorte(lista),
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
    cortes = cartera.Cortes.desde_parametros(db.leer_parametros(con))
    return cartera.calcular(con, config.ahora().date(), cortes)
