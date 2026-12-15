from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from ..domain.consenso_de_lectores import Lectura
from ..domain.diploma import TextLine
from ..domain.ficha_de_la_hoja import MarcasDeLaEsquina
from ..domain.grouping import GroupingResult
from ..domain.usuario import Usuario
from .inventory import Inventory


@dataclass(frozen=True, slots=True)
class Band:
    """A fractional rectangle of a page, in 0..1 coordinates.

    Fractional rather than absolute so one band travels across A4, Letter and
    whatever a scanner decided the page size was that morning.
    """

    x0: float = 0.0
    y0: float = 0.0
    x1: float = 1.0
    y1: float = 1.0

    def __post_init__(self) -> None:
        if not (0.0 <= self.x0 < self.x1 <= 1.0 and 0.0 <= self.y0 < self.y1 <= 1.0):
            raise ValueError(f"degenerate band: {self}")


#: Where a resolution number lives on virtually every administrative document.
#: Rendering this instead of the full page is a ~10x cut in OCR pixels and, when
#: a crop reaches the vision model, roughly the same cut in image tokens.
HEADER_BAND = Band(0.0, 0.0, 1.0, 0.28)


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str
    #: La confianza media de Tesseract. **El OCR de Mistral la deja en 0**: la
    #: ruta de resoluciones lee ese cero como «lo leyó el lector de pago, es
    #: manuscrita» (``pipeline``); la confianza por palabra va en ``lecturas``.
    mean_confidence: float = 0.0
    #: Lo que leyó cada lector por separado, con su familia y su confianza por
    #: palabra (2026-12-02, la lectura probabilística): el índice de la hoja se
    #: arma con esto. Vacío en los lectores que no lo dan.
    lecturas: tuple[Lectura, ...] = ()
    #: La hoja leída de pie a cabeza (``domain.lector_de_la_hoja.HojaLeida``), si se leyó.
    hoja: object | None = None


@dataclass(frozen=True, slots=True)
class Crop:
    """A rendered slice of one page, queued for the vision model."""

    page_number: int
    image_png: bytes


@dataclass(frozen=True, slots=True)
class LineBox:
    """Dónde está un renglón dentro de su página, en fracciones de 0 a 1.

    En fracciones y no en puntos porque un expediente mezcla tamaños de hoja: la
    misma caja tiene que significar lo mismo en A4, en Carta y en lo que decidió
    el escáner esa mañana.

    ``center_x`` es el centro horizontal del renglón y ``top`` su borde
    superior. Con esos dos números se distingue un encabezado -- centrado y
    arriba -- de una frase que empieza por la palabra "Resolución" a media
    página, que es lo que hace falta y no cabe en el texto plano.
    """

    text: str
    center_x: float
    top: float


