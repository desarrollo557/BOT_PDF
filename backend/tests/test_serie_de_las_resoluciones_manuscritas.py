"""La serie de un libro de resoluciones escrito a mano: las BIS, el número que sigue y la hoja que no es formulario (2026-12-04).

Medido en la repetición sin red de UPD3859705 (Presidencia y Consejo Directivo
de la Facultad de Medicina, 1924-1928). Los textos son inventados: sólo
conservan la forma de los encabezados y de los renglones que engañaban.
"""

from __future__ import annotations

from fakes import FakeOcr

from resolutions.application.pipeline import (
    ClassificationPipeline,
    PageAnalysis,
    PipelineConfig,
    PipelineStats,
    _el_anio_de_las_bis,
    _las_que_abren_en_la_misma_hoja,
)
from resolutions.application.process_document import (
    ProcessDocument,
    anexadas_por_el_consecutivo,
)
from resolutions.domain.extraction import (
    con_su_bis,
    extract_candidates,
    numero_de_la_bis,
    siguiente_en_la_cabecera,
)
from resolutions.domain.grouping import GroupingEngine, GroupingResult, PageGroup
from resolutions.domain.hoja_compartida import encabezados_de_la_hoja
from resolutions.domain.page import PageClassification, Provenance
from resolutions.domain.plantilla_de_pagina import Plantilla, plantilla_de
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.serie_del_legajo import (
    anexas_por_el_consecutivo,
    llenan_su_hueco,
    numeros_reparados_por_la_serie,
)


def _codigos(texto: str) -> list[tuple[str, bool]]:
    return [(c.code.value, c.official_form) for c in extract_candidates(texto)]


class TestLaBis:
    """«Resolución Número 10 bis» es otra resolución, con el número de la anterior."""

    def test_la_bis_separada_entre_parentesis_y_con_el_ordinal(self):
        assert _codigos("Resolución Número 10 bis.\nPor la cual se nombra un jurado.") == [("010 BIS", True)]
        assert _codigos("Resolución N 10 (BIS)\nEl Decano de la Facultad") == [("010 BIS", True)]
        assert _codigos("Resolución 2º 9 Bis\nEl Decano de la Facultad") == [("009 BIS", True)]

    def test_el_punto_de_la_mano_entre_el_numero_y_la_bis(self):
        assert _codigos("Resolución Número 19. bis\nPor la cual se fija un horario.") == [("019 BIS", True)]

    def test_la_bis_pegada_no_se_lee_como_cifras(self):
        # Sus letras pasaban por cifras del OCR: «10BIS» era la 10815.
        assert _codigos("Resolución Nº 10BIS\nPor la cual se fija un horario.") == [("010 BIS", True)]
        assert _codigos("Resolución Nº 10-BIS de 1925\nX") == [("010 BIS-1925", True)]

    def test_el_anio_va_detras_de_la_bis(self):
        assert _codigos("RESOLUCION No. 052 BIS de 1972\nX") == [("052 BIS-1972", True)]
        assert con_su_bis(ResolutionCode(value="030-2010")).value == "030 BIS-2010"
        assert numero_de_la_bis("010 BIS-1925") == ("010", "1925")
        assert numero_de_la_bis("010") is None

    def test_sin_bis_nada_cambia(self):
        assert _codigos("Resolución Número 11\nPor la cual se nombra un jurado.") == [("011", True)]
        assert _codigos("RESOLUCIÓN No. 00086 de 2023\nEL RECTOR") == [("00086", True)]

    def test_detras_de_la_bis_sigue_el_numero_de_la_suya(self):
        siguiente = siguiente_en_la_cabecera("Resolución Número 11.\nPor la cual", ResolutionCode(value="010 BIS"))
        assert siguiente is not None and siguiente.value == "011"

    def test_la_bis_con_lo_que_la_mano_deja_detras(self):
        assert _codigos("Resolución 2º 9. Bis=:\nEl Decano de la Facultad") == [("009 BIS", True)]


class TestElNumeroTrasUnaParticulaDesfigurada:
    """El «Nº» de la mano leído como «16°», «86º», «9:», «H°»: el número es el de detrás (2026-12-04)."""

    def test_la_particula_leida_como_dos_cifras_o_una_letra_con_su_signo(self):
        assert _codigos("Resolución 16° 25\nPor la cual se nombra un jurado.") == [("025", True)]
        assert _codigos("# Resolución 86º 131\nX") == [("131", True)]
        assert _codigos("Resolución 16: 80\nX") == [("080", True)]
        assert _codigos("Resolución 9: 5\nX") == [("005", True)]
        assert _codigos("# Resolución H° 16\nX") == [("016", True)]
        assert _codigos("# Resolución (6º 142)\nX") == [("142", True)]

    def test_la_particula_pegada_a_su_numero(self):
        assert _codigos("Resolución 16:137\nX") == [("137", True)]
        assert _codigos("# Resolución 8º.147=:\nX") == [("147", True)]
        # El «16» no es el número ni el «59» su año: la 059, no la «016-2059».
        assert _codigos("Resolución 16-59\nX") == [("059", True)]

    def test_con_la_particula_de_verdad_delante_el_numero_es_el_suyo(self):
        assert _codigos("Resolución Nº 16 = por la cual se reorganiza\nX") == [("016", True)]
        assert _codigos("Resolución Nº 151º:\nX") == [("151", True)]

    def test_sin_numero_detras_no_es_particula(self):
        assert _codigos("Resolución 16º\nPor la cual se nombra un jurado.") == [("016", False)]

    def test_un_numero_y_su_anio_no_se_tocan(self):
        assert _codigos("RESOLUCION No. 011-14\nEL DECANO") == [("011-2014", True)]
        assert _codigos("RESOLUCION 03-22\nEL DECANO DE LA FACULTAD") == [("003-2022", True)]


