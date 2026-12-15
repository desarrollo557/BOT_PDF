"""Las resoluciones que repiten número en el legajo: la copia, la anulada y la fecha (el operador, 2026-12-15).

«Corrige los repetidos de las resoluciones anuladas y las copias», ante los 45
números repetidos de la carpeta 13 de Medicina. La misma hoja escaneada dos
veces lleva «- COPIA»; la tachada, «- ANULADA», mirada por la IA sólo si la
fecha no las distingue; dos resoluciones distintas, cada una su fecha. Y todo
nombre que sale pasa por la puerta del estándar.

Sin red ni datos reales: hojas dibujadas aquí y números inventados.
"""

from __future__ import annotations

import random
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from resolutions.adapters.hojas_iguales import ComparadorDeHojas
from resolutions.application.resolution_fuid import fecha_del_grupo, nombres_sin_repetir
from resolutions.domain.estandar_de_nombres import cumplimiento_de_la_entrega
from resolutions.domain.grouping import GroupingResult, PageGroup
from resolutions.domain.resolution_code import ResolutionCode


def _grupo(codigo: str, paginas: list[int], fecha: str | None = None) -> PageGroup:
    return PageGroup(code=ResolutionCode.parse(codigo), page_numbers=paginas, fecha=fecha)


def _nombres(grupos: list[PageGroup]) -> list[str | None]:
    return [f"RESOLUCION {g.code.value}" for g in grupos]


def _fecha(grupo: PageGroup) -> str:
    return fecha_del_grupo(grupo)


class TestLosNombres:
    def test_la_misma_hoja_escaneada_dos_veces_es_copia(self) -> None:
        grupos = [_grupo("359-1950", [1]), _grupo("360-1950", [2]), _grupo("360-1950", [3])]
        nombres = nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha, misma_hoja=lambda a, b: {a, b} == {2, 3})
        assert nombres == ["RESOLUCION 359-1950", "RESOLUCION 360-1950", "RESOLUCION 360-1950 - COPIA"]

    def test_con_fechas_distintas_cada_una_lleva_la_suya_sin_preguntar_a_la_ia(self) -> None:
        grupos = [_grupo("038-1946", [1], "1946-04-24"), _grupo("038-1946", [3], "1946-05-02")]
        preguntadas: list[int] = []
        nombres = nombres_sin_repetir(
            grupos,
            _nombres(grupos),
            fecha_de=_fecha,
            misma_hoja=lambda a, b: False,
            anulada=lambda p: preguntadas.append(p) or False,
        )
        assert nombres == ["RESOLUCION 038-1946 - 24-04-1946", "RESOLUCION 038-1946 - 02-05-1946"]
        assert preguntadas == []

    def test_la_misma_fecha_pregunta_por_la_anulada(self) -> None:
        grupos = [_grupo("173-1949", [5], "1949-11-06"), _grupo("173-1949", [6], "1949-11-06")]
        nombres = nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha, anulada=lambda p: p == 5)
        assert nombres == ["RESOLUCION 173-1949 - ANULADA", "RESOLUCION 173-1949"]

    def test_sin_la_ia_ni_fecha_que_distinga_no_se_inventa(self) -> None:
        grupos = [_grupo("002-1955", [1], "1955-01-12"), _grupo("002-1955", [2], "1955-01-12")]
        assert nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha) == _nombres(grupos)
        # Si la IA las ve tachadas a las dos, tampoco: no hay cuál es la vigente.
        assert nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha, anulada=lambda p: True) == _nombres(grupos)

    def test_una_fecha_sin_leer_no_distingue(self) -> None:
        grupos = [_grupo("064-1934", [1], "1934-10-16"), _grupo("064-1934", [2])]
        assert nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha) == _nombres(grupos)

    def test_tras_la_anulada_las_vigentes_se_distinguen_por_su_fecha(self) -> None:
        grupos = [
            _grupo("044-1947", [1], "1947-05-13"),
            _grupo("044-1947", [2], "1947-05-13"),
            _grupo("044-1947", [3], "1947-10-30"),
        ]
        nombres = nombres_sin_repetir(grupos, _nombres(grupos), fecha_de=_fecha, anulada=lambda p: p == 1)
        assert nombres == [
            "RESOLUCION 044-1947 - ANULADA",
            "RESOLUCION 044-1947 - 13-05-1947",
            "RESOLUCION 044-1947 - 30-10-1947",
        ]

    def test_lo_que_no_se_repite_y_las_previas_no_cambian(self) -> None:
        grupos = [_grupo("PREVIAS-1", [1]), _grupo("PREVIAS-1", [2]), _grupo("001-1950", [3])]
        nombres = ["PORTADA", "PORTADA", "RESOLUCION 001-1950"]
        assert nombres_sin_repetir(grupos, nombres, fecha_de=_fecha, misma_hoja=lambda a, b: True) == nombres


