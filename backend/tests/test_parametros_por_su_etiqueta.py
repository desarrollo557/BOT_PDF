"""Cada parámetro se busca por la etiqueta impresa que lo anuncia (el operador, 2026-12-11).

«Asegúrate que cada formato, cada documento, extraiga y obligue a extraer los
parámetros si existen en la página, que busque por etiquetas». En el libro de
posesiones de 1947-1951 (UPD3859677), 327 de 430 diligencias salían sin cédula
aunque el papel la trae a mano tras «Cédula de Ciudadanía No.». Dos causas:
una sola lectura en contra anulaba a dos clases de lector que coincidían, y la
lectura de la hoja entera destrozaba la cifra. Ahora gana la mayoría, y el
renglón de la etiqueta, recortado, lo leen el OCR y la IA.

Datos inventados.
"""

from __future__ import annotations

from datetime import date

from resolutions.domain.diligencia_en_el_papel import (
    DatosDeLaDiligencia,
    LoVistoEnElPapel,
    comprobar_la_diligencia,
    decidir_la_cifra,
)
from resolutions.domain.etiquetas_del_formato import (
    CARGO,
    CEDULA,
    NUMERO_DE_LA_DILIGENCIA,
    cedula_del_renglon,
    franja_de_la_etiqueta,
    numero_del_renglon,
)
from resolutions.domain.historia_medicina import comparte_los_apellidos

_RENGLONES = [
    ("Diligencia de Posesion No. ", 0.23),
    ("tomar posesión del cargo de", 0.32),
    ("Cédula de Ciudadan¡a  No.>¿^<r<", 0.41),
]


def test_la_etiqueta_dice_el_renglon_aunque_el_ocr_la_deforme():
    desde, hasta = franja_de_la_etiqueta(_RENGLONES, CEDULA)
    assert desde < 0.41 < hasta
    assert franja_de_la_etiqueta(_RENGLONES, NUMERO_DE_LA_DILIGENCIA)[0] < 0.23
    assert franja_de_la_etiqueta(_RENGLONES, CARGO) is not None
    assert franja_de_la_etiqueta([("sin etiquetas", 0.5)], CEDULA) is None


def test_la_cifra_se_toma_tras_su_etiqueta():
    assert cedula_del_renglon("1.947 Cédula de Ciudadanía No. 1.234.567 Expedida en Cgna") == "1234567"
    # Una cifra rota por el OCR no se arma: no hay número con largo de cédula.
    assert cedula_del_renglon("Cédula de Ciudadanía No.123/4567.Expedida") is None
    assert numero_del_renglon("Diligencia de Posesión No. 098") == "98"


def test_la_mayoria_decide_y_va_a_revision():
    # El OCR y la IA leen lo mismo; la IA de cerca, otra cifra: gana la mayoría.
    decision = decidir_la_cifra("la cédula", None, "1234567", ["1234567"], otra="1284567")
    assert decision.valor == "1234567"
    assert decision.en_duda
    assert "mayoría" in (decision.nota or "")
    # Un lector contra otro, sin mayoría: N/A.
    assert decidir_la_cifra("la cédula", None, "1234567", ["1284567"]).valor is None
    # La IA sola, aunque mire tres veces, no le gana al OCR que la contradice.
    sola = decidir_la_cifra("la cédula", None, "1234567", ["1284567"], otra="1234567", en_su_renglon="1234567")
    assert sola.valor is None


def test_el_par_que_perdio_una_cifra_es_la_misma_cedula():
    decision = decidir_la_cifra("la cédula", None, "234567", ["234567", "1234567"], otra="1234567")
    assert decision.valor == "1234567"


