"""La entrega de las actas: sueltas o por libro en su carpeta espejo, su inventario y el FUID de cada carpeta.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .. import constancia as constancias
from ..constancia import Constancia
from ..errores import explicar_fallo
from ..jobs import Job
from . import archivos as disco
from .archivos import _explicar_la_entrega, unique_path
from .modelo import (
    AVISOS_EN_PANTALLA,
    INVENTARIO_GENERAL_CADA,
    Delivery,
    Entrega,
    FolderRun,
)

logger = logging.getLogger(__name__)


class EntregaDeActas:
    """Las actas en su espejo, sin pisar el nombre de otra suelta, y sus inventarios."""

    def _sin_pisar_otra_suelta(
        self, run: FolderRun, job: Job, origin: Path, filas: list[dict]
    ) -> list[dict]:
        """Las filas del acta suelta, con el nombre de su fila sólo si no es ya el de otro PDF de su carpeta.

        El acta que ya era un PDF se entrega con el nombre de su fila --
        «01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf» --,
        y dos de la misma UPD pueden llamarse igual: la misma acta escaneada dos
        veces. La copia de la segunda pisaba a la primera sin avisar (la
        revisión, 2026-11-13). Si el nombre ya es de otro origen -- en esta
        corrida, en la constancia de otro o un archivo que nadie reclama --, se
        entrega con el del cliente, que en su carpeta es único, y se avisa.
        Se llama con el cerrojo de su carpeta espejo (H6) o con ``run.cerrojo``
        tomado: dos PDF del mismo espejo nunca eligen nombre a la vez. Lo que
        guarda por espejo (``nombres_de_sueltas``, ``duenos_por_espejo``) sólo
        lo toca quien tiene ese espejo.
        """
        from ...application.acta_consejo import SE_ENTREGA_COMO

        report = job.report or {}
        nombre = Path(str(report.get("nombre_del_pdf") or "")).name.strip()
        if not nombre:
            return filas
        espejo = self._espejo(run, origin)
        propio = str(self._relative(run, origin))
        duenos = run.nombres_de_sueltas.setdefault(str(espejo), {})
        dueno = duenos.get(nombre.lower()) or self._dueno_del_nombre(
            espejo, nombre, propio, run.duenos_por_espejo
        )
        if dueno is None or dueno == propio:
            duenos[nombre.lower()] = propio
            return filas
        report.pop("nombre_del_pdf", None)
        sin_el_nombre = [
            {**fila, "resultado": str(fila.get("resultado") or "").split(f"; {SE_ENTREGA_COMO} ")[0]}
            for fila in filas
        ]
        report["inventario_actas"] = sin_el_nombre
        self._avisar(
            run,
            f"«{origin.name}»: «{nombre}» ya es de «{Path(dueno).name}» en la misma carpeta; "
            "se entrega con su nombre de origen para no pisarlo.",
        )
        return sin_el_nombre

    @staticmethod
    def _dueno_del_nombre(
        espejo: Path,
        nombre: str,
        propio: str,
        memoria: dict[str, tuple[int, dict[str, list[str]]]] | None = None,
    ) -> str | None:
        """Qué otro origen tiene ya ``nombre`` en ``espejo``, por las constancias de sus PDF; ``None`` si nadie.

        Un archivo con ese nombre que no reclama ninguna constancia -- de una
        entrega sin constancia, o puesto a mano -- tampoco se pisa.

        Las constancias del espejo se leían enteras por cada acta suelta: con
        cientos de actas en una carpeta, cuadrático y bajo el cerrojo de la
        corrida (H5, 2026-12-09). Con ``memoria`` se leen una vez por versión
        de su carpeta -- la fecha de modificación cambia cuando alguien deja
        otra constancia --, y cada pregunta después es un ``stat``.
        """
        clave = nombre.lower()
        reclaman = EntregaDeActas._quienes_reclaman(espejo, memoria).get(clave, [])
        otro = next((origen for origen in reclaman if origen != propio), None)
        if otro is not None:
            return otro
        reclamado = propio in reclaman
        try:
            existe = (espejo / nombre).exists()
        except OSError:
            existe = False
        return f"{nombre} (ya estaba en la carpeta)" if existe and not reclamado else None

    @staticmethod
    def _quienes_reclaman(
        espejo: Path, memoria: dict[str, tuple[int, dict[str, list[str]]]] | None
    ) -> dict[str, list[str]]:
        """Cada nombre en minúsculas y los orígenes cuyas constancias lo reclaman, en el orden de sus constancias."""
        carpeta = espejo / constancias.CARPETA_DE_ACTAS
        try:
            version = carpeta.stat().st_mtime_ns
        except OSError:
            version = -1
        guardado = memoria.get(str(espejo)) if memoria is not None else None
        if guardado is not None and guardado[0] == version and version != -1:
            return guardado[1]
        reclaman: dict[str, list[str]] = {}
        try:
            rutas = sorted(carpeta.glob("*.json")) if version != -1 else []
        except OSError:
            rutas = []
        for ruta in rutas:
            otra = constancias.leer(ruta)
            if otra is None:
                continue
            for archivo in otra.archivos:
                quienes = reclaman.setdefault(str(archivo.get("ruta") or "").lower(), [])
                if otra.origen not in quienes:
                    quienes.append(otra.origen)
        if memoria is not None:
            memoria[str(espejo)] = (version, reclaman)
        return reclaman

    def _entregar_actas(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int] = (0, 0)
    ) -> Entrega:
        """Deja en la carpeta espejo del destino el resultado de este PDF de actas.

        * Un libro que se dividió: sus actas, en una carpeta con el nombre del
          libro (``UPD3859772\\2N° 002…\\03_ACTA-EXTRAORDINARIA-NO-017….pdf``).
        * Un PDF que ya era un acta, cuando se pidió dividir: el PDF tal cual,
          para que el destino quede completo como la fuente, con el nombre de
          su fila si el trabajo lo trae (``nombre_del_pdf``, 2026-11-13:
          «01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf»).
        * Si sólo se pidió inventariar, no se copia ningún PDF: el destino lleva
          la misma estructura de carpetas, cada una con su Excel.

        Volver a procesar **reemplaza** lo que había en vez de dejar al lado un
        «(2)», igual que el Excel: el operador espera la sesión con su nombre,
        no dos copias que discrepan.
        """
        from ...application.task import TaskKind

        report = job.report or {}
        espejo = self._espejo(run, origin)
        producido = self._settings.output_dir / job.id
        salidas = report.get("outputs") or []
        if salidas:
            copias = [(producido / salida, espejo / salida) for salida in salidas]
        elif run.task in (str(TaskKind.SPLIT), str(TaskKind.BOTH)):
            # Desde la copia que se procesó: un origen de la red no es una ruta
            # de este equipo, y copiarlo por su nombre daba «No se encontró…
            # se movió, se renombró o se borró» (Z:, 2026-10-29). Con el
            # nombre de su fila del FUID, no con el del cliente (2026-11-13).
            nombre = Path(str(report.get("nombre_del_pdf") or "")).name.strip() or origin.name
            copias = [(self._copia_local(run, origin), espejo / nombre)]
        else:
            copias = []
        ruta_de_la_constancia = self._ruta_de_la_constancia(run, origin, actas=True)
        entrega = Entrega(base=espejo, constancia=ruta_de_la_constancia, archivos=[hasta for _, hasta in copias])
        with run.cerrojo:
            rehacer = run.a_rehacer.pop(str(origin), None)
        if rehacer is not None and rehacer[1] is not None:
            # Sólo con constancia: el espejo lo comparten varios PDF y, sin la
            # lista de lo suyo, se reemplaza al copiar, como siempre.
            self._apartar_lo_anterior(run, espejo, rehacer[1], rehacer[0])
            with run.cerrojo:
                run.rehechos += 1
        # La espejo la comparten todos los PDF de la subcarpeta: la constancia
        # «entregando» ya lista lo que se va a copiar, para poder apartarlo si
        # la copia se corta.
        self._escribir_constancia(
            ruta_de_la_constancia,
            Constancia(
                origen=str(self._relative(run, origin)),
                tamano=huella[0],
                modificado_ns=huella[1],
                job_id=job.id,
                archivos=[{"ruta": hasta.relative_to(espejo).as_posix(), "bytes": -1} for _, hasta in copias],
            ),
            entrega,
        )
        for desde, hasta in copias:
            try:
                hasta.parent.mkdir(parents=True, exist_ok=True)
                disco._copiar(desde, hasta, self._al_entregar(run, origin))
                entrega.copias.append((desde, hasta))
            except OSError as error:
                logger.warning("no se pudo entregar %s: %s", hasta.name, error)
                entrega.fallos.append(f"«{hasta.name}»: {_explicar_la_entrega(error, hasta)}")
                # El espejo se reemplaza al copiar: se reintenta al mismo nombre.
                entrega.pendientes.append((desde, hasta, True))
                continue
            with run.cerrojo:
                run.record(
                    Delivery(
                        file_name=hasta.name,
                        source_document=str(self._relative(run, origin)),
                        destination=str(hasta.parent),
                    )
                )
        return entrega

    @classmethod
    def _ruta_del_inventario(cls, run: FolderRun) -> Path:
        """Dónde queda el inventario general: «00.FUID GENERAL.xlsx» en la carpeta espejo de la elegida.

        Uno por carpeta elegida, dentro de la suya en el destino --
        ``DESTINO\\14. ENFERMERIA 3277-3283 P\\00.FUID GENERAL.xlsx`` --: en la
        raíz del destino, dos carpetas lanzadas al mismo destino se pisaban el
        general y la primera bajaba el de la segunda (2026-10-30).

        Se calcula antes de leer nada porque cada trabajo la apunta en el
        inventario al crearse: es lo que deja descargarlo desde el Archivo
        cuando la corrida ya no está en memoria.
        """
        from ..indices import NOMBRE_DEL_FUID_GENERAL

        return cls._en_destino(run, cls._raiz(run)) / NOMBRE_DEL_FUID_GENERAL

    def _escribir_inventario_de_actas(
        self, run: FolderRun, solo_carpeta: str | None = None
    ) -> None:
        """Deja en el espejo del destino el FUID de cada subcarpeta.

        Cada subcarpeta que tenga PDF lleva el suyo, sólo con sus filas --
        ``DESTINO\\…\\UPD3859772\\UPD3859772__FUID.xlsx`` --: quien abre
        ``UPD3859772`` en el destino encuentra ahí su inventario, como encontraría
        los papeles en la caja. El general, con todas las filas de la corrida,
        lo escribe ``_escribir_generales`` en la carpeta espejo de la elegida
        («00.FUID GENERAL.xlsx»). Las filas van en el orden de la carpeta y
        numeradas desde 1, y los folios de las actas se encadenan dentro de cada
        subcarpeta.

        Es el mismo FUID para todas las habilidades -- actas de consejo, de
        grado, historias académicas, matrículas -- desde el 2026-10-29 (ver
        ``adapters/fuid_de_la_entrega.py``).

        Volver a procesar la misma carpeta al mismo destino **actualiza** esos
        archivos en vez de dejar al lado un «(2)». Sólo si uno está abierto en
        Excel -- que lo bloquea -- se escribe con otro nombre, y la pantalla
        enseña cuál.

        Que falle no deshace nada: las filas siguen en la corrida y cada PDF
        conserva su propio FUID junto a su trabajo.

        ``solo_carpeta`` es la escritura de en medio de la corrida: el FUID de
        esa subcarpeta. Sin ella se escriben los de todas las que cambiaron
        desde su última escritura, que es lo que se hace al terminar.

        En dos tiempos (2026-10-30): bajo ``run.cerrojo`` sólo se copian las
        filas y se decide qué escribir; los Excel se escriben fuera de él, de
        uno en uno, para que las entregas en paralelo no esperen detrás. Se
        llama sin el cerrojo de la corrida tomado.
        """
        with run.cerrojo_de_escritura:
            # Que falle -- una fila con un dato que no se esperaba, un Excel
            # abierto -- no tumba la entrega: se anota y la corrida sigue, como
            # antes de partir la escritura en dos tiempos.
            try:
                with run.cerrojo:
                    plan = self._plan_de_inventarios(run, solo_carpeta)
                if plan is None:
                    return
                escritos = self._escribir_el_plan(run, plan)
                with run.cerrojo:
                    self._aplicar_lo_escrito(run, plan, escritos)
            except Exception as error:  # noqa: BLE001 - lo leído sigue en la corrida
                logger.warning("no se pudo escribir el FUID de la carpeta", exc_info=True)
                with run.cerrojo:
                    run.inventario_error = explicar_fallo(error)

    def _plan_de_inventarios(self, run: FolderRun, solo_carpeta: str | None) -> dict | None:
        """Qué hay que escribir, con las filas ya copiadas. Bajo ``run.cerrojo``."""
        if not run.inventario_filas:
            return None
        # De la lista de todas las filas, que es la de verdad, agrupadas por
        # su subcarpeta.
        de_todas: dict[str, list[dict]] = {}
        for fila in run.inventario_filas:
            de_todas.setdefault(str(fila.get("carpeta") or ""), []).append(fila)
        if solo_carpeta is None and len(run.inventario_filas) == run.inventario_escritas and not any(
            self._cambio(run, carpeta, len(filas)) for carpeta, filas in de_todas.items()
        ):
            return None
        from ...adapters.fuid_de_la_entrega import filas_del_fuid, ruta_del_fuid
        from ...application.acta_consejo import (
            inventario_de_la_carpeta,
            validar_inventario,
        )

        raiz = self._raiz(run)
        con_general = (
            solo_carpeta is None
            or time.monotonic() - run.inventario_general_en >= INVENTARIO_GENERAL_CADA
        )
        if solo_carpeta is None:
            # Al terminar o al detener: las subcarpetas que cambiaron desde su
            # última escritura. Reescribirlas todas costaba minutos en una
            # carpeta de cientos de UPD que ya estaban al día.
            carpetas = [carpeta for carpeta, filas in de_todas.items() if self._cambio(run, carpeta, len(filas))]
        else:
            # Sólo la subcarpeta del PDF que llegó: sus folios se deducen
            # dentro de ella y nunca de una a otra, así que bastan sus filas.
            carpetas = [solo_carpeta]
            de_todas = {solo_carpeta: run.filas_por_carpeta.get(solo_carpeta, [])}
        fuids: list[tuple[str, list, Path, tuple[int, int]]] = []
        for carpeta in carpetas:
            suyas = [dict(fila) for fila in de_todas.get(carpeta, [])]
            ordenadas = inventario_de_la_carpeta(suyas)
            filas = filas_del_fuid(ordenadas)
            version = (run.version_de_carpeta.get(carpeta, 0), len(suyas))
            if carpeta and filas:
                # El que ya se escribió, por si se escribió con otro nombre
                # porque el suyo estaba abierto; si no, el de la subcarpeta.
                # Sin filas -- sólo hojas de una ceremonia, o lo de antes de la
                # primera ficha -- no hay FUID que escribir.
                ya = run.inventarios_de_carpeta.get(carpeta)
                fuids.append((carpeta, filas, Path(ya) if ya else ruta_del_fuid(self._en_destino(run, carpeta)), version))
            else:
                run.version_escrita[carpeta] = version
        # El control de calidad de toda la corrida, cada
        # ``INVENTARIO_GENERAL_CADA`` y al terminar. El FUID general lo escribe
        # ``_escribir_generales``, con todas las habilidades. Ningún otro Excel:
        # el de actas de consejo, con su resumen, lo quitó el operador el
        # 2026-11-11 («todo se unificará en uno solo y es el FUID»).
        validacion = None
        if con_general or solo_carpeta == raiz:
            validacion = validar_inventario(inventario_de_la_carpeta([dict(fila) for fila in run.inventario_filas]))
        return {
            "fuids": fuids,
            "validacion": validacion,
            "con_general": con_general,
            "completa": solo_carpeta is None,
            "filas": len(run.inventario_filas),
        }

    @staticmethod
    def _cambio(run: FolderRun, carpeta: str, filas: int) -> bool:
        """Si las filas de la subcarpeta cambiaron desde que se escribió su FUID; una que no se escribió nunca, sí."""
        return run.version_escrita.get(carpeta) != (run.version_de_carpeta.get(carpeta, 0), filas)

    def _escribir_el_plan(self, run: FolderRun, plan: dict) -> dict:
        """Escribe los FUID del plan, sin el cerrojo de la corrida. Devuelve dónde quedó cada uno."""
        escritos: dict = {"fuids": {}}
        for carpeta, filas, destino, _version in plan["fuids"]:
            escritos["fuids"][carpeta] = str(self._escribir_un_fuid(run, filas, destino, carpeta=carpeta))
        return escritos

    @staticmethod
    def _aplicar_lo_escrito(run: FolderRun, plan: dict, escritos: dict) -> None:
        """Apunta en la corrida lo que se escribió. Bajo ``run.cerrojo``."""
        for carpeta, _filas, _destino, version in plan["fuids"]:
            run.inventarios_de_carpeta[carpeta] = escritos["fuids"][carpeta]
            run.version_escrita[carpeta] = version
        if plan["validacion"] is not None:
            run.inventario_validacion = plan["validacion"]
        if plan["con_general"]:
            # Desde que terminó de escribirse: medido desde antes, una escritura
            # más larga que el intervalo se encadenaba sin pausa.
            run.inventario_general_en = time.monotonic()
        run.inventario_error = None
        if plan["completa"]:
            run.inventario_escritas = plan["filas"]

    @staticmethod
    def _oficina_de(run: FolderRun, carpeta: str | None) -> str | None:
        """La oficina productora del FUID de una subcarpeta.

        La que escribió el operador, si escribió una; si no, la que nombra la
        subcarpeta, de dentro afuera; y si no nombra ninguna, la de la corrida
        (el Excel del cliente o el nombre de la carpeta elegida). Lanzada la
        raíz del repositorio entero, cada facultad lleva la suya en vez de la
        «FACULTAD DE INGENIERIA» de la plantilla (2026-10-30).
        """
        from ...domain.oficina_productora import oficina_de_la_ruta

        if run.oficina_del_operador or not carpeta:
            return run.oficina
        return oficina_de_la_ruta(carpeta) or run.oficina

    @staticmethod
    def _escribir_un_fuid(run: FolderRun, filas: list, destino: Path, *, carpeta: str | None = None) -> Path:
        """Escribe un FUID con la oficina de su carpeta; con otro nombre sólo si el suyo está abierto.

        Y en esa carpeta retira el Excel de actas que el bot dejó en una entrega
        de antes (ver ``FolderRunner._retirar_el_de_actas``).
        """
        from ...adapters.fuid_de_la_entrega import escribir_fuid

        oficina = EntregaDeActas._oficina_de(run, carpeta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            escrito = escribir_fuid(filas, destino, oficina=oficina)
        except PermissionError:
            escrito = escribir_fuid(filas, unique_path(destino.parent, destino.name), oficina=oficina)
        EntregaDeActas._retirar_el_de_actas(run, escrito.parent)
        return escrito

    @staticmethod
    def _retirar_el_de_actas(run: FolderRun, carpeta: Path) -> None:
        """Borra de la carpeta el «ACTAS …__inventario.xlsx» que escribió el bot antes del 2026-11-11.

        El operador eligió que, al volver a entregar la carpeta, el FUID quede
        solo (2026-11-11). Sólo el que escribió el bot -- su hoja «Inventario de
        actas» y el bot como autor --: lo que dejó otro no se toca. Que no se
        pueda -- abierto en Excel -- no detiene nada: se avisa y se queda.
        """
        from ...adapters.fuid_de_la_entrega import retirar_el_excel_de_actas

        try:
            no_se_pudo = retirar_el_excel_de_actas(carpeta)
        except OSError:
            logger.debug("no se pudo mirar el Excel de actas de %s", carpeta, exc_info=True)
            return
        for ruta, error in no_se_pudo:
            aviso = f"No se pudo borrar el Excel de actas viejo «{ruta.name}»: {explicar_fallo(error)}"
            logger.warning("%s: %s", run.source, aviso)
            # Fuera del cerrojo de la corrida, que aquí no se tiene: se toma
            # sólo para anotarlo.
            with run.cerrojo:
                if aviso not in run.avisos:
                    run.avisos.append(aviso)
                    del run.avisos[:-AVISOS_EN_PANTALLA]
