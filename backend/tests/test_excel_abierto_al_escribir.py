"""Un Excel de la entrega abierto en el momento de escribirlo no deja el inventario a medias.

El 2026-12-11 el operador revisaba «00.FUID GENERAL.xlsx» mientras la corrida
terminaba: la escritura final no pudo reemplazarlo (Windows no deja reemplazar
lo que Excel tiene abierto) y el general se quedó con 4 de las 5 cajas, sin las
431 filas de la última, aunque el bot las tenía. Desde entonces:

- lo armado nunca se tira: queda al lado como «… (ACTUALIZADO).xlsx», y el aviso
  dice dónde;
- en cuanto el original se puede escribir, se escribe con su nombre y la copia
  se retira -- a mitad de corrida en la pasada siguiente; al cerrarla, un
  vigilante lo reescribe cuando el operador lo cierra --;
- el FUID de cada subcarpeta ya no deja «(2)» que nadie retiraba.
"""

from __future__ import annotations

import asyncio
import errno
import os
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")

from resolutions.adapters import guardar_libro as modulo  # noqa: E402
from resolutions.adapters.guardar_libro import (  # noqa: E402
    LibroAbierto,
    copia_al_dia,
    guardar_libro,
    original_de,
    sigue_abierto,
)

GENERAL = "00.FUID GENERAL.xlsx"


def _libro(texto: str):
    libro = openpyxl.Workbook()
    libro.active["A1"] = texto
    return libro


def _texto(ruta: Path) -> str:
    return openpyxl.load_workbook(ruta).active["A1"].value


@pytest.fixture
def abiertos(monkeypatch):
    """Los archivos que «Excel tiene abiertos»: reemplazarlos o abrirlos para escribir da acceso denegado."""
    tomados: set[Path] = set()
    reemplazar = os.replace

    def replace(desde, hasta):
        if Path(hasta) in tomados:
            raise PermissionError(errno.EACCES, "Acceso denegado", str(hasta))
        return reemplazar(desde, hasta)

    monkeypatch.setattr(modulo, "ESPERAS_SI_ESTA_ABIERTO", ())
    monkeypatch.setattr(modulo.os, "replace", replace)
    return tomados


class TestGuardarLibroConElDestinoAbierto:
    def test_lo_armado_queda_al_lado_y_el_abierto_no_se_toca(self, tmp_path, abiertos):
        ruta = guardar_libro(_libro("4 cajas"), tmp_path / GENERAL)
        abiertos.add(ruta)

        with pytest.raises(LibroAbierto) as error:
            guardar_libro(_libro("5 cajas"), ruta)

        assert error.value.copia == tmp_path / "00.FUID GENERAL (ACTUALIZADO).xlsx"
        assert _texto(error.value.copia) == "5 cajas"
        assert _texto(ruta) == "4 cajas"
        # Ningún temporal en la carpeta.
        assert {p.name for p in tmp_path.iterdir()} == {GENERAL, "00.FUID GENERAL (ACTUALIZADO).xlsx"}

    def test_el_aviso_dice_cual_esta_abierto_y_donde_quedo_lo_al_dia(self, tmp_path, abiertos):
        abiertos.add(tmp_path / GENERAL)
        with pytest.raises(LibroAbierto) as error:
            guardar_libro(_libro("x"), tmp_path / GENERAL)

        texto = str(error.value)
        assert "«00.FUID GENERAL.xlsx» está abierto" in texto
        assert "«00.FUID GENERAL (ACTUALIZADO).xlsx»" in texto
        # Quien sólo sabía de PermissionError lo sigue atrapando.
        assert isinstance(error.value, PermissionError)

    def test_al_cerrarlo_se_escribe_con_su_nombre_y_la_copia_se_retira(self, tmp_path, abiertos):
        ruta = tmp_path / GENERAL
        abiertos.add(ruta)
        with pytest.raises(LibroAbierto):
            guardar_libro(_libro("5 cajas"), ruta)

        abiertos.clear()
        guardar_libro(_libro("5 cajas"), ruta)

        assert _texto(ruta) == "5 cajas"
        assert [p.name for p in tmp_path.iterdir()] == [GENERAL]

    def test_si_la_copia_tambien_esta_abierta_va_a_la_siguiente(self, tmp_path, abiertos):
        ruta = tmp_path / GENERAL
        abiertos.update({ruta, copia_al_dia(ruta)})

        with pytest.raises(LibroAbierto) as error:
            guardar_libro(_libro("x"), ruta)

        assert error.value.copia.name == "00.FUID GENERAL (ACTUALIZADO) (2).xlsx"

    def test_otro_fallo_del_disco_no_se_confunde_con_abierto(self, tmp_path, monkeypatch):
        def lleno(desde, hasta):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(modulo.os, "replace", lleno)
        with pytest.raises(OSError) as error:
            guardar_libro(_libro("x"), tmp_path / "a.xlsx")

        assert not isinstance(error.value, LibroAbierto)
        assert list(tmp_path.iterdir()) == []

    def test_lo_que_dejo_otro_con_ese_nombre_no_se_borra(self, tmp_path):
        # Una «(ACTUALIZADO)» que no dejó este proceso -- de otra corrida, a
        # mano -- no se retira al escribir el original.
        ajena = tmp_path / "00.FUID GENERAL (ACTUALIZADO).xlsx"
        ajena.write_bytes(b"de otro")
        guardar_libro(_libro("x"), tmp_path / GENERAL)

        assert ajena.read_bytes() == b"de otro"


