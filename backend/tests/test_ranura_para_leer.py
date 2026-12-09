"""La ranura sólo para leer (H1), la toma con lo ya listado (H2) y la entrega por espejo (H6), 2026-12-09.

Concurrencia real, con hilos y entregas lentas falsas (``disco._copiar_directo``
y ``disco._copiar`` con esperas cortas). Lo que fija cada clase:

- ``TestLaRanuraSoloParaLeer`` (H1): mientras un PDF entrega, otro ocupa la
  ranura, y nunca más lecturas a la vez que «Archivos en paralelo»; se toma en
  el orden de la carpeta; «Parar con calma» termina lo que lee y devuelve sin
  leer, y sin rastro, lo tomado por delante; tras una racha de fallos o con
  poco disco no se adelanta nada; con el ajuste apagado, la ranura envuelve
  todo el PDF, como antes.
- ``TestLaTomaConLoListado`` (H2): en la entrega plana, la vigencia no lee la
  constancia de las actas ni la de antes si el listado de la raíz asegura que
  su carpeta no está; con el ajuste apagado, las tres.
- ``TestLaEntregaPorEspejo`` (H6): dos PDF de actas del mismo espejo entregan
  en fila y nunca se pisan el nombre; dos de espejos distintos, a la vez; con
  el ajuste apagado, de una en una, como antes.
"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from resolutions.adapters.indice_electronico import FilaDelIndice, escribir_indice
from resolutions.api.corrida import archivos as disco
from resolutions.api.folders import FolderRun, FolderRunner, RunState
from resolutions.api.jobs import JobRegistry, JobState
from resolutions.api.settings import Settings

INDICE = "00.INDICE ELECTRONICO.xlsx"


def _ajustes(tmp_path: Path, **extra) -> Settings:
    settings = replace(
        Settings(),
        upload_dir=tmp_path / "uploads",
        output_dir=tmp_path / "outputs",
        ledger_path=tmp_path / "inventory.jsonl",
        pausa_tras_fallos=0.01,
        folder_documents=1,
        document_workers=1,
        **{"adelanto_de_la_toma": 2, **extra},
    )
    settings.ensure_directories()
    return settings


def _cajas(origen: Path, cuantas: int) -> list[str]:
    """Una caja de correspondencia por NIC, con un UPD cada una."""
    upds = []
    for n in range(1, cuantas + 1):
        (origen / f"100000{n}").mkdir(parents=True)
        (origen / f"100000{n}" / f"UPD{n}.pdf").write_bytes(b"%PDF-1.4 " + str(n).encode())
        upds.append(f"UPD{n}")
    return upds


class _Reloj:
    """Los tramos de cada cosa -- leer, copiar --, desde los hilos que los viven."""

    def __init__(self) -> None:
        self._cerrojo = threading.Lock()
        self.tramos: dict[str, list[tuple[float, float, str]]] = {}
        self.ahora: dict[str, int] = {}
        self.maximo: dict[str, int] = {}

    def tramo(self, que: str, quien: str, segundos: float, antes=None) -> None:
        inicio = time.monotonic()
        with self._cerrojo:
            self.ahora[que] = self.ahora.get(que, 0) + 1
            self.maximo[que] = max(self.maximo.get(que, 0), self.ahora[que])
        try:
            if antes is not None:
                antes()
            time.sleep(segundos)
        finally:
            with self._cerrojo:
                self.ahora[que] -= 1
                self.tramos.setdefault(que, []).append((inicio, time.monotonic(), quien))

    def se_solapan(self, uno: str, otro: str) -> bool:
        return any(
            a[0] < b[1] and b[0] < a[1] for a in self.tramos.get(uno, []) for b in self.tramos.get(otro, [])
        )


def _motor(ajustes: Settings, reloj: _Reloj, *, leer=0.25, esperar=None) -> tuple[FolderRunner, list[str]]:
    """Como el worker: lee (en un hilo, con su tramo) y deja sus PDF y su índice en su carpeta de trabajo."""
    registro = JobRegistry()
    leidos: list[str] = []

    async def run_job(job):
        upd = Path(job.filename).stem
        leidos.append(upd)
        antes = (lambda: esperar(upd)) if esperar is not None else None
        await asyncio.to_thread(reloj.tramo, "leer", upd, leer, antes)
        salida = ajustes.output_dir / job.id / upd
        salida.mkdir(parents=True, exist_ok=True)
        (salida / "01_RECLAMO.pdf").write_bytes(b"%PDF-1.4 " + upd.encode())
        fila = FilaDelIndice(
            nombre=f"RECLAMO DE {upd}", fecha_creacion=date(2024, 2, 8), fecha_incorporacion=date(2026, 10, 22),
            orden=1, paginas=3,
        )
        escribir_indice(salida, [fila], nic="1000265", territorial="MAGANGUE", nombre_del_expediente=upd)
        registro.mark_done(job, {"groups": [{"code": "01"}], "review_queue": [], "indice_electronico": INDICE})

    return FolderRunner(registro, ajustes, run_job, watch_interval=0.01), leidos


def _copia_lenta(monkeypatch, reloj: _Reloj, segundos: float) -> None:
    copiar = disco._copiar_directo

    def lenta(desde, carpeta, nombre, medir=None, **opciones):
        reloj.tramo("copiar", nombre, segundos)
        return copiar(desde, carpeta, nombre, medir, **opciones)

    monkeypatch.setattr(disco, "_copiar_directo", lenta)


def _correr(motor: FolderRunner, origen: Path, destino: Path, mientras=None, **opciones) -> FolderRun:
    async def ir():
        run = motor.start(str(origen), str(destino), task="segment", **opciones)
        for _ in range(3000):
            if not run.active:
                return run
            if mientras is not None:
                mientras(run)
            await asyncio.sleep(0.01)
        return run

    return asyncio.run(ir())


class TestLaRanuraSoloParaLeer:
    def test_mientras_uno_entrega_otro_ocupa_la_ranura(self, tmp_path, monkeypatch):
        origen, destino = tmp_path / "origen", tmp_path / "destino"
        _cajas(origen, 4)
        reloj = _Reloj()
        motor, leidos = _motor(_ajustes(tmp_path), reloj)
        _copia_lenta(monkeypatch, reloj, 0.4)

        run = _correr(motor, origen, destino)

        assert run.state is RunState.DONE, run.error
        assert sorted(leidos) == ["UPD1", "UPD2", "UPD3", "UPD4"]
        assert len(reloj.tramos["copiar"]) == 4
        # Una sola ranura: nunca dos lecturas a la vez.
        assert reloj.maximo["leer"] == 1
        # Y mientras un PDF entrega, otro se lee: la ranura no espera a la red.
        assert reloj.se_solapan("leer", "copiar")

    def test_apagada_la_ranura_envuelve_todo_el_pdf_como_antes(self, tmp_path, monkeypatch):
        origen, destino = tmp_path / "origen", tmp_path / "destino"
        _cajas(origen, 3)
        reloj = _Reloj()
        motor, leidos = _motor(_ajustes(tmp_path, ranura_solo_para_leer=False), reloj)
        _copia_lenta(monkeypatch, reloj, 0.3)

        run = _correr(motor, origen, destino)

        assert run.state is RunState.DONE, run.error
        assert len(leidos) == 3 and len(reloj.tramos["copiar"]) == 3
        assert reloj.maximo["leer"] == 1
        # Con una ranura que envuelve todo el PDF, leer y entregar van en fila.
        assert not reloj.se_solapan("leer", "copiar")
        assert motor._trabajadores(run) == 1

    def test_se_toma_en_el_orden_de_la_carpeta(self, tmp_path, monkeypatch):
        origen, destino = tmp_path / "origen", tmp_path / "destino"
        upds = _cajas(origen, 6)
        reloj = _Reloj()
        motor, leidos = _motor(_ajustes(tmp_path, adelanto_de_la_toma=3), reloj, leer=0.05)
        _copia_lenta(monkeypatch, reloj, 0.1)

        run = _correr(motor, origen, destino)

        assert run.state is RunState.DONE, run.error
        assert sorted(leidos) == upds
        # La toma sigue en fila: los trabajos se crean en el orden de la
        # carpeta. Leer, por orden de llegada al turno: el que ya bajó no
        # espera al que todavía baja.
        assert [Path(motor._registry.get(i).filename).as_posix() for i in run.job_ids] == [
            f"100000{n}/UPD{n}.pdf" for n in range(1, 7)
        ]

    def test_parar_con_calma_devuelve_sin_leer_lo_tomado_por_delante(self, tmp_path, monkeypatch):
        origen, destino = tmp_path / "origen", tmp_path / "destino"
        _cajas(origen, 5)
        reloj = _Reloj()
        sigue = threading.Event()

        def esperar(upd: str) -> None:
            if upd == "UPD1":
                sigue.wait(10)

        motor, leidos = _motor(_ajustes(tmp_path), reloj, leer=0.05, esperar=esperar)
        ordenada: list[int] = []

        def mientras(run: FolderRun) -> None:
            # El primero leyendo y dos más tomados por delante: «Parar con calma».
            if not ordenada and leidos and len(run.tomados) == 3:
                ordenada.append(len(run.tomados))
                motor._obedecer(run.id, {"modo": "calma", "equipo_que_ordena": "PRUEBA"})
                sigue.set()

        run = _correr(motor, origen, destino, mientras=mientras)

        assert ordenada == [3]
        assert run.state is RunState.STOPPED, run.error
        # Sólo se leyó el que estaba leyendo; los de delante se devolvieron sin
        # leer, como si no se hubieran tomado: ni tarjeta, ni cancelados, ni fila
        # en el inventario de procesos, ni fallidos.
        assert leidos == ["UPD1"]
        assert run.failed == 0
        estados = {Path(motor._registry.get(i).filename).as_posix(): motor._registry.get(i).state for i in run.job_ids}
        assert estados == {"1000001/UPD1.pdf": JobState.DONE}
        assert not [job for job in motor._registry.list() if job.state is JobState.CANCELLED]
        assert sorted(run.procesos) == [str(Path("1000001/UPD1.pdf"))]
        assert not run.seen & {str(origen / "1000002" / "UPD2.pdf"), str(origen / "1000003" / "UPD3.pdf")}
        # La pantalla dice qué termina y qué devuelve.
        assert any(
            "termina el PDF que tiene en curso, devuelve sin leer los 2 que tenía tomados por delante" in aviso
            for aviso in run.avisos
        ), run.avisos
        # El que leía, entregado entero.
        assert (destino / "1000001" / "01_RECLAMO.pdf").exists()
        assert not (destino / "1000002").exists()
        assert run.leyendo == 0 and not run.esperan_leer and not run.tomados and not run.por_delante

    def test_tras_una_racha_de_fallos_o_sin_disco_no_se_adelanta(self, tmp_path, monkeypatch):
        motor, _ = _motor(_ajustes(tmp_path, adelanto_de_la_toma=3), _Reloj())
        run = FolderRun(id="r", source=tmp_path, destination=tmp_path)
        assert motor._adelanto(run) == 3
        run.a_la_vez = 1
        assert motor._adelanto(run) == 0
        run.a_la_vez = None
        monkeypatch.setattr(FolderRunner, "DISCO_PARA_ADELANTAR", 10**30)
        motor._disco_libre = None
        assert motor._adelanto(run) == 0
        apagado, _ = _motor(_ajustes(tmp_path, ranura_solo_para_leer=False, adelanto_de_la_toma=3), _Reloj())
        assert apagado._adelanto(run) == 0 and apagado._adelanto_maximo() == 0

    @pytest.mark.parametrize(("valor", "encendido"), [(None, True), ("no", False), ("0", False), ("si", True), ("xx", True)])
    def test_el_ajuste_se_apaga_desde_el_entorno(self, monkeypatch, valor, encendido):
        if valor is None:
            monkeypatch.delenv("RESOLUTIONS_RANURA_SOLO_PARA_LEER", raising=False)
        else:
            monkeypatch.setenv("RESOLUTIONS_RANURA_SOLO_PARA_LEER", valor)
        monkeypatch.setenv("RESOLUTIONS_ADELANTO_DE_LA_TOMA", "4")
        ajustes = Settings.from_env()
        assert ajustes.ranura_solo_para_leer is encendido
        assert ajustes.adelanto_de_la_toma == 4


class TestLaTomaConLoListado:
    @staticmethod
    def _lecturas(tmp_path, monkeypatch, *, con_nic: bool, **extra) -> list[Path]:
        from resolutions.api import constancia as constancias
        from resolutions.api.corrida.listados import DestinoListado

        (tmp_path / "origen" / "1000001").mkdir(parents=True)
        (tmp_path / "destino").mkdir()
        if con_nic:
            (tmp_path / "destino" / "1000001").mkdir()
        pdf = tmp_path / "origen" / "1000001" / "UPD1.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        motor = FolderRunner(JobRegistry(), _ajustes(tmp_path, **extra), None)
        run = FolderRun(id="r", source=tmp_path / "origen", destination=tmp_path / "destino", task="segment")
        run.destino_listado = DestinoListado(run.destination)
        leidas: list[Path] = []
        leer = constancias.leer_si_hay

        def contar(ruta):
            leidas.append(ruta)
            return leer(ruta)

        monkeypatch.setattr(constancias, "leer_si_hay", contar)
        motor._vigencia(run, pdf)
        return leidas

    def test_con_su_nic_en_el_destino_no_lee_la_de_las_actas(self, tmp_path, monkeypatch):
        leidas = self._lecturas(tmp_path, monkeypatch, con_nic=True)
        destino = tmp_path / "destino"
        # La suya y la de antes (su NIC está: lo de dentro no lo sabe el listado).
        assert leidas == [
            destino / "1000001" / leidas[0].name,
            destino / "1000001" / "UPD1" / leidas[1].name,
        ]

    def test_sin_su_nic_solo_lee_la_suya(self, tmp_path, monkeypatch):
        leidas = self._lecturas(tmp_path, monkeypatch, con_nic=False)
        assert leidas == [tmp_path / "destino" / "1000001" / leidas[0].name]

    @pytest.mark.parametrize(("valor", "encendido"), [(None, True), ("no", False), ("off", False)])
    def test_el_ajuste_se_apaga_desde_el_entorno(self, monkeypatch, valor, encendido):
        if valor is None:
            monkeypatch.delenv("RESOLUTIONS_TOMA_CON_LO_LISTADO", raising=False)
        else:
            monkeypatch.setenv("RESOLUTIONS_TOMA_CON_LO_LISTADO", valor)
        assert Settings.from_env().toma_con_lo_listado is encendido

    def test_apagado_lee_las_tres_como_antes(self, tmp_path, monkeypatch):
        leidas = self._lecturas(tmp_path, monkeypatch, con_nic=False, toma_con_lo_listado=False)
        assert len(leidas) == 3

    def test_la_de_antes_vale_aunque_no_se_lean_las_actas(self, tmp_path, monkeypatch):
        """Una entrega de antes del 2026-10-21 sigue saltándose: su constancia se lee."""
        from resolutions.api import constancia as constancias
        from resolutions.api.constancia import Constancia, Vigencia
        from resolutions.api.corrida.listados import DestinoListado

        (tmp_path / "origen" / "1000001").mkdir(parents=True)
        pdf = tmp_path / "origen" / "1000001" / "UPD1.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        antes = tmp_path / "destino" / "1000001" / "UPD1"
        antes.mkdir(parents=True)
        (antes / "01_RECLAMO.pdf").write_bytes(b"%PDF-1.4 entregado")
        estado = pdf.stat()
        constancias.escribir(
            antes / constancias.NOMBRE,
            Constancia(origen="1000001/UPD1.pdf", tamano=estado.st_size, modificado_ns=estado.st_mtime_ns, job_id="j"),
        )
        motor = FolderRunner(JobRegistry(), _ajustes(tmp_path), None)
        run = FolderRun(id="r", source=tmp_path / "origen", destination=tmp_path / "destino", task="segment")
        run.destino_listado = DestinoListado(run.destination)

        vigencia, constancia = motor._vigencia(run, pdf)

        assert constancia is not None and constancia.origen == "1000001/UPD1.pdf"
        assert vigencia is not Vigencia.SIN_CONSTANCIA


class TestLaEntregaPorEspejo:
    @staticmethod
    def _corrida(tmp_path, **extra):
        motor = FolderRunner(JobRegistry(), _ajustes(tmp_path, **extra), run_job=None)
        (tmp_path / "UPD").mkdir()
        (tmp_path / "destino").mkdir()
        run = FolderRun(id="r1", source=tmp_path / "UPD", destination=tmp_path / "destino", task="both")
        return motor, run

    @staticmethod
    def _suelta(sub: Path, archivo: str, nombre: str, contenido: bytes, id_: str):
        from resolutions.api.jobs import Job
        from resolutions.application.acta_consejo import SE_ENTREGA_COMO, YA_ERA_UN_ACTA

        sub.mkdir(parents=True, exist_ok=True)
        (sub / archivo).write_bytes(contenido)
        job = Job(id=id_, filename=f"{sub.name}/{archivo}", source=sub / archivo, owns_source=False)
        job.report = {
            "inventario_actas": [
                {"archivo": archivo, "acta": "ACTA ORDINARIA No. 022", "fecha": "17-12-2012",
                 "folio_inicial": 1, "folio_final": 4, "folios": 4, "resumen": "N/A",
                 "observaciones": "", "pagina_inicial": 1, "pagina_final": 4, "numero": "022",
                 "resultado": f"{YA_ERA_UN_ACTA}; {SE_ENTREGA_COMO} {nombre}"},
            ],
            "nombre_del_pdf": nombre,
        }
        return job

    @staticmethod
    def _copia_lenta(monkeypatch, reloj: _Reloj, segundos: float) -> None:
        copiar = disco._copiar

        def lenta(desde, hasta, *args, **opciones):
            reloj.tramo("copiar", Path(hasta).parent.name, segundos)
            return copiar(desde, hasta, *args, **opciones)

        monkeypatch.setattr(disco, "_copiar", lenta)

    @staticmethod
    def _a_la_vez(motor, run, trabajos) -> list:
        """Entrega cada PDF en su hilo, todos a la vez; devuelve sus entregas o sus errores."""
        salida: list = [None] * len(trabajos)
        salida_de_la_barrera = threading.Barrier(len(trabajos))

        def entregar(indice, job, origen):
            salida_de_la_barrera.wait(5)
            try:
                salida[indice] = motor._deliver(run, job, origen)
            except Exception as error:  # noqa: BLE001 - la prueba lo mira
                salida[indice] = error

        hilos = [
            threading.Thread(target=entregar, args=(i, job, origen)) for i, (job, origen) in enumerate(trabajos)
        ]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(20)
        return salida

    NOMBRE = "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf"

    @pytest.mark.parametrize("por_espejo", [True, False])
    def test_dos_sueltas_del_mismo_espejo_no_se_pisan_el_nombre(self, tmp_path, monkeypatch, por_espejo):
        pytest.importorskip("openpyxl")
        motor, run = self._corrida(tmp_path, entrega_por_espejo=por_espejo)
        reloj = _Reloj()
        self._copia_lenta(monkeypatch, reloj, 0.3)
        sub = run.source / "UPD2"
        trabajos = [
            (self._suelta(sub, "1N22.pdf", self.NOMBRE, b"%PDF primera", "j1"), sub / "1N22.pdf"),
            (self._suelta(sub, "2N22 copia.pdf", self.NOMBRE, b"%PDF segunda", "j2"), sub / "2N22 copia.pdf"),
        ]

        entregas = self._a_la_vez(motor, run, trabajos)

        assert all(not isinstance(e, Exception) and not e.fallos for e in entregas), entregas
        espejo = run.destination / "UPD" / "UPD2"
        contenidos = sorted(p.read_bytes() for p in espejo.glob("*.pdf"))
        # Las dos llegan: una con el nombre de su fila y la otra con el suyo.
        assert contenidos == [b"%PDF primera", b"%PDF segunda"]
        assert (espejo / self.NOMBRE).exists()
        assert len(list(espejo.glob("*.pdf"))) == 2
        # Las del mismo espejo, en fila.
        assert reloj.maximo["copiar"] == 1
        assert len(run.deliveries) == 2

    def test_dos_de_espejos_distintos_entregan_a_la_vez(self, tmp_path, monkeypatch):
        motor, run = self._corrida(tmp_path)
        reloj = _Reloj()
        self._copia_lenta(monkeypatch, reloj, 0.4)
        trabajos = [
            (self._suelta(run.source / f"UPD{n}", f"{n}N22.pdf", self.NOMBRE, f"%PDF {n}".encode(), f"j{n}"),
             run.source / f"UPD{n}" / f"{n}N22.pdf")
            for n in (1, 2, 3)
        ]

        entregas = self._a_la_vez(motor, run, trabajos)

        assert all(not isinstance(e, Exception) and not e.fallos for e in entregas), entregas
        for n in (1, 2, 3):
            assert (run.destination / "UPD" / f"UPD{n}" / self.NOMBRE).read_bytes() == f"%PDF {n}".encode()
        assert reloj.maximo["copiar"] >= 2
        assert run.delivered == 3

    def test_apagado_entregan_de_una_en_una_como_antes(self, tmp_path, monkeypatch):
        motor, run = self._corrida(tmp_path, entrega_por_espejo=False)
        reloj = _Reloj()
        self._copia_lenta(monkeypatch, reloj, 0.2)
        trabajos = [
            (self._suelta(run.source / f"UPD{n}", f"{n}N22.pdf", self.NOMBRE, f"%PDF {n}".encode(), f"j{n}"),
             run.source / f"UPD{n}" / f"{n}N22.pdf")
            for n in (1, 2, 3)
        ]

        entregas = self._a_la_vez(motor, run, trabajos)

        assert all(not isinstance(e, Exception) and not e.fallos for e in entregas), entregas
        assert reloj.maximo["copiar"] == 1
        assert run.delivered == 3

    @pytest.mark.parametrize(("valor", "encendido"), [(None, True), ("no", False), ("false", False)])
    def test_el_ajuste_se_apaga_desde_el_entorno(self, monkeypatch, valor, encendido):
        if valor is None:
            monkeypatch.delenv("RESOLUTIONS_ENTREGA_POR_ESPEJO", raising=False)
        else:
            monkeypatch.setenv("RESOLUTIONS_ENTREGA_POR_ESPEJO", valor)
        assert Settings.from_env().entrega_por_espejo is encendido

    def test_la_constancia_completa_va_con_el_cerrojo_de_su_espejo(self, tmp_path, monkeypatch):
        """Y no con el de la corrida: mientras se cierra la de un espejo, la memoria sigue libre."""
        from resolutions.api import constancia as constancias

        motor, run = self._corrida(tmp_path)
        sub = run.source / "UPD1"
        job = self._suelta(sub, "1N22.pdf", self.NOMBRE, b"%PDF 1", "j1")
        origen = sub / "1N22.pdf"
        entrega = motor._deliver(run, job, origen)
        assert not entrega.fallos
        libre: list[bool] = []
        escribir = constancias.escribir

        def mirando(ruta, constancia, **opciones):
            # Desde otro hilo: el de la corrida, libre; el del espejo, tomado.
            from resolutions.api.correccion_del_re import cerrojo_de_la_carpeta

            def probar():
                libre.append(run.cerrojo.acquire(timeout=1))
                if libre[-1]:
                    run.cerrojo.release()
                espejo = cerrojo_de_la_carpeta(entrega.base)
                libre.append(espejo.acquire(timeout=0.1))
                if libre[-1]:
                    espejo.release()

            hilo = threading.Thread(target=probar)
            hilo.start()
            hilo.join(5)
            return escribir(ruta, constancia, **opciones)

        monkeypatch.setattr(constancias, "escribir", mirando)
        assert motor._dejar_constancia(run, job, origen, (0, 0), entrega) is True
        assert libre == [True, False]
