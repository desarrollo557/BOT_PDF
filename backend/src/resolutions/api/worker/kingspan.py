"""Inventario Kingspan: el FUID oficial de la UPD, una fila por asunto.

Se elige como plantilla de la caja de correspondencia. Cada PDF es una UPD -- un
paquete de documentos con su sticker -- y lo que se entrega es su fila en el
inventario oficial de Kingspan (F-PSD-001, hoja «FUID», datos desde la fila 7),
escrita sobre la plantilla oficial con su logo y su formato.

La regla de la fila vive en el dominio (`domain/kingspan.py`); aquí se lee el
PDF, se pide el OCR donde la capa de texto no alcanza y se escribe la planilla.

De dónde sale cada columna:

- ASUNTO, DESDE, HASTA, INICIAL y FINAL, del papel.
- CAJA, de la carpeta de la caja en la ruta («100C000235»); UPD, del nombre del
  archivo («UPD3869754.pdf»).
- ENTIDAD REMITENTE y ENTIDAD PRODUCTORA, fijas: KINGSPAN SAS.
- OFICINA PRODUCTORA y OBJETO, los fijos del oficial, salvo que los ajustes
  digan otra cosa.
- No. ACTA DE TRANSFERENCIA, la que el operador eligió en el asistente.
- FECHA DE INVENTARIO, el día en que corre.
- Lo que el sistema no puede saber -- quién lo elaboró, la fecha de
  transferencia, el tomo, los folios, las notas -- sale N/A, como en el oficial.
  No se saca de fechas sueltas del texto: eso sería inventarlo.
"""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import openpyxl

from ...adapters.fuid_psd001 import FuidPsd001
from ...adapters.huellas_pdf import huellas_de
from ...application.entrega import comprobar_archivos
from ...application.fuid import upd_del_archivo
from ...application.perfiles_de_revision import perfil_de
from ...application.ports import Band
from ...application.progress import ProgressEvent, Stage
from ...application.revisor_de_cortes import anotar_en_el_informe, revisar_sin_romper
from ...domain.ficha import fichar
from ...domain.grouping import GroupingResult, PageGroup
from ...domain.kingspan import (
    ACTAS_DE_TRANSFERENCIA,
    ENTIDAD,
    FECHAS_DE_TRANSFERENCIA,
    NO_APLICA,
    Documento,
    FilaKingspan,
    documento_de,
    filas_de,
)
from ...domain.resolution_code import ResolutionCode
from .taller import Taller

logger = logging.getLogger(__name__)

#: El perfil con que el agente revisor mira una UPD (``perfiles_de_revision``).
PERFIL = perfil_de("kingspan")

#: Cómo se llama el libro que se deja junto a los PDF.
INVENTORY_SUFFIX = "_INVENTARIO_KINGSPAN.xlsx"

#: La plantilla: el inventario oficial de Kingspan sin sus filas.
PLANTILLA = Path(__file__).resolve().parents[2] / "assets" / "fuid-kingspan.xlsx"
HOJA = "FUID"
PRIMERA_FILA = 7

#: Los valores fijos del oficial en todas sus filas recientes.
OFICINA_PRODUCTORA = "CONTABILIDAD"
OBJETO = "TRANSFERENCIA PRIMARIA"

#: La franja de la página donde va el encabezado: «Número» y «Fecha».
ENCABEZADO = Band(0.0, 0.0, 1.0, 0.30)

#: Lo que delata un encabezado emitido por el sistema contable de Kingspan. Una
#: página que lo trae y cuyo número no se leyó es la que merece OCR: la capa de
#: texto de estos escaneos perdió el número de algunas notas (páginas 106 y 316
#: de la UPD3869754) y Tesseract lo recupera de la franja de arriba. Mirar sólo
#: éstas, y no todas, es lo que separa leer una UPD en segundos de leerla en
#: cinco minutos: medido, el OCR de las 330 páginas restantes no encontró nada.
_PISTAS_DE_ENCABEZADO = (
    "NOTA INTERNA",
    "COMPROBANTE",
    "RECIBO DE CAJA",
    "RECIBOS DE CAJA",
    "NOTA DE AJUSTE",
    "NOTA BANCARIA",
    "NOTAS BANCARIAS",
    "RECLASIFICACIONES",
    "ORDEN DE SERVICIO",
    "DOCUMENTO SOPORTE",
)


