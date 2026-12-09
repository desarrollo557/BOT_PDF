"""El libro de resoluciones que numera cada año desde la 1 (UPD3859691, 2026-12-07).

El libro del Consejo Directivo de Medicina de 1951-1963 copia a mano cada
resolución detrás de la anterior y vuelve a la 1 cada año: «Año de 1.959 /
Resolución Nº 1». La entrega traía 34 PDF con un número repetido que sólo
distinguían sus páginas: siete «RESOLUCION 011-1958», cuatro «022-1960». La
hoja 142, la Resolución #2 de 1961, salía «RESOLUCION 022-1960 - PAGINAS
142-143». Las causas, y lo que fija cada clase:

- el número de una cifra no se leía con el folio y el año encima, con la
  almohadilla pegada ni con los adornos de la mano (``TestElNumeroDeUnaCifra``);
- la serie reparaba mezclando años y tomando por repetida la mala lectura de
  otra (``TestLaSerieDeCadaAnio``);
- la hoja que abre tras las firmas de la anterior sin número legible heredaba
  el de ella, y las puntas la partían con ese número prestado
  (``TestLaQueAbreTrasUnCierre``);
- la «#17» leída «14» tras la 16 repetía la 14 de su año, y la «#2-Bis»
  partida por las puntas repetía la 2 (``TestLaRepetidaDeSuAnio``).

Los números, fechas y textos son inventados.
"""

from datetime import date
from pathlib import Path

from fakes import FakeAssembler, FakeDocumentStore, FakeOcr, FakePage, FakePageSource

from resolutions.application.pipeline import ClassificationPipeline, PipelineConfig
from resolutions.application.process_document import (
    ProcessDocument,
    el_de_su_encabezado,
    la_bis_del_tramo,
    lleva_el_numero,
)
from resolutions.domain.extraction import extract_candidates
from resolutions.domain.hoja_compartida import (
    encabezados_de_la_hoja,
    es_encabezado_del_libro,
)
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.serie_del_legajo import (
    fecha_corta_de_la_cabecera,
    leidas_hacia_atras,
    numeros_reparados_por_la_serie,
    series_del_libro,
)


def _leidos(texto: str) -> list[str]:
    return [candidato.code.value for candidato in extract_candidates(texto)]


class TestElNumeroDeUnaCifra:
    def test_con_el_folio_y_el_anio_encima(self):
        texto = "108\n53/V\nAño de 1.959\nResolución Nº 1\nDe febrero 24 de 1959\nEl Consejo Directivo"
        assert _leidos(texto) == ["001"]

    def test_la_almohadilla_pegada_a_la_cifra(self):
        assert _leidos("34\n\nResolución #2\nEnero 26 de 1953.\nPor medio de la cual") == ["002"]

    def test_los_adornos_de_la_mano(self):
        assert _leidos("46\n\nResolución Nº 3.-\n(Enero 5/1954)") == ["003"]
        assert _leidos("17\n\n24/0\n\n~Resolución Nº 4~\n(Marzo 4/54)") == ["004"]
        assert _leidos("115\n57/V\nAño de 1.960\n\n= Resolución Nº 1 =\n(De fecha 2 de marzo)") == ["001"]
        assert _leidos("112\n\n= Resolución #4 =\nAgosto 25 de 1959") == ["004"]

    def test_la_bis_que_el_ocr_lee_con_cifras(self):
        # «#2-Bis» de la mano, leída «2-815» debajo de las firmas de la 2.
        texto = "168\nde 1963.\nEl Presidente\nEl Secretario\nResolución Nº 2-815\n(Del Consejo Directivo)"
        assert _leidos(texto) == ["002 BIS"]
        assert _leidos("Resolución Nº 12-14") == ["012-2014"]

    def test_la_cita_de_una_cifra_en_el_cuerpo_no_es_un_numero(self):
        texto = "12\n7/V\nEl Consejo Directivo\nconsiderando\nque según la Resolución Nº 5 de la Rectoría"
        assert _leidos(texto) == []

    def test_el_encabezado_del_libro_con_sus_adornos(self):
        assert es_encabezado_del_libro("= Resolución #4 =")
        assert es_encabezado_del_libro("~Resolución Nº 4~")
        assert es_encabezado_del_libro("Resolución Nº 3.-")
        assert not es_encabezado_del_libro("Por la cual se aclara la Resolución Nº 24 de este Despacho.")
        assert [n for n, _ in encabezados_de_la_hoja("57/V\nAño de 1.960\n= Resolución Nº 1 =\n")] == [1]


