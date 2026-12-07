"""La hoja que comparten dos resoluciones de un libro copiado a mano (2026-11-30).

En los libros de resoluciones manuscritas de Medicina (carpeta «13. ACTA 15
FACULTAD MEDICINA 3270-3276») cada resolución se copia detrás de la anterior,
y cuando son cortas caben dos en la misma hoja: la pág. 3 de UPD3859705 trae
la Resolución Número 2 y la Número 3, cada una con su Resuelve, su «Dada en
Cartagena» y sus firmas. El agrupador sólo veía el primer número y la 3 se
perdía entera: sin PDF y sin fila en el FUID.

El operador eligió (2026-11-30) que la hoja vaya **en los dos PDF**, como la
que comparten dos actas del libro colectivo (UPD3859802, 2026-11-13), y que
se cuente en la primera: la carpeta no suma dos veces la misma hoja.

Aquí está lo que no depende de nada más que del texto: qué encabezados trae la
hoja y qué tramo de ella es de cada resolución, para que cada una se feche y se
resuma con lo suyo y no con lo de su vecina.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: El encabezado de una resolución copiada en el libro, solo en su renglón:
#: «Resolución Número 3.», «Resolución Nº 41», «Resolución No. 12-», y a lo
#: sumo su fecha detrás. En medio de un párrafo, «…según la Resolución Nº 12
#: de la Rectoría…», no es un encabezado: lleva texto antes en el renglón.
#: También «Resolución N.º 363.» y «Resolución #156.», como lee el OCR la mano
#: del Decano de Medicina de 1939-1946 (UPD3859716, 2026-12-01).
#: Detrás, sólo la fecha: «de 1.942», «de 17 de noviembre de 1.945». El
#: epígrafe partido -- «Por la cual se aclara la / Resolución Nº 24 de este
#: Despacho.» -- también empieza el renglón, y contaba como encabezado de la
#: hoja: la 025 pasaba a 024 y cruzaba su número con el de la 024 de verdad
#: (revisión del 2026-12-04).
#: Con los adornos de la mano alrededor del número: «= Resolución #4 =»,
#: «~Resolución Nº 4~», «Resolución Nº 3.-» (UPD3859691, 1951-1963: la
#: numeración vuelve a la 1 cada año y el adorno dejaba el encabezado sin leer;
#: 2026-12-07).
_DE_LA_FECHA = r"(?:de[l]?|\d[\d.,]*|(?:ene|feb|mar|abr|may|jun|jul|ago|sep|set|oct|nov|dic)[a-zñ]*\.?)"
_ENCABEZADO_DEL_LIBRO = re.compile(
    r"^[^\w\n]{0,3}Resoluci[oó]n\s+(?:N[uú]mero|N\.?[°º]|No\.?|N\.|\#)\s*(\d{1,4})\b[^\S\n]*[-.:–—=~]*"
    # La BIS, también la que el OCR lee con cifras: «#2-Bis» sale «2-815».
    r"(?:[^\S\n]*(?:bis|8[1i][5s])\b[^\S\n]*[-.:–—=~]*)?"
    rf"(?:[^\S\n]+de[l]?(?:[^\S\n]+{_DE_LA_FECHA}){{1,6}})?[^\S\n]*[-.,;:=~–—]*[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)

#: El encabezado con el número en blanco: «Resolución Número ...», «Resolución
#: Nº ____». La primera del libro de UPD3859705 abre así (2026-11-30).
_ENCABEZADO_SIN_NUMERO = re.compile(
    r"^[^\w\n]{0,3}Resoluci[oó]n\s+(?:N[uú]mero|N\.?[°º]|No\.?|N\.|\#)[^\S\n]*[.…_\-]*[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)

#: Cuántos números por delante del de la hoja puede estar la otra resolución
#: que abre en ella. En el libro van seguidas; un número lejano es una cita o
#: una mala lectura, no la siguiente.
SALTO_MAXIMO_DE_LA_SIGUIENTE = 3


def encabezados_de_la_hoja(texto: str) -> list[tuple[int, int]]:
    """Los encabezados de resolución de la hoja, en el orden del papel: ``(número, posición)``."""
    return [(int(hallado.group(1)), hallado.start()) for hallado in _ENCABEZADO_DEL_LIBRO.finditer(texto or "")]


def es_encabezado_del_libro(renglon: str) -> bool:
    """Si el renglón es, entero, el encabezado de una resolución del libro: «Resolución Nº 1», «- Resolución #3 -».

    Solo en su renglón, con a lo sumo su fecha detrás: lo que
    ``encabezados_de_la_hoja`` lee como encabezado.
    """
    return bool(_ENCABEZADO_DEL_LIBRO.match((renglon or "").strip()))


def abre_sin_numero_en_el_libro(texto: str) -> bool:
    """Si la hoja abre una resolución con el número en blanco: «Resolución Número ...»."""
    return bool(_ENCABEZADO_SIN_NUMERO.search(texto or ""))


def las_que_siguen(encabezados: Iterable[int], numero: int) -> list[int]:
    """De los números de los encabezados de una hoja, los de las resoluciones que abren detrás de la ``numero``.

    Sólo las siguientes de la serie (``SALTO_MAXIMO_DE_LA_SIGUIENTE``), una vez
    cada una y en el orden del papel.
    """
    siguientes: list[int] = []
    for otro in encabezados:
        if numero < otro <= numero + SALTO_MAXIMO_DE_LA_SIGUIENTE and otro not in siguientes:
            siguientes.append(otro)
    return siguientes


def _numero_de(codigo: str) -> int | None:
    """El número de la resolución de un código: «003-1924» → 3."""
    hallado = re.match(r"\d+", codigo or "")
    return int(hallado.group(0)) if hallado else None


def tramo_de_la_resolucion(texto: str, codigo: str) -> str:
    """Lo de la hoja que es de la resolución ``codigo`` cuando la hoja trae varias.

    Desde su encabezado hasta el de la siguiente. Si no abre en la hoja --
    viene de la anterior --, lo que hay antes del primer encabezado. Sin
    encabezados, o sin nada antes del primero, la hoja entera: ante la duda no
    se le quita texto a nadie.
    """
    numero = _numero_de(codigo)
    encabezados = encabezados_de_la_hoja(texto)
    if numero is None or not encabezados:
        return texto
    for indice, (otro, desde) in enumerate(encabezados):
        if otro == numero:
            hasta = next((p for n, p in encabezados[indice + 1 :] if n != numero), len(texto))
            return texto[desde:hasta]
    antes = texto[: encabezados[0][1]]
    return antes if antes.strip() else texto


def texto_de_su_tramo(compartidas, codigo: str, pagina: int, texto: str) -> str:
    """El texto de ``pagina`` que es de la resolución ``codigo``: su tramo si la hoja es compartida, si no entera."""
    return tramo_de_la_resolucion(texto, codigo) if pagina in compartidas else texto