def _merece_ocr(texto: str) -> bool:
    if not texto.strip():
        return True
    mayusculas = texto.upper()
    return any(pista in mayusculas for pista in _PISTAS_DE_ENCABEZADO) and "MERO" in mayusculas


def _leer(
    taller: Taller, source, releidas: dict[int, list[str]] | None = None
) -> tuple[list[str], list[Documento], int]:
    """El texto de cada página y los documentos que abren alguna, en orden.

    ``releidas`` guarda lo que el OCR leyó de la franja del encabezado de una
    página que sí traía capa: es el papel donde está la fecha del documento, y
    el revisor de fechas la busca ahí sin volver a leerla (2026-11-10).
    """
    textos: list[str] = []
    documentos: list[Documento] = []
    ocr_usado = 0
    ocr = None
    total = source.page_count

    for pagina in range(1, total + 1):
        taller.control.check()
        taller.progress.emit(
            ProgressEvent(
                stage=Stage.IDENTIFYING,
                done=pagina - 1,
                total=total,
                detail=f"leyendo página {pagina} de {total}",
            )
        )
        try:
            texto = source.text_of(pagina)
        except Exception as error:  # noqa: BLE001 - una hoja ilegible no tumba el trabajo
            logger.debug("no se pudo leer la página %s: %s", pagina, error)
            texto = ""

        documento = documento_de(texto, pagina)
        if documento is None and _merece_ocr(texto):
            # Sin capa de texto se lee la página entera; con capa pero sin
            # número, sólo la franja del encabezado, que es donde está.
            banda = None if not texto.strip() else ENCABEZADO
            try:
                ocr = ocr or taller.ocr()
                leido = ocr.read(source.render(pagina, banda, dpi=300)).text
                ocr_usado += 1
                documento = documento_de(leido, pagina)
                if not texto.strip():
                    texto = leido
                elif releidas is not None and leido:
                    releidas.setdefault(pagina, []).append(leido)
            except Exception as error:  # noqa: BLE001 - el OCR es una ayuda, no un requisito
                logger.warning("el OCR de la página %s falló: %s", pagina, error)

        textos.append(texto)
        if documento is not None:
            documentos.append(documento)
    return textos, documentos, ocr_usado


def _confirmar(
    taller: Taller, source, documentos: list[Documento], releidas: dict[int, list[str]] | None = None
) -> tuple[list[Documento], dict[str, list[str]], int]:
    """Relee en la imagen los documentos que van al inventario y corrige la capa.

    La capa de texto de estos escaneos es un OCR viejo y a veces cambia una
    cifra: en la UPD3869754 la página 107 dice «001-NI-00014346» y la capa
    traía 14345. Dentro del rango no se nota, pero en una punta cambiaría el
    DESDE o el HASTA sin que nadie lo viera. Por eso se releen con Tesseract,
    sobre la franja del encabezado, los que salen escritos: las dos puntas de
    cada serie y los que quedan fuera del rango. Son unas pocas páginas por UPD.

    Si las dos lecturas no coinciden manda la de la imagen, y se anota para que
    alguien lo mire con el papel delante. Si Tesseract no lee nada, se queda la
    de la capa: no es una contradicción, es una lectura que falta.

    Lo releído queda en ``releidas``, si se pasa: el revisor de fechas busca
    ahí la fecha de cada punta sin releerla (2026-11-10).
    """
    a_releer: dict[int, Documento] = {}
    for fila in filas_de(documentos):
        if not fila.documentos:
            continue
        puntas = {fila.documentos[0], fila.documentos[-1]}
        desde = min(documento.numero for documento in puntas)
        hasta = max(documento.numero for documento in puntas)
        for documento in fila.documentos:
            if documento in puntas or not desde <= documento.numero <= hasta:
                a_releer[documento.pagina] = documento
    if not a_releer:
        return documentos, {}, 0

    ocr = taller.ocr()
    corregidos: dict[int, Documento] = {}
    notas: dict[str, list[str]] = {}
    for pagina, documento in sorted(a_releer.items()):
        taller.control.check()
        try:
            franja = ocr.read(source.render(pagina, ENCABEZADO, dpi=300)).text
            if releidas is not None and franja:
                releidas.setdefault(pagina, []).append(franja)
            leido = documento_de(franja, pagina)
        except Exception as error:  # noqa: BLE001 - confirmar es una ayuda, no un requisito
            logger.warning("no se pudo releer la página %s: %s", pagina, error)
            continue
        if leido is None or leido.serie != documento.serie:
            continue
        if (leido.numero, leido.fecha) == (documento.numero, documento.fecha):
            continue
        corregido = Documento(
            pagina=pagina,
            serie=documento.serie,
            numero=leido.numero,
            fecha=leido.fecha or documento.fecha,
        )
        corregidos[pagina] = corregido
        notas.setdefault(documento.serie, []).append(
            f"verificar p.{pagina}: la imagen dice {corregido.codigo}"
            f"{' del ' + corregido.fecha.strftime('%d/%m/%Y') if corregido.fecha else ''}"
            f" y el texto del escaneo {documento.codigo}"
        )
    return [corregidos.get(d.pagina, d) for d in documentos], notas, len(a_releer)


