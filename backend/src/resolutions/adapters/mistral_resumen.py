"""Mistral escribiendo el resumen de un acta de consejo, sobre HTTP pelado.

Sin SDK, igual que los otros adaptadores de Mistral: es un POST con un cuerpo
JSON, y la biblioteca estándar ya lo hace.

Se le manda **texto** al chat, no la imagen al OCR. El texto ya lo sacó la capa
del escaneo o Tesseract, que son gratis; el OCR de pago cobra por página y leer
otra vez veinte hojas mecanografiadas para resumirlas sería pagar dos veces lo
mismo. El chat cobra por token, y lo que se le manda llega ya limpio de
membretes y de ruido.

El modelo es el pequeño: resumir un acta en un párrafo no pide más, y el grande
cuesta varias veces lo mismo por la misma tarea.
"""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass

from ..application import latido
from ..application.consumo import Consumo, anotar_uso_json
from ..application.ports import ResumenNoDisponible
from ..domain.acta_consejo import sin_cortes
from .turnos import turno

logger = logging.getLogger(__name__)

#: Una respuesta que tarda más que esto se anota en el registro, con quién la
#: pidió: es la medida para ajustar el plazo de cada consulta (2026-12-04).
SEGUNDOS_DE_UNA_RESPUESTA_LENTA = 30

ENDPOINT = "https://api.mistral.ai/v1/chat/completions"

#: Con qué nombre aparece en el consumo del trabajo, aparte del OCR de pago:
#: aquél cuenta páginas y éste tokens, y sumarlos no tendría sentido. Es el del
#: resumen del acta; cada otro papel del chat -- el juez del nombre, el lector
#: del acta de grado… -- se anota con el suyo (``proveedor=``, 2026-11-28).
PROVEEDOR = "mistral-resumen"

#: Cortes con la petición sin mandar: urllib envuelve en ``URLError`` sólo lo
#: que falla dentro de ``h.request()`` (conectar o enviar). ``HTTPError`` también
#: es un ``URLError``, pero es una respuesta y tiene su rama, antes.
_SIN_ENVIAR = (urllib.error.URLError,)

#: Cortes con la petición ya enviada: llegan crudos de ``getresponse()`` o al
#: leer el cuerpo (el plazo de lectura, ``RemoteDisconnected``, ``IncompleteRead``).
_TRAS_ENVIAR = (TimeoutError, ConnectionError, http.client.HTTPException)

#: Lo que se le pide al modelo. Las reglas son las del operador: el resumen del
#: documento en general y nunca el llamado a lista, la verificación del
#: quórum, las proposiciones ni los varios (estos dos, desde el 2026-10-31). El
#: texto ya llega sin el llamado a lista; decírselo es para que no lo deduzca
#: de lo que queda. Desde el 2026-11-09 nombra a las personas que se mencionan
#: (el operador: «colocar el nombre de las personas que mencionan»): el resumen
#: va también en el asunto del FUID, y «un docente investigador» no dice quién.
INSTRUCCIONES = (
    "Eres archivista de la Universidad de Cartagena y preparas el Formato Único "
    "de Inventario Documental. Recibes el texto de un acta de sesión de un "
    "consejo u órgano colegiado, a veces con su citación, la lista de asistencia "
    "y sus anexos. El texto viene de un OCR y trae errores de lectura.\n\n"
    "Escribe el resumen del documento para la columna de notas del inventario:\n"
    "- Un solo párrafo en español, de 80 a 200 palabras, en tercera persona y en pasado.\n"
    "- Di qué órgano sesionó y quién presidió, y resume los asuntos tratados, las "
    "decisiones, los compromisos y los anexos que se mencionen.\n"
    "- Nombra a las personas que el acta menciona en los asuntos tratados, con su nombre "
    "completo tal como está escrito y su cargo o papel: quién presidió, quién presentó cada "
    "informe o propuesta, y a quién se le aprobó, negó, designó o reconoció algo (docentes, "
    "estudiantes, funcionarios, invitados). Nunca escribas «un docente» o «una estudiante» "
    "si el texto dice su nombre.\n"
    "- No menciones el llamado a lista, la verificación del quórum, la asistencia, "
    "las proposiciones ni los varios, y no enumeres el orden del día ni la lista de "
    "asistentes: nombra a cada persona por lo que hizo o le tocó en la sesión. Si en "
    "proposiciones y varios se decidió algo, cuéntalo sin nombrar ese punto.\n"
    "- No repitas el número ni la fecha del acta: ya constan en otras columnas.\n"
    "- No inventes nada que no esté en el texto. Si un nombre está ilegible, omítelo.\n"
    "- Devuelve solo el párrafo, en texto plano, sin títulos, viñetas ni comillas."
)