class TestLaSerieDeCadaAnio:
    def test_la_numeracion_que_vuelve_a_la_uno_empieza_otra_serie(self):
        assert series_del_libro([11, 12, 1, 2, None, 3, 1, 2]) == [range(0, 2), range(2, 6), range(6, 8)]
        # Ir hacia atrás sin volver a la 1 no corta: lo juzga la serie.
        assert series_del_libro([24, 25, 23, 26]) == [range(0, 4)]

    def test_no_se_inventa_un_hueco_con_los_numeros_de_otro_anio(self):
        # 1952 termina en la 16 y 1953 empieza en la 1: la 006 de 1953 no es
        # la 008 porque la 007 y la 008 de 1952 estén cerca.
        anterior = [9, 10, 11, 12, 14, 15, 16]
        siguiente = [1, 2, 3, 4, 5, 6, 9, 10]
        assert numeros_reparados_por_la_serie(anterior + siguiente) == {}

    def test_la_repetida_que_va_hacia_atras_es_la_mala_lectura(self):
        # 012, 014, 015, 016, «014»: la segunda 014 es la 17 del papel; la
        # primera, entre la 012 y la 015, se queda con su número.
        assert numeros_reparados_por_la_serie([10, 12, 14, 15, 16, 14]) == {}

    def test_la_repetida_en_su_orden_sigue_reparando(self):
        # La «345» de la hoja de la 343 (UPD3859716) se repara igual que antes.
        assert numeros_reparados_por_la_serie([341, 342, 345, 344, 345, 346]) == {2: 343}


CIERRE = "Cúmplase y comuníquese.\nDada en Cartagena, a 3 de marzo de {anio}.\nEl Presidente\nEl Secretario"
CUERPO = (
    "El Consejo Directivo de la Facultad de Medicina, en uso de sus facultades legales,\n"
    "Resuelve:\nArtículo 1º — Fijar el calendario de los exámenes del periodo.\n"
)


def _hoja(encabezado: str, anio: int, folio: int) -> FakePage:
    return FakePage(text=f"{folio}\n{folio // 2}/V\n{encabezado}\n{CUERPO}{CIERRE.format(anio=anio)}")


def _dividir(paginas: list[FakePage]):
    assembler = FakeAssembler()
    use_case = ProcessDocument(
        store=FakeDocumentStore(source=FakePageSource(pages=paginas)),
        pipeline=ClassificationPipeline(ocr=FakeOcr(), config=PipelineConfig(max_workers=1)),
        assembler=assembler,
    )
    report = use_case.execute(Path("libro.pdf"), Path("/out"))
    return assembler.written, {item.page_number: item.reason for item in report.review_queue}


