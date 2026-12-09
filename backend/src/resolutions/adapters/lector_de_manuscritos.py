"""El lector de manuscritos: tres lecturas de la hoja escrita a mano y su conciliación (2026-11-30).

El operador, sobre la carpeta «13. ACTA 15 FACULTAD MEDICINA 3270-3276»:
«necesito que el agente de leer manuscritos sea muy minucioso, porque son muy
enredados… que quede lo más perfecto posible», y después: «perfecciona al
agente para que sea un experto en manuscritos». Eligió leer sólo con Mistral.

**Medido el 2026-11-30** sobre 32 hojas manuscritas de cuatro libros (1924-1945)
contra su verdad transcrita a mano, campo por campo:

| lector | número | fecha | palabras de los nombres | palabras del resuelve |
| --- | --- | --- | --- | --- |
| OCR de documentos (``mistral-ocr``) | 91 % | 55 % | 74 % | 78 % |
| visión, transcripción literal (``mistral-medium``) | 91-95 % | 69-76 % | 74-75 % | 80 % |
| conciliada, primera versión | 91 % | 72 % | 79 % | 84 % |
| **conciliada, los nombres de A** | 91 % | **76 %** | **83 %** | **86 %** |

La primera versión del conciliador todavía se quedaba a veces con el nombre
«común» de la visión -- con nombres inventados: «ANSELMO RIVERA SALAZAR» donde
el OCR leyó «ANSELNO RIVEBO SALCEDO» y el papel dice Anselmo Rivero Salcedo --:
los nombres y apellidos se toman del OCR, letra por letra, y sólo se corrige la
letra que la imagen muestra distinta.

Los dos lectores se equivocan en cosas distintas: el OCR acierta los apellidos
raros -- del estilo de «Valdeblánquez» o «Barrenechea» -- y rompe palabras
comunes y números -- «Resolución 9: 5» --; la visión acierta la estructura, las
palabras comunes y los números, y cambia los nombres por otros más comunes --
«Valderrama» por «Valdeblánquez» --. El conciliador mira la imagen y decide cada
diferencia. Es lo que hace un paleógrafo con dos borradores.

**Cuándo.** Sólo en la hoja entera que la cascada manda al lector de pago, que
desde hoy es toda hoja manuscrita (``domain.lectura_de_manuscritos``). Una
franja o una esquina -- el número del encabezado, el folio -- sigue con el OCR
sólo: tres lecturas de un folio no dicen más que una. Si el OCR y la visión
coinciden no se paga la conciliación.

**Lo que cuesta.** Cada lectura queda en la caché (``cache_de_lecturas``): la
misma hoja no se paga dos veces. Una hoja manuscrita son una página de OCR y
dos o tres consultas de chat con imagen.

**Lo que tarda** (2026-11-30). En la corrida entera de la carpeta 13 una hoja
manuscrita tardaba de 9 a 33 s. El OCR y el paleógrafo no dependen uno del otro
y se piden **a la vez**; sólo el conciliador espera a los dos. Un lote de hojas
(``read_many``) se lee de ``HOJAS_A_LA_VEZ`` en ``HOJAS_A_LA_VEZ``. El tope común
de la IA (``turnos_de_ia``) sigue marcando el paso de todo el equipo.
"""

from __future__ import annotations

import difflib
import io
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from ..application.ports import OcrResult
from ..domain.consenso_de_lectores import FAMILIA_OCR, FAMILIA_VISION, Lectura

logger = logging.getLogger(__name__)

#: El paleógrafo: la segunda lectura, independiente del OCR.
INSTRUCCIONES_DEL_PALEOGRAFO = """Eres un paleógrafo experto en documentos manuscritos colombianos de 1900 a 1970 (actas, resoluciones y exámenes de la Universidad de Cartagena, en español).
Transcribe LITERALMENTE todo el texto escrito a mano de la imagen, renglón por renglón y en el orden en que aparece, también encabezados, fechas, números, notas al margen y nombres bajo las firmas.
Reglas:
- No corrijas la ortografía ni modernices; conserva las abreviaturas tal cual (Nº, Dr., Sr., Fac., M. y C. N.).
- Escribe los números y las fechas como están en el papel.
- Una palabra que no se lee con seguridad: escribe tu mejor lectura seguida de [?]; si no se lee nada, escribe [ilegible].
- No inventes ni completes lo que no se ve. No resumas. No agregues comentarios, títulos ni formato markdown.
- Las notas al margen, entre corchetes: [margen: …]."""

