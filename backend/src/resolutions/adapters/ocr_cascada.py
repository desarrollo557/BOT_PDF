"""Tesseract primero, el OCR de pago sólo donde el local no alcanzó.

El orden es de costo, y el costo aquí no es teórico: una caja son cientos de
páginas y el motor remoto se paga por cada una. Tesseract lee gratis y lee bien
lo impreso, que es la mayor parte de cualquier expediente. Lo que no lee es lo
escrito a mano, y ahí -- y sólo ahí -- vale la pena preguntar fuera.

De modo que la escalada no se decide por tipo de documento ni por habilidad, sino
por el resultado: si de la imagen no salió nada que se parezca a texto, se
pregunta al de pago. Una banda de encabezado que Tesseract leyó entera no se
vuelve a leer, y una esquina de la que devolvió `', "'` sí.

Esto es lo que hace que la llave de Mistral sirva a las cuatro habilidades sin
que ninguna de las cuatro sepa que existe: todas piden su OCR al taller, y el
taller les da éste cuando el operador lo activó.
"""

from __future__ import annotations

import logging
import time

from ..application.ports import OcrResult
from ..domain.lectura_de_manuscritos import es_lectura_de_manuscrito
from .tesseract_ocr import TesseractError

logger = logging.getLogger(__name__)

#: Cuántos caracteres con contenido -- letras o dígitos, sin contar el ruido de
#: puntuación que deja un escaneo malo -- hacen que una lectura local se dé por
#: buena. Por debajo de esto no hay nada que un extractor pueda usar: no es una
#: lectura pobre, es una lectura vacía con adornos.
MINIMO_UTIL = 12
#: Cuánto se espera antes de volver a pasarle a Tesseract una página que se pasó de tiempo.
ESPERA_ANTES_DE_REINTENTAR = 1.0