def _asegurar_las_fechas(
    filas: list[FilaKingspan], textos: list[str], releidas: dict[int, list[str]], taller: Taller
) -> tuple[list[FilaKingspan], dict]:
    """El revisor de fechas sobre cada fila de la UPD, antes de escribirla; devuelve las filas y lo anotado.

    Lo pidió el operador el 2026-11-10: «estar muy seguro de cada fecha en cada
    documento». En Kingspan la fecha inicial es la del documento DESDE y la
    final la del HASTA -- cada punta conserva la suya, aunque la final sea
    anterior: el oficial trae 65 filas así --, así que se revisa **cada punta
    como el documento que es**, contra su hoja (la capa, o el OCR que la
    sustituyó) y la franja del encabezado que se releyó: nada se relee aquí. La
    fila sin documentos numerados va de punta a punta del archivo, contra todo
    él. Lo corregido va a la fila; su porqué, a los avisos y lo dudoso a
    Revisión, por el informe -- no a ``fila.notas``, que también acaba en los
    avisos y lo diría dos veces; la columna NOTAS es del archivista --. Un fallo
    deja la fila como estaba.
    """
    from ...application.control import Cancelled
    from ...application.revisor_de_fechas import CORREGIDA
    from ...domain.fechas_extremas import EXTREMOS, fechas_de_un_par
    from .fechas_aseguradas import (
        con_lo_que_leyeron,
        juez_del_trabajo,
        regla_de,
        revisar_y_anotar,
    )

    aparte: dict = {}
    regla = regla_de("kingspan", EXTREMOS)
    juez = juez_del_trabajo(taller)

    def papel(paginas) -> list[str]:
        suyo: list[str] = []
        for pagina in paginas:
            if 1 <= pagina <= len(textos):
                suyo.append(con_lo_que_leyeron(textos[pagina - 1]))
            suyo.extend(con_lo_que_leyeron(t) for t in releidas.get(pagina, ()))
        return suyo

    aseguradas: list[FilaKingspan] = []
    # «Detener» entre una fila y la siguiente (la revisión adversarial, 2026-11-10).
    control = getattr(taller, "control", None)
    for fila in filas:
        if control is not None:
            control.check()
        try:
            if fila.documentos:
                puntas = {d.codigo: d for d in fila.documentos}
                for codigo in dict.fromkeys((fila.desde, fila.hasta)):
                    documento = puntas.get(codigo)
                    if documento is None:
                        continue
                    revisadas = revisar_y_anotar(
                        aparte,
                        documento.codigo,
                        documento.pagina,
                        fechas_de_un_par(documento.fecha, documento.fecha),
                        papel([documento.pagina]),
                        regla=regla,
                        juez=juez,
                        una_sola=True,
                    )
                    if revisadas is None:
                        continue
                    if revisadas.estado == CORREGIDA and revisadas.inicial:
                        if codigo == fila.desde:
                            fila = replace(fila, fecha_inicial=revisadas.inicial)
                        if codigo == fila.hasta:
                            fila = replace(fila, fecha_final=revisadas.inicial)
            else:
                revisadas = revisar_y_anotar(
                    aparte,
                    fila.asunto,
                    1,
                    fechas_de_un_par(fila.fecha_inicial, fila.fecha_final),
                    papel(range(1, len(textos) + 1)),
                    regla=regla,
                    juez=juez,
                )
                if revisadas is not None and revisadas.estado == CORREGIDA:
                    fila = replace(fila, fecha_inicial=revisadas.inicial, fecha_final=revisadas.final)
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - el revisor no tumba la UPD: la fila queda como estaba
            logger.warning("el revisor de fechas falló en la fila %s; queda como estaba", fila.asunto, exc_info=True)
        aseguradas.append(fila)
    return aseguradas, aparte


