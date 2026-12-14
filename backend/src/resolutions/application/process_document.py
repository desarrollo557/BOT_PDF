from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..domain.conciliacion import Huella
from ..domain.fechas import fecha_de_expedicion
from ..domain.grouping import GroupingEngine, GroupingResult, PageGroup
from ..domain.page import PageClassification
from ..domain.puntas_del_documento import abre_una_resolucion, tramos_por_las_puntas
from ..domain.resolution_code import ResolutionCode
from ..domain.serie_del_legajo import (
    completar_por_la_serie,
    fechas_con_el_anio_de_la_serie,
    rango_de_anios_del_nombre,
)
from ..domain.validation import summarise, validate_resolutions
from .control import NullRunControl, RunControl
from .diagnostico import explicar
from .entrega import Destino, entregar
from .inventory import Inventory
from .perfiles_de_revision import perfil_de
from .pipeline import ClassificationPipeline, PipelineStats
from .ports import DocumentAssembler, DocumentStore, InventoryStore, JuezDeCosturas
from .progress import NullProgressReporter, ProgressEvent, ProgressReporter, Stage
from .revisor_de_cortes import (
    RevisionDeCortes,
    anotar_en_el_informe,
    revisar_sin_romper,
)

#: El perfil con que el agente revisor mira un legajo (``perfiles_de_revision``).
PERFIL = perfil_de("resoluciones")

logger = logging.getLogger(__name__)

#: El tipo documental de cada unidad de un legajo de resoluciones.
TIPO_RESOLUCION = "RESOLUCION"


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """Una página que alguien tiene que mirar.

    Empezó siendo sólo lo que la máquina se negaba a adivinar -- una página sin
    número antes de ella, una que no se pudo leer -- y eso dejaba fuera el caso
    que más daño hace: la página que sí se leyó, y se leyó mal. Sobre el libro
    00072-00094 de la Universidad la cola decía siete páginas mientras seis
    resoluciones inventadas se habían escrito ya en el disco con números
    copiados del cuerpo del texto.

    Así que aquí llega todo aquello de lo que el sistema tiene constancia de que
    pudo salir torcido, se haya recuperado o no. Cada motivo se escribe para que
    la pantalla pueda agruparlos: no es lo mismo "hay que decidir a qué
    resolución pertenece esta página" que "el PDF de origen viene defectuoso y
    aquí se leyó de la imagen".
    """

    page_number: int
    reason: str


@dataclass(frozen=True, slots=True)
class ProcessingReport:
    document: Path
    page_count: int
    grouping: GroupingResult
    classifications: list[PageClassification]
    #: What the operator called the file, which is not what it is stored as.
    #: Uploads land on disk under a generated name; an inventory recording that
    #: name cannot answer which document a resolution came from.
    document_name: str | None = None
    outputs: list[Path] = field(default_factory=list)
    review_queue: list[ReviewItem] = field(default_factory=list)
    stats: dict[str, object] = field(default_factory=dict)
    inventory: Inventory | None = None
    inventory_path: Path | None = None
    #: Lo que dijo el revisor de cortes, o el aviso de que no pudo revisar.
    revision: RevisionDeCortes | None = None
    aviso_del_revisor: str | None = None
    #: Lo escrito, vuelto a abrir y casado hoja por hoja con el original.
    comprobacion: dict[str, object] = field(default_factory=dict)
    #: Los parámetros que anuncia cada hoja manuscrita con sus rótulos, por
    #: página (la lectura probabilística, 2026-12-02).
    parametros_de_las_hojas: dict[int, list[dict]] = field(default_factory=dict)

    @property
    def issues(self):
        return validate_resolutions(self.classifications, self.grouping)

    def as_dict(self) -> dict[str, object]:
        informe = self._as_dict()
        anotar_en_el_informe(
            informe, self.revision, self.aviso_del_revisor, self.comprobacion, perfil=PERFIL.as_dict()
        )
        return informe

    def _as_dict(self) -> dict[str, object]:
        return {
            "document": self.document_name or self.document.name,
            "page_count": self.page_count,
            "groups": [
                {
                    "code": group.code.value,
                    "title": group.title,
                    "pages": group.page_numbers,
                    "size": group.size,
                    **({"certeza": group.certeza} if group.certeza else {}),
                }
                for group in self.grouping.groups
            ],
            **(
                {"parametros_de_las_hojas": {str(k): v for k, v in sorted(self.parametros_de_las_hojas.items())}}
                if self.parametros_de_las_hojas
                else {}
            ),
            "quarantine": self.grouping.quarantine,
            "repairs": [
                {
                    "page": repair.page_number,
                    "observed": repair.observed.value,
                    "applied": repair.applied.value,
                    "distance": repair.distance,
                }
                for repair in self.grouping.repairs
            ],
            "review_queue": [
                {"page": item.page_number, "reason": item.reason} for item in self.review_queue
            ],
            "outputs": [path.name for path in self.outputs],
            "stats": self.stats,
            # Lo que la comprobación encontró en la lectura. Va en el informe de
            # la división igual que en el del inventario: partir bien un
            # documento que se leyó mal produce archivos correctos con el
            # nombre equivocado, que es la peor de las salidas.
            "validation": summarise(self.issues),
            "issues": [issue.as_dict() for issue in self.issues],
            "inventory": self.inventory.as_dict() if self.inventory else None,
        }


