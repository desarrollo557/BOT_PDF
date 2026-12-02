from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace

from .errors import IntegrityError
from .page import PageClassification
from .resolution_code import ResolutionCode

DEFAULT_PHANTOM_DISTANCE = 2


@dataclass(frozen=True, slots=True)
class PageGroup:
    """All pages that belong to one resolution, in original document order."""

    code: ResolutionCode
    page_numbers: list[int]
    #: Read from the first page that declared this code, so a resolution split
    #: across a document is named once and consistently.
    title: str | None = None
    #: Qué clase de papel es, con el nombre que le da el catálogo del archivo.
    #: Lo pone la clasificación, que corre después del corte; vacío mientras
    #: nadie lo haya reconocido, y entonces el archivo sale con nombre genérico
    #: en vez de con el tipo más parecido.
    kind: str | None = None
    #: La fecha más reciente escrita en el documento, en ISO. Es la fecha
    #: extrema final del FUID: la que fecha la unidad. Se lee del texto porque
    #: estos papeles son escaneos y no traen metadatos, y vacía cuando el
    #: documento no lleva ninguna fecha legible.
    fecha: str | None = None
    #: Si ``kind`` va al nombre del archivo tal cual -- con sus espacios: «01_MARTHA
    #: LUCIA HERRERA - ENFERMERA.pdf» -- en vez de en guiones. Es el del acta de
    #: grado, que se llama igual que su asunto en el FUID (2026-11-05).
    nombre_literal: bool = False
    #: Si el RE de su código va detrás del tipo en el nombre del archivo, sea
    #: cual sea el tipo: el documento que trae su sello de radicación con su RE
    #: (lo pidió el operador el 2026-11-11: «cuando un documento tenga su sello…
    #: agarra el RE para colocarlo en el nombre»).
    re_en_el_nombre: bool = False
    #: El orden en que sus hojas se escriben en el PDF, si no es el del papel:
    #: el acuerdo de pago, con su reconocimiento primero si está fechado y si no
    #: al final (lo dictó el operador el 2026-11-12). ``page_numbers`` sigue en el
    #: orden del papel, que es con el que se inventaría y se fecha.
    orden: tuple[int, ...] | None = None
    #: Sus hojas que van también en el PDF de otra resolución: la que comparten
    #: dos resoluciones de un libro manuscrito (``domain.hoja_compartida``,
    #: 2026-11-30). Las dos la llevan marcada: de ella, cada una lee sólo su tramo.
    compartidas: tuple[int, ...] = ()
    #: De ``compartidas``, las que se cuentan en la otra: la carpeta no suma dos
    #: veces la misma hoja. Están en el PDF, no en sus folios.
    contadas_en_otra: tuple[int, ...] = ()
    #: La lectura probabilística de la resolución manuscrita (2026-12-02): su
    #: número y su fecha con su porcentaje, su estado, sus alternativas y su cita.
    certeza: dict | None = None

    @property
    def size(self) -> int:
        """Sus hojas, sin las que se cuentan en otra resolución."""
        return len(self.page_numbers) - len(self.contadas_en_otra)

    @property
    def en_el_pdf(self) -> list[int]:
        """Sus hojas en el orden en que van en el PDF escrito."""
        if self.orden is not None and sorted(self.orden) == sorted(self.page_numbers):
            return list(self.orden)
        return list(self.page_numbers)


@dataclass(frozen=True, slots=True)
class PhantomRepair:
    """A one-page reading overruled because both neighbours disagreed with it."""

    page_number: int
    observed: ResolutionCode
    applied: ResolutionCode
    distance: int


@dataclass(frozen=True, slots=True)
class GroupingResult:
    groups: list[PageGroup] = field(default_factory=list)
    quarantine: list[int] = field(default_factory=list)
    repairs: list[PhantomRepair] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return sum(group.size for group in self.groups) + len(self.quarantine)

    def verify_integrity(
        self, total_pages: int, paginas: Collection[int] | None = None
    ) -> None:
        """Fail loudly unless every input page landed in exactly one bucket.

        Called before a single output file is written. A split that silently
        drops or duplicates pages is indistinguishable from a correct one at a
        glance, which is exactly why it has to be impossible.

        ``paginas`` son las páginas que se leyeron cuando no fue el documento
        entero -- al retomar una entrega a medias --; entonces cuadran ésas, y
        una página de fuera es tan error como una que falte.
        """
        seen: set[int] = set()
        duplicated: set[int] = set()
        for group in self.groups:
            for page_number in group.page_numbers:
                if page_number in group.contadas_en_otra:
                    # La hoja compartida, en su segundo PDF: se cuenta en el primero.
                    continue
                if page_number in seen:
                    duplicated.add(page_number)
                seen.add(page_number)
        for page_number in self.quarantine:
            if page_number in seen:
                duplicated.add(page_number)
            seen.add(page_number)

        if duplicated:
            raise IntegrityError(f"pages assigned more than once: {sorted(duplicated)}")

        expected = set(paginas) if paginas is not None else set(range(1, total_pages + 1))
        if seen != expected:
            missing = sorted(expected - seen)
            unexpected = sorted(seen - expected)
            raise IntegrityError(
                f"page accounting failed: missing={missing} unexpected={unexpected}"
            )


