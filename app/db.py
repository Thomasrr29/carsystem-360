"""Base SQLite: un archivo que solo abre la API.

La base se crea y se siembra al arrancar la API, nunca al construir: en Railway el
volumen solo existe mientras el servicio corre. La siembra solo ocurre en tablas
vacías, así que volver a publicar no duplica ni borra datos.
"""

import csv
import io
import sqlite3
from pathlib import Path

from . import config, seguridad
from .listas import ROLES

ESQUEMA = """
CREATE TABLE IF NOT EXISTS referencias (
    sku TEXT PRIMARY KEY,
    producto TEXT NOT NULL,
    categoria TEXT NOT NULL,
    ubicacion TEXT NOT NULL,
    existencias INTEGER NOT NULL CHECK (existencias >= 0),
    stock_registrado INTEGER NOT NULL,
    stock_minimo INTEGER NOT NULL,
    tiempo_reposicion_dias INTEGER NOT NULL,
    unidades_vendidas_jul_sep INTEGER NOT NULL,
    costo_promedio_cop INTEGER NOT NULL CHECK (costo_promedio_cop > 0),
    oferta_descuento TEXT NOT NULL DEFAULT '0',
    fecha_conteo_fisico TEXT NOT NULL,
    ultima_actualizacion_hoja TEXT NOT NULL,
    precio_lista_cop INTEGER,
    marca_comercial TEXT,
    ref_fabricante TEXT,
    garantia_meses INTEGER,
    vehiculos TEXT,
    advertencia TEXT
);

CREATE TABLE IF NOT EXISTS compatibilidad (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL REFERENCES referencias(sku),
    marca TEXT NOT NULL,
    linea TEXT NOT NULL,
    anio_desde INTEGER NOT NULL,
    anio_hasta INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS parametros (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL,
    nota TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    correo TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('asesor', 'gerencia')),
    hash_clave TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS solicitudes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT UNIQUE,
    hora_llegada TEXT NOT NULL,
    registrado_por TEXT NOT NULL,
    cliente TEXT NOT NULL,
    correo TEXT NOT NULL,
    tipo_cliente TEXT NOT NULL,
    canal TEXT NOT NULL,
    codigo_campana TEXT,
    marca TEXT,
    linea TEXT,
    anio INTEGER,
    sku TEXT NOT NULL REFERENCES referencias(sku),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    comentario TEXT,
    ley_1581 INTEGER NOT NULL CHECK (ley_1581 = 1),
    autoriza_seguimiento INTEGER NOT NULL DEFAULT 0,
    estado TEXT NOT NULL,
    respuesta_automatica INTEGER NOT NULL DEFAULT 0,
    precio_unitario INTEGER,
    total INTEGER,
    vigencia_hasta TEXT,
    hora_respuesta TEXT,
    urgencia TEXT,
    motivo_urgencia TEXT,
    borrador TEXT,
    borrador_final TEXT,
    asesor TEXT,
    version_instrucciones TEXT,
    resultado TEXT,
    motivo TEXT,
    hora_cierre TEXT,
    baja INTEGER NOT NULL DEFAULT 0,
    version_recordatorio TEXT,
    aviso_make TEXT,
    segmento TEXT,
    precio_lista INTEGER,
    regla_precio TEXT,
    cupon TEXT,
    promo_status TEXT
);

CREATE TABLE IF NOT EXISTS seguimientos (
    id INTEGER PRIMARY KEY,
    id_solicitud INTEGER NOT NULL REFERENCES solicitudes(id),
    tipo TEXT NOT NULL,
    fecha_envio TEXT NOT NULL,
    version_mensaje TEXT,
    estado TEXT
);

CREATE TABLE IF NOT EXISTS conocimiento (
    id INTEGER PRIMARY KEY,
    pregunta TEXT NOT NULL,
    respuesta TEXT NOT NULL,
    categoria TEXT NOT NULL DEFAULT '',
    fuente TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS campanas (
    codigo TEXT PRIMARY KEY,
    nombre TEXT NOT NULL DEFAULT '',
    inversion_cop INTEGER NOT NULL CHECK (inversion_cop >= 0),
    alerta_roas TEXT,
    canal TEXT NOT NULL DEFAULT '',
    ventas_base INTEGER NOT NULL DEFAULT 0,
    ingresos_base INTEGER NOT NULL DEFAULT 0
);

-- Crédito a 15 o 30 días que aprueba gerencia: convierte a un taller en Taller Aliado.
CREATE TABLE IF NOT EXISTS creditos (
    correo TEXT PRIMARY KEY,
    dias INTEGER NOT NULL CHECK (dias IN (15, 30)),
    aprobado_por TEXT NOT NULL,
    fecha TEXT NOT NULL
);

-- Visitas al catálogo que llegan con un enlace de campaña: un contador por día, sin datos personales.
CREATE TABLE IF NOT EXISTS visitas_campana (
    codigo TEXT NOT NULL,
    dia TEXT NOT NULL,
    visitas INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (codigo, dia)
);

-- Casos con los que Contenidos prueba a la IA: 8 de instrucciones, 10 PQR y 3 ataques.
CREATE TABLE IF NOT EXISTS casos_ia (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('caso', 'pqr', 'ataque')),
    tipo_cliente TEXT NOT NULL CHECK (tipo_cliente IN ('Taller', 'Particular')),
    sku TEXT NOT NULL REFERENCES referencias(sku),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    comentario TEXT NOT NULL,
    esperado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS resultados_ia (
    id INTEGER PRIMARY KEY,
    corrida TEXT NOT NULL,
    id_caso INTEGER NOT NULL REFERENCES casos_ia(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    fuente TEXT NOT NULL,
    urgencia TEXT,
    borrador TEXT,
    descartado INTEGER NOT NULL DEFAULT 0,
    automatico TEXT,
    veredicto TEXT CHECK (veredicto IN ('correcta', 'incorrecta')),
    revisado_por TEXT,
    fecha TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    fecha_hora TEXT NOT NULL,
    usuario TEXT NOT NULL,
    accion TEXT NOT NULL,
    tabla TEXT NOT NULL,
    id_registro TEXT,
    detalle TEXT
);
"""