def test_la_cedula_de_su_renglon_confirma_la_de_la_hoja():
    leido = DatosDeLaDiligencia("DILIGENCIA DE POSESION", "HUGO PARDO RUIZ", "61", date(1947, 6, 16), None)
    visto = LoVistoEnElPapel(numero="61", nombre="Hugo Pardo Ruiz", cedula="1234567")
    sin_etiqueta = comprobar_la_diligencia(leido, visto)
    assert not sin_etiqueta.datos.cedula
    con_etiqueta = comprobar_la_diligencia(
        leido,
        visto,
        por_etiqueta={CEDULA: LoVistoEnElPapel(cedula="1234567")},
        ocr_por_etiqueta={CEDULA: ["Cédula de Ciudadanía No. 1234567 Expedida en"]},
    )
    assert con_etiqueta.datos.cedula == "1234567"


def test_los_apellidos_se_comparan_con_apellidos():
    # «JAMES», nombre de pila del otro, no es un apellido compartido.
    assert not comparte_los_apellidos("PEREZ JAMES", "JAMES TORO ACOSTA")
    assert comparte_los_apellidos("TORO ACOSTA", "LUIS TORO ACOSTA")


def test_el_renglon_de_la_etiqueta_contesta_en_su_esquema():
    from resolutions.domain.diligencia_en_el_papel import (
        ESQUEMA_DEL_RENGLON,
        es_respuesta_del_renglon,
        leer_lo_visto,
    )

    assert ESQUEMA_DEL_RENGLON["required"] == ["cedula", "numero"]
    assert es_respuesta_del_renglon('{"cedula": "1234567", "numero": ""}')
    # Prosa o un objeto a medias no pasa: no se guarda en la caché.
    assert not es_respuesta_del_renglon("La cédula es 1234567")
    assert not es_respuesta_del_renglon('{"cedula": "1234567"}')
    assert leer_lo_visto('{"cedula": "1234567", "numero": ""}').cedula == "1234567"


def _hoja_con_resolucion() -> str:
    """El OCR de una diligencia: la fecha de la diligencia en letras a mano, ilegible; la de la resolución, en cifras."""
    return (
        "En Cartagena, a los ~~~ dias del mes de ~~~ de 19~~\n"
        "por Resolucion No. 8 de fecha 18 de junio de\n1951 Cedula de Ciudadania No. ~~~ Expedida en"
    )


def test_la_fecha_de_la_resolucion_no_es_la_de_la_diligencia():
    from resolutions.domain.diligencia_en_el_papel import fechas_de_la_resolucion

    assert fechas_de_la_resolucion([_hoja_con_resolucion()]) == [date(1951, 6, 18)]
    leido = DatosDeLaDiligencia("DILIGENCIA DE POSESION", "HUGO PARDO RUIZ", "61", date(1951, 6, 18), None)
    visto = LoVistoEnElPapel(
        numero="61", nombre="Hugo Pardo Ruiz", fecha=date(1951, 6, 21), fecha_escrita="veintiún de junio de 1951"
    )
    hecho = comprobar_la_diligencia(leido, visto, [_hoja_con_resolucion()])
    # Una sola mirada del papel, pero lo leído era la resolución: queda la del papel, a Revisión.
    assert hecho.datos.fecha == date(1951, 6, 21)
    assert any("resolución" in duda for duda in hecho.dudas)


def test_el_renglon_de_la_fecha_la_confirma():
    from resolutions.domain.etiquetas_del_formato import FECHA_DE_LA_DILIGENCIA

    leido = DatosDeLaDiligencia("DILIGENCIA DE POSESION", "HUGO PARDO RUIZ", "61", date(1951, 6, 18), None)
    visto = LoVistoEnElPapel(numero="61", fecha=date(1951, 6, 21), fecha_escrita="veintiún de junio de 1951")
    hecho = comprobar_la_diligencia(
        leido,
        visto,
        [_hoja_con_resolucion()],
        por_etiqueta={FECHA_DE_LA_DILIGENCIA: LoVistoEnElPapel(fecha=date(1951, 6, 21), fecha_escrita="veintiún")},
    )
    assert hecho.datos.fecha == date(1951, 6, 21)
    assert "la fecha" in hecho.confirmados
    assert not any("fecha" in duda for duda in hecho.dudas)


