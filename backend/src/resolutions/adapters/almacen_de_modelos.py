"""El almacén de modelos: cada versión en su JSON, cuál está activa y todo lo que pasó (2026-11-28).

En la carpeta de datos (``/data`` en Docker), junto al padrón y la memoria de
lecturas, y por lo mismo: tiene que sobrevivir a reiniciar y a borrar salidas.

```
<data>/modelos/<modelo>/v1.json, v2.json…   cada versión: parámetros, métricas, datos y veredicto
<data>/modelos/<modelo>/activo.json         la versión activa, desde cuándo, con qué métrica, y la anterior
<data>/modelos/historial.jsonl              adopciones, rechazos, retrocesos, fallos y cortes
<data>/modelos/entrenamientos.jsonl         el resumen de cada entrenamiento al cerrar una corrida
```

Lo escribe sólo el entrenador, en el servicio; los procesos del pool sólo leen
la versión activa (``cargador``), y la leen una vez por trabajo. Cada archivo
se escribe entero en uno temporal y se cambia de golpe (``os.replace``): quien
lee nunca ve uno a medias. Las versiones que nadie usa se podan: quedan las
``VERSIONES_GUARDADAS`` últimas y las de la cadena activa.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from ..application.aprendizaje_automatico import construir
from ..application.modelos_en_uso import ModeloActivo

logger = logging.getLogger(__name__)

#: Cuántas versiones se guardan de cada modelo, además de las de la cadena activa.
VERSIONES_GUARDADAS = 10
#: Cuántas versiones anteriores recuerda la activa para volver a ellas.
CADENA_DE_RETROCESO = 5
_VERSION = re.compile(r"^v(\d+)\.json$")


def _escribir(ruta: Path, contenido: object) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(f".{ruta.name}.{uuid.uuid4().hex}.tmp")
    temporal.write_text(json.dumps(contenido, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temporal, ruta)


def _leer(ruta: Path) -> dict | None:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


class AlmacenDeModelos:
    """Las versiones de los modelos en ``raiz``."""

    def __init__(self, raiz: Path | str) -> None:
        self._raiz = Path(raiz)
        self._cerrojo = threading.Lock()

    @property
    def raiz(self) -> Path:
        return self._raiz

    def _carpeta(self, nombre: str) -> Path:
        return self._raiz / re.sub(r"[^a-z0-9_-]", "_", nombre.lower())

    def versiones(self, nombre: str) -> list[int]:
        carpeta = self._carpeta(nombre)
        if not carpeta.is_dir():
            return []
        return sorted(int(m.group(1)) for p in carpeta.iterdir() if (m := _VERSION.match(p.name)))

    def guardar_version(self, nombre: str, contenido: dict) -> int:
        with self._cerrojo:
            version = (self.versiones(nombre) or [0])[-1] + 1
            _escribir(self._carpeta(nombre) / f"v{version}.json", {**contenido, "version": version})
            self._podar(nombre)
            return version

    def version(self, nombre: str, version: int) -> dict | None:
        return _leer(self._carpeta(nombre) / f"v{int(version)}.json")

    def _activo_crudo(self, nombre: str) -> dict | None:
        return _leer(self._carpeta(nombre) / "activo.json")

    def activo(self, nombre: str) -> dict | None:
        """La versión activa con sus parámetros y, en ``activo``, desde cuándo y con qué métrica; ``None`` si no hay."""
        crudo = self._activo_crudo(nombre)
        if not crudo or not crudo.get("version"):
            return None
        contenido = self.version(nombre, int(crudo["version"]))
        if contenido is None:
            return None
        return {**contenido, "activo": crudo}

    def activar(self, nombre: str, version: int, meta: dict) -> None:
        with self._cerrojo:
            anterior = self._activo_crudo(nombre)
            _escribir(
                self._carpeta(nombre) / "activo.json",
                {**meta, "version": int(version), "anterior": _recortar(anterior, CADENA_DE_RETROCESO)},
            )

    def retroceder(self, nombre: str) -> int | None:
        """Vuelve a la versión activa anterior; sin ninguna, ningún modelo (la regla). Devuelve la que queda."""
        from datetime import datetime

        with self._cerrojo:
            actual = self._activo_crudo(nombre)
            ruta = self._carpeta(nombre) / "activo.json"
            anterior = (actual or {}).get("anterior")
            if not anterior:
                try:
                    ruta.unlink()
                except FileNotFoundError:
                    pass
                return None
            # Se mide en vivo desde ahora: lo de antes ya lo midió.
            _escribir(ruta, {**anterior, "desde": datetime.now().isoformat(timespec="seconds")})
            return int(anterior["version"])

    def _podar(self, nombre: str) -> None:
        cadena = set()
        actual = self._activo_crudo(nombre)
        while actual:
            cadena.add(int(actual.get("version") or 0))
            actual = actual.get("anterior")
        versiones = self.versiones(nombre)
        for version in versiones[:-VERSIONES_GUARDADAS]:
            if version not in cadena:
                try:
                    (self._carpeta(nombre) / f"v{version}.json").unlink()
                except OSError:
                    logger.debug("no se pudo podar la versión %s de %s", version, nombre)

    # -- el historial ------------------------------------------------------------------

    def _añadir(self, archivo: str, dato: dict) -> None:
        with self._cerrojo:
            ruta = self._raiz / archivo
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with ruta.open("a", encoding="utf-8") as salida:
                salida.write(json.dumps(dato, ensure_ascii=False, sort_keys=True) + "\n")

    def _lineas(self, archivo: str, limite: int) -> list[dict]:
        try:
            renglones = (self._raiz / archivo).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        salida = []
        for renglon in renglones[-limite:]:
            try:
                dato = json.loads(renglon)
            except ValueError:
                continue
            if isinstance(dato, dict):
                salida.append(dato)
        return salida

    def anotar(self, evento: dict) -> None:
        self._añadir("historial.jsonl", evento)

    def historial(self, nombre: str | None = None, limite: int = 200) -> list[dict]:
        eventos = self._lineas("historial.jsonl", limite * 5 if nombre else limite)
        if nombre:
            eventos = [e for e in eventos if e.get("modelo") == nombre]
        return eventos[-limite:]

    def anotar_entrenamiento(self, resumen: dict) -> None:
        self._añadir("entrenamientos.jsonl", resumen)

    def entrenamientos(self, limite: int = 20) -> list[dict]:
        return self._lineas("entrenamientos.jsonl", limite)

    # -- para los procesos del pool -------------------------------------------------

    def cargador(self) -> Callable[[str], ModeloActivo | None]:
        """Lo que un trabajo usa para traer cada modelo activo, ya construido. Nunca lanza.

        El modelo construido se recuerda en el proceso mientras su versión
        activa y su archivo no cambien (``_CONSTRUIDOS``): el del formato son
        unos megas de JSON, y cada PDF de una corrida de miles no tiene por qué
        volver a leerlo.
        """

        def cargar(nombre: str) -> ModeloActivo | None:
            try:
                crudo = self._activo_crudo(nombre)
                if not crudo or not crudo.get("version"):
                    return None
                version = int(crudo["version"])
                ruta = self._carpeta(nombre) / f"v{version}.json"
                clave = (str(ruta), ruta.stat().st_mtime_ns)
                with _CERROJO_DE_CONSTRUIDOS:
                    guardado = _CONSTRUIDOS.get(clave)
                if guardado is not None:
                    return guardado
                contenido = self.version(nombre, version)
                if not contenido:
                    return None
                modelo = construir(nombre, contenido.get("parametros") or {})
                if modelo is None:
                    return None
                activo = ModeloActivo(nombre, version, modelo)
                with _CERROJO_DE_CONSTRUIDOS:
                    if len(_CONSTRUIDOS) > 16:
                        _CONSTRUIDOS.clear()
                    _CONSTRUIDOS[clave] = activo
                return activo
            except Exception:  # noqa: BLE001 - sin modelo se procesa como siempre
                logger.warning("no se pudo cargar el modelo %s de %s", nombre, self._raiz, exc_info=True)
                return None

        return cargar


#: Los modelos ya construidos en este proceso, por (archivo de la versión, su fecha de cambio).
_CONSTRUIDOS: dict[tuple[str, int], ModeloActivo] = {}
_CERROJO_DE_CONSTRUIDOS = threading.Lock()


def _recortar(activo: dict | None, profundidad: int) -> dict | None:
    """La cadena de versiones anteriores, hasta ``profundidad``."""
    if not activo or profundidad <= 0:
        return None
    return {**activo, "anterior": _recortar(activo.get("anterior"), profundidad - 1)}