@runtime_checkable
class PageSource(Protocol):
    """A document opened for reading, one page at a time.

    Deliberately page-at-a-time: a 400-page scan rendered eagerly is hundreds of
    megabytes of pixmaps, and doing that on 16 workers is how a box dies.
    """

    @property
    def page_count(self) -> int: ...

    def text_of(self, page_number: int) -> str: ...

    def boxes_of(self, page_number: int) -> list[LineBox]:
        """Los renglones de la página con su sitio, en el orden de ``text_of``.

        Opcional: una fuente que no sepa dónde están sus renglones devuelve una
        lista vacía y el sistema decide sin geometría, como hacía antes.
        """
        return []

    def lines_of(self, page_number: int) -> list[TextLine]:
        """Los renglones ordenados por su posición en la hoja, de arriba abajo.

        No es lo mismo que ``boxes_of``, y por eso son dos: aquélla da la
        posición en fracciones de la página para decidir qué es un encabezado,
        y ésta da coordenadas crudas ya ordenadas, que es lo que necesita quien
        lee un formulario renglón por renglón.

        La declara el protocolo porque ``read_diploma_book`` y
        ``read_student_records`` la llaman, y estuvo sin declarar: una fuente de
        páginas que cumpliera este protocolo al pie de la letra reventaba con
        ``AttributeError`` en cuanto entraba por la ruta de diplomas. El valor
        por defecto es la lista vacía, como en ``boxes_of``, de modo que una
        fuente sin geometría lee cero registros en vez de tumbar el trabajo.
        """
        return []

    def sheet_of(self, page_number: int) -> tuple[int, int] | None:
        """El tamaño físico de la hoja en puntos, cuando la fuente lo sabe.

        Opcional por el mismo motivo que las otras dos, y ``None`` es una
        respuesta legítima: el segmentador la trata como una señal que no está,
        no como un fallo.
        """
        return None

    def ink_of(self, page_number: int, band: Band) -> tuple[float, float] | None:
        """Cuánta tinta hay en una banda de la página, sin leer qué dice.

        Devuelve dos proporciones de columnas: la primera con tinta de espesor
        de escritura, la segunda oscuras de arriba abajo -- que no es tinta
        sino el canto del libro o la sombra del alimentador. Quien la usa las
        interpreta; aquí sólo se cuentan.

        Existe porque hay preguntas que se contestan sin leer. Un libro de
        registro se folia a mano y la única pregunta que decide dónde empieza
        cada uno es "¿hay algo escrito en esa esquina?", que cuesta once
        segundos por libro contando píxeles y setecientos pasándole OCR.

        Opcional como ``boxes_of`` y ``sheet_of``: una fuente sin píxeles
        devuelve ``None``, y quien pregunta lo trata como una señal que no está.
        """
        return None

    def render(self, page_number: int, band: Band | None = None, dpi: int = 200) -> bytes: ...

    def close(self) -> None: ...


@runtime_checkable
class DocumentStore(Protocol):
    def open(self, document: Path) -> PageSource: ...


@runtime_checkable
class OcrEngine(Protocol):
    def read(self, image_png: bytes) -> OcrResult: ...


@runtime_checkable
class VisionOracle(Protocol):
    """Last resort reader. Answers for a batch of crops in one round trip."""

    def read_codes(self, crops: list[Crop]) -> dict[int, str | None]: ...


@runtime_checkable
class BoundaryOracle(Protocol):
    """Judges the seams that structure could not settle.

    Takes the whole box at once, on purpose. Asked seam by seam, a model cannot
    know that pages 12 to 15 are all the same acta; given every page's
    fingerprint together it can. That it is also one round trip instead of one
    per boundary -- 124 of them on a real expediente -- is the smaller half of
    the argument.

    Which provider answers is not this layer's business: the same protocol is
    satisfied by Claude, by Gemini, and by the null implementation that sends
    every doubt to a human instead.
    """

    def judge(
        self,
        pages: list[dict[str, object]],
        seams: list[tuple[int, int]],
    ) -> dict[tuple[int, int], bool]:
        """True where the right-hand page of a seam opens a new document.

        A seam left out of the answer stays undecided. Silence is a valid reply
        -- an unanswered doubt goes to review, which is where a guess would have
        ended up anyway, only without the pretence.
        """
        ...


@dataclass(frozen=True, slots=True)
class VeredictoDeCostura:
    """Lo que la IA decidió de una costura que el revisor no pudo validar.

    ``decision`` es «continua» -- la hoja derecha sigue el documento de la
    izquierda --, «abre» -- empieza otro -- o «no_se». ``cita`` es el texto del
    papel en que se apoya: sin cita no se mueve nada. ``razon``, cómo razonó
    la IA con las señales de las dos hojas (2026-11-12), para el informe.
    """

    decision: str
    cita: str = ""
    razon: str = ""