class TestElPuntoDetrasDelNumero:
    """«Resolución Nº 25.»: el punto de la mano no le quita al número su forma (2026-12-04)."""

    def test_el_numero_con_su_punto_se_rellena(self):
        assert _codigos("# Resolución N° 26.\nPor la cual se nombra un jurado.") == [("026", True)]
        assert _codigos("Resolución Nº 26.-\nPor la cual") == [("026", True)]
        assert _codigos("# Resolucion N° 29:-\nX") == [("029", True)]

    def test_y_conserva_su_anio(self):
        assert _codigos("# Resolución Nº 11. de 1942\nX") == [("011-1942", True)]

    def test_la_fecha_en_el_mismo_renglon_no_es_el_numero(self):
        assert _codigos("Resolución Nº 16. 26 de Feb. 1946.\nX") == [("016", True)]


class TestLaHojaManuscritaNoEsFormulario:
    """Los renglones de un artículo que terminan en «;» no son rótulos de un formulario."""

    RESOLUCION = "\n".join(
        [
            "Resolución Número 15.",
            "Para la cual se dictan algunas disposiciones.",
            "El Presidente de la Facultad de Medicina, en uso de sus atribuciones,",
            "Resuelve:",
            "Artículo 1º Los alumnos asistirán a las prácticas de Anatomía y Fisiología;",
            "tas materias;",
            "a los exámenes anuales;",
            "peciales, útiles y demás elementos para los trabajos;",
            "las siguientes:",
        ]
    )

    def test_la_resolucion_transcrita_renglon_a_renglon_es_cuerpo(self):
        assert plantilla_de(self.RESOLUCION).plantilla is not Plantilla.FORMULARIO

    def test_cuatro_rotulos_en_mayusculas_siguen_siendo_un_formulario(self):
        formulario = "\n".join(
            ["SOLICITUD DE INSCRIPCION", "NOMBRE DEL ASPIRANTE:", "PROGRAMA ACADEMICO:", "CUPO MAxIMO:", "FECHA DE ENTREGA;"]
        )
        assert plantilla_de(formulario).plantilla is Plantilla.FORMULARIO


def _hoja(numero: int, banda: str, entera: str, encabezados: tuple[int, ...] = ()) -> PageAnalysis:
    """Una hoja manuscrita: la banda de su cabecera da las candidatas; la lectura entera, el texto."""
    return PageAnalysis(
        page_number=numero,
        candidates=extract_candidates(banda),
        provenance=Provenance.OCR_REGION,
        text_length=len(entera),
        text=entera,
        plantilla=plantilla_de(entera),
        encabezados=encabezados,
    )


def _abierta(numero: int, valor: int) -> PageAnalysis:
    texto = f"Resolución Número {valor}\nPor la cual se nombra un jurado.\nEl Presidente de la Facultad"
    return _hoja(numero, f"# {texto}", texto, (valor,))


def _resolver(hojas: list[PageAnalysis]):
    pipeline = ClassificationPipeline(ocr=FakeOcr(), config=PipelineConfig(max_workers=1, verify_declarations=False))
    clasificaciones, stats, _ = pipeline._resolve_with_context(hojas)
    return [c.code.value if c.code is not None else None for c in clasificaciones], stats


class TestElNumeroQueSigue:
    def test_la_banda_que_lee_un_numero_de_mas_cede_ante_la_hoja_entera(self):
        """La banda leyó «425» donde la hoja entera y el papel dicen 42: la 425 se llevaba de la 42 a la 53."""
        banda = "# Resolución Número 425.\nPor la cual se hace un nombramiento."
        entera = "Resolución Número 42.\nPor la cual se hace un nombramiento.\nEl Rector de la Facultad"
        codigos, stats = _resolver([_abierta(1, 40), _abierta(2, 41), _hoja(3, banda, entera, (42,))])
        assert codigos == ["040", "041", "042"]
        assert stats.numero_por_la_serie == {3: "se leyó 425 y la hoja y la serie dicen 042"}

    def test_sin_respaldo_en_la_hoja_el_numero_leido_se_respeta(self):
        texto = "Resolución Número 425.\nPor la cual se hace un nombramiento.\nEl Rector de la Facultad"
        codigos, _ = _resolver([_abierta(1, 40), _abierta(2, 41), _hoja(3, f"# {texto}", texto, (425,))])
        assert codigos == ["040", "041", "425"]

    def test_la_banda_dice_el_que_sigue_y_la_hoja_entera_un_numero_de_mas(self):
        """«Resolución Número 226» en la hoja entera; la banda y el papel dicen 22."""
        banda = "# Resolución Número 22.\nPor la cual se dictan algunas disposiciones."
        entera = "Resolución Número 226\nPor la cual se dictan algunas disposiciones.\nEl Rector de la Facultad"
        codigos, _ = _resolver([_abierta(1, 20), _abierta(2, 21), _hoja(3, banda, entera, (226,))])
        assert codigos == ["020", "021", "022"]

    def test_la_bis_abre_su_resolucion_y_no_mueve_la_cuenta(self):
        bis = "Resolución Número 13 bis\nPor la cual se fija un horario."
        siguiente = "Resolución Número 38.\nPor la cual se nombra un jurado."
        codigos, _ = _resolver(
            [_abierta(1, 36), _abierta(2, 37), _hoja(3, f"# {bis}", bis), _hoja(4, f"# {siguiente}", siguiente, (38,))]
        )
        assert codigos == ["036", "037", "013 BIS", "038"]

    def test_la_hoja_que_abre_con_renglones_en_punto_y_coma_no_es_soporte(self):
        hoja = TestLaHojaManuscritaNoEsFormulario.RESOLUCION
        codigos, stats = _resolver([_abierta(1, 13), _abierta(2, 14), _hoja(3, f"# {hoja}", hoja, (15,))])
        assert codigos == ["013", "014", "015"]
        assert 3 not in stats.soportes