def test_la_misma_fecha_de_la_resolucion_y_la_diligencia_se_confirma():
    leido = DatosDeLaDiligencia("DILIGENCIA DE POSESION", "HUGO PARDO RUIZ", "61", date(1951, 6, 18), None)
    visto = LoVistoEnElPapel(numero="61", fecha=date(1951, 6, 18), fecha_escrita="diez y ocho de junio de 1951")
    hecho = comprobar_la_diligencia(leido, visto, [_hoja_con_resolucion()])
    assert hecho.datos.fecha == date(1951, 6, 18) and "la fecha" in hecho.confirmados


def test_la_zona_de_la_cedula_del_acta_de_grado_por_su_etiqueta():
    from types import SimpleNamespace

    from resolutions.application.acta_consejo import _banda_de_la_cedula
    from resolutions.domain.etiquetas_del_formato import trae_la_etiqueta

    assert trae_la_etiqueta("Cédula", CEDULA) and trae_la_etiqueta("de Ciudadanía No.", CEDULA)
    assert not trae_la_etiqueta("practicar el examen", CEDULA)
    trozos = [
        SimpleNamespace(texto="del Alumno", y0=300.0, y1=312.0),
        SimpleNamespace(texto="Cédula de Ciudadanía No.", y0=400.0, y1=412.0),
        SimpleNamespace(texto="Expedida en", y0=400.0, y1=412.0),
    ]
    banda = _banda_de_la_cedula(trozos, 600.0, 1000.0)
    assert banda is not None and banda.y0 < 0.4 < banda.y1 < 0.45
    assert _banda_de_la_cedula(trozos[:1], 600.0, 1000.0) is None
    assert cedula_del_renglon("examen del 25 de marzo de 1958, 120345", solo_tras_la_etiqueta=True) is None


def test_el_juez_desempata_la_cifra_que_difiere_en_una():
    # Lo de la 264 (cifras inventadas): el OCR, la IA y la IA de cerca, tres lecturas.
    lecturas = dict(extraido=None, visto="1234561", de_los_textos=["1234565"], otra="123456")
    assert decidir_la_cifra("la cédula", **lecturas).valor is None
    juzgada = decidir_la_cifra("la cédula", **lecturas, del_juez=["1234565", "1234565"])
    assert juzgada.valor == "1234565" and juzgada.en_duda
    assert "juez de la cifra" in juzgada.nota


def test_el_juez_solo_no_inventa_ni_decide_dividido():
    lecturas = dict(extraido=None, visto="1234561", de_los_textos=["1234565"])
    # Lo que ningún lector leyó, aunque el juez lo diga dos veces, no queda.
    assert decidir_la_cifra("la cédula", **lecturas, del_juez=["1234569", "1234569"]).valor is None
    # Dividido entre dos, tampoco.
    assert decidir_la_cifra("la cédula", **lecturas, del_juez=["1234565", "1234561"]).valor is None


def test_el_juez_ve_las_lecturas_en_otro_orden_cada_vez():
    from resolutions.domain.diligencia_en_el_papel import pedido_del_juez_de_la_cifra

    primera = pedido_del_juez_de_la_cifra("Cédula de Ciudadanía No.", ["111", "222"], 0)
    segunda = pedido_del_juez_de_la_cifra("Cédula de Ciudadanía No.", ["111", "222"], 1)
    assert primera.index("«111»") < primera.index("«222»")
    assert segunda.index("«222»") < segunda.index("«111»")


def test_la_misma_persona_con_el_apellido_mal_leido_conserva_su_cedula():
    from resolutions.domain.diligencia_en_el_papel import cedulas_que_no_casan

    # El mismo practicante se posesiona dos veces; una lectura destrozó el apellido.
    assert cedulas_que_no_casan([("PEDRO LARA MENA", "98765", 9), ("PEDRO LTBRA MUNIZ", "98765", 265)]) == []
    # Dos personas distintas con la misma cédula: no puede ser de las dos.
    assert len(cedulas_que_no_casan([("PEDRO LARA MENA", "98765", 9), ("JUAN TORO RUIZ", "98765", 20)])) == 2