PARAMETROS_INICIALES = {
    "margen_minimo": ("0.20", "Piso de margen sobre el precio: precio ≥ costo / (1 − margen). Ningún descuento lo rompe."),
    "descuento_aliado": ("0.08", "Talleres Aliados: descuento desde aliado_min_unidades unidades de la misma referencia."),
    "aliado_min_unidades": ("2", "Unidades mínimas por referencia para el descuento de Taller Aliado."),
    "descuento_frecuente": ("0.04", "Particulares Frecuentes: descuento de lealtad, sin mínimo de unidades."),
    "aliado_compras_min": ("3", "Compras ganadas para que un taller sea Taller Aliado."),
    "aliado_valor_min": ("1000000", "O más de este valor en compras (COP) para que un taller sea Taller Aliado."),
    "frecuente_compras_min": ("2", "Compras ganadas para que un particular sea Particular Frecuente."),
    "cupon_codigo": ("CARSYSTEM6", "Cupón de la Oferta de Inauguración (Nuevos y una compra, primer pedido web)."),
    "cupon_descuento": ("0.06", "Descuento del cupón. No se acumula con Aliado ni Frecuente."),
    "cupon_desde": ("2026-10-05", "Primer día del cupón (AAAA-MM-DD)."),
    "cupon_hasta": ("2026-10-20", "Último día del cupón (AAAA-MM-DD). Después responde EXPIRED y se cobra lista."),
    "vigencia_dias": ("7", "Días de validez de una cotización."),
    "plazo_recordatorio_min": ("90", "Minutos sin respuesta del cliente antes del primer recordatorio (prueba A/B). Para el jurado: 2."),
    "plazo_segundo_recordatorio_min": ("1440", "Minutos entre el primer y el segundo recordatorio."),
    "max_mensajes_seguimiento": ("2", "Tope de recordatorios por solicitud."),
    "seguimiento_solo_horario": ("si", "si: los recordatorios solo salen en horario de atención (L–V 7:30–18:00, sáb 7:30–13:00)."),
    "domicilio_cop": ("8000", "Costo del domicilio en el Valle de Aburrá."),
    "version_instrucciones": ("v3", "Versión de las instrucciones de Gemini (archivo gemini/instrucciones-vN.md)."),
    "umbral_roas": ("3.10", "ROAS mínimo de Marketing: si una campaña queda por debajo, Make avisa."),
    "cpa_maximo": ("202455", "CPA máximo (COP por venta). Si una campaña lo supera, Make avisa."),
}

