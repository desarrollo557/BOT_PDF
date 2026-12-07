"""El número de acta escrito a mano en la esquina de cada hoja, mirado por la IA con visión (2026-12-03).

El operador, con UPD3859700 delante: «en la parte izquierda derecha están unos
números, analízalo». Son el número de acta del libro, a tinta, con el signo # y
una raya larga que lo subraya («#53»): uno por acta, en su primera hoja.

**Por qué el chat y no el OCR de pago.** El OCR de Mistral, que lee el folio de
la esquina estrecha (``esquinas_del_folio``), no lee esta marca: con el
membrete al lado devuelve la esquina entera como una imagen («![img-0.jpeg]»),
y recortada sin membrete no ve el «#» y se queda repitiendo lo impreso. El chat
con visión sí la ve si se le dice qué buscar.

**Una hoja por consulta, con su etiqueta.** Seis hojas en un mosaico mezclaban
los renglones: leyó el #43 y el #44 como 58 y 61. Hoja por hoja, con la
etiqueta impresa «P62» a la izquierda, mira primero las dos esquinas y, si ahí
no ve nada, la franja de arriba entera, que trae el número escrito en el centro
(``domain.ficha_de_la_hoja``). El modelo es el mediano: el pequeño no vio
ninguno. Sobre UPD3859700 entero (132 hojas): 179 consultas, unos 242 000
tokens de entrada y 4,6 minutos con cuatro a la vez. Cada consulta queda en la
caché de lecturas: la misma hoja no se paga dos veces.
"""

from __future__ import annotations

import logging
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from ..application.ports import Band
from ..domain.ficha_de_la_hoja import (
    ESQUEMA_DE_LA_ANULADA,
    ESQUEMA_DE_LA_ESQUINA,
    ESQUINA_DERECHA,
    ESQUINA_IZQUIERDA,
    FRANJA_DE_ARRIBA,
    MarcasDeLaEsquina,
    anulada_de_la_respuesta,
    marcas_de_la_respuesta,
)

logger = logging.getLogger(__name__)

#: A cuánto se rasteriza cada esquina: el número mide unos 200 píxeles de alto.
DPI = 200
#: Cuánto blanco separa una esquina de la otra, en píxeles.
_SEPARACION = 60
#: Cuánto ancho lleva la etiqueta de la hoja a la izquierda.
_ANCHO_DE_ETIQUETA = 200
#: Lo que viaja es JPEG: el escaneo tiene grano y la PNG pesa varias veces más.
_CALIDAD_JPEG = 85
#: Cambia la llave de la caché cuando cambia la pregunta: lo que se contestó a otra no vale.
VERSION = "marcas-de-la-esquina-2"


