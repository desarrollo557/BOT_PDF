"""El cargo que la IA lee y el OCR, en el mismo renglón, contradice (2026-12-11).

En el libro de posesiones de 1947-1951 (UPD3859677), la diligencia No. 61 dice a
mano «Interno en Propiedad». Las dos miradas de la IA leyeron «Profesor en
Propiedad» y el OCR, en ese renglón, «Intestinio en Prophiedad». Como las dos
miradas coincidían, «PROFESOR» se dio por confirmado sin nota. En el papel, la
IA lee «Profesor» donde la mano escribe «Interno» o «Externo» en las 401, 405,
418 y 25.

La IA mirando dos veces no basta si el OCR, otra clase de lector, lee en el
renglón del cargo una palabra que no se le parece. El cargo no se inventa: el
nombre va sin cargo y la fila a Revisión. Reparar la palabra del OCR contra la
lista de oficios tampoco vale: «INTESTINIO» se parece más a «INTERINO», que
también es falso. Nombres inventados.
"""

from __future__ import annotations

import json
from datetime import date

from resolutions.domain.diligencia_en_el_papel import (
    DatosDeLaDiligencia,
    comprobar_la_diligencia,
    leer_lo_visto,
    renglon_del_cargo,
)


def _visto(cargo: str):
    return leer_lo_visto(
        json.dumps(
            {
                "numero": "61",
                "dia": "16",
                "mes": "Junio",
                "anio": "1947",
                "nombre": "Hugo Pardo Ruiz",
                "cargo": cargo,
                "nombrado_en": "propiedad por concurso",
                "cedula": "1234567",
                "en_blanco": False,
            }
        )
    )


def _leido(titulo: str = "DILIGENCIA DE POSESION") -> DatosDeLaDiligencia:
    return DatosDeLaDiligencia(titulo, "HUGO PARDO RUIZ", "61", date(1947, 6, 16), "1234567")


def _hoja(renglon: str) -> str:
    """El texto del OCR de un formulario, con lo escrito a mano en el renglón del cargo."""
    return (
        "En la ciudad de Cartagena compareció ante el Despacho de la Secretaría de la Facultad de\n"
        "Medicina el Señor\nHugo Pardo Ruiz. con el objeto de tomar posesión del cargo de\n"
        f"{renglon} con sueldo mensual de $ 40 00 para\nque fué nombrado en Por. Concurso.\n"
        "por Resolución No. 49. de fecha mayo - 27. de\n1.947. Cédula de Ciudadanía No. 1234567."
    )


class TestElRenglonDelCargo:
    def test_lo_escrito_entre_cargo_de_y_con_sueldo(self):
        assert renglon_del_cargo(_hoja("Intestinio en Prophiedad")) == "INTESTINIO"

    def test_sin_como_fue_nombrado(self):
        assert renglon_del_cargo(_hoja("Antenno por concurso")) == "ANTENNO"
        assert renglon_del_cargo(_hoja("Botanico pro concurso,")) == "BOTANICO"
        assert renglon_del_cargo(_hoja("Practicante Interno en Interinidad")) == "PRACTICANTE INTERNO"

    def test_el_acta_a_mano_corta_en_el_reemplazo(self):
        texto = "el Sr. Hugo Pardo R. con el fin de tomar posesión del cargo de Practicante Externo en reemplazo del Sr. Luis Mora"
        assert renglon_del_cargo(texto) == "PRACTICANTE EXTERNO"

    def test_sin_renglon_o_en_blanco(self):
        assert renglon_del_cargo("Resolución No. 8 por la cual se nombra") is None
        assert renglon_del_cargo(_hoja("")) is None


class TestLaIANoConfirmaSolaLoQueElOCRContradice:
    def test_la_61_sale_sin_cargo_y_a_revision(self):
        # Las dos miradas «Profesor en Propiedad»; el OCR «Intestinio en Prophiedad».
        hecho = comprobar_la_diligencia(
            _leido(),
            _visto("Profesor en Propiedad"),
            [_hoja("Intestinio en Prophiedad")],
            segunda=_visto("Profesor en Propiedad"),
        )
        assert hecho.datos.titulo == "DILIGENCIA DE POSESION"
        assert "el cargo" not in hecho.confirmados
        assert any("PROFESOR" in d and "INTESTINIO" in d for d in hecho.dudas)

    def test_lo_ya_extraido_tampoco_queda_si_el_renglon_lo_contradice(self):
        hecho = comprobar_la_diligencia(
            _leido("POSESION DEL CARGO DE PROFESOR"),
            _visto("Profesor"),
            [_hoja("Antenno por concurso")],
            segunda=_visto("Profesor"),
        )
        assert hecho.datos.titulo == "DILIGENCIA DE POSESION"
        assert any("ANTENNO" in d for d in hecho.dudas)

    def test_otra_lectura_del_ocr_que_se_parece_quita_la_disputa(self):
        # Una lectura deformada y otra que dice el cargo: no hay disputa.
        hecho = comprobar_la_diligencia(
            _leido(),
            _visto("Interno"),
            [_hoja("Antemor por concurso"), _hoja("Antena por concurso")],
            segunda=_visto("Interno"),
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE INTERNO"
        assert "el cargo" in hecho.confirmados

    def test_la_palabra_que_acaba_igual_no_disputa(self):
        # «Externo» a mano: el OCR lee «Eslano» y la IA acierta.
        hecho = comprobar_la_diligencia(
            _leido(), _visto("Externo"), [_hoja("Eslano, por concurso -")], segunda=_visto("Externo")
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE EXTERNO"
        # Y la que acaba igual pero no se parece en nada no basta: «Elvino» no es «Profesor».
        otra = comprobar_la_diligencia(
            _leido(), _visto("Profesor"), [_hoja("Elvino; por concurso.")], segunda=_visto("Profesor")
        )
        assert otra.datos.titulo == "DILIGENCIA DE POSESION"

    def test_el_ocr_que_lee_el_cargo_deformado_lo_respalda(self):
        hecho = comprobar_la_diligencia(
            _leido(), _visto("Practicante Externo"), [_hoja("Fracturale Externo.")], segunda=_visto("Practicante Externo")
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE EXTERNO"
        assert not any("el cargo" in d for d in hecho.dudas)

    def test_sin_texto_del_ocr_no_hay_disputa(self):
        hecho = comprobar_la_diligencia(_leido(), _visto("Profesor"), [], segunda=_visto("Profesor"))
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PROFESOR"
        assert "el cargo" in hecho.confirmados

    def test_el_renglon_en_blanco_no_disputa(self):
        hecho = comprobar_la_diligencia(_leido(), _visto("Profesor"), [_hoja("")], segunda=_visto("Profesor"))
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PROFESOR"

    def test_lo_que_dice_el_ocr_tal_cual_queda(self):
        hecho = comprobar_la_diligencia(
            _leido(), _visto("Interno"), [_hoja("Interno por concurso")], segunda=_visto("Interno")
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE INTERNO"
        assert "el cargo" in hecho.confirmados