class TestElAnioDeLaBis:
    def test_toma_el_de_la_resolucion_de_su_numero(self):
        corridas = [(ResolutionCode(value=v), [i]) for i, v in enumerate(["010", "010 BIS", "011"])]
        completos = _el_anio_de_las_bis(corridas, [10, None, 11], [(1925, False), (None, False), (1926, False)])
        assert completos == [(1925, False), (1925, True), (1926, False)]

    def test_la_que_dice_su_anio_lo_conserva(self):
        corridas = [(ResolutionCode(value=v), [i]) for i, v in enumerate(["037", "013 BIS"])]
        assert _el_anio_de_las_bis(corridas, [37, None], [(1926, False), (1926, False)])[1] == (1926, False)


def _grupo(numero: str, paginas: list[int]) -> PageGroup:
    return PageGroup(code=ResolutionCode(value=numero, raw=numero), page_numbers=paginas)


class TestElConsecutivoNoAnexaLasBis:
    def test_las_bis_fuera_de_orden_no_rompen_el_consecutivo(self):
        grupos = [
            _grupo(n, [i])
            for i, n in enumerate(
                ["034-1926", "035-1926", "036-1926", "037-1926", "013 BIS-1926", "015 BIS-1926", "038-1927"], start=1
            )
        ]
        resultado, motivos = anexadas_por_el_consecutivo(GroupingResult(groups=grupos))
        assert motivos == {}
        assert [g.code.value for g in resultado.groups] == [g.code.value for g in grupos]


