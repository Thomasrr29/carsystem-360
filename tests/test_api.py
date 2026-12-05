from conftest import iniciar

SOLICITUD = {
    "cliente": "Laura Gómez",
    "correo": "laura@prueba.co",
    "tipo_cliente": "Particular",
    "sku": "FR-101",
    "cantidad": 2,
    "ley_1581": True,
}


def test_salud(cliente):
    assert cliente.get("/salud").json() == {"estado": "ok"}


def test_catalogo_publico_tiene_las_12_referencias_sin_costo(cliente):
    datos = cliente.get("/api/referencias").json()
    assert len(datos["referencias"]) == 12
    assert all("costo_promedio_cop" not in r for r in datos["referencias"])
    assert sum(r["existencias"] for r in datos["referencias"]) == 127


def test_gerencia_ve_el_costo(cliente):
    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")
    datos = cliente.get("/api/referencias").json()
    assert datos["referencias"][0]["costo_promedio_cop"] > 0


def test_con_existencias_responde_precio_y_vigencia(cliente):
    respuesta = cliente.post("/api/solicitudes", json=SOLICITUD)
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "respondida"
    assert cuerpo["precio_unitario"] == 128000 and cuerpo["regla_precio"] == "Precio de lista"
    assert cuerpo["total"] == 256000
    assert cuerpo["vigencia_hasta"]


def test_sin_existencias_pasa_al_asesor(cliente):
    respuesta = cliente.post("/api/solicitudes", json=SOLICITUD | {"sku": "EL-402", "cantidad": 6})
    assert respuesta.status_code == 201
    assert respuesta.json()["estado"] == "esperando asesor"


def test_sin_ley_1581_se_rechaza(cliente):
    respuesta = cliente.post("/api/solicitudes", json=SOLICITUD | {"ley_1581": False})
    assert respuesta.status_code == 422


def test_el_cliente_web_no_elige_canal(cliente):
    cliente.post("/api/solicitudes", json=SOLICITUD | {"canal": "Mostrador", "codigo_campana": "wa-cmp01"})
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    solicitud = cliente.get("/api/solicitudes").json()["solicitudes"][0]
    assert solicitud["canal"] == "Campaña"
    assert solicitud["codigo_campana"] == "WA-CMP01"


def test_bandeja_exige_sesion(cliente):
    assert cliente.get("/api/solicitudes").status_code == 401


def test_clave_incorrecta(cliente):
    respuesta = cliente.post("/api/sesion", json={"correo": "asesora@prueba.co", "clave": "otra-clave-x"})
    assert respuesta.status_code == 401


def test_solo_gerencia_cambia_margenes(cliente):
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    assert cliente.put("/api/parametros/margen_minimo", json={"valor": "0.25"}).status_code == 403
    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")
    assert cliente.put("/api/parametros/margen_minimo", json={"valor": "0.25"}).status_code == 200
    assert cliente.put("/api/parametros/margen_minimo", json={"valor": "0.95"}).status_code == 422


def test_consulta_parametrizada_resiste_inyeccion(cliente):
    datos = cliente.get("/api/referencias", params={"q": "' OR 1=1 --"}).json()
    assert datos["referencias"] == []


def _sin_existencias(cliente):
    respuesta = cliente.post("/api/solicitudes", json=SOLICITUD | {"sku": "EL-402", "cantidad": 6, "tipo_cliente": "Taller"})
    return respuesta.json()["codigo"]


def test_sin_existencias_la_ia_propone_y_el_asesor_confirma(cliente):
    codigo = _sin_existencias(cliente)
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    detalle = cliente.get(f"/api/solicitudes/{codigo}").json()["solicitud"]
    # Sin clave de Gemini, la regla de respaldo deja urgencia y borrador para que el flujo siga.
    assert detalle["urgencia"] == "alta"
    assert "{nombre}" in detalle["borrador"]
    confirmada = cliente.post(f"/api/solicitudes/{codigo}/confirmar", json={"borrador_final": detalle["borrador"]})
    assert confirmada.status_code == 200
    final = cliente.get(f"/api/solicitudes/{codigo}").json()["solicitud"]
    assert final["estado"] == "confirmada"
    assert final["borrador_final"].startswith("Hola Laura,")
    assert final["asesor"] == "asesora@prueba.co"
    assert cliente.post(f"/api/solicitudes/{codigo}/confirmar", json={"borrador_final": detalle["borrador"]}).status_code == 409