_NUMERO_DE_RESOLUCION = re.compile(r"^0*(\d{1,5})(?:-(?:1[89]|20)\d\d)?$")


def anexadas_por_el_consecutivo(result: GroupingResult) -> tuple[GroupingResult, dict[int, str]]:
    """Las resoluciones que rompen el consecutivo del libro, anexas a la anterior (``anexas_por_el_consecutivo``).

    El operador, 2026-12-02: «si llevamos la resolución 23, y la siguiente es
    98, anexarás la resolución 98 a la 23», sólo cuando el libro va en
    consecutivo (más de 3 seguidas). Sus hojas pasan al PDF de la anterior, en
    su orden, y no lleva fila propia. Cada anexo va a la Revisión con su
    motivo, en su primera hoja: el operador lo ve.

    El tramo que las puntas partieron con el número de otro grupo no se juzga
    aquí: ya abrió su PDF, con su motivo (``_partido_por_las_puntas``), y la
    regla lo devolvía al grupo del que se partió. La hoja que dos anexas
    compartían va una sola vez en el PDF de destino. Y la que llena el hueco
    que la serie acaba de saltar no se anexa, pero va a Revisión con su motivo
    (``llenan_su_hueco``; revisión del 2026-12-04).
    """
    from ..domain.serie_del_legajo import anexas_por_el_consecutivo, llenan_su_hueco

    numeros: list[int | None] = []
    vistos: set[str] = set()
    for grupo in result.groups:
        valor = grupo.code.value or ""
        hallado = _NUMERO_DE_RESOLUCION.match(valor)
        partido = bool(valor) and valor in vistos
        vistos.add(valor)
        numeros.append(int(hallado.group(1)) if hallado and not partido else None)
    anexas = anexas_por_el_consecutivo(numeros)
    motivos: dict[int, str] = {
        result.groups[posicion].page_numbers[0]: (
            f"la resolución {result.groups[posicion].code.value} va detrás de la "
            f"{result.groups[anterior].code.value}: llena el hueco que dejó la serie y abre su PDF; "
            "revise en el papel que no sea un anexo de la anterior"
        )
        for posicion, anterior in llenan_su_hueco(numeros).items()
    }
    if not anexas:
        return result, motivos
    grupos: dict[int, PageGroup] = {}
    for posicion, grupo in enumerate(result.groups):
        destino = anexas.get(posicion)
        if destino is None:
            grupos[posicion] = grupo
            continue
        anterior = grupos[destino]
        grupos[destino] = _con_su_anexo(anterior, grupo)
        motivos[grupo.page_numbers[0]] = (
            f"la resolución {grupo.code.value} rompe el orden consecutivo del libro: "
            f"va anexa a la {anterior.code.value}"
        )
    # La hoja compartida que quedó en un solo PDF ya no es de dos.
    cuantas = Counter(pagina for grupo in grupos.values() for pagina in grupo.page_numbers)
    finales = [
        replace(
            grupo,
            compartidas=tuple(p for p in grupo.compartidas if cuantas[p] > 1),
            contadas_en_otra=tuple(p for p in grupo.contadas_en_otra if cuantas[p] > 1),
        )
        for grupo in grupos.values()
    ]
    return replace(result, groups=finales), motivos


def _con_su_anexo(anterior: PageGroup, anexa: PageGroup) -> PageGroup:
    """``anterior`` con las hojas de ``anexa`` detrás, sin repetir la que ya lleva."""
    ya = set(anterior.page_numbers)
    con_orden = anterior.orden is not None or anexa.orden is not None
    # La hoja que ``anexa`` contaba deja de contarse en otra: ahora la cuenta ésta.
    contadas_por_la_anexa = set(anexa.page_numbers) - set(anexa.contadas_en_otra)
    return replace(
        anterior,
        page_numbers=[*anterior.page_numbers, *(p for p in anexa.page_numbers if p not in ya)],
        orden=tuple([*anterior.en_el_pdf, *(p for p in anexa.en_el_pdf if p not in ya)]) if con_orden else None,
        compartidas=tuple(dict.fromkeys([*anterior.compartidas, *(p for p in anexa.compartidas if p not in ya)])),
        contadas_en_otra=tuple(
            dict.fromkeys(
                [
                    *(p for p in anterior.contadas_en_otra if p not in contadas_por_la_anexa),
                    *(p for p in anexa.contadas_en_otra if p not in ya),
                ]
            )
        ),
    )