class TestLaSerieReparaUnaCifra:
    """El número leído con una cifra cambiada, de más o de menos, entre dos que encierran su hueco (2026-12-04)."""

    def test_una_cifra_cambiada(self):
        assert numeros_reparados_por_la_serie([41, 42, 45, 44, 45, 46]) == {2: 43}
        assert numeros_reparados_por_la_serie([210, 211, 712, 213, 214]) == {2: 212}

    def test_una_cifra_de_mas(self):
        assert numeros_reparados_por_la_serie([140, 141, 1429, 143, 144]) == {2: 142}

    def test_dos_encuadernadas_al_reves_no_quitan_su_sitio_a_las_siguientes(self):
        assert numeros_reparados_por_la_serie([22, 23, 25, 24, 96, 97, 28, 29]) == {4: 26, 5: 27}

    def test_la_hoja_que_abre_dos_gasta_los_dos_numeros(self):
        # La hoja de la 026 trae también la 027: el hueco hasta la 029 es sólo la 028.
        assert numeros_reparados_por_la_serie([25, 26, 38, 29], [25, 27, 38, 29]) == {2: 28}
        assert numeros_reparados_por_la_serie([25, 26, 38, 29]) == {}

    def test_dos_seguidas_con_el_mismo_numero(self):
        assert numeros_reparados_por_la_serie([24, 25, 26, 28, 28, 30, 31]) == {4: 29}

    def test_el_repetido_no_encierra_el_hueco(self):
        # Falta la 102 en el papel: la 103 es buena y la que se leyó 103 es la 104.
        assert numeros_reparados_por_la_serie([100, 101, 103, 103, 105]) == {3: 104}

    def test_lo_que_no_es_una_mala_lectura_se_respeta(self):
        assert numeros_reparados_por_la_serie([78, 79, 96, 81, 82]) == {}  # dos cifras, hacia adelante
        assert numeros_reparados_por_la_serie([70, 71, 72, 18, 46, 75, 76]) == {}  # dos cifras, dos en el hueco
        assert numeros_reparados_por_la_serie([100, 101, 50, 102, 103]) == {}  # una copia
        assert numeros_reparados_por_la_serie([360, 361, 362, 366, 367]) == {}  # un hueco de verdad
        assert numeros_reparados_por_la_serie([28, 29, 30, 1, 2, 3]) == {}  # el año que empieza

    def test_la_unica_de_un_hueco_de_un_numero_leida_hacia_atras(self):
        # Entre la 414 y la 416 sólo cabe la 415, aunque la mano se lea «112».
        assert numeros_reparados_por_la_serie([413, 414, 112, 416, 417]) == {2: 415}
        # «24» entre la 35 y la 37 se iba al PDF de la 24, doce hojas antes.
        assert numeros_reparados_por_la_serie([33, 34, 35, 24, 37, 38]) == {3: 36}
        # La cifra que se perdió al final: «14» por la 146, «4» por la 43.
        assert numeros_reparados_por_la_serie([142, 143, 144, 145, 14, 147, 148]) == {4: 146}
        assert numeros_reparados_por_la_serie([40, 41, 42, 4, 44, 45]) == {3: 43}

    def test_lo_que_cabe_en_la_serie_tal_cual_no_se_repara(self):
        # Un hueco de verdad junto a dos encuadernadas al revés: nada está mal
        # leído, y la reparación renombraba la 023, la 024 y la 026.
        assert numeros_reparados_por_la_serie([20, 21, 23, 24, 26, 25, 27, 28]) == {}
        assert numeros_reparados_por_la_serie([40, 41, 44, 43, 45]) == {}
        assert numeros_reparados_por_la_serie([5, 8, 7, 10]) == {}
        # La serie del Consejo intercalada en la de la Presidencia: la 014 a la
        # 017 salían 004 a 007.
        assert numeros_reparados_por_la_serie([10, 11, 12, 13, 3, 14, 15, 16, 17, 8, 18, 19]) == {}

    def test_las_del_hueco_no_se_dejan_dentro_una_a_la_otra(self):
        # La 073 y la 074 leídas «13» y «14» (UPD3859716, 1944).
        assert numeros_reparados_por_la_serie([68, 69, 70, 71, 72, 13, 14, 75, 76, 77]) == {5: 73, 6: 74}

    def test_la_secuencia_real_de_las_paginas_299_a_313(self):
        # UPD3859716: 142, otra 142 leída «148», 143, 144 (y la 145 ilegible),
        # «1469» y 147. La 143 y la 144 están bien leídas y se respetan; la
        # reparación las pasaba a 144 y 145.
        assert numeros_reparados_por_la_serie([139, 140, 141, 142, 148, 143, 144, 1469, 147, 148, 149, 150]) == {7: 146}

    def test_una_cifra_de_mas_en_un_hueco_de_dos(self):
        # «1469» entre la 144 y la 147, con la 145 sin leer: sólo la 146 está a
        # una cifra.
        assert numeros_reparados_por_la_serie([139, 140, 141, 142, 143, 144, 1469, 147, 148]) == {6: 146}
        assert numeros_reparados_por_la_serie([139, 140, 141, 142, 143, 144, 1459, 147, 148]) == {6: 145}
        # Sin una cifra de más, el hueco de dos lo juzga el consecutivo.
        assert numeros_reparados_por_la_serie([50, 51, 52, 58, 55, 56]) == {}

    def test_hacia_adelante_la_juzga_el_consecutivo(self):
        # La 98 entre la 23 y la 25: el operador la anexa a la 23.
        assert numeros_reparados_por_la_serie([21, 22, 23, 98, 25, 26]) == {}

    def test_la_bis_no_cuenta(self):
        assert numeros_reparados_por_la_serie([36, 37, None, 48, 39, 40]) == {3: 38}

    def test_el_numero_de_la_capa_de_texto_es_el_del_papel(self):
        assert numeros_reparados_por_la_serie([41, 42, 45, 44, 45], dudosos=[True, True, False, True, True]) == {}


class TestLaQueFaltabaNoEsUnAnexo:
    def test_la_que_llena_el_hueco_que_la_cuenta_salto(self):
        assert anexas_por_el_consecutivo([20, 21, 22, 23, 25, 24, 26, 27]) == {}

    def test_una_copia_lejana_sigue_anexa(self):
        assert anexas_por_el_consecutivo([20, 21, 22, 23, 25, 26, 27, 28, 29, 30, 31, 24, 32]) == {11: 10}

    def test_el_anio_que_empieza_con_dos_al_reves_abre_su_serie(self):
        # Se anexaba entero a la última del año anterior.
        assert anexas_por_el_consecutivo([117, 118, 119, 120, 1, 2, 4, 3, 5, 6]) == {}

    def test_la_que_faltaba_cuenta_en_la_racha(self):
        assert anexas_por_el_consecutivo([20, 22, 21, 23, 98, 24]) == {4: 3}

    def test_la_que_faltaba_va_a_revision(self):
        assert llenan_su_hueco([20, 21, 22, 23, 25, 24, 26, 27]) == {5: 4}
        grupos = [_grupo(f"{n:03d}-1942", [i]) for i, n in enumerate([20, 21, 22, 23, 25, 24, 26, 27], start=1)]
        resultado, motivos = anexadas_por_el_consecutivo(GroupingResult(groups=grupos))
        assert [g.code.value for g in resultado.groups] == [g.code.value for g in grupos]
        assert list(motivos) == [6]
        assert "llena el hueco" in motivos[6]