def test_la_cedula_con_lecturas_nunca_queda_vacia():
    from resolutions.domain.diligencia_en_el_papel import LARGO_DE_LA_CEDULA

    # Tres lecturas que no se confirman: cifra por cifra queda la de más votos, a Revisión.
    lecturas = dict(extraido=None, visto="1234561", de_los_textos=["1234565"], otra="123456", en_su_renglon="123456")
    assert decidir_la_cifra("la cédula", **lecturas).valor is None
    forzada = decidir_la_cifra("la cédula", **lecturas, forzar=LARGO_DE_LA_CEDULA)
    assert forzada.valor in {"1234561", "1234565"} and not forzada.confirmado and forzada.en_duda
    assert "con esfuerzo" in forzada.nota
    # El juez que lee otra cosa dos veces le gana a un solo lector.
    sola = decidir_la_cifra("la cédula", None, "7654321", del_juez=["7654329", "7654329"], forzar=LARGO_DE_LA_CEDULA)
    assert sola.valor == "7654329"
    # Sin lecturas del largo de una cédula, nada que forzar.
    assert decidir_la_cifra("la cédula", None, "1947", forzar=LARGO_DE_LA_CEDULA).valor is None


def test_el_recorte_exacto_de_la_cifra_tras_su_no():
    from resolutions.domain.etiquetas_del_formato import banda_del_dato

    trozos = [
        ("Cédula", 244.0, 485.0, 279.0, 497.0),
        ("de", 284.0, 485.0, 295.0, 497.0),
        ("Ciudadanía", 300.0, 485.0, 357.0, 497.0),
        ("No.", 363.0, 485.0, 378.0, 497.0),
        ("Expedida", 420.0, 485.0, 470.0, 497.0),
    ]
    x0, y0, x1, y1 = banda_del_dato(trozos, 700.0, 1100.0, CEDULA)
    assert 0.5 < x0 < 363 / 700 and x1 > 470 / 700
    # Por encima del renglón: la cifra que monta sobre la raya.
    assert y0 < (485 - 2 * 12) / 1100 and y1 > 497 / 1100
    assert banda_del_dato([("nada", 1.0, 1.0, 2.0, 2.0)], 700.0, 1100.0, CEDULA) is None


def test_el_libro_repara_la_cedula_forzada_con_la_de_la_misma_persona():
    from resolutions.domain.diligencia_en_el_papel import (
        cedulas_por_la_misma_persona,
        cedulas_que_no_casan,
    )

    registros = [
        ("PEDRO LARA MENA", "1234567", 9, False),
        ("PEDRO LARA MENA", "1234561", 60, True),
        ("JUAN TORO RUIZ", "7654328", 80, True),
    ]
    assert [(i, c) for i, c, _ in cedulas_por_la_misma_persona(registros)] == [(1, "1234567")]
    # La forzada que choca con la confirmada de la misma persona: se retira sólo ella.
    chocan = [("PEDRO LARA MENA", "1234567", 9, False), ("PEDRO LARA MENA", "1234588", 60, True)]
    assert [r.indice for r in cedulas_que_no_casan(chocan)] == [1]


def test_el_juez_lee_cifra_por_cifra_y_cuenta():
    from resolutions.domain.diligencia_en_el_papel import (
        ESQUEMA_DEL_JUEZ,
        cifras_del_juez,
        responde_al_esquema,
    )

    valida = responde_al_esquema(ESQUEMA_DEL_JUEZ)
    assert valida('{"cifras": ["1", "2", "3"], "cuantas": 3}')
    assert not valida('{"cifras": "123", "cuantas": 3}')
    assert cifras_del_juez('{"cifras": ["1", "2", "3"], "cuantas": 3}') == "123"
    # La cuenta que no casa con lo escrito: esa mirada no vale.
    assert cifras_del_juez('{"cifras": ["1", "2", "3"], "cuantas": 4}') == ""