def _sin_numeros(textos: list[str]) -> FilaKingspan:
    """La fila de una UPD sin documentos numerados: conciliaciones, cartas, formatos.

    El asunto sale del título impreso y las fechas de punta a punta del
    archivo, como en el inventario de un PDF entero.
    """
    ficha = fichar(textos)
    notas = []
    if ficha.asunto is None:
        notas.append("no se pudo leer el encabezado")
    if not ficha.esta_fechada:
        notas.append("no se encontró ninguna fecha en el documento")
    return FilaKingspan(
        asunto=ficha.asunto or "DOCUMENTO SIN IDENTIFICAR",
        fecha_inicial=ficha.fecha_inicial,
        fecha_final=ficha.fecha_final,
        notas="; ".join(notas),
    )


def _caja(taller: Taller, origen: dict | None = None) -> str:
    """La caja: el nombre de la carpeta donde está el PDF, se llame como se llame.

    Lo dijo el operador el 2026-10-26: «la caja será el nombre de la carpeta en
    la que se encontrarán los PDF». En una corrida el PDF llega con su ruta
    desde la carpeta elegida: «100C000235/UPD3869754.pdf» está en la carpeta
    100C000235. Si llega sin carpeta -- el operador eligió la de la caja y los
    PDF están sueltos dentro --, la caja es la carpeta elegida. Una subida
    suelta no viene de ninguna carpeta y sale N/A.
    """
    partes = [parte for parte in re.split(r"[\\/]", taller.name or "") if parte.strip()]
    if len(partes) > 1:
        return partes[-2].strip()
    if origen and origen.get("tipo") == "carpeta" and str(origen.get("nombre") or "").strip():
        return Path(str(origen["nombre"]).strip()).name or str(origen["nombre"]).strip()
    return NO_APLICA


def _serie(fila: FilaKingspan) -> str | None:
    return fila.documentos[0].serie if fila.documentos else None


def _upd(nombre: str) -> str:
    """El UPD como lo escribe el oficial: «UPD3869754»."""
    numero = upd_del_archivo(nombre)
    return f"UPD{numero}" if numero != NO_APLICA else NO_APLICA


def celdas_kingspan(
    fila: FilaKingspan,
    *,
    orden: int,
    caja: str,
    upd: str,
    settings: dict,
    inventariado: date,
    acta: str | None = None,
) -> list[object]:
    """Los valores de la fila en las columnas A a AA del formato."""

    def ajuste(clave: str, por_omision: str) -> str:
        return settings.get(clave) or por_omision

    return [
        orden,                                                   # A  N° ORDEN
        NO_APLICA,                                               # B  CÓDIGO
        ENTIDAD,                                                 # C  ENTIDAD REMITENTE
        ENTIDAD,                                                 # D  ENTIDAD PRODUCTORA
        NO_APLICA,                                               # E  UNIDAD ADMINISTRATIVA
        ajuste("fuid_oficina", OFICINA_PRODUCTORA),              # F  OFICINA PRODUCTORA
        ajuste("fuid_objeto", OBJETO),                           # G  OBJETO
        NO_APLICA,                                               # H  SERIE
        NO_APLICA,                                               # I  SUBSERIE
        fila.asunto,                                             # J  ASUNTO
        fila.desde,                                              # K  DESDE
        fila.hasta,                                              # L  HASTA
        fila.fecha_inicial or NO_APLICA,                         # M  INICIAL
        fila.fecha_final or NO_APLICA,                           # N  FINAL
        caja,                                                    # O  CAJA
        upd,                                                     # P  UPD
        NO_APLICA,                                               # Q  TOMO
        NO_APLICA,                                               # R  OTRO
        NO_APLICA,                                               # S  CAJA INTERNA
        NO_APLICA,                                               # T  FOLIOS
        NO_APLICA,                                               # U  SOPORTE
        NO_APLICA,                                               # V  FRECUENCIA
        # Las notas del archivo son del archivista, como en el oficial: lo que
        # el bot encuentra para revisar va a los avisos del trabajo, no aquí.
        NO_APLICA,                                               # W  NOTAS
        ajuste("fuid_elaborado_por", NO_APLICA),                 # X  ELABORADO POR
        inventariado,                                            # Y  FECHA DE INVENTARIO
        acta or NO_APLICA,                                       # Z  No. ACTA DE TRANSFERENCIA
        FECHAS_DE_TRANSFERENCIA.get(acta or "", NO_APLICA),      # AA FECHA DE TRANSFERENCIA
    ]