class TestElAnexoDelConsecutivo:
    """Lo que el anexo por el consecutivo no puede deshacer ni repetir (revisión del 2026-12-04)."""

    def test_no_deshace_el_corte_por_las_puntas(self):
        grupos = [_grupo(f"{n:03d}-1945", [i]) for i, n in enumerate([38, 39, 40, 41, 42], start=1)]
        grupos.append(_grupo("042-1945", [6]))
        resultado, motivos = anexadas_por_el_consecutivo(GroupingResult(groups=grupos))
        assert [(g.code.value, g.page_numbers) for g in resultado.groups][-2:] == [("042-1945", [5]), ("042-1945", [6])]
        assert motivos == {}

    def test_la_hoja_que_compartian_dos_anexas_va_una_vez(self):
        grupos = [
            *(_grupo(f"{n:03d}-1942", [i]) for i, n in enumerate([20, 21, 22, 23], start=1)),
            PageGroup(code=ResolutionCode(value="098-1942", raw="098"), page_numbers=[5, 6], compartidas=(6,)),
            PageGroup(
                code=ResolutionCode(value="099-1942", raw="099"),
                page_numbers=[6, 7],
                compartidas=(6,),
                contadas_en_otra=(6,),
            ),
            _grupo("024-1942", [8]),
        ]
        resultado, motivos = anexadas_por_el_consecutivo(GroupingResult(groups=grupos))
        destino = next(g for g in resultado.groups if g.code.value == "023-1942")
        assert destino.page_numbers == [4, 5, 6, 7]
        assert destino.compartidas == () and destino.contadas_en_otra == ()
        resultado.verify_integrity(8)
        assert set(motivos) == {5, 6}


def _clasificada(pagina: int, valor: str | None, procedencia: Provenance = Provenance.OCR_REGION) -> PageClassification:
    codigo = ResolutionCode(value=valor, raw=valor) if valor is not None else None
    return PageClassification(page_number=pagina, code=codigo, provenance=procedencia)


class TestLaReparacionVaARevision:
    def test_el_numero_de_la_serie_con_lo_que_se_leyo_como_motivo(self):
        hojas = [_clasificada(1, "410"), _clasificada(2, "411"), _clasificada(3, None), _clasificada(4, "112"),
                 _clasificada(5, None), _clasificada(6, "413"), _clasificada(7, "414")]
        stats = PipelineStats()
        resultado = ClassificationPipeline._reparados_por_la_serie(hojas, [], stats)
        assert [c.code.value if c.code else None for c in resultado] == ["410", "411", None, "412", None, "413", "414"]
        assert [c.page_number for c in resultado if c.ambiguous] == [4]
        assert stats.numero_por_la_serie == {4: "se leyó 112 y la serie dice 412"}
        cola = ProcessDocument._build_review_queue(resultado, GroupingResult(groups=[]), stats)
        assert [(item.page_number, item.reason) for item in cola] == [(4, "se leyó 112 y la serie dice 412")]

    def test_la_hoja_que_abre_dos_cuenta_en_el_pipeline(self):
        hojas = [_clasificada(1, "025"), _clasificada(2, "026"), _clasificada(3, "038"), _clasificada(4, "029")]
        libro = [PageAnalysis(page_number=2, candidates=[], provenance=Provenance.OCR_REGION, text_length=0,
                              encabezados=(26, 27))]
        resultado = ClassificationPipeline._reparados_por_la_serie(hojas, libro, PipelineStats())
        assert [c.code.value for c in resultado] == ["025", "026", "028", "029"]

    def test_la_hoja_que_abre_otra_vez_el_mismo_numero_es_otra(self):
        primera = "Resolución Nº 28.\nPor la cual se nombra un jurado.\nEl Decano de la Facultad"
        hojas = [_clasificada(n, v) for n, v in enumerate(["026", "027", "028", "028", "030"], start=1)]
        libro = [
            PageAnalysis(page_number=n, candidates=[], provenance=Provenance.OCR_REGION, text_length=len(primera),
                         text=primera, title="Por la cual se nombra un jurado.", plantilla=plantilla_de(primera))
            for n in (3, 4)
        ]
        resultado = ClassificationPipeline._reparados_por_la_serie(hojas, libro, PipelineStats())
        assert [c.code.value for c in resultado] == ["026", "027", "028", "029", "030"]

    def test_la_capa_de_texto_no_se_repara(self):
        hojas = [_clasificada(n, v, Provenance.TEXT_LAYER) for n, v in enumerate(["410", "411", "112", "413"], start=1)]
        resultado = ClassificationPipeline._reparados_por_la_serie(hojas, [], PipelineStats())
        assert resultado == hojas

    def test_la_banda_que_cede_ante_la_hoja_entera_va_a_revision(self):
        banda = "# Resolución Número 425.\nPor la cual se hace un nombramiento."
        entera = "Resolución Número 42.\nPor la cual se hace un nombramiento.\nEl Rector de la Facultad"
        pipeline = ClassificationPipeline(ocr=FakeOcr(), config=PipelineConfig(max_workers=1, verify_declarations=False))
        clasificaciones, _, sin_resolver = pipeline._resolve_with_context(
            [_abierta(1, 40), _abierta(2, 41), _hoja(3, banda, entera, (42,))]
        )
        assert [c.page_number for c in clasificaciones if c.ambiguous] == [3]
        # Sin pagar otra lectura: lo resuelve el revisor con el motivo.
        assert 3 not in sin_resolver


