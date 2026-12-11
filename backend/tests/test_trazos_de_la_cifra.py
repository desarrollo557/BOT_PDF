"""Las lecturas independientes de la cédula: la tira de sus trazos y el OCR de cerca (2026-12-11).

Qué fija:

* ``separar_los_trazos`` parte la tinta por los huecos, borra la raya y
  descarta lo que es sólo raya;
* ``zonas_de_la_tinta`` da la zona en la raya y la montada sobre ella, sin el
  renglón de encima ni la ciudad escrita tras «Expedida en»;
* ``tira_de_los_trazos`` los pone en un renglón, en su orden y con blanco
  entre ellos;
* ``cedula_del_texto_de_cerca`` saca la cédula de lo que el OCR leyó del
  recorte, sin la fecha de arriba ni las cifras sueltas;
* la tira y el OCR de cerca son lecturas de apoyo: se dicen y votan en el
  esfuerzo, pero no confirman ni hacen mayoría;
* la cédula con una cifra menos que las del libro no se confirma si otra
  lectura la trae entera.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from resolutions.adapters.trazos_de_la_cifra import separar_los_trazos, tira_de_los_trazos
from resolutions.domain.diligencia_en_el_papel import (
    cedula_del_texto_de_cerca,
    decidir_la_cifra,
)
from resolutions.domain.etiquetas_del_formato import CEDULA, zonas_de_la_tinta


def test_la_tinta_se_parte_en_sus_trazos_sin_la_raya():
    imagen = Image.new("L", (600, 160), 255)
    lapiz = ImageDraw.Draw(imagen)
    for x in (60, 200, 340):  # tres «cifras» separadas
        lapiz.ellipse((x, 30, x + 60, 120), outline=0, width=8)
    lapiz.line((0, 125, 599, 125), fill=0, width=4)  # la raya impresa
    trazos = separar_los_trazos(imagen)
    assert len(trazos) == 3
    assert all(t.height >= 220 for t in trazos)  # ampliados
    # Sólo raya: nada que leer.
    raya = Image.new("L", (600, 160), 255)
    ImageDraw.Draw(raya).line((0, 125, 599, 125), fill=0, width=4)
    assert separar_los_trazos(raya) == []


def test_las_zonas_de_la_tinta_salen_de_la_geometria_del_formulario():
    trozos = [
        ("de", 343.0, 461.0, 355.0, 473.0),
        ("fecha", 361.0, 461.0, 388.0, 473.0),
        ("Ciudadanía", 286.0, 484.0, 342.0, 496.0),
        ("No", 349.0, 484.0, 365.0, 496.0),
    ]
    banda = (0.48, 0.41, 0.75, 0.455)
    en_la_raya, sobre_la_raya = zonas_de_la_tinta(trozos, 708.0, 1114.0, banda, CEDULA)
    # Bajo el renglón de «de fecha».
    assert en_la_raya[1] > 0.2 and sobre_la_raya[1] == en_la_raya[1]
    # En la raya: tras el «No.» y antes de «Expedida»; montada: sin bajar a lo impreso.
    assert en_la_raya[0] > sobre_la_raya[0] and en_la_raya[2] < sobre_la_raya[2]
    assert sobre_la_raya[3] < en_la_raya[3] == 1.0


def test_la_tira_pone_los_trazos_en_su_orden_con_blanco_entre_ellos():
    negro, gris = Image.new("L", (40, 100), 0), Image.new("L", (40, 100), 128)
    tira = tira_de_los_trazos([negro, gris])
    assert tira is not None
    pixeles = list(tira.resize((tira.width, 1), Image.Resampling.BOX).tobytes())
    negros = [x for x, v in enumerate(pixeles) if v < 100]
    grises = [x for x, v in enumerate(pixeles) if 100 <= v < 200]
    assert negros and grises and max(negros) < min(grises)  # en su orden
    assert any(v > 250 for v in pixeles[max(negros) + 1 : min(grises)])  # blanco entre ellos
    assert tira_de_los_trazos([]) is None


def test_la_cedula_del_ocr_de_cerca_sin_la_fecha_ni_las_cifras_sueltas():
    # Cifras inventadas: la fecha mal leída arriba y restos de la raya.
    assert cedula_del_texto_de_cerca("21.4.2016\nNo. 4512378 | 6 | 9") == "4512378"
    assert cedula_del_texto_de_cerca("No. 4.512.378 de Cartagena") == "4512378"
    assert cedula_del_texto_de_cerca("15 | 13 | 9") == ""
    # Dos números distintos igual de largos: ninguno.
    assert cedula_del_texto_de_cerca("4512378 4512379") == ""
    assert cedula_del_texto_de_cerca(None) == ""


def test_la_tira_y_el_ocr_de_cerca_apoyan_pero_no_confirman():
    # Cifras inventadas. El OCR de cerca repite el error del OCR: juntos no confirman.
    decidida = decidir_la_cifra("la cédula", "4512378", None, ocr_de_cerca="4512378")
    assert decidida.valor is None and not decidida.confirmado
    # La tira y el OCR de cerca, juntos frente a la IA de cerca, no hacen mayoría.
    decidida = decidir_la_cifra(
        "la cédula", None, "8512378", otra="3512378", en_la_tira="8512378", ocr_de_cerca="8512378"
    )
    assert decidida.valor is None
    # Se dicen en la nota, para quien revise, pero lo que sólo ellas leen no va
    # a las opciones del juez.
    solo_de_apoyo = decidir_la_cifra("la cédula", None, None, otra="3512378", en_la_tira="8512378", ocr_de_cerca="8512378")
    assert "la IA en la tira" in solo_de_apoyo.nota and solo_de_apoyo.leidos == ("3512378",)
    forzada = decidir_la_cifra(
        "la cédula", None, "8512378", otra="3512378", en_la_tira="8512378", ocr_de_cerca="8512378", forzar=(5, 11)
    )
    assert forzada.valor == "8512378" and not forzada.confirmado


def test_la_cedula_con_una_cifra_menos_que_las_del_libro_no_se_confirma():
    # Cifras inventadas: el OCR, la IA y la IA de cerca pierden el mismo «0»;
    # la IA en su renglón la trae entera. Tres clases ganan la disputa...
    sin_largo = decidir_la_cifra("la cédula", "451278", "451278", otra="451278", en_su_renglon="4512078")
    assert sin_largo.valor == "451278" and sin_largo.confirmado
    # ...salvo que al número le falte una cifra al largo de las cédulas del libro.
    con_largo = decidir_la_cifra(
        "la cédula", "451278", "451278", otra="451278", en_su_renglon="4512078", largo_del_libro=7
    )
    assert con_largo.valor is None and "le falta una cifra" in con_largo.nota
