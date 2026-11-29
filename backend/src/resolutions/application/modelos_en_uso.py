"""Los modelos adoptados, a mano de quien procesa, y lo que el trabajo deja para que aprendan (2026-11-28).

Dos cosas por proceso del pool, como el latido (``application/latido.py``): un
proceso atiende un trabajo a la vez, así que lo que aquí se guarda es del
trabajo en curso y lo comparten los hilos que él abre, sin pasarlo de mano en
mano por cada habilidad.

1. **Los modelos activos.** El trabajo enciende al empezar un ``cargador``
   (``activar``) que trae, por su nombre, la versión adoptada de cada modelo
   (``adapters/almacen_de_modelos.py``). Quien sabe decidir con uno -- el
   revisor de nombres, el de cortes, el orden de las fechas de un libro -- lo
   pide con ``activo``; sin cargador, o sin versión adoptada, no hay modelo y
   todo sigue como siempre. Nunca lanza.
2. **Las muestras para aprender.** Lo que el trabajo ve y decide -- el texto de
   sus hojas, los rasgos de sus costuras -- se apunta con ``anotar`` y viaja
   en el informe (``entregar``) al servicio, que lo guarda para el
   entrenamiento del cierre de la corrida.

Y el **rastro**: cada decisión de un modelo se cuenta (``contar_uso``) y se
dice con sus palabras -- «decidido por el modelo nombres v3 con confianza
0,93» --, en las observaciones de lo que tocó y en el informe del trabajo.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModeloActivo:
    """La versión adoptada de un modelo, ya construida."""

    nombre: str
    version: int
    modelo: object


_cerrojo = threading.Lock()
_cargador: Callable[[str], ModeloActivo | None] | None = None
_cargados: dict[str, ModeloActivo | None] = {}
_muestras: dict[str, list] | None = None
_usos: dict[str, dict] = {}


def activar(cargador: Callable[[str], ModeloActivo | None] | None, *, recoger: bool = True) -> None:
    """Enciende los modelos del trabajo que empieza en este proceso y, con ``recoger``, la recogida de muestras."""
    global _cargador, _muestras
    with _cerrojo:
        _cargador = cargador
        _cargados.clear()
        _usos.clear()
        _muestras = {} if recoger else None


def desactivar() -> None:
    """Los apaga al terminar el trabajo: el siguiente del mismo proceso enciende los suyos."""
    global _cargador, _muestras
    with _cerrojo:
        _cargador = None
        _cargados.clear()
        _usos.clear()
        _muestras = None


def activo(nombre: str) -> ModeloActivo | None:
    """La versión adoptada del modelo, o ``None``. Se carga una vez por trabajo y nunca lanza."""
    with _cerrojo:
        if nombre in _cargados:
            return _cargados[nombre]
        cargador = _cargador
    if cargador is None:
        return None
    try:
        modelo = cargador(nombre)
    except Exception:  # noqa: BLE001 - sin modelo se procesa como siempre
        logger.warning("no se pudo cargar el modelo %s; se sigue sin él", nombre, exc_info=True)
        modelo = None
    with _cerrojo:
        _cargados[nombre] = modelo
    return modelo


def _confianza(valor: float) -> str:
    return f"{valor:.2f}".replace(".", ",")


def rastro(modelo: ModeloActivo, confianza: float) -> str:
    """«decidido por el modelo nombres v3 con confianza 0,93»."""
    return f"decidido por el modelo {modelo.nombre} v{modelo.version} con confianza {_confianza(confianza)}"


def contar_uso(modelo: ModeloActivo, *, decidio: bool) -> None:
    """Una consulta al modelo en este trabajo; ``decidio`` si su decisión se aplicó."""
    with _cerrojo:
        suyo = _usos.setdefault(modelo.nombre, {"version": modelo.version, "consultas": 0, "decisiones": 0})
        suyo["consultas"] += 1
        if decidio:
            suyo["decisiones"] += 1


def usos() -> dict[str, dict]:
    """Qué modelos se consultaron en este trabajo y cuántas veces decidieron."""
    with _cerrojo:
        return {nombre: dict(uso) for nombre, uso in _usos.items()}


def anotar(tipo: str, dato: dict) -> None:
    """Una muestra para aprender («formato», «costura»); nada si el trabajo no las recoge."""
    with _cerrojo:
        if _muestras is not None:
            _muestras.setdefault(tipo, []).append(dato)


def entregar() -> dict[str, list]:
    """Lo recogido en el trabajo, y vacía la bolsa."""
    global _muestras
    with _cerrojo:
        salida = _muestras or {}
        _muestras = {} if _muestras is not None else None
        return salida
