"""Las puntas de un documento: la hoja que lo abre y la que lo cierra (2026-12-01).

Un acta o una resolución empieza con su encabezado o su fórmula de apertura
--«Resolución Nº 363», «Acta Nº 24», «En la ciudad de Cartagena, a los…»-- y
termina con su cierre: «Comuníquese y cúmplase», «Dada en Cartagena…», «Para
constancia firman…», las firmas del Presidente y del Secretario. Una hoja que
cierra seguida de una que abre es una costura entre dos documentos, aunque el
número de la segunda no se lea, se repita (la BIS) o el OCR lo destroce.

El operador, 2026-12-01: «asegúrate que el bot razone al momento de saber cuál
es la primera página y cuál es la última, para evitar pegar imágenes de manera
indebida… que no exista ninguna página mal pegada en un PDF incorrecto».

Medido contra el inventario del cliente de la carpeta 13 de Medicina, sobre el
texto ya leído: en el libro de resoluciones del Decano 1939-1946 (UPD3859716),
308 costuras «cierra y abre», todas en un corte del inventario; en los libros
de actas manuscritas (UPD3859683, UPD3859689, UPD3859695) las pocas que no
caían en un corte eran aperturas reales que el inventario no listaba o tenía
corridas de folio.

La apertura es la del tipo del libro: en un libro de actas sólo abre un acta, y
en uno de resoluciones sólo una resolución. Así, la resolución copiada que un
acta trae como anexo se queda con su acta.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Sequence
from difflib import SequenceMatcher

#: Lo que cierra un documento, en el final de su hoja.
_CIERRE = re.compile(
    r"PARA\s+CONSTANCIA|EN\s+CONSTANCIA|EN\s+TESTIMONIO|SE\s+FIRMA\b|\bFIRMA[NM]\b"
    r"|COMUNIQUESE|CUMPLASE|PUBLIQUESE|NOTIFIQUESE|\bDAD[AO]\s+EN\s+C\w*"
    r"|SE\s+LEVANTO\s+LA\s+SESION|DIO\s+POR\s+TERMINAD|HAN\s+INTERVENIDO|HAYAN\s+INTERVENIDO|INTERVINIERON"
    # «Siendo las 5 p.m. se levanta la sesión» (Comité de Educación Médica, 1970).
    r"|LEVANTA\s+LA\s+SESION"
    # Las firmas al pie: el cargo de quien firma.
    r"|\bEL\s+SECRETARIO\b|\bLA\s+SECRETARIA\b|\bEL\s+PRESIDENTE\b|\bEL\s+DECANO\b\W*$"
)
#: Cuánto del final de la hoja se mira para el cierre: el último párrafo y las firmas.
LARGO_DEL_FINAL = 420
#: La fórmula de cierre deformada por la letra a mano: «publiquere»,
#: «comu mi quese», «Emisplase» (UPD3859691 hoja 151, 2026-12-11). Basta una
#: palabra así de parecida a la fórmula, o dos palabras pegadas que lo sean.
_FORMULAS_DEL_CIERRE = ("CUMPLASE", "COMUNIQUESE", "PUBLIQUESE", "NOTIFIQUESE")
PARECIDO_DE_LA_FORMULA = 0.8

#: El acta que abre: su encabezado --«Acta Nº 24», «Octa 0º 29», «Acta f 22»--
#: o su fórmula narrada, «En la ciudad de Cartagena, a los…», al principio de
#: un renglón y con a lo sumo tres marcas delante (el folio, el año, «Año
#: escolar»). «Lectura del Acta de la sesión anterior» no abre nada.
_ABRE_UN_ACTA = re.compile(
    r"^[^\w\n]{0,8}(?:[\w/.]{1,8}\s+){0,3}?"
    # «ACTANe 5», «ACTAN2 7»: el «Nº» pegado a «ACTA»; «ACTANDO» no.
    r"(?:[AO]CTA\s*N(?![A-Z]{2})|[AO]CTA\s+(?:[0O]\W|#|[A-Z]\s+\d)"
    r"|(?:EN|CON)\s+(?:LA\s+C[IU]\w{2,10}\s+DE|CARTAGENA\W))",
    re.MULTILINE,
)
#: La resolución que abre: «Resolución Nº 363», «Resolución #156», «Resolución
#: 8º 151», «Resolución Número 20», al principio de un renglón.
_ABRE_UNA_RESOLUCION = re.compile(
    r"^[^\w\n]{0,8}(?:[\w/.]{1,8}\s+){0,2}?RESOLUCI\w*\s+(?:N|#|\d|[2-9D]\W)", re.MULTILINE
)
#: Cuántos renglones del principio de la hoja se miran para la apertura.
RENGLONES_DEL_PRINCIPIO = 5

#: Las imágenes que el OCR incrusta en su markdown: «![img-0.jpeg](img-0.jpeg)».
_IMAGEN_DEL_OCR = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return _IMAGEN_DEL_OCR.sub(" ", sin_tildes.upper())


def cierra_su_documento(texto: str) -> bool:
    """Si la hoja termina como termina un documento: su fórmula de cierre o sus firmas.

    Las firmas sin artículo también: «Presidente: … Secretario» al pie, los dos
    cargos (Comité de Educación Médica, 1970-1972).
    """
    final = re.sub(r"\s+", " ", _plano(texto)).strip()[-LARGO_DEL_FINAL:]
    if _CIERRE.search(final) or ("PRESIDENT" in final and "SECRETARI" in final):
        return True
    # Las firmas leídas a medias, «Cel Presidule — Cel Secretario», y la
    # fórmula deformada (2026-12-11).
    return ("PRESID" in final and "SECRETAR" in final) or _formula_deformada(final)


def _formula_deformada(final: str) -> bool:
    palabras = re.findall(r"[A-Z]+", final)
    juntas = [*palabras, *(a + b for a, b in zip(palabras, palabras[1:], strict=False))]
    juntas += [a + b + c for a, b, c in zip(palabras, palabras[1:], palabras[2:], strict=False)]
    return any(
        abs(len(palabra) - len(formula)) <= 2 and SequenceMatcher(None, palabra, formula).ratio() >= PARECIDO_DE_LA_FORMULA
        for palabra in juntas
        if len(palabra) >= 6
        for formula in _FORMULAS_DEL_CIERRE
    )


def cierra_en_alguna(textos: Sequence[str]) -> bool:
    """Si alguna lectura de la hoja la lee cerrando su documento (2026-12-11).

    El operador: «debes analizar muy bien cada hoja». La hoja 151 de
    UPD3859691 la leyeron tres lectores; el texto elegido decía «publiquere …
    Cel Presidule» y otro decía, limpio, «Cúmplase, comuníquese y publíquese.
    El Presidente El Secretario». Mirar sólo el elegido soldó dos resoluciones.
    """
    return any(cierra_su_documento(texto) for texto in textos if texto)


def abre_en_alguna(textos: Sequence[str], abre: Callable[[str], bool]) -> bool:
    """Si alguna lectura de la hoja la lee abriendo un documento."""
    return any(abre(texto) for texto in textos if texto)


#: Un renglón que dice algo: con al menos una palabra de tres letras. Las
#: manchas del escaneo que la capa lee como «WM», «MM» o «'<^-» no cuentan, y
#: empujaban el encabezado fuera de los primeros renglones (UPD3859703 pág. 5).
_RENGLON_CON_PALABRAS = re.compile(r"[A-Z]{3}")


def _principio(texto: str) -> str:
    renglones = [renglon for renglon in _plano(texto).splitlines() if _RENGLON_CON_PALABRAS.search(renglon)]
    return "\n".join(renglones[:RENGLONES_DEL_PRINCIPIO])


#: La tabla con que abre un acta mecanografiada, «Fecha: Septiembre 2 de
#: 1.971 / Hora: / Sitio:», aunque el encabezado no se lea («ACTA I'I2»,
#: UPD3859703 pág. 15).
_ROTULOS_DE_LA_TABLA = (re.compile(r"\bFECHA\s*:"), re.compile(r"\bHORA\s*:"), re.compile(r"\b(?:SITIO|LUGAR)\s*:"))
ROTULOS_QUE_ABREN = 2


def abre_un_acta(texto: str) -> bool:
    """Si la hoja empieza un acta: su encabezado, su apertura narrada o su tabla de apertura en los primeros renglones."""
    principio = _principio(texto)
    if _ABRE_UN_ACTA.search(principio):
        return True
    return sum(1 for rotulo in _ROTULOS_DE_LA_TABLA if rotulo.search(principio)) >= ROTULOS_QUE_ABREN


#: La portada de un libro o de una sección: pocas palabras, «ACTAS CONSEJO
#: DIRECTIVO FACULTAD DE MEDICINA» (UPD3859703 pág. 14).
_PORTADA = re.compile(r"\bACTAS\b|\bLIBRO\b|\bRESOLUCIONES\b")
PALABRAS_DE_UNA_PORTADA = 30


def es_portada(texto: str) -> bool:
    """Si la hoja es la portada de un libro o de una sección: casi nada escrito, y lo que se escribe la nombra."""
    palabras = re.findall(r"[A-Z]{2,}", _plano(texto))
    return 0 < len(palabras) <= PALABRAS_DE_UNA_PORTADA and bool(_PORTADA.search(" ".join(palabras)))


def abre_una_resolucion(texto: str) -> bool:
    """Si la hoja empieza una resolución: «Resolución Nº …» en los primeros renglones."""
    return bool(_ABRE_UNA_RESOLUCION.search(_principio(texto)))


def es_costura(izquierda: str, derecha: str, abre: Callable[[str], bool]) -> bool:
    """Si entre dos hojas seguidas acaba un documento y empieza otro."""
    return cierra_su_documento(izquierda) and abre(derecha)


def tramos_por_las_puntas(
    paginas: Sequence[int],
    texto_de: Callable[[int], str],
    abre: Callable[[str], bool],
    *,
    no_abren: Collection[int] = (),
    lecturas_de: Callable[[int], Sequence[str]] | None = None,
) -> list[list[int]]:
    """Las hojas de un documento, partidas donde empieza otro.

    Una hoja empieza otro documento si abre y la hoja de delante en el papel
    cierra. Vale también para la hoja que vuelve al documento desde más
    adelante porque leyó su mismo número: la 157 de la hoja 322 de UPD3859716,
    detrás de las firmas de la 156, es otra resolución. La que vuelve sin que
    nada cierre delante -- el mismo número que reaparece en un expediente --
    se queda en su documento, como siempre.

    ``texto_de`` da el texto de cualquier hoja del papel, también de las que
    no son del documento. ``no_abren``: las hojas que el bot ya sabe que no
    abren aunque lo parezcan, como la copia de otra resolución que va dentro
    de la que la trae.

    ``lecturas_de`` da, además, lo que leyó cada lector de la hoja: la hoja se
    mira con todas sus lecturas, no sólo con la elegida (2026-12-11).
    """
    if not paginas:
        return []
    del_documento = set(paginas)

    def todas(pagina: int) -> list[str]:
        return [texto_de(pagina), *(lecturas_de(pagina) if lecturas_de is not None else ())]

    tramos = [[paginas[0]]]
    for pagina in paginas[1:]:
        if pagina not in no_abren and pagina > 1 and cierra_en_alguna(todas(pagina - 1)) and (
            abre_en_alguna(todas(pagina), abre)
            # La portada de la sección que viene va con lo que abre detrás de
            # ella, no con lo que acaba de cerrar (UPD3859703 págs. 14-15).
            or (pagina + 1 in del_documento and es_portada(texto_de(pagina)) and abre_en_alguna(todas(pagina + 1), abre))
        ):
            tramos.append([pagina])
        else:
            tramos[-1].append(pagina)
    return tramos
