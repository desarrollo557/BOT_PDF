from __future__ import annotations

import asyncio
import contextlib
import logging
import os as os
import shutil as shutil
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from uuid import uuid4

from ..adapters import red_smb
from ..adapters.coordinacion_en_disco import CerrojoOcupado, ReclamoPerdido
from ..adapters.excel_inventory import (
    NOMBRE_DEL_INVENTARIO_DE_PROCESOS,
)
from ..adapters.libro_de_garantias import LibroDeGarantiasJsonl

# ``OrdenNoPermitida`` es la de ``application.coordinacion``, la misma que lanza la
# coordinación al escribir la orden: con una copia aquí, la de un equipo que se
# acababa de retirar salía como un 500 y no como el 409 que es (2026-11-26).
from ..application.coordinacion import OrdenNoPermitida as OrdenNoPermitida
from ..application.motor_de_garantia import MotorDeGarantia
from ..domain.garantia import (
    Estado,
    Etapa,
    Hallazgo,
    Severidad,
    auditar_el_proceso,
)
from ..domain.ritmo import AvanceDeLaDescarga
from . import constancia as constancias
from .constancia import Vigencia
from .corrida import archivos as disco
from .corrida import modelo
from .corrida.actas import EntregaDeActas
from .corrida.archivos import (
    BLOQUE_DE_COPIA as BLOQUE_DE_COPIA,
)
from .corrida.archivos import (
    ESPERAS_SI_ESTA_EN_USO as ESPERAS_SI_ESTA_EN_USO,
)
from .corrida.archivos import (
    LARGO_DE_CARPETA_EN_WINDOWS as LARGO_DE_CARPETA_EN_WINDOWS,
)
from .corrida.archivos import (
    LARGO_DE_RUTA_EN_WINDOWS as LARGO_DE_RUTA_EN_WINDOWS,
)
from .corrida.archivos import (
    SEGUNDOS_DE_CALMA as SEGUNDOS_DE_CALMA,
)
from .corrida.archivos import (
    TOPE_DE_LA_COPIA as TOPE_DE_LA_COPIA,
)
from .corrida.archivos import (
    _copiar as _copiar,
)
from .corrida.archivos import (
    _copiar_directo as _copiar_directo,
)
from .corrida.archivos import (
    _copiar_vigilado as _copiar_vigilado,
)
from .corrida.archivos import (
    _en_uso as _en_uso,
)
from .corrida.archivos import (
    _en_uso_al_escribir as _en_uso_al_escribir,
)
from .corrida.archivos import (
    _esperar_a_que_se_libere as _esperar_a_que_se_libere,
)
from .corrida.archivos import (
    _esperar_a_que_termine_de_copiarse as _esperar_a_que_termine_de_copiarse,
)
from .corrida.archivos import (
    _explicar_la_entrega as _explicar_la_entrega,
)
from .corrida.archivos import (
    _listado as _listado,
)
from .corrida.archivos import (
    _mover as _mover,
)
from .corrida.archivos import (
    _parcial_de as _parcial_de,
)
from .corrida.archivos import (
    _por_lo_largo as _por_lo_largo,
)
from .corrida.archivos import (
    _reintentar_si_esta_en_uso as _reintentar_si_esta_en_uso,
)
from .corrida.archivos import (
    _relativa_a as _relativa_a,
)
from .corrida.archivos import (
    _tamano_o_nada as _tamano_o_nada,
)
from .corrida.archivos import (
    unique_path as unique_path,
)
from .corrida.carpetas_de_la_corrida import _QUOTES as _QUOTES
from .corrida.carpetas_de_la_corrida import EXCELS_DE_LA_RED as EXCELS_DE_LA_RED
from .corrida.carpetas_de_la_corrida import SUFIJO_DE_LA_CORRIDA as SUFIJO_DE_LA_CORRIDA
from .corrida.carpetas_de_la_corrida import _leer_del_cliente as _leer_del_cliente
from .corrida.carpetas_de_la_corrida import _nombre_plano as _nombre_plano
from .corrida.carpetas_de_la_corrida import _padre_de as _padre_de
from .corrida.carpetas_de_la_corrida import clean_path as clean_path
from .corrida.carpetas_de_la_corrida import destino_de_la_corrida as destino_de_la_corrida
from .corrida.carpetas_de_la_corrida import es_entrega_anterior as es_entrega_anterior
from .corrida.carpetas_de_la_corrida import (
    oficina_de_la_carpeta_de_origen as oficina_de_la_carpeta_de_origen,
)
from .corrida.carpetas_de_la_corrida import (
    por_upd_de_la_carpeta_de_origen as por_upd_de_la_carpeta_de_origen,
)
from .corrida.carpetas_de_la_corrida import validate_folders as validate_folders
from .corrida.constancia_de_la_corrida import ConstanciaDeLaCorrida
from .corrida.coordinacion import CoordinacionDeLaCorrida
from .corrida.correcciones import CorreccionesDeLaCorrida
from .corrida.entrega import EntregaDeLaCorrida
from .corrida.generales import GeneralesDeLaCorrida
from .corrida.listados import _FIN_DEL_LISTADO as _FIN_DEL_LISTADO
from .corrida.listados import _NADA_TODAVIA as _NADA_TODAVIA
from .corrida.listados import DestinoListado as DestinoListado
from .corrida.listados import _EsperaSinAvance as _EsperaSinAvance
from .corrida.listados import _FalloDelListado as _FalloDelListado
from .corrida.listados import _ListadoEnSuHilo as _ListadoEnSuHilo
from .corrida.listados import _lo_que_cambia as _lo_que_cambia
from .corrida.listados import _primer_nivel as _primer_nivel
from .corrida.listados import en_orden_de_ruta as en_orden_de_ruta
from .corrida.modelo import _CAMPOS_DEL_CONSUMO as _CAMPOS_DEL_CONSUMO
from .corrida.modelo import _INDICE_POR_UPD as _INDICE_POR_UPD
from .corrida.modelo import _NUMERO_DEL_ARCHIVO as _NUMERO_DEL_ARCHIVO
from .corrida.modelo import _SIN_MIRAR as _SIN_MIRAR
from .corrida.modelo import AVISOS_EN_PANTALLA as AVISOS_EN_PANTALLA
from .corrida.modelo import CONSUMED_DIR as CONSUMED_DIR
from .corrida.modelo import DECISION_NUEVO as DECISION_NUEVO
from .corrida.modelo import DECISION_OTRA_VEZ as DECISION_OTRA_VEZ
from .corrida.modelo import DECISION_SE_COMPARA as DECISION_SE_COMPARA
from .corrida.modelo import DECISION_SE_REHACE as DECISION_SE_REHACE
from .corrida.modelo import DECISION_YA_ENTREGADO as DECISION_YA_ENTREGADO
from .corrida.modelo import DELIVERY_WINDOW as DELIVERY_WINDOW
from .corrida.modelo import ESPERA_DEL_TURNO_A_MITAD as ESPERA_DEL_TURNO_A_MITAD
from .corrida.modelo import ESPERA_TRAS_TROPIEZO as ESPERA_TRAS_TROPIEZO
from .corrida.modelo import EXTENSIONES_DEL_BOT as EXTENSIONES_DEL_BOT
from .corrida.modelo import FUID_DE_CARPETA_CADA as FUID_DE_CARPETA_CADA
from .corrida.modelo import GENERALES_VECES_LO_QUE_DURAN as GENERALES_VECES_LO_QUE_DURAN
from .corrida.modelo import INDICES_REVISADOS_CADA as INDICES_REVISADOS_CADA
from .corrida.modelo import INVENTARIO_GENERAL_CADA as INVENTARIO_GENERAL_CADA
from .corrida.modelo import (
    INVENTARIO_GENERAL_CADA_COMPARTIDA as INVENTARIO_GENERAL_CADA_COMPARTIDA,
)
from .corrida.modelo import JOB_IDS_EN_PANTALLA as JOB_IDS_EN_PANTALLA
from .corrida.modelo import MOTIVO_SIN_CARPETA as MOTIVO_SIN_CARPETA
from .corrida.modelo import PREFIJO_DE_PASO as PREFIJO_DE_PASO
from .corrida.modelo import QUEUE_PREVIEW as QUEUE_PREVIEW
from .corrida.modelo import REEMPLAZADOS_DIR as REEMPLAZADOS_DIR
from .corrida.modelo import TROPIEZOS_DE_LA_CORRIDA as TROPIEZOS_DE_LA_CORRIDA
from .corrida.modelo import WATCH_INTERVAL as WATCH_INTERVAL
from .corrida.modelo import Delivery as Delivery
from .corrida.modelo import Entrega as Entrega
from .corrida.modelo import EntregaIncompleta as EntregaIncompleta
from .corrida.modelo import EquipoNoEncontrado as EquipoNoEncontrado
from .corrida.modelo import FolderError as FolderError
from .corrida.modelo import FolderRun as FolderRun
from .corrida.modelo import GarantiaFrena as GarantiaFrena
from .corrida.modelo import RunState as RunState
from .corrida.modelo import SinRespuestaDeLaRed as SinRespuestaDeLaRed
from .corrida.modelo import SoltadoSinLeer as SoltadoSinLeer
from .corrida.modelo import SourceDisposition as SourceDisposition
from .corrida.modelo import _acumular as _acumular
from .corrida.modelo import _EntregaPreparada as _EntregaPreparada
from .corrida.modelo import _filas_de_la_constancia as _filas_de_la_constancia
from .corrida.modelo import _huella_de_la_constancia as _huella_de_la_constancia
from .corrida.modelo import _indice_a_dict as _indice_a_dict
from .corrida.modelo import _now as _now
from .corrida.modelo import _numeracion_del_nic as _numeracion_del_nic
from .corrida.modelo import _orden_del_archivo as _orden_del_archivo
from .corrida.modelo import _prefijo_de_la_constancia as _prefijo_de_la_constancia
from .corrida.modelo import _sin_el_prefijo as _sin_el_prefijo
from .corrida.modelo import _sumar_consumo as _sumar_consumo
from .corrida.orden_del_nic import OrdenDelNic
from .corrida.recorrido import RecorridoDelOrigen
from .corrida.rutas import RutasDeLaCorrida
from .corrida.toma import TomaDelPdf
from .corrida.verificacion import VerificacionDeLoEntregado
from .errores import explicar_fallo
from .jobs import IN_FLIGHT, Job, JobRegistry, JobState
from .planificador import Planificador
from .reintentos import merece_otra_vuelta
from .retomar import ControlDeUnLibro, Retomar
from .rutas_del_equipo import al_operador, al_servicio
from .settings import Settings

