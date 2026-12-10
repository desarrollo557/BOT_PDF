"""La hoja que comparten dos resoluciones de un libro manuscrito va en los dos PDF (2026-11-30).

Carpeta «13. ACTA 15 FACULTAD MEDICINA 3270-3276»: la pág. 3 de UPD3859705
trae la Resolución Número 2 y la Número 3, y la 3 se perdía entera. El
operador eligió que la hoja vaya en los dos PDF y se cuente en la primera.
Los nombres y los textos son inventados.
"""

from __future__ import annotations

from resolutions.application.fuid import FuidRow, con_los_archivos
from resolutions.application.pipeline import (
    PageAnalysis,
    PipelineStats,
    _las_que_abren_en_la_misma_hoja,
)
from resolutions.application.process_document import ProcessDocument
from resolutions.application.resolution_fuid import filas_de_resoluciones
from resolutions.domain.grouping import GroupingEngine
from resolutions.domain.hoja_compartida import (
    abre_sin_numero_en_el_libro,
    encabezados_de_la_hoja,
    las_que_siguen,
    tramo_de_la_resolucion,
)
from resolutions.domain.page import PageClassification, Provenance
from resolutions.domain.resolution_code import ResolutionCode

HOJA_DE_DOS = """2/V

Resolución Número 2.
El Presidente de la Facultad de Medicina, en vista de
que continúa ausente el Profesor titular Dr. Aurelio Quintana,
Resuelve:
Nómbrase al Señor Dr. Belisario Montes, Profesor del curso
de Anatomía 2º, por el término de 30 días.
Dada en Cartagena a los dos días del mes de Abril de 1924.
El Presidente,
El Secretario,

Resolución Número 3.
El Presidente de la Facultad de Medicina, en atención
a que el Dr. Casimiro Ledesma ha solicitado licencia,
Resuelve: Concédese la licencia solicitada al Dr. Casimiro Ledesma,
y nómbrase al Sr. Dr. Ezequiel Pardo profesor del curso de Anatomía 1º.
Dada en Cartagena a los tres días del mes de Abril de 1924.
El Presidente,
El Secretario,
"""

CONTINUACION_Y_OTRA = """que dure la licencia concedida al titular.
Dada en Cartagena a los cinco días del mes de Mayo de 1924.
El Presidente,

Resolución Nº 5
El Presidente de la Facultad, Resuelve: Nómbrase al Dr. Teodoro Vela.
"""


class FuenteDeUnaHoja:
    """Un libro de una sola hoja, la de las dos resoluciones."""

    page_count = 1

    def text_of(self, pagina: int) -> str:
        return HOJA_DE_DOS


def codigo(valor: str) -> ResolutionCode:
    return ResolutionCode(value=valor, raw=valor)


class TestLosEncabezadosDeLaHoja:
    def test_los_dos_encabezados_en_el_orden_del_papel(self):
        assert [n for n, _ in encabezados_de_la_hoja(HOJA_DE_DOS)] == [2, 3]

    def test_la_cita_en_medio_de_un_parrafo_no_es_encabezado(self):
        texto = "Visto lo dispuesto en la Resolución Número 12 de la Rectoría,\nResuelve:"
        assert encabezados_de_la_hoja(texto) == []

    def test_las_formas_del_numero(self):
        texto = "Resolución Nº 41\nResolución No. 42-\nResolucion numero 43:\nResolución N° 44 de Mayo 11 de 1946"
        assert [n for n, _ in encabezados_de_la_hoja(texto)] == [41, 42, 43, 44]

    def test_solo_las_siguientes_de_la_serie(self):
        assert las_que_siguen([2, 3], 2) == [3]
        # Un número lejano es una cita o una mala lectura, no la siguiente.
        assert las_que_siguen([2, 30], 2) == []
        assert las_que_siguen([3], 2) == [3]


class TestElTramoDeCadaResolucion:
    def test_cada_una_con_su_resuelve_y_su_fecha(self):
        de_la_2 = tramo_de_la_resolucion(HOJA_DE_DOS, "002-1924")
        de_la_3 = tramo_de_la_resolucion(HOJA_DE_DOS, "003-1924")
        assert "Belisario Montes" in de_la_2 and "Casimiro" not in de_la_2
        assert "dos días" in de_la_2 and "tres días" not in de_la_2
        assert de_la_3.startswith("Resolución Número 3.") and "tres días" in de_la_3

    def test_la_que_viene_de_la_hoja_anterior_se_queda_lo_de_antes(self):
        de_la_4 = tramo_de_la_resolucion(CONTINUACION_Y_OTRA, "004")
        assert "cinco días" in de_la_4 and "Teodoro" not in de_la_4

    def test_sin_encabezados_la_hoja_entera(self):
        assert tramo_de_la_resolucion("Dada en Cartagena", "007") == "Dada en Cartagena"


