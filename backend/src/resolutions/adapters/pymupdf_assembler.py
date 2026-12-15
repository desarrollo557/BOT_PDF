from __future__ import annotations

import contextlib
import errno
import logging
import os
import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from pathlib import Path

import pymupdf

from ..application.control import NullRunControl, RunControl
from ..application.ports import AssemblyResult
from ..application.progress import (
    NullProgressReporter,
    ProgressEvent,
    ProgressReporter,
    Stage,
)
from ..domain.grouping import GroupingResult, PageGroup
from ..domain.naming import (
    MIN_DOCUMENT_STEM,
    PREFIX_SEPARATOR,
    RESOLUTION_PREFIX,
    literal_fragment,
    output_filename,
)
from .mupdf_messages import drenar, explicar

logger = logging.getLogger(__name__)

#: Cómo dice MuPDF que el sistema de archivos rechazó algo (``code=2``): no
#: pudo abrir, escribir o borrar el archivo de salida. Es del destino, no del
#: papel. Con ``getattr`` porque las versiones viejas no exponen la clase.
_DEL_SISTEMA = getattr(getattr(pymupdf, "mupdf", None), "FzErrorSystem", None)


def fallo_del_disco(error: BaseException, target: Path) -> OSError | None:
    """El fallo como ``OSError`` si lo rechazó el destino, o ``None`` si es del papel.

    Una página con los objetos rotos se contiene y va a revisión. Un disco
    lleno o una carpeta sin permiso, no: no hay página culpable, y contenerlo
    daba por escrito un documento que no estaba en ninguna parte (2026-10-27).
    El ``OSError`` lleva su ``errno`` para que ``explicar_fallo`` lo cuente en
    palabras -- «el disco se quedó sin espacio», «no hay permiso» --.
    """
    if isinstance(error, OSError):
        return error
    texto = str(error)
    if not ((_DEL_SISTEMA is not None and isinstance(error, _DEL_SISTEMA)) or texto.startswith("code=2:")):
        return None
    bajo = texto.lower()
    if "no space" in bajo:
        codigo = errno.ENOSPC
    elif "permission denied" in bajo:
        codigo = errno.EACCES
    elif "no such file" in bajo:
        codigo = errno.ENOENT
    else:
        codigo = errno.EIO
    return OSError(codigo, os.strerror(codigo), str(target))

QUARANTINE_FILE = "_quarantine.pdf"

#: Scratch copy of a damaged source, renumbered so its objects can be grafted.
#: Deleted once the outputs are written.
REPAIRED_FILE = "_repaired.pdf"

#: Windows refuses to open a path longer than this, and the refusal arrives at
#: save time -- after every page has been read, grouped and copied. A resolution
#: lost to a long title is a resolution lost for no reason at all.
MAX_PATH = 260

#: Slack for the numbering a destination folder may add on collision, e.g.
#: " (2)" in a delivery folder that already holds the same number.
PATH_MARGIN = 10

#: Una referencia indirecta tal como aparece en la fuente de un objeto PDF:
#: ``70353 0 R``. El número que importa es el primero, el del objeto citado.
_REFERENCIA = re.compile(r"(?<![\d.])(\d+)\s+\d+\s+R(?![A-Za-z0-9])")


def objeto_que_no_resuelve(document: pymupdf.Document) -> int | None:
    """El primer objeto que el PDF cita y su tabla de referencias no contiene.

    Ésta es la avería que perdía resoluciones enteras y que no se ve al abrir el
    archivo. Un escaneo puede traer una tabla que se lee sin una queja y que,
    dentro, remite a un objeto inexistente -- en el material de la Universidad,
    un perfil de color ICC que el escáner nunca llegó a escribir. MuPDF no marca
    nada al abrirlo, porque hasta que alguien no pide ese objeto no hay nada que
    falle, y el fallo llega a media escritura, cuando el documento ya se leyó,
    se agrupó y se cuadró entero.

    Buscarlo es barato porque no hay que tocar el contenido: ``xref_object``
    devuelve el diccionario del objeto, no sus flujos, así que esto es un
    recorrido por los metadatos. Sobre un libro de 323 páginas y 68.309 objetos
    -- 192 MB en disco -- la pasada completa tarda menos de un segundo, frente a
    los minutos que cuesta reescribir el archivo. Sale a cuenta pagarla siempre
    con tal de saber, antes de escribir el primer archivo, si el origen aguanta.

    Devuelve el número del objeto que no se resuelve, o ``None`` si la tabla
    cierra.
    """
    total = document.xref_length()
    for xref in range(1, total):
        try:
            fuente = document.xref_object(xref, compressed=True)
        except Exception:  # noqa: BLE001 - un objeto ilegible ya es la avería
            logger.debug("el objeto %s no se deja leer", xref, exc_info=True)
            return xref
        for match in _REFERENCIA.finditer(fuente):
            citado = int(match.group(1))
            if citado >= total:
                return citado
    return None


