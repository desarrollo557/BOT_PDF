"""El lector de manuscritos (2026-11-30).

El operador, sobre la carpeta «13. ACTA 15 FACULTAD MEDICINA 3270-3276» (ocho de
sus once libros escritos a mano): «necesito que el agente de leer manuscritos
sea muy minucioso… que quede lo más perfecto posible la habilidad de leer
manuscritos, de cualquier tipo de documento».

Lo primero que se fija aquí es la fuga de antes de leer: Tesseract saca basura
de sobra de una hoja escrita a mano y la cascada la tomaba por lectura, así que
nunca se le preguntaba al lector de pago. Los textos tienen la forma de lo que
Tesseract y la capa del escáner dieron en esas hojas; ninguno es de una persona.
"""

from __future__ import annotations

from resolutions.adapters.ocr_cascada import OcrEnCascada
from resolutions.application.ports import OcrResult
from resolutions.domain.lectura_de_manuscritos import (
    es_capa_de_manuscrito,
    es_lectura_de_manuscrito,
    parte_con_forma_de_palabra,
)

#: Lo que Tesseract leyó de una resolución manuscrita de 1939 (confianza 0,4).
BASURA_DE_TESSERACT = "m mmm I mF- >;r -1 A ’e¡’:^¿^-K i 'P' 5^ •,* M ■,Sí 'w- \\ • 4 ^ te ^ fT- y6* />i Ot^ i*^¿ a^yt.,^£^ J^^!¿C<Í"
#: Lo que leyó de una hoja impresa (confianza 0,9).
IMPRESO = (
    "En la ciudad de Cartagena a los quince días del mes de abril de 2005, se llevo a cabo la graduación "
    "colectiva en ceremonia pública por solicitud del Decano de la Facultad de Ciencias e Ingeniería"
)


class MotorFalso:
    def __init__(self, texto: str, confianza: float = 0.0) -> None:
        self.texto, self.confianza, self.llamadas = texto, confianza, 0

    def read(self, image_png: bytes) -> OcrResult:
        self.llamadas += 1
        return OcrResult(text=self.texto, mean_confidence=self.confianza)


class TestLaBasuraDeLaLetraAMano:
    def test_la_forma_de_las_palabras(self):
        assert parte_con_forma_de_palabra(IMPRESO) > 0.8
        assert parte_con_forma_de_palabra(BASURA_DE_TESSERACT) < 0.3
        assert parte_con_forma_de_palabra("") == 0.0

    def test_la_lectura_de_tesseract_de_una_hoja_manuscrita(self):
        assert es_lectura_de_manuscrito(BASURA_DE_TESSERACT, 0.4)
        assert not es_lectura_de_manuscrito(IMPRESO, 0.9)

    def test_el_sello_a_medio_leer_de_una_hoja_impresa_no_es_manuscrito(self):
        # La confianza baja por el sello, pero las palabras siguen siendo palabras.
        assert not es_lectura_de_manuscrito(IMPRESO, 0.55)

    def test_una_lectura_corta_solo_por_su_confianza(self):
        assert es_lectura_de_manuscrito("y6* Ot^ fT-", 0.4)
        assert not es_lectura_de_manuscrito("RESOLUCION NUMERO 00412", 0.0)
        assert not es_lectura_de_manuscrito("RESOLUCION NUMERO 00412", 0.8)

    def test_la_capa_del_escaner_sin_confianza(self):
        assert es_capa_de_manuscrito(BASURA_DE_TESSERACT)
        assert not es_capa_de_manuscrito(IMPRESO)
        assert not es_capa_de_manuscrito("")


class TestLaCascadaLeConsultaAlLectorDePago:
    def test_la_basura_de_una_hoja_manuscrita_se_escala(self):
        local = MotorFalso(BASURA_DE_TESSERACT, 0.4)
        remoto = MotorFalso("Resolución Nº 341 Por la cual se hacen unos nombramientos")
        assert OcrEnCascada(local, remoto).read(b"hoja").text.startswith("Resolución Nº 341")
        assert remoto.llamadas == 1

    def test_lo_impreso_que_tesseract_leyo_no_se_paga(self):
        local = MotorFalso(IMPRESO, 0.9)
        remoto = MotorFalso("no debería llamarse")
        assert OcrEnCascada(local, remoto).read(b"hoja").text == IMPRESO
        assert remoto.llamadas == 0

    def test_la_basura_no_gana_a_la_lectura_de_pago_por_tener_mas_signos(self):
        local = MotorFalso(BASURA_DE_TESSERACT * 3, 0.4)
        remoto = MotorFalso("Resolución Nº 342")
        assert OcrEnCascada(local, remoto).read(b"hoja").text == "Resolución Nº 342"


def _imagen(ancho: int, alto: int) -> bytes:
    import io

    from PIL import Image

    salida = io.BytesIO()
    Image.new("L", (ancho, alto), 255).save(salida, "PNG")
    return salida.getvalue()


class ChatFalso:
    def __init__(self, respuesta: str = "", falla: bool = False) -> None:
        self.respuesta, self.falla, self.pedidos = respuesta, falla, []

    def resumir(self, texto: str, imagen: bytes | None = None) -> str:
        self.pedidos.append((texto, imagen))
        if self.falla:
            raise RuntimeError("el chat no contestó")
        return self.respuesta


class TestLasTresLecturasDeLaHoja:
    """El OCR acierta los nombres y rompe palabras; la visión al revés; el conciliador mira la imagen."""

    HOJA = _imagen(1200, 1700)
    FRANJA = _imagen(1200, 300)

    def lector(self, ocr: str, visual: str, conciliada: str = "", falla: bool = False):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        self.paleografo = ChatFalso(visual)
        self.conciliador = ChatFalso(conciliada, falla=falla)
        self.ocr = MotorFalso(ocr)
        return LectorDeManuscritos(self.ocr, self.paleografo, self.conciliador)

    def test_la_hoja_entera_se_concilia_mirando_la_imagen(self):
        lector = self.lector(
            "Resolución 9: 5 nombra al Dr. N. Barrenechea", "Resolución Nº 5 nombra al Dr. N. Berrocal",
            "Resolución Nº 5 nombra al Dr. N. Barrenechea",
        )
        assert lector.read(self.HOJA).text == "Resolución Nº 5 nombra al Dr. N. Barrenechea"
        texto, imagen = self.conciliador.pedidos[0]
        assert "Lector A (OCR)" in texto and "Barrenechea" in texto and "Berrocal" in texto
        assert imagen and imagen[:2] == b"\xff\xd8"  # la hoja realzada, en JPEG

    def test_una_franja_o_una_esquina_solo_con_el_ocr(self):
        lector = self.lector("135 70/1", "no debería preguntarse")
        assert lector.read(self.FRANJA).text == "135 70/1"
        assert self.paleografo.pedidos == [] and self.conciliador.pedidos == []

    def test_si_las_dos_lecturas_coinciden_no_se_paga_la_conciliacion(self):
        lector = self.lector("Acta Nº 1. En Cartagena, a los 21 días", "Acta Nº 1 En Cartagena a los 21 días")
        assert lector.read(self.HOJA).text == "Acta Nº 1. En Cartagena, a los 21 días"
        assert self.conciliador.pedidos == []

    def test_si_el_conciliador_falla_queda_el_ocr_y_si_el_ocr_no_leyo_queda_la_vision(self):
        assert self.lector("lo del OCR", "lo de la visión", falla=True).read(self.HOJA).text == "lo del OCR"
        assert self.lector("", "lo de la visión").read(self.HOJA).text == "lo de la visión"
