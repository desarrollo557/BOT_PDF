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
