"""El disparo del aprendizaje automático al cerrar cada corrida, y su estado para la pantalla (2026-11-28).

El operador eligió que los modelos aprendan **al terminar cada corrida**: aquí
se lanza el entrenador (``application/entrenador.py``) cuando la corrida de
carpeta cierra (``api/folders.py``), en el equipo que cierra -- el principal de
una corrida compartida (``pc-principal-y-velocidad``) --, y nunca dos a la vez.

**Nunca frena ni tumba la corrida:** el entrenamiento corre en un hilo de fondo
que el cierre no espera; si no se puede lanzar, se dice en el log y la corrida
termina igual. Lo que hace cada modelo, su tiempo tope y su adopción son del
entrenador.

Antes de lanzarlo se apunta si la auditoría de cierre dejó la corrida dentro del
margen: las costuras de una corrida así son etiquetas buenas para el modelo de
costuras (``adapters/muestras_para_aprender.py``).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from ..adapters.almacen_de_modelos import AlmacenDeModelos
from ..adapters.fuentes_para_aprender import FuentesEnDisco
from ..adapters.memoria_de_lecturas import MemoriaDeLecturas
from ..adapters.muestras_para_aprender import MuestrasParaAprender
from ..adapters.padron_jsonl import PadronEnArchivo
from ..application.entrenador import Entrenador, Lanzamiento, lanzar_en_segundo_plano
from .settings import Settings

logger = logging.getLogger(__name__)

#: La etapa de cierre que deja una corrida dentro del margen: «Terminado», sin
#: errores en la muestra de la auditoría (``api/auditoria.etapa_de``).
ETAPA_BUENA = "Terminado"

_cerrojo = threading.Lock()
_ultimo: Lanzamiento | None = None


def entrenador_de(settings: Settings) -> Entrenador:
    """El entrenador con las fuentes y el almacén de la carpeta de datos."""
    fuentes = FuentesEnDisco(
        memoria=MemoriaDeLecturas(settings.memoria_de_lecturas_path),
        padron=PadronEnArchivo(settings.padron_path),
        muestras=MuestrasParaAprender(settings.muestras_para_aprender_path),
        inventario=settings.ledger_path,
    )
    return Entrenador(AlmacenDeModelos(settings.modelos_dir), fuentes)


def disparar(
    settings: Settings,
    corrida: str | None,
    *,
    etapa: str | None = None,
    fabricar: Callable[[Settings], Entrenador] | None = None,
) -> Lanzamiento | None:
    """Lanza el entrenamiento de fondo al cerrar una corrida. Nunca lanza una excepción ni espera.

    ``fabricar`` cambia el entrenador -- en las pruebas, uno con un lector
    falso --. Devuelve el lanzamiento, o ``None`` si está apagado o ya hay uno.
    """
    global _ultimo
    if not getattr(settings, "aprender_al_cerrar", True):
        return None
    try:
        if corrida:
            MuestrasParaAprender(settings.muestras_para_aprender_path).marcar_corrida(
                corrida, buena=etapa == ETAPA_BUENA, etapa=etapa, fecha=datetime.now().isoformat(timespec="seconds")
            )
        with _cerrojo:
            if _ultimo is not None and _ultimo.en_curso:
                logger.info("ya hay un entrenamiento en curso (%s): no se lanza otro", _ultimo.corrida)
                return None
            entrenador = (fabricar or entrenador_de)(settings)
            _ultimo = lanzar_en_segundo_plano(entrenador, corrida)
            logger.info("aprendizaje automático: entrenando los modelos al cerrar la corrida %s", corrida)
            return _ultimo
    except Exception:  # noqa: BLE001 - aprender nunca tumba el cierre de una corrida
        logger.warning("no se pudo lanzar el entrenamiento al cerrar la corrida %s", corrida, exc_info=True)
        return None


def cancelar() -> bool:
    """Pide parar el entrenamiento en curso; ``False`` si no había ninguno."""
    with _cerrojo:
        if _ultimo is None or not _ultimo.en_curso:
            return False
        _ultimo.cancelar.set()
        return True


def en_curso() -> dict | None:
    """El entrenamiento de ahora, si hay uno: de qué corrida y desde cuándo."""
    with _cerrojo:
        if _ultimo is None or not _ultimo.en_curso:
            return None
        return {"corrida": _ultimo.corrida, "inicio": _ultimo.inicio, "cancelando": _ultimo.cancelar.is_set()}


def olvidar() -> None:
    """Para las pruebas: sin entrenamiento anterior."""
    global _ultimo
    with _cerrojo:
        _ultimo = None
