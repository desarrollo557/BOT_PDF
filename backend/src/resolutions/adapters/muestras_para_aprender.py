"""Las muestras para aprender: lo que cada trabajo vio y decidió, guardado para el entrenamiento (2026-11-28).

Los modelos del formato y de las costuras aprenden de lo que se procesa, y eso
no lo guardaba nadie: el texto de cada hoja se leía y se olvidaba, y los
rasgos de cada costura vivían lo que tardaba el revisor de cortes. Desde el
aprendizaje automático, cada trabajo terminado sin fallo deja aquí:

* **formato**: el principio del texto de unas pocas hojas, con la habilidad
  que procesó el PDF (``api/indices.habilidad_del_proceso``);
* **costuras**: los rasgos de cada costura con lo que decidieron las reglas al
  principio y lo que quedó al final;
* **corridas**: si la auditoría de cierre de cada corrida quedó dentro del
  margen. Las costuras de una corrida así son etiquetas débiles buenas.
* **palabras** (2026-12-02, la lectura probabilística): cada forma de un sitio
  de la hoja con los rasgos con que se pesó y si era la buena. De oro, lo que
  el operador confirmó o corrigió en la Revisión; débiles, lo que el bot
  confirmó con muchísima seguridad.
* **certezas**: la probabilidad que el bot dio a un dato y si acertó, según el
  operador -- con la muestra de control --. Con esto se mide si su porcentaje
  se cumple y se decide qué datos decide solo.

Un SQLite, ``<data>/muestras_para_aprender.sqlite3``. Como el padrón y la
memoria de lecturas, **sólo se añade** y **nunca tumba a quien anota**: lo que
falla va al log. Tiene un tope por tabla (``TOPE_DE_FILAS``): lo más viejo se
poda, para que el disco no crezca sin fin.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Iterable
from pathlib import Path

logger = logging.getLogger(__name__)

NOMBRE = "muestras_para_aprender.sqlite3"
#: Cuántas filas se guardan como mucho de cada tabla.
TOPE_DE_FILAS = 60_000
#: Cuánto texto de cada hoja se guarda.
LARGO_DEL_TEXTO = 1500
ESPERA_DEL_ARCHIVO = 10.0

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS formato (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT '',
    corrida TEXT,
    trabajo TEXT,
    libro TEXT,
    habilidad TEXT NOT NULL,
    declarada INTEGER NOT NULL DEFAULT 0,
    pagina INTEGER,
    texto TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS costuras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT '',
    corrida TEXT,
    trabajo TEXT,
    libro TEXT,
    habilidad TEXT,
    izquierda INTEGER,
    derecha INTEGER,
    inicial TEXT,
    final TEXT,
    fuera_del_margen INTEGER NOT NULL DEFAULT 0,
    decidido_por TEXT,
    del_operador INTEGER NOT NULL DEFAULT 0,
    rasgos TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS costuras_por_corrida ON costuras (corrida);
CREATE TABLE IF NOT EXISTS palabras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT '',
    corrida TEXT,
    trabajo TEXT,
    libro TEXT,
    sitio TEXT,
    rasgos TEXT NOT NULL DEFAULT '{}',
    etiqueta INTEGER NOT NULL,
    oro INTEGER NOT NULL DEFAULT 0,
    peso REAL NOT NULL DEFAULT 1.0
);
CREATE TABLE IF NOT EXISTS certezas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT '',
    trabajo TEXT,
    libro TEXT,
    campo TEXT NOT NULL,
    probabilidad REAL NOT NULL,
    estado TEXT,
    acierto INTEGER NOT NULL,
    control INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS corridas (
    corrida TEXT PRIMARY KEY,
    buena INTEGER NOT NULL,
    etapa TEXT,
    fecha TEXT NOT NULL DEFAULT ''
);
"""

_FORMATO = ("fecha", "corrida", "trabajo", "libro", "habilidad", "declarada", "pagina", "texto")
_COSTURAS = (
    "fecha", "corrida", "trabajo", "libro", "habilidad", "izquierda", "derecha", "inicial", "final",
    "fuera_del_margen", "decidido_por", "del_operador", "rasgos",
)


_PALABRAS = ("fecha", "corrida", "trabajo", "libro", "sitio", "rasgos", "etiqueta", "oro", "peso")
_CERTEZAS = ("fecha", "trabajo", "libro", "campo", "probabilidad", "estado", "acierto", "control")