class OcrEnCascada:
    """Dos motores, uno detrás del otro, con el mismo contrato que cada uno.

    Satisface `OcrEngine`, así que entra donde ya entraba Tesseract y nadie más
    se entera. La lectura que devuelve es la del peldaño que de verdad leyó
    algo; si el remoto tampoco lee, vuelve la local, porque quedarse con la peor
    de las dos sería empeorar el resultado por haber gastado más.
    """

    def __init__(self, local, remoto, minimo_util: int = MINIMO_UTIL, consumo=None) -> None:
        self._local = local
        self._remoto = remoto
        self._minimo = minimo_util
        #: Dónde contar las páginas que se pagan porque el local falló.
        self._consumo = consumo
        self._fallos_del_local = 0

    def read(self, image_png: bytes) -> OcrResult:
        try:
            local = self._leer_en_casa(image_png)
        except Exception:  # noqa: BLE001 - que falle el local no impide preguntar
            # Se sigue escalando, como siempre: la lectura no cambia. Pero esa
            # página se paga por un fallo del equipo -- Tesseract que no está o
            # que no da abasto -- y no por lo que hay en el papel, así que se
            # cuenta y se ve: en DEBUG no lo veía nadie (2026-10-27). La traza,
            # sólo la primera vez; las demás, contadas.
            self._fallos_del_local += 1
            if self._consumo is not None:
                self._consumo.fallo_del_ocr_local()
            logger.warning(
                "el OCR local falló (%d en este documento); la página se lee con el de pago",
                self._fallos_del_local,
                exc_info=self._fallos_del_local == 1,
            )
            local = OcrResult(text="", mean_confidence=0.0)

        # Doce letras no bastan: de una hoja escrita a mano Tesseract saca
        # basura de sobra, «fT- y6* />i Ot^», que contaba como lectura y nunca
        # se le preguntaba al de pago (carpeta 13 de Medicina, 2026-11-30).
        if _utiles(local.text) >= self._minimo and not es_lectura_de_manuscrito(local.text, local.mean_confidence):
            return local

        try:
            remoto = self._remoto.read(image_png)
        except Exception:  # noqa: BLE001 - y que falle el remoto no rompe nada
            logger.warning("el OCR remoto falló; se conserva la lectura local", exc_info=True)
            return local

        if _utiles(remoto.text) > _utiles(local.text):
            return remoto
        # La basura de la letra a mano no gana a la lectura de pago por tener más
        # signos: la IA que leyó algo de la hoja manuscrita manda.
        if _utiles(remoto.text) and es_lectura_de_manuscrito(local.text, local.mean_confidence):
            return remoto
        return local

    def _leer_en_casa(self, image_png: bytes) -> OcrResult:
        """Tesseract, y otra vez si sólo se pasó de tiempo.

        Con el equipo ahogado -- diez PDF de 200 MB a la vez, 2026-10-29 --
        Tesseract superaba sus 15 s y cada una de esas páginas se pagaba al
        OCR de fuera sin que el papel tuviera nada difícil. Un segundo intento
        es gratis y casi siempre llega: la carga sube y baja.

        Desde el 2026-11-26 Tesseract corre por turnos (``tesseract_ocr.TURNOS``,
        núcleos − 1 a la vez en todo el equipo) y su plazo cuenta desde que
        arranca, no desde que se pidió: pasarse de tiempo ya mide la página y
        no la carga del equipo. El segundo intento se queda: sigue siendo
        gratis, y la página que de verdad no se deja leer escala igual.
        """
        try:
            return self._local.read(image_png)
        except TesseractError as error:
            if "superó" not in str(error):
                raise
            time.sleep(ESPERA_ANTES_DE_REINTENTAR)
            return self._local.read(image_png)


    def read_local(self, image_png: bytes) -> OcrResult:
        """Sólo el motor de casa, que no cuesta nada.

        Existe por el mismo motivo que `read_remote` pero al revés: quien sabe
        qué está buscando puede intentarlo gratis primero y decidir **con los
        campos en la mano** si merece la pena preguntar fuera. La cascada no
        sirve para eso porque mide caracteres, y en un diploma de 1982 Tesseract
        devuelve el formulario impreso entero sin haber leído ninguno de los
        cinco datos que identifican al graduado.

        Que el local falle no es un error: es una lectura vacía, que es
        exactamente lo que el llamador necesita saber para escalar.
        """
        try:
            return self._local.read(image_png)
        except Exception:  # noqa: BLE001 - una lectura vacía, no un libro roto
            logger.debug("el OCR local falló", exc_info=True)
            return OcrResult(text="", mean_confidence=0.0)

    def read_many_remote(self, imagenes: list[bytes]) -> list[str]:
        """Varias páginas al motor de pago en una sola petición, si sabe.

        Se le pregunta al remoto si tiene el método; si no lo tiene, se le piden
        una por una, que es lo que se hacía antes. Sirve para que un motor de
        pago que no sepa leer en tandas siga encajando en el mismo puerto.
        """
        por_tandas = getattr(self._remoto, "read_many", None)
        if por_tandas is not None:
            return por_tandas(imagenes)
        return [self.read_remote(imagen).text for imagen in imagenes]

    @property
    def consumo(self):
        """El contador del motor de pago, que es el único que cuesta."""
        return getattr(self._remoto, "consumo", None)

    def read_remote(self, image_png: bytes) -> OcrResult:
        """El motor de pago directamente, sin pasar por el local.

        Existe porque "¿sirvió la lectura local?" no tiene la misma respuesta
        para todos los que preguntan. La cascada mide si salió *texto*, y en un
        diploma de 1982 Tesseract saca un párrafo entero de texto impreso --
        "en atención a que el Señor", "le expide el presente Diploma" -- sin
        haber leído ni una de las cinco cosas que identifican al documento,
        porque esas cinco están escritas a mano. Medido por caracteres, esa
        lectura parece buena y la cascada no escalaría nunca.

        Así que quien sabe qué está buscando puede saltarse el peldaño gratis.
        Lo usa la ruta de los libros de registro, que busca la cédula y el
        nombre del graduado; las demás siguen con la cascada, que es lo barato.
        """
        try:
            return self._remoto.read(image_png)
        except Exception:  # noqa: BLE001 - se cae al local, nunca al suelo
            logger.warning("el OCR remoto falló; se lee con el local", exc_info=True)
            return self._local.read(image_png)


def _utiles(texto: str) -> int:
    """Cuántos caracteres del texto son letra o dígito.

    Contar la longitud a secas haría pasar por lectura las comillas y las barras
    con que Tesseract rellena una esquina en blanco, que es justo el caso que
    esta cascada existe para escalar.
    """
    return sum(1 for caracter in texto if caracter.isalnum())
