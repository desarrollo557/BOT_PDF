"""Poder parar el trabajo que ya está corriendo.

Un documento de cuatrocientas páginas tarda minutos, y en ese rato el operador
puede darse cuenta de que subió el archivo equivocado, o de que necesita la
máquina para otra cosa. Hasta ahora la única salida era esperar.

Parar de verdad no es matar el proceso. Un worker abatido a mitad de una
escritura deja archivos a medias que nadie sabe si están completos, y deja al
resto del lote sin quien le informe. Lo que se hace aquí es lo contrario: el
trabajo pregunta, entre una página y la siguiente, si debe seguir. Entre páginas
no hay nada a medio escribir, así que ése es el único sitio donde parar es
seguro -- y también el único donde reanudar significa continuar y no empezar de
nuevo.

El precio es que la orden no es instantánea: tarda lo que tarde la página en
curso, que en un escaneo con OCR es alrededor de un segundo. A cambio, lo que
quedó escrito está entero y el sistema puede decir exactamente por dónde iba.
"""

from __future__ import annotations

import time
from enum import StrEnum
from typing import Protocol, runtime_checkable


class RunState(StrEnum):
    """En qué situación está un trabajo que ya empezó."""

    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class Cancelled(Exception):
    """El operador canceló el trabajo.

    No es un error del documento ni del sistema: es una decisión, y se propaga
    como excepción sólo porque es la forma de abandonar el trabajo desde donde
    se esté sin dejar nada a medio hacer.
    """


#: Cada cuánto vuelve a preguntar un trabajo en pausa. Una décima es imperceptible
#: para quien pulsa "reanudar" y no cuesta nada: son diez consultas por segundo a
#: una variable compartida mientras nadie está trabajando.
POLL_SECONDS = 0.1


@runtime_checkable
class RunControl(Protocol):
    """Lo que el trabajo consulta para saber si sigue.

    Deliberadamente diminuto: una sola llamada, en un solo sitio del bucle. Un
    control con más superficie acabaría consultándose a mitad de una escritura,
    que es justo donde no se puede parar.
    """

    def check(self) -> None:
        """Sigue, espera o abandona.

        Devuelve normalmente si el trabajo debe continuar; bloquea mientras esté
        en pausa; y levanta :class:`Cancelled` si se canceló.
        """
        ...


class NullRunControl:
    """El que no para nunca. Es el que se usa cuando nadie está mirando."""

    def check(self) -> None:
        return None


class FlagRunControl:
    """Un control sobre algo que dice, cada vez que se le pregunta, cómo está.

    La fuente es una función y no un valor porque el trabajo corre en otro
    proceso: lo que hay al otro lado es un diccionario compartido, y hay que
    volver a consultarlo cada vez para ver lo que el operador acaba de decidir.
    """

    def __init__(self, read_state, poll_seconds: float = POLL_SECONDS) -> None:
        self._read_state = read_state
        self._poll = poll_seconds

    def check(self) -> None:
        while True:
            state = self._state()
            if state is RunState.CANCELLED:
                raise Cancelled("el operador canceló el trabajo")
            if state is not RunState.PAUSED:
                return
            time.sleep(self._poll)

    def _state(self) -> RunState:
        try:
            raw = self._read_state()
        except Exception:  # noqa: BLE001 - perder el canal no detiene el trabajo
            # Si el control deja de responder, el trabajo sigue. Es la única
            # opción honesta: pararlo por no poder preguntar sería perder el
            # documento por un fallo de la telemetría.
            return RunState.RUNNING
        try:
            return RunState(str(raw))
        except ValueError:
            return RunState.RUNNING


# -- esperar sin dejar de escuchar --------------------------------------------
#
# Preguntar entre página y página no basta cuando lo que se espera es otro
# hilo: una lectura de la IA tarda lo que tarde el proveedor -- a veces medio
# minuto --, y mientras el hilo principal está en ``futuro.result()`` nadie
# atiende la orden. Y al cancelar dentro de ``with ThreadPoolExecutor``, la
# salida del bloque esperaba a todo lo encolado: las cuarenta páginas que
# faltaban se leían -- y las de pago se pagaban -- antes de parar.
#
# Lo que sigue arregla las dos cosas: se espera a ratos cortos preguntando
# entre uno y otro, y al salir por una cancelación se descarta la cola. Lo que
# ya estaba en vuelo termina solo en su hilo y su resultado no se usa.

#: Cada cuánto se pregunta mientras se espera a otro hilo.
ESPERA_ENTRE_CONSULTAS = 0.2

#: Cuánto puede pasar sin que vuelva ninguna lectura antes de dar el documento
#: por atascado. Ninguna espera es sin tope: una lectura de Tesseract tiene su
#: propio límite y se mata, una de la IA reintenta unos minutos y se rinde; si
#: aun así un hilo no vuelve -- el 2026-10-19 cinco libros de actas de grado se
#: quedaron con todas sus páginas leídas en «Leyendo lo que falta», sin un
#: error y sin avanzar --, a los quince minutos el documento falla diciendo por
#: qué, y la carpeta lo vuelve a intentar al final en vez de quedarse parada.
TOPE_SIN_NOVEDAD = 15 * 60.0