class TestNombres:
    def test_copia_y_original_van_y_vuelven(self):
        ruta = Path("D:/destino/UPD3859677/UPD3859677__FUID.xlsx")
        assert copia_al_dia(ruta).name == "UPD3859677__FUID (ACTUALIZADO).xlsx"
        assert original_de(copia_al_dia(ruta)) == ruta
        assert original_de(ruta) == ruta


class TestSigueAbierto:
    def test_uno_cerrado_o_que_no_esta_no(self, tmp_path):
        ruta = tmp_path / "a.xlsx"
        assert sigue_abierto(ruta) is False
        ruta.write_bytes(b"x")
        assert sigue_abierto(ruta) is False

    def test_uno_tomado_si(self, tmp_path, monkeypatch):
        ruta = tmp_path / "a.xlsx"
        ruta.write_bytes(b"x")

        def tomado(*_a, **_k):
            raise PermissionError(errno.EACCES, "Acceso denegado", str(ruta))

        monkeypatch.setattr("builtins.open", tomado)
        assert sigue_abierto(ruta) is True


# --- La corrida ----------------------------------------------------------------


@pytest.fixture
def corrida(tmp_path):
    from dataclasses import replace

    from resolutions.api.folders import FolderRun, FolderRunner
    from resolutions.api.jobs import JobRegistry
    from resolutions.api.settings import Settings

    settings = replace(Settings(), output_dir=tmp_path / "outputs")
    (tmp_path / "prueba").mkdir()
    (tmp_path / "destino").mkdir()
    runner = FolderRunner(JobRegistry(), settings, run_job=None)
    run = FolderRun(id="r1", source=tmp_path / "prueba", destination=tmp_path / "destino", task="both")
    return runner, run


def _fila(upd: str, numero: int) -> dict:
    return {
        "orden": numero,
        "asunto": f"RESOLUCION {numero:03d}-1951 - POR LA CUAL SE NOMBRA",
        "codigo_trd": "N/A",
        "consecutivo_inicial": str(numero),
        "consecutivo_final": str(numero),
        "fecha_inicial": "05/01/1951",
        "fecha_final": "05/01/1951",
        "caja": "N/A",
        "carpeta": upd,
        "tomo": "N/A",
        "otro": "N/A",
        "folios": 1,
        "folios_siar": 1,
        "soporte": "N/A",
        "frecuencia": "N/A",
        "notas": "N/A",
        "pagina_inicial": numero,
    }


