"""Ningún documento con un nombre simple: lo que distingue a cada PDF de la Universidad.

Lo pidió el operador el 2026-11-28, después de las actas de grado: «no quiero
que exista un documento guardado con un nombre simple, como DIPLOMA, o como
CERTIFICADO DE CEREMONIA; que lleve obligatoriamente los parámetros en el
nombre», y «la regla al nombrar un documento: que sea verídica y no un nombre
genérico». Lo había dicho ya de las actas (``identificador_del_acta`` de
``acta_grado``): «llevar siempre en el nombre del documento un parámetro
identificador único… si no saca el nombre a la perfección, ver otro parámetro».

Aquí la regla general, para todas las habilidades de la Universidad de
Cartagena -- la correspondencia de Afinia, Kingspan y Magangué tiene la suya,
con su RE y su NIC, y no pasa por aquí --:

* **Un nombre es simple** (``es_nombre_simple``) si no lleva nada que distinga
  al documento: ni una cifra que no sea una fecha, ni el nombre de una persona;
  sólo palabras del tipo documental, del membrete, del título o conectores.
  «DIPLOMA», «CEREMONIA DE GRADO», «REPUBLICA DE COLOMBIA», «ACTS NO»,
  «SIN-FICHA-DE-ESTUDIANTE». La fecha sola no distingue: el 18-11-1980 hubo
  ceremonia para muchos, y «CEREMONIA DE GRADO - 18-11-1980» también es simple.
* **A un nombre simple se le añaden sus parámetros** (``con_identificador``),
  en este orden: la persona leída a la perfección, el número -- del acta, de la
  resolución, del certificado, el folio del libro --, la cédula, la fecha y, si
  con eso todavía no hay persona, número ni cédula, sus páginas en el PDF de
  origen: «CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 3-4».
* **Verídico**: cada parámetro es lo que la habilidad ya leyó del propio papel
  para su fila. Lo que la habilidad marcó como dudoso, sin confirmar o N/A no
  entra -- quien llama pasa ``None`` --; aquí, además, se descarta lo que no
  tiene forma de lo que dice ser: una persona que no es un nombre, una cédula
  sin sus cifras, una fecha sin año. Las páginas siempre son verdad. Nunca se
  inventa ni se completa nada.

El vocabulario no es una lista nueva: es el de las piezas que ya nombran
papel -- las palabras del membrete y del acta (``es_palabra_del_papel``), lo
que nunca es de un nombre (``nombres``), las clases de papel del título impreso,
los tipos del catálogo, las carreras de la Universidad y los rótulos que
escriben sus propias habilidades --. Así, lo que se añada a cualquiera de ellas
lo reconoce también esta regla.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Sequence
from datetime import date

from .acta_consejo import ACTA_DE_FACULTAD
from .acta_grado import (
    ANULADA,
    AUTORIZACION,
    CONSTANCIA_DE_ESTUDIOS,
    COPIA_DE_LA_CEDULA,
    DOCTOR_EN_MEDICINA,
    DOCTOR_EN_ODONTOLOGIA,
    LISTA_DE_ALUMNOS,
    PAZ_Y_SALVO,
    PORTADA_DEL_LIBRO,
    RECIBO_DEL_ACTA,
    ROTULO,
    ROTULO_DE_CALIFICACIONES,
    ROTULO_DE_CEREMONIA,
    ROTULO_DE_RESOLUCION,
    es_nombre_de_persona,
    es_palabra_del_papel,
)
from .calificaciones import ASIGNATURAS, CONSTANCIA, CONTINUACION, ODONTOLOGIA, RECORD
from .carreras import CATALOGO_DE_CARRERAS
from .catalogo import CATALOGO
from .fechas import MESES
from .graduado import VOCABULARIO_DE_LOS_TITULOS
from .historia_academica import FICHA_NUEVA, HISTORIA_ACADEMICA, SIN_ESTUDIANTE
from .historia_medicina import (
    CERTIFICADO_DE_MATRICULA,
    CERTIFICADO_DE_NOTAS,
    FICHA_DE_MEDICINA,
    MATRICULA_ACADEMICA,
    NOTAS_DE_MEDICINA,
    RECIBO_DE_CAJA,
)
from .naming import DOCUMENT_PREFIX, RESOLUTION_PREFIX
from .nombre_oficial import NOMBRES_GENERICOS
from .nombres import _NO_ES_NOMBRE, CONECTORES, _no_es_nombre, parece_palabra_de_nombre
from .nomina import (
    ASUNTO_DE_LA_HOJA,
    ASUNTO_DE_LA_TARJETA,
    ASUNTO_DEL_CERTIFICADO,
    ASUNTO_DEL_HABLADOR,
    ASUNTO_DEL_INDICE,
    ASUNTO_DEL_LISTADO,
)
from .titulo_impreso import CLASES_DE_PAPEL
from .titulo_impreso import CONECTORES as CONECTORES_DEL_TITULO

#: Lo que lleva el último recurso, que siempre es verdad: las páginas del PDF de origen.
PAGINAS = "PAGINAS"
#: Cómo se escriben, también como rótulo de lo que no tiene fila: «PAGINAS PREVIAS».
PAGINAS_PREVIAS = "PAGINAS PREVIAS"
#: Lo que la propia regla escribe delante del número y del folio.
NUMERO = "No."
FOLIO = "FOLIO"
FOLIOS = "FOLIOS"

#: Los rótulos que escriben las habilidades de la Universidad cuando nombran
#: un papel por lo que es y no por de quién: el acta, la ceremonia, la lista,
#: la portada, la historia sin ficha, la nómina, el índice, el certificado.
#: Son las constantes de cada habilidad, no una lista aparte.
_ROTULOS: tuple[str, ...] = (
    ROTULO, ROTULO_DE_CEREMONIA, ROTULO_DE_RESOLUCION, ROTULO_DE_CALIFICACIONES, LISTA_DE_ALUMNOS,
    PORTADA_DEL_LIBRO, AUTORIZACION, PAZ_Y_SALVO, RECIBO_DEL_ACTA, COPIA_DE_LA_CEDULA,
    CONSTANCIA_DE_ESTUDIOS, DOCTOR_EN_MEDICINA, DOCTOR_EN_ODONTOLOGIA, ANULADA, ACTA_DE_FACULTAD,
    ODONTOLOGIA, CONSTANCIA, CONTINUACION, RECORD, ASIGNATURAS,
    HISTORIA_ACADEMICA, SIN_ESTUDIANTE, FICHA_NUEVA, FICHA_DE_MEDICINA, NOTAS_DE_MEDICINA,
    CERTIFICADO_DE_MATRICULA, CERTIFICADO_DE_NOTAS, MATRICULA_ACADEMICA, RECIBO_DE_CAJA,
    ASUNTO_DE_LA_TARJETA, ASUNTO_DEL_LISTADO, ASUNTO_DEL_HABLADOR, ASUNTO_DEL_INDICE,
    ASUNTO_DEL_CERTIFICADO, ASUNTO_DE_LA_HOJA,
    DOCUMENT_PREFIX, RESOLUTION_PREFIX, PAGINAS_PREVIAS, FOLIO, FOLIOS,
    # Lo que la historia sin ficha y la nómina sin nombre escribían en su PDF.
    "SIN FICHA DE ESTUDIANTE", "NOMBRE POR REVISAR",
)


def _plano(texto: str) -> str:
    """En mayúsculas, sin tildes y con la Ñ como N: como se comparan las palabras de un nombre."""
    sin_tildes = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode()
    return sin_tildes.upper()


def _palabras(texto: str) -> list[str]:
    return re.findall(r"[A-Z]+", _plano(texto))


#: Las palabras que nombran papel y no a una persona, de las piezas que ya las
#: conocen: las clases de papel del título impreso, los tipos del catálogo, las
#: carreras, los nombres genéricos, los rótulos de las habilidades, lo que
#: nunca es de un nombre (título, fecha en letras, formulario) y las palabras
#: de los títulos de grado.
VOCABULARIO: frozenset[str] = frozenset(
    palabra
    for texto in (
        *CLASES_DE_PAPEL,
        *(tipo.nombre for tipo in CATALOGO),
        *CATALOGO_DE_CARRERAS,
        *NOMBRES_GENERICOS,
        *_ROTULOS,
        *_NO_ES_NOMBRE,
        *VOCABULARIO_DE_LOS_TITULOS,
    )
    for palabra in _palabras(texto)
)

#: Las palabras de los títulos y de las carreras: nunca son el apellido del
#: borde de un nombre («MEDICO QUERERICA» no es una persona).
_DE_LOS_TITULOS: frozenset[str] = frozenset(
    palabra for texto in (*VOCABULARIO_DE_LOS_TITULOS, *CATALOGO_DE_CARRERAS) for palabra in _palabras(texto)
)

# -- las cifras que distinguen y las que no -------------------------------------------

#: Lo que el nombre lleva delante y no es suyo: el orden «07_» -- o el «001_»
#: del libro de diplomas, o el «P012_» al retomarlo -- y la extensión.
_ORDEN_DELANTE = re.compile(r"^\s*P?\d{1,3}_+")
_EXTENSION = re.compile(r"\.pdf\s*$", re.IGNORECASE)
#: La página que añade el escritor cuando dos PDF se llamarían igual: «-P3», «-P3-2».
_PAGINA_DEL_CHOQUE = re.compile(r"-P\d+(?:-\d+)?$")

_MES = "|".join(sorted((mes.upper() for mes in MESES), key=len, reverse=True))
#: Las fechas, que solas no distinguen: «18-11-1980», «03/07/1984», «12-2006»,
#: «1980-11-18», «18 DE NOVIEMBRE DE 1980».
#: Sin espacios alrededor de la raya: « - » separa las partes del nombre, y
#: «0-22 - 17-12-2012» es el acta 0-22 y su fecha, no dos fechas.
_FECHAS = (
    re.compile(r"(?<!\d)(?<!\d-)\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})(?!\d)(?!-\d)"),
    re.compile(r"(?<!\d)(?<!\d-)\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?!\d)(?!-\d)"),
    re.compile(r"(?<!\d)(?<!\d-)\d{1,2}[-/]\d{4}(?!\d)(?!-\d)"),
    re.compile(rf"(?<!\d)\d{{1,2}}\s+(?:DE\s+)?(?:{_MES})\s+(?:DE\s+|DEL\s+)?\d{{4}}(?!\d)"),
)
#: Un año suelto -- «PROMOCION 1996», «ACTAS DE GRADO 1952 - 1959» -- también
#: es una fecha, salvo que lo anuncie un número: «ACTA No. 1984».
_ANIO = re.compile(r"(?<!\d)(?:1[89]\d\d|20\d\d)(?!\d)")
_ANUNCIA_UN_NUMERO = re.compile(r"(?:\bN[O0]?\s*[.°º]?|#|\bNUMERO|\bNRO\.?)\s*$")


def raiz_del_nombre(nombre: str) -> str:
    """El nombre sin lo que no es suyo: el orden delante, la extensión y la página de un choque.

    «07_CEREMONIA DE GRADO-P3.pdf» es «CEREMONIA DE GRADO».
    """
    raiz = _EXTENSION.sub("", str(nombre or "").strip())
    raiz = re.split(r"[\\/]", raiz)[-1]
    raiz = _ORDEN_DELANTE.sub("", raiz)
    return _PAGINA_DEL_CHOQUE.sub("", raiz).strip()


def lleva_cifras_que_distinguen(nombre: str) -> bool:
    """Si el nombre lleva una cifra que no es una fecha: un número, una cédula, un folio, sus páginas."""
    plano = _plano(nombre)
    for fecha in _FECHAS:
        plano = fecha.sub(" ", plano)
    sin_anios = []
    ultimo = 0
    for anio in _ANIO.finditer(plano):
        if _ANUNCIA_UN_NUMERO.search(plano[: anio.start()]):
            continue
        sin_anios.append(plano[ultimo : anio.start()])
        ultimo = anio.end()
    sin_anios.append(plano[ultimo:])
    return bool(re.search(r"\d", " ".join(sin_anios)))


# -- la persona en el nombre -----------------------------------------------------------

_DE_NOMBRE, _CONECTOR, _DEL_PAPEL = "N", "C", "V"
#: Lo que separa las partes de un nombre: « - » y el «_» de los diplomas.
_PARTES = re.compile(r"\s+[-–—]\s+|_+")


def _clase(palabra: str, conocidas: Collection[str]) -> str:
    """Si la palabra es de un nombre, un conector o del papel.

    Una palabra conocida como nombre siempre es de un nombre: PAZ es también
    «PAZ Y SALVO», y BOLIVAR el membrete. La inicial suelta -- la «C» de
    «PEREZ MORALES ANDREA C» -- va con el nombre como un conector.
    """
    if palabra in CONECTORES or len(palabra) == 1:
        return _CONECTOR
    if palabra in conocidas:
        return _DE_NOMBRE
    if (
        len(palabra) < 2
        or palabra in VOCABULARIO
        or es_palabra_del_papel(palabra, conocidas)
        or _no_es_nombre(palabra)
        or not parece_palabra_de_nombre(palabra)
    ):
        return _DEL_PAPEL
    return _DE_NOMBRE


def _con_sus_bordes(clases: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """La palabra del papel en el borde de un nombre, como su apellido: «JUAN PAZ», «PAZ GOMEZ».

    PAZ es también «PAZ Y SALVO», y BOLIVAR el membrete: sin la lista de
    nombres partían «JABIES PAZ» y lo dejaban en una palabra (1985-1987 TOMO
    I, medido el 2026-11-28). Sólo la primera o la última palabra de la
    parte, junto a una de nombre, de tres letras o más, y nunca del membrete
    ni de un título: «ALVARO AL», «BEATRIZ DEL ODONTOUDGO» y «MEDICO
    QUERERICA» siguen sin ser una persona.
    """

    def apellido(palabra: str) -> bool:
        return (
            len(palabra) >= 3
            and palabra not in _DE_LOS_TITULOS
            and not es_palabra_del_papel(palabra)
            and parece_palabra_de_nombre(palabra)
        )

    clases = list(clases)
    if len(clases) >= 2:
        for borde, vecina in ((0, 1), (len(clases) - 1, len(clases) - 2)):
            palabra, clase = clases[borde]
            if clase == _DEL_PAPEL and clases[vecina][1] == _DE_NOMBRE and apellido(palabra):
                clases[borde] = (palabra, _DE_NOMBRE)
    return clases


def _tramos(clases: Sequence[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """Los tramos que pueden ser un nombre: palabras de nombre seguidas, con sus conectores.

    Una palabra del papel entre dos de nombre se deja pasar -- «MARIA PAZ
    GOMEZ» sin la lista de nombres --: quien decide al final si el tramo es
    una persona es ``es_nombre_de_persona``.
    """
    tramos: list[list[tuple[str, str]]] = []
    actual: list[tuple[str, str]] = []
    for indice, (palabra, clase) in enumerate(clases):
        siguiente = clases[indice + 1][1] if indice + 1 < len(clases) else None
        sigue = bool(actual) and (clase == _CONECTOR or (clase == _DEL_PAPEL and siguiente == _DE_NOMBRE))
        if clase == _DE_NOMBRE or sigue:
            actual.append((palabra, clase))
        elif actual:
            tramos.append(actual)
            actual = []
    if actual:
        tramos.append(actual)
    return tramos


def _es_una_persona(tramo: Sequence[tuple[str, str]], conocidas: Collection[str]) -> bool:
    """Si el tramo es una persona; si su primera palabra lo estropea, el resto.

    ``es_nombre_de_persona`` toma «RITA» por «SRITA» -- un tratamiento a una
    letra -- y descarta «RITA PARDO MARRUGO»: lo que sigue, «PARDO MARRUGO»,
    sigue siendo una persona, y con eso basta para que el nombre no sea simple
    (las enfermeras de 1990-2005, medido el 2026-11-28).
    """
    for desde in (0, 1):
        resto = list(tramo[desde:])
        while resto and resto[0][1] == _CONECTOR:
            resto = resto[1:]
        while resto and resto[-1][1] != _DE_NOMBRE:
            resto = resto[:-1]
        if sum(1 for _, clase in resto if clase == _DE_NOMBRE) < 2:
            continue
        # Sin las iniciales, que ``es_nombre_de_persona`` no toma por palabras de un nombre.
        if es_nombre_de_persona(" ".join(palabra for palabra, _ in resto if len(palabra) > 1), conocidas):
            return True
    return False


def lleva_una_persona(nombre: str, conocidas: Collection[str] = ()) -> bool:
    """Si el nombre lleva el de una persona: dos palabras de nombre seguidas, por lo menos.

    «MARIA PEREZ - ENFERMERA», «RAMON-VIANA-DOCTOR-EN-MEDICINA-Y-CIRUGIA»,
    «NOMINAS - CASTELLAR MEZA TULIO». No lo es el membrete -- «REPUBLICA DE
    COLOMBIA», «DAD DE CARTAGENA» --, ni el título -- «DOCTOR EN MEDICINA Y
    CIRUGIA» --, ni el acta leída mal -- «ACTS NO», «OCHO NUMERO» --, ni una
    palabra suelta: «MARTHA» sola no dice de qué Martha es el papel.
    """
    for parte in _PARTES.split(_plano(raiz_del_nombre(nombre))):
        clases = _con_sus_bordes([(palabra, _clase(palabra, conocidas)) for palabra in re.findall(r"[A-Z]+", parte)])
        for tramo in _tramos(clases):
            if _es_una_persona(tramo, conocidas):
                return True
            # Si la palabra del papel que unía el tramo lo estropea, cada lado por su cuenta.
            pedazo: list[tuple[str, str]] = []
            for palabra, clase in [*tramo, ("", _DEL_PAPEL)]:
                if clase == _DEL_PAPEL:
                    if _es_una_persona(pedazo, conocidas):
                        return True
                    pedazo = []
                else:
                    pedazo.append((palabra, clase))
    return False


def es_nombre_simple(nombre: str | None, conocidas: Collection[str] = ()) -> bool:
    """Si el nombre del PDF no lleva nada que distinga al documento: ni cifras, ni una persona.

    Sin el orden «NN_» ni la extensión. «DIPLOMA», «CERTIFICADO», «CEREMONIA DE
    GRADO», «CEREMONIA DE GRADO - 18-11-1980» -- la fecha sola no distingue --,
    «ACTA-DE-EXAMEN-FINAL-DE-GRADO», «REPUBLICA-DE-COLOMBIA-DOCTOR-EN-MEDICINA-Y-CIRUGIA»,
    «ACTS NO», «SIN-FICHA-DE-ESTUDIANTE» son simples; «MARIA PEREZ - ENFERMERA»,
    «ACTA NO. 38 - DOCTOR EN ODONTOLOGIA - 20-05-1953» y «LISTA DE ALUMNOS -
    PAGINAS 3-4» no.

    ``conocidas`` son los nombres y apellidos que se saben de una persona -- la
    lista de nombres hispanos, el padrón, o la persona que leyó la habilidad --:
    con ellos, un apellido que también es del papel (PAZ, BOLIVAR) cuenta como
    de un nombre.
    """
    raiz = raiz_del_nombre(nombre or "")
    if not re.search(r"[A-Za-z0-9]", raiz):
        return True
    if lleva_cifras_que_distinguen(raiz):
        return False
    return not lleva_una_persona(raiz, conocidas)


# -- los parámetros que se añaden ------------------------------------------------------

#: Lo que una fila dice cuando no leyó el dato.
_SIN_DATO = frozenset({"", "N/A", "NA", "N A", "NO LEIDO", "NONE", "NULL", "-", "SIN DATO"})
#: De cuántas cifras es un documento de identidad: la cédula (6 a 10), la
#: tarjeta de identidad (10 u 11) o la libreta militar.
CIFRAS_DE_UNA_IDENTIFICACION = (6, 11)
_FECHA_CON_ANIO = re.compile(r"(?:1[89]|20)\d\d")


def _dato(valor: object) -> str | None:
    texto = " ".join(str(valor if valor is not None else "").split())
    return None if _plano(texto) in _SIN_DATO else texto


def _persona(valor: object) -> str | None:
    texto = _dato(valor)
    if texto is None or not es_nombre_de_persona(texto):
        return None
    return " ".join(_plano(texto).replace("Ñ", "N").split())


def _numero(valor: object) -> str | None:
    texto = _dato(valor)
    if texto is None or not re.search(r"\d", texto):
        return None
    if re.match(r"^(?:N[O°º]\s*\.|#|NUMERO\b)", _plano(texto)):
        return texto
    return f"{NUMERO} {texto}"


def _folios(valor: object) -> str | None:
    if isinstance(valor, (tuple, list)):
        desde, hasta = (_dato(v) for v in (*valor, None, None)[:2])
        if desde and hasta and desde != hasta and re.search(r"\d", desde + hasta):
            return f"{FOLIOS} {desde}-{hasta}"
        valor = desde or hasta
    texto = _dato(valor)
    if texto is None or not re.search(r"\d", texto):
        return None
    return f"{FOLIO} {texto}"


def _cedula(valor: object) -> str | None:
    cifras = re.sub(r"\D", "", _dato(valor) or "")
    menos, mas = CIFRAS_DE_UNA_IDENTIFICACION
    if not menos <= len(cifras) <= mas or len(set(cifras)) == 1:
        return None
    return cifras


def _fecha(valor: object) -> str | None:
    if isinstance(valor, date):
        return valor.strftime("%d-%m-%Y")
    texto = _dato(valor)
    if texto is None or not _FECHA_CON_ANIO.search(texto):
        return None
    # Ni «/» ni «:» van en el nombre de un archivo.
    return re.sub(r"\s*[/:]\s*", "-", texto)


def _lleva_fecha(nombre: str) -> bool:
    """Si el nombre ya dice una fecha: entera, de mes y año, o un año suelto."""
    plano = _plano(nombre)
    return any(fecha.search(plano) for fecha in _FECHAS) or bool(_ANIO.search(plano))


def paginas_del_pdf(desde: object, hasta: object = None) -> str | None:
    """«PAGINAS 3-4»: las páginas del PDF de origen, el último recurso, que siempre es verdad."""
    inicio = _dato(desde)
    fin = _dato(hasta) or inicio
    if not inicio or not inicio.isdigit() or not str(fin).isdigit() or int(inicio) < 1 or int(fin) < int(inicio):
        return None
    return f"{PAGINAS} {int(inicio)}-{int(fin)}"


#: El bloque de las páginas en un nombre: «… - PAGINAS 3-4».
_BLOQUE_DE_PAGINAS = re.compile(rf"\s*-\s*{PAGINAS}\s+\d+-\d+(?=\s*(?:-|$))|^{PAGINAS}\s+\d+-\d+\s*-\s*")


def sin_paginas(nombre: str) -> str:
    """El nombre sin el bloque «PAGINAS a-b»: las páginas del PDF no son un dato del papel.

    El operador, 2026-12-11 («corrige… nada de PAGINAS en el nombre»), sobre
    el esqueleto del 2026-12-10, que ya decía «nunca PAGINAS para desempatar».
    Lo que distingue a un PDF del libro es lo que dice su papel -- la persona,
    el número, la fecha, la asignatura --; si el papel no da nada, el nombre
    queda como es y el PDF va a Revisión con su motivo, y el «NN_» de delante
    lo hace único en la carpeta.
    """
    return _BLOQUE_DE_PAGINAS.sub("", str(nombre or "")).strip(" -")


def _ya_lo_dice(nombre: str, parametro: str) -> bool:
    """Si el nombre ya lleva el parámetro: la frase entera, las mismas cifras enteras o todas sus palabras.

    Las páginas y el número, como frase: «PAGINAS 12-12» no lo dice la fecha
    «12-12-1990» aunque lleve sus cifras (2026-11-28). La cédula y la fecha,
    como cifras enteras, con sus rayas.
    """
    plano, del_parametro = _plano(nombre), _plano(parametro)
    # Entera, sin pegarse a otras cifras: «PAGINAS 1-1» no está en «PAGINAS 1-12».
    if re.search(rf"(?<![\w-]){re.escape(del_parametro)}(?![\w-])", plano):
        return True
    if re.fullmatch(r"[\d\-/.]+", del_parametro):
        return False
    if re.search(r"\d", del_parametro):
        return False
    palabras = set(_palabras(del_parametro))
    return bool(palabras) and palabras <= set(_palabras(plano))

def con_identificador(
    nombre: str,
    *,
    persona: object = None,
    numero: object = None,
    cedula: object = None,
    fecha: object = None,
    paginas: tuple[object, object] | None = None,
    folios: object = None,
) -> str:
    """El nombre con lo que distingue al documento, si es simple; si no, el mismo nombre.

    En su orden: la persona leída a la perfección, el número, el folio, la
    cédula, la fecha y, si con eso todavía no hay persona, número, folio ni
    cédula, sus páginas en el PDF de origen. «CEREMONIA DE GRADO» con su fecha
    y sus páginas es «CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 3-4»; «DIPLOMA»
    con su folio, «DIPLOMA - FOLIO 336».

    Cada parámetro es lo que la habilidad ya leyó del papel para su fila: lo
    dudoso no se pasa (``None``), y lo que no tiene forma de lo que dice ser no
    entra -- una persona que no es un nombre, una cédula que no tiene sus
    cifras, una fecha sin año --. Lo que el nombre ya dice no se repite. Sin
    ningún dato, el nombre queda como estaba: quien llama lo dice.
    """
    conocidas = set(_palabras(str(persona or "")))
    if not es_nombre_simple(nombre, conocidas):
        return nombre
    partes = [str(nombre).strip()]
    distingue = False
    # La fecha, sólo si el nombre no lleva ya una: «PROMOCION 12-1994» no
    # gana nada con «01-12-1994», y ese día 01 lo completó la fila, no el papel.
    fecha_nueva = None if _lleva_fecha(nombre) else _fecha(fecha)
    for valor, distingue_solo in (
        (_persona(persona), True),
        (_numero(numero), True),
        (_folios(folios), True),
        (_cedula(cedula), True),
        (fecha_nueva, False),
    ):
        if valor and not _ya_lo_dice(" - ".join(partes), valor):
            partes.append(valor)
            distingue = distingue or distingue_solo
    de_paginas = paginas_del_pdf(*paginas) if paginas and not distingue else None
    if de_paginas and not _ya_lo_dice(" - ".join(partes), de_paginas):
        partes.append(de_paginas)
    return " - ".join(parte for parte in partes if parte)


#: Lo que ``con_identificador`` añade, como queda en el texto: las páginas, el
#: número, el folio, una cédula y una fecha.
_PARAMETRO = re.compile(
    rf"^(?:{PAGINAS}\s+\d+-\d+|N[O0]\.?\s*\S+|{FOLIO}S?\s+\S+|\d{{6,11}}"
    r"|\d{1,2}-\d{1,2}-\d{4}|\d{1,2}-\d{4}|\d{4})$",
    re.IGNORECASE,
)


def _cabeza_y_cola(texto: str) -> tuple[str, str]:
    """El texto partido en lo que dice el papel y la cola de parámetros que le añadió ``con_identificador``."""
    cabeza, cola = str(texto or "").strip(), ""
    while " - " in cabeza:
        resto, ultima = cabeza.rsplit(" - ", 1)
        if not _PARAMETRO.match(ultima.strip()):
            break
        cabeza, cola = resto, f" - {ultima}{cola}"
    return cabeza, cola


def sin_identificador(texto: str | None) -> str:
    """El texto sin los parámetros que le añadió ``con_identificador``: lo que dice el papel.

    «NOMINAS - MARTHA - PAGINAS 3-4» es «NOMINAS - MARTHA»; «NOMINA -
    03-07-1984 - PAGINAS 5-9», «NOMINA». Lo usa quien lee el asunto para saber
    de quién es la fila (``integridad_de_los_datos``).
    """
    return _cabeza_y_cola(str(texto or ""))[0]


#: Lo mínimo que se deja de lo que dice el papel al recortar un nombre largo.
LETRAS_MINIMAS_DE_LA_CABEZA = 8


def _sin_el_segundo_alumno(texto: str, cabe: int) -> str:
    """El nombre del acta colectiva sin su segundo alumno, si no cabe entero: antes que el título.

    «ACTA DE GRADO COLECTIVA - <PRIMERO> - <SEGUNDO> - DOCTOR EN MEDICINA Y
    CIRUGIA» no cabía en la ruta y el recorte se llevaba la cola del título:
    «… - DOCTOR EN MEDICINA» (UPD3859700, PDF 30, 96 y 100; 2026-12-07). El
    estándar es «como mucho dos alumnos» (el operador, 2026-12-03): con uno
    sigue siéndolo; con el título cortado, no.
    """
    from .acta_grado import es_un_titulo

    partes = texto.split(" - ")
    if (
        len(texto) <= cabe
        or len(partes) < 4
        or not _plano(partes[0]).startswith("ACTA DE GRADO COLECTIVA")
        or _PARAMETRO.match(partes[2].strip())
        or es_un_titulo(partes[2])
    ):
        return texto
    return " - ".join([partes[0], partes[1], *partes[3:]])


def recortado(texto: str, cabe: int) -> str:
    """El nombre en ``cabe`` letras, recortando lo de delante y nunca la cola que lo identifica.

    «SOLICITUD DE EXAMEN - PAGINAS 1-1» en una carpeta honda salía «SOLICITUD
    DE EXAMEN - PAGINAS»: el recorte se llevaba justo lo que lo distingue y el
    nombre volvía a ser simple (2026-11-28). Se recorta por una palabra entera
    lo de delante; si ni así cabe, el corte de siempre. El acta colectiva que
    no cabe deja antes a su segundo alumno que su título (2026-12-07).

    El acta de grado en su forma nueva -- «ACTA DE GRADO NO. 2 NOMBRE -
    TITULO», la colectiva con su primero pegado al tipo (2026-12-14) -- se
    recorta en la de siempre, con la persona en su bloque, y vuelve a su
    forma: el título sale antes que la persona y el número no se pierde.
    """
    if len(texto) <= cabe:
        return texto
    from .acta_grado import nombre_de_la_colectiva, nombre_interno_del_acta_de_grado

    if (posesion := _posesion_recortada(texto, cabe)) is not None:
        return posesion
    interno = nombre_interno_del_acta_de_grado(texto)
    if interno != texto:
        if _plano(texto).startswith("ACTA DE GRADO COLECTIVA"):
            # « - » en vez de « » entre el tipo y el primero: dos letras más.
            vuelto = nombre_de_la_colectiva(_recortado(interno, cabe + 2))
            if len(vuelto) <= cabe:
                return vuelto
        elif texto.endswith(interno) and len(prefijo := texto[: -len(interno)]) + LETRAS_MINIMAS_DE_LA_CABEZA < cabe:
            return prefijo + _recortado(interno, cabe - len(prefijo))
    return _recortado(texto, cabe)


def _posesion_recortada(texto: str, cabe: int) -> str | None:
    """La posesión que no cabe, con su cargo acortado por palabras enteras; ``None`` si no es una posesión o ni así cabe.

    El esqueleto «PERSONA - POSESION No. N - CARGO» (2026-12-10) no se parte:
    el recorte general tomaba «POSESION SIN NUMERO» por «lo de en medio que no
    es una persona» y lo quitaba primero, y en una carpeta honda dejaba a la
    persona sola. Así salieron 103 posesiones de la carpeta 13 de Medicina
    («025_PEDRO PEREZ - PRACTICANTE INTERNO DEL HOSPITAL SANTA CLARA»,
    «060_JUAN GOMEZ»; nombres inventados, auditoría del 2026-12-15).
    Lo que se acorta es la cola del cargo; la persona, lo que es el papel y lo
    que va detrás del cargo -- «ANULADA», la fecha de los nombres de antes --
    quedan enteros. Si no cabe ni una palabra del cargo, sale el cargo entero.
    """
    from .esqueleto_de_nombres import (
        es_nombre_de_posesion,
        es_pdf_de_posesion,
        nombre_interno_de_la_posesion,
    )

    if es_pdf_de_posesion(texto):
        # La forma de entrega, «POSESION PERSONA CARGO …[ ANULADA][ - fecha]»
        # (2026-12-15): se acorta igual, la cola del cargo, y nunca la persona.
        persona, _, cargo, *detras = nombre_interno_de_la_posesion(texto).split(" - ")
        anulada = " ANULADA" if detras and detras[0] == "ANULADA" else ""
        cola = anulada + "".join(f" - {p}" for p in detras if p != "ANULADA")
        cabeza = f"POSESION {persona}"
        palabras = cargo.split()
        while palabras and len(f"{cabeza} CARGO {' '.join(palabras)}{cola}") > cabe:
            palabras.pop()
        corto = sin_conector_al_final(" ".join(palabras)) if palabras else ""
        if corto:
            return f"{cabeza} CARGO {corto}{cola}"
        return f"{cabeza}{cola}" if len(f"{cabeza}{cola}") <= cabe else None
    if not es_nombre_de_posesion(texto):
        return None
    persona, que_es, cargo, *detras = texto.split(" - ")
    sitio = cabe - len(" - ".join([persona, que_es, "", *detras]))
    palabras = cargo.split()
    while palabras and len(" ".join(palabras)) > sitio:
        palabras.pop()
    corto = sin_conector_al_final(" ".join(palabras)) if palabras else ""
    if corto:
        return " - ".join([persona, que_es, corto, *detras])
    # Ni una palabra del cargo cabe: la persona y lo que es su papel, nunca la persona sola.
    sin_cargo = " - ".join([persona, que_es, *detras])
    return sin_cargo if len(sin_cargo) <= cabe else None


def _recortado(texto: str, cabe: int) -> str:
    if len(texto) <= cabe:
        return texto
    texto = _sin_el_segundo_alumno(texto, cabe)
    if len(texto) <= cabe:
        return texto
    cabeza, cola = _cabeza_y_cola(texto)
    sitio = cabe - len(cola)
    if cola and sitio >= LETRAS_MINIMAS_DE_LA_CABEZA and (entero := _sin_partir_a_nadie(cabeza, sitio)) is not None:
        return f"{sin_conector_al_final(entero)}{cola}"
    if not cola and (entero := _sin_partir_a_nadie(texto, cabe)) is not None:
        return sin_conector_al_final(entero)
    if not cola or sitio < LETRAS_MINIMAS_DE_LA_CABEZA:
        corte = texto[:cabe]
        return sin_conector_al_final((corte.rsplit(" ", 1)[0] if " " in corte else corte).rstrip(" .,;-–—"))
    corte = cabeza[:sitio]
    corte = (corte.rsplit(" ", 1)[0] if " " in corte[1:] else corte).rstrip(" .,;-–—")
    return f"{sin_conector_al_final(corte)}{cola}"


def _sin_partir_a_nadie(texto: str, cabe: int) -> str | None:
    """Lo que cabe del texto sin dejar a medias a una persona; ``None`` si el corte no cae en una.

    «… VARIOS ESTUDIANTES - EXAMEN PREPARATORIO - TOMAS LARA» en una
    carpeta honda salía «… - TOMAS»: el recorte partió al alumno (UPD3859683,
    2026-12-09). Antes que partirlo, fuera lo de en medio que no es una persona
    -- «EXAMEN PREPARATORIO», que el tipo ya dice --; si ni así cabe, la
    persona sale entera.
    """
    from .acta_grado import es_nombre_de_persona

    partes = texto.split(" - ")
    if len(partes) < 2 or len(partes[0]) > cabe:
        return None
    personas = [k for k in range(1, len(partes)) if es_nombre_de_persona(partes[k])]
    if not personas:
        return None
    primera = personas[0]
    # Lo que sale primero, en este orden: lo de en medio antes de la primera
    # persona -- «EXAMEN PREPARATORIO», que el tipo ya dice --, las demás
    # personas, lo que va detrás de ellas y, al final, la primera persona.
    # Cada parte sale entera: ninguna queda a medias.
    orden = [
        *(k for k in range(primera - 1, 0, -1)),
        *(k for k in reversed(personas[1:])),
        *(k for k in range(len(partes) - 1, primera, -1) if k not in personas),
        primera,
    ]
    quedan = list(range(len(partes)))
    for k in orden:
        if len(" - ".join(partes[i] for i in quedan)) <= cabe:
            break
        quedan.remove(k)
    return " - ".join(partes[i] for i in quedan)


def sin_conector_al_final(corte: str) -> str:
    """Lo recortado sin el conector en que quedó cortado: «SOLICITUD DE» es «SOLICITUD».

    También sin cola: «… - POSESION DEL CARGO DE JEFE DE TRABAJOS PRACTICOS
    DE» no es lógico; «… JEFE DE TRABAJOS PRACTICOS» sí. 131 PDF de la carpeta
    13 de Medicina acababan así, cortados para caber en la ruta (2026-12-09).
    """
    while (partes := corte.rsplit(" ", 1)) and len(partes) == 2 and _plano(partes[1]) in CONECTORES_DEL_TITULO:
        corte = partes[0].rstrip(" .,;-–—")
    return corte
