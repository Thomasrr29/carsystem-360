import pytest

from app import respaldo

SOLICITUD = {
    "cliente": "Laura Gómez",
    "correo": "laura@prueba.co",
    "tipo_cliente": "Particular",
    "sku": "FR-101",
    "cantidad": 2,
    "ley_1581": True,
}


@pytest.fixture()
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setattr(respaldo, "CARPETA", tmp_path / "respaldos")
    return respaldo.CARPETA


def _cuantas(cliente):
    return cliente.get("/api/reporte/solicitudes", headers={"X-Reporte-Token": "t"}).json()


def test_respaldar_y_restaurar_vuelven_al_estado_guardado(cliente, carpeta, monkeypatch):
    monkeypatch.setenv("REPORTE_TOKEN", "t")
    cliente.post("/api/solicitudes", json=SOLICITUD)
    copia = respaldo.respaldar(carpeta / "carsystem-uno.db")
    cliente.post("/api/solicitudes", json=SOLICITUD)
    assert len(_cuantas(cliente)) == 2

    seguridad = respaldo.restaurar(copia)
    assert len(_cuantas(cliente)) == 1
    # El estado de antes de restaurar también quedó guardado.
    respaldo.restaurar(seguridad)
    assert len(_cuantas(cliente)) == 2


def test_no_restaura_un_archivo_que_no_es_respaldo(cliente, carpeta, tmp_path):
    falso = tmp_path / "falso.db"
    falso.write_text("no soy una base", encoding="utf-8")
    with pytest.raises(SystemExit):
        respaldo.restaurar(falso)


def test_restaurar_pide_confirmacion(cliente, carpeta, monkeypatch, capsys):
    respaldo.respaldar(carpeta / "carsystem-uno.db")
    monkeypatch.setattr("builtins.input", lambda _: "no")
    respaldo.main(["restaurar"])
    assert "No se cambió nada." in capsys.readouterr().out
