"""La hoja escaneada girada se endereza antes de leerla (UPD3859712, 2026-12-03).

El operador: «existirán páginas en horizontal y vertical, allí necesito que el
bot actúe bajo toda esa clase de escenarios». En el libro de actas del Consejo
Directivo 1960-1963 las hojas 11, 12, 34 y 42 entraron acostadas; en 3683 y
3695 hay hojas de cabeza. Aquí, hojas inventadas con texto impreso de lado.
"""

from __future__ import annotations

import io

import pymupdf
import pytest
from PIL import Image, ImageChops, ImageStat

from resolutions.adapters.orientacion_de_la_hoja import orientacion_de
from resolutions.adapters.pymupdf_source import PyMuPDFPageSource, _banda_sin_girar
from resolutions.application.ports import Band

_TEXTO = (
    "En la ciudad de Cartagena se reunio el Consejo Directivo de la Facultad con el fin de estudiar "
    "las solicitudes presentadas por los alumnos y profesores sobre los examenes de grado y la nota "
    "final aprobada por unanimidad despues de leida el acta anterior que fue firmada por el Presidente"
)
_PALABRAS = _TEXTO.split()


def _renglon(i: int) -> str:
    """Un renglón distinto en cada línea, como en un acta: las letras no caen en columna."""
    desde = (7 * i) % len(_PALABRAS)
    return " ".join((_PALABRAS * 2)[desde : desde + 9 + i % 4])


def _hoja(giro_del_texto: int) -> pymupdf.Document:
    """Una hoja con 30 renglones escritos girados ``giro_del_texto`` grados, como un escaneo de lado o de cabeza."""
    documento = pymupdf.open()
    acostada = giro_del_texto in (90, 270)
    ancho, alto = (842, 595) if acostada else (595, 842)
    pagina = documento.new_page(width=ancho, height=alto)
    for i in range(30):
        paso = 22 * i + 60
        if giro_del_texto == 0:
            punto = (50, paso)
        elif giro_del_texto == 180:
            punto = (ancho - 50, alto - paso)
        elif giro_del_texto == 90:
            punto = (paso, alto - 40)
        else:
            punto = (ancho - paso, 40)
        pagina.insert_text(punto, _renglon(i), fontsize=12, rotate=giro_del_texto)
    return documento