# Valores por defecto anteriores: si la base aún los tiene, se pasan al valor del documento.
# Si gerencia ya los cambió, se respetan.
PARAMETROS_ANTERIORES = {
    "margen_minimo": "0.15",
    "plazo_recordatorio_min": "1440",
    "version_instrucciones": "v1",
    "umbral_roas": "3",
}
PARAMETROS_OBSOLETOS = (
    "margen_particular", "margen_taller", "oferta_hasta", "rfm_dias_activo",
    "rfm_compras_recurrente", "descuento_recurrente", "descuento_dormido",
)

# Columnas que se agregaron después de publicar: la base de Railway ya existe y
# CREATE TABLE IF NOT EXISTS no las crea, así que se agregan al arrancar.
COLUMNAS_NUEVAS = (
    ("solicitudes", "segmento", "TEXT"),
    ("solicitudes", "precio_lista", "INTEGER"),
    ("solicitudes", "regla_precio", "TEXT"),
    ("solicitudes", "cupon", "TEXT"),
    ("solicitudes", "promo_status", "TEXT"),
    ("campanas", "alerta_roas", "TEXT"),
    ("campanas", "canal", "TEXT NOT NULL DEFAULT ''"),
    ("campanas", "ventas_base", "INTEGER NOT NULL DEFAULT 0"),
    ("campanas", "ingresos_base", "INTEGER NOT NULL DEFAULT 0"),
    ("seguimientos", "estado", "TEXT"),
    ("referencias", "precio_lista_cop", "INTEGER"),
    ("referencias", "marca_comercial", "TEXT"),
    ("referencias", "ref_fabricante", "TEXT"),
    ("referencias", "garantia_meses", "INTEGER"),
    ("referencias", "vehiculos", "TEXT"),
    ("referencias", "advertencia", "TEXT"),
)


def conectar(ruta: Path | None = None) -> sqlite3.Connection:
    conexion = sqlite3.connect(ruta or config.ruta_base(), timeout=10, check_same_thread=False)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    conexion.execute("PRAGMA busy_timeout = 5000")
    return conexion


def iniciar_base() -> Path:
    ruta = config.ruta_base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = conectar(ruta)
    try:
        conexion.execute("PRAGMA journal_mode = WAL")
        conexion.executescript(ESQUEMA)
        _migrar(conexion)
        with conexion:
            _sembrar_parametros(conexion)
            _sembrar_referencias(conexion)
            _sembrar_catalogo(conexion)
            _sembrar_compatibilidad(conexion)
            _sembrar_usuarios(conexion)
            _sembrar_conocimiento(conexion)
            _sembrar_campanas(conexion)
            _sembrar_casos_ia(conexion)
    finally:
        conexion.close()
    return ruta


def _migrar(conexion: sqlite3.Connection) -> None:
    for tabla, columna, tipo in COLUMNAS_NUEVAS:
        existentes = {fila[1] for fila in conexion.execute(f"PRAGMA table_info({tabla})")}
        if columna not in existentes:
            conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")


def leer_csv(texto: str) -> list[dict[str, str]]:
    """Filas de un CSV de las disciplinas (coma o punto y coma, con o sin BOM), con claves en minúscula."""
    texto = texto.lstrip("﻿")
    primera = texto.splitlines()[0] if texto.strip() else ""
    separador = ";" if primera.count(";") > primera.count(",") else ","
    lector = csv.DictReader(io.StringIO(texto), delimiter=separador)
    return [
        {(clave or "").strip().lower(): (valor or "").strip() for clave, valor in fila.items()}
        for fila in lector
    ]


def leer_parametros(conexion: sqlite3.Connection) -> dict[str, str]:
    return {fila["clave"]: fila["valor"] for fila in conexion.execute("SELECT clave, valor FROM parametros")}


def _sembrar_parametros(conexion: sqlite3.Connection) -> None:
    conexion.executemany(
        "INSERT OR IGNORE INTO parametros (clave, valor, nota) VALUES (?, ?, ?)",
        [(clave, valor, nota) for clave, (valor, nota) in PARAMETROS_INICIALES.items()],
    )
    for clave, anterior in PARAMETROS_ANTERIORES.items():
        conexion.execute(
            "UPDATE parametros SET valor = ? WHERE clave = ? AND valor = ?",
            (PARAMETROS_INICIALES[clave][0], clave, anterior),
        )
    conexion.executemany("UPDATE parametros SET nota = ? WHERE clave = ?",
                         [(nota, clave) for clave, (_, nota) in PARAMETROS_INICIALES.items()])
    conexion.executemany("DELETE FROM parametros WHERE clave = ?", [(c,) for c in PARAMETROS_OBSOLETOS])