#: El código de la resolución que abre tras un cierre sin número legible.
SIN_NUMERO = "SIN NUMERO"


def lleva_el_numero(texto: str, codigo: str) -> bool:
    """Si la hoja trae escrito, en su encabezado, el número de ``codigo``: «001-1955» en «Resolución Nº 1».

    Un código que no empieza por cifras -- «PREVIAS-1» -- se respeta.
    """
    from ..domain.extraction import RENGLONES_DE_LA_CABECERA, extract_candidates
    from ..domain.hoja_compartida import encabezados_de_la_hoja

    hallado = re.match(r"\d+", codigo or "")
    if hallado is None:
        return True
    numero = int(hallado.group())
    leidos = {n for n, _ in encabezados_de_la_hoja(texto)}
    if leidos:
        # Con su encabezado leído, manda él: «Resolución N.º 100» citada en el
        # considerando no es el número de la hoja (UPD3859690, hoja 80, la 101).
        return numero in leidos
    for candidato in extract_candidates(texto):
        cifras = re.match(r"\d+", candidato.code.value)
        if cifras is not None and (candidato.official_form or candidato.line_index < RENGLONES_DE_LA_CABECERA):
            leidos.add(int(cifras.group()))
    return numero in leidos


def la_bis_del_tramo(texto: str, codigo: ResolutionCode) -> ResolutionCode | None:
    """La BIS de ``codigo`` si la hoja abre con ella: «Resolución Nº 2-815» tras la 002-1963.

    El tramo que las puntas parten con el número del grupo y cuyo encabezado
    es la BIS de ese número es otra resolución: la «#2-Bis» de 1963, que el
    OCR lee «2-815», salía como una segunda «RESOLUCION 002-1963» (UPD3859691,
    hoja 163). Sólo cuenta la BIS escrita con forma oficial; un código que ya
    es BIS se deja.
    """
    from ..domain.extraction import con_su_bis, extract_candidates, numero_de_la_bis

    hallado = re.match(r"\d+", codigo.value or "")
    if hallado is None or numero_de_la_bis(codigo.value) is not None:
        return None
    numero = int(hallado.group())
    for candidato in extract_candidates(texto):
        bis = numero_de_la_bis(candidato.code.value)
        if bis is not None and candidato.official_form and int(bis[0]) == numero:
            return con_su_bis(codigo)
    return None


#: Cuánto puede apartarse del número del grupo el que dice el encabezado del
#: tramo partido: lo encuadernado fuera de su sitio queda a un par de hojas.
SALTO_DEL_ENCABEZADO = 3


def el_de_su_encabezado(
    texto: str,
    codigo: ResolutionCode,
    usados: set[str],
    otras: Sequence[str] = (),
    anio: int | None = None,
) -> ResolutionCode | None:
    """El número que dice el encabezado del tramo partido, si ninguna otra resolución del libro lo lleva.

    La hoja 279 de UPD3859690 dice «Resolución N° 359» y va encuadernada
    detrás de la 360; la franja leyó 360 y la hoja salía como una segunda
    «RESOLUCION 360-1950» (2026-12-07). Sólo con un único encabezado en la
    hoja, a no más de ``SALTO_DEL_ENCABEZADO`` del número del grupo, con el
    año del grupo, y libre en todo el libro: si otra ya lo lleva, la lectura
    no basta y el tramo sale «SIN NUMERO».

    ``otras``: lo que leyó cada lector de la hoja, además del texto elegido
    (2026-12-11): el «Resolución Nº 2» de la hoja 150 de UPD3859691 estaba en
    una lectura y no en la elegida, y salió «SIN NUMERO-1962». Todas deben
    decir el mismo número. ``anio``: el de su papel; si es posterior al del
    grupo, la serie volvió a empezar y el número es pequeño («Nº 1» de 1962
    tras la 005-1961).
    """
    from ..domain.hoja_compartida import encabezados_de_la_hoja

    hallado = re.fullmatch(r"(\d+)(-\d{4})?", codigo.value or "")
    leidos = {numero for lectura in (texto, *otras) for numero, _ in encabezados_de_la_hoja(lectura)}
    if hallado is None or len(leidos) != 1:
        return None
    numero, grupo = leidos.pop(), int(hallado.group(1))
    sufijo = hallado.group(2) or ""
    anio_del_grupo = int(sufijo[1:]) if sufijo else None
    if anio and anio_del_grupo and anio > anio_del_grupo and 1 <= numero <= SALTO_DEL_ENCABEZADO:
        sufijo = f"-{anio}"
    elif numero == grupo or abs(numero - grupo) > SALTO_DEL_ENCABEZADO:
        return None
    valor = f"{numero:0{len(hallado.group(1))}d}{sufijo}"
    return None if valor in usados else ResolutionCode(value=valor, raw=str(numero))