@dataclass(frozen=True, slots=True)
class MistralResumenConfig:
    model: str = "mistral-small-latest"
    timeout_seconds: int = 120
    #: Un párrafo de doscientas palabras con sus nombres son unos cuatrocientos
    #: tokens, y el modelo se pasa: el acta 022 de Odontología salió con 249
    #: palabras (2026-11-09). El margen es para que no se corte a media frase.
    max_tokens: int = 1000
    temperatura: float = 0.2
    #: Cuántas veces se reintenta un «más despacio» (429), una caída del
    #: proveedor (5xx) o un corte de la red sin enviar antes de dejar el acta
    #: sin resumen. Un corte con la petición ya enviada, una sola vez.
    reintentos: int = 3
    #: Segundos de espera antes de cada reintento.
    esperas: tuple[float, ...] = (2.0, 5.0, 10.0)
    #: Pedir la respuesta en streaming: Mistral la manda a medida que la
    #: escribe, y ``timeout_seconds`` pasa a ser el **silencio** que se le
    #: aguanta -- antes del primer trozo y entre dos trozos --, no lo que tarda
    #: la respuesta entera (2026-12-09). El 9-dic el paleógrafo y el conciliador
    #: tardaban 50-70 s y el plazo de 75 s cortó 33 respuestas en 30 minutos:
    #: más de la mitad del tiempo de IA se iba en respuestas lentas pero vivas
    #: que se tiraban, se repetían desde cero y a veces se perdían igual.
    streaming: bool = False
    #: Con streaming, lo más que se espera una respuesta entera aunque no deje
    #: de llegar: una que escribe para siempre también está colgada.
    tope_seconds: float = 300.0
    #: Si un corte con la petición ya enviada se repite una vez aquí. El
    #: lector de manuscritos lo apaga y decide él si repetir, según cómo esté
    #: contestando Mistral (``lector_de_manuscritos.Disyuntor``, 2026-12-09).
    repetir_tras_enviar: bool = True


