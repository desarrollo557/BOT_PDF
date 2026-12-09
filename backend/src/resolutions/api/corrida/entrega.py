"""La entrega de cada PDF en el destino: plana por NIC o por carpeta, el FUID de la carpeta, las planillas y la lectura de vuelta.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
``copia_exacta``, que las pruebas parchean, se llama como
``aplicacion_entrega.copia_exacta`` y se parchea en ``application.entrega``.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import logging
import os
import time
from collections.abc import Mapping
from pathlib import Path

from ...application import entrega as aplicacion_entrega
from ...application.motor_de_garantia import Veredicto
from ...domain.garantia import Etapa, Hallazgo, auditar_la_entrega, salidas_declaradas
from .. import constancia as constancias
from ..constancia import Constancia, EstadoDeEntrega, Vigencia
from ..errores import explicar_fallo
from ..jobs import Job
from ..retomar import Retomar
from ..rutas_del_equipo import al_operador
from . import archivos as disco
from . import modelo
from .archivos import (
    _explicar_la_entrega,
    _reintentar_si_esta_en_uso,
    _relativa_a,
    _tamano_o_nada,
    unique_path,
)
from .modelo import (
    PREFIJO_DE_PASO,
    Delivery,
    Entrega,
    FolderRun,
    _EntregaPreparada,
    _indice_a_dict,
    _now,
    _numeracion_del_nic,
)

logger = logging.getLogger(__name__)


class EntregaDeLaCorrida:
    """Copiar lo producido al destino, sin pisar nada, y comprobar que llegó entero."""

    def _auditar_la_entrega(self, run: FolderRun, job: Job, origin: Path, entrega: Entrega) -> Veredicto:
        """Lo copiado al destino, leído de vuelta y comparado con su salida local.

        Cada copia con ``copia_exacta`` -- el tamaño y el primer y último MiB --,
        y nada copiado cuando el proceso declaró PDF es la fuga F1 (la búsqueda
        de las salidas falló y la constancia salía completa sin archivos).
        Desde un hilo, fuera de ``run.cerrojo``: lee el destino.
        """
        relativa = str(self._relative(run, origin))

        def auditor() -> list[Hallazgo]:
            esperadas: dict[str, int] = {}
            entregadas: dict[str, tuple[int, bool | None]] = {}
            for desde, hasta in entrega.copias:
                clave = _relativa_a(hasta, entrega.base)
                # Sin su salida local no hay con qué comparar: no cuadra.
                local = _tamano_o_nada(desde)
                esperadas[clave] = -1 if local is None else local
                tamano = _tamano_o_nada(hasta)
                if tamano is not None:
                    entregadas[clave] = (tamano, aplicacion_entrega.copia_exacta(desde, hasta))
            return auditar_la_entrega(salidas_declaradas(job.report), esperadas, entregadas)

        return run.garantia.auditar(relativa, Etapa.ENTREGA, auditor)

    async def _cerrar_las_filas(self, run: FolderRun, path: Path, relativa: str) -> None:
        """Las filas del FUID de un PDF ya cerrado, a la corrida, y el FUID de su subcarpeta (F6)."""
        if not self._sumar_lo_cerrado(run, path):
            return
        if time.monotonic() - run.fuid_escrito_en < modelo.FUID_DE_CARPETA_CADA:
            # Se escribió hace poco: lo de este PDF va con la próxima tanda (H4).
            self._pedir_los_fuid(run)
            return
        try:
            await self._con_tope(
                asyncio.to_thread(self._escribir_los_pendientes, run), f"El FUID de la carpeta de «{relativa}»"
            )
        except Exception as error:  # noqa: BLE001 - el PDF ya está entregado; el FUID se reescribe al cerrar
            logger.warning("no se pudo escribir el FUID de la carpeta de %s", relativa, exc_info=True)
            self._avisar(run, f"El FUID de la carpeta de «{relativa}» se escribirá al cerrar: {explicar_fallo(error)}")

    def _pedir_los_fuid(self, run: FolderRun) -> None:
        """Que los FUID de las subcarpetas que esperan se escriban al cumplirse ``FUID_DE_CARPETA_CADA``. No espera."""
        if run.escritor_fuid is None or run.escritor_fuid.done():
            run.escritor_fuid = asyncio.get_running_loop().create_task(self._escribir_los_fuid_luego(run))

    async def _escribir_los_fuid_luego(self, run: FolderRun) -> None:
        espera = modelo.FUID_DE_CARPETA_CADA - (time.monotonic() - run.fuid_escrito_en)
        if espera > 0:
            await asyncio.sleep(espera)
        if not run.fuid_pendientes:
            return
        try:
            await self._con_tope(asyncio.to_thread(self._escribir_los_pendientes, run), "Los FUID de las carpetas")
        except Exception as error:  # noqa: BLE001 - lo entregado ya está; los FUID se reescriben al cerrar
            logger.warning("no se pudieron escribir los FUID de las carpetas de %s", run.source, exc_info=True)
            self._avisar(run, f"Los FUID de las carpetas se escribirán al cerrar: {explicar_fallo(error)}")

    #: Cuántas veces se reintenta sólo la copia antes de dar la entrega por incompleta.
    VECES_QUE_SE_RECOPIA = 2

    async def _recopiar(self, run: FolderRun, entrega: Entrega, origin: Path) -> None:
        """Reintenta las copias que fallaron, al mismo nombre, con una espera entre medias.

        Fuera del cerrojo mientras se espera; dentro mientras se copia. Lo que
        sale se apunta igual que en la entrega; si algo sigue sin salir, la
        entrega queda incompleta como siempre y el PDF vuelve al final.
        """
        espera = float(getattr(self._settings, "espera_de_reintento", 15.0) or 0)
        for _ in range(self.VECES_QUE_SE_RECOPIA):
            if not entrega.pendientes:
                return
            await asyncio.sleep(espera)
            await asyncio.to_thread(self._copiar_lo_pendiente, run, entrega, origin)

    def _copiar_lo_pendiente(self, run: FolderRun, entrega: Entrega, origin: Path) -> None:
        quedan: list[tuple[Path, Path, bool]] = []
        fallos: list[str] = []
        with contextlib.ExitStack() as cerrojos:
            # En la entrega plana, el orden de cerrojos de ``FolderRun.cerrojo``:
            # el de la corrida sólo para su memoria, nunca con el destino de por medio.
            if self._plana(run):
                from ..correccion_del_re import cerrojo_de_la_carpeta

                cerrojos.enter_context(self._turno_de(run, entrega.base))
                cerrojos.enter_context(cerrojo_de_la_carpeta(entrega.base))
                cerrojos.enter_context(self._entregas)
            elif self._entrega_por_espejo(run):
                from ..correccion_del_re import cerrojo_de_la_carpeta

                # El mismo orden que la plana, con la carpeta espejo (H6).
                cerrojos.enter_context(self._turno_de(run, entrega.base))
                cerrojos.enter_context(cerrojo_de_la_carpeta(entrega.base))
                cerrojos.enter_context(self._entregas)
            else:
                cerrojos.enter_context(self._turno_de(run, entrega.base))
                cerrojos.enter_context(run.cerrojo)
            self._confirmar(run, origin)
            for desde, hasta, reemplaza in entrega.pendientes:
                try:
                    if not reemplaza and hasta.exists():
                        # Otro tomó el nombre mientras tanto: no se pisa.
                        raise FileExistsError(errno.EEXIST, "el nombre ya está ocupado", str(hasta))
                    hasta.parent.mkdir(parents=True, exist_ok=True)
                    disco._copiar(desde, hasta, self._al_entregar(run, origin))
                except OSError as error:
                    quedan.append((desde, hasta, reemplaza))
                    fallos.append(f"«{hasta.name}»: {_explicar_la_entrega(error, hasta)}")
                    continue
                if entrega.archivos is not None and hasta not in entrega.archivos:
                    entrega.archivos.append(hasta)
                entrega.copias.append((desde, hasta))
                with run.cerrojo:
                    run.record(
                        Delivery(
                            file_name=hasta.name,
                            source_document=str(self._relative(run, origin)),
                            destination=str(hasta.parent),
                        )
                    )
        entrega.pendientes = quedan
        entrega.fallos = fallos

    def _deliver(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int] = (0, 0)
    ) -> Entrega:
        """Copy this document's resolutions into the destination folder.

        Copy, not move: the job's own output directory is what the inventory
        links at, and it is the janitor's business to reclaim, not this one's.
        The document's own spreadsheet travels with its PDFs, because whoever
        receives the folder needs to know what arrived without opening the app.
        """
        # Un acta no entrega PDF ni planilla propia: su fila va al Excel de la
        # carpeta, que es lo que se entrega. La planilla de entrega de un
        # documento cuenta las páginas que acabaron en archivos, y de un acta
        # que no se parte diría que se perdieron todas. Se reescribe en cada
        # acta, que cuesta milisegundos, para que el Excel esté siempre al día
        # aunque la corrida se corte.
        # Con otros equipos: el turno de su carpeta del destino y, dentro, que
        # el PDF siga siendo de este equipo (la barrera contra el que vuelve
        # después de que lo dieran por caído).
        if self._entrega_en_el_nic(run, job):
            entrega = self._entregar_en_el_nic(run, job, origin, huella)
        else:
            from ..correccion_del_re import cerrojo_de_la_carpeta

            carpeta = self._output_dir(run, origin, job)
            # En la entrega plana, también el cerrojo de la carpeta del NIC, en
            # el orden de ``FolderRun.cerrojo``: sin coordinación el turno no es
            # nada, y una entrega por aquí y otra por el camino rápido al mismo
            # NIC se cruzaban.
            del_nic: contextlib.AbstractContextManager = contextlib.nullcontext()
            memoria: contextlib.AbstractContextManager = run.cerrojo
            if self._plana(run):
                del_nic = cerrojo_de_la_carpeta(carpeta)
            elif self._entrega_por_espejo(run):
                # H6 (2026-12-09): el cerrojo de su carpeta espejo y el turno de
                # entregas para lo que escribe; el de la corrida, breve y dentro
                # de ``_entregar``, sólo para la memoria. Dos PDF del mismo
                # espejo -- que eligen nombre y apartan en la misma carpeta -- van
                # en fila; los de espejos distintos, a la vez.
                del_nic = contextlib.ExitStack()
                del_nic.enter_context(cerrojo_de_la_carpeta(self._base_de_la_entrega(run, job, origin, carpeta)))
                del_nic.enter_context(self._entregas)
                memoria = contextlib.nullcontext()
            with self._turno_de(run, carpeta), del_nic:
                self._confirmar(run, origin)
                with memoria:
                    entrega = self._entregar(run, job, origin, huella)
                # La lectura de vuelta, con el turno de su carpeta y fuera del
                # cerrojo de la corrida: nadie mueve lo copiado mientras se lee.
                if not entrega.fallos:
                    entrega.garantia = self._auditar_la_entrega(run, job, origin, entrega)
        # Los FUID de las subcarpetas, cuando la constancia de este PDF quede
        # cerrada (``_sumar_lo_cerrado``): antes, se escribían aunque la
        # entrega fallara (F6).
        return entrega

    def _entrega_por_espejo(self, run: FolderRun) -> bool:
        """Si la entrega no plana va con el cerrojo de su carpeta espejo y no con el de la corrida (H6)."""
        return not self._plana(run) and bool(getattr(self._settings, "entrega_por_espejo", False))

    def _base_de_la_entrega(self, run: FolderRun, job: Job, origin: Path, carpeta: Path) -> Path:
        """La carpeta del destino en la que escribe la entrega no plana de un PDF (``Entrega.base``).

        La espejo, si trae actas -- la comparten los PDF de su subcarpeta --; si
        no, la suya. Es la clave de su cerrojo (H6): la misma en ``_deliver``,
        ``_copiar_lo_pendiente`` y ``_dejar_constancia``.
        """
        return self._espejo(run, origin) if (job.report or {}).get("inventario_actas") else carpeta

    def _entrega_en_el_nic(self, run: FolderRun, job: Job) -> bool:
        """Si el PDF se entrega en la carpeta de su NIC por el camino rápido (``_entregar_en_el_nic``).

        La caja de correspondencia con su Índice Electrónico, que es el caso de
        las corridas grandes. Lo demás -- actas, Kingspan, una caja sin índice
        con su planilla -- sigue por ``_entregar`` con el cerrojo de la corrida.
        """
        informe = job.report or {}
        return (
            self._plana(run)
            # Retomar a medias -- sólo las páginas que faltan -- suma a lo ya
            # entregado en vez de rehacerlo: sigue por su camino de siempre.
            and run.retomar in (Retomar.NO, Retomar.TODO)
            and bool(informe.get("indice_electronico"))
            and not informe.get("inventario_actas")
            and job.tipo_documento != "kingspan"
        )

    def _entregar_en_el_nic(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int]
    ) -> Entrega:
        """La entrega plana de un PDF en la carpeta de su NIC: de una vez y sin parar a las demás.

        Hasta el 2026-11-25 cada entrega escribía en el destino con el cerrojo de
        la corrida tomado, y un PC entregaba de uno en uno: unos 20 s por PDF
        contra el Escritorio de un Windows compartido por siete PC, con los ya
        leídos esperando 14-29 min. Ahora:

        - lo que se puede hacer en local -- la lista de PDF, el índice del UPD,
          las citas de cada PDF -- se hace antes, sin ningún turno;
        - una sola sección con el turno de la carpeta entre equipos, el de la
          carpeta en este proceso y el turno de entregas del equipo (el orden de
          ``FolderRun.cerrojo``): la barrera (``_confirmar``), la copia, la
          constancia «completa» y el orden de la carpeta, con el turno tomado
          una vez y no dos; entregas a NIC distintos van a la vez;
        - el cerrojo de la corrida, sólo un momento y sólo para su memoria.

        Si una copia falla, la entrega vuelve sin cerrar y sigue como siempre
        (``_recopiar`` y ``_dejar_constancia``).
        """
        from ..correccion_del_re import cerrojo_de_la_carpeta

        carpeta = self._output_dir(run, origin, job)
        preparada = self._preparar_la_entrega_plana(job)
        # La firma del PDF, antes de los turnos: leer entero un PDF de cientos
        # de MB para su SHA-256 con el turno de entregas tomado paraba las
        # demás entregas del equipo (H11, 2026-12-09).
        firma = self._firma_de(job, origin)
        with self._turno_de(run, carpeta), cerrojo_de_la_carpeta(carpeta), self._entregas:
            self._confirmar(run, origin)
            entrega = self._entregar_plano(run, job, origin, huella, preparada)
            if entrega.ya_estaba is not None or entrega.fallos:
                return entrega
            # La lectura de vuelta, antes de la constancia: lo que no llegó
            # entero no se cierra (F1 y la copia exacta).
            entrega.garantia = self._auditar_la_entrega(run, job, origin, entrega)
            if not entrega.garantia.puede_seguir:
                # Nada a medias en la carpeta del NIC, como cuando una copia
                # falla: lo que esta entrega copió se borra y se rehace entera.
                for copiado in entrega.archivos or []:
                    with contextlib.suppress(OSError):
                        copiado.unlink(missing_ok=True)
                return entrega
            constancia = self._constancia_completa(run, job, origin, huella, entrega, firma=firma)
            # El libro de la garantía, en el disco antes de lo que no tiene vuelta atrás.
            run.garantia.vaciar()
            # Otra vez la barrera, justo antes de lo que no tiene vuelta atrás.
            self._confirmar(run, origin)
            try:
                constancias.escribir(entrega.constancia, constancia, carpeta_existe=True)
                entrega.cerrada = True
            except OSError as error:
                entrega.cerrada = False
                logger.warning("no se pudo cerrar la constancia de %s: %s", origin.name, error)
                self._avisar(run, f"No se pudo guardar la constancia de «{origin.name}»: {explicar_fallo(error)}")
            # La carpeta del NIC, con este UPD ya dentro: numerada seguida y con
            # un solo índice. Con el mismo turno, que es reentrante; sin volver
            # a listarla ni a leer la constancia que se acaba de escribir (H3a).
            self._ordenar_la_caja(
                run,
                carpeta,
                listado=entrega.listado,
                recien=(entrega.constancia, constancia) if entrega.cerrada else None,
            )
        return entrega

    def _preparar_la_entrega_plana(self, job: Job) -> _EntregaPreparada:
        """Lo que la entrega plana necesita y está en este equipo: sin turno ni red."""
        from ...adapters.indice_electronico import leer_indice
        from ..correccion_del_re import citas_del_pdf

        informe = job.report or {}
        producido = self._settings.output_dir / job.id
        try:
            # Recursivo: los documentos de una caja se escriben en una carpeta
            # con el nombre de la caja (ver ``_entregar``).
            archivos = sorted(producido.rglob("*.pdf"))
        except OSError:
            archivos = []
        indice = None
        nombre = informe.get("indice_electronico")
        if nombre:
            try:
                for hoja in sorted(producido.rglob(str(nombre)))[:1]:
                    indice = _indice_a_dict(leer_indice(hoja))
                    # Sus PDF, numerados en el orden de sus filas (2026-11-11).
                    indice["por_fecha"] = bool(informe.get("numerado_por_fecha"))
            except Exception:  # noqa: BLE001 - sin sus filas, el índice de la carpeta sale sin ellas
                logger.warning("no se pudo leer el índice de %s", job.filename, exc_info=True)
        citas = {}
        for archivo in archivos:
            suyas = citas_del_pdf(archivo)
            if suyas is not None:
                citas[archivo] = suyas
        return _EntregaPreparada(archivos=archivos, indice=indice, citas=citas)

    #: Las esperas antes de reintentar una copia que falló por la red, con el turno
    #: de su carpeta tomado: un corte de unos segundos («Host is down») no rehace
    #: un PDF ya leído y pagado.
    ESPERAS_DE_LA_COPIA = (2.0, 5.0, 15.0)

    def _entregar_plano(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int], preparada: _EntregaPreparada
    ) -> Entrega:
        """Copia lo de un PDF en la carpeta de su NIC. Con su turno tomado; la memoria, con ``run.cerrojo`` breve.

        Nada queda a medias: si una copia no sale ni reintentándola, se borra lo
        que esta entrega alcanzó a copiar y vuelve con su fallo, para rehacerse
        entera (su constancia sigue «entregando», con lo que iba a copiar).
        """
        carpeta = self._output_dir(run, origin, job)
        ruta_de_la_constancia = carpeta / self._nombre_de_la_constancia(run, origin)
        prefijo = self._prefijo(run, origin)
        relativa = str(self._relative(run, origin))
        entrega = Entrega(base=carpeta, constancia=ruta_de_la_constancia, archivos=[])
        with run.cerrojo:
            self._retirar_lo_que_sumo(run, origin)
            rehacer = run.a_rehacer.pop(str(origin), None)
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
            # Estricto: quien va a escribir no puede creer vacía una carpeta que
            # no se dejó leer (la red un momento).
            listado = disco._listado(carpeta, estricto=True)
        except OSError as error:
            logger.warning("no se pudo preparar %s: %s", carpeta, error)
            entrega.fallos.append(f"no se pudo leer la carpeta «{carpeta.name}»: {explicar_fallo(error)}")
            return entrega
        # Lo que dice ahora el disco de este PDF, con su turno tomado: no lo que
        # se vio al recorrer o al reclamarlo.
        actual = constancias.leer(ruta_de_la_constancia) if ruta_de_la_constancia.name in listado else None
        conocida = rehacer[1] if rehacer is not None else None
        if (
            actual is not None
            and actual.estado == EstadoDeEntrega.COMPLETA
            and run.retomar == Retomar.NO
            and (conocida is None or (actual.job_id, actual.fecha) != (conocida.job_id, conocida.fecha))
        ):
            # Lo entregó entero otro equipo mientras éste lo leía (lo dio por
            # caído un momento): entregarlo otra vez lo dejaría repetido.
            entrega.ya_estaba = actual
            return entrega
        try:
            movido = False
            if actual is not None or rehacer is not None:
                vigencia = rehacer[0] if rehacer is not None else Vigencia.INCOMPLETA
                # Lo que ya nombra la constancia completa de otro UPD de la carpeta
                # no se aparta nunca: un resto de una entrega cortada pudo quedar
                # con el mismo nombre que hoy es de otro.
                ajenos = self._nombrados_por_otros(carpeta, listado, ruta_de_la_constancia.name)
                movido = self._apartar_lo_anterior(
                    run, carpeta, actual or conocida, vigencia, prefijo=prefijo, listado=listado, proteger=ajenos
                )
                with run.cerrojo:
                    run.rehechos += 1
            movido = self._apartar_la_entrega_de_antes(run, origin, carpeta, listado=listado) or movido
            # Lo que dejó a medias una entrega cortada de este mismo UPD: va con su
            # UPD delante hasta que `_ordenar_la_caja` lo numera.
            movido = (
                self._apartar_lo_anterior(run, carpeta, None, Vigencia.SIN_CONSTANCIA, prefijo=prefijo, listado=listado)
                or movido
            )
            if movido:
                listado = disco._listado(carpeta, estricto=True)
        except OSError as error:
            entrega.fallos.append(f"no se pudo leer la carpeta «{carpeta.name}»: {explicar_fallo(error)}")
            return entrega
        nombres = self._nombres_en_el_nic(run, origin, preparada, carpeta, listado)
        # «Entregando» antes de copiar nada, con la lista de lo que se va a
        # copiar: si la corrida se corta a media copia, al rehacerla se aparta
        # exactamente eso, también lo que ya llevaba su nombre final.
        planeados = []
        for desde, nombre in nombres:
            try:
                planeados.append({"ruta": nombre, "bytes": desde.stat().st_size})
            except OSError:
                planeados.append({"ruta": nombre, "bytes": 0})
        self._escribir_constancia(
            ruta_de_la_constancia,
            Constancia(
                origen=relativa, tamano=huella[0], modificado_ns=huella[1], job_id=job.id, archivos=planeados
            ),
            entrega,
            carpeta_existe=True,
        )
        if entrega.fallos:
            # Sin su constancia «entregando», nada se copia: un corte dejaría
            # archivos que ninguna constancia nombra.
            return entrega
        with run.cerrojo:
            run.aportes[str(origin)] = ([], self._record(run, job, origin), 0)
        entrega.indice = preparada.indice
        renombres: dict[str, str] = {}
        entregas: list[Delivery] = []
        for desde, nombre in nombres:
            try:
                hasta, copiados = self._copiar_con_reintentos(run, origin, desde, carpeta, nombre)
            except OSError as error:
                logger.warning("could not deliver %s: %s", desde.name, error)
                entrega.fallos.append(f"«{desde.name}»: {explicar_fallo(error)}")
                # Nada a medias en la carpeta del NIC: lo que esta entrega alcanzó
                # a copiar se borra -- es suyo, y su constancia sigue «entregando»
                # --, y el PDF se rehace entero en la vuelta de reintento. Dejarlo
                # con su nombre final chocaba con el del siguiente UPD del NIC.
                for copiado in entrega.archivos:
                    with contextlib.suppress(OSError):
                        copiado.unlink(missing_ok=True)
                entrega.archivos = []
                entrega.copias.clear()
                entrega.tamanos.clear()
                entrega.citas.clear()
                return entrega
            entrega.archivos.append(hasta)
            entrega.copias.append((desde, hasta))
            entrega.tamanos[hasta] = copiados
            if desde in preparada.citas:
                entrega.citas[hasta] = preparada.citas[desde]
            if hasta.name != desde.name:
                renombres[desde.name] = hasta.name
            entregas.append(Delivery(file_name=hasta.name, source_document=relativa, destination=str(carpeta)))
        with run.cerrojo:
            for entregado in entregas:
                run.record(entregado)
        self._sumar_las_filas_hechas(run, job, origin, renombres)
        if all(archivo.parent == carpeta for archivo in entrega.archivos):
            entrega.listado = sorted(
                {*listado, *(archivo.name for archivo in entrega.archivos), ruta_de_la_constancia.name}
            )
        return entrega

    def _copiar_con_reintentos(
        self, run: FolderRun, origin: Path, desde: Path, carpeta: Path, nombre: str
    ) -> tuple[Path, int]:
        """``_copiar_directo``, esperando a que vuelva la red si se corta un momento."""
        from ...adapters.coordinacion_en_disco import es_de_la_red

        # El primer intento crea el archivo en exclusiva (si el nombre ya está
        # tomado, el siguiente libre). Los reintentos escriben encima del que
        # dejó a medias el intento anterior de esta misma entrega: con el
        # turno de la carpeta tomado, ese nombre es suyo. Pasar a un «(2)»
        # dejaba el PDF truncado con su nombre y un repetido al lado.
        propio: Path | None = None
        for espera in (*self.ESPERAS_DE_LA_COPIA, None):
            try:
                return disco._copiar_directo(desde, carpeta, nombre, self._al_entregar(run, origin), encima_de=propio)
            except OSError as error:
                if isinstance(error, FileExistsError) or espera is None or not es_de_la_red(error) or not run.active:
                    raise
                propio = Path(getattr(error, "filename", "") or carpeta / nombre)
                if propio.parent != carpeta:
                    propio = carpeta / nombre
                logger.warning("el destino no contesta al copiar %s (%s): se reintenta en %.0f s", nombre, error, espera)
                time.sleep(espera)
        raise OSError(errno.EIO, "la copia no salió", str(carpeta / nombre))

    @staticmethod
    def _nombrados_por_otros(carpeta: Path, listado: Mapping[str, os.DirEntry], propia: str) -> set[str]:
        """Los archivos que nombran las constancias completas de los otros UPD de la carpeta del NIC."""
        sello = f"{Path(constancias.NOMBRE).stem}-"
        nombrados: set[str] = set()
        for nombre in listado:
            if not nombre.startswith(sello) or not nombre.endswith(".json") or nombre == propia:
                continue
            otra, esta = constancias.leer_si_hay(carpeta / nombre)
            if otra is None and esta:
                # Está y no se dejó leer (la red un momento): sin saber qué es de
                # otro no se aparta nada. La entrega vuelve con su fallo y se rehace.
                raise OSError(errno.EIO, "no se pudo leer la constancia de otro UPD de la carpeta", str(carpeta / nombre))
            if otra is not None and otra.estado == EstadoDeEntrega.COMPLETA:
                nombrados.update(str(archivo.get("ruta") or "") for archivo in otra.archivos)
        return nombrados

    def _nombres_en_el_nic(
        self,
        run: FolderRun,
        origin: Path,
        preparada: _EntregaPreparada,
        carpeta: Path,
        listado: Mapping[str, os.DirEntry],
    ) -> list[tuple[Path, str]]:
        """Con qué nombre va cada PDF del UPD a la carpeta de su NIC.

        Con su UPD delante -- «UPD2998726_01_RECLAMO.pdf» -- hasta que
        ``_ordenar_la_caja`` numera la carpeta entera, que es lo de siempre
        cuando el NIC ya trae otros UPD. En una carpeta de NIC nueva (el 79 %
        de MAGANGUE trae un solo UPD) el orden sería el del propio UPD: va ya
        con su nombre final, calculado igual que lo haría el orden
        (``_numeracion_del_nic``), y no hay que renombrar nada después. Eran dos
        renombres por PDF, de casi un segundo cada uno en un destino de red lento.
        """
        prefijo = self._prefijo(run, origin)
        propios = []
        for archivo in preparada.archivos:
            nombre = archivo.name
            if nombre.startswith("_"):
                # La cuarentena va con el PDF del que salió.
                nombre = f"{origin.stem}{nombre}"
            elif prefijo:
                nombre = f"{prefijo}{nombre}"
            propios.append((archivo, nombre))
        constancia_propia = self._nombre_de_la_constancia(run, origin)
        sello_de_las_constancias = f"{Path(constancias.NOMBRE).stem}-"
        nueva = not any(
            (nombre.startswith(sello_de_las_constancias) and nombre != constancia_propia)
            or nombre.lower().endswith(".pdf")
            or nombre.startswith(PREFIJO_DE_PASO)
            for nombre in listado
        )
        finales = {nombre: nombre for _, nombre in propios}
        if nueva and propios:
            en_memoria = Constancia(
                origen=str(self._relative(run, origin)),
                tamano=0,
                modificado_ns=0,
                archivos=[{"ruta": nombre, "bytes": 0} for _, nombre in propios],
                indice=preparada.indice,
            )
            plan, _ = _numeracion_del_nic([en_memoria])
            finales = {str(archivo["ruta"]): nuevo.name for archivo, _, nuevo in plan}
        nombres = []
        tomados = set(listado)
        for desde, nombre in propios:
            final = finales.get(nombre, nombre)
            if final in tomados:
                # Un archivo que no es del bot ocupa el nombre: no se pisa.
                final = unique_path(carpeta, final).name
            tomados.add(final)
            nombres.append((desde, final))
        return nombres

    def _escribir_los_pendientes(self, run: FolderRun) -> None:
        """Escribe el FUID de las subcarpetas que apuntaron las entregas. Sin el cerrojo tomado."""
        with run.cerrojo:
            pendientes = sorted(run.fuid_pendientes)
            run.fuid_pendientes.clear()
        for carpeta in pendientes:
            self._escribir_inventario_de_actas(run, solo_carpeta=carpeta)
        run.fuid_escrito_en = time.monotonic()

    def _entregar(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int] = (0, 0)
    ) -> Entrega:
        """Lo de ``_deliver`` fuera del camino del NIC: con el cerrojo de la corrida o el de su espejo.

        Con el de la corrida tomado entero (la entrega plana, o H6 apagado) o
        con el de su carpeta espejo (H6): por eso la memoria va siempre con
        ``run.cerrojo``, breve -- reentrante: no cuesta nada si ya se tiene --,
        y nunca con E/S dentro.
        """
        with run.cerrojo:
            self._retirar_lo_que_sumo(run, origin)
        filas = (job.report or {}).get("inventario_actas") or []
        if filas:
            # El nombre del acta suelta, antes de anotar sus filas: si ya es el
            # de otro PDF de su carpeta, se entrega con el del cliente.
            filas = self._sin_pisar_otra_suelta(run, job, origin, filas)
            # La carpeta de cada fila es su ruta desde la raíz elegida: con
            # subcarpetas, «00C003284\UPD3859772» y no sólo «UPD3859772». Es lo
            # que agrupa el Excel de cada subcarpeta y lo que encadena sus folios.
            carpeta = self._carpeta_de(run, origin)
            suyas = [{**fila, "carpeta": carpeta} for fila in filas]
            for fila in suyas:
                self._con_los_folios_del_cliente(run, fila, origin)
            # Las actas son sus unidades: un libro cuenta tantas como trae. Las
            # historias académicas ya las contó su informe («groups»): sumarlas
            # aquí otra vez daba el doble de estudiantes en la pantalla.
            unidades = 0 if (job.report or {}).get("groups") else len(filas)
            with run.cerrojo:
                # A la corrida cuando su constancia quede cerrada (F6), no antes.
                self._apartar_hasta_cerrar(run, origin, suyas, carpeta)
                run.resolutions += unidades
                run.aportes[str(origin)] = (suyas, self._record(run, job, origin), unidades)
            entrega = self._entregar_actas(run, job, origin, huella)
            # El de su subcarpeta, cuando su constancia quede cerrada
            # (``_sumar_lo_cerrado``); el general, cada tanto (ver
            # `INVENTARIO_GENERAL_CADA`). Al terminar, todos.
            return entrega

        produced = self._settings.output_dir / job.id
        try:
            # Recursivo: los documentos de una caja se escriben en una carpeta
            # con el nombre de la caja, y con `glob` la entrega salía vacía sin
            # decir por qué -- ni un archivo copiado, ni un error que mirar.
            files = sorted(produced.rglob("*.pdf"))
        except OSError:
            files = []

        carpeta = self._output_dir(run, origin, job)
        ruta_de_la_constancia = carpeta / self._nombre_de_la_constancia(run, origin)
        prefijo = self._prefijo(run, origin)
        # En la carpeta compartida de una caja, la constancia lista lo que se
        # copió de este PDF y nada más: lo demás es de los otros UPD.
        entrega = Entrega(
            base=carpeta, constancia=ruta_de_la_constancia, archivos=[] if prefijo else None
        )
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            # Ya no se entrega en la raíz del destino: lo que se dejaba ahí no
            # lo encontraba nadie, ni la corrida siguiente.
            logger.warning("no se pudo crear %s: %s", carpeta, error)
            entrega.fallos.append(
                f"no se pudo crear la carpeta «{carpeta.name}»: {_explicar_la_entrega(error, carpeta)}"
            )
            return entrega

        with run.cerrojo:
            rehacer = run.a_rehacer.pop(str(origin), None)
        if rehacer is not None:
            anterior = None
            if prefijo:
                # La constancia del disco y no la de cuando se descubrió el PDF:
                # entretanto `_ordenar_la_caja` pudo renumerar sus PDF y
                # reescribirla. Con los nombres viejos no se apartaba nada, y lo
                # entregado quedaba sin constancia junto a lo nuevo con «(2)»
                # (la revisión, 2026-11-10). Bajo `run.cerrojo`, como el orden.
                anterior = constancias.leer(ruta_de_la_constancia) or rehacer[1]
            self._apartar_lo_anterior(run, carpeta, anterior, rehacer[0], prefijo=prefijo)
            with run.cerrojo:
                run.rehechos += 1
        if prefijo:
            self._apartar_la_entrega_de_antes(run, origin, carpeta)
            # Lo que dejó a medias una entrega cortada de este mismo UPD: va con
            # su UPD delante hasta que `_ordenar_la_caja` lo numera.
            self._apartar_lo_anterior(run, carpeta, None, Vigencia.SIN_CONSTANCIA, prefijo=prefijo)
        # «Entregando» antes de copiar nada: si la corrida se corta a media
        # copia, la próxima ve una entrega cortada y la rehace entera.
        self._escribir_constancia(
            ruta_de_la_constancia,
            Constancia(origen=str(self._relative(run, origin)), tamano=huella[0], modificado_ns=huella[1], job_id=job.id),
            entrega,
        )

        with run.cerrojo:
            run.aportes[str(origin)] = ([], self._record(run, job, origin), 0)
        indice = (job.report or {}).get("indice_electronico")
        if indice and prefijo:
            # La carpeta de un NIC lleva un solo Índice Electrónico para todos
            # sus UPD (lo dictó el operador el 2026-10-22): el de este PDF no se
            # copia; sus filas van en su constancia y `_ordenar_la_caja` escribe
            # el de la carpeta.
            from ...adapters.indice_electronico import leer_indice

            try:
                for hoja in sorted(produced.rglob(indice))[:1]:
                    entrega.indice = _indice_a_dict(leer_indice(hoja))
                    # Sus PDF, numerados en el orden de sus filas (2026-11-11):
                    # la carpeta los cruza con los de los otros UPD por fecha.
                    entrega.indice["por_fecha"] = bool((job.report or {}).get("numerado_por_fecha"))
            except Exception:  # noqa: BLE001 - sin sus filas, el índice de la carpeta sale sin ellas
                logger.warning("no se pudo leer el índice de %s", job.filename, exc_info=True)
        elif indice:
            # Una caja de correspondencia lleva su Índice Electrónico en lugar
            # de la planilla, y viaja tal cual junto a sus PDF: no declara a
            # dónde se entregó, así que no hay nada que reescribir. Se copia
            # aparte y no se anota como entrega, que cuenta documentos.
            try:
                for hoja in sorted(produced.rglob(indice))[:1]:
                    destino_del_indice = unique_path(
                        carpeta, self._nombre_del_indice(run, origin, hoja.name)
                    )
                    disco._copiar(hoja, destino_del_indice)
                    with run.cerrojo:
                        run.anotar_indice(self._clave_del_indice(run, origin, carpeta), destino_del_indice)
                    if entrega.archivos is not None:
                        entrega.archivos.append(destino_del_indice)
            except OSError as error:
                logger.warning("no se pudo entregar el índice de %s: %s", job.filename, error)
                entrega.fallos.append(f"el índice: {explicar_fallo(error)}")
        elif job.tipo_documento == "kingspan":
            # El inventario de Kingspan es el FUID oficial de la UPD y va en
            # lugar de la planilla, como el Índice Electrónico de una caja de
            # correspondencia. Sin esto la corrida sólo copiaba los PDF: el FUID
            # se quedaba en las salidas del servicio y en el destino aparecía
            # una planilla genérica en su lugar.
            from ..worker.kingspan import INVENTORY_SUFFIX as INVENTARIO_KINGSPAN

            for hoja in sorted(produced.rglob(f"*{INVENTARIO_KINGSPAN}")):
                try:
                    destino_del_fuid = unique_path(carpeta, hoja.name)
                    disco._copiar(hoja, destino_del_fuid)
                    if entrega.archivos is not None:
                        entrega.archivos.append(destino_del_fuid)
                except OSError as error:
                    logger.warning("no se pudo entregar el inventario de %s: %s", job.filename, error)
                    entrega.fallos.append(f"el inventario: {explicar_fallo(error)}")
        elif run.oficina and (job.report or {}).get("filas_del_fuid"):
            # Un PDF de la Universidad -- su corrida lleva la oficina de una
            # facultad -- cuyas filas van al FUID de su carpeta
            # (``_sumar_las_filas_hechas``): ninguna planilla suelta al lado. El
            # operador, 2026-11-11: «documentos de Universidad de Cartagena, un
            # único FUID». Dejaba un «INVENTARIO DE RESOLUCIONES … NO CUADRA» en
            # una carpeta con el nombre del PDF, junto a su fila del FUID.
            pass
        else:
            fallo = self._write_sheet(run, job, carpeta)
            if fallo:
                # Sin esto la constancia quedaba «completa» y la corrida
                # siguiente saltaba el PDF: la planilla no se corregía nunca.
                entrega.fallos.append(f"la planilla: {fallo}")
            # Y la que quedó junto al trabajo, ahora que se sabe dónde acabaron
            # los PDF: es la que baja el botón de la pantalla.
            self._corregir_planilla_del_trabajo(run, job, carpeta)

        renombres: dict[str, str] = {}
        for source_file in files:
            name = source_file.name
            if name.startswith("_"):
                # Quarantine ships under the document it came from, or every
                # source in the folder would deliver a file called the same.
                name = f"{origin.stem}{name}"
            elif prefijo:
                # En la carpeta de la caja, con su UPD delante.
                name = f"{prefijo}{name}"
            target = None
            try:
                target = unique_path(carpeta, name)
                disco._copiar(source_file, target, self._al_entregar(run, origin))
                entrega.copias.append((source_file, target))
                if entrega.archivos is not None:
                    entrega.archivos.append(target)
            except OSError as error:
                logger.warning("could not deliver %s: %s", source_file.name, error)
                entrega.fallos.append(
                    f"«{source_file.name}»: {_explicar_la_entrega(error, target or carpeta / name)}"
                )
                # Se puede reintentar tal cual, salvo que el FUID del libro ya
                # se escribió sin conocer el nombre que le tocó.
                if target is not None and (
                    target.name == source_file.name or not (job.report or {}).get("fuid")
                ):
                    entrega.pendientes.append((source_file, target, False))
                continue
            if target.name != source_file.name:
                renombres[source_file.name] = target.name
            with run.cerrojo:
                run.record(
                    Delivery(
                        file_name=target.name,
                        source_document=str(self._relative(run, origin)),
                        destination=str(carpeta),
                    )
                )

        fallo = self._entregar_fuid(run, job, origin, carpeta, renombres)
        if fallo:
            entrega.fallos.append(f"el FUID: {fallo}")
        self._sumar_las_filas_hechas(run, job, origin, renombres)
        return entrega

    def _sumar_las_filas_hechas(
        self, run: FolderRun, job: Job, origin: Path, renombres: dict[str, str]
    ) -> None:
        """Las filas del FUID que escribió la habilidad del PDF, al FUID de su carpeta y al general.

        Las de un legajo de resoluciones, un legajo de matrículas o un archivo
        inventariado entero: cada una ya trae su asunto, su número y sus
        fechas, y aquí se les pone la caja y la UPD de su ruta. Así una carpeta
        que trae resoluciones y actas -- «18-RESOLUCIONES INTERNAS Y ACTAS
        3303» -- deja un solo FUID con todas (2026-10-29).

        Los libros de diplomas no: su FUID va junto al libro y el general lo
        lee del destino, que es lo que deja retomar un libro a medias.
        """
        from ...adapters.fuid_de_la_entrega import FILA_HECHA
        from ..indices import habilidad_del_proceso

        informe = job.report or {}
        hechas = informe.get("filas_del_fuid") or []
        if not hechas or habilidad_del_proceso(job) == "Libro de diplomas":
            return
        # Su FUID va con sus PDF: éstos se entregan en ``_output_dir``, sin la
        # carpeta elegida delante, y agruparlos por el espejo de las actas los
        # dejaba en un árbol aparte que sólo tenía el FUID (2026-10-30).
        try:
            carpeta = str(self._output_dir(run, origin, job).parent.relative_to(run.destination))
        except ValueError:
            carpeta = ""
        if carpeta in ("", "."):
            # Un PDF suelto en la carpeta elegida: su FUID va en el espejo de
            # ella, junto al general, y no en la raíz del destino con su nombre.
            carpeta = self._carpeta_de(run, origin)
        # La misma clave que las actas de esa carpeta: un solo FUID con las dos.
        carpeta = self._carpeta_canonica(run, carpeta)
        # Por lo que hizo el trabajo y no sólo por lo que se pidió: «Solo el
        # inventario» de un PDF sin registros acaba inventariándolo entero.
        entero = job.task == "inventory_file" or informe.get("task") == "inventory_file"
        suyas = []
        for hecha in hechas:
            notas = str(hecha.get("notas") or "")
            # El archivo con el nombre con que quedó en el destino, si se
            # entregó con otro porque el suyo ya estaba.
            for antes, despues in renombres.items():
                notas = notas.replace(f"Archivo: {antes}", f"Archivo: {despues}")
            suyas.append(
                self._con_los_folios_del_cliente(
                    run,
                    {
                        "tipo": FILA_HECHA,
                        "fuid": {**hecha, "notas": notas},
                        "carpeta": carpeta,
                        "archivo": origin.name,
                        "pagina_inicial": hecha.get("pagina_inicial"),
                        "entero": entero,
                    },
                    origin,
                )
            )
        with run.cerrojo:
            # A la corrida cuando su constancia quede cerrada (F6), no antes.
            self._apartar_hasta_cerrar(run, origin, suyas, carpeta)
            filas, unidades, resoluciones = run.aportes.get(str(origin), ([], [], 0))
            run.aportes[str(origin)] = (list(filas) + suyas, unidades, resoluciones)

    def _entregar_fuid(
        self, run: FolderRun, job: Job, origin: Path, carpeta: Path, renombres: dict[str, str]
    ) -> str | None:
        """El FUID de un libro de diplomas, junto a sus PDF.

        Es el inventario de su habilidad, y va en la carpeta del libro (ver
        «Dos inventarios generales»). Si el libro se retomó a medias, se suma
        a las filas que ya estaban: lo entregado es **un** FUID por libro.

        Devuelve por qué no se pudo entregar, o ``None``.
        """
        from ..indices import habilidad_del_proceso
        from ..retomar import entregar_fuid

        informe = job.report or {}
        if habilidad_del_proceso(job) != "Libro de diplomas":
            return None
        # Para el FUID general: ésta es una carpeta con un libro de diplomas.
        with run.cerrojo:
            run.carpetas_con_fuid[self._relativa_al_destino(run, carpeta)] = carpeta
        if not informe.get("fuid"):
            return None
        try:
            ruta = next(
                iter(sorted((self._settings.output_dir / job.id).rglob(informe["fuid"]))), None
            )
        except OSError:
            ruta = None
        if ruta is None:
            return None
        control = run.controles.get(str(self._relative(run, origin)))
        paginas_nuevas = {
            Path(str(item["file_name"])).name: int(item["first_page"])
            for item in (informe.get("inventory") or {}).get("items") or []
            if item.get("file_name") and item.get("first_page")
        }
        try:
            _reintentar_si_esta_en_uso(
                lambda: entregar_fuid(
                    ruta,
                    carpeta,
                    previo=control.antes if control else None,
                    paginas_nuevas=paginas_nuevas,
                    renombres=renombres,
                )
            )
        except Exception as error:  # noqa: BLE001 - los PDF ya están entregados
            logger.warning("no se pudo entregar el FUID de %s", job.filename, exc_info=True)
            return explicar_fallo(error)
        return None

    def _write_sheet(
        self,
        run: FolderRun,
        job: Job,
        carpeta: Path | None = None,
        *,
        en: Path | None = None,
    ) -> str | None:
        """Write this document's delivery note, saying where it was delivered.

        Written here rather than copied from the output directory, because the
        copy made at processing time cannot know where the PDFs were going -- it
        would arrive in the destination saying the document was never delivered
        to a folder, next to the folder it was delivered to.

        ``en`` separa dónde se escribe de qué destino se declara, y hace falta
        por el mismo motivo: la carpeta definitiva lleva el NIC del expediente,
        que no se conoce hasta haber leído el documento. Así la planilla que
        queda junto al trabajo -- la que baja el botón de la pantalla -- se
        puede reescribir después con la carpeta en la que los PDF acabaron de
        verdad, en vez de con la que se supuso antes de empezar.
        """
        if not job.report:
            return None
        try:
            from ...adapters.excel_inventory import ExcelInventory
        except ImportError:
            return None
        try:
            destino = carpeta or run.destination
            # Abierta en Excel unos segundos -- alguien mirando la anterior --
            # se espera como un PDF abierto antes de darla por fallida.
            _reintentar_si_esta_en_uso(
                lambda: ExcelInventory().write(
                    job.report,
                    en or destino,
                    delivered_to=al_operador(destino),
                    operator=run.operator,
                    processed_at=job.finished_at,
                )
            )
        except Exception as error:  # noqa: BLE001 - the PDFs are already delivered
            logger.warning("could not write the sheet for %s", job.filename, exc_info=True)
            return explicar_fallo(error)
        return None

    def _corregir_planilla_del_trabajo(self, run: FolderRun, job: Job, carpeta: Path) -> None:
        """Reescribe la planilla que quedó junto al trabajo, con el destino real.

        El worker la escribió al terminar, y en ese momento el destino que
        conocía era el que se calculó al crear el trabajo: con el nombre del PDF
        de origen, porque el NIC del expediente todavía no se había leído. La
        entrega sí lo sabe, y es la que puede dejarla diciendo la verdad.

        Se sobrescribe la que hay, en su sitio, para que no queden dos planillas
        del mismo documento discrepando sobre dónde está.
        """
        try:
            from ...adapters.excel_inventory import SUFFIX
        except ImportError:
            return
        produced = self._settings.output_dir / job.id
        try:
            hojas = sorted(produced.rglob(f"*{SUFFIX}"))
        except OSError:
            return
        if hojas:
            self._write_sheet(run, job, carpeta, en=hojas[0].parent)

    @staticmethod
    def _record(run: FolderRun, job: Job, origin: Path) -> list[dict]:
        """Add this document's resolutions to the run's manifest; returns what it added.

        Salvo las cajas de correspondencia: su inventario general es el Índice
        Electrónico del cliente, y la planilla genérica de entrega repetía lo
        mismo en otro formato (lo pidió el operador: sólo la plantilla).
        """
        if (job.report or {}).get("indice_electronico"):
            return []
        inventory = ((job.report or {}).get("inventory")) or {}
        suyos = [{**item, "source_document": origin.name} for item in inventory.get("items") or []]
        run.manifest.extend(suyos)
        return suyos

    def _write_manifest(self, run: FolderRun, *, solo_si_cambio: bool = False) -> None:
        """Leave one spreadsheet in the destination covering the whole delivery.

        Somebody receiving six hundred PDFs needs one page saying what arrived
        and where each file came from. The per-document sheets answer that
        document by document; this answers it for the delivery.
        """
        if not run.manifest:
            return
        if solo_si_cambio and len(run.manifest) == run.manifiesto_escrito:
            return
        try:
            from ...adapters.excel_inventory import ExcelRunInventory
        except ImportError:
            return
        try:
            ExcelRunInventory().write(
                run.manifest,
                run.destination,
                source=al_operador(run.source),
                operator=run.operator,
                started_at=run.started_at,
                finished_at=run.finished_at or _now(),
            )
            run.manifiesto_escrito = len(run.manifest)
        except Exception:  # noqa: BLE001 - the delivery already happened
            logger.warning("could not write the run inventory", exc_info=True)
