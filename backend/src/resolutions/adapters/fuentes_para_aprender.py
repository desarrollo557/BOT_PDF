"""De dónde aprenden los modelos: lo que el servicio ya guarda en la carpeta de datos (2026-11-28).

Cumple ``application.aprendizaje_automatico.FuentesParaAprender`` leyendo:

* **las verdades** de la memoria de lecturas (``<data>/aprendizaje.sqlite3``);
* **el padrón** (``<data>/padron.jsonl``);
* **la lista de nombres hispanos** que viaja con el programa
  (``assets/nombres_hispanos.txt``), para el vocabulario;
* **las muestras** de formato y de costuras
  (``adapters/muestras_para_aprender.py``);
* **el inventario** (``<data>/inventory.jsonl``): las filas entregadas, de
  donde salen las series de números y fechas de cada libro. Sólo las columnas
  que hacen falta, para no tener en memoria veinte mil filas enteras.

Nada de esto lanza: lo que no se puede leer, se lee vacío y se dice en el log.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..domain.aprendizaje import Verdad
from ..domain.padron import Persona
from .memoria_de_lecturas import MemoriaDeLecturas
from .muestras_para_aprender import MuestrasParaAprender
from .padron_jsonl import PadronEnArchivo

logger = logging.getLogger(__name__)

NOMBRES_HISPANOS = Path(__file__).resolve().parents[1] / "assets" / "nombres_hispanos.txt"
#: Las columnas del inventario que se leen.
COLUMNAS_DEL_INVENTARIO = ("source_document", "type", "code", "fecha", "first_page", "recorded_at", "origen_id")
#: Cuántas filas del inventario como mucho: las últimas.
TOPE_DEL_INVENTARIO = 200_000


class FuentesEnDisco:
    def __init__(
        self,
        *,
        memoria: MemoriaDeLecturas | None = None,
        padron: PadronEnArchivo | None = None,
        muestras: MuestrasParaAprender | None = None,
        inventario: Path | str | None = None,
        nombres: Path | str = NOMBRES_HISPANOS,
    ) -> None:
        self._memoria = memoria
        self._padron = padron
        self._muestras = muestras
        self._inventario = Path(inventario) if inventario else None
        self._nombres = Path(nombres)

    def verdades(self) -> list[Verdad]:
        return self._memoria.verdades() if self._memoria is not None else []

    def personas(self) -> list[Persona]:
        if self._padron is None:
            return []
        try:
            return self._padron.personas()
        except Exception:  # noqa: BLE001 - sin padrón se aprende con lo demás
            logger.warning("no se pudo leer el padrón para aprender", exc_info=True)
            return []

    def vocabulario_base(self) -> list[str]:
        try:
            renglones = self._nombres.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        return [r.strip() for r in renglones if r.strip() and not r.strip().startswith("#")]

    def muestras_de_formato(self) -> list[dict]:
        return self._muestras.formato() if self._muestras is not None else []

    def muestras_de_costuras(self) -> list[dict]:
        return self._muestras.costuras() if self._muestras is not None else []

    def ejemplos_de_palabra(self) -> list[dict]:
        """Los ejemplos del modelo de palabra: los de oro de la Revisión y los débiles de lo seguro (2026-12-02)."""
        return self._muestras.palabras() if self._muestras is not None else []

    def certezas(self) -> list[dict]:
        """La probabilidad que el bot dio a cada dato que el operador miró, y si acertó (2026-12-02)."""
        return self._muestras.certezas() if self._muestras is not None else []

    def filas_del_inventario(self) -> list[dict]:
        if self._inventario is None or not self._inventario.exists():
            return []
        filas: list[dict] = []
        try:
            with self._inventario.open(encoding="utf-8", errors="replace") as entrada:
                for renglon in entrada:
                    try:
                        dato = json.loads(renglon)
                    except ValueError:
                        continue
                    if isinstance(dato, dict):
                        filas.append({columna: dato.get(columna) for columna in COLUMNAS_DEL_INVENTARIO})
                        if len(filas) > 2 * TOPE_DEL_INVENTARIO:
                            del filas[:TOPE_DEL_INVENTARIO]
        except OSError:
            logger.warning("no se pudo leer el inventario %s para aprender", self._inventario, exc_info=True)
        return filas[-TOPE_DEL_INVENTARIO:]
