from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .anchor import Anchor, find_anchors, normalized_lines
from .hoja_compartida import es_encabezado_del_libro
from .resolution_code import ResolutionCode

# Tokens that sit between the anchor and the number and carry no meaning.
_SEPARATOR_TOKENS = frozenset(
    {
        # «N.º» y «N.°», con el punto antes del ordinal: así lee el OCR la mano
        # del Decano de Medicina de 1939-1946 (UPD3859716). Sin ellos, las
        # resoluciones 363, 365 y 366 no daban número y se pegaban a la 362;
        # comprobado en el papel y contra el inventario del cliente (2026-12-01).
        "N", "N°", "Nº", "N.", "N.º", "N.°", "NO", "NO.", "NE", "NRO", "NRO.", "NRO:",
        "NUM", "NUM.", "NUMERO", "#", ":", "-", "–", "—", ".", "·",
    }
)

#: El «Nº» de una mano antigua leído como otra letra o una cifra con su
#: ordinal: «Resolución 8º 151», «Resolución D.º 19», «Resolución 2º 9 Bis»
#: (UPD3859716, 1945-1946). Sólo cuenta como partícula si detrás va el número:
#: la lectura se para en la primera palabra que no es ni partícula ni número.
_PARTICULA_DEL_OCR = re.compile(r"^[N8D2O0]\.?[º°]\.?$")
#: El mismo «Nº» leído como dos cifras o una letra con su signo detrás --
#: «Resolución 16° 25», «86º 131», «26º 107», «9: 5», «H° 16», «Rº 138» --, o
#: pegado a su número: «16:137», «8º.147=:», «17:38.», «16-59» (UPD3859716,
#: 2026-12-04: cuarenta encabezados así en la caché de lecturas). El «16» se
#: tomaba por el número: la 059, la 080 y la 140 salían «016», y la 059 con un
#: año «2059». Sólo justo detrás de «Resolución», sin otra partícula, y con el
#: número detrás: «Resolución 16º» sola es la 016, y «Nº 151º:» la 151.
#: Nunca con un cero delante -- «03-», «03:» son un número --, y con guion
#: sólo la letra o el «16», «26», «86» que deja la mano: «RESOLUCION 12-14» es
#: la 012 de 2014, no la 014 (revisión del 2026-12-04).
_PARTICULA_DESFIGURADA = re.compile(r"^(?:(?!0)[A-Z0-9]{1,2}\.?[º°:]|(?:[A-Z]{1,2}|[128]6)\.?[\-–])\.?$")
_PEGADA_A_SU_NUMERO = re.compile(r"^(?!0)[A-Z0-9]{1,2}\.?[º°:]\.?(\d{1,3}\D{0,3})$")
_PEGADA_CON_GUION = re.compile(r"^[128]6[-–](\d{2,3})$")
#: El número de detrás de la partícula, limpio: «25», «137.», «29:-», «9bis».
#: No «1/2», «1.9.2», «11h» ni el año «1.946»: con ellos la partícula era el
#: número, y la hoja se quedaba sin candidata oficial y se unía en silencio a
#: la anterior (revisión del 2026-12-04).
_NUMERO_LIMPIO = re.compile(r"^\d{1,3}(?:[.:=\-–—]*|[\-–]?BIS)$")
#: Los meses, por sus tres primeras letras: «FEB.», «MARZO», «SET».
_MESES = frozenset({"ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "SET", "OCT", "NOV", "DIC"})
#: Lo que la mano o el OCR dejan pegado detrás del número: «N° 150:», «Nº
#: 173=.», «151º:» (UPD3859716). Con ello, el número no parecía un número.
_COLA_DEL_NUMERO = re.compile(r"(?<=\d)[º°:=]+\.?$")

_CODE_SHAPE = re.compile(r"^[A-Z0-9º°#][A-Z0-9/\-.º°]*$")

#: Cuántas cifras lleva un número de rectoría: «00185». Es lo que permite
#: reconocer uno que el OCR partió en dos -- «RESOLUCIÓN No. 001 85 de 2025» --,
#: que se leía «001» y se llevaba las páginas de la 00185 y de la 00187 (libro
#: 00184-00210 de 2025) a un archivo que no era de nadie.
_CIFRAS_DE_RECTORIA = 5
_MIN_DIGITS = 2

# El número tal como lo escribe un encabezado de verdad.
#
# La forma de rectoría va sin separadores y con ceros a la izquierda:
# "RESOLUCION No. 00086", "Resolución No. 00072 de 2023".
#
# Las facultades numeran distinto. Una resolución de decanatura se escribe
# "RESOLUCIÓN No. 002-2023": el consecutivo del año y el año, unidos por un
# guion. Exigir sólo dígitos las dejaba fuera de la forma oficial, y con eso
# fuera de lo que puede abrir una unidad documental: la resolución 002-2023 de
# la Facultad de Ciencias Sociales y Educación, que ocupa los folios 118 a 122
# del libro 00072-00094 con su encabezado, su CONSIDERANDO y su RESUELVE, se
# archivaba entera dentro de la resolución de rectoría 00087.
#
# La BIS («010 BIS», ``con_su_bis``) tiene la forma oficial de su número.
_OFFICIAL_NUMBER = re.compile(r"^\d{3,6}(?: BIS)?(?:[-/]\d{4})?$")


@dataclass(frozen=True, slots=True)
class RawCandidate:
    """A code found next to an anchor, before any judgement about who owns it."""

    code: ResolutionCode
    anchor: Anchor
    line_index: int
    total_lines: int
    line_text: str
    context_before: str
    #: Lo que queda del renglón normalizado detrás del ancla, con el token de
    #: numeración y el número incluidos. Es lo que distingue un encabezado de
    #: una frase: detrás de un encabezado no sigue hablando nadie.
    context_after: str = ""
    #: Dónde está el renglón dentro de su página, en fracciones de 0 a 1: el
    #: centro horizontal y el borde superior. ``None`` cuando quien leyó la
    #: página no sabe decirlo -- el OCR entrega texto, no coordenadas -- y
    #: entonces se decide sin geometría, como se hacía antes.
    center_x: float | None = None
    top: float | None = None
    #: The anchor was followed by a numbering token and a padded number -- the
    #: exact shape the official header uses. Read by scoring, so a title-cased
    #: header is recognised on its structure rather than on its capitals.
    official_form: bool = False
    #: La hoja que dice la cabecera de la página -- «Hoja 2», «Hola No. 1»,
    #: «Hoja No: 3» --, o ``None`` si no dice ninguna. Desde la 2 es la
    #: continuación de una resolución: sigue, nunca abre (2026-11-27,
    #: resoluciones de decanatura de Odontología).
    hoja: int | None = None


def _looks_like_a_code(token: str) -> bool:
    if not _CODE_SHAPE.match(token):
        return False
    return sum(ch.isdigit() for ch in token) >= _MIN_DIGITS


#: En cuántos renglones de arriba un encabezado puede traer un número de una
#: cifra: «Resolución Número 2.», «Resolución Nº 5» (Presidencia de la Facultad
#: de Medicina, 1924-1928; carpeta 13, 2026-11-30). Más abajo es una cita.
#: Y en cualquier renglón si el renglón es, entero, el encabezado del libro
#: (``es_encabezado_del_libro``): encima van el folio sellado, el folio a mano
#: («53/V») y el año que abre la serie («Año de 1.959»), y la «Resolución Nº 1»
#: de cada año quedaba en el cuarto o el quinto renglón (UPD3859691, 2026-12-07).
RENGLONES_DEL_NUMERO_DE_UNA_CIFRA = 3
#: Con los adornos que la mano deja detrás: «3.-», «1=», «4~».
_UNA_CIFRA = re.compile(r"^(\d)[-.:=–—~]*$")
#: «#2», «#3»: la almohadilla de la mano pegada a la cifra (UPD3859691).
_ALMOHADILLA_PEGADA = re.compile(r"^#(\d[-.:=–—~]*)$")


def _first_code(segment: str, *, admite_una_cifra: bool = False) -> tuple[ResolutionCode, bool] | None:
    """Read the first plausible code in ``segment``, and how it was announced.

    The scan stops at the first token that is neither a separator nor a code.
    Walking past real words would let "RESOLUCION DE DIRECTORIO 2024" capture a
    year as if it were a resolution number.

    The flag says whether a numbering token ("No.", "N°", "NRO.") stood between
    the anchor and the number, which is half of what makes a header official.
    """
    numbered = interna = False
    tokens = segment.split()
    for indice, token in enumerate(tokens):
        # Los filetes que el escáner pega al número cuentan como puntuación de
        # borde, igual que un paréntesis. La resolución 00966 del libro
        # 00960-00979 está impresa sobre una raya y su capa de texto sale como
        # "RESOLUCIÓN No. 00966_____________________________", con los guiones
        # bajos pegados: el número no llegaba a parecer un número, la página no
        # producía ni un candidato y la resolución entera desapareció del
        # entregable. En el folio 31 la misma raya salió separada por un
        # espacio, y por eso la 00964 sí se leía.
        #
        # El asterisco y la interrogación son lo que el OCR pone donde el papel
        # tiene el "°" del "N°", y por un solo carácter dejaba de reconocerse la
        # partícula de numeración. Las dos resoluciones que faltaban del libro
        # 00960-00979 se leen bien de la imagen y se perdían justo ahí:
        # "RESOLUCIÓN N* 00973" en el folio 208 y "RESOLUCIÓN N? 00974" en el
        # 209.
        cleaned = token.strip(",;()[]\"'_*?“”")
        if not cleaned:
            continue
        if cleaned in _CALIFICATIVOS:
            interna = True
            continue
        # «N°.», «Nº.», «No:»: la partícula con su punto o sus dos puntos
        # detrás. La 00191 de 2025 está impresa «RESOLUCIÓN N°. 00191», y sin
        # esto su página no daba ni un candidato: la resolución entera se
        # archivaba dentro de la 00190.
        if (
            cleaned in _SEPARATOR_TOKENS
            or cleaned.rstrip(".:=") in _SEPARATOR_TOKENS
            or _PARTICULA_DEL_OCR.match(cleaned)
        ):
            numbered = True
            continue
        if not numbered:
            # Antes de la partícula sólo puede haber pasado un calificativo
            # («INTERNA»): una palabra cualquiera ya habría parado la lectura.
            if _PARTICULA_DESFIGURADA.match(cleaned) and _numero_detras(tokens[indice + 1 :]):
                numbered = True
                continue
            if not _PARTICULA_PEGADA.match(cleaned) and (
                pegada := _PEGADA_A_SU_NUMERO.match(cleaned) or _PEGADA_CON_GUION.match(cleaned)
            ):
                cleaned, numbered = pegada.group(1), True
        # La BIS pegada al número, «10BIS», «10-BIS», se quita antes de mirar
        # las cifras: sus letras pasaban por cifras del OCR (B, I y S) y
        # «10BIS» se leía 10815.
        bis = False
        if pegada := _BIS_PEGADA.match(cleaned):
            cleaned, bis = pegada.group(1), True
        cleaned = _COLA_DEL_NUMERO.sub("", cleaned)
        cleaned = _cifras_del_ocr(cleaned)
        if admite_una_cifra and not numbered and (pegada := _ALMOHADILLA_PEGADA.match(cleaned)):
            cleaned, numbered = pegada.group(1), True
        if admite_una_cifra and numbered and (sola := _UNA_CIFRA.match(cleaned)):
            # El número de una cifra con su partícula, en el encabezado: la 005
            # (Presidencia de la Facultad de Medicina, 1924-1928).
            cleaned = f"{int(sola.group(1)):03d}"
        cleaned = _unido_si_el_ocr_lo_partio(cleaned, tokens[indice + 1 : indice + 2])
        # "No.00086" glues the token to the number; the prefix is stripped
        # while parsing, so the announcement still counts.
        pegado = bool(_PARTICULA_PEGADA.match(cleaned))
        detras = tokens[indice + 1 :]
        if not bis and (ocupa := _bis_detras(detras)):
            # «Resolución Número 10 bis», «10 (BIS)», «10 - BIS»: el año, si lo
            # lleva, va detrás de la BIS.
            bis, detras = True, detras[ocupa:]
        if bis:
            # «19. bis»: el punto de la mano entre el número y su BIS.
            cleaned = cleaned.rstrip(".")
        cleaned = _con_su_anio(cleaned, detras[:2], interna=interna)
        if interna and re.fullmatch(r"(?:19|20)\d{2}", cleaned):
            # «Resolución Interna N“ — 2012»: el número en blanco y el año
            # solo. El año no es el número de nadie.
            return None
        if _looks_like_a_code(cleaned):
            code = ResolutionCode.try_parse(cleaned)
            if code is None:
                return None
            announced = numbered or pegado or len(cleaned) > len(code.value)
            return (con_su_bis(code) if bis else code), announced
        return None
    return None


def _numero_detras(tokens: list[str]) -> bool:
    """Si lo siguiente es un número de hasta tres cifras, limpio y que no es el día de una fecha: lo de delante era la partícula.

    «RESOLUCION 45: 12 de marzo de 2003» es la 045: el 12 es el día.
    """
    return (
        bool(tokens)
        and bool(_NUMERO_LIMPIO.match(tokens[0].strip(",;()[]\"'_*?“”")))
        and not _es_el_dia(tokens[1:3])
    )


def _es_el_dia(detras: Sequence[str]) -> bool:
    """Si lo que sigue a un número es «de <mes>»: el número es el día de una fecha."""
    palabras = [t.strip(".,;:()") for t in detras[:2]]
    return len(palabras) == 2 and palabras[0] in ("DE", "DEL") and palabras[1][:3] in _MESES


#: La BIS de una resolución: otra resolución con el número de la anterior,
#: expedida detrás de ella -- «Resolución Número 10 bis», «Resolución N 10
#: (BIS)», «Nº 9 Bis» -- (UPD3859705 y UPD3859716). Se leía como la del número
#: solo y su PDF se juntaba con el de ella, o la regla del consecutivo la
#: anexaba a la anterior (2026-12-04). Su código lleva la BIS entre el número y
#: el año: «010 BIS», «010 BIS-1925», como el del FUID de las actas de grado.
BIS = "BIS"
#: Con lo que la mano deja detrás: «Nº 9. Bis=:» (UPD3859705).
_BIS_SOLA = re.compile(r"^[-–(]?BIS[.,:;=)]*$")
#: Y la BIS que el OCR lee con cifras, pegada con su guion: «2-815» es la «#2-Bis»
#: de la mano (UPD3859691, pág. 163; 2026-12-07).
_BIS_PEGADA = re.compile(r"^(.*\d)(?:[-–(]?BIS|[-–]8[1I][5S])[.,:;=)]*$")
_GUIONES = frozenset({"-", "–", "—"})
#: El código de una BIS, con su año o sin él: «010 BIS», «010 BIS-1925».
_CODIGO_BIS = re.compile(r"^(\d{1,6}) BIS(?:-(\d{4}))?$")


def _bis_detras(tokens: list[str]) -> int:
    """Cuántos tokens de ``tokens`` son la BIS del número de delante: 0 si no la lleva."""
    if tokens and _BIS_SOLA.match(tokens[0].strip(",;()[]\"'_*?“”") or tokens[0]):
        return 1
    if len(tokens) > 1 and tokens[0] in _GUIONES and _BIS_SOLA.match(tokens[1]):
        return 2
    return 0


def con_su_bis(code: ResolutionCode) -> ResolutionCode:
    """El código de la BIS de ``code``: «010» da «010 BIS», y «030-2010», «030 BIS-2010»."""
    numero, guion, anio = code.value.partition("-")
    return ResolutionCode(value=f"{numero} {BIS}{guion}{anio}", raw=f"{code.raw} {BIS}".strip())


def numero_de_la_bis(valor: str) -> tuple[str, str | None] | None:
    """El número y el año de una BIS -- «010 BIS-1925» da («010», «1925») --, o ``None`` si no lo es."""
    hallado = _CODIGO_BIS.match(valor)
    return (hallado.group(1), hallado.group(2)) if hallado else None


#: Lo que una facultad escribe entre «RESOLUCIÓN» y el número y no es ni la
#: partícula ni el número: «RESOLUCIÓN INTERNA N°030- 2010» (Facultad de
#: Ciencias Sociales y Educación, caja 00C003303). Cortaba la lectura y ninguna
#: resolución interna abría documento: el PDF entero iba a cuarentena.
_CALIFICATIVOS = frozenset({"INTERNA", "INTERNAS"})
_PARTICULA_PEGADA = re.compile(r"^(?:NRO|NUM|N[º°O.]|#)\.?\d")
#: El consecutivo de una facultad, con su año pegado o sin él: «030-», «N°030»,
#: «020-2011», «011-14», «002--2023». Hasta tres cifras: rectoría escribe cinco
#: («00086») y esas no se tocan.
#: Y con la puntuación que la mano deja detrás del número: «Nº 25.», «Nº
#: 26.-», «Nº 29:-» (UPD3859716, 2026-12-04). Con ella el número no se
#: rellenaba, no tenía la forma oficial y su resolución no abría: la 025, la
#: 026 y la 027 de 1946 se archivaban dentro de la anterior.
_DE_FACULTAD = re.compile(r"^(?:NRO|NUM|N[º°O.]*|#)?(\d{1,3})(?:[-–]{1,2}(\d{4}|\d{2}))?[-–—.:=]*$")
#: El año que va detrás, en el token siguiente: «- 2010», «-2011», «2011», «-14».
_ANIO_DETRAS = re.compile(r"^(?:[-–]{0,2}((?:19|20)\d{2})|[-–]{1,2}(\d{2}))$")


def _con_su_anio(numero: str, siguientes: list[str], *, interna: bool = False) -> str:
    """El consecutivo de una facultad en una sola forma, «NNN-AAAA».

    La misma resolución se escribe de varias maneras en la caja 00C003303, a
    veces en dos páginas seguidas: «Resolución Interna N°020 de 2011» y «N°
    020-2011», «N“ 009 2011», «N° 008 -2011», «No. 011-14», «No. 03-2022»,
    «No. 002--2023». Como códigos distintos, una resolución se partía en dos.
    Con la forma única -- el consecutivo en tres cifras y el año entero --, el
    año sigue siendo parte del número (así se distinguen de las de rectoría,
    ver ``_OFFICIAL_NUMBER``) y «03» y «003» son la misma. Sin año a la vista,
    el consecutivo sólo se rellena si ya tenía dos cifras: un «1» suelto no es
    un número de resolución.
    """
    hallado = _DE_FACULTAD.match(numero)
    if not hallado:
        return numero
    consecutivo, anio = hallado.groups()
    if anio is None:
        resto = [token.strip(",;.()") for token in siguientes]
        # El año suelto, sin «de» ni guion, sólo en una resolución interna: en
        # rectoría «No. 006 2025» es un número y un año que no se juntan.
        anunciado = interna or numero.endswith(("-", "–"))
        if resto and resto[0] == "DE":
            resto, anunciado = resto[1:], True
        if resto and (detras := _ANIO_DETRAS.match(resto[0])) and (anunciado or resto[0][0] in "-–"):
            anio = detras.group(1) or detras.group(2)
    if anio is None:
        return f"{int(consecutivo):03d}" if len(consecutivo) >= 2 else numero
    if len(anio) == 2:
        anio = f"20{anio}"
    return f"{int(consecutivo):03d}-{anio}"


def _unido_si_el_ocr_lo_partio(numero: str, siguiente: list[str]) -> str:
    """«001» seguido de «85» es la 00185, si juntos dan las cifras de rectoría.

    Sólo cifras con cifras y sólo si la primera parte trae los ceros de la
    izquierda: así «No. 006 2025» -- un número y un año -- no se toca.
    """
    if not (numero.isdigit() and numero.startswith("0") and siguiente):
        return numero
    resto = siguiente[0].strip(",;()[]\"'_*?")
    if resto.isdigit() and len(numero) + len(resto) == _CIFRAS_DE_RECTORIA:
        return numero + resto
    return numero


#: Las letras que el OCR pone por una cifra dentro de un número: «RESOLUCIÓN
#: o84», «RESOLUCIÓN lo8», «RESOLUCIÓN oS6» (tomos de decanatura de
#: Odontología, 2026-11-27). Sólo en un token que ya trae alguna cifra y nada
#: más que cifras y estas letras: «LOS» o «SOLO» no se tocan.
_LETRAS_COMO_CIFRAS = str.maketrans({"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})
_CIFRAS_O_LETRAS = frozenset("0123456789OQILSBZ")


def _cifras_del_ocr(token: str) -> str:
    """El número con las letras que el OCR confundió vueltas cifras, o el token tal cual.

    Sin ninguna cifra, sólo las tres letras que no forman palabra con «O», «I»
    y «L»: «RESOLUCIÓN loo» y «RESOLUCIÓN loi» son la 100 y la 101 (07-115 TOMO
    1, págs. 179-180); «LOS» o «SOL» no son números.
    """
    if len(token) == 3 and all(c in "OIL" for c in token):
        return token.translate(_LETRAS_COMO_CIFRAS)
    if not 2 <= len(token) <= 6 or not any(c.isdigit() for c in token):
        return token
    if any(c.isalpha() for c in token) and all(c in _CIFRAS_O_LETRAS for c in token):
        return token.translate(_LETRAS_COMO_CIFRAS)
    return token


# -- quién expide, la hoja y el número escrito aparte -----------------------------

#: Quien expide una resolución de facultad, al principio de su renglón y en
#: mayúsculas sin tildes: «EL DECANO DE LA FACULTAD…», «LA DECANA (E) DE…»,
#: «EL DECANO, LAS DIRECTIVAS, LOS DOCENTES…» (las de condolencia), «EL
#: CONSEJO DE (LA) FACULTAD…», «EL/LA DIRECTOR(A) DEL PROGRAMA». El artículo se
#: admite dañado por el OCR («SL DECANO», «P DECANO DE L..\ FACUJ.TAD»), pero
#: detrás de «DECANO» tiene que seguir la frase -- «DE» o una coma --: la firma
#: «Decano» sola, al pie de la última hoja, no expide nada. «Que el decano de
#: la FACULTAD…» del CONSIDERANDO no empieza así y no cuenta.
#:
#: Y «EL RECTOR DE LA FACULTAD DE MEDICINA…»: hasta los años treinta la
#: Facultad la dirigía su propio rector, que firmaba las resoluciones de su
#: libro. Leído como rector de la Universidad, cada hoja era la respuesta de
#: rectoría a la abierta y 128 resoluciones de 1931-1937 se soldaron en dos PDF
#: (UPD3859692, 2026-12-15). «El Rector de la Universidad, encargado de la
#: Facultad» sí es el de la Universidad.
EMISOR_DE_FACULTAD = re.compile(
    r"^\W{0,4}(?:(?:[A-Z]{1,2}\s+)?DECAN[OA](?:\s*\(E\))?\s*(?:DE\b|,)"
    r"|EL\s+CONSEJO\s+DE\s+(?:LA\s+)?FACULTAD|LA\s+DIRECTORA?\s+DEL?\s+PROGRAMA"
    r"|EL\s+DIRECTOR\s+DEL?\s+PROGRAMA|EL\s+RECTOR\s+DE\s+LA\s+FACULTAD\b)"
)
#: Cuántos renglones debajo del encabezado puede estar quien la expide.
RENGLONES_HASTA_EL_EMISOR = 5
#: «Hoja 2», «Hola No. 1» (el OCR lee «Hola»), «Hoja No: 3», en la cabecera.
_HOJA = re.compile(r"\bHO[JL]A\s*(?:N\W{0,2}[O0°º]?\W{0,2})?\s*(\d{1,2})\b")
#: Cuántos renglones de arriba son la cabecera donde se escribe la hoja.
RENGLONES_DE_LA_HOJA = 15
#: El número que el formato deja en su propio renglón, debajo de «Resolución
#: No.»: «Resolución No. / de 1.9 / 001» (tomos de 2003, Odontología).
_NUMERO_SOLO = re.compile(r"^\W*(\d{2,3})\W*$")
#: Hasta dónde se busca ese número; un renglón con una palabra corta la búsqueda.
RENGLONES_HASTA_EL_NUMERO = 5
_UNA_PALABRA = re.compile(r"[A-Z]{3,}")
#: Lo que sigue al número de una resolución que se abre: su asunto, «Por la
#: cual…», «Por medio de la cual…», «Mediante la cual…» (también «Por ia cual»).
_ASUNTO = re.compile(r"^\W*(?:POR|MEDIANTE)\b.{0,25}\b[CE]UA[LI1]\b")
#: Cuántos renglones con palabras se miran detrás del número.
RENGLONES_DEL_ASUNTO = 2
_PARTICULAS = frozenset({"N", "NO", "NRO", "NUM", "NUMERO", "#", "N°", "Nº"})


def es_emisor_de_facultad(renglon: str) -> bool:
    """Si el renglón (ya normalizado: mayúsculas sin tildes) dice quién expide una de facultad."""
    return bool(EMISOR_DE_FACULTAD.match(renglon))


def hoja_de(texto: str) -> int | None:
    """La hoja que dice la cabecera de la página, o ``None``."""
    for renglon in normalized_lines(texto)[:RENGLONES_DE_LA_HOJA]:
        if hallada := _HOJA.search(renglon):
            return int(hallada.group(1))
    return None


def _con_su_emisor(lines: list[str], indice: int) -> bool:
    """Si quien expide una de facultad está en los renglones de debajo del encabezado."""
    return any(es_emisor_de_facultad(r) for r in lines[indice + 1 : indice + 1 + RENGLONES_HASTA_EL_EMISOR])


def _solo_la_particula(resto: str) -> bool:
    """Si detrás del ancla sólo va la partícula de numeración: «RESOLUCIÓN No.» con el número en blanco."""
    tokens = [t.strip(".,:;_*?") for t in resto.split()]
    return bool(tokens) and tokens[0] in _PARTICULAS and not any(
        sum(c.isdigit() for c in t) >= 2 for t in tokens[1:] if not t.startswith("1.9")
    )


def _numero_debajo(lines: list[str], indice: int) -> ResolutionCode | None:
    """El número que el formato escribe en su renglón, debajo de «Resolución No.» en blanco.

    Sólo si detrás viene lo que abre una resolución -- «Por la cual…» o quien
    la expide --: debajo de «Resolución No.» la hoja siguiente de la 150 trae
    la lista de graduandos, «28. IRIARTE MARTINEZ…», y el 28 no es un número
    de resolución (088-173 TOMO 2, pág. 158).
    """
    renglones = lines[indice + 1 : indice + 1 + RENGLONES_HASTA_EL_NUMERO]
    for posicion, renglon in enumerate(renglones):
        if hallado := _NUMERO_SOLO.match(renglon):
            detras = [r for r in lines[indice + 2 + posicion :] if _UNA_PALABRA.search(r)][:RENGLONES_DEL_ASUNTO]
            if any(_ASUNTO.match(r) or es_emisor_de_facultad(r) for r in detras):
                return ResolutionCode.try_parse(f"{int(hallado.group(1)):03d}")
            return None
        if _UNA_PALABRA.search(renglon):
            return None
    return None


def encabezado_sin_numero(texto: str) -> bool:
    """Si la cabecera trae «Resolución No.» sin número legible en la capa de texto.

    Es la resolución de los tomos de 1999 de Odontología: el formato imprime
    «Resolución No. ____ de 1.9__» y el número se escribió después, a
    máquina, y la capa de texto no lo trae (01-046 TOMO 3: 45 de 101 hojas).
    Quien la lee tiene que mirar la imagen de la banda del encabezado.
    """
    return _el_encabezado_en_blanco(texto) is not None


def abre_sin_numero(texto: str) -> bool:
    """Si la página abre una resolución -- su encabezado, y debajo su asunto o quien la expide -- sin número legible.

    Es la primera hoja de una resolución cuyo número no se dejó leer ni en la
    capa ni en la banda: «Resolución No. ____» con «EL CONSEJO DE LA FACULTAD…»
    debajo (07-115 TOMO 1, pág. 174). No la hoja 2, que repite el encabezado
    sin asunto ni emisor.
    """
    indice = _el_encabezado_en_blanco(texto)
    if indice is None or (hoja_de(texto) or 1) >= 2:
        return False
    lines = normalized_lines(texto)
    return any(
        _ASUNTO.match(r) or es_emisor_de_facultad(r)
        for r in lines[indice + 1 : indice + 1 + RENGLONES_HASTA_EL_EMISOR + 1]
    )


def _el_encabezado_en_blanco(texto: str) -> int | None:
    """El renglón de la cabecera con «Resolución No.» -- o «RESOLUCIÓN» sola -- sin número, o ``None``.

    «RESOLUCIÓN» sola, con el número en blanco y sin partícula (07-115 TOMO 1,
    pág. 100), sólo si debajo dice quién la expide: sin él puede ser cualquier
    renglón que empiece por la palabra.
    """
    lines = normalized_lines(texto)
    con_numero = {c.line_index for c in extract_candidates(texto)}
    for anchor in find_anchors(texto):
        if anchor.line_index >= RENGLONES_DE_LA_HOJA or anchor.line_index in con_numero:
            continue
        line = lines[anchor.line_index]
        if any(c.isalpha() for c in line[: anchor.start]):
            continue
        resto = line[anchor.end :].strip(" .,:;_*?-")
        if _solo_la_particula(line[anchor.end :]) or (not resto and _con_su_emisor(lines, anchor.line_index)):
            return anchor.line_index
    return None


def extract_candidates(
    page_text: str, geometry: Sequence[tuple[float, float]] | None = None
) -> list[RawCandidate]:
    """Every (anchor, code) pair on the page, in reading order.

    ``geometry`` da, por renglón y en el mismo orden, el centro horizontal y el
    borde superior en fracciones de página. Es opcional porque el OCR entrega
    texto sin coordenadas; cuando llega, es lo que permite exigirle a un
    encabezado que esté donde va un encabezado.

    Dos formas más de encabezado (2026-11-27, decanatura de Odontología): el
    número sin partícula -- «RESOLUCION 03», «Resolución 001 / Hola No. 1»,
    «RESOLUCIÓN 130» -- vale como forma oficial si debajo dice quién lo expide
    (``EMISOR_DE_FACULTAD``), porque sin partícula una cita también se escribe
    así; y «Resolución No.» con el número escrito en su propio renglón
    (``_numero_debajo``).
    """
    lines = normalized_lines(page_text)
    original = page_text.splitlines()
    total = len(lines)
    hoja = hoja_de(page_text)

    candidates: list[RawCandidate] = []
    for anchor in find_anchors(page_text):
        line = lines[anchor.line_index]
        sin_letras_delante = not any(c.isalpha() for c in line[: anchor.start])
        found = _first_code(
            line[anchor.end :],
            admite_una_cifra=sin_letras_delante
            and (
                anchor.line_index < RENGLONES_DEL_NUMERO_DE_UNA_CIFRA
                or es_encabezado_del_libro(original[anchor.line_index])
            ),
        )
        if found is None and anchor.line_index + 1 < total:
            # Centred headers wrap: the word ends the line and the number starts
            # the next one.
            found = _first_code(lines[anchor.line_index + 1])
        if (
            found is None
            and sin_letras_delante
            and _solo_la_particula(line[anchor.end :])
            and (debajo := _numero_debajo(lines, anchor.line_index)) is not None
        ):
            found = (debajo, True)
        if found is None:
            continue

        code, announced = found
        if not announced and sin_letras_delante and _con_su_emisor(lines, anchor.line_index):
            announced = True
        sitio = (
            geometry[anchor.line_index]
            if geometry is not None and anchor.line_index < len(geometry)
            else None
        )
        candidates.append(
            RawCandidate(
                code=code,
                anchor=anchor,
                line_index=anchor.line_index,
                total_lines=total,
                line_text=original[anchor.line_index],
                context_before=line[: anchor.start],
                context_after=line[anchor.end :],
                official_form=announced and bool(_OFFICIAL_NUMBER.match(code.value)),
                center_x=sitio[0] if sitio else None,
                top=sitio[1] if sitio else None,
                hoja=hoja,
            )
        )
    return candidates


# -- el número que sigue en la serie ----------------------------------------------

#: Cuántos renglones de arriba se miran: donde va un encabezado.
RENGLONES_DE_LA_CABECERA = 12
#: Qué parte de «RESOLUCION» tiene que conservar, en orden, la palabra que el
#: OCR destrozó: «RHSOIAJCIÓN» conserva R-S-O-C-I-O-N, «^oLVcióa» O-L-C-I-O.
PARECIDO_A_RESOLUCION = 0.5
_PALABRA = "RESOLUCION"


def _comun_en_orden(a: str, b: str) -> int:
    """Cuántas letras de ``a`` aparecen en ``b`` en el mismo orden (subsecuencia común)."""
    anterior = [0] * (len(b) + 1)
    for letra in a:
        actual = [0]
        for j, otra in enumerate(b, start=1):
            actual.append(anterior[j - 1] + 1 if letra == otra else max(anterior[j], actual[j - 1]))
        anterior = actual
    return anterior[-1]


def _parece_resolucion(renglon: str) -> bool:
    for palabra in re.findall(r"[A-ZÑ]{5,}", renglon):
        if _comun_en_orden(_PALABRA, palabra) / len(_PALABRA) >= PARECIDO_A_RESOLUCION:
            return True
    return False


def siguiente_en_la_cabecera(texto: str, abierta: ResolutionCode) -> ResolutionCode | None:
    """La resolución que sigue a ``abierta``, si su encabezado está en esta cabecera.

    Es el peldaño de la secuencia: un libro de rectoría va en orden -- 00591,
    00592, 00593 -- y la página que trae arriba exactamente el número siguiente,
    junto a algo que fue la palabra «resolución», es su encabezado aunque el
    OCR haya destrozado esa palabra. Las dos que faltaban en la muestra de la
    carpeta RESOLUCIONES DE RECTORIA 3220 - 3259 eran así: «RHSOIAJCIÓN No
    00676 DE 2025» y «^oLVcióa^í^ 00592 <u lois» (letra decorativa de una
    resolución de condolencias), cada una archivada dentro de la anterior.

    Exigir el número exacto y la palabra parecida es lo que lo hace seguro: un
    número cualquiera en la cabecera no abre nada.

    Desde el 2026-12-04 también en un libro de facultad, con el número sin su
    año («037» → «Resolución Número 38.»). En el libro de la Presidencia de
    1924-1928 (UPD3859705) cada hoja trae arriba el número escrito a mano, sin
    rellenar con ceros: no tiene la forma oficial y el contexto le dejaba el
    número de la anterior, porque el peldaño sólo sabía de los cinco dígitos de
    rectoría. Ahí el encabezado tiene que estar en su renglón -- la palabra en
    las dos primeras y el número a lo sumo cuatro palabras después --: «según
    Resolución Nº 38» en un párrafo es una cita, y «38 bis» es otra resolución.
    Detrás de una BIS sigue el número de la suya: tras la «010 BIS», la 11.
    """
    valor = abierta.value
    if (de_la_bis := numero_de_la_bis(valor)) is not None and de_la_bis[1] is None:
        valor = de_la_bis[0]
    if valor.isdigit() and len(valor) == 5:
        esperado = f"{int(valor) + 1:05d}"
        numero = re.compile(rf"(?<!\d){esperado}(?!\d)")
        for renglon in normalized_lines(texto)[:RENGLONES_DE_LA_CABECERA]:
            if numero.search(renglon) and _parece_resolucion(renglon):
                return ResolutionCode.try_parse(esperado)
        return None
    if not _DE_FACULTAD_SIN_ANIO.match(valor):
        return None
    siguiente = int(valor) + 1
    numero = re.compile(rf"(?<!\d)0*{siguiente}(?!\d)(?![\s\-–(]*BIS\b)")
    for renglon in normalized_lines(texto)[:RENGLONES_DE_LA_CABECERA]:
        if _encabeza_con(renglon, numero):
            return ResolutionCode.try_parse(f"{siguiente:0{max(3, len(valor))}d}")
    return None


#: Un número de resolución de facultad, sin su año: «037», «38», «0425».
_DE_FACULTAD_SIN_ANIO = re.compile(r"^\d{1,4}$")
#: Cuántas palabras puede haber delante del número en un encabezado: «#
#: RESOLUCION NUMERO 38.» trae tres.
PALABRAS_ANTES_DEL_NUMERO = 4


#: Lo que puede seguir al número en un encabezado manuscrito: «Nº 1 de 1.942»,
#: «Número 10 bis.», «Nº 159= de 2 de Octubre.», «Nº 16. 26 de Feb. 1946.»
#: (UPD3859705 y UPD3859716). Los meses van por sus tres letras (``_MESES``).
_DETRAS_DEL_NUMERO = frozenset({"DE", "DEL", "BIS"})


def _encabeza_con(renglon: str, numero: re.Pattern[str]) -> bool:
    """Si el renglón es el encabezado con ese número, y no una cita en medio de un párrafo.

    Delante, la palabra en las dos primeras y ningún otro número, salvo el
    «Nº» desfigurado: en «Resolución 03 · 4 de febrero de 1995 · Hoja 2» el 4
    es el día, y la hoja 2 de la 003 abría la 004. Detrás, sólo la fecha: ni
    el día de una fecha («4 de febrero»), ni una frase -- «Resolución Nº 38 de
    1924, y los alumnos que no…» es una cita, y «Designación de 5 internos» no
    es la 005 -- (revisión del 2026-12-04; en los dos libros manuscritos de la
    carpeta 13 lo que sigue al número de un encabezado es nada, «de 1.942», la
    BIS o la fecha).
    """
    hallado = numero.search(renglon)
    if hallado is None:
        return False
    antes = renglon[: hallado.start()].split()
    if not antes or len(antes) > PALABRAS_ANTES_DEL_NUMERO:
        return False
    palabra = next((i for i, token in enumerate(antes[:2]) if _parece_resolucion(token)), None)
    if palabra is None:
        return False
    # Delante de la palabra, nada que sea una palabra: «según Resolución Nº 38»
    # y «la Resolución de fecha 5» son citas; «# Resolución» es el encabezado.
    if any(caracter.isalpha() for token in antes[:palabra] for caracter in token):
        return False
    if any(_es_otro_numero(token) for token in antes):
        return False
    detras = [token for token in renglon[hallado.end() :].split() if re.search(r"\w", token)]
    if _es_el_dia(detras):
        return False
    return all(
        len(palabra) <= 2 or palabra in _DETRAS_DEL_NUMERO or palabra[:3] in _MESES
        for palabra in re.findall(r"[A-ZÑ]+", " ".join(detras))
    )


def _es_otro_numero(palabra: str) -> bool:
    """Si la palabra es un número, y no el «Nº» que la mano dejó como cifras («16°»)."""
    limpia = palabra.strip(",;()[]\"'_*?“”#")
    return (
        bool(limpia[:1].isdigit())
        and not _PARTICULA_DESFIGURADA.match(limpia)
        and not _PARTICULA_DEL_OCR.match(limpia)
    )