class LecturaAtascada(TimeoutError):
    """Una lectura en otro hilo que no volvió en ``TOPE_SIN_NOVEDAD`` segundos."""

    #: El mensaje ya está escrito para quien opera.
    para_el_operador = True

    def __init__(self, segundos: float | str) -> None:
        # También con el texto ya hecho: así la reconstruye pickle cuando viaja
        # del proceso del worker al del servicio.
        texto = (
            segundos
            if isinstance(segundos, str)
            else (
                f"Una lectura (OCR o IA) lleva {segundos / 60:.0f} minutos sin volver y el "
                "documento se dio por atascado. Se volverá a intentar al final de la carpeta; "
                "si se repite, revise el PDF o la conexión con el proveedor."
            )
        )
        super().__init__(texto)


def _tope(tope: float | None) -> float:
    return TOPE_SIN_NOVEDAD if tope is None else tope


def aguardar(futuro, control: RunControl, *, tope: float | None = None) -> None:
    """Espera a que el futuro termine, atendiendo la cancelación mientras tanto.

    Si en ``tope`` segundos no termina, lanza ``LecturaAtascada``.
    """
    from concurrent.futures import wait

    limite = _tope(tope)
    inicio = time.monotonic()
    while not futuro.done():
        control.check()
        if time.monotonic() - inicio > limite:
            futuro.cancel()
            raise LecturaAtascada(limite)
        wait([futuro], timeout=ESPERA_ENTRE_CONSULTAS)
    control.check()


def completados(futuros, control: RunControl, *, tope: float | None = None):
    """Como ``as_completed``, pero preguntando al control mientras espera.

    Si pasan ``tope`` segundos sin que termine ninguno, lanza ``LecturaAtascada``.
    """
    from concurrent.futures import FIRST_COMPLETED, wait

    limite = _tope(tope)
    pendientes = set(futuros)
    ultima_novedad = time.monotonic()
    while pendientes:
        control.check()
        listos, pendientes = wait(
            pendientes, timeout=ESPERA_ENTRE_CONSULTAS, return_when=FIRST_COMPLETED
        )
        if listos:
            ultima_novedad = time.monotonic()
        elif time.monotonic() - ultima_novedad > limite:
            for futuro in pendientes:
                futuro.cancel()
            raise LecturaAtascada(limite)
        yield from listos


def alguno_listo(futuros, control: RunControl, *, tope: float | None = None) -> set:
    """Como ``wait(..., FIRST_COMPLETED)``, pero preguntando al control mientras espera.

    Si en ``tope`` segundos no termina ninguno, lanza ``LecturaAtascada``.
    """
    from concurrent.futures import FIRST_COMPLETED, wait

    limite = _tope(tope)
    inicio = time.monotonic()
    while True:
        control.check()
        listos, _ = wait(
            list(futuros), timeout=ESPERA_ENTRE_CONSULTAS, return_when=FIRST_COMPLETED
        )
        if listos:
            return listos
        if time.monotonic() - inicio > limite:
            for futuro in futuros:
                futuro.cancel()
            raise LecturaAtascada(limite)


#: Cuántas lecturas puede tener en vuelo un documento cuando cada una espera un
#: turno que ya se reparte entre todos los procesos: el de Tesseract (núcleos
#: − 1, por archivo de turnos) o el de la IA (``RESOLUTIONS_IA_A_LA_VEZ``).
#: El planificador le da a cada documento los hilos que le tocan **cuando
#: empieza**, y no los cambia: el 2026-12-04 a las 11:00 empezaron ocho libros a
#: la vez y cada uno se quedó con uno. Una hora después corrían tres, con la
#: CPU al 42 % y los turnos de IA casi libres, y el libro manuscrito UPD3859716
#: seguía leyendo de a una hoja (14 s cada una, casi todo esperando a Mistral)
#: y UPD3859702 releía 401 hojas con un solo Tesseract. Lo que espera un turno
#: no gasta CPU mientras espera, y el turno ya pone el tope de la máquina.
HILOS_QUE_ESPERAN_TURNO = 6


def hilos_que_esperan_turno(propios: int) -> int:
    """Los hilos de una lectura que espera su turno (OCR o IA): los del reparto o, si son menos, los de la espera."""
    return max(1, propios, HILOS_QUE_ESPERAN_TURNO)


def mapear(pool, funcion, elementos, control: RunControl) -> list:
    """Como ``list(pool.map(...))``, pero preguntando al control mientras espera."""
    futuros = [pool.submit(funcion, elemento) for elemento in elementos]
    resultados = []
    for futuro in futuros:
        aguardar(futuro, control)
        resultados.append(futuro.result())
    return resultados


class hilos:  # noqa: N801 - se usa como ``with hilos(8) as pool``
    """Un ``ThreadPoolExecutor`` que, si se sale por una excepción, no espera la cola.

    Al terminar bien espera a todos, como el de siempre. Al salir por una
    cancelación -- o por cualquier error -- descarta lo encolado y no espera lo
    que está en vuelo: el trabajo para ya, no cuando acaben las páginas que
    faltaban.
    """

    def __init__(self, max_workers: int) -> None:
        from concurrent.futures import ThreadPoolExecutor

        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def __enter__(self):
        return self._pool

    def __exit__(self, tipo, _valor, _traza) -> None:
        if tipo is None:
            self._pool.shutdown(wait=True)
        else:
            self._pool.shutdown(wait=False, cancel_futures=True)