class LectorDeMarcasConVision:
    """Mira las dos esquinas de arriba de una hoja con el chat con visión. Satisface `LectorDeMarcas`.

    Recibe quien pregunta -- ``preguntar(texto, imagenes=, esquema=, version=,
    validar=)``, el de ``MistralResumidor`` -- y no el proveedor: así se prueba con
    un doble y no sabe qué modelo le tocó.
    """

    def __init__(self, chat, dpi: int = DPI) -> None:
        self._chat = chat
        self._dpi = dpi

    def armar(self, source, pagina: int, *, entera: bool = False) -> bytes | None:
        """La parte de arriba de la hoja con su etiqueta «P62», en JPEG; ``None`` si no se recorta.

        Las dos esquinas, una al lado de la otra; con ``entera``, la franja de
        arriba de lado a lado.
        """
        bandas = (FRANJA_DE_ARRIBA,) if entera else (ESQUINA_IZQUIERDA, ESQUINA_DERECHA)
        try:
            partes = [Image.open(BytesIO(source.render(pagina, Band(*banda), self._dpi))).convert("L") for banda in bandas]
        except Exception:  # noqa: BLE001 - la hoja se queda sin mirar, como sin la IA
            logger.warning("no se pudo recortar la parte de arriba de la página %s", pagina)
            return None
        alto = max(parte.height for parte in partes)
        ancho = _ANCHO_DE_ETIQUETA + sum(parte.width for parte in partes) + _SEPARACION * (len(partes) - 1)
        lienzo = Image.new("L", (ancho, alto), 255)
        ImageDraw.Draw(lienzo).text((10, alto // 3), f"P{pagina}", fill=0, font=_fuente_de_etiqueta())
        x = _ANCHO_DE_ETIQUETA
        for parte in partes:
            lienzo.paste(parte, (x, 0))
            x += parte.width + _SEPARACION
        salida = BytesIO()
        lienzo.save(salida, "JPEG", quality=_CALIDAD_JPEG)
        return salida.getvalue()

    def leer(self, imagen: bytes, pagina: int) -> MarcasDeLaEsquina:
        """Lo que la IA ve escrito a mano arriba de la hoja ``pagina``. Puede ir en otro hilo: no toca el PDF."""
        respuesta = self._chat.preguntar(
            f"P{pagina}",
            imagenes=[imagen],
            esquema=ESQUEMA_DE_LA_ESQUINA,
            version=VERSION,
            validar=lambda texto: marcas_de_la_respuesta(texto, pagina).leida,
        )
        return marcas_de_la_respuesta(respuesta, pagina)


#: A cuánto se rasteriza la hoja entera para ver si está anulada: la X y la
#: palabra «Anulada» cruzan la hoja y se ven a poca resolución; la letra, no hace falta.
DPI_DE_LA_HOJA = 72
#: La llave de la caché de la pregunta de la anulada.
VERSION_DE_LA_ANULADA = "acta-anulada-1"


class LectorDeAnuladasConVision:
    """Mira una hoja entera con el chat con visión para ver si está anulada. Satisface `LectorDeAnuladas`.

    UPD3859712 (2026-12-03): las Actas 7 y 8 de 1961 van tachadas con una X y
    «Anulada» en diagonal sobre toda la hoja. Ni el OCR ve la palabra ni la
    ficha la ve, porque sólo mira la franja de arriba. Sólo se pregunta por las
    hojas sospechosas (``sospechosas_de_anuladas``), una por consulta, con su
    etiqueta arriba a la izquierda, y cada respuesta queda en la caché.
    """

    def __init__(self, chat, dpi: int = DPI_DE_LA_HOJA) -> None:
        self._chat = chat
        self._dpi = dpi

    def armar_la_hoja(self, source, pagina: int) -> bytes | None:
        """La hoja entera, en grises, con la etiqueta «P74» encima; ``None`` si no se rasteriza."""
        try:
            hoja = Image.open(BytesIO(source.render(pagina, Band(0.0, 0.0, 1.0, 1.0), self._dpi))).convert("L")
        except Exception:  # noqa: BLE001 - la hoja se queda sin mirar, como sin la IA
            logger.warning("no se pudo rasterizar la página %s para ver si está anulada", pagina)
            return None
        alto_de_etiqueta = 70
        lienzo = Image.new("L", (hoja.width, hoja.height + alto_de_etiqueta), 255)
        ImageDraw.Draw(lienzo).text((10, 8), f"P{pagina}", fill=0, font=_fuente_de_etiqueta())
        lienzo.paste(hoja, (0, alto_de_etiqueta))
        salida = BytesIO()
        lienzo.save(salida, "JPEG", quality=_CALIDAD_JPEG)
        return salida.getvalue()

    def esta_anulada(self, imagen: bytes, pagina: int) -> bool | None:
        """Si la IA ve la hoja ``pagina`` anulada. Puede ir en otro hilo: no toca el PDF."""
        respuesta = self._chat.preguntar(
            f"P{pagina}",
            imagenes=[imagen],
            esquema=ESQUEMA_DE_LA_ANULADA,
            version=VERSION_DE_LA_ANULADA,
            validar=lambda texto: anulada_de_la_respuesta(texto, pagina) is not None,
        )
        return anulada_de_la_respuesta(respuesta, pagina)


def _fuente_de_etiqueta():
    """Una letra grande y clara para la etiqueta: la IA la lee sin dudar."""
    for nombre in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(nombre, 48)
        except OSError:
            continue
    return ImageFont.load_default()
