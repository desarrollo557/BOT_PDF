"""La ficha de cada hoja y el corte razonado con todas sus pistas (2026-12-03).

El operador, con UPD3859700 (actas de grado a máquina de 1961-1975): «solo
divides por seguir los patrones, pero no estás razonando al analizar las
páginas… que vaya anotando cada característica, que analice cada página antes
de procesarla y deduzca». Tres actas iban en un PDF: la colectiva de diciembre
de 1965, la de un alumno de agosto de 1966 -- su título sucio, «ACTA PE GRADO
CORACTIVO» -- y la hoja 2 de la colectiva de diciembre de 1966, escaneada antes
que su hoja 1. Y la hoja 2 de la promoción de 1971 iba detrás del acta especial
cosida en medio.

Los textos imitan lo que deja el OCR de aquellas hojas; los nombres son inventados.
"""

from __future__ import annotations

from datetime import date

from resolutions.domain.ficha_de_la_hoja import (
    ABRE,
    HOJAS_DE_MUESTRA,
    SIGUE,
    VA_CON_OTRA,
    MarcasDeLaEsquina,
    actas_razonadas,
    apertura_en,
    es_encabezado_de_la_hoja_2,
    ficha_de_la_hoja,
    hojas_de_muestra,
    marcas_de_la_respuesta,
    numera_sus_actas,
    razonar_las_hojas,
)

_MEMBRETE = (
    "Apartado Postal 195\nApartado Aéreo 1382\nFACULTAD DE MEDICINA\nUNIVERSIDAD DE CARTAGENA\n"
    "CARTAGENA - COLOMBIA\n(Sur America)\n"
)

#: La colectiva de diciembre de 1965: abre, y cierra con su fecha «Diciembre/65».
_COLECTIVA_1965 = _MEMBRETE + (
    "ACTA DE GRADO COLECTIVO;\n«En la ciudad de Cartagena, a los 22 días del mes de Diciem-\n"
    "bre de 1,965, se instaló en el Decanato de la Facultad de Medicina, el Honorable Consejo Directivo, con el\n"
    "fin de acordar la nota final de Grado de los alumnos que finalizaron su Internado Rotatorio.\n"
    "LARA REY TOMAS---- Tres sesenta y seis (3.66)\n"
    "En consideración de lo anterior el Consejo Directivo resuelve conceder el título de doctor en Medicina y Cirugía.\n"
    "En constancia de todo lo expuesto se firma la presente acta en\nC/gena, a los 22 días del mes de Diciembre/65\n"
)
#: La de un alumno de agosto de 1966, con el título y el mes que deja el OCR.
_DE_UNO_1966 = _MEMBRETE + (
    "ACTA PE GRADO CORACTIVO:\n'En la ciudad de Cartagenu, a los 6 días del raes de Agosto de 1,966 se instaló\n"
    "en el Decanato de la Facultad de Medicina el Honorable Consejo Directivo, con el fin de acordar la nota final\n"
    "de grado del alumno que finalizó su Internado.\nPINTO VEGA ABEL---- Tres ochenta (3.80)\n"
    "Para constancia de todo lo expuesto se firma la presente acta.\n"
)
#: La hoja 2 de la colectiva de diciembre de 1966: «-2-», su lista sigue en el 32.
_HOJA_2_DE_1966 = _MEMBRETE + (
    "-2-\n"
    + "".join(f"{n}- PAZ ROMERO LUIS NUMERO {n}------------ 3,70\n" for n in range(32, 44))
    + "En constancia de todo lo expuesto se firma la presente acta en\nC/gena, a los 22 días del mes de Diciembre/66\n"
)
#: Su hoja 1: abre y lista del 1 al 30, sin cerrar.
_COLECTIVA_1966 = _MEMBRETE + (
    "ACTA DE GRADO COLECTIVO!\nEn la ciudad de Cartagena, a los veintidós (22) días del mes de Diciembre de\n"
    "1,966, se instaló en el Decanato de la Facultad de Medicina, con el fin de acordar la nota final de grado de\n"
    "los alumnos que finalizaron su Internado:\n"
    + "".join(f"{n}- GIL SOTO ANA NUMERO {n}------------ 3,90\n" for n in range(1, 31))
)
#: El acta especial de 1967, de dos alumnos.
_ESPECIAL_1967 = _MEMBRETE + (
    "ACTA DE GRADO ESPKGIALT\nEn la ciudad de Cartagena, a los 27 días del mes de Junio 1.967, se instaló en el\n"
    "Decanato de la Facultad de Medicina, con el fin de conferir el grado de doctor a los alumnos señores:\n"
    "TOMAS F. LARA REY y ABEL JOSE PINTO VEGA.-\nPara constancia se firma.\n"
)

#: La promoción de 1971: su hoja 1, el acta especial cosida en medio y su hoja 2.
_PROMOCION_1971 = _MEMBRETE + (
    "i' ACTA DE GRADO - Promoción 1.971.-\nGraduación - Dic. 23/71.-\n"
    "\"En la ciudad €0' Cartagena a loo 18 días del mes de Didiembre de\n1.971, se instalaron en el Decanato de la"
    " Facultad de Medicina, con el fin de acordar la nota final de grado de los alumnos:\n"
    + "".join(f"{n}- MORA CANO INES NUMERO {n}------------ 4,07\n" for n in range(1, 29))
)
_ESPECIAL_1971 = _MEMBRETE + (
    "ACTA M GEAOO EST'ECIAL;\n\"En la oiudncl ele Cartagena, a loe 26 días del mes da\nNoviembre de 1.971, se "
    "instaló en el Decanato de la Facultad, con el fin de conferir el grado al alumno RUIZ VELA PEDRO.\n"
    "Para constancia se firma.\n"
)
_HOJA_2_DE_1971 = _MEMBRETE + (
    "".join(f"{n}- DIAZ LEAL ROSA NUMERO {n}------------ 3,61\n" for n in range(30, 33))
    + "Para constancia de todo lo expuesto se firma la presente Acta por todos los que en ella han intervenido.\n"
)