class MuestrasParaAprender:
    def __init__(self, ruta: Path | str) -> None:
        self._ruta = Path(ruta)
        self._cerrojo = threading.Lock()
        self._lista = False

    @property
    def ruta(self) -> Path:
        return self._ruta

    def _abrir(self) -> sqlite3.Connection:
        if not self._lista:
            self._ruta.parent.mkdir(parents=True, exist_ok=True)
        conexion = sqlite3.connect(self._ruta, timeout=ESPERA_DEL_ARCHIVO)
        if not self._lista:
            conexion.executescript(_ESQUEMA)
            self._lista = True
        return conexion

    def _insertar(self, tabla: str, columnas: tuple[str, ...], filas: Iterable[dict]) -> int:
        valores = [tuple(fila.get(c) for c in columnas) for fila in filas]
        if not valores:
            return 0
        try:
            with self._cerrojo:
                conexion = self._abrir()
                try:
                    with conexion:
                        conexion.executemany(
                            f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})",
                            valores,
                        )
                        conexion.execute(
                            f"DELETE FROM {tabla} WHERE id <= (SELECT MAX(id) FROM {tabla}) - ?", (TOPE_DE_FILAS,)
                        )
                finally:
                    conexion.close()
            return len(valores)
        except Exception:  # noqa: BLE001 - el trabajo ya terminó bien; la muestra es un extra
            logger.warning("no se pudieron guardar %d muestra(s) de %s", len(valores), tabla, exc_info=True)
            return 0

    def anotar_formato(self, filas: Iterable[dict]) -> int:
        return self._insertar(
            "formato",
            _FORMATO,
            ({**f, "texto": str(f.get("texto") or "")[:LARGO_DEL_TEXTO], "declarada": int(bool(f.get("declarada")))} for f in filas),
        )

    def anotar_costuras(self, filas: Iterable[dict]) -> int:
        return self._insertar(
            "costuras",
            _COSTURAS,
            (
                {
                    **f,
                    "rasgos": json.dumps(f.get("rasgos") or {}, ensure_ascii=False, sort_keys=True),
                    "fuera_del_margen": int(bool(f.get("fuera_del_margen"))),
                    "del_operador": int(bool(f.get("del_operador"))),
                }
                for f in filas
            ),
        )

    def anotar_palabras(self, filas: Iterable[dict]) -> int:
        return self._insertar(
            "palabras",
            _PALABRAS,
            (
                {
                    **f,
                    "fecha": f.get("fecha") or "",
                    "rasgos": json.dumps(f.get("rasgos") or {}, ensure_ascii=False, sort_keys=True),
                    "etiqueta": int(bool(f.get("etiqueta"))),
                    "oro": int(bool(f.get("oro"))),
                    "peso": float(f.get("peso") if f.get("peso") is not None else 1.0),
                }
                for f in filas
            ),
        )

    def anotar_certezas(self, filas: Iterable[dict]) -> int:
        return self._insertar(
            "certezas",
            _CERTEZAS,
            (
                {**f, "fecha": f.get("fecha") or "", "acierto": int(bool(f.get("acierto"))), "control": int(bool(f.get("control")))}
                for f in filas
            ),
        )

    def palabras(self) -> list[dict]:
        filas = self._filas(f"SELECT {', '.join(_PALABRAS)} FROM palabras ORDER BY id", _PALABRAS)
        for fila in filas:
            try:
                fila["rasgos"] = json.loads(fila.get("rasgos") or "{}")
            except ValueError:
                fila["rasgos"] = {}
            fila["oro"] = bool(fila["oro"])
        return filas

    def certezas(self) -> list[dict]:
        filas = self._filas(f"SELECT {', '.join(_CERTEZAS)} FROM certezas ORDER BY id", _CERTEZAS)
        for fila in filas:
            fila["acierto"] = bool(fila["acierto"])
            fila["control"] = bool(fila["control"])
        return filas

    def marcar_corrida(self, corrida: str, *, buena: bool, etapa: str | None = None, fecha: str = "") -> None:
        """Si la auditoría de cierre de la corrida quedó dentro del margen."""
        try:
            with self._cerrojo:
                conexion = self._abrir()
                try:
                    with conexion:
                        conexion.execute(
                            "INSERT OR REPLACE INTO corridas (corrida, buena, etapa, fecha) VALUES (?, ?, ?, ?)",
                            (corrida, int(buena), etapa, fecha),
                        )
                finally:
                    conexion.close()
        except Exception:  # noqa: BLE001 - nunca tumba el cierre
            logger.warning("no se pudo marcar la corrida %s", corrida, exc_info=True)

    def _filas(self, consulta: str, columnas: tuple[str, ...]) -> list[dict]:
        try:
            with self._cerrojo:
                if not self._ruta.exists():
                    return []
                conexion = self._abrir()
                try:
                    crudas = conexion.execute(consulta).fetchall()
                finally:
                    conexion.close()
        except Exception:  # noqa: BLE001 - sin muestras se entrena con lo demás
            logger.warning("no se pudieron leer las muestras de %s", self._ruta, exc_info=True)
            return []
        return [dict(zip(columnas, fila, strict=True)) for fila in crudas]

    def formato(self) -> list[dict]:
        return self._filas(f"SELECT {', '.join(_FORMATO)} FROM formato ORDER BY id", _FORMATO)

    def costuras(self) -> list[dict]:
        """Las costuras, con ``buena`` si la auditoría de su corrida quedó dentro del margen."""
        columnas = (*_COSTURAS, "buena")
        consulta = (
            f"SELECT {', '.join('c.' + c for c in _COSTURAS)}, COALESCE(r.buena, 0) "
            "FROM costuras c LEFT JOIN corridas r ON r.corrida = c.corrida ORDER BY c.id"
        )
        filas = self._filas(consulta, columnas)
        for fila in filas:
            try:
                fila["rasgos"] = json.loads(fila.get("rasgos") or "{}")
            except ValueError:
                fila["rasgos"] = {}
            fila["buena"] = bool(fila["buena"])
            fila["fuera_del_margen"] = bool(fila["fuera_del_margen"])
            fila["del_operador"] = bool(fila["del_operador"])
        return filas

    def cuantas(self) -> dict[str, int]:
        salida = {}
        for tabla in ("formato", "costuras", "corridas", "palabras", "certezas"):
            filas = self._filas(f"SELECT COUNT(*) FROM {tabla}", ("n",))
            salida[tabla] = int(filas[0]["n"]) if filas else 0
        return salida
