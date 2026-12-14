from __future__ import annotations

import re
from collections.abc import Collection

from .anchor import strip_accents
from .resolution_code import ResolutionCode
from .title import slugify

CODE_SLUG_LENGTH = 40
TITLE_SLUG_LENGTH = 60
SEPARATOR = "__"

#: Con qué se nombra un archivo generado: la palabra que dice qué es, un guion
#: bajo y el número. "RESOLUCION_00086.pdf".
#:
#: Lo pidió el operador y sustituye al nombre largo que se usaba antes --
#: "00086__por-medio-de-la-cual-se-anula-un-diploma-y-se-autoriza-la.pdf" --
#: donde el número quedaba enterrado bajo un resumen del asunto. El asunto no se
#: pierde: sigue en la columna que le corresponde del inventario, que es donde
#: se busca por texto. El nombre del archivo sirve para otra cosa, que es
#: encontrar la resolución 00086 entre trescientas de un vistazo.
PREFIX_SEPARATOR = "_"
RESOLUTION_PREFIX = "RESOLUCION"


def orden_con_su_ancho(orden: int, total: int) -> str:
    """El orden del PDF en su carpeta con las cifras del más alto: «05» de 80, «005» de 430 (2026-12-14).

    El operador, ante los 430 PDF de un libro de posesiones: «09_», «100_»,
    «10_» se ordenaban así fuera del Explorador. Con el mismo ancho para todos
    -- dos cifras como siempre, tres desde el 100 -- se ordenan solos.
    """
    return f"{orden:0{max(2, len(str(max(total, orden))))}d}"


def es_del_orden(nombre: str, orden: int) -> bool:
    """Si el archivo empieza por ese orden, con el ancho que sea: «05_…» y «005_…» son el 5."""
    return re.match(rf"0*{orden}{re.escape(PREFIX_SEPARATOR)}", nombre) is not None

#: Y la palabra para lo que se cortó de una caja revuelta y nadie reconoció. La
#: clasificación corre después del corte y contesta a la mayoría, pero no a
#: todas: un tercio de la caja medida no lleva rótulo legible. Para ésas,
#: "DOCUMENTO" es lo más que se puede afirmar sin mentir en el nombre de un
#: archivo. Llamarlo "FACTURA" porque la palabra salía en el cuerpo sería
#: escribir en el disco algo que nadie ha comprobado.
DOCUMENT_PREFIX = "DOCUMENTO"

#: Shortest a title fragment may be squeezed to before it is dropped entirely.
#: Below this it has stopped being a title and is just noise in the name.
MIN_TITLE_SLUG = 12

#: Y lo mínimo que puede quedar del tipo documental antes de que no diga nada.
#: "NOTIFICACION-POR" todavía identifica el papel; "NOT" no.
MIN_KIND_FRAGMENT = 8


#: Lo que Windows acepta como ruta completa. MAX_PATH son 260 contando el cero
#: final, así que lo utilizable son 259; se dejan cuatro de margen porque una
#: ruta de 259 exactos ya falló al guardar en una carpeta de trabajo profunda.
#:
#: Pasarse no da un archivo con el nombre recortado: da una excepción al
#: guardar, y con ella se pierde el trabajo entero de leer el documento.
WINDOWS_PATH_LIMIT = 255

#: Lo mínimo que puede quedar del nombre del documento antes de que deje de
#: identificarlo. Por debajo de esto es preferible un nombre genérico.
MIN_DOCUMENT_STEM = 8

#: Lo más largo que se deja ser a la carpeta de un documento. El nombre del
#: origen lo pone quien escanea y a veces trae la caja, el radicado y la fecha;
#: con la ruta de trabajo y el nombre del archivo detrás, eso se come el límite
#: de Windows y la entrega no se escribe.
MAX_FOLDER_NAME = 60


def _plano_del_tipo(tipo: str) -> str:
    """El tipo para compararlo: sin tildes, en mayúsculas y con un espacio entre palabras."""
    return re.sub(r"[^A-Z0-9]+", " ", strip_accents(tipo).upper()).strip()


def _sin_extension(nombre: str) -> str:
    """El nombre sin su extensión, si la tiene.

    Sólo un punto seguido de unas pocas letras al final es una extensión: «15.
    ODONTOLOGIA 3284 - 3290» no tiene ninguna, y cortarla por el punto dejaba
    el Excel de esa carpeta en «ACTAS 15__inventario.xlsx».
    """
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", nombre)


def code_fragment(code: ResolutionCode) -> str:
    return slugify(code.value, max_length=CODE_SLUG_LENGTH) or "sin-codigo"


def kind_fragment(kind: str) -> str:
    """El tipo documental tal como se escribe en un nombre de archivo.

    En mayúsculas y con guiones -- "NOTIFICACION-POR-AVISO" -- porque así se lee
    de un vistazo en una carpeta de doscientos archivos y así ordena junto a los
    de su clase. Se conservan las letras y los dígitos y nada más: los nombres
    del catálogo llevan barras ("CAMBIO Y/O ACTUALIZACION...") y Windows no
    admite una barra en un nombre de archivo.
    """
    limpio = re.sub(r"[^A-Z0-9]+", "-", strip_accents(kind).upper())
    return limpio.strip("-") or DOCUMENT_PREFIX


