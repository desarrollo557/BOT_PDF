from __future__ import annotations

import re
from collections.abc import Iterable

from .anchor import find_anchors, strip_accents

DEFAULT_MAX_LENGTH = 120
DEFAULT_SLUG_LENGTH = 60

#: How far past the heading a title is allowed to hide. Beyond this the document
#: has moved on to its body and anything picked up would be a sentence, not a name.
DEFAULT_SCAN_LINES = 8

_SUBJECT_LINE = re.compile(
    r"^\s*(ASUNTO|REFERENCIA|REF|OBJETO|TEMA|MOTIVO)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)

# Lines that sit where a title would but never are one. "QUE" opens every recital
# in Spanish administrative drafting, so a line starting with it is body text.
_FURNITURE_WORDS = frozenset(
    {
        "VISTO",
        "VISTOS",
        "CONSIDERANDO",
        "QUE",
        "PAGINA",
        "PAG",
        "FOLIO",
        "EXPTE",
        "EXPEDIENTE",
        "ANEXO",
        "FECHA",
    }
)
_FURNITURE_PHRASES = (
    "POR ELLO",
    "POR TANTO",
    "EN USO DE",
    # Quien firma, que en las resoluciones de rectoría va justo debajo del
    # asunto: «EL RECTOR DE LA UNIVERSIDAD DE CARTAGENA» no nombra nada.
    "EL RECTOR",
    "LA RECTORA",
    "EL SENOR RECTOR",
    "EL VICERRECTOR",
    "LA VICERRECTORA",
    "HOJA NO",
    # Y quien expide una de facultad (2026-11-27): «EL DECANO DE LA FACULTAD DE
    # ODONTOLOGIA…» se colaba en el asunto de la que no deja leer su RESUELVE.
    "EL DECANO",
    "LA DECANA",
    "EL CONSEJO DE FACULTAD",
    "EL CONSEJO DE LA FACULTAD",
)
#: La fecha bajo el número con el mes destrozado: «2 de lebrero de 1995».
_FECHADO_CON_EL_MES_ROTO = re.compile(r"^\d{1,2}\s+DE\s+[A-Z]{3,}\s+DE\s+(19|20)\d{2}\.?$")

#: Cómo empieza el asunto de una resolución: «Por medio de la cual se designan
#: los docentes de cátedra», «Por la cual se fija…». Es el nombre del documento,
#: y manda sobre cualquier otro renglón: puede traer fechas -- «entre el 1° de
#: enero y el 31 de diciembre de 2024» -- sin ser por eso un fechado, y puede
#: ocupar tres renglones (las 00001 a 00011 de 2025 de rectoría) o cinco (la 00667).
_ASUNTO = re.compile(
    r"^\W*(POR\s+MEDIO\s+DE[L]?\s+(LA\s+|EL\s+)?[CE]UA[LI1]|POR\s+(LA|EL)\s+[CE]UA[LI1]"
    r"|MEDIANTE\s+(LA|EL)\s+[CE]UA[LI1])\b"
)
#: El OCR lee «cual» como «eual» o «cuai» justo en la fórmula, que es lo que se
#: ve en el nombre del archivo.
_CUAL_DANADO = re.compile(r"\b(la|el|del|La|El|Del|LA|EL|DEL)\s+(?:eual|cuai|cua1|eua1|euai)\b")
#: Cuántos renglones puede ocupar el asunto, y hasta cuánto se escribe entero.
_RENGLONES_DEL_ASUNTO = 6
MAX_LENGTH_DEL_ASUNTO = 300
_COMILLAS = "\"“”«»'‘’"

_MONTHS = (
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
)

_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_NUMERIC_DATE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
_MIN_TITLE_WORDS = 3
_TRAILING_NOISE = " ,;:.-–—"


#: Quien firma con el «EL» mal leído: «K1 Rector de la Universidad de Cartagena»
#: (la 00678 de 2025) sigue siendo quien firma, no parte del asunto.
_QUIEN_FIRMA_MAL_LEIDO = re.compile(r"^[EK][L1I!|]\s+(SENOR\s+|SENORA\s+)?(VICE)?RECTORA?\b")
#: Donde empieza el cuerpo: lo que venga después es una frase, no un nombre.
_EMPIEZA_EL_CUERPO = ("CONSIDERANDO", "VISTO", "VISTOS", "RESUELVE")
#: La «l» que el OCR lee como «!» o «¡» en la letra de las copias: «¡a cual se
#: establece e! procedimiento … de! proceso … Comité Centra!» (la 00667 de 2025).
#: En el asunto de una resolución no hay exclamaciones que perder.
_L_COMO_EXCLAMACION = (
    (re.compile(r"(?<=\w)!"), "l"),
    (re.compile(r"(?<!\w)¡(?=\w)"), "l"),
    (re.compile(r"\bei\b"), "el"),
)
#: Lo que en un membrete encima del encabezado nombra a quien expide, no al
#: documento.
_MEMBRETE = ("UNIVERSIDAD", "FUNDADA", "REPUBLICA", "MINISTERIO", "NIT")
_RENGLONES_DEL_TITULO_IMPRESO = 4


def _sin_exclamaciones_del_ocr(texto: str) -> str:
    for patron, letra in _L_COMO_EXCLAMACION:
        texto = patron.sub(letra, texto)
    return texto


def _titulo_impreso_encima(lines: list[str], encabezado: int, max_length: int) -> str | None:
    """El título que el formato imprime encima del encabezado, si lo trae.

    Las resoluciones de viáticos van sobre un formato que abre con «COMISION Y
    OTORGAMIENTO DE VIATICOS / PARA TRABAJADORES Y DOCENTES DE / PLANTA» y no
    traen «Por medio de la cual»: ese es su nombre. Sólo cuenta un bloque en
    mayúsculas que no sea el membrete.
    """
    bloque: list[str] = []
    for linea in lines[:encabezado]:
        limpia = linea.strip()
        letras = [c for c in limpia if c.isalpha()]
        mayusculas = bool(letras) and all(c.isupper() for c in letras)
        membrete = strip_accents(limpia).upper().startswith(_MEMBRETE) or _YEAR.search(limpia)
        if mayusculas and not membrete:
            bloque.append(limpia)
            if len(bloque) == _RENGLONES_DEL_TITULO_IMPRESO:
                break
        elif bloque:
            break
    # Las motas del escáner que quedan en el renglón («VIATICOS ^3») no son
    # palabras.
    titulo = " ".join(w for w in " ".join(bloque).split() if any(c.isalpha() for c in w))
    if len(titulo.split()) < _MIN_TITLE_WORDS:
        return None
    return _clean(titulo, max_length) or None


def _looks_like_a_dateline(upper: str) -> bool:
    if _NUMERIC_DATE.search(upper) or _FECHADO_CON_EL_MES_ROTO.match(upper.strip()):
        return True
    return bool(_YEAR.search(upper)) and any(month in upper for month in _MONTHS)


def _is_furniture(line: str) -> bool:
    upper = strip_accents(line).upper().strip()
    if upper.startswith(_FURNITURE_PHRASES) or _QUIEN_FIRMA_MAL_LEIDO.match(upper):
        return True
    words = upper.split()
    if words and words[0].strip(".,:;") in _FURNITURE_WORDS:
        return True
    return _looks_like_a_dateline(upper)


def _clean(value: str, max_length: int) -> str:
    collapsed = re.sub(r"\s+", " ", value).strip(_TRAILING_NOISE)
    if len(collapsed) <= max_length:
        return collapsed
    cut = collapsed[:max_length]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.strip(_TRAILING_NOISE)


def _el_asunto(lines: list[str], desde: int, max_length: int) -> str | None:
    """El asunto que empieza en ``lines[desde]``, con los renglones que lo continúan.

    Termina donde cierran las comillas, o donde empieza otra cosa: quien
    firma, la fórmula de las facultades o el CONSIDERANDO.
    """
    partes: list[str] = []
    for linea in lines[desde : desde + _RENGLONES_DEL_ASUNTO]:
        limpia = linea.strip()
        if not limpia:
            if partes:
                break
            continue
        if partes and (_is_furniture(limpia) or limpia.strip(_COMILLAS).startswith(("CONSIDERANDO", "VISTO"))):
            break
        partes.append(limpia)
        cuerpo = " ".join(partes)
        if cuerpo.count("”") or (cuerpo[:1] in "\"“«" and cuerpo.rstrip()[-1:] in "\"”»" and len(cuerpo) > 1):
            break
    texto = _sin_exclamaciones_del_ocr(" ".join(partes)).strip(_COMILLAS + " " + _TRAILING_NOISE)
    texto = _CUAL_DANADO.sub(lambda m: f"{m.group(1)} cual", texto)
    return _clean(texto, max_length) or None


def extract_title(
    page_text: str,
    *,
    max_scan_lines: int = DEFAULT_SCAN_LINES,
    max_length: int = DEFAULT_MAX_LENGTH,
    titulo_encima: bool = False,
) -> str | None:
    """Name the document that starts on this page.

    Two readings, in order of trust: an explicit subject marker, then the first
    substantive caption line under the heading. Anything else -- datelines, folio
    stamps, the opening of the recitals -- is furniture and gets skipped, and
    nothing past the start of the body (CONSIDERANDO, VISTO) is a name.

    ``titulo_encima`` lets a form's printed title above the heading name the
    document when nothing below does; only the resolution cascade asks for it,
    because elsewhere what sits above the heading is a letterhead.
    """
    lines = page_text.splitlines()
    if not lines:
        return None

    anchors = find_anchors(page_text)
    start = anchors[0].line_index + 1 if anchors else 0

    # El asunto de una resolución, si lo hay en los renglones de debajo: es el
    # nombre del documento, y gana a cualquier otro renglón con forma de título.
    for indice in range(start, min(len(lines), start + max_scan_lines)):
        if _ASUNTO.match(_sin_exclamaciones_del_ocr(strip_accents(lines[indice])).upper().strip()):
            return _el_asunto(lines, indice, max(max_length, MAX_LENGTH_DEL_ASUNTO))

    for line in lines[start : start + max_scan_lines]:
        stripped = line.strip()
        if not stripped:
            continue

        subject = _SUBJECT_LINE.match(stripped)
        if subject:
            return _clean(subject.group(2), max_length) or None

        if strip_accents(stripped).upper().strip(_COMILLAS).startswith(_EMPIEZA_EL_CUERPO):
            break
        if _is_furniture(stripped) or len(stripped.split()) < _MIN_TITLE_WORDS:
            continue
        return _clean(stripped, max_length) or None

    if titulo_encima and anchors:
        return _titulo_impreso_encima(lines, anchors[0].line_index, max_length)
    return None


# -- lo que ordena la resolución -----------------------------------------------------

#: «RESUELVE:», también espaciado como lo imprimen algunas («R E S U E L V E»), y
#: «Resuelvo:», la de quien resuelve solo -- «El Presidente de la Facultad…
#: Resuelvo:» (UPD3859705, 1924; 2026-11-30) --.
_RESUELVE = re.compile(r"\bR\s?E\s?S\s?U\s?E\s?L\s?V\s?[EO]\b\s*[:.;]?", re.IGNORECASE)
#: El rótulo del artículo con que empieza lo que se ordena: «ARTÍCULO 1°»,
#: «ARTICULO PRIMERO:», ««ARTÍCULO ÚNICO:», «ARTICUL01°», «PRIMERO.-», y el
#: de una letra que el OCR deja por el ordinal («ARTICULO F»).
#: También el ordinal que la capa de los noventa lee «lo» o «Io» por «1o»
#: («ARTICULO lo.- Fijar…», tomos de decanatura de Odontología, 2026-11-27) y
#: la palabra dañada por delante («HT’ICULO 1-.-»).
_ROTULO_DEL_ARTICULO = re.compile(
    r"[«\"“]?\s*(?:ART[IÍ]CUL[O0]|ART\.|[A-Z’'`]{1,4}[IÍ]CUL[O0])\s*"
    r"(?:PRIMERO|[UÚ]NICO|[1lI]\s*[°º.oO]?(?![a-záéíóúñ])|\d?\s*[°º]|[A-Z](?=\s))?"
    r"\s*[:.\-–—°º]*\s*|PRIMERO\s*[:.\-–—]+\s*",
    re.IGNORECASE,
)
#: El del primero, cuando la capa lo pone detrás de la orden y no delante.
_PRIMER_ARTICULO = re.compile(
    r"\b(?:ART[IÍ]CUL[O0]|ART\.)\s*(?:PRIMERO|[UÚ]NICO|[1lI]\s*[°º.oO]?(?![a-záéíóúñ]))\s*[:.\-–—]*\s*",
    re.IGNORECASE,
)
#: Donde termina la orden: los dos puntos de una lista («integrado por los
#: siguientes miembros:»), el punto y seguido, el artículo segundo o la raya
#: que llena el renglón («EDUCACIÓN. ________»). El punto de una abreviatura de
#: tratamiento o de una inicial no la cierra: «Nómbrase al Señor Dr. Belisario
#: Montes», «al Sr. J. C. Pardo» se cortaban en «NÓMBRASE AL SEÑOR DR»
#: (carpeta 13 de Medicina, 2026-11-30).
_NO_CIERRA = (
    r"(?<!\bDr)(?<!\bDra)(?<!\bSr)(?<!\bSra)(?<!\bSrta)(?<!\bDn)(?<!\bLic)(?<!\bProf)"
    r"(?<!\bIng)(?<!\bPbro)(?<!\bGral)(?<!\bNo)(?<!\bArt)(?<!\b[A-ZÁÉÍÓÚÑ])"
)
_FIN_DE_LA_ORDEN = re.compile(
    r"[:;](?=\s|$)|" + _NO_CIERRA + r"\.(?=\s+[A-ZÁÉÍÓÚÑ_]|\s*$)|[_\-]{3,}"
    r"|\b(?:ART[IÍ]CUL[O0]|ART\.)\s*(?:SEGUNDO|2\b)|\bSEGUNDO\s*[:.\-–—]",
    re.IGNORECASE,
)


def _sin_lo_que_va_delante(texto: str) -> str:
    """Sin las viñetas, letras sueltas y puntos que el escáner deja delante."""
    palabras = texto.split()
    while palabras and len(re.sub(r"[\W\d_]", "", palabras[0])) <= 1:
        palabras.pop(0)
    return " ".join(palabras)
MAX_LENGTH_DE_LO_QUE_RESUELVE = 200
#: Una orden más corta que esto es un rótulo suelto, no lo que se resolvió.
_LETRAS_DE_LA_ORDEN = 20
#: Lo que la capa de texto de las resoluciones de decanatura de los noventa
#: rompe en la orden, que es el asunto y el nombre del PDF (2026-11-27): «Fijar
#: ia fecha del JUEVES 26 DE.MARZO DE 1998, a las 15;00 horas». «ia» no es una
#: palabra; el punto pegado entre dos palabras y el punto y coma entre dos
#: cifras, tampoco. «e!», «de!» los arregla ``_sin_exclamaciones_del_ocr``.
_ROTO_POR_EL_OCR = (
    (re.compile(r"\b[iI]a\b"), "la"),
    (re.compile(r"(?<=[A-Za-zÁÉÍÓÚÑáéíóúñ]{2})\.(?=[A-Za-zÁÉÍÓÚÑáéíóúñ]{3})"), " "),
    (re.compile(r"(?<=\d);(?=\d)"), ":"),
)


def _sin_lo_que_rompio_el_ocr(orden: str) -> str:
    orden = _sin_exclamaciones_del_ocr(orden)
    for patron, arreglo in _ROTO_POR_EL_OCR:
        orden = patron.sub(arreglo, orden)
    return orden


def lo_que_resuelve(textos: Iterable[str], max_length: int = MAX_LENGTH_DE_LO_QUE_RESUELVE) -> str | None:
    """Lo que ordena el artículo primero del RESUELVE; ``None`` si no se deja leer.

    Es el asunto de una resolución en el FUID (el operador, 2026-11-03, caja
    00C003303: «Asunto: RESOLUCION + RESUELVE»): «Conformar el comité de
    investigación de la Facultad de Ciencias Sociales y Educación, integrado
    por los siguientes miembros», sin el rótulo del artículo y hasta donde
    termina la orden. Se busca en las páginas en orden y gana el primer
    RESUELVE: el de la resolución, antes que el de una copia que traiga detrás.

    Si ninguna página deja leer el RESUELVE, el artículo primero que abre su
    renglón (2026-11-27): en las de coordinadores de 2003 a 2008 de Odontología
    la capa pierde la palabra y conserva «ARTICULO 1o.- Nombrar coordinadores
    de las diferentes asignaturas…».
    """
    paginas = [texto or "" for texto in textos]
    for texto in paginas:
        hallado = _RESUELVE.search(texto)
        if hallado is None:
            continue
        if orden := _la_orden(texto[hallado.end() : hallado.end() + 1500], max_length):
            return orden
    for texto in paginas:
        hallado = _PRIMER_ARTICULO_EN_SU_RENGLON.search(texto)
        if hallado is None:
            continue
        if orden := _la_orden(texto[hallado.start() : hallado.start() + 1500], max_length):
            return orden
    return None


#: El artículo primero al principio de su renglón, para cuando no hay RESUELVE.
_PRIMER_ARTICULO_EN_SU_RENGLON = re.compile(
    r"^\W{0,3}(?:ART[IÍ]CUL[O0]|ART\.)\s*(?:PRIMERO|[UÚ]NICO|[1lI]\s*[°º.oO]?(?![a-záéíóúñ]))",
    re.IGNORECASE | re.MULTILINE,
)


def _la_orden(resto: str, max_length: int) -> str | None:
    """La orden que empieza en ``resto`` (detrás del RESUELVE), sin su rótulo y hasta donde termina."""
    resto = _sin_lo_que_va_delante(resto)
    if rotulo := _ROTULO_DEL_ARTICULO.match(resto):
        resto = resto[rotulo.end() :]
    else:
        resto = _PRIMER_ARTICULO.sub(" ", resto, count=1)
    resto = _sin_lo_que_va_delante(resto)
    # Los dos puntos tras «de» no cierran la orden: «Otorgar el título de:
    # ENFERMERO (A), a través de la Secretaría General, a los siguientes
    # egresados:» (la resolución de grados secretariales, 2026-11-12).
    fin = next(
        (
            f
            for f in _FIN_DE_LA_ORDEN.finditer(resto, _LETRAS_DE_LA_ORDEN)
            if not (f.group(0).startswith(":") and re.search(r"\bDE\s*$", resto[: f.start()], re.IGNORECASE))
        ),
        None,
    )
    orden = _sin_lo_que_rompio_el_ocr((resto[: fin.start()] if fin else resto).strip(" ,.-–—_«»\"“”"))
    if len(orden) > max_length:
        orden = orden[:max_length].rsplit(" ", 1)[0].rstrip(" ,.-–—") + "…"
    return orden if len(orden.split()) >= 3 else None


def slugify(value: str, max_length: int = DEFAULT_SLUG_LENGTH) -> str:
    """Reduce a title to a filename fragment that no filesystem will argue with."""
    ascii_only = strip_accents(value).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    if len(slug) <= max_length:
        return slug
    return slug[:max_length].rsplit("-", 1)[0].strip("-")
