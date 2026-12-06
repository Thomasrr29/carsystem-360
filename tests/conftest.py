import os

import pytest

# Antes de importar la app: base temporal, hash rápido y usuarios de prueba que solo existen aquí.
os.environ["HASH_ITERACIONES"] = "1000"
os.environ["SEGUIMIENTO_INTERVALO_S"] = "0"
os.environ["SESSION_SECRET"] = "secreto-solo-para-pruebas"
os.environ["USUARIOS_PRUEBA"] = (
    "asesora@prueba.co|Asesora Prueba|asesor|clave-asesora-1;"
    "gerente@prueba.co|Gerente Prueba|gerencia|clave-gerente-1"
)
# Vacías y no borradas: si se borraran, el .env local las volvería a cargar y las pruebas
# llamarían de verdad a Make o a Gemini.
for variable in (
    "MAKE_WEBHOOK_COTIZACIONES", "MAKE_WEBHOOK_SEGUIMIENTO", "GEMINI_API_KEY", "URL_PUBLICA", "REPORTE_TOKEN",
    "RAILWAY_ENVIRONMENT", "RAILWAY_VOLUME_MOUNT_PATH", "RAILWAY_PUBLIC_DOMAIN", "DB_PATH",
):
    os.environ[variable] = ""


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "prueba.db"))
    from fastapi.testclient import TestClient

    from app import api
    from app.main import app

    api._solicitudes_web.clear()

    with TestClient(app) as cliente_http:
        yield cliente_http


def iniciar(cliente, correo, clave):
    respuesta = cliente.post("/api/sesion", json={"correo": correo, "clave": clave})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()
