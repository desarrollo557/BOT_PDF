"""El aprendizaje automático en el servicio: la pantalla, las muestras de cada trabajo y el disparo al cerrar (2026-11-28).

* ``GET /api/aprendizaje`` enseña los cuatro modelos, y ``POST …/cancelar`` responde.
* Lo que un trabajo deja para aprender se guarda aparte y no queda en su informe.
* Una corrida falsa que cierra dispara el entrenamiento, con un lector falso de
  datos, y lo hace en segundo plano.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

pymupdf = pytest.importorskip("pymupdf")

from resolutions.adapters.almacen_de_modelos import AlmacenDeModelos  # noqa: E402
from resolutions.adapters.muestras_para_aprender import MuestrasParaAprender  # noqa: E402
from resolutions.api import aprendizaje  # noqa: E402
from resolutions.api.folders import FolderRunner, RunState  # noqa: E402
from resolutions.api.jobs import JobRegistry  # noqa: E402
from resolutions.api.settings import Settings  # noqa: E402
from resolutions.application.entrenador import ADOPTADO, Entrenador  # noqa: E402


class TestLaPantalla:
    def test_ensena_los_modelos_y_lo_que_se_dice(self, client):
        salud = client.get("/api/health").json()
        assert salud["api_revision"] >= 30 and "aprendizaje" in salud["features"]
        cuerpo = client.get("/api/aprendizaje").json()
        # Los cuatro de 2026-11-28 y los dos de la lectura probabilística (2026-12-02).
        assert [m["nombre"] for m in cuerpo["modelos"]] == ["formato", "nombres", "series", "costuras", "palabra", "certeza"]
        assert all(m["activo"] is None and m["historial"] == [] for m in cuerpo["modelos"])
        assert "pocas etiquetas de oro" in cuerpo["aviso"]
        assert cuerpo["reglas"]["minimo_de_casos"] == 30
        assert cuerpo["en_curso"] is None
        assert client.post("/api/aprendizaje/cancelar").json() == {"cancelado": False}

    def test_la_version_activa_y_su_historial(self, client):
        from resolutions.api import main

        almacen = main.contexto.modelos
        version = almacen.guardar_version(
            "series", {"parametros": {}, "metricas": {"metrica": 0.73, "linea_base": 0.70}, "veredicto": "acierta más"}
        )
        almacen.activar("series", version, {"desde": "2026-11-28T22:00:00", "metrica": 0.73, "casos": 2260})
        almacen.anotar({"modelo": "series", "evento": ADOPTADO, "version": version, "motivo": "acierta más"})
        [series] = [m for m in client.get("/api/aprendizaje").json()["modelos"] if m["nombre"] == "series"]
        assert series["activo"]["version"] == 1 and series["activo"]["metrica_al_adoptar"] == 0.73
        assert series["ultima"]["metricas"]["linea_base"] == 0.70
        assert [e["evento"] for e in series["historial"]] == [ADOPTADO]


class TestLasMuestrasDeCadaTrabajo:
    def test_se_guardan_con_su_habilidad_y_no_quedan_en_el_informe(self, tmp_path):
        from resolutions.api.ejecucion import _guardar_lo_que_aprende

        muestras = MuestrasParaAprender(tmp_path / "muestras.sqlite3")
        trabajo = SimpleNamespace(
            id="t1", filename="CAJA 1/UPD1234567-ACTAS.pdf", origen={"id": "corrida-1"}, batch_id=None, tipo="acta",
            report={"inventario_actas": [{"tipo": "ACTA DE GRADO"}]}, task="inventory", tipo_documento=None,
        )
        _guardar_lo_que_aprende(
            SimpleNamespace(muestras=muestras),
            trabajo,
            {
                "formato": [{"pagina": 1, "texto": "ACTA DE GRADO No 1"}],
                "costura": [{"izquierda": 1, "derecha": 2, "inicial": "corte", "final": "union", "rasgos": {"a": 1.0}}],
            },
        )
        [hoja] = muestras.formato()
        assert (hoja["habilidad"], hoja["libro"], hoja["corrida"], hoja["declarada"]) == (
            "Actas de grado", "UPD1234567", "corrida-1", 1
        )
        [costura] = muestras.costuras()
        assert costura["rasgos"] == {"a": 1.0} and costura["buena"] is False
        muestras.marcar_corrida("corrida-1", buena=True)
        assert muestras.costuras()[0]["buena"] is True


# -- una corrida falsa que cierra --------------------------------------------------------------------------


class _LectorFalso:
    """Las fuentes del aprendizaje, vacías: el modelo de juguete no las necesita."""

    def verdades(self):
        return []

    def personas(self):
        return []

    def vocabulario_base(self):
        return []

    def muestras_de_formato(self):
        return []

    def muestras_de_costuras(self):
        return []

    def filas_del_inventario(self):
        return []


def _juguete():
    from test_entrenador import _especificacion

    return _especificacion()


def test_una_corrida_falsa_cierra_y_dispara_el_entrenamiento(tmp_path, monkeypatch):
    ajustes = replace(
        Settings(),
        upload_dir=tmp_path / "uploads",
        output_dir=tmp_path / "outputs",
        ledger_path=tmp_path / "inventory.jsonl",
        modelos_dir=tmp_path / "modelos",
        muestras_para_aprender_path=tmp_path / "muestras.sqlite3",
        aprender_al_cerrar=True,
        pausa_tras_fallos=0.01,
        vueltas_de_reintento=0,
    )
    ajustes.ensure_directories()
    almacen = AlmacenDeModelos(ajustes.modelos_dir)
    monkeypatch.setattr(
        aprendizaje, "entrenador_de", lambda settings: Entrenador(almacen, _LectorFalso(), [_juguete()])
    )
    aprendizaje.olvidar()
    origen = tmp_path / "origen" / "CAJA1"
    origen.mkdir(parents=True)
    documento = pymupdf.open()
    documento.new_page().insert_text((72, 72), "RESOLUCION No. 001 DE 2025")
    documento.save(origen / "UPD1.pdf")
    documento.close()
    registro = JobRegistry()

    async def run_job(job):
        registro.mark_done(job, {"groups": [{"code": "01"}], "review_queue": []})

    motor = FolderRunner(registro, ajustes, run_job, watch_interval=0.01)

    async def ir():
        run = motor.start(str(tmp_path / "origen"), str(tmp_path / "destino"), task="inventory")
        for _ in range(3000):
            if not run.active:
                break
            await asyncio.sleep(0.01)
        tarea = motor._tasks.get(run.id)
        if tarea is not None:
            await asyncio.gather(tarea, return_exceptions=True)
        return run

    run = asyncio.run(ir())
    assert run.state is RunState.DONE
    lanzado = aprendizaje._ultimo
    assert lanzado is not None and lanzado.corrida == run.id
    lanzado.hilo.join(10)
    # Lo que aprendió quedó en el almacén, con la corrida que lo disparó.
    assert almacen.entrenamientos(1)[-1]["corrida"] == run.id
    assert almacen.activo("juguete")["version"] == 1
    # Y la corrida quedó apuntada para el modelo de costuras.
    corridas = MuestrasParaAprender(ajustes.muestras_para_aprender_path)._filas(
        "SELECT corrida, etapa FROM corridas", ("corrida", "etapa")
    )
    assert [c["corrida"] for c in corridas] == [run.id]
    aprendizaje.olvidar()


def test_apagado_no_lanza_nada(tmp_path):
    aprendizaje.olvidar()
    assert aprendizaje.disparar(replace(Settings(), aprender_al_cerrar=False), "c") is None
    assert aprendizaje.en_curso() is None


def test_nunca_lanza_aunque_el_entrenador_no_se_pueda_armar(tmp_path):
    aprendizaje.olvidar()

    def roto(_settings):
        raise RuntimeError("sin disco")

    ajustes = replace(Settings(), aprender_al_cerrar=True, muestras_para_aprender_path=Path(tmp_path / "m.sqlite3"))
    assert aprendizaje.disparar(ajustes, "c", fabricar=roto) is None