def name_budget(destination: Path) -> int:
    """How many characters a file name may use inside ``destination``."""
    try:
        room = MAX_PATH - len(str(destination.resolve())) - 1 - PATH_MARGIN
    except OSError:
        room = MAX_PATH - len(str(destination)) - 1 - PATH_MARGIN
    # Never below what a bare code plus extension needs; a directory that deep
    # is a problem the operator has to solve, not one to silently mangle names
    # over.
    return max(room, 24)


#: Lo más largo que se deja ser al asunto en el nombre de un PDF. El asunto de
#: una resolución es lo que ordena su RESUELVE y llega a 200 caracteres; la
#: entrega espejo lo copia después bajo una ruta más honda que la de trabajo
#: («…\RESOLUCIONES DECANATURA 1995-2002\UPD3860101\07-115 TOMO 1\»), y
#: Windows no deja pasar de 260 la ruta entera (2026-11-27).
MAX_ASUNTO_EN_EL_NOMBRE = 120


def nombre_por_su_asunto(indice: int, asunto: str, budget: int, extension: str = ".pdf") -> str:
    """«01_RESOLUCION 007-1998 - FIJAR LA FECHA….pdf»: el orden y el asunto de su fila, con espacios.

    El estándar único de la Universidad (2026-11-27): el nombre del PDF es el
    asunto de su fila del FUID, en mayúsculas y con el orden delante. Sin lo
    que Windows no admite (``literal_fragment``) y recortado por una palabra
    entera para caber en la ruta.
    """
    prefijo = f"{indice:02d}{PREFIX_SEPARATOR}"
    cabe = max(MIN_DOCUMENT_STEM, min(MAX_ASUNTO_EN_EL_NOMBRE, budget - len(prefijo) - len(extension)))
    from ..domain.nombre_con_identificador import recortado

    # Recortado por delante: la cola que lo identifica -- «PAGINAS 1-1» -- no
    # se pierde nunca (2026-11-28).
    texto = recortado(literal_fragment(asunto.upper()), cabe)
    return f"{prefijo}{texto}{extension}"


def sin_nombre_simple(nombre: str, paginas: list[int], documento: str | None = None) -> str:
    """El nombre tal cual, o con sus páginas si es simple: la última red antes de escribir el PDF.

    Quien parte el documento ya nombra con lo que lo distingue
    (``con_identificador``); si algo se le escapa -- «CEREMONIA DE GRADO»,
    «RESOLUCION» sin número --, aquí lleva sus páginas, que siempre son
    verdad, y queda dicho en el registro (el operador, 2026-11-28: «no quiero
    que exista un documento guardado con un nombre simple»). Son las mismas
    páginas que su fila del FUID añade en ``fuid_de_la_entrega``: el PDF y la
    fila dicen lo mismo.
    """
    from ..domain.estandar_de_nombres import lo_distingue_su_papel
    from ..domain.nombre_con_identificador import es_nombre_simple

    # La posesión con su fecha no es simple: la distingue su papel (2026-12-07).
    # Desde el 2026-12-11 ya no lleva sus páginas (el operador: «nada de
    # PAGINAS en el nombre»): el nombre simple queda como es y se dice; el
    # agente del estándar lo lleva a Revisión con su motivo.
    if paginas and es_nombre_simple(nombre) and not lo_distingue_su_papel(nombre):
        logger.warning("%s: el PDF se llama «%s», un nombre simple: revíselo", documento or "documento", nombre)
    return nombre


def presupuesto_en(carpeta: str) -> int:
    """Cuántos caracteres puede usar un nombre de archivo en ``carpeta``, escrita como la ve el operador.

    Sin resolverla: puede ser la ruta de Windows del operador vista desde el
    servicio en Docker («C:\\Users\\…\\PROCESADOS\\…»), y lo que cuenta es su
    largo allí. Nunca menos de lo que pide un número con su extensión.
    """
    return max(MAX_PATH - len(carpeta.rstrip("\\/")) - 1 - PATH_MARGIN, 24)


def _sin_repetir(asunto: str, paginas: list[int], usados: set[str], documento: str | None = None) -> str:
    """El asunto, o con sus páginas si otro PDF de la entrega ya se llama así.

    «05_RESOLUCION 005-1925» y «74_RESOLUCION 005-1925» en el mismo legajo
    (UPD3859705): el orden delante no los distingue al buscarlos, y el estándar
    pide un identificador único (el estándar de nombres, 2026-12-07). Las
    páginas, que nunca se repiten y siempre son verdad; y se dice.
    """
    if " ".join(asunto.upper().split()) in usados:
        # Sin sus páginas desde el 2026-12-11 (el operador: «nada de PAGINAS en
        # el nombre»): el «NN_» de delante los separa en la carpeta, y se dice.
        logger.warning("%s: «%s» ya lo lleva otro PDF de la entrega: revíselo", documento or "documento", asunto)
    return asunto