class TestLaFicha:
    def test_el_titulo_y_la_apertura_aunque_el_ocr_cambie_letras(self):
        ficha = ficha_de_la_hoja(88, _DE_UNO_1966)
        assert ficha.membrete and ficha.titulo == "ACTA DE GRADO COLECTIVO"
        assert ficha.apertura and ficha.fecha_de_apertura == date(1966, 8, 6)
        assert ficha.cierre and ficha.de_varios is False

    def test_la_basura_delante_del_titulo_y_la_ciudad_sucia(self):
        ficha = ficha_de_la_hoja(102, _PROMOCION_1971)
        assert ficha.titulo == "ACTA DE GRADO" and ficha.fecha_de_apertura == date(1971, 12, 18)
        assert ficha.lista == (1, 28) and not ficha.cierre
        especial = ficha_de_la_hoja(103, _ESPECIAL_1971)
        assert especial.apertura and especial.fecha_de_apertura == date(1971, 11, 26)

    def test_la_fecha_del_cierre_con_el_anio_corto(self):
        assert ficha_de_la_hoja(87, _COLECTIVA_1965).fecha_del_cierre == date(1965, 12, 22)

    def test_la_hoja_2_y_su_lista(self):
        ficha = ficha_de_la_hoja(89, _HOJA_2_DE_1966)
        assert ficha.pagina_del_acta == 2 and ficha.lista == (32, 43) and ficha.titulo is None
        assert ficha.fecha_del_cierre == date(1966, 12, 22)

    def test_la_cabecera_de_la_hoja_de_las_firmas_no_es_un_titulo(self):
        firmas = _MEMBRETE + "Acta de Grado - Dr, Pedro\nMora Ruiz.- Abril 27/62,\n#2.-\nLUIS RIVAS PAZ.-\nJefe del Depto.\n"
        assert es_encabezado_de_la_hoja_2("ACTA DE GRADO - DR, PEDRO")
        ficha = ficha_de_la_hoja(38, firmas)
        assert ficha.titulo is None and ficha.pagina_del_acta == 2

    def test_la_pagina_rotulada_como_la_deja_el_ocr(self):
        hoja = _MEMBRETE + "Acta de Grado Colectivo No:\nPromocion 74 - Graduacion\nDic.13/74 PAFG. M 2.-\nUniversidad de Cartagena, a las 8 p.m."
        assert ficha_de_la_hoja(117, hoja).pagina_del_acta == 2

    def test_la_universidad_de_cartagena_no_es_la_ciudad(self):
        assert apertura_en("UNIVERSIDAD DE CARTAGENA, A LAS 8 P.M. DEL DIA 15") is None
        assert apertura_en("SN LA CIUCLARL DE CARTAJENA, A LOE 15 DIAS") is not None
        assert apertura_en("JTTIN 1Q CIUDAD DE CARTAGENA, A LOS 27 DIAS") is not None


class TestElRazonamiento:
    def test_tres_actas_pegadas_y_la_hoja_2_escaneada_antes_que_la_1(self):
        hojas = [_COLECTIVA_1965, _DE_UNO_1966, _HOJA_2_DE_1966, _COLECTIVA_1966, _ESPECIAL_1967]
        decisiones = razonar_las_hojas([ficha_de_la_hoja(n, t) for n, t in enumerate(hojas, 1)])
        assert [d.decision for d in decisiones] == [ABRE, ABRE, VA_CON_OTRA, ABRE, ABRE]
        assert decisiones[2].con == 4 and decisiones[2].segura
        assert any("acaba en el 30 y la suya empieza en el 32" in razon for razon in decisiones[2].razones)
        assert actas_razonadas(decisiones) == [(1,), (2,), (4, 3), (5,)]

    def test_la_hoja_2_detras_del_acta_cosida_en_medio(self):
        hojas = [_PROMOCION_1971, _ESPECIAL_1971, _HOJA_2_DE_1971]
        decisiones = razonar_las_hojas([ficha_de_la_hoja(n, t) for n, t in enumerate(hojas, 1)])
        assert [d.decision for d in decisiones] == [ABRE, ABRE, VA_CON_OTRA]
        assert decisiones[2].con == 1
        assert actas_razonadas(decisiones) == [(1, 3), (2,)]

    def test_la_hoja_de_las_firmas_sigue_aunque_la_de_delante_cierre(self):
        firmas = _MEMBRETE + "Acta de Grado - Dr, Pedro\nMora Ruiz.- Abril 27/62,\n#2.-\nLUIS RIVAS PAZ.-\nEl Secretario\n"
        decisiones = razonar_las_hojas([ficha_de_la_hoja(1, _COLECTIVA_1965), ficha_de_la_hoja(2, firmas)])
        assert decisiones[1].decision == SIGUE
        assert actas_razonadas(decisiones) == [(1, 2)]

    def test_la_hoja_que_prueba_que_sigue(self):
        hoja_2 = _MEMBRETE + "".join(f"{n}- GIL SOTO ANA NUMERO {n}------------ 3,90\n" for n in range(31, 40))
        decisiones = razonar_las_hojas([ficha_de_la_hoja(1, _COLECTIVA_1966), ficha_de_la_hoja(2, hoja_2)])
        assert decisiones[1].decision == SIGUE and decisiones[1].prueba
        assert decisiones[1].as_dict()["prueba"] is True


