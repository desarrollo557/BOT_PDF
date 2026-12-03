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
    SIGUE,
    VA_CON_OTRA,
    actas_razonadas,
    apertura_en,
    es_encabezado_de_la_hoja_2,
    ficha_de_la_hoja,
    razonar_las_hojas,
    tipo_impreso,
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

    def test_el_tipo_impreso_solo_si_lo_califica(self):
        assert tipo_impreso(_ESPECIAL_1967) == "ACTA DE GRADO ESPECIAL"
        assert tipo_impreso(_PROMOCION_1971) is None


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