class TestLaCorrida:
    def test_el_fuid_de_la_carpeta_abierto_queda_al_dia_al_lado_y_vuelve_a_su_nombre(self, corrida, abiertos):
        from resolutions.adapters.fuid_reader import leer_fuid
        from resolutions.api.folders import FolderRunner

        runner, run = corrida
        destino = run.destination / "UPD3859677" / "UPD3859677__FUID.xlsx"
        FolderRunner._escribir_un_fuid(run, [_fila("UPD3859677", 1)], destino, carpeta="UPD3859677")
        abiertos.add(destino)

        escrito = FolderRunner._escribir_un_fuid(
            run, [_fila("UPD3859677", 1), _fila("UPD3859677", 2)], destino, carpeta="UPD3859677"
        )

        assert escrito.name == "UPD3859677__FUID (ACTUALIZADO).xlsx"
        assert len(leer_fuid(escrito).filas) == 2
        assert "FUID UPD3859677" in run.abiertos
        assert any("está abierto" in aviso for aviso in run.avisos)
        # Nunca un «(2)».
        assert not list(destino.parent.glob("* (2)*"))

        # El PDF siguiente, con el original ya cerrado: vuelve a su nombre
        # aunque se le pase la copia, y la copia y el aviso se retiran.
        abiertos.clear()
        de_nuevo = FolderRunner._escribir_un_fuid(
            run, [_fila("UPD3859677", 1), _fila("UPD3859677", 2)], escrito, carpeta="UPD3859677"
        )
        assert de_nuevo == destino
        assert sorted(p.name for p in destino.parent.iterdir()) == ["UPD3859677__FUID.xlsx"]
        assert run.abiertos == {}
        assert not any("está abierto" in aviso for aviso in run.avisos)

    def test_el_general_abierto_al_cerrar_lleva_todas_las_cajas_al_lado_y_la_descarga_apunta_ahi(
        self, corrida, abiertos
    ):
        from resolutions.adapters.fuid_reader import leer_fuid

        runner, run = corrida
        cuatro = [_fila(f"UPD385968{n}", n) for n in range(1, 5)]
        runner._escribir_general(run, GENERAL, lambda: runner._escribir_el_fuid_general(run, [], cuatro))
        general = Path(run.inventario)
        assert general.name == GENERAL
        abiertos.add(general)

        cinco = [*cuatro, _fila("UPD3859677", 5)]
        runner._escribir_general(run, GENERAL, lambda: runner._escribir_el_fuid_general(run, [], cinco))

        copia = general.with_name("00.FUID GENERAL (ACTUALIZADO).xlsx")
        assert run.inventario == str(copia)
        assert len(leer_fuid(copia).filas) == 5
        assert len(leer_fuid(general).filas) == 4
        assert GENERAL in run.abiertos

        # El operador lo cierra: el vigilante lo reescribe con su nombre.
        abiertos.clear()
        asyncio.run(self._vigilar(runner, run))
        assert len(leer_fuid(general).filas) == 5
        assert not copia.exists()
        assert run.inventario == str(general)
        assert run.abiertos == {}

    def test_el_analisis_y_el_lote_tambien_se_anotan(self, corrida, abiertos, monkeypatch):
        from resolutions.adapters import analisis_de_la_entrega

        runner, run = corrida
        ruta = run.destination / "00.ANALISIS DE LA ENTREGA.xlsx"

        def escribir(destino, *_a, **_k):
            return guardar_libro(_libro("análisis"), Path(destino) / ruta.name)

        monkeypatch.setattr(analisis_de_la_entrega, "escribir_analisis", escribir)
        abiertos.add(ruta)
        runner._escribir_el_analisis(run, [], [])

        assert run.analisis == str(ruta.with_name("00.ANALISIS DE LA ENTREGA (ACTUALIZADO).xlsx"))
        assert "00.ANALISIS DE LA ENTREGA" in run.abiertos

        abiertos.clear()
        runner._escribir_el_analisis(run, [], [])
        assert run.analisis == str(ruta)
        assert run.abiertos == {}

    def test_el_vigilante_espera_mientras_siga_abierto(self, corrida, monkeypatch):
        import resolutions.api.folders as folders

        runner, run = corrida
        llamadas = []
        run.abiertos["X"] = (run.destination / "X.xlsx", lambda: llamadas.append(1), "aviso")
        monkeypatch.setattr(folders, "sigue_abierto", lambda _ruta: True)
        monkeypatch.setattr(folders, "ABIERTOS_ESPERA_MAXIMA", 0.05)

        asyncio.run(self._vigilar(runner, run))

        assert llamadas == []
        assert any("Siguen abiertos «X.xlsx»" in aviso for aviso in run.avisos)

    def test_el_vigilante_cede_si_otra_corrida_toma_el_destino(self, corrida, monkeypatch):
        from dataclasses import replace

        import resolutions.api.folders as folders

        runner, run = corrida
        llamadas = []
        run.abiertos["X"] = (run.destination / "X.xlsx", lambda: llamadas.append(1), "aviso")
        otra = replace(run, id="r2", abiertos={})
        runner._runs["r2"] = otra
        monkeypatch.setattr(folders, "sigue_abierto", lambda _ruta: False)

        asyncio.run(self._vigilar(runner, run))

        assert otra.active
        assert llamadas == []

    @staticmethod
    async def _vigilar(runner, run):
        import resolutions.api.folders as folders

        folders.ABIERTOS_PRIMERA_MIRADA, antes = 0.0, folders.ABIERTOS_PRIMERA_MIRADA
        try:
            await runner._esperar_que_los_cierren(run)
        finally:
            folders.ABIERTOS_PRIMERA_MIRADA = antes