def _imagen(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("L")


class TestElDetector:
    def test_la_derecha_no_se_gira(self):
        orientacion = orientacion_de(_hoja(0)[0])
        assert orientacion.giro == 0 and not orientacion.acostada

    @pytest.mark.parametrize("giro_del_texto", [90, 270])
    def test_la_acostada_da_un_cuarto_de_vuelta(self, giro_del_texto):
        orientacion = orientacion_de(_hoja(giro_del_texto)[0])
        assert orientacion.acostada and orientacion.seguro
        # El texto escrito con rotate=θ se endereza girando la página θ.
        assert orientacion.giro == giro_del_texto

    def test_la_de_cabeza_da_media_vuelta(self):
        assert orientacion_de(_hoja(180)[0]).giro == 180

    def test_la_hoja_en_blanco_no_se_gira(self):
        documento = pymupdf.open()
        documento.new_page(width=842, height=595)
        orientacion = orientacion_de(documento[0])
        assert orientacion.giro == 0 and not orientacion.seguro

    def test_una_franja_negra_del_escaner_no_acuesta_la_hoja(self):
        """UPD3859700 págs. 50 y 90: derechas, con el canto negro a un lado."""
        documento = _hoja(0)
        pagina = documento[0]
        pagina.draw_rect(pymupdf.Rect(520, 0, 560, 842), color=(0, 0, 0), fill=(0, 0, 0))
        pagina.draw_rect(pymupdf.Rect(60, 760, 300, 842), color=(0, 0, 0), fill=(0, 0, 0))
        assert orientacion_de(pagina).giro == 0


class TestLaFuenteEnderezada:
    @pytest.fixture
    def acostada(self, tmp_path):
        ruta = tmp_path / "acostada.pdf"
        documento = _hoja(270)
        documento.save(ruta)
        fuente = PyMuPDFPageSource(ruta)
        yield fuente
        fuente.close()

    def test_orienta_las_hojas_y_la_imagen_sale_derecha(self, acostada, tmp_path):
        assert acostada.orientar_las_hojas() == {1: 270}
        assert acostada.giro_de(1) == 270
        # Lo que va al OCR y a la IA sale vertical y, medido otra vez, derecho.
        imagen = _imagen(acostada.render(1, dpi=72))
        assert imagen.height > imagen.width
        derecha = pymupdf.open()
        derecha.new_page(width=imagen.width, height=imagen.height).insert_image(
            derecha[0].rect, stream=acostada.render(1, dpi=72)
        )
        assert orientacion_de(derecha[0]).giro == 0
        assert acostada.size_of(1) == (595, 842)
        # Ni el JPEG crudo del escáner -- acostado -- ni la capa de texto de lado.
        assert acostada.imagen_escaneada(1) is None
        assert acostada.boxes_of(1) == []

    @pytest.mark.parametrize("giro", [90, 180, 270])
    def test_la_franja_es_la_misma_zona_de_la_hoja_derecha(self, acostada, giro):
        acostada.enderezar(1, giro)
        entera = _imagen(acostada.render(1, dpi=72))
        banda = Band(0.1, 0.05, 0.6, 0.3)
        franja = _imagen(acostada.render(1, band=banda, dpi=72))
        ancho, alto = entera.size

        def contra(x0: float, y0: float, x1: float, y1: float) -> float:
            # Reducidas a un sexto: un píxel corrido en el texto no cuenta, otra zona sí.
            recorte = entera.crop((round(x0 * ancho), round(y0 * alto), round(x1 * ancho), round(y1 * alto)))
            chica = (max(1, franja.width // 6), max(1, franja.height // 6))
            return ImageStat.Stat(ImageChops.difference(recorte.resize(chica), franja.resize(chica))).mean[0]

        assert contra(0.1, 0.05, 0.6, 0.3) < 6
        assert contra(0.1, 0.05, 0.6, 0.3) * 3 < contra(0.4, 0.55, 0.9, 0.8)

    def test_enderezar_con_cero_lo_deja_como_vino(self, acostada):
        acostada.enderezar(1, 270)
        acostada.enderezar(1, 0)
        assert acostada.giro_de(1) == 0
        with pytest.raises(ValueError):
            acostada.enderezar(1, 45)


def test_la_banda_sin_girar_deshace_el_giro_de_mupdf():
    """La franja de arriba de la hoja enderezada con 270 es el borde derecho de la escaneada."""
    arriba = Band(0.0, 0.0, 1.0, 0.1)
    assert _banda_sin_girar(arriba, 270) == Band(0.9, 0.0, 1.0, 1.0)
    assert _banda_sin_girar(arriba, 90) == Band(0.0, 0.0, 0.1, 1.0)
    assert _banda_sin_girar(arriba, 180) == Band(0.0, 0.9, 1.0, 1.0)
    assert _banda_sin_girar(arriba, 0) == arriba


def test_el_pdf_dividido_lleva_la_hoja_derecha(tmp_path):
    """La página copiada con su giro se ve como la leyó el bot, y la imagen escaneada no se toca."""
    from resolutions.adapters.pymupdf_assembler import _enderezar

    ruta = tmp_path / "libro.pdf"
    libro = _hoja(0)
    libro.insert_pdf(_hoja(270))
    libro.save(ruta)
    fuente = PyMuPDFPageSource(ruta)
    try:
        assert fuente.orientar_las_hojas() == {2: 270}
        leida = _imagen(fuente.render(2, dpi=72))
        salida = pymupdf.open()
        salida.insert_pdf(pymupdf.open(ruta))
        _enderezar(salida, [1, 2], fuente.giros)
        assert [pagina.rotation for pagina in salida] == [0, 270]
        vista = salida[1].get_pixmap(colorspace=pymupdf.csGRAY)
        entregada = Image.frombytes("L", (vista.width, vista.height), vista.samples)
        assert entregada.size == leida.size
        assert ImageStat.Stat(ImageChops.difference(entregada, leida)).mean[0] < 2
    finally:
        fuente.close()
