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

from resolutions.application.acta_consejo import InventariarActa, _Lectura
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa
from resolutions.domain.diligencia_en_el_papel import (
    PEDIDO_DEL_RENGLON_DEL_CARGO,
    DatosDeLaDiligencia,
    cargo_por_el_renglon,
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


class TestLaTerceraMiradaAlRenglon:
    """Donde el OCR contradice a la IA, se mira sólo el renglón del cargo, ampliado.

    Medido con la IA de verdad (2026-12-11): ampliado, el renglón de la 61 dice
    «Interno en Neuropsiquiatría» -- la materia, inventada --, y en otras sigue
    «Profesor» o cambia «Interno» por «Externo». Vale sólo lo que el OCR respalda.
    """

    def test_lo_que_el_ocr_respalda_queda_sin_la_materia_inventada(self):
        assert cargo_por_el_renglon("Interno en Neuropsiquiatría", "INTESTINIO", "PROFESOR") == "INTERNO"
        assert cargo_por_el_renglon("Interno por concurso", "ANTENNO", "PROFESOR") == "INTERNO"

    def test_lo_que_el_ocr_no_respalda_no_vale(self):
        # «Externo» donde el OCR lee «ANTENNO» (0,57): la IA cambió una palabra por otra.
        assert cargo_por_el_renglon("Externo por concurso", "ANTENNO", "PROFESOR") is None
        assert cargo_por_el_renglon("Profesor por concurso", "FRATERNO", "PROFESOR") is None
        assert cargo_por_el_renglon("?", "ANTENNO", "PROFESOR") is None
        assert cargo_por_el_renglon(None, "ANTENNO", "PROFESOR") is None

    def test_la_61_con_su_renglon_sale_interno_y_a_revision(self):
        hecho = comprobar_la_diligencia(
            _leido(),
            _visto("Profesor en Propiedad"),
            [_hoja("Intestinio en Prophiedad")],
            segunda=_visto("Profesor en Propiedad"),
            renglon=_visto("Interno en Neuropsiquiatría"),
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE INTERNO"
        assert "el cargo" not in hecho.confirmados
        assert any("queda «INTERNO»" in d for d in hecho.dudas)

    def test_si_el_renglon_dice_lo_mismo_sigue_sin_cargo(self):
        hecho = comprobar_la_diligencia(
            _leido(),
            _visto("Profesor"),
            [_hoja("Fraterno por concurso")],
            segunda=_visto("Profesor"),
            renglon=_visto("Profesor por concurso"),
        )
        assert hecho.datos.titulo == "DILIGENCIA DE POSESION"
        assert any("mirado sólo el renglón" in d for d in hecho.dudas)

    def test_la_disputa_se_anuncia_para_mirar_el_renglon(self):
        hecho = comprobar_la_diligencia(
            _leido(), _visto("Profesor"), [_hoja("Antenno por concurso")], segunda=_visto("Profesor")
        )
        assert hecho.cargo_en_disputa == "ANTENNO"
        sin = comprobar_la_diligencia(_leido(), _visto("Interno"), [_hoja("Interno por concurso")])
        assert sin.cargo_en_disputa is None


class _IAQueMira:
    """La IA falsa: al renglón del cargo contesta una cosa y a la hoja, otra."""

    def __init__(self, hoja: str, renglon: str):
        self.hoja, self.renglon = hoja, renglon
        self.pedidos: list[str] = []

    def resumir(self, texto, imagen=None):
        self.pedidos.append(texto)
        return self.renglon if texto == PEDIDO_DEL_RENGLON_DEL_CARGO else self.hoja


class _Hoja:
    page_count = 1

    def render(self, pagina, franja, dpi, formato="png"):
        return b"jpeg"


def _respuesta(cargo: str) -> str:
    return json.dumps({"numero": "61", "dia": "16", "mes": "Junio", "anio": "1947", "nombre": "Hugo Pardo Ruiz",
                       "cargo": cargo, "nombrado_en": "", "cedula": "1234567", "en_blanco": False})


def _lectura(renglon_del_ocr: str) -> _Lectura:
    return _Lectura(
        tramo=TramoDeActa(1, 1),
        acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="DILIGENCIA DE POSESION", nombre="HUGO PARDO RUIZ", numero="61"),
        foliadas=[1],
        textos=[(_hoja(renglon_del_ocr), 1.0)],
    )


class TestElPasoDelInventario:
    def test_solo_la_hoja_en_disputa_se_mira_otra_vez(self):
        ia = _IAQueMira(_respuesta("Profesor en Propiedad"), _respuesta("Interno en Neuropsiquiatría"))
        lectura = _lectura("Intestinio en Prophiedad")
        InventariarActa(lector_del_papel=ia)._comprobar_con_el_papel(_Hoja(), [lectura])
        assert ia.pedidos.count(PEDIDO_DEL_RENGLON_DEL_CARGO) == 1
        assert lectura.acta.titulo == "POSESION DEL CARGO DE INTERNO"
        assert any("queda «INTERNO»" in d for d in lectura.acta.dudas)

    def test_sin_disputa_no_se_gasta_la_tercera(self):
        ia = _IAQueMira(_respuesta("Interno"), _respuesta("Interno"))
        lectura = _lectura("Interno por concurso")
        InventariarActa(lector_del_papel=ia)._comprobar_con_el_papel(_Hoja(), [lectura])
        assert PEDIDO_DEL_RENGLON_DEL_CARGO not in ia.pedidos
        assert lectura.acta.titulo == "POSESION DEL CARGO DE INTERNO"

    def test_si_la_tercera_no_contesta_sigue_sin_cargo(self):
        ia = _IAQueMira(_respuesta("Profesor"), "")
        lectura = _lectura("Antenno por concurso")
        InventariarActa(lector_del_papel=ia)._comprobar_con_el_papel(_Hoja(), [lectura])
        assert lectura.acta.titulo == "DILIGENCIA DE POSESION"
