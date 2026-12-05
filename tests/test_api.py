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
    assert cuerpo["precio_unitario"] == 110700
    assert cuerpo["total"] == 221400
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
    assert cliente.put("/api/parametros/margen_particular", json={"valor": "0.40"}).status_code == 403
    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")
    assert cliente.put("/api/parametros/margen_particular", json={"valor": "0.40"}).status_code == 200
    assert cliente.put("/api/parametros/margen_particular", json={"valor": "0.05"}).status_code == 422


def test_consulta_parametrizada_resiste_inyeccion(cliente):
    datos = cliente.get("/api/referencias", params={"q": "' OR 1=1 --"}).json()
    assert datos["referencias"] == []