def _sin_numero_legible(tramo: list[int], textos: dict[int, str]) -> ResolutionCode:
    """«SIN NUMERO-1961»: la resolución que abre tras un cierre y cuyo número ni se leyó ni lo da la serie.

    Antes se partía con el número del grupo del que salía, y la entrega traía
    siete «RESOLUCION 011-1958» que sólo distinguían sus páginas (UPD3859691,
    2026-12-07): el número era de otra. Ahora dice lo que se sabe -- que no
    tiene número legible -- y el año de su papel, si lo dice; las páginas las
    pone la entrega si otro PDF ya se llama así. Va a Revisión con su motivo.
    """
    from ..domain.serie_del_legajo import anio_de_su_papel

    anio = anio_de_su_papel([textos.get(pagina, "") for pagina in tramo])
    valor = f"{SIN_NUMERO}-{anio}" if anio else SIN_NUMERO
    return ResolutionCode(value=valor, raw="")


def _partido_por_las_puntas(
    result: GroupingResult,
    textos: dict[int, str],
    soportes: set[int],
    lecturas: dict[int, tuple[str, ...]] | None = None,
) -> tuple[GroupingResult, dict[int, str]]:
    """Cada resolución partida donde otra empieza: la hoja que cierra y la que abre (2026-12-01).

    El agrupador junta las hojas por el número leído, también las que vuelven
    desde más adelante: en el libro del Decano de Medicina (UPD3859716) la 157
    leída en la hoja 317 se llevaba la 322, que es otra resolución, y las BIS
    («Resolución N 10 (BIS)») y los números destrozados («16:137») se pegaban a
    la anterior. Lo que el pipeline ya sabe que no abre -- la copia de otra
    resolución que va dentro de la que la trae (``soportes``) -- no se parte.
    Cada hoja que abre así va a Revisión con su motivo: su número es el de la
    lectura, y puede no ser el suyo.

    La hoja marcada como compartida que en verdad abre la siguiente -- empieza
    con su «Resolución Número 66» y la anterior cerró en la hoja de antes --
    no es de las dos: es sólo de la que abre en ella. En el libro de la
    Presidencia de 1924-1928 (UPD3859705) el agrupador metía cada hoja también
    en el PDF de la anterior, y partirlas dejaba esos trozos como PDF sueltos:
    150 PDF de 128 hojas (2026-12-01). El trozo hecho sólo de hojas compartidas
    se quita de su grupo, y la hoja deja de contar como compartida en el otro.

    Cada hoja se mira con todas sus lecturas (``lecturas``: lo que leyó cada
    lector), no sólo con la elegida (el operador, 2026-12-11: «debes analizar
    muy bien cada hoja»).
    """
    from ..domain.serie_del_legajo import anio_de_su_papel

    lecturas = lecturas or {}
    grupos = []
    partidas: dict[int, str] = {}
    sueltas: set[int] = set()
    usados = {grupo.code.value for grupo in result.groups}
    for grupo in result.groups:
        tramos = tramos_por_las_puntas(
            grupo.page_numbers,
            lambda pagina: textos.get(pagina, ""),
            abre_una_resolucion,
            no_abren=soportes,
            lecturas_de=lambda pagina: lecturas.get(pagina, ()),
        )
        if len(tramos) <= 1:
            grupos.append(grupo)
            continue
        compartidas = set(grupo.compartidas)
        for indice, tramo in enumerate(tramos):
            en_el_tramo = set(tramo)
            if indice and en_el_tramo <= compartidas:
                # Ya va en el PDF de la resolución que abre en ella.
                sueltas |= en_el_tramo
                continue
            codigo = grupo.code
            bis = la_bis_del_tramo(textos.get(tramo[0], ""), grupo.code) if indice else None
            if bis is not None:
                codigo = bis
                partidas[tramo[0]] = (
                    f"abre otra resolución tras el cierre de la {grupo.code.value}: su encabezado dice "
                    f"la BIS, va como «{bis.value}»; revise su número en el papel"
                )
            elif indice and lleva_el_numero(textos.get(tramo[0], ""), grupo.code.value):
                partidas[tramo[0]] = (
                    f"abre otra resolución tras el cierre de la anterior; se leyó con el número {grupo.code.value}: "
                    "revise su número en el papel"
                )
            elif indice and (
                suyo := el_de_su_encabezado(
                    textos.get(tramo[0], ""),
                    grupo.code,
                    usados,
                    lecturas.get(tramo[0], ()),
                    anio_de_su_papel([textos.get(p, "") for p in tramo] + [t for p in tramo for t in lecturas.get(p, ())]),
                )
            ) is not None:
                codigo = suyo
                usados.add(suyo.value)
                partidas[tramo[0]] = (
                    f"abre otra resolución tras el cierre de la {grupo.code.value}; su encabezado dice "
                    f"«{suyo.value}», que ninguna otra lleva: revise su número en el papel"
                )
            elif indice:
                # Su hoja no trae el número del grupo: era prestado (2026-12-07).
                codigo = _sin_numero_legible(tramo, textos)
                partidas[tramo[0]] = (
                    f"abre otra resolución tras el cierre de la {grupo.code.value}; su número no se leyó "
                    f"ni lo da la serie: va como «{codigo.value}», revise su número en el papel"
                )
            grupos.append(
                replace(
                    grupo,
                    code=codigo,
                    page_numbers=tramo,
                    title=grupo.title if indice == 0 else None,
                    compartidas=tuple(p for p in grupo.compartidas if p in en_el_tramo),
                    contadas_en_otra=tuple(p for p in grupo.contadas_en_otra if p in en_el_tramo),
                    orden=None,
                )
            )
    if not partidas and not sueltas:
        return result, {}
    if sueltas:
        # La hoja que se quitó de la anterior deja de ser compartida y se cuenta en la suya.
        grupos = [
            replace(
                grupo,
                compartidas=tuple(p for p in grupo.compartidas if p not in sueltas),
                contadas_en_otra=tuple(p for p in grupo.contadas_en_otra if p not in sueltas),
            )
            for grupo in grupos
        ]
    antes = {pagina for grupo in result.groups for pagina in grupo.page_numbers}
    despues = {pagina for grupo in grupos for pagina in grupo.page_numbers}
    if antes != despues:
        # Ninguna hoja se queda sin su PDF: ante la duda, lo que dio el agrupador.
        logger.warning("las puntas dejaban hojas sin PDF (%s); se entrega sin partir", sorted(antes - despues))
        return result, {}
    grupos.sort(key=lambda grupo: min(grupo.page_numbers))
    return replace(result, groups=grupos), partidas