def escritor() -> FuidPsd001:
    return FuidPsd001(PLANTILLA, hoja=HOJA, primera_fila=PRIMERA_FILA, formato_de_la_plantilla=True)


def _tramos(filas: list[FilaKingspan], total: int) -> list[tuple[str, int, int]]:
    """El archivo de cada documento numerado de la UPD y sus páginas, de la primera a la última.

    Cada documento empieza en su página y se queda con todo lo que viene hasta el
    siguiente documento numerado: las facturas y causaciones grapadas detrás son
    suyas. Lo que haya antes del primero -- la portada -- va con el primero.

    Con todos los documentos de la UPD a la vez, no fila por fila: con dos
    series parejas -- dos filas -- el último de la primera llegaba hasta el
    final del PDF y se llevaba también las hojas de la segunda, que salían en
    dos PDF (2026-11-05, al comprobar la entrega de Kingspan). Dos números en la
    misma hoja abren un solo PDF, el del primero.
    """
    documentos: list[Documento] = []
    for documento in sorted((d for fila in filas for d in fila.documentos), key=lambda d: d.pagina):
        if not documentos or documento.pagina != documentos[-1].pagina:
            documentos.append(documento)
    tramos = []
    for indice, documento in enumerate(documentos):
        inicio = 1 if indice == 0 else documento.pagina
        fin = documentos[indice + 1].pagina - 1 if indice + 1 < len(documentos) else total
        tramos.append((f"{documento.codigo}.pdf", inicio, fin))
    return tramos


def _dividir(taller: Taller, tramos: list[tuple[str, int, int]]) -> list[Path]:
    """Un PDF por documento de la serie, con sus anexos detrás (``_tramos``)."""
    import pymupdf

    if not tramos:
        return []
    taller.destination.mkdir(parents=True, exist_ok=True)
    escritos: list[Path] = []
    with pymupdf.open(taller.source) as origen:
        for indice, (archivo, inicio, fin) in enumerate(tramos):
            taller.control.check()
            taller.progress.emit(
                ProgressEvent(
                    stage=Stage.ASSEMBLING,
                    done=indice,
                    total=len(tramos),
                    detail=f"escribiendo {archivo.removesuffix('.pdf')}",
                )
            )
            destino = taller.destination / archivo
            with pymupdf.open() as salida:
                salida.insert_pdf(origen, from_page=inicio - 1, to_page=fin - 1)
                salida.save(destino, garbage=3, deflate=True)
            escritos.append(destino)
    return escritos


