"""Lo que se leyó de cada hoja durante el trabajo, para no volver a leerla (2026-11-30).

La cascada de las resoluciones lee la hoja que la capa del escáner no dice --
la escrita a mano -- con el lector de pago; después, el nombre del PDF, la fila
del FUID y el revisor de fechas pedían el texto de esa misma hoja a la capa
(``text_of``), que en un manuscrito es basura: «m mmm I mF- >;r». Sin lo que
la IA leyó, la resolución salía sin fecha y sin lo que resuelve (carpeta 13 de
Medicina, 2026-11-30).

Aquí queda lo leído, por documento y hoja, mientras dura el proceso del trabajo
(los hilos de la cascada y la escritura del FUID corren en el mismo proceso).
``texto_de_la_hoja`` da la capa si dice algo, y si no, lo que se leyó.
"""

from __future__ import annotations

import threading

from ..domain.lectura_de_manuscritos import es_capa_de_manuscrito
from ..domain.legibility import is_garbled

_cerrojo = threading.Lock()
_leido: dict[tuple[str, int], str] = {}
#: Lo que leyó cada familia de lectores de la hoja manuscrita (el OCR, la
#: visión), para su índice probabilístico (2026-12-02).
_lecturas: dict[tuple[str, int], tuple] = {}


def clave_de(source: object) -> str | None:
    """Con qué se reconoce el documento de una fuente: su ruta, si la sabe."""
    return getattr(source, "clave_de_lo_leido", None)


def recordar(source: object, pagina: int, texto: str) -> None:
    """Guarda lo leído de una hoja, si la fuente dice quién es."""
    clave = clave_de(source)
    if clave is None or not (texto or "").strip():
        return
    with _cerrojo:
        _leido[(clave, pagina)] = texto


def leido(source: object, pagina: int) -> str | None:
    clave = clave_de(source)
    if clave is None:
        return None
    with _cerrojo:
        return _leido.get((clave, pagina))


def recordar_lecturas(source: object, pagina: int, lecturas: tuple) -> None:
    """Guarda lo que leyó cada familia de una hoja (``OcrResult.lecturas``), si las hay."""
    clave = clave_de(source)
    if clave is None or not lecturas:
        return
    with _cerrojo:
        _lecturas[(clave, pagina)] = tuple(lecturas)


def lecturas(source: object, pagina: int) -> tuple:
    """Lo que leyó cada familia de esa hoja en este trabajo, o vacío."""
    clave = clave_de(source)
    if clave is None:
        return ()
    with _cerrojo:
        return _lecturas.get((clave, pagina), ())


def olvidar(source: object) -> None:
    """Lo leído de un documento, fuera: al cerrar su trabajo."""
    clave = clave_de(source)
    if clave is None:
        return
    with _cerrojo:
        for llave in [llave for llave in _leido if llave[0] == clave]:
            del _leido[llave]
        for llave in [llave for llave in _lecturas if llave[0] == clave]:
            del _lecturas[llave]


def capa_que_no_dice(capa: str) -> bool:
    """Si la capa de texto de una hoja no sirve para leerla: vacía, mal decodificada o basura de manuscrito."""
    return not (capa or "").strip() or is_garbled(capa) or es_capa_de_manuscrito(capa)


def texto_de_la_hoja(source, pagina: int) -> str:
    """El texto de la hoja: su capa si dice algo; si no, lo que se leyó de ella en este trabajo."""
    try:
        capa = source.text_of(pagina)
    except Exception:  # noqa: BLE001 - sin capa, lo leído
        capa = ""
    if not capa_que_no_dice(capa):
        return capa
    return leido(source, pagina) or capa