class TestElNumeroQueLaSerieCambioNoAbreOtra:
    """La hoja cuyo número cambió la serie no abre otra resolución con el que se leyó (2026-12-04)."""

    def test_la_hoja_reparada_va_en_un_solo_pdf(self):
        # «345» en la hoja de la 343: la hoja iba en el PDF de la 343 y en el de una 345.
        hojas = [_clasificada(n, v) for n, v in enumerate(["341", "342", "345", "344", "345"], start=1)]
        libro = [
            PageAnalysis(page_number=n, candidates=[], provenance=Provenance.OCR_REGION, text_length=0,
                         encabezados=(valor,))
            for n, valor in enumerate([341, 342, 345, 344, 345], start=1)
        ]
        stats = PipelineStats()
        reparadas = ClassificationPipeline._reparados_por_la_serie(hojas, libro, stats)
        resultado = _las_que_abren_en_la_misma_hoja(reparadas, libro, stats)
        assert [c.code.value for c in resultado] == ["341", "342", "343", "344", "345"]
        assert all(not c.tambien_abre for c in resultado)
        assert stats.hojas_compartidas == {}

    def test_la_hoja_que_trae_dos_sigue_abriendo_las_dos(self):
        hojas = [_clasificada(n, v) for n, v in enumerate(["002", "004"], start=1)]
        libro = [PageAnalysis(page_number=1, candidates=[], provenance=Provenance.OCR_REGION, text_length=0,
                              encabezados=(2, 3))]
        resultado = _las_que_abren_en_la_misma_hoja(hojas, libro, PipelineStats())
        assert [o.value for o in resultado[0].tambien_abre] == ["003"]


_RECTOR_ENCARGADO = (
    "Resolución Nº {numero}.\n(Por la cual se aprueban unas cuentas)\n"
    "El Rector de la Universidad, encargado de la Facultad de Medicina, en uso de sus facultades"
)


class TestLaQueFirmaElRectorEncargado:
    """El rector encargado de la Facultad firma resoluciones del libro con el número que les toca (2026-12-04)."""

    def test_con_el_numero_que_sigue_abre_su_resolucion(self):
        encargado = [_RECTOR_ENCARGADO.format(numero=n) for n in (63, 64)]
        hojas = [
            _abierta(1, 60), _abierta(2, 61), _abierta(3, 62),
            _hoja(4, f"# {encargado[0]}", encargado[0], (63,)),
            _hoja(5, f"# {encargado[1]}", encargado[1], (64,)),
            _abierta(6, 65),
        ]
        codigos, stats = _resolver(hojas)
        assert codigos == ["060", "061", "062", "063", "064", "065"]
        assert stats.soportes == {}

    def test_la_respuesta_del_rector_con_otro_numero_sigue_siendo_soporte(self):
        respuesta = (
            "Resolución Nº 3073.\nEl Rector de la Universidad de Cartagena\n"
            "Que el Decano mediante Resolución Nº 62 pidió la exoneración de la matrícula"
        )
        hojas = [_abierta(1, 60), _abierta(2, 61), _abierta(3, 62), _hoja(4, f"# {respuesta}", respuesta), _abierta(5, 63)]
        codigos, stats = _resolver(hojas)
        assert codigos == ["060", "061", "062", None, "063"]
        assert set(stats.soportes) == {4}


_RECTOR_DE_LA_FACULTAD = (
    "Resolución Nº {numero}\n(Por la cual se hacen unos nombramientos)\n"
    "El Rector de la Facultad de Medicina y Ciencias Naturales, en uso de sus atribuciones"
)


class TestElRectorDeLaFacultad:
    """Hasta los años treinta la Facultad la dirigía su rector: sus resoluciones son del libro (2026-12-15).

    UPD3859692 (1928-1937): leído como rector de la Universidad, cada hoja era
    la respuesta de rectoría a la abierta, y bastó un número mal leído -- «128»
    en la hoja de la 126 -- para que las siguientes no abrieran con el número
    que sigue y se soldaran 128 resoluciones en dos PDF.
    """

    def test_es_una_resolucion_de_facultad(self):
        assert plantilla_de(_RECTOR_DE_LA_FACULTAD.format(numero=209)).plantilla is Plantilla.RESOLUCION_DE_FACULTAD

    def test_el_rector_de_la_universidad_sigue_siendo_de_rectoria(self):
        assert plantilla_de(_RECTOR_ENCARGADO.format(numero=63)).plantilla is Plantilla.RESOLUCION_DE_RECTORIA

    def test_un_numero_mal_leido_no_suelda_las_que_siguen(self):
        textos = {n: _RECTOR_DE_LA_FACULTAD.format(numero=n) for n in (124, 125, 127, 128, 129)}
        mal_leida = _RECTOR_DE_LA_FACULTAD.format(numero=128)  # la hoja de la 126
        hojas = [
            _hoja(1, f"# {textos[124]}", textos[124], (124,)),
            _hoja(2, f"# {textos[125]}", textos[125], (125,)),
            _hoja(3, f"# {mal_leida}", mal_leida, (128,)),
            *(_hoja(i, f"# {textos[n]}", textos[n], (n,)) for i, n in ((4, 127), (5, 128), (6, 129))),
        ]
        codigos, stats = _resolver(hojas)
        assert stats.soportes == {}
        assert codigos[0:2] == ["124", "125"] and codigos[3:] == ["127", "128", "129"]