def _kingspan_job(payload: dict, task, *, avisos: list[str] = ()) -> dict:
    """Inventaría una UPD de Kingspan y, si se pidió, la divide por documento."""
    from ...application.task import TaskKind

    taller = Taller.desde(payload)
    notices = list(avisos)

    source = _open_source(taller)
    #: Lo que el OCR leyó de la franja del encabezado de cada hoja: el papel de
    #: la fecha de cada documento, para el revisor de fechas.
    releidas: dict[int, list[str]] = {}
    try:
        textos, documentos, ocr_usado = _leer(taller, source, releidas)
        taller.progress.emit(
            ProgressEvent(
                stage=Stage.IDENTIFYING,
                done=0,
                total=1,
                detail="confirmando en la imagen el primer y el último documento",
            )
        )
        documentos, discrepancias, confirmados = _confirmar(taller, source, documentos, releidas)
    finally:
        source.close()

    filas = [
        replace(fila, notas="; ".join(filter(None, [fila.notas, *discrepancias.get(_serie(fila), [])])))
        for fila in filas_de(documentos)
    ] or [_sin_numeros(textos)]
    # El revisor de fechas (2026-11-10): cada punta contra su hoja, antes de
    # escribir la fila. Lo anotado pasa al informe cuando éste se arma.
    filas, fechas_revisadas = _asegurar_las_fechas(filas, textos, releidas, taller)

    taller.progress.emit(
        ProgressEvent(
            stage=Stage.INVENTORYING,
            done=0,
            total=1,
            detail=f"escribiendo el inventario ({len(filas)} fila(s))",
        )
    )
    # El nombre con que llegó el trabajo, no el del archivo guardado: una
    # subida se almacena con un nombre generado («C157F939….pdf») y con él la
    # UPD y el Excel salían sin nombre. En una carpeta llega con su ruta
    # relativa, «100C000235/UPD3869754.pdf», que también trae la caja.
    caja = _caja(taller, payload.get("origen"))
    upd = _upd(Path(taller.name).name)
    # La que eligió el operador en el asistente. El servicio ya rechazó una que
    # no fuera de la lista; si aun así llega otra, no se escribe.
    acta = payload.get("acta") if payload.get("acta") in ACTAS_DE_TRANSFERENCIA else None
    hoy = date.today()
    celdas = [
        celdas_kingspan(
            fila,
            orden=orden,
            caja=caja,
            upd=upd,
            settings=taller.settings,
            inventariado=hoy,
            acta=acta,
        )
        for orden, fila in enumerate(filas, start=1)
    ]
    destino = taller.destination / f"{Path(taller.name).stem.upper()}{INVENTORY_SUFFIX}"
    inventario = escritor().write_cells(celdas, destino)

    outputs: list[str] = [str(inventario)]
    revision = aviso_del_revisor = comprobacion = None
    if task is TaskKind.BOTH:
        tramos = _tramos(filas, len(textos))
        # El agente revisor (2026-11-05), con el perfil de Kingspan: cada
        # costura entre documentos de la serie contra lo que dice el papel. Señala
        # y no mueve: cada PDF se llama por su número. Lo que sale del margen lo
        # decide la IA si se eligió.
        if len(tramos) > 1:
            por_pagina = dict(enumerate(textos, start=1))
            revision, aviso_del_revisor = revisar_sin_romper(
                GroupingResult(
                    groups=[
                        PageGroup(
                            code=ResolutionCode(value=f"{orden:03d}", raw=f"{orden:03d}"),
                            page_numbers=list(range(inicio, fin + 1)),
                        )
                        for orden, (_, inicio, fin) in enumerate(tramos, start=1)
                    ]
                ),
                por_pagina,
                PERFIL.patrones(por_pagina),
                juez=taller.juez_de_costuras(),
            )
        outputs.extend(str(ruta) for ruta in _dividir(taller, tramos))
        if tramos:
            # Cada PDF escrito, vuelto a abrir y casado con la UPD; y que
            # ninguna hoja se quede fuera de todos ni vaya en dos.
            comprobacion = comprobar_archivos(
                taller.source,
                {archivo: list(range(inicio, fin + 1)) for archivo, inicio, fin in tramos},
                taller.destination,
                huellas_de,
                paginas_del_original=len(textos),
            )

    # Lo que hay que revisar con el papel delante -- documentos fuera del rango,
    # fechas que no se leyeron, una cifra en que la imagen y el texto del
    # escaneo no coinciden -- se dice aquí y no en la columna NOTAS.
    for fila in filas:
        if fila.notas:
            notices.append(f"{fila.asunto}: {fila.notas}")
    if not documentos:
        notices.append(
            "la UPD no trae documentos numerados (001-XX-NNNNNNNN): la fila sale del "
            "título impreso y de las fechas de punta a punta del archivo."
        )
    if ocr_usado:
        notices.append(f"{ocr_usado} página(s) se leyeron por OCR.")
    if confirmados:
        corregidas = sum(len(notas) for notas in discrepancias.values())
        notices.append(
            f"se confirmaron en la imagen {confirmados} documento(s) del inventario"
            + (f"; {corregidas} no coincidía(n) con el texto del escaneo (ver NOTAS)." if corregidas else ".")
        )

    taller.progress.emit(ProgressEvent(stage=Stage.DONE, done=1, total=1))

    principal = filas[0]
    report = {
        "document": taller.name,
        "page_count": len(textos),
        "groups": [],
        "quarantine": [],
        "repairs": [],
        "review_queue": [],
        "outputs": outputs,
        "unwritable_pages": [],
        "inventory": {
            "source_document": taller.name,
            "source_pages": len(textos),
            "generated_files": len(outputs) - 1,
            "pages_accounted_for": len(textos),
            "items": [],
            "quarantine_pages": [],
            "review_pages": [],
            "stats": {
                "kingspan_inventory": True,
                "rows": len(filas),
                "documents": sum(len(fila.documentos) for fila in filas),
                "first_document": principal.desde,
                "last_document": principal.hasta,
                "ocr_pages": ocr_usado,
            },
        },
        "stats": {
            "escalated": 0,
            "no_leidas": [],
            "kingspan_rows": len(filas),
            "kingspan_documents": sum(len(fila.documentos) for fila in filas),
            "outputs": len(outputs),
        },
        "task": str(task),
        "notices": notices,
    }
    if revision is not None or aviso_del_revisor or comprobacion:
        anotar_en_el_informe(report, revision, aviso_del_revisor, comprobacion, perfil=PERFIL.as_dict())
    # Y lo que dijo el revisor de fechas de cada punta.
    from .fechas_aseguradas import pasar_al_informe

    pasar_al_informe(report, fechas_revisadas)
    return report


