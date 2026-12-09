"""La garantía de la entrega, en la corrida de una carpeta: cada fuga, cerrada.

Cada prueba fija una fuga por la que un PDF dañado o incompleto llegaba al
destino, o su original se tocaba sin estar entregado:

- F1: constancia completa con 0 archivos cuando la búsqueda de las salidas
  falla; ``verificar`` no la da por buena si su proceso declaró PDF.
- F2: en una corrida sola, sin constancia guardada el PDF contaba como
  procesado y su original se movía.
- F4: un libro sin dividir queda con su constancia «retenida» y su original.
- F5: lo nunca intentado del cierre se vuelve a procesar.
- F6: las filas del FUID de un PDF que no quedó cerrado salen de la corrida.
- F9: sin huella, el original no se mueve ni se borra.
- La toma con otros bytes y la lectura de vuelta que no cuadra FRENAN.

Con PDF falsos y un «procesamiento» que escribe lo que escribiría un trabajo:
sin IA, sin red y sin nombres reales.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from resolutions.api import constancia as constancias
from resolutions.api.corrida import archivos as disco
from resolutions.api.corrida import modelo
from resolutions.api.folders import (
    CONSUMED_DIR,
    FolderRun,
    FolderRunner,
    RunState,
    SourceDisposition,
)
from resolutions.api.jobs import JobRegistry
from resolutions.api.settings import Settings
from resolutions.application import entrega as aplicacion_entrega


@pytest.fixture
def workspace(tmp_path):
    settings = replace(
        Settings(),
        upload_dir=tmp_path / "uploads",
        output_dir=tmp_path / "outputs",
        ledger_path=tmp_path / "inventory.jsonl",
        pausa_tras_fallos=0.01,
        # Sin la vuelta final de reintento: cada prueba mira un solo intento.
        vueltas_de_reintento=0,
    )
    settings.ensure_directories()
    (tmp_path / "origen").mkdir()
    (tmp_path / "destino").mkdir()
    return settings


def put(directory: Path, *names: str) -> None:
    for name in names:
        (directory / name).write_bytes(b"%PDF-1.4 fake")


def runner(workspace, registry, *, produces=("00086__acta.pdf",), report=None):
    """Un runner cuyo «procesamiento» escribe ``produces`` y deja ``report``."""
    processed: list[str] = []

    async def run_job(job):
        processed.append(job.filename)
        directory = workspace.output_dir / job.id
        directory.mkdir(parents=True, exist_ok=True)
        for name in produces:
            (directory / name).write_bytes(b"%PDF-1.4 out")
        registry.mark_done(job, dict(report or {"groups": [{"code": "00086"}], "review_queue": []}))

    engine = FolderRunner(registry, workspace, run_job, watch_interval=0.01)
    return engine, processed


def drain(engine, source, destination, **kwargs):
    async def go():
        run = engine.start(str(source), str(destination), **kwargs)
        for _ in range(600):
            if not run.active:
                return run
            await asyncio.sleep(0.01)
        return run

    return asyncio.run(go())


def constancias_en(destino: Path) -> list[constancias.Constancia]:
    return [
        c
        for ruta in destino.rglob(f"{Path(constancias.NOMBRE).stem}*.json")
        if (c := constancias.leer(ruta)) is not None
    ]


def completas(destino: Path) -> list[constancias.Constancia]:
    return [c for c in constancias_en(destino) if c.estado == constancias.EstadoDeEntrega.COMPLETA]


class TestLaCorridaLimpia:
    def test_el_contrato_y_el_libro(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf", "b.pdf")
        engine, _ = runner(workspace, JobRegistry())
        run = drain(engine, tmp_path / "origen", tmp_path / "destino")
        garantia = run.as_dict()["garantia"]
        assert garantia["descubiertos"] == 2 and garantia["cerrados"] == 2
        assert garantia["cuadra"] and garantia["dictamen"] == "completa"
        assert garantia["fallidos"] == 0 and garantia["retenidos"] == 0
        assert run.garantia_al_cerrar() == garantia
        # El libro, en el directorio de datos local y no en el destino.
        libro = tmp_path / "garantias" / f"{run.id}.jsonl"
        assert libro.is_file()
        assert b"\r\n" not in libro.read_bytes()
        assert not list((tmp_path / "destino").rglob(f"{run.id}.jsonl"))

    def test_relanzar_cuenta_lo_ya_entregado(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry())
        drain(engine, tmp_path / "origen", tmp_path / "destino")
        engine, procesados = runner(workspace, JobRegistry())
        run = drain(engine, tmp_path / "origen", tmp_path / "destino")
        assert procesados == []
        garantia = run.as_dict()["garantia"]
        assert garantia["ya_entregados"] == 1 and garantia["cerrados"] == 1
        assert garantia["dictamen"] == "completa"


class TestF1ConstanciaSinArchivos:
    def test_sin_las_salidas_que_declaro_no_se_cierra(self, workspace, tmp_path):
        # El proceso dice que escribió un PDF y la búsqueda no encuentra
        # ninguno: antes salía una constancia completa sin archivos.
        put(tmp_path / "origen", "a.pdf")
        informe = {"groups": [{"code": "1"}], "review_queue": [], "outputs": ["01_ACTA.pdf"]}
        engine, _ = runner(workspace, JobRegistry(), produces=(), report=informe)
        run = drain(
            engine, tmp_path / "origen", tmp_path / "destino", disposition=SourceDisposition.MOVE
        )
        assert completas(tmp_path / "destino") == []
        assert (tmp_path / "origen" / "a.pdf").is_file()
        assert run.failed == 1 and run.processed == 0
        garantia = run.as_dict()["garantia"]
        assert garantia["fallidos"] == 1 and garantia["hallazgos"]["entrega"] >= 1
        assert garantia["dictamen"] == "con faltantes"

    def test_la_busqueda_que_falla(self, workspace, tmp_path, monkeypatch):
        put(tmp_path / "origen", "a.pdf")
        informe = {"groups": [{"code": "1"}], "review_queue": [], "outputs": ["00086__acta.pdf"]}
        engine, _ = runner(workspace, JobRegistry(), report=informe)
        original = Path.rglob

        def rglob(self, patron):
            if self.parent == workspace.output_dir and patron == "*.pdf":
                raise PermissionError(13, "acceso denegado", str(self))
            return original(self, patron)

        monkeypatch.setattr(Path, "rglob", rglob)
        run = drain(engine, tmp_path / "origen", tmp_path / "destino")
        assert completas(tmp_path / "destino") == []
        assert run.as_dict()["garantia"]["fallidos"] == 1

    def test_verificar_no_da_por_buena_una_completa_sin_sus_pdf(self, tmp_path):
        origen = tmp_path / "a.pdf"
        origen.write_bytes(b"%PDF-1.4 fake")
        carpeta = tmp_path / "a"
        carpeta.mkdir()
        tamano, modificado = constancias.huella_del_origen(origen)

        def constancia(salidas):
            return constancias.Constancia(
                origen="a.pdf",
                tamano=tamano,
                modificado_ns=modificado,
                estado=constancias.EstadoDeEntrega.COMPLETA,
                archivos=[],
                proceso={"paginas": 3, "salidas": salidas},
            )

        sin_pdf = constancias.verificar(constancia(2), origen, carpeta)
        assert sin_pdf.vigencia is constancias.Vigencia.INCOMPLETA
        assert "sin sus PDF" in sin_pdf.motivo
        # Un inventario sin dividir no copia ninguno y sigue valiendo.
        assert constancias.verificar(constancia(0), origen, carpeta).vigencia is constancias.Vigencia.VIGENTE


class TestF2SinConstanciaNoSeTocaElOriginal:
    def test_corrida_sola(self, workspace, tmp_path, monkeypatch):
        # Sola de verdad: sin la coordinación entre equipos, que ya lanzaba
        # ``EntregaIncompleta``.
        monkeypatch.setenv("BOTPDF_COORDINACION", "no")
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry())
        escribir = constancias.escribir

        def falla_la_completa(ruta, constancia, **kwargs):
            if constancia.estado == constancias.EstadoDeEntrega.COMPLETA:
                raise PermissionError(13, "acceso denegado", str(ruta))
            return escribir(ruta, constancia, **kwargs)

        monkeypatch.setattr(constancias, "escribir", falla_la_completa)
        run = drain(
            engine, tmp_path / "origen", tmp_path / "destino", disposition=SourceDisposition.MOVE
        )
        assert (tmp_path / "origen" / "a.pdf").is_file()
        assert not (tmp_path / "origen" / CONSUMED_DIR).exists()
        assert run.processed == 0 and run.failed == 1
        garantia = run.as_dict()["garantia"]
        assert garantia["fallidos"] == 1 and garantia["hallazgos"]["constancia"] == 1


class TestF4LibroSinDividir:
    def test_queda_retenido_con_su_original(self, workspace, tmp_path):
        put(tmp_path / "origen", "libro.pdf")
        informe = {"groups": [], "review_queue": [], "division_error": "MemoryError"}
        engine, _ = runner(workspace, JobRegistry(), report=informe)
        run = drain(
            engine, tmp_path / "origen", tmp_path / "destino", disposition=SourceDisposition.MOVE
        )
        assert (tmp_path / "origen" / "libro.pdf").is_file()
        [constancia] = constancias_en(tmp_path / "destino")
        assert constancia.estado == constancias.EstadoDeEntrega.RETENIDA
        carpeta = next((tmp_path / "destino").rglob(constancias.NOMBRE)).parent
        verificacion = constancias.verificar(constancia, tmp_path / "origen" / "libro.pdf", carpeta)
        assert verificacion.vigencia is constancias.Vigencia.INCOMPLETA
        garantia = run.as_dict()["garantia"]
        assert garantia["retenidos"] == 1 and garantia["dictamen"] == "con retenidos"

    def test_la_corrida_siguiente_lo_vuelve_a_intentar(self, workspace, tmp_path):
        put(tmp_path / "origen", "libro.pdf")
        informe = {"groups": [], "review_queue": [], "division_error": "MemoryError"}
        engine, _ = runner(workspace, JobRegistry(), report=informe)
        drain(engine, tmp_path / "origen", tmp_path / "destino")
        engine, procesados = runner(workspace, JobRegistry())
        drain(engine, tmp_path / "origen", tmp_path / "destino")
        assert procesados == ["libro.pdf"]


class TestF5LoNuncaIntentado:
    def test_se_suelta_de_lo_visto(self, tmp_path):
        run = FolderRun(id="x", source=tmp_path / "origen", destination=tmp_path / "destino")
        clave = str(tmp_path / "origen" / "sub" / "b.pdf")
        run.seen.add(clave)
        run.encolados.add(clave)
        FolderRunner._soltar_lo_nunca_intentado(run, [{"pdf": str(Path("sub") / "b.pdf"), "intentado": False}])
        assert clave not in run.seen and clave not in run.encolados

    def test_lo_ya_cerrado_no_se_suelta(self, tmp_path):
        run = FolderRun(id="x", source=tmp_path / "origen", destination=tmp_path / "destino")
        clave = str(tmp_path / "origen" / "a.pdf")
        run.seen.add(clave)
        run.garantia.ya_entregado("a.pdf")
        FolderRunner._soltar_lo_nunca_intentado(run, [{"pdf": "a.pdf", "intentado": False}])
        assert clave in run.seen

    def test_el_cierre_lo_procesa(self, workspace, tmp_path, monkeypatch):
        from resolutions.api import auditoria

        put(tmp_path / "origen", "b.pdf")
        engine, procesados = runner(workspace, JobRegistry())
        run = FolderRun(
            id="x",
            source=tmp_path / "origen",
            destination=tmp_path / "destino",
            state=RunState.PROCESSING,
        )
        # Lo vio el recorrido y nunca se intentó: un «hecho» de otro equipo sin constancia.
        run.seen.add(str(tmp_path / "origen" / "b.pdf"))
        llamadas = []

        def cuadrar(_runner, _run, **_kwargs):
            llamadas.append(1)
            if len(llamadas) == 1:
                return {"pdf_sin_entregar": [{"pdf": "b.pdf", "intentado": False}]}, []
            raise RuntimeError("fin de la prueba")

        monkeypatch.setattr(auditoria, "cuadrar", cuadrar)

        async def go():
            engine._loop = asyncio.get_running_loop()
            await engine._auditar_al_cerrar(run)

        asyncio.run(go())
        assert procesados == ["b.pdf"]


class TestF6FilasDeLoQueNoSeCerro:
    INFORME = {
        "groups": [{"code": "1"}],
        "review_queue": [],
        "filas_del_fuid": [{"asunto": "RESOLUCION DE PRUEBA", "pagina_inicial": 1, "notas": ""}],
    }

    def test_un_pdf_sin_cerrar_no_deja_sus_filas(self, workspace, tmp_path, monkeypatch):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry(), report=self.INFORME)
        escribir = constancias.escribir

        def falla_la_completa(ruta, constancia, **kwargs):
            if constancia.estado == constancias.EstadoDeEntrega.COMPLETA:
                raise PermissionError(13, "acceso denegado", str(ruta))
            return escribir(ruta, constancia, **kwargs)

        monkeypatch.setattr(constancias, "escribir", falla_la_completa)
        run = drain(engine, tmp_path / "origen", tmp_path / "destino", oficina="FACULTAD DE PRUEBA")
        assert run.failed == 1
        assert run.inventario_filas == []
        assert all(not filas for filas in run.filas_por_carpeta.values())
        assert run.filas_por_sumar == {}

    def test_un_pdf_cerrado_si(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry(), report=self.INFORME)
        run = drain(engine, tmp_path / "origen", tmp_path / "destino", oficina="FACULTAD DE PRUEBA")
        assert run.failed == 0
        assert len(run.inventario_filas) == 1
        assert run.filas_por_sumar == {}


class TestF9SinHuella:
    def test_el_original_se_queda(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry())
        run = FolderRun(
            id="x",
            source=tmp_path / "origen",
            destination=tmp_path / "destino",
            disposition=SourceDisposition.DELETE,
        )
        dispuesto = engine._dispose(run, tmp_path / "origen" / "a.pdf", (0, 0))
        assert (tmp_path / "origen" / "a.pdf").is_file()
        assert dispuesto is False
        assert any("huella" in aviso for aviso in run.avisos)
        assert run.as_dict()["garantia"]["hallazgos"]["original"] == 1

    def test_con_huella_se_dispone(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry())
        run = FolderRun(
            id="x",
            source=tmp_path / "origen",
            destination=tmp_path / "destino",
            disposition=SourceDisposition.DELETE,
        )
        huella = constancias.huella_del_origen(tmp_path / "origen" / "a.pdf")
        assert engine._dispose(run, tmp_path / "origen" / "a.pdf", huella) is True
        assert not (tmp_path / "origen" / "a.pdf").exists()


class TestLaTomaYLaLecturaDeVuelta:
    def test_otros_bytes_en_la_toma_frenan_antes_de_leer(self, workspace, tmp_path, monkeypatch):
        put(tmp_path / "origen", "a.pdf")
        engine, procesados = runner(workspace, JobRegistry())
        monkeypatch.setattr(disco, "_esperar_a_que_termine_de_copiarse", lambda *_a, **_k: (999_999, 1))
        run = drain(
            engine, tmp_path / "origen", tmp_path / "destino", disposition=SourceDisposition.MOVE
        )
        assert procesados == []
        assert (tmp_path / "origen" / "a.pdf").is_file()
        garantia = run.as_dict()["garantia"]
        assert garantia["fallidos"] == 1 and garantia["hallazgos"]["toma"] == 1

    def test_una_copia_que_no_se_lee_igual_frena(self, workspace, tmp_path, monkeypatch):
        put(tmp_path / "origen", "a.pdf")
        engine, _ = runner(workspace, JobRegistry())
        monkeypatch.setattr(aplicacion_entrega, "copia_exacta", lambda _a, _b: False)
        run = drain(
            engine, tmp_path / "origen", tmp_path / "destino", disposition=SourceDisposition.MOVE
        )
        assert completas(tmp_path / "destino") == []
        assert (tmp_path / "origen" / "a.pdf").is_file()
        assert run.failed == 1
        ultimos = run.as_dict()["garantia"]["ultimos_hallazgos"]
        assert any(h["etapa"] == "entrega" and h["severidad"] == "frena" for h in ultimos)

    def test_el_proceso_que_pierde_hojas_frena(self, workspace, tmp_path):
        put(tmp_path / "origen", "a.pdf")
        informe = {
            "groups": [{"code": "1"}],
            "review_queue": [],
            "comprobacion_de_la_entrega": {
                "comprobada": True,
                "problemas": [{"archivo": None, "pagina": 3, "tipo": "fuera", "texto": "hojas del original en ningún PDF: 3"}],
            },
        }
        engine, _ = runner(workspace, JobRegistry(), report=informe)
        run = drain(engine, tmp_path / "origen", tmp_path / "destino")
        assert completas(tmp_path / "destino") == []
        assert run.as_dict()["garantia"]["hallazgos"]["escritura"] == 1


def test_el_libro_rehace_el_cuadre(workspace, tmp_path):
    from resolutions.adapters.libro_de_garantias import LibroDeGarantiasJsonl
    from resolutions.application.motor_de_garantia import MotorDeGarantia

    put(tmp_path / "origen", "a.pdf", "b.pdf")
    engine, _ = runner(workspace, JobRegistry())
    run = drain(engine, tmp_path / "origen", tmp_path / "destino")
    final = run.garantia_al_cerrar()
    rehecho = MotorDeGarantia.desde_el_libro(LibroDeGarantiasJsonl(tmp_path / "garantias" / f"{run.id}.jsonl"))
    assert rehecho.as_dict(terminada=True) == final
    # Cada línea, un JSON.
    for linea in (tmp_path / "garantias" / f"{run.id}.jsonl").read_bytes().splitlines():
        json.loads(linea)


class TestLasDosFuentesAlCerrar:
    """El motor de la garantía contra el relistado del cierre: margen mínimo, dos fuentes iguales."""

    def test_una_corrida_limpia_cuadra_y_lo_escribe_en_el_analisis(self, workspace, tmp_path):
        from openpyxl import load_workbook

        put(tmp_path / "origen", "a.pdf", "b.pdf")
        engine, _ = runner(workspace, JobRegistry())
        run = drain(engine, tmp_path / "origen", tmp_path / "destino")
        assert run.comparacion is not None
        assert run.comparacion["garantia_no_cuadra"] == []
        libro = load_workbook(run.analisis, read_only=True)
        assert "Garantía por etapa" in libro.sheetnames
        valores = {fila[0]: fila[1] for fila in libro["Garantía por etapa"].iter_rows(min_row=2, values_only=True)}
        assert valores["PDF descubiertos"] == 2 and valores["Pendientes"] == 0 and valores["¿Cuadra?"] == "Sí"

    def test_si_no_cuadran_se_avisa(self, workspace, tmp_path):
        engine, _ = runner(workspace, JobRegistry())
        run = FolderRun(id="x", source=tmp_path / "origen", destination=tmp_path / "destino")
        run.garantia.descubierto("a.pdf")
        comparacion = {"pdf_origen": 3, "pdf_entregados": 0}
        engine._cuadrar_con_la_garantia(run, comparacion)
        assert len(comparacion["garantia_no_cuadra"]) == 1
        assert any("no dicen lo mismo" in aviso for aviso in run.avisos)

    def test_lo_que_entrego_otro_equipo_cuenta_como_cerrado(self, workspace, tmp_path):
        engine, _ = runner(workspace, JobRegistry())
        run = FolderRun(id="x", source=tmp_path / "origen", destination=tmp_path / "destino")
        run.garantia.descubierto("a.pdf")
        engine._contar_entregado_por_otro(run, tmp_path / "origen" / "a.pdf", "OTRO-PC", None)
        garantia = run.garantia.as_dict(terminada=True)
        assert garantia["pendientes"] == 0 and garantia["cerrados"] == 1
        assert garantia["ya_entregados"] == 1 and garantia["dictamen"] == "completa"


class TestElFuidDeLaCarpetaPorTandas:
    """H4 (2026-12-09): el FUID de la subcarpeta no se reescribe entero tras cada PDF cerrado."""

    def test_tres_cerrados_seguidos_una_escritura_y_una_tanda(self, workspace, tmp_path, monkeypatch):
        monkeypatch.setattr(modelo, "FUID_DE_CARPETA_CADA", 0.2)
        engine, _ = runner(workspace, JobRegistry())
        run = FolderRun(id="x", source=tmp_path / "origen", destination=tmp_path / "destino")
        escritas: list[str | None] = []
        monkeypatch.setattr(engine, "_sumar_filas_de_actas", lambda run, filas: None)
        monkeypatch.setattr(
            engine, "_escribir_inventario_de_actas", lambda run, solo_carpeta=None: escritas.append(solo_carpeta)
        )

        async def go():
            for i in range(3):
                origen = tmp_path / "origen" / f"{i}.pdf"
                run.filas_por_sumar[str(origen)] = ([{"archivo": f"{i}.pdf"}], {"UPD1"})
                await engine._cerrar_las_filas(run, origen, f"{i}.pdf")
            # El primero se escribe al momento; los otros dos esperan la tanda.
            assert escritas == ["UPD1"]
            assert run.fuid_pendientes == {"UPD1"}
            await asyncio.sleep(0.5)
            assert escritas == ["UPD1", "UPD1"]
            assert not run.fuid_pendientes

        asyncio.run(go())
