import json

from conftest import iniciar

SOLICITUD = {
    "cliente": "Laura Gómez",
    "correo": "laura@prueba.co",
    "tipo_cliente": "Particular",
    "sku": "FR-101",
    "cantidad": 2,
    "ley_1581": True,
    "comentario": "Comentario privado",
    "codigo_campana": "WA-CMP01",
}


def _escenario(cliente):
    """Una con existencias que se gana y una sin existencias que confirma el asesor."""
    primera = cliente.post("/api/solicitudes", json=SOLICITUD).json()["codigo"]
    segunda = cliente.post("/api/solicitudes", json=SOLICITUD | {"sku": "EL-402", "cantidad": 6, "tipo_cliente": "Taller"}).json()["codigo"]
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    borrador = cliente.get(f"/api/solicitudes/{segunda}").json()["solicitud"]["borrador"]
    cliente.post(f"/api/solicitudes/{segunda}/confirmar", json={"borrador_final": borrador})
    cliente.post(f"/api/solicitudes/{primera}/cerrar", json={"resultado": "ganada", "motivo": "Rapidez de respuesta"})
    iniciar(cliente, "gerente@prueba.co", "clave-gerente-1")


def test_reporte_cerrado_sin_gerencia_ni_token(cliente):
    assert cliente.get("/api/reporte/indicadores").status_code == 403
    iniciar(cliente, "asesora@prueba.co", "clave-asesora-1")
    assert cliente.get("/api/reporte/solicitudes").status_code == 403


def test_power_bi_entra_con_su_token(cliente, monkeypatch):
    monkeypatch.setenv("REPORTE_TOKEN", "token-de-prueba-123")
    assert cliente.get("/api/reporte/indicadores", headers={"X-Reporte-Token": "otro"}).status_code == 403
    respuesta = cliente.get("/api/reporte/indicadores", headers={"X-Reporte-Token": "token-de-prueba-123"})
    assert respuesta.status_code == 200
    assert isinstance(respuesta.json(), list)


def test_filas_sin_datos_personales(cliente):
    _escenario(cliente)
    filas = cliente.get("/api/reporte/solicitudes").json()
    assert len(filas) == 2
    texto = json.dumps(filas, ensure_ascii=False)
    for privado in ("Laura", "Gómez", "@prueba.co", "Comentario privado", "Hola"):
        assert privado not in texto
    assert filas[0]["ganada"] is True and filas[0]["codigo_campana"] == "WA-CMP01"


def test_indicadores_del_reto(cliente):
    _escenario(cliente)
    indicadores = cliente.get("/api/reporte/indicadores").json()
    por_numero = {}
    for fila in indicadores:
        por_numero.setdefault(fila["numero"], []).append(fila)
    assert sorted(por_numero) == list(range(1, 10))
    assert por_numero[1][0]["valor"] is not None and por_numero[1][0]["linea_base"] == 240
    assert por_numero[2][0]["valor"] == 0.5
    assert por_numero[3][0]["valor"] == 1.0 and por_numero[3][0]["linea_base"] == 0.458
    assert por_numero[4][0]["valor"] == 1.0
    assert por_numero[5][0]["valor"] is None
    segmentos = {f["segmento"]: f["valor"] for f in por_numero[7]}
    assert segmentos == {"Taller": None, "Particular": 1.0}
    roas = {f["segmento"]: f for f in por_numero[8]}
    # Línea base (1 venta, 59.000) + la venta ganada en el CRM (2 × 128.000) sobre 650.000.
    assert roas["WA-CMP01"]["valor"] == 0.48 and roas["WA-CMP01"]["linea_base"] == 3.1
    assert roas["WA-LANZ26"]["valor"] == 2.92 and "WA-CMP03" not in roas


def test_filas_traen_lo_que_necesita_el_tablero(cliente):
    _escenario(cliente)
    filas = cliente.get("/api/reporte/solicitudes").json()
    # El mismo correo da el mismo identificador, que no deja ver el correo.
    assert filas[0]["cliente_id"] == filas[1]["cliente_id"] and filas[0]["cliente_id"].startswith("C-")
    assert "@" not in filas[0]["cliente_id"]
    assert filas[0]["minutos_cierre"] is not None and filas[0]["recordatorios"] == 0 and filas[0]["con_recordatorio"] is False


def test_referencias_y_campanas_del_reporte(cliente):
    _escenario(cliente)
    referencias = cliente.get("/api/reporte/referencias").json()
    fr = next(r for r in referencias if r["sku"] == "FR-101")
    assert fr["diferencia_registro"] == fr["existencias"] - fr["stock_registrado"]
    campanas = cliente.get("/api/reporte/campanas").json()
    cmp01 = next(c for c in campanas if c["codigo_campana"] == "WA-CMP01")
    assert (cmp01["inversion_cop"], cmp01["ventas_base"], cmp01["ventas"], cmp01["ingresos"]) == (650_000, 1, 2, 315_000)
    assert fr["critico"] and fr["precio_lista_cop"] == 128_000


def test_todo_en_una_llamada_para_apps_script(cliente, monkeypatch):
    monkeypatch.setenv("REPORTE_TOKEN", "token-de-prueba-123")
    _escenario(cliente)
    cliente.delete("/api/sesion")
    assert cliente.get("/api/reporte/todo").status_code == 403
    datos = cliente.get("/api/reporte/todo", headers={"X-Reporte-Token": "token-de-prueba-123"}).json()
    assert set(datos) == {"generado", "solicitudes", "indicadores", "referencias", "campanas"}
    assert len(datos["solicitudes"]) == 2 and len(datos["referencias"]) >= 12
    texto = json.dumps(datos, ensure_ascii=False)
    for privado in ("Laura", "@prueba.co", "Comentario privado"):
        assert privado not in texto
