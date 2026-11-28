"""La Revisión de los nombres de cada persona, en todas las habilidades: ver el renglón y corregirlo con un clic.

El operador (2026-11-17), con los nombres de Enfermería delante: «la idea es
tener los nombres de manera correcta». La máquina vota las lecturas y la IA mira
el renglón, pero lo que no se confirma -- y lo que la IA cambió -- lo mira una
persona: la pantalla de Revisión enseña la imagen del renglón, lo que leyó cada
lectura y el nombre que quedó, y el operador lo confirma o lo corrige.

Corregir mueve todo junto: el nombre en la fila y en el FUID del trabajo, el
PDF del estudiante -- en el trabajo y en el destino --, la constancia de la
entrega, el FUID de la subcarpeta y el general (``FolderRunner.corregir_nombre``).
Y lo que el operador dice va al padrón de la Universidad (``domain/padron.py``):
la próxima vez que esa cédula aparezca, su nombre ya está escrito.

Sobrevive a un reinicio (2026-11-17): al terminar, el trabajo con personas por
mirar se guarda en disco (``guardar_los_por_revisar``) con dónde se entregó.
Sin el trabajo en memoria -- tras un reinicio, o porque la corrida sacó de ella
a los viejos -- la pantalla lo pide a ``GET /api/nombres-por-revisar``, y la
corrección va por la corrida si sigue abierta o, si no, por el disco
(``correccion_en_el_destino``).
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from ...adapters.renglon_del_nombre import recorte_del_nombre
from ...application.revisor_de_nombres import EN_LA_COLA
from ...domain.historia_academica import HISTORIA_ACADEMICA
from ...domain.revision_de_nombres import (
    SE_LEYO_DISTINTO,
    por_mirar,
)
from ..contexto import Ctx
from ..identidad import Quien

logger = logging.getLogger(__name__)

router = APIRouter()

#: Lo que la Revisión de nombres le quita a la cola al confirmarlo o corregirlo:
#: la duda del nombre, la diga la habilidad o el revisor común.
DUDAS_DEL_NOMBRE = (SE_LEYO_DISTINTO, EN_LA_COLA)
#: De qué habilidad es cada informe, para la regla de su nombre (``perfil.regla_del_nombre``).
HABILIDAD_DEL_INFORME = {
    "historia-academica": "historias",
    "nomina": "nominas",
    "certificado-tiempo": "certificados",
    "acta": "actas-de-grado",
}


def filas_de_personas(report: dict) -> list:
    """Las filas del informe en que puede haber una persona, en el orden en que se numeran.

    Primero las de ``inventario_actas`` (historias, nóminas, certificados,
    actas de grado) y después las del FUID ya hecho (``filas_del_fuid``:
    libros de diplomas y legajos de matrículas). La pantalla numera igual
    (``nombresPorMirar`` en ``web/src/lib/revision.ts``).
    """
    return [*(report.get("inventario_actas") or []), *(report.get("filas_del_fuid") or [])]


#: Lo del informe que se guarda para la Revisión de nombres: lo que lleva a las
#: personas y lo que hace falta para corregirlas sin el trabajo en memoria. Y,
#: desde la Revisión por campo (2026-11-28), de dónde salen las dudas de los
#: demás datos: la cola y la integridad de los datos.
CLAVES_GUARDADAS = (
    "tipo", "document_type", "fuid", "inventario", "outputs", "inventario_actas", "filas_del_fuid",
    "review_queue", "integridad_de_los_datos",
)


def guardar_los_por_revisar(ctx, job) -> None:
    """El trabajo con personas por mirar, en disco; sin ninguna, se quita (2026-11-17).

    Al terminar el trabajo y tras cada confirmación o corrección. Guarda dónde
    se entrega lo suyo (``donde_se_entrega``) mientras la corrida está en
    memoria, y lo conserva después: es lo que deja corregir el destino tras un
    reinicio. Que falle no toca el trabajo. Desde 2026-11-28 también el que
    sólo tiene otros datos por mirar -- una cédula, una fecha, un folio --
    (``datos.hay_datos_por_revisar``).
    """
    almacen = getattr(ctx, "nombres_por_revisar", None)
    report = getattr(job, "report", None)
    if almacen is None or not isinstance(report, dict):
        return
    try:
        from .datos import hay_datos_por_revisar

        if not any(por_mirar(fila) for fila in filas_de_personas(report)) and not hay_datos_por_revisar(
            {clave: report[clave] for clave in CLAVES_GUARDADAS if clave in report}
        ):
            almacen.quitar(job.id)
            return
        informe = {clave: report[clave] for clave in CLAVES_GUARDADAS if clave in report}
        if (stats := report.get("stats")) and isinstance(stats, dict) and stats.get("document_type"):
            informe["stats"] = {"document_type": stats["document_type"]}
        donde = getattr(job, "en_el_destino", None)
        if donde is None and getattr(ctx, "folders", None) is not None:
            donde = ctx.folders.donde_se_entrega(job)
        if donde is None and (anterior := almacen.leer(job.id)):
            donde = anterior.get("en_el_destino")
        almacen.guardar(
            job.id,
            {
                "job_id": job.id,
                "documento": job.filename,
                "guardado": datetime.now(UTC).isoformat(),
                "oficina": getattr(job, "oficina", None),
                "origen": getattr(job, "origen", None) or {},
                "en_el_destino": donde,
                "informe": informe,
            },
        )
    except Exception:  # noqa: BLE001 - la Revisión en memoria sigue valiendo
        logger.warning("no se pudieron guardar los nombres por revisar de %s", job.filename, exc_info=True)


def _trabajo_guardado(ctx, job_id: str):
    """El trabajo como se guardó para la Revisión de nombres; ``None`` si no está.

    Tiene lo que la Revisión usa de un trabajo -- su nombre, su informe, su
    origen --, y ``guardado`` para no publicarlo en la pantalla en vivo.
    """
    almacen = getattr(ctx, "nombres_por_revisar", None)
    entrada = almacen.leer(job_id) if almacen is not None else None
    if not entrada or not isinstance(entrada.get("informe"), dict):
        return None
    return SimpleNamespace(
        id=job_id,
        filename=str(entrada.get("documento") or job_id),
        report=entrada["informe"],
        source=None,
        oficina=entrada.get("oficina"),
        origen=entrada.get("origen") or {},
        en_el_destino=entrada.get("en_el_destino"),
        guardado=True,
    )


def _trabajo_y_fila(ctx, job_id: str, numero: int):
    """El trabajo, la fila ``numero`` (de 1 en adelante) de su informe si es de una persona, y si es del FUID.

    Por su número y no por su página: los graduados de un acta colectiva
    comparten la página y el PDF del acta. Si el trabajo ya no está en
    memoria, el que se guardó para la Revisión.
    """
    job = ctx.registry.get(job_id)
    if job is None or not job.report:
        job = _trabajo_guardado(ctx, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ese trabajo ya no está en la pantalla.")
    filas = filas_de_personas(job.report)
    fila = filas[numero - 1] if 0 < numero <= len(filas) else None
    if not isinstance(fila, dict) or not (fila.get("nombre") or fila.get("revision_del_nombre")):
        raise HTTPException(status_code=404, detail=f"El trabajo no tiene una persona en la fila {numero}.")
    return job, fila, numero > len(job.report.get("inventario_actas") or [])


#: El archivo de una fila del FUID, en sus notas: «Archivo: 01_….pdf».
_ARCHIVO_EN_LAS_NOTAS = re.compile(r"Archivo: ([^;]+)")


def _archivo_de(fila: dict, del_fuid: bool) -> str | None:
    """Cómo se llama el PDF de la persona: el de su fila, o el que dicen sus notas en una del FUID."""
    if not del_fuid:
        return fila.get("archivo_generado")
    encontrado = _ARCHIVO_EN_LAS_NOTAS.search(str(fila.get("notas") or ""))
    return encontrado.group(1).strip() if encontrado else None


def _salida_de(report: dict, archivo: str | None) -> str | None:
    """La ruta del PDF de la persona dentro del trabajo, por su nombre."""
    if not archivo:
        return None
    return next(
        (str(salida) for salida in report.get("outputs") or [] if Path(str(salida)).name == archivo),
        None,
    )


def _dentro_del_trabajo(ctx, job_id: str, relativa: str) -> Path:
    """La ruta dentro de la carpeta del trabajo, sin salirse de ella."""
    raiz = (Path(ctx.settings.output_dir) / job_id).resolve()
    ruta = (raiz / relativa).resolve()
    if raiz not in ruta.parents:
        raise HTTPException(status_code=400, detail="Esa ruta no es de este trabajo.")
    return ruta


def _regla_del_trabajo(job):
    """La regla del nombre de la habilidad del trabajo, por el tipo de su informe o el de su documento."""
    from ..retomar import tipo_del_informe
    from ..worker.nombres_asegurados import regla_del_nombre

    report = job.report or {}
    habilidad = HABILIDAD_DEL_INFORME.get(str(report.get("tipo") or "")) or tipo_del_informe(report)
    return regla_del_nombre(habilidad) if habilidad else None


@router.get("/api/jobs/{job_id}/nombres/{numero}/renglon.jpg")
async def renglon_del_nombre(ctx: Ctx, job_id: str, numero: int) -> Response:
    """Donde está escrito el nombre de la persona de la fila ``numero``, recortado para mirarlo sin abrir el PDF.

    Las zonas son las de la regla del nombre de su habilidad. La historia
    académica, la parte de arriba de su ficha -- que va primera en su PDF -- y
    el pie de sus notas; el acta colectiva, la hoja entera donde está su lista.
    """
    job, fila, del_fuid = _trabajo_y_fila(ctx, job_id, numero)
    imagen = await asyncio.to_thread(imagen_del_nombre, ctx, job, fila, del_fuid)
    if imagen is None:
        raise HTTPException(status_code=404, detail="No se pudo recortar el nombre de este PDF.")
    return Response(content=imagen, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def pdf_de_la_fila(ctx, job, fila: dict, del_fuid: bool, donde: int, *, historia: bool = False):
    """El PDF donde se ve la fila, la hoja ``donde`` dentro de él y la que le sigue; ``None`` si no está.

    El de la fila en las salidas del trabajo; si sólo se inventarió, el
    original mientras siga ahí; si ya se limpiaron las salidas, el que se
    entregó. La historia lleva su ficha primero; en las demás, la hoja va
    donde estaba.
    """
    inicial = int(fila.get("pagina_inicial") or 1)
    salida = _salida_de(job.report, _archivo_de(fila, del_fuid))
    folios = int(fila.get("folios") or 1)
    if salida and (ruta := _dentro_del_trabajo(ctx, job.id, salida)).is_file():
        hoja = 1 if historia else max(1, donde - inicial + 1)
        return ruta, hoja, (hoja + 1 if folios > hoja else None)
    if job.source and Path(job.source).is_file():
        # Sólo se inventarió: la hoja en el original, mientras siga ahí.
        final = int(fila.get("pagina_final") or inicial + folios - 1)
        return Path(job.source), donde, (donde + 1 if donde < final else None)
    if (entregado := _en_el_destino(ctx, job, _archivo_de(fila, del_fuid), salida)) is not None:
        # Las salidas del servicio ya se limpiaron: el PDF que se entregó.
        hoja = 1 if historia else max(1, donde - inicial + 1)
        return entregado, hoja, (hoja + 1 if folios > hoja else None)
    return None


def imagen_del_nombre(ctx, job, fila: dict, del_fuid: bool) -> bytes | None:
    """El recorte de donde está escrito el nombre de la fila, con las zonas de la regla de su habilidad.

    404 si su PDF ya no está; ``None`` si no se deja recortar. Lo usan el
    renglón de la Revisión de nombres y la memoria de lecturas, que guarda el
    recorte junto a la verdad (2026-11-28).
    """
    regla = _regla_del_trabajo(job)
    revision = fila.get("revision_del_nombre") or {}
    inicial = int(fila.get("pagina_inicial") or 1)
    donde = int(revision.get("pagina_de_la_ficha") or inicial)
    historia = fila.get("tipo") == HISTORIA_ACADEMICA
    zonas = {}
    if fila.get("acta_colectiva"):
        zonas = {"zonas": ((0.0, 1.0),), "zonas_de_la_siguiente": ()}
    elif regla is not None and not historia:
        zonas = {"zonas": regla.zonas, "zonas_de_la_siguiente": regla.zonas_de_la_siguiente}
    hallado = pdf_de_la_fila(ctx, job, fila, del_fuid, donde, historia=historia)
    if hallado is None:
        raise HTTPException(status_code=404, detail="El PDF de esta persona ya no está en el servicio.")
    pdf, hoja, siguiente = hallado
    return recorte_del_nombre(pdf, hoja, siguiente, **zonas)


def _en_el_destino(ctx, job, archivo: str | None, salida: str | None) -> Path | None:
    """El PDF de la persona en el destino, por lo que se guardó de dónde se entrega; ``None`` si no está.

    El de las actas, en el espejo por su salida; el de las demás, en la
    carpeta de sus PDF. Una carpeta de red no se abre sin la corrida: no hay
    credenciales.
    """
    from ...adapters import red_smb

    donde = getattr(job, "en_el_destino", None)
    if donde is None and getattr(ctx, "folders", None) is not None:
        donde = ctx.folders.donde_se_entrega(job)
    if donde is None:
        donde = _guardado_en_el_destino(ctx, job.id)
    if not donde or not archivo:
        return None
    candidatos = []
    if salida and donde.get("espejo"):
        candidatos.append(Path(donde["espejo"]) / salida)
    if donde.get("carpeta"):
        candidatos.append(Path(donde["carpeta"]) / archivo)
    for candidato in candidatos:
        if red_smb.por_smb(str(candidato)):
            continue
        try:
            if candidato.is_file():
                return candidato
        except OSError:
            continue
    return None


@router.put("/api/jobs/{job_id}/nombres/{numero}")
async def corregir_nombre(ctx: Ctx, job_id: str, numero: int, payload: dict, quien: Quien) -> dict[str, object]:
    """Confirma o corrige el nombre de la persona de la fila ``numero``; todo lo que lo lleva se mueve junto.

    El mismo nombre que ya tenía es una confirmación: sale de la cola y va al
    padrón. Uno distinto es una corrección. Por dentro es la Revisión por campo
    (2026-11-28, ``datos.aplicar_el_dato`` con el campo «nombre»), que además
    deja la verdad en la memoria de lecturas del agente que aprende.
    """
    from .datos import aplicar_el_dato

    hecho = await aplicar_el_dato(ctx, job_id, numero, "nombre", str(payload.get("nombre") or ""), quien)
    return {
        "nombre": hecho["valor"],
        "archivo_generado": hecho["archivo"],
        "estado": hecho["estado"],
        "avisos": hecho["avisos"],
    }



def _guardado_en_el_destino(ctx, job_id: str) -> dict | None:
    """Dónde se entrega lo del trabajo, según lo que se guardó para la Revisión."""
    almacen = getattr(ctx, "nombres_por_revisar", None)
    entrada = almacen.leer(job_id) if almacen is not None else None
    return (entrada or {}).get("en_el_destino")


def _asunto_en_el_fuid(fila: dict, del_fuid: bool) -> str | None:
    """El asunto de la fila como va escrito en el FUID entregado: con él se encuentra su celda.

    La fila del FUID lo trae tal cual; la de las demás habilidades, como la
    escribe el FUID de la entrega (``fila_del_fuid``): el de una historia es su
    nombre, el de un acta de grado «NOMBRE - ESPECIALIDAD».
    """
    if del_fuid:
        return fila.get("asunto")
    try:
        from ...adapters.fuid_de_la_entrega import fila_del_fuid

        hecha = fila_del_fuid(fila)
    except Exception:  # noqa: BLE001 - sin su asunto, el FUID no se toca
        return None
    return hecha.asunto if hecha is not None else None


@router.get("/api/nombres-por-revisar")
async def nombres_guardados(ctx: Ctx) -> list[dict[str, object]]:
    """Las personas por mirar de los trabajos que ya no están en memoria, como se guardaron (2026-11-17).

    Las de los trabajos en memoria las enseña la pantalla desde el trabajo en
    vivo; éstas son las que, sin esto, se perdían tras un reinicio o cuando la
    corrida sacaba de la memoria a los trabajos viejos. Cada una con su número
    de fila, el mismo con que se pide su renglón y se corrige.
    """
    almacen = getattr(ctx, "nombres_por_revisar", None)
    if almacen is None:
        return []
    salida: list[dict[str, object]] = []
    for entrada in await asyncio.to_thread(almacen.todas):
        job_id = str(entrada.get("job_id") or "")
        vivo = ctx.registry.get(job_id)
        if not job_id or (vivo is not None and vivo.report):
            continue
        for numero, fila in enumerate(filas_de_personas(entrada.get("informe") or {}), start=1):
            if por_mirar(fila):
                salida.append(
                    {"job_id": job_id, "documento": entrada.get("documento") or job_id, "numero": numero, "fila": fila}
                )
    return salida
