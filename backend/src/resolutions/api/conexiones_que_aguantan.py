"""Que un cliente que se va a mitad de la conexión no deje al servicio sordo.

En Windows uvicorn corre sobre el ``ProactorEventLoop`` de asyncio. Cuando un
cliente -- la pantalla, el proxy de Vite, el sondeo de salud que se cansó de
esperar -- corta la conexión mientras el servicio la está aceptando, el
``accept`` falla con «WinError 64: El nombre de red especificado ya no está
disponible». La biblioteca estándar (``proactor_events._start_serving``, 3.14.7)
lo registra como «Accept failed on a socket» y **cierra el socket que escucha**:
el proceso sigue vivo y los documentos siguen leyéndose, pero nadie más puede
conectarse. El 2026-12-07 el puerto 8000 quedó sin ``LISTEN`` a las 10:56:40 y
la pantalla se quedó sin servicio hasta reiniciarlo.

``aguantar_los_accept`` envuelve el ``accept`` del proactor: si falla por el
cliente, se vuelve a esperar al siguiente y el socket sigue abierto. Cualquier
otro error sigue su camino de siempre. Y como el aviso que acompaña a ese fallo
-- «Task exception was never retrieved» de ``accept_coro`` -- ya no significa
nada, se registra en DEBUG y no en ERROR.
"""

from __future__ import annotations

import asyncio
import logging
import sys

logger = logging.getLogger(__name__)

#: Los errores de un ``accept`` que son del cliente que se fue, no del socket:
#: ERROR_NETNAME_DELETED (64), ERROR_CONNECTION_ABORTED (1236), WSAECONNABORTED
#: (10053) y WSAECONNRESET (10054).
ERRORES_DEL_CLIENTE = frozenset({64, 1236, 10053, 10054})


def es_del_cliente(error: BaseException | None) -> bool:
    return isinstance(error, OSError) and getattr(error, "winerror", None) in ERRORES_DEL_CLIENTE


def aguantar_los_accept(loop: asyncio.AbstractEventLoop) -> bool:
    """Envuelve el ``accept`` del proactor de ``loop``. Devuelve si lo envolvió.

    Fuera de Windows, o con otro bucle, no hace nada. Hay que llamarlo antes de
    que el servidor empiece a escuchar: uvicorn abre el socket después del
    ``lifespan``.
    """
    proactor_loop = getattr(asyncio, "ProactorEventLoop", None)
    if sys.platform != "win32" or proactor_loop is None or not isinstance(loop, proactor_loop):
        return False
    proactor = getattr(loop, "_proactor", None)
    if proactor is None or getattr(proactor, "_aguanta_los_accept", False):
        return False
    original = proactor.accept

    def accept(listener):
        resultado = loop.create_future()

        def intentar() -> None:
            try:
                interno = original(listener)
            except BaseException as error:  # noqa: BLE001 - se entrega a quien espera
                if not resultado.done():
                    resultado.set_exception(error)
                return
            interno.add_done_callback(recoger)
            resultado.add_done_callback(lambda r: interno.cancel() if r.cancelled() else None)

        def recoger(interno) -> None:
            if resultado.done():
                # Nadie lo espera ya (el servidor cerró): la conexión que haya
                # llegado se cierra en vez de quedar colgada.
                if not interno.cancelled() and interno.exception() is None:
                    interno.result()[0].close()
                return
            if interno.cancelled():
                resultado.cancel()
                return
            error = interno.exception()
            if error is None:
                resultado.set_result(interno.result())
            elif es_del_cliente(error) and listener.fileno() != -1:
                logger.debug("un cliente se fue mientras se aceptaba su conexión: %s", error)
                intentar()
            else:
                resultado.set_exception(error)

        intentar()
        return resultado

    proactor.accept = accept
    proactor._aguanta_los_accept = True
    _sin_el_aviso_del_cliente_que_se_fue(loop)
    return True


def _sin_el_aviso_del_cliente_que_se_fue(loop: asyncio.AbstractEventLoop) -> None:
    """El fallo del cliente ya atendido baja a DEBUG; todo lo demás, como siempre."""
    anterior = loop.get_exception_handler()

    def manejar(loop: asyncio.AbstractEventLoop, contexto: dict) -> None:
        if es_del_cliente(contexto.get("exception")):
            logger.debug("%s: %s", contexto.get("message"), contexto.get("exception"))
            return
        if anterior is not None:
            anterior(loop, contexto)
        else:
            loop.default_exception_handler(contexto)

    loop.set_exception_handler(manejar)