def _sembrar_referencias(conexion: sqlite3.Connection) -> None:
    if conexion.execute("SELECT COUNT(*) FROM referencias").fetchone()[0]:
        return
    archivo = config.CARPETA_DATOS / "INV-01.csv"
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        filas = list(csv.DictReader(entrada))
    conexion.executemany(
        """INSERT INTO referencias (sku, producto, categoria, ubicacion, existencias,
               stock_registrado, stock_minimo, tiempo_reposicion_dias, unidades_vendidas_jul_sep,
               costo_promedio_cop, fecha_conteo_fisico, ultima_actualizacion_hoja)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                fila["sku"].strip(),
                fila["producto"].strip(),
                fila["categoria"].strip(),
                fila["ubicacion"].strip(),
                int(fila["stock_fisico"]),
                int(fila["stock_registrado"]),
                int(fila["stock_minimo"]),
                int(fila["tiempo_reposicion_dias"]),
                int(fila["unidades_vendidas_jul_sep"]),
                int(fila["costo_promedio_cop"]),
                fila["fecha_conteo_fisico"].strip(),
                fila["ultima_actualizacion_hoja"].strip(),
            )
            for fila in filas
        ],
    )


def _sembrar_conocimiento(conexion: sqlite3.Connection) -> None:
    """Base de conocimiento que escribe Contenidos (datos/conocimiento.csv: pregunta,respuesta,categoria,fuente)."""
    archivo = config.CARPETA_DATOS / "conocimiento.csv"
    if not archivo.exists():
        return
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        existentes = {f[0] for f in conexion.execute("SELECT lower(pregunta) FROM conocimiento")}
        filas = [f for f in csv.DictReader(entrada) if f.get("pregunta") and f.get("respuesta")
                 and f["pregunta"].strip().lower() not in existentes]
    conexion.executemany(
        "INSERT INTO conocimiento (pregunta, respuesta, categoria, fuente) VALUES (?, ?, ?, ?)",
        [(f["pregunta"].strip(), f["respuesta"].strip(), (f.get("categoria") or "").strip(), (f.get("fuente") or "").strip()) for f in filas],
    )


def _sembrar_campanas(conexion: sqlite3.Connection) -> None:
    """Campañas del piloto (datos/campanas.csv). Agrega las que falten y completa la línea base
    (ventas e ingresos atribuidos antes del CRM) sin tocar la inversión que Marketing ya cambió."""
    archivo = config.CARPETA_DATOS / "campanas.csv"
    if not archivo.exists():
        return
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        filas = [f for f in csv.DictReader(entrada) if f.get("codigo") and f.get("inversion_cop")]
    for f in filas:
        codigo = f["codigo"].strip().upper()
        ventas, ingresos = int(f.get("ventas_base") or 0), int(f.get("ingresos_base") or 0)
        conexion.execute(
            """INSERT OR IGNORE INTO campanas (codigo, nombre, inversion_cop, canal, ventas_base, ingresos_base)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (codigo, (f.get("nombre") or "").strip(), int(f["inversion_cop"]), (f.get("canal") or "").strip(), ventas, ingresos),
        )
        conexion.execute(
            """UPDATE campanas SET canal = CASE WHEN canal = '' THEN ? ELSE canal END,
                   ventas_base = CASE WHEN ventas_base = 0 THEN ? ELSE ventas_base END,
                   ingresos_base = CASE WHEN ingresos_base = 0 THEN ? ELSE ingresos_base END
               WHERE codigo = ?""",
            ((f.get("canal") or "").strip(), ventas, ingresos, codigo),
        )


