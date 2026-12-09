"""Los listados de la corrida de carpeta: el recorrido del origen en orden de ruta y la raíz del destino.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas). ``folders`` reexporta cada nombre. ``en_orden_de_ruta``, que las
pruebas parchean para fingir un origen que se cae, se llama como
``listados.en_orden_de_ruta`` y se parchea aquí.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Full, Queue

from .modelo import CONSUMED_DIR, FolderError

logger = logging.getLogger(__name__)


def en_orden_de_ruta(raiz: Path, al_fallar: Callable[[OSError], None] | None = None):
    """Los PDF de ``raiz`` y sus subcarpetas, a medida que se leen, en orden de ruta.

    Orden de ruta, como el de antes de los lotes: archivos y subcarpetas de una
    carpeta mezclados por nombre -- «a.pdf», «b\\1.pdf», «c.pdf» --, que es lo
    que mantiene juntos los documentos de una caja. Se lee una carpeta cada vez,
    cuando le toca: nunca el árbol entero antes de empezar.

    Cada nivel con ``os.walk`` y no con ``rglob``: ``rglob`` se salta en
    silencio una subcarpeta que no se deja leer -- la red que parpadea, un
    permiso --; ``os.walk`` se la cuenta a ``al_fallar``. ``_procesados`` no se
    recorre: bajo MOVE los originales se apartan ahí.
    """

    def nivel(carpeta: str) -> list[tuple[str, bool]]:
        return _primer_nivel(carpeta, al_fallar)

    pila = [(str(raiz), iter(nivel(str(raiz))))]
    while pila:
        carpeta, entradas = pila[-1]
        siguiente = next(entradas, None)
        if siguiente is None:
            pila.pop()
            continue
        nombre, es_carpeta = siguiente
        ruta = os.path.join(carpeta, nombre)
        if es_carpeta:
            pila.append((ruta, iter(nivel(ruta))))
        else:
            yield Path(ruta)


def _primer_nivel(carpeta: str, al_fallar: Callable[[OSError], None] | None = None) -> list[tuple[str, bool]]:
    """Las subcarpetas y los PDF de ``carpeta``, sin entrar en ellas: cada nivel de ``en_orden_de_ruta``.

    Una sola definición del nivel -- con ``os.walk``, sin ``_procesados``, por
    nombre sin mayúsculas -- para el recorrido que empieza por lo pendiente y
    para ``en_orden_de_ruta``, que usa también la auditoría de cierre: con dos
    copias, cambiar una sola haría que el cuadre contara cosas distintas de lo
    recorrido (2026-11-26).
    """
    for _, subcarpetas, archivos in os.walk(carpeta, onerror=al_fallar):
        entradas = [(nombre, True) for nombre in subcarpetas if nombre != CONSUMED_DIR]
        entradas += [(nombre, False) for nombre in archivos if nombre.lower().endswith(".pdf")]
        return sorted(entradas, key=lambda entrada: entrada[0].lower())
    return []


class DestinoListado:
    """La raíz del destino de una corrida, listada una sola vez por recorrido del origen.

    El operador, 2026-11-26: «que no se demore mucho buscando los ya procesados
    para comenzar a procesar». Esa mañana cada equipo tardó de 3 a 28 min desde
    que se unió hasta su primer PDF, verificando uno a uno lo ya entregado que
    tenía delante. La raíz del destino de Magangué -- 29.480 carpetas NIC -- se
    lista entera en 2,9 s; con ella el recorrido sabe qué carpetas del origen no
    están en el destino y empieza por ellas, y qué PDF no tienen constancia que
    leer porque la carpeta de la raíz donde iría no existe (el carril rápido de
    ``_repartir``).

    Sólo la raíz: una carpeta cuyo padre no existe, no existe; si la de la raíz
    sí está, lo de dentro lo dice la constancia, como siempre. Listar además
    cada carpeta que ya está, una tras otra en el hilo que verifica, salía más
    caro que verificarlas en paralelo: con 2.000 cajas de un PDF y 6 ms por
    listado, el recorrido entero pasaba de 2,1 a 16,2 s (banco del 2026-11-26).
    Sin mayúsculas, como Windows y SMB: así puede salir «está» de más, nunca
    «no está» de más. Lo que no se puede saber es ``None``, y quien pregunta
    verifica como antes.

    Vale mientras dura un recorrido: lo que esta corrida entrega después no
    cambia nada, porque lo que ya tomó se salta (``seen``). Con otros equipos,
    ``_tomar_el_pdf`` reclama cada PDF y vuelve a mirar su constancia antes de
    leerlo; sin ellos, en el destino sólo escribe esta corrida.
    """

    def __init__(self, destino: Path) -> None:
        self.destino = destino
        #: Los PDF que el recorrido mandó por el carril rápido, hasta que ``_repartir`` los decide.
        self.sin_carpeta: set[str] = set()
        self._cerrojo = threading.Lock()
        self._mirada = False
        self._nombres: frozenset[str] | None = None
        self._existe = True

    def nombres_de_la_raiz(self) -> frozenset[str] | None:
        """Los nombres de la raíz del destino, sin mayúsculas: vacío si no existe, ``None`` si no se pudo listar."""
        with self._cerrojo:
            if not self._mirada:
                self._nombres, self._existe = self._listar()
                self._mirada = True
            return self._nombres

    def existe(self, ruta: Path) -> bool | None:
        """Si ``ruta`` está en el destino: ``False`` si seguro que no, ``True`` si es de la raíz y está, ``None`` si no se sabe."""
        try:
            partes = ruta.relative_to(self.destino).parts
        except ValueError:
            return None
        nombres = self.nombres_de_la_raiz()
        if nombres is None:
            return None
        if not partes:
            return self._existe
        if partes[0].lower() not in nombres:
            return False
        return True if len(partes) == 1 else None

    def _listar(self) -> tuple[frozenset[str] | None, bool]:
        try:
            with os.scandir(self.destino) as entradas:
                return frozenset(entrada.name.lower() for entrada in entradas), True
        except (FileNotFoundError, NotADirectoryError):
            return frozenset(), False
        except Exception as error:  # noqa: BLE001 - sin saberlo, se verifica como antes
            logger.warning("no se pudo listar el destino %s para empezar por lo pendiente: %s", self.destino, error)
            return None, True


#: Lo que deja el hilo del listado del origen al acabar, y lo que da
#: ``_ListadoEnSuHilo.siguiente`` si se cumple la espera sin nada nuevo.
_FIN_DEL_LISTADO = object()


_NADA_TODAVIA = object()


class _EsperaSinAvance:
    """Cuánto lleva una espera de la corrida compartida sin que nada cambie (2026-11-28).

    ``vencida`` anota lo que se ve: si cambió, o si ``avanza``, el reloj vuelve
    a empezar. Dice si pasó ``tope`` sin ningún cambio.
    """

    def __init__(self, tope: float) -> None:
        self.tope = tope
        self._visto: object = None
        self._desde = time.monotonic()

    def vencida(self, visto: object, *, avanza: bool = False) -> bool:
        ahora = time.monotonic()
        if avanza or visto != self._visto:
            self._visto, self._desde = visto, ahora
            return False
        return ahora - self._desde >= self.tope


def _lo_que_cambia(id_: str, latido: Mapping[str, object]) -> tuple:
    """Del latido de un equipo, lo que cambia cuando trabaja: lo hecho, lo que tiene en curso y su estado."""
    return (id_, latido.get("hechos"), latido.get("en_curso_n"), tuple(latido.get("en_curso") or ()), latido.get("estado"))


@dataclass(frozen=True, slots=True)
class _FalloDelListado:
    """Lo que falló al listar el origen: sale por quien lee, detrás de lo ya listado."""

    error: Exception


class _ListadoEnSuHilo:
    """Los PDF del origen, listados en un hilo propio mientras quien los pide verifica los de antes.

    Recorrer y verificar iban en serie, en el mismo hilo: cada lote de
    constancias paraba el listado del origen, y cada listado -- 21 ms por
    carpeta de Magangué -- paraba la verificación (2026-11-26). Aquí el listado
    llena una cola acotada -- ``tope`` PDF, uno o dos lotes: la memoria no se
    llena de rutas -- y quien verifica la vacía con ``siguiente``. Lo que falle
    al listar sale por ``siguiente`` en su orden, detrás de lo ya listado.
    ``cerrar`` lo detiene: lo que tenía por delante se tira, y el hilo se va en
    cuanto vuelve del listado en que estaba.

    Si el hilo lleva ``SEGUNDOS_SIN_NADA`` sin dar nada y sigue vivo -- colgado
    en un listado de la red que no vuelve --, ``siguiente`` da el fallo del
    listado (``TimeoutError``, un fallo de la red) en vez de esperarlo para
    siempre: el recorrido se reintenta como cuando la unidad se desconecta
    (2026-11-28).
    """

    #: Lo más que se espera a que el listado dé algo: una carpeta de red tarda
    #: 21 ms en listarse, así que diez minutos sin un solo PDF es un listado colgado.
    SEGUNDOS_SIN_NADA = 600.0

    def __init__(self, fuente: Iterator, *, tope: int) -> None:
        self._cola: Queue = Queue(maxsize=max(1, tope))
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._listar, args=(fuente,), name="recorrido-del-origen", daemon=True)
        self._hilo.start()

    def _listar(self, fuente: Iterator) -> None:
        final: object = _FIN_DEL_LISTADO
        try:
            for elemento in fuente:
                if not self._poner(elemento):
                    return
        except Exception as error:  # noqa: BLE001 - sale por quien lee, en su orden
            final = _FalloDelListado(error)
        finally:
            # Lo que listaba, cerrado: los listados de la red pedidos por delante se cancelan.
            cerrar = getattr(fuente, "close", None)
            if cerrar is not None:
                with contextlib.suppress(Exception):
                    cerrar()
        self._poner(final)

    def _poner(self, elemento: object) -> bool:
        while not self._parar.is_set():
            try:
                self._cola.put(elemento, timeout=0.2)
                return True
            except Full:
                continue
        return False

    def siguiente(self, espera: float | None = None) -> object:
        """Lo siguiente: un (ruta, huella), ``_FIN_DEL_LISTADO`` o un ``_FalloDelListado``.

        Con ``espera``, como mucho esos segundos: pasados sin nada, ``_NADA_TODAVIA``.
        Sin ella, como mucho ``SEGUNDOS_SIN_NADA``: pasados, el fallo del listado.
        """
        desde = time.monotonic()
        limite = None if espera is None else desde + espera
        while True:
            paso = 0.5 if limite is None else min(0.5, max(0.0, limite - time.monotonic()))
            try:
                return self._cola.get(timeout=paso)
            except Empty:
                pass
            if limite is not None and time.monotonic() >= limite:
                return _NADA_TODAVIA
            if not self._hilo.is_alive() and self._cola.empty():
                # Se fue sin decir nada (no debería pasar): se recorre otra vez.
                return _FalloDelListado(FolderError("El listado del origen se cortó sin terminar"))
            if time.monotonic() - desde >= self.SEGUNDOS_SIN_NADA:
                # Vivo y callado: un listado de la red que no vuelve. Se abandona
                # (``cerrar`` lo para cuando vuelva) y se recorre otra vez.
                return _FalloDelListado(
                    TimeoutError(
                        f"El listado del origen lleva {self.SEGUNDOS_SIN_NADA / 60:.0f} min sin dar nada: "
                        "la red no contesta"
                    )
                )

    def cerrar(self) -> None:
        """Detiene el listado y tira lo que tenía por delante."""
        self._parar.set()
        with contextlib.suppress(Empty):
            while True:
                self._cola.get_nowait()