def test_cierre_ganada_descuenta_existencias(cliente):
    codigo = cliente.post("/api/solicitudes", json=SOLICITUD).json()["codigo"]
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    antes = next(r for r in cliente.get("/api/referencias").json()["referencias"] if r["sku"] == "FR-101")["existencias"]
    assert cliente.post(f"/api/solicitudes/{codigo}/cerrar", json={"resultado": "ganada", "motivo": "Rapidez de respuesta"}).status_code == 200
    despues = next(r for r in cliente.get("/api/referencias").json()["referencias"] if r["sku"] == "FR-101")["existencias"]
    assert despues == antes - SOLICITUD["cantidad"]
    assert cliente.post(f"/api/solicitudes/{codigo}/cerrar", json={"resultado": "perdida", "motivo": "Precio"}).status_code == 409


def test_cierre_exige_motivo_de_la_lista(cliente):
    codigo = cliente.post("/api/solicitudes", json=SOLICITUD).json()["codigo"]
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    respuesta = cliente.post(f"/api/solicitudes/{codigo}/cerrar", json={"resultado": "perdida", "motivo": "Rapidez de respuesta"})
    assert respuesta.status_code == 422


def test_ganada_sin_existencias_no_deja_negativos(cliente):
    codigo = _sin_existencias(cliente)
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    borrador = cliente.get(f"/api/solicitudes/{codigo}").json()["solicitud"]["borrador"]
    cliente.post(f"/api/solicitudes/{codigo}/confirmar", json={"borrador_final": borrador})
    respuesta = cliente.post(f"/api/solicitudes/{codigo}/cerrar", json={"resultado": "ganada", "motivo": "Confianza"})
    assert respuesta.status_code == 409
    assert cliente.get(f"/api/solicitudes/{codigo}").json()["solicitud"]["estado"] == "confirmada"


def test_el_formulario_publico_tiene_limite_por_conexion(cliente):
    from app.api import LIMITE_WEB

    for _ in range(LIMITE_WEB):
        assert cliente.post("/api/solicitudes", json=SOLICITUD).status_code == 201
    assert cliente.post("/api/solicitudes", json=SOLICITUD).status_code == 429
    # El asesor con sesión sigue registrando lo que llega por teléfono o mostrador.
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    assert cliente.post("/api/solicitudes", json=SOLICITUD | {"canal": "Llamada"}).status_code == 201


def test_cambiar_la_clave_en_la_variable_actualiza_al_usuario(cliente, monkeypatch):
    """En Railway la clave se cambió después del primer arranque y la app seguía con la vieja."""
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv(
        "USUARIOS_PRUEBA",
        "asesora@prueba.co|Asesora Renombrada|asesor|clave-nueva-asesora;gerente@prueba.co|Gerente Prueba|gerencia|clave-gerente-1",
    )
    with TestClient(app) as reiniciado:  # mismo DB_PATH: es la app volviendo a arrancar
        assert reiniciado.post("/api/sesion", json={"correo": "asesora@prueba.co", "clave": "clave-asesora-1"}).status_code == 401
        yo = iniciar(reiniciado, "asesora@prueba.co", "clave-nueva-asesora")
        assert yo["nombre"] == "Asesora Renombrada"


def test_tablero_solo_con_sesion(cliente, monkeypatch):
    assert cliente.get("/api/tablero").status_code == 401
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    assert cliente.get("/api/tablero").json()["url"].startswith("https://script.google.com/macros/s/")
    monkeypatch.setenv("TABLERO_URL", "http://inseguro.co")
    assert cliente.get("/api/tablero").json()["url"] == ""
