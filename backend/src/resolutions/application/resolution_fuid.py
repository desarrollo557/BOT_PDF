"""Convierte las resoluciones agrupadas en filas del FUID.

El equivalente de `diploma_fuid` para el otro tipo de documento, y con las
mismas reglas del instructivo del formato. De una resolución se lee su número,
su asunto y la fecha con que se expidió -- «Dada en Cartagena de Indias, a los
dieciséis (16) días del mes de enero del año 2025» --; sin esa fórmula legible
las fechas extremas salen como N/A. Escribir ahí el año que aparece dentro del
número sería una fecha que nadie puede rastrear hasta el papel, y eso es
exactamente lo que el instructivo prohíbe.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable, Collection, Iterator, Sequence

from ..domain.asunto_de_la_resolucion import (
    LETRAS_DE_LA_ORDEN,
    LETRAS_DEL_ASUNTO,
    en_ortografia_normal,
    resumen_valido,
    seccion_del_resuelve,
)
from ..domain.fechas import fecha_de_expedicion
from ..domain.grouping import PageGroup
from ..domain.hoja_compartida import texto_de_su_tramo
from ..domain.serie_del_legajo import es_de_las_previas
from ..domain.title import lo_que_resuelve
from .fuid import NO_APLICA, VACIO, FuidRow, Ubicacion

logger = logging.getLogger(__name__)


def asunto(group: PageGroup, resuelve: str | None = None, *, nombre_del_archivo: str = "") -> str:
    """«RESOLUCION 030-2010 - Conformar el comité de investigación de la Facultad…».

    El número y lo que ordena su RESUELVE (el operador, 2026-11-03: «Asunto:
    RESOLUCION + RESUELVE»). El rótulo va en mayúsculas y lo que resuelve en la
    ortografía de siempre, como el resumen de las actas del mismo FUID (el
    operador, 2026-12-02: «que esté todo el inventario estandarizado»,
    ``en_ortografia_normal``). Si el RESUELVE no se dejó leer, el título del
    encabezado («Por medio de la cual se fija…»): una fila que dijera sólo el
    número no distingue la 00006 de la 00007.

    Las hojas de antes de la primera resolución (``es_de_las_previas``) no son
    una resolución: su asunto es el título que imprimen -- «SOLICITUD DE
    EXAMEN» -- o, si no imprimen ninguno o sólo el membrete, «PORTADA»
    (``nombre_de_las_previas``, 2026-12-14). Nunca con sus páginas: nada
    lleva «PAGINAS» en el nombre (2026-12-11).
    """
    if es_de_las_previas(group.code.value):
        crudo = group.code.raw if not es_de_las_previas(group.code.raw or "") else ""
        return nombre_de_las_previas(group.title or crudo)
    rotulo = f"RESOLUCION {group.code.value}".upper()
    if resuelve:
        return f"{rotulo} - {resuelve}"
    # Con el título, la misma forma que con lo que resuelve: «RESOLUCION NNN -
    # …», el estándar único de la UdeC (2026-11-27), en la misma ortografía.
    titulo = en_ortografia_normal((group.title or "").strip())
    return f"{rotulo} - {titulo}" if titulo else rotulo


#: Lo que imprime el membrete y no dice qué es el papel: «UNIVERSIDAD DE CARTAGENA».
_SOLO_EL_MEMBRETE = re.compile(
    r"^(?:(?:REPUBLICA|COLOMBIA|UNIVERSIDAD|FACULTAD|DE|DEL|LA|EL|Y|CARTAGENA|BOLIVAR|MEDICINA|CONSEJO|DIRECTIVO"
    r"|SECRETARIA|DECANATURA|RECTORIA)\s*)+$"
)
#: Lo que son las hojas de antes de la primera resolución si no imprimen un título.
PORTADA = "PORTADA"


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").upper()


def nombre_de_las_previas(titulo: str | None) -> str:
    """El nombre de las hojas de antes de la primera resolución: su título impreso, o «PORTADA».

    El operador, 2026-12-14: «01_UPD3859691 RESOLUCION N 1 AL 24 1951 1963
    PAGINAS 1-3» -- el nombre de la carpeta con sus páginas -- no sigue el
    estándar, y desde el 2026-12-11 nada lleva «PAGINAS» en el nombre. Son
    una sola por legajo y van primero: su título impreso -- «SOLICITUD DE
    EXAMEN» -- las nombra; sin título, o con sólo el membrete, son su portada.
    """
    limpio = " ".join(re.sub(r"[^A-Z0-9 ]", " ", _plano(titulo or "")).split())
    if not limpio or _SOLO_EL_MEMBRETE.match(limpio):
        return PORTADA
    return limpio


def nombre_del_pdf(group: PageGroup, *, nombre_del_archivo: str = "") -> str:
    """«RESOLUCION 007-1998»: el nombre del PDF de una resolución, su número y nada más.

    El operador, 2026-11-30, al ver «01_RESOLUCION 001-1924 - LAMENTASE
    PROFUNDAMENTE LA MUERTE DEL SEÑOR…»: «no quiero frases en el nombre de los
    archivos en ninguno… seguir el estándar que llevábamos». Lo que resuelve va
    en el asunto de su fila del FUID (``asunto_del_grupo``); el PDF se busca por
    su número, que es único en el legajo. Las hojas de antes de la primera
    resolución, como su asunto: su título impreso o sus páginas.
    """
    if es_de_las_previas(group.code.value):
        return asunto(group, None, nombre_del_archivo=nombre_del_archivo)
    return f"RESOLUCION {group.code.value}".upper()


#: Lo que lleva detrás el PDF de la misma hoja escaneada dos veces, y el de la resolución tachada.
COPIA = "COPIA"
ANULADA = "ANULADA"


def fecha_del_grupo(group: PageGroup, texto_de: Callable[[int], str] | None = None) -> str:
    """La fecha de la resolución en DD/MM/AAAA, como va a su fila del FUID; N/A si no se leyó.

    La de su fórmula de cierre aunque el OCR la haya dañado, antes que la de la serie.
    """
    if texto_de is not None and not es_de_las_previas(group.code.value):
        return _con_la_formula_de_su_papel(group, texto_de) or fecha_de_la_fila(group)
    return fecha_de_la_fila(group)


def nombres_sin_repetir(
    groups: Sequence[PageGroup],
    nombres: Sequence[str | None],
    *,
    fecha_de: Callable[[PageGroup], str],
    misma_hoja: Callable[[int, int], bool] | None = None,
    anulada: Callable[[int], bool | None] | None = None,
    documento: str | None = None,
) -> list[str | None]:
    """Los nombres de los PDF, con lo que distingue a las resoluciones que repiten número en el legajo.

    El operador, 2026-12-15, ante los 45 números repetidos de la carpeta 13 de
    Medicina: «corrige los repetidos de las resoluciones anuladas y las copias».
    En el papel, un número repetido es una de tres cosas, y cada una se dice:

    * **La misma hoja escaneada dos veces** (``misma_hoja`` sobre la primera
      página de cada una): la segunda, «RESOLUCION 360-1950 - COPIA»
      (UPD3859690, folio 280 en las dos).
    * **La anulada y su copia en limpio** (``anulada``, la IA que mira la hoja
      entera, como en las actas de consejo): la tachada, «… - ANULADA»
      (UPD3859709, 015-1964).
    * **Dos resoluciones con el mismo número**: dos órganos con su serie, un
      número repetido por el secretario (UPD3859716, 038-1946 del 24 de abril
      y del 2 de mayo). Cada una con su fecha, «RESOLUCION 038-1946 -
      24-04-1946», si las fechas las distinguen.

    Lo que ni así se distingue queda como estaba y se dice: la puerta del
    estándar lo lleva a Revisión. Nunca se inventa: sin la IA no hay anulada,
    y sin fecha leída no hay fecha.
    """
    resultado = list(nombres)
    por_nombre: dict[str, list[int]] = {}
    for indice, (group, nombre) in enumerate(zip(groups, nombres, strict=True)):
        if nombre and group.page_numbers and not es_de_las_previas(group.code.value):
            por_nombre.setdefault(" ".join(nombre.upper().split()), []).append(indice)
    for indices in (i for i in por_nombre.values() if len(i) > 1):
        nombre = resultado[indices[0]] or ""
        originales: list[int] = []
        for indice in indices:
            primera = groups[indice].page_numbers[0]
            if misma_hoja is not None and any(misma_hoja(groups[o].page_numbers[0], primera) for o in originales):
                resultado[indice] = f"{nombre} - {COPIA}"
                logger.info("%s: «%s» en la página %s es la misma hoja escaneada otra vez", documento or "documento", nombre, primera)
                continue
            originales.append(indice)
        if len(originales) < 2:
            continue
        if _con_su_fecha(originales, groups, resultado, nombre, fecha_de):
            continue
        # La fecha no las distingue -- la anulada se reescribe el mismo día --:
        # sólo entonces se le pregunta a la IA, hoja por hoja.
        tachadas = {i for i in originales if anulada is not None and anulada(groups[i].page_numbers[0]) is True}
        if tachadas and len(tachadas) < len(originales):
            for indice in tachadas:
                resultado[indice] = f"{nombre} - {ANULADA}"
            vigentes = [i for i in originales if i not in tachadas]
            if len(vigentes) < 2 or _con_su_fecha(vigentes, groups, resultado, nombre, fecha_de):
                continue
        logger.warning(
            "%s: «%s» lo llevan resoluciones que ni la hoja ni la fecha distinguen: revíselas en el papel",
            documento or "documento",
            nombre,
        )
    return resultado


def _con_su_fecha(
    indices: Sequence[int],
    groups: Sequence[PageGroup],
    resultado: list[str | None],
    nombre: str,
    fecha_de: Callable[[PageGroup], str],
) -> bool:
    """Cada una con su fecha, «RESOLUCION 038-1946 - 24-04-1946», si todas se leyeron y son distintas."""
    fechas = {i: fecha_de(groups[i]).replace("/", "-") for i in indices}
    leidas = [f for f in fechas.values() if re.fullmatch(r"\d{2}-\d{2}-\d{4}", f)]
    if len(leidas) < len(indices) or len(set(leidas)) < len(leidas):
        return False
    for indice in indices:
        resultado[indice] = f"{nombre} - {fechas[indice]}"
    return True


def asunto_del_grupo(
    group: PageGroup,
    texto_de: Callable[[int], str] | None,
    *,
    nombre_del_archivo: str = "",
    resumen: str | None = None,
    conocidas: Collection[str] = (),
) -> str:
    """El asunto de la fila de ``group``, leído de sus páginas: «RESOLUCION NNN-AAAA - lo que resuelve».

    Con el ``resumen`` de lo que resuelve, si la IA lo escribió y es válido
    (``resumenes_del_resuelve``); si no, lo que ordena su artículo primero,
    entero y en la ortografía de siempre (2026-12-02). Sólo el asunto del FUID:
    el nombre del PDF es su número, sin frases (``nombre_del_pdf``, 2026-11-30).
    """
    if resumen:
        return asunto(group, resumen, nombre_del_archivo=nombre_del_archivo)
    resuelve = (
        lo_que_resuelve(_textos(group, texto_de), max_length=LETRAS_DEL_ASUNTO)
        if texto_de is not None and not es_de_las_previas(group.code.value)
        else None
    )
    return asunto(group, en_ortografia_normal(resuelve, conocidas), nombre_del_archivo=nombre_del_archivo)


#: Cuántas resoluciones se resumen a la vez con la IA.
RESUMENES_A_LA_VEZ = 8


def clave_del_grupo(group: PageGroup) -> tuple[str, int | None]:
    """Con qué se reconoce una resolución del legajo: su número y su primera página."""
    return group.code.value, group.page_numbers[0] if group.page_numbers else None


def resumenes_del_resuelve(
    groups: Sequence[PageGroup],
    texto_de: Callable[[int], str],
    resumir: Callable[[str], str],
    *,
    cuales: Callable[[PageGroup], bool] = lambda _grupo: True,
) -> dict[tuple[str, int | None], str]:
    """El resumen de lo que resuelve cada resolución, escrito por la IA y comprobado contra su papel.

    El operador, 2026-12-02, sobre las resoluciones manuscritas: «sacar el
    resuelve y un resumen, pero manteniendo el estándar ortográfico». La IA
    lee del RESUELVE a la fórmula de cierre (``seccion_del_resuelve``) y su
    resumen sólo entra si está en la ortografía de siempre, entero y con los
    nombres que dice el papel (``resumen_valido``). Las que no, llevan su
    artículo primero. Un fallo de la IA no tumba la fila: queda sin resumen.
    """
    pendientes: list[tuple[tuple[str, int | None], list[str], str]] = []
    for group in groups:
        if es_de_las_previas(group.code.value) or not cuales(group):
            continue
        paginas = list(_textos(group, texto_de))
        seccion = seccion_del_resuelve(paginas)
        if len(seccion) >= LETRAS_DE_LA_ORDEN:
            pendientes.append((clave_del_grupo(group), paginas, seccion))

    def uno(pendiente: tuple[tuple[str, int | None], list[str], str]) -> tuple[tuple[str, int | None], str | None]:
        clave, paginas, seccion = pendiente
        try:
            return clave, resumen_valido(resumir(seccion), paginas)
        except Exception:  # noqa: BLE001 - sin resumen, su artículo primero
            logger.warning("no se pudo resumir lo que resuelve la %s", clave[0], exc_info=True)
            return clave, None

    if not pendientes:
        return {}
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=min(RESUMENES_A_LA_VEZ, len(pendientes))) as hilos:
        return {clave: resumen for clave, resumen in hilos.map(uno, pendientes) if resumen}


def _textos(group: PageGroup, texto_de: Callable[[int], str]) -> Iterator[str]:
    """El texto de cada página de la resolución, uno a uno: se para en el primer RESUELVE.

    De la hoja que comparte con otra resolución del libro, sólo su tramo: el
    Resuelve y la fecha de la vecina no son los suyos (2026-11-30).
    """
    for numero in group.page_numbers:
        try:
            yield texto_de_su_tramo(group.compartidas, group.code.value, numero, texto_de(numero))
        except Exception:  # noqa: BLE001 - el asunto es un dato más, no un requisito
            logger.debug("no se pudo leer la página %s", numero, exc_info=True)


def fecha_de_la_fila(group: PageGroup) -> str:
    """La fecha de la unidad en DD/MM/AAAA, o N/A si no se leyó."""
    partes = (group.fecha or "").split("-")
    if len(partes) != 3 or not all(p.isdigit() for p in partes):
        return NO_APLICA
    anio, mes, dia = partes
    return f"{dia}/{mes}/{anio}"


#: «Dada» y lo que el OCR hizo del «en Cartagena» hasta «a los»: «Dada^jBRDartagena
#: a los 14 días…», «Dada enjigrtagena a los…» (decanatura de Odontología,
#: 2026-11-27). Con la fórmula así no se leía la fecha y la fila tomaba la de
#: su vecina en la serie: el día equivocado.
_DADA_DANADA = re.compile(r"\b(Dad[ao])\b[^\n]{0,30}?(?=\ba\s*los\b)", re.IGNORECASE)


def _con_la_formula_de_su_papel(group: PageGroup, texto_de: Callable[[int], str]) -> str | None:
    """La fecha de la fórmula de cierre de la resolución con el «en Cartagena» destrozado, o ``None``.

    Sólo cuando la fórmula tal cual no se deja leer: entonces la fecha de la
    unidad vino de la serie (``completar_por_la_serie``) y la del papel, aunque
    dañada, es mejor.
    """
    textos = list(_textos(group, texto_de))
    numero = group.code.value[:3] if group.code.value[:3].isdigit() else None
    if fecha_de_expedicion(textos, numero=numero) is not None:
        return None
    reparados = [_DADA_DANADA.sub(lambda m: f"{m.group(1)} en Cartagena, ", texto) for texto in textos]
    fecha = fecha_de_expedicion(reparados, numero=numero)
    return fecha.strftime("%d/%m/%Y") if fecha else None


def filas_de_resoluciones(
    groups: Sequence[PageGroup],
    *,
    nombre_del_archivo: str,
    ubicacion: Ubicacion | None = None,
    desde: int = 1,
    texto_de: Callable[[int], str] | None = None,
    resumenes: dict[tuple[str, int | None], str] | None = None,
    conocidas: Collection[str] = (),
) -> list[FuidRow]:
    """Una fila por resolución, en el orden en que aparecen en el documento.

    ``texto_de`` da el texto de una página; con él, el asunto lleva lo que
    ordena el RESUELVE (``lo_que_resuelve``). Con ``resumenes`` -- de
    ``resumenes_del_resuelve`` --, el resumen de la IA de cada una que lo tenga.
    """
    donde = ubicacion or Ubicacion()
    upd = donde.carpeta_de(nombre_del_archivo)

    def numero(group: PageGroup) -> str:
        # Las hojas previas no tienen número: no se inventa uno. D/E vacíos (lo pide el operador para FUID limpio).
        return VACIO if es_de_las_previas(group.code.value) else group.code.value

    def fecha(group: PageGroup) -> str:
        return fecha_del_grupo(group, texto_de)

    return [
        FuidRow(
            orden=desde + desplazamiento,
            codigo_trd=donde.codigo_trd,
            asunto=asunto_del_grupo(
                group,
                texto_de,
                nombre_del_archivo=nombre_del_archivo,
                resumen=(resumenes or {}).get(clave_del_grupo(group)),
                conocidas=conocidas,
            ),
            # El número de la resolución es el número de identificación de la
            # unidad documental, que es lo que el instructivo pide en esta
            # columna. En un legajo de facultad, con su año: «007-1998».
            consecutivo_inicial=numero(group),
            # Por dónde empieza esta resolución, que es la costura con la que la
            # fila se vuelve a encontrar con el archivo que se escribió de ella.
            pagina_inicial=group.page_numbers[0] if group.page_numbers else None,
            # La resolución es una sola unidad: empieza y termina en su número.
            consecutivo_final=numero(group),
            # Expedida un día concreto: la misma en las dos.
            fecha_inicial=fecha(group),
            fecha_final=fecha(group),
            caja=donde.caja_de(nombre_del_archivo),
            carpeta=upd,
            tomo=NO_APLICA,
            otro=donde.otro,
            # Aquí sí es un recuento y no una constante: una resolución ocupa
            # las páginas que ocupe.
            folios=group.size,
            folios_siar=group.size,
            soporte=NO_APLICA,
            frecuencia=NO_APLICA,
            notas=(
                f"Páginas {group.page_numbers[0]} a {group.page_numbers[-1]} "
                "del documento de origen"
            ),
        )
        for desplazamiento, group in enumerate(groups)
    ]
