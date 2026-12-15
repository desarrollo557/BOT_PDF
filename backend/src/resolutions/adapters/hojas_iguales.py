"""Si dos páginas del PDF son la misma hoja escaneada dos veces: la tinta de una cae sobre la de la otra.

La carpeta 13 de Medicina (2026-12-15) traía resoluciones escaneadas dos veces:
«RESOLUCION 360-1950» con el folio 280 en las dos copias (UPD3859690), la
009-1967 con el folio 42 (UPD3859704). Al PDF repetido le corresponde «- COPIA»
(``application.resolution_fuid.nombres_sin_repetir``), pero dos resoluciones
distintas con el mismo número -- la anulada y su copia en limpio, dos órganos
con su propia serie -- tienen la misma plantilla, la misma letra y la misma
diagramación, y una diferencia media de grises no las separa (10,6 en una
copia, 8,0 en dos hojas distintas).

Lo que sí las separa es el trazo: se saca la tinta (lo más oscuro que el fondo
de su vecindario), se recorta a lo escrito, se lleva a una rejilla común y se
mide qué parte de la tinta de cada una cae sobre la tinta, apenas engrosada, de
la otra, probando corrimientos de unos píxeles. Sobre los 45 números repetidos
de la carpeta 13: las tres copias dan 0,87, 0,95 y 0,96; la hoja distinta más
parecida, la anulada 015-1964 reescrita casi igual, 0,75. El umbral va en medio.

Sólo con Pillow, que ya es dependencia: numpy no está en la imagen.
"""

from __future__ import annotations

import logging
from io import BytesIO

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

logger = logging.getLogger(__name__)

#: Desde cuánta tinta compartida dos hojas son la misma escaneada dos veces.
TINTA_COMPARTIDA_DE_UNA_COPIA = 0.82
#: A cuánto se rasteriza: la letra se distingue sin pagar la hoja entera.
DPI_DE_LA_COMPARACION = 72
#: La rejilla común, en la proporción de una hoja de libro.
ANCHO, ALTO = 200, 270
#: Cuántos píxeles de la rejilla se corre una sobre otra: el escáner no encuadra igual dos veces.
CORRIMIENTO = 4


def tinta_de(imagen: bytes) -> Image.Image:
    """La tinta de la hoja, recortada a lo escrito y en la rejilla común: blanco donde hay trazo."""
    hoja = ImageOps.autocontrast(Image.open(BytesIO(imagen)).convert("L"), cutoff=1)
    fondo = hoja.filter(ImageFilter.MedianFilter(15))
    tinta = ImageChops.subtract(fondo, hoja).point(lambda v: 255 if v > 40 else 0)
    if caja := tinta.filter(ImageFilter.MaxFilter(5)).getbbox():
        tinta = tinta.crop(caja)
    return tinta.resize((ANCHO, ALTO), Image.BILINEAR).point(lambda v: 255 if v > 60 else 0)


def _suma(imagen: Image.Image) -> float:
    return ImageStat.Stat(imagen).sum[0] / 255


def tinta_compartida(una: Image.Image, otra: Image.Image, corrimiento: int = CORRIMIENTO) -> float:
    """Qué parte de la tinta de cada hoja cae sobre la de la otra, la menor de las dos, en el mejor corrimiento."""
    gruesa = una.filter(ImageFilter.MaxFilter(3))
    en_una = max(_suma(una), 1.0)
    mejor = 0.0
    for dx in range(-corrimiento, corrimiento + 1):
        for dy in range(-corrimiento, corrimiento + 1):
            corrida = ImageChops.offset(otra, dx, dy)
            sobre_una = _suma(ImageChops.multiply(corrida, gruesa)) / max(_suma(corrida), 1.0)
            sobre_otra = _suma(ImageChops.multiply(una, corrida.filter(ImageFilter.MaxFilter(3)))) / en_una
            mejor = max(mejor, min(sobre_una, sobre_otra))
    return mejor


class ComparadorDeHojas:
    """Compara páginas de la fuente ya abierta del PDF de origen (``PageSource``); no la cierra.

    Cada página se rasteriza una sola vez. Una hoja que no se deja rasterizar
    no es la copia de nadie: se dice y se sigue, como sin el comparador.
    """

    def __init__(self, fuente, nombre: str | None = None, umbral: float = TINTA_COMPARTIDA_DE_UNA_COPIA) -> None:
        self._fuente = fuente
        self._nombre = nombre
        self._umbral = umbral
        self._tintas: dict[int, Image.Image | None] = {}

    def _tinta(self, pagina: int) -> Image.Image | None:
        if pagina not in self._tintas:
            try:
                self._tintas[pagina] = tinta_de(self._fuente.render(pagina, None, DPI_DE_LA_COMPARACION))
            except Exception:  # noqa: BLE001 - la hoja se queda sin comparar
                logger.warning("%s: no se pudo rasterizar la página %s para compararla", self._nombre or "documento", pagina)
                self._tintas[pagina] = None
        return self._tintas[pagina]

    def misma_hoja(self, una: int, otra: int) -> bool:
        """Si las páginas ``una`` y ``otra`` son la misma hoja escaneada dos veces."""
        a, b = self._tinta(una), self._tinta(otra)
        if a is None or b is None:
            return False
        return tinta_compartida(a, b) >= self._umbral
