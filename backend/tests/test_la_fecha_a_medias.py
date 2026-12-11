"""La fecha del papel con el día y el año leídos y el mes no (2026-12-10, nombres inventados).

UPD3859688 hoja 27, el examen final de grado de 1958 con la fecha a mano: el OCR
de pago leyó «a los veintitrés (23) días del mes de 16 de 1958» -- «Abril» -- y
la IA copió «FECHA: 23-16-1958». La fila salió en N/A con «no está en el papel»:
estaba, menos el mes, y nadie miró el renglón ampliado porque el libro, impreso
y llenado a mano, no es de los manuscritos.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from test_acta_consejo import Fuente

from resolutions.application.acta_consejo import (
    DPI_DEL_RENGLON_DEL_NOMBRE,
    GRADO,
    RENGLONES_DE_LA_FECHA,
    InventariarActa,
)
from resolutions.application.lo_hallado_al_fuid import que_no_falte_nada
from resolutions.application.ports import OcrResult
from resolutions.domain.acta_grado import (
    FechaAMedias,
    _la_hoja_dice_la_fecha,
    fecha_a_medias,
    fecha_de_grado,
)

HOJA = (
    "REPUBLICA DE COLOMBIA - UNIVERSIDAD DE CARTAGENA\n"
    "Facultad de Medicina y Ciencias Naturales\n"
    "En la ciudad de Cartagena, a los veintitres (23) dias del mes de 16 de 1958 se constituyo en el Paraninfo "
    "de la Universidad de Cartagena, el Consejo Examinador integrado por los Profesores Dres. Pedro Gil, quien "
    "la preside, con el fin de practicar el examen final de Grado del Alumno Tomas Lara Pino. Presidio el acto "
    "el senor Decano, y estuvieron presentes el senor Presidente de Tesis, declarada abierta la Sesion. "
    "Los Profesores en su orden examinaron al alumno en la mencionada Tesis. Concluido el examen el Consejo "
    "Examinador se declaro en sesion secreta. Se le confirio el titulo de Doctor en Medicina y Cirugia."
)
RENGLON = b"RENGLON-DE-LA-FECHA"


class _Hoja(Fuente):
    """La hoja, y su renglón de la fecha ampliado como una imagen que el relector reconoce."""

    def render(self, numero, band=None, dpi=200, **_):
        if band == RENGLONES_DE_LA_FECHA[0][0] and dpi == DPI_DEL_RENGLON_DEL_NOMBRE:
            return RENGLON
        return super().render(numero, band, dpi)


class _Pago:
    """El OCR de pago: a página entera lee «16» en el mes; el renglón ampliado, lo que se le diga."""

    def __init__(self, renglon: str):
        self.renglon = renglon
        self.renglones = 0

    def read(self, imagen):
        if imagen == RENGLON:
            self.renglones += 1
            return OcrResult(text=self.renglon)
        return OcrResult(text=HOJA)


class _Ocr:
    def read(self, imagen):
        return OcrResult(text=HOJA)


def _inventariar(pago):
    return InventariarActa(ocr=_Ocr(), perfil=GRADO, relector_de_pago=pago).execute(
        _Hoja([HOJA], foliadas=[1]), document_name="UPD0000003 ACTAS DE GRADO 1958-1961.pdf"
    )


class TestLaFechaAMedias:
    def test_el_mes_ilegible_de_la_frase_y_de_la_ia(self):
        assert fecha_a_medias("a los veintitres (23) dias del mes de 16 de 1958") == FechaAMedias(23, 1958, "16")
        assert fecha_a_medias("NUMERO: NINGUNO | FECHA: 23-16-1958 | TITULO: DOCTOR") == FechaAMedias(23, 1958, "16")

    def test_la_fecha_entera_no_esta_a_medias(self):
        assert fecha_a_medias("a los veintitres (23) dias del mes de Abril de 1958") is None
        assert fecha_a_medias("FECHA: 23-04-1958") is None
        assert fecha_a_medias("sin ninguna fecha") is None


class TestElRenglonAmpliado:
    def test_el_mes_se_lee_en_el_renglon_y_el_dia_y_el_anio_lo_confirman(self):
        pago = _Pago("En la ciudad de Cartagena, a los veintitres (23) dias del mes de Abril de 1958")
        (fila,) = _inventariar(pago).filas
        assert pago.renglones >= 1
        assert fila.fecha == "23-04-1958"
        assert "el mes se leyó en los renglones ampliados" in fila.observaciones

    def test_la_relectura_que_no_casa_con_el_dia_y_el_anio_no_se_toma(self):
        pago = _Pago("a los diez (10) dias del mes de Mayo de 1960")
        (fila,) = _inventariar(pago).filas
        assert fila.fecha == "N/A"
        assert "no casa con el día 23 y el año 1958" in fila.observaciones


class TestNoEsQueNoEste:
    def _lectura(self, *textos):
        return SimpleNamespace(
            tramo=SimpleNamespace(ceremonia=False, desde=27),
            acta=SimpleNamespace(fecha=None, titulo="DOCTOR EN MEDICINA Y CIRUGIA"),
            textos=[(texto, 1.0) for texto in textos],
            razonado=[],
            fecha_parcial=None,
        )

    def test_la_fila_dice_lo_que_se_leyo_y_no_que_no_esta(self):
        lectura = self._lectura(HOJA, "NUMERO: NINGUNO | FECHA: 23-16-1958 | TITULO: DOCTOR")
        hallado = que_no_falte_nada([lectura])
        (razon,) = lectura.razonado
        assert "no está en el papel" not in razon
        assert "el día 23 y el año 1958, pero no el mes (se leyó «16»)" in razon
        assert [(d.campo, d.valor) for d in hallado.en_duda] == [("fecha", "23-?-1958")]

    def test_sin_frase_de_fecha_sigue_diciendo_que_no_esta(self):
        lectura = self._lectura("una hoja sin fecha", "otra lectura sin fecha")
        que_no_falte_nada([lectura])
        assert "no está en el papel" in lectura.razonado[0]


class TestElAnioPartido:
    """UPD3859688 pág. 182 (2026-12-11): «de 19 60», el siglo impreso y las dos cifras a mano."""

    PARTIDO = "a los verinti tres (23) días del mes de Diciembre\n\nde 19 60 se constituyó en el Paraninfo"

    def test_la_regla_lee_el_anio_partido(self):
        assert fecha_de_grado(self.PARTIDO) == date(1960, 12, 23)

    def test_la_ia_que_lo_leyo_se_confirma_con_el_texto(self):
        assert _la_hoja_dice_la_fecha(date(1960, 12, 23), self.PARTIDO)

    def test_el_19_suelto_no_es_un_anio(self):
        assert fecha_de_grado("a los veinte (20) días del mes de Mayo de 19 de") is None