def literal_fragment(kind: str) -> str:
    """El texto tal cual en un nombre de archivo: «MARTHA LUCIA HERRERA - ENFERMERA».

    Es el del acta de grado, que se llama igual que su asunto en el FUID
    (2026-11-05). Sólo se le quita lo que Windows no admite -- ``\\ / : * ? "
    < > |`` -- y los espacios y puntos de los extremos, que Windows tampoco
    deja al final de un nombre.
    """
    limpio = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", kind)
    limpio = re.sub(r"\s+", " ", limpio).strip(" .")
    return limpio or DOCUMENT_PREFIX


def document_folder(document: str, fallback: str = "documento") -> str:
    """La carpeta donde van los PDF que salieron de un documento.

    Se llama como el documento de origen, sin la extensión: los archivos de una
    caja se entregan juntos y bajo su nombre, no sueltos bajo el identificador
    del trabajo, que no le dice nada a quien abre la carpeta.

    Se le quita a Windows lo que no admite en un nombre de carpeta -- ``\\ / :
    * ? " < > |`` -- y se recorta, porque el nombre del origen viene de un
    escáner y puede traer cualquier cosa. Un nombre imposible aquí no es un
    archivo mal nombrado: es toda la entrega que no se llega a escribir.
    """
    stem = _sin_extension(document)
    limpio = re.sub(r'[\\/:*?"<>|]+', " ", stem)
    limpio = re.sub(r"\s+", " ", limpio).strip(" .")
    if not limpio:
        return fallback
    return limpio[:MAX_FOLDER_NAME].strip(" .") or fallback


def sheet_filename(
    document: str,
    suffix: str,
    directory_length: int = 0,
    fallback: str = "inventario",
) -> str:
    """Nombra una planilla por el documento que describe, sin pasarse de largo.

    El nombre que puso el operador puede ser larguísimo -- "6.3858084 REGISTRO
    DE DIPLOMAS N°08 2012-2013 (30 paginas)" -- y la carpeta de salida lleva un
    identificador de 32 caracteres. Sumados a una ruta de trabajo profunda, el
    guardado falla con "No such file or directory", que es lo último que uno
    mira cuando el problema es el largo.

    Así que el sufijo no se toca nunca -- es lo que hace reconocible el archivo
    y lo que lo encuentra el endpoint de descarga -- y lo que se recorta es el
    nombre del documento, hasta desaparecer si hace falta.
    """
    # Sólo el nombre del PDF, sin la carpeta de la que vino. Un documento de
    # una corrida con subcarpetas se llama «00C003269\1. 3858079 ...», y con
    # la barra dentro la planilla se guardaba en una subcarpeta que no existe:
    # once libros de diplomas se entregaron sin FUID y sin planilla.
    stem = _sin_extension(re.split(r"[\\/]", document)[-1]).strip() or fallback

    room = WINDOWS_PATH_LIMIT - directory_length - len(suffix) - 1
    if room < MIN_DOCUMENT_STEM:
        return f"{fallback}{suffix}"
    if len(stem) > room:
        stem = stem[:room].rstrip(" .-_")
    return f"{stem or fallback}{suffix}"