@dataclass(frozen=True, slots=True)
class VeredictoDeDato:
    """Lo que la IA encontró de un dato de una fila del inventario en el texto de su papel.

    ``decision`` es «esta» -- el papel lo dice --, «no_esta» -- el papel dice
    otra cosa -- o «no_se». ``cita`` es el texto del papel en que se apoya: sin
    una cita que el texto traiga, no se toma (2026-11-09).
    """

    decision: str
    cita: str = ""


@runtime_checkable
class JuezDeDatos(Protocol):
    """Busca en el texto de una fila del inventario los datos que la auditoría no pudo confirmar.

    Una pregunta por fila: el texto de sus páginas y los datos dudosos, cada
    uno con su campo y su valor. ``None`` es que no respondió.
    """

    def verificar(self, texto: str, datos: list[dict[str, str]]) -> dict[str, VeredictoDeDato] | None: ...


@runtime_checkable
class JuezDelNombre(Protocol):
    """Mira la imagen de donde está escrito el nombre de una persona y dice lo que dice.

    Recibe las lecturas del OCR -- y los candidatos del padrón -- como texto y
    la imagen del renglón; contesta el nombre como está escrito. Lo que diga
    sólo vale como corrección de letras de lo leído (``domain/revision_de_nombres.py``).
    Sin imagen es un corrector de texto: compara las lecturas.
    """

    def resumir(self, texto: str, imagen: bytes | None = None) -> str: ...


@runtime_checkable
class JuezDeCosturas(Protocol):
    """Decide las costuras que salieron del margen de error del revisor.

    Una sola pregunta por PDF, con todas sus costuras dudosas y la huella de las
    hojas de alrededor -- cómo empieza y cómo termina cada una --, no la caja
    entera: lo pidió el operador, «consumiendo pocos tokens». Lo que no conteste
    va a revisión; ``None`` es que no respondió.
    """

    def decidir(
        self,
        hojas: list[dict[str, object]],
        costuras: list[tuple[int, int]],
        reglas: str,
    ) -> dict[tuple[int, int], VeredictoDeCostura] | None: ...


@dataclass(frozen=True, slots=True)
class AssemblyResult:
    """What was written, and which pages could not be.

    A page that cannot be copied is named rather than silently missing: the
    document ships with everything that could be salvaged, and the operator gets
    a list instead of a page-count discrepancy to discover on their own.
    """

    outputs: list[Path] = field(default_factory=list)
    unwritable_pages: dict[int, str] = field(default_factory=dict)
    #: Resolution code -> the file name actually written for it. The writer may
    #: shorten a name to fit the filesystem, so the inventory records what is on
    #: disk rather than recomputing what it thinks should be.
    written: dict[str, str] = field(default_factory=dict)


@runtime_checkable
class DocumentAssembler(Protocol):
    def write(
        self,
        source: Path,
        result: GroupingResult,
        destination: Path,
    ) -> AssemblyResult: ...


@runtime_checkable
class InventoryStore(Protocol):
    """Persists the record of what a source document produced."""

    def write(self, inventory: Inventory, destination: Path) -> Path: ...


@runtime_checkable
class UserStore(Protocol):
    """Dónde viven las personas dadas de alta y con qué perfil.

    Diminuto a propósito, igual que el resto de los puertos: leer todo y guardar
    uno. Un almacén de usuarios crece hacia consultas -- por
    perfil, por dominio de correo, por fecha de alta -- y ninguna de ellas hace
    falta sobre una lista que en este edificio cabe en una pantalla, mientras
    que cada una obligaría a implementarla también en la base de datos el día
    que el archivo JSONL deje de bastar.
    """

    def all(self) -> list[Usuario]:
        """Todas las altas, en el orden en que se dieron."""
        ...

    def save(self, usuario: Usuario) -> None:
        """Da de alta o sustituye por cédula. Guardar dos veces no duplica."""
        ...


class ResumenNoDisponible(RuntimeError):
    """El resumen no se pudo escribir, y por qué, dicho para quien revise.

    No es una avería del trabajo: el acta se inventaría igual, con su número y
    su fecha, y la columna de notas dice que el resumen falta y el motivo.
    """