#: El conciliador: la imagen y las dos lecturas, cada diferencia decidida mirando el papel.
INSTRUCCIONES_DEL_CONCILIADOR = """Eres un paleógrafo experto en manuscritos colombianos de 1900 a 1970 (actas, resoluciones y exámenes de la Universidad de Cartagena, en español).
Recibes la imagen de una hoja escrita a mano y dos transcripciones de dos lectores distintos:
- A, un OCR: suele acertar los nombres propios, los apellidos y las letras raras, pero rompe palabras comunes y a veces números;
- B, un lector visual: suele acertar las palabras comunes, los números, las fechas y el orden, pero cambia nombres propios por otros más comunes.
Ninguno es perfecto. Escribe la transcripción final, LITERAL, renglón por renglón, decidiendo cada diferencia MIRANDO LA IMAGEN:
- donde A y B coinciden, consérvalo salvo que la imagen muestre claramente otra cosa;
- donde difieren, copia lo que se ve en el papel;
- NOMBRES Y APELLIDOS DE PERSONAS: toma los de A, letra por letra; sólo cambia una letra de A si la imagen la muestra claramente distinta. Nunca pongas el nombre de B en lugar del de A, ni un nombre más común, ni otro nombre que se le parezca; si A no trae el nombre o es ilegible, copia el que se ve, con [?] si dudas;
- números, fechas, abreviaturas y ortografía tal como están en el papel;
- si no puedes decidir, tu mejor lectura seguida de [?]; si no se lee nada, [ilegible];
- no inventes, no resumas, no agregues comentarios ni formato markdown."""

ENCABEZADO_DEL_PALEOGRAFO = "Hoja a transcribir"
ENCABEZADO_DEL_CONCILIADOR = "Las dos lecturas de la hoja"
PEDIDO_DEL_PALEOGRAFO = "Transcribe la hoja."

#: Desde cuánto se parecen las dos lecturas para no pagar la conciliación.
PARECIDO_PARA_NO_CONCILIAR = 0.97
#: Lo que hace de una imagen una hoja entera y no una franja o una esquina.
ANCHO_MINIMO_DE_UNA_HOJA = 600
PROPORCION_MINIMA_DE_UNA_HOJA = 0.9
#: El ancho con que viaja la hoja al chat: legible y con pocos tokens de imagen.
ANCHO_PARA_EL_CHAT = 1600
#: Cuántas hojas de un lote se leen a la vez (``read_many``): cada una son dos
#: o tres consultas, y el tope común de la IA reparte los turnos. 8 desde el
#: 2026-11-30: con 4, el libro de actas 3714 leía 2,2 hojas por minuto.
HOJAS_A_LA_VEZ = 8
#: Segundos que se le esperan al paleógrafo y al conciliador antes de repetir
#: la consulta. Una respuesta normal tarda de 7 a 60 s; con 120 s, cada
#: consulta que Mistral dejaba colgada paraba la hoja dos minutos, y el
#: reintento siempre contestaba: 34 así en 41 minutos de la carpeta 13, que
#: triplicaban lo que tardaba cada hoja (2026-12-04). 75 deja margen a la
#: respuesta lenta pero buena.
#:
#: Desde el 2026-12-09 las dos consultas van en streaming (``taller``) y este
#: plazo es el **silencio** que se aguanta -- hasta el primer trozo y entre dos
#: trozos --, no lo que tarda la hoja entera: ese día Mistral tardaba 50-70 s
#: y el plazo cortó 33 respuestas vivas en 30 minutos. La respuesta entera
#: tiene su propio tope (``MistralResumenConfig.tope_seconds``, 300 s).
PLAZO_DE_UNA_CONSULTA = 75


def _palabras(texto: str) -> list[str]:
    plano = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()
    return re.findall(r"[A-Z0-9]+", plano)


def _lecturas(del_ocr: OcrResult, visual: str) -> tuple[Lectura, ...]:
    """El OCR (con su confianza por palabra, si la pidió) y el paleógrafo, cada uno con su familia."""
    lecturas: list[Lectura] = []
    if (del_ocr.text or "").strip():
        propia = next((lectura for lectura in del_ocr.lecturas if lectura.familia == FAMILIA_OCR), None)
        lecturas.append(propia or Lectura(lector="mistral-ocr", familia=FAMILIA_OCR, texto=del_ocr.text))
    if visual:
        lecturas.append(Lectura(lector="paleografo", familia=FAMILIA_VISION, texto=visual))
    return tuple(lecturas)


def lecturas_iguales(una: str, otra: str) -> bool:
    """Si dos lecturas de la hoja dicen lo mismo, palabra por palabra."""
    a, b = _palabras(una), _palabras(otra)
    if not a or not b:
        return False
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= PARECIDO_PARA_NO_CONCILIAR


