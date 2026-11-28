"""Lo que un trabajo le pidió a los proveedores de pago, contado.

Hasta acá el sistema sabía cuántas páginas leía y no sabía cuántas pagaba.
Son cosas distintas: una página se lee gratis con Tesseract y se vuelve a leer
con el motor de pago si hizo falta, y la esquina del folio es otra petición
aparte. En un libro de 398 páginas eso son unas seiscientas llamadas, y el
operador no tenía forma de saberlo hasta que la cuenta contestó "sin
presupuesto" en mitad de un libro.

Se cuenta en las unidades en que cobra cada proveedor. El OCR de Mistral cobra
por **página procesada** -- lo dice él mismo en cada respuesta, y es lo que se
anota, no lo que se pidió --; los modelos de chat cobran por **token**, de
entrada y de salida, y Claude distingue los que sirvió de caché porque los
cobra a otro precio. Sumarlo todo en un solo número sería mezclar peras con
manzanas, así que se conserva por proveedor y se totaliza aparte.

El dinero es opcional y lo pone el operador: el precio cambia, varía por cuenta
y por moneda, y un número inventado aquí sería la única cifra de la pantalla que
no sale de una medida. Con un precio por página configurado se estima; sin él,
se enseñan las unidades y ya.

Vive en un solo objeto por trabajo, y lo comparten todos los adaptadores que
ese trabajo construya. Es seguro entre hilos porque las lecturas van en
paralelo y ocho lectores anotando a la vez sin candado perderían cuentas.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field

from . import latido

logger = logging.getLogger(__name__)


@dataclass
class ConsumoDeProveedor:
    """Las cuentas de un proveedor, en sus propias unidades."""

    peticiones: int = 0
    #: Lo que el proveedor de OCR dijo haber facturado, no lo que se le mandó.
    paginas_facturadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    #: Los de entrada que se sirvieron desde caché, que Claude cobra aparte.
    tokens_cache: int = 0
    #: Respuestas de "ahora no" -- 429 y cinco centenas -- que se reintentaron.
    rechazos: int = 0
    #: Peticiones que se dieron por perdidas: la página volvió sin texto.
    fallos: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "peticiones": self.peticiones,
            "paginas_facturadas": self.paginas_facturadas,
            "tokens_entrada": self.tokens_entrada,
            "tokens_salida": self.tokens_salida,
            "tokens_cache": self.tokens_cache,
            "rechazos": self.rechazos,
            "fallos": self.fallos,
        }


@dataclass
class Consumo:
    """El consumo de un trabajo entero, proveedor por proveedor."""

    #: Precio de una página de OCR, en la moneda de abajo. ``None`` es "no se
    #: estima dinero", que es distinto de cero.
    precio_por_pagina: float | None = None
    moneda: str = "USD"
    #: Cuántas páginas facturadas como máximo puede gastar este trabajo.
    #:
    #: ``None`` es "sin tope", que es lo que había. Con un número, el motor de
    #: pago deja de pedirse en cuanto se alcanza y lo que falte se lee con el
    #: local. No se cancela el trabajo: el corte de un libro de diplomas sale de
    #: medir tinta y no necesita OCR, así que pasado el tope se siguen
    #: produciendo los documentos, sólo que nombrados por su folio o su orden.
    #:
    #: Existe porque una caja son cientos de páginas y el motor remoto cobra por
    #: cada una: hasta ahora la única forma de enterarse de que un trabajo se
    #: había comido el crédito era que el proveedor contestara "sin presupuesto"
    #: en mitad del libro siguiente.
    tope_de_paginas: int | None = None
    #: Cuántos tokens de chat -- de entrada y de salida, de todos los modelos
    #: de chat del trabajo -- puede gastar como máximo este trabajo (2026-11-28).
    #:
    #: ``None`` es sin tope, como el de páginas. Pasado el tope no se le
    #: pregunta nada más a un chat (``sin_cupo_de_chat``), se cuenta cada
    #: pregunta que no se hizo y el trabajo lo avisa; lo que dependía de ella
    #: queda como lo dejaron la regla y el OCR, y lo dudoso va a Revisión. Una
    #: respuesta ya guardada en la caché no se paga y sí se da.
    tope_de_tokens_de_chat: int | None = None
    #: Cuántas preguntas a un chat no se hicieron por el tope de tokens.
    chats_sin_pedir: int = 0
    #: Páginas que fueron al OCR de pago porque **el local falló** -- no
    #: arrancó, se le acabó el tiempo --, no porque leyera poco. Es gasto por
    #: un problema del equipo, y el operador tiene que verlo (2026-10-27).
    ocr_local_fallido: int = 0
    _por_proveedor: dict[str, ConsumoDeProveedor] = field(default_factory=dict)
    _candado: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def tope_alcanzado(self) -> bool:
        """Si este trabajo ya gastó todo lo que se le autorizó.

        Se lee bajo el mismo candado con que se escribe, porque quien pregunta
        son los ocho lectores en paralelo y la respuesta decide si se gasta.
        """
        if self.tope_de_paginas is None:
            return False
        with self._candado:
            return self._paginas_facturadas() >= self.tope_de_paginas

    def _paginas_facturadas(self) -> int:
        """El total facturado hasta ahora. Sin candado: lo pone quien llama."""
        return sum(uno.paginas_facturadas for uno in self._por_proveedor.values())

    def _tokens_de_chat(self) -> int:
        """Los tokens de entrada y de salida de todos los chats hasta ahora. Sin candado: lo pone quien llama."""
        return sum(uno.tokens_entrada + uno.tokens_salida for uno in self._por_proveedor.values())

    @property
    def tope_de_tokens_alcanzado(self) -> bool:
        """Si este trabajo ya gastó todos los tokens de chat que se le autorizaron."""
        if self.tope_de_tokens_de_chat is None:
            return False
        with self._candado:
            return self._tokens_de_chat() >= self.tope_de_tokens_de_chat

    def sin_cupo_de_chat(self, proveedor: str) -> bool:
        """Si a un chat ya no se le puede preguntar en este trabajo; si es así, la pregunta cuenta como no hecha.

        La pregunta y la cuenta van bajo el mismo candado: ocho lectores a la
        vez no se pasan juntos del tope por haber preguntado antes de anotar.
        La primera que se queda sin preguntar lo dice en el registro, una vez
        por trabajo y no una por chat.
        """
        if self.tope_de_tokens_de_chat is None:
            return False
        with self._candado:
            if self._tokens_de_chat() < self.tope_de_tokens_de_chat:
                return False
            self.chats_sin_pedir += 1
            primera = self.chats_sin_pedir == 1
            gastados = self._tokens_de_chat()
        if primera:
            logger.warning(
                "se alcanzó el tope de %s tokens de chat de este trabajo (%s gastados): %s y los demás "
                "chats no se preguntan más",
                self.tope_de_tokens_de_chat,
                gastados,
                proveedor,
            )
        latido.pulso()
        return True

    def _de(self, proveedor: str) -> ConsumoDeProveedor:
        return self._por_proveedor.setdefault(proveedor, ConsumoDeProveedor())

    def peticion(
        self,
        proveedor: str,
        *,
        paginas: int = 0,
        tokens_entrada: int = 0,
        tokens_salida: int = 0,
        tokens_cache: int = 0,
    ) -> None:
        """Una petición que el proveedor atendió, con lo que dijo haber cobrado."""
        with self._candado:
            cuenta = self._de(proveedor)
            cuenta.peticiones += 1
            cuenta.paginas_facturadas += max(0, int(paginas or 0))
            cuenta.tokens_entrada += max(0, int(tokens_entrada or 0))
            cuenta.tokens_salida += max(0, int(tokens_salida or 0))
            cuenta.tokens_cache += max(0, int(tokens_cache or 0))
        # Cada petición que vuelve dice que el trabajo sigue vivo (2026-11-27):
        # los bucles de cientos de lecturas de la IA no anunciaban nada más y el
        # vigilante los daba por atascados (``application.latido``).
        latido.pulso()

    def rechazo(self, proveedor: str) -> None:
        """Un "más despacio" que se va a reintentar. No cobra, pero cuenta."""
        with self._candado:
            self._de(proveedor).rechazos += 1
        latido.pulso()

    def fallo(self, proveedor: str) -> None:
        """Una petición que se dio por perdida."""
        with self._candado:
            self._de(proveedor).fallos += 1
        latido.pulso()

    def fallo_del_ocr_local(self) -> None:
        """Una página que el OCR local no pudo leer y se escala al de pago."""
        with self._candado:
            self.ocr_local_fallido += 1
        latido.pulso()

    @property
    def vacio(self) -> bool:
        with self._candado:
            return not any(
                c.peticiones or c.rechazos or c.fallos for c in self._por_proveedor.values()
            )

    def as_dict(self) -> dict[str, object]:
        """Lo que viaja a la pantalla y al informe.

        Los totales van sumados por unidad y nunca entre unidades: las páginas
        facturadas del OCR no se suman a los tokens de un modelo de chat, porque
        no son la misma cosa ni cuestan lo mismo.
        """
        with self._candado:
            proveedores = {nombre: c.as_dict() for nombre, c in self._por_proveedor.items()}
            total = ConsumoDeProveedor()
            for c in self._por_proveedor.values():
                total.peticiones += c.peticiones
                total.paginas_facturadas += c.paginas_facturadas
                total.tokens_entrada += c.tokens_entrada
                total.tokens_salida += c.tokens_salida
                total.tokens_cache += c.tokens_cache
                total.rechazos += c.rechazos
                total.fallos += c.fallos
            fallido = self.ocr_local_fallido
            sin_pedir = self.chats_sin_pedir
            coste = (
                round(total.paginas_facturadas * self.precio_por_pagina, 4)
                if self.precio_por_pagina is not None
                else None
            )
        return {
            "proveedores": proveedores,
            **total.as_dict(),
            "tokens": total.tokens_entrada + total.tokens_salida,
            "coste_estimado": coste,
            "moneda": self.moneda,
            "ocr_local_fallido": fallido,
            # El tope de tokens de chat y lo que no se preguntó por él (2026-11-28).
            "tope_de_tokens_de_chat": self.tope_de_tokens_de_chat,
            "chats_sin_pedir": sin_pedir,
        }

    def aviso_del_tope_de_chat(self) -> str | None:
        """Lo que el informe del trabajo dice si el tope de tokens de chat dejó preguntas sin hacer; ``None`` si no."""
        with self._candado:
            sin_pedir = self.chats_sin_pedir
        if not sin_pedir:
            return None
        return (
            f"Se alcanzó el tope de {self.tope_de_tokens_de_chat} tokens de chat de este trabajo: "
            f"{sin_pedir} pregunta(s) a la IA no se hicieron; lo que dependía de ellas quedó como lo leyó "
            "el OCR y lo dudoso va a Revisión. Suba RESOLUTIONS_TOPE_TOKENS_DE_CHAT si hace falta."
        )


def anotar_uso_anthropic(consumo: Consumo | None, proveedor: str, message) -> None:
    """Lo que el SDK de Anthropic dice haber cobrado por un mensaje."""
    if consumo is None:
        return
    uso = getattr(message, "usage", None)
    consumo.peticion(
        proveedor,
        tokens_entrada=getattr(uso, "input_tokens", 0) or 0,
        tokens_salida=getattr(uso, "output_tokens", 0) or 0,
        tokens_cache=getattr(uso, "cache_read_input_tokens", 0) or 0,
    )


def anotar_uso_json(consumo: Consumo | None, proveedor: str, payload: dict) -> None:
    """Lo que un proveedor HTTP dice haber cobrado, en cualquiera de sus formas.

    Mistral y OpenAI lo llaman ``usage`` con ``prompt_tokens`` y
    ``completion_tokens``; Gemini lo llama ``usageMetadata`` con
    ``promptTokenCount`` y ``candidatesTokenCount``. Se leen las dos y se anota
    lo que haya; una respuesta sin cuenta se anota como una petición y cero
    tokens, que es lo que se sabe de ella.
    """
    if consumo is None:
        return
    uso = payload.get("usage") or payload.get("usageMetadata") or {}
    entrada = uso.get("prompt_tokens") or uso.get("promptTokenCount") or 0
    salida = uso.get("completion_tokens") or uso.get("candidatesTokenCount") or 0
    consumo.peticion(proveedor, tokens_entrada=entrada, tokens_salida=salida)