class GroupingEngine:
    """Turns a page-by-page reading into the files that will be written.

    One linear pass, no lookahead beyond the phantom repair, no allocation per
    page beyond the bucket it lands in. A 400-page document groups in
    microseconds, which keeps the whole cost of a job in the OCR stage where it
    belongs.
    """

    def __init__(self, *, max_phantom_distance: int = DEFAULT_PHANTOM_DISTANCE) -> None:
        self._max_phantom_distance = max_phantom_distance

    def group(self, pages: Sequence[PageClassification]) -> GroupingResult:
        repaired, repairs = self._repair_ocr_phantoms(pages)

        buckets: dict[ResolutionCode, list[int]] = {}
        titles: dict[ResolutionCode, str] = {}
        quarantine: list[int] = []
        active: ResolutionCode | None = None
        compartidas: dict[ResolutionCode, list[int]] = {}
        contadas_en_otra: dict[ResolutionCode, list[int]] = {}

        for page in repaired:
            if page.code is not None:
                active = page.code
                # Only a page that declares the code gets to name it. A
                # continuation page's first line is prose, not a title.
                if page.title and page.code not in titles:
                    titles[page.code] = page.title
            if active is None:
                # Nothing has been read yet, so there is no honest owner. Guessing
                # here would inject foreign pages into a real resolution and no
                # one would ever notice.
                quarantine.append(page.page_number)
            else:
                # Inheritance follows the previous page; the bucket it lands in
                # follows the code. That is what makes a reappearing code rejoin
                # its original group instead of opening a new one.
                buckets.setdefault(active, []).append(page.page_number)
                # Las que abren en la misma hoja detrás de la suya: la hoja va
                # también en su PDF y se cuenta en la primera. Lo que sigue en
                # la hoja siguiente es de la última que abrió.
                for otra in page.tambien_abre if page.code is not None else ():
                    if otra == active or page.page_number in buckets.get(otra, ()):
                        continue
                    for codigo in (active, otra):
                        if page.page_number not in compartidas.setdefault(codigo, []):
                            compartidas[codigo].append(page.page_number)
                    buckets.setdefault(otra, []).append(page.page_number)
                    contadas_en_otra.setdefault(otra, []).append(page.page_number)
                    active = otra

        groups = [
            PageGroup(
                code=code,
                page_numbers=numbers,
                title=titles.get(code),
                compartidas=tuple(compartidas.get(code, ())),
                contadas_en_otra=tuple(contadas_en_otra.get(code, ())),
            )
            for code, numbers in buckets.items()
        ]
        return GroupingResult(groups=groups, quarantine=quarantine, repairs=repairs)

    def _repair_ocr_phantoms(
        self, pages: Sequence[PageClassification]
    ) -> tuple[list[PageClassification], list[PhantomRepair]]:
        """Absorb a lone misread wedged between two identical readings.

        Without this, flipping a single glyph on one page of a 40-page
        resolution shatters it into three output files.
        """
        working = list(pages)
        coded = [index for index, page in enumerate(working) if page.code is not None]
        repairs: list[PhantomRepair] = []

        for position in range(1, len(coded) - 1):
            before = working[coded[position - 1]].code
            current_page = working[coded[position]]
            after = working[coded[position + 1]].code
            current = current_page.code

            assert before is not None and after is not None and current is not None
            if before != after or current == before:
                continue

            distance = current.distance_to(before)
            if distance > self._max_phantom_distance:
                continue

            working[coded[position]] = replace(current_page, code=before)
            repairs.append(
                PhantomRepair(
                    page_number=current_page.page_number,
                    observed=current,
                    applied=before,
                    distance=distance,
                )
            )

        return working, repairs