class TestElAgrupador:
    def test_la_hoja_va_en_los_dos_pdf_y_se_cuenta_en_la_primera(self):
        paginas = [
            PageClassification(page_number=1, code=codigo("001-1924")),
            PageClassification(page_number=2, code=None),
            PageClassification(page_number=3, code=codigo("002-1924"), tambien_abre=(codigo("003-1924"),)),
            PageClassification(page_number=4, code=None),
            PageClassification(page_number=5, code=codigo("004-1924")),
        ]
        resultado = GroupingEngine().group(paginas)
        grupos = {g.code.value: g for g in resultado.groups}
        assert grupos["002-1924"].page_numbers == [3]
        # Lo que sigue en la hoja siguiente es de la última que abrió.
        assert grupos["003-1924"].page_numbers == [3, 4]
        assert grupos["002-1924"].compartidas == (3,) and grupos["003-1924"].compartidas == (3,)
        assert grupos["003-1924"].contadas_en_otra == (3,)
        assert grupos["002-1924"].size == 1 and grupos["003-1924"].size == 1
        # Cada hoja del origen, una vez: la carpeta no suma dos veces la misma.
        resultado.verify_integrity(total_pages=5)
        assert resultado.page_count == 5


class TestElPipelineMarcaLaHoja:
    def test_la_siguiente_toma_el_anio_de_la_de_la_hoja(self):
        analisis = [
            PageAnalysis(page_number=3, candidates=[], provenance=Provenance.OCR_REGION, text_length=1, encabezados=(2, 3)),
            PageAnalysis(page_number=4, candidates=[], provenance=Provenance.OCR_REGION, text_length=1, encabezados=(4,)),
        ]
        clasificaciones = [
            PageClassification(page_number=3, code=codigo("002-1924")),
            PageClassification(page_number=4, code=codigo("004-1924")),
        ]
        stats = PipelineStats()
        marcadas = _las_que_abren_en_la_misma_hoja(clasificaciones, analisis, stats)
        assert [c.value for c in marcadas[0].tambien_abre] == ["003-1924"]
        assert marcadas[1].tambien_abre == ()
        assert 3 in stats.hojas_compartidas

    def test_las_hojas_que_siguen_son_de_la_ultima_que_abrio(self):
        # La corrida entera de UPD3859705: el contexto ponía la 009 a hojas
        # que son de la 010, la 011 y la 012, y la 009 se quedaba con 13 a 20.
        def hoja(numero: int, encabezados: tuple[int, ...] = ()) -> PageAnalysis:
            return PageAnalysis(
                page_number=numero, candidates=[], provenance=Provenance.OCR_FULL_PAGE, text_length=1, encabezados=encabezados
            )

        analisis = [hoja(9, (9,)), hoja(10, (10,)), hoja(11), hoja(12), hoja(13), hoja(14, (11,)), hoja(15, (12,)), hoja(16), hoja(17, (13,))]
        leidos = {9: "009", 10: "009", 11: None, 12: None, 13: "009", 14: "009", 15: "009", 16: "009", 17: "013"}
        clasificaciones = [
            PageClassification(page_number=n, code=codigo(f"{v}-1925") if v else None) for n, v in leidos.items()
        ]
        marcadas = _las_que_abren_en_la_misma_hoja(clasificaciones, analisis, PipelineStats())
        grupos = {g.code.value: g.page_numbers for g in GroupingEngine().group(marcadas).groups}
        assert grupos == {
            "009-1925": [9, 10],
            "010-1925": [10, 11, 12, 13, 14],
            "011-1925": [14, 15],
            "012-1925": [15, 16],
            "013-1925": [17],
        }

    def test_la_que_trae_escrito_su_numero_no_se_toca(self):
        # Una hoja que de verdad vuelve a encabezar la 009 (una copia, otra parte) se respeta.
        analisis = [
            PageAnalysis(page_number=1, candidates=[], provenance=Provenance.OCR_FULL_PAGE, text_length=1, encabezados=(9, 10)),
            PageAnalysis(page_number=2, candidates=[], provenance=Provenance.OCR_FULL_PAGE, text_length=1, encabezados=(9,)),
        ]
        clasificaciones = [
            PageClassification(page_number=1, code=codigo("009-1925")),
            PageClassification(page_number=2, code=codigo("009-1925")),
        ]
        marcadas = _las_que_abren_en_la_misma_hoja(clasificaciones, analisis, PipelineStats())
        assert marcadas[1].code.value == "009-1925"


