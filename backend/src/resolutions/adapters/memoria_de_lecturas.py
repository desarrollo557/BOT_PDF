"""La memoria de lecturas: las verdades que enseñan al agente, en un SQLite junto al padrón.

Es el banco del «agente que aprende» (2026-11-28, ``domain/aprendizaje.py``):
cada dato que el operador corrige o confirma en la Revisión -- y, desde el
2026-12-04, lo que el bot deja confirmado con dos fuentes iguales -- queda aquí
con lo que se había leído, lo que
leyó cada motor y el recorte del papel en un JPEG pequeño. De ahí salen los
ejemplos de la misma mano y las confusiones de cada libro.

Como el padrón (``padron_jsonl``):

* **sólo se añade**: una corrección posterior es otra fila, y cuál vale lo
  decide el dominio (``aprendizaje.vigentes``: la última del operador manda);
* **no tumba a nadie**: lo que falla al anotar se registra en el log y quien
  anota sigue -- la corrección del operador ya se hizo --.

Un archivo, ``<data>/aprendizaje.sqlite3``, con dos tablas: ``verdades`` y
``recortes``, éstos por su huella para no guardar dos veces el mismo. SQLite y
no un JSONL porque las verdades se van a consultar por campo, libro y
habilidad, y los recortes son binarios.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import sqlite3
import threading
from pathlib import Path

from ..domain.aprendizaje import Verdad

logger = logging.getLogger(__name__)

#: El recorte se guarda pequeño: basta para enseñar la letra y no pesa.
ANCHO_DEL_RECORTE = 1200
CALIDAD_DEL_RECORTE = 70
#: Cuánto se espera a que suelte el archivo otro hilo o proceso que escribe.
ESPERA_DEL_ARCHIVO = 10.0

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS verdades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campo TEXT NOT NULL,
    valor TEXT NOT NULL,
    fuente TEXT NOT NULL,
    leido TEXT,
    lecturas TEXT NOT NULL DEFAULT '{}',
    habilidad TEXT,
    libro TEXT,
    pagina INTEGER,
    fila TEXT,
    huella_del_recorte TEXT,
    fecha TEXT NOT NULL DEFAULT '',
    regla TEXT
);
CREATE INDEX IF NOT EXISTS verdades_por_campo ON verdades (campo, libro, habilidad);
CREATE TABLE IF NOT EXISTS recortes (
    huella TEXT PRIMARY KEY,
    jpeg BLOB NOT NULL
);
"""

_COLUMNAS = (
    "campo", "valor", "fuente", "leido", "lecturas", "habilidad", "libro", "pagina", "fila",
    "huella_del_recorte", "fecha", "regla",
)


def achicar(jpeg: bytes) -> bytes:
    """El recorte en un JPEG de ``ANCHO_DEL_RECORTE`` puntos como mucho; tal cual si no se deja abrir."""
    try:
        from PIL import Image

        imagen = Image.open(io.BytesIO(jpeg)).convert("RGB")
        if imagen.width > ANCHO_DEL_RECORTE:
            imagen.thumbnail((ANCHO_DEL_RECORTE, ANCHO_DEL_RECORTE * 10))
        salida = io.BytesIO()
        imagen.save(salida, "JPEG", quality=CALIDAD_DEL_RECORTE)
        return salida.getvalue()
    except Exception:  # noqa: BLE001 - un recorte que no se achica se guarda como vino
        return jpeg


def huella(jpeg: bytes) -> str:
    """La huella del recorte: dos iguales se guardan una vez."""
    return hashlib.sha256(jpeg).hexdigest()[:24]


