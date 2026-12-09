from __future__ import annotations

import csv
import io
import json
import logging
import threading
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from ..application.inventory import rows_of
from ..domain.resolutor_del_re import avisos_pendientes

logger = logging.getLogger(__name__)

LEDGER_COLUMNS = (
    "recorded_at",
    "source_document",
    "code",
    "title",
    # Qué clase de papel es, con el nombre del catálogo del archivo. Detrás del
    # asunto porque se lee en ese orden -- qué es, y luego de qué trata -- y
    # antes del archivo porque el nombre del archivo ya lo lleva dentro.
    "type",
    #: El NIC del expediente del que salió. Es de la caja y no del documento,
    #: pero se repite en cada fila a propósito: es con lo que el archivo
    #: identifica al suscriptor y por lo que alguien busca dentro de tres años.
    "nic",
    #: La fecha del documento, leída de sus páginas. Es lo que permite ordenar
    #: una caja en el tiempo sin abrirla, y lo que el FUID llama fecha extrema
    #: final.
    "fecha",
    "file_name",
    "page_count",
    "first_page",
    "last_page",
    "pages",
    # Cuáles de esas páginas entraron como anexo. En rangos, igual que las
    # otras: "4-7" y no cuatro enteros.
    "attachments",
    "job_id",
    "operator",
    "source_pages",
)


def _origen_de(report: dict) -> dict[str, str]:
    """Las columnas que dicen de qué carpeta o lote salió un documento.

    Vacío para lo que se cargó suelto, para no llenar el archivo de nulos. Sólo
    las guarda el archivo JSONL: la base MySQL no tiene dónde, y allí el
    Archivo sigue mostrando cada PDF por su lado, como hasta ahora.
    """
    origen = report.get("origen")
    if not isinstance(origen, dict) or not origen.get("id"):
        return {}
    columnas = {
        "origen_id": str(origen["id"]),
        "origen": str(origen.get("nombre") or ""),
        "origen_tipo": str(origen.get("tipo") or ""),
    }
    if origen.get("inventario"):
        columnas["origen_inventario"] = str(origen["inventario"])
    if origen.get("procesos"):
        columnas["origen_procesos"] = str(origen["procesos"])
    return columnas


def _compact(page_numbers: list[int]) -> str:
    """Page numbers as ranges: forty integers read as "12-51"."""
    if not page_numbers:
        return ""
    parts: list[str] = []
    start = previous = page_numbers[0]
    for number in page_numbers[1:]:
        if number == previous + 1:
            previous = number
            continue
        parts.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = number
    parts.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(parts)