class TestLasFilasDelFuid:
    def test_cada_resolucion_con_su_fila_su_fecha_y_su_resuelve(self):
        paginas = [
            PageClassification(page_number=1, code=codigo("002-1924"), tambien_abre=(codigo("003-1924"),)),
        ]
        # Como en la entrega: cada resolución se fecha antes de hacer su fila.
        grupos = ProcessDocument._describir_el_legajo(GroupingEngine().group(paginas), FuenteDeUnaHoja()).groups
        filas = filas_de_resoluciones(grupos, nombre_del_archivo="UPD0000001.pdf", texto_de=lambda _: HOJA_DE_DOS)
        assert [f.consecutivo_inicial for f in filas] == ["002-1924", "003-1924"]
        assert [f.fecha_inicial for f in filas] == ["02/04/1924", "03/04/1924"]
        assert "Belisario Montes" in filas[0].asunto and "Casimiro" not in filas[0].asunto
        assert "Casimiro Ledesma" in filas[1].asunto
        # La hoja, en los folios de la primera.
        assert [f.folios for f in filas] == [1, 0]

    def test_cada_fila_con_su_archivo_aunque_abran_en_la_misma_pagina(self):
        filas = [
            FuidRow(orden=1, asunto="A", consecutivo_inicial="002-1924", pagina_inicial=3),
            FuidRow(orden=2, asunto="B", consecutivo_inicial="003-1924", pagina_inicial=3),
        ]
        casadas = con_los_archivos(
            filas,
            {3: "02_RESOLUCION 003-1924.pdf"},
            por_numero={"002-1924": "01_RESOLUCION 002-1924.pdf", "003-1924": "02_RESOLUCION 003-1924.pdf"},
        )
        assert "01_RESOLUCION 002-1924.pdf" in casadas[0].notas
        assert "02_RESOLUCION 003-1924.pdf" in casadas[1].notas


class TestLaPrimeraConElNumeroEnBlanco:
    """La primera resolución del libro abre con «Resolución Número ...»: la serie dice la 001 (UPD3859705)."""

    def test_el_encabezado_sin_numero(self):
        assert abre_sin_numero_en_el_libro("Sello\nResolución Número ...\nEl Presidente de la Facultad")
        assert abre_sin_numero_en_el_libro("Resolución Nº ____")
        assert not abre_sin_numero_en_el_libro("Resolución Número 2.\nEl Presidente")
        assert not abre_sin_numero_en_el_libro("según la Resolución Número 12 de la Rectoría")

    def test_la_serie_le_da_el_numero_anterior_y_va_a_revision(self):
        from resolutions.application.pipeline import ClassificationPipeline

        def hoja(numero: int, texto: str, *, sin_numero: bool = False) -> PageAnalysis:
            return PageAnalysis(
                page_number=numero,
                candidates=[],
                provenance=Provenance.OCR_FULL_PAGE,
                text_length=len(texto),
                text=texto,
                sin_numero=sin_numero,
            )

        analisis = [
            hoja(1, "Resolución Número ...\nEl Presidente de la Facultad, considerando que ha fallecido", sin_numero=True),
            hoja(2, "Resuelve: lamentar profundamente la muerte. Dada en Cartagena a los dos días"),
            hoja(3, "Resolución Número 2.\nEl Presidente de la Facultad de Medicina"),
        ]
        clasificaciones = [
            PageClassification(page_number=1, code=None),
            PageClassification(page_number=2, code=None),
            PageClassification(page_number=3, code=codigo("002-1924")),
        ]
        stats = PipelineStats()
        resultado = ClassificationPipeline._las_previas(clasificaciones, analisis, stats)
        assert [c.code.value for c in resultado] == ["001-1924", "001-1924", "002-1924"]
        assert resultado[0].ambiguous
        assert stats.sin_numero[1] == "sin número legible; la serie dice 001-1924"
