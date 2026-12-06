"""Prueba A/B del recordatorio: rutas en moto, horario, plazos, variantes y baja."""

from datetime import datetime, timedelta

from conftest import iniciar

from app import config, db, make, seguimiento

ZONA = config.ZONA
SOLICITUD = {
    "cliente": "Laura Gómez",
    "correo": "laura@prueba.co",
    "tipo_cliente": "Particular",
    "sku": "FI-601",
    "cantidad": 1,
    "ley_1581": True,
    "autoriza_seguimiento": True,
}


def test_proxima_ruta_con_cortes_reales():
    martes = datetime(2026, 12, 1, 9, 15, tzinfo=ZONA)  # caso 4 de Contenidos: 9:15 a. m.
    assert seguimiento.proxima_ruta(martes)["texto"] == "Ruta en moto hoy a las 10:00 a. m. (confirma antes de las 9:30 a. m.)"
    assert seguimiento.proxima_ruta(martes.replace(hour=11))["salida"] == "3:00 p. m."
    assert seguimiento.proxima_ruta(martes.replace(hour=16))["cuando"] == "mañana"
    sabado = datetime(2026, 12, 5, 14, 30, tzinfo=ZONA)  # caso 6: sábado 2:30 p. m. → lunes 10:00
    ruta = seguimiento.proxima_ruta(sabado)
    assert (ruta["cuando"], ruta["salida"], ruta["fecha"]) == ("el lunes", "10:00 a. m.", "2026-12-07")


def test_horario_de_atencion():
    assert seguimiento.en_horario(datetime(2026, 12, 1, 7, 30, tzinfo=ZONA))
    assert not seguimiento.en_horario(datetime(2026, 12, 1, 18, 0, tzinfo=ZONA))
    assert seguimiento.en_horario(datetime(2026, 12, 5, 12, 59, tzinfo=ZONA))
    assert not seguimiento.en_horario(datetime(2026, 12, 5, 13, 0, tzinfo=ZONA))
    assert not seguimiento.en_horario(datetime(2026, 12, 6, 10, 0, tzinfo=ZONA))


def test_recordatorio_a_los_90_minutos_con_tope_y_variantes(cliente, monkeypatch):
    avisos: list[dict] = []
    monkeypatch.setattr(make, "avisar", lambda variable, carga: avisos.append(carga) or "enviado")
    inicio = datetime(2026, 12, 1, 8, 0, tzinfo=ZONA)
    monkeypatch.setattr(config, "ahora", lambda: inicio)
    con_permiso = [cliente.post("/api/solicitudes", json=SOLICITUD | {"correo": f"c{i}@prueba.co"}).json()["codigo"] for i in range(2)]
    cliente.post("/api/solicitudes", json=SOLICITUD | {"correo": "sin@prueba.co", "autoriza_seguimiento": False})
    avisos.clear()

    assert seguimiento.revisar(inicio + timedelta(minutes=89))["enviados"] == 0
    assert seguimiento.revisar(inicio + timedelta(minutes=90))["enviados"] == 2
    recordatorios = [a for a in avisos if a["evento"] == "recordatorio"]
    assert {a["codigo"] for a in recordatorios} == set(con_permiso)
    assert {a["variante"] for a in recordatorios} == {"A", "B"}
    b = next(a for a in recordatorios if a["variante"] == "B")
    # 8:00 + 90 min = 9:30: ya pasó el corte de la ruta de las 10:00, así que ofrece la de las 3:00 p. m.
    assert "2:30 p. m." in b["html"] and "3:00 p. m." in b["html"] and "/api/seguimiento/baja?c=" in b["html"]
    assert seguimiento.revisar(inicio + timedelta(minutes=120))["enviados"] == 0  # no repite

    # Segundo a las 24 h del primero, pero solo en horario; después, el tope.
    segundo = inicio + timedelta(minutes=90, hours=24)
    assert seguimiento.revisar(segundo.replace(hour=19))["enviados"] == 0
    assert seguimiento.revisar(segundo + timedelta(hours=1))["enviados"] == 2
    assert seguimiento.revisar(segundo + timedelta(days=2))["enviados"] == 0

    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")
    ab = {v["variante"]: v for v in cliente.get("/api/seguimiento/ab").json()["variantes"]}
    assert ab["A"]["cotizaciones"] == 1 and ab["B"]["cotizaciones"] == 1
    indicador = next(f for f in cliente.get("/api/reporte/indicadores").json() if f["numero"] == 5)
    assert indicador["valor"] == 0.0


def test_baja_con_enlace_firmado(cliente, monkeypatch):
    monkeypatch.setattr(make, "avisar", lambda variable, carga: "enviado")
    inicio = datetime(2026, 12, 1, 8, 0, tzinfo=ZONA)
    monkeypatch.setattr(config, "ahora", lambda: inicio)
    codigo = cliente.post("/api/solicitudes", json=SOLICITUD).json()["codigo"]
    assert cliente.get(f"/api/seguimiento/baja?c={codigo}&t=falso").status_code == 400
    respuesta = cliente.get(f"/api/seguimiento/baja?c={codigo}&t={seguimiento.token_baja(codigo)}")
    assert respuesta.status_code == 200 and "no te enviaremos" in respuesta.text
    assert seguimiento.revisar(inicio + timedelta(hours=2))["enviados"] == 0
    conexion = db.conectar()
    assert conexion.execute("SELECT baja FROM solicitudes WHERE codigo = ?", (codigo,)).fetchone()[0] == 1
    conexion.close()


def test_revisar_a_mano_solo_gerencia(cliente):
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    assert cliente.post("/api/seguimiento/revisar").status_code == 403
    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")
    assert cliente.post("/api/seguimiento/revisar").json() == {"enviados": 0, "fallidos": 0}