def _sin_chocar_al_recortar(
    nombre: str,
    indice: int,
    asunto: str,
    paginas: list[int],
    budget: int,
    recortados: set[str],
    documento: str | None = None,
) -> str:
    """El nombre, o con sus páginas si el recorte para caber en la ruta lo dejó igual al de otro PDF.

    ``_sin_repetir`` compara los asuntos enteros, y dos posesiones de la misma
    persona eran distintas por su cátedra; el recorte se llevó justo eso y
    quedaron «141_… DE LA CATEDRA» y «212_… DE LA CATEDRA» (UPD3859675,
    2026-12-09). Sus páginas, que la cola del recorte nunca pierde
    (``recortado``): el último recurso, que siempre es verdad; y se dice.
    """
    prefijo = f"{indice:02d}{PREFIX_SEPARATOR}"
    raiz = " ".join(nombre.removeprefix(prefijo).rsplit(".", 1)[0].upper().split())
    if raiz in recortados and paginas:
        # Sin sus páginas desde el 2026-12-11 (el operador: «nada de PAGINAS en
        # el nombre»): el «NN_» de delante los separa en la carpeta, y se dice.
        logger.warning(
            "%s: recortado para caber en la ruta, «%s» se llama como otro PDF de la entrega: revíselo",
            documento or "documento",
            nombre,
        )
    recortados.add(raiz)
    return nombre


def _raiz_del_archivo(nombre: str) -> str:
    """El nombre sin su «NN_» ni su extensión, en mayúsculas y con los espacios de uno en uno."""
    sin_orden = re.sub(r"^\d+" + re.escape(PREFIX_SEPARATOR), "", nombre)
    return " ".join(sin_orden.rsplit(".", 1)[0].upper().split())


def _sin_chocar_el_literal(
    nombre: str,
    kind: str,
    paginas: list[int],
    recortados: set[str],
    nombrar: Callable[[str], str],
    documento: str | None = None,
) -> str:
    """El nombre literal, o con sus páginas si el recorte lo dejó igual al de otro PDF del libro."""
    raiz = _raiz_del_archivo(nombre)
    if raiz in recortados and paginas:
        # Sin sus páginas desde el 2026-12-11 (el operador: «nada de PAGINAS en
        # el nombre»): el «NN_» de delante los separa en la carpeta, y se dice.
        logger.warning(
            "%s: recortado para caber en la ruta, «%s» se llama como otro PDF de la entrega: revíselo",
            documento or "documento",
            nombre,
        )
    recortados.add(raiz)
    return nombre


def _sin_pisar(nombre: str, pagina: int, usados: set[str]) -> str:
    """El nombre, o uno con su página delante de la extensión si ya se usó.

    Con la página y no con un «(2)»: dice de dónde salió el archivo, que es lo
    que hace falta para encontrarlo en el libro.
    """
    if nombre.lower() not in usados:
        return nombre
    raiz, punto, extension = nombre.rpartition(".")
    if not punto:
        raiz, extension = nombre, ""
    candidato = f"{raiz}-P{pagina}{punto}{extension}"
    vuelta = 2
    while candidato.lower() in usados:
        candidato = f"{raiz}-P{pagina}-{vuelta}{punto}{extension}"
        vuelta += 1
    return candidato


def _enderezar(output: pymupdf.Document, page_numbers: list[int], giros: Mapping[int, int] | None) -> None:
    """Cada página copiada que se escaneó girada, con el giro que la muestra derecha.

    ``page_numbers`` son las páginas del origen en el orden en que entraron a
    ``output``. El giro de MuPDF al rasterizar (``prerotate``) y el de la página
    (``/Rotate``) van los dos en el sentido del reloj: la página se ve como la
    leyó el bot.
    """
    if not giros:
        return
    for posicion, numero in enumerate(page_numbers):
        if giro := giros.get(numero):
            pagina = output[posicion]
            pagina.set_rotation((pagina.rotation + giro) % 360)


def _runs(page_numbers: list[int]) -> Iterator[tuple[int, int]]:
    """Collapse page numbers into consecutive ranges.

    Copying a 40-page block as one range instead of 40 single-page inserts is
    roughly an order of magnitude fewer object rewrites in the output PDF.
    """
    if not page_numbers:
        return
    start = previous = page_numbers[0]
    for number in page_numbers[1:]:
        if number == previous + 1:
            previous = number
            continue
        yield start, previous
        start = previous = number
    yield start, previous