def _con_el_anio_que_falta(result: GroupingResult, textos: dict[int, str]) -> tuple[GroupingResult, dict[int, str]]:
    """Cada resolución que salió sin año, con el de su papel o el de su serie (``codigos_con_su_anio``).

    Lo que cambia va a Revisión con su motivo, por la hoja que la abre.
    """
    from ..domain.serie_del_legajo import anio_de_su_papel, codigos_con_su_anio

    grupos = list(result.groups)
    anios = [
        anio_de_su_papel([textos.get(pagina, "") for pagina in grupo.page_numbers])
        if re.fullmatch(r"\d+( BIS)?", grupo.code.value or "")
        else None
        for grupo in grupos
    ]
    cambios = codigos_con_su_anio([grupo.code.value for grupo in grupos], anios)
    if not cambios:
        return result, {}
    motivos: dict[int, str] = {}
    for indice, valor, nota in cambios:
        grupo = grupos[indice]
        grupos[indice] = replace(grupo, code=ResolutionCode(value=valor, raw=grupo.code.raw))
        motivos[min(grupo.page_numbers)] = nota
    return replace(result, groups=grupos), motivos


class ProcessDocument:
    """Read a PDF, decide who owns every page, and write one file per resolution."""

    def __init__(
        self,
        store: DocumentStore,
        pipeline: ClassificationPipeline,
        assembler: DocumentAssembler,
        grouping: GroupingEngine | None = None,
        inventory: InventoryStore | None = None,
        progress: ProgressReporter | None = None,
        control: RunControl | None = None,
        huellas: Callable[[Path], list[Huella]] | None = None,
        juez: JuezDeCosturas | None = None,
        motor_de_lectura=None,
        modo_certeza: str = "apagada",
    ) -> None:
        #: La lectura probabilística de las resoluciones manuscritas (2026-12-02).
        self._motor_de_lectura = motor_de_lectura
        self._modo_certeza = modo_certeza
        self._parametros: dict[int, list[dict]] = {}
        self._store = store
        self._pipeline = pipeline
        self._assembler = assembler
        self._grouping = grouping or GroupingEngine()
        self._inventory = inventory
        self._progress = progress or NullProgressReporter()
        self._control = control or NullRunControl()
        #: Con qué leer las huellas de un PDF para comprobar en el disco lo
        #: escrito; sin él no se comprueba.
        self._huellas = huellas
        #: Quién decide lo que el revisor deja fuera del margen: la IA, si se
        #: eligió «OCR + IA»; si no, nadie y va a revisión.
        self._juez = juez

    def execute(
        self,
        document: Path,
        destination: Path,
        source_name: str | None = None,
    ) -> ProcessingReport:
        """Split ``document`` into ``destination``.

        ``source_name`` is what the operator called the file. Uploads land on
        disk under a generated name, and an inventory that records that name
        instead of theirs cannot answer the only question it exists for: which
        document did this resolution come from.

        La planilla del documento no se escribe aquí: es un Excel, y la deja el
        worker junto a los PDF, por el mismo camino que las otras tres rutas.
        Por eso tampoco se anuncia «done»: lo dice el worker cuando de verdad
        no queda nada por escribir.
        """
        name = source_name or document.name
        source = self._store.open(document)
        try:
            classifications, stats = self._pipeline.classify(source)

            self._report(ProgressEvent(stage=Stage.GROUPING, page_count=source.page_count))
            result = self._grouping.group(classifications)
            # Las puntas de cada resolución (2026-12-01): donde una hoja cierra y
            # la siguiente abre otra resolución, ahí empieza otra, aunque su
            # número no se leyera, se repita o el OCR lo destrozara.
            from . import lo_leido

            leidas = {p: lo_leido.texto_de_la_hoja(source, p) for p in range(1, source.page_count + 1)}
            # Y lo que leyó cada lector de cada hoja: el corte mira la hoja entera (2026-12-11).
            de_cada_lector = {
                p: tuple(lectura.texto for lectura in lo_leido.lecturas(source, p) if getattr(lectura, "texto", ""))
                for p in range(1, source.page_count + 1)
            }
            result, por_las_puntas = _partido_por_las_puntas(result, leidas, set(stats.soportes), de_cada_lector)
            # El consecutivo de las resoluciones (el operador, 2026-12-02): en un
            # libro que va seguido, la que rompe el orden va anexa a la anterior.
            result, por_el_consecutivo = anexadas_por_el_consecutivo(result)
            # Y el número que el corte dejó sin su año: «0005» es la «005-1962» (2026-12-14).
            result, por_el_anio = _con_el_anio_que_falta(result, leidas)
            por_las_puntas = {**por_las_puntas, **por_el_consecutivo, **por_el_anio}
            result = self._describir_el_legajo(result, source)
            result = self._certeza_del_legajo(result, source)

            # Última oportunidad de parar antes de escribir: a partir de aquí
            # empiezan a aparecer archivos en la carpeta de destino.
            self._control.check()
            self._report(
                ProgressEvent(stage=Stage.ASSEMBLING, page_count=len(result.groups))
            )

            # El tramo que es igual para las cuatro rutas: describir cada
            # unidad, comprobar que ninguna página se pierde ni se repite,
            # escribir un PDF por unidad e inventariar lo que quedó en el disco.
            # Vivía aquí repetido, escrito de otra forma, y era la cuarta copia:
            # la que se quedaba fuera cada vez que un arreglo entraba por las
            # otras tres.
            #
            # Nada se escribe hasta que la cuenta de páginas cuadra -- lo
            # comprueba `entregar` antes de tocar el disco -- y el tipo de cada
            # unidad no cambia cómo se llama el archivo: una resolución se
            # nombra por su número, que es con lo que se la busca.
            # El revisor de cortes (2026-11-05): cada costura del legajo contra
            # lo que dice el papel -- el ARTÍCULO SEGUNDO que sigue al PRIMERO
            # en otra resolución --. Aquí señala y no mueve: cada resolución se
            # nombra por su número, que se leyó de su hoja.
            textos = {p: source.text_of(p) for p in range(1, source.page_count + 1)}
            revision, aviso_del_revisor = revisar_sin_romper(
                result, textos, PERFIL.patrones(textos), juez=self._juez
            )
            en_revision = self._build_review_queue(classifications, result, stats)
            entregado = entregar(
                result,
                origen=document,
                nombre=name,
                paginas=source.page_count,
                destino=Destino(directorio=destination),
                assembler=self._assembler,
                texto_de=source.text_of,
                en_revision=[item.page_number for item in en_revision]
                + [p for p, _ in (revision.en_revision if revision else ())]
                + list(por_las_puntas),
                estadisticas=self._describe(stats),
                huellas=self._huellas,
            )
            assembly = entregado.assembly
            review_queue = self._build_review_queue(
                classifications, result, stats, assembly.unwritable_pages
            ) + [ReviewItem(page_number=pagina, reason=motivo) for pagina, motivo in sorted(por_las_puntas.items())]

            # Dejar el resultado donde tiene que quedar. Corre después de que la
            # barra de páginas llegó al 100 % y tarda lo suyo, así que sin
            # anunciarlo el trabajo parece terminado y quieto. La etapa existía,
            # el front ya la sabía dibujar («Guardando el resultado») y nadie la
            # emitía nunca; éste es el tramo que describe.
            self._report(
                ProgressEvent(stage=Stage.DELIVERING, page_count=len(result.groups))
            )
            inventory = entregado.inventario
            inventory_path = (
                self._inventory.write(inventory, destination) if self._inventory else None
            )

            return ProcessingReport(
                document=document,
                document_name=name,
                page_count=source.page_count,
                grouping=entregado.agrupacion,
                classifications=classifications,
                outputs=list(assembly.outputs),
                review_queue=review_queue,
                stats=self._describe(stats),
                inventory=inventory,
                inventory_path=inventory_path,
                revision=revision,
                aviso_del_revisor=aviso_del_revisor,
                comprobacion=entregado.comprobacion,
                parametros_de_las_hojas=dict(self._parametros),
            )
        except Exception as error:  # noqa: BLE001 - re-raised after reporting
            self._report(
                ProgressEvent(
                    stage=Stage.FAILED,
                    failed=True,
                    detail=explicar(error),
                )
            )
            raise
        finally:
            source.close()

    def _report(self, event: ProgressEvent) -> None:
        try:
            self._progress.emit(event)
        except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
            # Se traga, pero deja rastro: un aviso que falla en silencio deja la
            # pantalla quieta y hace que un trabajo sano parezca colgado.
            logger.debug("el reportero de progreso falló, se sigue", exc_info=True)

    def _certeza_del_legajo(self, result: GroupingResult, source) -> GroupingResult:
        """El número y la fecha de cada resolución manuscrita con su porcentaje, y los parámetros de cada hoja (2026-12-02).

        En sombra: no cambia ningún número, fecha ni PDF. Arma el índice de cada
        hoja con lo que ya leyó cada familia (``lo_leido.lecturas``, sin pagar
        nada), busca los parámetros que anuncia cada hoja y juzga el orden de
        las fechas del libro entero (``juzgar_el_orden``). Un fallo deja el
        legajo como estaba.
        """
        self._parametros = {}
        if self._motor_de_lectura is None or self._modo_certeza == "apagada":
            return result
        try:
            return self._con_la_certeza(result, source)
        except Exception:  # noqa: BLE001 - la certeza es un extra: sin ella el legajo sigue igual
            logger.warning("no se pudo calcular la certeza de las resoluciones", exc_info=True)
            return result

    def _con_la_certeza(self, result: GroupingResult, source) -> GroupingResult:
        from datetime import date

        from ..domain.orden_de_las_fechas import juzgar_el_orden
        from . import lo_leido, modelos_en_uso
        from .certeza import certeza_del_acta, modo_del_campo
        from .certeza import como_dict as certeza_como_dict
        from .ports import OcrResult

        indices, por_familia = {}, {}
        for pagina in sorted({p for grupo in result.groups for p in grupo.page_numbers}):
            suyas = lo_leido.lecturas(source, pagina)
            if not suyas:
                continue
            leida = self._motor_de_lectura.leer(b"", OcrResult(text="", lecturas=suyas))
            indices[pagina], por_familia[pagina] = leida.indice, leida.lecturas
            if leida.parametros:
                self._parametros[pagina] = [hallado.como_dict() for hallado in leida.parametros]
        if not indices:
            return result

        def fecha_de(grupo) -> date | None:
            try:
                return date.fromisoformat(grupo.fecha) if grupo.fecha else None
            except ValueError:
                return None

        fechas = [fecha_de(grupo) for grupo in result.groups]
        juicios = juzgar_el_orden(fechas)
        adoptada = modelos_en_uso.activo("certeza")
        calibracion = getattr(adoptada, "modelo", None)
        grupos = []
        for grupo, fecha, juicio in zip(result.groups, fechas, juicios, strict=True):
            if not any(pagina in indices for pagina in grupo.page_numbers):
                grupos.append(grupo)
                continue
            hallado = re.match(r"^0*(\d{1,5})", grupo.code.value or "")
            decisiones = certeza_del_acta(
                nombre=None,
                fecha=fecha,
                numero=hallado.group(1) if hallado else None,
                examen=None,
                paginas=grupo.page_numbers,
                indices=indices,
                lecturas=por_familia,
                calibracion=calibracion,
                orden=juicio,
            )
            if not decisiones:
                grupos.append(grupo)
                continue
            certeza = certeza_como_dict(decisiones, modo=self._modo_certeza)
            for campo, dato in certeza["campos"].items():
                dato["modo"] = modo_del_campo(self._modo_certeza, campo, calibracion)
            grupos.append(replace(grupo, certeza=certeza))
        return replace(result, groups=grupos)

    @staticmethod
    def _describir_el_legajo(result: GroupingResult, source) -> GroupingResult:
        """Tipo y fecha de cada resolución del legajo, antes de que la entrega los ponga por sus páginas.

        Medido contra el inventario documental de la carpeta 3220 - 3259
        (2026-10-29): tipificadas por sus páginas, las resoluciones salían como
        la cédula o la declaración juramentada que llevan de soporte; y fechadas
        por la más reciente de sus páginas, con la fecha de un anexo -- 17 de
        50 bien --. Cada unidad es una resolución, se fecha por su fórmula de
        cierre en sus propias páginas y, si no se deja leer, por la serie.
        """
        from ..domain.hoja_compartida import texto_de_su_tramo
        from . import lo_leido

        fechas = []
        for grupo in result.groups:
            try:
                # La capa, o lo que se leyó de la hoja manuscrita: su fórmula de
                # cierre no está en la capa del escáner (2026-11-30).
                # De la hoja que comparte con otra resolución, sólo su tramo.
                paginas = [
                    texto_de_su_tramo(grupo.compartidas, grupo.code.value, numero, lo_leido.texto_de_la_hoja(source, numero))
                    for numero in grupo.page_numbers
                ]
            except Exception:  # noqa: BLE001 - la fecha es un dato más, no un requisito
                logger.debug("no se pudo leer %s para fecharlo", grupo.code.value, exc_info=True)
                paginas = []
            fechas.append(fecha_de_expedicion(paginas, numero=grupo.code.value))
        # El año mal leído de la mano, por el de su serie -- y fuera de los años
        # que el nombre del libro declara, siempre --, antes de completar las
        # que faltan (carpeta 13 de Medicina, 2026-11-30).
        rango = rango_de_anios_del_nombre(getattr(source, "nombre", "") or "")
        grupos = [
            replace(grupo, kind=TIPO_RESOLUCION, fecha=fecha.isoformat() if fecha else None)
            for grupo, fecha in zip(
                result.groups, completar_por_la_serie(fechas_con_el_anio_de_la_serie(fechas, rango)), strict=True
            )
        ]
        return replace(result, groups=grupos)

    @staticmethod
    def _build_review_queue(
        classifications: list[PageClassification],
        result: GroupingResult,
        stats: PipelineStats,
        unwritable_pages: dict[int, str] | None = None,
    ) -> list[ReviewItem]:
        # Reasons are shown to the operator verbatim, so they are written in the
        # language of the people who read them.
        quarantined = set(result.quarantine)
        items = [
            ReviewItem(page_number=page, reason="sin código de resolución antes de esta página")
            for page in result.quarantine
        ]
        items += [
            ReviewItem(page_number=page, reason=f"la página no pudo procesarse: {error}")
            for page, error in stats.failures.items()
            if page not in quarantined
        ]
        failed = set(stats.failures)
        # Sólo se llama a alguien cuando hay números que decidir.
        #
        # Una página que no se dejó leer no trae ningún número, así que no hay
        # ningún conflicto que resolver: hereda la resolución que venía abierta,
        # y en un expediente foliado a mano eso no es una suposición. El orden
        # de las páginas es el orden de los folios, de modo que una página sin
        # identificador entre el folio de una resolución y el siguiente
        # pertenece a esa resolución. Es la regla del archivo, dicha por el
        # operador: "si la página 1 tiene resolución y la página 2 es una
        # factura o una imagen sin texto y el folio es el 2, ya sabemos que
        # pertenece al pdf de la página 1".
        #
        # Las cinco que el libro 00072-00094 dejaba en revisión eran justo eso
        # -- la fotografía de un recibo de consignación de Davivienda mandado
        # por WhatsApp, dos comprobantes de pago del BBVA -- y la pantalla las
        # acusaba de "códigos de resolución en conflicto" cuando no traían ni un
        # número. Una cola llena de anexos correctamente archivados es una cola
        # que nadie mira.
        #
        # El número que la serie cambió dice cuál se leyó y cuál le dio la serie
        # (2026-12-04): quien revisa mira ese número en el papel, no la hoja entera.
        items += [
            ReviewItem(
                page_number=page.page_number,
                reason=stats.numero_por_la_serie.get(
                    page.page_number, "códigos de resolución en conflicto en la página"
                ),
            )
            for page in classifications
            if page.ambiguous
            and page.code is not None
            and page.page_number not in quarantined
            and page.page_number not in failed
        ]
        # A page the writer could not copy is the one review reason the operator
        # cannot infer from the output: the file exists and simply has less in it.
        items += [
            ReviewItem(
                page_number=page,
                reason=f"la página no pudo copiarse al PDF de salida: {error}",
            )
            for page, error in (unwritable_pages or {}).items()

        ]

        # Las páginas cuya capa de texto no correspondía a lo impreso NO entran
        # aquí, aunque la cuenta de ellas siga en el informe.
        #
        # Se probó a meterlas y estaba mal. En estos expedientes una capa de
        # texto que no se deja leer casi nunca es un defecto: es un anexo
        # escaneado -- un correo, un formato, la fotografía de una cédula -- o
        # la vuelta de un folio, que el archivo escanea por las dos caras y
        # marca con una "v" en la foliación a mano de la esquina superior
        # derecha. Son diecinueve páginas de doscientas veintidós en el libro
        # 00072-00094, todas normales, y ponerlas en la cola entierra las que
        # de verdad necesitan que alguien las mire.
        #
        # Una página sin identificador no es un problema por sí sola: pertenece
        # a la resolución que venía abierta y ahí es donde se archiva.
        return sorted(items, key=lambda item: item.page_number)

    @staticmethod
    def _describe(stats: PipelineStats) -> dict[str, object]:
        return stats.as_dict()
