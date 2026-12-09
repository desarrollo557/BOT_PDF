"""Los generales de la corrida: el FUID general, el control, las métricas, el análisis y la auditoría al cerrar.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ...adapters.coordinacion_en_disco import CerrojoOcupado
from ...adapters.excel_inventory import (
    NOMBRE_DEL_CONTROL_DE_ENTREGA,
    NOMBRE_DEL_INVENTARIO_DE_PROCESOS,
)
from ...domain.garantia import Estado
from ..constancia import Constancia, Vigencia
from ..errores import explicar_fallo
from ..retomar import ControlDeUnLibro, Retomar
from ..rutas_del_equipo import al_operador
from . import modelo
from .actas import EntregaDeActas
from .modelo import (
    DECISION_SE_COMPARA,
    DECISION_YA_ENTREGADO,
    ESPERA_DEL_TURNO_A_MITAD,
    GENERALES_VECES_LO_QUE_DURAN,
    INDICES_REVISADOS_CADA,
    INVENTARIO_GENERAL_CADA,
    FolderRun,
    _now,
)
from .rutas import RutasDeLaCorrida

logger = logging.getLogger(__name__)


class GeneralesDeLaCorrida:
    """Lo que se escribe para toda la corrida, a mitad y al cerrar, y la auditoría de cierre."""

    def _pedir_generales(self, run: FolderRun) -> None:
        """Pide que se escriban los generales, sin esperarlos.

        Se escribían tras cada PDF y en el hilo que atiende la pantalla: con
        veinte mil PDF eso son veinte mil reescrituras de una planilla que
        crece, horas con el servicio sin contestar. Ahora los escribe una sola
        tarea de fondo, como mucho cada ``INVENTARIO_GENERAL_CADA`` segundos
        contados desde que terminó la escritura anterior, y una vez más al
        final con todo.
        """
        run.generales_pendientes = True
        if run.escritor is None or run.escritor.done():
            try:
                run.escritor = asyncio.get_running_loop().create_task(self._escribir_generales_luego(run))
            except RuntimeError:
                # Sin bucle -- desde un hilo, en una prueba --, al momento.
                self._escribir_todo_lo_general(run, a_mitad=True)

    def _aprender_al_cerrar(self, run: FolderRun) -> None:
        """Lanza el entrenamiento de los modelos con lo de esta corrida (``api/aprendizaje.py``). No espera ni lanza.

        Con la etapa de la auditoría de cierre: las costuras de una corrida que
        quedó dentro del margen son etiquetas buenas para el modelo de costuras.
        """
        from ..aprendizaje import disparar

        lanzado = disparar(self._settings, run.id, etapa=run.etapa)
        if lanzado is not None:
            self._avisar(
                run,
                "Aprendizaje automático: los modelos aprenden de esta corrida en segundo plano; "
                "lo que cambie se ve en la pantalla «Aprendizaje».",
            )

    async def _auditar_al_cerrar(self, run: FolderRun) -> None:
        """La auditoría de cierre: el cuadre del origen con el destino y la muestra de 100 PDF.

        Lo pidió el operador el 2026-11-05: que el bot, así como vigila cada PDF
        mientras procesa, lo haga también al terminar -- que lo de la fuente
        esté en el destino y que 100 PDF al azar se revisen otra vez con los
        patrones y el margen de error (ver ``api/auditoria.py``). Lo que la
        corrida nunca llegó a tomar -- una carpeta que no se dejó leer -- se
        procesa antes de cerrar. Nunca tumba la corrida: si no se puede hacer,
        se dice y lo entregado queda como está.
        """
        from ...domain.auditoria import TAMANO_DE_LA_MUESTRA
        from ..auditoria import (
            UNIDAD_FILAS,
            UNIDAD_PDF,
            auditar_la_muestra,
            auditar_las_filas,
            cuadrar,
            etapa_de,
            filas_candidatas,
        )

        semilla = int(time.time())
        run.auditoria = {"estado": "auditando", "fase": "cuadre", "hechos": 0, "total": 0, "semilla": semilla}
        self._publish(run)

        def avance_del_cuadre(hechos: int, total: int) -> None:
            run.auditoria = {**(run.auditoria or {}), "hechos": hechos, "total": total}
            self._publish(run)

        def avance_de_la_muestra(hechos: int, resultado) -> None:
            actual = run.auditoria or {}
            run.auditoria = {
                **actual,
                "hechos": hechos,
                "total": max(int(actual.get("total") or 0), hechos),
                "ultimo": resultado.as_dict(),
            }
            self._publish(run)

        def detener() -> bool:
            return not run.active

        try:
            comparacion, entregas = await asyncio.to_thread(
                cuadrar, self, run, detener=detener, avance=avance_del_cuadre
            )
            nunca = [falta for falta in comparacion["pdf_sin_entregar"] if not falta["intentado"]]
            if nunca and run.active:
                self._avisar(
                    run,
                    f"Al cerrar, faltaban {len(nunca)} PDF en el destino que la corrida no había tomado "
                    "(una carpeta que no se dejó leer, un listado cortado): se procesan antes de terminar.",
                )
                self._soltar_lo_nunca_intentado(run, nunca)
                await self._procesar_por_lotes(run)
                comparacion, entregas = await asyncio.to_thread(cuadrar, self, run, detener=detener)
            run.comparacion = comparacion
            self._cuadrar_con_la_garantia(run, comparacion)
            # Sin PDF cortados -- «Solo inventario» -- lo que se entregó son
            # filas, y la muestra es de filas: cada una contra sus páginas del
            # original (el operador, 2026-11-09: salía «muestra: 0 de 0»).
            # Por los PDF **entregados** (``documentos_entregados``), no por los
            # PDF del origen ya entregados (``pdf_entregados``): con éstos, una
            # corrida de «Solo inventario» con todo entregado nunca iba a la
            # muestra de filas -- ni las historias, ni el inventario de
            # Kingspan -- y salía la de PDF, sin ninguno que abrir (2026-11-10).
            filas = filas_candidatas(entregas) if not comparacion["documentos_entregados"] else {}
            de_filas = bool(filas)
            run.auditoria = {
                "estado": "auditando",
                "fase": "muestra",
                "unidad": UNIDAD_FILAS if de_filas else UNIDAD_PDF,
                "hechos": 0,
                "total": min(TAMANO_DE_LA_MUESTRA, len(filas) if de_filas else comparacion["pdf_entregados"]),
                "semilla": semilla,
            }
            self._publish(run)
            from ...application.consumo import Consumo

            # La IA que busca en el papel los datos dudosos -- y, desde el
            # 2026-11-10, las fechas dudosas de las dos muestras --, sólo si
            # la corrida se hizo con ella.
            consumo = Consumo()
            juez = self._juez_de_los_datos(run, consumo)
            if de_filas:
                muestra = await asyncio.to_thread(
                    auditar_las_filas,
                    self,
                    run,
                    entregas,
                    semilla=semilla,
                    juez=juez,
                    detener=detener,
                    avance=avance_de_la_muestra,
                )
            else:
                muestra = await asyncio.to_thread(
                    auditar_la_muestra,
                    self,
                    run,
                    entregas,
                    semilla=semilla,
                    juez=self._juez_de_la_auditoria(run),
                    juez_de_datos=juez,
                    detener=detener,
                    avance=avance_de_la_muestra,
                )
            # Lo que costó la IA de los datos en la auditoría, a la vista: se
            # paga por tokens y no se suma al de la corrida, que ya cerró.
            muestra["con_ia"] = juez is not None
            if juez is not None:
                muestra["consumo_ia"] = consumo.as_dict()
            run.etapa, run.etapa_detalle = etapa_de(comparacion, muestra)
            run.auditoria = {"estado": "hecha", "semilla": semilla, "muestra": muestra, "fecha": _now()}
            if run.etapa != "Terminado":
                self._avisar(run, f"Auditoría de cierre: {run.etapa} — {run.etapa_detalle}")
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - la auditoría nunca tumba la corrida
            logger.exception("la auditoría de cierre de %s falló", run.source)
            run.auditoria = {"estado": "no se pudo", "error": explicar_fallo(error), "semilla": semilla}
            self._avisar(
                run,
                f"La auditoría de cierre no se pudo hacer ({explicar_fallo(error)}). Lo entregado no cambia.",
            )
        self._publish(run)

    @staticmethod
    def _soltar_lo_nunca_intentado(run: FolderRun, nunca: list[dict]) -> None:
        """Lo que la auditoría de cierre halló sin entregar y sin intentar, fuera de lo ya visto (F5).

        El recorrido salta lo que está en ``run.seen``, y lo nunca intentado
        seguía ahí -- lo tomó otro equipo y no lo entregó, un «hecho» sin
        constancia --: el aviso decía «se procesan antes de terminar» y no se
        procesaba ninguno. Lo que la garantía ya tiene por cerrado -- lo que
        al retomar ya estaba completo -- no se suelta: se contaría dos veces.
        """
        for falta in nunca:
            relativa = str(falta.get("pdf") or "")
            if not relativa or run.garantia.estado(relativa) in (Estado.CERRADO, Estado.ORIGINAL_DISPUESTO):
                continue
            clave = str(run.source / relativa)
            run.seen.discard(clave)
            run.encolados.discard(clave)

    def _juez_de_la_auditoria(self, run: FolderRun):
        """La IA que decide las dudas de la muestra, sólo si la corrida se hizo con ella."""
        llave = getattr(self._settings, "mistral_api_key", None)
        if run.lectura not in ("mistral", "mistral-nombres") or not llave:
            return None
        from ...adapters.mistral_revisor import MistralJuezDeCosturas

        return MistralJuezDeCosturas(api_key=llave)

    def _juez_de_los_datos(self, run: FolderRun, consumo=None):
        """La IA que busca en el papel los datos dudosos de la muestra de filas, sólo si la corrida se hizo con ella.

        Con «Detener»: una vez detenida la corrida no se le pide nada más.
        """
        llave = getattr(self._settings, "mistral_api_key", None)
        if run.lectura not in ("mistral", "mistral-nombres") or not llave:
            return None
        from ...adapters.mistral_juez_de_datos import MistralJuezDeDatos
        from ...application.control import Cancelled

        def antes_de_pedir() -> None:
            if not run.active:
                raise Cancelled("la corrida se detuvo")

        return MistralJuezDeDatos(api_key=llave, consumo=consumo, antes_de_pedir=antes_de_pedir)

    async def _escribir_generales_luego(self, run: FolderRun) -> None:
        while run.generales_pendientes:
            cada = INVENTARIO_GENERAL_CADA if run.coordinacion is None else modelo.INVENTARIO_GENERAL_CADA_COMPARTIDA
            cada = max(cada, GENERALES_VECES_LO_QUE_DURAN * run.generales_duran)
            espera = cada - (time.monotonic() - run.generales_en)
            if run.generales_en and espera > 0:
                await asyncio.sleep(espera)
            run.generales_pendientes = False
            await asyncio.to_thread(self._escribir_todo_lo_general, run, a_mitad=True)

    async def _cerrar_generales(self, run: FolderRun) -> None:
        """La escritura final de los generales, con todo, al terminar la carpeta."""
        run.generales_pendientes = False
        escritor = run.escritor
        if escritor is not None and not escritor.done():
            escritor.cancel()
            try:
                await escritor
            except asyncio.CancelledError:
                pass
        await asyncio.to_thread(self._escribir_todo_lo_general, run)
        if run.task == "segment":
            # Las métricas y la evidencia de la extracción (2026-11-18), una
            # vez, de las constancias: un fallo aquí no tumba la corrida.
            await asyncio.to_thread(self._escribir_las_metricas, run)

    def _escribir_las_metricas(self, run: FolderRun) -> None:
        from ...application.metricas_de_la_extraccion import LaCorrida
        from ..metricas import escribir_la_auditoria, escribir_las_metricas

        try:
            escribir_las_metricas(run.destination)
        except Exception:  # noqa: BLE001 - la entrega ya está; las métricas se rehacen con su script
            logger.warning("no se pudieron escribir las métricas de la extracción", exc_info=True)
        # La auditoría de esta corrida sola (el operador, 2026-11-20: «por
        # proceso ejecutado»): sus PDF, lo que no tomaron y los que fallaron.
        try:
            corrida = LaCorrida(
                inicio=run.started_at,
                fin=run.finished_at or _now(),
                origen=str(run.source),
                destino=str(run.destination),
                encontrados=run.discovered,
                # Con varios equipos, la corrida es una sola: lo que procesaron
                # los demás cuenta aquí como procesado, no como ya entregado.
                procesados=run.processed + run.de_otros_equipos,
                ya_entregados=run.ya_entregados - run.de_otros_equipos,
                fallidos={**dict(run.fallidos), **run.fallidos_en_otro},
                operador=run.operator or "",
                dictamen=f"{run.etapa} — {run.etapa_detalle}".strip(" —") if run.etapa else "",
            )
            # Los trabajos de todos los equipos de la corrida: una sola auditoría.
            trabajos = [*run.job_ids, *run.trabajos_de_otros]
            if run.coordinacion is not None:
                try:
                    de_la_corrida, fallidos = run.coordinacion.lo_hecho_en_la_corrida()
                    trabajos = sorted({*trabajos, *de_la_corrida})
                    corrida = replace(
                        corrida,
                        # Desde que el primer equipo la empezó.
                        inicio=str((run.coordinacion.corrida or {}).get("creada") or corrida.inicio),
                        procesados=max(corrida.procesados, len(de_la_corrida)),
                        ya_entregados=max(0, corrida.ya_entregados),
                        fallidos={**fallidos, **corrida.fallidos},
                    )
                except OSError:
                    logger.warning("no se pudo leer lo hecho en la corrida compartida", exc_info=True)
            escribir_la_auditoria(run.destination, corrida, trabajos)
        except Exception:  # noqa: BLE001 - la entrega ya está
            logger.warning("no se pudo escribir la auditoría de la corrida", exc_info=True)

    def _escribir_todo_lo_general(
        self, run: FolderRun, *, a_mitad: bool = False, revisar_indices: bool | None = None
    ) -> None:
        """Los Excel generales de la raíz del destino.

        ``a_mitad``: los que se escriben mientras la carpeta corre. Con otros
        equipos sobre el mismo destino, sólo los escribe el principal
        (2026-11-27; si cae o se retira, quien le sigue), sin el índice
        general -- que mira el índice de cada NIC -- y sin esperar el turno más
        de ``ESPERA_DEL_TURNO_A_MITAD``. Los definitivos, con todo, los escribe
        el principal al cerrar la corrida.

        Antes los escribía el primero que tomaba el rol «generales», que nunca
        se soltaba: podía quedarse en un PC con pocos recursos, o en uno que ya
        no estaba. Ahora no hay rol: el principal escribe con el turno de los
        generales (``cerrojo("generales")``), como antes, y los demás ni lo piden.
        """
        coordinacion = run.coordinacion
        compartida = coordinacion is not None and not coordinacion.retirado
        # Los definitivos -- al cerrar, al detener -- miran en el disco cada índice.
        if revisar_indices is None:
            revisar_indices = not a_mitad or time.monotonic() - run.indices_revisados_en >= INDICES_REVISADOS_CADA
        # Con otros equipos, los Excel de la raíz de uno en uno entre todos:
        # dos reemplazando el mismo archivo a la vez lo dejarían roto.
        if compartida and (coordinacion.desplazado or coordinacion.por_que_no_vale() is not None):
            # Un equipo que volvió tarde no reescribe los generales que ya
            # cerró otro con todo: los dejaría con lo suyo y nada más.
            logger.warning("%s: no se reescriben los generales, la corrida compartida ya no es de este equipo", run.source)
            return
        # Con otros equipos vivos, los de a mitad son de uno solo; si este va solo
        # (el modo «auto» con un solo PC), como siempre: con el índice y el FUID.
        a_mitad = a_mitad and compartida and len(coordinacion.equipos_vivos()) > 1
        if a_mitad and not coordinacion.puede_entregar():
            # Con el latido propio atrasado, los demás pueden haberlo dado por
            # caído y tener ya otro principal.
            run.generales_en = time.monotonic()
            return
        if a_mitad and coordinacion.principal() not in (None, coordinacion.id):
            # Los escribe el principal: éste no pregunta por el turno y los
            # vuelve a pedir en su plazo, por si entretanto le toca serlo. Sin
            # principal -- con «Parar todos con calma», la manera de actualizar,
            # todos tienen orden y nadie lo es -- los escribe cualquiera, de uno
            # en uno con el turno «generales»: si no, nadie los escribía al
            # detenerse (2026-11-27).
            run.generales_en = time.monotonic()
            return
        turno = (
            coordinacion.cerrojo("generales", espera_maxima=ESPERA_DEL_TURNO_A_MITAD if a_mitad else 10 * 60.0)
            if compartida
            else contextlib.nullcontext()
        )
        try:
            with turno, run.cerrojo_generales:
                inicio = time.monotonic()
                self._escribir_control(run)
                self._escribir_generales(run, con_indice=not a_mitad, revisar_indices=revisar_indices)
                run.generales_en = time.monotonic()
                run.generales_duran = run.generales_en - inicio
        except CerrojoOcupado as error:
            # Se vuelven a pedir en su plazo, no en el acto: reintentarlo enseguida
            # eran otros diez minutos preguntando por el turno.
            run.generales_en = time.monotonic()
            if not a_mitad:
                self._avisar(run, f"Los Excel generales esperan su turno: {error}. Se vuelven a escribir luego.")

    async def _mirar_el_destino(
        self,
        run: FolderRun,
        path: Path,
        relativa: str,
        local: Path | None = None,
        mirada: tuple[Vigencia, Constancia | None] | None = None,
    ) -> tuple[ControlDeUnLibro, list[int] | None, bool]:
        """Qué hay de este PDF en el destino, y qué hacer: (control, páginas, seguir).

        ``páginas`` es ``None`` para procesarlo entero. ``seguir`` es falso
        cuando no hay nada que procesar: ya estaba completo, sólo se revisa, o
        no se pudo mirar. ``mirada`` es lo que ya dijo su constancia, si se
        miró antes de bajarlo de la red.
        """
        from ..retomar import conciliar_libro, que_hacer

        carpeta = self._output_dir(run, path)
        control = ControlDeUnLibro(pdf=relativa, carpeta=self._relativa_al_destino(run, carpeta))
        run.controles[relativa] = control
        if run.retomar == Retomar.FALTANTES:
            # Con la constancia de una entrega completa no hace falta leer el
            # libro página a página -- veinte segundos por libro desde la red --:
            # ya se sabe que está entero.
            vigencia, constancia = mirada or await asyncio.to_thread(self._vigencia, run, path)
            if vigencia is Vigencia.VIGENTE:
                relativa = str(self._relative(run, path))
                run.verificaciones[relativa] = (
                    DECISION_YA_ENTREGADO,
                    run.motivos.get(str(path), "la constancia y los archivos entregados siguen vigentes"),
                )
                control.accion = "ya estaba completo (constancia de entrega): no se volvió a leer"
                run.ya_entregados += 1
                self._contar_lo_ya_entregado(run, path, constancia)
                return control, None, False
            motivo = run.motivos.get(str(path))
            if motivo:
                run.verificaciones[str(self._relative(run, path))] = (DECISION_SE_COMPARA, motivo)
        try:
            # El libro se abre de su copia local si viene de la red.
            control.antes, control.ilegibles = await asyncio.to_thread(
                conciliar_libro, local or path, carpeta, run.huellas
            )
        except Exception as error:  # noqa: BLE001 - un PDF que no se deja mirar no tumba la carpeta
            logger.warning("no se pudo mirar el destino de %s", relativa, exc_info=True)
            control.error = f"no se pudo comparar con el destino: {explicar_fallo(error)}"
            run.failed += 1
            return control, None, False
        if run.retomar == Retomar.REVISAR:
            control.accion = "sólo se revisó"
            return control, None, False
        paginas, control.accion = que_hacer(control.antes)
        if paginas == []:
            run.ya_entregados += 1
            return control, None, False
        return control, paginas, True

    async def _comprobar_el_destino(
        self, run: FolderRun, path: Path, control: ControlDeUnLibro, local: Path | None = None
    ) -> None:
        """Vuelve a mirar el destino tras entregar: lo que dice el control es lo que hay."""
        from ..retomar import conciliar_libro

        try:
            control.despues, control.ilegibles = await asyncio.to_thread(
                conciliar_libro, local or path, self._output_dir(run, path), run.huellas
            )
        except Exception as error:  # noqa: BLE001 - la entrega ya está hecha
            logger.warning("no se pudo comprobar el destino de %s", control.pdf, exc_info=True)
            control.error = f"no se pudo comprobar la entrega: {explicar_fallo(error)}"

    def _escribir_control(self, run: FolderRun) -> None:
        """«00.CONTROL DE ENTREGA.xlsx» en la raíz del destino, al día. Que falle no deshace nada."""
        from ..retomar import escribir_control

        if run.retomar == Retomar.NO or not run.controles:
            return
        def escribir() -> None:
            # Bajo el cerrojo, sólo la copia de cada control; el Excel, fuera:
            # escribirlo en el destino con el cerrojo tomado paraba todas las
            # entregas del equipo mientras tanto (Excel #7, 2026-12-09). Los
            # generales van de uno en uno (``cerrojo_generales``).
            with run.cerrojo:
                controles = [replace(control) for control in run.controles.values()]
            ruta = escribir_control(
                controles,
                run.destination,
                origen=run.source.name or str(run.source),
                operador=run.operator,
            )
            if ruta is not None:
                run.control = str(ruta)

        self._escribir_general(run, NOMBRE_DEL_CONTROL_DE_ENTREGA, escribir)

    def _escribir_general(self, run: FolderRun, nombre: str, escribir: Callable[[], object]) -> None:
        """Escribe un Excel de la raíz; si no se deja, lo avisa en pantalla y sigue.

        Cada uno por su cuenta: el primero abierto en Excel se llevaba por
        delante a los demás, y el fallo quedaba sólo en el registro del
        servicio, donde el operador no mira (2026-10-27). Lo entregado de cada
        PDF ya está en el disco; el general se reescribe en la próxima pasada.
        """
        try:
            escribir()
        except Exception as error:  # noqa: BLE001 - lo entregado ya está en el disco
            logger.warning("no se pudo escribir «%s» de %s", nombre, run.source, exc_info=True)
            self._avisar(
                run,
                f"No se pudo actualizar «{nombre}» en el destino: {explicar_fallo(error)} "
                "Se vuelve a escribir solo mientras la carpeta siga; al terminar, si sigue sin "
                "estar al día, vuelva a lanzar la carpeta.",
            )

    def _escribir_generales(
        self, run: FolderRun, *, con_indice: bool = True, revisar_indices: bool = True
    ) -> None:
        """Los dos inventarios generales en la raíz del destino.

        Lo pidió el operador: dentro de la carpeta de cada PDF, el inventario de
        su habilidad; en la raíz, dos generales -- el de la habilidad (el Índice
        Electrónico de las cajas de correspondencia, una hoja por PDF; el FUID
        general de los libros de diplomas, una fila por diploma) y el del
        bot, una fila por cada PDF procesado --. Que fallen no deshace nada.

        De lo que guarda la corrida y no de los trabajos del registro: los
        viejos salen de él, y los ya entregados en otra corrida nunca entraron.
        Lo que se copia bajo el cerrojo es poco; la escritura va fuera, para no
        parar las entregas mientras se escribe.
        """
        from ...adapters.fuid_de_la_entrega import ruta_del_fuid
        from ...adapters.indice_electronico import NOMBRE_DEL_INDICE
        from ..indices import (
            NOMBRE_DEL_FUID_GENERAL,
            inventario_de_procesos_de,
            libro_de_indices_de,
        )

        with run.cerrojo:
            filas = list(run.procesos.values())
            indices = sorted(run.indices.items())
            # Antes de mirar el disco: un índice que se reescriba mientras
            # tanto sube de versión y se vuelve a leer la vez siguiente.
            versiones = dict(run.indices_version)
            carpetas_con_fuid = self._carpetas_con_fuid(run)
            analisis = self._filas_del_analisis(run)
            avisos = list(run.avisos)
            del_inventario = list(run.inventario_filas)
            # Lo medido de la red, para su sección en el inventario de procesos.
            red = run.resumen_de_la_red()
            # También el de una corrida anterior que ésta todavía no reescribió.
            de_las_subcarpetas = {Path(ruta) for ruta in run.inventarios_de_carpeta.values()} | {
                ruta_del_fuid(self._en_destino(run, carpeta)) for carpeta in run.filas_por_carpeta if carpeta
            }
        # Buscar cada FUID en el disco va fuera del cerrojo: con cientos de
        # libros, recorrer el destino cada 45 s paraba todas las entregas. Sin
        # el FUID de cada subcarpeta, que ya va en el general por sus filas:
        # leerlo además del disco las contaría dos veces.
        fuids = [(ruta, carpeta) for ruta, carpeta in self._fuids_en(carpetas_con_fuid) if ruta not in de_las_subcarpetas]
        self._escribir_general(
            run,
            NOMBRE_DEL_INVENTARIO_DE_PROCESOS,
            lambda: inventario_de_procesos_de(
                filas,
                run.destination,
                origen=run.source.name or str(run.source),
                clase_de_origen="Carpeta",
                operador=run.operator,
                red=red,
            ),
        )
        if con_indice:
            if indices:
                if revisar_indices:
                    run.indices_vistos.clear()
                self._escribir_general(
                    run,
                    NOMBRE_DEL_INDICE,
                    lambda: libro_de_indices_de(
                        indices,
                        run.destination,
                        lecturas=run.lecturas_de_indices,
                        vistos=run.indices_vistos,
                        versiones=versiones,
                    ),
                )
                if revisar_indices:
                    run.indices_revisados_en = time.monotonic()
            self._escribir_general(
                run, NOMBRE_DEL_FUID_GENERAL, lambda: self._escribir_el_fuid_general(run, fuids, del_inventario)
            )
        if run.tipo_documento == "kingspan":
            # El inventario oficial de Kingspan es un solo libro para toda
            # la entrega, no uno por UPD.
            from ..worker.kingspan import NOMBRE_DEL_GENERAL, inventario_general

            self._escribir_general(
                run,
                NOMBRE_DEL_GENERAL,
                lambda: inventario_general(run.destination, lecturas=run.lecturas_de_kingspan),
            )
        self._escribir_el_analisis(run, analisis, avisos)

    @staticmethod
    def _escribir_el_fuid_general(run: FolderRun, fuids: list[tuple[Path, str]], filas: list[dict]) -> None:
        """«00.FUID GENERAL.xlsx»: todas las filas de la corrida en un solo FUID.

        Las de cada habilidad -- actas, graduados, estudiantes, matrículas --
        en el orden de la carpeta, y detrás las de los libros de diplomas, que
        se leen de su FUID en el destino. Con la oficina de la carpeta en la
        cabecera. Es el inventario general que pidió el operador el 2026-10-29:
        el mismo FUID para cada carpeta.

        Va en la carpeta espejo de la elegida, uno por carpeta (ver
        ``_ruta_del_inventario``). Un estante de sólo libros de diplomas lo
        sigue dejando en la raíz del destino, donde lo dejaba siempre.
        """
        from ...adapters.fuid_de_la_entrega import filas_del_fuid
        from ...application.acta_consejo import inventario_de_la_carpeta
        from ..indices import fuid_general_de

        ordenadas = inventario_de_la_carpeta(filas) if filas else []
        ruta = fuid_general_de(
            fuids,
            RutasDeLaCorrida._en_destino(run, RutasDeLaCorrida._raiz(run)) if ordenadas else run.destination,
            lecturas=run.lecturas_de_fuid,
            otras=filas_del_fuid(ordenadas),
            # Sólo con filas de las demás habilidades: un estante de libros de
            # diplomas conserva la cabecera de sus FUID (Secretaría General),
            # aunque el nombre de la carpeta nombre una facultad.
            oficina=run.oficina if ordenadas else None,
        )
        if ruta is not None and ordenadas:
            run.inventario = str(ruta)
            # El general de actas de antes del 2026-11-11, en la misma carpeta.
            EntregaDeActas._retirar_el_de_actas(run, Path(ruta).parent)

    def _cuadrar_con_la_garantia(self, run: FolderRun, comparacion: dict) -> None:
        """Las dos fuentes de la entrega, una contra otra: el motor de la garantía y el relistado del origen.

        Margen mínimo, dos fuentes iguales: lo que el motor contó PDF a PDF
        tiene que ser lo que el cuadre encuentra al volver a listar. También
        con otros equipos: cada uno recorre el origen entero y cuenta como
        cerrado lo que entregaron los demás (``_contar_entregado_por_otro``).
        """
        from ..auditoria import comparar_con_el_motor

        diferencias = comparar_con_el_motor(run.garantia_al_cerrar(), comparacion)
        comparacion["garantia_no_cuadra"] = diferencias
        if diferencias:
            self._avisar(
                run,
                "La garantía de la entrega y el cuadre del cierre no dicen lo mismo: " + "; ".join(diferencias),
            )

    def _escribir_el_analisis(self, run: FolderRun, filas: list, avisos: list[str]) -> None:
        """«00.ANALISIS DE LA ENTREGA.xlsx» en la raíz del destino. Que falle no deshace nada."""
        from ...adapters.analisis_de_la_entrega import escribir_analisis

        try:
            ruta = escribir_analisis(
                run.destination,
                filas,
                origen=al_operador(run.source),
                fecha=datetime.now().strftime("%Y-%m-%d %H:%M"),
                avisos=avisos,
                # La auditoría de cierre, cuando ya se hizo (2026-11-05).
                comparacion=run.comparacion,
                muestra=(run.auditoria or {}).get("muestra"),
                # La garantía de la entrega: el cuadre por etapa (2026-12-09).
                garantia=run.garantia_al_cerrar(),
            )
            run.analisis = str(ruta)
        except Exception as error:  # noqa: BLE001 - lo entregado ya está en el disco
            logger.warning("no se pudo escribir el análisis de %s", run.source, exc_info=True)
            self._avisar(
                run,
                f"No se pudo escribir «00.ANALISIS DE LA ENTREGA.xlsx» en el destino "
                f"({run.destination}): {explicar_fallo(error)}. Cierre el archivo si está abierto "
                "y vuelva a lanzar la carpeta.",
            )

    def _filas_del_analisis(self, run: FolderRun) -> list:
        """Cada PDF de la corrida: qué se decidió al verificarlo, por qué, y qué pasó después.

        Lo pidió el operador el 2026-10-22: reconocer de un vistazo las carpetas y
        los PDF ya procesados y los que no. Se llama bajo ``run.cerrojo`` y sólo
        lee lo que la corrida ya guarda: ni el origen ni el destino.
        """
        from ...adapters.analisis_de_la_entrega import (
            CANCELADO,
            EN_PROCESO,
            FALLO,
            PENDIENTE,
            PROCESADO,
            REVISADO,
            YA_ENTREGADO,
            FilaDelAnalisis,
        )

        resultados = {
            "Ya entregado": YA_ENTREGADO,
            "Listo": PROCESADO,
            "Falló": FALLO,
            "Cancelado": CANCELADO,
        }
        en_curso = set(run.en_curso.values())
        en_cola = set(run.queue)
        fallidos = {str(self._relative(run, Path(ruta))): motivo for ruta, motivo in run.fallidos.items()}
        relanzar = "Vuelva a lanzar la carpeta: sólo se procesa lo que falte."
        filas = []
        for relativa in set(run.verificaciones) | set(run.procesos) | en_cola | en_curso | set(fallidos):
            decision, motivo = run.verificaciones.get(relativa, ("—", ""))
            proceso = run.procesos.get(relativa)
            control = run.controles.get(relativa)
            documentos = paginas = 0
            if relativa in en_curso:
                resultado, detalle = EN_PROCESO, "se está procesando ahora"
            elif proceso is not None:
                documentos, paginas = int(proceso.documentos or 0), int(proceso.paginas or 0)
                resultado = resultados.get(proceso.estado, PENDIENTE)
                partes = [f"en «{proceso.destino}»" if proceso.destino and resultado != FALLO else ""]
                if resultado == FALLO:
                    partes.append(proceso.observaciones or fallidos.get(relativa) or "sin detalle")
                    if not run.active:
                        partes.append(relanzar)
                elif proceso.estado == "Cancelado":
                    partes.append("lo canceló el operador")
                if getattr(proceso, "en_revision", 0):
                    partes.append(f"{proceso.en_revision} página(s) a revisión")
                detalle = "; ".join(parte for parte in partes if parte)
            elif relativa in fallidos:
                resultado = FALLO
                detalle = fallidos[relativa] + ("" if run.active else f"; {relanzar}")
            elif control is not None:
                if control.error:
                    resultado = FALLO
                elif run.retomar == Retomar.REVISAR:
                    resultado = REVISADO
                else:
                    resultado = YA_ENTREGADO
                detalle = control.error or control.accion or ""
            elif relativa in en_cola:
                resultado, detalle = PENDIENTE, "en la cola"
            else:
                resultado, detalle = PENDIENTE, "no se llegó a procesar en esta corrida"
            carpeta = Path(relativa).parent.as_posix()
            filas.append(
                FilaDelAnalisis(
                    carpeta="(raíz)" if carpeta == "." else carpeta,
                    pdf=Path(relativa).name,
                    verificacion=decision,
                    motivo=motivo,
                    resultado=resultado,
                    detalle=detalle,
                    documentos=documentos,
                    paginas=paginas,
                )
            )
        return filas

    @staticmethod
    def _carpetas_con_fuid(run: FolderRun) -> dict[str, Path]:
        """Las carpetas del destino con un libro de diplomas de esta corrida. Sólo memoria."""
        carpetas: dict[str, Path] = dict(run.carpetas_con_fuid)
        for control in run.controles.values():
            carpetas.setdefault(control.carpeta, RutasDeLaCorrida._en_destino(run, control.carpeta))
        return carpetas

    @staticmethod
    def _fuids_en(carpetas: dict[str, Path]) -> list[tuple[Path, str]]:
        """Los FUID de esas carpetas, tal como están en el destino.

        Del destino y no de los trabajos: al retomar, los libros que ya estaban
        completos no se procesan y su FUID sólo está ahí, y uno retomado a
        medias tiene ahí el suyo ya sumado a lo anterior. Mira el disco: se
        llama sin el cerrojo de la corrida.
        """
        from ..retomar import fuid_del_libro

        planillas = []
        for relativa in sorted(carpetas, key=str.lower):
            fuid = fuid_del_libro(carpetas[relativa])
            if fuid is not None:
                planillas.append((fuid, relativa))
        return planillas