class _Origen:
    """El PDF de origen, con una reparación en la recámara.

    Copiar páginas de un PDF a otro es injertar objetos, y para eso los números
    que el árbol de páginas cita tienen que estar en la tabla de referencias
    cruzadas del origen. Cuando no lo están, MuPDF aborta el injerto con
    ``source object number out of range`` y la página se pierde.

    Hay dos formas de llegar a esa situación y sólo una se ve al abrir el
    archivo. Si MuPDF tuvo que reconstruir la tabla, lo dice (``is_repaired``) y
    se sabe de antemano. Pero un escaneo puede traer una tabla que se lee
    perfectamente y que, dentro, remite a objetos que no existen: MuPDF no marca
    nada, porque hasta que alguien no pide ese objeto no hay nada que falle. El
    daño aparece a media escritura, cuando ya se leyó, se agrupó y se cuadró el
    documento entero.

    Por eso la reparación se decide antes de escribir nada. Reescribir el origen
    -- guardarlo con la tabla renumerada y volver a abrirlo -- deja los números
    consistentes y el injerto vuelve a funcionar; cuesta una pasada sobre el
    archivo y se paga una sola vez por documento, no una por resolución.
    :meth:`preparar` mira las dos formas del daño: la que MuPDF ya marcó al
    abrir y la que sólo se ve recorriendo la tabla. Queda además el intento
    perezoso, por si algo se le escapa a las dos: la primera vez que una
    escritura falle.
    """

    def __init__(self, source: Path, destination: Path, nombre: str | None = None) -> None:
        self._source = source
        self._destination = destination
        #: Cómo se le nombra en los avisos. Las subidas llegan con un nombre
        #: generado y decir "6ea93142663d.pdf viene dañado" no identifica nada.
        self._nombre = nombre or source.name
        self._scratch: Path | None = None
        self._intentado = False
        self._document = pymupdf.open(source)

    @property
    def document(self) -> pymupdf.Document:
        return self._document

    @property
    def name(self) -> str:
        return self._nombre

    def preparar(self, avisar: Callable[[str], None] | None = None) -> None:
        """Dejar el origen en condiciones antes de escribir la primera salida.

        Repararlo aquí, y no cuando falle una escritura, es lo que evita dar por
        buena media entrega sacada de un documento del que MuPDF no puede
        copiarlo todo, y lo que le ahorra al operador un aviso de fallo por una
        avería que el sistema sabe arreglar. Revisar la tabla cuesta menos de un
        segundo incluso en un libro de 192 MB; repararla cuesta minutos, así que
        sólo se repara cuando la revisión encuentra algo.
        """
        if self._document.is_repaired:
            # MuPDF ya reconstruyó la tabla al abrirlo, así que los números que
            # cita el árbol de páginas no son los de la tabla que hay en
            # memoria. Aquí no hay nada más que mirar.
            logger.info(
                "%s trae la tabla de referencias cruzadas reconstruida por MuPDF",
                self._nombre,
            )
            self.normalizar(avisar)
            return

        if avisar is not None:
            avisar("revisando la tabla de objetos del documento")
        colgante = objeto_que_no_resuelve(self._document)
        if colgante is None:
            return
        logger.info(
            "%s cita el objeto %s, que no figura en su tabla de referencias cruzadas",
            self._nombre,
            colgante,
        )
        self.normalizar(avisar)

    def normalizar(self, avisar: Callable[[str], None] | None = None) -> bool:
        """Reescribir el origen para que sus objetos puedan injertarse.

        Devuelve si el documento cambió, que es lo que decide si vale la pena
        reintentar. Un segundo intento no repara más que el primero, así que
        sólo se prueba una vez por documento: insistir convertiría cada
        resolución de un archivo irrecuperable en otra pasada completa sobre el
        archivo.

        Se guarda con ``garbage=1`` y nada más. Lo que hay que arreglar es la
        tabla de referencias, y para eso basta con renumerar los objetos y
        volver a escribirla. ``clean`` reanaliza todos los flujos de contenido y
        ``deflate`` los recomprime uno a uno: en un escaneo, cuyo contenido ya
        son imágenes comprimidas, las dos cosas recorren el archivo entero para
        no arreglar nada.

        La diferencia no es de matiz. Sobre el libro de la Universidad que
        levantó la avería -- ``RESOLUCIONES 00960-00979.pdf``, 323 páginas y
        192 MB -- guardar con ``garbage=4, clean=True, deflate=True`` costó
        347,57 s y guardar con ``garbage=1`` costó 0,65 s; las dos copias
        admiten después el injerto de las 323 páginas y pesan lo mismo. Los
        casi seis minutos de la primera son exactamente el hueco que el
        registro del servicio mostraba entre la última resolución escrita antes
        de la reparación y la siguiente.
        """
        if self._intentado:
            return False
        self._intentado = True
        # Informativo y no advertencia: esto no es un problema del trabajo, es
        # un defecto del archivo de origen que el sistema arregla antes de
        # escribir nada, y en menos de un segundo. Lo que merece una advertencia
        # es lo que se pierde, y aquí no se pierde nada. Dicho a gritos, además,
        # tapaba en la consola los avisos que sí piden algo de alguien.
        logger.info(
            "%s trae la tabla de objetos dañada; se reescribe una copia "
            "normalizada antes de escribir las resoluciones",
            self._nombre,
        )
        if avisar is not None:
            # Reescribir un libro de cientos de megas tarda, y hasta ahora
            # transcurría sin que la pantalla dijera nada: la barra se quedaba
            # quieta y el trabajo parecía colgado.
            avisar("reparando la tabla de objetos del documento de origen")
        scratch = self._destination / REPAIRED_FILE
        try:
            self._document.save(scratch, garbage=1)
        except Exception as error:  # noqa: BLE001 - el original todavía sirve
            logger.warning(
                "no se pudo normalizar %s (%s); se sigue con el original",
                self._nombre,
                explicar(error),
            )
            scratch.unlink(missing_ok=True)
            return False
        self._document.close()
        self._document = pymupdf.open(scratch)
        self._scratch = scratch
        return True

    def close(self) -> None:
        self._document.close()
        if self._scratch is not None:
            # Es un archivo de trabajo, y quien abra la carpeta de salida tiene
            # que ver resoluciones, no una copia del documento que subió.
            self._scratch.unlink(missing_ok=True)