class InventoryReads:
    """Lo que se deduce de las filas, sin importar dónde estén guardadas.

    Un almacén de inventario sólo tiene que saber devolver ``rows()``; contar
    documentos, códigos y páginas se hace igual sobre un archivo que sobre una
    base de datos. Tenerlo escrito una sola vez es lo que impide que el archivo
    y la base respondan cosas distintas a la misma pregunta.
    """

    def rows(self) -> list[dict]:  # pragma: no cover - lo implementa cada almacén
        raise NotImplementedError

    def _derivado(self, que: str, calcular):
        """Lo que se deduce de las filas, calculado una vez por cada versión de ``rows()``.

        El almacén que guarda su lectura devuelve la **misma** lista mientras no
        cambia: entonces el resumen, los documentos y los trabajos tampoco
        cambian. Medido sobre el libro de este equipo (22 709 filas, 2026-12-09):
        ``documents()`` 24 ms y ``summary()`` 20 ms en cada petición del Archivo,
        que recarga con cada PDF que termina. El almacén que lee de nuevo cada
        vez -- MySQL -- da otra lista y se calcula como siempre.
        """
        filas = self.rows()
        memoria = self.__dict__.setdefault("_derivados", {})
        guardado = memoria.get(que)
        if guardado is not None and guardado[0] is filas:
            return guardado[1]
        valor = calcular(filas)
        memoria[que] = (filas, valor)
        return valor

    def documents(self) -> list[dict]:
        """One entry per source document ever processed, newest first.

        The ledger records resolutions; this folds them back into the documents
        they came from, which is the unit an operator looks for afterwards. It
        is derived rather than stored because the rows are the truth and a
        second copy of the same facts is a second thing to keep in step.
        """
        return [dict(entry, codes=list(entry["codes"]), types=list(entry["types"])) for entry in self._derivado("documents", self._documents_de)]

    @staticmethod
    def _documents_de(rows: list[dict]) -> list[dict]:
        by_job: dict[str, dict] = {}
        for row in rows:
            job_id = row.get("job_id") or ""
            entry = by_job.get(job_id)
            if entry is None:
                entry = by_job[job_id] = {
                    "job_id": job_id,
                    "source_document": row.get("source_document") or "",
                    "processed_at": row.get("recorded_at") or "",
                    "resolutions": 0,
                    "pages": 0,
                    "codes": [],
                    "operator": row.get("operator"),
                    # Per-document facts, identical on every row of the
                    # document, so the first one seen is the answer.
                    "source_pages": int(row.get("source_pages") or 0),
                    "bytes": int(row.get("source_bytes") or 0),
                    "review": int(row.get("review") or 0),
                    # Qué tipos documentales salieron de él: «ACTA DE CONSEJO»
                    # dice a la tarjeta del Archivo que es un acta, y que su
                    # inventario es el de actas y no el de resoluciones.
                    "types": [],
                    # La carpeta o el lote del que salió, si no se cargó
                    # suelto. Es lo que reúne sus PDF en una sola tarjeta.
                    "origen_id": row.get("origen_id"),
                    "origen": row.get("origen"),
                    "origen_tipo": row.get("origen_tipo"),
                    "origen_inventario": row.get("origen_inventario"),
                    "origen_procesos": row.get("origen_procesos"),
                }
            tipo = row.get("type")
            if tipo and tipo not in entry["types"] and len(entry["types"]) < 8:
                entry["types"].append(tipo)
            entry["resolutions"] += 1
            entry["pages"] += int(row.get("page_count") or 0)
            # Enough codes to recognise the document, not enough to be a list.
            if len(entry["codes"]) < 8:
                entry["codes"].append(row.get("code"))
            recorded = row.get("recorded_at") or ""
            if recorded and recorded < entry["processed_at"]:
                entry["processed_at"] = recorded
        return list(by_job.values())

    def job_ids(self) -> set[str]:
        """Jobs the ledger still refers to, so their output is never swept."""
        return set(self._derivado("job_ids", lambda rows: frozenset(row["job_id"] for row in rows if row.get("job_id"))))

    def summary(self) -> dict[str, object]:
        return dict(self._derivado("summary", self._summary_de))

    @staticmethod
    def _summary_de(rows: list[dict]) -> dict[str, object]:
        return {
            "resolutions": len(rows),
            "documents": len({row.get("source_document") for row in rows}),
            "codes": len({row.get("code") for row in rows}),
            "pages": sum(int(row.get("page_count") or 0) for row in rows),
        }

    def as_csv(self, rows: list[dict] | None = None) -> str:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=LEDGER_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows if rows is not None else self.rows():
            writer.writerow({column: row.get(column, "") for column in LEDGER_COLUMNS})
        return buffer.getvalue()


