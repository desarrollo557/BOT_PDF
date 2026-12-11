"""El lector cifra a cifra: la tinta del dato partida en trazos, sin raya ni lo impreso (2026-12-11).

Qué fija:

* ``separar_los_trazos`` parte la tinta por los huecos, borra la raya y
  descarta lo que es sólo raya;
* ``zonas_de_la_tinta`` da la zona en la raya y la montada sobre ella, sin el
  renglón de encima ni la ciudad escrita tras «Expedida en»;
* ``lectura_cifra_a_cifra`` junta las cifras de cada trazo y descarta la
  lectura si algún trazo no contestó bien.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from resolutions.adapters.trazos_de_la_cifra import separar_los_trazos
from resolutions.domain.diligencia_en_el_papel import (
    decidir_la_cifra,
    lectura_cifra_a_cifra,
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


def test_la_lectura_cifra_a_cifra_es_otra_clase_de_lector():
    respuestas = ['{"cifras": ["1", "2"], "cuantas": 2}', '{"cifras": [], "cuantas": 0}', '{"cifras": ["3"], "cuantas": 1}']
    assert lectura_cifra_a_cifra(respuestas) == "123"
    assert lectura_cifra_a_cifra(['{"cifras": ["1"], "cuantas": 2}']) == ""
    # Con el OCR, confirma: dos clases de lector distintas (cifras inventadas).
    decidida = decidir_la_cifra("la cédula", "4512378", None, cifra_a_cifra="4512378")
    assert decidida.valor == "4512378" and decidida.confirmado