class PyMuPDFAssembler:
    """Writes one PDF per resolution, plus a file holding whatever was quarantined.

    Damage is expected, not exceptional. Scanners, mail gateways and decades-old
    archives all produce PDFs whose object tables do not survive a strict read,
    and a document that arrives at this stage has already been read, grouped and
    balanced -- losing it here would throw away all of that work.

    Por eso lo primero es mirar el origen: si su tabla de objetos no cierra, se
    repara antes de escribir la primera resolución, de modo que la entrega
    entera salga de un documento consistente. A partir de ahí el escritor
    degrada en cuatro pasos: copiar por bloques, reparar el origen y volver a
    copiarlo por bloques -- para el daño que la revisión no vea --, reconstruir
    el grupo página a página, y por último apartar las páginas que no se dejan
    copiar de ninguna manera, informando de ellas en vez de dar el documento por
    perdido.
    """

    def __init__(
        self,
        control: RunControl | None = None,
        progress: ProgressReporter | None = None,
        naming_prefix: str | None = RESOLUTION_PREFIX,
        # Si el título de la unidad va dentro del nombre del archivo. En un
        # libro de folios el título es de quién es el registro y hace falta;
        # en una caja revuelta es de qué páginas salió, que ya está en el
        # inventario y en el nombre sólo estorba.
        con_titulo: bool = False,
        mayusculas: bool = False,
        nombre: str | None = None,
        # Sin el RE del trámite en el nombre: «01_RECLAMO.pdf» (la caja de
        # correspondencia, ver ``output_filename``).
        sin_radicado: bool = False,
        # Salvo estos tipos, que lo llevan detrás: «01_RECLAMO-RE2310….pdf».
        radicado_en: Collection[str] = (),
        # El asunto de la fila de cada unidad, si su PDF se llama como ella:
        # «01_RESOLUCION 007-1998 - FIJAR LA FECHA….pdf» (``nombre_por_su_asunto``).
        asunto_de: Callable[[PageGroup], str | None] | None = None,
        # Lo que distingue a los asuntos que se repiten en la entrega, mirados
        # todos a la vez antes de escribir: la copia, la anulada, la fecha
        # (``resolution_fuid.nombres_sin_repetir``, 2026-12-15).
        distinguir: Callable[[Sequence[PageGroup], list[str | None]], list[str | None]] | None = None,
        # La carpeta a la que la corrida copiará estos PDF, como la ve el
        # operador: el nombre tiene que caber también allí (``name_budget``).
        entregado_en: str | None = None,
        # Las páginas del origen que se escanearon giradas y cuánto las
        # endereza (``PyMuPDFPageSource.giros``): salen derechas en su PDF, con
        # el giro de la página, sin tocar su imagen (UPD3859712, 2026-12-03).
        giros: Mapping[int, int] | None = None,
    ) -> None:
        #: Escribir cuatrocientos archivos tarda tanto como leerlos. Sin un punto
        #: de parada aquí, una cancelación pedida durante la escritura se
        #: ignoraba en silencio y el trabajo terminaba igual.
        self._control = control or NullRunControl()
        #: Y por la misma razón hay que contarlo. Escribir 287 archivos son
        #: decenas de segundos en los que la barra de páginas ya está al 100 %:
        #: sin decir por dónde va, el trabajo parece terminado y quieto.
        self._progress = progress or NullProgressReporter()
        #: La palabra con que empieza el nombre de cada archivo. Quien parte un
        #: documento sabe qué son sus unidades; el escritor no, y nombrar
        #: "RESOLUCION_728" a un folio de un libro de diplomas sería escribir en
        #: el disco algo que no es verdad.
        self._prefix = naming_prefix
        self._con_titulo = con_titulo
        self._mayusculas = mayusculas
        self._sin_radicado = sin_radicado
        self._radicado_en = frozenset(radicado_en)
        self._asunto_de = asunto_de
        self._distinguir = distinguir
        self._entregado_en = entregado_en
        #: Cómo llamó el operador al documento de origen. Las subidas se guardan
        #: con un nombre generado, y un aviso sobre "6ea93142663d.pdf" no dice
        #: de qué archivo se está hablando.
        self._nombre = nombre
        self._giros = dict(giros or {})

    def write(
        self,
        source: Path,
        result: GroupingResult,
        destination: Path,
    ) -> AssemblyResult:
        destination.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        names: dict[str, str] = {}
        unwritable: dict[int, str] = {}
        budget = name_budget(destination)
        if self._entregado_en:
            # El destino espejo es más hondo que la carpeta de trabajo: el
            # nombre se recorta para caber en el más largo de los dos.
            budget = min(budget, presupuesto_en(self._entregado_en))
        #: Los nombres ya escritos en esta entrega, sin distinguir mayúsculas:
        #: Windows no las distingue.
        usados: set[str] = set()
        #: Los asuntos ya escritos en esta entrega, sin el orden: el segundo PDF
        #: con el mismo asunto no tiene un identificador único (2026-12-07).
        asuntos_usados: set[str] = set()
        # Cómo queda cada uno ya recortado, sin su orden delante (``_sin_chocar_al_recortar``).
        recortados: set[str] = set()

        total = len(result.groups) + (1 if result.quarantine else 0)
        self._announce(0, total, "preparando el documento de origen")

        origin = _Origen(source, destination, self._nombre)
        try:
            # Antes de la primera resolución, no a mitad de la entrega. Y con la
            # cancelación consultada delante, porque reparar un libro de
            # cientos de megas es el tramo más largo de toda la escritura y no
            # tiene sentido empezarlo si el operador acaba de decir que pare.
            self._control.check()
            origin.preparar(lambda detalle: self._announce(0, total, detalle))

            # Los asuntos de todos antes del primero: el repetido se distingue
            # mirando a los demás, y el primero de una pareja puede ser la anulada.
            asuntos: list[str | None] = (
                [self._asunto_de(group) for group in result.groups]
                if self._asunto_de is not None
                else [None] * len(result.groups)
            )
            if self._distinguir is not None and self._asunto_de is not None:
                asuntos = list(self._distinguir(result.groups, asuntos))
            for index, group in enumerate(result.groups, start=1):
                # Entre un archivo y el siguiente: el anterior ya está cerrado y
                # el siguiente aún no existe, así que aquí no se deja nada a
                # medio escribir.
                self._control.check()
                asunto = asuntos[index - 1]
                # La red de la regla de los nombres simples (2026-11-28): lo que
                # se llama tal cual -- el acta de la Universidad, la resolución
                # por su asunto -- y todavía no dice nada que lo distinga, lleva
                # sus páginas, y se dice en el registro.
                if asunto:
                    asunto = sin_nombre_simple(asunto, group.page_numbers, self._nombre)
                    asunto = _sin_repetir(asunto, group.page_numbers, asuntos_usados, self._nombre)
                    asuntos_usados.add(" ".join(asunto.upper().split()))
                kind = (
                    sin_nombre_simple(group.kind, group.page_numbers, self._nombre)
                    if group.nombre_literal and group.kind
                    else group.kind
                )
                name = (
                    nombre_por_su_asunto(index, asunto, budget)
                    if asunto
                    else output_filename(
                        group.code,
                        group.title,
                        budget=budget,
                        prefix=self._prefix,
                        con_titulo=self._con_titulo,
                        mayusculas=self._mayusculas,
                        kind=kind,
                        sin_radicado=self._sin_radicado,
                        radicado_en=self._radicado_en,
                        literal=group.nombre_literal,
                        con_su_re=group.re_en_el_nombre,
                    )
                )
                if asunto:
                    name = _sin_chocar_al_recortar(
                        name, index, asunto, group.page_numbers, budget, recortados, self._nombre
                    )
                elif group.nombre_literal and kind:
                    # El acta nombrada tal cual tampoco puede chocar al recortarla:
                    # «… JEFE DE TRABAJOS PRACTICOS DE LABORATORIO …» y «… DEL
                    # LABORATORIO …» quedaron los dos «… JEFE DE TRABAJOS
                    # PRACTICOS» (UPD3859676, PDF 26 y 28; 2026-12-10).
                    name = _sin_chocar_el_literal(
                        name,
                        kind,
                        group.page_numbers,
                        recortados,
                        lambda otro, group=group: output_filename(
                            group.code,
                            group.title,
                            budget=budget,
                            prefix=self._prefix,
                            con_titulo=self._con_titulo,
                            mayusculas=self._mayusculas,
                            kind=otro,
                            sin_radicado=self._sin_radicado,
                            radicado_en=self._radicado_en,
                            literal=True,
                            con_su_re=group.re_en_el_nombre,
                        ),
                        self._nombre,
                    )
                # Dos unidades distintas nunca comparten archivo. El nombre se
                # recorta para caber en la ruta, y dos graduados leídos con el
                # mismo nombre largo perdían con el recorte lo que los
                # distinguía: el segundo pisaba al primero sin decir nada, y la
                # cara 44 del libro 3858081 desapareció de la entrega.
                name = _sin_pisar(name, group.page_numbers[0], usados)
                usados.add(name.lower())
                target = destination / name
                self._announce(index - 1, total, f"escribiendo {name} ({index}/{total})")
                # En el orden del PDF: el del papel, salvo el acuerdo de pago,
                # que lleva el suyo (2026-11-12).
                if self._write_guarded(origin, group.en_el_pdf, target, unwritable):
                    written.append(target)
                    names[group.code.value] = name
                self._announce(index, total, name)

            if result.quarantine:
                # Never dropped, never guessed at: quarantined pages ship as their
                # own file so the operator can see exactly what was set aside.
                target = destination / QUARANTINE_FILE
                if self._write_guarded(origin, result.quarantine, target, unwritable):
                    written.append(target)
                self._announce(total, total, QUARANTINE_FILE)
        finally:
            origin.close()
            # Lo que MuPDF fue anotando mientras se copiaban las páginas, dicho
            # en español y con el documento delante. Vaciarlo aquí es además lo
            # que impide que su almacén global siga creciendo documento tras
            # documento en la vida del worker.
            drenar(origin.name)

        return AssemblyResult(outputs=written, unwritable_pages=unwritable, written=names)

    def _announce(self, done: int, total: int, detail: str) -> None:
        """Decir por dónde va. Un fallo del aviso nunca interrumpe la escritura."""
        try:
            self._progress.emit(
                ProgressEvent(stage=Stage.ASSEMBLING, done=done, total=total, detail=detail)
            )
        except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
            logger.debug("no se pudo anunciar el avance de la escritura", exc_info=True)

    def _write_guarded(
        self,
        origin: _Origen,
        page_numbers: list[int],
        target: Path,
        unwritable: dict[int, str],
    ) -> bool:
        """Write one file, containing any failure to that file.

        The last line of defence. Whatever goes wrong with one resolution, the
        other resolutions of the same document still get written, and the pages
        of the one that failed are named rather than quietly missing.
        """
        try:
            return self._write_pages(origin, page_numbers, target, unwritable)
        except Exception as error:  # noqa: BLE001 - contained to this file
            del_disco = fallo_del_disco(error, target)
            if del_disco is not None:
                # El destino, no el papel: falla el documento entero.
                with contextlib.suppress(OSError):
                    target.unlink(missing_ok=True)
                raise del_disco from error
            motivo = explicar(error)
            logger.warning("no se pudo escribir %s: %s", target.name, motivo)
            target.unlink(missing_ok=True)
            for page_number in page_numbers:
                unwritable.setdefault(page_number, motivo)
            return False

    def _write_pages(
        self,
        origin: _Origen,
        page_numbers: list[int],
        target: Path,
        unwritable: dict[int, str],
    ) -> bool:
        """Write one output file. Returns whether anything was actually written.

        Tres intentos, de más barato a más caro. El rápido copia rangos enteros y
        guarda una vez, que es lo que necesita cualquier documento sano. Si algo
        ahí levanta -- incluido el guardado, porque MuPDF resuelve los objetos
        injertados de forma perezosa y un objeto dañado sale por ahí y no en el
        insert -- se repara el origen y se vuelve a probar el camino rápido. Y
        sólo si eso tampoco basta se reconstruye el grupo página a página.

        El orden importa. Ir directamente a la copia página a página, que es lo
        que se hacía antes, no arregla nada cuando el daño está en la tabla del
        origen: la copia de una sola página injerta desde el mismo documento roto
        y falla exactamente igual, y la página se da por perdida sin haber
        probado lo único que la salvaba.

        Los pasos intermedios se cuentan como informativos y no como advertencia.
        Que un camino no sirva y se pruebe el siguiente no es una pérdida: la
        pérdida, si la hay, la avisa quien la sufre -- la página que no se deja
        copiar o el archivo que no se llega a escribir. Mezclarlas dejaba en la
        consola del operador la palabra "falló" junto al nombre de una
        resolución que acabó saliendo entera.
        """
        try:
            if self._write_in_blocks(origin.document, page_numbers, target, self._giros):
                return True
        except Exception as error:  # noqa: BLE001 - se repara y se reintenta
            if fallo_del_disco(error, target) is not None:
                # Reparar el origen y reconstruir página a página no arregla
                # un disco lleno: sólo gasta minutos en un libro grande.
                raise
            logger.info(
                "la copia por bloques de %s no salió a la primera (%s); "
                "se repara el origen y se reintenta",
                target.name,
                explicar(error),
            )
            target.unlink(missing_ok=True)
            if origin.normalizar():
                try:
                    if self._write_in_blocks(origin.document, page_numbers, target, self._giros):
                        return True
                except Exception as segundo:  # noqa: BLE001 - queda el último camino
                    logger.warning(
                        "%s sigue sin poder copiarse por bloques tras normalizar "
                        "el origen (%s); se reconstruye página a página",
                        target.name,
                        explicar(segundo),
                    )
                    target.unlink(missing_ok=True)

        return self._write_page_by_page(origin.document, page_numbers, target, unwritable)

    @staticmethod
    def _write_in_blocks(
        origin: pymupdf.Document,
        page_numbers: list[int],
        target: Path,
        giros: Mapping[int, int] | None = None,
    ) -> bool:
        """The fast path: one insert per consecutive range, one save."""
        if not page_numbers:
            return False
        with pymupdf.open() as output:
            for first, last in _runs(page_numbers):
                output.insert_pdf(origin, from_page=first - 1, to_page=last - 1)
            _enderezar(output, page_numbers, giros)
            output.save(target, garbage=3, deflate=True)
        return True

    def _write_page_by_page(
        self,
        origin: pymupdf.Document,
        page_numbers: list[int],
        target: Path,
        unwritable: dict[int, str],
    ) -> bool:
        """The salvage path: every page is proved on its own before it goes in.

        Each page is serialised by itself first. That forces MuPDF to resolve
        exactly one page's objects, so a page that cannot be copied fails here,
        by number, instead of poisoning the save of the whole file. It costs a
        serialise per page and runs only after the fast path has already failed.
        """
        with pymupdf.open() as output:
            copied = 0
            for page_number in page_numbers:
                try:
                    isolated = self._isolate(origin, page_number)
                except Exception as error:  # noqa: BLE001 - reported, not swallowed
                    # The page is lost, the document is not. It goes to review
                    # named, so nobody has to diff page counts to find it.
                    motivo = explicar(error)
                    logger.warning("la página %s no pudo copiarse: %s", page_number, motivo)
                    unwritable[page_number] = motivo
                    continue

                with pymupdf.open("pdf", isolated) as clean:
                    output.insert_pdf(clean)
                copied += 1

            _enderezar(output, [n for n in page_numbers if n not in unwritable], self._giros)
            if not copied:
                # Every page failed. An empty PDF on disk would look like a
                # resolution that legitimately has no pages.
                return False
            self._save_defensively(output, target)
        return True

    @staticmethod
    def _save_defensively(output: pymupdf.Document, target: Path) -> None:
        """Save, and if compaction is what objects to the file, save without it.

        Garbage collection and compression both walk every object. When one of
        them is what raises, writing the file plainly still produces a PDF a
        reader can open, which is the thing that actually matters.
        """
        try:
            output.save(target, garbage=3, deflate=True)
        except Exception as error:  # noqa: BLE001 - retried without compaction
            logger.warning(
                "el guardado compactado de %s falló (%s); se guarda sin compactar",
                target.name,
                explicar(error),
            )
            target.unlink(missing_ok=True)
            output.save(target)

    @staticmethod
    def _isolate(origin: pymupdf.Document, page_number: int) -> bytes:
        """Serialise one page on its own, so its damage cannot spread."""
        single = pymupdf.open()
        try:
            single.insert_pdf(origin, from_page=page_number - 1, to_page=page_number - 1)
            return single.tobytes(garbage=3, deflate=True)
        finally:
            single.close()