class TestElReparto:
    """Lo razonado mueve el reparto de las reglas, sólo donde es seguro."""

    @staticmethod
    def _razonado(hojas, tramos):
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        reparto = ActasDelPdf(tramos=tuple(TramoDeActa(d, h, ceremonia=c) for d, h, c in tramos))
        return _razonado_hoja_por_hoja(reparto, hojas)

    def test_parte_lo_pegado_y_lleva_la_hoja_2_a_su_acta(self):
        hojas = [_COLECTIVA_1965, _DE_UNO_1966, _HOJA_2_DE_1966, _COLECTIVA_1966, _ESPECIAL_1967]
        razonado = self._razonado(hojas, [(1, 3, False), (4, 4, False), (5, 5, False)])
        assert [t.en_el_pdf for t in razonado.reparto.tramos] == [(1,), (2,), (4, 3), (5,)]
        assert razonado.reparto.tramos[2].paginas_del_pdf == (4, 3)
        assert {1, 2, 4, 5} <= razonado.abren
        assert [hoja["decision"] for hoja in razonado.anotado] == [ABRE, ABRE, VA_CON_OTRA, ABRE, ABRE]

    def test_une_la_hoja_que_prueba_que_sigue_aunque_las_reglas_la_separaran(self):
        hoja_2 = _MEMBRETE + "Pág. Nº 2.-\n" + "".join(f"{n}- GIL SOTO ANA NUMERO {n}------------ 3,90\n" for n in range(31, 40))
        razonado = self._razonado([_COLECTIVA_1966, hoja_2, _ESPECIAL_1967], [(1, 1, False), (2, 3, False)])
        assert [t.en_el_pdf for t in razonado.reparto.tramos] == [(1, 2), (3,)]

    def test_la_ceremonia_suelta_su_ultima_hoja_y_no_cambia_de_clase(self):
        hojas = [_PROMOCION_1971, _ESPECIAL_1971, _HOJA_2_DE_1971]
        razonado = self._razonado(hojas, [(1, 1, False), (2, 3, True)])
        assert [(t.en_el_pdf, t.ceremonia) for t in razonado.reparto.tramos] == [((1, 3), False), ((2,), True)]

    def test_sin_nada_que_mover_es_el_mismo_reparto(self):
        hojas = [_COLECTIVA_1965, _DE_UNO_1966]
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        reparto = ActasDelPdf(tramos=(TramoDeActa(1, 1), TramoDeActa(2, 2)))
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja

        assert _razonado_hoja_por_hoja(reparto, hojas).reparto is reparto


