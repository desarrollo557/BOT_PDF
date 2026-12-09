"""El archivo: todo lo que salió del separador, buscable y descargable.

Un solo filtro para las cuatro salidas -- la lista de resoluciones, la de
documentos, el Excel y el CSV -- para que lo que se ve en pantalla sea
exactamente lo que se descarga.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import tempfile
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from ...adapters.indice_electronico import NOMBRE_DEL_INDICE
from ...domain.anchor import strip_accents
from ..contexto import Contexto, Ctx
from ..indices import indice_del_trabajo, libro_de_indices
from .salidas import XLSX_MEDIA
from .trabajos import _discard_outputs

logger = logging.getLogger(__name__)

router = APIRouter()


#: Cuánto puede medir lo que se escribe en el buscador del archivo y cuántas
#: filas admite una página. Son topes del gesto, no de la máquina: nadie
#: teclea doscientas letras en un buscador ni lee cinco mil filas de una vez,
#: y una petición que los pase casi siempre es un error de quien la construyó.
MAX_BUSQUEDA = 200

MAX_LIMITE = 5_000

#: Todo lo que lee el inventario entero -- el archivo o la base -- y lo que mira
#: el disco por cada fila va en un hilo, no en el bucle de eventos: con un
#: inventario de diez megas, una visita al Archivo dejaba la pantalla y la
#: salud del servicio esperando (2026-12-07).

@router.get("/api/inventory")
async def inventory(
    ctx: Ctx,
    q: str | None = Query(None, max_length=MAX_BUSQUEDA),
    limit: int = Query(500, ge=1, le=MAX_LIMITE),
    offset: int = Query(0, ge=0),
) -> dict[str, object]:
    """Every resolution PDF ever produced, newest first.

    The ctx.ledger outlives the job ctx.registry, so this still answers "which document
    did 00086 come from" long after the screen was cleared.

    Los topes van en la firma y no en el cuerpo: un `offset` negativo recortaba
    la lista por el final sin decir nada, y un `limit` fuera de rango se
    corregía en silencio. Ahora los dos contestan 422 con el motivo.
    """
    rows, resumen = await asyncio.to_thread(lambda: (_filtrar(ctx.ledger.rows(), q), ctx.ledger.summary()))
    window = rows[offset : offset + limit]
    return {
        "rows": window,
        "total": len(rows),
        "offset": offset,
        "limit": limit,
        "summary": resumen,
    }

@router.get("/api/documents")
async def documents(
    ctx: Ctx,
    q: str | None = Query(None, max_length=MAX_BUSQUEDA),
    limit: int = Query(500, ge=1, le=MAX_LIMITE),
    offset: int = Query(0, ge=0),
) -> dict[str, object]:
    """Every source document ever processed, newest first.

    Read from the ctx.ledger rather than from the ctx.registry, so the history survives
    clearing the screen and restarting the service -- which is the whole point
    of a record.
    """
    return await asyncio.to_thread(_documentos, ctx, q, limit, offset)


def _documentos(ctx: Contexto, q: str | None, limit: int, offset: int) -> dict[str, object]:
    rows = ctx.ledger.documents()
    if q and q.strip():
        # Un documento lleva sólo una muestra de sus códigos, así que se busca
        # en sus filas -- todas, con todo lo que las describe -- y se conservan
        # los documentos que tengan alguna que responda. Es el mismo filtro que
        # aplica la pestaña de resoluciones; eran dos distintos, y en ésta no
        # se encontraba ni por tipo documental ni por NIC ni sin tildes.
        encontrados = {row.get("job_id") for row in _filtrar(ctx.ledger.rows(), q)}
        rows = [row for row in rows if row.get("job_id") in encontrados]

    pagina = rows[offset : offset + limit]
    for row in pagina:
        # Si es una caja de correspondencia: su inventario es el Índice
        # Electrónico del cliente, y la pantalla ofrece ese y no otro. Se mira
        # en el disco y no en el libro mayor para que valga también con lo
        # procesado antes de que el libro lo anotara.
        row["indice"] = indice_del_trabajo(ctx.settings.output_dir, str(row.get("job_id") or "")) is not None
    return {
        "documents": pagina,
        "total": len(rows),
        "offset": offset,
        "limit": limit,
    }

@router.get("/api/documents/{job_id}")
async def document_detail(ctx: Ctx, job_id: str) -> dict[str, object]:
    """Un documento ya procesado, tal como lo recuerda el inventario.

    La pantalla de detalle se dibujaba sólo desde el trabajo en memoria, así que
    en cuanto el área de trabajo se limpiaba el documento quedaba en un callejón
    sin salida: la ficha decía "archivado" y no llevaba a ninguna parte. El
    inventario sí lo recuerda -- es lo que lo hace un inventario -- y esto es
    esa memoria, servida para que la ficha vuelva a poder abrirse.

    No devuelve lo mismo que el trabajo en memoria, y no debe fingir que sí: el
    reparto por peldaños, la cinta de páginas y las correcciones de OCR viven en
    el informe del proceso y no se guardan. Lo que queda es lo que se produjo,
    que es justamente lo que un archivo tiene que poder responder meses después.
    """
    entrada, filas = await asyncio.to_thread(_del_inventario, ctx, job_id)
    if entrada is None and not filas:
        raise HTTPException(status_code=404, detail="El documento no está en el inventario")

    return {
        **(entrada or {"job_id": job_id}),
        "rows": filas,
        # Si además sigue en pantalla, la pantalla tiene más que contar y es ella
        # la que manda. Se dice aquí para que el cliente no tenga que adivinarlo.
        "on_screen": ctx.registry.get(job_id) is not None,
    }


def _del_inventario(ctx: Contexto, job_id: str) -> tuple[dict | None, list[dict]]:
    entrada = next(
        (item for item in ctx.ledger.documents() if item.get("job_id") == job_id), None
    )
    filas = [row for row in ctx.ledger.rows() if row.get("job_id") == job_id]
    return entrada, filas

@router.patch("/api/documents/{job_id}")
async def rename_document(ctx: Ctx, job_id: str, payload: dict) -> dict[str, object]:
    """Rename a processed document wherever it is remembered.

    The name is on every inventory row of the document and, while the job is
    still on screen, on the job as well. Both are corrected in the same request:
    a rename that landed in only one of them would show the document twice in
    the archive, once under each name.

    The generated PDFs keep their own names, which come from the resolution
    number and not from the document that carried it.
    """
    name = str(payload.get("source_document") or payload.get("filename") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="El nombre no puede quedar vacío")
    if len(name) > 255:
        raise HTTPException(
            status_code=422, detail="El nombre no puede pasar de 255 caracteres"
        )
    # Es un nombre que se dibuja en la pantalla, no una ruta: una barra
    # convertiría un renombre en un salto a otra carpeta.
    if "/" in name or "\\" in name or not name.isprintable():
        raise HTTPException(
            status_code=422, detail="El nombre no puede contener barras"
        )

    # El inventario se reescribe en un hilo: en el bucle congelaba la pantalla (2026-12-09).
    rows = await asyncio.to_thread(ctx.ledger.rename_document, job_id, name)
    job = ctx.registry.get(job_id)
    if job is not None:
        job.filename = name
        ctx.registry.publish(job)
    if rows == 0 and job is None:
        raise HTTPException(status_code=404, detail="El documento no existe")
    return {"job_id": job_id, "source_document": name, "rows": rows}

#: Cuántos documentos admite un borrado en lote. El tope no es una limitación
#: de la máquina sino del gesto: quinientos son más de los que nadie marca a
#: mano, y una petición mayor casi siempre es un error de quien la construyó.
MAX_BULK_DELETE = 500

async def _erase_document(ctx: Contexto, job_id: str) -> dict[str, object]:
    """Borrar un documento entero: sus PDF, sus filas y su ficha.

    Devuelve lo que se borró, y levanta ``HTTPException`` cuando no se puede.
    """
    recorded = await asyncio.to_thread(ctx.ledger.job_ids)
    en_pantalla = await _se_puede_borrar(ctx, job_id, recorded)
    [borrado] = await asyncio.to_thread(_borrar_de_una_vez, ctx, [(job_id, en_pantalla)])
    return borrado


async def _se_puede_borrar(ctx: Contexto, job_id: str, recorded: set[str]) -> bool:
    """Comprueba que el documento existe y no se está procesando, y lo quita de la pantalla.

    Devuelve si estaba en la pantalla; levanta ``HTTPException`` si no se puede
    borrar. El borrado de uno solo la deja pasar para responder con el código
    correcto; el borrado en lote la convierte en el motivo de esa fila.
    """
    # Sólo un id de trabajo: cualquier otro nombre borraba con rmtree la
    # carpeta de salidas que se llamara así, como la de un lote (2026-10-27).
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(status_code=404, detail="El documento no existe")
    job = ctx.registry.get(job_id)
    directory = ctx.settings.output_dir / job_id
    # Lo que lee el disco va a un hilo; la ficha en memoria y su aviso a las
    # pestañas, en el bucle (2026-12-09).
    if job is None and job_id not in recorded and not await asyncio.to_thread(directory.is_dir):
        raise HTTPException(status_code=404, detail="El documento no existe")

    # Se comprueba antes de borrar nada: un documento a medio procesar todavía
    # está escribiendo en esa carpeta.
    if job is not None and ctx.registry.remove(job_id) is None:
        raise HTTPException(
            status_code=409, detail="El documento todavía se está procesando"
        )
    return job is not None


def _borrar_de_una_vez(ctx: Contexto, aceptados: list[tuple[str, bool]]) -> list[dict[str, object]]:
    """Las filas de todos los documentos, en una sola reescritura del libro; después, sus carpetas.

    Antes se reescribía el libro entero por cada documento: unos 0,7 s cada uno
    con 22 MB, seis minutos para quinientos (2026-12-09).
    """
    filas = ctx.ledger.remove_documents([job_id for job_id, _ in aceptados])
    borrados = []
    for job_id, en_pantalla in aceptados:
        _discard_outputs(ctx, job_id)
        borrados.append({"job_id": job_id, "rows": filas.get(job_id, 0), "from_screen": en_pantalla})
    return borrados

@router.delete("/api/documents/{job_id}")
async def delete_document(ctx: Ctx, job_id: str) -> dict[str, object]:
    """Erase a processed document: its PDFs, its inventory rows and its card.

    This is the one deletion that leaves nothing behind, which is why it is a
    separate route from clearing the screen: clearing forgets a job and keeps
    the work, this discards the work itself.
    """
    return await _erase_document(ctx, job_id)

@router.delete("/api/documents")
async def delete_documents(ctx: Ctx, payload: dict) -> dict[str, object]:
    """Borrar varios documentos de una vez, diciendo qué pasó con cada uno.

    Va uno por uno y sigue adelante cuando alguno falla. No es una transacción y
    no debe parecerlo: borrar un documento son varias operaciones sobre disco y
    sobre el inventario, y fingir que veinte ocurren a la vez sólo serviría para
    que un fallo a la mitad dejara al operador sin saber qué se borró. Cada fila
    del resultado dice lo suyo, y la pantalla las enseña.

    El caso que de verdad importa es el documento que todavía se está
    procesando: se rechaza ése y se borran los demás, en vez de negar el lote
    entero por culpa de uno.
    """
    crudos = payload.get("job_ids")
    if not isinstance(crudos, list) or not crudos:
        raise HTTPException(
            status_code=422, detail="Hay que indicar qué documentos borrar"
        )
    if len(crudos) > MAX_BULK_DELETE:
        raise HTTPException(
            status_code=422,
            detail=f"Demasiados documentos de una vez: el máximo es {MAX_BULK_DELETE}",
        )

    borrados: list[dict[str, object]] = []
    fallidos: list[dict[str, object]] = []
    aceptados: list[tuple[str, bool]] = []
    falla_del_servicio = "El servicio falló al borrarlo; revise el registro del backend"

    # Los repetidos se descartan conservando el orden de llegada: la pantalla
    # enseña el resultado en el mismo orden en que se marcaron las casillas.
    # Primero se comprueba cada uno; después se borran todos los aceptados de
    # una vez -- el libro se reescribe una sola vez, no una por documento --.
    recorded = await asyncio.to_thread(ctx.ledger.job_ids)
    vistos: set[str] = set()
    for crudo in crudos:
        job_id = str(crudo or "").strip()
        if not job_id or job_id in vistos:
            continue
        vistos.add(job_id)
        try:
            aceptados.append((job_id, await _se_puede_borrar(ctx, job_id, recorded)))
        except HTTPException as error:
            fallidos.append({"job_id": job_id, "reason": str(error.detail)})
        except Exception:  # noqa: BLE001 - uno que falla no para el lote
            # El motivo completo va al registro; a la pantalla, sólo que falló.
            # El texto de una excepción lleva rutas del disco y nombres internos
            # que no le sirven al operador y que no tienen por qué salir de aquí.
            logger.warning("no se pudo borrar el documento %s", job_id, exc_info=True)
            fallidos.append({"job_id": job_id, "reason": falla_del_servicio})
    if aceptados:
        try:
            borrados = await asyncio.to_thread(_borrar_de_una_vez, ctx, aceptados)
        except Exception:  # noqa: BLE001 - se dice de cada uno, no se tumba la petición
            logger.warning("no se pudieron borrar %s documentos", len(aceptados), exc_info=True)
            fallidos += [{"job_id": job_id, "reason": falla_del_servicio} for job_id, _ in aceptados]

    return {
        "deleted": borrados,
        "failed": fallidos,
        "rows": sum(int(item["rows"] or 0) for item in borrados),
    }

@router.get("/api/inventory.xlsx")
async def inventory_xlsx(ctx: Ctx, q: str | None = Query(None, max_length=MAX_BUSQUEDA)) -> Response:
    """Todo el inventario en un libro con formato, no en un CSV pelado.

    Un CSV se abre en Excel como texto crudo: sin anchos, sin bordes, sin
    encabezado, y con los números de resolución convertidos en números -- que es
    como 00072 se vuelve 72 y deja de servir. El libro llega ya formateado y
    listo para imprimir.
    """
    return await asyncio.to_thread(_inventario_en_excel, ctx, q)


def _inventario_en_excel(ctx: Contexto, q: str | None) -> Response:
    rows = _filtrar(ctx.ledger.rows(), q)

    # Las cajas de correspondencia salen en la plantilla del cliente, una hoja
    # por caja, y nunca en la planilla genérica: así lo pidió el operador.
    # Las demás filas, si las hay, van en la planilla de siempre, y las dos
    # viajan juntas en un .zip.
    trabajos = list(dict.fromkeys(str(row.get("job_id") or "") for row in rows))
    con_indice = {j for j in trabajos if indice_del_trabajo(ctx.settings.output_dir, j)}
    if con_indice:
        rows = [row for row in rows if row.get("job_id") not in con_indice]
        with tempfile.TemporaryDirectory() as folder:
            indice = libro_de_indices(
                ctx.settings.output_dir, [j for j in trabajos if j in con_indice], Path(folder)
            )
            if indice is None:
                raise HTTPException(
                    status_code=500,
                    detail="No se pudieron leer los Índices Electrónicos de esas cajas",
                )
            contenido = indice.read_bytes()
            if not rows:
                return Response(
                    content=contenido,
                    media_type=XLSX_MEDIA,
                    headers={"Content-Disposition": f'attachment; filename="{NOMBRE_DEL_INDICE}"'},
                )
            generica = _planilla_generica(rows, q, Path(folder))
            paquete = io.BytesIO()
            with zipfile.ZipFile(paquete, "w", zipfile.ZIP_DEFLATED) as zipf:
                zipf.writestr(NOMBRE_DEL_INDICE, contenido)
                zipf.writestr("inventario.xlsx", generica)
        return Response(
            content=paquete.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="inventario.zip"'},
        )

    with tempfile.TemporaryDirectory() as folder:
        content = _planilla_generica(rows, q, Path(folder))
    return Response(
        content=content,
        media_type=XLSX_MEDIA,
        headers={"Content-Disposition": 'attachment; filename="inventario.xlsx"'},
    )


def _planilla_generica(rows: list[dict], q: str | None, folder: Path) -> bytes:
    """La planilla de siempre, para lo que no es una caja de correspondencia."""
    try:
        from ...adapters.excel_inventory import ExcelRunInventory
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="El inventario en Excel necesita openpyxl instalado en el servicio",
        ) from None

    written = ExcelRunInventory().write(
        rows,
        folder,
        source=f"Inventario completo{f' — filtro: {q}' if q else ''}",
        delivered_to="cada resolución en la carpeta de su documento",
    )
    return written.read_bytes()

@router.get("/api/inventory.csv")
async def inventory_csv(ctx: Ctx, q: str | None = Query(None, max_length=MAX_BUSQUEDA)) -> Response:
    texto = await asyncio.to_thread(lambda: ctx.ledger.as_csv(_filtrar(ctx.ledger.rows(), q)))
    return Response(
        # The BOM is what makes Excel open a UTF-8 CSV without mangling accents,
        # and a spreadsheet is where this file is actually read.
        content="﻿" + texto,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="inventario.csv"'},
    )

#: Los campos por los que se busca una unidad en el archivo. Todos los que
#: describen el papel o de dónde salió, y ninguno de los internos: el id de un
#: trabajo es un hexadecimal de 32 letras que nadie teclea y que hace que
#: cualquier búsqueda de tres cifras devuelva media base.
CAMPOS_BUSCABLES = (
    "code",
    "title",
    "type",
    "fecha",
    "nic",
    "pages",
    "source_document",
    "file_name",
    "operator",
    "recorded_at",
    # La carpeta raíz o el lote del que salió: «UPD3859771» encuentra todos
    # sus PDF aunque ninguno se llame así.
    "origen",
)

def _matches(row: dict, needle: str) -> bool:
    """Si una fila del inventario responde a lo que se escribió en el buscador.

    Por cualquier dato que la describa -- su número, su tipo documental, su
    fecha, el NIC del expediente, el PDF del que salió, quién lo procesó -- y
    no sólo por su nombre de archivo. Es lo que pidió el operador: "buscar
    documento por cualquier parámetro relacionado".

    Varias palabras se exigen **todas**, y en cualquier campo: "factura 2022"
    encuentra las facturas del año pasado sin que ninguno de los dos términos
    tenga que estar en el mismo dato. Es como se busca en cualquier sitio, y
    con una sola caja de texto es lo que permite acotar de verdad.

    Sin tildes a los dos lados, porque el OCR las pone y las quita a su antojo
    y quien busca no va a escribirlas dos veces.
    """
    heno = strip_accents(
        " ".join(str(row.get(campo) or "") for campo in CAMPOS_BUSCABLES)
    ).lower()
    return all(termino in heno for termino in strip_accents(needle).lower().split())

def _filtrar(rows: list[dict], q: str | None) -> list[dict]:
    """Las filas que responden al buscador, o todas si no se escribió nada.

    Es el único filtro del archivo y lo usan las cuatro salidas que lo tienen
    -- la lista de resoluciones, la de documentos, el Excel y el CSV -- para
    que lo que se ve en pantalla sea exactamente lo que se descarga. Eran
    cuatro copias del mismo bucle, y una de ellas era distinta.
    """
    needle = (q or "").strip()
    if not needle:
        return rows
    return [row for row in rows if _matches(row, needle)]
