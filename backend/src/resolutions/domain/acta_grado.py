"""Las actas de grado de un PDF: dónde empieza cada una, su número y su fecha.

Medido sobre las cajas 00C003288 a 00C003290 de Odontología, de 1980 a 2025,
hay dos formas de libro:

* **Moderna** (2016 en adelante): un acta por graduado, una por página, con un
  número largo y consecutivo -- «ACTA DE GRADO N°. 054231116», 117, 118… -- y la
  fecha «a los doce (12) días del mes de Diciembre del año 2023». Antes de cada
  ceremonia, una portada y un listado («Actas de Grado No. 05417710 a 05417725»).
* **Antigua** (1980-2005): un acta por ceremonia -- «ACTA DE GRADO No. 03» --
  con el número repetido en una hoja por graduado, y la fecha en letras con la
  cifra entre paréntesis: «a los veintisiete (27) días del mes de Noviembre de
  mil novecientos ochenta (1.980)», muy maltratada por el OCR.

Una sola regla sirve a las dos: **un acta nueva empieza donde cambia su
número**; si el número no se lee, donde cambia la fecha; y ante la duda la hoja
se queda con el acta anterior. El listado y la portada no abren nada: sin
«en la ciudad de…» o «graduación» detrás del encabezado no es un acta, es su
índice o su constancia.

Sólo texto, sin leer imágenes: lo que trae la capa del escaneo.

Y una tercera, manuscrita (UPD3859802, 1983-2012): el **libro de actas
colectivas**, en que cada acta gradúa a una promoción -- «Acta de Grado Nº
05408120 a 05408124» con la lista de sus graduados -- y empieza a mitad de la
hoja en que acaba la anterior. Su reparto y su lectura van al final
(``reparto_del_libro_colectivo``): un PDF por acta, una fila por graduado
(2026-11-12).
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from .acta_consejo import ActaDeConsejo, ActasDelPdf, TramoDeActa, abre_con_la_ciudad
from .fechas import MESES, fecha_de_la_pagina, la_letra_corrige_la_cifra
from .graduado import (
    LUGARES_DE_EXPEDICION,
    PALABRAS_DEL_FORMULARIO_EN_EL_NOMBRE,
    cuanto_dice,
    dudas_de,
    graduado,
    titulo_limpio,
)
from .orden_por_el_folio import folios_corregidos, orden_por_el_folio

ROTULO = "ACTA DE GRADO"

#: «ACTA DE GRADO N°. 054231116», «ACTA DE GRADO NS 03», «ACTA DE GRADO N201»
#: (el º leído como 2), «acta, DE OHADO» (la G y la R que el OCR confunde).
_ENCABEZADO = re.compile(
    r"\bACTAS?\W{0,3}DE\W{0,2}[GCO]?[RH]ADOS?\W{0,3}"
    # El «°» que el OCR lee como 2, S o una O seguida de punto; nunca un 0,
    # que es la primera cifra de los números modernos («054231116»).
    r"(?:N\W{0,2}(?:[º°\"“^»S2]|O(?=\W))?\W{0,3}(?P<numero>\d{1,10}))?"
)
#: El listado de una ceremonia: «Actas de Grado No. 05417710 a 05417725».
_LISTADO = re.compile(r"^\s*(?:A|AL|HASTA)\s+\d{4,}")
#: Lo que sigue al encabezado de un acta de verdad, y no al de su listado o al
#: de una constancia que la cita.
_CUERPO = re.compile(r"EN LA CIUDAD|GRADUACION|DIAS? DEL MES")
VENTANA_DEL_CUERPO = 600

#: «(12) días del mes de Diciembre del año 2023», «(27) días del mes de
#: Noviembre de mil novecientos ochenta (1.980)».
_FECHA = re.compile(
    # El día no va pegado a una «/»: en «No. 29/05 días del mes de Julio» el 05
    # es del número del acta (Secretaría 3292, UPD3859825 p. 44; 2026-10-31).
    # «14( ) días»: el día a máquina delante del paréntesis vacío del formulario
    # (UPD3859808, 2000).
    r"(?<![/\d])\(?\s*(?P<dia>\d{1,2})\s*\(?\s*\)?\s*D\S{0,2}AS?\s+DEL?\s+MES\s+DE\s+(?P<mes>[A-Z]{4,11})\W+"
    # El punto de los miles, también como lo deja la capa sucia: «1*967»
    # (UPD3859700 hoja 92, 2026-12-04).
    # El siglo impreso y las dos cifras a mano: «de 19 60» (UPD3859688 pág. 182,
    # 2026-12-11: salía sin fecha y la IA, que leía 23-12-1960,
    # se descartaba porque el texto no la confirmaba).
    r"(?:DEL?\s+)?(?:A\S?O\s+)?(?:[A-Z ]{0,70}?)\(?\s*(?P<anio>(?:19|20)\s?\d\d|[12]\s*[.,*']\s*\d\s*\d\s*\d)\b"
)
#: La diligencia y el acta escritas a mano sin «días»: «a los 28 del mes de
#: junio de 1951», «a los 22 de junio de 1951» (UPD3859678 hojas 87, 116 y
#: 129 iban sin fecha; 200 lecturas de la caché así, 2026-12-07).
_A_LOS_SIN_DIAS = re.compile(
    r"\bA\W{1,3}LOS\W{1,3}(?P<dia>\d{1,2})\W{1,3}(?:DEL?\W{1,3}MES\W{1,3})?DE\W{1,3}(?P<mes>[A-Z]{4,11})\W{1,3}"
    r"(?:DEL?\W{1,3})?(?:A\S?O\W{1,3})?(?P<anio>(?:19|20)\d\d|1\s*[.,]\s*9\s*[.,]?\s*\d\s*\d)\b"
)
#: Para cuando el OCR desordenó la frase: el día entre paréntesis, un mes en
#: algún sitio y un año.
_DIA_SUELTO = re.compile(r"\(?\s*(\d{1,2})\s*\(?\s*\)\s*D")
_ANIO_SUELTO = re.compile(r"\(\s*([12]\s*[.,]?\s*\d\s*\d\s*\d)\s*\)|\b((?:19|20)\d\d)\b")
_PALABRA = re.compile(r"[A-Z]{4,11}")
PARECIDO_DEL_MES = 0.7


def _plano(texto: str) -> str:
    # El guion blando (U+00AD) con que la capa del escáner parte una palabra al
    # final del renglón la deja entera: «Oc­\ntubre» es «OCTUBRE», no «OC
    # TUBRE», que ya no es un mes (UPD3859700 hoja 92, 2026-12-04). Sólo parte
    # palabras: el apellido compuesto lleva el guion de siempre.
    sin_tildes = unicodedata.normalize("NFD", re.sub(r"\xad\s*", "", texto)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sin_tildes.upper())


def _mes(palabra: str) -> int | None:
    palabra = palabra.lower()
    if palabra in MESES:
        return MESES[palabra]
    parecido = difflib.get_close_matches(palabra, list(MESES), n=1, cutoff=PARECIDO_DEL_MES)
    return MESES[parecido[0]] if parecido else None


def _fecha(dia: int, mes: int | None, anio: str) -> date | None:
    if mes is None:
        return None
    try:
        valor = int(re.sub(r"\D", "", anio))
        if not 1900 <= valor <= 2100:
            return None
        return date(valor, mes, dia)
    except ValueError:
        return None


#: Los números que se escriben en letras en un acta de grado: el día y el año.
_UNIDADES = {
    "UN": 1, "UNO": 1, "PRIMERO": 1, "PRIMER": 1, "DOS": 2, "TRES": 3, "CUATRO": 4,
    "CINCO": 5, "SEIS": 6, "SIETE": 7, "OCHO": 8, "NUEVE": 9,
}
_DEL_DIEZ_AL_TREINTA = {
    "DIEZ": 10, "ONCE": 11, "DOCE": 12, "TRECE": 13, "CATORCE": 14, "QUINCE": 15,
    "DIECISEIS": 16, "DIECISIETE": 17, "DIECIOCHO": 18, "DIECINUEVE": 19, "VEINTE": 20,
    "VEINTIUNO": 21, "VEINTIUN": 21, "VEINTIDOS": 22, "VEINTITRES": 23, "VEINTICUATRO": 24,
    "VEINTICINCO": 25, "VEINTISEIS": 26, "VEINTISIETE": 27, "VEINTIOCHO": 28,
    "VEINTINUEVE": 29, "TREINTA": 30,
}
_DECENAS = {
    "VEINTE": 20, "TREINTA": 30, "CUARENTA": 40, "CINCUENTA": 50, "SESENTA": 60,
    "SETENTA": 70, "OCHENTA": 80, "NOVENTA": 90,
}
_PALABRAS_DE_NUMERO = {*_UNIDADES, *_DEL_DIEZ_AL_TREINTA, *_DECENAS, "NOVECIENTOS", "MIL", "Y"}
#: Cuánto se tiene que parecer una palabra mal leída a la de verdad: «NOOENTA» es
#: «NOVENTA», «AIETE» es «SIETE». Sólo en palabras de cinco letras o más: en
#: las cortas una letra cambiada ya es otra palabra.
PARECIDO_DEL_NUMERO = 0.8
#: Dónde acaba la frase de la fecha: lo que sigue es la resolución que autorizó
#: el acto, con su propia fecha.
_FIN_DE_LA_FRASE = re.compile(r"RESOLUCION|QUIEN AUTORIZO|POR MEDIO DE")
LARGO_DE_LA_FRASE = 260


#: Las de cuatro letras sólo se corrigen hacia una unidad o un número del día,
#: y con más exigencia: «SELS» es «SEIS» y «ECHO» es «OCHO», pero «DIAS» no es
#: «DOS».
_CORTAS = [p for p in (*_UNIDADES, *_DEL_DIEZ_AL_TREINTA) if 4 <= len(p) <= 5]
PARECIDO_DE_LAS_CORTAS = 0.75


def _palabra(token: str) -> str | None:
    """La palabra de número que el OCR quiso escribir, o ``None``."""
    if token in _PALABRAS_DE_NUMERO:
        return token
    if len(token) == 4:
        parecida = difflib.get_close_matches(token, _CORTAS, n=1, cutoff=PARECIDO_DE_LAS_CORTAS)
        return parecida[0] if parecida else None
    if len(token) < 5:
        return None
    parecida = difflib.get_close_matches(
        token, list(_PALABRAS_DE_NUMERO), n=1, cutoff=PARECIDO_DEL_NUMERO
    )
    return parecida[0] if parecida else None


#: El año en cifras entre paréntesis, con el punto de los miles: «(1.989)».
_ANIO_ENTRE_PARENTESIS = re.compile(r"\(\s*1\s*[.,]?\s*9\s*(\d)\s*(\d)\s*\)")


def fecha_en_letras(trozo: str) -> date | None:
    """La fecha escrita en letras, aunque el OCR haya desordenado la frase.

    Los libros de 1980 a 2005 son formularios con los huecos rellenos a máquina,
    y la capa de texto los saca en otro orden: «A LOS DE MIL NOVECIENTOS NOVENTA
    Y DOS ONCE DICIEMBRE» es «a los once días del mes de diciembre de mil
    novecientos noventa y dos». Las cifras entre paréntesis salen rotas --
    «(2?)», «(1.9s&)» -- y las letras no: se lee el año detrás de
    «novecientos» o «dos mil», el día en el número que sobra, y el mes donde
    esté. Un año a medias -- «OCHENTA Y» sin la unidad legible -- no se da por
    1980: o se completa con la cifra entre paréntesis o con la unidad que quedó
    más adelante, o no hay fecha.
    """
    sitios = list(re.finditer(r"[A-Z]+", trozo))
    tokens = [sitio.group(0) for sitio in sitios]
    palabras = [_palabra(token) for token in tokens]
    usados: set[int] = set()
    hasta = len(palabras)

    anio = None
    anio_en_letras = False
    for indice, palabra in enumerate(palabras):
        if palabra == "NOVECIENTOS":
            base, desde = 1900, indice + 1
        elif palabra == "MIL" and indice and palabras[indice - 1] == "DOS":
            base, desde = 2000, indice + 1
            usados.add(indice - 1)
        else:
            continue
        usados.add(indice)
        cola = _cola_del_anio(palabras, desde, base, usados, trozo)
        if cola is not None:
            anio = base + cola
            anio_en_letras = True
        break
    if anio is None:
        # El día en letras y el año en cifras: «A LOS DIEZ (LO) DIAS DEL MES DE
        # DICIEMBRE DE 2004». Sólo si no había un año en letras a medias, que
        # diría otra cosa.
        if any(palabra == "NOVECIENTOS" for palabra in palabras):
            return None
        # También con el punto de los miles: «de Junio de 1.915» (UPD3859683, 2026-12-02).
        en_cifras = re.search(r"\b(?:19|20)\d\d\b|\b1[.,]9\d\d\b|\b2[.,]0\d\d\b", trozo)
        if en_cifras is None:
            return None
        anio = int(re.sub(r"\D", "", en_cifras.group(0)))
        # El día en letras va delante del año: lo que sigue -- «compuesto de
        # los tres Dres» -- no es el día (la revisión del 2026-12-02).
        hasta = sum(1 for sitio in sitios if sitio.start() < en_cifras.start())

    # El día en cifras pegado al mes y el año en letras: «a 15 de julio de mil
    # novecientos cuarenta y seis» (UPD3859676 hoja 38, 2026-12-10). Sin esto
    # se tomaba como día el «dos» de «Resolución del día dos de mayo» y salía
    # el 02-07-1946. La cifra junto a su mes no tiene duda.
    for junto in _DIA_EN_CIFRAS_DEL_MES.finditer(trozo) if anio_en_letras else ():
        if (mes_junto := _mes(junto.group("mes"))) is not None:
            return _fecha(int(junto.group("dia")), mes_junto, str(anio))
    dia = None
    for indice, palabra in enumerate(palabras[:hasta]):
        if indice in usados or palabra is None:
            continue
        if palabra in _DEL_DIEZ_AL_TREINTA or palabra in _UNIDADES:
            dia = _UNIDADES.get(palabra) or _DEL_DIEZ_AL_TREINTA[palabra]
            # «VEINTE Y SEIS», «TREINTA Y UNO», y el «DIEZ Y SIETE» de los
            # libros viejos.
            if palabra in ("DIEZ", "VEINTE", "TREINTA") and palabras[indice + 1 : indice + 2] == ["Y"]:
                siguiente = palabras[indice + 2] if indice + 2 < len(palabras) else None
                if siguiente in _UNIDADES:
                    dia += _UNIDADES[siguiente]
            break
    mes = next((m for m in (_mes(token) for token in tokens if len(token) >= 4) if m), None)
    if dia is None or mes is None:
        return None
    return _fecha(dia, mes, str(anio))


#: «15 de julio», «15 julio»: el día en cifras junto a su mes.
_DIA_EN_CIFRAS_DEL_MES = re.compile(r"(?<![\d/#])(?P<dia>\d{1,2})\W{1,3}(?:DE\W{1,3})?(?P<mes>[A-Z]{4,11})\b")

_DOS_MIL_EXACTO = re.compile(r"DOS\s+MIL\W*\(\s*2\s*[.,]?\s*0\s*0\s*0\s*\)")


def _cola_del_anio(
    palabras: list[str | None], desde: int, base: int, usados: set[int], trozo: str
) -> int | None:
    """Lo que va detrás de «novecientos» o de «dos mil»: «noventa y dos», «tres»."""
    # «dos mil (2.000)»: el año 2000 no lleva nada detrás de «mil» (UPD3859808).
    if base == 2000 and _DOS_MIL_EXACTO.search(trozo):
        return 0
    # Entre «novecientos» y la decena puede colarse el día -- «MIL NOVECIENTOS
    # UN NOVENTA Y SEIS» -- o una palabra rota; se saltan sin consumirlas.
    for salto in range(3):
        posicion = desde + salto
        if posicion >= len(palabras):
            return None
        palabra = palabras[posicion]
        if palabra in _DECENAS and base == 1900:
            usados.add(posicion)
            return _decena_y_unidad(palabras, posicion, _DECENAS[palabra], usados, trozo)
        # «mil novecientos veintiséis (1926)»: de diez a veintinueve, una palabra.
        if base == 1900 and palabra in _DEL_DIEZ_AL_TREINTA:
            usados.add(posicion)
            return _DEL_DIEZ_AL_TREINTA[palabra]
        if base == 2000 and (palabra in _UNIDADES or palabra in _DEL_DIEZ_AL_TREINTA):
            usados.add(posicion)
            return _UNIDADES.get(palabra) or _DEL_DIEZ_AL_TREINTA[palabra]
    return None


def _decena_y_unidad(
    palabras: list[str | None], posicion: int, decena: int, usados: set[int], trozo: str
) -> int | None:
    """«OCHENTA Y SIETE», «OCHENTA YSIETE», «OCHENTA Y COLECTIVA SIETE» o «NOVENTA»."""
    siguiente = palabras[posicion + 1] if posicion + 1 < len(palabras) else None
    # Pegada: «OCHENTA YSIETE» -- la «Y» se la comió la unidad --.
    if siguiente in _UNIDADES:
        usados.add(posicion + 1)
        return decena + _UNIDADES[siguiente]
    resto = palabras[posicion + 1 : posicion + 4]
    if "Y" not in resto:
        # «MIL NOVECIENTOS NOVENTA DICIEMBRE»: el año es la decena sola.
        return decena
    tras_y = posicion + 1 + resto.index("Y") + 1
    usados.add(tras_y - 1)
    for otra in range(tras_y, min(tras_y + 2, len(palabras))):
        if palabras[otra] in _UNIDADES:
            usados.add(otra)
            return decena + _UNIDADES[palabras[otra]]
    # La unidad no está detrás de la «Y». La cifra entre paréntesis, si es de
    # la misma década: «OCHENTA Y (26) DIAS DEL MES DE (1989)».
    for cifras in _ANIO_ENTRE_PARENTESIS.finditer(trozo):
        if int(cifras.group(1)) * 10 == decena:
            return decena + int(cifras.group(2))
    # O la unidad que el formulario dejó más adelante: «QUINCE DE MIL
    # NOVECIENTOS OCHENTA Y … DICIEMBRE NUEVE».
    for otra in range(tras_y, len(palabras)):
        if palabras[otra] in _UNIDADES and otra not in usados:
            usados.add(otra)
            return decena + _UNIDADES[palabras[otra]]
    # A medias no vale: 1980 por «OCHENTA Y» desordenaba el libro entero.
    return None


#: «En Cartagena, a trece de Julio de …»: la fecha de las actas manuscritas de
#: examen desde 1934, sin «a los … días del mes».
_EN_CARTAGENA_A = re.compile(r"EN\s+(?:LA\s+C\w{4}D\s+DE\s+)?CARTAGENA\W{0,3}\s+A\s+(?!LOS\b)")


#: La fórmula de 1912: «El día 4 de Noviembre de mil novecientos doce», «el
#: día 4 de noviembre de 1925» (UPD3859682 pág. 20, 2026-12-07). El día en
#: cifras, el mes con su nombre y el año en cifras o en letras.
_EL_DIA_N_DE_MES = re.compile(
    r"\bEL\s+DIA\s+(?P<dia>\d{1,2})\s+(?:DEL\s+MES\s+)?DE\s+(?P<mes>[A-Z]{4,11})\s+(?:DE\s+|DEL\s+)?(?P<resto>.{0,80})"
)


def fecha_de_el_dia(plano: str) -> date | None:
    """La fecha de «El día 4 de Noviembre de mil novecientos doce»; ``None`` si el acta no la escribe así."""
    for hallada in _EL_DIA_N_DE_MES.finditer(plano):
        mes = _mes(hallada.group("mes"))
        if mes is None:
            continue
        resto = hallada.group("resto")
        if en_cifras := re.match(r"((?:18|19|20)\d\d|1\s*[.,]\s*[89]\s*\d\s*\d)\b", resto):
            anio = re.sub(r"\D", "", en_cifras.group(1))
        else:
            # El año en letras: se lee con la frase entera, con el día en letras
            # puesto delante para que ``fecha_en_letras`` tenga los tres datos.
            en_letras = fecha_en_letras(f"UNO DE {hallada.group('mes')} DE {resto}")
            if en_letras is None:
                continue
            anio = str(en_letras.year)
        if (fecha := _fecha(int(hallada.group("dia")), mes, anio)) is not None:
            return fecha
    return None


#: Cómo leyó ``fecha_de_grado_y_como`` la fecha: la forma entera, la frase en
#: letras, o las piezas sueltas del OCR revuelto (el respaldo).
POR_LA_FORMA = "forma"
POR_LAS_LETRAS = "letras"
POR_PIEZAS = "piezas"


#: Cuánto se mira delante de la cifra del día para hallar el día en letras.
LETRAS_DELANTE_DEL_DIA = 40
#: Las decenas que llevan detrás «y» y la unidad: «veinte y siete», «diez y seis».
_DECENAS_DEL_DIA = {"DIEZ": 10, "VEINTE": 20, "TREINTA": 30}


def dia_en_letras_delante(plano: str, inicio: int) -> int | None:
    """El día escrito en letras justo delante de su cifra, «a los VEINTISIETE (24) días»; ``None`` si no lo hay.

    Lee las tres últimas palabras antes de la cifra, sólo si son palabras de
    número enteras: «VEINTISIETE», «VEINTE Y SIETE», «DIEZ Y SEIS». Una
    parecida no vale -- «TRESE» no es «TRES» --: para corregir una cifra hace
    falta leer la palabra. Sólo un día posible, de 1 a 31.
    """
    tokens = re.findall(r"[A-Z]+", plano[max(0, inicio - LETRAS_DELANTE_DEL_DIA) : inicio])[-3:]
    palabras = [token if token in _PALABRAS_DE_NUMERO else None for token in tokens]
    if not palabras or palabras[-1] is None:
        return None
    ultima = palabras[-1]
    valor = _UNIDADES.get(ultima) or _DEL_DIEZ_AL_TREINTA.get(ultima)
    if valor is None:
        return None
    if ultima in _UNIDADES and len(palabras) == 3 and palabras[1] == "Y" and palabras[0] in _DECENAS_DEL_DIA:
        valor += _DECENAS_DEL_DIA[palabras[0]]
    return valor if 1 <= valor <= 31 else None


#: La frase de la fecha con el día y el año, sea cual sea lo que se leyó en el
#: lugar del mes: «a los veintitrés (23) días del mes de 16 de 1958».
_FECHA_CON_CUALQUIER_MES = re.compile(
    r"(?<![/\d])\(?\s*(?P<dia>\d{1,2})\s*\)?\s*D\S{0,2}AS?\s+DEL?\s+MES\s+DE\s+(?P<mes>\S{1,12})\s+"
    r"DEL?\s+(?:A\S?O\s+)?\(?\s*(?P<anio>(?:19|20)\d\d|1\s*[.,]\s*9\s*\d\s*\d)\b"
)
#: Lo que copia la IA del acta: «FECHA: 23-16-1958».
_FECHA_COPIADA = re.compile(r"\bFECHA\s*:\s*(?P<dia>\d{1,2})\s*[-/]\s*(?P<mes>\d{1,2})\s*[-/]\s*(?P<anio>(?:19|20)\d\d)\b")


@dataclass(frozen=True, slots=True)
class FechaAMedias:
    """La fecha del papel con el día y el año leídos y el mes no: «a los 23 días del mes de 16 de 1958»."""

    dia: int
    anio: int
    #: Lo que se leyó en el lugar del mes, tal cual: «16».
    mes_leido: str


def fecha_a_medias(texto: str) -> FechaAMedias | None:
    """El día y el año de la frase de la fecha cuando su mes no se deja leer; ``None`` si se lee entera o no está.

    El examen final de grado de 1958 (UPD3859688 hoja 27, 2026-12-10): el OCR
    de pago leyó «a los veintitrés (23) días del mes de 16 de 1958» -- «Abril»
    a mano -- y la IA copió «FECHA: 23-16-1958». La fecha no se podía armar, y
    el agente de los datos vacíos escribió «no está en el papel»: estaba, menos
    el mes. Con esto se relee su renglón y, si no, se dice qué se leyó.
    """
    if fecha_de_grado(texto) is not None:
        return None
    plano = _plano(texto)
    for match in (*_FECHA_CON_CUALQUIER_MES.finditer(plano), *_FECHA_COPIADA.finditer(plano)):
        dia, anio = int(match.group("dia")), int(re.sub(r"\D", "", match.group("anio")))
        mes = match.group("mes")
        legible = (1 <= int(mes) <= 12) if mes.isdigit() else _mes(mes) is not None
        if 1 <= dia <= 31 and not legible:
            return FechaAMedias(dia, anio, mes)
    return None


def fecha_de_grado(texto: str) -> date | None:
    """La fecha de la ceremonia escrita en el cuerpo del acta, o ``None``."""
    return fecha_de_grado_y_como(texto)[0]


def fecha_de_grado_y_como(texto: str) -> tuple[date | None, str]:
    """La fecha de la ceremonia y cómo se leyó (``POR_LA_FORMA``, ``POR_LAS_LETRAS``, ``POR_PIEZAS``); ``(None, "")`` si no.

    El revisor de fechas (2026-11-10) sólo corrige con la forma entera o la
    frase en letras: el respaldo por piezas junta un día suelto, un año suelto
    y la primera palabra que se parezca a un mes, y en «15 ( ) DIAS … 1987 …
    JULIO» corregía la ceremonia del 23/01/1987 al 15/07/1987. La fecha que
    devuelve es la misma de siempre.
    """
    plano = _plano(texto)
    for match in _FECHA.finditer(plano):
        dia = int(match.group("dia"))
        # «a los veintisiete (24) días del mes de Enero de 1961»: el 7 a mano
        # leído como 4. La palabra entera casi nunca se lee mal; la cifra, sí.
        # Si las dos no dicen lo mismo, manda la letra (UPD3859700, 2026-12-02).
        en_letras = dia_en_letras_delante(plano, match.start())
        # Sólo si la letra es el número entero: en «veinti siete (27)» la
        # unidad es un trozo y la cifra está bien (``la_letra_corrige_la_cifra``).
        corrige = en_letras is not None and la_letra_corrige_la_cifra(en_letras, dia)
        fecha = _fecha(en_letras if corrige else dia, _mes(match.group("mes")), match.group("anio"))
        if fecha is not None:
            return fecha, POR_LAS_LETRAS if corrige else POR_LA_FORMA
    # En letras: el formulario de los libros viejos, con las cifras rotas.
    # Primero detrás de «a los»; y si el día quedó delante -- la capa pone
    # «Diez y siete ( J días del mes de» antes de «En la ciudad» --, la frase
    # entera desde el encabezado del acta.
    inicio = plano.find("A LOS", max(0, plano.find("EN LA CIUDAD")))
    # Y el acta manuscrita de 1934-1946 sin «a los … días»: «En Cartagena, a
    # trece de Julio de mil novecientos treinta y cinco» (UPD3859999).
    sin_dias = _EN_CARTAGENA_A.search(plano)
    for desde in (inicio, plano.find("ACTA DE GRADO"), sin_dias.start() if sin_dias else -1):
        if desde < 0:
            continue
        frase = plano[desde : desde + LARGO_DE_LA_FRASE + 120]
        fin = _FIN_DE_LA_FRASE.search(frase)
        fecha = fecha_en_letras(frase[: fin.start()] if fin else frase)
        if fecha is not None:
            return fecha, POR_LAS_LETRAS
    # Después de las letras, que ya leían bien las que la llevan: sólo donde
    # hoy no había fecha.
    for sin_dias in _A_LOS_SIN_DIAS.finditer(plano):
        if (fecha := _fecha(int(sin_dias.group("dia")), _mes(sin_dias.group("mes")), sin_dias.group("anio"))) is not None:
            return fecha, POR_LA_FORMA
    if (del_dia := fecha_de_el_dia(plano)) is not None:
        return del_dia, POR_LA_FORMA
    if (en_la_hoja := fecha_en_toda_la_hoja(plano)) is not None:
        return en_la_hoja
    # El OCR de los libros viejos mezcla la frase: se busca cada pieza por su lado.
    inicio = plano.find("EN LA CIUDAD")
    trozo = plano[inicio : inicio + 400] if inicio >= 0 else plano[:600]
    dia = _DIA_SUELTO.search(trozo)
    anio = _ANIO_SUELTO.search(trozo)
    mes = next((m for m in (_mes(p) for p in _PALABRA.findall(trozo)) if m), None)
    if dia and anio:
        fecha = _fecha(int(dia.group(1)), mes, anio.group(1) or anio.group(2))
        return (fecha, POR_PIEZAS) if fecha is not None else (None, "")
    return None, ""


#: Una fecha completa en cifras esté donde esté la hoja: «25 de Abril de 1946»,
#: «25 Abril 1946», «a 25 de Abril del año 1946». El día no va pegado a una «/»
#: ni a otra cifra: «c.c #1086419» no es un día.
_DIA_MES_ANIO = re.compile(
    # «a los 16- días del mes de Enero 1948», el formulario de 1948 (UPD3859677).
    r"(?<![/\d])(?P<dia>\d{1,2})\W{1,3}(?:DIAS?\W{1,3}DEL?\W{1,3}MES\W{1,3})?(?:DE\W{1,3})?(?P<mes>[A-Z]{4,11})\W{1,3}"
    r"(?:DEL?\W{1,3})?(?:A\S?O\W{1,3})?(?P<anio>(?:19|20)\d\d|1\s*[.,]\s*9\s*[.,]?\s*\d\s*\d)\b"
)
#: El año también como «1.946» y «1.9.46» (UPD3859676 hoja 9, 2026-12-10).
#: Y con el mes delante: «Abril 25 de 1946».
_MES_DIA_ANIO = re.compile(
    r"\b(?P<mes>[A-Z]{4,11})\W{1,3}(?P<dia>\d{1,2})\W{1,3}(?:DEL?\W{1,3})?(?:A\S?O\W{1,3})?"
    r"(?P<anio>(?:19|20)\d\d|1\s*[.,]\s*9\s*[.,]?\s*\d\s*\d)\b"
)
#: Lo que se mira antes del nombre de un mes para leer la fecha en letras.
_ANTES_DEL_MES = 60


#: «a los veinte y ocho días del mes de Noviembre,» y «a 28 de Noviembre.»: el
#: día y el mes, sin año (UPD3859676 hojas 50 y 52, 2026-12-10).
_DIA_Y_MES_SIN_ANIO = re.compile(
    r"\bA\W{1,3}(?:LOS?\W{1,3})?(?P<dia>\d{1,2}|[A-Z]+(?:\W{1,3}Y\W{1,3}[A-Z]+)?)\W{1,3}(?:\(\d{1,2}\)\W{0,3})?"
    r"(?:DIAS?\W{1,3}DEL?\W{1,3}MES\W{1,3})?DE\W{1,3}(?P<mes>[A-Z]{4,11})\b(?!\W{1,3}(?:DEL?\W{1,3})?(?:A\S?O\W{1,3})?(?:\d|MIL\b))"
)


def _dia_de_las_palabras(dia: str) -> int | None:
    """«28», «VEINTIOCHO», «VEINTE Y OCHO» o «VEINTI Y OCHO»: el día, de 1 a 31; ``None`` si no lo es."""
    if dia.isdigit():
        valor = int(dia)
        return valor if 1 <= valor <= 31 else None
    palabras = re.findall(r"[A-Z]+", dia)
    if len(palabras) == 1:
        return _UNIDADES.get(palabras[0]) or _DEL_DIEZ_AL_TREINTA.get(palabras[0])
    if len(palabras) == 3 and palabras[1] == "Y" and palabras[2] in _UNIDADES:
        decena = next((valor for raiz, valor in (("DIE", 10), ("VEINT", 20), ("TREINT", 30)) if palabras[0].startswith(raiz)), None)
        if decena is not None and 1 <= decena + _UNIDADES[palabras[2]] <= 31:
            return decena + _UNIDADES[palabras[2]]
    return None


def dia_y_mes_sin_anio(texto: str) -> tuple[int, int] | None:
    """El día y el mes de la frase de la fecha que no dice el año; ``None`` si no la hay o si la hoja trae una fecha entera."""
    plano = _sin_cortes(_plano(texto))
    if fecha_en_toda_la_hoja(plano) is not None:
        return None
    for hallada in _DIA_Y_MES_SIN_ANIO.finditer(plano):
        mes = MESES.get(hallada.group("mes").lower())
        dia = _dia_de_las_palabras(hallada.group("dia"))
        if mes is not None and dia is not None:
            return dia, mes
    return None


#: Los meses como los abreviaba la mano de los años 20 y 30: «a los 11 días del
#: mes de Septbre de 1936» (UPD3859679 hoja 10, 2026-12-10: el PDF salió con
#: una fecha de 1910 tomada de otra parte de la hoja). Sólo aquí: la tabla común
#: de ``fechas`` la usan todas las rutas.
_MESES_ABREVIADOS = {
    "septbre": 9, "setbre": 9, "sepbre": 9, "sbre": 9, "septbr": 9,
    "octbre": 10, "obre": 10, "octbr": 10,
    "novbre": 11, "nobre": 11, "nbre": 11, "novbr": 11,
    "dicbre": 12, "dbre": 12, "dicbr": 12,
}  # fmt: skip


def fecha_en_toda_la_hoja(plano: str) -> tuple[date, str] | None:
    """La primera fecha completa de la hoja, esté donde esté, y cómo se leyó; ``None`` si no hay.

    El último recurso de ``fecha_de_grado_y_como``, cuando ninguna fórmula del
    acta casó. El operador, 2026-12-10, con la diligencia de posesión «En
    Cartagena, a 25 de Abril de 1946. Se presentó al Despacho…» (Medicina,
    Interno del Hospital Santa Clara): salía sin fecha porque ninguna fórmula
    esperaba «a 25 de» -- sin «los», sin «días», en cifras --, y la búsqueda
    general de la correspondencia no acepta años anteriores a 1990. «Que no la
    busque en un solo lugar, sino en toda la página.»

    Primero en cifras, en el orden de la hoja; después en letras, alrededor de
    cada nombre de mes. La primera fecha de la hoja es la del acta: lo que se
    cita después -- el decreto del nombramiento -- viene detrás.
    """
    halladas: list[tuple[int, date, str]] = []
    for patron in (_DIA_MES_ANIO, _MES_DIA_ANIO):
        for match in patron.finditer(plano):
            nombre_del_mes = match.group("mes").lower()
            if (mes := MESES.get(nombre_del_mes) or _MESES_ABREVIADOS.get(nombre_del_mes)) is None:
                continue
            if (fecha := _fecha(int(match.group("dia")), mes, match.group("anio"))) is not None:
                halladas.append((match.start(), fecha, POR_LA_FORMA))
    for match in _PALABRA.finditer(plano):
        if match.group(0).lower() not in MESES:
            continue
        # La que ya se halló en cifras en este mismo sitio no se cuenta dos veces.
        if any(abs(sitio - match.start()) <= _ANTES_DEL_MES for sitio, _, _ in halladas):
            continue
        desde = max(0, match.start() - _ANTES_DEL_MES)
        if (fecha := fecha_en_letras(plano[desde : match.end() + LARGO_DE_LA_FRASE])) is not None:
            halladas.append((match.start(), fecha, POR_LAS_LETRAS))
            break
    if not halladas:
        return None
    _, fecha, como = min(halladas, key=lambda hallada: hallada[0])
    return fecha, como


@dataclass(frozen=True, slots=True)
class AperturaDeGrado:
    """Una hoja que abre un acta de grado, con lo que se leyó de ella."""

    pagina: int
    numero: str | None
    fecha: date | None


def apertura(texto: str, pagina: int = 1) -> AperturaDeGrado | None:
    """Si la hoja abre un acta de grado: su número y su fecha, o ``None``."""
    plano = _plano(texto)
    for match in _ENCABEZADO.finditer(plano):
        detras = plano[match.end() :]
        if match.group("numero") and _LISTADO.match(detras):
            continue
        if not _CUERPO.search(detras[:VENTANA_DEL_CUERPO]):
            continue
        numero = match.group("numero")
        # Ningún acta es la cero: «No. 0» es una cifra que el OCR cortó -- el
        # «01» con la segunda leída como letra --, y se trata como no leído
        # para que decida la fecha.
        if numero is not None and not numero.strip("0"):
            numero = None
        return AperturaDeGrado(pagina, numero, fecha_de_grado(texto))
    return None


#: Lo que dice una hoja de la ceremonia que no es de ningún graduado: el
#: listado de graduandos, la resolución que autoriza la ceremonia, la portada o
#: el separador de cada ceremonia («GRADUADOS JULIO 22 DE 2005»).
_DE_LA_CEREMONIA = re.compile(
    r"RESOLUCION\s+N|LISTADO|GRADUANDOS|GRADUADOS|CEREMONIA\s+DE\s+GRADO|ACTAS\s+DE\s+GRADO"
    # La hoja que cierra el libro manuscrito: «Son la última acta… queda cerrado el presente libro».
    r"|ULTIMA\s+ACTA|PRESENTE\s+LIBRO"
)
#: Lo que trae el cuerpo de un acta de graduado: con tres de cuatro, la hoja es
#: un acta aunque su encabezado no se lea.
_CUERPO_DEL_ACTA = ("EN LA CIUDAD", "GRADUACION", "CIUDADANIA", "JURAMENTO")
CUERPO_MINIMO = 3
GRADUADO = "graduado"
CEREMONIA = "ceremonia"
SIGUE = "sigue"
ROTULO_DE_CEREMONIA = "CEREMONIA DE GRADO"


#: El acta manuscrita de 1924-1946 (20. ACTAS DE GRADO 3362): «En la ciudad de
#: Cartagena, a los veinticuatro días del mes de Febrero de mil novecientos
#: veintiséis (1926), se constituyó … el Consejo Examinador … con el fin de
#: practicar el quinto examen preparatorio de grado del alumno Jesús Mª Barrios
#: J.», o «… el examen final de grado del alumno …». Una por página.
_EXAMEN_ANTIGUO = re.compile(
    # «En la ciudad de Cartagena», «En la cuidad…», «En la unidad…» (la IA, 1960) o, desde 1935, «En Cartagena, a…»;
    # desde 1943, «En el Paraninfo de la Universidad de Cartagena, a…» y el «Jurado Examinador».
    r"(?:EN\s+(?:LA\s+[CU]\w{3,5}D\s+DE\s+|EL\s+\w{6,10}\s+DE\s+LA\s+UNIVERSIDAD\s+DE\s+)?CARTAGENA"
    # «En la ciudad a los veintiún días…», sin «de Cartagena» (UPD3859689 pág. 30, 1945).
    r"|EN\s+LA\s+[CU]\w{3,5}D\s+A\s+L[OA]S\b"
    # Y la fórmula sola, «…, a los seis (6) días del mes de…», cuando el OCR se
    # come la ciudad o la lee «En Cátedra» (págs. 143 y 148, 1940-1941): el
    # operador, 2026-12-03, «cada vez que diga… a los… días de…, es un acta».
    r"|\bA\s+L[OA]S?\s+(?:\w+\s+){0,3}(?:\(\s*\d{1,2}\s*\)\s+)?DIAS\s+DE(?:L\s+MES\s+DE)?\b"
    # 1912: «El día 4 de Noviembre de mil novecientos doce … se reunieron»
    # (UPD3859682 pág. 20, 2026-12-07).
    r"|\bEL\s+DIA\s+(?:\w+\s+){1,2}(?:DE\s+)?(?:ENERO|FEBRERO|MARZO|ABRIL|MAYO|JUNIO|JULIO|AGOSTO|SEP?TIEMBRE"
    r"|OCTUBRE|NOVIEMBRE|DICIEMBRE)\b)"
    r".{0,900}?(?:EXAMEN.{0,40}?(?:PREPARATORI|GRADO)"
    # El examen anual de los cursos, y el jurado «que ha de examinar a los
    # alumnos de tercer y cuarto año» de 1912 (UPD3859682, 2026-12-07).
    r"|EXAMEN(?:ES)?\W{1,3}ANUAL|JURADO\s+QUE\s+HA\s+DE\s+EXAMINAR"
    # El supletorio, la habilitación, la revalidación y la revisión, como los
    # escribe la IA: «exámenes supletorios», «supletivo», «ha- bilitación»
    # (UPD3859689, 2026-12-03).
    r"|EXAMEN(?:ES)?\W{1,3}(?:DE\W{1,3})?(?:SU[PF]L\w{3,8}|HA\W{0,3}BIL\w{0,4}CI\w*|(?:R[EI])?VALIDACI\w*|REVISION|ADMISION)"
    # «el Jurado examinados para verificar el máximo de Grado» (la IA, 1960).
    # «el Concejo Examinador», con C, como lo escribe el papel de 1940, y «el
    # Tribunal Examinador» (1946), también como lo deja el OCR: «el Tribunal
    # Era- minador» (UPD3859689 pág. 78, 1927).
    r"|CON[CS]EJO\s+EXAMINAD\w*|(?:JURADO|TRIBUNAL)\s+(?:DE\s+)?(?:EXA|E[RS]A)MINAD\w*"
    # Desde 1965, sin examen ni tesis: «… con el fin de conferirse el grado de
    # Doctor en Odontología … al alumno de esta Facultad Sr. …» (2026-11-28).
    # Y como lo escribe la máquina del «ACTA DE GRADO ESPECIAL» de 1969-1971,
    # «con el fin de conferior el grado»: sin la apertura legible y citando
    # «mediante la Resolución Nº 21», la hoja pasaba por la de la ceremonia y su
    # alumno se perdía (UPD3859700 hojas 98 y 103, 2026-12-07).
    r"|CONFERI(?:R\w*|OR)\s+EL\s+GRADO"
    # 1914-1915: «el Jurado de examen … con el fin de practicar el primer
    # preparatorio de grado del alumno N.» (UPD3859683 pág. 57, 2026-12-02).
    r"|JURADO\s+DE\s+EXAMEN|\b(?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO)O?\s+(?:EXAMEN\s+)?PREPARATORI)"
)


#: El párrafo con que abre el formulario impreso del acta de grado de Medicina
#: (1946-1975): «En la ciudad de Cartagena, a los … se constituyó en el
#: Paraninfo de la Universidad de Cartagena, el Consejo Examinador integrado
#: por los Profesores … quien la preside …». Cada hoja del libro es un acta.
#: La capa del escáner lee el formulario por bloques, revueltos y con letras
#: cambiadas -- «QONSEJO», «CONEJO EXAMINADOR», «EXAIIIINADOR» --, y
#: ``_EXAMEN_ANTIGUO``, que pide la frase en orden, no lo reconocía: 24 actas
#: de UPD3859684 iban pegadas a la de delante. Comprobado en el papel: 196
#: actas, una por hoja (2026-12-01). Son frases
#: del párrafo que abre, no del cierre: el vuelto de un acta de dos hojas no
#: trae tres.
_APERTURA_DEL_FORMULARIO = (
    re.compile(r"CONST\w{0,3}TU\w{0,2}O\b"),
    re.compile(r"PAR\w?N\w{0,2}NFO"),
    re.compile(r"INTEGRA\w{0,3}\W{0,3}POR\b"),
    re.compile(r"\bLA\s+P\w{0,2}ESIDE\b"),
    re.compile(r"(?:CO\w{1,4}O|JURADO)\s+E\w{0,3}MI\w{0,4}ADOR|\bEXAMINADOR\b"),
    re.compile(r"C\w?RTAGENA\W{0,3}\s*A\s+LOS\b"),
)
#: Cuántas de las seis frases hacen falta: el OCR se come alguna.
FRASES_DE_APERTURA_MINIMAS = 3
#: La constancia que copia un acta dice las mismas frases: no abre un acta.
_CONSTANCIA_QUE_COPIA = re.compile(r"HACE\W{0,3}CONSTAR|\bCERTIFICA\b|\bCOPIA\s+(?:FIEL|AUTENTICA)")


def abre_el_formulario(plano: str) -> bool:
    """Si la hoja trae el párrafo que abre el formulario del acta, en cualquier orden.

    ``plano`` va ya sin tildes y en mayúsculas (``_plano``).
    """
    if _CONSTANCIA_QUE_COPIA.search(plano):
        return False
    return sum(1 for frase in _APERTURA_DEL_FORMULARIO if frase.search(plano)) >= FRASES_DE_APERTURA_MINIMAS



#: La carta con que un graduado autoriza a otro: «… autorizo a TATIANA … para
#: recibir en mi nombre los certificados … y mi Acta de Grado …». Nombra el
#: acta de grado y los «días del mes» de su fecha, pero no es un acta (1990-1994
#: TOMO I pág. 139, 2026-11-27). El acta dice «quien autorizó el acto».
_CARTA_QUE_AUTORIZA = re.compile(r"\bAUTORIZO\s+(?:A|AL|A\s+LA)\b.{0,160}?\bPARA\s+(?:QUE\s+)?(?:ME\s+)?(?:RECIB|RECLAM|RETIR)|\bEN\s+MI\s+NOMBRE\b")
#: La nota que anula un acta, al pie de su vuelto: «Nota: El presente acta fue
#: anulada por no ajustarse a las normas legales» (1952-1959, 2026-11-28).
_NOTA_DE_ANULACION = re.compile(r"\b(?:EL|LA)\s+PRESENTE\s+ACTA\s+FU\w{0,2}\s+ANULAD[AO]\b|\bACTA\s+FU\w{0,2}\s+ANULAD[AO]\b")


def anulada_por_su_nota(paginas: Sequence[str]) -> str | None:
    """Por qué el acta de un graduado está anulada, si alguna de sus hojas lo dice; ``None`` si no.

    Las actas 129 a 140 del libro de 1952-1959 se anularon «por no ajustarse a
    las normas legales» y se volvieron a escribir en el libro siguiente: el
    vuelto de cada una lo dice al pie (2026-11-28).
    """
    for texto in paginas:
        plano = _sin_cortes(_plano(texto or ""))
        if _NOTA_DE_ANULACION.search(plano):
            folio = re.search(r"\bVER\s+FOLIO\W{0,3}(?:N\W{0,3}[O0]?\W{0,3})?(\d{1,3})", plano)
            return "el acta dice que se anuló" + (f" (la nota remite al folio {folio.group(1)} de otro libro de actas)" if folio else "")
    return None


#: La cabeza del acta de una ceremonia colectiva: «ACTA DE GRADO COLECTIVO» (1962,
#: 1963) y «ACTA DE GRADO - Promoción 1.972 - Graduación Junio 29/73»
#: (UPD3859700, 2026-12-02). La capa sucia se come la «ACTA»: «rA DE GRADO
#: COLECTIVO». No «graduación colectiva», que dicen también las actas de uno.
_CABEZA_COLECTIVA = re.compile(
    r"\bGRAD\w?\W{1,4}COLECT\w{2,4}\b"
    r"|\bACTA\W{1,4}DE\W{1,4}GRADO\b.{0,40}?\bPROMOCI\w{1,3}\b.{0,60}?\bGRADUACI\w{1,3}\b"
)
#: Hasta dónde va la cabeza del acta, donde se busca si es colectiva.
LETRAS_DE_LA_CABEZA_COLECTIVA = 600
#: Lo que hace el consejo al abrir el acta: «se instaló en el Decanato», «se constituyó», «se reunió».
_SE_INSTALO = re.compile(r"\b(?:INSTAL|CONSTITU|REUNI)\w*")


def es_de_ceremonia_colectiva(texto: str | None) -> bool:
    """Si la cabeza del acta dice que es de una ceremonia colectiva: «ACTA DE GRADO COLECTIVO», «Promoción … Graduación»."""
    return bool(_CABEZA_COLECTIVA.search(_plano(texto or "")[:LETRAS_DE_LA_CABEZA_COLECTIVA]))


#: El párrafo con que abre el acta a máquina de 1961-1975, aunque la capa del
#: escáner lo deje sucio: «Hn la ciudad d© Ga.vtagena .a I0G di®a y seis (I6) d^as
#: d«l mes de Pob.rero … se instalé en el Decanato» (UPD3859700 págs. 30 y 34,
#: 2026-12-02). Arriba en la hoja, y nunca tras «Dada en» o la firma.
_ABRE_EL_ACTA_A_MAQUINA = re.compile(r"\bLA\s+CIUDAD\b.{0,160}?\bMES\b.{0,400}?\b(?:INSTAL|CONSTITU|REUNI)\w*")
#: Hasta qué parte de la hoja puede abrir el acta.
PARTE_DE_ARRIBA_DE_LA_HOJA = 0.45


def abre_el_acta_a_maquina(plano: str) -> bool:
    """Si la hoja abre un acta a máquina: «En la ciudad … del mes de … se instaló», en su parte de arriba.

    ``plano`` va ya sin tildes y en mayúsculas (``_plano``).
    """
    hallado = _ABRE_EL_ACTA_A_MAQUINA.search(plano)
    if hallado is None or hallado.start() > len(plano) * PARTE_DE_ARRIBA_DE_LA_HOJA:
        return False
    antes = plano[max(0, hallado.start() - 40) : hallado.start()]
    return not re.search(r"\bDAD[AO]\b|\bFIRM|EXPEDID|HECHO\s+EN", antes) and not _CONSTANCIA_QUE_COPIA.search(plano)


#: La resolución que el acta cita como la que autorizó el grado: «…
#: debidamente autorizada por el Decanato, mediante Resolución Nº 17 de
#: Octubre 23/67». No es la hoja de la resolución.
_RESOLUCION_CITADA = re.compile(r"\b(?:MEDIANTE|SEGUN)\s+(?:LA\s+|SUS?\s+)?RESOLUCI\w*")


#: El acta que confiere el grado a un alumno: «…con el fin de conferior el grado
#: de doctor en Medicina y Cirugía, al alumno de esta Facultad, señor N. N.». Es
#: el acta de un graduado aunque el OCR rompa su apertura -- «En la oiudncl ele
#: Cartagena, a loe 26 días» -- y aunque cite «mediante la Resolución Nº 21», que
#: la hacía pasar por la hoja de la ceremonia: su alumno no salía en ningún
#: nombre (UPD3859700 hojas 98 y 103, 2026-12-07). Un alumno, no «los alumnos»:
#: la resolución que autoriza la ceremonia habla de todos.
_CONFIERE_EL_GRADO_A_UN_ALUMNO = re.compile(
    r"CONFERI(?:R\w*|OR)\s+EL\s+(?:GRADO|TITULO)\b.{0,160}?\bAL?\s+(?:LA\s+)?ALUMN[OA]\b"
)


def _cita_su_resolucion(plano: str) -> bool:
    """Si la hoja es un acta a máquina y lo único que la haría de la ceremonia es la resolución que cita.

    El «ACTA DE GRADO ESPECIAL» de 1965-1969 se reconoce por su título. Cuando
    la capa del escáner lo destroza -- «APTA T)E ftljATin ESPECIALt» --, la
    hoja seguía abriendo su acta («En la ciudad … del mes de … se instaló»),
    pero «mediante Resolución Nº 17» la hacía pasar por la hoja de la
    resolución: salía sin fila en el FUID, sin nombre y sin fecha (UPD3859700
    hoja 92, 2026-12-04).
    """
    return abre_el_acta_a_maquina(plano) and not _DE_LA_CEREMONIA.search(_RESOLUCION_CITADA.sub(" ", plano))


#: La cabeza de la hoja que sigue a la primera de su acta: «Acta de Grado.- Promoción
#: 1.972.- Graduación Feb.9/73.- Pág. Nº 3» (UPD3859700 pág. 107), «Acta de Grado- Dr.
#: N. N. - Abril 16 de 1.962 - Pág. #2» (pág. 32), 2026-12-02.
_PAGINA_QUE_SIGUE = re.compile(
    r"\bACTA\W{1,4}DE\W{1,4}GRADO\b.{0,160}?\bP\W?A?\W?G\w{0,4}"
    r"(?:\W{0,3}(?:N\W{0,2}[O0]?\W{0,3})?#?\s*|.{0,16}?(?<![\w/.,]))([2-9])(?![\d/.,]|\s*[/.\-]\s*\d)"
)
#: Hasta dónde va la cabeza de la hoja donde se lee su número de página.
LETRAS_DE_LA_CABEZA_DE_LA_HOJA = 500


def es_pagina_que_sigue(texto: str | None) -> bool:
    """Si la cabeza de la hoja dice que es la página 2, 3… de un acta: «Acta de Grado … Pág. Nº 3»."""
    return bool(_PAGINA_QUE_SIGUE.search(_plano(texto or "")[:LETRAS_DE_LA_CABEZA_DE_LA_HOJA]))


def clase_de_hoja(texto: str) -> str:
    """Qué es una hoja de un libro de grados: el acta de un graduado, una hoja de
    la ceremonia, o la continuación de lo anterior (su reverso, una nota)."""
    plano = _plano(texto)
    if es_pagina_que_sigue(texto):
        # La página 2 o 3 de un acta, con su cabeza «Acta de Grado … Pág. Nº 3»:
        # sigue a su acta, no abre otra ni es «de varios» por su lista de firmas.
        return SIGUE
    if _CARTA_QUE_AUTORIZA.search(plano) and sum(1 for marca in _CUERPO_DEL_ACTA if marca in plano) < CUERPO_MINIMO:
        # La carta: la reparte ``tipo_de_hoja`` con el acta de su graduado.
        return SIGUE
    if apertura(texto):
        return GRADUADO
    if es_acta_del_jurado_de_tesis(texto) or es_diligencia_de_posesion(texto):
        # Una persona por hoja, como el acta de grado: el Jurado de Tesis y la
        # posesión del cargo (Medicina, carpeta 13, 2026-12-07).
        return GRADUADO
    if _EXAMEN_ANTIGUO.search(_sin_cortes(plano)) or es_cabeza_de_examen(texto):
        return GRADUADO
    if es_acta_del_consejo_directivo(texto):
        # La forma de 1980, antes que la ceremonia: cita «según Resolución No.
        # 527» y se tomaba por la resolución de los grados (2026-11-27).
        return GRADUADO
    if es_hoja_de_resolucion(texto):
        # La resolución de rectoría, antes que el cuerpo de un acta: su
        # segunda hoja dice «Dado en la ciudad», «graduación» y «juramento»
        # (Secretaría 3292, UPD3859824 pág. 17; 2026-11-29).
        return CEREMONIA
    if _CONFIERE_EL_GRADO_A_UN_ALUMNO.search(_sin_cortes(plano)):
        return GRADUADO
    if sum(1 for marca in _CUERPO_DEL_ACTA if marca in plano) >= CUERPO_MINIMO:
        return GRADUADO
    if _NOTA_DE_ANULACION.search(_sin_cortes(plano)):
        # El vuelto de un acta anulada: «Nota: El presente acta fue anulada por
        # no ajustarse a las normas legales. Ver folio N° 7 del Libro de Actas
        # de Grado N° 2» (1952-1959, págs. 259-281). «Actas de Grado» la hacía
        # pasar por la ceremonia; va con su acta (2026-11-28).
        return SIGUE
    if _DE_LA_CEREMONIA.search(plano) and not _cita_su_resolucion(plano):
        return CEREMONIA
    # Lo que la capa revuelta o el OCR de la letra antigua no dejan ver con las
    # reglas de arriba (2026-12-01). Van al final: sólo vuelven acta lo que iba
    # a «seguir» a la anterior, nunca una hoja de la ceremonia.
    if abre_el_formulario(plano) or abre_con_la_ciudad(plano):
        return GRADUADO
    # El acta a máquina de capa sucia, y la de la ceremonia colectiva con su
    # tabla de notas, que si no pasaba por «LISTA DE ALUMNOS» (UPD3859700 págs.
    # 29-34, 2026-12-02).
    if abre_el_acta_a_maquina(plano) or (es_de_ceremonia_colectiva(texto) and _SE_INSTALO.search(plano)):
        return GRADUADO
    return SIGUE


# -- lo que el libro de grados trae cosido entre las actas (Odontología 3194-3198) --
#
# Medido el 2026-11-27 hoja por hoja sobre los ocho libros «ACTAS DECADA.» de
# 1980 a 1999 (1.302 hojas): además de las actas del formulario, el libro trae
# las copias autenticadas del acta del Consejo Directivo de 1980 que gradúa a un
# alumno, las portadas «ACTAS UNIVERSIDAD DE CARTAGENA» de cada ceremonia, las
# listas de alumnos del semestre o de la promoción, la constancia de
# calificaciones de un alumno y las cartas y poderes con que un graduado
# autoriza a otro a recibir su diploma. Hasta hoy todo lo que no era un acta
# iba pegado al graduado de delante: la lista de 47 alumnos, en el PDF de uno.

#: El acta del Consejo Directivo que gradúa a un alumno, la forma de 1980 que el
#: libro de 1980-1984 trae en copias autenticadas: «ACTA No. 782 … se reunieron
#: en el Decanato … los Honorables Miembros del Consejo Directivo … se nombró una
#: comisión de examinadores para que verificaran las calificaciones de la
#: alumna MERCY NAIZZIR DIAZ, la cual fue de (3,45) … se le hará entrega del
#: Diploma de Grado que la acredita como ODONTOLOGO CIRUJANO». Una por alumno.
_MARCAS_DEL_ACTA_DEL_CONSEJO = (
    re.compile(r"CONSEJO\s+DIRECTIVO"),
    re.compile(r"EXAMINADORES"),
    re.compile(r"(?:CALIFICACIONES|NOTAS)\s+D\w{0,3}\b"),
    re.compile(r"DIPLOMA"),
)
#: Cuántas de las cuatro marcas hacen falta: el OCR de la copia se come alguna.
MARCAS_DEL_ACTA_DEL_CONSEJO = 3
#: «ACTA No. 782.-», «ACTA Hb. 807», «ACIANO. 774» (el OCR del membrete).
_NUMERO_DEL_ACTA_DEL_CONSEJO = re.compile(r"\bAC\w{0,3}\W{0,3}[NH]\w?\W{0,3}\s*(\d{2,4})\b")
#: El alumno: «las calificaciones dela alumna MERCY NAIZZIR - DIAZ, la cual…»,
#: «las notas de: MARIA TERESA CHAVEZ ANGULO, la cual…».
_ALUMNO_DEL_CONSEJO = re.compile(
    r"(?:CALIFICACIONES|NOTAS)\s+DE\W{0,3}(?:L\W{0,2}(?:A\s+)?ALUMN[AO]S?\W{0,3}|LA\s+ALUMNA\W{0,3}|EL\s+ALUMNO\W{0,3})?"
)
#: El título: «que la acredita como ODONTOLOGO CIRUJANO».
_TITULO_DEL_CONSEJO = re.compile(r"ACREDITA\s+COMO\s+([A-Z][A-Z ]{4,40}?)(?=\s*[,.;]|\s+(?:PARA|SE|Y|EN)\b)")


def es_acta_del_consejo_directivo(texto: str) -> bool:
    """Si la hoja es el acta del Consejo Directivo que gradúa a un alumno (la forma de 1980)."""
    plano = _sin_cortes(_plano(texto))
    return sum(1 for marca in _MARCAS_DEL_ACTA_DEL_CONSEJO if marca.search(plano)) >= MARCAS_DEL_ACTA_DEL_CONSEJO


def numero_del_acta_del_consejo(texto: str) -> str | None:
    """El número del acta del Consejo Directivo, «782», si la hoja es una y lo trae arriba."""
    if not es_acta_del_consejo_directivo(texto):
        return None
    numero = _NUMERO_DEL_ACTA_DEL_CONSEJO.search(_plano(texto)[:600])
    return numero.group(1) if numero and numero.group(1).strip("0") else None


def acta_del_consejo_directivo(texto: str) -> tuple[str | None, str | None, str | None]:
    """El número, el alumno y el título del acta del Consejo Directivo; ``(None, None, None)`` si no es una."""
    if not es_acta_del_consejo_directivo(texto):
        return None, None, None
    # El salto de renglón con guion parte el nombre: «MERCY NAIZZIR - DIAZ»; y
    # el nombre acaba en «la cual fue de…» aunque el OCR se coma la coma:
    # «TERESA ANGULO)!^ CUAL FUE DE».
    plano = re.sub(r"(\w)\s+-\s+(?=\w)", r"\1 ", _sin_cortes(_plano(texto)))
    plano = re.sub(r"[)\]!^]*\s+(?:LA\s+)?CUAL\b", ", LA CUAL", plano)
    nombre = None
    for marca in _ALUMNO_DEL_CONSEJO.finditer(plano):
        nombre = _nombre_tras(plano[marca.end() :])
        if nombre:
            break
    titulo = _TITULO_DEL_CONSEJO.search(plano)
    return numero_del_acta_del_consejo(texto), nombre, titulo.group(1).strip() if titulo else None


# -- el jurado de tesis y la posesión del cargo (Medicina, carpeta 13) ------------
#
# Medido el 2026-12-07 hoja por hoja sobre la carpeta «13. ACTA 15 FACULTAD
# MEDICINA 3270-3276»: además de los grados y los exámenes, los libros de la
# Facultad traen dos papeles de una persona por hoja que nadie reconocía.
#
# * El acta del Jurado de Tesis (UPD3859680, 3687 y 3694, formulario impreso de
#   1946-1965; UPD3859681, a mano desde 1939): «Acta No. 12 … En el Decanato de
#   la Facultad … se reunieron los Miembros del Jurado de Tesis con el fin de
#   dictaminar sobre la Tesis presentada por el Señor N. N., Titulada «…» … el
#   Jurado resolvió en votación clasificada como: Aceptada». Sin la marca, la
#   hoja «seguía» a la anterior: 195 actas en un solo PDF.
# * La diligencia de posesión (UPD3859675 a 3679, 1921-1951): «Diligencia de
#   Posesión No. 7 … En Cartagena, a los … compareció ante el Despacho … el
#   Señor N. N. con el objeto de tomar posesión del cargo de Profesor de … ,
#   para que fué nombrado … Cédula de Ciudadanía No. …». Iban por el nombre del
#   libro a las actas de consejo, que las dejaban en un PDF de 431 hojas.

#: Lo que dice la hoja del Jurado de Tesis, también por trozos como la deja la
#: capa del escáner: «JufAdo de Tesjftoon el fin de dictaminar sobre la Tesis».
#: «Presidente de Tesis» y «Jueces de Tesis» no: los nombra también el acta de
#: grado de 1946-1961, «dio lectura al informe … de los señores Jueces de Tesis».
_JURADO_DE_TESIS = re.compile(
    r"DICTAMIN\w{0,4}\W{1,3}SOBRE\W{1,3}LA\W{1,3}TESIS|\bJURADO\W{1,3}DE\W{1,3}TESIS"
    r"|\bTESIS\W{1,3}PRESENTADA\W{1,3}POR\b"
)
#: Lo que dice la diligencia de posesión: «Diligencia de Posesión No.», «con el
#: objeto de tomar posesión del cargo de», «se posesionó del cargo».
_DILIGENCIA_DE_POSESION = re.compile(
    # «tomar poso- / sión» (UPD3859676 hoja 9, 2026-12-10): la IA partió y
    # deformó la palabra, y la diligencia salía por hoja de ceremonia.
    r"DILIGENCIA\W{1,3}DE\W{1,3}\w?OSESI\w*|\bTOMAR\W{1,3}(?:LA\W{1,3})?PO(?:SE|SO)S?I\w*"
    r"|\bPOSESION\W{1,3}DEL?\W{1,3}(?:CARGO|EMPLEO|PUESTO)\b|\bSE\W{1,3}POSESION\w*"
    # «Se presentó al Despacho … con el fin de tomar el cargo de Externo» (UPD3859676
    # hoja 25, 2026-12-10): la misma diligencia sin la palabra «posesión».
    r"|\bSE\W{1,3}PRESENT\w*\W{1,3}AL\W{1,3}DESPACHO\b.{0,300}?\bTOMAR\W{1,3}(?:EL|LA)\W{1,3}CARGO\b"
    # «con el fin de posesionarse del cargo», «a tomar debida posesión» (UPD3859675,
    # 1925-1929, 2026-12-10): las diligencias de los años 20 lo dicen así y salían
    # por «CEREMONIA DE GRADO - PAGINAS».
    r"|\bPOSESIONAR(?:SE|LO|LA)\b|\bTOMAR\W{1,3}DEBIDA\W{1,3}POSES"
    # Por su estructura, cuando el lector deformó el verbo -- «con el fin propósito
    # proximarse del cargo» (UPD3859675 hoja 62), o lo cambió por otro (UPD3859679
    # hoja 10) --: se presentó al Despacho, juró y el papel nombra el cargo.
    r"|\bSE\W{1,3}PRESENT\w*\W{1,3}AL\W{1,3}(?:DESPACHO|RECTORADO)\b"
    r"(?=[\s\S]{0,1200}?\bJURAMENTO\b)(?=[\s\S]{0,1200}?\b(?:CARGO|PUESTO|EMPLEO)\b)"
)
#: El título de cada uno, como va al FUID y al nombre del PDF: «NOMBRE - ACTA DE
#: JURADO DE TESIS», «NOMBRE - POSESION DEL CARGO DE PROFESOR DE ANATOMIA».
ACTA_DE_JURADO_DE_TESIS = "ACTA DE JURADO DE TESIS"
POSESION_DEL_CARGO = "POSESION DEL CARGO"
DILIGENCIA_DE_POSESION = "DILIGENCIA DE POSESION"
#: La diligencia que el papel dejó sin diligenciar: «compareció … el Sr. Dr.
#: [en blanco] con el objeto de tomar posesión…», sin día y sin firmas
#: (UPD3859678 hojas 25, 27 y 97). No es de nadie, y su PDF lo dice en vez de
#: sus páginas: «DILIGENCIA DE POSESION No. 5 - MIEMBRO DEL JURADO … - SIN
#: DILIGENCIAR» (el operador, 2026-12-07: «todo debería estar anclado al papel
#: y ser lógico»).
SIN_DILIGENCIAR = "SIN DILIGENCIAR"
#: Los títulos que no son de un grado: sin alumno, el PDF no lleva «ACTA DE GRADO» delante.
TITULOS_QUE_NO_SON_DE_GRADO = (ACTA_DE_JURADO_DE_TESIS, POSESION_DEL_CARGO, DILIGENCIA_DE_POSESION)

#: Quién presenta la tesis: «presentada por el Señor», «por la Señorita», «por el Br.».
_PRESENTADA_POR = re.compile(
    r"\bPRESENTADA\W{1,3}POR\W{1,3}(?:EL|LA)\W{1,3}(?:SENOR(?:ITA|A)?|SRTA|SRITA|SR|BR|BACHILLER|ALUMN[AO])\b\W{0,3}"
)
#: La sesión del Jurado escrita a mano, sin el formulario: «el Decano expone el
#: objeto de la sesión, cual es, el estudio de la Tesis del Br. Antonio …»,
#: «se pidió al Jurado que calificara la tesis del señor …» (UPD3859681 hoja
#: 27 iba por «CEREMONIA DE GRADO - PAGINAS»; 31 lecturas de la caché así, y
#: ninguna de un acta de grado, que dice «examen de tesis … para optar»;
#: 2026-12-07). Lo que va delante -- el estudio, la calificación, los informes
#: -- es lo que la distingue del grado.
_LA_TESIS_DEL = re.compile(
    r"\b(?:ESTUDIO|CALIFICA\w{0,3}|CLASIFICA\w{0,3}|INFORMES\W{1,3}CORRESPONDIENTES\W{1,3}A)\W{1,3}"
    r"(?:POR\W{1,3}SEPARADO\W{1,3})?(?:DE\W{1,3})?LA\W{1,3}TESIS\W{1,3}DE(?:L|\W{1,3}LA)\W{1,3}"
    r"(?:SENOR(?:ITA|A)?|SRTA|SRITA|SR|BR|BACHILLER|ALUMN[AO])\b\W{0,3}"
)
#: Quién toma posesión: «compareció … el Señor», «se presentó … el Doctor».
#: El tratamiento delante de quien toma posesión, también como lo deja la IA en
#: el manuscrito: «el Dator Férsilo Barbosa», «de Doctr. Rafael Calvo», «el Dutor».
_TRATAMIENTO_DE_QUIEN = (
    r"(?:SENOR(?:ITA|A)?|SENIOR|SRTA|SRITA|STA|SRA|SR|D[OAU]C?TO?RA?|DRA|DR|DON|DONA|PROFESORA?|BR|BACHILLER"
    r"|ALUMN[OA]|CAPITAN|TENIENTE|CORONEL|SARGENTO|PADRE|HERMAN[OA]|ARQUITECT[OA]|INGENIER[OA]|LICENCIAD[OA]"
    # «el ciudadano Antonio de J. Prado» (UPD3859676 hoja 76, 2026-12-10).
    r"|DIACONO|PRESBITERO|MONSENOR|CIUDADAN[OA]"
    # «el Pr. Dr. Hugo…», «el Pbro. Sr. J. Tomás…» (UPD3859675 hojas 60 y 323, 2026-12-10).
    r"|PROF|PR|PBRO"
    # «la Sita. María…», «el Ilustrísimo y Reverendísimo Sr. Dr. …» (UPD3859679 hojas 297 y 313, 2026-12-10).
    r"|SITA|ILUSTRISIMO(?:\W{1,3}Y\W{1,3}REVERENDISIMO)?|REVERENDISIMO|EXCELENTISIMO)"
)
#: Quien recibe la posesión no es quien la toma: «se presentó al despacho al Sr.
#: Decano, el Sr. Hugo…», «se presentó el Sr. Decano el Sr. Luis…» (UPD3859679
#: hojas 173, 246, 254, 384 y 420, 2026-12-10: el «al Sr.» se llevaba al Decano).
_NO_ES_QUIEN_TOMA = r"(?!\W{0,3}(?:DECAN|RECTOR|VICERRECTOR|SECRETARI|PRESIDENT|DIRECTOR)\w*\b)"
#: Lo que el papel pone entre quien toma posesión y «tomar posesión»: «con el fin
#: de», y como lo deja el lector, «que el fin», «cm. el fin», «en sumo de», «en
#: petición de» (UPD3859679 hojas 336, 386, 400 y 402, 2026-12-10).
_CON_EL_FIN = (
    r"(?:(?:CON|EN|POR|QUE|CM)\W{1,3}EL\W{1,3}(?:OBJETO|FIN|PROPOSITO|OFICIO)|EN\W{1,3}(?:SUMO|PETICION)\W{1,3}DE\W{1,3}TOMAR)"
)
_QUIEN_TOMA_POSESION = re.compile(
    # «Presentóse al despacho…» (UPD3859679 hoja 159, 2026-12-10).
    r"\b(?:COMPAREC\w*|SE\W{1,3}PRESENT\w*|PRESENTOSE|PRESENTE\W{1,3}EL)\b.{0,160}?"
    # «de la Facultad de Dutor Miquel Valiente»: la IA leyó «de» por «el».
    # «al Sr. Hugo…» (el lector por «el»), «el S. Dr.», «el C. Dr.»: la letra
    # suelta delante del tratamiento (UPD3859675 hojas 233, 261, 322 y 335, 2026-12-10).
    rf"\b(?:(?:EL|LA|AL)\W{{1,3}}(?:[A-Z]\W{{1,3}})?{_TRATAMIENTO_DE_QUIEN}|DE\W{{1,3}}D[OAU]C?TO?RA?)\b\W{{0,3}}"
    # «el Sr. Dr. Dionisio Arango», «el Sr. Sr. Camilo», «la señorita doctora
    # Paulina», «el Señor Profesor Dr. …»: los tratamientos que siguen tampoco
    # son del nombre.
    rf"(?:{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}){{0,3}}{_NO_ES_QUIEN_TOMA}"
)
#: Quiénes toman posesión, cuando son varios: «se presentaron … los señores:
#: José Pérez y Diego R. Lara, con el fin de tomar posesión» (UPD3859676
#: hojas 9, 14, 27 y 61, 2026-12-10: las cuatro salían sin persona).
_QUIENES_TOMAN_POSESION = re.compile(
    r"\b(?:COMPAREC\w*|SE\W{1,3}PRESENT\w*)\b.{0,160}?\b(?:LOS\W{1,3})?"
    # «los Bros. alumnos Juan…», «los tres alumnos Luis…» (UPD3859675 hojas 350 y 351, 2026-12-10).
    r"(?:(?:DOS|TRES|CUATRO|CINCO|SEIS)\W{1,3})?(?:(?:BROS|BRS)\W{1,3})?"
    r"(?:SENORES|SRES|SRS|DOCTORES|DRES|DRS|DS|BACHILLERES|CIUDADANOS|ALUMNOS|BROS|BRS)\b\W{0,3}"
)
#: Lo que separa a uno de otro en la lista de quienes toman posesión.
_ENTRE_LOS_POSESIONADOS = re.compile(r"\s*[,;]\s*|\s+Y\s+")
#: Quién toma posesión cuando el lector deformó el verbo -- «COMPARACIO»,
#: «COMPROCIO», «SE PUSENTO», «SE HIZO al despacho» --: el «Señor» que va justo
#: delante de «con el objeto de tomar posesión». 221 de las 1.401 lecturas de
#: posesiones sin persona de la caché (2026-12-07), ninguna con un nombre que
#: cambie; «del Sr. Decano» no es «el Sr.».
_QUIEN_ANTES_DE_TOMAR = re.compile(
    # «a presencia del Sr. Dr. … con el fin de tomar» (UPD3859675 hoja 146): con
    # la frase detrás, el «del» no es del Decano.
    # «del Sr. Decano y señor Hugo… con el fin» (UPD3859679 hoja 284, 2026-12-10).
    rf"\b(?:EL|LA|AL|DEL|Y)\W{{1,3}}{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}(?:{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}){{0,3}}{_NO_ES_QUIEN_TOMA}"
    rf"(?=[^\n]{{0,90}}?{_CON_EL_FIN}\W{{1,3}}(?:DE\W{{1,3}})?(?:TOMAR|POSESIONAR))"
)
#: «compareció ante el Despacho de la Secretaría de la Facultad de Medicina [y
#: Odont.] Hugo Pardo con el objeto de tomar posesión»: el lector se comió
#: el «el señor» (UPD3859678 hoja 143, 2026-12-10).
_QUIEN_SIN_TRATAMIENTO = re.compile(
    r"\bCOMPAREC\w*\b.{0,140}?\bFACULTAD\W{1,3}DE\W{1,3}MEDICINA\b(?:\W{1,3}Y\W{1,3}ODONT\w*)?\W{1,3}"
    rf"(?=[^\n]{{0,70}}?{_CON_EL_FIN}\W{{1,3}}(?:DE\W{{1,3}})?(?:TOMAR|POSESIONAR))"
)
#: La persona después del cargo: «con el fin de tomar posesión del cargo de
#: Preparador de Química y Bacteriología el señor Hugo F. Pardo S., para
#: el cual…» (UPD3859675 hoja 193, 2026-12-10).
_QUIEN_TRAS_EL_CARGO = re.compile(
    rf"\bDEL\W{{1,3}}CARGO\W{{1,3}}DE\b[^\n]{{0,120}}?\b(?:EL|LA)\W{{1,3}}{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}"
    r"(?P<nombre>[A-Z][A-Z .]{3,60}?)\W{0,3}(?=,|\bPARA\b)"
)
#: La persona en la fórmula del juramento: «recibió el juramento de rigor del Sr.
#: Hugo Pardo, quien prometió…». Cuando la primera mención no se lee -- «de la
#: Facultad de Sr. … con tres simple copias» -- el papel la repite aquí
#: (UPD3859679 hojas 357, 370 y 402, 2026-12-10).
_QUIEN_JURA = re.compile(
    r"\bRECIBIO\W{1,3}EL\W{1,3}JURAMENTO\W{1,3}(?:DE\W{1,3}(?:RIGOR|USO|LEY)\W{1,3})?"
    rf"(?:DEL|AL|DE(?:\W{{1,3}}(?:LA|EL))?)\W{{1,3}}(?:[A-Z]\W{{1,3}})?{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}"
    rf"(?:{_TRATAMIENTO_DE_QUIEN}\b\W{{0,3}}){{0,3}}"
    r"(?P<nombre>[A-Z][A-Z .]{3,60}?)\W{0,3}(?=,|\bQUIEN\b|\bPOR\W{1,3}MEDIO\b)"
)
#: Lo que el papel pone entre el nombre y «con el fin» y no es de él: «el señor
#: Guillermo Taboada Vivero, alumno de esta Facultad, con el fin…», «… Profesor
#: de esta Facultad» (102 lecturas de posesiones sin persona, 2026-12-07).
_APOSICION_DEL_NOMBRE = re.compile(
    r",?\W{0,2}\b(?:ALUMN[OA]|PROFESORA?|ESTUDIANTE|CATEDRATICO)\W{1,3}(?:DE\W{1,3}(?:ESTA|LA)|DEL)\b"
    # «… Pardo Ruiz, Obispo graduado de Teología» (UPD3859679 hoja 297, 2026-12-10).
    r"|,?\W{0,2}\b(?:ARZ)?OBISPO\b"
)
#: Lo que corta el nombre y no lo dice ``_nombre_tras``: «, Titulada», «con el objeto».
_DETRAS_DEL_NOMBRE = re.compile(
    # «con el oficio de tomar», «por el fin de tomar»: como los deja el lector (UPD3859675 hojas 71 y 248).
    rf"\b(?:TITULAD\w*|{_CON_EL_FIN}|A\W{{1,3}}FIN\W{{1,3}}DE|MAYOR\W{{1,3}}DE\W{{1,3}}EDAD"
    # «el señor Miguel Ospino, con el fin de tomar posesión» (UPD3859675-3679,
    # 1921-1951): sin el «con el fin», 3.799 de 5.180 lecturas de posesiones se
    # quedaban sin la persona y el PDF salía «POSESION … - PAGINAS» (2026-12-07).
    r"|(?:PARA|A)\W{1,3}TOMAR\W{1,3}(?:LA\W{1,3}|DEBIDA\W{1,3})?POSESI\w*|A\W{1,3}POSESIONARSE|QUIEN\W{1,3}(?:VIENE|VINO|DESEA))\b"
)
#: El cargo de la diligencia: «tomar posesión del cargo de Profesor de Anatomía, para que fué nombrado».
#: Hasta dónde llega el cargo: lo que el papel pone detrás de él.
_FIN_DEL_CARGO = (
    # Con cifras: «Anatomía 1 y 2», «del 3er Hospital» (UPD3859675, 2026-12-10).
    # Con la cifra delante: «1 Bibliotecario», «5 Prof.» (UPD3859679 hoja 240,
    # UPD3859675 hoja 224); la cifra suelta no se sabe qué es y se quita.
    r"(?P<cargo>[A-Z0-9][A-Z0-9 ]{2,200}?)"
    # «Profesor Interno [?] del curso»: el lector marca así lo que duda.
    r"(?=\s*[,.;:(\x22\[]|\s+(?:CON\s+(?:EL\s+)?SUELDO|(?:PARA|POR)\s+(?:EL\s+|LO\s+|LOS\s+)?(?:QUE|Q|CUAL|CUALES)|EN\s+(?:PROPIEDAD|INTERINIDAD)|QUE\s+(?:HA|FUE|LE|SE)|EN\s+SU\s+(?:CALIDAD|CARACTER)"
    r"|SEGUN|SEG\w{0,3}N|MEDIANTE|DE\s+FECHA|EN\s+LA\s+FACULTAD|EN\s+REEMPLAZO|EN\s+VIRTUD|POR\s+EL\s+TERMINO"
    r"|POR\s+CUANTO|MIENTRAS|CON\s+FUNCIONES|POR\s+(?:RESOLUCION|DECRETO|EL\s+CONSEJO))\b|\s*$)"
)
#: «del cargo, en propiedad, de», «del cargo en interinidad de» (UPD3859675, 2026-12-10).
_EN_PROPIEDAD = r"(?:\W{1,3}EN\W{1,3}(?:PROPIEDAD|INTERINIDAD))?"
_EL_CARGO = re.compile(
    # «posesión del cargo de Profesor», también sin el «de» -- «del cargo
    # Profesor» -- y sin la palabra «cargo»: «posesión de Profesor interino»,
    # «posesionarse en propiedad del curso de Ginecología», «posesión de los
    # cursos de Anatomía» (UPD3859675, 2026-12-10). Lo que no empieza por una
    # palabra de cargo se descarta (``_PALABRA_DE_CARGO``).
    # «posesión al cargo», «del cargo cargo de», «del cargo del Practicante»,
    # «del cargo a Profesor» (UPD3859679 hojas 131, 181, 191 y 265, 2026-12-10).
    rf"\bPOSESION(?:ARSE)?{_EN_PROPIEDAD}\W{{1,3}}(?:DE(?:L|\W{{1,3}}LOS)?|AL)\W{{1,3}}"
    rf"(?:(?:CARGOS?|EMPLEOS?|PUESTOS?)(?:\W{{1,3}}CARGO)?{_EN_PROPIEDAD}\W{{1,6}}(?:(?:DE|DEL|COMO|A)\W{{1,6}})?)?"
    + _FIN_DEL_CARGO
)
#: El cargo cuando el lector deformó el verbo: «con el fin propósito proximarse
#: del cargo de Director ad-honorem» (UPD3859675 hoja 62, 2026-12-10).
#: También «con el fin de tomar [el] cargo, en interinidad, de Profesor» (UPD3859675 hojas 35 y 294-297).
_EL_CARGO_SIN_EL_VERBO = re.compile(
    rf"\b(?:DEL|TOMAR(?:\W{{1,3}}EL)?)\W{{1,3}}CARGO{_EN_PROPIEDAD}\W{{1,6}}DE\W{{1,6}}" + _FIN_DEL_CARGO
)
#: Lo que el papel pone detrás de «en propiedad» y sigue siendo el cargo: «del
#: cargo de Profesor en propiedad del curso de Histología» (UPD3859679 hoja 15,
#: 2026-12-07: el PDF salía «POSESION DEL CARGO DE PROFESOR»).
_EL_CARGO_SIGUE = re.compile(
    r"^\W{0,3}(?:EN\W{1,3}(?:PROPIEDAD|INTERINIDAD)|INTERINO|TITULAR)\W{1,3}"
    r"(?P<resto>(?:DEL?|DE\W{1,3}(?:LOS|LAS|LA))\W{1,3}(?:CURSOS?|CATEDRAS?|ASIGNATURAS?|CLINICAS?)\W{1,3}DE\W{1,3}[A-Z][A-Z ]{2,60}?)"
    r"(?=\s*[,.;:(]|\s+(?:PARA|CON|EN|SEGUN|MEDIANTE|POR)\b|\s*$)"
)
#: Las abreviaturas del cargo de la diligencia: «Prof.», «Hosp.», «H. Santa
#: Clara», «S. Clara» (UPD3859678, 2026-12-10: «PRACTICANTE EXTERNO DEL H»).
_ABREVIATURAS_DEL_CARGO = (
    (re.compile(r"\bPROF\.\s*"), "PROFESOR "),
    (re.compile(r"\bHOSP\b\.?\s*"), "HOSPITAL "),
    (re.compile(r"\bH\.\s*(?=S(?:TA)?\b\.?\s*CLARA|SANTA\b)"), "HOSPITAL "),
    (re.compile(r"\bS(?:TA)?\.\s*(?=CLARA\b)"), "SANTA "),
)


def _el_cargo_de_la_diligencia(plano: str) -> list[str]:
    """Las palabras del cargo: la primera frase del papel que empieza por un cargo; vacía si ninguna.

    No basta la primera coincidencia: «posesión del mismo» o el cargo que el
    lector deformó no deben tapar el de más adelante (UPD3859675, 2026-12-10).
    """
    for patron in (_EL_CARGO, _EL_CARGO_SIN_EL_VERBO):
        for cargo in patron.finditer(plano):
            palabras = cargo.group("cargo").split()
            if palabras and palabras[0].isdigit():
                palabras = palabras[1:]
            if sigue := _EL_CARGO_SIGUE.match(plano[cargo.end() :]):
                palabras += sigue.group("resto").split()
            palabras = palabras[:PALABRAS_DEL_CARGO]
            while palabras and palabras[-1] in _ENLACES_DEL_NOMBRE | {"EN", "EL", "SENOR", "SR", "DR", "DOCTOR"}:
                palabras.pop()
            primera = palabras[1:2] if palabras and _ORDINAL_DEL_CARGO.fullmatch(palabras[0]) else palabras[:1]
            if primera and _PALABRA_DE_CARGO.fullmatch(primera[0]):
                return palabras
    return []


def _sin_abreviar_el_cargo(plano: str) -> str:
    for abreviatura, entera in _ABREVIATURAS_DEL_CARGO:
        plano = abreviatura.sub(entera, plano)
    return plano
#: El número: «Acta No. 12», «Diligencia de Posesión No. 7», «Acta Nº 3 de Junio de 1959».
_NUMERO_DEL_JURADO_O_LA_POSESION = re.compile(
    r"\b(?:ACTA|POSESION)\W{0,3}(?:N\W{0,2}[O0]?\W{0,3}|#\W{0,2}|NUMERO\W{1,3})(\d{1,4})\b(?!\s*[/.\-]\s*\d)"
    # Seguido de lo que el papel dice detrás, «… No. 7 En Cartagena», «Acta No. 3
    # de Junio»: en la capa revuelta del formulario la cifra suelta es otra cosa.
    r"(?=\W{0,6}(?:EN|DE|DEL)\b)"
)
#: El «194_» impreso del año del formulario, que la capa pone tras el «No.».
_ANIO_IMPRESO = re.compile(r"\d?19\d?")
#: Lo impreso del formulario que la capa pone en el hueco del nombre: «el Señor
#: DIAS DEL MES», «el Señor CON SUELDO MENSUAL» (UPD3859677, 2026-12-07).
_NO_ES_DEL_HUECO_DEL_NOMBRE = frozenset({
    "DIA", "DIAS", "MES", "ANO", "SUELDO", "MENSUAL", "REUNIERON", "TITULADA", "JURADO", "OBJETO", "CARGO",
    "POSESION", "NOMBRADO", "DESPACHO", "ANTE", "LOS", "LAS",
})  # fmt: skip
#: El cargo, sin lo que sigue en la frase: no más de estas palabras.
PALABRAS_DEL_CARGO = 10
#: Con qué empieza un cargo de la Facultad. La capa del formulario de 1947-1951
#: pone delante del hueco lo que sigue al cargo -- «del cargo de CON SUELDO
#: MENSUAL», «del cargo de DIAS DEL MES» --: sin una palabra de cargo, lo leído
#: no es un cargo y la diligencia se queda en «DILIGENCIA DE POSESION».
_PALABRA_DE_CARGO = re.compile(
    r"(?:PROFESOR|CATEDRATIC|JEFE|DIRECTOR|SUBDIRECTOR|DECANO|VICE\W?DECANO|SECRETARI|PREPARADOR|DISECTOR"
    r"|AYUDANTE|AUXILIAR|ASISTENTE|INTERNO|EXTERNO|PRACTICANTE|MONITOR|BIBLIOTECARI|CONSERVADOR|TESORER"
    r"|ESCRIBIENTE|PORTER|MEDICO|INSTRUCTOR|INSPECTOR|ADMINISTRADOR|ALMACENISTA|MAYORDOMO|CONSERJE|JUEZ|MIEMBRO|RECTOR"
    # La auditoría de las posesiones sin cargo (2026-12-10): «cargo de Jurado de
    # Clínica Obstétrica», «de Suplente por concurso», «de Alumno Interno», «de
    # Sirviente de esta Facultad»; y como las deja el lector: «Practican te»,
    # «Practicarte», «Esterno», «Almuno».
    r"|JURADO|SUPLENTE|ALUMN|ALMUN|SIRVIENT|SERVIENT|FINANCIER|TITULAR|INTERIN|EXAMINADOR|PRESIDENTE|VOCAL"
    r"|DELEGAD|REPRESENTANTE|CONTADOR|ENFERMER|CELADOR|MENSAJER|OFICIAL|PRACTICA|E[SX]TERN"
    # UPD3859675: «Pasante», «Anestesista», «Facultativo interno», «Prosector»,
    # «Cuidador del Laboratorio», «Vigilante ad-honorem», «Preparator»,
    # «Professor», y el curso que se toma: «posesión del curso de Ginecología».
    r"|PASANTE|ANESTESI|FACULTATIV|PROSECTOR|CUIDADOR|VIGILANTE|PREPARAT|PROFES|CURSOS?\b|ASIGNATURA|CATEDRA"
    # «del cargo de [Profesor de] Clínica de Fisiopatología», «de Disección Anatómica».
    r"|CLINICA|DISECCION"
    # UPD3859679 (2026-12-10): «Síndico de la Facultad», «Sustituto del Anfiteatro»,
    # «Registrador del Instituto», «Depositario de los instrumentos», «Bachiller
    # interno», «Preparado de Farmacología», «Encargado», «Vicepresidente», «Primer Vice».
    r"|SINDIC|SUSTITUT|REGISTRADOR|DEPOSITARI|SUBSECRETARI|BACHILLER|ENCARGAD|PREPARAD|VICE)\w*"
)
#: El ordinal delante del cargo: «de Primer Vice del Anfiteatro» (UPD3859679 hoja 23).
_ORDINAL_DEL_CARGO = re.compile(r"PRIMER[OA]?|SEGUND[OA]|TERCER[OA]?")
#: Lo que dice el acta que confiere el grado, que también nombra la tesis: «su
#: Tesis titulada…», «le confirió el título de Doctor», y su examen en el
#: Paraninfo con el postulante, aunque la capa rompa «examen final de grado»
#: (UPD3859684 hoja 192, UPD3859688 hoja 117; 2026-12-07).
_CONFIERE_EL_TITULO = re.compile(
    r"\bCONF[IE]RI\w*\W{1,3}(?:\w{1,3}\W{1,3})?(?:EL\W{1,3})?(?:TITULO|GRADO)\b|\bEXAMEN\W{0,3}FINAL\b"
    r"|\bPAR\w?N\w{0,2}NFO\b|\bPOSTULANTE\b|\bEXAMINANDO\b"
)


@dataclass(frozen=True, slots=True)
class JuradoOPosesion:
    """Lo que dice el acta del Jurado de Tesis o la diligencia de posesión de una persona."""

    titulo: str
    nombre: str | None
    numero: str | None
    cedula: str | None
    #: Los demás que toman posesión en la misma diligencia, en el orden del papel.
    otros: tuple[str, ...] = ()


#: Las frases impresas del formulario del Jurado de Tesis, por si la capa
#: rompe las de arriba -- «del Juraj e -Tesis c», «^ñn pe d/ctamin» --: 71 de
#: las 450 hojas de UPD3859680, 3687 y 3694 no traían ninguna entera
#: (2026-12-07). Ninguna está en el acta de grado, que también nombra la tesis.
_FRASES_DEL_JURADO_DE_TESIS = (
    re.compile(r"\bVOTACI\w{1,3}\W{1,3}CLASIFICAD"),
    re.compile(r"\bSE\W{1,3}DI\w\W{1,3}LECTURA\b"),
    re.compile(r"\bINFORMES\W{1,3}DEL\W{1,3}PRESIDENTE\b"),
    re.compile(r"\bMIEMB\w{1,4}\W{1,3}DEL\b"),
    re.compile(r"\bCT\w{0,2}MIN\w{0,3}\W{1,3}SOBRE\b|\bSOBRE\W{1,3}LA\W{0,3}\w?ESIS\W{1,3}PRESENTADA"),
    re.compile(r"\bJURADO\W{1,3}RESOLVI"),
)
#: Cuántas frases bastan: el escáner se come alguna, pero tres no.
FRASES_DEL_JURADO_DE_TESIS = 3


def es_acta_del_jurado_de_tesis(texto: str) -> bool:
    """Si la hoja es el acta del Jurado de Tesis de un alumno: «… dictaminar sobre la Tesis presentada por…»."""
    plano = _sin_cortes(_plano(texto))
    if _CONFIERE_EL_TITULO.search(plano):
        return False
    if _JURADO_DE_TESIS.search(plano) or _LA_TESIS_DEL.search(plano):
        return True
    return sum(1 for frase in _FRASES_DEL_JURADO_DE_TESIS if frase.search(plano)) >= FRASES_DEL_JURADO_DE_TESIS


#: La fecha del Jurado de Tesis: «siendo las 5 p.m. del día 12 del mes de Marzo de 1958».
_DEL_DIA_DEL_MES = re.compile(
    r"\bDEL\s+DIA\s+(?P<dia>\d{1,2})\s+DEL\s+MES\s+DE\s+(?P<mes>[A-Z]{4,11})\s+(?:DE\s+|DEL\s+)?"
    r"(?P<anio>(?:19|20)\d\d|1\s*[.,]\s*9\s*[.,]?\s*\d\s*\d)\b"
)


def fecha_del_jurado_de_tesis(texto: str) -> date | None:
    """La fecha del acta del Jurado de Tesis, en cifras o en letras: «del día doce del mes de Marzo de 1958»."""
    plano = _plano(texto)
    if hallada := _DEL_DIA_DEL_MES.search(plano):
        return _fecha(int(hallada.group("dia")), _mes(hallada.group("mes")), hallada.group("anio"))
    desde = plano.find("DEL DIA ")
    return fecha_en_letras(plano[desde : desde + LARGO_DE_LA_FRASE]) if desde >= 0 else None


def es_diligencia_de_posesion(texto: str) -> bool:
    """Si la hoja es la diligencia con que alguien toma posesión de un cargo."""
    return _DILIGENCIA_DE_POSESION.search(_sin_cortes(_plano(texto))) is not None


def _nombre_hasta(plano: str, desde: int) -> str | None:
    """El nombre que empieza en ``desde``, cortado en lo que nunca es de un nombre.

    Sólo si es el de una persona: en la capa del formulario el hueco a mano
    sale basura y detrás del «Señor» queda «DIAS DEL MES» (UPD3859677).
    """
    trozo = plano[desde : desde + 120]
    corte = _DETRAS_DEL_NOMBRE.search(trozo)
    if corte is None:
        # Sin lo que el papel pone detrás -- «con el objeto», «, Titulada» -- el
        # nombre no está entre sus dos frases: la capa revolvió los bloques.
        return None
    aposicion = _APOSICION_DEL_NOMBRE.search(trozo, 0, corte.start())
    # «el Sr. Dr. R. R. Bernell y Córdoba», «el señor doctor J. Próspero de
    # Villanueva»: las iniciales del principio no son el nombre, que sigue.
    entero = trozo[: aposicion.start() if aposicion else corte.start()]
    # Las iniciales sueltas del final -- «Pardo y D.», «Lara H.C.», «Pino
    # G.» -- son del segundo apellido abreviado: el nombre es lo de antes
    # (UPD3859675 hojas 82 y 282, 2026-12-10).
    entero = re.sub(r"(?:\W+(?:Y\W+)?[A-Z](?:\W+[A-Z])?\b)+\W*$", "", entero) or entero
    # «Hugo de Pardo Jr.», «Luis Pino Sr.»: el sufijo cierra el nombre y
    # no es de él (UPD3859679 hojas 37, 93 y 391, 2026-12-10).
    entero = re.sub(r"\W+(?:JR|SR|JUNIOR)\W*$", "", entero) or entero
    iniciales = re.match(r"^\W*(?:\s*[A-Z]\s*[.,]\s*)+", entero)
    hueco = entero[iniciales.end() :] if iniciales else entero
    nombre = _nombre_tras(hueco)
    if nombre is None and iniciales:
        # «el señor… H. Pardillo con el objeto»: la inicial y el apellido es lo
        # que dice el papel; sin la inicial quedaba una palabra y nada (UPD3859678
        # hoja 165, 2026-12-10).
        # También con la letra suelta que deja el lector detrás: «E. Pardillo Y» (UPD3859675 hoja 336).
        apellido = re.fullmatch(r"\W*([A-Z]{4,})(?:\W+[A-Z])?\W*", hueco)
        letras = re.findall(r"[A-Z]", iniciales.group(0))
        if (
            apellido
            and len(letras) <= 2
            and not es_palabra_del_papel(apellido.group(1))
            and apellido.group(1) not in _NO_ES_DEL_HUECO_DEL_NOMBRE
            and apellido.group(1) not in _NO_ES_NOMBRE
        ):
            return " ".join([*letras, apellido.group(1)])
    if nombre is None or not es_nombre_de_persona(nombre):
        return None
    palabras = nombre.split()
    if any(_es_del_hueco(palabras, i) or es_palabra_del_papel(p) for i, p in enumerate(palabras)):
        return None
    if sum(1 for p in palabras if len(p) >= 3) < 2:
        # «II II EI»: rayas del hueco leídas como letras.
        return None
    # El nombre llena el hueco: si ``_nombre_tras`` dejó palabras por el camino,
    # lo que hay entre las dos frases no es un nombre limpio.
    del_hueco = [p for p in re.findall(r"[A-Z]+", hueco) if len(p) >= 2 or p in _ENLACES_DEL_NOMBRE]
    return nombre if del_hueco == palabras else None


def _es_del_hueco(palabras: list[str], i: int) -> bool:
    """Si la palabra ``i`` del nombre es lo impreso del formulario y no un apellido.

    «el Señor DIAS DEL MES»: lo impreso abre o cierra lo leído. En medio de un
    nombre es un apellido: «Hugo Jurado Pardo» (UPD3859678 hoja 180,
    2026-12-10) perdía la persona entera por «JURADO».
    """
    if palabras[i] not in _NO_ES_DEL_HUECO_DEL_NOMBRE:
        return False
    return i in (0, len(palabras) - 1) or any(
        palabras[j] in _NO_ES_DEL_HUECO_DEL_NOMBRE or palabras[j] in _ENLACES_DEL_NOMBRE for j in (i - 1, i + 1)
    )


def _los_posesionados(plano: str, desde: int | None = None) -> list[str]:
    """Quienes toman posesión en la misma diligencia, en el orden del papel; vacío si no son varios.

    ``desde``: donde empieza la lista cuando el papel la pone tras un solo «el
    señor» -- «el señor Hugo Pardo, Luis M. Lara y José Pino, en el fin de
    tomar posesión de los cargos» (UPD3859679 hoja 130, 2026-12-10) --.
    """
    tras_uno = desde is not None
    if desde is None:
        quienes = _QUIENES_TOMAN_POSESION.search(plano)
        if quienes is None:
            return []
        desde = quienes.end()
    trozo = plano[desde : desde + 400]
    corte = _DETRAS_DEL_NOMBRE.search(trozo)
    if corte is None:
        return []
    nombres = []
    for parte in _ENTRE_LOS_POSESIONADOS.split(trozo[: corte.start()]):
        nombre = _nombre_tras(f"{parte.strip(' .')} ")
        if nombre and es_nombre_de_persona(nombre) and not any(es_palabra_del_papel(p) for p in nombre.split()):
            nombres.append(nombre)
    nombres = list(dict.fromkeys(nombres))
    return nombres if not tras_uno or len(nombres) >= 2 else []


def _quien_jura(plano: str) -> str | None:
    """La persona de la fórmula del juramento -- «recibió el juramento de rigor del Sr. X, quien» --, si es un nombre."""
    jura = _QUIEN_JURA.search(plano)
    if jura is None:
        return None
    nombre = _nombre_tras(f"{jura.group('nombre').strip(' .')} ")
    if nombre is None or not es_nombre_de_persona(nombre) or any(es_palabra_del_papel(p) for p in nombre.split()):
        return None
    return nombre if sum(1 for p in nombre.split() if len(p) >= 3) >= 2 else None


def _quien_antes_de_tomar(plano: str) -> re.Match[str] | None:
    """El tratamiento más cercano a «con el fin de tomar posesión»: «del Sr. Picano el Sr. Hugo…» es Hugo."""
    ultimo = None
    for ultimo in _QUIEN_ANTES_DE_TOMAR.finditer(plano):  # noqa: B007
        pass
    return ultimo


def jurado_o_posesion(texto: str) -> JuradoOPosesion | None:
    """El acta del Jurado de Tesis o la diligencia de posesión que es la hoja; ``None`` si no es ninguna.

    El nombre, sólo si se lee tras «presentada por el Señor» o «compareció … el
    Señor»: el que firma -- el Decano, el Presidente de Tesis -- nunca. El
    número, el de su cabeza; la cédula, la de la diligencia.
    """
    plano = _sin_cortes(_plano(texto))
    numero = _NUMERO_DEL_JURADO_O_LA_POSESION.search(plano)
    de_numero = (
        numero.group(1)
        if numero and numero.group(1).strip("0") and not _ANIO_IMPRESO.fullmatch(numero.group(1))
        else None
    )
    if es_diligencia_de_posesion(texto):
        quien = (
            _QUIEN_TOMA_POSESION.search(plano)
            or _quien_antes_de_tomar(plano)
            or _QUIEN_SIN_TRATAMIENTO.search(plano)
        )
        # «Prof. interino», «Portero-Escribiente», «Director ad-honorem» (UPD3859675
        # y 3679, 2026-12-10): el punto y el guion cortaban el cargo.
        con_el_cargo = _sin_abreviar_el_cargo(plano).replace("-", " ")
        palabras = _el_cargo_de_la_diligencia(con_el_cargo)
        titulo = f"{POSESION_DEL_CARGO} DE {' '.join(palabras)}" if palabras else DILIGENCIA_DE_POSESION
        en_blanco = quien is not None and _DETRAS_DEL_NOMBRE.match(plano[quien.end() :].lstrip(" .,;:-_")) is not None
        nombre = None if en_blanco else _nombre_hasta(plano, quien.end()) if quien else None
        if nombre is None and not en_blanco and (tras := _QUIEN_TRAS_EL_CARGO.search(plano)):
            candidato = " ".join(p for p in tras.group("nombre").split() if len(p.strip(".")) > 1)
            nombre = candidato if es_nombre_de_persona(candidato) and len(candidato.split()) >= 2 else None
        varios = [] if nombre or en_blanco else _los_posesionados(plano) or (
            _los_posesionados(plano, quien.end()) if quien else []
        )
        if nombre is None and not varios and not en_blanco:
            nombre = _quien_jura(plano)
        return JuradoOPosesion(
            titulo=f"{titulo} {SIN_DILIGENCIAR}" if en_blanco else titulo,
            nombre=nombre or (varios[0] if varios else None) or (None if en_blanco else _nombre_de_la_firma(texto)),
            numero=de_numero,
            cedula=_cifras_de_la_cedula(plano) or _cedula_del_posesionado(plano),
            otros=tuple(varios[1:]),
        )
    if es_acta_del_jurado_de_tesis(texto):
        quien = _PRESENTADA_POR.search(plano) or _LA_TESIS_DEL.search(plano)
        return JuradoOPosesion(
            titulo=ACTA_DE_JURADO_DE_TESIS,
            nombre=_nombre_hasta(plano, quien.end()) if quien else None,
            numero=de_numero,
            cedula=None,
        )
    return None


#: Las clases que ``tipo_de_hoja`` añade a las de ``clase_de_hoja``.
LISTA = "lista"
PORTADA = "portada"
DOCUMENTO = "documento"
CALIFICACIONES_DEL_ALUMNO = "calificaciones"

#: La portada de cada ceremonia: «ACTAS UNIVERSIDAD DE CARTAGENA», a veces con
#: «NO 198… DE MARZO» a mano. Pocas letras y «ACTAS».
_PORTADA_DEL_LIBRO = re.compile(r"\bACTAS\b")
LETRAS_DE_LA_PORTADA_DEL_LIBRO = 120


def es_portada(texto: str) -> bool:
    """Si la hoja es la portada «ACTAS» de una ceremonia: pocas letras, «ACTAS» y ningún cuerpo de acta."""
    plano = _plano(texto)
    letras = sum(1 for letra in plano if letra.isalpha())
    return letras <= LETRAS_DE_LA_PORTADA_DEL_LIBRO and bool(_PORTADA_DEL_LIBRO.search(plano)) and not _CUERPO.search(plano)


#: Lo que se lee mal de las palabras de la cabeza de una lista: «SEiESTBE»,
#: «^^^MESTfE», «PERIDO», «USIA DEL» (LISTA DEL), «ODONTOUDGIA».
PARECIDO_DE_LA_CABEZA = 0.6
#: «SEMESTRE» pide más: la basura de una nota a mano, «ESTUDORE» (0,62), sacaba
#: «LISTA DE ALUMNOS SEMESTRE DE ODONTOLOGIA» de la hoja «Programas:» de
#: Ingeniería (Secretaría 3292, UPD3859822 pág. 1; 2026-11-29). Las medidas
#: mal leídas siguen: «SEiESTBE» 0,75, «^^^MESTfE» 0,71.
PARECIDO_DEL_SEMESTRE = 0.7
#: Cuánto de la hoja se mira para buscar la cabeza de la lista.
LETRAS_DE_LA_CABEZA_DE_LA_LISTA = 700
_ORDINALES_DEL_SEMESTRE = {
    "PRIMER": "I", "PRIMERO": "I", "SEGUNDO": "II", "TERCER": "III", "TERCERO": "III", "CUARTO": "IV",
    "QUINTO": "V", "SEXTO": "VI", "SEPTIMO": "VII", "OCTAVO": "VIII", "NOVENO": "IX", "DECIMO": "X",
}
_ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
_PERIODOS = {"PRIMER": 1, "PRIMERO": 1, "1ER": 1, "LER": 1, "1O": 1, "1": 1, "SEGUNDO": 2, "2O": 2, "2": 2}
#: «PROMOCION 17 DE DICIEMBRE DE 1999», «PROMOCIÓN 20 DE DICIEMBRE DE 1996». No
#: la que se cita en un texto: «… egresada de la promoción del 16 de diciembre»
#: (la constancia de recibo del acta, 1990-1994 TOMO II pág. 74).
_PROMOCION = re.compile(
    r"(?<!LA )(?<!DE )\bPROMOCI\w{0,3}N\W+(?:DEL?\W+)?(?:(?P<dia>\d{1,2})\W+DE\W+)?(?P<mes>[A-Z]{4,10})\W+(?:DE(?:L)?\W+)?"
    r"(?P<anio>(?:19|20)\d\d|1\W\d{3})\b"
)
#: «EGRESADOS EL 12 DE DICIEMBRE DE 1997».
_EGRESADOS_EL = re.compile(
    r"\bEGRESADOS\s+EL\s+(?P<dia>\d{1,2})\W+DE\W+(?P<mes>[A-Z]{4,10})\W+(?:DE\W+)?(?P<anio>(?:19|20)\d\d)\b"
)
#: Las listas que dicen lo que son con su título: «RELACION DE EGRESADOS QUE
#: ENTREGARON LAS BANDAS», «LISTA DE ALUMNOS QUE TIENEN DEUDAS PENDIENTES».
_LISTA_CON_SU_TITULO = re.compile(
    r"\b(?P<titulo>(?:RELACION|LISTA)\s+DE\s+(?:EGRESADOS|ALUMNOS|ESTUDIANTES|GRADUADOS)\s+QUE\s+[A-Z ]{3,70}?)"
    r"(?=\s*(?:[.,;:(]|\bFECHA\b|\bNOMBRE\b|\bVALOR\b|\bCODIGO\b|\d|$))"
)
#: «CONTINUACION DE LA LISTA DE ALUMNOS…»: la segunda hoja de una lista.
_CONTINUA_LA_LISTA = re.compile(r"\bCON\w{4,9}\s+DE\s+LA\W{0,3}LIST\w*")
#: Un renglón de una lista de alumnos: el código del estudiante -- «8910001»,
#: «528710027», «52199810009», «79-0110» -- junto a un nombre en mayúsculas.
_CODIGO_DE_ALUMNO = re.compile(r"(?<![\d.,'])(?:\d{6,11}|\d{2}-\d{4})(?![\d.,'])")
_RENGLON_NUMERADO_DE_LA_LISTA = re.compile(r"(?m)^\W{0,3}\d{1,3}\s*[.\-)]\s*-?\s*[A-ZÁÉÍÓÚÑ]{3,}")
#: Desde cuántos renglones una hoja es una lista y no un acta con su cédula.
RENGLONES_DE_UNA_LISTA = 8
#: El título de la lista que no dice cuál es: la de códigos sin cabeza legible.
LISTA_DE_ALUMNOS = "LISTA DE ALUMNOS"


def _parecida(palabra: str, otra: str) -> bool:
    return difflib.SequenceMatcher(None, palabra, otra).ratio() >= PARECIDO_DE_LA_CABEZA


def _anio_de_la_lista(trozo: str) -> str | None:
    """El año de la cabeza de una lista: «1.984», «1986», «I986» (la I por 1), «P./84».

    Un año ilegible -- «1.93^», «1387» -- no se adivina aquí: lo completa la
    aplicación con las actas de su ceremonia.
    """
    anio = re.search(r"(?<!\d)[1I]\W?(9\d\d)(?!\d)", trozo)
    if anio:
        return f"1{anio.group(1)}"
    anio = re.search(r"(?<!\d)(20[0-2]\d)(?!\d)", trozo)
    if anio:
        return anio.group(1)
    corto = re.search(r"/\W{0,2}([5-9]\d)\b", trozo)
    return f"19{corto.group(1)}" if corto else None


def _la_mas_parecida(palabra: str, opciones: Collection[str], minimo: float) -> str | None:
    """La opción que más se parece a la palabra, si se parece ``minimo`` o más; la exacta primero."""
    if palabra in opciones:
        return palabra
    mejor = max(opciones, key=lambda opcion: difflib.SequenceMatcher(None, palabra, opcion).ratio())
    return mejor if difflib.SequenceMatcher(None, palabra, mejor).ratio() >= minimo else None


#: Hasta cuántas palabras de «SEMESTRE» se busca «LISTA» o «ALUMNOS»: la capa
#: pone a veces «LISTA DEL» diez palabras detrás (1985-1986-1987 TOMO I pág. 2).
PALABRAS_DE_LA_CABEZA = 12
#: Cuánto se tiene que parecer el ordinal del semestre o del periodo: «DECIMa»
#: es DECIMO; con 0,6 DECIMO se parecía a SEPTIMO (2026-11-27).
PARECIDO_DEL_ORDINAL = 0.7


def _periodo_de(candidata: str) -> int | None:
    if candidata in _PERIODOS:
        return _PERIODOS[candidata]
    if len(candidata) < 5:
        return None
    parecida = _la_mas_parecida(candidata, [opcion for opcion in _PERIODOS if len(opcion) >= 6], PARECIDO_DEL_ORDINAL)
    return _PERIODOS[parecida] if parecida else None


def _cabeza_del_semestre(cabeza: str) -> str | None:
    """«LISTA DE ALUMNOS IX SEMESTRE DE ODONTOLOGIA - 1 PERIODO 1984», de la cabeza de la hoja; ``None`` si no lo es.

    La cabeza lleva «SEMESTRE» y «LISTA» o «ALUMNOS», bien o mal leídos y en
    cualquier orden (la capa pone a veces «LISTA DEL» detrás). Del semestre, el
    ordinal de delante; del periodo, el que va antes de «PERIODO» o tras «AL»;
    el año, detrás.
    """
    palabras = [(hallada.group(0), hallada.start()) for hallada in re.finditer(r"[A-Z0-9]+", cabeza)]
    donde = next(
        (
            i
            for i, (palabra, _) in enumerate(palabras)
            if 6 <= len(palabra) <= 10 and difflib.SequenceMatcher(None, palabra, "SEMESTRE").ratio() >= PARECIDO_DEL_SEMESTRE
        ),
        None,
    )
    if donde is None:
        return None
    # «LISTA» o «ALUMNOS» cerca, o la columna «COD.» de los códigos: «USIA DEL
    # DECIMa SEiESTBE … COD. No.» (1985-1986-1987 TOMO I pág. 243).
    cerca = palabras[max(0, donde - PALABRAS_DE_LA_CABEZA) : donde + PALABRAS_DE_LA_CABEZA + 1]
    if not any(len(palabra) >= 4 and (_parecida(palabra, "LISTA") or _parecida(palabra, "ALUMNOS")) for palabra, _ in cerca) and not any(
        palabra in ("COD", "CODIGO") for palabra, _ in palabras
    ):
        return None
    semestre = None
    for palabra, _ in reversed(palabras[max(0, donde - 3) : donde]):
        if palabra in _ROMANOS:
            semestre = palabra
            break
        if len(palabra) >= 5 and (ordinal := _la_mas_parecida(palabra, _ORDINALES_DEL_SEMESTRE, PARECIDO_DEL_ORDINAL)):
            semestre = _ORDINALES_DEL_SEMESTRE[ordinal]
            break
    detras = [palabra for palabra, _ in palabras[donde + 1 : donde + 16]]
    periodo = None
    for indice, palabra in enumerate(detras):
        es_periodo = palabra in ("P", "PERIDO") or (len(palabra) >= 5 and _parecida(palabra, "PERIODO"))
        tras_al = indice > 0 and detras[indice - 1] == "AL"
        candidatas = detras[max(0, indice - 2) : indice] if es_periodo else ([palabra] if tras_al else [])
        periodo = next((cual for candidata in reversed(candidatas) if (cual := _periodo_de(candidata))), None)
        if periodo or es_periodo:
            break
    anio = _anio_de_la_lista(cabeza[palabras[donde][1] :])
    titulo = " ".join([LISTA_DE_ALUMNOS, *([semestre] if semestre else []), "SEMESTRE DE ODONTOLOGIA"])
    cola = " ".join([*([f"{periodo} PERIODO"] if periodo else []), *([anio] if anio else [])])
    return f"{titulo} - {cola}" if cola else titulo


#: El acta colectiva del Consejo Directivo que gradúa a una promoción, con su
#: cabeza impresa: «COPIA DE ACTA DE GRADO - Promoción - 1.973.- Graduación -
#: Enero 25/74.- Ceremonia - Privado.-» (UPD3859700, 1975). Su lista numerada de
#: graduados la hacía pasar por «LISTA DE ALUMNOS»; el operador, 2026-12-01:
#: «le pudiste colocar el encabezado».
#: Con lo que la capa del escáner hace de ella: «COPIA DE ACTA DE GR/VDO -
#: PROMOCION' - /'; . ' GRADUACION ENE RO*1.25/74» (pág. 113, sin el año de la
#: promoción), «ACTA DO GRADO,- PROMOCION - 1.974» (pág. 120).
_ACTA_DE_LA_PROMOCION = re.compile(
    r"\b(?P<copia>COPIA\s+DE(?:L)?\s+)?ACTA\s+D[EO]\s+GR\W?\w{0,3}DO\W{0,6}PROMOCI\w{0,3}N"
    r"(?:\W{0,6}(?P<anio>1\W?9\d\d|20\d\d))?"
)
_GRADUACION = re.compile(
    r"\bGRADUACI\w{0,3}N\W{0,6}(?P<mes>[A-Z]{3,10}(?:\s[A-Z]{1,6})?)\W{0,3}(?:\d\W)?\s*(?P<dia>\d{1,2})\s*(?:/|DE)\s*(?P<anio>\d{2,4})"
)


def acta_de_la_promocion(cabeza: str) -> str | None:
    """«COPIA DE ACTA DE GRADO - PROMOCION 1973 - GRADUACION 25-01-1974», de la cabeza de la hoja; ``None`` si no lo es.

    Lo que no se lee no entra: sin el año de la promoción, «COPIA DE ACTA DE
    GRADO - GRADUACION 25-01-1974».
    """
    hallada = _ACTA_DE_LA_PROMOCION.search(cabeza)
    if hallada is None:
        return None
    titulo = f"{'COPIA DE ' if hallada.group('copia') else ''}ACTA DE GRADO"
    if hallada.group("anio"):
        titulo += f" - PROMOCION {re.sub(r'\D', '', hallada.group('anio'))}"
    if (graduacion := _GRADUACION.search(cabeza, hallada.end())) and (
        mes := _mes(graduacion.group("mes").replace(" ", ""))
    ):
        anio = graduacion.group("anio")
        anio = f"{1900 + int(anio) if int(anio) >= 30 else 2000 + int(anio)}" if len(anio) == 2 else anio
        titulo += f" - GRADUACION {int(graduacion.group('dia')):02d}-{mes:02d}-{anio}"
    return titulo


def titulo_de_la_lista(texto: str) -> str | None:
    """El título impreso de una lista de alumnos, normalizado; ``None`` si la hoja no dice ser una.

    «LISTA DEL DECIMO SEMESTRE DE ODONTOLOGIA, CORRESPONDIENTE AL PRIMER
    PERIODO DE 1986» es «LISTA DE ALUMNOS X SEMESTRE DE ODONTOLOGIA - 1 PERIODO
    1986»; «ALUMNOS X SEMESTRE DE ODONTOLOGIA 2o. periodo de 1996», lo mismo;
    «PROMOCION 17 DE DICIEMBRE DE 1999», «PROMOCION 17-12-1999»; «EGRESADOS EL
    12 DE DICIEMBRE DE 1997», «EGRESADOS 12-12-1997» (2026-11-27). Lo que el
    papel no deja leer -- el semestre, el periodo, el año -- no entra. La hoja
    que continúa una lista (``continua_la_lista``) también devuelve lo que su
    cabeza diga de ella.
    """
    plano = _plano(texto)
    cabeza = plano[:LETRAS_DE_LA_CABEZA_DE_LA_LISTA]
    if copia := acta_de_la_promocion(cabeza):
        return copia
    if promocion := _PROMOCION.search(cabeza):
        mes = _mes(promocion.group("mes"))
        anio = re.sub(r"\D", "", promocion.group("anio"))
        if mes:
            fecha = f"{int(promocion.group('dia')):02d}-{mes:02d}-{anio}" if promocion.group("dia") else f"{mes:02d}-{anio}"
            delante = "LISTA DE EGRESADOS - " if re.search(r"LISTA\s+DE\s+EGRESADOS\W+$", cabeza[: promocion.start()]) else ""
            return f"{delante}PROMOCION {fecha}"
    if egresados := _EGRESADOS_EL.search(cabeza):
        mes = _mes(egresados.group("mes"))
        if mes:
            return f"EGRESADOS {int(egresados.group('dia')):02d}-{mes:02d}-{egresados.group('anio')}"
    if con_titulo := _LISTA_CON_SU_TITULO.search(cabeza):
        return " ".join(con_titulo.group("titulo").split())
    return _cabeza_del_semestre(cabeza)


def continua_la_lista(texto: str) -> bool:
    """Si la hoja dice seguir la lista de la anterior: «CONTINUACION DE LA LISTA DE ALUMNOS…»."""
    return bool(_CONTINUA_LA_LISTA.search(_plano(texto)[:LETRAS_DE_LA_CABEZA_DE_LA_LISTA]))


_DEL_TITULO_DEL_SEMESTRE = re.compile(
    r"^LISTA DE ALUMNOS(?: (?P<semestre>[IVX]+))? SEMESTRE DE ODONTOLOGIA"
    r"(?: - (?:(?P<periodo>\d) PERIODO)? ?(?P<anio>\d{4})?)?$"
)


def titulo_de_las_hojas(titulos: Sequence[str | None]) -> str | None:
    """El título de una lista de varias hojas: el de su primera hoja con título, completado con lo que digan las demás.

    «LISTA DEL … SEMESTRE … AL 1er. PERIODO DE 1.93^» y su continuación «… IX
    SEMESTRE … 1er. P./84» son «LISTA DE ALUMNOS IX SEMESTRE DE ODONTOLOGIA - 1
    PERIODO 1984» (1985-1986-1987 TOMO I, págs. 2-3).
    """
    leidos = [titulo for titulo in titulos if titulo]
    if not leidos:
        return None
    partes = [hallado for titulo in leidos if (hallado := _DEL_TITULO_DEL_SEMESTRE.match(titulo))]
    if not partes or not _DEL_TITULO_DEL_SEMESTRE.match(leidos[0]):
        return leidos[0]

    def primero(campo: str) -> str | None:
        return next((parte.group(campo) for parte in partes if parte.group(campo)), None)

    semestre, periodo, anio = primero("semestre"), primero("periodo"), primero("anio")
    titulo = " ".join([LISTA_DE_ALUMNOS, *([semestre] if semestre else []), "SEMESTRE DE ODONTOLOGIA"])
    cola = " ".join([*([f"{periodo} PERIODO"] if periodo else []), *([anio] if anio else [])])
    return f"{titulo} - {cola}" if cola else titulo


#: Un renglón que es sólo el puesto de la lista: «12.», «13o» (la capa pone los
#: números en una columna y los nombres en otra).
_PUESTO_SOLO = re.compile(r"(?m)^\W{0,2}\d{1,3}\s*[.o]\s*$")


def es_lista_de_alumnos(texto: str) -> bool:
    """Si la hoja es una lista de personas aunque su cabeza no se lea: ocho renglones o más con su código o su número."""
    codigos = len(_CODIGO_DE_ALUMNO.findall(texto))
    numerados = len(_RENGLON_NUMERADO_DE_LA_LISTA.findall(unicodedata.normalize("NFC", texto).upper()))
    puestos = len(_PUESTO_SOLO.findall(texto))
    return max(codigos, numerados, puestos) >= RENGLONES_DE_UNA_LISTA


#: La constancia de calificaciones de un alumno, cosida en el libro de actas
#: (1996-1998-1999 TOMO I pág. 3): «HACE CONSTAR Que, ____ cursó y aprobó en
#: esta Facultad … con las siguientes calificaciones», y su hoja de
#: «Continuación Calificaciones de …».
_CONSTANCIA_DE_CALIFICACIONES = re.compile(r"HACE\W{0,3}CONSTAR.{0,400}?CURS\w*\W+(?:Y\W+)?APROB|\bHA\s+CURSADO\b")
_CONTINUACION_DE_CALIFICACIONES = re.compile(r"\bCON\w{4,10}\s+(?:DE\s+)?CA\w{3,14}\s+DE\b")
_ALUMNO_DE_LA_CONSTANCIA = re.compile(r"HACE\W{0,3}CONSTAR\W{0,6}QUE\W{1,3}")
_ANIO_DE_LAS_NOTAS = re.compile(r"\bSEMESTRE\W{0,3}(?:DE\W+)?(?P<anio>(?:19|20)\d\d)\b|\bANO\W{0,3}(?P<otro>(?:19|20)\d\d)\b")


@dataclass(frozen=True, slots=True)
class CalificacionesDelAlumno:
    """La constancia de calificaciones de un alumno: su nombre, si va a máquina, y los años de sus notas."""

    nombre: str | None
    anio_inicial: int | None
    anio_final: int | None


def calificaciones_del_alumno(paginas: Sequence[str]) -> CalificacionesDelAlumno | None:
    """Si las hojas son la constancia de calificaciones de un alumno: su nombre y sus años; ``None`` si no lo son."""
    planos = [_plano(texto) for texto in paginas]
    if not any(_CONSTANCIA_DE_CALIFICACIONES.search(plano) or _CONTINUACION_DE_CALIFICACIONES.search(plano) for plano in planos):
        return None
    nombre = None
    for plano in planos:
        if marca := _ALUMNO_DE_LA_CONSTANCIA.search(plano):
            # «Que, LIZELIA M. ALFARO ZOLA, cursó…»; a mano sobre la raya, la capa no lo trae.
            nombre = _nombre_tras(plano[marca.end() :])
        elif marca := _CONTINUACION_DE_CALIFICACIONES.search(plano):
            nombre = nombre or _nombre_tras(plano[marca.end() :])
        if nombre:
            break
    anios = sorted(
        int(hallado.group("anio") or hallado.group("otro")) for plano in planos for hallado in _ANIO_DE_LAS_NOTAS.finditer(plano)
    )
    return CalificacionesDelAlumno(nombre, anios[0] if anios else None, anios[-1] if anios else None)


@dataclass(frozen=True, slots=True)
class DocumentoDeUnaPersona:
    """Una carta, un poder o una constancia de una persona, cosida entre las actas."""

    #: Lo que es, para su nombre: «AUTORIZACION PARA RECIBIR EL DIPLOMA».
    clase: str
    nombre: str | None
    cedula: str | None
    #: Una copia de la cédula nunca va sola: va con el acta de su dueño.
    anexo: bool = False


AUTORIZACION = "AUTORIZACION PARA RECIBIR EL DIPLOMA"
PAZ_Y_SALVO = "CONSTANCIA DE PAZ Y SALVO"
RECIBO_DEL_ACTA = "CONSTANCIA DE RECIBO DEL ACTA DE GRADO"
COPIA_DE_LA_CEDULA = "COPIA DE LA CEDULA"
CONSTANCIA_DE_ESTUDIOS = "CONSTANCIA DE ESTUDIOS"
#: «HACE CONSTAR: Que el Señor (Srta.) JUAN MORA MARSIGLIA es alumno (a) de esta
#: Facultad, matriculado bajo el Código No. 825258 cursando el 8o. Semestre»
#: (1952-1959 pág. 13, 2026-11-28).
_CONSTANCIA_DE_ESTUDIOS = re.compile(
    r"CONSTAR.{0,300}?\bES\s+ALUMN[OA]\b.{0,200}?(?:MATRICULAD|CURSANDO|ASISTE)"
)
#: «Yo, JULIO ALEJANDRO DE LA OSSA SALCEDO, identificado…» o «… autorizo a…».
_AUTORIZA = re.compile(r"\bAUTORIZ\w*|\bCONFIERO\s+PODER|\bPODER\s+(?:ESPECIAL|AMPLIO)|^\W*PODER\b|\W\sPODER\s")
_PARA_QUE = re.compile(r"RECLAM|RETIR|RECIB|DILIGENCIAS|ACTA\s+DE\s+GRADO|DIPLOMA")
_QUIEN_ESCRIBE = re.compile(r"\bYO\b\W{0,3}(?=[A-Z])")
_MAYOR_DE_EDAD = re.compile(r"((?:[A-Z]{2,}\W{1,3}){2,6}?)(?:MAYOR\s+DE\s+EDAD|IDENTIFICAD[AO])")
_QUIEN_FIRMA = re.compile(r"\bATENTAMENTE\W{0,4}")
_PAZ_Y_SALVO = re.compile(r"PAZ\s+Y\s+SALVO")
_EL_SENOR_DE_LA_CONSTANCIA = re.compile(r"\bEL\s+SENOR\s*(?:\(\W{0,2}SRTA\W{0,3}\)\s*)?\W{0,3}(?:DOCTOR\W+|DR\W+)?")
_RECIBO_DEL_ACTA = re.compile(r"HE\s+RECIBIDO\s+EL\s+ACTA\s+DE\s+GRADO")
_COPIA_DE_LA_CEDULA = re.compile(r"IDENTIFICACION\s+PERSONAL|CEDULA\s+DE\s+CIUDADANIA.{0,120}(?:APELLIDOS|NOMBRES|NACIMIENTO)")
_APELLIDOS_Y_NOMBRES = re.compile(r"APELLIDOS\W+(?P<apellidos>(?:[A-Z]{2,}\W{1,3}){1,3}?)NOMBRES\W+(?P<nombres>(?:[A-Z]{2,}\W{0,3}){1,3})")
_CEDULA_DEL_DOCUMENTO = re.compile(r"(?:C\W?C\W{0,3}|CEDULA\s+DE\s+CIUDADANIA\W{0,3}(?:N\w{0,6}\W{0,3})?)(?:#\W*)?(\d{1,3}(?:\W?\d{3}){2,3})")
#: Lo que no es de un nombre aunque vaya detrás: «RAMON GONZALEZ VALLEJO no (a)».
_COLA_QUE_NO_ES_NOMBRE = {"NO", "EGRESADO", "EGRESADA", "IDENTIFICADO", "IDENTIFICADA", "ALUMNO", "ALUMNA", "VECINO", "VECINA", "ES"}


def _sin_cola(nombre: str | None) -> str | None:
    palabras = (nombre or "").split()
    while palabras and palabras[-1] in _COLA_QUE_NO_ES_NOMBRE:
        palabras.pop()
    return " ".join(palabras) if len(palabras) >= 2 else None


#: La cédula de quien toma posesión, como la escriben los libros de 1921-1951:
#: «presentó su cédula de identidad N° 2345678 de Cúcuta», la firma «C#123456
#: Bogotá», «C. de C. # 1234567». Con cinco cifras o más: las cédulas de entonces eran cortas
#: (UPD3859676 hojas 25, 50 y 52, 2026-12-10).
_CEDULA_DEL_POSESIONADO = re.compile(
    r"(?:\bCEDULA\W{1,3}DE\W{1,3}(?:CIUDADANIA|IDENTIDAD|IDENTIFICACION)(?:\W{1,3}PERSONAL)?\W{0,3}(?:N\w{0,6}\W{0,3})?"
    r"|\bC\W{0,2}C?\W{0,2}#\W{0,2}"
    # «C. de C. # 1234567», «C. de C. f. 1234567», «C. de C. N° …» (UPD3859678, 2026-12-10).
    r"|\bC\W{0,3}DE\W{1,3}C\W{0,3}(?:#|F\b|N\w{0,2}\b)?\W{0,3})(\d(?:[\d.,' ]{3,12})\d)\b"
)
CIFRAS_DE_LA_CEDULA_ANTIGUA = (5, 10)


def _cedula_del_posesionado(plano: str) -> str | None:
    """La cédula de la diligencia de posesión, también la corta de los libros viejos; ``None`` si no la dice."""
    for hallada in _CEDULA_DEL_POSESIONADO.finditer(plano):
        cifras = re.sub(r"\D", "", hallada.group(1))
        if CIFRAS_DE_LA_CEDULA_ANTIGUA[0] <= len(cifras) <= CIFRAS_DE_LA_CEDULA_ANTIGUA[1]:
            return cifras
    return None


#: El rótulo de la firma de quien toma posesión, solo en su renglón: «El Posesionado».
#: También «El Profesor Nombrado», con la firma en el mismo renglón o en el siguiente.
_ROTULO_DEL_POSESIONADO = re.compile(r"^\W*EL\W{1,3}(?:POS[EI]SIONAD[OA]|POSICIONAD[OA]|(?:PROFESOR\W{1,3})?NOMBRAD[OA])\b\W*(?P<resto>.*)$")


def _nombre_de_la_firma(texto: str) -> str | None:
    """El nombre de la firma del posesionado, cuando el cuerpo no lo dice: «A. Pardo Ruiz» es «A PARDO RUIZ».

    Sólo el renglón que sigue al rótulo «El Posesionado», solo en el suyo --
    «el Posesionado susodicho suscribió» es el cuerpo, no la firma --, y con
    dos palabras enteras de nombre; las iniciales van como letras sueltas, en
    el orden de la firma (UPD3859676, 2026-12-10).
    """
    renglones = [_plano(renglon) for renglon in texto.splitlines()]
    firma = None
    for i, renglon in enumerate(renglones):
        if (rotulo := _ROTULO_DEL_POSESIONADO.match(renglon)) is None:
            continue
        firma = rotulo.group("resto").strip() or next((r for r in renglones[i + 1 : i + 3] if r.strip()), "")
        break
    if not firma:
        return None
    palabras = []
    for token in re.sub(r"[^A-Z. ]", " ", firma).split():
        limpio = token.strip(".")
        if not limpio or limpio in {"EL", "LA"} or _CARGO_EN_PALABRA.search(limpio):
            break
        palabras.append(limpio)
    enteras = [p for p in palabras if len(p) >= 3]
    if len(enteras) < 2 or len(palabras) > 6 or not es_nombre_de_persona(" ".join(enteras)):
        return None
    if any(es_palabra_del_papel(p) for p in enteras):
        return None
    return " ".join(palabras)


def _cifras_de_la_cedula(plano: str, desde: int = 0) -> str | None:
    hallada = _CEDULA_DEL_DOCUMENTO.search(plano, desde)
    return re.sub(r"\D", "", hallada.group(1)) if hallada else None


def documento_de_una_persona(texto: str) -> DocumentoDeUnaPersona | None:
    """Si la hoja es una carta, un poder o una constancia de una persona: qué es y de quién; ``None`` si no.

    El graduado que autoriza a otro a recibir su diploma -- «Yo, JULIO
    ALEJANDRO DE LA OSSA SALCEDO … autorizo al señor MARLON ENRIQUE COHEN
    ARTEAGA … para reclamar mi acta de grado» (1996-1998-1999 TOMO II pág. 1) --,
    el que confiere poder -- «AMANDA BEATRIZ MULETT MENDOZA, mayor de edad …
    confiero poder especial» --, la constancia de paz y salvo de un egresado y la
    copia de una cédula. De quién es lo dice quien escribe o la constancia, no
    a quien se autoriza.
    """
    plano = _plano(texto)
    if _COPIA_DE_LA_CEDULA.search(plano):
        partes = _APELLIDOS_Y_NOMBRES.search(plano)
        nombre = (
            _sin_cola(" ".join([*re.findall(r"[A-Z]{2,}", partes.group("nombres")), *re.findall(r"[A-Z]{2,}", partes.group("apellidos"))]))
            if partes
            else None
        )
        return DocumentoDeUnaPersona(COPIA_DE_LA_CEDULA, nombre, _cifras_de_la_cedula(plano), anexo=True)
    # «HACE C O N S T A R» espaciado no se lee como CONSTAR: basta «el Señor (Srta.)».
    if _PAZ_Y_SALVO.search(plano) and (_CONSTANCIA.search(plano) or _EL_SENOR_DE_LA_CONSTANCIA.search(plano)):
        marca = _EL_SENOR_DE_LA_CONSTANCIA.search(plano)
        nombre = _sin_cola(_nombre_tras(plano[marca.end() :])) if marca else None
        return DocumentoDeUnaPersona(PAZ_Y_SALVO, nombre, None)
    if _RECIBO_DEL_ACTA.search(plano):
        return DocumentoDeUnaPersona(RECIBO_DEL_ACTA, None, _cifras_de_la_cedula(plano))
    if _CONSTANCIA_DE_ESTUDIOS.search(plano):
        marca = _EL_SENOR_DE_LA_CONSTANCIA.search(plano)
        nombre = _sin_cola(_nombre_tras(plano[marca.end() :])) if marca else None
        return DocumentoDeUnaPersona(CONSTANCIA_DE_ESTUDIOS, nombre, _cifras_de_la_cedula(plano))
    if not (_AUTORIZA.search(plano) and _PARA_QUE.search(plano)):
        return None
    nombre = None
    desde = 0
    if quien := _QUIEN_ESCRIBE.search(plano):
        nombre, desde = _sin_cola(_nombre_tras(plano[quien.end() :])), quien.end()
    # Quien se identifica antes de autorizar es quien escribe; el que se
    # identifica después es el autorizado («autorizar a la Dra. NELLYS …,
    # identificada con…»), que no es del libro.
    autoriza = _AUTORIZA.search(plano)
    if not nombre and (mayor := _MAYOR_DE_EDAD.search(plano, 0, autoriza.start() if autoriza else len(plano))):
        nombre = _sin_cola(" ".join(re.findall(r"[A-Z]{2,}", mayor.group(1))[-4:]))
        desde = mayor.end()
    if not nombre and (firma := _QUIEN_FIRMA.search(plano)):
        nombre, desde = _sin_cola(_nombre_tras(plano[firma.end() :])), firma.end()
    return DocumentoDeUnaPersona(AUTORIZACION, nombre, _cifras_de_la_cedula(plano, desde))


def tipo_de_hoja(texto: str) -> str:
    """La clase de la hoja con lo que el libro trae entre las actas: ``LISTA``, ``PORTADA``, ``DOCUMENTO`` o ``CALIFICACIONES_DEL_ALUMNO``.

    Primero lo de siempre (``clase_de_hoja``): el acta y la hoja de la
    ceremonia no cambian. Sólo la hoja que antes «seguía» a la anterior se
    mira otra vez -- y la de la ceremonia que es una lista con su título --.
    """
    clase = clase_de_hoja(texto)
    if clase == GRADUADO:
        return GRADUADO
    # La constancia de calificaciones dice «… semestre de Odontología»: antes que la lista.
    if clase == SIGUE and calificaciones_del_alumno([texto]) is not None:
        return CALIFICACIONES_DEL_ALUMNO
    # Y la de estudios, «… es alumno de esta Facultad … cursando el 8o.
    # Semestre de Odontología»: una persona, no una lista (2026-11-28).
    if clase == SIGUE and _CONSTANCIA_DE_ESTUDIOS.search(_plano(texto)):
        return DOCUMENTO
    if clase == SIGUE and (titulo_de_la_lista(texto) is not None or continua_la_lista(texto)):
        return LISTA
    if cabeza_del_separador(texto) is not None:
        # El separador de una facultad y la portada de la ceremonia con sus
        # programas: su PDF, sin fila (Secretaría 3292, 2026-11-29).
        return PORTADA
    if clase == CEREMONIA:
        return CEREMONIA
    if es_portada(texto):
        return PORTADA
    if documento_de_una_persona(texto) is not None:
        return DOCUMENTO
    if es_lista_de_alumnos(texto):
        return LISTA
    return SIGUE


#: Cuánto se tienen que parecer dos palabras de dos nombres para ser la misma
#: mal leída: «MULSCT» es MULET, «IULFONSO» es ALFONSO (2026-11-27).
PARECIDO_DE_UNA_PALABRA_DEL_NOMBRE = 0.7


#: Lo que precede a un nombre y no es de él: «(Srta.) Doctor RAUL ESPINOSA».
_TRATAMIENTOS = {"SRTA", "SRITA", "SENOR", "SENORA", "SENORITA", "DOCTOR", "DOCTORA", "DRA"}


def _palabras_del_nombre(nombre: str | None) -> list[str]:
    return [
        p for p in re.findall(r"[A-Z]{3,}", _plano(nombre or "")) if p not in _ENLACES_DEL_NOMBRE and p not in _TRATAMIENTOS
    ]


def _la_misma_lista(una: str | None, otra: str | None) -> bool:
    """Si dos hojas seguidas son de la misma lista: el mismo título, o uno que no lo dice o que sólo dice menos."""
    if una is None or otra is None or una == otra:
        return True
    partes = [_DEL_TITULO_DEL_SEMESTRE.match(una), _DEL_TITULO_DEL_SEMESTRE.match(otra)]
    if not all(partes):
        return False
    return all(
        partes[0].group(campo) is None or partes[1].group(campo) is None or partes[0].group(campo) == partes[1].group(campo)  # type: ignore[union-attr]
        for campo in ("semestre", "periodo", "anio")
    )


def palabras_en_comun(uno: str | None, otro: str | None, parecido: float = PARECIDO_DE_UNA_PALABRA_DEL_NOMBRE) -> int:
    """Cuántas palabras de un nombre están, bien o mal leídas, en el otro."""
    otras = _palabras_del_nombre(otro)
    return sum(
        1
        for palabra in _palabras_del_nombre(uno)
        if any(difflib.SequenceMatcher(None, palabra, otra).ratio() >= parecido for otra in otras)
    )


#: Para decir que un documento no tiene nada que ver con el graduado de delante
#: hace falta más que el parecido de una palabra: ELENA se parece a MILENA.
PARECIDO_PARA_NADA_QUE_VER = 0.85


def misma_cedula(una: str | None, otra: str | None) -> bool:
    """Si dos cédulas leídas son la misma: las mismas cifras, o una cambiada si son igual de largas."""
    a, b = re.sub(r"\D", "", una or ""), re.sub(r"\D", "", otra or "")
    if len(a) < 6 or len(b) < 6:
        return False
    return a == b or (len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) <= 1)


def es_de_la_persona(nombre: str | None, cedula: str | None, de_nombre: str | None, de_cedula: str | None) -> bool:
    """Si un documento es de la persona de un acta: su cédula, o dos palabras del nombre (la mitad o más)."""
    if misma_cedula(cedula, de_cedula):
        return True
    comunes = palabras_en_comun(nombre, de_nombre)
    return comunes >= 2 and comunes * 2 >= min(len(_palabras_del_nombre(nombre)), len(_palabras_del_nombre(de_nombre)))


@dataclass(slots=True)
class _TramoDelLibro:
    desde: int
    hasta: int
    ceremonia: bool
    clase: str
    #: El título de la lista, o el número del acta del Consejo Directivo.
    titulo: str | None = None
    #: De quién es: el graduado de su acta, o quien escribe el documento.
    nombre: str | None = None
    cedula: str | None = None
    #: Del documento suelto: si sólo va como anexo (la copia de la cédula).
    anexo: bool = False


def _persona_del_acta(texto: str) -> tuple[str | None, str | None]:
    acta = leer_acta_de_grado([texto])
    return acta.nombre, acta.cedula


def actas_de_grado_del_pdf(
    paginas: Sequence[str], foliadas: Collection[int] | None = None, *, conocidas: Collection[str] = ()
) -> ActasDelPdf:
    """Cómo se reparte un libro de actas de grado: un tramo por graduado.

    Cada graduado tiene su acta en su hoja -- en los libros modernos con su
    número, en los antiguos con el número de la ceremonia repetido en la hoja de
    cada uno --, así que cada hoja que abre un acta abre el tramo de un
    graduado, y lo que la sigue sin abrir nada -- su reverso, una nota a mano
    -- es suyo. Las hojas de la ceremonia que no son de nadie -- el listado de
    graduandos, la resolución, la portada -- forman su propio tramo, marcado
    como de ceremonia: salen en su PDF y no llevan fila en el FUID.

    ``foliadas`` son las hojas con folio manuscrito en la esquina. Es como el
    archivista dijo qué hojas van juntas: la que lleva folio abre su documento
    y la que sigue sin folio -- el vuelto, «140/V» -- es del anterior. Así la
    resolución de la ceremonia de las páginas 147 y 148 de UPD3859820 es un
    documento de dos páginas, y no el listado de la 146 con la resolución
    pegada. Sin la medida, las hojas de la ceremonia van juntas.

    Cada tramo dice cuántas páginas lleva (``hojas``), que es lo que va en
    «No. de folios»: una, o dos con su vuelto.

    Lo que el libro trae cosido entre las actas (Odontología 3194-3198,
    2026-11-27; ``tipo_de_hoja``):

    * **la lista de alumnos o de la promoción** va en su tramo, con sus hojas
      de continuación: es un documento con su título y su fila;
    * **la portada «ACTAS»** de cada ceremonia, en el suyo, sin fila;
    * **la copia del acta del Consejo Directivo** de 1980 es el acta de su
      alumno, y la segunda copia de la misma acta (su número) va con ella;
    * **la carta, el poder o la constancia de una persona** van con el acta de
      delante si son de su graduado o no se lee de quién son (los anexos
      siguen la secuencia); con la de detrás si son del graduado de ésa; si
      no son de ninguno de los dos, en su propio tramo, con su fila. La copia
      de una cédula nunca va sola;
    * **la constancia de calificaciones** de un alumno, igual: con su acta si
      es suya, si no, en su tramo.

    ``conocidas`` son los nombres y apellidos hispanos de la lista del bot: un
    documento sólo se separa de su vecina si nombra a alguien de verdad
    («CLAUDIA ROMERO FLOREZ»), no si el OCR dejó su nombre en letras sueltas
    («EFBAUI JAJITODIO OLAIFFIE CASTILLO», el poder de EFRAIN ANTONIO OLARTE).
    """
    total = len(paginas)
    con_folio = set(foliadas) if foliadas is not None else None
    tramos: list[_TramoDelLibro] = []
    for numero, texto in enumerate(paginas, start=1):
        tipo = tipo_de_hoja(texto)
        sin_folio = con_folio is not None and numero not in con_folio
        anterior = tramos[-1] if tramos else None
        if tipo == GRADUADO:
            # El acta de un graduado es su documento aunque su folio no se vea:
            # pegarla a la anterior juntaría a dos graduados en una fila. Salvo
            # la segunda copia de la misma acta del Consejo Directivo: su número
            # es el de un solo alumno (1980-1984 TOMO I, págs. 18-19, la 782).
            del_consejo = numero_del_acta_del_consejo(texto)
            if del_consejo and anterior is not None and anterior.clase == GRADUADO and anterior.titulo == del_consejo:
                anterior.hasta = numero
                continue
            nombre, cedula = _persona_del_acta(texto)
            tramos.append(_TramoDelLibro(numero, numero, False, GRADUADO, del_consejo, nombre, cedula))
        elif tipo == LISTA:
            titulo = titulo_de_la_lista(texto)
            de_su_lista = (
                anterior is not None
                and anterior.clase == LISTA
                and (continua_la_lista(texto) or _la_misma_lista(anterior.titulo, titulo))
            )
            # La hoja de una resolución o de un listado que sigue con sus nombres.
            de_su_ceremonia = titulo is None and anterior is not None and anterior.clase == CEREMONIA
            if de_su_lista or de_su_ceremonia:
                anterior.hasta = numero  # type: ignore[union-attr]
                if de_su_lista and anterior is not None:
                    anterior.titulo = titulo_de_las_hojas([anterior.titulo, titulo])
            else:
                tramos.append(_TramoDelLibro(numero, numero, True, LISTA, titulo))
        elif tipo == PORTADA:
            if anterior is not None and anterior.clase == PORTADA:
                anterior.hasta = numero
            else:
                tramos.append(_TramoDelLibro(numero, numero, True, PORTADA))
        elif tipo == CEREMONIA and anterior is not None and (
            # La hoja sin folio es de la de delante, salvo que abra otra
            # resolución: la 1383 sin su folio iba pegada a la portada de la
            # ceremonia (Secretaría 3292, UPD3859824 págs. 1-3; 2026-11-29).
            ((sin_folio or (con_folio is None and anterior.ceremonia)) and not _abre_otra_resolucion(texto, anterior))
            or _sigue_la_resolucion(texto, anterior)
        ):
            anterior.hasta = numero
        elif tipo == CEREMONIA or anterior is None and tipo == SIGUE:
            # Una hoja de la ceremonia con su folio abre su documento: el
            # listado, la resolución. Y lo que va antes de todo -- una portada
            # sin texto -- es de la ceremonia que empieza.
            tramos.append(_TramoDelLibro(numero, numero, True, CEREMONIA, _numero_del_tramo(texto) if tipo == CEREMONIA else None))
        elif tipo in (DOCUMENTO, CALIFICACIONES_DEL_ALUMNO):
            if tipo == DOCUMENTO:
                documento = documento_de_una_persona(texto)
                nombre, cedula, anexo = (documento.nombre, documento.cedula, documento.anexo) if documento else (None, None, True)
            else:
                calificaciones = calificaciones_del_alumno([texto])
                nombre, cedula, anexo = (calificaciones.nombre if calificaciones else None), None, False
            tramos.append(_TramoDelLibro(numero, numero, True, tipo, None, nombre, cedula, anexo))
        else:
            # El vuelto, una nota a mano: de la hoja anterior.
            anterior.hasta = numero  # type: ignore[union-attr]
    tramos = _documentos_en_su_sitio(tramos, conocidas)
    if not tramos:
        return ActasDelPdf(tramos=(TramoDeActa(1, max(1, total)),))
    return ActasDelPdf(
        tramos=tuple(
            TramoDeActa(tramo.desde, tramo.hasta, ceremonia=tramo.ceremonia, hojas=tramo.hasta - tramo.desde + 1)
            for tramo in tramos
        )
    )


def _documentos_en_su_sitio(tramos: list[_TramoDelLibro], conocidas: Collection[str] = ()) -> list[_TramoDelLibro]:
    """Cada carta, poder o constancia suelta, con el acta de su persona o en su propio tramo.

    Con la de delante si es de su graduado, si no se lee de quién es o si es
    sólo un anexo -- la copia de una cédula --: los anexos siguen la secuencia.
    Con la de detrás si es del graduado de ésa y no se parece en nada al de
    delante. Si no es de ninguno de los dos, se queda en su tramo y lleva su
    fila: nunca dos personas en un PDF. Las hojas que la siguen sin abrir nada
    van con ella.
    """
    resultado: list[_TramoDelLibro] = []
    for indice, tramo in enumerate(tramos):
        if tramo.clase not in (DOCUMENTO, CALIFICACIONES_DEL_ALUMNO):
            resultado.append(tramo)
            continue
        anterior = resultado[-1] if resultado else None
        siguiente = tramos[indice + 1] if indice + 1 < len(tramos) else None
        delante = anterior is not None and anterior.nombre is not None and es_de_la_persona(
            tramo.nombre, tramo.cedula, anterior.nombre, anterior.cedula
        )
        # Si el graduado de delante no se lee, no se sabe: ante la duda se une.
        # Si lo de delante no es de nadie -- una lista, una portada --, nada.
        if anterior is None or (anterior.nombre is None and anterior.clase != GRADUADO):
            nada_que_ver = True
        elif anterior.nombre is None:
            nada_que_ver = False
        else:
            nada_que_ver = palabras_en_comun(tramo.nombre, anterior.nombre, PARECIDO_PARA_NADA_QUE_VER) == 0 and not misma_cedula(
                tramo.cedula, anterior.cedula
            )
        detras = (
            siguiente is not None
            and siguiente.clase == GRADUADO
            and es_de_la_persona(tramo.nombre, tramo.cedula, siguiente.nombre, siguiente.cedula)
        )
        palabras = _palabras_del_nombre(tramo.nombre)
        legible = len([p for p in palabras if p in conocidas] if conocidas else palabras) >= 2
        if detras and nada_que_ver and siguiente is not None:
            siguiente.desde = tramo.desde
        elif anterior is not None and (delante or not legible or tramo.anexo or not nada_que_ver):
            anterior.hasta = tramo.hasta
        else:
            resultado.append(tramo)
    return resultado


def mejor_lectura(capa: str, formulario: str) -> str:
    """De las dos lecturas de una hoja, la que más dice del graduado.

    La capa del escáner en su orden, o la página rehecha por su geometría
    (``domain.formulario``). En un acta impresa de corrido las dos dicen lo
    mismo y se queda la capa; en un formulario relleno a máquina gana la
    rehecha, que pone cada dato junto a su rótulo.
    """
    if not formulario.strip():
        return capa
    if cuanto_dice(graduado(formulario)) > cuanto_dice(graduado(capa)):
        return formulario
    return capa


def leer_acta_de_grado(paginas: Sequence[str]) -> ActaDeConsejo:
    """El acta de un graduado -- número, fecha, nombre, título y cédula --, o la
    ceremonia con su fecha si en esas hojas no hay ningún acta."""
    hoja = next(
        (
            (indice, texto)
            for indice, texto in enumerate(paginas, 1)
            if clase_de_hoja(texto) == GRADUADO
        ),
        None,
    )
    if hoja is None:
        encabezado = encabezado_de_la_ceremonia(paginas)
        # La carta o la constancia de una persona: de quién es y su cédula, que
        # su fila del FUID lleva (2026-11-27).
        documento = (
            documento_de_una_persona(paginas[0] or "")
            if paginas and str(encabezado or "").startswith(_ENCABEZADOS_DE_DOCUMENTO)
            else None
        )
        return ActaDeConsejo(
            rotulo=ROTULO_DE_CEREMONIA,
            nombre=documento.nombre if documento else None,
            cedula=documento.cedula if documento else None,
            # La lista, con la de su título: la de un periodo es su año
            # (2026-11-27); un listado de nombres no tiene otra.
            # El acta de la promoción, con el día de su graduación: «COPIA DE ACTA
            # DE GRADO - GRADUACION 25-01-1974 - N. N.» (UPD3859700 pág. 113).
            fecha=(
                fecha_de_la_lista(encabezado)
                if es_encabezado_de_lista(encabezado)
                else _fecha_de_la_graduacion(encabezado) or _fecha_de_la_ceremonia(paginas)
            ),
            # Lo que dice ser la hoja: la resolución de los grados o la
            # ceremonia con sus actas (2026-11-12). La hoja de la ceremonia no
            # tiene sesión; el campo lo lleva.
            sesion=encabezado,
        )
    pagina, texto = hoja
    acta = completar_acta(ActaDeConsejo(rotulo=ROTULO, pagina=pagina), texto)
    if acta.titulo is None:
        # El acta manuscrita de dos hojas dice el título en la segunda: «le fue
        # conferido … el Grado de Doctor en Medicina y Cirugía» (UPD3859701
        # hojas 19-20, 2026-12-09). Sólo sus hojas, hasta la que abre otra acta.
        siguen: list[str] = []
        for otra in paginas[pagina:]:
            if clase_de_hoja(otra) == GRADUADO:
                break
            siguen.append(otra or "")
        if siguen and (titulo := titulo_que_confiere("\n".join([texto, *siguen]))):
            acta = replace(acta, titulo=titulo, dudas=dudas_de(acta.nombre, titulo))
    return acta


#: Lo que abre el encabezado de un documento del libro que no es un acta ni una
#: hoja de la ceremonia, y que por eso lleva su fila en el FUID (2026-11-27).
_ENCABEZADOS_DE_LISTA = ("LISTA DE ", "PROMOCION ", "EGRESADOS ", "RELACION DE ")
_ENCABEZADOS_DE_DOCUMENTO = (AUTORIZACION, PAZ_Y_SALVO, RECIBO_DEL_ACTA, CONSTANCIA_DE_ESTUDIOS)
#: La constancia de calificaciones que no es de ningún graduado del libro:
#: «CALIFICACIONES - NOMBRE», una fila de calificaciones.
ROTULO_DE_CALIFICACIONES = "CALIFICACIONES"


def es_encabezado_de_lista(encabezado: object) -> bool:
    """Si el encabezado de una hoja de la ceremonia es el de una lista de alumnos o de la promoción."""
    return str(encabezado or "").startswith(_ENCABEZADOS_DE_LISTA)


def es_encabezado_con_fila(encabezado: object) -> bool:
    """Si la hoja que no es un acta es un documento con su fila: una lista, una carta, una constancia.

    La portada y la hoja que sólo lista a los graduandos de la ceremonia siguen
    sin fila (2026-11-12); la resolución de los grados, con la suya.
    """
    texto = str(encabezado or "")
    return es_encabezado_de_lista(texto) or texto.startswith(_ENCABEZADOS_DE_DOCUMENTO)


def _fecha_de_la_graduacion(encabezado: object) -> date | None:
    """El día de la graduación que dice la cabeza del acta de la promoción: «… - GRADUACION 25-01-1974 - …»."""
    hallada = re.search(r"\bGRADUACION (\d{2})-(\d{2})-(\d{4})\b", str(encabezado or ""))
    if hallada is None:
        return None
    try:
        return date(int(hallada.group(3)), int(hallada.group(2)), int(hallada.group(1)))
    except ValueError:
        return None


def fecha_de_la_lista(encabezado: object) -> date | None:
    """La fecha de una lista por su título: el día de la promoción, o el 1 de enero de su año."""
    texto = str(encabezado or "")
    if completa := re.search(r"\b(\d{2})-(\d{2})-(\d{4})\b", texto):
        try:
            return date(int(completa.group(3)), int(completa.group(2)), int(completa.group(1)))
        except ValueError:
            return None
    if mes := re.search(r"\b(\d{2})-(\d{4})\b", texto):
        return date(int(mes.group(2)), int(mes.group(1)), 1) if 1 <= int(mes.group(1)) <= 12 else None
    if anio := re.search(r"\b((?:19|20)\d\d)\b", texto):
        return date(int(anio.group(1)), 1, 1)
    return None


def fechas_extremas_de_la_lista(encabezado: object, fecha: date | None) -> tuple[date | None, date | None]:
    """Las fechas extremas de una lista: la de su promoción en las dos; de un mes o de un año, su primer y su último día.

    Lo dijo el operador para la lista de la promoción (2026-11-27): «la
    promoción completa en las dos; si solo hay periodo o año, 01/01 y 31/12 de
    ese año».
    """
    texto = str(encabezado or "")
    if fecha is None:
        return None, None
    if re.search(r"\b\d{2}-\d{2}-\d{4}\b", texto):
        return fecha, fecha
    if re.search(r"\b\d{2}-\d{4}\b", texto):
        siguiente = date(fecha.year + (fecha.month == 12), fecha.month % 12 + 1, 1)
        return fecha.replace(day=1), date.fromordinal(siguiente.toordinal() - 1)
    return date(fecha.year, 1, 1), date(fecha.year, 12, 31)


def _encabezado_de_lo_cosido(paginas: Sequence[str]) -> str | None:
    """El encabezado de un tramo que abre una lista, una carta o una constancia de calificaciones (2026-11-27)."""
    if not paginas:
        return None
    primera = tipo_de_hoja(paginas[0] or "")
    if primera == LISTA:
        titulos = [titulo_de_la_lista(texto or "") for texto in paginas if tipo_de_hoja(texto or "") == LISTA]
        titulo = titulo_de_las_hojas(titulos) or LISTA_DE_ALUMNOS
        # El documento de varios alumnos lleva al primero (el operador,
        # 2026-12-02): «LISTA DE ALUMNOS - NOMBRE DEL PRIMERO». El primero es
        # el número 1 de la lista aunque su apellido no sea de los conocidos: con
        # ``es_nombre_de_persona`` se saltaba al segundo (UPD3859700 pág. 113).
        primero = next(
            (
                limpio
                for texto in paginas
                for g in graduados_de_la_lista(texto or "")
                if (limpio := sin_la_nota_en_letras(g.nombre)) and es_alumno_de_la_lista(limpio)
            ),
            None,
        )
        return f"{titulo} - {primero}" if primero else titulo
    if primera == CALIFICACIONES_DEL_ALUMNO:
        calificaciones = calificaciones_del_alumno(paginas)
        nombre = calificaciones.nombre if calificaciones else None
        return " - ".join([ROTULO_DE_CALIFICACIONES, *([nombre] if nombre else [])])
    if primera == DOCUMENTO and (documento := documento_de_una_persona(paginas[0] or "")) is not None:
        return " - ".join([documento.clase, *([documento.nombre] if documento.nombre else [])])
    return None


#: «RESOLUCIÓN No. 01633», en la cabeza de la hoja; y «Resolución No. 052 Bis
#: de 1.97», con su BIS (2026-11-28).
_RESOLUCION_DE_GRADOS = re.compile(r"RESOLUCI[O0]N\s+N\W?[O0]?\W{0,3}\s*([0-9OIl]{3,6})\b(?P<bis>\s*BIS\b)?")
#: La hoja que sigue de una resolución repite su membrete sin el número:
#: «Resolución No. / de 1.97» (1960-1965 págs. 2-4, 2026-11-28).
_MEMBRETE_DE_LA_RESOLUCION = re.compile(r"RESOLUCI[O0]N\s+N\W?[O0]?\W{0,3}\s*DE\s+1\W?9\W{0,3}\d?\b")
#: El número a máquina que la capa pone detrás del «de 1.9» impreso del
#: formulario: «Resolución No. de 1.9 0 289» es la 0289 (1980-1984 TOMO I
#: pág. 31, 2026-11-27).
_RESOLUCION_DEL_FORMULARIO = re.compile(r"RESOLUCI[O0]N\s+N\W?[O0]?\W{0,3}\s*DE\s+1\W?9\W{0,3}\s*(\d{1,2}\s?\d{3})\b")
#: «Resolución No. de 1.9 Hoja 2»: la segunda hoja de la resolución, con el
#: membrete repetido.
#: Y «PAGINA 2 RESOLUCIÓN No.» (UPD3859822 pág. 3), «Hoja No. ?» con la cifra
#: ilegible (UPD3859826 pág. 2): la segunda hoja de las de rectoría de 2005
#: (Secretaría 3292, 2026-11-29).
_HOJA_DE_LA_RESOLUCION = re.compile(r"\b(?:HOJA|PAGINA)\W{0,3}(?:N\W{0,3}[O0]?\W{0,3})?(?:[2-9]\b|[?!])")
#: Las cifras que la capa separa: «RESOLUCION No. 0 5 5 3 de 2005», «RESOLUCIÓN
#: No. 019 6 9». Sólo se pegan las cifras sueltas, de una en una: «Resolución
#: No. 1385 23. ORTIZ…» es la 1385 con el renglón 23 de su lista detrás
#: (Secretaría 3292, 2026-11-29).
_RESOLUCION_ESPACIADA = re.compile(r"RESOLUCI[O0]N\s+N\W?[O0]?\W{0,3}\s*(\d{1,5}(?:\s\d(?![\d.)\-]))+)(?!\d)")
#: El número del formulario de rectoría detrás de su «de»: «Resolución No. de
#: 1749», «Resolución No. de 1388». Si es un año -- «Resolución No. de 2005» --
#: no es el número (Secretaría 3292, 2026-11-29).
_RESOLUCION_TRAS_EL_DE = re.compile(r"RESOLUCI[O0]N\s+N\W?[O0]?\W{0,3}\s*DE\s+(\d{3,5})\b")
#: El número a máquina que la capa pone delante del rótulo impreso: «0590
#: RESOLUCIÓN No.», «1897 de Resolución No.», «1383'ie Resolución No.»,
#: «02669 Resolución No. Hoja 2» (Secretaría 3292, 2026-11-29). Sólo en la
#: cabeza, y nunca el año de la fundación ni el de la fecha: «Fundada en 1627
#: Resolución», «De 2005 Resolución No. 0548». Con forma de año sí puede ser el
#: número: «Fundada en 1827 1925 RESOLUCIÓN No.» es la 1925 de 2005.
_NUMERO_ANTES_DE_LA_RESOLUCION = re.compile(
    r"(?<![\d.,:/\-])(?<!EN )(?<!DE )(?<!DEL )(\d{3,5})(?!\d)(?![.,]\d)\W{0,4}(?:[A-Z]{1,3}\W{1,3})?RESOLUCI[O0]N\b"
)
#: Cuánto de la hoja es su cabeza: el membrete y el rótulo de la resolución.
LETRAS_DE_LA_CABEZA_DE_LA_RESOLUCION = 300


def _es_un_anio(numero: str) -> bool:
    return bool(re.fullmatch(r"(?:19|20)\d\d", numero))


def numero_de_la_resolucion(texto: str) -> str | None:
    """El número de la resolución que nombra la cabeza de la hoja: «0289», «912»; ``None`` si no lo dice.

    Primero el que va detrás del rótulo, también con las cifras separadas o
    tras el «de» del formulario; si no, el que la capa puso delante del rótulo
    en la cabeza de la hoja (las de rectoría de 2005, Secretaría 3292).
    """
    cabeza = _plano(" ".join((texto or "").split())[:1200])
    # Del mismo rótulo, la lectura más larga: «RESOLUCIÓN No. 019 6 9» es la
    # 01969 y no la 019.
    candidatas: list[tuple[int, int, str]] = []
    for patron in (_RESOLUCION_DE_GRADOS, _RESOLUCION_DEL_FORMULARIO, _RESOLUCION_ESPACIADA, _RESOLUCION_TRAS_EL_DE):
        for hallada in patron.finditer(cabeza):
            numero = re.sub(r"\s", "", hallada.group(1)).replace("O", "0").replace("I", "1").replace("l", "1")
            if not 3 <= len(numero) <= 6 or (patron is _RESOLUCION_TRAS_EL_DE and _es_un_anio(numero)):
                continue
            bis = "bis" in hallada.re.groupindex and hallada.group("bis")
            candidatas.append((hallada.start(), -len(numero), f"{numero} BIS" if bis else numero))
            break
    if candidatas:
        return min(candidatas)[2]
    delante = _NUMERO_ANTES_DE_LA_RESOLUCION.search(cabeza[:LETRAS_DE_LA_CABEZA_DE_LA_RESOLUCION])
    return delante.group(1) if delante else None


#: El rótulo de una resolución arriba de la hoja: «Resolución No.», «RESOLUCION
#: No. 0590», «Hoja 2 Res. 017 1332». No «Resolución de Conflictos», la
#: especialización del separador de Derecho, ni el membrete de Derecho que
#: recuerda la fundación: «Resolución No. 12 de oct. 6 de 1827».
_ROTULO_DE_LA_RESOLUCION = re.compile(r"\bRESOLUCI[O0]N\b(?!\s+DE\s+(?:CONFLICTOS|DECANATURA)\b)|\bHOJA\W{0,3}\d\W{0,3}RES\b")
#: Lo que sólo trae una resolución, nunca un acta: su considerando, su
#: articulado, su «Hoja 2».
_CUERPO_DE_LA_RESOLUCION = re.compile(
    r"\bRESUELVE\b|\bCONSIDERANDO\b|\bARTICULO\b|\bEN\s+USO\s+D\w\s+(?:SUS|LAS)\s+FACULTADES\b|\bHOJA\W{0,3}(?:N\W{0,3}[O0]?\W{0,3})?\d"
)
#: Quien dicta la resolución, en su cabeza: «EL RECTOR DE LA UNIVERSIDAD DE
#: CARTAGENA en uso de sus facultades legales», «LA DECANA DE LA FACULTAD … en
#: uso de sus facultades».
_QUIEN_LA_DICTA = re.compile(r"\b(?:EL\s+RECTOR|LA\s+DECANA|EL\s+DECANO)\s+DE\b.{0,160}?\bEN\s+USO\s+D\w\s+(?:SUS|LAS)\s+FACULTADES\b")
#: Lo que abre una resolución, en su primera hoja: quien la dicta y su
#: considerando. La segunda hoja no lo repite.
_ABRE_LA_RESOLUCION = re.compile(
    r"\bEL\s+RECTOR\s+DE\s+LA\b|\bEN\s+USO\s+D\w\s+(?:SUS|LAS)\s+FACULTADES\b|\bCONSIDERANDO\b|\bPOR\s+(?:MEDIO\s+DE\s+)?LA\s+CUAL\b"
)


def es_hoja_de_resolucion(texto: str) -> bool:
    """Si la hoja es de una resolución: su rótulo en la cabeza y algo que sólo trae una resolución.

    Las de rectoría de 2005 que autorizan cada ceremonia (Secretaría 3292,
    2026-11-29): «Hoja 2 Res. 017 1332 … Dado en la ciudad de Cartagena … la
    ceremonia de graduación … el juramento» tenía tres marcas del cuerpo de un
    acta y salía como el acta de un graduado sin nombre.
    """
    plano = _plano(" ".join((texto or "").split()))
    cabeza = plano[:LETRAS_DE_LA_CABEZA_DE_LA_RESOLUCION]
    rotulo = next(
        (
            hallado
            for hallado in _ROTULO_DE_LA_RESOLUCION.finditer(cabeza)
            if not re.search(r"\b1\W?827\b", cabeza[hallado.end() : hallado.end() + 40])
        ),
        None,
    )
    if rotulo is not None:
        return bool(_CUERPO_DE_LA_RESOLUCION.search(plano))
    # Sin el rótulo legible, quien la dicta en uso de sus facultades y su
    # considerando o su RESUELVE: «EL RECTOR DE^LAUnVvÉRsÍdAD DE CARTAGENA en
    # uso de sus facultades…» (UPD3859825 pág. 20, 2026-11-29). Un acta no
    # dice «en uso de sus facultades».
    return bool(_QUIEN_LA_DICTA.search(cabeza) and re.search(r"\bRESUELVE\b|\bCONSIDERANDO\b", plano))


def _sigue_la_resolucion(texto: str, anterior: _TramoDelLibro) -> bool:
    """Si la hoja de la ceremonia es la siguiente de la resolución de delante: su mismo número o «Hoja 2».

    Cada hoja repite el membrete «Resolución No. … de 1.97…»: las tres de la
    resolución de 1972 que abre «ACTAS DE GRADO 1960-1965», y la «Hoja 2» de la
    0289 (1980-1984 TOMO I pág. 32), son una resolución y no tres (2026-11-27).

    Y la hoja de una resolución que no la abre -- sin «EL RECTOR DE LA…», sin
    considerando -- sigue a la de delante si no dice otro número: «'0553
    RESOLUCION No. de 2005 / 29. KAREN…», «Resolución 3 31 de Advertir a los
    graduandos…» (Secretaría 3292, 2026-11-29). La resolución de delante puede
    no tener número legible (``titulo`` vacío): «-055Ü ae " Resolución No.» y su
    «Hoja No. 2».
    """
    if anterior.clase != CEREMONIA or anterior.titulo is None:
        return False
    cabeza = _plano(" ".join((texto or "").split())[:400])
    numero = numero_de_la_resolucion(texto)
    # O el membrete sin número: «Resolución No. de 1.97» en las hojas 2 a 4 de
    # la 052 Bis de 1972, que la IA lee enteras (2026-11-28).
    if numero == anterior.titulo or (
        numero is None and bool(_HOJA_DE_LA_RESOLUCION.search(cabeza) or _MEMBRETE_DE_LA_RESOLUCION.search(cabeza))
    ):
        return True
    if not es_hoja_de_resolucion(texto) or _ABRE_LA_RESOLUCION.search(_plano(texto or "")):
        return False
    return numero is None or anterior.titulo == ""


def _abre_otra_resolucion(texto: str, anterior: _TramoDelLibro) -> bool:
    """Si la hoja abre una resolución distinta de la de delante: sin folios medidos, cada resolución sigue siendo la suya."""
    if not es_hoja_de_resolucion(texto) or not _ABRE_LA_RESOLUCION.search(_plano(texto or "")):
        return False
    numero = numero_de_la_resolucion(texto)
    return anterior.titulo is None or numero is None or numero != anterior.titulo


def _numero_del_tramo(texto: str) -> str | None:
    """Lo que guarda el tramo de la ceremonia: el número de su resolución, ``""`` si es una sin número legible, o ``None``."""
    numero = numero_de_la_resolucion(texto)
    if numero is not None:
        return numero
    return "" if es_hoja_de_resolucion(texto) else None


#: «"Por medio de la cual se autorizan grados secretariales"».
_EPIGRAFE = re.compile(r"POR\s+MEDIO\s+DE\s+LA\s+CUAL\s+[A-Z ,]{5,120}?(?=\W{0,3}\s*(?:EL\s+RECTOR|CONSIDERANDO|$))")
#: «Actas de Grado No. 05418726 a 05418731».
_ACTAS_DE_LA_CEREMONIA = re.compile(r"ACTAS\s+DE\s+GRADO\s+N\W?[O0]?\W{0,3}\s*(\d{4,10})\s+A\s+(\d{4,10})")
ROTULO_DE_RESOLUCION = "RESOLUCION"


def encabezado_de_la_ceremonia(paginas: Sequence[str]) -> str | None:
    """Lo que dice ser la hoja que no es el acta de un graduado: la resolución o la ceremonia con sus actas.

    Lo pidió el operador el 2026-11-12 sobre Odontología: la «RESOLUCIÓN No.
    01633, por medio de la cual se autorizan grados secretariales», con su
    lista de cédulas y nombres, salía «CEREMONIA DE GRADO» como la hoja de la
    ceremonia. Ahora es «RESOLUCION 01633 - POR MEDIO DE LA CUAL SE AUTORIZAN
    GRADOS SECRETARIALES»; y la ceremonia, «CEREMONIA DE GRADO - ACTAS 05418726
    A 05418731». Desde el 2026-11-27, también lo cosido entre las actas: la
    lista con su título («LISTA DE ALUMNOS IX SEMESTRE DE ODONTOLOGIA - 1
    PERIODO 1984», «PROMOCION 17-12-1999»), la carta o la constancia de una
    persona («AUTORIZACION PARA RECIBIR EL DIPLOMA - NOMBRE») y la constancia de
    calificaciones de un alumno («CALIFICACIONES - NOMBRE»). ``None`` si no dice
    nada de eso: la portada, la hoja que sólo lista a los graduandos.
    """

    # La resolución de varias hojas lleva el número en la primera y el
    # RESUELVE en la última: «Resolución No. 052 Bis de 1.97[2]» y, tres hojas
    # después, «RESUELVE: Art. 1o. Confírmase…» (1960-1965 págs. 1-4, 2026-11-28).
    resuelve_en_el_tramo = any("RESUELVE" in _plano(texto or "") for texto in paginas)
    for texto in paginas:
        cabeza = _plano(" ".join((texto or "").split())[:1200])
        # La primera que nombra la cabeza: «Resolución No. de 1.9 0 289 … mediante
        # Resolución No. 014 del 21 de febrero» es la 0289.
        numero = numero_de_la_resolucion(texto or "")
        # O la hoja que es de una resolución por su rótulo y su cuerpo, aunque
        # su RESUELVE no se lea (las de rectoría de 2005, Secretaría 3292).
        if numero and (resuelve_en_el_tramo or es_hoja_de_resolucion(texto or "")):
            return " - ".join([f"{ROTULO_DE_RESOLUCION} {numero}", *_lo_que_resuelve_la_resolucion(paginas, cabeza)])
        if actas := _ACTAS_DE_LA_CEREMONIA.search(cabeza):
            return f"{ROTULO_DE_CEREMONIA} - ACTAS {actas.group(1)} A {actas.group(2)}"
    if any(es_hoja_de_resolucion(texto or "") for texto in paginas):
        # La resolución cuyo número no se deja leer -- «^ \J 'Ü Ü ^Í.
        # Resolución No. de», «-055Ü ae " Resolución No.» -- sigue siendo una
        # resolución, nunca «CEREMONIA DE GRADO»: lo que resuelve y, al
        # nombrarla, sus páginas (Secretaría 3292, 2026-11-29).
        cabeza = _plano(" ".join((paginas[0] or "").split())[:1200])
        return " - ".join([ROTULO_DE_RESOLUCION, *_lo_que_resuelve_la_resolucion(paginas, cabeza)])
    if separador := next((cabeza for texto in paginas if (cabeza := cabeza_del_separador(texto or ""))), None):
        # El separador de cada facultad en el libro de la ceremonia: «PORTADA -
        # FACULTAD DE DERECHO Y CIENCIAS POLITICAS»; el de la ceremonia, la
        # portada del libro (Secretaría 3292, 2026-11-29). Sin fila.
        return PORTADA_DEL_LIBRO if separador.startswith("ACTAS") else f"{PORTADA_DEL_LIBRO} - {separador}"
    # Lo que el libro trae cosido entre las actas: la lista, la carta, la
    # constancia de calificaciones (Odontología 3194-3198, 2026-11-27).
    cosido = _encabezado_de_lo_cosido(paginas)
    if cosido is None and any(_es_portada_del_libro(texto or "") for texto in paginas):
        # La portada «ACTAS UNIVERSIDAD DE CARTAGENA» de cada ceremonia: su PDF
        # se llama «PORTADA - <libro> - PAGINAS a-b», nunca «CEREMONIA DE GRADO»
        # sola (2026-11-28). Sigue sin fila en el FUID.
        return PORTADA_DEL_LIBRO
    return cosido


def _lo_que_resuelve_la_resolucion(paginas: Sequence[str], cabeza: str) -> list[str]:
    """Lo que resuelve la resolución, o su epígrafe si el RESUELVE no se lee; vacío si no dice ninguno.

    El asunto de una resolución de la Universidad es la resolución más lo que
    resuelve (el operador, 2026-11-03 en la caja 3303 y 2026-11-12 para todas
    sus habilidades).
    """
    from .title import lo_que_resuelve

    resuelve = lo_que_resuelve(paginas)
    epigrafe = _EPIGRAFE.search(cabeza)
    for resumen in (_plano(resuelve) if resuelve else None, epigrafe.group(0).strip(" ,") if epigrafe else None):
        if resumen and (legible := _resumen_legible(resumen)):
            return [legible]
    return []


#: Cuántas palabras legibles seguidas hacen falta para nombrar el PDF con lo
#: que resuelve: «TI F. J / ABNLDE 2005,A A . ^ CARTAGENA…» no las trae
#: (Secretaría 3292, UPD3859821 pág. 170; 2026-11-29).
PALABRAS_LEGIBLES_DEL_RESUMEN = 3
#: Una palabra que se deja leer: con sus vocales, una cifra, una hora, una
#: sigla con sus puntos o la letra que es palabra; con su coma o su paréntesis.
_PALABRA_LEGIBLE = re.compile(r"^\(?(?:[A-Z]*[AEIOU][A-Z]*|[YAOE]|\d{1,4}(?:[:.]\d{2})?|(?:[A-Z]\.){1,3}|NO\.)\)?[.,:;\-]{0,3}$")
_ENLACES_DEL_RESUMEN = frozenset({"DE", "DEL", "LA", "LAS", "EL", "LOS", "Y", "A", "EN", "POR", "PARA", "CON", "AL", "E", "O"})


def _resumen_legible(resumen: str) -> str | None:
    """Lo que resuelve hasta donde el OCR lo dejó leer; ``None`` si no se deja leer.

    Verídico: el tramo legible del principio, sin las palabras rotas de delante
    -- «I^^LP.L: AUTORIZAR LA CEREMONIA…» --, cortado en la primera rota --
    «… (POSTUMO), POR H^ER CUMPLIDO» se queda en «(POSTUMO)» --. Nunca se
    quita una palabra del medio ni se completa nada.
    """
    palabras = resumen.split()

    def legible(palabra: str) -> bool:
        limpia = palabra.strip("(),.:;-")
        return bool(_PALABRA_LEGIBLE.match(palabra)) and bool(limpia) and (len(limpia) > 1 or limpia in "YAOE" or limpia.isdigit())

    inicio = next((i for i, palabra in enumerate(palabras) if legible(palabra)), len(palabras))
    tramo: list[str] = []
    for palabra in palabras[inicio:]:
        if not legible(palabra):
            break
        tramo.append(palabra)
    while tramo and tramo[-1].strip(",.;:").upper() in _ENLACES_DEL_RESUMEN:
        tramo.pop()
    if len(tramo) < PALABRAS_LEGIBLES_DEL_RESUMEN:
        return None
    return " ".join(tramo).strip(" ,.;:")


#: El separador de cada facultad en el libro de una ceremonia de 2005: «FACULTAD
#: DE DERECHO Y CIENCIAS POLITICAS • ABOGADO • ESPECIALISTA EN …», «POSTGRADO
#: CIENCIAS ECONOMICAS • …», «PROGRAMAS DE EDUCACION SUPERIOR A DISTANCIA . …»;
#: y la portada de la ceremonia con sus programas, «ACTAS DE GRADO • FECHA: 28
#: DE SEPTIEMBRE DE 2005 ECONOMISTA …» (Secretaría 3292, 2026-11-29). Iban
#: pegados al acta del graduado de delante, en su PDF.
_CABEZA_DEL_SEPARADOR = re.compile(
    r"^\W*(?:[A-Z0-9]{1,4}\W+){0,2}?(?P<cabeza>(?:FACULTAD\s+DE|PROGRAMAS?\s+DE|POST?\s?GRADOS?|ACTAS\s+DE\s+GRADO)\b[^.;:*]{0,90})"
)
#: Lo que nunca trae un separador: una carta, una constancia, una resolución.
_NO_ES_SEPARADOR = re.compile(
    r"\bSENOR|\bATENTAMENTE\b|\bCORDIAL|\bCERTIFICA|\bHACE\W{0,3}CONSTAR|\bRESOLUCI[O0]N\s+N|\bCONSIDERANDO\b|\bNOMBRES?\b|\bCODIGO\b"
)
#: Un separador es una hoja casi vacía: su cabeza y la lista de sus programas.
LETRAS_DEL_SEPARADOR = 600


def cabeza_del_separador(texto: str) -> str | None:
    """La cabeza del separador de una facultad o de la portada de la ceremonia; ``None`` si la hoja no es uno.

    «FACULTAD DE DERECHO Y CIENCIAS POLITICAS», «POSTGRADO CIENCIAS
    ECONOMICAS», «ACTAS DE GRADO»: hasta la viñeta o el punto que abre la lista
    de sus programas.
    """
    plano = _plano(re.sub(r"[•·●▪]", " . ", texto or ""))
    if sum(1 for letra in plano if letra.isalpha()) > LETRAS_DEL_SEPARADOR:
        return None
    if _CUERPO.search(plano) or _NO_ES_SEPARADOR.search(plano) or es_hoja_de_resolucion(texto):
        return None
    hallada = _CABEZA_DEL_SEPARADOR.match(plano)
    if hallada is None:
        return None
    cabeza = " ".join(re.sub(r"[^A-Z ]", " ", hallada.group("cabeza")).split())
    return cabeza if len(cabeza.split()) >= 2 else None


#: El día de la ceremonia que autoriza la resolución: «Autorizar la ceremonia de
#: graduación … el día viernes 15 de abril de 2005 a las 9:00 a.m.», «el día 22
#: de julio del año 2005». No la fecha en que se firmó, «Dada en Cartagena a los
#: 01 días del mes de abril», ni la de la que cita, «resolución No. 001 del día
#: 01 de abril» (Secretaría 3292, 2026-11-29).
_DIA_DE_LA_CEREMONIA = re.compile(
    r"\bEL\s+DIA\s+(?:(?:LUNES|MARTES|MIERCOLES|JUEVES|VIERNES|SABADO|DOMINGO)\s+)?(\d{1,2})\s+DE\s+([A-Z]{4,10})\b"
    r"(?:\s+DE(?:L)?(?:\s+ANO)?\s+((?:19|20)\d\d))?"
)


def dia_de_la_ceremonia(texto: str, anio: int | None = None) -> date | None:
    """El día de la ceremonia que autoriza una resolución, de lo que resuelve; ``None`` si no lo dice.

    Sin año legible -- «el día viernes 15 de abril D S A…» --, el de la propia
    resolución (``anio``). Lo que resuelve va primero: el considerando puede
    citar otro día.
    """
    plano = _plano(texto or "")
    resuelve = plano.find("RESUELVE")
    for trozo in ([plano[resuelve:]] if resuelve >= 0 else []) + [plano]:
        for hallado in _DIA_DE_LA_CEREMONIA.finditer(trozo):
            mes = _mes(hallado.group(2))
            del_anio = int(hallado.group(3)) if hallado.group(3) else anio
            if mes is None or del_anio is None:
                continue
            try:
                return date(del_anio, mes, int(hallado.group(1)))
            except ValueError:
                continue
    return None


#: El encabezado de la hoja que es la portada de una ceremonia.
PORTADA_DEL_LIBRO = "PORTADA"


def _es_portada_del_libro(texto: str) -> bool:
    """Si la hoja es la portada «ACTAS» de una ceremonia, también con la basura que la capa lee del escudo."""
    if es_portada(texto):
        return True
    plano = _plano(texto)
    if _es_rotulo_del_lomo(plano):
        return True
    return bool(re.search(r"(?m)^\W*ACTAS\W*$", _sin_tildes(texto or "").upper())) and not _CUERPO.search(plano)


#: El rótulo del lomo que abre el libro escaneado: lo que guarda y sus años,
#: «Supletorios 1927 Al 1946 5/2/1927 - 20/2/1946 F.118» (UPD3859689 hoja 1,
#: 2026-12-03). Su PDF salía «<libro> - PAGINAS 1-1»: es su portada.
_LOS_ANIOS_DEL_LOMO = re.compile(r"\b(1[89]\d\d|20\d\d)\s*(?:AL?|-|–|Y|HASTA)\s*(1[89]\d\d|20\d\d)\b")


def _es_rotulo_del_lomo(plano: str) -> bool:
    """Si la hoja es el rótulo del lomo: pocas letras, un rango de años y ningún cuerpo de acta."""
    letras = sum(1 for letra in plano if letra.isalpha())
    rango = _LOS_ANIOS_DEL_LOMO.search(plano)
    return (
        letras <= LETRAS_DE_LA_PORTADA_DEL_LIBRO
        and rango is not None
        and int(rango.group(1)) < int(rango.group(2))
        and not _CUERPO.search(plano)
    )


def _fecha_de_la_ceremonia(paginas: Sequence[str]) -> date | None:
    for texto in paginas:
        fecha = fecha_de_grado(texto) or fecha_de_la_pagina(texto)
        if fecha is not None:
            return fecha
    return None


#: Una constancia de la secretaría que copia un acta antigua: «LA SUSCRITA
#: SECRETARIA ACADEMICA ... HACE CONSTAR: Que en el Libro de Actas de Grado ...
#: aparece el Acta Nº 55 bajo el folio 110 que a la letra dice: ...».
_CONSTANCIA = re.compile(r"HACEN?\W{0,4}CONSTAR|CONSTAR\W{0,4}HACEN?|\bSUSCRITAS?\b")
#: El libro del que copia: «en el Libro de Actas de Grado».
_LIBRO_DE_ACTAS = re.compile(r"\bLIBRO\s+DE\s+A\w{3,5}")
#: «el Acta Nº 55», «el Acta N2 18» (el º leído como 2), «ACTA NS 55».
_ACTA_CITADA = re.compile(
    r"\bACTA\W{0,2}(?:N\W{0,2}[º°OS29]?\W{0,2})?(?P<numero>\d{1,4})\b(?=\W{0,4}(?:BAJO|QUE|DEL?)\b)"
)
_EXPEDIDA = re.compile(r"EXPEDID[AO]")
#: Cómo nombra la constancia al graduado: «a la Señorita ESPERANZA VIANA SILVA».
_TRATAMIENTO = re.compile(r"\b(?:SENORITA|SENOR|SRITA|SRTA|ALUMN[AO])\b\W{0,2}")
#: Y cuándo nombra a varios: «a las ocho (8) señoritas de la promoción», «A: ANA ...».
_COLECTIVA = re.compile(r"\b(?:LAS|LOS)\s+(?:\w+\s+\(\d+\)\s+)?(?:SENORITAS|SENORES|ALUMNAS|ALUMNOS)\b|\bA\s*:\s+[A-Z]")
#: El cargo que sigue al nombre de quien firma o preside, que no es el graduado:
#: «la Srita. VILMA MERCADO V., Decana de la Facultad».
#: También el que va detrás con un «y»: «Srita. Didia Quintero B, y la
#: Secretaria Académica…» es la decana (UPD3859800 pág. 16).
_CARGO = re.compile(
    r"\W{0,4}(?:[A-Z]\W{1,3})?(?:Y\s+(?:LA|EL)\s+)?(?:DECAN|DIRECT|SECRETARI|PROFESOR|PRESID|RECTOR)"
)
_ENLACES_DEL_NOMBRE = {"DE", "DEL", "LA", "LAS", "LOS", "Y"}
#: Lo que nunca es parte de un nombre aunque vaya en mayúsculas detrás: también
#: «… y otras», «… (hoy Sra. de Vela)», «… quienes cumplieron» (UPD3859800), y
#: «… José Miguel Méndez Méndez Presidió el Consejo…» sin el punto, que la IA
#: lee también «Precedio» (UPD3860000, 1946), y «… Lázan Valdelamar Del Consejo
#: fué integrado…» (UPD3859999, 1935).
_NO_ES_NOMBRE = {
    "ESTE", "QUIEN", "CON", "PARA", "POR", "EL", "SE", "QUE", "OTRAS", "OTROS", "HOY", "QUIENES",
    "PRESIDIO", "PRECEDIO", "CONSEJO", "FUE",
    # «JOSE PEREZ ROA Representante de…», «… y estuvieron presentes» (UPD3859700, 2026-12-02).
    "REPRESENTANTE", "ESTUVIERON", "PRESENTES", "CALIFICACION",
    # La fórmula del juramento detrás del apellido: «al Dr. Blanco y declaró
    # posesionado», «prometió cumplir bien», «le dio posesión» (UPD3859675,
    # que salía «BLANCO Y DECLARO», «CABALLERO CUMPLIR BIEN», 2026-12-07).
    "DECLARO", "DECLARADO", "CUMPLIR", "FIELMENTE", "PROMETIO", "DIO", "JURAMENTO", "PRESENTARON",
    "RECIBIO", "TOMO", "POSESIONADO", "POSESION",
}
#: «Licenciada en Enfermería a: MARTHA PEÑALOZA DIAZ (hoy Sra. de Vela) y otras»:
#: la graduada a quien se expide la constancia, nombrada tras los dos puntos.
#: También sin ellos: «Licenciadas en Enfermería a ENYS GUTIERREZ DE MOYA c.c.…».
_A_DOS_PUNTOS = re.compile(r"\bA\s*:\s*|\bENFERMER(?:IA|A|O)S?\s+A\s+(?=[A-Z])")
#: Lo que sigue al nombre de la graduada de la constancia, y nunca al de quien
#: firma: «… y otras», «… (hoy Sra. de Vela)», «… c.c.#32'617.274».
_ES_LA_GRADUADA = re.compile(r"^\W{0,4}(?:\(|Y\s+OTR|C\W{0,2}C\W)")


@dataclass(frozen=True, slots=True)
class Constancia:
    """Lo que dice una constancia que copia un acta de grado."""

    numero: str | None
    nombre: str | None
    #: Cuándo se expidió: la fecha del documento, que es la que va en el FUID.
    expedida: date | None
    #: Cuándo fue el acta que copia.
    del_acta: date | None
    #: Si nombra a varios graduados en vez de a uno.
    colectiva: bool


#: Un cargo dentro de una palabra: el OCR pega «V., Decana» al apellido.
_CARGO_EN_PALABRA = re.compile(r"DECAN|DIRECT|SECRETAR|PROFESOR|PRESIDE|RECTOR")


#: Lo que va tras el apellido y no es del nombre: «Jr.».
_SUFIJOS_DEL_NOMBRE = frozenset({"JR", "JUNIOR"})


def _nombre_tras(texto: str) -> str | None:
    """El nombre que sigue a «Señorita», o ``None`` si es el de quien firma.

    «VILMA MERCADO V.DECANA» lleva el cargo pegado: es la decana, no la
    graduada. «DIDIA QUINTERO BUELVAS y la Secretaria» lo lleva aparte: el
    nombre acaba antes del «y».
    """
    palabras: list[str] = []
    tras_inicial = False
    for token in texto[:90].split():
        # «DIAZ,QUIEN finalizó»: la coma pegada acaba el nombre en su palabra
        # (UPD3859700 hoja 128, 2026-12-03).
        pegada = re.match(r"^([A-ZÑ]{2,})[,;:]+[A-ZÑ]", token)
        if pegada:
            token = pegada.group(1) + ","
        limpio = re.sub(r"[^A-Z]", "", token)
        # «… DE MOYA c.c.#32'617.274»: la cédula pegada acaba el nombre.
        if limpio in _NO_ES_NOMBRE or token.startswith("(") or re.search(r"\d", token) or limpio == "CC":
            break
        # «a las ocho (8) señoritas»: un nombre no empieza por un artículo.
        if not palabras and limpio in _ENLACES_DEL_NOMBRE - {"DE", "DEL"}:
            return None
        # «<NOMBRE> <APELLIDO> Jr.»: el «Jr.» cierra el nombre y no va en él, como
        # la inicial suelta del final (UPD3859702 pág. 206, 2026-12-03).
        if limpio in _SUFIJOS_DEL_NOMBRE and len(palabras) >= 2:
            break
        if _CARGO_EN_PALABRA.search(limpio):
            # «DIDIA QUINTERO BUELVAS y la Secretaria»: el «y» dice que ella
            # también firma (es la decana), y no se gradúa (UPD3859800 pág. 22).
            if not palabras or palabras[-1] not in _ENLACES_DEL_NOMBRE or "Y" in palabras[-2:]:
                return None
            break
        # Tras una inicial con punto el nombre sólo sigue si aún no tiene
        # apellido o si sigue un enlace: «Jorge H. Navarro Palacio» sigue,
        # «Miguel F. de la Espriella G. Presidió…» acaba en la G.
        # Sin contar los enlaces: «EMMA DEL C. VEGA BANDA» sigue tras la inicial
        # (el acta del Consejo Directivo de 1980, 2026-11-27).
        if (
            tras_inicial
            and len([p for p in palabras if p not in _ENLACES_DEL_NOMBRE]) >= 2
            and limpio not in _ENLACES_DEL_NOMBRE
        ):
            break
        tras_inicial = False
        if len(limpio) >= 2 or limpio in _ENLACES_DEL_NOMBRE:
            palabras.append(limpio)
        # La inicial con su punto, en medio, no acaba el nombre (los libros
        # manuscritos de 1924-1946).
        if re.fullmatch(r"[A-Z]\.", token) and palabras:
            tras_inicial = True
            continue
        # La raya suelta acaba el nombre si ya lo tiene; tras la primera palabra
        # es una mancha que el OCR leyó: «TOMAS —- RUIZ VEGA» (hoja 128).
        if (token == "-" and len(palabras) >= 2) or re.search(r"[.,;:]$", token):
            break
    while palabras and palabras[-1] in _ENLACES_DEL_NOMBRE:
        palabras.pop()
    return " ".join(palabras) if 2 <= len(palabras) <= 6 else None


def constancia(texto: str) -> Constancia | None:
    """Si la hoja es una constancia que copia un acta de grado: qué dice, o ``None``.

    Los libros de pregrado de 1981 a 1983 no traen actas sino constancias
    expedidas esos años de actas de 1961 a 1981. Su fecha es la de expedición
    -- la del documento, y la que cuadra con el libro --; la del acta copiada
    va en las observaciones.
    """
    plano = _plano(texto)
    inicio = _CONSTANCIA.search(plano)
    if inicio is None or not _LIBRO_DE_ACTAS.search(plano):
        return None
    cuerpo = plano[inicio.end() :]
    expedida = _EXPEDIDA.search(cuerpo)
    copia = cuerpo[: expedida.start()] if expedida else cuerpo
    numero = _ACTA_CITADA.search(copia)
    nombre = None
    senalada = None
    marcas = sorted([*_TRATAMIENTO.finditer(copia), *_A_DOS_PUNTOS.finditer(copia)], key=lambda m: m.start())
    for marca in marcas:
        candidato = _nombre_tras(copia[marca.end() :])
        if not candidato:
            continue
        # Lo que va justo detrás del nombre: «VILMA MERCADO V., Decana» es quien
        # preside, no quien se gradúa.
        detras = _detras_del_nombre(copia, marca.end(), candidato)
        if _CARGO.match(detras):
            continue
        if senalada is None and _ES_LA_GRADUADA.match(detras):
            senalada = candidato
        if nombre is None and marca.re is _TRATAMIENTO:
            nombre = candidato
    colectiva = bool(_COLECTIVA.search(copia))
    return Constancia(
        numero=numero.group("numero") if numero else None,
        # La que la constancia señala -- «a: MARTHA PEÑALOZA DIAZ y otras» -- es
        # a quien se expide, aunque el acta nombre a varias; si no señala a
        # nadie y nombra a varias, no se adivina.
        nombre=senalada or (None if colectiva else nombre),
        expedida=fecha_de_grado(cuerpo[expedida.start() :]) if expedida else None,
        del_acta=fecha_de_grado(copia),
        colectiva=colectiva,
    )


def _detras_del_nombre(copia: str, desde: int, nombre: str) -> str:
    """Lo que sigue al nombre en la copia, para ver si es un cargo o «y otras»."""
    ultima = nombre.split()[-1]
    posicion = copia.find(ultima, desde)
    fin = posicion + len(ultima) if posicion != -1 else desde + len(nombre)
    return copia[fin : fin + 30]


def _con_la_constancia(acta: ActaDeConsejo, hecha: Constancia) -> ActaDeConsejo:
    """El acta con lo que dice su constancia, y la nota de qué es."""
    nota = "la hoja es una constancia de la secretaría"
    if hecha.expedida:
        nota += f" expedida el {hecha.expedida.strftime('%d-%m-%Y')}"
    if hecha.numero or hecha.del_acta:
        nota += " que copia el acta"
        if hecha.numero:
            nota += f" Nº {hecha.numero}"
        if hecha.del_acta:
            nota += f" del {hecha.del_acta.strftime('%d-%m-%Y')}"
    if hecha.colectiva:
        nota += "; nombra a varios graduados: revise la página"
    return replace(
        acta,
        constancia=True,
        numero=acta.numero or hecha.numero,
        # El de la constancia manda sobre el que adivina el lector general: en
        # «la Decana, Srta. DIDIA QUINTERO BUELVAS y la Secretaria…» aquél
        # tomaba a la decana (UPD3859800). Si nombra a varias sin señalar a
        # ninguna, no hay nombre: mejor N/A que el de otra.
        nombre=hecha.nombre or (None if hecha.colectiva else acta.nombre),
        # La de expedición manda: es la fecha del documento que se inventaría.
        fecha=hecha.expedida or acta.fecha or hecha.del_acta,
        dudas=(*acta.dudas, nota) if nota not in acta.dudas else acta.dudas,
    )


_PREPARATORIO = re.compile(
    # «el tercer examen preparatorio», «el examen de tercer preparatorio al grado».
    r"\b(PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO|SEPTIMO|OCTAVO)O?\s+(?:EXAMEN\s+)?PREPARATORI"
)
#: El de arriba de la hoja: «(3er Preparatorio)», «4º Preparatorio», «(3ª preparatoria)».
#: Y en la frase, con «examen» por medio: «en el 1er examen preparatorio de
#: Grado» (UPD3859683, 2026-12-02).
#: El «1er» que el OCR lee «Ier» o «ler»: la I o la L delante de «er»
#: (UPD3859702 pág. 206, 2026-12-03).
_CIFRA_DEL_ORDINAL = r"(?:[1-8]|[IL](?=\s?ER\b))"
_PREPARATORIO_DE_ARRIBA = re.compile(rf"\b0?({_CIFRA_DEL_ORDINAL})\s*(?:ER|O|A)?\W{{0,2}}(?:EXAMEN\s+)?PREPARATORI")
#: En la frase, sólo con «examen»: un número suelto antes de «preparatorio» no.
_PREPARATORIO_EN_LA_FRASE = re.compile(rf"\b0?({_CIFRA_DEL_ORDINAL})\s*(?:ER|O|A)?\W{{0,2}}EXAMEN\s+PREPARATORI")
_ORDINALES = {
    "1": "PRIMER", "2": "SEGUNDO", "3": "TERCER", "4": "CUARTO", "5": "QUINTO", "6": "SEXTO",
    "7": "SEPTIMO", "8": "OCTAVO", "I": "PRIMER", "L": "PRIMER",
}  # fmt: skip
#: «le confirió el título de Doctor en Medicina y Cirugía», y en los años
#: cuarenta «el grado de Doctor en …», que la IA lee «Sr. en …» u «Opción en …».
_TITULO_ANTIGUO = re.compile(
    r"(?:TITULO|GRADO)\s+DE\s+(\w{2,8}\.?\s+EN\s+[A-Z ]{5,60}?)"
    r"(?:\s*[,.]|\s+(?:AL|A\s+LA)\s+SEN|\s+Y\s+LE\b)"
)


#: Los otros exámenes de los libros de Medicina: «examen supletorio», «examen de
#: habilitación», «de revalidación», «de revisión» (UPD3859689, «EXAMENES
#: SUPLETORIOS, REVISION, HABILITACION Y REVALIDACION», 2026-11-30).
#: Como los escribe la IA en la letra de 1926-1946: «supletorios», «supletivo»,
#: «suplitorio», «supletario», «Sufletorio», «Supletro»; «ha- bilitación»
#: (UPD3859689, 2026-12-03).
#: Y «Suplatorio», «examen. Suplatorio», «Examen de "Habilitación"»,
#: «Habiltación», «Rivalidación», «vali- dación»; y el examen de suficiencia
#: (UPD3859689 pág. 34, 1920).
#: Y el examen anual de cada curso: «con el fin de verificar los exámenes
#: anuales reglamentarios de los cursos…» (UPD3859682, «EXAMENES ANUALES Y
#: PREPARATORIOS DE GRADOS 1912-1926», 2026-12-07). No «el cuarto examen anual
#: del Grado del Alumno …»: ése es el preparatorio de un alumno (UPD3859683, hoja 92).
_OTRO_EXAMEN = re.compile(
    # «el ser Iexámen Supletorio»: el «1er» pegado al examen (UPD3859689 pág. 23, 1944).
    r"(?:\b|(?<=[1IL]))EXAMEN(?:ES)?\W{1,3}(ANUAL(?:ES)?\b(?!\W{1,3}DEL?\W{1,3}GRADO)|SU[PF]L(?:ETORI|ITORI|ATORI|ETARI|ETIV|ETR)\w{0,3}"
    r"|DE\W{1,3}(?:REVISION|ADMISION|HA\W{0,3}BIL\w{0,4}CION|(?:R[EI])?VALIDACION|SUFICIENCIA))\b"
)
#: El examen con su palabra mal leída, sólo tras «practicar el … de»: «el
#: exequen Supletorio», «el examen de la bilitación», «el elámen de
#: Habitación», «el Carácter de Habilitación», «el examen de Paralidación»,
#: «el Examen de Tevalidador» (UPD3859689, 2026-12-03).
_OTRO_EXAMEN_MAL_LEIDO = re.compile(
    # «justificar el número de "Habitación"» es «practicar el examen de habilitación» (pág. 178, 1945).
    r"\b(?:PRACTIC\w{1,2}|VERIFIC\w{1,2}|JUSTIFIC\w{1,2})\W{1,3}(?:EL|LA|LOS)\W{1,3}(?:\w{2,9}\W{1,3}){1,2}?"
    r"(?:DE\W{1,3}(?:LA\W{1,3})?)?"
    r"(?P<tipo>SU[PF]LET\w*|\w{0,2}BILI?TACI\w*|HABITACION|\w{1,3}VALIDA\w*|PARALIDACI\w*)"
)


def _el_otro_examen_mal_leido(hallado: re.Match[str]) -> str:
    """El nombre oficial del examen cuya palabra leyó mal el OCR: «HABITACION» es la habilitación."""
    tipo = hallado.group("tipo")
    if tipo.startswith("SU"):
        return "EXAMEN SUPLETORIO"
    if "BILI" in tipo or "BILT" in tipo or tipo == "HABITACION":
        return "EXAMEN DE HABILITACION"
    return "EXAMEN DE REVALIDACION"


#: Los aspirantes a ingresar a la Facultad de 1926-1932: el acta que no dice
#: cuál examen -- «la prueba oral … a los aspirantes», «las composiciones
#: propuestas … a los aspirantes a primer año» -- es de los exámenes de revisión
#: que nombra el libro, nunca un supletorio (UPD3859689 págs. 75 y 78, 1927).
_DE_LOS_ASPIRANTES = re.compile(r"\b(?:ASPIRANTES?|POSTULANTES)\b")
EXAMEN_DE_LOS_ASPIRANTES = "EXAMEN DE REVISION"
#: El examen anual de un curso: «verificar los exámenes anuales reglamentarios
#: de los cursos», y el de 1912 que no lo nombra, «el Jurado que ha de examinar
#: a los alumnos de tercer y cuarto año» (UPD3859682, 2026-12-07).
EXAMEN_ANUAL = "EXAMEN ANUAL"
_ALUMNOS_DE_UN_CURSO = re.compile(
    r"\bALUMNOS\s+DE\s+(?:(?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO)O?|[1-6]\W{0,2}(?:ER|O)?)\s+"
    r"(?:Y\s+(?:(?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO)O?|[1-6]\W{0,2}(?:ER|O)?)\s+)?AN[OI]\b"
)
#: Lo que imprime el formulario del examen final de grado de 1952-1961 -- «se
#: constituyó en el Paraninfo… el Consejo Examinador… con el fin de practicar el
#: examen final de Grado del Alumno… Presidente de Tesis… declarada abierta la
#: Sesión… los señores Jueces de Tesis» --. Cada una, una señal; el OCR de la
#: hoja rellena a mano rompe unas -- «Cfirtagenü», «Paríminfo» -- pero no todas.
_DEL_FORMULARIO_DEL_EXAMEN = tuple(
    re.compile(patron)
    for patron in (
        r"\bEXAMEN\s+FINAL\s+DE\b",
        r"\bPRESIDENTE\s+DE\s+TESIS\b",
        r"\bJUECES\s+DE\s+TESIS\b",
        r"\bDECLARADA\s+ABIERTA\b",
        r"\bPARANINFO\b",
        r"\bCONSEJO\s+EXAMINADOR\b",
    )
)
#: Cuántas señales del formulario hacen falta: tres de las seis.
SENALES_DEL_FORMULARIO = 3


def es_el_formulario_del_examen_de_grado(texto: str) -> bool:
    """Si la hoja es el formulario impreso del acta de examen final de grado, aunque el OCR rompa su apertura.

    UPD3859688 (2026-12-10): las hojas 58, 96 y 116 son actas como las demás,
    pero «En la ciudad de Cartagena» salió «Cfirtagenü» y se leyeron como hojas
    de la ceremonia: el alumno quedaba sin su fila y su PDF se llamaba
    «CEREMONIA DE GRADO - fecha». Lo impreso del formulario las delata.
    """
    plano = " ".join(_plano(texto or "").split())
    return sum(1 for senal in _DEL_FORMULARIO_DEL_EXAMEN if senal.search(plano)) >= SENALES_DEL_FORMULARIO


def _el_otro_examen(hallado: re.Match[str]) -> str:
    """El nombre oficial del otro examen, como lo escriba la IA: «EXAMEN SUPLETORIO», «EXAMEN DE HABILITACION»…"""
    cual = " ".join(re.sub(r"\W+", " ", hallado.group(1)).split())
    if cual.startswith("ANUAL"):
        return EXAMEN_ANUAL
    if cual.startswith("SU"):
        return "EXAMEN SUPLETORIO"
    for palabra, oficial in (("BIL", "HABILITACION"), ("VALIDACION", "REVALIDACION"), ("SUFICIENCIA", "SUFICIENCIA")):
        if palabra in cual:
            return f"EXAMEN DE {oficial}"
    return f"EXAMEN {cual}"


#: La asignatura de la que se examina el alumno: «…verificar el examen de
#: Revalidación del curso de Biología General al alumno…» (UPD3859689 hoja 223).
_ASIGNATURA_DEL_EXAMEN = re.compile(
    r"\bEXAMEN\w*\b.{0,80}?\b(?:DEL?\s+CURSO|DE\s+LA\s+(?:ASIGNATURA|CATEDRA|MATERIA)|EN\s+LA\s+(?:ASIGNATURA|MATERIA))"
    r"\s+DE\s+(?P<asignatura>[A-Z]{3,}(?:\s+(?:DE\s+|Y\s+)?[A-Z]{3,}){0,3}?)"
    r"(?=\s+(?:AL|A|DEL|DE\s+L[OA]S?|POR|EN|CON|QUE|Y\s+(?:EL|LA|SE))\b|\s*[.,;:]|$)"
)


#: El examen dicho sin la palabra «EXAMEN»: «HABILITACION EN EL CURSO DE HIGIENE».
_EXAMEN_SIN_LA_PALABRA = re.compile(r"^(SUPLETORIO|HABILITACION|REVALIDACION|REVISION|ADMISION|SUFICIENCIA)\b")
#: Lo que el papel pone entre el examen y su materia: «DE», «EN EL CURSO DE», «DE LA ASIGNATURA DE».
_ENTRE_EL_EXAMEN_Y_SU_MATERIA = frozenset({"DE", "DEL", "EN", "EL", "LA", "CURSO", "ASIGNATURA", "CATEDRA", "MATERIA"})
#: Las palabras de un título profesional, de la persona que lo recibe: lo que
#: no es una materia. «QUIMICA GENERAL» es una materia; «QUIMICO FARMACEUTICO», un título.
_TITULO_DE_LA_PERSONA = re.compile(
    r"\b(?:DOCTOR|DOCTORA|LICENCIAD[OA]|ESPECIALISTA|MAGISTER|INGENIER[OA]|ABOGAD[OA]|ODONTOLOG[OA]|"
    r"ENFERMER[OA]|BACTERIOLOG[OA]|QUIMIC[OA]\s+FARMACEUTIC[OA]|FARMACEUTIC[OA]|PROFESIONAL|TECNOLOG[OA]|TECNICO)\b"
)


def tipo_y_materia_del_examen(titulo: str | None) -> tuple[str, str | None] | None:
    """El examen oficial y su materia, de lo que se leyó como título; ``None`` si no dice un examen de éstos.

    El operador, 2026-12-14, ante UPD3859689: el mismo examen salía escrito de
    varias formas -- «EXAMEN SUPLETORIO DE FISIOLOGIA HUMANA», «HABILITACION
    EN EL CURSO DE HIGIENE» -- y la materia, pegada al tipo, rompía el bloque
    de varios estudiantes. Aquí el tipo con su nombre oficial y la materia
    aparte: («EXAMEN DE HABILITACION», «HIGIENE»). Sólo los exámenes que no
    gradúan y no son el anual: el anual y el preparatorio tienen su forma.
    """
    plano = " ".join(re.sub(r"[^A-Z ]", " ", _plano(titulo or "")).split())
    if not plano:
        return None
    if (hallado := _OTRO_EXAMEN.search(plano)) is not None:
        tipo = _el_otro_examen(hallado)
        if tipo == EXAMEN_ANUAL:
            return None
        resto = plano[hallado.end() :].split()
    elif (sin_la_palabra := _EXAMEN_SIN_LA_PALABRA.match(plano)) is not None:
        cual = sin_la_palabra.group(1)
        tipo = "EXAMEN SUPLETORIO" if cual == "SUPLETORIO" else f"EXAMEN DE {cual}"
        resto = plano[sin_la_palabra.end() :].split()
    else:
        return None
    while resto and resto[0] in _ENTRE_EL_EXAMEN_Y_SU_MATERIA:
        resto = resto[1:]
    materia = " ".join(resto)
    return tipo, (materia if len(materia) >= 3 else None)


def es_titulo_de_la_persona(titulo: str | None) -> bool:
    """Si lo leído es el título que recibe una persona -- «DOCTOR EN MEDICINA» -- y no una materia."""
    return bool(_TITULO_DE_LA_PERSONA.search(_plano(titulo or "")))


def titulos_del_examen(del_ocr: str | None, de_la_ia: str | None) -> tuple[str | None, str | None, str | None]:
    """Los dos títulos leídos de un acta de examen, puestos de acuerdo si uno es el examen y el otro su materia.

    UPD3859689 (2026-12-14): el OCR leyó «EXAMEN SUPLETORIO» y la IA «QUIMICA
    GENERAL»; se dejaba lo de la IA, y el PDF perdía el examen y al alumno
    («41_EXAMEN SUPLETORIO - 08-02-1946»). Si el OCR leyó un examen y la IA
    una materia -- ni un examen ni el título de una persona --, las dos tienen
    razón: es ese examen, de esa materia. Devuelve (del OCR, de la IA, nota);
    con nota, los dos títulos son el mismo y la nota lo dice. Un examen contra
    un título de grado sí se disputa: no se toca.
    """
    del_examen = tipo_y_materia_del_examen(del_ocr)
    if del_examen is None or not de_la_ia or tipo_y_materia_del_examen(de_la_ia) is not None:
        return del_ocr, de_la_ia, None
    if es_titulo_de_la_persona(de_la_ia):
        return del_ocr, de_la_ia, None
    materia = " ".join(re.sub(r"[^A-Z ]", " ", _plano(de_la_ia)).split())
    if len(materia) < 3:
        return del_ocr, de_la_ia, None
    juntos = f"{del_examen[0]} DE {materia}"
    return juntos, juntos, (
        f"el título: el OCR leyó {del_ocr} y la IA {de_la_ia}, que es su materia: queda «{juntos}»"
    )


#: La fecha como va en un nombre: «05-02-1946», o el mes y el año, «09-1936».
_FECHA_EN_EL_NOMBRE = re.compile(r"^(?:\d{2}-)?\d{2}-\d{4}$")


def con_la_fecha_al_final(nombre: str) -> str:
    """El nombre con la fecha al final, tras la materia: «QUIÉN - QUÉ ES - DETALLE - FECHA».

    «145_EXAMEN SUPLETORIO - 05-02-1946 - MEDICINA LEGAL» (UPD3859689,
    2026-12-14): el agente del estándar añade lo que distingue al PDF en el
    orden en que lo encuentra, y la materia quedaba detrás de la fecha. Sólo se
    mueve si lo que la sigue es una materia: detrás del título de una persona
    -- «ACTA DE GRADO COLECTIVA - 22-12-1966 - DOCTOR EN MEDICINA», sin alumno
    legible -- la fecha está en el lugar de quién, y «ANULADA» va siempre al final.
    """
    partes = nombre.split(" - ")
    fechas = [i for i, parte in enumerate(partes) if _FECHA_EN_EL_NOMBRE.match(parte.strip())]
    if len(fechas) != 1 or fechas[0] in (0, len(partes) - 1):
        return nombre
    i = fechas[0]
    detras = [parte for parte in partes[i + 1 :] if parte.strip().upper() != ANULADA]
    if not detras or any(es_titulo_de_la_persona(parte) or re.search(r"\d", parte) for parte in detras):
        return nombre
    anulada = [parte for parte in partes[i + 1 :] if parte.strip().upper() == ANULADA]
    return " - ".join([*partes[:i], *detras, partes[i], *anulada])


def asignatura_del_examen(texto: str | None) -> str | None:
    """La asignatura que el acta de examen dice examinar, «BIOLOGIA GENERAL»; ``None`` si no la dice.

    Lo que distingue dos actas del mismo alumno el mismo día: el 28-02-1946 se
    revalidaron «Biología General» y «Dibujo Anatómico», cada una en su hoja,
    y los dos PDF se llamaban igual (UPD3859689 hojas 223 y 224, 2026-12-11).
    La palabra partida por el renglón se junta: «Bio-\nlogía» es BIOLOGIA.
    """
    plano = _plano(re.sub(r"(?<=[^\W\d_])-\s*\n\s*(?=[^\W\d_])", "", texto or ""))
    hallada = _ASIGNATURA_DEL_EXAMEN.search(plano)
    return hallada.group("asignatura").strip() if hallada else None


def examen_del_libro(libro: str | None) -> str | None:
    """El examen que dice el nombre del libro, para el acta que no dice cuál; ``None`` si no dice ninguno.

    «UPD3859689 EXAMENES SUPLETORIOS, REVISION, HABILITACION…» → «EXAMEN
    SUPLETORIO»; «… EXAMENES PREPARATORIOS DE GRADO …» → «EXAMEN PREPARATORIO».
    Sólo para nombrar el PDF de un acta cuyo papel no dice el examen: así no
    queda «ACTA DE EXAMEN DE GRADO» (el operador, 2026-11-30).
    """
    plano = " ".join(re.sub(r"[^A-Z ]", " ", _plano(libro or "")).split())
    if hallado := _OTRO_EXAMEN.search(plano):
        if (examen := _el_otro_examen(hallado)) == EXAMEN_ANUAL and "PREPARATORI" in plano:
            # «EXAMENES ANUALES Y PREPARATORIOS DE GRADOS» (UPD3859682): el
            # libro trae de los dos, y el nombre no dice cuál es un acta que no
            # lo dice. No se adivina: lo que dice el lomo del libro (el
            # operador, 2026-12-07), nunca el genérico «EXAMEN DE GRADO».
            return EXAMENES_ANUALES_Y_PREPARATORIOS
        return examen
    if "PREPARATORI" in plano:
        return "EXAMEN PREPARATORIO"
    if re.search(r"\bEXAMEN(?:ES)?\s+FINAL(?:ES)?\b", plano):
        return "EXAMEN FINAL"
    return None


#: El tipo del libro que trae de los dos exámenes y no dice cuál es cada acta:
#: lo que dice su lomo (UPD3859682, el operador, 2026-12-07).
EXAMENES_ANUALES_Y_PREPARATORIOS = "EXAMENES ANUALES Y PREPARATORIOS"
#: Lo que dice el nombre del libro de cada tipo de un solo papel. El de grado
#: con otra cosa -- «JURADO DE JUECES DE TESIS Y GRADOS» (UPD3859681) -- no
#: es de un solo tipo.
_LIBRO_DE_POSESIONES = re.compile(r"\bPOSESION(?:ES)?\b")
_LIBRO_DE_JURADOS = re.compile(r"\bJURADOS?\b|\bJUECES\s+DE\s+TESIS\b")
_LIBRO_DE_GRADOS = re.compile(r"\bGRADOS?\b")
_LIBRO_DE_EXAMENES = re.compile(r"\bEXAMEN(?:ES)?\b|\bPREPARATORIOS?\b")


def tipo_del_libro(libro: str | None) -> str | None:
    """El tipo de todos los papeles del libro, por su nombre; ``None`` si el libro trae de varios o no lo dice.

    «POSESIONES DE CARGOS ACADEMICOS» → «DILIGENCIA DE POSESION»; «ACTAS JURADO
    DE TESIS» → «ACTA DE JURADO DE TESIS»; el de exámenes, su examen
    (``examen_del_libro``). Lo que nombra el acta cuyo papel no dijo qué es,
    en vez de «ACTA DE GRADO»: en un libro de posesiones, una hoja sin título
    leído es una posesión, no un grado (el operador, 2026-12-07: «agregar un
    nombre nuevo que no exista en el estándar de calidad no debería ocurrir»).
    """
    plano = " ".join(re.sub(r"[^A-Z ]", " ", _plano(libro or "")).split())
    if not plano:
        return None
    examenes = bool(_LIBRO_DE_EXAMENES.search(plano))
    if _LIBRO_DE_POSESIONES.search(plano) and not examenes and not _LIBRO_DE_JURADOS.search(plano):
        return DILIGENCIA_DE_POSESION
    if _LIBRO_DE_JURADOS.search(plano) and not examenes and not _LIBRO_DE_GRADOS.search(plano):
        return ACTA_DE_JURADO_DE_TESIS
    if examenes:
        return examen_del_libro(plano)
    return None


#: El preparatorio dentro de la frase del acta, con su artículo delante: «en el
#: 4º preparatorio de grado», «en el 3er examen preparatorio», «del primer
#: preparatorio» (UPD3859683, actas de calificación de 1914; 2026-12-02).
_PREPARATORIO_DE_LA_FRASE = re.compile(
    rf"\b(?:EN|DEL|AL|EL)\s+(?:EL\s+)?(?:0?(?P<cifra>{_CIFRA_DEL_ORDINAL})\s*(?:ER|O|A)?"
    r"|(?P<ordinal>PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO|SEPTIMO|OCTAVO)O?)"
    # «en el 3er se amen preparatorio»: el «examen» mal leído en una o dos palabras.
    r"\W{0,2}(?:[A-Z]{1,8}\s+){0,2}PREPARATORI"
)


#: Lo que la lista de «los alumnos A, B y C» arrastra y no es un alumno: «DECLARO»,
#: «DISTRIBUYERONSE ENTRE LOS ALUMNOS», «LAS MATERIAS DE EXAMEN FUERON» (2026-12-02).
_NO_ES_ALUMNO = frozenset({
    "DECLARO", "ENTRE", "DR", "DRES", "MATERIAS", "SIGUIENTES", "CUESTIONES", "ALUMNOS", "ALUMNAS",
    # «Aprobadas las composiciones números 4, 6, 7» y «febrero de 1. 9. 45»
    # parecen un renglón con su nota (UPD3859689, 2026-12-03). Los meses que
    # también son nombre o apellido -- Julio, Mayo, Abril -- quedan fuera.
    "COMPOSICION", "COMPOSICIONES", "NUMERO", "NUMEROS",
    "ENERO", "FEBRERO", "MARZO", "JUNIO", "AGOSTO", "SEPTIEMBRE", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
})  # fmt: skip
_FORMA_DE_VERBO = re.compile(r"(?:ARON|ERON|IERON)(?:SE)?$|(?:ARSE|ERSE|IRSE)$")
#: Los apellidos y nombres que acaban como un verbo en pretérito y no lo son:
#: Calderón, Cerón, Barón, Aarón (la revisión del 2026-12-02).
_NOMBRES_CON_FORMA_DE_VERBO = frozenset({
    "CALDERON", "CERON", "BARON", "VARON", "VERON", "AARON", "HERON", "CHARON", "MARON", "GUERON", "SOLERON",
})  # fmt: skip
#: Las partículas con que empieza un apellido: «De la Hoz», «Del Castillo».
_PARTICULAS = frozenset({"DE", "DEL"})

#: Las asignaturas que el acta califica renglón por renglón, como a un alumno:
#: «Química General = cuatro (4)», «Dibujo Anatómico», «Clínica Quirúrgica».
#: Ninguna es un nombre (UPD3859689, 2026-12-07).
_ASIGNATURAS = frozenset({
    "QUIMICA", "FISICA", "ANATOMIA", "ANATOMICO", "ANATOMICA", "BOTANICA", "CLINICA", "TERAPEUTICA", "FARMACIA",
    "HIGIENE", "OBSTETRICIA", "DIBUJO", "BIOLOGICA", "GENERAL", "ORGANICA", "INORGANICA", "MEDICA", "QUIRURGICA",
    "DESCRIPTIVA", "TOPOGRAFICA", "OPERATORIA", "INTERNA", "EXTERNA", "PATOLOGICA", "ASIGNATURA", "ASIGNATURAS",
    "CURSO", "CURSOS", "CALIFICACION", "CALIFICACIONES",
})  # fmt: skip
#: Cómo acaban las palabras de las cuestiones del examen y nunca las de un
#: nombre: «Órganos de la fecundaCIÓN», «neurITIS», «tuberculOSIS», «pneumOCOCO»,
#: «muscULAR», «farmacéutICAS». El libro de preparatorios de 1913-1928 sacaba
#: sus cuestiones como alumnos (UPD3859683, 2026-12-07: «13_PRIMER PREPARATORIO
#: VARIOS ESTUDIANTES - ORGANOS DE LA FECUNDACION»).
#: Y las de la entrega de 2026-12-04 que el agente del estándar dejó pasar como
#: alumnos: «CLASIFICACION DE LAS GLANDULAS», «SECCIONES NERVIOSAS NEURITIS»,
#: «REGION DE LA PLANTA DEL PIE»; ninguna en los 964 nombres de persona del
#: inventario (medido el 2026-12-07).
_FINAL_DE_UN_TEMA = re.compile(
    r"(?<=...)(?:CION|CIONES|SION|SIONES|GION|GIONES|ITIS|OSIS|OCOCOS?|ULAR|ULARES|ULAS|OSAS|OSOS|ISMOS?|ICAS|ICOS)$"
)
#: Las palabras de las cuestiones que no acaban como un tema: «BACILO DE KOCH
#: CARACTERES GENERALES», «ORGANOS DE LA FECUNDACION» (UPD3859683, 2026-12-07).
_PALABRAS_DE_UN_TEMA = frozenset({"BACILO", "BACILOS", "CARACTERES", "GENERALES", "ORGANOS", "ORGANO", "PLANTA"})
#: Los nombres que acaban como un tema y son nombres: «María Concepción», «Asunción».
_NOMBRES_CON_FINAL_DE_TEMA = frozenset({
    "CONCEPCION", "ASUNCION", "ENCARNACION", "ASCENSION", "ASCENCION", "PURIFICACION", "ANUNCIACION", "CONSOLACION",
    "VISITACION", "PRESENTACION", "ADORACION",
})  # fmt: skip


def parece_tema_y_no_nombre(palabra: str, conocidas: Collection[str] = ()) -> bool:
    """Si la palabra es de una cuestión o una asignatura del examen -- «FECUNDACION», «QUIMICA» -- y no de un nombre."""
    palabra = _plano(palabra).strip()
    if palabra in conocidas or palabra in _NOMBRES_CON_FINAL_DE_TEMA:
        return False
    return palabra in _ASIGNATURAS or palabra in _PALABRAS_DE_UN_TEMA or bool(_FINAL_DE_UN_TEMA.search(palabra))


def es_alumno_de_la_lista(nombre: str | None, conocidas: Collection[str] = ()) -> bool:
    """Si lo que nombra la lista del acta puede ser un alumno: su apellido solo vale, nada del papel ni un verbo.

    «De la Hoz» y «Calderón» son alumnos; «DECLARO», «FUERON» y «LAS MATERIAS
    DE EXAMEN FUERON» no; ni una cuestión o una asignatura del examen,
    «ORGANOS DE LA FECUNDACION», «QUIMICA GENERAL» (``parece_tema_y_no_nombre``).
    """
    from .nombres import CONECTORES, parece_palabra_de_nombre

    palabras = [p for p in re.sub(r"[^A-Z ]", " ", _plano(nombre or "")).split() if p]
    if not palabras or (palabras[0] in CONECTORES and palabras[0] not in _PARTICULAS):
        return False
    propias = [p for p in palabras if p not in CONECTORES and len(p) >= 2]

    def es_verbo(palabra: str) -> bool:
        return bool(_FORMA_DE_VERBO.search(palabra)) and palabra not in _NOMBRES_CON_FORMA_DE_VERBO and palabra not in conocidas

    if not propias or any(
        p in _NO_ES_ALUMNO or es_verbo(p) or es_palabra_del_papel(p) or parece_tema_y_no_nombre(p, conocidas)
        for p in propias
    ):
        return False
    # Una palabra mal leída en un nombre que tiene otras dos buenas sigue siendo
    # un alumno: «RUBEN DIAg RAMIREZ» (UPD3859700 pág. 112, 2026-12-02).
    malas = sum(1 for p in propias if not parece_palabra_de_nombre(p))
    return malas == 0 or (malas == 1 and len(propias) >= 3)


#: La nota en letras que la lista escribe tras el nombre: «RUIZ MACEA CESAR TRES SETENTA».
_PALABRAS_DE_LA_NOTA = frozenset({
    "CERO", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "VEINTE", "TREINTA",
    "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA", "PUNTO", "COMA", "Y",
})  # fmt: skip


def sin_la_nota_en_letras(nombre: str | None) -> str | None:
    """El nombre sin la nota escrita en letras que la lista pone detrás: «… CESAR TRES SETENTA» es «… CESAR»."""
    palabras = (nombre or "").split()
    while palabras and _plano(palabras[-1]) in _PALABRAS_DE_LA_NOTA:
        palabras.pop()
    return " ".join(palabras) or None


#: Un renglón de la tabla de calificaciones: «Tomas R. Lara 5 cinco», «- Abel E. Pino».
_RENGLON_DE_LA_TABLA = re.compile(r"^\W{0,3}(?P<nombre>[A-ZÁÉÍÓÚÑ][^\d\n]{3,60}?)\s*(?:\d|$)", re.MULTILINE)


#: Un renglón de la tabla de notas del acta colectiva: «1.-Alvarez López Clara 4,25»,
#: «EFRAIM FRANCISCO SEBASTIAN PEREZ 3.82», también dos por renglón.
_RENGLON_CON_SU_NOTA = re.compile(
    r"(?:^|(?<=[\s)|]))(?:\d{1,3}\s*[.)\-]*\s*-?\s*)?"
    r"(?P<nombre>[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü]+(?:[ \t\-]+[A-Za-zÁÉÍÓÚÑáéíóúñü.]{1,15}){1,5}?)"
    # La IA escribe la tabla con sus columnas: «| 1.- Lara Rey Tomas | 4,25 |».
    r"[ \t\-_.|]*(?P<nota>[0-5][.,]\s?\d{1,2})\b",
    re.MULTILINE,
)
#: Y el renglón con la nota entera tras su raya, o sin nota: «Lara Tomas - 5 -»,
#: «Pino Abel - no se examinó -» (el examen supletorio de varios de 1943,
#: UPD3859689 pág. 15, 2026-12-03). La raya hace falta: sin ella, «Química
#: general cuatro (4) bien» es una asignatura del acta de un alumno.
_RENGLON_CON_SU_NOTA_ENTERA = re.compile(
    r"^\W{0,3}(?P<nombre>[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü]+(?:[ \t]+[A-Za-zÁÉÍÓÚÑáéíóúñü.]{1,15}){1,4}?)"
    r"[ \t]*[-–—]+[ \t]*(?:[0-5](?:[.,]\s?\d{1,2})?(?![\d.,])|(?i:no\s+se\s+examin))",
    re.MULTILINE,
)
#: Y el renglón de la nota final de grado de 1974-1978, a máquina y en
#: mayúsculas, con la nota en letras y en cifras: «0003-01- ---..."<NOMBRE>--Tres
#: setenta y uno-(3.71)"...», «---"..<NOMBRE>---- Tres setenta y tres (3.73)»
#: (UPD3859700 hojas 119 y 122, 2026-12-03). El número delante es el del acta y
#: el puesto del alumno; la nota detrás, en letras o entre paréntesis, es la
#: prueba de que el renglón es de un alumno y no del cuerpo.
_RENGLON_DE_LA_NOTA_FINAL = re.compile(
    r"(?:\b\d{3,5}\s*-\s*\d{1,2}\s*-+)?[\s\-–—.…'\"“”«»]*"
    r"(?P<nombre>[A-ZÁÉÍÓÚÑ]{2,}(?:[ \t]+[A-ZÁÉÍÓÚÑ]{1,15}\.?){1,5})"
    r"[ \t]*(?:[-–—]{2,}|[-–—][ \t])[ \t\-–—.…]*"
    r"(?=(?i:dos|tres|tros|cuatro|cinco)\b|[^\n]{0,40}\(\s*[0-5][.,]\s?\d)"
)


def alumnos_de_la_nota_final(texto: str | None) -> list[str]:
    """Los alumnos del renglón de la nota final de grado, en su orden: «0003-01- "<NOMBRE>--Tres setenta y uno-(3.71)"».

    Lo que distingue el acta de uno del acta de varios cuando el título no lo
    dice: un renglón, un alumno; dos o más, varios (el operador, 2026-12-03:
    «tengas la capacidad de decidir cuando existan casos así»).
    """
    nombres: list[str] = []
    for hallado in _RENGLON_DE_LA_NOTA_FINAL.finditer(texto or ""):
        nombre = " ".join(re.sub(r"[^A-ZÁÉÍÓÚÑ ]", " ", hallado.group("nombre")).split())
        if len(nombre.split()) >= 2 and es_alumno_de_la_lista(nombre) and nombre not in nombres:
            nombres.append(nombre)
    return nombres


def en_el_orden_del_cuerpo(nombre: str, texto: str | None) -> str:
    """El nombre del renglón de la nota en el orden en que lo escribe el cuerpo, si lo escribe.

    El renglón de la nota pone primero los apellidos, «<APELLIDOS> <NOMBRE> ----
    Tres cincuenta y cinco (3.55)»; la frase del acta, el orden natural, «…del
    alumno: <NOMBRE> <APELLIDOS>, quien finalizó…». Las mismas palabras
    seguidas en otro orden son el mismo alumno, y manda la frase (2026-12-03).
    """
    palabras = nombre.split()
    plano = re.sub(r"[^A-ZÁÉÍÓÚÑ ]", " ", (texto or "").upper()).split()
    for i in range(len(plano) - len(palabras) + 1):
        ventana = plano[i : i + len(palabras)]
        if ventana != palabras and sorted(ventana) == sorted(palabras):
            return " ".join(ventana)
    return nombre


#: Y el renglón del examen anual de 1912-1926, con la nota en letras y en cifra,
#: en cualquier orden: «Vega Dario cuatro 4 ap. plenamente», «Arias Tomas Tres
#: (3) pasable», «Luis C. Rivas 5 Cinco» (UPD3859682 págs. 90, 180 y 260,
#: 2026-12-07). Sólo se lee en un acta que ya es de varios: la asignatura del
#: acta de uno, «Química general cuatro (4) bien», no es un alumno
#: (``es_alumno_de_la_lista``).
_RENGLON_CON_SU_NOTA_EN_LETRAS = re.compile(
    r"^\W{0,3}(?P<nombre>[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü]+(?:[ \t]+[A-Za-zÁÉÍÓÚÑáéíóúñü.]{1,15}){1,4}?)[ \t\-_.]*"
    r"(?:(?i:cero|uno|dos|tres|cuatro|cinco)[ \t\-_.]*\(?[0-5]\)?(?![\d.,])|[0-5][ \t\-_.]+(?i:cero|uno|dos|tres|cuatro|cinco)\b)",
    re.MULTILINE,
)


def alumnos_de_la_tabla_de_notas(texto: str | None) -> list[str]:
    """Los alumnos de la tabla de notas de un acta colectiva, en su orden: el nombre de cada renglón con su nota."""
    nombres: list[str] = []
    renglones = sorted(
        [
            *_RENGLON_CON_SU_NOTA.finditer(texto or ""),
            *_RENGLON_CON_SU_NOTA_ENTERA.finditer(texto or ""),
            *_RENGLON_DE_LA_NOTA_FINAL.finditer(texto or ""),
            *_RENGLON_CON_SU_NOTA_EN_LETRAS.finditer(texto or ""),
        ],
        key=lambda hallado: hallado.start("nombre"),
    )
    for hallado in renglones:
        nombre = " ".join(re.sub(r"[^A-Za-zÁÉÍÓÚÑáéíóúñü ]", " ", hallado.group("nombre")).split()).upper()
        if len(nombre.split()) >= 2 and es_alumno_de_la_lista(nombre) and nombre not in nombres:
            nombres.append(nombre)
    return nombres


#: Donde el examen empieza a dar sus cuestiones: «se dio a los alumnos
#: examinandos las siguientes cuestiones», «las siguientes preguntas», «los
#: siguientes 6 temas», «los siguientes Cuestionarios», «Las materias de examen
#: fueron», «sobre las materias respectivas». Lo numerado de ahí en adelante --
#: «1ª Órganos de la fecundación. 2ª Hojas…» -- son las cuestiones, nunca los
#: alumnos (UPD3859683, 2026-12-07).
_LAS_CUESTIONES = re.compile(
    r"\b(?:l[ao]s\s+)?siguientes\s+(?:\d{1,2}\s+)?(?:cuestion\w*|pregunt\w*|temas?|tesis|proposiciones)\b"
    r"|\bl[ao]s\s+materias\s+(?:del?\s+ex[aá]men|respectivas)\b",
    re.IGNORECASE,
)


def antes_de_las_cuestiones(texto: str | None) -> str:
    """El texto del acta hasta donde empiezan las cuestiones del examen: lo numerado que sigue no son alumnos."""
    texto = texto or ""
    hallado = _LAS_CUESTIONES.search(texto)
    return texto[: hallado.start()] if hallado else texto


#: El renglón de la calificación de cada alumno, con el igual, la raya o la
#: nota entre paréntesis, y la nota en letras o lo que pasó: «Efraín G. de
#: Piñeres = (4) Cuatro», «José Morillo D. = no se presentó», «Rafael Díaz =
#: cuatro (4)», «Efraín Gutiérrez de Piñeres (Ausente)», «Octavio Morillo 5
#: cinco» (UPD3859689 hoja 43 y UPD3859683, 2026-12-07).
_RENGLON_CON_SU_CALIFICACION = re.compile(
    r"^\W{0,3}(?:de\s*:\s*)?"
    r"(?P<nombre>[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñü]+(?:[ \t]+[A-Za-zÁÉÍÓÚÑáéíóúñü.]{1,15}){1,5}?)"
    r"[ \t.]*(?:=+|[-–—]+)?[ \t]*\(?[ \t]*(?:[A-Z0-9]\.?\)?[ \t]+)?"
    r"(?i:no\s+se\s+(?:examin|present|presunt|puede)|no\s+aprob|se\s+retir|(?:ausente|cero|uno|dos|tres|cuatro|cinco)\b)",
    re.MULTILINE,
)
#: Lo que abre las calificaciones del acta de examen: «…acordó para los
#: examinandos las siguientes calificaciones:», «dio el resultado final
#: siguiente:», «El resultado del examen fue el siguiente», «aprobar los
#: exámenes siguientes, calificaciones:», «acordó para los examinandos:»
#: (UPD3859689 y UPD3859683, 2026-12-07).
_ABRE_LAS_CALIFICACIONES = re.compile(
    r"\bcalificaci[oó]n(?:es)?\b[^\n.]{0,40}?(?:\bsiguientes?\b)?\s*[:=;]"
    r"|\bsiguientes?\s+calificaci[oó]n(?:es)?\b"
    r"|\bresultado\b[^\n.]{0,30}?\bsiguiente\b"
    r"|\b(?:para|a)\s+los\s+exami(?:nandos|nados)\s*:",
    re.IGNORECASE,
)
#: Y lo que las cierra: «Verificados los cómputos…», «Concluidos los exámenes…»,
#: «Hecho esto…», «Para constancia», «En testimonio», «El Presidente».
_CIERRA_LAS_CALIFICACIONES = re.compile(
    r"\b(?:verificad\w*|concluid\w*|certific[oó]|hecho\s+esto|para\s+constancia|en\s+testimonio|el\s+presidente"
    r"|se\s+dio\s+por\s+terminad\w*)",
    re.IGNORECASE,
)
#: Hasta dónde se miran las calificaciones si nada las cierra.
LARGO_DE_LAS_CALIFICACIONES = 1500
#: La celda de un calificado: su nombre y, tras él, el igual, la raya, el
#: paréntesis o la cifra de su nota: «Rafael Lara = Tres (3)», «Jorge Pino -
#: (Farmacología) - 4», «Gabriel B. Vega - Dibujo Anatómico = Optimo (4)»,
#: «Sebastián E. Mora 5 cinco», «Ana Gil (Ausente)», «Daniel Rey =».
_CELDA_CALIFICADA = re.compile(r"^\W{0,3}(?:\d{1,2}\s*[.)\-]\s*)?(?P<nombre>[A-ZÁÉÍÓÚÑ][^=\d():\n]{2,60}?)\s*(?:=|[-–—]\s|\(|\d)")
#: Las palabras en minúscula que caben en un nombre: «Pedro Díaz y Díaz», «Efraín Gutiérrez de Piñeres».
_PARTICULAS_DEL_NOMBRE = frozenset({"de", "del", "la", "las", "los", "y", "e", "da", "van", "von"})


def _calificado_en(celda: str) -> str | None:
    """El nombre de la celda de una calificación, en mayúsculas, si tiene forma de nombre; ``None`` si no."""
    hallado = _CELDA_CALIFICADA.match(celda)
    if hallado is None:
        return None
    palabras = re.sub(r"[^A-Za-zÁÉÍÓÚÑáéíóúñü. ]", " ", hallado.group("nombre")).split()
    # La nota en letras que sigue al nombre: «Ana Vega. tres (3)».
    while palabras and (
        palabras[-1].lower() in _PARTICULAS_DEL_NOMBRE or _plano(palabras[-1].strip(".")) in _PALABRAS_DE_LA_NOTA
    ):
        palabras.pop()
    if len(palabras) < 2 or any(p[:1].islower() and p.lower() not in _PARTICULAS_DEL_NOMBRE for p in palabras):
        return None
    return _mayusculas_con_enie(" ".join(p.strip(".") for p in palabras))


def alumnos_del_bloque_de_calificaciones(texto: str | None, conocidas: Collection[str] = ()) -> list[str]:
    """Los examinados que el bloque de calificaciones del acta escribe, en su orden.

    «…el Jurado acordó para los examinados las siguientes calificaciones:» y
    debajo, renglón por renglón -- o en dos columnas --, cada examinado con su
    nota: el papel dice ahí quiénes son (UPD3859689 hojas 17, 24, 29, 177 y
    179, 1943-1946; el operador, 2026-12-07: «sé un poco más razonable y
    recursivo»). El bloque acaba en «Verificados los cómputos…» o en «El
    Presidente»; el título de una asignatura -- «Jurisprudencia Humana:» --
    no lleva nota, y una asignatura nunca es un alumno (``es_alumno_de_la_lista``).
    """
    texto = texto or ""
    abre = _ABRE_LAS_CALIFICACIONES.search(texto)
    if abre is None:
        return []
    resto = texto[abre.end() :]
    cierra = _CIERRA_LAS_CALIFICACIONES.search(resto)
    bloque = resto[: cierra.start() if cierra else LARGO_DE_LAS_CALIFICACIONES]
    nombres: list[str] = []
    for renglon in bloque.splitlines():
        for celda in re.split(r"\s{3,}|\t+", renglon.strip()):
            nombre = _calificado_en(celda)
            if nombre and nombre not in nombres and es_alumno_de_la_lista(nombre, conocidas):
                nombres.append(nombre)
    return nombres


def alumnos_de_las_calificaciones(texto: str | None, conocidas: Collection[str] = ()) -> list[str]:
    """Los alumnos que el acta califica: los de su bloque de calificaciones, o los renglones que el papel confirma.

    El bloque que abre «…las siguientes calificaciones:» los ancla
    (``alumnos_del_bloque_de_calificaciones``). Sin él, el acta de examen de
    varios que no los nombra en una frase -- «fueron examinados dos
    alumnos…» -- los escribe arriba, encabezando la hoja, y en sus
    calificaciones: «Efraín Gutiérrez de Piñeres / José Morillo Díaz» y
    «Efraín Gutiérrez de Piñeres (Ausente) · José Morillo Díaz = No se
    presentó» (UPD3859689 hoja 43, 1946; el operador, 2026-12-07: «teniendo el
    nombre anclado en el papel, ¿no lo viste?»). Entonces el renglón vale si
    su apellido está también en otro sitio de la hoja -- arriba, en la frase,
    en la nota de quien no se presentó --: dos sitios del papel que dicen lo
    mismo, el margen mínimo. Una asignatura, nunca (``es_alumno_de_la_lista``).
    """
    from .nombres import escrito_tambien_en

    if len(del_bloque := alumnos_del_bloque_de_calificaciones(texto, conocidas)) >= 2:
        return del_bloque
    texto = texto or ""
    nombres: list[str] = []
    for hallado in _RENGLON_CON_SU_CALIFICACION.finditer(texto):
        nombre = " ".join(re.sub(r"[^A-Za-zÁÉÍÓÚÑáéíóúñü ]", " ", hallado.group("nombre")).split())
        nombre = _mayusculas_con_enie(nombre)
        if len(nombre.split()) < 2 or nombre in nombres or not es_alumno_de_la_lista(nombre, conocidas):
            continue
        if escrito_tambien_en(nombre, texto[: hallado.start()] + "\n" + texto[hallado.end() :]):
            nombres.append(nombre)
    return nombres


def nombre_completo_en_la_tabla(apellido: str, texto: str | None) -> str | None:
    """El nombre entero del alumno que la frase nombra por su apellido, si la tabla de calificaciones lo trae.

    «…presentados por los alumnos Lara, Pino, Vega…» y debajo «Tomas R.
    Lara 5 cinco»: el primero es TOMAS R LARA (UPD3859683 pág. 36, 2026-12-02).
    """
    buscado = _plano(apellido).strip()
    if not buscado or " " in buscado:
        return None
    # La tabla va antes de las firmas: quien firma no es un alumno, aunque se
    # apellide igual (la revisión del 2026-12-02).
    antes_de_las_firmas = re.split(r"(?i)\bpara\s+constancia\b|\bfirma(?:n|mos|ron)\b", texto or "", maxsplit=1)[0]
    for renglon in _RENGLON_DE_LA_TABLA.finditer(antes_de_las_firmas):
        # El renglón de la frase -- «Pérez Díaz, Mora y Solis.» -- no es
        # de la tabla: lleva comas, o la palabra «alumnos».
        if "," in renglon.group(0) or re.search(r"(?i)alumn", renglon.group(0)):
            continue
        # Con su Ñ: «Peña» es PEÑA, no PENA.
        palabras = re.sub(r"[^A-ZÑ ]", " ", _mayusculas_con_enie(renglon.group("nombre"))).split()
        if len(palabras) >= 2 and _plano(palabras[-1]) == buscado and es_alumno_de_la_lista(" ".join(palabras)):
            return " ".join(palabras)
    return None


def _mayusculas_con_enie(texto: str) -> str:
    """En mayúsculas y sin tildes, pero con su Ñ: «Tomás R. Peña» es «TOMAS R. PEÑA»."""
    marcado = unicodedata.normalize("NFC", texto or "").upper().replace("Ñ", "\x00")
    return unicodedata.normalize("NFD", marcado).encode("ascii", "ignore").decode().replace("\x00", "Ñ")


def examen_de_la_frase(texto: str | None) -> str | None:
    """Cuál preparatorio dice la frase del acta, «CUARTO EXAMEN PREPARATORIO DE GRADO»; ``None`` si no lo dice."""
    hallado = _PREPARATORIO_DE_LA_FRASE.search(_plano(texto or ""))
    if hallado is None:
        return None
    ordinal = hallado.group("ordinal") or _ORDINALES.get(hallado.group("cifra") or "")
    return f"{ordinal} EXAMEN PREPARATORIO DE GRADO" if ordinal else None


def titulo_que_confiere(texto: str | None) -> str | None:
    """El título que el acta confiere en su frase: «el Grado de Doctor en Medicina y Cirugía»; ``None`` si no lo dice."""
    plano = _plano_del_examen(texto or "")
    grado = _TITULO_ANTIGUO.search(plano) or _TITULO_DE_ODONTOLOGO.search(plano)
    return grado.group(1).strip() if grado else None


def examen_antiguo(texto: str) -> tuple[str | None, str | None]:
    """El nombre del examinado y lo que obtuvo, de un acta manuscrita de 1924-1946; ``(None, None)`` si no lo es.

    El título es el del grado -- «DOCTOR EN MEDICINA Y CIRUGIA» -- o, en el
    libro de preparatorios, cuál: «QUINTO EXAMEN PREPARATORIO DE GRADO». El
    nombre, el de la frase -- «del alumno Mario Fernández Mendoza» -- o, si
    no se lee, el que la hoja lleva arriba como título.
    """
    plano = _plano_del_examen(texto)
    if not _EXAMEN_ANTIGUO.search(plano) and not es_cabeza_de_examen(texto):
        return None, None
    nombre = _nombre_confirmado(_nombre_de_arriba(texto), _alumno_del_texto(texto))
    preparatorio = _PREPARATORIO.search(plano)
    de_arriba = _PREPARATORIO_DE_ARRIBA.search(plano[: plano.find("CARTAGENA")]) or _PREPARATORIO_EN_LA_FRASE.search(plano)
    grado = _TITULO_ANTIGUO.search(plano) or _TITULO_DE_ODONTOLOGO.search(plano)
    otro = _OTRO_EXAMEN.search(plano)
    if preparatorio:
        titulo = f"{preparatorio.group(1)} EXAMEN PREPARATORIO DE GRADO"
    elif de_arriba and de_arriba.group(1) in _ORDINALES:
        titulo = f"{_ORDINALES[de_arriba.group(1)]} EXAMEN PREPARATORIO DE GRADO"
    elif otro:
        # El supletorio, la habilitación, la revalidación, la revisión, la
        # admisión: lo que el acta dice que fue (UPD3859689, 2026-11-30).
        titulo = _el_otro_examen(otro)
    elif mal_leido := _OTRO_EXAMEN_MAL_LEIDO.search(plano):
        titulo = _el_otro_examen_mal_leido(mal_leido)
    elif _DE_LOS_ASPIRANTES.search(plano):
        titulo = EXAMEN_DE_LOS_ASPIRANTES
    elif _ALUMNOS_DE_UN_CURSO.search(plano) and "PREPARATORI" not in plano:
        # El examen de un curso entero, «los alumnos de tercer y cuarto año»:
        # el anual. No el preparatorio «de cuarto año» de 1913 (UPD3859683).
        titulo = EXAMEN_ANUAL
    elif grado:
        titulo = grado.group(1).strip()
    else:
        titulo = None
    return nombre, titulo


#: Desde cuánto una palabra es «Odontología» mal leída en el membrete o en el
#: texto: «Antología», «Obniología», «Odor- tología», «Odontolo- gia».
PARECIDO_A_ODONTOLOGIA = 0.7
#: Las otras ciencias que el acta nombra y que se parecen a «Odontología» tanto
#: como su lectura mal hecha: la «Patología» del preparatorio de Medicina de
#: 1913-1928 está a 0,7, y el libro de preparatorios salía «DOCTOR EN
#: ODONTOLOGIA» (UPD3859683, 2026-12-07). Por su raíz: «Patológica» también.
_OTRAS_CIENCIAS = (
    "PATOLOG", "ETIOLOG", "ZOOLOG", "ONCOLOG", "DEONTOLOG", "PODOLOG", "POMOLOG", "HISTOLOG", "FISIOLOG", "NEUROLOG",
    "BIOLOG", "EMBRIOLOG", "TERATOLOG", "SINTOMATOLOG", "OFTALMOLOG", "BACTERIOLOG", "GINECOLOG", "TOXICOLOG",
    "UROLOG", "DERMATOLOG", "CARDIOLOG", "PSICOLOG", "PARASITOLOG", "HEMATOLOG", "OTOLOG", "ANTROPOLOG",
)  # fmt: skip


def facultad_del_papel(texto: str) -> str | None:
    """«ODONTOLOGIA» o «MEDICINA»: la facultad que dice el papel del acta manuscrita, o ``None`` si no dice ninguna.

    El membrete de Odontología -- «República de Colombia - Universidad de
    Cartagena - Facultad de Odontología» -- y el título que confiere, «Doctor
    en Odontología», la nombran aunque la IA la lea mal. La 3362 de Medicina no
    trae membrete: dice «Medicina» en su título. Otra ciencia que se le parece
    -- «Patología», «Etiología» (``_OTRAS_CIENCIAS``) -- no es Odontología.
    """
    plano = _sin_cortes(_plano(texto or ""))
    if re.search(r"\bMEDICINA\b", plano):
        return "MEDICINA"
    palabras = re.findall(r"[A-Z]{7,}", plano)
    if any(
        palabra.startswith("ODONTOLOG")
        or (
            not palabra.startswith(_OTRAS_CIENCIAS)
            and difflib.SequenceMatcher(None, palabra, "ODONTOLOGIA").ratio() >= PARECIDO_A_ODONTOLOGIA
        )
        for palabra in palabras
    ):
        return "ODONTOLOGIA"
    return None


def titulo_de_la_facultad(texto: str, titulo: str | None) -> str | None:
    """El título que confiere el examen final según la facultad del papel: el leído, completo, o el de la facultad.

    En un papel de Odontología, todo título «Doctor …» cortado o mal leído, y
    el que no se leyó, es «DOCTOR EN ODONTOLOGIA»; «Odontólogo» a secas se
    queda. En uno que no dice Medicina nunca sale «DOCTOR EN MEDICINA Y
    CIRUGIA». Fuera de Odontología, el leído.
    """
    if facultad_del_papel(texto) != "ODONTOLOGIA":
        return titulo
    limpio = " ".join(re.sub(r"[^A-Z ]", " ", _plano(titulo or "")).split())
    if limpio in ("ODONTOLOGO", "ODONTOLOGA"):
        return limpio
    return DOCTOR_EN_ODONTOLOGIA


# -- el nombre del examinado, y lo que no es un nombre (2026-11-28) --
#
# Medido el 2026-11-28 sobre los dos libros manuscritos de Odontología (1952-1959
# y 1960-1965, 266 actas, lo que leyó la IA de cada página): arriba de la hoja va
# el número del acta -- «Acta No 4», que la IA lee «Nota No 4», «Pcia Numero 19»,
# «Ocho número 8» -- y el membrete «República de Colombia - Departamento de
# Bolívar - Universidad de Cartagena - Facultad de Odontología», partido en
# renglones y mal leído («Bo- brinos», «Ja- cultad», «Antología»). La regla de
# la 3362 de Medicina, donde el nombre va arriba, tomaba esos renglones por el
# alumno: «BOLIVAR UNIVERSIDAD», «CULTAD - ODONTOLOGIA», «NOTA NO». Y el alumno va
# en «del alumno Señor NOMBRE», con el «Señor» leído «Honor», «menor», «tenor»,
# «Seuro», «Alta», «electo», «ofrecer», «Henry:»… que se pegaba al nombre.

#: Lo que dice el papel del acta y no es nunca de un nombre: el membrete, el
#: acta, la institución, quienes la firman y el formulario.
_PALABRAS_DEL_PAPEL = frozenset({
    "REPUBLICA", "COLOMBIA", "DEPARTAMENTO", "DEPTO", "DPTO", "UNIVERSIDAD", "FACULTAD", "ODONTOLOGIA",
    "MEDICINA", "ENFERMERIA", "ACTA", "ACTAS", "NOTA", "NUMERO", "NO", "NRO", "EXAMEN", "GRADO",
    "CONSEJO", "EXAMINADOR", "EXAMINADORES", "DOCTOR", "DOCTORES", "PROFESOR", "PROFESORES", "DECANO",
    "DECANATO", "SECRETARIO", "SECRETARIA", "PARANINFO", "RECTOR", "RECTORIA", "PRESIDENTE", "TESIS",
    "FOLIO", "LIBRO", "CIUDAD", "ALUMNO", "ALUMNA", "POSTULANTE", "TITULO", "FECHA", "CEREMONIA",
    "SOLEMNE", "COLECTIVA", "DIPLOMA", "SESION", "GRADUACION", "CIUDADANIA", "CEDULA", "ODONTOLOGO",
    "ODONTOLOGA", "EN", "EL", "QUE", "CON", "POR", "PARA", "SU", "SE", "ES", "ESTE", "ESTA", "LEY",
    "MINISTERIO", "CONFIRIO", "PORTADOR", "PORTADORA", "OTORGA", "RESOLUCION", "CIRUGIA",
    # El pie del papel oficial: «Imprenta Nacional - Bogotá» (1980-1984 TOMO I pág. 24).
    "IMPRENTA", "NACIONAL",
    # Lo impreso de la Forma F3-19 y de las actas de 1961-1975 que salía como
    # nombre: «ESTUVIERON PRESENTES», «ELA CAFIFICACION LA CUAL FUE», «NOS
    # CONTINUACION ENUMERAN» (UPD3859700, 2026-12-02).
    "ESTUVIERON", "PRESENTES", "PRESIDIO", "ACTO", "CUAL", "FUE",
    "CONTINUACION", "ENUMERAN", "REPRESENTANTE", "JURAMENTO", "RIGOR", "DECLARADA",
    "ABIERTA", "LECTURA", "INFORME", "MIEMBROS", "NORMATIVO", "EXAMINADO", "SIGUIENTE", "RESULTADO",
    # «…el alumno antes mencionado», «dicho alumno»: lo que sigue a la palabra
    # alumno cuando no es su nombre (UPD3859700 págs. 46-48, 2026-12-02).
    "ANTES", "MENCIONADO", "MENCIONADA", "CITADO", "CITADA", "DICHO", "DICHA", "REFERIDO", "REFERIDA",
    # Lo que el libro de exámenes supletorios escribe arriba o en la frase y
    # salía como alumno: «AÑO ESCOLAR 1936», «todos los trabajos propuestos»,
    # «el Agente Oficial», «ausente» (UPD3859689, 2026-12-03).
    "ESCOLAR", "TRABAJOS", "PROPUESTOS", "AGENTE", "OFICIAL", "AUSENTE",
    # Lo que la frase del preparatorio de 1913-1928 dice tras el alumno y salía
    # pegado a su nombre: «… FERREIRA DECLARADO ABIERTO», «… FERRIN PRACTICADO»,
    # «BORJA CONTESTO»; y la palabra que la IA escribe donde no pudo leer,
    # «OCTAVIO [ILEGIBLE]» (UPD3859683, 2026-12-07).
    "DECLARADO", "SECLARADO", "ABIERTO", "ABIRTO", "OBIERTO", "ABIENTO", "PRACTICADO", "PRACTICADA", "CONTESTO",
    "CONTESTADO", "RESPONDIO", "EXAMINANDO", "EXAMINANDOS", "PRESIDIDO", "PRESIDIDA", "LLAMADO", "ILEGIBLE",
    # El tipo del libro de oposiciones, que la regla general leía como una
    # persona -- «CALIFICACION DE OPOSICION», N de N --: los 109 PDF de
    # UPD3859695 salieron «ACTA - CALIFICACION DE OPOSICION», sin nada que los
    # distinguiera (2026-12-07).
    "CALIFICACION", "CALIFICACIONES", "OPOSICION", "OPOSICIONES", "CONCURSO", "CONCURSOS", "CATEDRA",
    # El tipo del Jurado de Tesis y de la posesión, que el agente del estándar
    # tomaba por un alumno con su título: «DILIGENCIA DE POSESION - PAGINAS 2-2»
    # pasaba por cumplir sin persona (UPD3859677, 2026-12-07).
    "DILIGENCIA", "POSESION", "POSESIONES",
    # Lo impreso del Jurado de Tesis de 1946-1953 que salía como el sustentante:
    # «…y Profesor de la Materia y después de algunas consideraciones…»,
    # «Titulada», «el Instituto» (UPD3859680 hojas 10, 137, 138; 2026-12-09:
    # «10_MATERIA Y DESPUES DE ALGUNAS - ACTA DE JURADO DE TESIS»).
    "MATERIA", "MATERIAS", "DESPUES", "ALGUNAS", "ALGUNOS", "CONSIDERACION", "CONSIDERACIONES",
    "TITULADA", "TITULADO", "INSTITUTO", "INFORMES", "JUECES", "PERMANENTES", "VOTACION",
    "CLASIFICADA", "ACEPTADA", "INTERVENIDO", "DICTAMINAR", "REUNIERON", "SIENDO", "HORAS", "ALTO",
    # «SILVA LUEGO - DOCTOR EN MEDICINA Y CIRUGIA» (UPD3859701): el adverbio de
    # la frase tomado por un apellido (2026-12-09).
    "LUEGO", "ENTONCES", "ADEMAS", "TAMBIEN",
})
#: Lo impreso que el OCR parte o alarga y ya no está entero en la lista: «TITULADAL»,
#: «CONSIDERACIO», «INSTITUTOS».
_COMIENZOS_DEL_PAPEL = ("TITULAD", "CONSIDERAC", "INSTITUT", "DICTAMIN")
#: JURADO, en cambio, es también un apellido -- «ALVARO JURADO OLIVO» --: el
#: «Jurado Examinador» lo reconoce la frase del examen, no el nombre.
#: Las palabras largas del membrete, para reconocerlas mal leídas o partidas:
#: «Inversidad», «Bo- brinos», «Ja- cultad», «Obniología».
_MEMBRETE = (
    "UNIVERSIDAD", "FACULTAD", "REPUBLICA", "DEPARTAMENTO", "ODONTOLOGIA", "DECANATO", "PARANINFO", "SECRETARIO",
    # «CONTINUACON», «ESTUVIERAN»: lo impreso del acta mal leído (2026-12-02).
    "CONTINUACION", "ESTUVIERON", "REPRESENTANTE",
)  # fmt: skip
#: Desde cuánto una palabra es una del membrete mal leída.
PARECIDO_AL_MEMBRETE = 0.75
#: Los trozos de una palabra del membrete partida al final del renglón, que
#: quedan sueltos: «LIVAR» de Bo- livar, «SIDAD» de Univer- sidad, «CULTAD» de
#: Fa- cultad, «UNIVERSI» de Universi- dad.
_TROZOS_DEL_MEMBRETE = ("UNIVERSIDAD", "FACULTAD", "BOLIVAR", "REPUBLICA", "DEPARTAMENTO", "ODONTOLOGIA", "CARTAGENA")
LETRAS_DE_UN_TROZO = 4
#: Los apellidos que son un trozo del membrete y no lo son: OLIVAR, que acaba
#: como Bolívar, era el alumno del examen de habilitación de 1928 (UPD3859689
#: pág. 117, 2026-12-03) y el PDF salía sin nombre.
_APELLIDOS_COMO_EL_MEMBRETE = frozenset({"OLIVAR"})


def es_palabra_del_papel(palabra: str, conocidas: Collection[str] = ()) -> bool:
    """Si una palabra es del membrete, del acta o del formulario -- leída bien, mal o partida --, y no de un nombre.

    Un nombre conocido nunca lo es: TRINIDAD termina como Universidad, y
    SOLEDAD también es un nombre.
    """
    palabra = _plano(palabra).strip()
    if palabra in _PALABRAS_DEL_PAPEL:
        return True
    if palabra in conocidas or palabra in _APELLIDOS_COMO_EL_MEMBRETE or len(palabra) < 3:
        return False
    if palabra.endswith(("LOGIA", "SIDAD", "CIEDAD")) or palabra.startswith(_COMIENZOS_DEL_PAPEL):
        return True
    if len(palabra) >= 6 and any(
        difflib.SequenceMatcher(None, palabra, del_membrete).ratio() >= PARECIDO_AL_MEMBRETE for del_membrete in _MEMBRETE
    ):
        return True
    return len(palabra) >= LETRAS_DE_UN_TROZO and any(
        palabra != entera and (entera.endswith(palabra) or entera.startswith(palabra)) for entera in _TROZOS_DEL_MEMBRETE
    )


#: Lo que el acta pone delante del alumno: «Señor», «Sr.», «Srta.», «Don».
_TRATAMIENTOS_DEL_ALUMNO = ("SENOR", "SENORA", "SENORITA", "SRTA", "SRITA", "SR", "SRA", "DON", "DONA", "BR")
#: A cuántas letras de un tratamiento está su lectura mal hecha: «MENOR»,
#: «TENOR», «JENOR», «VENOR» son SEÑOR. A dos ya hay nombres (DEBORA, SARA).
LETRAS_DE_UN_TRATAMIENTO = 1


def _distancia(una: str, otra: str) -> int:
    """Las letras que cambian de una palabra a otra, contando dos letras cambiadas de sitio como una (Damerau)."""
    filas = [list(range(len(otra) + 1))]
    for i, letra in enumerate(una, 1):
        fila = [i]
        for j, otra_letra in enumerate(otra, 1):
            costo = 0 if letra == otra_letra else 1
            valor = min(filas[-1][j] + 1, fila[j - 1] + 1, filas[-1][j - 1] + costo)
            if i > 1 and j > 1 and letra == otra[j - 2] and una[i - 2] == otra_letra:
                valor = min(valor, filas[-2][j - 2] + 1)
            fila.append(valor)
        filas.append(fila)
    return filas[-1][-1]


#: Cómo leyó la IA el «Sr.», el «Señor» y la «Srta.» de los dos libros
#: manuscritos de Odontología, con mayúscula y sin punto, en palabras que no son
#: nombres (medido el 2026-11-28 en sus 266 actas): «Honor Francisco Romero»,
#: «Alta Dora Bermúdez», «Elinor Nayib Cuse», «Genos Sagoberto Julio»…
_TRATAMIENTOS_MAL_LEIDOS = frozenset({
    "ALTA", "ESTA", "SOTA", "HONOR", "MINOR", "SEURO", "ELINOR", "AUTOR", "GENOS", "SINOS", "SEROS",
})


def parece_tratamiento(palabra: str, conocidas: Collection[str] = ()) -> bool:
    """Si la palabra es «Señor», «Sr.», «Srta.» o como la lee mal la IA, y no un nombre conocido.

    Las lecturas medidas (``_TRATAMIENTOS_MAL_LEIDOS``) y lo que está a una
    letra -- «MENOR», «TENOR», «JENOR», «VENOR», «SENIOR» --; a dos letras ya
    hay nombres: DEBORA de SEÑORA, SARA de SRTA, LEONOR de SEÑOR.
    """
    limpio = re.sub(r"[^A-Z]", "", _plano(palabra))
    if limpio in _TRATAMIENTOS_DEL_ALUMNO or limpio in _TRATAMIENTOS_MAL_LEIDOS:
        return True
    if not limpio or limpio in conocidas or len(limpio) < 4:
        return False
    return any(
        _distancia(limpio, tratamiento) <= LETRAS_DE_UN_TRATAMIENTO
        for tratamiento in ("SENOR", "SENORA", "SENORITA", "SRTA", "SRITA")
    )


def sin_tratamiento(texto: str, conocidas: Collection[str] = ()) -> str:
    """Lo que sigue a «del alumno» sin el tratamiento que va delante del nombre, tal como lo leyó la IA.

    «Señor Luis G. Alvarez», «Honor Francisco Romero Guevara», «menor Jorge
    Herrera», «electo Luis Leone», «Henry: Antonio Lento», «de Tros: Armando
    Alfaro»: la primera palabra es el «Señor» del papel si es un tratamiento o
    se le parece (``parece_tratamiento``); si la IA la escribió en minúscula
    -- un nombre va con mayúscula --; o si lleva el punto o los dos puntos de
    «Sr.» y «Señor:». Nunca un nombre conocido, y sólo si detrás quedan dos
    palabras con mayúscula: «Wulfram Morón Dávila» no pierde su nombre.
    """
    tokens = (texto or "").split()
    quitadas = 0
    while tokens and quitadas < 3:
        primera = tokens[0]
        limpio = re.sub(r"[^A-Z]", "", _plano(primera))
        resto = [t for t in tokens[1:5] if re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ]", "", t)]
        siguen_mayusculas = sum(1 for t in resto if t[:1].isupper()) >= 2
        if limpio in ("DE", "O", "Y", "SU") and siguen_mayusculas and primera[:1].islower():
            # «de su Goraje», «o tenor Juan»: lo que la IA pegó delante del tratamiento.
            tokens, quitadas = tokens[1:], quitadas + 1
            continue
        if not limpio or limpio in conocidas or not siguen_mayusculas:
            break
        if (
            parece_tratamiento(primera, conocidas)
            or (primera[:1].islower() and primera[:1].isalpha())
            or (re.search(r"[.:]$", primera) and len(limpio) >= 2)
        ):
            tokens, quitadas = tokens[1:], quitadas + 1
            continue
        break
    return " ".join(tokens)


def es_nombre_de_persona(nombre: str | None, conocidas: Collection[str] = ()) -> bool:
    """Si lo leído puede ser el nombre de una persona: dos palabras de nombre por lo menos, sin nada del papel.

    Ni el membrete -- «BOLIVAR UNIVERSIDAD», «SIDAD DE CARTAGENA», «CULTAD
    ODONTOLOGIA» --, ni el acta -- «NOTA NO», «OCHO NUMERO» --, ni el
    formulario -- «FECHA DE …» --, ni un tratamiento delante. «X DE CARTAGENA»
    es «Universidad de Cartagena»: el apellido Cartagena va con otros.
    """
    from .nombres import (
        CONECTORES,
        DE_LA_IMAGEN,
        PALABRAS_DE_UNA_PERSONA,
        parece_palabra_de_nombre,
    )

    palabras = [p for p in re.sub(r"[^A-ZÑ ]", " ", _plano(nombre or "").replace("Ñ", "N")).split() if p]
    if not palabras or palabras[0] in CONECTORES:
        return False
    propias = [p for p in palabras if p not in CONECTORES]
    if not 2 <= len(propias) <= PALABRAS_DE_UNA_PERSONA or DE_LA_IMAGEN.intersection(propias):
        return False
    if any(es_palabra_del_papel(p, conocidas) for p in propias) or parece_tratamiento(palabras[0], conocidas):
        return False
    if any(parece_tema_y_no_nombre(p, conocidas) for p in propias):
        # Una cuestión o una asignatura del examen no es nadie: «ORGANOS DE LA
        # FECUNDACION», «BACILO DE KOCH CARACTERES GENERALES» (UPD3859683, 2026-12-07).
        return False
    if len(propias) == 2 and propias[-1] in ("CARTAGENA", "BOLIVAR") and palabras[-2] == "DE":
        return False
    if any(_resto_del_ocr(p) for p in propias):
        # «UAD IL TITULADAL», «ALTO ADM ISA» (UPD3859680 hojas 138 y 172,
        # 2026-12-09): ningún nombre lleva una palabra de dos letras que no sea
        # «Ma.», ni una que sólo tiene la vocal de delante.
        return False
    return all(parece_palabra_de_nombre(p) for p in propias)


#: Las palabras de dos letras que sí van en un nombre: «Ma.» (María).
_DOS_LETRAS_DE_UN_NOMBRE = frozenset({"MA"})


def _resto_del_ocr(palabra: str) -> bool:
    """Si la palabra es un resto del OCR y no de un nombre: dos letras sueltas («IL») o «ADM», sin vocal detrás."""
    return (len(palabra) == 2 and palabra not in _DOS_LETRAS_DE_UN_NOMBRE) or bool(
        re.fullmatch(r"[AEIOU][^AEIOUY]{2,}", palabra)
    )


#: El renglón del número del acta: una o dos palabras cortas y un número --
#: «Nota No 4.», «Pcia Numero 19», «Acta Sumera-7.», «Teta N° 66», «Acta 4 130»
#: --, o un número tras «Nº» o «#».
_RENGLON_DEL_NUMERO = re.compile(r"^\W*(?:[A-Z]{1,9}\W{0,4}){1,2}\d|(?:#|\bN\W{0,2}[O0]?\W{0,3})\s*\d")
#: Cuántas palabras lleva como mucho el renglón del número: el membrete con el
#: cuerpo del acta en un solo renglón -- «República de Colombia … a los 26
#: días…» -- no lo es.
PALABRAS_DEL_RENGLON_DEL_NUMERO = 4


def _es_renglon_del_numero(plano: str) -> bool:
    """Si el renglón de arriba es el número del acta, y no un nombre: «Nota No 4.», «- Acta número - 10 -»."""
    if not re.search(r"\d", plano):
        return False
    palabras = re.findall(r"[A-Z]{2,}", plano)
    if len(palabras) > PALABRAS_DEL_RENGLON_DEL_NUMERO:
        return False
    if re.search(r"(?:#|\bN\W{0,2}[O0]?\W{0,3})\s*\d", plano):
        return True
    return 0 < len(palabras) <= 2 and bool(_RENGLON_DEL_NUMERO.search(plano))


def _es_renglon_del_membrete(plano: str) -> bool:
    """Si el renglón es del membrete: «República de Colombia…», o trae una de sus palabras, bien o mal leída.

    El renglón del número del acta -- «- Acta número 11 -» -- no lo es.
    """
    if _es_renglon_del_numero(plano):
        return False
    if re.match(r"^\W*(?:REPUBLICA|UNIVERSIDAD|FACULTAD)\b", plano):
        return True
    return any(
        palabra in ("REPUBLICA", "COLOMBIA", "DEPARTAMENTO", "DEPTO", "DPTO", "UNIVERSIDAD", "FACULTAD", "ODONTOLOGIA")
        or (
            len(palabra) >= 6
            and (
                palabra.endswith(("LOGIA", "SIDAD"))
                or any(difflib.SequenceMatcher(None, palabra, del_membrete).ratio() >= PARECIDO_AL_MEMBRETE for del_membrete in _MEMBRETE)
            )
        )
        for palabra in re.findall(r"[A-Z]{3,}", plano)
    )


#: Lo que el examen dice antes del alumno: «del alumno», «de la alumna», «al
#: Señor», «del postulante»; y sin «alumno», «del Sr. Jaime Martínez» (1960).
_EL_EXAMINADO_EN_EL_TEXTO = re.compile(
    r"\b(?:DEL\s+ALUMN[OA]|DE\s+LA\s+ALUMNA|AL\s+SENOR|A\s+LA\s+SENORITA|DEL\s+POSTULANTE|DEL\s+SR|DE\s+LA\s+SRTA"
    # Desde 1965: «… al alumno de esta Facultad Sr. Gabriel Pinedo Ramos».
    r"|AL?\s+(?:LA\s+)?ALUMN[OA](?:\s+DE\s+ESTA\s+FACULTAD)?"
    # Al lado de la palabra alumno va casi siempre el alumno (el operador,
    # 2026-12-02): también «el alumno N.», «por el alumno N.», y la palabra
    # como la lee la IA en la letra de 1914, «alunno», «alumuo», «del Alumno:».
    # Y «dol alumno», la «e» que la máquina de 1976 deja como «o» (UPD3859700
    # hoja 128, 2026-12-03). Y «del Alumnio señor <NOMBRE>», con la
    # «i» de más que la IA lee en la letra de 1936 (UPD3859689 hoja 4).
    r"|(?:D[EO]L?|AL?|EL|POR\s+EL|DE\s+LA|A\s+LA)\s+AL[UV][MN][NMU]I?[OA])\b\W{0,3}",
    re.IGNORECASE,
)
#: Las marcas de antes del 2026-12-02, que no necesitan ver la mayúscula del nombre.
_EL_EXAMINADO_DE_SIEMPRE = re.compile(
    r"\b(?:D[EO]L\s+ALUMN[OA]|DE\s+LA\s+ALUMNA|AL\s+SENOR|A\s+LA\s+SENORITA|DEL\s+POSTULANTE|DEL\s+SR|DE\s+LA\s+SRTA"
    r"|AL?\s+(?:LA\s+)?ALUMN[OA](?:\s+DE\s+ESTA\s+FACULTAD)?)\b",
    re.IGNORECASE,
)


def _empieza_por_un_nombre(detras: str) -> bool:
    """Si lo que sigue a la marca empieza por un nombre: sus dos primeras palabras, sin los enlaces, con mayúscula."""
    palabras = [p for p in re.findall(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", detras or "")[:4] if p.upper() not in _ENLACES_DEL_NOMBRE]
    return bool(palabras) and all(p[:1].isupper() for p in palabras[:2])


#: La abreviatura en medio del nombre: «Luis Edo. Torrente», «José Ma. García».
_ABREVIATURA_DEL_NOMBRE = re.compile(r"\b([A-Z][a-z]{1,2})\.\s+(?=[A-Z][a-z])")


def _sin_tildes(texto: str) -> str:
    """El texto sin tildes, con sus mayúsculas y minúsculas: la IA escribe en minúscula el «señor» que lee mal."""
    return unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()


def _alumno_del_texto(texto: str, conocidas: Collection[str] = ()) -> str | None:
    """El nombre del examinado en la frase del acta: «… examen final de grado del alumno Señor NOMBRE.»

    Sin el tratamiento (``sin_tratamiento``) y sólo si es un nombre de persona
    (``es_nombre_de_persona``): «del Sr. Presidente de Tesis» no es el alumno.
    """
    # «del-\nalumno: N.»: el guion del renglón no pega «del» a «alumno»; y en el
    # nombre en mayúsculas, «QUINERO-\nMORALES» son dos apellidos (UPD3859700
    # págs. 108 y 109, 2026-12-02). Lo demás partido por el renglón, junto.
    corrido = re.sub(r"(?i)\b(del|al|el|de\s+los|de\s+las|los|las)-\s+(alumn)", r"\1 \2", _sin_tildes(texto))
    corrido = re.sub(
        r"\b([A-ZÑ]{2,})-\s+([A-ZÑ]{2,})\b",
        lambda hallado: hallado.group(1)
        + (
            ""
            if min(len(hallado.group(1)), len(hallado.group(2))) <= 3
            and not {hallado.group(1), hallado.group(2)} & _ENTERAS_CORTAS_DEL_NOMBRE
            else " "
        )
        + hallado.group(2),
        corrido,
    )
    corrido = re.sub(r"\s+", " ", re.sub(r"(\w)-\s+(\w)", r"\1\2", corrido))
    for marca in _EL_EXAMINADO_EN_EL_TEXTO.finditer(corrido):
        detras = sin_tratamiento(corrido[marca.end() : marca.end() + 160], conocidas)
        # Las marcas nuevas -- «el alumno», «por el alumno» -- también van
        # delante de un verbo: «el alumno sacó la suerte». Sólo valen si detrás
        # va un nombre, con mayúscula (la revisión del 2026-12-02).
        if not _EL_EXAMINADO_DE_SIEMPRE.match(corrido, marca.start()) and not _empieza_por_un_nombre(detras):
            continue
        # La abreviatura no acaba el nombre: «Luis Edo. Torrente S.».
        nombre = _nombre_tras(_plano(_ABREVIATURA_DEL_NOMBRE.sub(r"\1 ", detras)))
        if nombre and es_nombre_de_persona(nombre, conocidas):
            return nombre
        # «… del alumno que finalizó su Internado 1.961/1.962: ALFONSO N. N.»:
        # tras la cláusula y sus dos puntos, el nombre escrito en mayúsculas,
        # aunque la capa del escáner meta renglones sueltos por medio
        # (UPD3859700 pág. 34, 2026-12-02).
        tras = corrido[marca.end() : marca.end() + 260]
        if re.match(r"(?i)\s*que\b", tras) and ":" in tras[:160]:
            en_mayusculas = _NOMBRE_EN_MAYUSCULAS.search(tras[tras.index(":") + 1 :])
            nombre = _plano(en_mayusculas.group(0)).strip() if en_mayusculas else None
            if nombre and es_nombre_de_persona(nombre, conocidas):
                return " ".join(nombre.split())
        # «… al alumno de esta Facultad, señor:» y el nombre a máquina en su
        # renglón, en mayúsculas. La capa sucia rompe la Facultad («P^^
        # cuitad»), lee los dos puntos como una «I» («senorI») y mete por medio
        # las manchas de la hoja («-t Vt f .»): se toma el primer nombre en
        # mayúsculas tras el señor (UPD3859700 hoja 92, 2026-12-04).
        senor = _EL_SENOR_ANTES_DEL_NOMBRE.search(tras[:LETRAS_HASTA_EL_SENOR])
        if senor is not None:
            en_mayusculas = _NOMBRE_EN_MAYUSCULAS.search(tras[senor.end() : senor.end() + LETRAS_HASTA_EL_NOMBRE])
            nombre = _plano(en_mayusculas.group(0)).strip() if en_mayusculas else None
            if nombre and es_nombre_de_persona(nombre, conocidas):
                return " ".join(nombre.split())
    return None


#: El tratamiento que precede al nombre del alumno, en singular: «señor:»,
#: «señorita», con los dos puntos leídos como «I». «Señores» no: es el acta de varios.
_EL_SENOR_ANTES_DEL_NOMBRE = re.compile(r"(?i)\bsen(?:or|ora|orita)I?\b")
#: Hasta dónde detrás de «alumno» puede ir el señor: «de esta Facultad,».
LETRAS_HASTA_EL_SENOR = 60
#: Hasta dónde detrás del señor puede ir el nombre: las manchas de la hoja por medio.
LETRAS_HASTA_EL_NOMBRE = 160


#: Las palabras cortas que son enteras en un nombre: «PAZ- REY», «DE- LA» no se pegan.
_ENTERAS_CORTAS_DEL_NOMBRE = frozenset({
    "DE", "DEL", "LA", "LAS", "LOS", "SAN", "PAZ", "REY", "GIL", "RUA", "LUZ", "SOL", "MAR", "RIO", "ORO", "MAS", "ROA",
})  # fmt: skip
#: Un nombre escrito en mayúsculas: dos a seis palabras, con sus iniciales.
_NOMBRE_EN_MAYUSCULAS = re.compile(r"\b[A-ZÑ]{2,}(?:[ \t]+(?:[A-ZÑ]{2,}|[A-Z]\.)){1,5}\b")


#: Cuál examen es un acta manuscrita: lo que abre su fila y su asunto en el FUID
#: («ACTA DE EXAMEN PREPARATORIO DE GRADO - QUINTO PREPARATORIO - …», lo eligió
#: el operador el 2026-11-04).
PREPARATORIO = "PREPARATORIO"
FINAL = "FINAL"
#: Un acta de examen que no dice cuál: la decide `_los_examenes` por sus vecinas.
SIN_DECIR = ""
#: Cuánto de la frase que abre el acta se mira para saber cuál examen es: el
#: propósito, «con el fin de practicar el quinto examen preparatorio de grado».
LARGO_DEL_PROPOSITO = 300
#: El examen en que se confiere el título: «el examen final de grado», «el
#: examen general de grado», «el título de Doctor en …».
_EXAMEN_FINAL = re.compile(
    r"EXAMEN\s+(?:DE\s+GRADO\s+)?(?:FINAL|GENERAL)|FINAL\s+DE\s+GRADO|(?:TITULO|GRADO)\s+DE\s+DOCTOR"
    r"|MINISTERIO\s+DE\s+LA\s+LEY"
)
#: «el examen de Grado del alumno …»: el examen sin preparatorio (Odontología 1960-1971).
_EXAMEN_DE_GRADO = re.compile(r"\bEXAMEN\s+DE\s+GRADO\b")
#: «se le confirió el título de Odontólogo»: el título de una palabra, sin «Doctor en».
_TITULO_DE_ODONTOLOGO = re.compile(r"(?:TITULO|GRADO)\s+DE\s+(ODONTOLOG[OA])\b")
DOCTOR_EN_ODONTOLOGIA = "DOCTOR EN ODONTOLOGIA"
#: «DOCTOR EN MEDICINA Y GEOGRAFIA», «PODER EN MEDICINA Y CIRUGIA», «ACTO SIN
#: MEDICINA Y CUMBRE», «DOCTOR EN MECANICA Y CIENCIA»: la IA lee mal la letra a
#: mano, y el título que confiere el examen final de la Facultad de Medicina es
#: uno solo, «en Medicina y Cirugía».
_EN_MEDICINA_Y = re.compile(r"^(?:\w+\s+){0,2}MEDICINA\s+Y\s+\w+$|^(?:\w+\s+)?EN\s+\w+\s+Y\s+\w+$")
DOCTOR_EN_MEDICINA = "DOCTOR EN MEDICINA Y CIRUGIA"


def examen_de_grado(texto: str) -> str | None:
    """Cuál examen es un acta manuscrita de 1924-1946: «PREPARATORIO», «FINAL», o ``None`` si no lo es.

    Lo dice la frase que abre el acta -- «con el fin de practicar el quinto
    examen preparatorio», «… el examen final de grado» -- o el renglón de
    arriba, «(5º Preparatorio)». Se mira primero el comienzo: un acta final
    puede nombrar los preparatorios más abajo.

    Un acta de grado con su número -- «ACTA DE GRADO No. 03 … se reunió el
    Consejo Examinador» -- y la constancia que copia una de 1961 hablan igual,
    y no son actas de examen: conservan su número.
    """
    plano = _plano_del_examen(texto)
    abre = _EXAMEN_ANTIGUO.search(plano)
    # O su cabeza: «Acta N° 26 / República de Colombia…» aunque la frase no se
    # lea, «tan la ciudad de Cartagena» (Odontología 1952-1965, 2026-11-28).
    por_su_cabeza = abre is None and es_cabeza_de_examen(texto)
    if (not abre and not por_su_cabeza) or apertura(texto) is not None or constancia(texto) is not None:
        return None
    if es_acta_del_consejo_directivo(texto):
        # La copia del acta del Consejo Directivo de 1980 -- «ACTA No. 807» y
        # el membrete de la Universidad -- gradúa a su alumno: no es un examen.
        return None
    if "PREPARATORI" in plano[: (abre.end() if abre else 0) + LARGO_DEL_PROPOSITO]:
        return PREPARATORIO
    if _EXAMEN_FINAL.search(plano) or _TITULO_ANTIGUO.search(plano):
        return FINAL
    if "PREPARATORI" in plano:
        return PREPARATORIO
    # «el Jurado Examinador para verificar el examen de Grado del alumno…»
    # (Odontología, desde 1960) y «el título de Odontólogo»: el examen de grado
    # sin preparatorio es el que confiere el título (2026-11-27).
    if _EXAMEN_DE_GRADO.search(plano) or _TITULO_DE_ODONTOLOGO.search(plano):
        return FINAL
    # Sin nada que lo diga no se adivina: «final» por descarte ponía siete
    # preparatorios de UPD3859999 entre los finales.
    return SIN_DECIR


#: «1ª furiporatorio», «examen de tercer fuejaroztor al grado»: la IA lee mal
#: «Preparatorio» en algunas manos (UPD3859999). Detrás de un ordinal o de
#: «examen», una palabra con «TOR» que se le parece lo es. Sola no:
#: «Laboratorio» se le parece igual.
_PREPARATORIO_MAL_LEIDO = re.compile(
    r"\b((?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO|SEPTIMO|OCTAVO)O?|EXAMEN|[1-8]\s?(?:ER|O|A)?)"
    r"(\W{1,3})([A-Z]{7,14})\b"
)
PARECIDO_DEL_PREPARATORIO = 0.5


def _plano_del_examen(texto: str) -> str:
    """El texto del acta manuscrita en mayúsculas, sin palabras partidas y con «PREPARATORIO» legible."""

    def legible(hallado: re.Match[str]) -> str:
        palabra = hallado.group(3)
        if (
            palabra.startswith("PREPARATORI")
            # «SUPLETORIO», «SUPLITORIO», «SUFLETORIO» se parecen a PREPARATORIO
            # y no lo son: el supletorio salía preparatorio (UPD3859689, 2026-12-03).
            or re.match(r"SU[PF]L", palabra)
            or "TOR" not in palabra
            or difflib.SequenceMatcher(None, palabra, "PREPARATORIO").ratio() < PARECIDO_DEL_PREPARATORIO
        ):
            return hallado.group(0)
        return f"{hallado.group(1)}{hallado.group(2)}PREPARATORIO"

    return _PREPARATORIO_MAL_LEIDO.sub(legible, _sin_cortes(_plano(texto)))


def titulo_del_examen(examen: str | None, titulo: str | None) -> str | None:
    """El título de un acta de examen como va al FUID; fuera de un examen, el mismo.

    Del preparatorio, cuál: «QUINTO EXAMEN PREPARATORIO DE GRADO», también de
    «5º PREPARATORIO». Sin el ordinal no dice cuál, y queda por leer: la IA
    devolvía «EXAMEN PREPARATORIO DE GRADO» y le ganaba a la regla, que sí
    leía «PRIMER». Del final, el que se confirió, con la última palabra que la
    IA lee mal llevada a DOCTOR EN MEDICINA Y CIRUGIA.
    """
    if not titulo or examen is None:
        return titulo
    plano = " ".join(re.sub(r"[^A-Z0-9 ]", " ", _plano(titulo)).split())
    if examen == PREPARATORIO and "PREPARATORI" in plano:
        cual = _PREPARATORIO.search(plano)
        if cual:
            return f"{cual.group(1)} EXAMEN PREPARATORIO DE GRADO"
        de_arriba = _PREPARATORIO_DE_ARRIBA.search(plano)
        if de_arriba and de_arriba.group(1) in _ORDINALES:
            return f"{_ORDINALES[de_arriba.group(1)]} EXAMEN PREPARATORIO DE GRADO"
        return None
    # Sin la cola de la frase ni los signos que el OCR no supo leer: «PODER EN
    # MEDICINA Y CIRUGIA? al Señor…».
    limpio = " ".join(re.sub(r"[^A-Z ]", " ", _plano(titulo_limpio(titulo) or titulo)).split())
    if any(len(palabra) >= 8 and _parecida(palabra, "ODONTOLOGIA") for palabra in limpio.split()):
        # Los exámenes de Odontología de 1952-1971: «Doctor en Odontología», o
        # «Odontólogo» a secas. Antes caían en el «Doctor…» de la Medicina, que
        # es el único título de la caja 3362 (2026-11-27).
        return DOCTOR_EN_ODONTOLOGIA if limpio.startswith("DOCTOR") or " EN " in f" {limpio} " else "ODONTOLOGO"
    if _EN_MEDICINA_Y.match(limpio) or "MEDICINA" in limpio or limpio.startswith("DOCTOR"):
        # «DOCTOREN», «MEDICINA», «DOCTOR EN MEDICINA»: el título cortado.
        # Siempre «DOCTOR»: la IA leyó «Doctora» en el acta de Gabriel R. Lago
        # Arroyo (UPD3860000, 1944), y el título es el mismo.
        return DOCTOR_EN_MEDICINA
    return titulo


#: Un renglón que es sólo un número: «1», «297», «# 44».
_NUMERO_SOLO = re.compile(r"^\W{0,3}(\d{1,3})\W{0,2}$")
#: Donde empieza el acta manuscrita, en el texto con sus mayúsculas y renglones.
_COMIENZO_DEL_ACTA = re.compile(
    r"\bEn\s+(?:la\s+[cu]\w{3,5}d\s+de\s+|el\s+\w{6,10}\s+de\s+la\s+Universidad\s+de\s+)?Cartagena", re.IGNORECASE
)


def folio_del_texto(texto: str) -> int | None:
    """El número impreso del libro manuscrito en la esquina de la hoja, del texto que leyó la IA.

    La IA lee la página entera y arriba, antes de «En la ciudad de Cartagena»,
    trae el número del libro -- «1», «297» -- y después la foliación del
    archivista -- «1/V», «149», «82 / V» --. Es el primero que va solo en su
    renglón. El folio que eligió el operador para desde y hasta (2026-11-04).
    """
    cabeza = _COMIENZO_DEL_ACTA.split(texto, maxsplit=1)[0]
    for renglon in cabeza.splitlines():
        numero = _NUMERO_SOLO.match(renglon.strip())
        if numero and "/" not in renglon and int(numero.group(1)) > 0:
            return int(numero.group(1))
    return None


def es_acta_de_examen(acta: object) -> bool:
    """Si el encabezado de una fila es el de un acta de examen: «ACTA DE EXAMEN … DE GRADO»."""
    return str(acta or "").startswith("ACTA DE EXAMEN ")


#: «Acta No 132», «Acta Nº 203», «Acta No. 1»: el número del acta de examen de
#: Odontología, arriba de la hoja (1952-1971). Los de 1924-1946 no lo traen.
_NUMERO_DEL_EXAMEN = re.compile(r"\bACTA\W{0,3}N\W{0,2}[O0]?\W{0,3}(\d{1,4})\b")
#: Y como lo lee la IA de la letra a mano (2026-11-28): la palabra «Acta» --
#: «Nota», «Pcia», «Asta», «Teta», «Acto», «Actu», «Reta», «Data» -- o
#: «Número» -- «Sumero», «Sumera» -- delante del número, o «Nº» y «#».
_PALABRA_DEL_NUMERO_DEL_EXAMEN = re.compile(
    r"\b(?:[A-Z]{0,2}(?:CT|ST|OT|CI|ET|AT)[AOUE]|N\W{0,2}[O0]|[NS]UMER[OA]|NUM|NRO)\b|#"
)
#: La palabra «Acta» o «Número» del renglón del número, sin el «Nº» suelto: el
#: «Resolución No.» de una resolución no abre un examen.
_ACTA_DEL_RENGLON = re.compile(r"\b[A-Z]{0,2}(?:CT|ST|OT|CI|ET|AT)[AOUE]\b|\b[NS]UMER[OA]\b")
#: Cuántos renglones de arriba se miran para la cabeza del examen.
RENGLONES_DE_LA_CABEZA = 8


def es_cabeza_de_examen(texto: str) -> bool:
    """Si la hoja abre un examen de Odontología por su cabeza: el número del acta y, debajo, el membrete.

    «Acta N° 26.- / República de Colombia - Departamento de Bolívar - …»: aunque
    la IA lea «tan la ciudad de Cartagena», «Cu la ciudad», «En su ciudad» o «En
    la Universidad de Cartagena», y el examen no se reconozca por su frase. En
    los dos libros de 1952-1965, diecinueve actas quedaban pegadas a la de
    delante (2026-11-28).
    """
    renglones = [renglon for renglon in (texto or "").splitlines() if renglon.strip()][:RENGLONES_DE_LA_CABEZA]
    for indice, renglon in enumerate(renglones):
        plano = _plano(renglon)
        if _es_renglon_del_numero(plano) and _ACTA_DEL_RENGLON.search(plano):
            return any(_es_renglon_del_membrete(_plano(otro)) for otro in renglones[indice + 1 : indice + 4])
    return False


def _es_un_anio_del_libro(numero: str) -> bool:
    """Si la cifra es un año de los libros (1800-1999): «1959» no es el acta 1959."""
    return bool(re.fullmatch(r"1[89]\d\d", numero))


def numero_del_examen(texto: str) -> str | None:
    """El número del acta de examen, de lo que va antes de «En … Cartagena»; ``None`` si no lo trae.

    En el renglón del número (``_es_renglon_del_numero``), lo que va detrás de
    «Acta», «Número», «Nº» o «#», como lo lee la IA: «Nota No 4.» es la 4,
    «Pcia Numero 19» la 19, «Acta # 13-1.» la 131. Si el «Nº» se leyó como
    cifra -- «Acta 4 130», «Acto 70.127», «Acta 76. 218» --, es la última
    cifra del renglón. Lo que queda mal -- «Acta No. 1520» por la 152 -- lo
    corrige la serie del libro (``numero_de_la_serie``, 2026-11-28).
    """
    cabeza = _COMIENZO_DEL_ACTA.split(texto or "", maxsplit=1)[0]
    hallado = _NUMERO_DEL_EXAMEN.search(_plano(cabeza))
    if hallado and hallado.group(1).strip("0"):
        return hallado.group(1)
    for renglon in cabeza.splitlines():
        plano = _plano(renglon)
        if _es_renglon_del_membrete(plano):
            break
        palabra = _PALABRA_DEL_NUMERO_DEL_EXAMEN.search(plano)
        if palabra is None or not _es_renglon_del_numero(plano):
            continue
        detras = re.sub(r"(\d)\s*-\s*(\d)", r"\1\2", plano[palabra.start() :])
        # El año no es el número del acta, aunque vaya con punto de miles: «# - Año de 1.959.-»,
        # con el «#» del título que pone el OCR, daba el acta 959 (UPD3859688, 2026-12-10).
        detras = re.sub(r"(?<!\d)(1)\.([89]\d\d)(?!\d)", r"\1\2", detras)
        grupos = [grupo for grupo in re.findall(r"\d+", detras.split("/")[-1] if "/" in detras else detras) if not _es_un_anio_del_libro(grupo)]
        if grupos and grupos[-1].strip("0") and len(grupos[-1]) <= 4:
            return grupos[-1]
    return None


#: Cuántas actas seguidas, de uno en uno, hacen falta en cada punta de un
#: hueco de la serie para darle a cada acta del hueco su número.
ACTAS_QUE_FIJAN_LA_SERIE = 2


def _mas_larga_creciente(enteros: Sequence[int | None]) -> list[int]:
    """Las posiciones de la serie creciente más larga de los números leídos: los que cuadran entre sí."""
    colas: list[int] = []  # la posición del último de la mejor serie de cada largo
    previo: dict[int, int | None] = {}
    for indice, valor in enumerate(enteros):
        if valor is None:
            continue
        bajo, alto = 0, len(colas)
        while bajo < alto:
            medio = (bajo + alto) // 2
            if enteros[colas[medio]] < valor:  # type: ignore[operator]
                bajo = medio + 1
            else:
                alto = medio
        previo[indice] = colas[bajo - 1] if bajo else None
        if bajo == len(colas):
            colas.append(indice)
        else:
            colas[bajo] = indice
    serie: list[int] = []
    actual = colas[-1] if colas else None
    while actual is not None:
        serie.append(actual)
        actual = previo[actual]
    return serie[::-1]


def _seguidos_de_una_vecina(enteros: Sequence[int | None]) -> list[int | None]:
    """Los números que van seguidos de la anterior o de la siguiente acta (la 8 tras la 7, o antes de la 9); los demás, ``None``."""
    return [
        valor
        if valor is not None
        and (
            (indice > 0 and enteros[indice - 1] == valor - 1)
            or (indice + 1 < len(enteros) and enteros[indice + 1] == valor + 1)
        )
        else None
        for indice, valor in enumerate(enteros)
    ]


def _se_parece_al_numero(leido: int | None, esperado: int) -> bool:
    """Si lo leído puede ser ese número mal leído: nada, «1520» que lo lleva dentro (152), o una cifra cambiada (43, 73)."""
    if leido is None:
        return True
    texto, otro = str(leido), str(esperado)
    return otro in texto or (len(texto) == len(otro) and sum(a != b for a, b in zip(texto, otro, strict=True)) == 1)


def numeros_de_la_serie(numeros: Sequence[str | None], *, hueco_de_una: bool = False) -> list[str | None]:
    """Los números de las actas de un libro, con el que se leyó mal llevado al de su serie; ``None`` donde no se cambia.

    Los exámenes de Odontología van numerados de uno en uno: la 151, la 152, la
    153. La IA lee «Acta No. 1520» -- el punto, un cero --, «Acta 4254.» -- el
    «Nº» como un 4 --, «Acta 49» por la 9, y una mano de 1958 escribe el 7 como
    un 4: «40», «42», «43», «44», «45» por 70, 72, 73, 74, 75, seguidos.

    La serie la fijan los números que cuadran entre sí: la creciente más larga
    de lo leído. Entre dos de ellos, si caben justas las actas del hueco --
    la 71 y la 77 con cinco actas en medio --, cada una es la que le toca, si
    lo leído se le parece (``_se_parece_al_numero``) o no se leyó. En las
    puntas del libro, la serie sigue si sus ``ACTAS_QUE_FIJAN_LA_SERIE`` actas
    van de uno en uno. Lo que no cabe justo se queda: el libro puede repetir
    o saltar un número de verdad («Acta #141» dos veces, 1952-1959).

    Con ``hueco_de_una``, el acta sola entre la 3 y la 5 es la 4 aunque lo
    leído no se le parezca. Entre dos números fijos que dejan sitio justo para
    una no cabe otra; ni en un hueco donde otra acta ya trae el suyo: en «3,
    11, 5, ?, 7» la 5 confirma que la «11» es la 4 («Acta # 4.», UPD3859712,
    1963). Y la serie
    la fijan sólo los números que van seguidos de una vecina (la 2 y la 3, la 8
    y la 9): entre «2, 3, 44, 5, 46, 4, 8, 9» la creciente más larga empata
    entre «2, 3, 5, 8» y «2, 3, 4, 8», y la segunda deja sin corregir el hueco.
    """
    enteros = [int(n) if n and n.isdigit() else None for n in numeros]
    corregidos: list[str | None] = [None] * len(numeros)
    fijos = _mas_larga_creciente(_seguidos_de_una_vecina(enteros) if hueco_de_una else enteros)

    def poner(indice: int, esperado: int, *, sin_parecido: bool = False) -> None:
        if esperado > 0 and enteros[indice] != esperado and (
            sin_parecido or _se_parece_al_numero(enteros[indice], esperado)
        ):
            corregidos[indice] = str(esperado)

    for antes, despues in zip(fijos, fijos[1:], strict=False):
        huecos = despues - antes - 1
        if huecos and enteros[despues] - enteros[antes] - 1 == huecos:  # type: ignore[operator]
            # El hueco de una sola, o uno donde otra acta ya trae el número que
            # le toca («3, 11, 5, ?, 7»: la 5 confirma que la «11» es la 4).
            confirmado = huecos == 1 or any(
                enteros[antes + paso] == enteros[antes] + paso  # type: ignore[operator]
                for paso in range(1, huecos + 1)
            )
            for paso in range(1, huecos + 1):
                poner(antes + paso, enteros[antes] + paso, sin_parecido=hueco_de_una and confirmado)  # type: ignore[operator]
    if len(fijos) > ACTAS_QUE_FIJAN_LA_SERIE:
        primero, segundo = fijos[0], fijos[ACTAS_QUE_FIJAN_LA_SERIE - 1]
        if enteros[segundo] - enteros[primero] == segundo - primero:  # type: ignore[operator]
            for indice in range(primero):
                poner(indice, enteros[primero] - (primero - indice))  # type: ignore[operator]
        penultimo, ultimo = fijos[-ACTAS_QUE_FIJAN_LA_SERIE], fijos[-1]
        if enteros[ultimo] - enteros[penultimo] == ultimo - penultimo:  # type: ignore[operator]
            for indice in range(ultimo + 1, len(enteros)):
                poner(indice, enteros[ultimo] + (indice - ultimo))  # type: ignore[operator]
    return corregidos


#: El número con que empieza la serie de un año: el libro que numera sus
#: sesiones desde 1 cada enero puede no traer legible la 1 («Año de 1.962» la
#: reemplaza), y empieza en la 2.
PRIMERAS_DEL_ANIO = 2


def numeros_por_series_anuales(
    numeros: Sequence[str | None], anios: Sequence[int | None]
) -> list[str | None]:
    """Los números de las sesiones de un libro de consejo llevados a su serie, que empieza otra vez cada año.

    UPD3859712, Consejo Directivo de Medicina 1960-1963, a mano: el secretario
    numera desde 1 cada enero, escribe «Acta # 4» y el «#» se lee como cifra
    («44», «46») o como letra («Acta f 4», «A 6»), y su 7 parece un 4 (la 27
    sale «24», la 24 «21»). La IA y el OCR dicen lo mismo y se equivocan juntos.

    El libro se parte en series donde el número baja -- a la 1 o la 2, o con el
    año de la fecha que sube --, y cada serie se corrige con
    ``numeros_de_la_serie`` (con ``hueco_de_una``): el acta entre dos números
    que dejan sitio justo para ella es la que falta. Lo que no cabe justo se
    queda como se leyó. ``None`` donde no se cambia.
    """
    corregidos: list[str | None] = []
    for desde, hasta in _series_del_libro(numeros, anios):
        corregidos.extend(numeros_de_la_serie(numeros[desde:hasta], hueco_de_una=True))
    return corregidos


def _series_del_libro(numeros: Sequence[str | None], anios: Sequence[int | None]) -> list[tuple[int, int]]:
    """Dónde empieza y acaba cada serie del libro: donde la numeración vuelve a empezar."""
    enteros = [int(n) if n and n.isdigit() else None for n in numeros]
    cortes = [0]
    previo: int | None = None
    anio_previo: int | None = None
    for indice, (numero, anio) in enumerate(zip(enteros, anios, strict=True)):
        sube_el_anio = anio is not None and anio_previo is not None and anio > anio_previo
        if previo is not None and indice > cortes[-1]:
            # Baja a la 1 o la 2, o baja con el año que sube; o, con el año que
            # sube, no se leyó o repite la anterior («Lectura del Acta #31»).
            baja = numero is not None and numero < previo and (numero <= PRIMERAS_DEL_ANIO or sube_el_anio)
            if baja or (sube_el_anio and (numero is None or numero <= previo)):
                cortes.append(indice)
        if numero is not None:
            previo = numero
        if anio is not None:
            anio_previo = anio
    cortes.append(len(numeros))
    return list(zip(cortes, cortes[1:], strict=False))


def sospechosas_de_anuladas(numeros: Sequence[str | None], anios: Sequence[int | None]) -> list[int]:
    """Las sesiones que pueden estar anuladas a mano: las que repiten número en su serie y la anterior a cada una.

    El secretario de UPD3859712 tachó con una X el Acta 7 y el Acta 8 de 1961
    (págs. 74-81), escribió «Anulada» en diagonal y las reescribió en limpio
    (82-90): el libro trae «6, 7, 8, 7, 8». El OCR no ve la palabra y leyó «6,
    7, 8, 6, 8». Con el número ya corregido por su serie
    (``numeros_por_series_anuales``), lo que sigue repitiendo número es la
    anulada o su copia, y la anulada puede ir justo antes de la repetida (la 7,
    antes de la 8). Sólo esas se miran enteras, con la IA: en el libro de 76
    actas, seis hojas.
    """
    corregidos = [c or n for c, n in zip(numeros_por_series_anuales(numeros, anios), numeros, strict=True)]
    sospechosas: set[int] = set()
    for desde, hasta in _series_del_libro(numeros, anios):
        vistas = Counter(n for n in corregidos[desde:hasta] if n and n.isdigit())
        for indice in range(desde, hasta):
            numero = corregidos[indice]
            if numero and vistas[numero] > 1:
                sospechosas.update(i for i in (indice - 1, indice) if i >= desde)
    return sorted(sospechosas)


#: «QUINTO EXAMEN PREPARATORIO DE GRADO» en el asunto: «QUINTO PREPARATORIO».
_EL_PREPARATORIO = re.compile(r"^(\w+) EXAMEN PREPARATORIO")


def especialidad_del_examen(titulo: str | None) -> str | None:
    """Lo que va tras el nombre en el asunto de un examen: el título conferido o cuál preparatorio fue.

    El estándar único de la Universidad (2026-11-27): «NOMBRE - DOCTOR EN
    ODONTOLOGIA» en el examen final y «NOMBRE - QUINTO PREPARATORIO» en el
    preparatorio, como cualquier persona: «NOMBRE - ESPECIALIDAD».
    """
    if not titulo:
        return None
    preparatorio = _EL_PREPARATORIO.match(titulo)
    if preparatorio:
        return f"{preparatorio.group(1)} PREPARATORIO"
    # El examen con su nombre oficial y su materia en su bloque: «HABILITACION
    # EN EL CURSO DE HIGIENE» es «EXAMEN DE HABILITACION - HIGIENE» (2026-12-14).
    if (examen := tipo_y_materia_del_examen(titulo)) is not None:
        tipo, materia = examen
        return f"{tipo} - {materia}" if materia else tipo
    return titulo


def asunto_del_examen(
    nombre: str | None,
    titulo: str | None,
    *,
    acta: str | None = None,
    numero: str | None = None,
    folio: object = None,
    fecha: str | None = None,
    paginas: tuple[object, object] | None = None,
    libro: str | None = None,
    nombre_seguro: bool = True,
) -> str:
    """«JESUS MARIA BARRIOS - QUINTO PREPARATORIO», «FRANCISCO LOPEZ LOPEZ - DOCTOR EN ODONTOLOGIA»: el PDF y el asunto de un examen.

    Reemplaza al de 2026-11-04, «ACTA DE EXAMEN PREPARATORIO DE GRADO - QUINTO
    PREPARATORIO - NOMBRE»: el operador pidió el 2026-11-27 un solo estándar
    para todo lo de la Universidad. Sin nombre leído a la perfección, el
    número del acta, su título y su fecha -- «ACTA No. 38 - DOCTOR EN
    ODONTOLOGIA - 20-05-1953» -- o su folio (``identificador_del_acta``,
    2026-11-28): ningún PDF sin algo que lo identifique.
    """
    return asunto_del_graduado(
        nombre,
        especialidad_del_examen(titulo),
        acta=acta,
        numero=numero,
        folio=folio,
        fecha=fecha,
        paginas=paginas,
        libro=libro,
        nombre_seguro=nombre_seguro,
        examen=True,
    )


#: Lo que Windows no admite en el nombre de un archivo.
_NO_VALE_EN_UN_NOMBRE = re.compile(r'[<>:"/\\|?*]+')
#: Lo que lleva detrás el acta anulada, en su encabezado y en su nombre.
ANULADA = "ANULADA"
#: El número del acta en su encabezado: «ACTA DE GRADO No. 03», «ACTA DE GRADO No. 01/05».
_NUMERO_EN_EL_ENCABEZADO = re.compile(r"\bNo\.\s*(\S+)")


def _leido(valor: object) -> str | None:
    texto = str(valor if valor is not None else "").strip()
    return texto if texto and texto != "N/A" else None


def sin_tildes(texto: str) -> str:
    """El texto sin tildes ni diéresis, con su Ñ: «ODONTÓLOGO» es ODONTOLOGO, como el resto de los nombres."""
    guardada = (texto or "").replace("Ñ", "\0").replace("ñ", "\1")
    plano = unicodedata.normalize("NFD", guardada)
    plano = "".join(letra for letra in plano if not unicodedata.combining(letra))
    return plano.replace("\0", "Ñ").replace("\1", "ñ")


def identificador_del_acta(
    titulo: str | None,
    *,
    numero: str | None = None,
    folio: object = None,
    cedula: str | None = None,
    fecha: str | None = None,
    paginas: tuple[object, object] | None = None,
    libro: str | None = None,
    examen: bool = False,
) -> str:
    """El nombre de un acta cuyo graduado no se leyó a la perfección: lo que la identifica, nunca un nombre genérico.

    La regla del operador (2026-11-28): «lo importante es llevar siempre en el
    nombre del documento un parámetro identificador único, no un nombre
    genérico como "ACTA DE GRADO" sola». En su orden:

    * el número del acta, su título y su fecha: «ACTA No. 38 - DOCTOR EN
      ODONTOLOGIA - 20-05-1953»;
    * sin número, el folio del libro, «ACTA FOLIO 73 - … - fecha», o la cédula,
      «ACTA DE GRADO - ODONTOLOGO - 50850614 - fecha»;
    * y como último recurso, el libro y sus páginas: «ACTAS DE GRADO 1952 -
      1959 - PAGINAS 261-262».

    El acta de grado a máquina lleva además la cédula: el número es el de su
    ceremonia, «ACTA DE GRADO No. 03» en la hoja de cada graduado, y no la
    distingue; sin cédula, sus páginas. El examen manuscrito lleva su propio
    número: con él basta.
    """
    numero, cedula, fecha = _leido(numero), _leido(cedula), _leido(fecha)
    folio = _leido(folio)
    if folio is not None and str(folio).strip() in ("0", "00", "000"):
        # «ACTA FOLIO 0»: un folio cero no es un folio (UPD3859700, 2026-11-30).
        folio = None
    desde, hasta = paginas if paginas else (None, None)
    de_paginas = f"PAGINAS {desde}-{hasta}" if _leido(desde) and _leido(hasta) else None
    propio = bool(titulo) and str(titulo).startswith(TITULOS_QUE_NO_SON_DE_GRADO)
    if propio:
        # El Jurado de Tesis y la posesión sin su persona: lo que el papel dice
        # de él -- su número, su cargo, su cédula, su fecha, su folio --, y sus
        # páginas sólo si no dice nada más. Nunca «POSESION DEL CARGO DE
        # PROFESOR - 22-09-1936 - PAGINAS 15-15»: el operador, 2026-12-07,
        # «todo debería estar anclado al papel y ser lógico». La que quedó en
        # blanco lo dice: «… - SIN DILIGENCIAR».
        en_blanco = str(titulo).endswith(SIN_DILIGENCIAR)
        titulo = str(titulo).removesuffix(SIN_DILIGENCIAR).strip()
        if str(titulo).startswith(ACTA_DE_JURADO_DE_TESIS):
            cabeza = [f"{ACTA_DE_JURADO_DE_TESIS} No. {numero}" if numero else str(titulo)]
        elif numero:
            cargo = str(titulo).removeprefix(f"{POSESION_DEL_CARGO} DE ").removeprefix(DILIGENCIA_DE_POSESION).strip()
            cabeza = [f"{DILIGENCIA_DE_POSESION} No. {numero}", *([cargo] if cargo else [])]
        else:
            cabeza = [str(titulo)]
        de_folio = f"FOLIO {folio}" if folio and not numero else None
        datos = [d for d in (cedula, fecha, de_folio) if d]
        if en_blanco:
            return " - ".join([*cabeza, *datos, SIN_DILIGENCIAR])
        return " - ".join([*cabeza, *(datos or ([de_paginas] if de_paginas else []))])
    if numero:
        cabeza = f"ACTA No. {numero}"
    elif folio:
        cabeza = f"ACTA FOLIO {folio}"
    elif examen and titulo:
        # El examen sin número ni folio: lo que fue y de cuándo, «PRIMER
        # PREPARATORIO - 16-06-1913», nunca «ACTA DE EXAMEN DE GRADO» (el
        # operador, 2026-11-30: sin nombres genéricos); sus páginas, sólo si
        # el papel no dice cuándo (2026-12-07: «anclado al papel y lógico»).
        return " - ".join([titulo, *([fecha] if fecha else [de_paginas] if de_paginas else [])])
    elif cedula or fecha:
        cabeza = "ACTA DE EXAMEN DE GRADO" if examen else ROTULO
    else:
        # Nada del acta la distingue: el libro y sus páginas.
        partes = [libro or ("ACTA DE EXAMEN DE GRADO" if examen else ROTULO), *([titulo] if titulo and not libro else [])]
        return " - ".join([*partes, *([de_paginas] if de_paginas else [])])
    partes = [cabeza, *([titulo] if titulo else []), *([] if examen else [cedula] if cedula else []), *([fecha] if fecha else [])]
    # Lo que no basta para distinguirla: el número de la ceremonia sin cédula
    # ni fecha, o el examen sin número, folio ni fecha. Con algo del papel que
    # la distinga, nunca sus páginas (el operador, 2026-12-07).
    if de_paginas and not fecha and ((not examen and not cedula) or (examen and not (numero or folio))):
        partes.append(de_paginas)
    return " - ".join(partes)


def asunto_del_graduado(
    nombre: str | None,
    titulo: str | None,
    *,
    acta: str | None = None,
    cedula: str | None = None,
    numero: str | None = None,
    folio: object = None,
    fecha: str | None = None,
    paginas: tuple[object, object] | None = None,
    libro: str | None = None,
    nombre_seguro: bool = True,
    examen: bool = False,
) -> str:
    """«MARTHA LUCIA HERRERA VILLAMIZAR - ENFERMERA»: el nombre del PDF del graduado y su asunto en el FUID.

    Son el mismo texto -- lo pidió el operador el 2026-11-05: «que el nombre
    del PDF sea el mismo que vaya en el FUID», el nombre y la especialidad --,
    y por eso los dos salen de aquí. El número del acta y la cédula ya no van
    en él: tienen sus columnas en el FUID, desde y hasta.

    Del nombre, sólo lo que puede ser un nombre: una palabra imposible --
    «MSCSDSS», «AAAAANONO» -- no va ni al archivo ni al inventario, ni el
    membrete -- «BOLIVAR UNIVERSIDAD» -- ni el número del acta -- «NOTA NO» --
    (``es_nombre_de_persona``). Sin nombre, o con uno que no se leyó a la
    perfección (``nombre_seguro``), lo que identifica el acta
    (``identificador_del_acta``): nunca un nombre genérico (2026-11-28). El
    acta anulada lo dice al final: «… - ANULADA».
    """
    from .nombres import clave, parece_palabra_de_nombre

    acta = _leido(acta)
    anulada = bool(acta) and str(acta).rstrip().endswith(ANULADA)
    # Un título revuelto -- «POR MEDICO DE LA UNIVERSIDAD», «FLODNEY
    # ENRIODONTOLOGO» -- dice que esa hoja se leyó mal: el nombre de al lado
    # tampoco se cree -- «CECIUA ERCE», «UONIS ESTSR» -- y el PDF va por su
    # cédula o su número (1980-1984 TOMO I pág. 38, 1985-1987 TOMO I págs. 15 y
    # 40, medido el 2026-11-28 con la capa de texto). Se mira en lo leído, antes
    # de descartarlo como título: «POR MEDICO DE LA UNIVERSIDAD» ya no lo es.
    # El cargo de una posesión no es un título de grado: «POSESION DEL CARGO DE
    # PRACTICANTE INTERNO POR CONCURSO» lleva su «POR» de verdad, y tomarlo
    # por revuelto tiraba la persona leída -- el PDF salía con el nombre del
    # libro y sus páginas (UPD3859678 hojas 87 a 155, 2026-12-07) --.
    revuelto = (
        bool(titulo)
        and not str(titulo).startswith(TITULOS_QUE_NO_SON_DE_GRADO)
        and _DEL_GRADO.search(_plano(titulo or "")) is not None
        and titulo_revuelto(titulo)
    )
    # Lo que no es un título no va en el nombre: «SOLEMNE», «FECHA LO DE
    # ABOSTO», la raya del formulario leída como letras (2026-11-28).
    leido_como_titulo = titulo
    titulo = titulo if es_un_titulo(titulo) else None
    if revuelto:
        nombre_seguro = False
        titulo = "ODONTOLOGO" if "ODONTOLOG" in _plano(leido_como_titulo or "") else None
    from .nombre_con_identificador import es_nombre_simple

    limpio = " ".join(palabra for palabra in (nombre or "").split() if parece_palabra_de_nombre(clave(palabra)))
    # Lo que la regla general no tiene por el nombre de una persona tampoco
    # nombra el PDF: «ALVARO AL», «BEATRIZ DEL ODONTOUDGO» -- el título mal
    # leído dentro del nombre -- van por su número y su cédula (1985-1987
    # TOMO I, medido el 2026-11-28, ``nombre_con_identificador``).
    if limpio and nombre_seguro and es_nombre_de_persona(limpio) and not es_nombre_simple(limpio):
        # La persona nunca va sola: sin el título, lo que el papel dice que es
        # (el operador, 2026-12-09: «andas agregando el nombre al documento
        # sin saber el tipo de documento o formato», UPD3859701).
        partes = [limpio, titulo or lo_que_es_el_papel(acta, libro=libro, examen=examen)]
    elif acta and not str(acta).startswith("ACTA"):
        # Lo que no es un acta -- la constancia de calificaciones de un alumno,
        # «CALIFICACIONES» -- conserva su rótulo, con su cédula o sus páginas.
        desde, hasta = paginas if paginas else (None, None)
        partes = [str(acta), *([cedula] if cedula else [f"PAGINAS {desde}-{hasta}"] if _leido(desde) and _leido(hasta) else [])]
    else:
        del_encabezado = _NUMERO_EN_EL_ENCABEZADO.search(str(acta or ""))
        numero = numero or (del_encabezado.group(1) if del_encabezado else None)
        if numero and numero.upper() == ANULADA:
            numero = None
        partes = [
            identificador_del_acta(
                titulo, numero=numero, folio=folio, cedula=cedula, fecha=fecha, paginas=paginas, libro=libro, examen=examen
            )
        ]
    if anulada:
        partes.append(ANULADA)
    return sin_tildes(_NO_VALE_EN_UN_NOMBRE.sub("-", " - ".join(partes)).strip(" .").upper())


#: Lo que el rótulo del acta dice que fue el examen, sin decir cuál: el del libro lo precisa.
_EXAMEN_SIN_DECIR_CUAL = frozenset({"EXAMEN", "EXAMEN DE GRADO"})


def lo_que_es_el_papel(acta: object, *, libro: str | None = None, examen: bool = False) -> str:
    """Lo que es el documento de una persona cuyo papel no dijo su título: va detrás de su nombre.

    En este orden: el rótulo del papel que no es un acta -- «CALIFICACIONES» --;
    el examen que dice el acta -- «EXAMEN FINAL DE GRADO» -- o, si no dice
    cuál, el del libro; el tipo del libro -- «DILIGENCIA DE POSESION» --; y,
    si nada, «ACTA DE GRADO». Nunca un título ni un programa adivinados: en
    1913-1923 la Facultad de Medicina graduaba también odontólogos.
    """
    rotulo = re.sub(r"\s+(?:NO\.?\s*\S+|ANULADA)\b.*$", "", _plano(str(acta or ""))).strip()
    if rotulo and not rotulo.startswith(("ACTA", "COPIA")):
        return rotulo
    sin_acta = re.sub(r"^(?:COPIA\s+DEL?\s+)?ACTA\s+DEL?\s+", "", rotulo)
    if examen or sin_acta.startswith("EXAMEN"):
        if sin_acta.startswith("EXAMEN") and sin_acta not in _EXAMEN_SIN_DECIR_CUAL:
            return sin_acta
        return examen_del_libro(libro) or "EXAMEN DE GRADO"
    return tipo_del_libro(libro) or "ACTA DE GRADO"


#: Lo que se le pide a la IA que mira el renglón del nombre en un acta de un
#: solo alumno (2026-12-01). Las de la ficha de Enfermería
#: (``INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE``) piden los apellidos primero, y la IA
#: contestaba «VILLAR TEODORO» por «Teodoro Villar M.»: el acta escribe el
#: nombre de pila primero, y así tiene que quedar. Y si en el renglón no hay
#: ningún nombre, que lo diga: el bot le pide el nombre aunque ninguna lectura
#: lo traiga, porque el acta de un solo alumno tiene que llevarlo.
INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE_DEL_ACTA = (
    "Eres archivista de la Universidad de Cartagena (Colombia). La imagen es el renglón de un acta de UN solo "
    "alumno donde va su nombre: al lado de «Alumno», tras «al estudiante», «del alumno» o «el señor», escrito a "
    "mano o a máquina. Puedes recibir lo que un OCR leyó de ese renglón (el OCR confunde letras) y personas "
    "con un nombre parecido de otros documentos del bot.\n\n"
    "Mira la imagen y devuelve el nombre completo del alumno tal como está escrito, en mayúsculas y sin tildes, "
    "en el mismo orden del papel: primero los nombres y después los apellidos, como en el acta.\n"
    "- Cada palabra tiene que ser la que se ve escrita: usa las lecturas y la lista sólo para entender la letra.\n"
    "- No cambies un nombre o apellido por otro distinto ni por uno más común, no agregues palabras que no "
    "estén escritas y no quites las que sí; conserva las iniciales escritas.\n"
    "- Si en la imagen no hay ningún nombre de alumno escrito, responde NINGUNO.\n"
    "- Devuelve solo el nombre, en una línea."
)


def nombre_a_la_perfeccion(
    nombre: str | None,
    conocidas: Collection[str] = (),
    *,
    manuscrito: bool = False,
    dudoso: bool = False,
    lecturas: Sequence[str] = (),
    mirado: bool | None = None,
) -> bool:
    """Si el nombre leído puede nombrar el PDF del graduado: si se leyó «a la primera», sin dudas.

    El operador, 2026-11-28, de los libros manuscritos: «tienes el número de
    acta y tienes el nombre: cuando logres a la primera el nombre, adelante;
    pero cuando no, coloca el número de acta». Lo que no es el nombre de una
    persona (``es_nombre_de_persona``) nunca. De la letra a mano, además, que
    ninguna palabra quede en duda y que lo confirme algo: dos lecturas de la
    hoja que dicen lo mismo -- arriba y en «del alumno …», o la ampliada -- o
    la lista de nombres hispanos, que conoce la mitad de sus palabras y
    ninguna que esté a una letra de una conocida: «GUINTERO» es QUINTERO mal
    leído, «VERGORA» VERGARA (1952-1959, comparado con el papel). Del acta a
    máquina basta con que sea un nombre.

    Lo que decide quien miró la hoja manda: ``mirado`` es ``True`` si la IA que
    mira la franja del nombre lo confirmó o lo corrigió, o si lo dio el
    operador; ``False`` si se le preguntó y no lo confirmó. «VICTOR EMILIO
    BUCHAN» por «Señor Emiro Buelvas» (1960-1965 pág. 51) sólo lo ve así.
    """
    from .nombres import CONECTORES, clave

    if not es_nombre_de_persona(nombre, conocidas):
        return False
    propias = [p for p in clave(nombre or "").split() if p not in CONECTORES and len(p) >= 2]
    if not manuscrito:
        # A máquina, que ninguna palabra desconocida sea imposible en un nombre
        # -- «TIEKTCA», «MNPEZ», «AEEDETTI», «IMT» -- ni una conocida con una
        # letra cambiada -- «CAHLOS», «MIOUEL», «BERMUOEZ» -- o, la primera, sin
        # su inicial -- «AURICIO», «RACIELA» --: la capa de texto del escáner
        # (1980-1999, medido el 2026-11-28). Si no, el PDF va por su cédula.
        todas = clave(nombre or "").split()
        if any(una == otra and una in CONECTORES for una, otra in zip(todas, todas[1:], strict=False)):
            # «ISABSL ELISA DE DE JULIO»: un conector repetido no lo escribe nadie
            # en un nombre; es el renglón de la fecha leído como nombre.
            return False
        if len(propias) < PALABRAS_DE_UN_NOMBRE_A_MAQUINA or any(p in PALABRAS_DEL_FORMULARIO_EN_EL_NOMBRE for p in todas):
            # El acta a máquina escribe el nombre entero: «JUAN CARLOS», «LIGIA
            # ELIZABETH», «MILDRED DEL VALLE» son el nombre de pila sin sus
            # apellidos, que la capa cortó (los 749 graduados de la Secretaría
            # 3292 llevan tres palabras o más); y «SOLICITUD» es del
            # formulario (2026-11-29).
            return False
        return not any(
            palabra not in conocidas
            and (palabra_imposible_en_un_nombre(palabra) or _mal_leida_a_maquina(palabra, conocidas, primera=n == 0))
            for n, palabra in enumerate(propias)
        )
    if dudoso or mirado is False:
        return False
    if mirado:
        return True
    iguales = sum(1 for lectura in lecturas if lectura and clave(lectura).split() == clave(nombre or "").split())
    if iguales >= 2:
        return True
    # El nombre de pila, que va primero, conocido -- «SAGOBERTO JULIO» es
    # Dagoberto, «AMOS JOSE» el «Sr.» leído mal --, y la mitad de las palabras.
    if not (propias and propias[0] in conocidas and sum(1 for p in propias if p in conocidas) * 2 >= len(propias)):
        return False
    return not any(
        palabra not in conocidas and len(palabra) >= LETRAS_DE_UNA_CONOCIDA_MAL_LEIDA and _a_una_letra_de_una_conocida(palabra, conocidas)
        for palabra in propias
    )


#: Desde cuántas letras una palabra se compara por parecido con la lista: las
#: cortas se parecen a cualquiera («LEA» a LEAL), así que esas, exactas.
LETRAS_PARA_EL_PARECIDO = 5
#: Cuánto se tiene que parecer a un nombre de la lista: «ANTONO» es ANTONIO.
PARECIDO_A_UN_NOMBRE_CONOCIDO = 0.85


def con_alguna_palabra_conocida(nombre: str | None, conocidas: Collection[str]) -> bool:
    """Si lo leído trae por lo menos un nombre o un apellido de ``conocidas``, exacto o mal leído.

    El nombre que no se confirmó sólo nombra el PDF si se parece a una persona
    también por lo que dice, no sólo por su forma: sin la IA, el OCR de la
    letra a mano dio «PRE CAZACSAEFF», «AEE LEL» o «PRESIDGPTE DE IESIA» y los
    35 pasaban por nombres (UPD3859688 con «Solo OCR», 2026-12-10). Ninguno trae
    una sola palabra de la lista; un nombre de verdad casi siempre trae una.
    Sin la lista no se puede decir que no: no se le quita el nombre a nadie.
    """
    if not conocidas:
        return True
    plano = unicodedata.normalize("NFD", (nombre or "").upper().replace("Ñ", "N")).encode("ascii", "ignore").decode()
    for palabra in re.findall(r"[A-Z]{3,}", plano):
        if palabra in conocidas:
            return True
        if len(palabra) < LETRAS_PARA_EL_PARECIDO:
            continue
        for parecida in difflib.get_close_matches(palabra, conocidas, n=3, cutoff=PARECIDO_A_UN_NOMBRE_CONOCIDO):
            # La máquina cambia letras («SUILLERMO», GUILLERMO; «ANTONO»,
            # ANTONIO), no le pega una delante: «TOMAR» no es OMAR.
            if parecida[0] == palabra[0] or len(parecida) == len(palabra):
                return True
    return False


#: Lo que dice la fila cuando el nombre leído no tiene con qué sostenerse.
NOMBRE_SIN_EVIDENCIA = "nombre sin evidencia"


def nombre_con_evidencia(nombre: str | None, conocidas: Collection[str], *, mirado: bool | None = None) -> bool:
    """Si algo, además de su forma, dice que lo leído es el nombre de una persona.

    El operador, 2026-12-14, ante «CEL ZAC», «PALOIA ZAC PESDO» y
    «YCEITITULAEID ECRETAIUA DALNS NERS DEL PRESIDATE» en el PDF de un libro de
    jurado de tesis leído con «Solo OCR»: un nombre sin evidencia no nombra el
    PDF; va el identificador del papel y la fila, a la Revisión. Tener forma de
    nombre (``es_nombre_de_persona``) no es evidencia: la letra a mano mal
    leída la tiene. Lo es que lo haya confirmado quien miró la hoja -- la IA
    en su franja o el operador (``mirado``) -- o que traiga un nombre o un
    apellido conocido, de la lista hispana o del padrón
    (``con_alguna_palabra_conocida``). Dos lecturas iguales no bastan: son de
    la misma imagen y se equivocan igual («PALOIA M ZAC PESDO» dos veces).

    Se le pide al nombre que ya da qué dudar -- sus lecturas no dicen igual, o
    lo trajo la relectura con la tinta realzada --: el que se leyó limpio a la
    primera nombra su PDF aunque no esté en la lista, porque a la lista le
    faltan muchos de verdad (ZOILO, QUIJANO; 2026-12-10).
    """
    if not nombre:
        return False
    if mirado:
        return True
    return con_alguna_palabra_conocida(nombre, conocidas)


#: Cuántas palabras propias, sin los enlaces, tiene por lo menos el nombre de un
#: acta a máquina: el de pila y los apellidos (Secretaría 3292, 2026-11-29).
PALABRAS_DE_UN_NOMBRE_A_MAQUINA = 3


#: Desde cuántas letras una palabra desconocida a una letra de una conocida es
#: ésa mal leída: «GUINTERO» de QUINTERO, «HENITEZ» de BENITEZ. Las de cinco o
#: menos tienen demasiadas vecinas: TULIO, de Marco Tulio, está a una de JULIO.
LETRAS_DE_UNA_CONOCIDA_MAL_LEIDA = 6


def _a_una_letra_de_una_conocida(palabra: str, conocidas: Collection[str]) -> bool:
    """Si la palabra está a una letra -- cambiada, de más o de menos -- de un nombre o apellido conocido."""
    return any(abs(len(otra) - len(palabra)) <= 1 and _distancia(palabra, otra) <= 1 for otra in conocidas)


#: Las letras finales que cambian entre nombres buenos: BERNARDA y BERNARDO,
#: JULIETA y JULIETH, OSPINO y OSPINA.
_FINALES_QUE_VARIAN = frozenset("AOEHY")


#: Las letras que el OCR confunde entre sí, medidas en la capa de texto de las
#: actas a máquina de Odontología 1980-1999 (2026-11-28): CAHLOS, ALVAHO
#: (H/R); MIOUEL, BERMUOEZ, OUDITH, OECILIA, FLCREZ (O/G, O/D, O/J, O/C, C/O);
#: FRAHCO (H/N); TORFES, BUSFILLO, FUELLO, RAPAEL (F/R, F/T, F/P); SARCIA,
#: SUELVAS, BASRIOS (S/G, S/B, S/R); CAELOS, SALAZAE, FLOREE (E/R, E/Z);
#: FLOIEZ, BELIRAN (I/R, I/T); MELELDEZ, BLELVAS (L/N, L/U); JAKIER (K/V);
#: BARRAWA (W/Z); VENGARA (N/R); GARLOS, DARLOS (G/C, D/C); RUELLO (R/P);
#: CARUONA, CARUOS (U/M, U/L); GUINTERO (G/Q); y las de siempre: I/L, U/V, O/Q.
_CONFUSIONES_DEL_OCR = frozenset(
    frozenset(par)
    for par in (
        "HR", "OG", "OD", "OJ", "OC", "HN", "FR", "FT", "FP", "SG", "SB", "SR", "ER", "EZ", "IR", "IT",
        "LN", "LU", "KV", "WZ", "NR", "GC", "DC", "RP", "UM", "UL", "GQ", "IL", "UV", "OQ", "OA",
        # El escáner de 1983-1986: CARIEN (I/M), RICABDO (B/R), MANIEL (I/U),
        # BARCIA (B/G), MELINDEZ (I/E).
        "IM", "BR", "IU", "BG", "IE",
        # ISABSL (S/E), ATFREDO (T/L), BENAAMIN (A/J), LURTADO (L/H), AUAREZ (A/S).
        "SE", "TL", "AJ", "LH", "AS",
    )
)


def _mal_leida_a_maquina(palabra: str, conocidas: Collection[str], *, primera: bool) -> bool:
    """Si la palabra a máquina es una conocida con una letra cambiada, o -- la primera del nombre -- sin su inicial.

    Sólo el cambio de una letra por otra: una de más o de menos separa
    nombres buenos -- OCAMPO de CAMPO, ALONSO de ALFONSO, VIVIAN de VIVIANA
    -- y la terminación de género no cuenta. Lo midió la capa de texto de
    las actas 1980-1999 de Odontología (2026-11-28): «CAHLOS», «TORFES»,
    «BERMUOEZ», «FRAHCO» son CARLOS, TORRES, BERMUDEZ, FRANCO.

    Y sólo un cambio que el OCR hace de verdad (``_CONFUSIONES_DEL_OCR``): H
    por R, O por D, F por T… LAMBRAÑO no es ZAMBRANO ni ROYERO es ROMERO mal
    leídos: son apellidos, y un OCR no confunde la L con la Z ni la Y con la M
    (el operador, 2026-11-28, actas de Enfermería 2002 y 2004, nombre impreso
    y claro y el PDF salió por su número).
    """
    if len(palabra) < LETRAS_DE_UNA_CONOCIDA_MAL_LEIDA:
        return False
    for otra in conocidas:
        if len(otra) == len(palabra):
            distintas = [i for i, (a, b) in enumerate(zip(palabra, otra, strict=True)) if a != b]
            if (
                len(distintas) == 1
                and frozenset((palabra[distintas[0]], otra[distintas[0]])) in _CONFUSIONES_DEL_OCR
                and not (
                    distintas[0] == len(palabra) - 1
                    and palabra[-1] in _FINALES_QUE_VARIAN
                    and otra[-1] in _FINALES_QUE_VARIAN
                )
            ):
                return True
        elif primera and len(otra) == len(palabra) + 1 and otra[1:] == palabra:
            return True
    return False


#: Cómo empieza una palabra con dos consonantes: las del español y las de los
#: nombres y apellidos extranjeros de la costa -- JHON, SMITH, STEVENSON,
#: SCHMIDT, THOMPSON --.
_INICIO_CON_DOS_CONSONANTES = frozenset(
    ["BL", "BR", "CH", "CL", "CR", "DR", "DW", "FL", "FR", "GL", "GR", "GW", "JH", "KH", "KL", "KR", "LL", "PH", "PL", "PR", "SC", "SH", "SK", "SL", "SM", "SN", "SP", "ST", "SW", "TH", "TR", "TL", "WH", "WR"]
)
#: Dos letras seguidas que no se escriben en un nombre: «TIEKTCA», «SIEFBA»,
#: «VZU», «MNPEZ».
_PAR_IMPOSIBLE = re.compile(r"KT|TK|FB|BF|NP|NB|VZ|ZV|FV|VF|PV|VP|GK|KG|XZ|ZX|BP|PB|FP|PF|VB|BV|JT")
#: Cómo no termina un nombre: «IMT», «ESTSR». SCHMIDT sí termina en DT.
_FINAL_IMPOSIBLE = re.compile(r"(?:MT|TM|NM|BT|GT|VT|JT|KM|VD|SR)$")
#: Tres vocales seguidas con una doble: «AEEDETTI», «IOOS». ISAAC y SAAVEDRA
#: llevan la doble sola.
_VOCALES_IMPOSIBLES = re.compile(r"[AEIOU]{3,}")


def palabra_imposible_en_un_nombre(palabra: str) -> bool:
    """Si la palabra no puede ser de un nombre ni de un apellido: letras que no van juntas.

    Lo que deja la capa de texto de un escáner viejo sobre un acta a máquina
    (1980-1999 de Odontología, 2026-11-28): «TIEKTCA ROA FACHA», «LILIS
    ARMANDO VZU SIEFBA», «CECIUA MNPEZ», «CECIUA RNILEÑ», «MCNICA ESTHER»,
    «JISETH RAMIREZ GARCIA IMT».
    """
    palabra = palabra.upper().replace("Ñ", "N")
    vocales = "AEIOUY"
    if len(palabra) >= 2 and palabra[0] not in vocales and palabra[1] not in vocales:
        inicio = palabra[:2]
        es_mc = inicio == "MC" and len(palabra) > 2 and (palabra[2] in vocales or palabra[2] == "C")
        if inicio not in _INICIO_CON_DOS_CONSONANTES and not es_mc:
            return True
    if _PAR_IMPOSIBLE.search(palabra) or _FINAL_IMPOSIBLE.search(palabra):
        return True
    return any(
        any(a == b for a, b in zip(grupo, grupo[1:], strict=False)) for grupo in _VOCALES_IMPOSIBLES.findall(palabra)
    )


def _paginas_de(fila: Mapping[str, object]) -> str | None:
    desde, hasta = fila.get("pagina_inicial"), fila.get("pagina_final")
    return f"PAGINAS {desde}-{hasta}" if _leido(desde) and _leido(hasta) else None


def _libro_de(fila: Mapping[str, object]) -> str | None:
    libro = re.sub(r"\.pdf$", "", re.split(r"[\\/]", str(fila.get("archivo") or ""))[-1], flags=re.IGNORECASE).strip()
    return libro.upper() or None


#: El acta de la promoción con su primer alumno (``acta_de_la_promocion`` y
#: ``_encabezado_de_lo_cosido``): «COPIA DE ACTA DE GRADO - PROMOCION 1973 -
#: GRADUACION 25-01-1974 - N. N.».
_ACTA_DE_LA_PROMOCION_CON_SU_ALUMNO = re.compile(
    r"^(?P<tipo>(?:COPIA DE )?ACTA DE GRADO)(?: - PROMOCION \d{4})?(?: - GRADUACION \d{2}-\d{2}-\d{4})?"
    r" - (?P<alumno>[A-ZÁÉÍÓÚÑ][^\d\-]*)$"
)


def nombre_de_lo_que_no_es_un_graduado(fila: Mapping[str, object]) -> str:
    """El nombre del PDF de una hoja del libro que no es un graduado, y su asunto si lleva fila: nunca uno genérico.

    * La lista, la carta, la constancia: su título, «LISTA DE ALUMNOS IX
      SEMESTRE DE ODONTOLOGIA - 1 PERIODO 1984», «CONSTANCIA DE ESTUDIOS -
      NOMBRE»; si el título no dice nada que la distinga -- «LISTA DE ALUMNOS»
      a secas --, con sus páginas.
    * La resolución y la ceremonia con sus actas, como siempre, con su fecha.
    * La portada, «PORTADA - <libro> - PAGINAS a-b».
    * Lo que no dice qué es, «<libro> - PAGINAS a-b»; con su fecha, la
      ceremonia de ese día y sus páginas.

    Lo pidió el operador el 2026-11-28: «nunca un nombre genérico como "ACTA DE
    GRADO" sola»; antes salían cientos de «CEREMONIA DE GRADO». Lo que con eso
    sigue siendo simple pasa por la regla general (``con_identificador``).
    """
    acta = _leido(fila.get("acta")) or ROTULO_DE_CEREMONIA
    fecha = _leido(fila.get("fecha"))
    paginas, libro = _paginas_de(fila), _libro_de(fila)
    if promocion := _ACTA_DE_LA_PROMOCION_CON_SU_ALUMNO.match(acta):
        # El acta de la promoción nombra a varios alumnos: «consecutivo - acta
        # de grado - nombre del primer estudiante» (el operador, 2026-12-02). La
        # graduación va en la fecha de su fila (``_fecha_de_la_graduacion``).
        partes = [f"{promocion.group('tipo')} - {promocion.group('alumno')}"]
    elif es_encabezado_con_fila(acta):
        identifica = bool(re.search(r"\d", acta)) or " - " in acta
        partes = [acta, *([] if identifica or not paginas else [paginas])]
    elif acta == PORTADA_DEL_LIBRO:
        # «PORTADA - UPD3859680 LIBRO DE ACTA DE JUECES DE TESIS 1946-1953»: el
        # libro la distingue; sus páginas, sólo sin libro (el operador,
        # 2026-12-07: «anclado al papel y lógico»).
        partes = [acta, *([libro] if libro else []), *([fecha] if fecha else [] if libro else [paginas] if paginas else [])]
    elif acta == ROTULO_DE_CEREMONIA and not fecha and libro and str(fila.get("pagina_inicial")) == "1":
        # La primera hoja del libro que no dice qué es: su portada, «PORTADA -
        # UPD3859688 ACTAS DE GRADO 1958-1961-2», nunca «<libro> - PAGINAS 1-1»
        # (el operador, 2026-12-11: «nada de PAGINAS en el nombre»).
        partes = [PORTADA_DEL_LIBRO, libro]
    elif acta == ROTULO_DE_CEREMONIA:
        partes = [acta, fecha, *([paginas] if paginas else [])] if fecha else [libro or acta, *([paginas] if paginas else [])]
    elif acta.startswith(f"{PORTADA_DEL_LIBRO} - "):
        # El separador de una facultad: «PORTADA - FACULTAD DE MEDICINA -
        # PAGINAS 40-40». Sus páginas siempre, que lo distinguen del de otra
        # ceremonia de la misma facultad (Secretaría 3292, 2026-11-29).
        partes = [acta, *([paginas] if paginas else [fecha] if fecha else [])]
    elif acta == ROTULO_DE_RESOLUCION or acta.startswith(f"{ROTULO_DE_RESOLUCION} - "):
        # La resolución sin número legible: lo que resuelve, su fecha y sus
        # páginas, que la distinguen de la de al lado (Secretaría 3292, 2026-11-29).
        partes = [acta, *([fecha] if fecha else []), *([paginas] if paginas else [])]
    elif re.search(r"\d{2}-\d{2}-\d{4}", acta):
        # El título ya trae su fecha: «COPIA DE ACTA DE GRADO - GRADUACION
        # 25-01-1974». Otra detrás confunde (2026-12-01).
        partes = [acta]
    else:
        partes = [acta, *([fecha] if fecha else [])]
    nombre = sin_tildes(_NO_VALE_EN_UN_NOMBRE.sub("-", " - ".join(str(parte) for parte in partes)).strip(" ."))
    if partes[0] == PORTADA_DEL_LIBRO and libro:
        # La portada del libro con su libro ya es única: si el libro trae dos,
        # el agente del estándar las distingue (``asegurar_la_entrega``).
        return nombre
    # Lo que todavía no distingue -- la portada con su fecha sola, la
    # resolución sin número, el título que no dice de qué lista es -- lleva
    # sus páginas: la regla general de la Universidad (2026-11-28).
    from .nombre_con_identificador import con_identificador

    return con_identificador(nombre, fecha=fecha, paginas=(fila.get("pagina_inicial"), fila.get("pagina_final")))


#: El número del acta en su encabezado, con lo que lo sigue: «ACTA DE GRADO No. 01/05 BIS».
_NUMERO_IMPRESO_EN_EL_ENCABEZADO = re.compile(r"\bNo\.\s*(\S.*)$")
#: Los exámenes que no gradúan: siguen «NOMBRE - QUINTO PREPARATORIO» (el
#: operador, 2026-12-11: «examen preparatorio o anual»).
EXAMEN_QUE_NO_GRADUA = re.compile(
    # La revalidación tampoco gradúa: revalida una asignatura (el operador,
    # 2026-12-14: «162_ACTA DE GRADO JORGE … - EXAMEN DE REVALIDACION»).
    r"PREPARATORIO|ANUAL|SUPLETORIO|REVISION|HABILITACION|REVALIDACION|SUFICIENCIA|ADMISION|OPOSICION"
    r"|\bCURSO\b|\bANO\b"
)
#: Lo que abre el nombre del acta de grado de una persona desde el 2026-12-14.
ACTA_DE_GRADO = "ACTA DE GRADO"
#: El acta de grado de una persona en su forma nueva: «ACTA DE GRADO NO. 2 PEDRO PEREZ - …».
_ACTA_DE_GRADO_DE_UNA_PERSONA = re.compile(
    r"^ACTA DE GRADO(?: NO\. (?P<numero>\S+))? (?P<persona>[^\d\s-][^\d]*?)(?P<resto>(?: - .*)?)$", re.IGNORECASE
)
#: La colectiva en su forma nueva: «ACTA DE GRADO COLECTIVA NO. 3 LARA PINO TOMAS - …».
_COLECTIVA_CON_SU_PRIMERO = re.compile(
    r"^(?P<tipo>ACTA DE GRADO COLECTIVA(?: NO\. \S+(?: A \S+)?)?) (?P<primero>[^\d\s-][^\d]*?)(?P<resto>(?: - .*)?)$",
    re.IGNORECASE,
)


def numero_impreso_del_acta(acta: object, numero: object = None) -> str:
    """El número del acta tal como va impreso -- «01/05», «082-2005», «054231116» --, o vacío.

    Del encabezado, que lo trae con su «BIS» si lo lleva; si no, del número
    suelto que guardan las filas de antes. Lo usan el nombre del PDF y el
    «desde» del FUID: los dos dicen el mismo número.
    """
    encabezado = _NUMERO_IMPRESO_EN_EL_ENCABEZADO.search(str(acta or ""))
    if encabezado:
        return encabezado.group(1).strip()
    return _leido(numero) or ""


def nombre_del_acta_de_grado(nombre: str, numero: str | None = None) -> str:
    """«ACTA DE GRADO NO. 2 PEDRO PEREZ - DOCTOR EN MEDICINA»: el PDF del acta de grado de una persona y su asunto.

    El operador, 2026-12-11, para el asunto del FUID: «'ACTA DE GRADO + # +
    NOMBRE'; cuando no tenga número, simplemente 'ACTA DE GRADO + NOMBRE'». Y
    el 2026-12-14, para el PDF: «de ahora las actas de grado se llamarán acta
    de grado número y el nombre de la persona», con el título al final y el
    asunto igual al PDF. Sale del nombre de siempre, «PEDRO PEREZ - DOCTOR EN
    MEDICINA», que es con el que razonan el agente del estándar y el recorte:
    la forma nueva se pone al final. El número es el impreso (``numero``,
    ``numero_impreso_del_acta``); nunca uno deducido. Sin persona legible, lo
    que identifica el acta, tal cual. La anulada lo dice al final. Sólo lo
    que gradúa (``_es_de_grado``): el examen final que confiere el título sí,
    el preparatorio, la posesión o el jurado de tesis no. Idempotente: lo que
    ya tiene la forma nueva no cambia.

    En mayúsculas y sin «/» -- «NO. 01-05» --, como queda el archivo
    (``naming``), para que el asunto sea idéntico al PDF.
    """
    partes = [parte.strip() for parte in nombre.split(" - ")]
    persona, resto = partes[0], partes[1:]
    if (
        not persona
        or re.search(r"\d", persona)
        or persona.upper().startswith(("ACTA", "COPIA", "EXAMEN", "POSESION"))
        or not es_nombre_de_persona(persona)
    ):
        return nombre
    if not _es_de_grado(resto):
        return nombre
    # Sin título leído iba «PEDRO PEREZ - ACTA DE GRADO» (``lo_que_es_el_papel``):
    # delante ya lo dice.
    resto = [parte for parte in resto if parte.upper() != ACTA_DE_GRADO]
    numero = re.sub(rf"\s*{ANULADA}$", "", (numero or "").strip(), flags=re.IGNORECASE)
    if numero.upper() == ANULADA or not numero.strip("0"):
        numero = ""
    cabeza = f"{ACTA_DE_GRADO} NO. {numero}" if numero else ACTA_DE_GRADO
    texto = " - ".join([f"{cabeza} {persona}", *resto])
    return sin_tildes(_NO_VALE_EN_UN_NOMBRE.sub("-", texto).strip(" .").upper())


def _es_de_grado(resto: Sequence[str]) -> bool:
    """Si lo que va detrás de la persona dice que el papel la gradúa: su título, o «ACTA DE GRADO» sin título leído."""
    lo_que_dice = [_plano(parte) for parte in resto if _plano(parte) != ANULADA]
    if any(parte.startswith((*TITULOS_QUE_NO_SON_DE_GRADO, "POSESION")) for parte in lo_que_dice):
        return False
    if not lo_que_dice or lo_que_dice == [ACTA_DE_GRADO]:
        return True
    return any(es_un_titulo(parte) and not EXAMEN_QUE_NO_GRADUA.search(parte) for parte in lo_que_dice)


def asunto_del_graduado_en_el_fuid(asunto: str, numero: str | None = None) -> str:
    """El asunto del acta de grado de una persona en el FUID: el mismo texto que su PDF (``nombre_del_acta_de_grado``)."""
    return nombre_del_acta_de_grado(asunto, numero)


def nombre_de_la_colectiva(nombre: str) -> str:
    """«ACTA DE GRADO COLECTIVA NO. 3 LARA PINO TOMAS - VEGA RUIZ ANA - TITULO»: el primero pegado al tipo.

    El operador, 2026-12-14, eligió para la colectiva el mismo formato que el
    acta de una persona: el tipo con su número y, sin guion, el primer
    alumno; el segundo y el título detrás. Sin alumno legible -- «ACTA DE
    GRADO COLECTIVA - 22-12-1966 - TITULO» -- no cambia. Idempotente.
    """
    partes = [parte.strip() for parte in nombre.split(" - ")]
    if len(partes) < 2 or not _plano(partes[0]).startswith(f"{ACTA_DE_GRADO} COLECTIVA"):
        return nombre
    if _COLECTIVA_CON_SU_PRIMERO.match(partes[0]):
        return nombre
    primero = partes[1]
    if re.search(r"\d", primero) or es_un_titulo(primero) or not es_nombre_de_persona(primero):
        return nombre
    return " - ".join([f"{partes[0]} {primero}", *partes[2:]])


def nombre_interno_del_acta_de_grado(nombre: str) -> str:
    """El nombre del acta de grado en la forma con que razonan el estándar y el recorte: la persona primero.

    «ACTA DE GRADO NO. 2 PEDRO PEREZ - DOCTOR EN MEDICINA» es «PEDRO PEREZ -
    DOCTOR EN MEDICINA»; «ACTA DE GRADO COLECTIVA NO. 3 LARA PINO TOMAS - …»,
    «ACTA DE GRADO COLECTIVA NO. 3 - LARA PINO TOMAS - …». Lo demás, igual. Lo
    usan los que miden el nombre ya escrito (la puerta del estándar, la
    auditoría): la forma nueva (2026-12-14) no es una falta.
    """
    texto = str(nombre or "")
    if colectiva := _COLECTIVA_CON_SU_PRIMERO.match(texto):
        return f"{colectiva.group('tipo')} - {colectiva.group('primero')}{colectiva.group('resto')}"
    if texto.upper().startswith(f"{ACTA_DE_GRADO} COLECTIVA"):
        return texto
    if una := _ACTA_DE_GRADO_DE_UNA_PERSONA.match(texto):
        if not es_nombre_de_persona(una.group("persona")):
            return texto
        resto = una.group("resto")
        return f"{una.group('persona')}{resto}" if resto else f"{una.group('persona')} - {ACTA_DE_GRADO}"
    return texto


def es_nombre_del_acta_de_grado(nombre: str | None) -> bool:
    """Si el nombre (sin «NN_» ni «.pdf») tiene la forma nueva del acta de grado de una persona o de la colectiva."""
    texto = str(nombre or "")
    return nombre_interno_del_acta_de_grado(texto) != texto


def _es_un_cargo_sin_su_posesion(titulo: str) -> bool:
    """Si el título leído es un cargo de la Facultad sin su «POSESION DEL CARGO DE»: «PROFESOR DE …», no «MEDICO Y CIRUJANO»."""
    from .esqueleto_de_nombres import empieza_por_un_oficio

    plano = _plano(titulo).strip()
    return (
        not plano.startswith(TITULOS_QUE_NO_SON_DE_GRADO)
        and not empieza_por_su_grado(plano)
        and empieza_por_un_oficio(plano)
    )


def asunto_del_acta_de_grado(fila: Mapping[str, object]) -> str:
    """El nombre del PDF de un graduado o de un examen y su asunto en el FUID, de lo que dice su fila.

    Una sola función para los dos -- el PDF que escribe la división y la fila
    del FUID --, así no pueden discrepar. Lee de la fila el nombre y si se leyó
    a la perfección, el título, el número, la cédula, la fecha, el folio, el
    libro y sus páginas.
    """
    acta = str(fila.get("acta") or "")
    datos = {
        "acta": _leido(acta),
        "numero": _leido(fila.get("numero")),
        "fecha": _leido(fila.get("fecha")),
        "paginas": (fila.get("pagina_inicial"), fila.get("pagina_final")),
        "libro": _libro_de(fila),
        "nombre_seguro": fila.get("nombre_seguro", True) is not False,
    }
    if es_acta_de_examen(acta):
        # El examen que el papel no dice, el que dice el nombre del libro:
        # «NOMBRE - EXAMEN SUPLETORIO», nunca «ACTA DE EXAMEN DE GRADO» (2026-11-30).
        titulo = _leido(fila.get("titulo")) or examen_del_libro(datos["libro"])
        return asunto_del_examen(_leido(fila.get("nombre")), titulo, folio=fila.get("folio_inicial"), **datos)
    titulo = _leido(fila.get("titulo"))
    del_libro = tipo_del_libro(datos["libro"])
    if not titulo and del_libro in TITULOS_QUE_NO_SON_DE_GRADO:
        # La hoja de un libro de posesiones o de jurados cuyo papel no dijo qué
        # es: lo que es el libro, nunca «ACTA DE GRADO - 18-08-1932» en las
        # posesiones de 1921-1936 (UPD3859675, el operador, 2026-12-07).
        titulo = del_libro
    elif titulo and del_libro == DILIGENCIA_DE_POSESION and _es_un_cargo_sin_su_posesion(str(titulo)):
        # El cargo leído sin «posesión del cargo de» en un libro de posesiones
        # es la posesión de ese cargo, no un grado: salía «ACTA DE GRADO PEDRO
        # PEREZ - PROFESOR DE …» (UPD3859676) y «… - SUSTITUTO DE CLINICA
        # MEDICA» (UPD3859679; la auditoría de la carpeta 13, 2026-12-15).
        titulo = f"{POSESION_DEL_CARGO} DE {titulo}"
    if titulo and str(titulo).startswith((POSESION_DEL_CARGO, DILIGENCIA_DE_POSESION)):
        return _nombre_de_la_posesion_de_la_fila(fila, str(titulo), datos)
    return asunto_del_graduado(_leido(fila.get("nombre")), titulo, cedula=_leido(fila.get("cedula")), **datos)


def _persona_que_nombra(nombre: str | None, *, nombre_seguro: bool = True) -> str | None:
    """La persona leída, si puede nombrar el PDF: sólo palabras de nombre, creíble y no simple; ``None`` si no."""
    from .nombre_con_identificador import es_nombre_simple
    from .nombres import clave, parece_palabra_de_nombre

    limpio = " ".join(palabra for palabra in (nombre or "").split() if parece_palabra_de_nombre(clave(palabra)))
    if limpio and nombre_seguro and es_nombre_de_persona(limpio) and not es_nombre_simple(limpio):
        return limpio
    return None


def _nombre_de_la_posesion_de_la_fila(fila: Mapping[str, object], titulo: str, datos: Mapping[str, object]) -> str:
    """«NOMBRE - POSESION No. N - CARGO CORTO»: el esqueleto único (el operador, 2026-12-10).

    Sin la fecha desde el 2026-12-11 («quita la fecha de la cadena de
    parámetros»): va en las columnas de fechas del FUID, no en el nombre. La
    persona que no se deja leer, «NOMBRE ILEGIBLE»; la diligencia en blanco,
    «SIN DILIGENCIAR» en su lugar. Ver ``esqueleto_de_nombres``.
    """
    from .esqueleto_de_nombres import nombre_de_la_posesion

    en_blanco = titulo.rstrip().endswith(SIN_DILIGENCIAR)
    persona = None if en_blanco else _persona_que_nombra(_leido(fila.get("nombre")), nombre_seguro=bool(datos["nombre_seguro"]))
    numero = _leido(fila.get("numero"))
    if numero and (numero.upper() == ANULADA or not numero.strip("0")):
        numero = None
    nombre = nombre_de_la_posesion(persona, titulo, numero=numero, en_blanco=en_blanco)
    acta = _leido(fila.get("acta"))
    return f"{nombre} - {ANULADA}" if acta and str(acta).rstrip().endswith(ANULADA) else nombre


def _nombre_confirmado(arriba: str | None, del_texto: str | None) -> str | None:
    """El nombre entre sus dos apariciones en la hoja: arriba como título y en «del alumno …».

    Las dos están escritas a mano y la IA puede leer mal una de ellas: el de
    arriba manda en la forma; el del texto lo completa si lo dice entero
    («RAFAEL IBANEZ» arriba, «RAFAEL IBANEZ FERRER» en el texto) y, si las dos
    difieren en una palabra, se vota (``votar_nombre``). Con una sola, ésa.
    """
    # Lo que no es el nombre de una persona no vota: el membrete o el número del
    # acta leídos arriba -- «BOLIVAR UNIVERSIDAD», «NOTA NO» -- dejan el de «del
    # alumno …» (2026-11-28).
    arriba = arriba if es_nombre_de_persona(arriba) else None
    del_texto = del_texto if es_nombre_de_persona(del_texto) else None
    if not arriba or not del_texto:
        return arriba or del_texto
    una, otra = arriba.split(), del_texto.split()
    if len(otra) > len(una) and [p for p in otra if p in una] == una:
        return del_texto
    if len(una) >= len(otra) and [p for p in una if p in otra] == otra:
        return arriba
    from .doble_lectura import votar_nombre

    votado, _duda = votar_nombre(arriba, [del_texto])
    return votado or arriba


_PARTIDA_AL_FINAL_DEL_RENGLON = re.compile(r"(\w)-\s+(?!(?:CON|EN)\W{1,3}EL\W{1,3}(?:OBJETO|FIN|PROPOSITO)\b)(\w)")


def _une_la_partida(hallada: re.Match[str]) -> str:
    """Letra con letra o cifra con cifra: «Posesión No. 3- / En Cartagena» no es «3EN» (UPD3859677, 2026-12-10)."""
    antes, despues = hallada.group(1), hallada.group(2)
    return antes + despues if antes.isdigit() == despues.isdigit() else hallada.group(0)


def _sin_cortes(plano: str) -> str:
    """El texto sin las palabras partidas al final del renglón: «EX- AMEN» es EXAMEN.

    El guion que cierra el nombre antes de «con el objeto» no parte nada: «el
    Señor Rafael Lara Pinedo- con el objeto de tomar posesión»
    (UPD3859677 hoja 91, 2026-12-10) daba «PINEDOCON» y el PDF salía
    «RAFAEL LARA PINEDOCON PINEDO». «Baena Fal- con» sí se une.
    """
    return _PARTIDA_AL_FINAL_DEL_RENGLON.sub(_une_la_partida, plano)


#: Los renglones de arriba del acta de examen de Odontología que no son el alumno.
_MEMBRETE_DEL_EXAMEN = re.compile(r"^\W*(?:ACTA|REPUBLICA|UNIVERSIDAD|FACULTAD)\b")


#: El comienzo del cuerpo del acta manuscrita, que acaba su cabeza: «En la
#: ciudad de Cartagena», «En la cuidad…», «En la unidad…» (la IA, 1960).
_COMIENZO_DEL_CUERPO = re.compile(r"\bEn\s+(?:la\s+[cu]\w{3,5}d\s+de\s+)?Cartagena", re.IGNORECASE)
#: «Nota: Roberto Taboada Pereira»: el archivista corrige al margen el nombre.
_NOTA_AL_MARGEN = re.compile(r"^\W*NOTA\s*:\s*", re.IGNORECASE)
#: Donde empieza el número del acta dentro de un renglón con más cosas: «#»,
#: «Acta No 5», «Acta 49», «Nº 5». Una palabra como «Mota» sólo si la sigue un
#: número.
_EL_NUMERO_EN_EL_RENGLON = re.compile(
    # El «#» sólo delante de un número: «# Rodrigo de Vivero» es el nombre (la 3362).
    r"#\W{0,3}(?=\d)|\b[A-Za-z]{0,2}(?:ct|st|ot|ci|et|at)[aoue]\W{0,4}(?:N\W{0,2}[º°oO0]?\W{0,3})?(?=\d)"
    r"|\bN\W{0,2}[º°oO0]?\W{0,3}(?=\d)",
    re.IGNORECASE,
)


def _nombre_de_arriba(texto: str) -> str | None:
    """El nombre que la hoja lleva arriba como título: «# Rodrigo de Vivero», «2 Mario Fernández Mendoza».

    Es el primer renglón con un nombre de persona antes de «En … Cartagena»,
    sin los números de página y folio ni el «(3er Preparatorio)». En el examen
    de Odontología (1952-1971) arriba va el número del acta -- «Acta No 4»,
    que la IA lee «Nota No 4», «Pcia Numero 19», «Ocho número 8» -- y el
    membrete; el nombre, cuando el archivista lo escribió al margen, va antes
    del membrete: «Marco Tulio Angulo Vasquez.», «Carlos Benavides Macedo -». Lo
    que sigue al membrete no es de nadie (2026-11-28).
    """
    cabeza = _COMIENZO_DEL_CUERPO.split(texto or "", maxsplit=1)[0]
    for renglon in cabeza.splitlines():
        plano = _plano(renglon)
        if _es_renglon_del_membrete(plano):
            # «República de Colombia - Universidad de Cartagena - Facultad de
            # Odontología» y sus renglones partidos: nada de lo que sigue es el
            # alumno (2026-11-27 y 2026-11-28).
            break
        if _es_renglon_del_numero(plano):
            # «Nota No 4.», «- Acta número - 10 -»: el número del acta. Lo de
            # delante, si el archivista escribió ahí el nombre.
            renglon = re.split(r"#|\d|\bN\W{0,2}[º°oO0]?\W{0,3}(?=\d)", renglon, maxsplit=1)[0]
        elif corte := _EL_NUMERO_EN_EL_RENGLON.search(renglon):
            # El nombre y el número en un solo renglón: «Marco Tulio Angulo
            # Vasquez. 5/V 9 # Acta No 5.».
            renglon = renglon[: corte.start()]
        renglon = _NOTA_AL_MARGEN.sub("", renglon) if _NOTA_AL_MARGEN.match(plano) else renglon
        limpio = re.sub(r"\(.*?\)|\d+\S*|#|[^\wÁÉÍÓÚÜÑáéíóúüñ .:]", " ", renglon)
        limpio = re.sub(r"\b\w*PREPARATORI\w*\b", " ", limpio, flags=re.IGNORECASE)
        # El punto que la IA pone detrás de una palabra entera en medio del
        # renglón no acaba el nombre: «Assad. David» (1952-1959 pág. 11).
        limpio = re.sub(r"(\w{2,})[.:]\s+(?=\w)", r"\1 ", limpio)
        candidato = _nombre_tras(_plano(sin_tratamiento(limpio)) + ".")
        if candidato and es_nombre_de_persona(candidato):
            return candidato
    return None


#: El final de un renglón y el principio del siguiente: «… ESPECIALISTAS EN EN» / «FERMERIA MEDICO…».
_PARTIDA_EN_DOS_RENGLONES = re.compile(r"\b([A-ZÁÉÍÓÚÑ]{2,9})[ \t]*-?[ \t]*\n\s*([A-ZÁÉÍÓÚÑ]{3,})\b")


#: «AL-\nVAREZ», «mon -\nSALVE», «so \xad\nCORRO»: un trozo corto, su guion y, en
#: el renglón siguiente, el resto en mayúsculas.
_NOMBRE_PARTIDO = re.compile(
    r"(?<![^\W\d_])(?P<antes>[^\W\d_]{1,8})(?P<espacio>[ \t]?)[-\xad][ \t]*\n\s*(?P<despues>[A-ZÁÉÍÓÚÑ]{2,})"
)


def con_las_palabras_unidas(texto: str) -> str:
    """El texto con las palabras de título partidas entre dos renglones unidas, y sin el guion blando.

    El acta manuscrita de UPD3859802 (pág. 110, 2026-11-12) partió «ENFERMERIA»
    en «EN» y «FERMERIA», y el título se leía «ESPECIALISTAS EN EN». Sólo se
    unen si juntas son una palabra de título: «EN» / «CARTAGENA» no.
    """
    from .graduado import VOCABULARIO_DE_LOS_TITULOS

    # El nombre a máquina partido al final del renglón del formulario: «LIBARDO
    # AL-» / «VAREZ MANTILLA», «CARLOS MON -» / «SALVE PORTO», «DORIS DEL SO­» /
    # «CORRO» (1985-1986-1987 TOMO I, 2026-11-27: seis de diez nombres de la
    # muestra perdían su mitad). Con un espacio antes del guion, no si lo de
    # delante es un enlace: «DE -» / «CARTAGENA» no es una palabra.
    def unir_el_nombre(hallado: re.Match[str]) -> str:
        if hallado.group("espacio") and _plano(hallado.group("antes")) in _ENLACES_DEL_NOMBRE | {"AL", "A", "EL", "EN"}:
            return hallado.group(0)
        return hallado.group("antes") + hallado.group("despues")

    texto = _NOMBRE_PARTIDO.sub(unir_el_nombre, texto or "")
    texto = texto.replace("\xad\n", "").replace("\xad", "")
    # Y la palabra partida con guion al final del renglón: «al estu- / diante»
    # (UPD3859802 pág. 1, la franja del nombre, 2026-11-13).
    texto = re.sub(r"([a-záéíóúñ])-\s*\n\s*([a-záéíóúñ])", r"\1\2", texto)

    def unir(hallado: re.Match[str]) -> str:
        junta = _plano(hallado.group(1) + hallado.group(2))
        return hallado.group(1) + hallado.group(2) if junta in VOCABULARIO_DE_LOS_TITULOS else hallado.group(0)

    return _PARTIDA_EN_DOS_RENGLONES.sub(unir, texto)


def completar_acta(acta: ActaDeConsejo, texto: str) -> ActaDeConsejo:
    """El acta con lo que le falte leído de ``texto``; lo ya leído no se toca.

    Sirve para la primera lectura y para releer la hoja con otro motor: la
    capa del escáner, después Tesseract, después la IA si se pidió. Cada uno
    llena sólo los huecos que dejó el anterior.
    """
    texto = con_las_palabras_unidas(texto)
    if (propia := jurado_o_posesion(texto)) is not None:
        # El Jurado de Tesis y la posesión del cargo: ni examen ni título
        # conferido; su título dice lo que es (2026-12-07). El cargo leído
        # mejora la «DILIGENCIA DE POSESION» que dejó una lectura anterior.
        titulo = propia.titulo if acta.titulo in (None, DILIGENCIA_DE_POSESION) else acta.titulo
        nuevo = replace(
            acta,
            numero=acta.numero or propia.numero,
            fecha=acta.fecha
            or fecha_de_grado(texto)
            or (fecha_del_jurado_de_tesis(texto) if propia.titulo == ACTA_DE_JURADO_DE_TESIS else None),
            # Quien toma posesión, leído en su frase -- «compareció … el Señor
            # N. N. con el objeto de» --, gana al nombre suelto que otra regla
            # tomó del juramento: «al Dr. Blanco y declaró» (2026-12-07).
            nombre=propia.nombre or acta.nombre,
            titulo=titulo,
            cedula=acta.cedula or propia.cedula,
            examen=None,
        )
        # La diligencia de varios: el primero nombra el PDF, como en el examen de
        # varios estudiantes, y la nota dice quiénes más (2026-12-10).
        tambien = (f"la diligencia es también de {', '.join(propia.otros)}",) if propia.otros and nuevo.nombre == propia.nombre else ()
        return replace(nuevo, dudas=(*dudas_de(nuevo.nombre, nuevo.titulo), *tambien))
    hecha = constancia(texto)
    if hecha is not None:
        acta = _con_la_constancia(acta, hecha)
    leido = graduado(texto)
    del_examen, titulo_antiguo = examen_antiguo(texto)
    # El acta del Consejo Directivo de 1980: su número, su alumno y el título
    # que le acredita (1980-1984 TOMO I, 2026-11-27).
    numero_del_consejo, alumno_del_consejo, titulo_del_consejo = acta_del_consejo_directivo(texto)
    # Un acta con número es de grado, no de examen: las de examen no lo traen.
    # El examen que no dice cuál («») sigue siéndolo al releerlo con su número:
    # se perdía en la segunda lectura y el acta pasaba por una de grado (2026-11-28).
    examen = acta.examen if acta.examen is not None else (None if acta.numero else examen_de_grado(texto))
    # Del examen, la lectura general sólo vale si es el nombre de una persona:
    # toma el membrete, «SIDAD DE CARTAGENA» (2026-11-28).
    general = leido.nombre if examen is None or es_nombre_de_persona(leido.nombre) else None
    # El acta de nota final de 1974-1978 nombra a su alumno en el renglón de la
    # nota, «"<NOMBRE>--Tres setenta y uno-(3.71)"»; si es uno solo, es el suyo.
    # Y su número va tras el título impreso: «ACTA DE GRADO COLECTIVO Nº 0003»,
    # «ACTA DE GRADO - Nº 0004» (UPD3859700 hojas 119, 122 y 132, 2026-12-03).
    de_la_nota = alumnos_de_la_nota_final(texto) if examen is None else []
    nuevo = replace(
        acta,
        # El acta de examen de Odontología sí lo trae arriba: «Acta No 132» (2026-11-27).
        numero=acta.numero
        or numero_del_consejo
        or (numero_del_examen(texto) if examen is not None else None)
        or leido.numero
        or (numero_y_rango(texto)[0] if examen is None else None),
        fecha=acta.fecha or fecha_de_grado(texto),
        # En el acta antigua el lector moderno toma pedazos del texto corrido
        # («HICHO LO QUE ANTECEDE» por nombre): manda lo que lee el formato antiguo.
        # El renglón de la nota antes que una lectura general que no es de
        # persona, que toma frases del cuerpo: «PARA CONSTANCIA DE TODO LO
        # EXPUESTO». Si la general es una persona («alumno: <NOMBRE>»), manda
        # ella: viene en el orden natural y la nota en el de la lista.
        nombre=acta.nombre
        or del_examen
        or alumno_del_consejo
        or (general if general and es_nombre_de_persona(general) else None)
        or (en_el_orden_del_cuerpo(de_la_nota[0], texto) if len(de_la_nota) == 1 else None)
        or general,
        # El de un examen, completo: un preparatorio sin el ordinal no lo es.
        titulo=next(
            (
                titulo
                for titulo in (
                    titulo_del_examen(examen, otro)
                    for otro in (acta.titulo, titulo_antiguo, titulo_del_consejo, leido.titulo)
                )
                if titulo
            ),
            None,
        ),
        cedula=acta.cedula or leido.cedula,
        examen=examen,
    )
    if examen is not None and examen != PREPARATORIO:
        # El examen de la Facultad de Odontología confiere «Doctor en
        # Odontología» (1952-1971): lo dice el papel aunque el título quede al
        # dorso -- «el título de Doctor -» al pie de la hoja -- o se lea mal; y
        # nunca el «Doctor en Medicina y Cirugía» de la 3362 si el papel no
        # dice Medicina (2026-11-28).
        nuevo = replace(nuevo, titulo=titulo_de_la_facultad(texto, nuevo.titulo))
    # Las dudas son de lo que quedó: una relectura limpia las borra. La nota
    # de la constancia no es una duda y se queda.
    propias = tuple(d for d in acta.dudas if d.startswith("la hoja es una constancia"))
    return replace(nuevo, dudas=(*dudas_de(nuevo.nombre, nuevo.titulo), *propias))


#: Cuántas hojas foliadas a cada lado se miran para saber por dónde va la
#: foliación.
VENTANA_DE_LA_FOLIACION = 8

LEIDO = "leído"
CORREGIDO = "corregido"
DEDUCIDO = "deducido"


def folios_de_la_foliacion(
    leidos: Mapping[int, int], orden: Mapping[int, int]
) -> dict[int, tuple[int, str, int | None]]:
    """El folio de cada hoja foliada, a partir de lo que se leyó de su esquina.

    ``leidos`` es el folio que la IA leyó en cada página; ``orden``, el puesto
    de cada página entre las hojas foliadas del libro (la primera foliada es 1).
    La foliación es seguida, así que en un tramo del libro el folio y el puesto
    van a la par: folio = puesto + un desfase, que sólo cambia donde una hoja
    foliada no se vio. Ese desfase, el que comparten las lecturas vecinas:

    * confirma la lectura que lo cumple;
    * corrige la que no -- un «140» leído «146» --, si dos o más vecinas
      coinciden en otro;
    * y da el folio de la hoja que no se leyó cuando las lecturas de antes y de
      después están de acuerdo.

    Devuelve, por página, el folio, cómo se supo (``LEIDO``, ``CORREGIDO`` o
    ``DEDUCIDO``) y lo que se había leído, si se leyó otra cosa.
    """
    from collections import Counter

    por_puesto = sorted((puesto, pagina) for pagina, puesto in orden.items())
    desfase = {
        orden[pagina]: folio - orden[pagina] for pagina, folio in leidos.items() if pagina in orden
    }
    resultado: dict[int, tuple[int, str, int | None]] = {}
    for puesto, pagina in por_puesto:
        cerca = [
            valor
            for otro, valor in desfase.items()
            if otro != puesto and abs(otro - puesto) <= VENTANA_DE_LA_FOLIACION
        ]
        comun, veces = Counter(cerca).most_common(1)[0] if cerca else (None, 0)
        leido = leidos.get(pagina)
        if leido is not None:
            propio = leido - puesto
            # La que comparten dos vecinas o más tampoco se corrige: donde el
            # libro vuelve a empezar -- el de preparatorios de 1945 cosido detrás
            # de los finales, que empieza en 1 (UPD3860000 pág. 163) -- a cada
            # lado hay ocho vecinas con otro desfase.
            if comun is None or propio == comun or veces < 2 or cerca.count(propio) >= 2:
                resultado[pagina] = (leido, LEIDO, None)
            else:
                resultado[pagina] = (puesto + comun, CORREGIDO, leido)
            continue
        antes = [desfase[o] for o in sorted(desfase) if o < puesto][-1:]
        despues = [desfase[o] for o in sorted(desfase) if o > puesto][:1]
        if antes and despues and antes == despues:
            resultado[pagina] = (puesto + antes[0], DEDUCIDO, None)
    return resultado


def con_la_franja(acta: ActaDeConsejo, texto: str, confianza: Mapping[str, float]) -> ActaDeConsejo:
    """El acta con la franja del graduado releída: cada dato, de la lectura que más vale.

    ``texto`` es la parte de la hoja del encabezado a la cédula leída otra vez
    con Tesseract, y ``confianza`` lo seguro que estuvo de cada palabra.
    """
    from .graduado import Graduado, fusionar

    capa = Graduado(nombre=acta.nombre, titulo=acta.titulo, cedula=acta.cedula, numero=acta.numero)
    junto = fusionar(capa, graduado(texto), confianza)
    return replace(
        acta,
        numero=junto.numero,
        nombre=junto.nombre,
        titulo=junto.titulo,
        cedula=junto.cedula,
        fecha=acta.fecha or fecha_de_grado(texto),
        dudas=junto.dudas,
    )


def le_falta_algo(acta: ActaDeConsejo) -> bool:
    """Si a un acta de graduado le falta algo que el FUID pide, o trae algo dudoso."""
    if acta.rotulo != ROTULO:
        return False
    if acta.examen is not None:
        # El acta de examen no trae número ni cédula: pedirlos sería pagar por
        # releer cada hoja manuscrita del libro.
        return bool(acta.dudas or not all((acta.fecha, acta.nombre, acta.titulo)))
    if acta.constancia:
        # Una constancia no trae cédula ni título: pedirlos sería pagar por
        # releer una y otra vez una hoja que no los tiene.
        return not all((acta.numero, acta.fecha, acta.nombre))
    dudas = [d for d in acta.dudas if not d.startswith("la hoja es una constancia")]
    return bool(
        dudas or not all((acta.numero, acta.fecha, acta.nombre, acta.titulo, acta.cedula))
    )


# -- la IA que lee el acta como una persona ----------------------------------------

#: Lo que se le pide al lector de texto de la IA sobre la hoja que ya leyó el OCR
#: de pago. En los formularios de 1997-2001 la máquina escribió los datos
#: corridos de sus renglones -- «al estudiante FAIMA / LUZ FELFLE CASTILLA», el
#: título en dos renglones, el número del acta junto al día -- y ninguna regla
#: fija los pone en su sitio; una persona sí (UPD3859808, Odontología,
#: 2026-10-31). Lo que devuelve se valida contra el texto: ninguna palabra ni
#: cifra que la hoja no diga.
INSTRUCCIONES_DEL_ACTA_DE_GRADO = (
    "Eres archivista de la Universidad de Cartagena. Recibes el texto, leído por OCR, de un acta de "
    "grado (o de una constancia de la secretaría que copia un acta de grado). Es un formulario "
    "rellenado a máquina: los datos pueden haber quedado corridos de su renglón y el OCR puede "
    "devolverlos en otro orden.\n\n"
    "Devuelve exactamente estas cinco líneas, sin nada más:\n"
    "NUMERO: el número del acta de grado (el que sigue a «ACTA DE GRADO No.»; no el número impreso al pie "
    "del formulario ni el de la resolución)\n"
    "FECHA: la fecha de la ceremonia en DD-MM-AAAA (la de «a los … días del mes de …»; no la de la resolución "
    "ni la de expedición)\n"
    "TITULO: el título otorgado completo, aunque ocupe dos renglones (por ejemplo «ESPECIALISTA EN ENFERMERIA "
    "MATERNO INFANTIL CON ENFASIS EN NEONATOLOGIA»)\n"
    "NOMBRE: el nombre completo del graduado tal como aparece, nombres y apellidos en el orden del acta, "
    "aunque esté partido en dos renglones (no el rector, el decano, la secretaria ni quien firma)\n"
    "CEDULA: el número de la cédula del graduado, sólo cifras\n\n"
    "Razona antes de responder:\n"
    "- El NOMBRE es lo que sigue a «al estudiante» o «a la estudiante» y puede seguir en el renglón de abajo "
    "hasta «portador(a) de la cédula»: «al estudiante VIVIAN LOPEZ / VERHELST ---- portador» es VIVIAN LOPEZ "
    "VERHELST. El título va en otro renglón aunque el OCR lo monte encima: ninguna palabra del título "
    "(ESPECIALISTA, ENFERMERIA, MEDICO QUIRURGICA, CON ENFASIS EN…, Y RECUPERACION, NEUROCIRUGIA) es del nombre; "
    "devuélvela en TITULO. Tampoco son del nombre el «No.» ni la cédula que sigue, el lugar de expedición "
    "(«de Cartagena»), ni los nombres del pie bajo «Rector», «Decano» o «Secretario General».\n"
    "- El número puede venir como «Nº», «No.» o «#».\n"
    "- En una constancia que dice «… aparece relacionada entre otros el nombre de la estudiante X», el NOMBRE es "
    "X y el TITULO es sólo el título otorgado.\n"
    "- En una constancia que nombra a varios graduados, el nombre es el de quien la constancia señala; si no "
    "señala a ninguno, NINGUNO.\n"
    "- En un acta manuscrita de graduación colectiva, si el espacio tras «al estudiante» está vacío o con «x x», "
    "el NOMBRE es el primero de los graduados que el acta nombra (subrayado en la frase o el 1 de su lista), y "
    "la CEDULA, la suya si está escrita.\n"
    "- Si es un acta manuscrita antigua de examen («se constituyó el Consejo Examinador … con el fin de practicar "
    "el quinto examen preparatorio de grado del alumno …», o el examen final de grado), el NOMBRE es el del "
    "alumno examinado, la FECHA la del examen, y el TITULO el que se le confirió («DOCTOR EN MEDICINA Y "
    "CIRUGIA») o, si es un preparatorio, cuál («QUINTO EXAMEN PREPARATORIO DE GRADO»). Esas actas no tienen "
    "número ni cédula: NINGUNO.\n"
    "- Cada palabra y cada cifra tiene que estar escrita en el texto: no corrijas ni inventes.\n"
    "- Si un dato no está, escribe NINGUNO."
)

#: Las palabras de un título profesional: un «título» sin ninguna -- «FAIMA»,
#: «FECHA» -- es un pedazo de otro renglón.
_DEL_GRADO = re.compile(
    r"ESPECIALIST|ENFERMER|LICENCIAD|MAGISTER|MAESTR|DOCTOR|ODONTOLOG|MEDIC|BACTERIOLOG|QUIMIC|"
    r"FARMACEUT|INGENIER|ABOGAD|ADMINISTRAD|ECONOMIST|CONTADOR|PSICOLOG|TRABAJADOR|TECNOLOG|TECNIC|"
    r"NUTRICION|FONOAUDIOLOG|BIOLOG|MATEMATIC|FISIC|HISTORIADOR|FILOSOF|COMUNICADOR|ARQUITECT|"
    r"PROFESIONAL|NORMALISTA|SOCIOLOG|ANTROPOLOG|LINGUIST|ESTADISTIC|ZOOTECNIST|AGRONOM|VETERINARI|PREPARATORIO|"
    # Los otros exámenes de Medicina (UPD3859689, 2026-11-30), y la suficiencia
    # y la admisión, que el PDF perdía: «NOMBRE.pdf» (2026-12-03).
    r"SUPLETORIO|HABILITACION|REVALIDACION|EXAMEN DE REVISION|EXAMEN FINAL|EXAMEN DE SUFICIENCIA|EXAMEN DE ADMISION"
    # El examen anual de los cursos (UPD3859682, 2026-12-07).
    r"|EXAMEN ANUAL"
    # El Jurado de Tesis y la posesión del cargo: lo que va donde el título (2026-12-07).
    r"|JURADO DE TESIS|^(?:POSESION DEL CARGO|DILIGENCIA DE POSESION)"
)


#: Lo que nombra a la institución y no un título: «CORTE DE LA FACULTAD DE MEDICINA»
#: trae «MEDIC» y no es un título (UPD3859700 pág. 108, 2026-12-02).
_DE_LA_INSTITUCION = re.compile(r"\b(?:FACULTAD|UNIVERSIDAD|DECANATO|CONSEJO|CORTE|SECRETARIA|DEPARTAMENTO|DIVISION)\b")


def es_un_titulo(texto: str | None) -> bool:
    """Si dice un título profesional: lleva al menos una palabra de grado.

    Si además nombra a la institución -- la Facultad, la Universidad, el
    Decanato --, sólo si el grado va delante: «DOCTOR EN MEDICINA DE LA
    FACULTAD…» sí, «CORTE DE LA FACULTAD DE MEDICINA» no.
    """
    if not texto:
        return False
    plano = _plano(texto).strip()
    if _DEL_GRADO.search(plano) is None:
        return False
    return not (_DE_LA_INSTITUCION.search(plano) and not _DEL_GRADO.match(plano))


def empieza_por_su_grado(texto: str | None) -> bool:
    """Si el texto abre con una palabra de grado: «MEDICO CIRUJANO», «DOCTOR EN MEDICINA».

    Un título empieza por su grado; lo que sólo lo lleva detrás -- «LARA PINO
    TOMAS RAFAEL LARA CONTADOR», el alumno con su padre y el oficio del padre --
    es el lugar de una persona (2026-12-09).
    """
    return bool(texto) and _DEL_GRADO.match(_plano(texto).strip()) is not None


#: Las palabras de grado que, pegadas detrás de otras letras, dicen que el
#: nombre y el título se leyeron juntos: «ENRIODONTOLOGO» es «ENRI… ODONTOLOGO».
_GRADO_PEGADO = re.compile(r"[A-Z]{2}(?:ODONTOLOG|ENFERMER|DOCTOR|LICENCIAD|ESPECIALIST)")


def titulo_revuelto(texto: str | None) -> bool:
    """Si el título leído es un trozo de frase o va pegado al nombre: la hoja se leyó mal.

    «POR MEDICO DE LA UNIVERSIDAD», «BFUAVIHES MIM POR MEDICO DE LA DE
    OCTUBHS», «FLODNEY ENRIODONTOLOGO»: la capa de texto de tres actas a
    máquina de Odontología (2026-11-28). Un título no lleva «POR».
    """
    plano = _plano(texto or "")
    return "POR" in re.findall(r"[A-Z]+", plano) or _GRADO_PEGADO.search(plano) is not None


def datos_de_la_ia(respuesta: str, texto: str) -> dict[str, object]:
    """Lo que la IA leyó del acta, campo por campo, si la hoja lo dice; lo demás no se devuelve.

    Una palabra o una cifra que no está en el texto descarta el campo entero:
    un dato inventado es peor que uno por revisar.
    """
    palabras_del_texto = set(re.findall(r"[A-Z]+", _plano(texto)))
    cifras_del_texto = re.sub(r"\D", "", texto)
    examen = examen_de_grado(texto)
    datos: dict[str, object] = {}
    for linea in (respuesta or "").splitlines():
        campo, _, valor = linea.partition(":")
        campo, valor = _plano(campo).strip(" -*"), valor.strip(" *`")
        if not valor or "NINGUNO" in _plano(valor):
            continue
        if campo in ("NOMBRE", "TITULO"):
            # Con sus tildes y su Ñ, como en el acta; se comparan sin ellas.
            palabras = re.findall(r"[A-ZÁÉÍÓÚÜÑ]+", valor.upper())
            dice_la_hoja = palabras and all(_plano(palabra) in palabras_del_texto for palabra in palabras)
            if campo == "NOMBRE" and dice_la_hoja and len(palabras) >= 2:
                datos["nombre"] = " ".join(palabras)
            elif campo == "TITULO" and dice_la_hoja and es_un_titulo(valor):
                # El de un examen, completo y con su última palabra bien: la IA
                # devolvía «PREPARATORIO» a secas, o «… EN MEDICINA Y GEOGRAFIA».
                titulo = titulo_del_examen(examen, " ".join(palabras))
                if titulo:
                    datos["titulo"] = titulo
        elif campo == "CEDULA":
            cifras = re.sub(r"\D", "", valor)
            if 6 <= len(cifras) <= 11 and cifras in cifras_del_texto:
                datos["cedula"] = cifras
        elif campo == "NUMERO":
            # Sólo el que sigue a «ACTA DE GRADO No.»: con el número en blanco, la
            # IA daba el de la resolución (0816) o el folio (73/V) (UPD3859808).
            # Hasta diez cifras: las actas de 2006 en adelante son «05408120»,
            # y con cuatro quedaba «0540», que el texto no confirma (2026-11-12).
            numero = re.search(r"\d{1,10}", valor)
            if numero and re.search(
                rf"ACTA\W+DE\W+GRADO\W{{0,3}}N\S{{0,3}}\s*0*{int(numero.group(0))}(?!\d)", _plano(texto)
            ):
                datos["numero"] = numero.group(0)
        elif campo == "FECHA":
            partes = re.fullmatch(r"(\d{1,2})\D(\d{1,2})\D(\d{4})", valor.strip())
            if partes:
                dia, mes, anio = (int(parte) for parte in partes.groups())
                fecha = _fecha(dia, mes, str(anio))
                if fecha is not None and _la_hoja_dice_la_fecha(fecha, texto):
                    datos["fecha"] = fecha
    return datos


def _la_hoja_dice_la_fecha(fecha: date, texto: str) -> bool:
    """Si el texto trae esa fecha: la misma que lee la regla, o, si la regla no lee ninguna, su mes y su año.

    Si la regla lee otra, no: «a los Catorce ( 03 ) días» es el día 14 y el 03
    es el número del acta corrido junto al día (UPD3859808 pág. 138).
    """
    de_la_regla = fecha_de_grado(texto)
    if de_la_regla is not None:
        return de_la_regla == fecha
    plano = _plano(texto)
    mes = MESES_EN_LETRAS[fecha.month]
    cifras = re.sub(r"\b(19|20) (\d\d)\b", r"\1\2", re.sub(r"(?<=\d)[.,](?=\d{3})", "", plano))
    return mes in plano and str(fecha.year) in cifras


MESES_EN_LETRAS = {
    1: "ENERO", 2: "FEBRERO", 3: "MARZO", 4: "ABRIL", 5: "MAYO", 6: "JUNIO", 7: "JULIO",
    8: "AGOSTO", 9: "SEPTIEMBRE", 10: "OCTUBRE", 11: "NOVIEMBRE", 12: "DICIEMBRE",
}


# -- el nombre manuscrito, leído tres veces --------------------------------------

#: Cuánto se parecen dos lecturas de una palabra para ser la misma palabra mal leída.
PARECIDO_DE_UNA_LECTURA = 0.6


def lecturas_del_nombre(texto: str, conocidas: Collection[str] = ()) -> tuple[str | None, str | None]:
    """Las dos veces que un acta manuscrita escribe el nombre: arriba como título, y en «del alumno …».

    Sólo lo que es el nombre de una persona, sin el «Señor» delante
    (``_alumno_del_texto``, ``_nombre_de_arriba``; 2026-11-28). ``conocidas``
    -- los nombres hispanos -- protege un nombre que se parece a un
    tratamiento: SARA no es «Srta.».
    """
    return _nombre_de_arriba(texto), _alumno_del_texto(texto, conocidas)


@dataclass(frozen=True, slots=True)
class VotoDelManuscrito:
    """Lo que dejan las tres lecturas del nombre de un acta manuscrita."""

    nombre: str | None
    #: Por qué revisarlo en el papel, con las tres lecturas; ``None`` si quedó confirmado.
    duda: str | None = None
    #: Las palabras del nombre que quedaron en empate: las que la Revisión tiene
    #: que mirar (``NombreVotado.sin_confirmar``). Hasta el 2026-11-28 el empate
    #: quedaba sólo en observaciones y el nombre no llegaba a la Revisión.
    sin_confirmar: tuple[str, ...] = ()
    #: Las lecturas que votaron, en su orden -- arriba, en el texto, ampliada --,
    #: sin las que faltan: las que ve el juez del nombre y la Revisión.
    lecturas: tuple[str, ...] = ()


def nombre_de_tres_lecturas(
    arriba: str | None, del_texto: str | None, ampliado: str | None, conocidas: Collection[str] = ()
) -> tuple[str | None, str | None]:
    """El nombre que confirman las lecturas de un acta manuscrita, y por qué revisarlo si no lo confirman.

    Lo mismo que ``voto_de_tres_lecturas``, en el par de siempre.
    """
    voto = voto_de_tres_lecturas(arriba, del_texto, ampliado, conocidas)
    return voto.nombre, voto.duda


def voto_de_tres_lecturas(
    arriba: str | None, del_texto: str | None, ampliado: str | None, conocidas: Collection[str] = ()
) -> VotoDelManuscrito:
    """El nombre que confirman las lecturas de un acta manuscrita, por qué revisarlo y qué palabras no se confirman.

    Palabra por palabra, la del renglón ampliado vale por dos -- se lee sola y
    más grande -- y las de la página, una cada una. Una palabra queda si suma
    más que las demás grafías; en empate, la que está en la lista de nombres
    conocidos, y si ninguna lo está, la de arriba, y el nombre va a revisión con
    las tres lecturas: «Espiulla», «Espinella» o Espriella (UPD3860000, 1925)
    no lo decide nadie sin el papel delante. Lo que no se confirma no se da
    por seguro: sus palabras van en ``sin_confirmar`` (2026-11-28).
    """
    leidas = tuple(lectura for lectura in (arriba, del_texto, ampliado) if lectura)
    base = _nombre_confirmado(arriba, del_texto) or ampliado
    if not base:
        return VotoDelManuscrito(None, lecturas=leidas)
    lecturas = [(arriba, 1.0), (del_texto, 1.0), (ampliado, 2.0)]
    elegidas: list[str] = []
    dudosas: list[str] = []
    sin_confirmar: list[str] = []
    for palabra in base.split():
        votos: dict[str, float] = {}
        for lectura, peso in lecturas:
            if not lectura:
                continue
            parecida = max(
                lectura.split(), key=lambda otra: difflib.SequenceMatcher(None, palabra, otra).ratio(), default=None
            )
            # En las de dos letras -- «Mª», leída «ME» o «MA» -- basta la primera.
            if parecida and (
                difflib.SequenceMatcher(None, palabra, parecida).ratio() >= PARECIDO_DE_UNA_LECTURA
                or (len(palabra) <= 2 and len(parecida) <= 2 and palabra[0] == parecida[0])
            ):
                votos[parecida] = votos.get(parecida, 0.0) + peso
        if not votos:
            elegidas.append(palabra)
            continue
        maximo = max(votos.values())
        empatadas = [grafia for grafia, peso in votos.items() if peso == maximo]
        if len(empatadas) == 1:
            elegidas.append(empatadas[0])
            continue
        conocida = [grafia for grafia in empatadas if grafia in conocidas]
        if len(conocida) == 1:
            elegidas.append(conocida[0])
            continue
        elegidas.append(palabra)
        dudosas.append("/".join(sorted(empatadas)))
        sin_confirmar.append(palabra)
    nombre = " ".join(elegidas)
    if not dudosas:
        return VotoDelManuscrito(nombre, lecturas=leidas)
    donde_se_leyo = "; ".join(
        f"{donde}: {lectura}"
        for donde, lectura in (("arriba", arriba), ("en el texto", del_texto), ("ampliado", ampliado))
        if lectura
    )
    return VotoDelManuscrito(
        nombre,
        f"nombre por confirmar en el papel ({', '.join(dudosas)}): la letra a mano se leyó distinto — {donde_se_leyo}",
        tuple(sin_confirmar),
        leidas,
    )


# -- lo que se saca del renglón de arriba ya pagado, y la fecha en el orden del libro --


def ordinal_del_renglon(texto: str | None) -> str | None:
    """Cuál preparatorio dice el renglón de arriba del acta, leído ampliado: «QUINTO EXAMEN PREPARATORIO DE GRADO».

    «(5º Preparatorio)», «3er Preparatorio», «el quinto preparatorio»: el
    renglón que ``_renglon_del_nombre`` ya pagó para confirmar el nombre trae
    también el ordinal, que a página entera la IA a veces no lee -- quince
    actas de la 3362 quedaban sin decir cuál preparatorio (2026-11-04) --.
    ``None`` si el renglón no lo dice: no se adivina.
    """
    if not texto:
        return None
    plano = _plano_del_examen(texto)
    cual = _PREPARATORIO.search(plano)
    if cual:
        return f"{cual.group(1)} EXAMEN PREPARATORIO DE GRADO"
    de_arriba = _PREPARATORIO_DE_ARRIBA.search(plano)
    if de_arriba and de_arriba.group(1) in _ORDINALES:
        return f"{_ORDINALES[de_arriba.group(1)]} EXAMEN PREPARATORIO DE GRADO"
    return None


def dice_cual_preparatorio(titulo: str | None) -> bool:
    """Si el título de un preparatorio dice cuál es: «QUINTO EXAMEN PREPARATORIO DE GRADO» sí, «EXAMEN PREPARATORIO» no."""
    return titulo_del_examen(PREPARATORIO, titulo) is not None and "PREPARATORI" in _plano(titulo or "")


#: Cuánto puede ir la fecha de un acta antes de la anterior o después de la
#: siguiente del libro sin darla por mal leída. El libro de exámenes va casi en
#: orden -- el 22, el 21, el 25 de marzo (UPD3859999) --: varios exámenes por
#: día y por semana, en cualquier orden entre ellos. Un mes o un día mal leídos
#: -- «Marzo» leído «Mayo», «22» leído «2» -- caen fuera. No está medido sobre
#: el papel: una semana es el orden en que el libro no se fía (2026-11-28).
HOLGURA_DEL_ORDEN_DEL_LIBRO = timedelta(days=7)


def casa_con_el_orden(
    fecha: date, anterior: date, siguiente: date, holgura: timedelta = HOLGURA_DEL_ORDEN_DEL_LIBRO
) -> bool:
    """Si la fecha cabe entre la del acta anterior y la de la siguiente del libro, con su holgura."""
    return anterior - holgura <= fecha <= siguiente + holgura


def fecha_fuera_del_orden(
    leida: date | None,
    anterior: date | None,
    siguiente: date | None,
    holgura: timedelta = HOLGURA_DEL_ORDEN_DEL_LIBRO,
) -> bool:
    """Si la fecha de un acta no casa con el orden del libro: fuera de las de sus vecinas, que sí van en orden.

    Un día o un mes mal leídos entre vecinas del mismo año -- el 21-08-1926
    entre el 20 y el 25 de marzo de 1926 -- o una fecha antes de la anterior o
    después de la siguiente, más allá de ``HOLGURA_DEL_ORDEN_DEL_LIBRO``. Sin
    las dos vecinas no se sabe cuál de las dos se leyó mal, y con las vecinas
    fuera de orden entre sí, tampoco: no se dice nada.

    ``holgura`` es la del libro cuando el modelo de series la aprendió
    (``domain/modelo_de_series.py``, 2026-11-28); sin modelo, la de siempre.
    """
    if leida is None or anterior is None or siguiente is None or anterior > siguiente:
        return False
    return not casa_con_el_orden(leida, anterior, siguiente, holgura)


# -- el libro de actas colectivas manuscrito ---------------------------------------
#
# Odontología, UPD3859802 (2026-11-12): un libro a mano de 1983 a 2012 en que
# cada acta gradúa a una promoción entera -- «Acta de Grado Nº 01» con la lista
# de sus 31 graduados debajo, «Acta de Grado Nº 05408120 a 05408124» --, y la
# siguiente empieza a mitad de la hoja en que acaba la anterior. La capa del
# escáner es basura: sólo vale lo que la IA leyó de cada hoja. El operador
# eligió un PDF por acta y una fila del FUID por graduado.


def _por_letra(texto: str) -> str:
    """El texto en mayúsculas y sin tildes, letra por letra: cada posición es la misma que en el original.

    Para cortar el texto de un acta donde empieza la siguiente hace falta la
    posición en el texto de la IA, y `_plano` junta los blancos. Lo que tras
    quitarle la tilde no es una letra ASCII -- «º», «°» -- queda en blanco.
    """
    salida = []
    for letra in texto:
        base = unicodedata.normalize("NFD", letra)[:1]
        salida.append(base.upper() if base.isascii() else " ")
    return "".join(salida)


#: «se llevó a cabo la graduación Colectiva», «ceremonia solemne de graduación
#: colectiva», «la graduación colectera» (la IA con la letra de 1983).
_GRADUACION_COLECTIVA = re.compile(r"GRADUACI\w{1,3}\W+(?:DE\W+)?COLECT\w{2,4}\b")
#: El encabezado de un acta del libro: «Acta de Grado Nº 01», «Acta Nº 1»,
#: «Acta de Grado #03», «Acta de Grado Nº» con el número en el renglón de abajo,
#: y como lo transcribe la IA la letra a mano: «# Acta 02.», «Acto N°02»,
#: «Acta de Prado Nº», «Acta de Acdo Nº» (UPD3859802, 2026-11-13: sin «Nº» el
#: encabezado no se veía, y el número del acta salía de «Resolución Nº 1813»).
_ENCABEZADO_DEL_LIBRO = re.compile(
    r"\bACT[AO]\W{1,3}DE\W{1,3}(?:[GCOP][RH]ADO|GRAD0|ACDO)\b|\bACT[AO]?(?=\W{0,3}(?:N[O0]?(?![A-Z])|#|\d))"
)
#: Las cifras de un número del encabezado, con los puntos y las barras que les
#: pone la IA: «12.008.001.», «05409.169», «054/11254».
_CIFRAS_DEL_NUMERO = r"\d(?:\d|[./](?=\d))*"
# «N2 0003»: así lee el OCR «Nº 0003»; sin esa alternativa delante, el número era el 2.
_NUMERO_DEL_ENCABEZADO = re.compile(
    rf"\W{{0,4}}(?:(?:N2(?=\s+\d)|N[O0]?(?![A-Z])\.?|#)\W{{0,4}})?(?P<numero>{_CIFRAS_DEL_NUMERO})"
)
#: Lo que el título imprime entre «Acta de Grado» y su número: «ACTA DE GRADO
#: COLECTIVO Nº 0003» (UPD3859700 hoja 119, 2026-12-03).
_CALIFICATIVO_DEL_ENCABEZADO = re.compile(r"\W{0,3}(?:COLECTIV[OA]S?|ESPECIAL|INDIVIDUAL|EXTRAORDINARI[OA])\b")
#: «… Nº 05408120 a 05408124», «05412351 - 05412353», «054/1289-a 054/1320»,
#: «2007001, 2007002»: el rango de los números de la promoción. El separador es
#: obligatorio: el «7» suelto debajo de «Acta N° 04» es el folio de la hoja.
_RANGO_DEL_ENCABEZADO = re.compile(
    rf"\s*(?:[-,]\W{{0,2}}(?:A\b|AL\b)?|(?:A|AL|HASTA|Y)\b)\W{{0,3}}(?P<hasta>{_CIFRAS_DEL_NUMERO})"
)
#: Lo que sigue a «Acta No 02 - 26» cuando el 26 es el día de una fecha: «de mayo 1989».
_DIA_DE_UNA_FECHA = re.compile(r"\W{0,3}DE\W+[A-Z]{3,}")
#: El encabezado de un acta abreviada -- la complementaria de la misma ceremonia,
#: sin «En la ciudad de …» --: debajo, el título o la lista. «Acto 04 /
#: Especialista en: Salud Familiar / 1. Pérez Tobias Shirley Margarita», al pie
#: de la hoja 150 de UPD3859802, iba como cola del Acta 03.
_DEBAJO_DEL_ABREVIADO = re.compile(
    r"^\W{0,6}(?:ESPECIALIST|ENFERMER|COMPLEMENTARI|LICENCIAD|CON\W+E\w{0,2}FAS|\d{1,3}\W{1,3}[A-Z]{3,})"
)
#: Lo que puede ir delante del encabezado en su renglón: «# », «Complementario».
_DELANTE_DEL_ABREVIADO = re.compile(r"\W{0,6}(?:[A-Z]{6,14}\W{1,3})?")
#: Lo que dice que el renglón no abre un acta sino que la nombra: una fecha -- el
#: «Acta No 02 - 26 de mayo 1989» arriba de la hoja en que sigue su lista (hoja
#: 4) -- o un año -- «(repite acta N° 03) Resolución 3047 de 14 Dic/2000» --.
_FECHA_EN_EL_RENGLON = re.compile(
    r"\b(?:19|20)\d\d\b|\bDE\W+(?:ENERO|FEBRERO|MARZO|ABRIL|MAYO|JUNIO|JULIO|AGOSTO|SEPTIEMBRE|OCTUBRE|NOVIEMBRE|DICIEMBRE)\b"
)
#: Cuántas letras puede llevar el renglón del encabezado detrás del número para
#: ser un encabezado y no una frase: «Acta 01 de 1990», «Acta No. 01 Postgrado».
LETRAS_DETRAS_DEL_ENCABEZADO = 25
#: Donde empieza el cuerpo de un acta: «En la ciudad de Cartagena a los…», también
#: como lo lee la IA en la letra a mano: «cuidad», «Con la ciudad», «En la unidad»
#: (UPD3859802, hojas 3, 6 y 175: el Acta 05408125 a 05408149 se soldaba a la de
#: arriba porque su cuerpo no se reconocía; 2026-11-13).
_CUERPO_DEL_LIBRO = re.compile(r"\b(?:EN|CON)\W{1,3}LA\W{1,3}[CU]\w{3,5}D\W{1,3}DE\W{1,3}[A-Z]{4,}")
#: Lo que sigue a ese comienzo en un acta, y no en «expedida en la ciudad de…»:
#: el día y el mes, o el año.
_DIA_DEL_CUERPO = re.compile(r"D\w{0,2}AS?\W+DEL\W+MES|\b(?:19|20)\d\d\b|\b1\W?9\d\d\b|NOVECIENTOS|DOS\W+MIL")
#: Cuánto antes del cuerpo se busca su encabezado.
VENTANA_DEL_ENCABEZADO = 250
#: Cuántas letras puede haber en una hoja antes del cuerpo para que el
#: encabezado al pie de la anterior sea suyo: el folio y la «80/V» no cuentan.
LETRAS_DE_LA_CABEZA = 40
#: Cuántas letras de la cola del acta anterior hacen falta en la hoja para decir
#: que su cierre -- la lista, las firmas -- quedó en ella.
LETRAS_DE_UN_CIERRE = 20
#: «al estudiante x x x portador», «al estudiante _______, portador», «al
#: estudiante ……. portador»: el formulario sin el nombre, porque son varios.
#: Posesivos: la racha de rayas no se devuelve (3000 puntos sin «PORTA» detrás
#: tardaban 1,4 s; 2026-12-04).
_ESTUDIANTE_EN_BLANCO = re.compile(
    r"\bESTUDIANTE\W{0,3}(?:(?:X\W{0,3}){2,}|[\\_.\-]{3,}+[\s\\_.,\-]*+)\W{0,3}PORTA"
)
#: Lo que hay entre la «a» y «Portador» cuando el graduado está en blanco: sólo
#: signos y rayas. Posesivo: no hay letras dentro, así que el tramo es uno solo.
_TRAMO_DEL_GRADUADO = re.compile(r"\bA([\W_]*+)PORTA")
#: Las rayas del renglón en blanco.
_RAYAS = frozenset("\\_.-")


def _graduado_en_blanco(letras: str) -> bool:
    """«… el título de Especialista a - - - - - Portador», «a ……… portador(a)»: el graduado en blanco sin «estudiante».

    Dice lo mismo que la expresión que había -- hasta tres signos tras la «a»,
    tres rayas o más (``\\ _ . -``) con hasta dos signos tras cada una, y hasta
    tres signos antes de «Portador» --, pero recorre el tramo una sola vez. La
    expresión probaba todas las maneras de repartir una racha de puntos entre
    rayas y signos, porque un punto es las dos cosas: 22 puntos sin «PORTA»
    detrás tardaban 0,2 s, y cada dos más, el triple; con cuarenta, horas, y el
    trabajo colgado sin latido (2026-12-04, «Ningún texto puede atascar al
    bot»). Aquí se lleva a la vez cada reparto posible, que son pocos: en qué
    parte va y cuántos signos lleva seguidos. Comparada con la expresión sobre
    120.000 tramos al azar: ninguna diferencia.
    """
    for tramo in _TRAMO_DEL_GRADUADO.finditer(letras):
        # («antes», signos) · («rayas», rayas hasta 3, signos) · («despues», signos)
        estados: set[tuple] = {("antes", 0)}
        for letra in tramo.group(1):
            signo = letra != "_"  # el tramo sólo tiene signos (\W) y la raya baja
            raya = letra in _RAYAS
            siguientes: set[tuple] = set()
            for parte, *cuenta in estados:
                if parte == "antes":
                    if signo and cuenta[0] < 3:
                        siguientes.add(("antes", cuenta[0] + 1))
                    if raya:
                        siguientes.add(("rayas", 1, 0))
                elif parte == "rayas":
                    rayas, signos = cuenta
                    if signo and signos < 2:
                        siguientes.add(("rayas", rayas, signos + 1))
                    if raya:
                        siguientes.add(("rayas", min(rayas + 1, 3), 0))
                    if signo and rayas >= 3:
                        siguientes.add(("despues", 1))
                elif signo and cuenta[0] < 3:
                    siguientes.add(("despues", cuenta[0] + 1))
            estados = siguientes
            if not estados:
                break
        if any(parte == "despues" or (parte == "rayas" and cuenta[0] >= 3) for parte, *cuenta in estados):
            return True
    return False
#: «a los siguientes estudiantes», «a las estudiantes»: la frase que nombra a varios.
_A_LOS_ESTUDIANTES = re.compile(r"\bA\W+L[AO]S\W+(?:SIGUIENTES\W+)?ESTUDIANTES\b")
#: Un renglón de la lista de graduados: «1. Karolay Acevedo Jiménez 45.521.842
#: Cartagena», «31. Ramos Caballero Edgardo Javier CC Nº 1.128.049.264 de
#: Cartagena», «2- Nafkay Ahumada Romero».
#: También con el número corregido al lado -- «5 6 Barrios Huerta Lorayda» -- y
#: con «º», «ª» o «-» detrás: «8º Martinez Ramos Efren», «32-34 Edith …».
_RENGLON_NUMERADO = re.compile(
    r"^\W{0,4}(?P<orden>\d{1,3})(?:\s*[.)\-–:ºª°]\s*|\s+)(?:\d{1,3}\W{1,3})?(?P<resto>[^\W\d_].*)$"
)
#: Un renglón numerado, tenga lo que tenga detrás: el «2.» de una lista en
#: blanco o el renglón que la IA no supo leer también es un puesto de la lista.
_PUESTO_DE_LA_LISTA = re.compile(r"^\W{0,4}(?P<orden>\d{1,3})(?:\s*[.)\-–:ºª°]|\s*$|\s+\S)")
#: Un renglón de la lista sin número: con viñeta -- «- Orieta Narvaez Stella
#: del Socorro cc 45.478.083 de Cartagena (Bol)» -- o el nombre solo bajo el
#: título de su sección, con la cédula en el renglón de abajo (UPD3859802, hoja
#: 25: el Acta 04 de 1996 nombra así a sus siete graduados; 2026-11-13).
_RENGLON_SIN_NUMERO = re.compile(r"^(?P<vineta>[-–•·]\s*)?(?P<resto>[^\W\d_].*)$")
#: La cédula con su rótulo delante: «cc 45.478.083», «C.C. Nº 32.732.022».
_CEDULA_CON_ROTULO = re.compile(r"\bC\W{0,2}[CE]\W{0,3}(?:N[O0]?\W{0,3})?\d")
#: La inicial con su punto y el resto de la palabra en minúscula: «Niño O. sario»
#: es Osorio partido por la IA (UPD3859802, hoja 35). Nunca delante de «de», «la»…
_INICIAL_PARTIDA = re.compile(r"\b([A-ZÁÉÍÓÚÑ])\.\s?(?!(?:de|del|la|las|los|y)\b)([a-záéíóúñ]{2,})")
#: La marca de chequeo detrás del nombre: «Niño Osorio /ect», «… ✓».
_VISTO_AL_FINAL = re.compile(r"\s*/\s*[A-Za-z]{0,4}\W*$")
#: Una cédula: grupos de tres cifras con su separador -- «45.521.842»,
#: «45 525 926», «1'101.384.349», «1/143.332.238», «45:409.979», «1. 129.516.130»
#: -- o las cifras seguidas. «22.844.285-6» es la 22.844.285.
#: También con un solo punto -- «9.177901», «45.517404», «45525.602» -- como
#: la IA transcribe la letra a mano: la regla se quedaba con las cifras de
#: detrás del punto (UPD3859802, hoja 142; 2026-11-13).
_CIFRAS_DE_LA_CEDULA = (
    r"(?:\d{1,3}[.,'’´]\s?\d{6}(?!\d)|\d{4,5}[.,'’´]\d{3}(?!\d)"
    r"|\d{1,4}(?:(?:[.,'’´:/]\s?|\s)\d{3}(?!\d)){1,3}|\d{6,10}(?!\d))"
)
_CEDULA_DEL_RENGLON = re.compile(rf"(?<!\d){_CIFRAS_DE_LA_CEDULA}")
_PALABRA_DEL_RENGLON = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")
#: Lo que puede ir entre el nombre y la cédula y no es del nombre: «C.C.»,
#: «c.e» (como transcribe la IA la «c.c» a mano), «cc#», «CCN°».
_NO_ES_DEL_NOMBRE_EN_LA_LISTA = {
    "C", "CC", "CE", "E", "N", "NO", "CCN", "DE", "DEL", "CEDULA", "CIUDADANIA", "CON", "T", "I", "TI",
}
#: El renglón que abre la lista sin números de las actas de 1980: «Las
#: graduandas son:» (UPD3859802, hoja 60; 2026-11-13).
_ABRE_LA_LISTA = re.compile(r"\b(?:GRADUAND|GRADUAD|ESTUDIANTE)\w*\W+SON\W*$")
#: La cédula empezada al final del renglón del nombre, que sigue en el de abajo:
#: «Guadalupe Yáñez Parada con C.C. #34» / «325.259 de Cuenta» es la 34.325.259.
#: «Carmen Teresa Perez Bohanquez con T.I.», «… con C.C. #34»: el nombre dice
#: que su documento va detrás.
_CON_SU_DOCUMENTO = re.compile(r"\bCON\W+(?:C\W?C|T\W?I)\b")
_CEDULA_EMPEZADA = re.compile(r"\bC\W{0,2}C\W{0,3}(?:N[O0]?\W{0,3})?(?P<cifras>\d{1,3})\W*$")
#: Un renglón que sólo trae una cédula -- debajo del nombre, «cc. 32.732.022 de
#: Baranquilla (Atl).», o en la columna aparte, «1. 129.516.130 de Banonguilla»
#: --, sin nombre delante.
_RENGLON_DE_LA_CEDULA = re.compile(
    rf"^\W{{0,4}}(?:(?:C\W{{0,2}}[CE]|CEDULA)\W{{0,3}}(?:N[O0]?\W{{0,3}})?)?(?P<cedula>{_CIFRAS_DE_LA_CEDULA})"
    r"(?:\W.{0,40})?$"
)
#: La marca a lápiz del graduado que no se presentó: «no aparece», y como la lee
#: la IA, «no apmuel», «no apnce» (UPD3859802, 2026-11-13).
_NO_APARECE = re.compile(r"\bNO\W{1,3}AP\w{0,7}\W*$")
NOTA_NO_APARECE = "marcado a lápiz: no aparece"
#: Palabras que no van en el nombre de un graduado: es el orden del día de la
#: ceremonia («1º: Himno de Colombia», «4º: Toma de juramento», hoja 68), que
#: también va numerado, o el pie.
#: También como lo transcribe la IA a mano: «1º Apertura de la sesión», «1º
#: Número a Colombia» (el Himno), hojas 61 y 64 (2026-11-13).
_NO_ES_UN_GRADUADO = re.compile(
    r"\b(?:HIMNO|LECTURA|MOCION|JURAMENTO|DIPLOMAS?|RESOLUCION|ENTREGA|APERTURA|SESION|PALABRAS|DISCURSO"
    r"|INSTALACION|CLAUSURA|BIENVENIDA|INVOCACION|ORACION|FELICITACION|NUMERO\W+A\W+(?:COLOMBIA|CARTAGENA))\b"
)
#: Los títulos dentro de la lista: «Con Énfasis en Neurocirugía», «# ESPECIALISTA
#: EN MEDICO QUIRURGICA», «# COMPLEMENTARIO DE ENFERMERIA» (hoja 16).
_ENFASIS_DE_LA_LISTA = re.compile(r"^\W{0,6}(?:\d{1,3}\W+)?(?:CON\W+)?E\w{0,2}FAS\w{1,3}\W+(?:EN\W+)?(?P<enfasis>[A-Z][A-Z ]{3,60}?)\W*$")
_ESPECIALIDAD_DE_LA_LISTA = re.compile(r"^\W{0,6}(?P<titulo>(?:ESPECIALISTAS?|COMPLEMENTARIO)\b[A-Z :]{0,70}?)\W*$")
#: El acta que dice cuántos gradúa: «se graduaron cuarenta y ocho (48) estudiantes».
_ESTUDIANTES_DECLARADOS = re.compile(r"\(?\s*(\d{1,3})\s*\)?\s+(?:ESTUDIANTES|ALUMN[AO]S|SENORITAS|GRADUAND[AO]S)\b")
#: El acta anulada: «Anulado», «se anula la presente acta».
_ANULADA = re.compile(r"\bANULAD[AO]\b|\bSE\W+ANULA\b")
#: Cuántos puestos en blanco hacen una lista vacía: la del acta anulada (hojas 144-145).
PUESTOS_DE_UNA_LISTA_EN_BLANCO = 5
_CONECTORES_DEL_NOMBRE = {"DE", "DEL", "LA", "LAS", "LOS", "Y"}
PALABRAS_DE_UN_GRADUADO = 7
#: Cuántas hojas del libro tienen que traer la marca de una graduación
#: colectiva con varios graduados para tratarlo como libro colectivo.
HOJAS_DE_UN_LIBRO_COLECTIVO = 2


@dataclass(frozen=True, slots=True)
class GraduadoDelActa:
    """Un graduado de un acta colectiva: su puesto en la lista, su nombre, su cédula y su título."""

    orden: int
    nombre: str | None
    cedula: str | None = None
    #: El suyo si el acta le da uno distinto al común; ``None`` si es el común.
    #: «CON ENFASIS EN NEUROCIRUGIA» se le pone detrás al común.
    titulo: str | None = None
    #: Lo que hay que mirar en el papel de este graduado.
    nota: str | None = None
    #: Su puesto en el texto, de 1 en adelante: la lista vuelve a contar desde
    #: el 1 en cada título («Complementario: 1. …», «Con énfasis en …: 1. …»).
    puesto: int = 0


@dataclass(frozen=True, slots=True)
class ActaDelLibro:
    """Un tramo del libro colectivo: un acta -- con su texto y su cierre -- o las hojas de una ceremonia."""

    #: Su primera y su última hoja del PDF, en el orden del libro.
    desde: int
    hasta: int
    #: El texto del acta, desde su encabezado hasta donde empieza la siguiente:
    #: la cola de la anterior que va en su primera hoja no es suya.
    texto: str = ""
    #: La hoja en que acaba su lista o sus firmas y empieza la siguiente acta:
    #: va en los dos PDF (lo decidió el operador el 2026-11-13) y cuenta en el
    #: de la que empieza en ella.
    cierre: int | None = None
    ceremonia: bool = False
    #: Sus hojas del PDF en el orden del folio impreso, con la del cierre: «(98,
    #: 2)» es el Acta 01 de 1988, que empieza en la hoja 98 y sigue en la 2.
    hojas: tuple[int, ...] = ()
    #: Lo que el reparto razonó y hay que mirar en el papel: el encabezado que
    #: quedó en blanco al pie de su hoja, la portada que va delante.
    notas: tuple[str, ...] = ()

    @property
    def en_el_pdf(self) -> tuple[int, ...]:
        """Sus hojas en el orden en que van en su PDF."""
        return self.hojas or tuple(range(self.desde, self.hasta + 1))


@dataclass(frozen=True, slots=True)
class _Comienzo:
    #: Dónde empieza el acta en la hoja: su encabezado, o su cuerpo si no se lee.
    inicio: int
    #: Dónde empieza y acaba «En la ciudad de …».
    cuerpo: int
    fin_del_cuerpo: int
    #: Si es un acta abreviada, sin cuerpo: el encabezado y debajo el título o la lista.
    abreviada: bool = False


def _comienzos(texto: str) -> list[_Comienzo]:
    """Dónde empieza cada acta en el texto de una hoja: su encabezado y su cuerpo.

    Cada acta del libro abre con «En la ciudad de Cartagena a los … días del
    mes de …», y su encabezado -- «Acta de Grado Nº 02» -- va justo encima. Lo
    que hay antes en la hoja es la cola de la anterior: su lista, sus firmas.
    La complementaria de la misma ceremonia va abreviada: su encabezado al
    principio del renglón y debajo el título o la lista (``_abreviadas``).
    """
    letras = _por_letra(texto)
    hallados: list[_Comienzo] = []
    anterior = 0
    for cuerpo in _CUERPO_DEL_LIBRO.finditer(letras):
        if "EXPEDID" in letras[max(0, cuerpo.start() - 30) : cuerpo.start()]:
            continue
        if not _DIA_DEL_CUERPO.search(letras, cuerpo.end(), cuerpo.end() + 250):
            continue
        desde = max(anterior, cuerpo.start() - VENTANA_DEL_ENCABEZADO)
        encabezados = list(_ENCABEZADO_DEL_LIBRO.finditer(letras, desde, cuerpo.start()))
        inicio = encabezados[-1].start() if encabezados else cuerpo.start()
        hallados.append(_Comienzo(inicio, cuerpo.start(), cuerpo.end()))
        anterior = cuerpo.end()
    hallados += _abreviadas(letras, hallados)
    return sorted(hallados, key=lambda comienzo: comienzo.inicio)


def _abreviadas(letras: str, con_cuerpo: Sequence[_Comienzo]) -> list[_Comienzo]:
    """Las actas abreviadas de la hoja: el encabezado con su número al principio del renglón y, debajo, el título o la lista.

    La complementaria de una ceremonia no repite «En la ciudad de …»: «Acto 04
    / Especialista en: Salud Familiar / 1. Pérez Tobias Shirley Margarita» al
    pie de la hoja 150 de UPD3859802, «ACTA 04. / Especialista en Salud
    Ocupacional» en la 136 (2026-11-13). Sin esto su graduada se contaba en la
    lista del acta de arriba, con su número y su título.
    """
    abreviadas: list[_Comienzo] = []
    for encabezado in _ENCABEZADO_DEL_LIBRO.finditer(letras):
        if any(c.inicio <= encabezado.start() <= c.cuerpo for c in con_cuerpo):
            continue
        principio = letras.rfind("\n", 0, encabezado.start()) + 1
        if not _DELANTE_DEL_ABREVIADO.fullmatch(letras, principio, encabezado.start()):
            continue
        numero = _NUMERO_DEL_ENCABEZADO.match(letras, encabezado.end())
        if numero is None:
            continue
        fin = letras.find("\n", numero.end())
        fin = len(letras) if fin < 0 else fin
        detras = letras[numero.end() : fin]
        if len(re.sub(r"[^A-Z]", "", detras)) > LETRAS_DETRAS_DEL_ENCABEZADO or _FECHA_EN_EL_RENGLON.search(detras):
            continue
        debajo = [renglon for renglon in letras[fin:].splitlines() if renglon.strip()][:3]
        if any(_DEBAJO_DEL_ABREVIADO.match(renglon) for renglon in debajo):
            abreviadas.append(_Comienzo(encabezado.start(), encabezado.start(), fin, abreviada=True))
    return abreviadas


def _encabezado_al_pie(texto: str, desde: int) -> int | None:
    """El encabezado que cierra la hoja sin su cuerpo -- que va arriba de la siguiente --, o ``None``."""
    letras = _por_letra(texto)
    encabezados = [m for m in _ENCABEZADO_DEL_LIBRO.finditer(letras) if m.start() >= desde]
    if not encabezados:
        return None
    detras = re.sub(r"[^A-Z]", "", letras[encabezados[-1].end() :])
    return encabezados[-1].start() if len(detras) <= LETRAS_DE_LA_CABEZA else None


def numero_y_rango(texto: str) -> tuple[str | None, str | None]:
    """El número del acta y el último de su rango, de su encabezado: («05408120», «05408124»), («03», None).

    El primer encabezado del texto, que en el de un acta cortada es el suyo.
    Las cifras van juntas aunque la IA les ponga puntos o barras --
    «054/11254» es 05411254, «12.008.001.» es 12008001 --: con la barra el
    rango salía «054 A 054» (UPD3859802, 2026-11-13). Lo que la IA dejó corto
    lo completa ``rango_reparado`` con la lista y la serie del libro.
    """
    letras = _por_letra(texto)
    encabezado = _ENCABEZADO_DEL_LIBRO.search(letras)
    if encabezado is None:
        return None, None
    desde_aqui = encabezado.end()
    if calificativo := _CALIFICATIVO_DEL_ENCABEZADO.match(letras, desde_aqui):
        desde_aqui = calificativo.end()
    numero = _NUMERO_DEL_ENCABEZADO.match(letras, desde_aqui)
    if numero is None:
        return None, None
    desde = re.sub(r"\D", "", numero.group("numero"))
    # Ningún acta es la cero: un «0» suelto es una cifra que la IA cortó.
    if not desde.strip("0"):
        return None, None
    rango = _RANGO_DEL_ENCABEZADO.match(letras, numero.end())
    if rango is None or _DIA_DE_UNA_FECHA.match(letras, rango.end()):
        return desde, None
    hasta = re.sub(r"\D", "", rango.group("hasta"))
    return desde, hasta if hasta.strip("0") else None


#: Cuántas cifras del final tienen que coincidir para completar con la lista
#: o con la serie un número del rango que la IA dejó corto.
CIFRAS_QUE_CASAN = 3


def rango_reparado(
    desde: str | None, hasta: str | None, cuantos: int, sigue_a: str | None = None
) -> tuple[str | None, str | None, str | None]:
    """El rango del acta con lo que la IA leyó mal arreglado por la lista y la serie: (desde, hasta, nota).

    En UPD3859802 (2026-11-13) la IA leyó «054/11254 a 054/1288» (35
    graduados), «05403125 a 05408149» (25) y «054/1289-a 054/1320»: una cifra
    de menos o una cambiada. Lo arregla lo que el libro sabe -- cuántos nombra
    la lista y dónde acabó el acta anterior (``sigue_a``) -- y sólo si las
    últimas cifras casan; lo arreglado se dice en la nota. Sin con qué
    arreglarlo, el rango se queda como se leyó.
    """
    if not desde or not desde.isdigit() or cuantos < 1:
        return desde, hasta, None
    largo = max(len(desde), len(hasta or ""), len(sigue_a or ""))

    def casa(leido: str | None, deducido: int) -> bool:
        return bool(leido) and str(deducido).zfill(largo)[-CIFRAS_QUE_CASAN:] == leido[-CIFRAS_QUE_CASAN:]  # type: ignore[index]

    if hasta and hasta.isdigit() and len(desde) == len(hasta) == largo and int(hasta) - int(desde) + 1 == cuantos:
        return desde, hasta, None
    leido = f"{desde} A {hasta}" if hasta else desde
    if sigue_a and sigue_a.isdigit() and casa(desde, int(sigue_a) + 1):
        nuevo = str(int(sigue_a) + 1).zfill(largo)
        nuevo_hasta = str(int(nuevo) + cuantos - 1).zfill(largo)
        if hasta is None or casa(hasta, int(nuevo_hasta)):
            nuevo_hasta = nuevo_hasta if hasta is not None or cuantos > 1 else None
            if (nuevo, nuevo_hasta) != (desde, hasta):
                return nuevo, nuevo_hasta, (
                    f"el encabezado se leyó «{leido}»; el número sigue al del acta anterior y la lista nombra "
                    f"{cuantos}: revíselo en el papel"
                )
            return desde, hasta, None
    if hasta and hasta.isdigit() and len(desde) == largo and casa(hasta, int(desde) + cuantos - 1):
        return desde, str(int(desde) + cuantos - 1).zfill(largo), (
            f"el encabezado se leyó «{leido}» y la lista nombra {cuantos}: revíselo en el papel"
        )
    if hasta and hasta.isdigit() and len(hasta) == largo and casa(desde, int(hasta) - cuantos + 1):
        return str(int(hasta) - cuantos + 1).zfill(largo), hasta, (
            f"el encabezado se leyó «{leido}» y la lista nombra {cuantos}: revíselo en el papel"
        )
    return desde, hasta, None


def cedula_valida(cifras: str | None) -> str | None:
    """La cédula si su largo es de una cédula colombiana: de 6 a 8 cifras, o 10 que empiezan por 10 u 11.

    En UPD3859802 (2026-11-13) la IA dejó «228442856» (la 22.844.285 con la
    cifra de control) y «129516130» (la 1.129.516.130 sin el 1, de otra
    graduada): de nueve cifras no hay ninguna.
    """
    if not cifras or not cifras.isdigit():
        return None
    if 6 <= len(cifras) <= 8 or (len(cifras) == 10 and cifras[:2] in ("10", "11")):
        return cifras
    return None


def _nombre_del_renglon(resto: str) -> tuple[list[str], str | None]:
    """Las palabras del nombre de un renglón de la lista y su nota a lápiz, sin la cédula ni lo que la sigue."""
    nota = None
    marca = _NO_APARECE.search(_plano(resto))
    if marca is not None:
        nota = NOTA_NO_APARECE
        resto = resto[: marca.start()]
    entre_parentesis = re.search(r"\(([^)]{6,80})\)", resto)
    if entre_parentesis is not None and re.search(r"\bNO\b", _plano(entre_parentesis.group(1))):
        # «Hernandez Uperla Mª Elena (no se ha graduado ni legalizó acta)».
        nota = f"anotado en el papel: «{entre_parentesis.group(1).strip()}»"
        resto = resto[: entre_parentesis.start()]
    cedula = _CEDULA_DEL_RENGLON.search(resto)
    antes = resto[: cedula.start()] if cedula else resto
    anotado = re.search(r"\(([^)]{6,80})\)", antes)
    if anotado is not None and len(_PALABRA_DEL_RENGLON.findall(antes[: anotado.start()])) >= 2:
        # Lo anotado entre paréntesis delante de la cédula no es del nombre:
        # «Calvo Martinez Susana (hoy Señora de Ortiz)» (hoja 25).
        nota = _con_nota(nota, f"anotado en el papel: «{anotado.group(1).strip()}»")
        resto = resto[: anotado.start()] + " " + resto[anotado.end() :]
        cedula = _CEDULA_DEL_RENGLON.search(resto)
    resto = _INICIAL_PARTIDA.sub(r"\1\2", resto)
    if cedula is None:
        resto = _VISTO_AL_FINAL.sub("", resto)
    cedula = _CEDULA_DEL_RENGLON.search(resto)
    # El nombre acaba en la primera palabra con cifras: la cédula mal leída
    # «4N-434 3N6 9pm» le pegaba «N N PM» (hoja 64).
    con_cifras = re.search(r"\S*\d", resto)
    fin = min(cedula.start() if cedula else len(resto), con_cifras.start() if con_cifras else len(resto))
    palabras = _PALABRA_DEL_RENGLON.findall(resto[:fin])
    while palabras and _plano(palabras[-1]).strip() in _NO_ES_DEL_NOMBRE_EN_LA_LISTA:
        palabras.pop()
    if (
        cedula is None
        and nota is None
        and len(palabras) >= 4
        and palabras[-2].lower() == "de"
        and _plano(palabras[-1]).strip() in LUGARES_DE_EXPEDICION
    ):
        # Sin cédula, el lugar de expedición va pegado al apellido: «…
        # Andrade García de Cartagena». Sólo un lugar: «Lorica Phillips de
        # Porras» y «Zully Moreno de Villalba» son apellidos de casada (hojas
        # 60 y 80, 2026-11-13); «Ana María de la Hoz», un nombre.
        palabras = palabras[:-2]
    return palabras, nota


def _es_un_nombre(palabras: Sequence[str], *, con_cedula: bool = False) -> bool:
    """Si las palabras tienen forma de nombre: de dos a siete, y a lo más una en minúscula que no sea «de», «la»…

    La IA escribe a veces un apellido en minúscula -- «11. Cabrera florez Iris
    del Socorro» --; un renglón del cuerpo que empieza por un número -- «30 de
    Junio de 2006 por medio…», «14 días del mes de julio» -- trae varias.
    """
    if not 2 <= len(palabras) <= PALABRAS_DE_UN_GRADUADO:
        return False
    planas = [_plano(palabra).strip() for palabra in palabras]
    # Dos palabras de nombre por lo menos: «93-880 de Catania» es una cédula
    # partida con su lugar de expedición, no «DE CATANIA» (hoja 60).
    if sum(1 for plana in planas if plana not in _CONECTORES_DEL_NOMBRE) < 2:
        return False
    if any(_CARGO_EN_PALABRA.search(p) for p in planas) or _NO_ES_UN_GRADUADO.search(" ".join(planas)):
        return False
    minusculas = [
        indice
        for indice, (palabra, plana) in enumerate(zip(palabras, planas, strict=True))
        if not palabra[:1].isupper() and plana not in _CONECTORES_DEL_NOMBRE
    ]
    if con_cedula:
        # Con su cédula en el renglón es un graduado aunque la IA le pase la
        # «C» a «b»: «8 bostillo bostillo fruity. 3len 45.422.357» (hoja 74,
        # 2026-11-13). El nombre va como se leyó y lo vota la lectura de la IA.
        return len(minusculas) * 2 <= len(palabras)
    # «10 de la Rosa Sougoly Betty»: la mayúscula, en la primera que no es «de», «la».
    primeras = [palabra for palabra, plana in zip(palabras, planas, strict=True) if plana not in _CONECTORES_DEL_NOMBRE]
    return len(minusculas) <= 1 and (primeras[0][:1].isupper() or primeras[1][:1].isupper())


def graduados_de_la_lista(texto: str) -> list[GraduadoDelActa]:
    """Los graduados de la lista numerada del acta, leídos por regla: «1. Karolay Acevedo Jiménez 45.521.842 Cartagena».

    Es la lectura gratuita: sirve cuando no hay IA, para completar lo que el
    lector de la IA dejó sin escribir y para casar cada cédula con su nombre.
    Un renglón vale si lo que va entre el número y la cédula tiene forma de
    nombre (``_es_un_nombre``); el lugar de expedición que sigue a la cédula no
    es del nombre.

    La cédula es la de su renglón, nunca la de otro (UPD3859802, 2026-11-13:
    la IA las casaba por orden de aparición, y una que faltaba corría todas
    las de detrás). Cuando va sola en el renglón de abajo -- «cc. 32.732.022
    de Baranquilla» -- es del nombre de arriba; cuando la IA transcribió la
    columna de las cédulas aparte, debajo de la de los nombres, se casan por
    su puesto sólo si hay tantas como nombres sin cédula. El graduado marcado a
    lápiz «no aparece» se lista con su nota, y los títulos dentro de la lista
    -- «Con Énfasis en Neurocirugía», «Especialista en Médico Quirúrgica» --
    van con los graduados que los siguen.
    """
    graduados: list[GraduadoDelActa] = []
    vistos: set[tuple[int, str]] = set()
    especialidad: str | None = None
    enfasis: str | None = None
    #: Los graduados sin cédula desde la última que se puso, y las cédulas solas seguidas.
    pendientes: list[int] = []
    columna: list[str] = []
    #: Las cifras de la cédula que el renglón del nombre dejó empezadas.
    empezadas: dict[int, str] = {}
    lista_abierta = False

    def poner(indice: int, cifras: str) -> None:
        graduados[indice] = replace(graduados[indice], cedula=cedula_valida(empezadas.pop(indice, "") + cifras))

    def cerrar_la_columna() -> None:
        if len(columna) == 1 and pendientes and pendientes[-1] == len(graduados) - 1:
            poner(pendientes[-1], columna[0])
            pendientes.clear()
        elif len(columna) >= 2 and len(columna) == len(pendientes):
            for indice, cifras in zip(pendientes, columna, strict=True):
                poner(indice, cifras)
            pendientes.clear()
        elif len(columna) >= 2 and pendientes:
            for indice in pendientes:
                graduados[indice] = replace(
                    graduados[indice],
                    nota=_con_nota(
                        graduados[indice].nota,
                        f"las cédulas van en una columna aparte y no cuadran con los nombres ({len(columna)} "
                        f"cédulas, {len(pendientes)} nombres): revísela en el papel",
                    ),
                )
            pendientes.clear()
        columna.clear()

    renglones = [renglon.replace("|", " ").replace("\\", "").replace("*", "").strip() for renglon in (texto or "").splitlines()]
    renglones = [renglon for renglon in renglones if renglon]
    for indice_del_renglon, limpio in enumerate(renglones):
        plano = _plano(limpio).strip()
        sola = _RENGLON_DE_LA_CEDULA.match(plano)
        if sola is not None:
            columna.append(re.sub(r"\D", "", sola.group("cedula")))
            continue
        cerrar_la_columna()
        if _ABRE_LA_LISTA.search(plano):
            lista_abierta = True
            continue
        # El título de una sección de la lista, aunque lleve número delante:
        # «* 5 Con Enfásis en Cuidados Intensivos:» no es un graduado (hoja 3).
        if seccion := _ENFASIS_DE_LA_LISTA.match(plano):
            enfasis = seccion.group("enfasis").strip()
            continue
        seccion = _ESPECIALIDAD_DE_LA_LISTA.match(plano)
        # Delante del primer graduado, el título de la sección también vale
        # («Especialistas en Salud Ocupacional», hoja 25), pero no el renglón
        # del cuerpo que lo otorga: «… Salud Ocupacional a ______ portador».
        if seccion and (graduados or not re.search(r"\bA$|PORTADOR", seccion.group("titulo").strip(" :"))):
            # Sin el «Según → continúa» con que el renglón pasa a la otra hoja (hoja 142).
            especialidad = re.sub(r"\s+SEGUN$", "", seccion.group("titulo").strip(" :"))
            enfasis = None
            continue
        hallado = _RENGLON_NUMERADO.match(limpio)
        if hallado is not None:
            orden, resto = int(hallado.group("orden")), hallado.group("resto")
        else:
            sin_numero = _RENGLON_SIN_NUMERO.match(limpio)
            siguiente = _plano(renglones[indice_del_renglon + 1]) if indice_del_renglon + 1 < len(renglones) else ""
            con_cedula = bool(_CEDULA_CON_ROTULO.search(plano) or _CON_SU_DOCUMENTO.search(plano)) or (
                bool(_RENGLON_DE_LA_CEDULA.match(siguiente))
                and bool(_CEDULA_CON_ROTULO.match(siguiente.strip()) or siguiente.strip().startswith("CEDULA"))
            )
            # Sin número vale el renglón con viñeta o bajo el título de su
            # sección, y sólo con su cédula rotulada en él o justo debajo: las
            # firmas y el cuerpo no la traen. El nombre solo, sin cédula, no:
            # medido en UPD3859802, por cada graduado bien leído entraban tres
            # firmas y rótulos («Edna Gómez Bustamante / Jefe Dpto Académico»,
            # «Facultad de Enfermería»); esa lista la lee la IA (2026-11-13).
            if sin_numero is None or not con_cedula or not (
                sin_numero.group("vineta") or especialidad or enfasis or lista_abierta
            ):
                continue
            orden, resto = len(graduados) + 1, sin_numero.group("resto")
        palabras, nota = _nombre_del_renglon(resto)
        de_su_renglon = _CEDULA_DEL_RENGLON.search(resto)
        con_cedula = bool(de_su_renglon and cedula_valida(re.sub(r"\D", "", de_su_renglon.group(0))))
        if not _es_un_nombre(palabras, con_cedula=con_cedula):
            continue
        nombre = " ".join(palabra.upper() for palabra in palabras)
        if orden == 0 or (orden, nombre) in vistos:
            continue
        vistos.add((orden, nombre))
        cedula = _CEDULA_DEL_RENGLON.search(resto)
        titulo = None
        if especialidad:
            titulo = f"{especialidad} CON ENFASIS EN {enfasis}" if enfasis else especialidad
        elif enfasis:
            titulo = f"CON ENFASIS EN {enfasis}"
        graduados.append(
            GraduadoDelActa(
                orden=orden,
                nombre=nombre,
                cedula=cedula_valida(re.sub(r"\D", "", cedula.group(0))) if cedula else None,
                titulo=titulo,
                nota=nota,
                puesto=len(graduados) + 1,
            )
        )
        if cedula is None:
            pendientes.append(len(graduados) - 1)
            if empezada := _CEDULA_EMPEZADA.search(plano):
                empezadas[len(graduados) - 1] = empezada.group("cifras")
        else:
            pendientes.clear()
    cerrar_la_columna()
    return graduados


def _con_nota(nota: str | None, otra: str | None) -> str | None:
    """Las dos notas juntas, sin repetir."""
    if not otra or (nota and otra in nota):
        return nota
    return f"{nota}; {otra}" if nota else otra


def puestos_de_la_lista(texto: str) -> int:
    """Cuántos graduados numera la lista del acta, se lean o no sus nombres.

    Cuenta el último número de cada tramo -- la lista vuelve a empezar en el 1
    bajo cada título --, y también los renglones en blanco o que la IA no supo
    leer: la hoja 80 de UPD3859802 trae ocho puestos y la IA sólo transcribió
    un nombre (2026-11-13).
    """
    total, ultimo = 0, 0
    for renglon in (texto or "").splitlines():
        limpio = renglon.replace("|", " ").replace("*", "").strip()
        if _NO_ES_UN_GRADUADO.search(_plano(limpio)):
            continue
        hallado = _PUESTO_DE_LA_LISTA.match(limpio)
        if hallado is None or _RENGLON_DE_LA_CEDULA.match(_plano(limpio)):
            continue
        numero = int(hallado.group("orden"))
        if numero == ultimo + 1:
            ultimo = numero
        elif numero == 1 and ultimo:
            total += ultimo
            ultimo = 1
        elif ultimo < numero <= ultimo + SALTO_DE_UN_RENGLON:
            # Un salto corto es un renglón que no se leyó.
            ultimo = numero
    return total + ultimo


#: Cuántos puestos puede saltarse la lista leída y seguir siendo la misma lista.
SALTO_DE_UN_RENGLON = 3


def estudiantes_declarados(texto: str) -> int | None:
    """Cuántos estudiantes dice el acta que gradúa: «… (48) estudiantes», o ``None``."""
    declarado = _ESTUDIANTES_DECLARADOS.search(_plano(texto or ""))
    return int(declarado.group(1)) if declarado else None


def acta_anulada(texto: str) -> str | None:
    """Por qué el acta está anulada, o ``None``: lo dice el papel, o su lista está en blanco.

    El Acta 05 del 12-12-2003 (UPD3859802, hojas 144-145) se firmó «Anulado»
    con la lista del 1 al 46 vacía: no gradúa a nadie, y el inventario sacaba
    una fila sin nombre (2026-11-13).
    """
    if _ANULADA.search(_plano(texto or "")):
        return "el acta dice que se anuló"
    en_blanco = [renglon for renglon in (texto or "").splitlines() if re.fullmatch(r"\W{0,4}\d{1,3}\W{0,3}", renglon.strip())]
    if len(en_blanco) >= PUESTOS_DE_UNA_LISTA_EN_BLANCO and not graduados_de_la_lista(texto):
        return f"su lista de graduados está en blanco ({len(en_blanco)} puestos sin nombre)"
    return None


def acta_sin_terminar(texto: str) -> str | None:
    """Por qué el acta no gradúa a nadie aunque nadie la anuló, o ``None``: su formulario quedó en blanco y sin lista.

    El Acta 02 del 26-04-2003 (UPD3859802, hoja 138) es el formulario con el
    graduado, la cédula y el título en blanco, sin lista debajo y sin firmas:
    salía una fila sin nombre que decía «no se pudo leer la cédula», como si
    el papel la trajera (2026-11-13).
    """
    letras = _por_letra(texto or "")
    if not (_graduado_en_blanco(letras) or _ESTUDIANTE_EN_BLANCO.search(letras)):
        return None
    if graduados_de_la_lista(texto) or puestos_de_la_lista(texto) or estudiantes_declarados(texto):
        return None
    return "el acta quedó sin terminar: su formulario tiene el graduado en blanco y no trae lista de graduados"


def es_acta_colectiva(texto: str) -> bool:
    """Si el acta gradúa a varios: un rango de números, el estudiante en blanco o una lista de graduados.

    Lo que sólo dice «graduación colectiva» no basta: las actas individuales
    de hoy lo dicen y nombran a un graduado (``tests/test_acta_grado.py``).
    El acta abreviada -- sin «En la ciudad de …», sólo el título y la lista --
    lo es aunque nombre a uno: su graduado está en la lista, no en una frase.
    """
    letras = _por_letra(texto or "")
    lista = graduados_de_la_lista(texto or "")
    return bool(
        numero_y_rango(texto or "")[1]
        or _ESTUDIANTE_EN_BLANCO.search(letras)
        or _A_LOS_ESTUDIANTES.search(letras)
        or len(lista) >= 2
        or (lista and not _CUERPO_DEL_LIBRO.search(letras))
        # El formulario con el graduado en blanco y su nombre en la lista de
        # abajo: «… en Salud Ocupacional a - - - - Portador …» y «1- Edgardo
        # José Niño Osorio» (hoja 35: la fila salía sin nombre; 2026-11-13).
        or (lista and _graduado_en_blanco(letras))
        # «… a cuatro (4) estudiantes … Las graduandas son:» (hoja 60).
        or (estudiantes_declarados(texto or "") or 0) >= 2
    )


def es_hoja_de_acta_colectiva(texto: str) -> bool:
    """Si la hoja abre un acta colectiva: «graduación colectiva» y además varios graduados.

    Varios es el rango «Nº A a B» en un encabezado con su cuerpo, el estudiante
    en blanco, «a los estudiantes» o una lista de dos graduados o más con su
    cédula. «Graduación colectiva» sola, no: las actas individuales modernas la
    dicen (``tests/test_acta_grado.py``, ``tests/test_razonar_lo_que_falta.py``).
    """
    letras = _por_letra(texto or "")
    if not _GRADUACION_COLECTIVA.search(letras):
        return False
    con_rango = any(numero_y_rango(texto[c.inicio : c.cuerpo])[1] for c in _comienzos(texto))
    return bool(
        con_rango
        or _ESTUDIANTE_EN_BLANCO.search(letras)
        or _A_LOS_ESTUDIANTES.search(letras)
        or sum(1 for g in graduados_de_la_lista(texto) if g.cedula) >= 2
    )


def es_libro_de_actas_colectivas(paginas: Sequence[str]) -> bool:
    """Si el libro es de actas colectivas: dos hojas o más que abren un acta colectiva (una, si el PDF es corto)."""
    hojas = sum(1 for texto in paginas if es_hoja_de_acta_colectiva(texto or ""))
    return hojas >= 1 and (hojas >= HOJAS_DE_UN_LIBRO_COLECTIVO or len(paginas) <= 3)


#: El renglón de la esquina de la hoja: el número del libro y la foliación, «157», «81/V».
_RENGLON_DEL_FOLIO = re.compile(r"^\W*\d{1,4}\s*(?:/\s*V)?\W*$", re.IGNORECASE)


def _sin_folio_arriba(texto: str) -> str:
    """La hoja que sigue a otra sin los renglones del folio de arriba.

    El acta Nº 02 de 2006 (UPD3859802, págs. 159-160) deja «al estudiante» al
    pie de una hoja y el nombre arriba de la siguiente, detrás de «157» y
    «81/V»: con ellos en medio, la regla no veía a «Peggy Margarita Nieto
    Periñan» (2026-11-12).
    """
    renglones = texto.splitlines()
    while renglones and (not renglones[0].strip() or _RENGLON_DEL_FOLIO.match(renglones[0].strip())):
        renglones.pop(0)
    return "\n".join(renglones)


#: Cuántos renglones de arriba de la hoja se miran para ver si su lista sigue
#: la del acta de delante: el folio no cuenta, y puede ir antes un renglón como
#: «Resolución Nº 2892 de fecha 5 de diciembre de 2003» (hoja 143).
RENGLONES_DE_ARRIBA = 4
#: Cuántas letras puede traer una hoja -- sin su folio -- para ser una portada
#: o una hoja en blanco: «Pregrado 1980-2012» con su rótulo (hoja 59).
LETRAS_DE_UNA_PORTADA = 60


def _graduado_numerado(renglon: str) -> int | None:
    """El número del renglón si es el de un graduado de la lista -- «45. Omaira Solarte Phenal …» --, o ``None``."""
    limpio = renglon.replace("|", " ").replace("\\", "").replace("*", "").strip()
    plano = _plano(limpio)
    if not limpio or _NO_ES_UN_GRADUADO.search(plano) or _RENGLON_DE_LA_CEDULA.match(plano):
        return None
    hallado = _RENGLON_NUMERADO.match(limpio)
    if hallado is None or not _es_un_nombre(_nombre_del_renglon(hallado.group("resto"))[0]):
        return None
    return int(hallado.group("orden"))


def ultimo_puesto(texto: str) -> int:
    """El último número de la lista que el texto deja abierta: 44 si acaba en «44. …»; 0 si no trae lista."""
    ultimo = 0
    for renglon in (texto or "").splitlines():
        numero = _graduado_numerado(renglon)
        if numero is not None and (numero == 1 or ultimo < numero <= ultimo + SALTO_DE_UN_RENGLON):
            ultimo = numero
    return ultimo


def sigue_la_lista(anterior: str, texto: str) -> bool:
    """Si la hoja sigue la lista del acta de delante: arriba trae el graduado con el número siguiente al último de ella.

    La hoja 64 de UPD3859802 abre con «45. Omaira Solarte Phenal» -- el Acta 02
    de 1980 acabó en el 44 -- y sigue con «La ceremonia estuvo presidida…»; la
    143 abre con «1. Eduardo Isidro Blanco Granados» bajo el «Acta 06 …
    continúa →» de la 142. Las dos salían como «CEREMONIA DE GRADO» con una
    fila vacía, y sus graduados se perdían (2026-11-13).
    """
    renglones = [renglon for renglon in _sin_folio_arriba(texto or "").splitlines() if renglon.strip()]
    for renglon in renglones[:RENGLONES_DE_ARRIBA]:
        numero = _graduado_numerado(renglon)
        if numero is not None:
            return numero == ultimo_puesto(anterior) + 1
    return False


#: Cuántas veces seguidas tiene que repetirse un trozo con letra o cifra para que
#: el renglón sea un bucle de la IA y no la raya en blanco del formulario.
REPETICIONES_DE_UN_BUCLE = 12
_BUCLE = re.compile(rf"((?=[^\W_])[^\W_]{{1,4}}[\W_]{{0,2}})\1{{{REPETICIONES_DE_UN_BUCLE - 1},}}")
#: Cuántos números seguidos con su punto en un renglón son la IA contando sola.
NUMEROS_DE_UN_BUCLE = 20


def renglones_en_bucle(texto: str) -> int:
    """Cuántos renglones de la lectura de la IA son un bucle: «1.1.1.1…», «H. H. H. …», «1. 2. 3. … 100.».

    La IA a veces lee bien el principio de la hoja y se queda repitiendo un
    trozo: la hoja 80 de UPD3859802 trae ocho graduados y devolvió el primero
    y siete renglones de «1.1.1.1…»; la 74, «Galindo Gloria H. H. H. …»
    (2026-11-13). La raya en blanco del formulario -- «a ________ portador»,
    «- - - - -» -- no es un bucle: no trae letras ni cifras.
    """
    return sum(
        1
        for renglon in (texto or "").splitlines()
        if _BUCLE.search(renglon) or len(re.findall(r"\b\d{1,3}\.", renglon)) >= NUMEROS_DE_UN_BUCLE
    )


def _letras_sin_folio(texto: str) -> int:
    """Cuántas letras trae la hoja sin los renglones de su folio."""
    return len(re.sub(r"[^A-Z]", "", _por_letra(_sin_folio_arriba(texto or ""))))


def orden_del_libro(paginas: Sequence[str]) -> list[int]:
    """Las páginas del libro colectivo en el orden de su folio impreso (``orden_por_el_folio``).

    El folio es el que la IA lee arriba de cada hoja (``folio_del_texto``): en
    UPD3859802 las hojas 1 a 12 son los folios 41 a 58 desordenados, y el Acta
    01 de 1988 empieza en la hoja 98 (folio 40) y sigue en la 2 (2026-11-13).
    """
    return orden_por_el_folio(folios_corregidos([folio_del_texto(texto or "") for texto in paginas]))


def reparto_del_libro_colectivo(paginas: Sequence[str], orden: Sequence[int] | None = None) -> list[ActaDelLibro]:
    """El libro colectivo repartido en actas y hojas de ceremonia, en el orden de su folio impreso.

    Un acta empieza en su encabezado -- o en «En la ciudad de …» si el
    encabezado no se lee --, aunque sea a mitad de hoja; la abreviada, en su
    encabezado con el título o la lista debajo. Sus hojas van en el orden del
    folio impreso (``orden_del_libro``), no en el del escaneo: el acta sigue en
    la hoja que lleva el folio siguiente aunque esté lejos en el PDF.

    La hoja que comparten dos actas -- la cola de una, el comienzo de la otra
    -- va en los **dos** PDF (lo decidió el operador el 2026-11-13: en la hoja
    166 quedaban 25 de los 30 graduados del acta de la 165, y su PDF no los
    traía); su ``cierre`` lo dice, y cuenta en el de la que empieza en ella. Dos
    actas que empiezan en la misma hoja salen cada una en su PDF, con esa hoja.

    El texto de cada acta va desde su encabezado hasta donde empieza la
    siguiente. El encabezado al pie de una hoja con el cuerpo arriba de la
    siguiente abre el acta en la hoja del encabezado. Una hoja sin comienzo es
    de la que va delante, salvo la de una ceremonia que no sea la lista de un
    acta -- su lista sigue aunque no traiga cédulas (la hoja 150, ítems 16-31,
    salía como «CEREMONIA DE GRADO») -- y salvo la que no sigue por folio a la
    de delante: dos hojas no se unen a través de un salto del folio impreso.
    Lo que va antes de la primera acta es de la ceremonia.
    """
    total = len(paginas)
    orden = list(orden) if orden is not None else orden_del_libro(paginas)
    textos = [paginas[pagina - 1] or "" for pagina in orden]
    folios = folios_corregidos([folio_del_texto(texto) for texto in textos])

    def salta(puesto: int) -> bool:
        """Si la hoja del puesto no sigue por folio a la de delante en el orden del libro."""
        antes, este = folios[puesto - 2] if puesto > 1 else None, folios[puesto - 1]
        return antes is not None and este is not None and este != antes + 1

    comienzos = {puesto: _comienzos(texto) for puesto, texto in enumerate(textos, start=1)}
    inicios: dict[int, list[int]] = {puesto: [c.inicio for c in hallados] for puesto, hallados in comienzos.items()}
    # El encabezado al pie de una hoja y el cuerpo arriba de la siguiente.
    for puesto in range(1, total):
        siguiente = comienzos[puesto + 1]
        if not siguiente or siguiente[0].abreviada or siguiente[0].inicio != siguiente[0].cuerpo:
            continue
        cabeza = re.sub(r"[^A-Z]", "", _por_letra(textos[puesto][: siguiente[0].cuerpo]))
        if len(cabeza) > LETRAS_DE_LA_CABEZA or salta(puesto + 1):
            continue
        propios = [c for c in comienzos[puesto] if not c.abreviada]
        al_pie = _encabezado_al_pie(textos[puesto - 1], propios[-1].fin_del_cuerpo if propios else 0)
        if al_pie is None or al_pie in inicios[puesto]:
            continue
        inicios[puesto] = sorted([*inicios[puesto], al_pie])
        inicios[puesto + 1] = inicios[puesto + 1][1:]

    def texto_de(parte: list, hasta: int) -> str:
        """El texto de la parte desde su comienzo hasta la hoja ``hasta`` del orden del libro."""
        return "\n".join([textos[parte[0] - 1][parte[3] :], *textos[parte[0] : hasta]])

    partes: list[list] = []  # desde, hasta, ceremonia, inicio (en puestos del orden del libro)
    for puesto, texto in enumerate(textos, start=1):
        sigue = bool(partes) and not salta(puesto)
        if inicios[puesto]:
            partes += [[puesto, puesto, False, inicio] for inicio in inicios[puesto]]
        elif sigue and not partes[-1][2] and sigue_la_lista(texto_de(partes[-1], puesto - 1), texto):
            # Su lista sigue la del acta de delante: es suya aunque diga
            # «La ceremonia estuvo presidida…» (hojas 64 y 143).
            partes[-1][1] = puesto
        elif clase_de_hoja(texto) == CEREMONIA and puestos_de_la_lista(texto) < 2:
            if sigue and partes[-1][2]:
                partes[-1][1] = puesto
            else:
                partes.append([puesto, puesto, True, 0])
        elif sigue:
            partes[-1][1] = puesto
        else:
            partes.append([puesto, puesto, True, 0])

    def hojas(desde: int, hasta: int) -> tuple[int, ...]:
        return tuple(orden[puesto - 1] for puesto in range(desde, hasta + 1))

    hechas: list[ActaDelLibro] = []
    for indice, (desde, hasta, ceremonia, inicio) in enumerate(partes):
        if ceremonia:
            suyas = hojas(desde, hasta)
            hechas.append(ActaDelLibro(suyas[0], suyas[-1], ceremonia=True, hojas=suyas))
            continue
        siguiente = partes[indice + 1] if indice + 1 < len(partes) else None
        if siguiente is not None and not siguiente[2] and siguiente[0] == desde == hasta:
            # La siguiente empieza en la misma hoja: su texto es lo que va entre las dos.
            suyas = hojas(desde, hasta)
            texto = textos[desde - 1][inicio : siguiente[3]].strip()
            hechas.append(ActaDelLibro(suyas[0], suyas[-1], texto, hojas=suyas))
            continue
        trozos = [textos[desde - 1][inicio:], *(_sin_folio_arriba(texto) for texto in textos[desde:hasta])]
        cierre = None
        if siguiente is not None and not siguiente[2] and siguiente[0] == hasta + 1 and not salta(hasta + 1):
            cola = _sin_folio_arriba(textos[hasta][: siguiente[3]])
            if len(re.sub(r"[^A-Z]", "", _por_letra(cola))) >= LETRAS_DE_UN_CIERRE:
                trozos.append(cola)
                cierre = hasta + 1
        suyas = hojas(desde, cierre or hasta)
        hechas.append(
            ActaDelLibro(
                suyas[0],
                suyas[-1],
                "\n".join(trozos).strip(),
                cierre=orden[cierre - 1] if cierre else None,
                hojas=suyas,
            )
        )
    return _con_las_portadas_delante(_sin_encabezados_en_blanco(hechas), paginas)


def _sin_encabezados_en_blanco(partes: list[ActaDelLibro]) -> list[ActaDelLibro]:
    """El reparto sin los encabezados abreviados que quedaron en blanco: no son actas, son una nota de la de delante.

    Al pie de la hoja 140 de UPD3859802 dice «Acto 04 / Especialista en.» y la
    hoja que sigue por folio abre con el Acta 05: el acta 04 se empezó y no se
    escribió. Salía una fila sin graduado, sin fecha y con un PDF de la misma
    hoja que ya va en el del acta 03 (2026-11-13).
    """
    limpias: list[ActaDelLibro] = []
    for parte in partes:
        texto = parte.texto
        en_blanco = (
            not parte.ceremonia
            and len(parte.en_el_pdf) == 1
            and not _CUERPO_DEL_LIBRO.search(_por_letra(texto))
            and puestos_de_la_lista(texto) == 0
            and not graduados_de_la_lista(texto)
        )
        anterior = limpias[-1] if limpias else None
        if en_blanco and anterior is not None and not anterior.ceremonia and parte.en_el_pdf[0] in anterior.en_el_pdf:
            renglon = " / ".join(r.strip() for r in texto.splitlines() if r.strip())
            limpias[-1] = replace(
                anterior,
                notas=(
                    *anterior.notas,
                    f"al pie de la hoja {parte.en_el_pdf[0]} se empezó otra acta («{renglon[:60]}») y quedó en "
                    "blanco: no se inventarió; revísela en el papel",
                ),
            )
            continue
        limpias.append(parte)
    return limpias


def _con_las_portadas_delante(partes: list[ActaDelLibro], paginas: Sequence[str]) -> list[ActaDelLibro]:
    """El reparto con cada portada -- una hoja de ceremonia casi sin letras -- en el PDF del acta que la sigue.

    La hoja 59 de UPD3859802 es la portada «Pregrado 1980-2012» de la segunda
    parte del libro: salía como «CEREMONIA DE GRADO» con una fila vacía en el
    FUID (2026-11-13). Va delante de la primera acta que la sigue; sin acta
    detrás, con la de delante.
    """
    juntas: list[ActaDelLibro] = []
    pendiente: ActaDelLibro | None = None
    for parte in partes:
        portada = parte.ceremonia and all(_letras_sin_folio(paginas[p - 1]) <= LETRAS_DE_UNA_PORTADA for p in parte.en_el_pdf)
        if portada:
            pendiente = parte if pendiente is None else replace(pendiente, hojas=(*pendiente.en_el_pdf, *parte.en_el_pdf))
            continue
        if pendiente is not None and not parte.ceremonia:
            hojas = (*pendiente.en_el_pdf, *parte.en_el_pdf)
            nota = f"la hoja {', '.join(map(str, pendiente.en_el_pdf))} es una portada: va al principio del PDF de esta acta"
            parte = replace(parte, desde=hojas[0], hojas=hojas, notas=(*parte.notas, nota))
        elif pendiente is not None:
            juntas.append(pendiente)
        pendiente = None
        juntas.append(parte)
    if pendiente is not None:
        if juntas and not juntas[-1].ceremonia:
            ultima = juntas[-1]
            hojas = (*ultima.en_el_pdf, *pendiente.en_el_pdf)
            juntas[-1] = replace(ultima, hasta=hojas[-1], hojas=hojas)
        else:
            juntas.append(pendiente)
    return juntas


def paginas_compartidas(partes: Sequence[ActaDelLibro]) -> list[int]:
    """Las hojas que van en dos PDF del libro colectivo: el cierre de un acta y el comienzo de otra."""
    vistas = Counter(pagina for parte in partes for pagina in parte.en_el_pdf)
    return sorted(pagina for pagina, veces in vistas.items() if veces > 1)


def actas_del_libro_colectivo(partes: Sequence[ActaDelLibro], total: int) -> ActasDelPdf:
    """Los tramos del libro colectivo (``reparto_del_libro_colectivo``): uno por acta y uno por cada ceremonia."""
    if not partes:
        return ActasDelPdf(tramos=(TramoDeActa(1, max(1, total)),))
    return ActasDelPdf(
        tramos=tuple(
            TramoDeActa(
                parte.desde,
                parte.hasta,
                ceremonia=parte.ceremonia,
                hojas=len(parte.en_el_pdf),
                paginas_del_pdf=parte.en_el_pdf,
            )
            for parte in partes
        )
    )


def numeros_de_los_graduados(
    desde: str | None, hasta: str | None, cuantos: int
) -> tuple[list[str | None], str | None]:
    """El número del acta de cada graduado, y la nota si el rango no cuadra con la lista.

    Con «Nº 05408120 a 05408124» y cinco graduados, uno por graduado y en el
    orden de la lista: 05408120, 05408121… Si el rango no cuadra con cuántos
    nombra el acta, todos llevan el rango -- «05408120 A 05408124» -- y se
    dice: no se adivina qué número es de quién. Sin rango, el número del acta.
    """
    if desde and hasta and desde.isdigit() and hasta.isdigit():
        if int(hasta) - int(desde) + 1 == cuantos:
            return [str(int(desde) + puesto).zfill(len(desde)) for puesto in range(cuantos)], None
        return [f"{desde} A {hasta}"] * cuantos, (
            f"el acta va del Nº {desde} al {hasta} y nombra {cuantos} graduado(s): no se sabe qué número "
            "es de cada uno; revíselo en el papel"
        )
    return [desde] * cuantos, None


def rotulo_del_acta_colectiva(desde: str | None, hasta: str | None) -> str:
    """«ACTA DE GRADO 05408120 A 05408124», «ACTA DE GRADO No. 03» o «ACTA DE GRADO SIN NUMERO»."""
    if desde and hasta:
        return f"{ROTULO} {desde} A {hasta}"
    if desde:
        return f"{ROTULO} No. {desde}"
    return f"{ROTULO} SIN NUMERO"


#: Lo que se le pide al lector de texto de la IA sobre un acta colectiva: el
#: texto que ya leyó el OCR de pago, cortado donde empieza la siguiente. Lo que
#: devuelve se valida contra ese texto (``lectura_colectiva_de_la_ia``).
INSTRUCCIONES_DEL_ACTA_COLECTIVA = (
    "Eres archivista de la Universidad de Cartagena. Recibes el texto, leído por OCR de un libro manuscrito, "
    "de UN acta de grado colectiva: una sola ceremonia que gradúa a varios estudiantes, nombrados subrayados "
    "en la frase o en una lista numerada debajo del acta («1. Castillo Castilla Freddy  C.C. 45.761.728 de "
    "Cartagena»).\n\n"
    "Devuelve estas líneas y nada más:\n"
    "NUMERO_DESDE: el número del acta (el que sigue a «Acta de Grado Nº»); si es un rango «Nº 05408120 a "
    "05408124», el primero\n"
    "NUMERO_HASTA: el último número del rango, o NINGUNO si el acta lleva un solo número\n"
    "FECHA: la fecha de la ceremonia en DD-MM-AAAA (la de «a los … días del mes de …»; no la de la "
    "resolución)\n"
    "TITULO: el título que otorga el acta («ENFERMERA (O)», «ESPECIALISTA EN SALUD OCUPACIONAL»)\n"
    "y una línea por graduado, en el orden del acta:\n"
    "GRADUADO: n | NOMBRE COMPLETO | CEDULA | TITULO\n\n"
    "Reglas:\n"
    "- Un graduado es cada persona de la lista numerada o subrayada en la frase; nunca el rector, la decana, "
    "la secretaria, el jefe de departamento ni quien firma.\n"
    "- El nombre tal como está escrito y en su orden (a veces van primero los apellidos), sin la cédula, sin "
    "«C.C.» ni «Nº» y sin el lugar de expedición («de Cartagena», «Arjona»).\n"
    "- La cédula, sólo sus cifras; si no está escrita, NINGUNO.\n"
    "- El TITULO del graduado sólo si el acta le da uno distinto del común; si no, NINGUNO.\n"
    "- Si el espacio tras «al estudiante» está vacío, con rayas o con «x x», los graduados son los de la lista.\n"
    "- Cada palabra y cada cifra tiene que estar escrita en el texto: no corrijas ni inventes. Si un dato no "
    "está, NINGUNO; si el acta no nombra a ningún graduado, ninguna línea GRADUADO."
)


@dataclass(frozen=True, slots=True)
class LecturaColectiva:
    """Lo que el lector de la IA entendió de un acta colectiva, ya validado contra su texto."""

    desde: str | None = None
    hasta: str | None = None
    fecha: date | None = None
    titulo: str | None = None
    graduados: tuple[GraduadoDelActa, ...] = ()


def _cifras_seguidas(texto: str) -> str:
    """El texto con las cifras de cada número juntas: «45.521.842» es 45521842.

    Sólo un separador dentro del renglón: con el salto, «05408124» se pegaba al
    folio «158» de la hoja siguiente y el número del rango no se confirmaba.
    """
    return re.sub(r"(?<=\d)[ .,'’´](?=\d)", "", texto or "")


def lectura_colectiva_de_la_ia(respuesta: str, texto: str) -> LecturaColectiva:
    """Lo que la IA leyó de un acta colectiva, campo por campo, si el texto lo dice; lo demás no se devuelve.

    Como ``datos_de_la_ia``: una palabra o una cifra que el texto no trae
    descarta el dato. Del graduado cuyo nombre no se confirma queda el puesto
    -- es un graduado de la lista, y su número de acta depende de él -- con su
    cédula si se confirma, y la nota para revisarlo.
    """
    palabras_del_texto = set(re.findall(r"[A-Z]+", _plano(texto)))
    seguidas = _cifras_seguidas(texto)
    cifras_del_texto = re.sub(r"\D", "", texto)

    def esta_el_numero(valor: str) -> str | None:
        numero = re.search(r"\d{1,10}", valor)
        if numero and re.search(rf"(?<!\d){numero.group(0)}(?!\d)", seguidas):
            return numero.group(0)
        return None

    def palabras_si_estan(valor: str) -> list[str]:
        palabras = re.findall(r"[A-ZÁÉÍÓÚÜÑ]+", valor.upper())
        return palabras if palabras and all(_plano(p).strip() in palabras_del_texto for p in palabras) else []

    datos: dict[str, object] = {}
    graduados: list[GraduadoDelActa] = []
    vistos: set[tuple[str | None, str | None]] = set()
    for linea in (respuesta or "").splitlines():
        campo, _, valor = linea.partition(":")
        campo, valor = _plano(campo).strip(" -*`"), valor.strip(" *`")
        if campo == "GRADUADO":
            partes = [parte.strip(" *`") for parte in valor.split("|")]
            if len(partes) < 2:
                continue
            orden = re.search(r"\d{1,3}", partes[0])
            leido = partes[1] if "NINGUNO" not in _plano(partes[1]) else ""
            palabras = palabras_si_estan(leido)
            nombre = " ".join(palabras) if len(palabras) >= 2 else None
            cedula = None
            if len(partes) > 2 and "NINGUNO" not in _plano(partes[2]):
                cifras = re.sub(r"\D", "", partes[2])
                cedula = cifras if 6 <= len(cifras) <= 11 and cifras in cifras_del_texto else None
            titulo = None
            if len(partes) > 3 and "NINGUNO" not in _plano(partes[3]):
                del_titulo = palabras_si_estan(partes[3])
                titulo = " ".join(del_titulo) if del_titulo and es_un_titulo(partes[3]) else None
            if nombre is None and cedula is None:
                continue
            clave_del_graduado = (nombre, cedula)
            if clave_del_graduado in vistos:
                continue
            vistos.add(clave_del_graduado)
            nota = None
            if nombre is None and leido:
                nota = f"la IA leyó el nombre «{leido}», que el texto no confirma: revíselo en el papel"
            graduados.append(
                GraduadoDelActa(
                    orden=int(orden.group(0)) if orden else len(graduados) + 1,
                    nombre=nombre,
                    cedula=cedula,
                    titulo=titulo,
                    nota=nota,
                )
            )
            continue
        if not valor or "NINGUNO" in _plano(valor):
            continue
        if campo in ("NUMERO_DESDE", "NUMERO DESDE"):
            datos["desde"] = esta_el_numero(valor)
        elif campo in ("NUMERO_HASTA", "NUMERO HASTA"):
            datos["hasta"] = esta_el_numero(valor)
        elif campo == "TITULO":
            palabras = palabras_si_estan(valor)
            if palabras and es_un_titulo(valor):
                datos["titulo"] = " ".join(palabras)
        elif campo == "FECHA":
            partes_de_la_fecha = re.fullmatch(r"(\d{1,2})\D(\d{1,2})\D(\d{4})", valor.strip())
            if partes_de_la_fecha:
                dia, mes, anio = (int(parte) for parte in partes_de_la_fecha.groups())
                fecha = _fecha(dia, mes, str(anio))
                if fecha is not None and _la_hoja_dice_la_fecha(fecha, texto):
                    datos["fecha"] = fecha
    return LecturaColectiva(
        desde=datos.get("desde"),  # type: ignore[arg-type]
        hasta=datos.get("hasta"),  # type: ignore[arg-type]
        fecha=datos.get("fecha"),  # type: ignore[arg-type]
        titulo=datos.get("titulo"),  # type: ignore[arg-type]
        graduados=tuple(sorted(graduados, key=lambda g: g.orden)),
    )


#: El cargo que sigue al nombre de quien firma el acta: «Irma Yolanda Castillo
#: Ávila / Jefe Dpto. Académico», «Amparo Montalvo Prieto, Decana».
_CARGO_DEL_FIRMANTE = re.compile(
    r"\W{0,8}(?:(?:DR|DRA|DOCTOR|DOCTORA)\W+)?(?:DECAN|JEF[AE]|RECTOR|SECRETARI|DIRECT|PRESID|VICERRECTOR)"
)


def sin_quien_firma(graduados: Sequence[GraduadoDelActa], texto: str) -> list[GraduadoDelActa]:
    """Los graduados sin quien firma el acta: el nombre sin cédula que en el texto lleva su cargo detrás.

    La IA tomó por graduada a «Irma Yolanda Castillo Ávila», que firma como
    Jefe del Departamento Académico al pie de la lista (UPD3859802, acta Nº
    12007003 a 12007004; 2026-11-12). Quien lleva cédula es de la lista: los
    firmantes no la escriben.
    """
    plano = _plano(texto)
    return [
        graduado_
        for graduado_ in graduados
        if graduado_.cedula
        or not graduado_.nombre
        or not any(
            _CARGO_DEL_FIRMANTE.match(plano, hallado.end())
            for hallado in re.finditer(re.escape(_plano(graduado_.nombre).strip()), plano)
        )
    ]


#: Cuánto tiene que parecerse el nombre que leyó la IA al de la lista para ser la misma persona.
PARECIDO_DEL_GRADUADO = 0.72


def _parecido_del_nombre(uno: str | None, otro: str | None) -> float:
    """Cuánto se parecen dos nombres de la lista, letra a letra y sin tildes, en cualquier orden.

    La IA escribe a veces el nombre primero y la lista los apellidos: «MARTHA
    CICILIA ALVANS ESCANILLA» es «Alvans Escanilla Martha Cicilia» (hoja 21).
    """
    if not uno or not otro:
        return 0.0
    a, b = _plano(uno).split(), _plano(otro).split()
    return max(
        difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio(),
        difflib.SequenceMatcher(None, " ".join(sorted(a)), " ".join(sorted(b))).ratio(),
    )


#: Lo que la IA leyó del nombre que el texto no confirma, en su nota (``lectura_colectiva_de_la_ia``).
_LEIDO_SIN_CONFIRMAR = re.compile(r"la IA leyó el nombre «([^»]+)», que el texto no confirma")
#: Cuánto tiene que parecerse a uno ya casado para ser el mismo graduado repetido por la IA.
PARECIDO_DE_UN_REPETIDO = 0.85


def _cedula_en_su_renglon(cedula: str, nombre: str | None, texto: str) -> bool:
    """Si la cédula está escrita en un renglón -- o en el de abajo -- con una palabra del nombre.

    La IA casaba las cédulas por orden de aparición: en el Acta 05408125 a
    05408149 (UPD3859802, hoja 176) la de Diana Cristina Arenas Fumiga
    («1.129.516.130») le tocó a Ruth Amarilis Castillo Alvarez, y las de
    detrás se corrieron (2026-11-13).
    """
    palabras = {p for p in _plano(nombre or "").split() if len(p) > 3}
    renglones = [_plano(renglon) for renglon in (texto or "").splitlines() if renglon.strip()]
    for indice, renglon in enumerate(renglones):
        if cedula not in re.sub(r"(?<=\d)[ .,'’´:/]{1,2}(?=\d)", "", renglon):
            continue
        cerca = " ".join(renglones[max(0, indice - 1) : indice + 1])
        if palabras & set(re.findall(r"[A-Z]+", cerca)):
            return True
    return False


def juntar_graduados(
    de_la_ia: Sequence[GraduadoDelActa], de_la_lista: Sequence[GraduadoDelActa], texto: str = ""
) -> list[GraduadoDelActa]:
    """Los graduados del acta: los de la IA, casados con los que la regla leyó en la lista por su nombre.

    La IA manda en el nombre -- junta el nombre partido, distingue al
    firmante --, pero puede quedarse corta: un renglón que se saltó, el
    marcado a lápiz «no aparece», la respuesta cortada en el graduado 40. Cada
    graduado de la IA se casa con el de la lista que más se le parece, y la
    cédula es la de **su renglón** en la lista: la que la IA le puso sólo vale
    si está en el renglón de su nombre (``_cedula_en_su_renglon``), y una
    cédula que no es válida no vale nunca (``cedula_valida``). El de la lista
    que la IA no trae se añade con su nota; la nota a lápiz y el título de su
    sección pasan del de la lista al de la IA. Van en el orden de la lista.
    """
    if not de_la_ia:
        return list(de_la_lista)
    usados: set[int] = set()
    juntos: list[tuple[float, GraduadoDelActa]] = []
    puesto_anterior = 0.0
    for graduado_ in de_la_ia:
        # El nombre que el texto no confirma también sirve para casarlo con el
        # de la lista, que sí está en el texto: «Carmen De la Hoz Roche» es el
        # «DE LA HOZ ROCHEL CARMEN» de la lista (hoja 21).
        sin_confirmar = _LEIDO_SIN_CONFIRMAR.search(graduado_.nota or "") if not graduado_.nombre else None
        leido = graduado_.nombre or (sin_confirmar.group(1) if sin_confirmar else None)
        parecidos = [(_parecido_del_nombre(leido, de_la_regla.nombre), indice) for indice, de_la_regla in enumerate(de_la_lista)]
        parecido, indice = max(((p, i) for p, i in parecidos if i not in usados), default=(0.0, -1))
        if parecido < PARECIDO_DEL_GRADUADO and any(p >= PARECIDO_DE_UN_REPETIDO for p, i in parecidos if i in usados):
            continue  # la IA lo escribió dos veces
        cedula_de_la_ia = cedula_valida(graduado_.cedula)
        if cedula_de_la_ia and texto and not _cedula_en_su_renglon(cedula_de_la_ia, leido, texto):
            cedula_de_la_ia = None
        if parecido >= PARECIDO_DEL_GRADUADO:
            usados.add(indice)
            de_la_regla = de_la_lista[indice]
            nota = graduado_.nota if graduado_.nombre else None
            graduado_ = replace(
                graduado_,
                nombre=graduado_.nombre or de_la_regla.nombre,
                cedula=de_la_regla.cedula or cedula_de_la_ia,
                titulo=graduado_.titulo or de_la_regla.titulo,
                nota=_con_nota(nota, de_la_regla.nota),
            )
            puesto_anterior = float(de_la_regla.puesto or indice + 1)
            juntos.append((puesto_anterior, graduado_))
            continue
        puesto_anterior += 0.01
        juntos.append((puesto_anterior, replace(graduado_, cedula=cedula_de_la_ia)))
    for indice, de_la_regla in enumerate(de_la_lista):
        if indice not in usados:
            juntos.append(
                (
                    float(de_la_regla.puesto or indice + 1),
                    replace(de_la_regla, nota=_con_nota(de_la_regla.nota, "se leyó de la lista sin la IA: revíselo en el papel")),
                )
            )
    return [graduado_ for _puesto, graduado_ in sorted(juntos, key=lambda par: par[0])]


#: Las franjas en que se relee con zoom la hoja de una lista de graduados, de
#: punta a punta y con el margen: un cuarto de hoja cada una, solapadas un
#: renglón y medio para que ningún renglón quede partido. En una franja la IA
#: pone la cédula del margen izquierdo -- o la escrita en alto, entre dos
#: renglones -- junto al nombre de su renglón; en la hoja entera la corría al
#: graduado de al lado o no la veía (UPD3859802, 2026-11-13: la hoja 85 de
#: 1985 trae quince cédulas en el margen y salieron todas en su renglón).
FRANJAS_DE_LA_LISTA: tuple[tuple[float, float], ...] = (
    (0.0, 0.25),
    (0.2, 0.45),
    (0.4, 0.65),
    (0.6, 0.85),
    (0.8, 1.0),
)
#: Una cédula en el renglón ampliado: con sus puntos, con una cifra de más
#: pegada delante de «/» (la «C» de «C/gena» leída como un 0: «45.525.2670/gena»)
#: o sin separadores.
_CEDULA_DE_LA_FRANJA = re.compile(
    r"(?<![\d.,'’´])(\d{1,3}[.,'’´]\s?\d{6}|\d{1,3}(?:[.,'’´]\s?\d{3}){1,3}\d?|\d{4,6} \d{3,5}(?=/)|\d{6,10})(?!\d)"
)
#: Lo que no es del nombre en el renglón ampliado: el lugar abreviado del
#: margen («C/ger», «Cfsm»), el rótulo de la cédula y los conectores.
_NO_ES_DEL_NOMBRE_EN_LA_FRANJA = _NO_ES_DEL_NOMBRE_EN_LA_LISTA | {
    "LA", "LAS", "LOS", "Y", "GER", "GENA", "GEN", "CFSM", "CGENA", "AP", "APARECE", "COMPLEMENT",
}
#: «no aparece» o «no ap.» escrito a lápiz en el renglón o en su margen.
_NO_APARECE_EN_LA_FRANJA = re.compile(r"\bNO\W{0,3}AP(?:ARECE|\b|\.)")
#: Cuántas palabras del nombre del graduado tiene que traer el renglón, y qué
#: parte de ellas, para ser su renglón: el lugar del margen y la letra mal
#: leída añaden o cambian palabras, pero el apellido se repite.
PALABRAS_DEL_NOMBRE_EN_EL_RENGLON = 2
PARTE_DEL_NOMBRE_EN_EL_RENGLON = 0.6
#: Cuánto se tiene que parecer una palabra leída con zoom a la del nombre:
#: «ASTUD» de la hoja y «Astrid» del zoom, «ORQCO» y «Orozco», 0,73 (hoja 85).
PARECIDO_DE_UNA_PALABRA_AMPLIADA = 0.7
#: Lo que el renglón tiene que superar al segundo graduado más parecido: el
#: renglón que se parece igual a dos graduados no es de ninguno.
VENTAJA_DEL_RENGLON = 0.15
CEDULA_CON_ZOOM = "cédula leída con zoom en su renglón"


@dataclass(frozen=True, slots=True)
class RenglonAmpliado:
    """Un renglón de la lista leído con zoom: las palabras de su nombre, su cédula y si dice «no aparece»."""

    palabras: tuple[str, ...]
    cedula: str | None = None
    no_aparece: bool = False


def _cedulas_de_la_franja(renglon: str) -> list[str]:
    """Las cédulas del renglón ampliado, en su orden, las que tienen largo de cédula (``cedula_valida``).

    Nueve cifras pegadas a «/» son ocho y la inicial del lugar: «45.525.2670/gena»
    es la 45.525.267 de C/gena, y «40992 8675/mbis», la 40.992.867 de S/Andrés
    (UPD3859802, hojas 133 y 142). «3'928794» es la 3.928.794.
    """
    cedulas = []
    for hallada in _CEDULA_DE_LA_FRANJA.finditer(renglon):
        cifras = re.sub(r"\D", "", hallada.group(1))
        if len(cifras) == 9 and renglon[hallada.end(1) : hallada.end(1) + 1] == "/":
            cifras = cifras[:-1]
        if valida := cedula_valida(cifras):
            cedulas.append(valida)
    return cedulas


def renglones_de_la_franja(texto: str) -> list[RenglonAmpliado]:
    """Los renglones con nombre de una franja leída con zoom, cada uno con su cédula.

    La cédula escrita en el margen izquierdo, o en alto entre dos renglones,
    la lee la IA a veces en un renglón suyo, sin nombre: «45.450.533» y debajo
    «C/ger 6- Nicula Del Socorro Boborcos Ortega». Esa cédula va al renglón
    con nombre de debajo si no trae la suya, y si no, al de arriba.
    """
    # Cada renglón leído: sus palabras de nombre, sus cédulas y su «no aparece».
    leidos: list[tuple[list[str], list[str], bool]] = []
    for linea in (texto or "").splitlines():
        if not linea.strip():
            continue
        palabras = [
            p
            for p in (_plano(palabra).strip() for palabra in _PALABRA_DEL_RENGLON.findall(linea))
            if len(p) >= 3 and p not in _NO_ES_DEL_NOMBRE_EN_LA_FRANJA
        ]
        leidos.append((palabras, _cedulas_de_la_franja(linea), _NO_APARECE_EN_LA_FRANJA.search(_plano(linea)) is not None))
    con_nombre = [i for i, (palabras, _c, _n) in enumerate(leidos) if len(palabras) >= PALABRAS_DEL_NOMBRE_EN_EL_RENGLON]
    cedula_de: dict[int, str | None] = {i: (leidos[i][1][0] if leidos[i][1] else None) for i in con_nombre}
    sueltas = [(i, leidos[i][1][0]) for i in range(len(leidos)) if i not in cedula_de and leidos[i][1]]
    # El bloque: la IA devolvió los nombres y debajo sus cédulas, como dos
    # columnas -- «15 De Seón Berrio Esther Helena» … «19 Fontela …», y luego
    # «c.c 40992 8675/mbis» … «c.c 45541368» (hojas 121 y 142) --. Tantas
    # cédulas seguidas como nombres sin cédula justo delante: van en orden.
    usadas: set[int] = set()
    inicio = 0
    while inicio < len(sueltas):
        fin = inicio
        while fin + 1 < len(sueltas) and sueltas[fin + 1][0] == sueltas[fin][0] + 1:
            fin += 1
        bloque = sueltas[inicio : fin + 1]
        delante = []
        for i in reversed([i for i in con_nombre if i < bloque[0][0]]):
            if cedula_de[i] is not None or leidos[i][2]:
                break
            delante.insert(0, i)
        if len(bloque) >= 2 and len(delante) >= len(bloque):
            for destino, (indice, cedula) in zip(delante[-len(bloque) :], bloque, strict=True):
                cedula_de[destino] = cedula
                usadas.add(indice)
        inicio = fin + 1
    # La suelta que queda va al renglón con nombre de debajo si no trae la
    # suya, y si no, al de arriba: la del margen va en su propio renglón,
    # encima del nombre («45.450.533» / «C/ger 6- Nicula …», hoja 85).
    for indice, cedula in sueltas:
        if indice in usadas:
            continue
        debajo = next((i for i in con_nombre if i > indice), None)
        arriba = next((i for i in reversed(con_nombre) if i < indice), None)
        for destino in (debajo, arriba):
            if destino is not None and cedula_de[destino] is None:
                cedula_de[destino] = cedula
                break
    # El renglón con dos cédulas lleva al final la escrita en alto del de
    # debajo: «35 Joery Osorio Eliana 45.454.974 C/gena 38.859.944» y «36 Santos
    # Saavedra Dora Patricia Buga» (hoja 79).
    for posicion, i in enumerate(con_nombre):
        siguiente = con_nombre[posicion + 1] if posicion + 1 < len(con_nombre) else None
        if len(leidos[i][1]) >= 2 and siguiente is not None and cedula_de[siguiente] is None and not leidos[siguiente][2]:
            cedula_de[siguiente] = leidos[i][1][-1]
    return [RenglonAmpliado(tuple(leidos[i][0]), cedula_de[i], leidos[i][2]) for i in con_nombre]


def _parecido_al_renglon(nombre: str | None, renglon: RenglonAmpliado) -> float:
    """Cuánto del nombre del graduado está en el renglón ampliado: la media del parecido de cada palabra.

    La media y no la cuenta: «Ruiz Larios Ingrid Del Carmen» se parece a «RUIZ
    LARIOS JUGID DEL CARMEN» (0,89) mucho más que a «BARRIOS CARMONA PAOLA»
    (0,65), aunque «Larios» y «Carmen» pasen por «Barrios» y «Carmona» (hoja 121).
    Hacen falta al menos dos palabras del nombre en el renglón.
    """
    del_nombre = [p for p in _plano(nombre or "").split() if len(p) >= 3 and p not in _NO_ES_DEL_NOMBRE_EN_LA_FRANJA]
    if len(del_nombre) < PALABRAS_DEL_NOMBRE_EN_EL_RENGLON or not renglon.palabras:
        return 0.0
    parecidos = [
        max(difflib.SequenceMatcher(None, palabra, leida).ratio() for leida in renglon.palabras) for palabra in del_nombre
    ]
    if sum(1 for p in parecidos if p >= PARECIDO_DE_UNA_PALABRA_AMPLIADA) < PALABRAS_DEL_NOMBRE_EN_EL_RENGLON:
        return 0.0
    return sum(parecidos) / len(parecidos)


def necesita_zoom(graduado_: GraduadoDelActa) -> bool:
    """Si al graduado le falta la cédula sin que el papel diga por qué («no aparece», «no se graduó»)."""
    return graduado_.cedula is None and not (graduado_.nota and ("no aparece" in graduado_.nota or "anotado en el papel" in graduado_.nota))


def cedulas_con_zoom(
    graduados: Sequence[GraduadoDelActa], franjas: Sequence[str], texto: str
) -> tuple[list[GraduadoDelActa], list[str]]:
    """Los graduados con la cédula de su renglón leído con zoom, y lo que se hizo para el acta.

    Cada renglón ampliado es del graduado cuyo nombre trae
    (``_parecido_al_renglon``), no del que va en su puesto: así se arregla la
    cédula del margen que la lectura de la hoja entera corrió un renglón (acta
    1 de 1985, hoja 85: la de Nivila Boborcos era la de Yenisy Bustamante). Lo
    que se decide:

    * el graduado sin cédula toma la de su renglón, si es válida y no es de otro;
    * el que ya tiene una distinta la cambia sólo si la hoja también trae la
      del zoom (dos lecturas la ven); si no, se queda la suya y se anota;
    * el renglón que dice «no aparece» lo confirma en la nota;
    * una cédula que el zoom le da a uno y la hoja le había dado a otro se le
      quita a ese otro: era la de su vecino.

    Dos renglones del mismo graduado con cédulas distintas no deciden nada.
    """
    renglones = [renglon for franja in franjas for renglon in renglones_de_la_franja(franja)]
    if not renglones or not graduados:
        return list(graduados), []
    del_graduado: dict[int, list[RenglonAmpliado]] = {}
    for renglon in renglones:
        parecidos = sorted(((_parecido_al_renglon(g.nombre, renglon), i) for i, g in enumerate(graduados)), reverse=True)
        mejor, indice = parecidos[0]
        segundo = parecidos[1][0] if len(parecidos) > 1 else 0.0
        if mejor >= PARTE_DEL_NOMBRE_EN_EL_RENGLON and mejor - segundo >= VENTAJA_DEL_RENGLON:
            del_graduado.setdefault(indice, []).append(renglon)
    seguidas = _cifras_seguidas(texto)

    def en_la_hoja(cifras: str) -> bool:
        return re.search(rf"(?<!\d){cifras}(?!\d)", seguidas) is not None

    def la_de_la_hoja(cedula: str) -> str:
        # La del zoom a una cifra de la que la hoja le dio a otro graduado es
        # esa misma, mal leída por una de las dos: «46.500.293» del zoom y
        # «45500293» de la hoja (hoja 85). Se queda la que la hoja también ve.
        if en_la_hoja(cedula):
            return cedula
        for otro in graduados:
            suya = otro.cedula or ""
            if len(suya) == len(cedula) and sum(a != b for a, b in zip(suya, cedula, strict=True)) == 1 and en_la_hoja(suya):
                return suya
        return cedula

    resultado = list(graduados)
    por_el_zoom: dict[str, int] = {}
    dice_no_aparece = {indice for indice, suyos in del_graduado.items() if any(renglon.no_aparece for renglon in suyos)}
    leidas = corregidas = confirmadas = 0
    for indice, suyos in del_graduado.items():
        graduado_ = resultado[indice]
        cedulas = {la_de_la_hoja(renglon.cedula) for renglon in suyos if renglon.cedula}
        if len(cedulas) > 1:
            resultado[indice] = replace(
                graduado_,
                nota=_con_nota(graduado_.nota, f"con zoom su renglón se leyó con dos cédulas ({', '.join(sorted(cedulas))}): revísela en el papel"),
            )
            continue
        if not cedulas:
            if graduado_.cedula is None and indice in dice_no_aparece:
                resultado[indice] = replace(graduado_, nota=_con_nota(graduado_.nota, NOTA_NO_APARECE))
                confirmadas += 1
            continue
        cedula = cedulas.pop()
        leidas_con_zoom = {renglon.cedula for renglon in suyos if renglon.cedula}
        if cedula not in leidas_con_zoom:
            # La hoja y el zoom leyeron la misma cédula con una cifra distinta:
            # se queda la que la hoja ve, y se dice. En la hoja 85 acertó la
            # hoja una vez («45500293») y el zoom otra («36.544.509»).
            graduado_ = replace(
                graduado_,
                nota=_con_nota(
                    graduado_.nota,
                    f"la hoja leyó la cédula {cedula} y el zoom la {leidas_con_zoom.pop()}: revise esa cifra en el papel",
                ),
            )
            resultado[indice] = graduado_
        if graduado_.cedula == cedula:
            por_el_zoom[cedula] = indice
            continue
        if graduado_.cedula is None:
            resultado[indice] = replace(graduado_, cedula=cedula, nota=_con_nota(graduado_.nota, CEDULA_CON_ZOOM))
            por_el_zoom[cedula] = indice
            leidas += 1
        elif en_la_hoja(cedula):
            resultado[indice] = replace(
                graduado_,
                cedula=cedula,
                nota=_con_nota(
                    graduado_.nota,
                    f"la hoja le daba la {graduado_.cedula}, de otro renglón; con zoom en el suyo se leyó la {cedula}",
                ),
            )
            por_el_zoom[cedula] = indice
            corregidas += 1
        else:
            resultado[indice] = replace(
                graduado_,
                nota=_con_nota(graduado_.nota, f"con zoom en su renglón se leyó la cédula {cedula}: revísela en el papel"),
            )
    quitadas = 0
    for indice, graduado_ in enumerate(resultado):
        dueno = por_el_zoom.get(graduado_.cedula or "")
        if dueno is not None and dueno != indice:
            nota = _con_nota(graduado_.nota, f"la cédula {graduado_.cedula} es la del renglón de {resultado[dueno].nombre}")
            if indice in dice_no_aparece:
                nota = _con_nota(nota, NOTA_NO_APARECE)
            resultado[indice] = replace(graduado_, cedula=None, nota=nota)
            quitadas += 1
        elif graduado_.cedula and indice in dice_no_aparece and dueno is None:
            resultado[indice] = replace(
                graduado_,
                nota=_con_nota(graduado_.nota, f"su renglón dice «no aparece» y lleva la cédula {graduado_.cedula}: revísela en el papel"),
            )
    hecho = []
    if leidas or corregidas or quitadas or confirmadas:
        partes = [
            f"{leidas} cédula(s) leída(s)" if leidas else "",
            f"{corregidas} corregida(s) de renglón" if corregidas else "",
            f"{quitadas} quitada(s) por ser de otro renglón" if quitadas else "",
            f"{confirmadas} «no aparece» confirmado(s)" if confirmadas else "",
        ]
        hecho.append("con zoom en los renglones de la lista: " + ", ".join(p for p in partes if p))
    return resultado, hecho


def numero_en_el_encabezado(numero: str, texto: str) -> bool:
    """Si el número está en el encabezado del acta -- antes de «En la ciudad de …» --, y no en su cuerpo.

    La IA daba como número del acta el de la resolución que la autoriza: «Acta
    01 de 1990 … Resolución nº 1299» salía 1299 (UPD3859802, 2026-11-13).
    """
    letras = _por_letra(texto or "")
    cuerpo = _CUERPO_DEL_LIBRO.search(letras)
    cabeza = (texto or "")[: cuerpo.start() if cuerpo else VENTANA_DEL_ENCABEZADO]
    return bool(numero) and re.search(rf"(?<!\d){re.escape(numero)}(?!\d)", _cifras_seguidas(cabeza).replace("/", "")) is not None


def es_acta_abreviada(texto: str) -> bool:
    """Si el acta es la abreviada de una ceremonia: su encabezado sin «En la ciudad de …» (``_abreviadas``)."""
    letras = _por_letra(texto or "")
    return _CUERPO_DEL_LIBRO.search(letras) is None and _ENCABEZADO_DEL_LIBRO.search(letras) is not None
