from datetime import timedelta

import pytest

from app import config, correos, make
from conftest import iniciar

SOLICITUD = {
    "cliente": "Laura Gómez",
    "correo": "laura@prueba.co",
    "tipo_cliente": "Particular",
    "sku": "FR-101",
    "cantidad": 2,
    "ley_1581": True,
}


class RespuestaFalsa:
    def raise_for_status(self):
        return None


@pytest.fixture()
def avisos(monkeypatch):
    """Captura lo que la API le mandaría a Make, sin salir a internet."""
    enviados = []
    monkeypatch.setenv("MAKE_WEBHOOK_COTIZACIONES", "https://hook.ejemplo.test/cotizaciones")
    monkeypatch.setattr(make.httpx, "post", lambda url, json, timeout: enviados.append(json) or RespuestaFalsa())
    return enviados


def test_respuesta_automatica_llega_armada_al_cliente(cliente, avisos):
    codigo = cliente.post("/api/solicitudes", json=SOLICITUD).json()["codigo"]
    aviso = avisos[-1]
    assert aviso["evento"] == "respuesta_automatica"
    assert aviso["destinatario"] == "cliente"
    assert aviso["correo"] == "laura@prueba.co"
    assert aviso["asunto"] == f"Tu cotización {codigo} · Carsystem"
    vence = config.ahora().date() + timedelta(days=7)
    assert "Hola Laura," in aviso["html"]
    assert "$ 128.000" in aviso["html"] and "$ 256.000" in aviso["html"] and "Precio de lista" in aviso["html"]
    assert correos.fecha_larga(vence.isoformat()) in aviso["html"]
    assert "$" + "codigo" not in aviso["html"]


def test_sin_existencias_avisa_al_asesor_sin_datos_de_contacto(cliente, avisos):
    datos = SOLICITUD | {"sku": "EL-402", "cantidad": 6, "comentario": "Lo necesito el viernes"}
    codigo = cliente.post("/api/solicitudes", json=datos).json()["codigo"]
    aviso = avisos[-1]
    assert aviso["evento"] == "sin_existencias"
    assert aviso["destinatario"] == "asesor"
    assert aviso["asunto"].startswith(f"{codigo} espera al asesor")
    assert f"/crm.html#cotizaciones/{codigo}" in aviso["html"]
    assert "laura@prueba.co" not in aviso["html"] and "Gómez" not in aviso["html"]
    assert "Lo necesito el viernes" in aviso["html"]


def test_confirmada_lleva_el_texto_del_asesor(cliente, avisos):
    codigo = cliente.post("/api/solicitudes", json=SOLICITUD | {"sku": "EL-402", "cantidad": 6}).json()["codigo"]
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    texto = "Hola {nombre},\nTe la apartamos apenas llegue. Equipo Carsystem"
    cliente.post(f"/api/solicitudes/{codigo}/confirmar", json={"borrador_final": texto})
    aviso = avisos[-1]
    assert aviso["evento"] == "confirmada" and aviso["destinatario"] == "cliente"
    assert "Hola Laura,<br>Te la apartamos apenas llegue." in aviso["html"]


def test_lo_que_escribe_una_persona_no_entra_como_html(cliente, avisos):
    cliente.post("/api/solicitudes", json=SOLICITUD | {"cliente": "<b>Ana</b> Ruiz"})
    html = avisos[-1]["html"]
    assert "<b>Ana</b>" not in html
    assert "&lt;b&gt;Ana&lt;/b&gt;" in html


def test_sin_webhook_no_sale_nada(cliente, monkeypatch):
    monkeypatch.setattr(make.httpx, "post", lambda *a, **k: pytest.fail("no debía llamar a Make"))
    assert cliente.post("/api/solicitudes", json=SOLICITUD).status_code == 201


def test_formatos():
    assert correos.pesos(1234567) == "$ 1.234.567"
    assert correos.fecha_larga("2026-12-12") == "12 de diciembre de 2026"
