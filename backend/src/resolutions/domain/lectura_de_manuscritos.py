"""La lectura de una hoja manuscrita: lo que se sabe de ella sin pagar (2026-11-30).

El operador, sobre la carpeta «13. ACTA 15 FACULTAD MEDICINA 3270-3276» (ocho
de sus once libros escritos a mano, 1913-1963): «necesito que el agente de leer
manuscritos sea muy minucioso, porque son muy enredados… que quede lo más
perfecto posible la habilidad de leer manuscritos, de cualquier tipo de
documento».

**La primera fuga estaba antes de leer.** El OCR de casa (Tesseract) lee lo
impreso y no la letra a mano; la cascada (``adapters.ocr_cascada``) pagaba al
de fuera sólo cuando el de casa no sacaba «nada que se parezca a texto»: doce
letras o cifras. De una hoja manuscrita Tesseract siempre saca basura de sobra
-- «fT- y6* />i Ot^ i*^¿ a^yt.,^£^» --, que contaba como lectura. En la muestra
pagada de la carpeta 13, cuatro de doce resoluciones del Decano no se leyeron
con la IA, y sin su «Resolución Nº …» se pegaron a sus vecinas.

**Lo que distingue la basura de la letra impresa**, medido el 2026-11-30 sobre
24 hojas manuscritas de siete libros y 14 impresas o de formulario (Medicina
1913-1972 y Secretaría 2005):

| | confianza de Tesseract | palabras con forma de palabra |
| --- | --- | --- |
| manuscritas | 0,3 a 0,6 | 0,48 o menos |
| impresas y formularios | 0,7 a 0,9 | 0,62 o más |

Una lectura con las dos cosas bajas es la de una hoja a mano y se pregunta al
lector de pago. Las dos a la vez: el sello a medio leer de una carta impresa
baja la confianza pero no la forma de sus palabras, y no se paga por él.
"""

from __future__ import annotations

import re
import unicodedata

#: Por debajo de esta confianza media, con pocas palabras de verdad, la lectura
#: de Tesseract es la de la letra a mano.
CONFIANZA_DE_LO_IMPRESO = 0.65
#: Qué parte de las palabras leídas tienen forma de palabra -- dos letras o más,
#: con vocal, sin cifras ni signos dentro -- en una lectura de lo impreso.
FORMA_DE_LO_IMPRESO = 0.55
#: Desde cuántas palabras se mide su forma; con menos, sólo la confianza.
PALABRAS_PARA_MEDIR_LA_FORMA = 6
#: Con menos palabras que eso, la confianza que hace falta para no escalar.
CONFIANZA_DE_UNA_LECTURA_CORTA = 0.5
#: La capa de texto del escáner no trae confianza: sólo la forma. Medido el
#: 2026-11-30, la capa de una hoja manuscrita tiene 0,29 o menos de palabras con
#: forma de palabra (15 hojas de seis libros) y la de una impresa 0,65 o más.
FORMA_DE_UNA_CAPA_IMPRESA = 0.45


def _sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()


def parte_con_forma_de_palabra(texto: str) -> float:
    """Qué parte de lo leído tiene forma de palabra: «facultad» sí, «y6*», «^¿» y «fT-» no."""
    palabras = (texto or "").split()
    if not palabras:
        return 0.0
    con_forma = 0
    for palabra in palabras:
        limpia = re.sub(r"^[\W_]+|[\W_]+$", "", _sin_tildes(palabra))
        if re.fullmatch(r"[a-zñ]{2,}", limpia) and re.search(r"[aeiou]", limpia):
            con_forma += 1
    return con_forma / len(palabras)


def es_lectura_de_manuscrito(texto: str, confianza: float) -> bool:
    """Si lo que leyó el OCR de casa es la basura que saca de una hoja escrita a mano.

    ``confianza`` es la media de Tesseract entre 0 y 1; cero si el motor no la
    da -- la capa de texto del escáner --, y entonces sólo cuenta la forma de
    las palabras (``FORMA_DE_UNA_CAPA_IMPRESA``).
    """
    palabras = (texto or "").split()
    if not palabras:
        return False
    if len(palabras) < PALABRAS_PARA_MEDIR_LA_FORMA:
        return 0 < confianza < CONFIANZA_DE_UNA_LECTURA_CORTA
    forma = parte_con_forma_de_palabra(texto)
    if confianza <= 0:
        return forma < FORMA_DE_UNA_CAPA_IMPRESA
    return confianza < CONFIANZA_DE_LO_IMPRESO and forma < FORMA_DE_LO_IMPRESO


def es_capa_de_manuscrito(texto: str) -> bool:
    """Si la capa de texto del escáner es la basura que dejó sobre una hoja escrita a mano."""
    return es_lectura_de_manuscrito(texto, 0.0)


#: Cuántas hojas manuscritas, reconocidas por el camino largo, bastan para dar
#: el libro entero por manuscrito. Tres y no una: una hoja suelta escrita a
#: mano -- una nota, una firma grande -- no hace manuscrito a un legajo impreso.
HOJAS_PARA_SABER_QUE_EL_LIBRO_ES_MANUSCRITO = 3
#: Y por cada hoja impresa sin capa que haya salido, cuatro manuscritas más: un
#: libro mezclado sigue probando primero con el OCR de casa.
MANUSCRITAS_POR_CADA_IMPRESA = 4


def es_un_libro_manuscrito(manuscritas: int, impresas: int) -> bool:
    """Si las hojas ya vistas de un libro dicen que las demás también van a mano.

    La capa del escáner no siempre lo dice: un libro sin capa, o con una que
    no tiene la forma de la basura de la letra a mano, sólo se revela hoja por
    hoja, cuando el OCR de casa falla y el de pago lee la franja. Pasadas unas
    cuantas así, probar Tesseract en cada hoja es una espera en balde
    (UPD3859716, 400 hojas sin capa, 2026-12-04).
    """
    return manuscritas >= HOJAS_PARA_SABER_QUE_EL_LIBRO_ES_MANUSCRITO and manuscritas >= (
        MANUSCRITAS_POR_CADA_IMPRESA * impresas
    )