#: El libro de toda la corrida, en la raíz del destino.
NOMBRE_DEL_GENERAL = "00.INVENTARIO DOCUMENTAL KINGSPAN.xlsx"

#: Columnas de orden, caja y UPD (A, O y P) en la lista de celdas.
_ORDEN, _CAJA, _UPD = 0, 14, 15


def _filas_escritas(planilla: Path) -> list[list[object]]:
    """Las filas de un inventario de UPD ya escrito, tal como quedaron."""
    libro = openpyxl.load_workbook(planilla, read_only=True)
    try:
        hoja = libro[HOJA]
        return [
            list(valores)
            for valores in hoja.iter_rows(min_row=PRIMERA_FILA, max_col=27, values_only=True)
            if any(valor not in (None, "") for valor in valores)
        ]
    finally:
        libro.close()


def inventario_general(destino: Path, *, lecturas: dict | None = None) -> Path | None:
    """El inventario de toda la carpeta: las filas de cada UPD en un solo libro.

    Es como se entrega el oficial: un libro, ordenado por caja y UPD, con el
    N° ORDEN empezando en 1 en cada caja. Se arma con lo que hay en el destino,
    así que también cuenta las UPD de una corrida anterior que se retoma.

    ``lecturas`` guarda lo leído de cada planilla con su fecha: la corrida lo
    reescribe cada poco y abría con openpyxl todas las planillas del destino
    cada vez (Excel #9, 2026-12-09). Una que cambió se vuelve a leer.
    """
    filas: list[list[object]] = []
    raiz = Path(destino)
    for planilla in sorted(raiz.rglob(f"*{INVENTORY_SUFFIX}")):
        # Lo apartado al rehacer una entrega (`_reemplazados`) ya no cuenta:
        # está ahí para no perderlo, no porque siga entregado.
        if any(parte.startswith("_") for parte in planilla.relative_to(raiz).parts[:-1]):
            continue
        try:
            filas.extend(_filas_de_la_planilla(planilla, lecturas))
        except Exception:  # noqa: BLE001 - una planilla ilegible no tumba el general
            logger.warning("no se pudo leer el inventario %s", planilla, exc_info=True)
    if not filas:
        return None
    filas.sort(key=lambda fila: (str(fila[_CAJA]), str(fila[_UPD]), fila[_ORDEN] or 0))
    caja_anterior, orden = None, 0
    for fila in filas:
        orden = orden + 1 if fila[_CAJA] == caja_anterior else 1
        caja_anterior = fila[_CAJA]
        fila[_ORDEN] = orden
    return escritor().write_cells(filas, Path(destino) / NOMBRE_DEL_GENERAL)


def _filas_de_la_planilla(planilla: Path, lecturas: dict | None) -> list[list[object]]:
    """Sus filas, de ``lecturas`` si no cambió desde que se leyó; siempre una copia, que el general numera."""
    if lecturas is None:
        return _filas_escritas(planilla)
    fecha = planilla.stat().st_mtime_ns
    guardada = lecturas.get(str(planilla))
    if guardada is None or guardada[0] != fecha:
        guardada = (fecha, _filas_escritas(planilla))
        lecturas[str(planilla)] = guardada
    return [list(fila) for fila in guardada[1]]


def _open_source(taller: Taller):
    from ...adapters.pymupdf_source import PyMuPDFPageSource

    return PyMuPDFPageSource(taller.source, taller.name)