def es_una_hoja(imagen: bytes) -> bool:
    """Si la imagen es una hoja entera y no una franja o una esquina."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(imagen)) as img:
            ancho, alto = img.size
    except Exception:  # noqa: BLE001 - lo que no se deja abrir no se trata como hoja
        return False
    return ancho >= ANCHO_MINIMO_DE_UNA_HOJA and alto >= ancho * PROPORCION_MINIMA_DE_UNA_HOJA


def realzada(imagen: bytes, ancho: int = ANCHO_PARA_EL_CHAT) -> bytes:
    """La hoja en gris, con el contraste estirado y la tinta más nítida, en JPEG para el chat.

    Para la letra a mano se queda en gris: pasarla a blanco y negro se come los
    trazos finos. Contraste automático y una máscara de enfoque suave, con
    Pillow, que ya va en la imagen del servicio.
    """
    from PIL import Image, ImageFilter, ImageOps

    with Image.open(io.BytesIO(imagen)) as img:
        gris = img.convert("L")
    if gris.width > ancho:
        gris = gris.resize((ancho, round(gris.height * ancho / gris.width)), Image.LANCZOS)
    gris = ImageOps.autocontrast(gris, cutoff=1).filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))
    salida = io.BytesIO()
    gris.save(salida, "JPEG", quality=85)
    return salida.getvalue()


class LectorDeManuscritos:
    """El lector de pago de la cascada para la hoja manuscrita. Satisface ``OcrEngine``.

    ``ocr`` es el OCR de documentos; ``paleografo`` y ``conciliador`` saben
    ``resumir(texto, imagen)`` (``MistralResumidor``). Si una de las consultas
    de chat falla, se queda la mejor lectura que haya: la conciliada, si no la
    del OCR, si no la visual. Nunca se pierde lo que ya se leyó.
    """

    def __init__(self, ocr, paleografo, conciliador) -> None:
        self._ocr = ocr
        self._paleografo = paleografo
        self._conciliador = conciliador

    @property
    def consumo(self):
        return getattr(self._ocr, "consumo", None)

    def read(self, image_png: bytes) -> OcrResult:
        if not es_una_hoja(image_png):
            return self._ocr.read(image_png)
        imagen = realzada(image_png)
        # El OCR y el paleógrafo no dependen uno del otro: se piden a la vez
        # (2026-11-30). Uno tras otro, la hoja esperaba las dos respuestas en
        # fila; sólo el conciliador necesita las dos.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="lector-de-manuscritos") as dos:
            pedido_al_ocr = dos.submit(self._ocr.read, image_png)
            pedido_al_paleografo = dos.submit(
                self._preguntar, self._paleografo, PEDIDO_DEL_PALEOGRAFO, imagen, "el paleógrafo"
            )
            del_ocr = pedido_al_ocr.result()
            visual = pedido_al_paleografo.result()
        # Lo que leyó cada familia por separado, para el índice probabilístico
        # (2026-12-02): la conciliada no va, mezcla las dos y no vota.
        lecturas = _lecturas(del_ocr, visual)
        if not visual:
            return OcrResult(text=del_ocr.text, mean_confidence=0.0, lecturas=lecturas)
        if not (del_ocr.text or "").strip():
            return OcrResult(text=visual, mean_confidence=0.0, lecturas=lecturas)
        if lecturas_iguales(del_ocr.text, visual):
            return OcrResult(text=del_ocr.text, mean_confidence=0.0, lecturas=lecturas)
        conciliada = self._preguntar(
            self._conciliador, f"Lector A (OCR):\n{del_ocr.text}\n\nLector B (visual):\n{visual}", imagen, "el conciliador"
        )
        return OcrResult(text=conciliada or del_ocr.text, mean_confidence=0.0, lecturas=lecturas)

    def read_franja(self, image_png: bytes) -> OcrResult:
        """La franja de un formulario impreso con los datos a mano: sólo el OCR, una consulta.

        La franja del graduado de los libros de 1946-1975 es más alta que ancha
        en una hoja de oficio, y ``read`` la tomaba por una hoja entera: tres
        consultas por dos renglones (2026-12-01).
        """
        return self._ocr.read(image_png)

    def read_many(self, imagenes: list[bytes]) -> list[str]:
        """Cada hoja con su propia conciliación, ``HOJAS_A_LA_VEZ`` a la vez y en el orden en que llegaron.

        El tope común de consultas a la IA (``turnos_de_ia``) sigue marcando el
        paso: aquí sólo se deja de esperar una hoja para empezar la siguiente.
        """
        if len(imagenes) <= 1:
            return [self.read(imagen).text for imagen in imagenes]
        with ThreadPoolExecutor(max_workers=HOJAS_A_LA_VEZ, thread_name_prefix="hojas-manuscritas") as pool:
            return [lectura.text for lectura in pool.map(self.read, imagenes)]

    @staticmethod
    def _preguntar(quien, texto: str, imagen: bytes, nombre: str) -> str:
        try:
            respuesta = quien.resumir(texto, imagen)
        except Exception as error:  # noqa: BLE001 - la consulta que falla deja la lectura que había
            logger.warning("%s no contestó (%s); se queda la lectura que había", nombre, error)
            return ""
        respuesta = (respuesta or "").strip()
        return "" if respuesta.startswith("[FALLO") else respuesta