def _sembrar_catalogo(conexion: sqlite3.Connection) -> None:
    """Precio de lista y ficha comercial de CAT-01 (FAQ de Contenidos). Solo llena lo que está vacío."""
    archivo = config.CARPETA_DATOS / "CAT-01.csv"
    if not archivo.exists():
        return
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        filas = list(csv.DictReader(entrada))
    for f in filas:
        conexion.execute(
            """UPDATE referencias SET
                   precio_lista_cop = COALESCE(precio_lista_cop, ?),
                   marca_comercial = COALESCE(marca_comercial, ?),
                   ref_fabricante = COALESCE(ref_fabricante, ?),
                   garantia_meses = COALESCE(garantia_meses, ?),
                   vehiculos = COALESCE(vehiculos, ?),
                   advertencia = COALESCE(advertencia, ?)
               WHERE sku = ?""",
            (int(f["precio_cop"]), f["marca"].strip() or None, f["ref_fabricante"].strip() or None,
             int(f["garantia_meses"]) if f["garantia_meses"].strip() else None,
             f["vehiculos"].strip() or None, f["advertencia"].strip() or None, f["sku"].strip()),
        )


def _sembrar_compatibilidad(conexion: sqlite3.Connection) -> None:
    """Vehículos con años confirmados. Las referencias sin filas quedan "por validar" con el asesor."""
    archivo = config.CARPETA_DATOS / "compatibilidad.csv"
    if not archivo.exists() or conexion.execute("SELECT COUNT(*) FROM compatibilidad").fetchone()[0]:
        return
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        filas = list(csv.DictReader(entrada))
    conexion.executemany(
        "INSERT INTO compatibilidad (sku, marca, linea, anio_desde, anio_hasta) VALUES (?, ?, ?, ?, ?)",
        [(f["sku"].strip(), f["marca"].strip(), f["linea"].strip(), int(f["anio_desde"]), int(f["anio_hasta"])) for f in filas],
    )


def _sembrar_casos_ia(conexion: sqlite3.Connection) -> None:
    """Casos de prueba de Contenidos (datos/casos-ia.csv): 8 de instrucciones, 10 PQR y 3 ataques."""
    archivo = config.CARPETA_DATOS / "casos-ia.csv"
    if not archivo.exists() or conexion.execute("SELECT COUNT(*) FROM casos_ia").fetchone()[0]:
        return
    with archivo.open(encoding="utf-8-sig", newline="") as entrada:
        filas = list(csv.DictReader(entrada))
    conexion.executemany(
        "INSERT INTO casos_ia (tipo, tipo_cliente, sku, cantidad, comentario, esperado) VALUES (?, ?, ?, ?, ?, ?)",
        [(f["tipo"].strip(), f["tipo_cliente"].strip(), f["sku"].strip(), int(f["cantidad"]), f["comentario"].strip(),
          (f.get("esperado") or "").strip()) for f in filas],
    )


def _sembrar_usuarios(conexion: sqlite3.Connection) -> None:
    """Crea o actualiza los usuarios de prueba de USUARIOS_PRUEBA (correo|nombre|rol|clave;...).

    Las claves viven en el entorno, nunca en el repositorio, y no hay claves por defecto.
    La variable manda: si se cambia una clave y la app vuelve a arrancar, queda la nueva.
    """
    especificacion = config.valor("USUARIOS_PRUEBA")
    for entrada in filter(None, (parte.strip() for parte in especificacion.split(";"))):
        partes = [parte.strip() for parte in entrada.split("|")]
        if len(partes) != 4:
            config.log.warning("USUARIOS_PRUEBA: entrada mal formada, se omite.")
            continue
        correo, nombre, rol, clave = partes
        if rol not in ROLES or len(clave) < 10:
            config.log.warning("USUARIOS_PRUEBA: rol inválido o clave de menos de 10 caracteres para %s.", correo)
            continue
        conexion.execute(
            """INSERT INTO usuarios (correo, nombre, rol, hash_clave) VALUES (?, ?, ?, ?)
               ON CONFLICT(correo) DO UPDATE SET nombre = excluded.nombre, rol = excluded.rol,
                   hash_clave = excluded.hash_clave""",
            (correo.lower(), nombre, rol, seguridad.hashear(clave)),
        )


def auditar(
    conexion: sqlite3.Connection,
    usuario: str,
    accion: str,
    tabla: str,
    id_registro: str | int | None,
    detalle: str = "",
) -> None:
    conexion.execute(
        "INSERT INTO auditoria (fecha_hora, usuario, accion, tabla, id_registro, detalle) VALUES (?, ?, ?, ?, ?, ?)",
        (config.ahora().isoformat(), usuario, accion, tabla, None if id_registro is None else str(id_registro), detalle),
    )