class TestLaPuertaDelEstandar:
    def test_los_nombres_distinguidos_cumplen_el_estandar(self) -> None:
        archivos = [
            "01_RESOLUCION 360-1950.pdf",
            "02_RESOLUCION 360-1950 - COPIA.pdf",
            "03_RESOLUCION 173-1949 - ANULADA.pdf",
            "04_RESOLUCION 173-1949.pdf",
            "05_RESOLUCION 038-1946 - 24-04-1946.pdf",
            "06_RESOLUCION 038-1946 - 02-05-1946.pdf",
        ]
        cumplimiento = cumplimiento_de_la_entrega(archivos, de_la_universidad=True)
        assert cumplimiento.cumplen == len(archivos), cumplimiento.faltas

    def test_el_repetido_que_queda_se_dice(self) -> None:
        archivos = ["01_RESOLUCION 002-1955.pdf", "02_RESOLUCION 002-1955.pdf"]
        assert "repetido" in cumplimiento_de_la_entrega(archivos, de_la_universidad=True).por_regla


def _hoja(semilla: int) -> Image.Image:
    """Una hoja de renglones a mano alzada, distinta para cada semilla."""
    azar = random.Random(semilla)
    hoja = Image.new("L", (600, 800), 235)
    dibujo = ImageDraw.Draw(hoja)
    for renglon in range(60, 760, 34):
        x = 40
        while x < 540:
            ancho = azar.randint(12, 40)
            puntos = [(x + i * ancho / 6, renglon + azar.randint(-9, 9)) for i in range(7)]
            dibujo.line(puntos, fill=20, width=2)
            x += ancho + azar.randint(6, 18)
    return hoja


class _Fuente:
    """Una fuente de páginas con las hojas dadas: ``render`` como la de PyMuPDF."""

    def __init__(self, hojas: list[Image.Image]) -> None:
        self._hojas = hojas

    def render(self, pagina: int, band=None, dpi: int = 72) -> bytes:
        salida = BytesIO()
        self._hojas[pagina - 1].save(salida, "PNG")
        return salida.getvalue()


class TestElComparadorDeHojas:
    def test_la_misma_hoja_corrida_es_la_misma(self) -> None:
        hoja = _hoja(1)
        corrida = Image.new("L", hoja.size, 235)
        corrida.paste(hoja.crop((0, 0, 594, 795)), (6, 5))
        assert ComparadorDeHojas(_Fuente([hoja, corrida])).misma_hoja(1, 2)

    def test_dos_hojas_con_la_misma_diagramacion_no(self) -> None:
        assert not ComparadorDeHojas(_Fuente([_hoja(1), _hoja(2)])).misma_hoja(1, 2)

    def test_la_hoja_que_no_se_rasteriza_no_es_copia_de_nadie(self) -> None:
        class Rota(_Fuente):
            def render(self, pagina: int, band=None, dpi: int = 72) -> bytes:
                raise RuntimeError("página rota")

        assert not ComparadorDeHojas(Rota([])).misma_hoja(1, 2)


class TestElEscritor:
    def test_distingue_los_asuntos_mirandolos_todos_antes_de_escribir(self, tmp_path) -> None:
        pymupdf = pytest.importorskip("pymupdf")
        from resolutions.adapters.pymupdf_assembler import PyMuPDFAssembler

        origen = tmp_path / "UPD0000001 RESOLUCIONES 1949.pdf"
        documento = pymupdf.open()
        for _ in range(3):
            documento.new_page()
        documento.save(origen)
        documento.close()
        grupos = [_grupo("173-1949", [1], "1949-11-06"), _grupo("173-1949", [2], "1949-11-06"), _grupo("174-1949", [3])]
        vistos: list[list[str | None]] = []

        def distinguir(todos, asuntos):
            vistos.append(list(asuntos))
            return nombres_sin_repetir(todos, asuntos, fecha_de=_fecha, anulada=lambda p: p == 1)

        escritor = PyMuPDFAssembler(asunto_de=lambda g: f"RESOLUCION {g.code.value}", distinguir=distinguir)
        escrito = escritor.write(origen, GroupingResult(groups=grupos), tmp_path / "salida")
        assert vistos == [["RESOLUCION 173-1949", "RESOLUCION 173-1949", "RESOLUCION 174-1949"]]
        assert [ruta.name for ruta in escrito.outputs] == [
            "01_RESOLUCION 173-1949 - ANULADA.pdf",
            "02_RESOLUCION 173-1949.pdf",
            "03_RESOLUCION 174-1949.pdf",
        ]