class MistralResumidor:
    """Resume actas con Mistral. Satisface `Resumidor`."""

    def __init__(
        self,
        api_key: str,
        config: MistralResumenConfig | None = None,
        consumo: Consumo | None = None,
        esperar: Callable[[float], None] = time.sleep,
        turnos: AbstractContextManager | None = None,
        *,
        instrucciones: str = INSTRUCCIONES,
        encabezado: str = "Texto del acta",
        antes_de_pedir: Callable[[], None] | None = None,
        proveedor: str = PROVEEDOR,
    ) -> None:
        self._api_key = api_key
        #: Con qué nombre se anota en el consumo: el papel que hace este chat
        #: -- «mistral-juez-del-nombre», «mistral-acta-de-grado» --. Todo como
        #: «mistral-resumen» no dejaba saber qué papel gastaba (2026-11-28).
        self._proveedor = proveedor
        #: El control del trabajo: ``Cancelled`` si el operador lo detuvo. Se
        #: pregunta antes de cada petición de pago (2026-11-09).
        self._antes_de_pedir = antes_de_pedir
        #: Lo que se le pide: el resumen de un acta, o -- para la caja de
        #: correspondencia -- el nombre de un documento (``taller.nombrador``).
        self._instrucciones = instrucciones
        self._encabezado = encabezado
        #: El tope común de llamadas a la vez del servicio; sólo durante la petición.
        self._turnos = turnos
        self._config = config or MistralResumenConfig()
        self._consumo = consumo
        self._esperar = esperar
        #: Por qué ya no se le pide nada más en este trabajo: una llave
        #: rechazada o una cuenta sin saldo no se arreglan reintentando.
        self._cerrado: str | None = None

    def resumir(self, texto: str, imagen: bytes | None = None) -> str:
        """Lo que contesta el chat al texto y, si se da, a la imagen (JPEG) que lo acompaña.

        Con imagen el modelo tiene que ver: el juez del nombre de la ficha mira
        el renglón con las lecturas del OCR al lado (2026-11-17).
        """
        if self._cerrado:
            raise ResumenNoDisponible(self._cerrado)
        if not texto.strip():
            raise ResumenNoDisponible("el acta no trae texto legible que resumir")

        # La misma pregunta, la misma respuesta: no se vuelve a pagar (2026-11-18).
        from . import cache_de_lecturas

        llave = cache_de_lecturas.clave(
            "chat", self._config.model, self._instrucciones, self._encabezado, texto, imagen
        )
        if (guardado := cache_de_lecturas.leer(llave)) is not None:
            return guardado
        # Pasado el tope de tokens de chat del trabajo no se pregunta más: lo
        # guardado sí se da, porque no se paga (2026-11-28).
        if self._consumo is not None and self._consumo.sin_cupo_de_chat(self._proveedor):
            raise ResumenNoDisponible(
                f"se alcanzó el tope de {self._consumo.tope_de_tokens_de_chat} tokens de chat de este trabajo"
            )
        respuesta = self._resumir_sin_cache(texto, imagen)
        cache_de_lecturas.guardar(llave, respuesta)
        return respuesta

    def preguntar(
        self,
        texto: str,
        *,
        imagenes: Sequence[bytes] = (),
        esquema: Mapping | None = None,
        version: str = "",
        validar: Callable[[str], bool] | None = None,
        temperatura: float | None = None,
        muestra: int = 0,
        max_tokens: int | None = None,
    ) -> str:
        """Lo que contesta el chat, entero y válido, con varias imágenes y, si se da, en JSON con ``esquema``.

        Para el lector de la hoja de pie a cabeza y el juez de opción múltiple
        (2026-12-02, la lectura probabilística). A diferencia de ``resumir``:

        * manda **varias imágenes** en el mismo mensaje (la hoja y sus franjas);
        * una respuesta **cortada** por el tope de tokens no se recorta ni se
          aprovecha: es un fallo, y no se guarda en la caché;
        * ``validar`` decide si la respuesta sirve **antes** de guardarla: un
          JSON a medias nunca queda guardado para la próxima vez;
        * ``temperatura`` y ``muestra`` dejan pedir varias miradas distintas de
          la misma pregunta (la autoconsistencia del juez), cada una con su
          lugar en la caché.
        """
        if self._cerrado:
            raise ResumenNoDisponible(self._cerrado)
        if not texto.strip():
            raise ResumenNoDisponible("la pregunta no trae texto")
        from . import cache_de_lecturas

        llave = cache_de_lecturas.clave(
            "chat-preguntar",
            self._config.model,
            self._instrucciones,
            self._encabezado,
            texto,
            *imagenes,
            json.dumps(esquema, sort_keys=True) if esquema else "",
            version,
            "" if temperatura is None else repr(temperatura),
            str(muestra),
            str(max_tokens or self._config.max_tokens),
        )
        if (guardado := cache_de_lecturas.leer(llave)) is not None and (validar is None or validar(guardado)):
            return guardado
        if self._consumo is not None and self._consumo.sin_cupo_de_chat(self._proveedor):
            raise ResumenNoDisponible(
                f"se alcanzó el tope de {self._consumo.tope_de_tokens_de_chat} tokens de chat de este trabajo"
            )
        formato = (
            {"type": "json_schema", "json_schema": {"name": "respuesta", "schema": dict(esquema), "strict": False}}
            if esquema
            else None
        )
        respuesta = self._resumir_sin_cache(
            texto, None, imagenes=imagenes, formato=formato, temperatura=temperatura, max_tokens=max_tokens, crudo=True
        )
        if validar is not None and not validar(respuesta):
            raise ResumenNoDisponible("la respuesta de Mistral no pasó la validación")
        cache_de_lecturas.guardar(llave, respuesta)
        return respuesta

    def _resumir_sin_cache(
        self,
        texto: str,
        imagen: bytes | None,
        *,
        imagenes: Sequence[bytes] = (),
        formato: Mapping | None = None,
        temperatura: float | None = None,
        max_tokens: int | None = None,
        crudo: bool = False,
    ) -> str:
        """Lo que contesta Mistral, repitiendo lo que se cortó por la red.

        Un corte sin enviar (``URLError``) se repite hasta ``reintentos`` porque
        no llegó y es gratis; uno ya enviado, una sola vez, porque Mistral pudo
        cobrarlo (2026-11-26: «Mistral no respondió (timed out)» del otro PC era
        un ``URLError``).
        """
        pedido: str | list[dict] = f"{self._encabezado}:\n\n{texto}"
        todas = [i for i in ((imagen,) if imagen else ()) + tuple(imagenes) if i]
        if todas:
            import base64

            pedido = [{"type": "text", "text": pedido}] + [
                {"type": "image_url", "image_url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}
                for i in todas
            ]
        datos: dict = {
            "model": self._config.model,
            "messages": [
                {"role": "system", "content": self._instrucciones},
                {"role": "user", "content": pedido},
            ],
            "max_tokens": max_tokens or self._config.max_tokens,
            "temperature": self._config.temperatura if temperatura is None else temperatura,
        }
        if formato:
            datos["response_format"] = dict(formato)
        if self._config.streaming:
            datos["stream"] = True
        cuerpo = json.dumps(datos).encode()

        repetida_tras_enviar = False
        for intento in range(self._config.reintentos + 1):
            try:
                payload = self._pedir(cuerpo)
            except urllib.error.HTTPError as error:
                if error.code == 429 or error.code >= 500:
                    if intento < self._config.reintentos:
                        if self._consumo is not None:
                            self._consumo.rechazo(self._proveedor)
                        self._esperar(self._espera(intento))
                        continue
                    self._fallo()
                    raise ResumenNoDisponible(
                        f"Mistral siguió sin atender (HTTP {error.code}) tras "
                        f"{self._config.reintentos} reintentos"
                    ) from error
                self._fallo()
                raise ResumenNoDisponible(self._rechazo(error.code)) from error
            except json.JSONDecodeError as error:
                # Llegó entera y no es JSON: pedirla otra vez no la cambia.
                self._fallo()
                raise ResumenNoDisponible(f"Mistral no respondió ({type(error).__name__})") from error
            except _SIN_ENVIAR as error:
                # No llegó: se repite con las esperas de un 429 y sin contarlo
                # como rechazo, porque el proveedor no dijo que no.
                if intento < self._config.reintentos:
                    espera = self._espera(intento)
                    logger.debug(
                        "no se pudo mandar la petición a Mistral (%s); se espera %.1f s (intento %d)",
                        _motivo(error),
                        espera,
                        intento + 1,
                    )
                    self._esperar(espera)
                    continue
                raise self._sin_respuesta(error, intento + 1) from error
            except _TRAS_ENVIAR as error:
                # Llegó y pudo cobrarse: una vez más como mucho, y que se vea.
                if self._config.repetir_tras_enviar and intento < self._config.reintentos and not repetida_tras_enviar:
                    repetida_tras_enviar = True
                    espera = self._espera(intento)
                    logger.warning(
                        "la petición a Mistral pudo cobrarse y no llegó la respuesta (%s); "
                        "se repite una sola vez en %.1f s",
                        _motivo(error),
                        espera,
                    )
                    self._esperar(espera)
                    continue
                raise self._sin_respuesta(error, intento + 1) from error

            anotar_uso_json(self._consumo, self._proveedor, payload)
            if crudo:
                if _cortado(payload):
                    raise ResumenNoDisponible("la respuesta de Mistral se cortó por el tope de tokens")
                contenido = _texto_de(payload).strip()
                if not contenido:
                    raise ResumenNoDisponible("Mistral devolvió una respuesta vacía")
                return contenido
            resumen = sin_cortes(_texto_de(payload).strip(), cortado=_cortado(payload))
            if not resumen:
                raise ResumenNoDisponible("Mistral devolvió un resumen vacío")
            return resumen

        raise ResumenNoDisponible("Mistral no atendió la petición")  # pragma: no cover

    def _pedir(self, cuerpo: bytes) -> dict:
        # La llave va en el encabezado y no en la URL: en la URL termina en el
        # log de cualquier proxy del camino.
        request = urllib.request.Request(
            ENDPOINT,
            data=cuerpo,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
        )
        if self._antes_de_pedir is not None:
            self._antes_de_pedir()
        with turno(self._turnos):
            if self._antes_de_pedir is not None:
                self._antes_de_pedir()
            # Mientras la respuesta no vuelve -- de 7 a 60 s una consulta de
            # chat --, el trabajo late: la pantalla decía «parece bloqueado»
            # con la petición en el aire (2026-11-28). Hasta su tiempo límite.
            inicio = time.monotonic()
            # En streaming el plazo del socket es el silencio entre dos trozos,
            # y el tope de la respuesta entera lo lleva ``_de_los_trozos``.
            tope = self._config.tope_seconds if self._config.streaming else self._config.timeout_seconds
            with (
                latido.en_vuelo(tope=tope, sigue=self._antes_de_pedir),
                urllib.request.urlopen(request, timeout=self._config.timeout_seconds) as respuesta,
            ):
                if self._config.streaming:
                    payload = _de_los_trozos(respuesta, inicio, self._config.tope_seconds)
                else:
                    payload = json.load(respuesta)
            tardo = time.monotonic() - inicio
            if tardo > SEGUNDOS_DE_UNA_RESPUESTA_LENTA:
                logger.info(
                    "%s contestó en %.0f s (plazo %d s)", self._proveedor, tardo, self._config.timeout_seconds
                )
            return payload

    def _espera(self, intento: int) -> float:
        esperas = self._config.esperas or (1.0,)
        return esperas[min(intento, len(esperas) - 1)]

    def _fallo(self) -> None:
        if self._consumo is not None:
            self._consumo.fallo(self._proveedor)

    def _sin_respuesta(self, error: BaseException, intentos: int) -> ResumenNoDisponible:
        """El fallo, ya contado, de un corte que no se repite más.

        Queda esta acta sin resumen, no el trabajo: el número y la fecha ya se
        leyeron del papel.
        """
        self._fallo()
        return ResumenNoDisponible(
            f"Mistral no respondió ({_motivo(error)}) tras {intentos} "
            f"{'intento' if intentos == 1 else 'intentos'}"
        )

    def _rechazo(self, codigo: int) -> str:
        """Lo que se le dice al operador de un rechazo que no se reintenta.

        Los dos primeros cierran el resumidor para el resto del trabajo: una
        llave mala o una cuenta sin saldo no se arreglan en la siguiente acta, y
        seguir pidiendo sería llenar el registro de los mismos rechazos.
        """
        if codigo in (401, 403):
            self._cerrado = f"Mistral rechazó la llave (HTTP {codigo})"
            return self._cerrado
        if codigo == 402:
            self._cerrado = "la cuenta de Mistral no tiene saldo (HTTP 402)"
            return self._cerrado
        return f"Mistral rechazó la petición (HTTP {codigo})"


def _motivo(error: BaseException) -> str:
    """El porqué de un corte: el que da urllib («timed out») o el nombre del error."""
    return str(getattr(error, "reason", None) or type(error).__name__)


def _de_los_trozos(respuesta, inicio: float, tope: float) -> dict:
    """La respuesta en streaming, armada como la que llega entera (2026-12-09).

    Mistral manda eventos ``data: {…}`` con un trozo del texto en
    ``choices[0].delta.content``, el ``finish_reason`` en el último y el
    ``usage`` al final, y cierra con ``data: [DONE]``. Se devuelve
    ``{"choices": [{"message": {"content": …}, "finish_reason": …}], "usage": …}``,
    la forma de siempre, para que el consumo, el corte por tokens y el texto se
    lean igual que sin streaming.

    Cada línea se lee con el plazo del socket, que es el silencio que se
    aguanta: mientras lleguen trozos no se corta. Pasado ``tope`` desde el
    principio sí, con ``TimeoutError``, el mismo corte de siempre. Si el
    proveedor contesta un JSON entero en vez de eventos, se lee como tal.
    """
    trozos: list[str] = []
    final: str | None = None
    uso: dict | None = None
    sin_eventos: list[bytes] = []
    for linea in respuesta:
        if time.monotonic() - inicio > tope:
            raise TimeoutError(f"la respuesta en streaming pasó de {tope:.0f} s")
        texto = linea.decode("utf-8", "replace").strip()
        if not texto:
            continue
        if not texto.startswith("data:"):
            sin_eventos.append(linea)
            continue
        dato = texto[5:].strip()
        if dato == "[DONE]":
            break
        evento = json.loads(dato)
        if isinstance(evento.get("usage"), dict):
            uso = evento["usage"]
        for eleccion in evento.get("choices") or []:
            delta = eleccion.get("delta") or {}
            contenido = delta.get("content")
            if isinstance(contenido, str):
                trozos.append(contenido)
            if eleccion.get("finish_reason"):
                final = eleccion["finish_reason"]
    if sin_eventos and not trozos:
        return json.loads(b"".join(sin_eventos))
    payload: dict = {"choices": [{"message": {"content": "".join(trozos)}, "finish_reason": final}]}
    if uso is not None:
        payload["usage"] = uso
    return payload


def _cortado(payload: dict) -> bool:
    """Si el modelo dejó de escribir por el tope de tokens, a media frase."""
    choices = payload.get("choices") or [{}]
    return choices[0].get("finish_reason") == "length"


def _texto_de(payload: dict) -> str:
    choices = payload.get("choices") or [{}]
    message = choices[0].get("message") or {}
    content = message.get("content")
    return content if isinstance(content, str) else ""
