"""Las marcas de duda que escriben los lectores de manuscritos, leídas (2026-11-30).

Las instrucciones del paleógrafo y del conciliador piden escribir la mejor
lectura de una palabra dudosa seguida de ``[?]``, ``[ilegible]`` donde no se lee
nada, y las notas al margen como ``[margen: …]``; el documento de requisitos
del operador añade ``[lectura probable: …]``. Hasta hoy nadie las leía: una
palabra marcada se entregaba como un dato confirmado.

Aquí se separan del texto: el texto limpio para buscar fechas, nombres y lo que
resuelve, y la lista de lo dudoso, con su posición en el texto limpio, para la
pantalla y para la Revisión.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

_MARCA = re.compile(
    r"(?P<palabra>[^\s\[\]]+)\s*\[\?\]"
    r"|\[\s*ilegible\s*\]"
    r"|\[\s*lectura\s+probable\s*:\s*(?P<probable>[^\]]*)\]"
    r"|\[\s*margen\s*:\s*(?P<margen>[^\]]*)\]",
    re.IGNORECASE,
)


class Duda(StrEnum):
    #: La mejor lectura de una palabra que no se lee con seguridad.
    PROBABLE = "probable"
    #: Nada se dejó leer.
    ILEGIBLE = "ilegible"


@dataclass(frozen=True, slots=True)
class Marca:
    duda: Duda
    #: Lo que quedó en el texto limpio en su lugar («» si era ilegible).
    texto: str
    inicio: int
    fin: int


@dataclass(frozen=True, slots=True)
class TextoMarcado:
    #: El texto sin marcas: las notas al margen quedan como texto, entre corchetes.
    limpio: str
    marcas: tuple[Marca, ...]
    #: Las notas al margen, en el orden del papel.
    margenes: tuple[str, ...]


def leer_marcas(texto: str) -> TextoMarcado:
    """El texto sin las marcas de duda, y dónde estaban."""
    partes: list[str] = []
    marcas: list[Marca] = []
    margenes: list[str] = []
    cursor = largo = 0
    for hallado in _MARCA.finditer(texto or ""):
        partes.append(texto[cursor : hallado.start()])
        largo += hallado.start() - cursor
        cursor = hallado.end()
        if hallado.group("margen") is not None:
            nota = f"[margen: {hallado.group('margen').strip()}]"
            margenes.append(hallado.group("margen").strip())
            partes.append(nota)
            largo += len(nota)
            continue
        if hallado.group("palabra") is not None:
            leida, duda = hallado.group("palabra"), Duda.PROBABLE
        elif hallado.group("probable") is not None:
            leida, duda = hallado.group("probable").strip(), Duda.PROBABLE
        else:
            leida, duda = "", Duda.ILEGIBLE
        marcas.append(Marca(duda=duda, texto=leida, inicio=largo, fin=largo + len(leida)))
        partes.append(leida)
        largo += len(leida)
    partes.append((texto or "")[cursor:])
    return TextoMarcado(limpio="".join(partes), marcas=tuple(marcas), margenes=tuple(margenes))