def output_filename(
    code: ResolutionCode,
    title: str | None,
    extension: str = ".pdf",
    budget: int | None = None,
    prefix: str | None = RESOLUTION_PREFIX,
    kind: str | None = None,
    con_titulo: bool = False,
    mayusculas: bool = False,
    sin_radicado: bool = False,
    radicado_en: Collection[str] = (),
    literal: bool = False,
    con_su_re: bool = False,
) -> str:
    """Nombrar un archivo generado por lo que es y por su número.

    Una sola función decide esto para que el archivo en disco y la fila del
    inventario no puedan discrepar nunca sobre cómo se llama algo. Hay tres
    formas, una por cada clase de unidad, y cada ruta elige la suya:

        RESOLUCION_00086.pdf
        01_DERECHO-DE-PETICION.pdf
        1128047041_JUAN-PEREZ-GOMEZ_DOCUMENTO-DE-IDENTIDAD.pdf

    **Con ``prefix``** manda la palabra y el número, y el tipo documental no
    entra. Es el nombre de una resolución: corto, ordenable y buscable, que es
    para lo que sirve el nombre de un archivo. El asunto vive en su columna del
    inventario, donde sí se puede buscar por texto.

    **Sin ``prefix``** el código va delante y detrás lo que se sepa de la
    unidad. ``con_titulo`` decide si entre los dos va el título, y la diferencia
    no es de gusto: en un libro de folios el título es **de quién** es el
    registro -- "JUAN PEREZ GOMEZ" -- y en una caja revuelta es de dónde salió
    -- "páginas 1-8" --, que ya está en el inventario y en el nombre sólo
    estorba.

    ``budget`` limita el nombre entero. Windows rechaza una ruta de más de 260
    caracteres, y un rechazo al guardar cuesta el documento completo; por eso se
    aprieta primero el título, luego el tipo, y el código no se toca nunca: un
    archivo nombrado sólo con su número se encuentra igual, uno que no llegó a
    escribirse no.

    ``sin_radicado`` es la caja de correspondencia (lo dictó el operador el
    2026-10-21: «quita el RE del título, que vaya número-título»): sólo el
    número y el tipo -- ``01_DERECHO-DE-PETICION.pdf`` --, aunque el código
    del trámite traiga su RE, que sigue en el informe y agrupando.

    ``radicado_en`` son los tipos que, aun así, llevan su RE detrás del tipo
    -- ``01_RECLAMO-RE2310202405234.pdf`` -- (lo dictó el operador el
    2026-11-04 para el reclamo y la constancia de su contenido). Sólo un RE
    entero, «RE» y trece cifras; al apretar el nombre, el RE tampoco se toca:
    se recorta el tipo.

    ``literal`` deja el tipo con sus espacios en vez de en guiones --
    ``01_MARTHA LUCIA HERRERA - ENFERMERA.pdf`` --: el acta de grado se llama
    igual que su asunto en el FUID (lo pidió el operador el 2026-11-05).
    """
    fragment = code_fragment(code)
    radicado = ""
    if sin_radicado and kind is not None and (
        partido := re.match(r"^(\d+)-(?:RE|P)\d", fragment, re.IGNORECASE)
    ):
        if (con_su_re or _plano_del_tipo(kind) in {_plano_del_tipo(tipo) for tipo in radicado_en}) and (
            con_re := re.match(r"^\d+-(RE\d{13})(?![0-9])", fragment, re.IGNORECASE)
        ):
            radicado = con_re.group(1).upper()
        fragment = partido.group(1)

    if prefix:
        return f"{prefix}{PREFIX_SEPARATOR}{fragment}{extension}"

    if kind is not None:
        # El código delante y el tipo detrás, con quién en medio si se sabe. En
        # ese orden y no al revés porque la carpeta se lista por nombre, y lo
        # que hace falta al revisar es recorrerla en el orden en que venían las
        # hojas.
        etiqueta = literal_fragment(kind) if literal else kind_fragment(kind)
        quien = slugify(title or "", max_length=TITLE_SLUG_LENGTH) if con_titulo else ""
        # Cuando el código ya es el nombre -- un diploma sin cédula se archiva
        # por el graduado --, el título no lo repite: salía
        # «MARTHA-MARIA-SOLANO-VARGAS_MARTHA-MARIA-SOLANO-VARGAS-DOCTOR-EN-...».
        if quien and quien.lower().startswith(fragment.lower()):
            quien = quien[len(fragment) :].strip("-_")
        if budget is not None:
            room = budget - len(fragment) - len(PREFIX_SEPARATOR) - len(extension)
            room -= len(radicado) + 1 if radicado else 0
            if room < MIN_KIND_FRAGMENT:
                # No cabe ni recortado. El número sí, y un archivo nombrado
                # sólo con su número se encuentra; uno que no se llegó a
                # escribir no. Con su RE, si lo lleva.
                if radicado:
                    return f"{fragment}{PREFIX_SEPARATOR}{radicado}{extension}"
                return f"{fragment}{extension}"
            # Se aprieta el nombre de la persona antes que el tipo: aquél es
            # largo y el archivo se busca por el otro.
            sobra = room - len(etiqueta) - len(PREFIX_SEPARATOR)
            if quien and sobra < MIN_TITLE_SLUG:
                quien = ""
            elif quien and len(quien) > sobra:
                quien = slugify(quien, max_length=sobra)
            if len(etiqueta) > room and literal:
                # El nombre tal cual de la Universidad, recortado por delante:
                # la cola que lo identifica -- «PAGINAS 5-9» -- nunca (2026-11-28).
                from .nombre_con_identificador import recortado

                etiqueta = recortado(etiqueta, room)
            if len(etiqueta) > room:
                etiqueta = etiqueta[:room].rstrip(" .-")
        piezas = [fragment, *([quien] if quien else []), f"{etiqueta}-{radicado}" if radicado else etiqueta]
        if mayusculas:
            piezas = [pieza.upper() for pieza in piezas]
        return PREFIX_SEPARATOR.join(piezas) + extension

    title_slug = slugify(title or "", max_length=TITLE_SLUG_LENGTH)

    if budget is not None:
        room = budget - len(fragment) - len(SEPARATOR) - len(extension)
        if room < MIN_TITLE_SLUG:
            title_slug = ""
        elif len(title_slug) > room:
            title_slug = slugify(title_slug, max_length=room)

    nombre = f"{fragment}{SEPARATOR}{title_slug}" if title_slug else fragment
    # Todo nombre de PDF en mayúsculas, también el que no lleva tipo: la
    # matrícula sin tipo del catálogo salía «codigo__nombre-carrera» en
    # minúsculas aunque se pidieran (el estándar de nombres, 2026-12-07).
    return f"{nombre.upper() if mayusculas else nombre}{extension}"