@runtime_checkable
class Resumidor(Protocol):
    """Quien escribe el resumen de un documento a partir de su texto.

    Recibe texto y no imágenes, a propósito: el texto ya lo sacó el OCR de casa,
    que es gratis, y mandar la imagen sería pagar por volver a leerla. Qué
    proveedor contesta no es asunto de esta capa.
    """

    def resumir(self, texto: str) -> str:
        """El resumen, o `ResumenNoDisponible` con el motivo si no lo hay."""
        ...


@runtime_checkable
class LectorDeEsquinas(Protocol):
    """Quien lee lo que va escrito a mano en la esquina del folio de unas hojas.

    Varias esquinas en una sola lectura, porque el proveedor que lee manuscrito
    cobra por página procesada y no por esquina.
    """

    def leer_esquinas(self, source: PageSource, paginas: Sequence[int]) -> str:
        """El texto leído en esas esquinas, de arriba abajo y en el orden dado."""
        ...


@runtime_checkable
class HojasIguales(Protocol):
    """Quien dice si dos páginas de la fuente son la misma hoja escaneada dos veces (2026-12-15).

    Lo hace ``adapters.hojas_iguales.ComparadorDeHojas``, por el trazo de la tinta.
    """

    def misma_hoja(self, una: int, otra: int) -> bool:
        """Si las páginas ``una`` y ``otra`` son la misma hoja escaneada dos veces."""
        ...


@runtime_checkable
class LectorDeAnuladas(Protocol):
    """Quien mira una hoja entera para ver si está anulada a mano: tachada y con «Anulada» encima (2026-12-03).

    Como ``LectorDeMarcas``: ``armar_la_hoja`` rasteriza en el hilo del PDF y
    ``esta_anulada`` espera al proveedor en otro.
    """

    def armar_la_hoja(self, source: PageSource, pagina: int) -> bytes | None:
        """La hoja entera, con su etiqueta, en una imagen; ``None`` si no se rasteriza."""
        ...

    def esta_anulada(self, imagen: bytes, pagina: int) -> bool | None:
        """Si la hoja de esa imagen está anulada; ``None`` si no se supo."""
        ...


class LectorDeMarcas(Protocol):
    """Quien mira lo escrito a mano en las dos esquinas de arriba de una hoja: el número de acta (2026-12-03).

    En dos tiempos, como los mosaicos de folios: ``armar`` recorta las esquinas
    en el hilo que tiene el PDF abierto -- MuPDF no admite más de uno -- y
    ``leer`` espera al proveedor, y puede ir en otro hilo.
    """

    def armar(self, source: PageSource, pagina: int, *, entera: bool = False) -> bytes | None:
        """Las dos esquinas de arriba de la hoja -- o, con ``entera``, la franja de arriba entera -- en una imagen; ``None`` si no se recortan."""
        ...

    def leer(self, imagen: bytes, pagina: int) -> MarcasDeLaEsquina:
        """Lo que se ve escrito a mano en esa imagen de la hoja ``pagina``."""
        ...


class LibroDeGarantias(Protocol):
    """Donde la garantía de la entrega deja, en orden, cada cosa que le pasó a cada PDF.

    De sólo añadir y por corrida: con él se reconstruye el cuadre en un pase
    lineal si el proceso se cae. Va en el disco local, nunca en la red.
    """

    def anotar(self, evento: dict) -> None:
        """Añade un evento. Puede quedarse en un búfer hasta ``vaciar``."""
        ...

    def vaciar(self) -> None:
        """Lleva al disco lo que esté en el búfer. Obligatorio antes de dejar
        una constancia o tocar un original."""
        ...

    def eventos(self) -> list[dict]:
        """Todos los eventos, en el orden en que se anotaron."""
        ...