class TestLaQueAbreTrasUnCierre:
    def test_la_hoja_sin_numero_legible_toma_el_de_la_serie(self):
        escritos, revision = _dividir(
            [
                _hoja("Resolución Nº 20\n(Noviembre 30 de 1960)", 1960, 140),
                _hoja("Resolución Nº 21\n(Diciembre 10 de 1960)", 1960, 142),
                _hoja("Año de 1.961\nResolución Nº 1\n(Enero 3 de 1961)", 1961, 145),
                # La almohadilla leída como un 1: «#2» sale «12», sin partícula.
                _hoja("Resolución 12 -\n(Enero 7 de 1961)", 1961, 147),
                _hoja("Resolución Nº 3\n(Febrero 24 de 1961)", 1961, 149),
                _hoja("Resolución Nº 4\n(Abril 4 de 1961)", 1961, 150),
            ]
        )
        assert [codigo for codigo, _ in escritos] == [
            "020-1960", "021-1960", "001-1961", "002-1961", "003-1961", "004-1961",
        ]
        assert "la serie dice 002" in revision[4]

    def test_sin_hueco_que_lo_diga_no_se_presta_el_numero_de_otra(self):
        escritos, revision = _dividir(
            [
                _hoja("Resolución Nº 3\n(Julio 18 de 1959)", 1959, 110),
                _hoja("Resolución Nº 4\n(Agosto 25 de 1959)", 1959, 112),
                # «#5» leída «15», la última del año: nada la encierra.
                _hoja("Resolución 15\n(Agosto 26 de 1959)", 1959, 113),
                _hoja("Año de 1.960\nResolución Nº 1\n(Marzo 2 de 1960)", 1960, 115),
                _hoja("Resolución Nº 2\n(Marzo 4 de 1960)", 1960, 116),
            ]
        )
        codigos = [codigo for codigo, _ in escritos]
        assert codigos == ["003-1959", "004-1959", "SIN NUMERO-1959", "001-1960", "002-1960"]
        assert "su número no se leyó" in revision[3]

    def test_el_anio_que_empieza_sin_numero_legible(self):
        # «Resolución‡1» leída «Resolución 1», sin partícula, bajo el año: va
        # delante de la 2 de 1953 y su papel dice un año posterior al de la 16.
        escritos, revision = _dividir(
            [
                _hoja("Resolución Nº 15\n(Noviembre 30 de 1952)", 1952, 30),
                _hoja("Resolución Nº 16\n(Diciembre 9 de 1952)", 1952, 31),
                _hoja("1.953\nResolución 1\n(Enero 10 de 1953)", 1953, 33),
                _hoja("Resolución #2\n(Enero 26 de 1953)", 1953, 34),
                _hoja("Resolución Nº 3\n(Febrero 12 de 1953)", 1953, 35),
            ]
        )
        assert [codigo for codigo, _ in escritos] == ["015-1952", "016-1952", "001-1953", "002-1953", "003-1953"]
        assert "la serie dice 001" in revision[3]

    def test_el_libro_que_repite_un_numero_lo_repite_en_el_papel(self):
        # Dos «Resolución Nº 1» de 1955 en el papel: la segunda sigue siendo la 001.
        assert lleva_el_numero("54\n1955\n~ Resolución Nº 1 ~\n(Feb. 11/55)", "001-1955")
        assert not lleva_el_numero("113\n56/V\nResolución 15\n(Agosto 26 de 1959)", "004-1959")
        assert lleva_el_numero("lo que sea", "PREVIAS-1")


def _con_su_cierre(encabezado: str, cierre: str, folio: int) -> FakePage:
    return FakePage(text=f"{folio}\n{encabezado}\n{CUERPO}{cierre}")