class MemoriaDeLecturas:
    """Las verdades del agente que aprende, en ``ruta``."""

    def __init__(self, ruta: Path | str) -> None:
        self._ruta = Path(ruta)
        self._lock = threading.Lock()
        self._lista = False

    @property
    def ruta(self) -> Path:
        return self._ruta

    def _abrir(self) -> sqlite3.Connection:
        """Una conexión nueva por operación: sirve desde cualquier hilo del servicio."""
        if not self._lista:
            self._ruta.parent.mkdir(parents=True, exist_ok=True)
        conexion = sqlite3.connect(self._ruta, timeout=ESPERA_DEL_ARCHIVO)
        if not self._lista:
            conexion.executescript(_ESQUEMA)
            # La memoria de antes de 2026-12-11 no tenía la regla que corrigió
            # (``Verdad.regla``): se le añade la columna, vacía.
            if "regla" not in {fila[1] for fila in conexion.execute("PRAGMA table_info(verdades)")}:
                conexion.execute("ALTER TABLE verdades ADD COLUMN regla TEXT")
                conexion.commit()
            self._lista = True
        return conexion

    def anotar(self, verdad: Verdad, recorte: bytes | None = None) -> bool:
        """Añade la verdad y, si lo hay, su recorte. Nunca lanza: lo que falla va al log y devuelve ``False``."""
        try:
            with self._lock:
                conexion = self._abrir()
                try:
                    with conexion:
                        if recorte:
                            pequeno = achicar(recorte)
                            suya = huella(pequeno)
                            conexion.execute(
                                "INSERT OR IGNORE INTO recortes (huella, jpeg) VALUES (?, ?)", (suya, pequeno)
                            )
                            datos = {**verdad.como_dict(), "huella_del_recorte": suya}
                        else:
                            datos = verdad.como_dict()
                        datos["lecturas"] = json.dumps(datos.get("lecturas") or {}, ensure_ascii=False)
                        conexion.execute(
                            f"INSERT INTO verdades ({', '.join(_COLUMNAS)}) VALUES ({', '.join('?' * len(_COLUMNAS))})",
                            tuple(datos.get(columna) for columna in _COLUMNAS),
                        )
                finally:
                    conexion.close()
            return True
        except Exception:  # noqa: BLE001 - la corrección del operador ya se hizo; la memoria no la tumba
            logger.warning("no se pudo anotar en la memoria de lecturas la verdad de %s", verdad.campo, exc_info=True)
            return False

    def verdades(
        self, campo: str | None = None, libro: str | None = None, habilidad: str | None = None
    ) -> list[Verdad]:
        """Las verdades anotadas, en el orden en que llegaron; con filtros, sólo las que casan con todos."""
        condiciones, valores = [], []
        for columna, valor in (("campo", campo), ("libro", libro), ("habilidad", habilidad)):
            if valor is not None:
                condiciones.append(f"{columna} = ?")
                valores.append(valor)
        consulta = f"SELECT {', '.join(_COLUMNAS)} FROM verdades"
        if condiciones:
            consulta += " WHERE " + " AND ".join(condiciones)
        consulta += " ORDER BY id"
        try:
            with self._lock:
                if not self._ruta.exists():
                    return []
                conexion = self._abrir()
                try:
                    filas = conexion.execute(consulta, valores).fetchall()
                finally:
                    conexion.close()
        except Exception:  # noqa: BLE001 - sin memoria se lee como siempre
            logger.warning("no se pudo leer la memoria de lecturas %s", self._ruta, exc_info=True)
            return []
        salida = []
        for fila in filas:
            datos = dict(zip(_COLUMNAS, fila, strict=True))
            try:
                datos["lecturas"] = json.loads(datos.get("lecturas") or "{}")
            except ValueError:
                datos["lecturas"] = {}
            if (verdad := Verdad.de_dict(datos)) is not None:
                salida.append(verdad)
        return salida

    def recorte(self, huella_del_recorte: str) -> bytes | None:
        """El JPEG guardado con esa huella, o ``None``."""
        try:
            with self._lock:
                if not self._ruta.exists():
                    return None
                conexion = self._abrir()
                try:
                    fila = conexion.execute(
                        "SELECT jpeg FROM recortes WHERE huella = ?", (huella_del_recorte,)
                    ).fetchone()
                finally:
                    conexion.close()
        except Exception:  # noqa: BLE001 - sin el recorte, la verdad sigue valiendo
            logger.warning("no se pudo leer un recorte de la memoria de lecturas", exc_info=True)
            return None
        return bytes(fila[0]) if fila else None
