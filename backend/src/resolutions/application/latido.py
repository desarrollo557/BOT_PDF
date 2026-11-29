"""El latido de un trabajo: cada petición que termina dice que el trabajo sigue vivo (2026-11-27).

El operador, 2026-11-27, con «ACTAS DE GRADO» de Odontología en «OCR + IA»:
«de vez en cuando se traba: Sin novedades desde hace 10 min», y pidió «que no se
trabe por falta de petición o algo; un sistema que cubra todos los escenarios».

No estaba trabado. La etapa «asegurando el nombre de 124 graduado(s)» anuncia
una noticia al empezar y después hace una petición a la IA por graduado, de 4 a
10 segundos cada una (el registro del contenedor iba por la 601 de un solo
libro), sin decir nada más. El vigilante (``api/ejecucion._esperar``) mide el
silencio desde la última noticia: a los 10 minutos la pantalla decía «sin
novedades» y a los 20 daba el libro por atascado y lo mandaba a reintentar al
final, tirando lo hecho.

Aquí está el latido. El trabajo lo enciende al empezar en su proceso
(``activar``), y lo llaman desde abajo quienes hacen trabajo de verdad:

* cada petición que un proveedor atendió, rechazó o dio por perdida
  (``application.consumo.Consumo``);
* cada lectura de Tesseract;
* cada página que se renderiza.

Cada llamada de ``pulso`` le dice al servicio «sigo vivo» sin cambiar la etapa
que ve el operador. Así sirve en todas las habilidades sin tocar cada bucle.

Lo que de verdad se cuelga -- una petición que no vuelve, una página que el
lector no suelta, una expresión regular sin fin -- no late, y el vigilante lo
sigue cortando como antes. Cada petición tiene su tiempo límite en su adaptador.

Un proceso del pool atiende un trabajo a la vez, así que el latido es del
proceso: lo comparten los hilos que abre el trabajo (las lecturas en paralelo
de la IA) sin pasarlo de mano en mano.

**La petición en vuelo también late** (2026-11-28, ``en_vuelo``). Una consulta
de chat a Mistral -- el lector del estudiante, el juez del nombre -- tarda de 7
a 60 s, y el latido de ``Consumo.peticion`` llega sólo al volver: la pantalla
decía «el proceso parece bloqueado» con la petición en el aire. Mientras el
adaptador espera la respuesta, un hilo late cada ``INTERVALO_EN_VUELO``
segundos, y se apaga al volver la respuesta o la excepción. Hasta un tope: la
petición que pasa de su propio tiempo límite ya no late, y el vigilante la
sigue viendo callada, como antes.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

#: Cada cuánto, como mucho, sale un latido: una noticia cada pocos segundos
#: basta para el vigilante y no llena la cola de avance con cientos por minuto.
INTERVALO = 5.0

_cerrojo = threading.Lock()
_avisar: Callable[[], None] | None = None
_ultimo = 0.0


def activar(avisar: Callable[[], None]) -> None:
    """Enciende el latido del trabajo que empieza en este proceso: ``avisar`` manda la noticia."""
    global _avisar, _ultimo
    with _cerrojo:
        _avisar = avisar
        _ultimo = 0.0


def desactivar() -> None:
    """Lo apaga al terminar el trabajo: el siguiente del mismo proceso enciende el suyo."""
    global _avisar
    with _cerrojo:
        _avisar = None


def pulso() -> None:
    """El trabajo sigue vivo: avisa, como mucho una vez cada ``INTERVALO`` segundos.

    Nunca lanza: un aviso que falla no puede tumbar la lectura que lo dio.
    """
    global _ultimo
    with _cerrojo:
        avisar = _avisar
        ahora = time.monotonic()
        if avisar is None or ahora - _ultimo < INTERVALO:
            return
        _ultimo = ahora
    try:
        avisar()
    except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
        return


# -- la petición en vuelo ------------------------------------------------------------

#: Cada cuántos segundos late una petición mientras espera su respuesta. Por
#: debajo de ``INTERVALO``, que es quien manda: con 3 s sale un latido cada 6
#: como mucho, muy lejos de los 45 s en que la pantalla empieza a decir «lento»
#: (``api/jobs.SEGUNDOS_PARA_LENTO``).
INTERVALO_EN_VUELO = 3.0


def _activo() -> bool:
    with _cerrojo:
        return _avisar is not None


@contextmanager
def en_vuelo(
    *,
    tope: float | None = None,
    sigue: Callable[[], object] | None = None,
    intervalo: float | None = None,
    pulsar: Callable[[], None] | None = None,
) -> Iterator[None]:
    """Mientras dura el bloque -- una petición HTTP en el aire --, el trabajo late cada ``intervalo`` segundos.

    El latido sale de un hilo propio de la petición (un ``Event`` por bloque, sin
    identificar hilos), que se apaga y se recoge al salir del bloque, con la
    respuesta o con la excepción, ``Cancelled`` incluida. Deja de latir antes:

    * pasados ``tope`` segundos: la petición que pasa de su tiempo límite ya
      no está esperando una respuesta, está colgada, y el vigilante tiene que
      verla callada;
    * si ``sigue`` -- el control del trabajo, que levanta ``Cancelled`` si el
      operador lo detuvo -- lanza: un trabajo cancelado no se hace pasar por
      vivo. Su ``Cancelled`` no sube desde este hilo; lo levanta el trabajo en
      su próxima consulta.

    Sin un trabajo encendido (``activar``) y sin ``pulsar`` no se abre ningún
    hilo. ``pulsar`` es lo que se llama en cada latido; por omisión, ``pulso``.
    ``intervalo``, por omisión ``INTERVALO_EN_VUELO``, leído al entrar.
    """
    latir = pulsar or pulso
    if pulsar is None and not _activo():
        yield
        return
    cada = INTERVALO_EN_VUELO if intervalo is None else intervalo
    parar = threading.Event()
    desde = time.monotonic()

    def latiendo() -> None:
        while not parar.wait(cada):
            if tope is not None and time.monotonic() - desde > tope:
                return
            if sigue is not None:
                try:
                    sigue()
                except BaseException:  # noqa: BLE001 - cancelado o sin control: deja de latir, nada más
                    return
                if parar.is_set():
                    return
            try:
                latir()
            except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
                return

    hilo = threading.Thread(target=latiendo, name="latido-en-vuelo", daemon=True)
    hilo.start()
    try:
        yield
    finally:
        parar.set()
        # ``wait`` vuelve en cuanto se pone la bandera y el hilo sale enseguida.
        # Si está dentro de ``sigue`` -- el control en pausa lo retiene hasta
        # reanudar o cancelar --, no se le espera más de un intervalo: es un
        # hilo demonio y sale solo en cuanto el control lo suelta.
        hilo.join(timeout=cada)