def _impresa(numero: int, texto: str, procedencia: Provenance) -> PageAnalysis:
    """Una hoja impresa: el número y el texto salen de la misma lectura."""
    return PageAnalysis(
        page_number=numero,
        candidates=extract_candidates(texto),
        provenance=procedencia,
        text_length=len(texto),
        text=texto,
        plantilla=plantilla_de(texto),
    )


class TestLaOtraLecturaHaDeSerOtra:
    """El número que sigue en otra lectura de la hoja, sólo si es otra lectura de verdad (revisión del 2026-12-04)."""

    TEXTOS = [
        "RESOLUCION No. 001 DEL 5 DE ENERO DE 1998\nEl Decano de la Facultad, en uso de sus facultades",
        "RESOLUCION No. 002 DEL 8 DE ENERO DE 1998\nEl Decano de la Facultad, en uso de sus facultades",
        "RESOLUCION No. 004 DEL 3 DE FEBRERO DE 1998\nEl Decano de la Facultad, en uso de sus facultades",
        "RESOLUCION No. 005 DEL 9 DE FEBRERO DE 1998\nEl Decano de la Facultad, en uso de sus facultades",
    ]

    def test_la_capa_de_texto_no_cede_ante_el_dia_de_su_fecha(self):
        hojas = [_impresa(n, t, Provenance.TEXT_LAYER) for n, t in enumerate(self.TEXTOS, start=1)]
        codigos, stats = _resolver(hojas)
        assert codigos == ["001", "002", "004", "005"]
        assert stats.numero_por_la_serie == {}

    def test_la_franja_impresa_no_es_otra_lectura(self):
        hojas = [_impresa(n, t, Provenance.OCR_REGION) for n, t in enumerate(self.TEXTOS, start=1)]
        codigos, stats = _resolver(hojas)
        assert codigos == ["001", "002", "004", "005"]
        assert stats.numero_por_la_serie == {}

    def test_el_epigrafe_que_cita_otra_no_es_la_otra_lectura(self):
        # «Por la cual se aclara la / Resolución Nº 24 de este Despacho.»: la
        # 025 pasaba a 024 y cruzaba su número con el de la 024 de verdad.
        entera = (
            "Resolución 16° 25\nPor la cual se aclara la\nResolución Nº 24 de este Despacho.\n"
            "El Decano de la Facultad de Medicina"
        )
        assert encabezados_de_la_hoja(entera) == []
        hojas = [
            _abierta(1, 22), _abierta(2, 23),
            _hoja(3, "# Resolución 16° 25", entera, tuple(n for n, _ in encabezados_de_la_hoja(entera))),
            _abierta(4, 24), _abierta(5, 26),
        ]
        codigos, stats = _resolver(hojas)
        assert codigos == ["022", "023", "025", "024", "026"]
        assert stats.numero_por_la_serie == {}

    def test_la_continuacion_que_cita_una_fecha_sigue_con_la_suya(self):
        # «la Resolución de fecha 5 del presente mes»: la hoja de la 004 pasaba
        # a la 005 por el día de la cita, sin marca de duda.
        continuacion = (
            "para su cumplimiento.\nla Resolución de fecha 5 del presente mes, dictada con el Nº 2,\n"
            "Comuníquese y cúmplase."
        )
        hojas = [_abierta(1, 3), _abierta(2, 4), _hoja(3, continuacion, continuacion), _abierta(4, 5)]
        codigos, stats = _resolver(hojas)
        assert codigos[2] != "005"
        assert 3 not in stats.por_secuencia

    def test_la_hoja_entera_que_repite_la_abierta_sigue_con_ella(self):
        # La franja leyó «148» y la hoja entera, como el papel, «142»
        # (UPD3859716, pág. 304): con el 148 se juntaba con la 148 de verdad.
        banda = "# Resolución Nº 148\nEl Decano de la Facultad"
        entera = "Resolución Nº 142\nEl Decano de la Facultad de Medicina"
        codigos, stats = _resolver([_abierta(1, 141), _abierta(2, 142), _hoja(3, banda, entera, (142,)), _abierta(4, 143)])
        assert codigos == ["141", "142", "142", "143"]
        assert stats.numero_por_la_serie == {3: "se leyó 148 y la hoja entera dice 142, la abierta: sigue con ella"}

    def test_la_hoja_del_numero_destrozado_abre_su_resolucion(self):
        # «Resolución 16° 1/2»: el «1/2» no es un número; la candidata es la
        # 016, y la hoja entera dice la 112.
        banda = "# Resolución 16° 1/2\nEl Decano de la Facultad de Medicina"
        entera = "Resolución Nº 112\nPor la cual se nombra un jurado.\nEl Decano de la Facultad"
        codigos, stats = _resolver([_abierta(1, 110), _abierta(2, 111), _hoja(3, banda, entera, (112,)), _abierta(4, 113)])
        assert codigos == ["110", "111", "112", "113"]
        assert stats.numero_por_la_serie == {3: "se leyó 016 y la hoja y la serie dicen 112"}


def _siguiente(texto: str, abierta: str) -> str | None:
    hallada = siguiente_en_la_cabecera(texto, ResolutionCode(value=abierta, raw=abierta))
    return hallada.value if hallada is not None else None