logger = logging.getLogger(__name__)


class FolderRunner(RutasDeLaCorrida, CoordinacionDeLaCorrida, RecorridoDelOrigen, VerificacionDeLoEntregado, TomaDelPdf, EntregaDeActas, GeneralesDeLaCorrida, EntregaDeLaCorrida, ConstanciaDeLaCorrida, CorreccionesDeLaCorrida, OrdenDelNic):
    """Drains a local folder, several documents at a time.

    Iba de uno en uno, y una carpeta de 103 PDF tardó 41 minutos con diez de
    los once procesos del pool sin nada que hacer y la red esperando a la IA
    con la CPU ociosa. Ahora cada carpeta pone tantos trabajadores como
    ranuras tiene el planificador, y todos sacan de la misma cola en el orden
    de la carpeta. Las ranuras son del servicio y no de la carpeta: dos
    carpetas en marcha se las reparten por orden de llegada, en vez de doblar
    la carga de la máquina.

    Lo que tiene que ir en fila sigue en fila: los Excel se escriben de uno en
    uno, y la entrega a una misma carpeta también. En la caja de
    correspondencia, las entregas a carpetas de NIC distintas van a la vez
    (hasta ``entregas_a_la_vez``); ver el orden de los cerrojos en
    ``FolderRun.cerrojo``.
    """

    def __init__(
        self,
        registry: JobRegistry,
        settings: Settings,
        run_job: Callable[[Job], Awaitable[None]],
        *,
        watch_interval: float = WATCH_INTERVAL,
        planificador: Planificador | None = None,
    ) -> None:
        self._registry = registry
        self._settings = settings
        self._run_job = run_job
        self._watch_interval = watch_interval
        self._planificador = planificador or Planificador(
            documentos_de_carpeta=settings.folder_documents,
            hilos_por_documento=settings.page_workers,
            procesos=settings.document_workers,
        )
        self._runs: dict[str, FolderRun] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        #: Cuántas entregas planas escriben a la vez en el destino, entre todas
        #: las carpetas de este equipo: varias, para no hacer fila detrás de un
        #: servidor lento, y no todas, para no ahogarlo (``entregas_a_la_vez``).
        #: Se pide después del turno de la carpeta (ver ``FolderRun.cerrojo``).
        self._entregas = threading.BoundedSemaphore(max(1, int(getattr(settings, "entregas_a_la_vez", 4) or 4)))
        #: Los hilos del recorrido, aparte del pool común: con una carpeta de
        #: red ese pool se llena de descargas, y el recorrido esperaba detrás
        #: de ellas sin descubrir nada nuevo (2026-10-28).
        self._hilos_del_recorrido = ThreadPoolExecutor(max_workers=4, thread_name_prefix="recorrido")
        #: El bucle de la aplicación, para publicar desde los hilos de entrega.
        self._loop: asyncio.AbstractEventLoop | None = None
        #: Las tareas que miden la red de cada corrida: con su referencia aquí,
        #: el recolector no se las lleva a medio medir.
        self._medidores: set[asyncio.Task] = set()
        #: Las que esperan a que se vacíe una corrida con la orden de «Parar con
        #: calma» (``_parar_al_vaciarse``), por lo mismo.
        self._paradas: set[asyncio.Task] = set()
        #: El disco libre para tomar PDF por delante, mirado cada tanto (H1).
        self._disco_libre: tuple[float, bool] | None = None

    # -- lifecycle ------------------------------------------------------------

    def start(
        self,
        source: str,
        destination: str,
        *,
        disposition: SourceDisposition = SourceDisposition.LEAVE,
        watch: bool = False,
        operator: str | None = None,
        task: str = "split",
        oracle: str = "auto",
        lectura: str = "local",
        corte: str = "pagina",
        tipo: str = "auto",
        agrupar: str = "documento",
        territorial: str | None = None,
        tipo_documento: str | None = None,
        retomar: str = "no",
        paralelo: int | None = None,
        acta: str | None = None,
        oficina: str | None = None,
    ) -> FolderRun:
        try:
            modo = Retomar.parse(retomar)
        except ValueError as error:
            raise FolderError(str(error)) from None
        if modo in (Retomar.FALTANTES, Retomar.REVISAR) and tipo != "diploma":
            # Saber qué llegó al destino exige reconocer cada página entregada
            # en el PDF de origen, y eso sólo está medido para los libros de
            # diplomas: un archivo por cara, copiada tal cual.
            raise FolderError("Retomar una entrega sólo está disponible para libros de diplomas")
        if modo in (Retomar.FALTANTES, Retomar.REVISAR) and watch:
            raise FolderError("Una carpeta que se retoma no se puede vigilar a la vez")
        if red_smb.es_de_red(al_servicio(clean_path(source))) and disposition is not SourceDisposition.LEAVE:
            # El original de una carpeta de red no se toca: es el repositorio.
            raise FolderError(
                "En una carpeta de red el original se deja como está: elija «Dejarlo»"
            )
        origin, target = validate_folders(
            source,
            destination,
            internas=(self._settings.upload_dir, self._settings.output_dir),
        )

        for existing in self._runs.values():
            if existing.active and existing.source == origin:
                raise FolderError(f"Esa carpeta ya se está procesando: {origin}")

        run = FolderRun(
            id=uuid4().hex,
            source=origin,
            destination=target,
            disposition=disposition,
            watch=watch,
            operator=operator,
            task=task,
            oracle=oracle,
            lectura=lectura,
            corte=corte,
            agrupar=agrupar,
            territorial=territorial,
            acta=acta,
            oficina=oficina,
            oficina_mirada=bool(oficina),
            oficina_del_operador=bool(oficina),
            tipo=tipo,
            tipo_documento=tipo_documento,
            retomar=str(modo),
            paralelo=paralelo,
            en_su_carpeta=es_entrega_anterior(source, destination),
            minutos_sin_avance=float(getattr(self._settings, "minutos_sin_avance", 0) or 0),
            paralelo_maximo=self._paralelo_maximo(),
        )
        # El libro de la garantía, en el directorio de datos local: nunca en la red.
        run.garantia = MotorDeGarantia(
            LibroDeGarantiasJsonl(Path(self._settings.output_dir).parent / "garantias" / f"{run.id}.jsonl")
        )
        if paralelo:
            # Si pide más que las ranuras del servicio, se abren más: si no,
            # la cifra elegida se quedaría en papel.
            self._planificador.ampliar(paralelo)
        self._runs[run.id] = run
        self._loop = asyncio.get_running_loop()
        self._tasks[run.id] = asyncio.create_task(self._drain(run))
        self._publish(run)
        return run

    def stop(self, run_id: str) -> FolderRun | None:
        run = self._runs.get(run_id)
        if run is None or not run.active:
            return None
        task = self._tasks.get(run_id)
        if task is not None:
            task.cancel()
        # Detener es detener ya: cancelar la tarea le llega al documento en
        # curso, que recibe la orden de cancelar y la atiende en décimas (ver
        # `_run`). Antes se lo dejaba terminar, y en un libro de doscientas
        # páginas eso eran minutos leyendo -- y pagando -- para nadie. Lo ya
        # inventariado de la carpeta se escribe igual al salir.
        run.state = RunState.STOPPED
        run.finished_at = _now()
        run.en_curso.clear()
        # La planilla de la entrega y los inventarios los escribe la propia
        # corrida al recibir la cancelación, en un hilo (ver `_drain`). Aquí
        # escribían en el hilo que atiende la pantalla: con una carpeta grande,
        # «Detener» tardaba en contestar y todo parecía colgado.
        self._publish(run)
        return run

    def get(self, run_id: str) -> FolderRun | None:
        return self._runs.get(run_id)

    def forget(self, run_id: str) -> FolderRun | None:
        """Quitar de la pantalla una corrida que ya terminó.

        Una corrida en marcha no se olvida: pararla y quitarla son dos
        decisiones distintas, y confundirlas dejaría un trabajo corriendo sin
        nadie que informara de él. Devuelve ``None`` si no existe o si sigue
        activa, y quien llama distingue los dos casos por :meth:`get`.

        Esto vacía una pantalla, no deshace un trabajo: los PDF entregados
        siguen en la carpeta de destino y el archivo conserva sus filas.
        """
        run = self._runs.get(run_id)
        if run is None or run.active:
            return None
        self._tasks.pop(run_id, None)
        return self._runs.pop(run_id, None)

    def forget_finished(self) -> list[FolderRun]:
        """Quitar todas las que ya terminaron, dejando las que siguen vivas."""
        terminadas = [run for run in self._runs.values() if not run.active]
        for run in terminadas:
            self._tasks.pop(run.id, None)
            del self._runs[run.id]
        return terminadas

    def list(self) -> list[FolderRun]:
        return sorted(self._runs.values(), key=lambda run: run.started_at, reverse=True)

    @property
    def busy(self) -> bool:
        return any(run.active for run in self._runs.values())

    # -- the loop -------------------------------------------------------------

    async def _drain(self, run: FolderRun) -> None:
        try:
            await self._drenar(run)
        finally:
            if not run.active and run.coordinacion is not None:
                # Se retira de la corrida compartida: los demás dejan de esperarlo.
                await asyncio.shield(asyncio.to_thread(self._retirarse, run))

    async def _drenar(self, run: FolderRun) -> None:
        try:
            if run.coordinacion is None and run.state is not RunState.FAILED:
                try:
                    await self._unirse_con_tope(run)
                except FolderError as error:
                    # No se reintenta: con otras opciones u otra versión, otra
                    # vuelta daría lo mismo. Se dice por qué y se para.
                    run.state = RunState.FAILED
                    run.error = str(error)
                    run.finished_at = _now()
                    self._publish(run)
                    return
            if not run.folios_mirados:
                # Los folios del inventario del cliente, para las filas de los
                # PDF inventariados enteros (opción B, 2026-10-30), y la caja de
                # cada UPD, para la fila cuya ruta no la dice.
                run.folios_del_cliente, run.cajas_del_cliente = await self._dato_del_origen(
                    run,
                    partial(por_upd_de_la_carpeta_de_origen, str(run.source)),
                    "los folios y la caja del inventario del cliente",
                    ({}, {}),
                )
                run.folios_mirados = True
            if not run.oficina_mirada:
                # Antes del primer PDF: cada trabajo la lleva a la cabecera de
                # su FUID. Puede ir por la red, así que en un hilo.
                run.oficina = await self._dato_del_origen(
                    run, partial(oficina_de_la_carpeta_de_origen, str(run.source)), "la oficina productora", None
                )
                run.oficina_mirada = True
                self._publish(run)
            if not run.midiendo:
                # Red o local y la velocidad real de cada lado (2026-11-05), en
                # paralelo: medir no retrasa el primer PDF.
                run.midiendo = True
                medidor = asyncio.create_task(self._medir_la_red(run))
                self._medidores.add(medidor)
                medidor.add_done_callback(self._medidores.discard)
            while True:
                # En paralelo y por lotes: el recorrido llena la cola lote a
                # lote mientras los trabajadores la vacían.
                hubo = await self._procesar_por_lotes(run)
                if run.coordinacion is not None:
                    # Lo que otros equipos tenían en curso: se espera a que lo
                    # entreguen (y se cuenta), o se toma si su equipo cayó.
                    hubo = await self._esperar_a_los_otros_equipos(run) or hubo
                # Una pasada entera sin tropezar: los tropiezos cuentan seguidos,
                # no en toda la vida de la corrida. En una vigilancia de días,
                # tres sueltos la dejaban en FAILED (2026-10-27).
                run.tropiezos = 0
                if hubo:
                    await self._otra_vuelta(run)
                elif run.watch and run.active:
                    # A watching run never "finishes", so the sheet is refreshed
                    # each time the folder empties: otherwise the destination
                    # would hold PDFs with no inventory until somebody stopped it.
                    # Sólo si cambió: una carpeta vigilada sin novedades pasa
                    # por aquí cada cinco segundos.
                    await asyncio.to_thread(self._write_manifest, run, solo_si_cambio=True)
                    await asyncio.to_thread(self._escribir_inventario_de_actas, run)
                    run.state = RunState.WATCHING
                    run.queue = []
                    run.en_curso.clear()
                    self._publish(run)
                    await asyncio.sleep(self._watch_interval)
                    continue
                else:
                    break

                if not run.watch or run.state is RunState.FAILED:
                    break

            # La auditoría de cierre (2026-11-05): el origen contra el destino y
            # una muestra de 100 PDF entregados revisada otra vez. Antes de los
            # Excel generales, que la llevan en el análisis de la entrega. Una
            # carpeta vigilada no termina: no se audita.
            # Con varios equipos, cierra uno solo -- la auditoría y los Excel
            # generales finales --, y cuando los demás ya terminaron: así lo
            # tiene todo contado (lo suyo y lo de ellos) y nadie lo pisa después.
            # Desde el 2026-11-27 es el principal (``_esperar_el_cierre``).
            cierra = True
            if run.coordinacion is not None and run.active:
                cierra = await self._esperar_el_cierre(run)
            if cierra and not run.watch and run.state is not RunState.FAILED and run.active:
                # Los FUID de cada subcarpeta, al día antes de auditar: la
                # auditoría compara cada PDF con su fila del FUID entregado
                # (2026-11-06). Sólo escribe los que cambiaron.
                await asyncio.to_thread(self._escribir_inventario_de_actas, run)
                await self._auditar_al_cerrar(run)
                # Ningún archivo ni carpeta repetidos en el destino (el
                # operador, 2026-11-25): se comprueba en el disco, con todo
                # lo entregado por todos los equipos.
                await asyncio.to_thread(self._buscar_repetidos, run)
            # El Excel antes de dar la carpeta por terminada: la pantalla enseña
            # el botón de descarga en cuanto la ve terminada, y un botón que
            # aparece antes que el archivo es un botón que falla.
            await asyncio.to_thread(self._escribir_inventario_de_actas, run)
            if cierra:
                await self._cerrar_generales(run)
            else:
                await self._dejar_los_generales_al_que_cierra(run)
            if run.state is not RunState.FAILED:
                # Una carpeta detenida por fallos seguidos se queda así, con
                # su motivo: «terminada» diría que salió bien.
                run.state = RunState.DONE
            run.finished_at = run.finished_at or _now()
            run.en_curso.clear()
            run.queue = []
            if cierra:
                await asyncio.to_thread(self._write_manifest, run)
                if run.coordinacion is not None and not run.watch:
                    # Cerrada en el disco: un equipo que vuelva tarde ya no
                    # entrega ni reescribe los generales que este dejó con todo.
                    await asyncio.to_thread(run.coordinacion.cerrar_la_corrida)
                if not run.watch and run.state is RunState.DONE:
                    # El aprendizaje automático (2026-11-28): al cerrar, en el
                    # equipo que cierra -- el principal --, los modelos aprenden
                    # en un hilo de fondo que la corrida no espera.
                    self._aprender_al_cerrar(run)
            await asyncio.to_thread(self._limpiar_las_copias, run)
            self._publish(run)
        except asyncio.CancelledError:
            # stop() already recorded the state; do not overwrite it. Pero lo
            # inventariado hasta aquí se deja escrito: detener una carpeta de
            # cien actas a la mitad no tiene por qué perder las cincuenta leídas.
            if run.escritor is not None:
                run.escritor.cancel()
            run.generales_pendientes = False
            # En un hilo y protegido: la pantalla sigue atendiendo mientras se
            # escribe, y una segunda pulsación de «Detener» no deja los Excel a
            # medio escribir.
            try:
                await asyncio.shield(asyncio.to_thread(self._dejar_escrito_al_detener, run))
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - detener no falla por un Excel
                logger.warning("no se pudo dejar escrito lo de %s al detener", run.source, exc_info=True)
            self._publish(run)
            raise
        except Exception as error:  # noqa: BLE001 - surfaced to the operator
            logger.exception("folder run %s failed", run.id)
            if run.active and run.tropiezos < TROPIEZOS_DE_LA_CORRIDA:
                # Un fallo que no es de ningún documento -- un error del propio
                # bucle, el disco del destino un momento -- no tira la corrida:
                # se anota, se espera y se sigue. Lo ya tomado no se repite.
                run.tropiezos += 1
                espera = modelo.ESPERA_TRAS_TROPIEZO * run.tropiezos
                self._avisar(
                    run,
                    f"La corrida tropezó ({explicar_fallo(error)}). Se reanuda en {espera:.0f} s "
                    f"(intento {run.tropiezos} de {TROPIEZOS_DE_LA_CORRIDA}).",
                )
                run.state = RunState.RECOVERING
                self._publish(run)
                await asyncio.sleep(espera)
                if run.active:
                    run.state = RunState.PROCESSING
                    await self._drain(run)
                return
            run.state = RunState.FAILED
            run.error = explicar_fallo(error)
            run.finished_at = _now()
            self._publish(run)

    # -- varios equipos sobre el mismo destino (2026-11-25) -------------------

    def _avisar(self, run: FolderRun, aviso: str) -> None:
        logger.warning("%s: %s", run.source, aviso)
        if aviso not in run.avisos:
            run.avisos.append(aviso)
            del run.avisos[:-AVISOS_EN_PANTALLA]

    async def _procesar_por_lotes(self, run: FolderRun) -> bool:
        """Recorre el origen por lotes y procesa en paralelo a la vez. Dice si hubo algo que hacer.

        Una cadena (lo pidió el operador el 2026-10-20: «utilicemos el
        procesamiento en paralelo por lotes»): el recorrido llena una cola lote a
        lote, y los trabajadores -- tantos como «Archivos en paralelo» -- la
        vacían sin esperar a que se termine un lote para empezar el siguiente.
        Antes, al final de cada lote los que ya habían acabado se quedaban
        quietos esperando al último. El recorrido no se adelanta más de un lote:
        con un millón de PDF, la cola no se llena de rutas que tardarán horas.
        """
        cola: deque[Path] = deque()
        hay_novedad = asyncio.Event()
        estado = {"terminado": False, "hubo": False, "clasificando": False}
        ranuras = self._planificador.ranuras

        async def recorrer() -> None:
            run.recorrido_terminado = False
            try:
                async for pending, entregados in self._descubrir_por_lotes(run):
                    for path, constancia in entregados:
                        run.seen.add(str(path))
                        self._contar_lo_ya_entregado(run, path, constancia)
                    # Las carpetas de NIC entregadas a la manera de antes, ya
                    # numeradas seguidas y con un solo índice.
                    while run.cajas_por_ordenar:
                        await asyncio.to_thread(self._ordenar_la_caja, run, run.cajas_por_ordenar.pop())
                    run.ya_entregados += len(entregados)
                    run.discovered += len(pending) + len(entregados)
                    if entregados:
                        self._pedir_generales(run)
                    if pending:
                        estado["hubo"] = True
                        cola.extend(pending)
                        run.encolados.update(str(path) for path in pending)
                        run.queue.extend(str(self._relative(run, path)) for path in pending)
                        if run.state is not RunState.RECOVERING:
                            run.state = RunState.PROCESSING
                        hay_novedad.set()
                        # Los trabajadores toman lo nuevo antes de que se pida el
                        # lote siguiente: verificar lo ya entregado que viene
                        # detrás no se adelanta al primer PDF nuevo (2026-11-26).
                        await asyncio.sleep(0)
                    self._publish(run)
                    # Un lote por delante, no más.
                    while run.active and len(cola) >= self.LOTE_DEL_ORIGEN:
                        await asyncio.sleep(0.05)
                    if not run.active:
                        return
            finally:
                estado["terminado"] = True
                run.recorrido_terminado = True
                hay_novedad.set()

        async def trabajador(indice: int) -> None:
            while run.active:
                if not cola:
                    if estado["terminado"]:
                        # Con la orden de «Parar con calma», la segunda pasada
                        # no empieza: lo de los demás lo hacen ellos (2026-11-26).
                        if run.diferidos and not estado["clasificando"] and run.parando is None:
                            # La segunda pasada: las carpetas de los otros
                            # equipos, al revés -- ellos van al derecho --, para
                            # ayudar a los lentos o tomar lo de los caídos. Lo ya
                            # entregado se salta con su reclamo «hecho», mirado
                            # antes de encolar y varios a la vez: de uno en uno
                            # y con su constancia eran 7-14 h por equipo con
                            # 25 000 PDF de los demás (2026-11-25).
                            segunda = list(reversed(run.diferidos))
                            run.diferidos.clear()
                            run.segunda_pasada.update(str(path) for path in segunda)
                            if run.coordinacion is not None:
                                estado["clasificando"] = True
                                try:
                                    segunda = await asyncio.to_thread(self._clasificar_la_segunda_pasada, run, segunda)
                                finally:
                                    estado["clasificando"] = False
                                # Lo contado de los demás, a los generales en su plazo.
                                self._pedir_generales(run)
                            cola.extend(segunda)
                            hay_novedad.set()
                            continue
                        if not estado["clasificando"]:
                            return
                    # Sin `await` entre mirar y limpiar: en asyncio nadie puede
                    # meter algo en la cola en medio.
                    hay_novedad.clear()
                    await hay_novedad.wait()
                    continue
                # En pausa, o sobrando mientras la carpeta va de uno en uno:
                # se espera sin tomar nada.
                await self._esperar_turno(run, indice, cola)
                if not run.active or not cola:
                    continue
                path = cola.popleft()
                if self._para_la_segunda_pasada(run, path):
                    run.diferidos.append(path)
                    continue
                if self._ranura_solo_para_leer():
                    # La ranura, sólo mientras se lee (``_turno_de_leer``, H1):
                    # sin ``await`` desde ``_esperar_turno``, la orden de parar
                    # no pudo llegar entretanto.
                    await self._consume(run, path)
                    run.terminados_en.append(time.monotonic())
                    continue
                async with ranuras:
                    if not run.active:
                        return
                    if run.parando is not None:
                        # La orden de parar llegó mientras esperaba la ranura:
                        # el PDF vuelve a la cola sin tomarse.
                        cola.appendleft(path)
                        continue
                    await self._consume(run, path)
                    # El ritmo de la corrida, para estimar lo que falta.
                    run.terminados_en.append(time.monotonic())

        recorrido = asyncio.create_task(recorrer())
        try:
            # Tantos trabajadores como el tope del equipo; toman PDF sólo los
            # que caben en la cifra de ahora (`_en_paralelo`), que el operador
            # puede cambiar en marcha.
            cuantos = self._trabajadores(run)
            await asyncio.gather(*(trabajador(indice) for indice in range(cuantos)))
        finally:
            if not recorrido.done():
                recorrido.cancel()
        # Si el recorrido se rindió -- el origen no volvió --, aquí sube su error.
        await recorrido
        return estado["hubo"]

    async def _consumir_en_paralelo(self, run: FolderRun, pendientes: list[Path]) -> None:
        """Los PDF pendientes, repartidos entre varios trabajadores.

        Cada trabajador saca el siguiente de la cola -- en el orden de la
        carpeta -- y espera una ranura libre del planificador antes de
        empezarlo. Cancelar la corrida cancela a los trabajadores, y cada uno
        le pasa la orden a su documento (ver `ejecucion._run`).
        """
        cola = deque(pendientes)
        ranuras = self._planificador.ranuras

        async def trabajador(indice: int) -> None:
            while cola:
                # En pausa, o sobrando mientras la carpeta va de uno en uno:
                # se espera sin tomar nada.
                await self._esperar_turno(run, indice, cola)
                if not run.active or not cola:
                    return
                path = cola.popleft()
                if self._ranura_solo_para_leer():
                    await self._consume(run, path)
                    run.terminados_en.append(time.monotonic())
                    continue
                async with ranuras:
                    if not run.active:
                        return
                    if run.parando is not None:
                        # La orden de parar llegó mientras esperaba la ranura.
                        cola.appendleft(path)
                        continue
                    await self._consume(run, path)
                    run.terminados_en.append(time.monotonic())

        cuantos = min(len(cola), self._trabajadores(run))
        await asyncio.gather(*(trabajador(indice) for indice in range(cuantos)))

    async def _esperar_turno(self, run: FolderRun, indice: int, cola: deque) -> None:
        """Lo que espera un trabajador antes de tomar el siguiente PDF.

        Tras una racha de fallos la carpeta se pausa un rato y luego sigue con
        un solo documento a la vez, hasta que uno salga bien: si la red volvió,
        el primero lo dice y vuelven todos; si no, se gasta un intento y no
        diez. Con la orden de «Parar con calma» (2026-11-26) no se toma nada
        nuevo: se espera a que ``_parar_al_vaciarse`` detenga la corrida.

        Con la ranura sólo para leer (H1) toman PDF, además, los del adelanto
        (``_adelanto``): se toman y se bajan mientras los demás se leen o se
        entregan, y esperan su turno de leer en ``_turno_de_leer``.
        """
        while run.active and cola:
            if run.parando is not None:
                await asyncio.sleep(0.2)
                continue
            espera = run.pausa_hasta - time.monotonic()
            if espera > 0:
                if run.state is not RunState.RECOVERING:
                    run.state = RunState.RECOVERING
                    self._publish(run)
                await asyncio.sleep(min(espera, 1.0))
                continue
            if run.state is RunState.RECOVERING:
                run.state = RunState.PROCESSING
                self._publish(run)
            if indice >= self._en_paralelo(run) + self._adelanto(run):
                await asyncio.sleep(0.2)
                continue
            return

    def _en_paralelo(self, run: FolderRun) -> int:
        """Cuántos PDF de la carpeta pueden leerse ahora: la cifra elegida, o uno tras una racha de fallos."""
        cuantos = run.paralelo or self._planificador.por_omision
        if run.a_la_vez is not None:
            cuantos = min(cuantos, run.a_la_vez)
        return max(1, cuantos)

    def _trabajadores(self, run: FolderRun) -> int:
        """Los trabajadores que se arrancan: los del tope del equipo, para poder subir en marcha."""
        return (
            max(run.paralelo or 0, self._planificador.por_omision, self._paralelo_maximo())
            + self._adelanto_maximo()
        )

    def _paralelo_maximo(self) -> int:
        return max(1, int(getattr(self._settings, "document_workers", 1) or 1))

    # -- la ranura, sólo para leer (H1, 2026-12-09) ------------------------------
    #
    # La ranura del planificador envolvía todo el PDF: tomarlo, bajarlo, leerlo,
    # entregarlo, su constancia, el «hecho», el original. Lo de red son de 2,5 a
    # 8 s por PDF frente a 20-60 s de CPU, y con un pico de la red (467 s
    # medidos) o el turno de un NIC ocupado, ranuras enteras paradas. Ahora la
    # ranura es sólo para ``_run_job``; lo demás va con sus propios topes -- el
    # turno de descarga, ``self._entregas``, el turno del NIC --, y unos pocos
    # PDF se toman por delante para que la ranura que se suelta tenga a quién.

    #: Lo que tiene que quedar libre en el disco local para tomar PDF por
    #: delante: cada uno deja allí su copia hasta que se entrega.
    DISCO_PARA_ADELANTAR = 2 * 1024**3
    #: Cada cuánto se vuelve a mirar el disco libre.
    DISCO_MIRADO_CADA = 30.0
    #: Cada cuánto mira un PDF tomado por delante si ya le toca leer.
    ESPERA_DEL_TURNO_DE_LEER = 0.05

    def _ranura_solo_para_leer(self) -> bool:
        return bool(getattr(self._settings, "ranura_solo_para_leer", False))

    def _adelanto_maximo(self) -> int:
        """Los PDF que se pueden tomar por delante, como mucho (``adelanto_de_la_toma``)."""
        if not self._ranura_solo_para_leer():
            return 0
        return max(0, int(getattr(self._settings, "adelanto_de_la_toma", 0) or 0))

    def _adelanto(self, run: FolderRun) -> int:
        """Cuántos PDF más que los que se leen se toman ahora por delante.

        Ninguno tras una racha de fallos -- la carpeta va de uno en uno hasta
        que uno salga bien: si la red no volvió, se gasta un intento y no
        varios -- ni con el disco local casi lleno.
        """
        adelanto = self._adelanto_maximo()
        if not adelanto or run.a_la_vez is not None:
            return 0
        return adelanto if self._hay_disco_para_adelantar() else 0

    def _hay_disco_para_adelantar(self) -> bool:
        ahora = time.monotonic()
        mirado = self._disco_libre
        if mirado is None or ahora - mirado[0] > self.DISCO_MIRADO_CADA:
            try:
                libre: int | None = shutil.disk_usage(self._settings.output_dir).free
            except OSError:
                # Sin saberlo no se frena: son unas pocas copias.
                libre = None
            mirado = self._disco_libre = (ahora, libre is None or libre >= self.DISCO_PARA_ADELANTAR)
        return mirado[1]

    def _devolver_sin_leer(self, run: FolderRun, job: Job, path: Path) -> None:
        """Un PDF tomado por delante y sin leer, como si no se hubiera tomado (H1).

        Sin tarjeta en la pantalla, sin contar, fuera de lo visto -- para que
        otra pasada lo pueda tomar --; ``_consumir_uno`` no le pone fila en el
        inventario de procesos y suelta su reclamo y su copia en el «finally».
        """
        if job.state in IN_FLIGHT:
            self._registry.mark_cancelled(job)
        self._registry.remove(job.id)
        if job.id in run.job_ids:
            run.job_ids.remove(job.id)
        run.seen.discard(str(path))

    @contextlib.asynccontextmanager
    async def _turno_de_leer(self, run: FolderRun, clave: str):
        """El turno de leer un PDF ya tomado: no más que «Archivos en paralelo» de la corrida, y una ranura.

        Por orden de llegada: el primero que espera es el primero que lee. Si
        llega «Parar con calma» -- o la corrida ya no sigue -- mientras espera,
        no se lee: ``SoltadoSinLeer``, y ``_consumir_uno`` lo devuelve. Con el
        turno, deja de estar «por delante» (``FolderRun.por_delante``).
        """
        ficha = object()
        run.esperan_leer.append(ficha)
        try:
            while True:
                if not run.active or run.parando is not None:
                    raise SoltadoSinLeer("la corrida para: se suelta sin leer")
                if run.esperan_leer[0] is ficha and run.leyendo < self._en_paralelo(run):
                    break
                await asyncio.sleep(self.ESPERA_DEL_TURNO_DE_LEER)
        finally:
            run.esperan_leer.remove(ficha)
        run.leyendo += 1
        try:
            async with self._planificador.ranuras:
                # La orden pudo llegar mientras esperaba la ranura de otra carpeta.
                if not run.active or run.parando is not None:
                    raise SoltadoSinLeer("la corrida para: se suelta sin leer")
                run.por_delante.discard(clave)
                yield
        finally:
            run.leyendo -= 1

    def cambiar_paralelo(self, run_id: str, paralelo: int | None) -> FolderRun | None:
        """Cuántos archivos a la vez, con la carpeta en marcha (lo pidió el operador el 2026-10-28).

        Subir despierta a los trabajadores que esperaban; bajar deja terminar a
        los que están leyendo y no les da otro PDF. ``None`` vuelve al
        automático. Devuelve ``None`` si la corrida no existe o ya terminó.
        """
        run = self._runs.get(run_id)
        if run is None or not run.active:
            return None
        if paralelo:
            self._planificador.ampliar(paralelo)
        run.paralelo = paralelo
        logger.info("%s: %s archivos a la vez", run.source, paralelo or "automático,")
        self._publish(run)
        return run

    # -- el monitoreo de equipos (2026-11-26) ---------------------------------
    #
    # El operador: «un monitoreo para ver los que están conectados y poder
    # desconectarlos». La pantalla sólo sabía cuántos equipos latían, ninguno
    # podía parar a otro, y «Detener» cancelaba en el acto lo que se estaba
    # leyendo, ya pagado. Ahora un equipo puede parar a otro -- o a sí mismo --
    # con calma: termina lo que tiene en curso, lo entrega y se retira.

    #: Cada cuánto mira una corrida con la orden de «Parar con calma» si ya se vació.
    ESPERA_AL_VACIARSE = 1.0

    async def _parar_al_vaciarse(self, run: FolderRun) -> None:
        """Con la orden de «Parar con calma», detiene la corrida cuando ya no le queda nada en curso.

        Mira cada ``ESPERA_AL_VACIARSE``; si la corrida deja de estar activa por
        otra vía -- «Detener», «Parar ya», o termina --, se acaba sin más.
        """
        while run.active and not self._parar_si_se_vacio(run):
            await asyncio.sleep(self.ESPERA_AL_VACIARSE)

    def _parar_si_se_vacio(self, run: FolderRun) -> bool:
        """Detiene la corrida si ya no lee, entrega ni baja nada. Dice si ya no está activa.

        Si el equipo está cerrando la corrida -- la auditoría, los generales
        finales --, no la interrumpe: termina sola.
        """
        if not run.active:
            return True
        if run.tomados or run.bajando or getattr(run.coordinacion, "estado", None) == "cerrando":
            return False
        run.detenido_por = f"{self._quien_ordena(run.parando or {})}, con «Parar con calma»"
        self._avisar(run, "«Parar con calma»: este equipo terminó lo que tenía en curso y se detiene.")
        self.stop(run.id)
        return True

    async def _consume(self, run: FolderRun, path: Path) -> None:
        """Un PDF de la carpeta: procesarlo, entregarlo y contarlo.

        Lo que falle aquí -- la entrega, el disco -- cuenta como un documento
        fallido y la carpeta sigue: con varios a la vez, dejar que el error
        subiera tumbaba también a los que estaban leyéndose al lado.

        Uno solo a la vez por PDF en este equipo: si ya lo está leyendo otro
        trabajador (entró dos veces en la cola), éste no hace nada. Se leía y
        se pagaba dos veces, y el que acababa primero soltaba el reclamo del
        otro (2026-11-25). Sólo se toca desde el bucle de asyncio.
        """
        clave = str(path)
        run.encolados.discard(clave)
        # Lo ya tomado en esta corrida sólo vuelve si se soltó a propósito (la
        # vuelta de reintento, lo de un equipo caído: lo sacan de lo visto).
        if clave in run.tomados or clave in run.seen:
            relativa = str(self._relative(run, path))
            if relativa in run.queue:
                run.queue.remove(relativa)
            logger.info("«%s» ya se tomó en este equipo: no se toma dos veces", relativa)
            return
        run.tomados.add(clave)
        try:
            await self._consumir_uno(run, path)
        finally:
            run.tomados.discard(clave)

    async def _consumir_uno(self, run: FolderRun, path: Path) -> None:
        run.seen.add(str(path))
        if self._ranura_solo_para_leer():
            # Por delante hasta que le toque leer (H1).
            run.por_delante.add(str(path))
        relativa = str(self._relative(run, path))
        # Casi siempre es el primero de la cola: sacarlo así no recorre la
        # cola entera, que con veinte mil PDF sumaba minutos.
        if run.queue and run.queue[0] == relativa:
            del run.queue[0]
        elif relativa in run.queue:
            run.queue.remove(relativa)

        if run.coordinacion is not None:
            # Con otros equipos en el mismo destino, el PDF se reclama antes de
            # bajarlo o leerlo: lo hace uno solo y se paga una vez. En fila (un
            # cerrojo de asyncio es FIFO): de aquí a crear su trabajo no hay
            # otro `await`, así que los trabajos salen en el orden de la carpeta.
            try:
                async with run.orden_de_toma:
                    # Con tope (2026-11-28): un destino colgado retenía la fila de
                    # la toma, y con ella a todos los trabajadores del equipo.
                    tomando = asyncio.ensure_future(asyncio.to_thread(self._tomar_el_pdf, run, path, relativa))
                    hecho, _ = await asyncio.wait({tomando}, timeout=self.ESPERA_DE_LA_TOMA)
                if not hecho:
                    tomando.add_done_callback(partial(self._soltar_lo_tomado_tarde, run, path))
                    raise SinRespuestaDeLaRed(
                        f"El destino no contestó en {self.ESPERA_DE_LA_TOMA:.0f} s al reclamarlo; se reintenta al final."
                    )
                procesarlo, contado = tomando.result()
            except Exception as error:  # noqa: BLE001 - el destino que no contesta: se reintenta luego
                self._avisar(run, f"No se pudo reclamar «{relativa}» en el destino: {explicar_fallo(error)}")
                self._frenar_la_toma(run, relativa, f"no se pudo reclamar en el destino: {explicar_fallo(error)}")
                run.failed += 1
                run.fallidos[str(path)] = explicar_fallo(error)
                self._publish(run)
                return
            if contado:
                self._pedir_generales(run)
            if not procesarlo:
                self._publish(run)
                return

        # Al retomar, antes de nada se mira qué hay de este PDF en el destino.
        # Lo completo no se vuelve a leer, y de lo que está a medias se leen
        # sólo las páginas que faltan.
        paginas: list[int] | None = None
        control: ControlDeUnLibro | None = None
        #: Por qué no se entregó un PDF que sigue siendo de este equipo (su
        #: latido no volvió a tiempo): se suelta con el motivo y se reintenta aquí.
        perdido_propio: str | None = None
        #: Lo que este PDF escribe en el destino en su hilo -- la entrega, su
        #: constancia -- mientras lo escribe: cancelar no para el hilo, y su
        #: reclamo no se suelta hasta que acaba (``_esperar_lo_que_escribe``).
        escribiendo: asyncio.Task | None = None
        #: Si al cancelarlo ya había quedado entregado entero, con su constancia completa.
        entregado_al_cancelar = False
        #: Si su constancia quedó cerrada: sólo entonces sus filas del FUID son
        #: de la corrida (F6).
        cerrado = False
        #: Si se devolvió sin leer, tomado por delante (H1): como si no se hubiera tomado.
        devuelto = False
        # De una carpeta de red se procesa una copia local, bajada justo antes
        # y borrada al terminar (ver `_copia_local`).
        local = self._copia_local(run, path)
        if run.retomar in (Retomar.FALTANTES, Retomar.REVISAR):
            # La constancia, antes de bajar nada: un libro ya completo no se
            # baja de la red sólo para descubrir que no hacía falta.
            mirada = None
            if run.retomar == Retomar.FALTANTES:
                mirada = await asyncio.to_thread(self._vigencia, run, path)
            if local != path and not (mirada and mirada[0] is Vigencia.VIGENTE):
                try:
                    await self._bajar_sin_trabajo(run, path, relativa, local)
                except Exception as error:  # noqa: BLE001 - un PDF que no baja no tumba la carpeta
                    self._avisar(run, f"No se pudo traer «{relativa}» de la red: {explicar_fallo(error)}")
                    self._frenar_la_toma(run, relativa, f"no se pudo traer de la red: {explicar_fallo(error)}")
                    run.failed += 1
                    run.fallidos[str(path)] = explicar_fallo(error)
                    self._publish(run)
                    return
            control, paginas, seguir = await self._mirar_el_destino(run, path, relativa, local, mirada)
            if not seguir:
                # Nada que hacer con él: ya está en el destino.
                run.garantia.ya_entregado(relativa)
                self._borrar_la_copia(path, local)
                self._pedir_generales(run)
                self._publish(run)
                return

        # Tamaño y fecha del origen tal como se descubrió: es lo que la
        # constancia guarda para saber, la próxima vez, si es el mismo. Se
        # tomaron en el hilo que recorre la carpeta: aquí un `stat` a la red
        # pararía el servicio si la red no contesta, y un `await` dejaría que
        # otro trabajador se adelantara y perdiera el orden de la carpeta.
        huella = run.huellas_del_origen.pop(str(path), (0, 0))
        job = self._registry.create(
            filename=relativa,
            source=local,
            owns_source=False,
            size=huella[0],
            operator=run.operator,
            task=run.task,
            oracle=run.oracle,
            lectura=run.lectura,
            corte=run.corte,
            agrupar=run.agrupar,
            territorial=run.territorial,
            acta=run.acta,
            oficina=run.oficina,
            tipo=run.tipo,
            tipo_documento=run.tipo_documento,
            # Adónde irá lo que produzca. Se calcula antes de procesarlo, con
            # el nombre del origen, y la entrega lo recalcula después con el
            # NIC si el expediente lo trae: lo que va en la planilla es dónde
            # quedará, que es lo que el operador necesita saber.
            destination=al_operador(self._output_dir(run, path)),
            # La carpeta raíz, que es como el operador la reconoce en el
            # Archivo: sin esto cada PDF salía como una carpeta con su propio
            # nombre de archivo.
            origen={
                "id": run.id,
                "nombre": run.source.name or str(run.source),
                "tipo": "carpeta",
                "inventario": str(self._ruta_del_inventario(run)),
                # Y el general del bot, en la raíz del destino: con esta ruta
                # se descarga desde el Archivo aunque la corrida ya no esté.
                "procesos": str(run.destination / NOMBRE_DEL_INVENTARIO_DE_PROCESOS),
            },
            paginas=paginas,
        )
        if not self._ranura_solo_para_leer():
            # Con la ranura sólo para leer (H1), «en curso» desde su turno de
            # leer: hasta entonces está por delante (``FolderRun.por_delante``).
            run.en_curso[job.id] = relativa
        run.job_ids.append(job.id)
        self._registry.publish(job)
        self._publish(run)

        try:
            if local != path and not local.exists():
                # Dentro del `try`: una red que se corta a mitad de la copia es
                # un fallo pasajero de este PDF, que vuelve en la vuelta de
                # reintento, y no de la carpeta.
                # La tarjeta lo dice, con cifras: el tamaño mientras espera su
                # turno de descarga, y lo bajado, la velocidad y lo que falta
                # mientras baja (el operador, 2026-11-09). Sin esto enseñaba
                # «En cola 0/?» como si no tuviera relación con la corrida.
                if not red_smb.por_smb(path):
                    # El original lo abre el sistema: el que otro programa tiene
                    # abierto, o el que todavía se está copiando a la carpeta, se
                    # espera antes de bajarlo (abajo sólo se espera el que se lee
                    # en su sitio).
                    await asyncio.to_thread(_esperar_a_que_se_libere, path)
                    huella = await asyncio.to_thread(disco._esperar_a_que_termine_de_copiarse, path) or huella
                avance = AvanceDeLaDescarga(total=job.bytes)
                self._registry.anotar_descarga(job.id, avance.esperando())
                self._registry.publish(job)
                try:
                    await self._con_tope(
                        asyncio.to_thread(
                            self._traer_de(path),
                            str(path),
                            local,
                            self._al_bajar(run, path),
                            al_avanzar=self._al_avanzar(avance, partial(self._registry.anotar_descarga, job.id)),
                        ),
                        f"La descarga de «{relativa}»",
                    )
                finally:
                    self._registry.anotar_descarga(job.id, None)
                self._registry.publish(job)
            # El PDF que tiene abierto otro programa -- el visor de alguien, el
            # antivirus, otra corrida del bot -- se espera un poco antes de darlo
            # por fallido («The process cannot access the file because it is
            # being used by another process», 2026-10-22).
            await asyncio.to_thread(_esperar_a_que_se_libere, local)
            # Y el que todavía se está copiando a la carpeta se espera a que
            # deje de crecer: leído a medias se entregaba incompleto y, con
            # «Borrarlo», se borraba después el original ya completo. La huella
            # que vale es la de ese momento, la del PDF que de verdad se lee.
            if local == path:
                huella = await asyncio.to_thread(disco._esperar_a_que_termine_de_copiarse, path) or huella
            # La toma: lo que se va a leer es el original que se descubrió.
            await self._garantizar_la_toma(run, relativa, local, huella)
            if self._ranura_solo_para_leer():
                # La ranura, sólo mientras se lee (H1): lo de antes -- tomarlo,
                # bajarlo -- y lo de después -- entregarlo, su constancia, su
                # original -- va fuera de ella.
                async with self._turno_de_leer(run, str(path)):
                    run.en_curso[job.id] = relativa
                    await self._run_job(job)
            else:
                await self._run_job(job)

            run.bytes_total += job.bytes
            run.pages_total += job.progress.page_count
            if job.state is JobState.DONE:
                # El proceso, contra su contrato: lo no íntegro no se entrega;
                # el libro sin dividir se entrega retenido (F4).
                del_proceso = run.garantia.auditar(
                    relativa,
                    Etapa.PROCESO,
                    lambda: auditar_el_proceso(job.report),
                    paginas=job.progress.page_count,
                )
                if not del_proceso.puede_seguir and run.garantia.estado(relativa) is not Estado.RETENIDO:
                    raise GarantiaFrena(relativa, Etapa.PROCESO, del_proceso)
                run.processed += 1
                run.resolutions += len(((job.report or {}).get("groups")) or [])
                for vez in range(self.VECES_QUE_SE_RECOPIA + 1):
                    escribiendo = asyncio.create_task(asyncio.to_thread(self._deliver, run, job, path, huella))
                    try:
                        entrega = await self._con_tope(escribiendo, f"La entrega de «{relativa}»", tope=self.TOPE_DE_LA_ENTREGA)
                        break
                    except CerrojoOcupado as error:
                        # El turno de su carpeta no llegó (otro equipo, u otra
                        # entrega de éste, lo retiene): se reintenta la entrega,
                        # no la lectura. Fallido, la vuelta final lo releía y lo
                        # volvía a pagar entero (2026-11-28).
                        escribiendo = None
                        if vez >= self.VECES_QUE_SE_RECOPIA or not run.active:
                            raise
                        espera = float(getattr(self._settings, "espera_de_reintento", 15.0) or 0)
                        self._avisar(
                            run, f"«{relativa}»: {error}. Se reintenta la entrega en {espera:.0f} s, sin volver a leerlo."
                        )
                        await asyncio.sleep(espera)
                    except SinRespuestaDeLaRed:
                        # Lo que sigue escribiendo en su hilo no es una entrega.
                        self._no_quedo_entregado(run, job, path)
                        raise
                escribiendo = None
                if entrega.ya_estaba is not None:
                    # Otro equipo lo entregó entero mientras éste lo leía (lo
                    # dio por caído un momento): se cuenta como suyo y no se
                    # entrega otra vez. Su reclamo se suelta en el «finally»,
                    # que sólo lo borra si sigue siendo de este equipo.
                    run.processed -= 1
                    run.resolutions -= len(((job.report or {}).get("groups")) or [])
                    await asyncio.to_thread(
                        partial(self._entregado_por_otro, run, path, "otro equipo", constancia=entrega.ya_estaba)
                    )
                    self._avisar(run, f"«{relativa}»: otro equipo ya lo había entregado entero; no se entrega otra vez.")
                    return
                if entrega.fallos and len(entrega.pendientes) == len(entrega.fallos):
                    # Sólo falló copiar -- la red, un momento --: se reintenta
                    # la copia, no el PDF. Rehacerlo entero volvía a leer cada
                    # página y a pagar el OCR (2026-10-27).
                    await self._recopiar(run, entrega, path)
                if entrega.fallos:
                    # Lo copiado a medias no es una entrega: el PDF cuenta
                    # como fallido, el original se queda donde estaba y la
                    # constancia sigue diciendo «entregando», así que la
                    # próxima corrida lo rehace entero.
                    run.processed -= 1
                    run.resolutions -= len(((job.report or {}).get("groups")) or [])
                    run.incompletas.add(str(path))
                    run.entregas_incompletas = len(run.incompletas)
                    raise EntregaIncompleta(
                        f"La entrega quedó incompleta: {len(entrega.fallos)} archivo(s) no se "
                        f"copiaron al destino ({'; '.join(entrega.fallos[:3])}). Vuelva a lanzar "
                        "la carpeta: este PDF se rehará."
                    )
                if entrega.garantia is None:
                    # La entrega que se terminó de copiar al reintentar (``_recopiar``).
                    entrega.garantia = await asyncio.to_thread(self._auditar_la_entrega, run, job, path, entrega)
                if not entrega.garantia.puede_seguir:
                    # Lo que no llegó entero no se cierra: ni constancia ni
                    # original, y se rehace en la vuelta de reintento.
                    run.processed -= 1
                    run.resolutions -= len(((job.report or {}).get("groups")) or [])
                    raise GarantiaFrena(relativa, Etapa.ENTREGA, entrega.garantia)
                escribiendo = asyncio.create_task(
                    asyncio.to_thread(self._dejar_constancia, run, job, path, huella, entrega)
                )
                try:
                    cerrada = await self._con_tope(escribiendo, f"La constancia de «{relativa}»")
                except SinRespuestaDeLaRed:
                    self._no_quedo_entregado(run, job, path)
                    raise
                escribiendo = None
                if cerrada:
                    run.garantia.en_la_etapa(relativa, Etapa.CONSTANCIA)
                    cerrado = True
                    await self._cerrar_las_filas(run, path, relativa)
                    reclamo = run.reclamos.pop(str(path), None)
                    if reclamo is not None:
                        # «Hecho» para los demás equipos: ninguno lo vuelve a tomar.
                        try:
                            await self._con_tope(
                                asyncio.to_thread(run.coordinacion.terminar, reclamo, trabajo=job.id),
                                f"Marcar «{relativa}» como hecho",
                            )
                        except SinRespuestaDeLaRed as error:
                            # Ya está entregado con su constancia: quien lo reclame la verá.
                            self._avisar(run, f"{error} Ya está entregado; los demás equipos lo verán por su constancia.")
                else:
                    # Sin su constancia completa no es una entrega, sola o con
                    # otros equipos: se suelta con el motivo y se rehace (lo
                    # entregado se aparta al rehacerlo). Sola, contaba como
                    # procesado y se movía o borraba el original (F2).
                    run.garantia.en_la_etapa(
                        relativa,
                        Etapa.CONSTANCIA,
                        [Hallazgo(Etapa.CONSTANCIA, Severidad.FRENA, "no se pudo guardar la constancia")],
                    )
                    run.processed -= 1
                    run.resolutions -= len(((job.report or {}).get("groups")) or [])
                    run.incompletas.add(str(path))
                    run.entregas_incompletas = len(run.incompletas)
                    raise EntregaIncompleta(
                        f"No se pudo cerrar la constancia de «{relativa}» en el destino: se rehará."
                    )
                if str(path) in run.incompletas:
                    # Una vuelta posterior sí la terminó.
                    run.incompletas.discard(str(path))
                    run.entregas_incompletas = len(run.incompletas)
                no_se_dividio = (job.report or {}).get("division_error")
                if no_se_dividio:
                    # El Excel salió, pero las páginas siguen sólo en el
                    # original: borrarlo o apartarlo las perdería.
                    self._avisar(
                        run,
                        f"«{relativa}» no se pudo dividir ({no_se_dividio}); el original se dejó en su sitio.",
                    )
                elif run.garantia.estado(relativa) is Estado.CERRADO:
                    # Sólo el original de un PDF cerrado se mueve o se borra.
                    try:
                        dispuesto = await self._con_tope(
                            asyncio.to_thread(self._dispose, run, path, huella), f"Apartar el original de «{relativa}»"
                        )
                    except SinRespuestaDeLaRed as error:
                        # Entregado: el original sólo se queda donde estaba.
                        self._avisar(run, f"{error} El original se dejó en su sitio.")
                    else:
                        if dispuesto:
                            run.garantia.en_la_etapa(relativa, Etapa.ORIGINAL)
                if control is not None:
                    await self._comprobar_el_destino(run, path, control, local)
            elif job.state is JobState.CANCELLED:
                # Lo canceló el operador: no es un fallo y no se cuenta como tal.
                if control is not None:
                    control.accion = "cancelado"
            else:
                run.garantia.en_la_etapa(
                    relativa,
                    Etapa.PROCESO,
                    [Hallazgo(Etapa.PROCESO, Severidad.FRENA, job.error or "el procesamiento no terminó")],
                )
                run.failed += 1
                if control is not None:
                    control.accion = "falló"
                    control.error = job.error or "el procesamiento no terminó"
        except asyncio.CancelledError:
            if str(path) in run.por_delante:
                # Tomado por delante y sin su turno de leer (H1): «Detener» lo
                # devuelve sin rastro, como antes al que esperaba la ranura,
                # que no llegaba a tener trabajo.
                devuelto = True
                self._devolver_sin_leer(run, job, path)
            # Detener la corrida le llega a cada documento, también al que
            # esperaba turno: sin esto se quedaba «En cola · esperando turno»
            # para siempre en la pantalla, aunque ya nunca fuera a correr
            # (2026-10-29).
            if job.state in IN_FLIGHT:
                self._registry.mark_cancelled(job)
                if control is not None:
                    control.accion = "cancelado"
            if escribiendo is not None and run.coordinacion is not None:
                # «Detener» o «Parar ya» con la entrega escribiendo en el destino
                # en su hilo, que sigue: se espera antes de soltar el reclamo (en
                # el «finally»). Soltado antes, otro equipo lo tomaba sin ver aún
                # su constancia y lo entregaba encima: «01_UPD022 (2).pdf» (2026-11-26).
                entregado_al_cancelar = await self._esperar_lo_que_escribe(escribiendo, relativa)
                if entregado_al_cancelar:
                    run.garantia.en_la_etapa(relativa, Etapa.CONSTANCIA)
                    self._sumar_lo_cerrado(run, path)
                    cerrado = True
                if not entregado_al_cancelar:
                    # No es una entrega: lo cuenta quien lo rehaga.
                    run.processed -= 1
                    run.resolutions -= len(((job.report or {}).get("groups")) or [])
            raise
        except SoltadoSinLeer:
            # Tomado por delante y sin leer: «Parar con calma» llegó antes de su
            # turno. Se devuelve como si no se hubiera tomado -- ni tarjeta, ni
            # cuenta, ni fila en el inventario de procesos, ni visto --, como el
            # que antes esperaba la ranura y volvía a la cola; su reclamo se
            # suelta limpio en el «finally» para el equipo que lo tome.
            devuelto = True
            self._devolver_sin_leer(run, job, path)
            if control is not None:
                control.accion = "cancelado"
        except ReclamoPerdido as error:
            if job.state is JobState.DONE:
                run.processed -= 1
                run.resolutions -= len(((job.report or {}).get("groups")) or [])
            reclamo = run.reclamos.get(str(path))
            propio = False
            if reclamo is not None and run.coordinacion is not None:
                coordinacion = run.coordinacion

                def sigue_siendo_propio() -> bool:
                    # En una corrida que ya no vale (otro empezó una nueva, o se
                    # cerró) lo hacen los demás, aunque su reclamo viejo siga aquí.
                    return (
                        not coordinacion.desplazado
                        and coordinacion.por_que_no_vale() is None
                        and coordinacion.sigue_siendo_mio(reclamo)
                    )

                try:
                    propio = await asyncio.to_thread(sigue_siendo_propio)
                except Exception:  # noqa: BLE001 - sin poder mirarlo, lo decide su espera
                    propio = False
            if propio:
                # Nadie lo tomó: fue el latido propio, que no volvió a tiempo (el
                # destino sin contestar). Se suelta con su motivo -- los demás no
                # lo pagan otra vez -- y se reintenta aquí, en la vuelta final.
                # Antes se quedaba «en curso» para siempre y la corrida no cerraba.
                perdido_propio = str(error)
                run.garantia.en_la_etapa(
                    relativa, Etapa.ENTREGA, [Hallazgo(Etapa.ENTREGA, Severidad.FRENA, f"no se pudo entregar: {error}")]
                )
                job.reintentable = True
                run.failed += 1
                run.fallidos[str(path)] = f"no se pudo entregar: {error}"
                self._avisar(run, f"«{relativa}»: {error}. Se reintenta al final en este equipo.")
            else:
                # Otro equipo lo dio por caído y lo tomó: lo entrega él. No es un
                # fallo de este PDF, y aquí no se entrega nada más. Su reclamo se
                # suelta igual en el «finally», que sólo lo borra si es de éste.
                run.ajenos[str(path)] = "otro equipo"
                self._avisar(run, f"«{relativa}»: {error}. Lo entrega el otro equipo.")
        except Exception as error:  # noqa: BLE001 - un documento no tumba la carpeta
            if not isinstance(error, (EntregaIncompleta, GarantiaFrena)):
                logger.exception("no se pudo terminar %s", relativa)
            if not isinstance(error, GarantiaFrena) and run.garantia.estado(relativa) not in (
                Estado.FALLIDO,
                Estado.CERRADO,
                Estado.ORIGINAL_DISPUESTO,
            ):
                # Lo que la garantía no frenó por sí misma también es un PDF fallido.
                etapa = Etapa.ENTREGA if job.state is JobState.DONE else Etapa.PROCESO
                run.garantia.en_la_etapa(
                    relativa, etapa, [Hallazgo(etapa, Severidad.FRENA, explicar_fallo(error))]
                )
            run.failed += 1
            job.reintentable = merece_otra_vuelta(error)
            if job.state is not JobState.FAILED:
                self._registry.mark_failed(job, explicar_fallo(error))
            if control is not None:
                control.accion = "falló"
                control.error = job.error
        finally:
            reclamo = run.reclamos.pop(str(path), None)
            if reclamo is not None and run.coordinacion is not None and entregado_al_cancelar:
                # Quedó entregado entero, con su constancia completa, antes de que
                # llegara «Detener»: «hecho» para los demás, que no lo rehacen.
                try:
                    await asyncio.shield(asyncio.to_thread(run.coordinacion.terminar, reclamo, trabajo=job.id))
                except (asyncio.CancelledError, Exception):  # noqa: BLE001 - quien lo tome verá su constancia
                    logger.warning("no se pudo dejar como hecho el reclamo de %s", relativa, exc_info=True)
            elif reclamo is not None and run.coordinacion is not None:
                # No se entregó: se suelta para los demás, con el motivo si falló
                # (el reintento lo hace este equipo; los otros no lo pagan otra vez).
                fallo = job.error if job.state is JobState.FAILED else perdido_propio
                try:
                    await asyncio.shield(
                        asyncio.to_thread(
                            run.coordinacion.soltar, reclamo, error=fallo, reintentable=bool(job.reintentable)
                        )
                    )
                except (asyncio.CancelledError, Exception):  # noqa: BLE001 - el latido lo dará por libre
                    logger.warning("no se pudo soltar el reclamo de %s", relativa, exc_info=True)
            if not cerrado:
                # Lo que sumó un PDF que no quedó cerrado no es de la entrega (F6).
                self._retirar_lo_no_cerrado(run, path)
            self._borrar_la_copia(path, local)
            run.en_curso.pop(job.id, None)
            run.por_delante.discard(str(path))
            if devuelto:
                run.medidas_del_pdf.pop(relativa, None)
            else:
                self._anotar_el_proceso(run, job, relativa)
            if job.state is JobState.FAILED and job.reintentable:
                run.fallidos[str(path)] = job.error or "sin detalle"
            self._pausar_si_fallan_seguidos(run, job)
            self._retirar_los_viejos(run, job)
            # Los inventarios generales de la carpeta, con este PDF ya contado
            # -- también si falló --, cuando le toque al escritor de fondo.
            self._pedir_generales(run)
            self._publish(run)

    #: Cuánto espera, como mucho, «Detener» (o «Parar ya») a que acabe lo que
    #: un PDF ya escribía en el destino en su hilo, antes de soltar su reclamo.
    ESPERA_DE_LA_ENTREGA_AL_DETENER = 120.0
    #: Lo más que un PDF retiene su ranura bajando de la red, apartando el
    #: original o marcándose hecho (2026-11-28). La copia en sí late cada bloque
    #: y se corta a los dos minutos sin avanzar (``adapters/copia_vigilada.py``):
    #: esto es lo de alrededor -- el turno de descarga, un listado, un archivo
    #: que el sistema no suelta --.
    TOPE_DE_LA_RED = 30 * 60.0
    #: Y entregando: dentro espera hasta media hora el turno de su carpeta entre
    #: equipos (``ESPERA_MAXIMA_DEL_CERROJO``), y después copia.
    TOPE_DE_LA_ENTREGA = 60 * 60.0
    #: Lo más que se espera reclamar un PDF en el destino compartido.
    ESPERA_DE_LA_TOMA = 120.0

    # -- la garantía de la entrega (2026-12-09) --------------------------------

    async def _con_tope(self, trabajo: Awaitable, que: str, *, tope: float | None = None):
        """Lo que devuelve ``trabajo`` -- un hilo que habla con la red --, o ``SinRespuestaDeLaRed`` pasado el tope.

        Un hilo colgado en la red no se puede parar: se deja y se sigue, para
        que no retenga la ranura de la corrida para siempre. Lo que devuelva o
        lance después se recoge sin que nadie lo espere. Cancelar a quien
        espera no lo cancela (como ``asyncio.shield``): lo que escribe en el
        destino termina en su hilo.
        """
        tope = self.TOPE_DE_LA_RED if tope is None else tope
        tarea = asyncio.ensure_future(trabajo)
        hecho, _ = await asyncio.wait({tarea}, timeout=tope)
        if hecho:
            return tarea.result()
        tarea.add_done_callback(lambda t: t.cancelled() or t.exception())
        raise SinRespuestaDeLaRed(f"{que} lleva {tope / 60:.0f} min sin terminar: la red no contesta.")

    def _soltar_lo_tomado_tarde(self, run: FolderRun, path: Path, tomando: asyncio.Future) -> None:
        """El reclamo que llegó después de dejar de esperarlo se suelta: si no, nadie lo procesaba.

        Se quedaba a nombre de este equipo «en curso» y su vuelta de reintento
        lo encontraba como de otro trabajador de aquí (2026-11-28).
        """
        if tomando.cancelled() or tomando.exception() is not None:
            return
        procesarlo, _ = tomando.result()
        reclamo = run.reclamos.pop(str(path), None) if procesarlo else None
        if reclamo is None or run.coordinacion is None:
            return
        logger.warning("«%s» se reclamó tarde: se suelta para tomarlo otra vez", path.name)
        asyncio.get_running_loop().run_in_executor(None, run.coordinacion.soltar, reclamo)

    @staticmethod
    def _no_quedo_entregado(run: FolderRun, job: Job, path: Path) -> None:
        """Lo que se contó como procesado y al final no quedó entregado: lo cuenta quien lo rehaga."""
        run.processed -= 1
        run.resolutions -= len(((job.report or {}).get("groups")) or [])
        run.incompletas.add(str(path))
        run.entregas_incompletas = len(run.incompletas)

    async def _esperar_lo_que_escribe(self, escribiendo: asyncio.Task, relativa: str) -> bool:
        """Espera, con tope, lo que un PDF cancelado escribía en el destino en su hilo. Dice si quedó entregado entero.

        Cancelar la corrida cancela la espera, no el hilo: la entrega sigue
        copiando. Si su reclamo se soltaba ya, otro equipo lo tomaba, no veía
        todavía su constancia «entregando» -- no se había escrito -- y lo
        entregaba encima: «01_UPD022 (2).pdf», igual al original (2026-11-26).
        Esperada, quien lo tome después ve lo que dejó y lo aparta al
        rehacerlo, o lo encuentra entregado. Con tope: un destino que no
        contesta no deja «Detener» colgado; pasado, se suelta como antes.
        """
        if not escribiendo.done():
            try:
                await asyncio.wait({escribiendo}, timeout=self.ESPERA_DE_LA_ENTREGA_AL_DETENER)
            except asyncio.CancelledError:
                # Otra cancelación encima (el servicio que se apaga): no se espera más.
                pass
        if not escribiendo.done():
            # Su fallo, si acaba fallando, se recoge: nadie más lo va a esperar.
            escribiendo.add_done_callback(lambda tarea: tarea.cancelled() or tarea.exception())
            logger.warning("«%s» seguía escribiendo en el destino al detener: se suelta igual", relativa)
            return False
        if escribiendo.cancelled() or escribiendo.exception() is not None:
            return False
        resultado = escribiendo.result()
        if isinstance(resultado, Entrega):
            # La entrega plana por el camino rápido cierra su constancia en su turno.
            resultado = resultado.cerrada
        return resultado is True

    # -- la red: red o local, su velocidad y lo que falta (2026-11-05) ------------

    def _anotar_el_proceso(self, run: FolderRun, job: Job, relativa: str) -> None:
        from .indices import con_la_red, fila_de_proceso

        medidas = run.medidas_del_pdf.pop(relativa, {})
        if str(job.state) == "done":
            # Lo que el revisor de cortes hizo con este PDF, a la cuenta de la
            # corrida. Nunca tumba la anotación: es para la pantalla.
            try:
                run.agente.sumar(Path(relativa).name, job.report or {})
            except Exception:  # noqa: BLE001 - la cuenta del agente no es la entrega
                logger.debug("no se pudo sumar el revisor de %s", relativa, exc_info=True)
        if str(job.state) in ("done", "failed", "cancelled"):
            # Con el acceso de cada lado y la velocidad con que se bajó y se
            # entregó este PDF; si no se movió por la red -- un origen local, o
            # uno de red que el sistema abre directo --, la de la corrida.
            lectura, escritura = run.velocidades()
            run.procesos[relativa] = con_la_red(
                fila_de_proceso(job, self._destino_relativo(run, job)),
                origen_de_red=run.origen_de_red,
                destino_de_red=run.destino_de_red,
                lectura=medidas.get("lectura"),
                escritura=medidas.get("escritura"),
                lectura_de_la_corrida=lectura,
                escritura_de_la_corrida=escritura,
            )

    def _pausar_si_fallan_seguidos(self, run: FolderRun, job: Job) -> None:
        """Pausa la carpeta cuando fallan demasiados documentos seguidos.

        Diez PDF seguidos que fallan casi nunca son diez papeles malos: es la
        red, el disco de destino lleno o el proveedor sin crédito. Detener la
        carpeta obligaba a relanzarla a mano; seguir igual quemaba en minutos
        los veinte mil que quedan. Ahora se pausa -- un minuto la primera vez,
        el doble cada vez seguida, hasta quince --, sigue de uno en uno hasta
        que uno salga bien, y los que fallaron vuelven al final de la cola.
        """
        if job.state is JobState.DONE:
            run.fallos_seguidos = 0
            if run.a_la_vez is not None:
                run.a_la_vez = None
                run.pausas = 0
                logger.info("%s: un documento salió bien; la carpeta vuelve a su ritmo", run.source)
            return
        if job.state is not JobState.FAILED:
            return
        run.fallos_seguidos += 1
        limite = int(getattr(self._settings, "fallos_seguidos", 0) or 0)
        if not limite or run.fallos_seguidos < limite or not run.active:
            return
        run.pausas += 1
        base = float(getattr(self._settings, "pausa_tras_fallos", 60.0) or 0)
        espera = min(base * 2 ** (run.pausas - 1), 900.0)
        run.pausa_hasta = time.monotonic() + espera
        run.a_la_vez = 1
        self._avisar(
            run,
            f"{run.fallos_seguidos} documentos seguidos fallaron (el último: "
            f"{job.error or 'sin detalle'}). La carpeta se pausa {espera / 60:.0f} min, sigue de "
            "uno en uno y vuelve a intentar al final los que fallaron.",
        )
        run.fallos_seguidos = 0

    async def _otra_vuelta(self, run: FolderRun) -> None:
        """Vuelve a intentar, al final de la cola, los que fallaron por algo pasajero.

        Tras una pausa: los que fallaron por la red o por un Excel abierto
        suelen salir bien minutos después. Los que salen bien dejan de contar
        como fallidos y se cuentan como recuperados.
        """
        vueltas = int(getattr(self._settings, "vueltas_de_reintento", 0) or 0)
        for vuelta in range(1, vueltas + 1):
            if not run.fallidos or not run.active:
                return
            rutas = [Path(ruta) for ruta in run.fallidos]
            run.fallidos.clear()
            espera = float(getattr(self._settings, "pausa_tras_fallos", 60.0) or 0)
            self._avisar(
                run,
                f"Vuelta {vuelta} de reintento: {len(rutas)} "
                f"{'documento que falló vuelve' if len(rutas) == 1 else 'documentos que fallaron vuelven'} "
                f"a intentarse en {espera:.0f} s.",
            )
            run.pausa_hasta = max(run.pausa_hasta, time.monotonic() + espera)
            for ruta in rutas:
                run.seen.discard(str(ruta))
            await asyncio.to_thread(self._preparar_otra_vuelta, run, rutas)
            antes = run.failed
            run.failed -= len(rutas)
            run.queue = [str(self._relative(run, ruta)) for ruta in rutas]
            await self._consumir_en_paralelo(run, rutas)
            # Los que no volvieron a fallar.
            run.recuperados += max(0, len(rutas) - (run.failed - (antes - len(rutas))))

    def _preparar_otra_vuelta(self, run: FolderRun, rutas: list[Path]) -> None:
        """Huella del origen y, si quedó algo a medias en el destino, que se aparte."""
        for ruta in rutas:
            clave = str(ruta)
            try:
                run.huellas_del_origen[clave] = constancias.huella_del_origen(ruta)
            except OSError:
                run.huellas_del_origen[clave] = (0, 0)
            vigencia, constancia = self._vigencia(run, ruta)
            if constancia is not None and vigencia is not Vigencia.VIGENTE:
                run.a_rehacer[clave] = (vigencia, constancia)

    def _retirar_los_viejos(self, run: FolderRun, job: Job) -> None:
        """Saca del registro los documentos más viejos de la carpeta, ya terminados.

        Cada uno guardaba su informe entero -- grupos, páginas, revisión --, y
        con veinte mil PDF eran gigas de memoria y de lo que se le manda a la
        pantalla al conectarse. Su fila queda en los inventarios (la guarda la
        corrida) y en el Archivo; lo que sumaban para el panel, en
        ``retirados``.
        """
        run.terminados.append(job.id)
        limite = int(getattr(self._settings, "trabajos_en_memoria", 0) or 0)
        while limite and len(run.terminados) > limite:
            viejo = self._registry.get(run.terminados.popleft())
            if viejo is None or viejo.state in (JobState.QUEUED, JobState.RUNNING, JobState.PAUSED):
                continue
            _acumular(run.retirados, viejo)
            self._registry.remove(viejo.id)

    # -- los inventarios generales, de fondo ----------------------------------

    # -- la constancia de entrega ---------------------------------------------

