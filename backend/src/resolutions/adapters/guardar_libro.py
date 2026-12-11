"""Guardar un Excel entero o nada.

``book.save(ruta)`` escribe directamente sobre el archivo final: un corte a
mitad -- la red, la luz, el servicio que se detiene -- dejaba un .xlsx dañado
con su nombre definitivo, y quien lo leía después para sumarle filas lo
descartaba en silencio (2026-10-27). Aquí se escribe a un temporal oculto junto
al destino y sólo entero pasa a su nombre, como ya hacían el Índice Electrónico
y el análisis de la entrega.

Y si el destino está abierto en Excel (2026-12-11), lo armado no se tira: queda
al lado como «… (ACTUALIZADO).xlsx» y se avisa con ``LibroAbierto``. El
operador revisaba el «00.FUID GENERAL.xlsx» mientras la corrida terminaba, la
escritura final no pudo reemplazarlo y el general se quedó sin la última caja
(431 filas de UPD3859677) aunque el bot las tenía.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Protocol
from uuid import uuid4

#: Lo que se espera, intento tras intento, a que se suelte el destino antes de
#: dejar lo armado al lado: el antivirus o el indexador lo sueltan enseguida;
#: Excel, no hasta que se cierra.
ESPERAS_SI_ESTA_ABIERTO = (0.25, 0.5, 1.0)

#: La marca del nombre de al lado, en palabras del operador: el abierto es el
#: viejo, éste es el que está al día.
MARCA_DE_LA_COPIA = " (ACTUALIZADO)"

#: Las copias de al lado que dejó este proceso, por el nombre de su original:
#: cuando el original se vuelve a poder escribir, sobran y se retiran. Sólo las
#: suyas -- lo que dejó otro proceso u otra corrida no se toca --.
_COPIAS: dict[str, set[str]] = {}
_CERROJO = threading.Lock()

_ERRNOS_DE_TOMADO = {errno.EACCES, errno.EPERM, errno.EBUSY, errno.EAGAIN, getattr(errno, "ETXTBSY", -1)}
_WINERRORS_DE_TOMADO = {5, 32, 33}


class _Libro(Protocol):
    def save(self, filename: str | os.PathLike[str]) -> object: ...


class LibroAbierto(PermissionError):
    """El destino está abierto en otro programa; lo armado quedó en ``copia`` (o en ninguna parte si ``None``).

    Es un ``PermissionError``: quien sólo sabía de ése lo sigue atrapando igual.
    """

    para_el_operador = True

    def __init__(self, ruta: Path, copia: Path | None) -> None:
        self.ruta = Path(ruta)
        self.copia = Path(copia) if copia is not None else None
        if self.copia is not None:
            texto = (
                f"«{self.ruta.name}» está abierto en Excel u otro programa y no se pudo reemplazar: "
                f"lo que está al día quedó en «{self.copia.name}», en la misma carpeta. Cierre "
                f"«{self.ruta.name}» y el bot lo actualiza solo y retira la copia."
            )
        else:
            texto = (
                f"«{self.ruta.name}» está abierto en Excel u otro programa y no se pudo reemplazar, "
                "ni dejar al lado una copia al día. Ciérrelo y el bot lo vuelve a escribir."
            )
        super().__init__(errno.EACCES, texto, str(self.ruta))

    def __str__(self) -> str:
        return str(self.strerror)


def esta_tomado(error: BaseException) -> bool:
    """Si el fallo es que otro programa tiene el archivo, o Windows no deja reemplazarlo."""
    if isinstance(error, PermissionError):
        return True
    if getattr(error, "winerror", None) in _WINERRORS_DE_TOMADO:
        return True
    return isinstance(error, OSError) and error.errno in _ERRNOS_DE_TOMADO


def copia_al_dia(ruta: str | os.PathLike[str]) -> Path:
    """Dónde queda lo armado si ``ruta`` está abierta: «<nombre> (ACTUALIZADO).xlsx», al lado."""
    ruta = Path(ruta)
    return ruta.with_name(f"{ruta.stem}{MARCA_DE_LA_COPIA}{ruta.suffix}")


def original_de(ruta: str | os.PathLike[str]) -> Path:
    """El original de una copia al día; cualquier otra ruta, tal cual."""
    ruta = Path(ruta)
    if ruta.stem.endswith(MARCA_DE_LA_COPIA):
        return ruta.with_name(ruta.stem.removesuffix(MARCA_DE_LA_COPIA) + ruta.suffix)
    return ruta


def sigue_abierto(ruta: str | os.PathLike[str]) -> bool:
    """Si otro programa -- Excel -- tiene ``ruta`` tomada. Un archivo que no está, no."""
    try:
        with open(ruta, "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError as error:
        return esta_tomado(error)


def guardar_libro(libro: _Libro, ruta: str | os.PathLike[str], *, armado_en_local: bool = True) -> Path:
    """Guarda ``libro`` en ``ruta`` pasando por un temporal; devuelve la ruta.

    Si el destino está abierto en Excel, se reintenta un momento y, si sigue
    tomado, lo armado pasa a «<nombre> (ACTUALIZADO).xlsx» y se lanza
    ``LibroAbierto`` -- un ``PermissionError`` -- con dónde quedó. El temporal
    no queda nunca en la carpeta.

    Cuando el original vuelve a poder escribirse, la copia al día que dejó este
    proceso sobra y se retira: nunca quedan dos versiones del mismo Excel.

    ``armado_en_local``: el libro se arma en un temporal de este equipo y al
    destino va de una sola copia seguida. Guardado directo en una carpeta de
    red, openpyxl lo escribe a trozos -- decenas de idas y vueltas por libro --,
    y es lo que se hace en cada entrega de la carpeta de un NIC (2026-11-26).
    Desde el 2026-12-09 es lo normal para todo libro: el FUID de cada
    subcarpeta, que se rehace en cada PDF entregado, se guardaba a trozos
    sobre la red. Una sola forma de guardar, la que menos espera la red.
    """
    ruta = Path(ruta)
    # Corto y único: «.{nombre}.tmp» sumaba cinco caracteres a un nombre que
    # `sheet_filename` ya recortó al límite de Windows, y el guardado fallaba.
    temporal = ruta.with_name(f".{uuid4().hex[:8]}.tmp")
    local: Path | None = None
    try:
        if armado_en_local:
            descriptor, nombre = tempfile.mkstemp(suffix=".xlsx", prefix="botpdf-libro-")
            os.close(descriptor)
            local = Path(nombre)
            libro.save(local)
            with local.open("rb") as origen, temporal.open("wb") as copia:
                shutil.copyfileobj(origen, copia, 1024 * 1024)
        else:
            libro.save(temporal)
        _a_su_sitio(temporal, ruta)
    finally:
        with contextlib.suppress(OSError):
            temporal.unlink(missing_ok=True)
        if local is not None:
            with contextlib.suppress(OSError):
                local.unlink(missing_ok=True)
    _retirar_las_copias(ruta)
    return ruta


def _a_su_sitio(temporal: Path, ruta: Path) -> None:
    """``os.replace`` con unas esperas; si el destino sigue tomado, lo armado va a la copia al día."""
    for espera in (*ESPERAS_SI_ESTA_ABIERTO, None):
        try:
            os.replace(temporal, ruta)
            return
        except OSError as error:
            if not esta_tomado(error):
                raise
            if espera is None:
                raise LibroAbierto(ruta, _a_la_copia(temporal, ruta)) from error
            time.sleep(espera)


def _a_la_copia(temporal: Path, ruta: Path) -> Path | None:
    """Lo armado, a «<nombre> (ACTUALIZADO).xlsx»; si también está abierta, a la primera libre."""
    candidatas = [copia_al_dia(ruta)] + [
        ruta.with_name(f"{ruta.stem}{MARCA_DE_LA_COPIA} ({numero}){ruta.suffix}") for numero in range(2, 10)
    ]
    for copia in candidatas:
        try:
            os.replace(temporal, copia)
        except OSError as error:
            if esta_tomado(error):
                continue
            return None
        with _CERROJO:
            _COPIAS.setdefault(str(ruta), set()).add(str(copia))
        return copia
    return None


def _retirar_las_copias(ruta: Path) -> None:
    """El original ya está al día: las copias que dejó este proceso sobran. La que siga abierta, se queda."""
    with _CERROJO:
        copias = _COPIAS.pop(str(ruta), set())
    quedan = set()
    for copia in copias:
        try:
            Path(copia).unlink(missing_ok=True)
        except OSError:
            quedan.add(copia)
    if quedan:
        with _CERROJO:
            _COPIAS.setdefault(str(ruta), set()).update(quedan)