def test_la_lectura_con_una_cifra_de_menos_no_gana_a_la_entera():
    from resolutions.domain.diligencia_en_el_papel import (
        LARGO_DE_LA_CEDULA,
        largo_de_las_cedulas_del_libro,
    )

    # Cifras inventadas: la IA lee siete; dos miradas de cerca y el juez, seis.
    lecturas = dict(
        extraido=None,
        visto="5830446",
        de_los_textos=["5871992"],
        otra="583446",
        en_su_renglon="583446",
        del_juez=["583446", "583446"],
        forzar=LARGO_DE_LA_CEDULA,
    )
    assert decidir_la_cifra("la cédula", **lecturas).valor == "583446"
    entera = decidir_la_cifra("la cédula", **lecturas, largo_del_libro=7)
    assert entera.valor == "5830446" and not entera.confirmado and entera.en_duda
    # El largo del libro: el que leen más hojas.
    assert largo_de_las_cedulas_del_libro([("1234567",), ("2345678", "234567"), ("3456789",), ("4567891",), ("5678912",)]) == 7
    assert largo_de_las_cedulas_del_libro([("1234567",), ("234567",)]) is None


def test_la_misma_persona_leida_distinto_queda_con_la_de_mas_lecturas():
    from resolutions.domain.diligencia_en_el_papel import cedulas_votadas_por_la_persona

    registros = [
        ("PEDRO LARA MENA", "1234561", 6, True, ("1234561", "124561")),
        ("PEDRO LARA MENA", "1234567", 22, False, ("1234567", "123456")),
        ("PEDRO LARA MENA", "1234561", 31, False, ("1234561", "1234567")),
    ]
    assert [(i, c) for i, c, _ in cedulas_votadas_por_la_persona(registros)] == [(1, "1234561")]
    # Empatadas, no se toca nada: la puerta del libro las retira, como antes.
    empate = [("PEDRO LARA MENA", "1234561", 6, False, ("1234561",)), ("PEDRO LARA MENA", "1234567", 22, False, ("1234567",))]
    assert cedulas_votadas_por_la_persona(empate) == []
    # Personas distintas no se votan juntas.
    otras = [("PEDRO LARA MENA", "1234561", 6, False, ()), ("JUAN TORO RUIZ", "1234567", 22, False, ())]
    assert cedulas_votadas_por_la_persona(otras) == []


def test_el_juez_elige_el_orden_entre_las_lecturas_enteras_posibles():
    from resolutions.domain.diligencia_en_el_papel import (
        LARGO_DE_LA_CEDULA,
        eleccion_de_las_opciones,
        opciones_de_la_cifra,
    )

    # Cifras inventadas: unos lectores pierden el 5, otros el 8; nadie dice el orden.
    opciones = opciones_de_la_cifra(["3556124", "356124", "386124"], 7)
    assert {"3586124", "3856124", "3556124"} <= set(opciones)
    assert eleccion_de_las_opciones('{"eleccion": "3586124"}', opciones) == "3586124"
    assert eleccion_de_las_opciones('{"eleccion": "1111111"}', opciones) == ""
    lecturas = dict(extraido=None, visto="356124", de_los_textos=["3556124"], otra="386124", forzar=LARGO_DE_LA_CEDULA)
    elegida = decidir_la_cifra("la cédula", **lecturas, de_las_opciones=["3586124", "3586124"])
    assert elegida.valor == "3586124" and not elegida.confirmado and "entre las lecturas enteras" in elegida.nota
    # Dividido, decide el voto de siempre.
    dividida = decidir_la_cifra("la cédula", **lecturas, de_las_opciones=["3586124", "3856124"])
    assert "entre las lecturas enteras" not in dividida.nota