class TestLaRepetidaDeSuAnio:
    def test_la_fecha_corta_bajo_el_numero(self):
        assert fecha_corta_de_la_cabecera("32\nResolución #14-\nDic- 30/52. - -", 1952) == date(1952, 12, 30)
        assert fecha_corta_de_la_cabecera("12\nResolución Nº 10.\nOct. 3/51", 1951) == date(1951, 10, 3)
        assert fecha_corta_de_la_cabecera("4\nResolución Nº 2\nFebrero 13/51", 1951) == date(1951, 2, 13)
        # Las dos cifras han de ser las del año que ya se sabe: no se adivina el siglo.
        assert fecha_corta_de_la_cabecera("Resolución #14-\nDic- 30/52", 1953) is None
        assert fecha_corta_de_la_cabecera("Resolución #14-\nDic- 30/52", None) is None
        assert fecha_corta_de_la_cabecera("Resolución Nº 3\nFeb. 31/52", 1952) is None

    def test_la_que_repite_su_anio_con_otra_fecha_hacia_atras(self):
        numeros = [14, 15, 16, 14, 1]
        anios = [1952, 1952, 1952, 1952, 1953]
        fechas = [date(1952, 10, 10), date(1952, 11, 30), date(1952, 12, 9), date(1952, 12, 30), date(1953, 1, 10)]
        assert leidas_hacia_atras(numeros, anios, fechas) == [False, False, False, True, False]

    def test_la_copia_con_su_misma_fecha_no_es_una_mala_lectura(self):
        fechas = [date(1952, 10, 10), date(1952, 11, 30), date(1952, 12, 9), date(1952, 10, 10)]
        assert leidas_hacia_atras([14, 15, 16, 14], [1952] * 4, fechas) == [False] * 4
        # Sin fecha leída no se sabe si es otra.
        assert leidas_hacia_atras([14, 15, 16, 14], [1952] * 4, [*fechas[:3], None]) == [False] * 4

    def test_la_que_sigue_en_su_orden_se_respeta(self):
        # Dos «001-1955» en el papel: la segunda no va hacia atrás.
        fechas = [date(1955, 2, 1), date(1955, 2, 11), date(1955, 3, 1)]
        assert leidas_hacia_atras([1, 1, 2], [1955] * 3, fechas) == [False, False, False]

    def test_la_mala_lectura_al_final_del_anio_toma_la_que_sigue(self):
        escritos, revision = _dividir(
            [
                _con_su_cierre("Resolución Nº 14\nOct. 10/52", "Dada en Cartagena, a 10 de octubre de 1952.", 29),
                _con_su_cierre("Resolución Nº 15\nNov. 30/52", "Dada en Cartagena, a 30 de noviembre de 1952.", 30),
                _con_su_cierre("Resolución Nº 16\nDic. 9/52", "Dada en Cartagena, a 9 de diciembre de 1952.", 31),
                # «#17» leída «14»; su cierre abrevia el mes y no da fecha: sólo el año
                # y la fecha corta bajo el número.
                _con_su_cierre("Resolución #14-\nDic- 30/52.", "Dado en Cartagena, a los 30 días de Dic. de 1952.", 32),
                _con_su_cierre("1.953\nResolución Nº 1\nEnero 10/53", "Dada en Cartagena, a 10 de enero de 1953.", 33),
                _con_su_cierre("Resolución Nº 2\nEnero 26/53", "Dada en Cartagena, a 26 de enero de 1953.", 34),
                _con_su_cierre("Resolución Nº 3\nFeb. 12/53", "Dada en Cartagena, a 12 de febrero de 1953.", 35),
                _con_su_cierre("Resolución Nº 4\nMarzo 2/53", "Dada en Cartagena, a 2 de marzo de 1953.", 36),
            ]
        )
        assert [codigo for codigo, _ in escritos] == [
            "014-1952", "015-1952", "016-1952", "017-1952", "001-1953", "002-1953", "003-1953", "004-1953",
        ]  # fmt: skip
        assert "se leyó 014 y la serie dice 017" in revision[4]

    def test_la_bis_que_parten_las_puntas(self):
        hoja = "168\nde 1963. -\nEl Presidente\nEl Secretario\n\nResolución Nº 2-815\n(Del Consejo Directivo)\n"
        assert la_bis_del_tramo(hoja, ResolutionCode(value="002-1963", raw="2")).value == "002 BIS-1963"
        # La hoja que abre con la 2 sin BIS no es la BIS; y la BIS no tiene otra BIS.
        sin_bis = "167\nResolución #2 -\n(Enero 31 de 1963)"
        assert la_bis_del_tramo(sin_bis, ResolutionCode(value="002-1963", raw="2")) is None
        assert la_bis_del_tramo(hoja, ResolutionCode(value="002 BIS-1963", raw="2")) is None
        assert la_bis_del_tramo(hoja, ResolutionCode(value="PREVIAS-1", raw="")) is None

    def test_el_tramo_partido_con_su_propio_encabezado(self):
        # La 359 encuadernada detrás de la 360, que la franja leyó 360.
        hoja = "275\n\nResolución N° 359.\n\nagosto 30 de 1.950\n\nPor medio de la cual se autoriza el pago"
        grupo = ResolutionCode(value="360-1950", raw="360")
        assert el_de_su_encabezado(hoja, grupo, {"360-1950"}).value == "359-1950"
        # Si otra ya lleva ese número, la lectura no basta.
        assert el_de_su_encabezado(hoja, grupo, {"360-1950", "359-1950"}) is None
        # Lejos del número del grupo, o con dos encabezados, tampoco.
        assert el_de_su_encabezado(hoja, ResolutionCode(value="044-1957", raw="44"), set()) is None
        dos = "Resolución N° 359.\nCúmplase.\nResolución N° 361.\n"
        assert el_de_su_encabezado(dos, grupo, {"360-1950"}) is None

    def test_la_cita_del_considerando_no_es_el_numero_de_la_hoja(self):
        # La raya larga tras el número y la resolución citada en el cuerpo.
        hoja = (
            "40/V 59\n\nResolución N.º 101—\nPor la cual se hace un nombramiento.\n\n"
            "El Consejo Directivo de la Facultad de Medicina, en uso de sus atribuciones y\n\n"
            "Considerando:\n\n1.º - Que entre los Profesores nombrados por Resolución N.º 100 de este año"
        )
        assert [numero for numero, _ in encabezados_de_la_hoja(hoja)] == [101]
        assert not lleva_el_numero(hoja, "100-1937")
        grupo = ResolutionCode(value="100-1937", raw="100")
        assert el_de_su_encabezado(hoja, grupo, {"100-1937"}).value == "101-1937"
