"""Los Índices Electrónicos de varias cajas, juntos en un libro.

Toda caja de correspondencia deja su «00.INDICE ELECTRONICO.xlsx» junto a sus
PDF. Cuando se piden varias a la vez -- un lote, o el archivo filtrado -- no se
arma otra planilla: se leen los índices que se entregaron y cada uno va a su
propia hoja del libro, con la plantilla del cliente. Lo que se descarga y lo que
quedó en cada caja no pueden discrepar.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from ..adapters.indice_electronico import (
    NOMBRE_DEL_INDICE,
    escribir_indices_por_hoja,
    leer_indice,
)
from ..domain.resolutor_del_re import avisos_pendientes

logger = logging.getLogger(__name__)

#: Dónde queda el índice de un lote, dentro de la carpeta de salidas. El
#: prefijo lo separa de las carpetas de los trabajos, que son identificadores.
PREFIJO_DEL_LOTE = "lote-"


#: Lo que ya se buscó: el índice de un trabajo terminado no cambia. La lista
#: del Archivo recorría con ``rglob`` la carpeta de cada uno de sus 500
#: documentos en cada recarga, y el índice de un lote la de todos sus trabajos
#: tras cada uno (2026-12-09).
_INDICES: dict[tuple[str, str], Path | None] = {}
_CERROJO_DE_INDICES = threading.Lock()


def indice_del_trabajo(output_dir: Path, job_id: str) -> Path | None:
    """El índice que dejó un trabajo **terminado**, o ``None`` si no es una caja de correspondencia.

    Se busca una vez y se recuerda: quien lo pide lo pide de un trabajo que ya
    terminó -- una fila del libro, un trabajo del lote que acaba de acabar --.
    Al borrar sus salidas se olvida (``olvidar_el_indice``). Si el índice
    recordado ya no está en el disco, se busca de nuevo.
    """
    clave = (str(output_dir), job_id)
    with _CERROJO_DE_INDICES:
        if clave in _INDICES:
            ruta = _INDICES[clave]
            if ruta is None or ruta.is_file():
                return ruta
    carpeta = output_dir / job_id
    ruta = next(iter(sorted(carpeta.rglob(NOMBRE_DEL_INDICE))), None) if carpeta.is_dir() else None
    if carpeta.is_dir():
        with _CERROJO_DE_INDICES:
            _INDICES[clave] = ruta
    return ruta


def olvidar_el_indice(output_dir: Path, job_id: str) -> None:
    """Las salidas del trabajo se borraron: su índice ya no se recuerda."""
    with _CERROJO_DE_INDICES:
        _INDICES.pop((str(output_dir), job_id), None)


def carpeta_del_lote(output_dir: Path, batch_id: str) -> Path:
    return output_dir / f"{PREFIJO_DEL_LOTE}{batch_id}"


def libro_de_indices(
    output_dir: Path,
    job_ids: Iterable[str],
    destino: Path,
    nombre_del_archivo: str = NOMBRE_DEL_INDICE,
) -> Path | None:
    """Un libro con una hoja por caja, o ``None`` si ninguno de los trabajos dejó índice.

    La hoja se llama como la caja -- la carpeta en que se entregaron sus PDF,
    «UPD2320047» --, y si la misma caja se procesó dos veces la segunda lleva
    «(2)».
    """
    rutas = []
    for job_id in dict.fromkeys(job_ids):
        ruta = indice_del_trabajo(output_dir, job_id)
        if ruta is not None:
            rutas.append((ruta.parent.name if ruta.parent.name != job_id else "", ruta))
    return libro_de_indices_de(rutas, destino, nombre_del_archivo=nombre_del_archivo)


def libro_de_indices_de(
    rutas: Iterable[tuple[str, Path]],
    destino: Path,
    nombre_del_archivo: str = NOMBRE_DEL_INDICE,
    *,
    lecturas: dict | None = None,
    vistos: dict[str, int] | None = None,
    versiones: Mapping[str, int] | None = None,
) -> Path | None:
    """El libro con estos índices: (nombre de la caja, su «00.INDICE ELECTRONICO.xlsx»).

    La corrida de carpeta lo arma con los índices que ya entregó al destino, y
    así cuenta también las cajas que una corrida anterior dejó entregadas.
    Sin nombre, la hoja se llama como el expediente del índice.

    ``lecturas`` guarda lo ya leído de cada índice con su fecha, como el FUID
    general: el libro se reescribe cada 45 s, y releer todos los índices cada
    vez eran minutos con treinta mil cajas (2026-10-27). Uno que cambió en el
    disco se vuelve a leer.

    ``vistos`` y ``versiones``: la versión con la que se leyó cada índice y
    la que tiene ahora en la corrida. Si son la misma, ni siquiera se mira
    su fecha en el disco: con 6 000 NIC eran 6 000 consultas a la red en
    cada escritura (H7, 2026-12-09). Sin ellos, se mira cada uno.
    """
    cajas = []
    for nombre, ruta in rutas:
        try:
            version = versiones.get(str(ruta), 0) if versiones is not None else None
            indice = _filas_de(ruta, lecturas, leer_indice, version=version, vistos=vistos)
        except Exception:  # noqa: BLE001 - una caja ilegible no tumba el libro
            logger.warning("no se pudo leer el índice %s", ruta, exc_info=True)
            continue
        cajas.append((nombre or indice.nombre_del_expediente or ruta.parent.name, indice))
    if not cajas:
        return None
    cajas.sort(key=lambda caja: caja[0])
    return escribir_indices_por_hoja(destino, cajas, nombre_del_archivo=nombre_del_archivo)


# -- el inventario general de procesos -----------------------------------------

_LECTURAS = {"local": "Solo OCR", "mistral": "OCR + IA", "mistral-nombres": "OCR + IA (ahorro)"}
_ENTREGAS = {"tramite": "Por trámite", "documento": "Por documento", "mes": "Por mes"}
_ESTADOS = {"done": "Listo", "failed": "Falló", "cancelled": "Cancelado"}


def habilidad_del_proceso(job) -> str:
    """Qué habilidad atendió el PDF, por lo que de verdad hizo y no por lo que se pidió.

    Con «No estoy seguro» el despachador elige: el informe dice adónde fue.
    """
    informe = job.report or {}
    if not informe and (pedido := _habilidad_pedida(getattr(job, "tipo", None))):
        # Cancelado o caído antes de informar: la habilidad que se pidió. Las
        # historias canceladas de Enfermería salían «Legajo de resoluciones»
        # porque su tarea era «dividir e inventariar» (2026-10-30).
        return pedido
    tipo = str((informe.get("stats") or {}).get("document_type") or "")
    if informe.get("indice_electronico") or informe.get("agrupar") or job.task == "segment":
        return "Caja de correspondencia"
    # Un libro de calificaciones lo parte la habilidad de las historias, y su
    # informe lo dice (2026-11-27): se revisa y se audita con su propio perfil.
    if informe.get("habilidad") == "Calificaciones":
        return "Calificaciones"
    if informe.get("tipo") == "historia-academica":
        return "Historias académicas"
    if informe.get("tipo") == "nomina":
        return "Nóminas"
    if informe.get("tipo") == "certificado-tiempo":
        return "Certificados de tiempo de servicio"
    if filas := informe.get("inventario_actas"):
        # Por sus filas y no sólo por lo que se pidió: un acta de grado que el
        # patrón desvió desde «Actas de consejo» (Odontología) es de grado.
        de_grado = job.tipo == "acta" or any(
            str(fila.get("tipo") or "") in ("ACTA DE GRADO", "CEREMONIA DE GRADO") for fila in filas
        )
        return "Actas de grado" if de_grado else "Actas de consejo"
    if tipo == "diploma" or job.tipo == "diploma":
        return "Libro de diplomas"
    # Con su nombre y no por su tarea: Kingspan y las matrículas salían
    # «Legajo de resoluciones» porque se dividen, y la auditoría las revisaba
    # con los patrones de otra habilidad (2026-11-05).
    if getattr(job, "tipo_documento", None) == "kingspan" or "kingspan_rows" in (informe.get("stats") or {}):
        return "Kingspan"
    if tipo == "matricula":
        return "Legajo de matrículas"
    if job.task == "inventory":
        return "Archivos ya separados"
    if tipo == "resolucion" or job.task in ("split", "both"):
        return "Legajo de resoluciones"
    return tipo or job.task or "—"


def _habilidad_pedida(tipo: str | None) -> str | None:
    """La etiqueta de la habilidad que declaró el operador, o ``None`` con el automático."""
    from ..application.tipo_pedido import TipoPedido

    try:
        pedido = TipoPedido.parse(tipo)
    except ValueError:
        return None
    if pedido is TipoPedido.AUTO:
        return None
    return "Libro de diplomas" if pedido is TipoPedido.DIPLOMA else pedido.label


def _duracion(inicio: str | None, fin: str | None) -> str:
    from datetime import datetime

    try:
        segundos = int((datetime.fromisoformat(fin) - datetime.fromisoformat(inicio)).total_seconds())
    except (TypeError, ValueError):
        return "—"
    return f"{segundos // 60} min {segundos % 60:02d} s" if segundos >= 60 else f"{segundos} s"


def fila_de_proceso(job, destino: str | Path | None = None):
    """La fila de un trabajo en el inventario general de procesos."""
    from ..adapters.excel_inventory import FilaDeProceso

    informe = job.report or {}
    consumo = informe.get("consumo") or {}
    estado = _ESTADOS.get(str(job.state), "En curso")
    entrega = (
        _ENTREGAS.get(str(informe.get("agrupar") or job.agrupar), "—")
        if habilidad_del_proceso(job) == "Caja de correspondencia"
        else "—"
    )
    avisos = [] if estado == "Listo" else [job.error or estado]
    # Lo que dijeron el revisor de cortes y la comprobación del disco, si no
    # salió todo validado (2026-11-05). Este Excel es del bot, no del cliente.
    revisor = informe.get("revision_de_cortes") or {}
    if revisor.get("estado") not in (None, "validado"):
        avisos.append(revisor.get("resumen"))
    comprobada = informe.get("comprobacion_de_la_entrega") or {}
    if comprobada.get("problemas"):
        avisos.append(comprobada.get("resumen"))
    # Los PDF con dos o más sellos de RE distinto, con lo que hizo el agente
    # (el operador, 2026-11-12: «me avises»).
    varios = [v for v in informe.get("varios_sellos") or [] if isinstance(v, dict)]
    if varios:
        from .worker.correspondencia import aviso_de_varios_sellos

        avisos.append(aviso_de_varios_sellos(varios))
    return FilaDeProceso(
        pdf=Path(job.filename).name,
        habilidad=habilidad_del_proceso(job),
        lectura=_LECTURAS.get(job.lectura, job.lectura or "—"),
        entrega=entrega,
        paginas=int(informe.get("page_count") or job.progress.page_count or 0),
        documentos=len(informe.get("groups") or []) or len(informe.get("inventario_actas") or []),
        en_revision=len(avisos_pendientes(informe.get("review_queue"))),
        estado=estado,
        inicio=job.started_at,
        duracion=_duracion(job.started_at, job.finished_at),
        paginas_pagadas=int(consumo.get("paginas_facturadas") or 0),
        operador=job.operator or "",
        destino=str(destino or job.destination or ""),
        observaciones="; ".join(str(a) for a in avisos if a),
        fechas=_del_revisor(informe.get("revision_de_fechas"), "confirmada", "corregida"),
        nombres=_del_revisor(informe.get("revision_de_nombres"), "confirmado", "corregido"),
    )


def _del_revisor(resumen, confirmado: str, corregido: str) -> dict | None:
    """Las cuentas del revisor de fechas o del de nombres de un trabajo, para su fila de proceso.

    Las claves del informe son las de ``anotar_en_el_informe`` de cada revisor
    («confirmada»/«corregida» en las fechas, «confirmado»/«corregido» en los
    nombres, «a revisión» en los dos). ``None`` si no corrió.
    """
    if not isinstance(resumen, dict) or not resumen.get("revisados"):
        return None
    return {
        "revisados": int(resumen.get("revisados") or 0),
        "confirmados": int(resumen.get(confirmado) or 0),
        "corregidos": int(resumen.get(corregido) or 0),
        "a_revision": int(resumen.get("a revisión") or 0),
    }


def con_la_red(
    fila,
    *,
    origen_de_red: bool | None,
    destino_de_red: bool | None,
    lectura: tuple[int, float] | None = None,
    escritura: tuple[int, float] | None = None,
    lectura_de_la_corrida: float | None = None,
    escritura_de_la_corrida: float | None = None,
):
    """La fila con el acceso de su corrida -- «Red → Local» -- y la velocidad con que se movió su PDF.

    La del PDF si se midió (su descarga de la red, sus copias al destino); si
    no, la de la corrida en ese momento. Lo pidió el operador el 2026-11-05:
    las mismas cifras de la pantalla, en el inventario general de procesos.
    """
    from dataclasses import replace

    from ..domain.ritmo import mb_por_segundo

    def lado(de_red: bool | None) -> str:
        return "—" if de_red is None else ("Red" if de_red else "Local")

    def velocidad(medida: tuple[int, float] | None, de_la_corrida: float | None) -> float | None:
        propia = mb_por_segundo(*medida) if medida else None
        valor = propia if propia is not None else de_la_corrida
        return round(valor, 2) if valor is not None else None

    return replace(
        fila,
        acceso=f"{lado(origen_de_red)} → {lado(destino_de_red)}",
        lectura_mb_s=velocidad(lectura, lectura_de_la_corrida),
        escritura_mb_s=velocidad(escritura, escritura_de_la_corrida),
    )


def inventario_de_procesos(
    jobs: Iterable,
    destino: Path,
    *,
    origen: str,
    clase_de_origen: str,
    operador: str | None = None,
    destino_de=None,
) -> Path | None:
    """El inventario general del bot de un lote o una carpeta, o ``None`` si no hay procesos.

    ``destino_de`` dice dónde quedó lo de cada trabajo; sin él, el de su trabajo.
    """
    terminados = [j for j in jobs if str(j.state) in _ESTADOS]
    filas = [fila_de_proceso(j, destino_de(j) if destino_de else None) for j in terminados]
    return inventario_de_procesos_de(
        filas, destino, origen=origen, clase_de_origen=clase_de_origen, operador=operador
    )


def inventario_de_procesos_de(
    filas: Iterable,
    destino: Path,
    *,
    origen: str,
    clase_de_origen: str,
    operador: str | None = None,
    red: dict | None = None,
) -> Path | None:
    """El inventario general del bot con estas filas, en el orden de sus PDF.

    La corrida de carpeta guarda la fila de cada PDF al terminarlo y escribe
    con ellas: los trabajos viejos salen del registro, y los PDF que una
    corrida anterior dejó entregados no fueron nunca un trabajo de ésta.
    ``red`` es lo medido de la red de la corrida (``FolderRun.resumen_de_la_red``),
    para su sección en el resumen.
    """
    from ..adapters.excel_inventory import ExcelInventarioDeProcesos

    ordenadas = sorted(filas, key=lambda fila: fila.pdf)
    if not ordenadas:
        return None
    return ExcelInventarioDeProcesos().write(
        ordenadas, destino, origen=origen, clase_de_origen=clase_de_origen, operador=operador, red=red
    )


# -- el FUID general de los libros de diplomas ----------------------------------

#: El inventario general de una carpeta o un lote de libros de diplomas.
NOMBRE_DEL_FUID_GENERAL = "00.FUID GENERAL.xlsx"


def fuid_general(
    output_dir: Path,
    jobs: Iterable,
    destino: Path,
    *,
    destino_de=None,
) -> Path | None:
    """Un solo FUID con todos los libros de diplomas, o ``None`` si no hay ninguno.

    Es el inventario que entrega el archivo: el de la carpeta REGISTROS DE
    DIPLOMAS 3269 - 3291 es una planilla de 4143 filas, una por diploma, con
    los once libros uno detrás de otro. Se arma con los FUID que ya quedaron
    junto a cada libro -- lo que se entrega en la raíz y lo de cada carpeta
    no pueden discrepar --, en el orden de los PDF y con el número de orden
    corrido. La nota de cada fila dice además en qué carpeta está su archivo:
    once libros producen once «1_DIPLOMA.pdf».
    """
    libros = [
        j
        for j in jobs
        if str(j.state) == "done"
        and habilidad_del_proceso(j) == "Libro de diplomas"
        and (j.report or {}).get("fuid")
    ]
    libros.sort(key=lambda j: Path(j.filename).name)
    planillas = []
    for job in libros:
        ruta = next(iter(sorted((output_dir / job.id).rglob(job.report["fuid"]))), None)
        if ruta is not None:
            planillas.append((ruta, str(destino_de(job) if destino_de else "")))
    return fuid_general_de(planillas, destino)


def fuid_general_de(
    planillas: Iterable[tuple[Path, str]],
    destino: Path,
    *,
    lecturas: dict | None = None,
    otras: Sequence = (),
    oficina: str | None = None,
) -> Path | None:
    """El FUID general con estas planillas, en este orden: (FUID de un libro, su carpeta).

    Lo usa también la carpeta retomada, que lo arma con los FUID que hay en
    el destino: ahí están también los libros que se saltaron por completos.

    ``otras`` son filas del FUID ya hechas -- las de las actas, los
    graduados, los estudiantes de la corrida (ver
    ``adapters/fuid_de_la_entrega.py``) --, que van delante. Con ellas el
    general es el FO-GD-008 de todas las habilidades con ``oficina`` en la
    cabecera; sólo con libros de diplomas, su plantilla y su oficina.

    ``lecturas`` guarda lo ya leído de cada FUID por su ruta y su fecha: la
    corrida reescribe el general cada poco, y releer quinientos FUID cada vez
    es lo que más tarda. Uno que cambió -- un libro retomado -- se relee.
    """
    from dataclasses import replace

    from ..adapters.fuid_inventory import FuidInventory
    from ..adapters.fuid_reader import filas_de_fuid
    from ..application.fuid import Cabecera, FuidRow
    from ..application.inventory_document import template_for
    from ..domain.doctype import DocumentType

    filas: list[FuidRow] = [replace(fila, orden=numero) for numero, fila in enumerate(otras, start=1)]
    de_los_libros = ""
    for ruta, carpeta in planillas:
        try:
            del_libro, suya = _filas_de(ruta, lecturas, filas_de_fuid)
        except Exception:  # noqa: BLE001 - un libro ilegible no tumba el general
            logger.warning("no se pudo leer el FUID %s", ruta, exc_info=True)
            continue
        de_los_libros = de_los_libros or suya
        for fila in del_libro:
            notas = fila.notas
            if carpeta and notas.startswith("Archivo: "):
                notas = f"Archivo: {Path(carpeta) / notas.removeprefix('Archivo: ')}"
            filas.append(replace(fila, orden=len(filas) + 1, notas=notas))
    if not filas:
        return None
    plantilla = template_for(DocumentType.ACTA if otras else DocumentType.DIPLOMA)
    return FuidInventory(plantilla).write(
        filas,
        Path(destino) / NOMBRE_DEL_FUID_GENERAL,
        cabecera=Cabecera(oficina_productora=oficina or de_los_libros or None),
    )


def _filas_de(
    ruta: Path,
    lecturas: dict | None,
    leer,
    *,
    version: int | None = None,
    vistos: dict[str, int] | None = None,
):
    """Las filas de un FUID, de ``lecturas`` si no cambió desde que se leyó.

    Con ``version`` y ``vistos``: si se leyó con esa misma versión, sin mirar
    el disco; si no, se mira su fecha y se apunta la versión.
    """
    if lecturas is None:
        return leer(ruta)
    clave = str(ruta)
    guardada = lecturas.get(clave)
    if guardada is not None and vistos is not None and version is not None and vistos.get(clave) == version:
        return guardada[1]
    fecha = ruta.stat().st_mtime_ns
    if guardada is not None and guardada[0] == fecha:
        leidas = guardada[1]
    else:
        leidas = leer(ruta)
        lecturas[clave] = (fecha, leidas)
    if vistos is not None and version is not None:
        vistos[clave] = version
    return leidas
