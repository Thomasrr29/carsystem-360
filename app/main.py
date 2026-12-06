"""Aplicación: API y pantallas en un solo proceso."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, seguimiento
from .api import router
from .negocio import router as router_negocio
from .reporte import router as router_reporte

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    ruta = db.iniciar_base()
    config.log.info("Base lista en %s", ruta)
    faltantes = [v for v in ("SESSION_SECRET", "GEMINI_API_KEY", "MAKE_WEBHOOK_COTIZACIONES") if not config.valor(v)]
    if faltantes:
        config.log.warning("Variables sin configurar: %s", ", ".join(faltantes))
    tarea = asyncio.create_task(seguimiento.ciclo())
    yield
    tarea.cancel()


app = FastAPI(title="Carsystem 360", lifespan=ciclo_de_vida, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(router)
app.include_router(router_negocio)
app.include_router(router_reporte)


@app.get("/salud", include_in_schema=False)
def salud():
    """Railway espera un 2xx aquí antes de activar un despliegue. No depende de Gemini ni de Make."""
    try:
        conexion = db.conectar()
        conexion.execute("SELECT 1").fetchone()
        conexion.close()
    except Exception:  # noqa: BLE001 - cualquier falla de la base cuenta como no sano
        return JSONResponse({"estado": "base no disponible"}, status_code=503)
    return {"estado": "ok"}


app.mount("/", StaticFiles(directory=config.CARPETA_WEB, html=True), name="web")