class TestElInventario:
    def test_un_pdf_por_acta_con_sus_hojas_en_su_orden_y_lo_razonado(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        hojas = [_COLECTIVA_1965, _DE_UNO_1966, _HOJA_2_DE_1966, _COLECTIVA_1966, _ESPECIAL_1967]
        outcome = InventariarActa(perfil=GRADO).execute(Fuente(hojas), document_name="UPD0000009 ACTAS DE GRADO 1961-1975.pdf")
        assert [tuple(s.paginas) for s in outcome.sesiones] == [(1,), (2,), (4, 3), (5,)]
        assert [hoja["decision"] for hoja in outcome.razonamiento_de_las_hojas][2] == VA_CON_OTRA
        assert "razonamiento_de_las_hojas" in outcome.as_dict()
        # La de la hoja 2 en el FUID: sus dos hojas, en el orden de su PDF.
        de_la_4 = [fila for fila in outcome.filas if fila.pagina_inicial == 4]
        assert de_la_4 and all(fila.hojas_del_pdf == (4, 3) for fila in de_la_4)


# -- Fase 2: el número de acta a mano en la esquina, mirado por la IA ---------

#: Una hoja cuyo texto no dice nada: el OCR no sacó ni el título ni la apertura.
_SUCIA = _MEMBRETE + "rt -. ,i'l nn. ttq\nmm ,. ii -- ' .:\n"


def _numerada(numero: int) -> MarcasDeLaEsquina:
    return MarcasDeLaEsquina(numero_de_acta=numero, leida=True)


_SIN_NUMERO = MarcasDeLaEsquina(leida=True)


class TestLasMarcasDeLaEsquina:
    @staticmethod
    def _respuesta(numero, etiqueta=62, folio="39/V", anio=None):
        import json

        return json.dumps({"hojas": [{"etiqueta": etiqueta, "numero_de_acta": numero, "folio": folio, "anio": anio}]})

    def test_la_respuesta_de_la_ia(self):
        assert marcas_de_la_respuesta(self._respuesta(53), 62) == _numerada(53)
        assert marcas_de_la_respuesta(self._respuesta(None, anio=1966), 62) == _SIN_NUMERO
        assert marcas_de_la_respuesta(self._respuesta("#44"), 62) == _numerada(44)
        # La única hoja de la respuesta, aunque la etiqueta salga mal leída.
        assert marcas_de_la_respuesta(self._respuesta(53, etiqueta=82), 62) == _numerada(53)
        # Lo que no es un número de acta: mirada, pero sin número.
        assert marcas_de_la_respuesta(self._respuesta(0), 62) == _SIN_NUMERO
        assert marcas_de_la_respuesta(self._respuesta(True), 62) == _SIN_NUMERO
        assert marcas_de_la_respuesta(self._respuesta(4860), 62) == _SIN_NUMERO
        # Sin respuesta que se entienda, la hoja queda sin mirar: su silencio no dice nada.
        assert not marcas_de_la_respuesta("no veo nada", 62).leida
        assert not marcas_de_la_respuesta('{"numero_de_acta": 53}', 62).leida
        assert not marcas_de_la_respuesta('{"hojas": []}', 62).leida
        assert not marcas_de_la_respuesta(None, 62).leida

    def test_la_franja_entera_solo_si_su_numero_decidiria_algo(self):
        from resolutions.domain.ficha_de_la_hoja import pide_otra_mirada

        assert pide_otra_mirada(ficha_de_la_hoja(2, _SUCIA, _SIN_NUMERO))
        assert not pide_otra_mirada(ficha_de_la_hoja(2, _SUCIA, _numerada(44)))  # ya lo vio
        assert not pide_otra_mirada(ficha_de_la_hoja(2, _SUCIA))  # no se miró
        assert not pide_otra_mirada(ficha_de_la_hoja(1, _COLECTIVA_1966, _SIN_NUMERO))  # abre por su texto
        assert not pide_otra_mirada(ficha_de_la_hoja(3, _HOJA_2_DE_1966, _SIN_NUMERO))  # es la hoja 2

    def test_la_muestra_va_de_la_primera_a_la_ultima(self):
        muestra = hojas_de_muestra(132)
        assert len(muestra) == HOJAS_DE_MUESTRA and muestra[0] == 1 and muestra[-1] == 132
        assert hojas_de_muestra(4) == [1, 2, 3, 4]

    def test_un_numero_solo_no_hace_un_libro_numerado(self):
        assert not numera_sus_actas([_numerada(5), _SIN_NUMERO, _SIN_NUMERO])
        assert numera_sus_actas([_numerada(5), _SIN_NUMERO, _numerada(6)])

    def test_el_numero_de_acta_abre_aunque_el_texto_no_diga_nada(self):
        sin_mirar = razonar_las_hojas([ficha_de_la_hoja(1, _COLECTIVA_1966), ficha_de_la_hoja(2, _SUCIA)])
        assert sin_mirar[1].decision == SIGUE
        mirada = razonar_las_hojas([ficha_de_la_hoja(1, _COLECTIVA_1966), ficha_de_la_hoja(2, _SUCIA, _numerada(44))])
        assert mirada[1].decision == ABRE
        assert any("número de acta a mano" in razon for razon in mirada[1].razones)
        assert "número de acta a mano en la esquina (la IA leyó #44)" in ficha_de_la_hoja(2, _SUCIA, _numerada(44)).rasgos()

    def test_la_esquina_sin_numero_sugiere_que_sigue_pero_no_lo_prueba(self):
        # Un libro que numera cada acta: la hoja sin número sigue, pero un número
        # que la IA no vio no basta para soldarla a la de delante.
        fichas = [
            ficha_de_la_hoja(1, _COLECTIVA_1966, _numerada(10)),
            ficha_de_la_hoja(2, _SUCIA, _SIN_NUMERO),
            ficha_de_la_hoja(3, _ESPECIAL_1967, _numerada(11)),
            ficha_de_la_hoja(4, _COLECTIVA_1965, _numerada(12)),
        ]
        decisiones = razonar_las_hojas(fichas)
        assert decisiones[1].decision == SIGUE and not decisiones[1].prueba
        assert any("cada acta lleva el suyo" in razon for razon in decisiones[1].razones)

    def test_el_numero_parte_tambien_lo_que_las_reglas_dejaron_como_ceremonia(self):
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        reparto = ActasDelPdf(tramos=(TramoDeActa(1, 1), TramoDeActa(2, 3, ceremonia=True)))
        hojas = [_COLECTIVA_1966, _SUCIA, _SUCIA]
        assert _razonado_hoja_por_hoja(reparto, hojas).reparto is reparto
        razonado = _razonado_hoja_por_hoja(reparto, hojas, {3: _numerada(45)})
        # Lo que abre el número es un acta, y se lee como acta (2026-12-03).
        assert [(t.en_el_pdf, t.ceremonia) for t in razonado.reparto.tramos] == [((1,), False), ((2,), True), ((3,), False)]
        assert 3 in razonado.abren


class _LectorDeMarcas:
    """Un lector de la esquina de mentira: las marcas de cada hoja, y qué se le pidió mirar.

    ``en_el_centro``: los números que sólo se ven con la franja entera.
    """

    def __init__(self, marcas, en_el_centro=None):
        self._marcas = marcas
        self._en_el_centro = en_el_centro or {}
        self.miradas: list[int] = []
        self.enteras: list[int] = []

    def armar(self, source, pagina, *, entera=False):
        return f"{'franja' if entera else 'esquinas'} {pagina}".encode()

    def leer(self, imagen, pagina):
        if imagen.startswith(b"franja"):
            self.enteras.append(pagina)
            return self._en_el_centro.get(pagina, _SIN_NUMERO)
        self.miradas.append(pagina)
        return self._marcas.get(pagina, _SIN_NUMERO)


class TestLaEsquinaEnElInventario:
    def test_el_numero_de_la_esquina_parte_el_pdf(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        lector = _LectorDeMarcas({1: _numerada(10), 2: _numerada(11)})
        outcome = InventariarActa(perfil=GRADO, lector_de_marcas=lector).execute(
            Fuente([_COLECTIVA_1966, _SUCIA]), document_name="UPD0000010 ACTAS DE GRADO 1961-1975.pdf"
        )
        assert sorted(lector.miradas) == [1, 2]
        assert [tuple(s.paginas) for s in outcome.sesiones] == [(1,), (2,)]
        assert outcome.razonamiento_de_las_hojas[1]["decision"] == ABRE

    def test_el_libro_que_no_numera_sus_actas_solo_paga_la_muestra(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        hojas = [_COLECTIVA_1965, _DE_UNO_1966, _ESPECIAL_1967] * 5
        lector = _LectorDeMarcas({})
        InventariarActa(perfil=GRADO, lector_de_marcas=lector).execute(
            Fuente(hojas), document_name="UPD0000011 ACTAS DE GRADO 1961-1975.pdf"
        )
        assert sorted(lector.miradas) == hojas_de_muestra(len(hojas))
        assert lector.enteras == []

    def test_el_numero_del_centro_con_la_franja_entera(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        # El #61 de la hoja 74 de UPD3859700: el año ocupa la esquina y el
        # número va en el centro. Las esquinas no lo ven; la franja entera, sí.
        hojas = [_COLECTIVA_1966, _ESPECIAL_1967, _SUCIA]
        lector = _LectorDeMarcas({1: _numerada(60), 2: _numerada(61)}, en_el_centro={3: _numerada(62)})
        outcome = InventariarActa(perfil=GRADO, lector_de_marcas=lector).execute(
            Fuente(hojas), document_name="UPD0000012 ACTAS DE GRADO 1961-1975.pdf"
        )
        # Sólo la hoja sucia: las otras ya traen su número, o abren por su texto.
        assert lector.enteras == [3]
        assert [tuple(s.paginas) for s in outcome.sesiones] == [(1,), (2,), (3,)]


class TestElLectorDeLaEsquina:
    """El adaptador: las dos esquinas en una imagen, y la pregunta al chat con visión."""

    class _Fuente:
        def render(self, pagina, band=None, dpi=200):
            import io

            from PIL import Image

            salida = io.BytesIO()
            Image.new("L", (int((band.x1 - band.x0) * 1000), 80), 255).save(salida, "PNG")
            return salida.getvalue()

    class _Chat:
        def __init__(self, respuesta):
            self.respuesta = respuesta
            self.pedidos: list[dict] = []

        def preguntar(self, texto, **opciones):
            self.pedidos.append(opciones)
            return self.respuesta

    def test_las_dos_esquinas_juntas_y_la_respuesta_en_marcas(self):
        import io

        from PIL import Image

        from resolutions.adapters.marcas_de_la_esquina import LectorDeMarcasConVision
        from resolutions.domain.ficha_de_la_hoja import ESQUEMA_DE_LA_ESQUINA

        chat = self._Chat(TestLasMarcasDeLaEsquina._respuesta(53, etiqueta=7))
        lector = LectorDeMarcasConVision(chat)
        imagen = lector.armar(self._Fuente(), 7)
        assert imagen is not None and imagen[:2] == b"\xff\xd8"  # JPEG
        # La etiqueta, la esquina izquierda y la derecha; o la etiqueta y la franja entera.
        assert Image.open(io.BytesIO(imagen)).width == 200 + 290 + 60 + 370
        assert Image.open(io.BytesIO(lector.armar(self._Fuente(), 7, entera=True))).width == 200 + 1000
        assert lector.leer(imagen, 7) == _numerada(53)
        pedido = chat.pedidos[0]
        assert pedido["imagenes"] == [imagen] and pedido["esquema"] == ESQUEMA_DE_LA_ESQUINA
        assert pedido["validar"](TestLasMarcasDeLaEsquina._respuesta(None, etiqueta=7)) and not pedido["validar"]("no sé")

    def test_la_hoja_que_no_se_recorta_queda_sin_mirar(self):
        from resolutions.adapters.marcas_de_la_esquina import LectorDeMarcasConVision

        class Rota:
            def render(self, *args, **kwargs):
                raise RuntimeError("página dañada")

        assert LectorDeMarcasConVision(self._Chat("")).armar(Rota(), 3) is None


# -- Las actas a tinta gastada de 1977-78: el OCR rompe el título y la fecha -----

#: Marzo de 1977: el título se lee y la hoja cierra (UPD3859700 hoja 130).
_GRADO_MARZO_1977 = _MEMBRETE + (
    "ACTA DE GRADO,-\nPROFFLOCIAN-L.976/77^.\nCR RA DUG O I 5N: MZO. I4/77\nCEREMONIA: PRIVADA.-\n"
    "'= =RZO CIO -\nLIS IEAE#PS#\nEXPROSADOS ALUMNOS\n"
    "Para constancia de todo lo expuesto se firma la presente acta.\n"
)
#: Mayo de 1977: el bloque «Graduación · Ceremonia · Promoción» delante del
#: título, el título partido en dos renglones y la ciudad ilegible (hoja 131).
_GRADO_MAYO_1977 = _MEMBRETE + (
    "ISN: ^LAYO 10/77.-\n'^ARSWONI : .X^RIV R\":\nPRO.NOOIIT.: 1.975/76.-\nACTA TE\nGR-DAVC\nRLC A'^ORLICINR.\n"
    "___ 07 SAO\n\"EN L CIUL:NCL DE OERTEJANR, - LO- CINCO (5) JIOC DSL MEE DE\n1 077 9C IN-T-LA EN LEE DC-ENDENCI\n"
    "RDER LE NOTA FINAL DE GR-DO DEL CLUMOC TOMAS LARA\n"
    "Para constancia de todo lo expuesto se firma la presente acta.\n"
)
#: Enero de 1978: el título no se parece («ACTA DB OHAIX)»), el mes tampoco
#: («LAR») y «se instaló» sale «8 INATALD» (hoja 132).
_GRADO_ENERO_1978 = _MEMBRETE + (
    "ACTA DB OHAIX).-\nARAAUAOIAI BAARA 27 I* 1.976.-\nDARAAANIAT PRIVAIA.-\nPRII#EI#M L,97I- 1.977.-\n"
    "LA LA CIUDAD DE CARTAFCAA, A LES VEIATE Y TREA (23) DIA DL D LAR\n"
    "D 1.978, 8 INATALD EN D 9CAATC DE LA FACULTAD DE MEDICINA DE LA BAI-\n"
    "RERSIDAD DE CARTACENA, CEA EL FIA DE AEERDAR LA ACTA FIAAL DE GRADE DEL ALUAAEA ABEL PINTO VEGA\n"
    "Para constancia de todo lo expuesto se firma la presente acta.\n"
)


class TestLasActasATintaGastada:
    """UPD3859700 hojas 129-132: cuatro actas que salían en dos PDF."""

    def test_el_titulo_partido_en_dos_renglones_debajo_de_la_graduacion(self):
        ficha = ficha_de_la_hoja(131, _GRADO_MAYO_1977)
        assert ficha.titulo == "ACTA DE GRADO" and not ficha.apertura and ficha.cierre

    def test_la_basura_detras_del_titulo_no_lo_hace_menos_titulo(self):
        assert ficha_de_la_hoja(1, _MEMBRETE + "ACTA TE GR-DAVC\nGraduación: Mayo 10/77.-\n").titulo == "ACTA DE GRADO"
        # Lo que no es el título no se vuelve título por partirse: «ACTA DE» y «CONSEJO».
        assert ficha_de_la_hoja(1, _MEMBRETE + "ACTA DE\nCONSEJO DIRECTIVO No. 4\n").titulo is None

    def test_la_apertura_sin_el_mes_y_con_se_instalo_mal_leido(self):
        from resolutions.domain.ficha_de_la_hoja import dice_dia_y_anio

        ficha = ficha_de_la_hoja(132, _GRADO_ENERO_1978)
        assert ficha.titulo is None and ficha.apertura and ficha.fecha_de_apertura is None
        assert dice_dia_y_anio("A LES VEIATE Y TREA (23) DIA DL D LAR D 1.978")
        assert dice_dia_y_anio("A LOS CUATRO (4) DIAS DEL MES DE EN RO DE 1.963")
        assert not dice_dia_y_anio("A LOS INTEGRADO POR LOS PROFESORES")
        # Cada pista sola basta: el día y el año, o «se instaló» con letras cambiadas.
        assert ficha_de_la_hoja(1, _MEMBRETE + "En la ciudad de Cartagena, a los veinte días, se INATALD el Consejo.\n").apertura
        assert ficha_de_la_hoja(1, _MEMBRETE + "En la ciudad de Cartagena, a los 4 días del mes de En ro de 1.963.\n").apertura

    def test_el_jurado_integrado_no_es_se_instalo(self):
        # «a los ... integrado por los profesores» (hojas 45 y 52): ni día ni «se instaló».
        jurado = _MEMBRETE + "En la ciudad de Cartagena, a los integrado por los profesores del Instituto.\n"
        assert not ficha_de_la_hoja(45, jurado).apertura

    def test_cuatro_actas_en_cuatro_pdf(self):
        hojas = [_COLECTIVA_1965, _GRADO_MARZO_1977, _GRADO_MAYO_1977, _GRADO_ENERO_1978]
        decisiones = razonar_las_hojas([ficha_de_la_hoja(n, t) for n, t in enumerate(hojas, 1)])
        assert [d.decision for d in decisiones] == [ABRE, ABRE, ABRE, ABRE]
        assert all(d.segura for d in decisiones[2:])
        assert actas_razonadas(decisiones) == [(1,), (2,), (3,), (4,)]

    def test_el_reparto_las_parte_aunque_las_reglas_las_pegaran(self):
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        reparto = ActasDelPdf(tramos=(TramoDeActa(1, 1), TramoDeActa(2, 4)))
        hojas = [_COLECTIVA_1965, _GRADO_MARZO_1977, _GRADO_MAYO_1977, _GRADO_ENERO_1978]
        razonado = _razonado_hoja_por_hoja(reparto, hojas)
        assert [t.en_el_pdf for t in razonado.reparto.tramos] == [(1,), (2,), (3,), (4,)]


# -- Cada «En la ciudad de…, a los… días» es otra acta (2026-12-03) ---------------

#: Diciembre de 1974: abre, y su hoja no cierra.
_SIN_CERRAR_1974 = _MEMBRETE + (
    "ACTA DE GRADO COLECTIVO No 0002.-\nPromoción - 1.974.-\nGraduación - Dic. 20/74.-\nCeremonia - privada.-\n"
    "\"En la ciudad de Cartagena, a los 20 días del mes de Diciembre de 1.974, se instaló en el Decanato de la "
    "Facultad de Medicina el Honorable Consejo Directivo, con el fin de acordar la nota final de grado de los alumnos:\n"
    + "".join(f"{n}-PAZ ROMERO LUIS NUMERO {n}------------ 3,70\n" for n in range(1, 12))
)
#: Noviembre de 1965: el título no se lee y de la apertura queda «a los 26 días»;
#: el OCR perdió el mes, el año y «se instaló» (UPD3859700 hoja 85).
_ESPECIAL_1965 = _MEMBRETE + (
    "hc'^h to;: grado especial;\nEn la ciudad de Cartagena, a los 26 días\n"
    "integrada por los doctores PEDRO MORA RUIZ, Decano; LUIS RIVAS PAZ, Decano Asociado, con el fin de conferir el "
    "grado de doctor en Medicina y Cirugía, a los alumnos de esta Facultad, señores:\nTOMAS LARA REY\nABEL PINTO VEGA.-\n"
)
#: Febrero de 1975: la ciudad partida, «En Iboiada l do Cartagena, a loo 14 días» (hoja 121).
_COLECTIVA_1975 = _MEMBRETE + (
    "ACTA DlGRADO COLECTIVO Ns OOO3.-.\nPromocltn 1.974.-\nCraduQ^ón : Pob. 14/75#-\nCGrcmorj-c : Solomno.-\n"
    "\"En Iboiada l do Cartagena, a loo 14 días dol mos do Pobfo-\nro do .975, so instalé on ol Decanato de la "
    "Facultad do Me\ndicina el Honorable Consejo Directivo, integrado por los doctores: PEDRO MORA RUIZ, Decano\n"
)
#: Marzo de 1975: el OCR desordenó los renglones, y «a los 17 días… se instaló» va
#: delante de la ciudad (hoja 122).
_GRADO_MARZO_1975 = _MEMBRETE + (
    "Ng 104.-\n*’ ACTA J)S CtRACO - KS 0004.-\nProTnoción - 1,974.-\nGrclaaci'n - Marzo 17/75.-\nCorcmonia - Privada.-\n"
    "a los 17 días dol eíos do Marso-“'->\ninstalé en el Pecan to do la Facultad de Medici\n\"En la ciudad do Cartagena\n"
    "de 1.975, so\nna el Honorable Consejo Directivo, integrado por los doctores: PEDRO MORA RUIZ, Decano; LUIS RIVAS PAZ\n"
)
#: Abril de 1976, a tinta gastada: «ciudad da Oartagons», sin el día, y debajo un
#: renglón con «Universidad de» que no es el membrete (hoja 127).
_GRADO_ABRIL_1976 = _MEMBRETE + (
    "Secretaría\nACTA\nPr oaíQ ci í n-1,97C.-\n, Gradúa ció p -\"30\ndo .Abril/76,1- Cc'rosionia:\n"
    "—ciudad da Oartagons.\n1.976, sir;instalI\nde la Universidad de 0srta4'ena, el Hancr^bio n-\n"
    "V® de esta l'oeultad, inte-radc oor ]©n ©i\nPEDRO MORA RUIZ, Uocans; LUIS RIVAS PAZ DCT- Ri'o\n"
)
#: La hoja de las firmas: la fórmula del cierre lleva su «en la ciudad de…, a los… días».
_FIRMAS_DE_1974 = _MEMBRETE + (
    "y para constancia de todo lo expuesto se firma la presente acta en la ciudad de Cartagena, a los 20 días del mes "
    "de Diciembre de 1.974.-\nPEDRO MORA RUIZ\nDecano\nLUIS RIVAS PAZ\nSecretario\n"
)


class TestCadaAperturaEsOtraActa:
    """El operador, 2026-12-03: «cada vez que diga En la ciudad de…, a los… días de…, es un acta diferente, ya sea colectiva».

    UPD3859700: las hojas 85, 121, 122, 124, 127 y 128 abren cada una su acta
    con su apertura, y salían pegadas a la de delante porque el OCR se comió su
    título.
    """

    def test_la_apertura_sola_abre_aunque_la_de_delante_no_cierre(self):
        decisiones = razonar_las_hojas([ficha_de_la_hoja(1, _SIN_CERRAR_1974), ficha_de_la_hoja(2, _ESPECIAL_1965)])
        assert decisiones[1].decision == ABRE and decisiones[1].segura
        assert "cada «En la ciudad de…, a los… días» es otra acta" in decisiones[1].razones
        assert actas_razonadas(decisiones) == [(1,), (2,)]

    def test_a_los_dias_sin_mes_ni_anio(self):
        from resolutions.domain.ficha_de_la_hoja import dice_a_los_dias

        ficha = ficha_de_la_hoja(85, _ESPECIAL_1965)
        assert ficha.titulo is None and ficha.apertura and ficha.fecha_de_apertura is None
        assert dice_a_los_dias(", A LOS 26 DIAS INTEGRADA POR")
        assert dice_a_los_dias(", A LOO 14 DIAS DOL MOS DO")
        assert dice_a_los_dias(" A LOS DIEZ Y SEIS (16) D^AS DEL MES")
        assert not dice_a_los_dias(", A LOS ALUMNOS DE ESTA FACULTAD")
        # «DA» es «de», no «días».
        assert not dice_a_los_dias(" A LOS 3 DA LA FACULTAD")

    def test_la_ciudad_partida_y_el_de_mal_leido(self):
        assert apertura_en("EN IBOIADA L DO CARTAGENA, A LOO 14 DIAS") is not None
        assert ficha_de_la_hoja(121, _COLECTIVA_1975).apertura
        # «CIUDAD DA OARTAGONS» abre el cuerpo: el «Universidad de» de debajo no
        # la deja en el membrete.
        ficha = ficha_de_la_hoja(127, _GRADO_ABRIL_1976)
        assert ficha.apertura and ficha.titulo is None

    def test_los_renglones_desordenados_por_el_ocr(self):
        ficha = ficha_de_la_hoja(122, _GRADO_MARZO_1975)
        assert ficha.apertura and ficha.titulo is None and ficha.pagina_del_acta is None

    def test_la_formula_del_cierre_no_abre(self):
        ficha = ficha_de_la_hoja(2, _FIRMAS_DE_1974)
        assert not ficha.apertura and ficha.cierre
        decisiones = razonar_las_hojas([ficha_de_la_hoja(1, _SIN_CERRAR_1974), ficha])
        assert actas_razonadas(decisiones) == [(1, 2)]

    def test_la_hoja_2_no_abre_aunque_traiga_la_formula(self):
        hoja_2 = _MEMBRETE + (
            "Pág. Nº 2.-\nEn la ciudad de Cartagena, a los 20 días del mes de Diciembre de 1.974, firman los que "
            "en ella intervinieron.\n"
        )
        decisiones = razonar_las_hojas([ficha_de_la_hoja(1, _SIN_CERRAR_1974), ficha_de_la_hoja(2, hoja_2)])
        assert decisiones[1].decision != ABRE
        assert actas_razonadas(decisiones) == [(1, 2)]

    def test_la_franja_entera_no_se_mira_si_la_apertura_ya_abre(self):
        from resolutions.domain.ficha_de_la_hoja import pide_otra_mirada

        assert not pide_otra_mirada(ficha_de_la_hoja(2, _ESPECIAL_1965, _SIN_NUMERO))

    def test_parte_tambien_lo_que_las_reglas_dejaron_como_ceremonia(self):
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        reparto = ActasDelPdf(tramos=(TramoDeActa(1, 1), TramoDeActa(2, 3, ceremonia=True)))
        razonado = _razonado_hoja_por_hoja(reparto, [_SIN_CERRAR_1974, _SUCIA, _ESPECIAL_1965])
        # Lo que abre la apertura es un acta, y deja de ser de la ceremonia.
        assert [(t.en_el_pdf, t.ceremonia) for t in razonado.reparto.tramos] == [((1,), False), ((2,), True), ((3,), False)]
        assert 3 in razonado.abren

    def test_la_hoja_2_escaneada_antes_va_con_el_acta_que_abre_en_la_ceremonia(self):
        """UPD3859700 hojas 120-121: la «Pág. Nº 2» de la promoción de 1974 va delante de su hoja 1, el acta Nº 0003."""
        from resolutions.application.acta_consejo import _razonado_hoja_por_hoja
        from resolutions.domain.acta_consejo import ActasDelPdf, TramoDeActa

        hoja_2 = _MEMBRETE + (
            "Acta de Grado.- Promoción - 1.974 - Pág. Nº 2.-\n"
            + "".join(f"{n}-GIL SOTO ANA NUMERO {n}------------ 3,60\n" for n in range(25, 37))
            + "Para constancia de todo lo expuesto se firma la presente acta.\n"
        )
        # La lista de su hoja 1, con renglones que el OCR rompió en medio.
        rotos = {5: "3^5-GIL SOTO ANA NUMERO 5", 9: "^^9-GIL SOTO ANA NUMERO 9", 14: "1^4-GIL SOTO ANA NUMERO 14"}
        hoja_1 = _MEMBRETE + (
            "ACTA DE GRADO COLECTIVO Nº 0003.-\nPromoción 1.974.-\nGraduación: Feb. 14/75.-\n"
            "\"En la ciudad de Cartagena, a los 14 días del mes de Febrero de 1.975, se instaló en el Decanato de la "
            "Facultad de Medicina el Honorable Consejo Directivo, con el fin de acordar la nota final de grado de los "
            "alumnos que finalizaron su Internado Rotatorio:\n"
            + "".join(rotos.get(n, f"{n}-PAZ ROMERO LUIS NUMERO {n}------------ 3,80") + "\n" for n in range(1, 25))
        )
        assert ficha_de_la_hoja(3, hoja_1).lista == (1, 24)
        reparto = ActasDelPdf(tramos=(TramoDeActa(1, 1), TramoDeActa(2, 3, ceremonia=True)))
        razonado = _razonado_hoja_por_hoja(reparto, [_COLECTIVA_1965, hoja_2, hoja_1])
        assert razonado.anotado[1]["decision"] == VA_CON_OTRA and razonado.anotado[1]["con"] == 3
        assert [(t.en_el_pdf, t.ceremonia) for t in razonado.reparto.tramos] == [((1,), False), ((3, 2), False)]