class TestLaCabeceraSoloDaSuNumero:
    """El número que sigue en la cabecera ha de ser el de su encabezado (revisión del 2026-12-04)."""

    def test_el_dia_de_la_fecha_no_es_el_que_sigue(self):
        # La hoja 2 de la 003 abría la 004 por el día de su fecha.
        assert _siguiente("Resolución 03 · 4 de febrero de 1995 · Hoja 2\nque se cumpla lo dispuesto", "003") is None
        assert _siguiente("RESOLUCION No. 004 DEL 3 DE FEBRERO DE 1998\nEl Decano de la Facultad", "002") is None

    def test_una_cita_o_una_frase_no_es_el_encabezado(self):
        assert _siguiente("de su cargo.\nResolución Nº 38 de 1924, y los alumnos que no\nse presentaron", "037") is None
        assert _siguiente("de la Facultad.\nDesignación de 5 internos para la Clínica Médica,\ncon", "004") is None
        # Con una palabra delante de «Resolución» es una cita, aunque el
        # número cierre el renglón.
        assert _siguiente("de su cargo.\nsegún Resolución Nº 38\nse presentaron", "037") is None
        assert _siguiente("se aprueba\nla Resolución de fecha 5 del presente mes, dictada con el Nº 2,\ny", "004") is None

    def test_la_bis_entre_parentesis_no_es_la_que_sigue(self):
        assert _siguiente("Resolución Nº 38 (Bis)\nEl Decano de la Facultad", "037") is None
        assert _siguiente("Resolución No 38 - (Bis)\nEl Decano de la Facultad", "037") is None

    def test_el_encabezado_con_su_fecha_sigue_abriendo(self):
        assert _siguiente("Resolución Número 38.\nEl Presidente de la Facultad", "037") == "038"
        assert _siguiente("Resolución N° 2 de 1.942\nEl Decano de la Facultad", "001") == "002"
        assert _siguiente("Resolución N.º 160= de 2 de Octubre.\nEl Decano de la Facultad", "159") == "160"
        assert _siguiente("Resolución Nº 17. 26 de Feb. 1946.\nEl Decano de la Facultad", "016") == "017"
        assert _siguiente("Resolución 16° 26\nEl Decano de la Facultad", "025") == "026"


class TestLaParticulaConSuNumeroDetras:
    """El «Nº» desfigurado sólo es partícula con un número limpio detrás (revisión del 2026-12-04)."""

    @staticmethod
    def _numeros(texto: str) -> list[str]:
        return [valor for valor, _ in _codigos(texto)]

    def test_lo_de_detras_que_no_es_un_numero_deja_el_de_siempre(self):
        # La candidata oficial abre la hoja; con el «1/2» no era oficial y la
        # hoja se unía en silencio a la anterior.
        assert _codigos("# Resolución 16° 1/2\nEl Decano de la Facultad") == [("016", True)]
        assert self._numeros("# Resolución 86: 1.9.2\nEl Decano de la Facultad") == ["086"]
        assert self._numeros("# Resolución 86° 11h\nEl Decano de la Facultad") == ["086"]
        assert self._numeros("Resolución 25: 1.946\nEl Decano de la Facultad") == ["025"]

    def test_el_dia_de_la_fecha_no_es_el_numero(self):
        assert self._numeros("RESOLUCION 45: 12 de marzo de 2003\nEl Decano de la Facultad") == ["045"]
        assert self._numeros("Resolución 03- 2 de febrero de 1995\nEl Decano de la Facultad") == ["003"]

    def test_el_numero_y_su_anio_con_guion(self):
        assert self._numeros("RESOLUCION 12-14\nEl Decano de la Facultad") == ["012-2014"]
        assert self._numeros("RESOLUCIÓN INTERNA 25-10\nEl Decano de la Facultad") == ["025-2010"]
        # El «16» que deja la mano del «Nº» sí es partícula.
        assert self._numeros("Resolución 16-59\nEl Decano de la Facultad") == ["059"]


class TestLaHojaReparadaConSuContinuacion:
    """La hoja siguiente va con la reparada, y no con la del número mal leído (revisión del 2026-12-04)."""

    def test_cada_resolucion_con_sus_dos_hojas(self):
        # Papel 342 a 346, dos hojas cada una; la de la 343 se leyó «345» en la
        # banda y en la hoja entera, y su segunda hoja heredó el número.
        valores = ["342", "342", "345", "345", "344", "344", "345", "345", "346", "346"]
        hojas = [_clasificada(n, v) for n, v in enumerate(valores, start=1)]
        libro = [
            PageAnalysis(page_number=n, candidates=[], provenance=Provenance.OCR_REGION, text_length=0,
                         encabezados=(int(v),) if n % 2 else ())
            for n, v in enumerate(valores, start=1)
        ]
        stats = PipelineStats()
        reparadas = ClassificationPipeline._reparados_por_la_serie(hojas, libro, stats)
        resultado = _las_que_abren_en_la_misma_hoja(reparadas, libro, stats)
        grupos = GroupingEngine().group(resultado)
        assert [(g.code.value, g.page_numbers) for g in grupos.groups] == [
            ("342", [1, 2]), ("343", [3, 4]), ("344", [5, 6]), ("345", [7, 8]), ("346", [9, 10]),
        ]
        assert stats.hojas_compartidas == {}