class InventoryLedger(InventoryReads):
    """Every resolution PDF the system has ever produced, one line each.

    A per-document ``inventory.json`` answers "what came out of this file". It
    cannot answer "which document did resolution 00086 come from", which is the
    question actually asked once a few hundred documents have gone through. This
    is that index: append-only JSONL, so recording a finished job is one write at
    the end of a file and never a rewrite of the whole thing.

    It outlives the job registry on purpose. Clearing the screen forgets jobs;
    the ledger is the record that the work happened.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        #: Cached parse, invalidated by the file's own size and mtime. A screen
        #: that polls the inventory must not re-read a 50,000-line file each time.
        self._cache: list[dict] | None = None
        self._signature: tuple[int, int] | None = None

    @property
    def path(self) -> Path:
        return self._path

    def record(
        self,
        job_id: str,
        report: dict,
        operator: str | None = None,
        source_bytes: int = 0,
    ) -> int:
        """Append one line per generated file. Returns how many were written."""
        inventory = report.get("inventory") or {}
        items = rows_of(report)
        if not items:
            return 0

        recorded_at = datetime.now(UTC).isoformat()
        source = inventory.get("source_document") or report.get("document") or ""
        # Facts about the document, repeated on each of its rows. The archive
        # shows a card per document and would otherwise have blanks where the
        # size and the review count should be.
        source_pages = int(inventory.get("source_pages") or report.get("page_count") or 0)
        review = len(avisos_pendientes(report.get("review_queue")))
        nic = report.get("nic") or None
        origen = _origen_de(report)
        lines = [
            json.dumps(
                {
                    "recorded_at": recorded_at,
                    "source_document": source,
                    "code": item["code"],
                    "title": item.get("title"),
                    # Los dos datos que la clasificación y la segmentación
                    # producen y que antes se quedaban en el informe del
                    # trabajo: el tipo documental y qué páginas de la unidad
                    # son anexos. El informe se borra al limpiar la pantalla y
                    # el libro mayor no, así que lo que no llegue aquí no
                    # existe pasado mañana.
                    "type": item.get("type"),
                    "nic": nic,
                    "fecha": item.get("fecha"),
                    "file_name": item["file_name"],
                    "page_count": item["page_count"],
                    "first_page": item["first_page"],
                    "last_page": item["last_page"],
                    "pages": _compact(item.get("page_numbers") or []),
                    "attachments": _compact(item.get("attachments") or []),
                    "job_id": job_id,
                    "operator": operator,
                    "source_pages": source_pages,
                    "source_bytes": source_bytes,
                    "review": review,
                    **origen,
                },
                ensure_ascii=False,
            )
            for item in items
        ]

        # En binario: los mismos bytes en Linux y en Windows -- en modo texto,
        # Windows escribe «\r\n» y el libro crecería más de lo que se escribió.
        datos = ("\n".join(lines) + "\n").encode("utf-8")
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            antes = self._firma()
            with self._path.open("ab") as handle:
                handle.write(datos)
            self._con_lo_anadido(antes, [json.loads(line) for line in lines], len(datos))
        return len(lines)

    def _firma(self) -> tuple[int, int] | None:
        try:
            stat = self._path.stat()
        except OSError:
            return None
        return (stat.st_size, stat.st_mtime_ns)

    def _con_lo_anadido(self, antes: tuple[int, int] | None, nuevas: list[dict], escritos: int) -> None:
        """Las filas recién añadidas, delante de la lectura guardada, sin volver a leer el libro.

        Antes cada PDF terminado tiraba la lectura y la siguiente petición del
        Archivo releía el libro entero: 285 ms con 22 709 filas, y crece con cada
        corrida (2026-12-09). Sólo si la lectura guardada era la del libro de antes
        de añadir y el libro creció justo lo escrito -- nadie más lo tocó --; si
        no, se lee de nuevo, como siempre.
        """
        despues = self._firma()
        if (
            self._cache is None
            or antes is None
            or despues is None
            or self._signature != antes
            or despues[0] != antes[0] + escritos
        ):
            self._cache = None
            return
        self._cache = [*reversed(nuevas), *self._cache]
        self._signature = despues

    def update(self, job_id: str, file_name: str, changes: dict) -> dict | None:
        """Edit one recorded row in place. Returns the row as it now stands.

        Appending is the hot path and stays an append; editing is rare enough
        that rewriting the file is the honest implementation rather than a
        tombstone scheme nobody would remember to compact.
        """
        return self._rewrite(job_id, file_name, changes)

    def remove(self, job_id: str, file_name: str) -> dict | None:
        """Drop one recorded row. Returns what was removed, or ``None``."""
        return self._rewrite(job_id, file_name, None)

    def remove_document(self, job_id: str) -> int:
        """Drop every row of one document. Returns how many rows went.

        A document is not a row here -- it is however many resolutions came out
        of it -- so forgetting one means forgetting all of them at once. Doing it
        row by row would leave a half-erased document on screen if the second
        call failed.
        """
        return self._rewrite_documents({job_id}, None).get(job_id, 0)

    def remove_documents(self, job_ids: Iterable[str]) -> dict[str, int]:
        """Drop every row of several documents in one rewrite. Returns the rows that went, per document.

        Borrar en lote documento a documento reescribía el libro entero por cada
        uno: con 22 MB, unos 0,7 s por documento, seis minutos para quinientos
        (2026-12-09). Uno que no tenga filas no sale en la respuesta.
        """
        return self._rewrite_documents(set(job_ids), None)

    def rename_document(self, job_id: str, source_document: str) -> int:
        """Rename a processed document. Returns how many rows were touched.

        The name lives on every row of the document, so the correction has to
        reach all of them: a document whose rows disagree about their own origin
        shows up twice in the archive.
        """
        return self._rewrite_documents({job_id}, {"source_document": source_document}).get(job_id, 0)

    def _rewrite_documents(self, job_ids: set[str], changes: dict | None) -> dict[str, int]:
        with self._lock:
            try:
                lines = self._path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return {}

            kept: list[str] = []
            touched: dict[str, int] = {}
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    row = json.loads(stripped)
                except json.JSONDecodeError:
                    kept.append(stripped)
                    continue

                job_id = row.get("job_id")
                if job_id not in job_ids:
                    kept.append(stripped)
                    continue

                touched[job_id] = touched.get(job_id, 0) + 1
                if changes is None:
                    continue
                kept.append(json.dumps({**row, **changes}, ensure_ascii=False))

            if not touched:
                return {}

            scratch = self._path.with_suffix(".jsonl.tmp")
            body = "\n".join(kept)
            scratch.write_text(f"{body}\n" if kept else "", encoding="utf-8")
            scratch.replace(self._path)
            self._cache = None
            return touched

    def _rewrite(self, job_id: str, file_name: str, changes: dict | None) -> dict | None:
        with self._lock:
            try:
                lines = self._path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return None

            kept: list[str] = []
            touched: dict | None = None
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    row = json.loads(stripped)
                except json.JSONDecodeError:
                    kept.append(stripped)
                    continue

                if touched is None and row.get("job_id") == job_id and row.get("file_name") == file_name:
                    if changes is None:
                        touched = row
                        continue
                    row = {**row, **{k: v for k, v in changes.items() if v is not None}}
                    touched = row
                    kept.append(json.dumps(row, ensure_ascii=False))
                    continue
                kept.append(stripped)

            if touched is None:
                return None

            # Written beside the ledger and moved into place, so a crash halfway
            # through leaves the previous file intact rather than a half ledger.
            scratch = self._path.with_suffix(".jsonl.tmp")
            body = "\n".join(kept)
            scratch.write_text(f"{body}\n" if kept else "", encoding="utf-8")
            scratch.replace(self._path)
            self._cache = None
            return touched

    def rows(self) -> list[dict]:
        """Every recorded file, newest first. Cached until the file changes."""
        with self._lock:
            try:
                stat = self._path.stat()
            except OSError:
                self._cache, self._signature = [], None
                return []

            signature = (stat.st_size, stat.st_mtime_ns)
            if self._cache is not None and self._signature == signature:
                return self._cache

            rows: list[dict] = []
            with self._path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        # A torn last line from a hard kill loses one row, never
                        # the ledger.
                        logger.warning("skipping malformed ledger line")

            rows.reverse()
            self._cache, self._signature = rows, signature
            return rows

