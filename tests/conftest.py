import os

import pytest

# Antes de importar la app: base temporal, hash rápido y usuarios de prueba que solo existen aquí.
os.environ["HASH_ITERACIONES"] = "1000"
os.environ["SESSION_SECRET"] = "secreto-solo-para-pruebas"
os.environ["USUARIOS_PRUEBA"] = (
    "asesora@prueba.co|Asesora Prueba|asesor|clave-asesora-1;"
    "gerente@prueba.co|Gerente Prueba|gerencia|clave-gerente-1"
)
for variable in ("MAKE_WEBHOOK_COTIZACIONES", "GEMINI_API_KEY", "RAILWAY_ENVIRONMENT", "RAILWAY_VOLUME_MOUNT_PATH"):
    os.environ.pop(variable, None)


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "prueba.db"))
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as cliente_http:
        yield cliente_http


def iniciar(cliente, correo, clave):
    respuesta = cliente.post("/api/sesion", json={"correo": correo, "clave": clave})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()
