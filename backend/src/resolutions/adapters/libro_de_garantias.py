"""El libro de garantías en el disco: un JSONL de sólo añadir por corrida.

Va en el directorio de datos local, nunca en la red: lo escribe cada evento de
cada PDF, y un libro en SMB pagaría una ida y vuelta por evento.

Se escribe en binario (``ab``): en Windows el modo texto cambia cada ``\\n``
por ``\\r\\n`` y el libro de una máquina dejaría de ser idéntico al de otra.
Los eventos esperan en un búfer y se vacían cada ``EVENTOS_POR_VACIADO`` o cada
``SEGUNDOS_POR_VACIADO`` -- lo que llegue antes --, y siempre que alguien llame
a ``vaciar``: la corrida lo hace antes de escribir una constancia o de tocar un
original, para que el libro nunca diga menos de lo que ya es irreversible.

Una caída a mitad de una línea deja la última incompleta: al leer se salta.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

EVENTOS_POR_VACIADO = 200
SEGUNDOS_POR_VACIADO = 2.0


class LibroDeGarantiasJsonl:
    """Un ``LibroDeGarantias`` en ``ruta``, una línea JSON por evento."""

    def __init__(
        self,
        ruta: Path,
        *,
        eventos_por_vaciado: int = EVENTOS_POR_VACIADO,
        segundos_por_vaciado: float = SEGUNDOS_POR_VACIADO,
    ) -> None:
        self.ruta = Path(ruta)
        self._eventos_por_vaciado = eventos_por_vaciado
        self._segundos_por_vaciado = segundos_por_vaciado
        self._bufer: list[bytes] = []
        self._ultimo_vaciado = time.monotonic()
        self._cerrojo = threading.Lock()

    def anotar(self, evento: dict) -> None:
        linea = json.dumps(evento, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        with self._cerrojo:
            self._bufer.append(linea)
            if (
                len(self._bufer) >= self._eventos_por_vaciado
                or time.monotonic() - self._ultimo_vaciado >= self._segundos_por_vaciado
            ):
                self._vaciar()

    def vaciar(self) -> None:
        with self._cerrojo:
            self._vaciar()

    def eventos(self) -> list[dict]:
        self.vaciar()
        try:
            crudo = self.ruta.read_bytes()
        except FileNotFoundError:
            return []
        eventos: list[dict] = []
        for linea in crudo.split(b"\n"):
            if not linea.strip():
                continue
            try:
                eventos.append(json.loads(linea))
            except ValueError:
                # La línea a medias de una caída: lo que sigue no existe.
                logger.warning("línea ilegible en el libro de garantías %s", self.ruta)
        return eventos

    def _vaciar(self) -> None:
        """Sin cerrojo: quien llama lo tiene."""
        self._ultimo_vaciado = time.monotonic()
        if not self._bufer:
            return
        bloque = b"".join(self._bufer)
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta.open("ab") as archivo:
                archivo.write(bloque)
        except OSError:
            # El libro no tumba la corrida: lo que no se escribió sigue en el
            # búfer y entra en el vaciado siguiente.
            logger.warning("no se pudo escribir el libro de garantías %s", self.ruta, exc_info=True)
            return
        self._bufer.clear()
