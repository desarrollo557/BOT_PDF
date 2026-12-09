"""La corrida compartida entre equipos: unirse, reclamar cada PDF, la segunda pasada, esperar el cierre y las órdenes de parar.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from ...adapters import red_smb
from ...adapters.coordinacion_en_disco import ReclamoPerdido
from ...application.coordinacion import (
    CORRIDA_TERMINADA,
    MODOS_DE_PARAR,
    NO_ES_COMPARTIDA,
    NO_ESTA_EN_LA_CORRIDA,
    OrdenNoPermitida,
    equipo_en_palabras,
    por_que_no_se_puede_parar,
    resumen_de_la_corrida_sola,
    resumen_de_los_equipos,
)
from .. import constancia as constancias
from ..constancia import Constancia, Vigencia
from ..errores import explicar_fallo
from ..jobs import JobState
from ..retomar import Retomar
from .listados import _EsperaSinAvance, _lo_que_cambia
from .modelo import (
    _SIN_MIRAR,
    DECISION_YA_ENTREGADO,
    EquipoNoEncontrado,
    FolderError,
    FolderRun,
    RunState,
    _now,
)

logger = logging.getLogger(__name__)


class CoordinacionDeLaCorrida:
    """Lo que la corrida hace con los demás equipos sobre el mismo destino."""

    def _retirarse(self, run: FolderRun) -> None:
        coordinacion = run.coordinacion
        if coordinacion is None or coordinacion.retirado:
            return
        try:
            coordinacion.estado = "terminado"
            for reclamo in list(run.reclamos.values()):
                coordinacion.soltar(reclamo)
            run.reclamos.clear()
            coordinacion.parar()
        except Exception:  # noqa: BLE001 - retirarse nunca tumba la corrida
            logger.warning("no se pudo retirar de la corrida compartida de %s", run.destination, exc_info=True)

    def _unirse_a_la_corrida(self, run: FolderRun, abandonada: threading.Event | None = None) -> None:
        """Se une a la corrida de los demás equipos sobre este destino, o la empieza.

        Las opciones y la versión del bot tienen que ser las de la corrida: si
        no, se rechaza con la diferencia en palabras, porque la mitad de la
        carpeta saldría con otras reglas. Si el destino no deja coordinarse
        -- no garantiza la creación exclusiva --, con ``auto`` sigue sola y lo
        avisa; con ``si``, no corre.

        ``abandonada``: quien esperaba esta unión ya no la espera (tardó más que
        ``ESPERA_DE_LA_UNION``): si al final se une, se retira en el acto.
        """
        from ...adapters import recursos_del_equipo
        from ...adapters.coordinacion_en_disco import (
            Coordinacion,
            CoordinacionRechazada,
            DestinoNoCompartible,
        )
        from ..corrida_compartida import modo, opciones_de, version_del_bot

        if modo() == "no" or run.retomar in (Retomar.FALTANTES, Retomar.REVISAR):
            return
        ritmo = {
            clave: valor
            for clave, valor in (
                ("latido", self.SEGUNDOS_DEL_LATIDO),
                ("caido", self.SEGUNDOS_PARA_DARLO_POR_CAIDO),
            )
            if valor is not None
        }
        # Los recursos de este PC en su latido (2026-11-27), con su propio
        # medidor de CPU. El disco: el C: del equipo en Docker, o si no, el de
        # la carpeta de datos del bot (la de sus «outputs»).
        medir_recursos = partial(
            recursos_del_equipo.medir,
            self._settings.output_dir.parent,
            cpu=recursos_del_equipo.MedidorDeCpu(),
        )
        coordinacion = Coordinacion(
            run.destination, version=version_del_bot(), medir_recursos=medir_recursos, **ritmo
        )
        # Si lo suyo avanza, en su latido (2026-11-28): los que lo esperan no
        # cierran sin él mientras un libro largo sigue leyéndose.
        coordinacion.medir_el_avance = partial(self._sin_avance_de_lo_suyo, run)
        try:
            corrida = coordinacion.unirse(opciones_de(run), origen=run.source.name or str(run.source))
        except DestinoNoCompartible as error:
            if modo() == "si":
                raise FolderError(str(error)) from None
            self._avisar(run, f"{error} Esta corrida sigue sola, sin repartir con otros equipos.")
            return
        except CoordinacionRechazada as error:
            raise FolderError(str(error)) from None
        if not run.active or (abandonada is not None and abandonada.is_set()):
            # Se detuvo mientras se unía («Detener», o una orden recibida en la
            # unión): unirse tarda de segundos a minutos. Se retira ya; si no,
            # quedaba latiendo «procesando» sin nadie que la parara, y el que
            # cierra la esperaba para siempre (2026-11-26). Lo mismo si la
            # corrida dejó de esperar la unión y siguió sola (2026-11-28).
            coordinacion.parar()
            return
        run.coordinacion = coordinacion
        # La orden de parar que otro equipo deja para éste desde el monitoreo
        # (2026-11-26): llega al hilo de la mirada y se cumple en el bucle. Se
        # conecta ya unida, y la que llegó durante la unión -- la mirada ya
        # corría y la guardó en ``orden`` -- se cumple ahora: no se avisa dos
        # veces, y ``_obedecer`` es idempotente si coincide con la del aviso.
        recibir = self._al_recibir_orden(run.id)
        coordinacion.al_recibir_orden = recibir
        if coordinacion.orden is not None:
            recibir(dict(coordinacion.orden))
        otros = len(coordinacion.equipos_vivos()) - 1
        run.compartida = (
            f"Corrida compartida {corrida['id']} (la empezó {corrida.get('creada_por')}); "
            f"este equipo es {coordinacion.id}"
            + (f", con {otros} equipo(s) más" if otros > 0 else "")
        )
        self._avisar(run, run.compartida)

    #: Lo más que se espera la unión a la corrida compartida: dentro espera hasta
    #: cinco minutos el turno de la corrida (``Coordinacion.unirse``).
    ESPERA_DE_LA_UNION = 10 * 60.0

    #: Y lo que se lee del origen antes del primer PDF (los Excel del cliente).
    ESPERA_DE_LOS_DATOS_DEL_ORIGEN = 5 * 60.0

    async def _unirse_con_tope(self, run: FolderRun) -> None:
        """``_unirse_a_la_corrida`` con tope (2026-11-28): un destino que no contesta no deja la corrida sin empezar.

        Pasado ``ESPERA_DE_LA_UNION``, como con un destino que no deja
        coordinarse: con ``auto`` sigue sola y lo avisa; con ``si``, no corre. Si
        la unión acaba llegando, se retira en el acto (``abandonada``).
        """
        from ..corrida_compartida import modo

        abandonada = threading.Event()
        uniendo = asyncio.ensure_future(asyncio.to_thread(self._unirse_a_la_corrida, run, abandonada))
        hecho, _ = await asyncio.wait({uniendo}, timeout=self.ESPERA_DE_LA_UNION)
        if hecho:
            uniendo.result()
            return
        abandonada.set()
        uniendo.add_done_callback(lambda tarea: tarea.cancelled() or tarea.exception())
        minutos = self.ESPERA_DE_LA_UNION / 60
        if modo() == "si":
            raise FolderError(
                f"El destino no contestó en {minutos:.0f} min al unirse a la corrida compartida. "
                "Revise la red y vuelva a lanzar la carpeta."
            )
        self._avisar(
            run,
            f"El destino no contestó en {minutos:.0f} min al unirse a la corrida compartida. "
            "Esta corrida sigue sola, sin repartir con otros equipos.",
        )

    async def _dato_del_origen(self, run: FolderRun, leer: Callable[[], object], que: str, sin_el: object) -> object:
        """Lo que ``leer`` saca del origen antes del primer PDF, o ``sin_el`` si tarda más que el tope (2026-11-28).

        Son datos para las filas y las cabeceras, no para entregar: sin ellos
        la corrida sigue, y se avisa. El hilo que no vuelve se abandona.
        """
        leyendo = asyncio.ensure_future(asyncio.to_thread(leer))
        hecho, _ = await asyncio.wait({leyendo}, timeout=self.ESPERA_DE_LOS_DATOS_DEL_ORIGEN)
        if hecho:
            return leyendo.result()
        leyendo.add_done_callback(lambda tarea: tarea.cancelled() or tarea.exception())
        self._avisar(
            run,
            f"No se pudo leer {que} del origen en {self.ESPERA_DE_LOS_DATOS_DEL_ORIGEN / 60:.0f} min "
            "(la red no contesta): la corrida sigue sin ese dato.",
        )
        return sin_el

    def _dejar_escrito_al_detener(self, run: FolderRun) -> None:
        """Lo inventariado hasta aquí, escrito: detener a la mitad no pierde lo leído.

        Con otros equipos, como a mitad de corrida: los generales los escribe
        sólo el principal (2026-11-27) -- uno que no lo es y se detiene no los
        toca --, y los definitivos el principal que cierre.
        """
        self._escribir_inventario_de_actas(run)
        self._escribir_todo_lo_general(run, a_mitad=run.coordinacion is not None, revisar_indices=True)
        self._write_manifest(run)
        self._limpiar_las_copias(run)

    #: Cada cuánto se mira lo que tienen en curso los otros equipos.
    ESPERA_DE_LOS_OTROS = 5.0

    #: El latido de este equipo y cuánto sin él para darlo por caído (las
    #: pruebas los acortan; ver ``application.coordinacion``).
    SEGUNDOS_DEL_LATIDO: float | None = None

    SEGUNDOS_PARA_DARLO_POR_CAIDO: float | None = None

    def _turno_de(self, run: FolderRun, carpeta: Path):
        """El turno de una carpeta del destino entre todos los equipos (o nada, si va solo).

        Entregar, dejar la constancia y ordenar la carpeta del NIC se hacen con
        él: dos equipos con UPD del mismo NIC no renumeran a la vez.
        """
        coordinacion = run.coordinacion
        if coordinacion is None:
            return contextlib.nullcontext()
        try:
            nombre = carpeta.relative_to(run.destination).as_posix()
        except ValueError:
            nombre = str(carpeta)
        return coordinacion.cerrojo(f"carpeta:{nombre}", cancelado=lambda: not run.active)

    @staticmethod
    def _confirmar(run: FolderRun, origin: Path) -> None:
        """La barrera antes de entregar: el PDF sigue siendo de este equipo.

        Sin su reclamo en memoria -- ya se soltó, o la corrida se detuvo -- no
        se entrega: una entrega en un hilo que siguió tras «Detener» esperaba
        el turno de la carpeta y, al tenerlo, pisaba la que otro equipo ya
        había dejado completa (2026-11-25, cuatro equipos con uno detenido).
        """
        if run.coordinacion is None:
            return
        reclamo = run.reclamos.get(str(origin))
        if reclamo is None or not run.active:
            raise ReclamoPerdido(f"este equipo ya no tiene «{origin.name}»: no lo entrega")
        run.coordinacion.confirmar(reclamo)

    def _tomar_el_pdf(self, run: FolderRun, path: Path, relativa: str) -> tuple[bool, bool]:
        """Reclama el PDF para este equipo. Devuelve (procesarlo, hay_que_pedir_generales).

        Si lo tiene otro equipo vivo, se espera al final; si otro ya lo entregó
        en esta corrida, se cuenta como entregado; si falló en otro, se anota y
        no se paga otra vez aquí (lo reintenta el suyo). Tomado, se vuelve a
        mirar su constancia: entretanto pudo entregarlo otro.
        """
        from ...adapters.coordinacion_en_disco import AQUI, Ajeno

        coordinacion = run.coordinacion
        motivo = coordinacion.por_que_no_vale()
        if motivo is not None:
            # Este equipo volvió tarde (colgado, o la red caída): otros empezaron
            # otra corrida o cerraron ésta. No toma nada más: se para con el
            # motivo, y relanzarlo lo une a la corrida en marcha.
            if run.active:
                run.state = RunState.FAILED
                run.error = f"Este equipo ya no está en la corrida compartida: {motivo}. Vuelva a lanzar la carpeta."
                run.finished_at = _now()
            return False, False
        resultado = coordinacion.reclamar(relativa)
        if isinstance(resultado, Ajeno):
            if resultado.estado == AQUI:
                # Ya lo tiene otro trabajador de este mismo equipo: él lo entrega.
                return False, False
            if resultado.estado == "hecho":
                return False, self._entregado_por_otro(run, path, resultado.equipo)
            run.ajenos[str(path)] = resultado.equipo
            return False, False
        fallo = coordinacion.fallo_de(relativa)
        if fallo is not None and str(path) not in run.de_caidos:
            coordinacion.soltar(resultado)
            run.fallidos_en_otro[relativa] = f"{fallo.equipo}: {fallo.error}"
            return False, False
        run.reclamos[str(path)] = resultado
        if run.retomar == Retomar.NO:
            vigencia, constancia = self._vigencia(run, path)
            if vigencia is Vigencia.VIGENTE:
                # Lo entregó otro equipo (o una corrida de antes) mientras éste lo
                # tenía en la cola: se cuenta y se marca hecho para los demás.
                coordinacion.terminar(resultado)
                run.reclamos.pop(str(path), None)
                return False, self._entregado_por_otro(run, path, "otro equipo", constancia=constancia)
            if constancia is not None and vigencia in (Vigencia.INCOMPLETA, Vigencia.ORIGEN_CAMBIADO):
                run.a_rehacer[str(path)] = (vigencia, constancia)
        return True, False

    def _entregado_por_otro(
        self, run: FolderRun, path: Path, equipo: str, *, constancia: Constancia | None = None
    ) -> bool:
        """Lo que entregó otro equipo, contado aquí como ya entregado. Dice si cambió algo."""
        clave = str(path)
        if clave in run.contados_de_otro:
            return False
        if constancia is None:
            # Lo que lee el destino, fuera del cerrojo de la corrida.
            vigencia, constancia = self._vigencia(run, path)
            if vigencia is not Vigencia.VIGENTE:
                # Su reclamo dice «hecho» pero la constancia todavía no: un
                # destino lento. Se vuelve a mirar en la espera.
                run.ajenos[clave] = equipo
                return False
        # Su memoria, con el cerrojo de la corrida (se llama desde hilos, y el
        # escritor de los generales la copia desde otro).
        with run.cerrojo:
            return self._contar_entregado_por_otro(run, path, equipo, constancia)

    def _contar_entregado_por_otro(self, run: FolderRun, path: Path, equipo: str, constancia: Constancia | None) -> bool:
        clave = str(path)
        if clave in run.contados_de_otro:
            return False
        run.contados_de_otro.add(clave)
        run.seen.add(clave)
        # Cerrado para la garantía de este equipo: si no, quedaba «pendiente»
        # y la corrida compartida salía «con faltantes» sin faltar nada.
        paginas = (constancia.proceso or {}).get("paginas") if constancia is not None else None
        run.garantia.ya_entregado(str(self._relative(run, path)), paginas if isinstance(paginas, int) else None)
        run.ajenos.pop(clave, None)
        run.ya_entregados += 1
        run.de_otros_equipos += 1
        if constancia is not None and constancia.job_id:
            run.trabajos_de_otros.append(constancia.job_id)
        self._anotar_la_verificacion(
            run, str(self._relative(run, path)), DECISION_YA_ENTREGADO, f"lo entregó el equipo {equipo} en esta corrida"
        )
        self._contar_lo_ya_entregado(run, path, constancia)
        return True

    def _mirar_los_ajenos(self, run: FolderRun) -> tuple[list[Path], bool]:
        """Cómo van los PDF que tenían otros equipos: los libres se rehacen aquí."""
        coordinacion = run.coordinacion
        libres: list[Path] = []
        contados = False
        for clave in list(run.ajenos):
            path = Path(clave)
            relativa = str(self._relative(run, path))
            estado = coordinacion.estado_de(relativa)
            if estado is None:
                # Libre: su equipo cayó o lo soltó sin entregarlo. Lo hace éste.
                run.ajenos.pop(clave, None)
                libres.append(path)
            elif estado.estado == "hecho":
                contados = self._entregado_por_otro(run, path, estado.equipo) or contados
            elif estado.estado == "falló":
                run.ajenos.pop(clave, None)
                run.fallidos_en_otro[relativa] = f"{estado.equipo}: {estado.error}"
        if libres:
            for path in libres:
                run.seen.discard(str(path))
                run.segunda_pasada.add(str(path))
                run.de_caidos.add(str(path))
            self._preparar_otra_vuelta(run, libres)
        return libres, contados

    def _para_la_segunda_pasada(self, run: FolderRun, path: Path) -> bool:
        """Si el PDF es de una carpeta que en la primera pasada le toca a otro equipo vivo.

        Cada carpeta NIC tiene un equipo preferido (``equipo_preferido``): así
        los UPD de un NIC caen en el mismo equipo, y dos equipos no se disputan
        cada PDF de la cola. Sólo ordena: el reclamo es lo que garantiza que
        cada PDF lo haga uno.
        """
        coordinacion = run.coordinacion
        if coordinacion is None or str(path) in run.segunda_pasada:
            return False
        return not coordinacion.me_toca_primero(str(self._relative(run, path)))

    async def _esperar_a_los_otros_equipos(self, run: FolderRun) -> bool:
        """Espera lo que otros equipos tienen en curso; toma lo de los caídos. Dice si procesó algo.

        Con tope (2026-11-28): si nada cambia -- ni un PDF de ellos termina, ni
        su latido dice que lo suyo avanza -- en ``_tope_de_la_compartida``, se
        deja de esperar y se cierra con la lista de lo que siguen teniendo.
        """
        hubo = False
        espera = _EsperaSinAvance(self._tope_de_la_compartida())
        while run.active and run.ajenos:
            libres, contados = await asyncio.to_thread(self._mirar_los_ajenos, run)
            if contados:
                self._pedir_generales(run)
            if libres:
                hubo = True
                run.queue = [str(self._relative(run, path)) for path in libres]
                await self._consumir_en_paralelo(run, libres)
                continue
            if run.ajenos:
                if espera.vencida((frozenset(run.ajenos), self._foto_de_los_otros(run)), avanza=self._otros_avanzan(run)):
                    self._dejar_de_esperar_a_los_otros(run, espera.tope)
                    break
                run.etapa = "Esperando a otros equipos"
                run.etapa_detalle = f"{len(run.ajenos)} PDF en curso en otros equipos"
                self._publish(run)
                await asyncio.sleep(self.ESPERA_DE_LOS_OTROS)
        if run.etapa == "Esperando a otros equipos":
            run.etapa, run.etapa_detalle = "", ""
        return hubo

    #: Cuántos reclamos o constancias de otros equipos se miran a la vez.
    MIRAR_A_LA_VEZ = 8

    def _clasificar_la_segunda_pasada(self, run: FolderRun, segunda: list[Path]) -> list[Path]:
        """De los PDF de la segunda pasada, los que de verdad hay que procesar aquí.

        Se mira el reclamo de cada uno, varios a la vez y sin la fila de los
        reclamos: lo entregado por otro equipo se cuenta (su constancia la lee
        sólo el que cierra, ``_completar_lo_de_los_otros``), lo que otro tiene en
        curso se espera al final, lo que falló en otro no se paga otra vez aquí,
        y lo libre o de un caído vuelve a la cola.
        """
        coordinacion = run.coordinacion

        def mirar(path: Path):
            try:
                return coordinacion.estado_de(str(self._relative(run, path)))
            except Exception:  # noqa: BLE001 - sin poder mirarlo, lo decide su reclamo al tomarlo
                return _SIN_MIRAR

        with ThreadPoolExecutor(max_workers=self.MIRAR_A_LA_VEZ, thread_name_prefix="segunda-pasada") as hilos:
            estados = list(hilos.map(mirar, segunda))
        quedan: list[Path] = []
        contados = 0
        # La memoria de la corrida, con su cerrojo: el escritor de los generales
        # la copia desde otro hilo.
        with run.cerrojo:
            for path, estado in zip(segunda, estados, strict=True):
                relativa = str(self._relative(run, path))
                if estado is _SIN_MIRAR or estado is None:
                    quedan.append(path)
                elif estado.estado == "hecho":
                    if self._contar_como_de_otro(run, path, estado.equipo):
                        contados += 1
                elif estado.estado == "falló":
                    run.seen.add(str(path))
                    run.fallidos_en_otro[relativa] = f"{estado.equipo}: {estado.error}"
                else:
                    run.seen.add(str(path))
                    run.ajenos[str(path)] = estado.equipo
        if contados:
            logger.info("segunda pasada: %d PDF ya entregados por otros equipos", contados)
        return quedan

    def _contar_como_de_otro(self, run: FolderRun, path: Path, equipo: str) -> bool:
        """Lo que entregó otro equipo, contado por su reclamo «hecho» y sin leer su constancia todavía."""
        clave = str(path)
        if clave in run.contados_de_otro:
            return False
        run.contados_de_otro.add(clave)
        run.contados_sin_constancia.add(clave)
        run.seen.add(clave)
        run.garantia.ya_entregado(str(self._relative(run, path)))
        run.ajenos.pop(clave, None)
        run.ya_entregados += 1
        run.de_otros_equipos += 1
        self._anotar_la_verificacion(
            run, str(self._relative(run, path)), DECISION_YA_ENTREGADO, f"lo entregó el equipo {equipo} en esta corrida"
        )
        return True

    def _completar_lo_de_los_otros(self, run: FolderRun) -> bool:
        """El que cierra lee la constancia de lo que los demás entregaron y se contó sin ella.

        Una sola vez, en un solo equipo y varias a la vez: así los Excel
        generales finales llevan la fila de cada PDF de la corrida, y la
        auditoría su trabajo. Dice si sumó algo.
        """
        pendientes = sorted(run.contados_sin_constancia)
        if not pendientes:
            return False

        def leer(clave: str):
            # Donde la busca la verificación (``_vigencia``): la suya, la de sus
            # actas en el espejo y, en la entrega plana, la de su subcarpeta de antes.
            path = Path(clave)
            rutas = [
                self._ruta_de_la_constancia(run, path, actas=False),
                self._ruta_de_la_constancia(run, path, actas=True),
            ]
            if self._plana(run):
                rutas.append(self._entrega_de_antes(run, path) / constancias.NOMBRE)
            for ruta in rutas:
                try:
                    constancia = constancias.leer(ruta)
                except Exception:  # noqa: BLE001 - sin su constancia, su fila sale sin detalle
                    constancia = None
                if constancia is not None:
                    return constancia
            return None

        with ThreadPoolExecutor(max_workers=self.MIRAR_A_LA_VEZ, thread_name_prefix="lo-de-los-otros") as hilos:
            leidas = list(hilos.map(leer, pendientes))
        with run.cerrojo:
            for clave, constancia in zip(pendientes, leidas, strict=True):
                run.contados_sin_constancia.discard(clave)
                if constancia is not None and constancia.job_id:
                    run.trabajos_de_otros.append(constancia.job_id)
                self._contar_lo_ya_entregado(run, Path(clave), constancia)
        return True

    async def _esperar_el_cierre(self, run: FolderRun) -> bool:
        """Si este equipo cierra la corrida compartida: el principal, y espera a los demás.

        El operador, 2026-11-27: el principal -- el primero en lanzar, que
        «deberá tener más capacidad de recursos» -- hace las tareas pesadas.
        Hasta entonces cerraba el primero que acababa. Uno que no es el
        principal termina su parte, lo dice y se retira, como hacía el que no
        tomaba el rol. Si el principal se cae o se retira sin cerrar, el
        siguiente de la sucesión (``principal_de``) que llega aquí cierra: el
        rol de un caído o de un retirado se hereda (``tomar_rol``). Si ya no
        queda nadie para cerrar, relanzar la carpeta empieza una corrida nueva
        que cierra.
        """
        coordinacion = run.coordinacion
        if run.parando is not None:
            # Con la orden de «Parar con calma» no cierra (2026-11-26): la
            # auditoría y los generales finales los hace otro equipo. Lo suyo
            # ya se vació, así que se detiene aquí, y la cancelación de
            # «Detener» llega en la espera, no a mitad de escribir un Excel.
            while run.active and not self._parar_si_se_vacio(run):
                await asyncio.sleep(self.ESPERA_AL_VACIARSE)
            await asyncio.sleep(0)
            return False
        try:
            # Una mirada ahora y no la foto de hace un latido: un principal que
            # se acaba de retirar seguiría vivo en ella, y éste se iría
            # dejándole el cierre a nadie.
            await asyncio.to_thread(coordinacion.mirar_ahora)
        except Exception:  # noqa: BLE001 - sin poder mirar, decide la última foto
            logger.warning("no se pudo mirar a los demás equipos antes del cierre", exc_info=True)
        # Uno que no es el principal no se retira hasta que el principal empiece
        # a cerrar: si se fueran todos y el principal se cayera o se detuviera
        # en su última vuelta, nadie cerraría (lo encontró la revisión,
        # 2026-11-27). Mientras espera no trabaja; si el principal desaparece, la
        # sucesión lo nombra a él y cierra él. Y si el principal sigue vivo pero
        # nada suyo cambia en ``_tope_de_la_compartida`` -- colgado --, cierra
        # éste (2026-11-28): el rol de cerrar es de uno solo (``tomar_rol``).
        espera = _EsperaSinAvance(self._tope_de_la_compartida())
        while True:
            principal = coordinacion.principal()
            if principal is None or principal == coordinacion.id:
                break
            del_principal = coordinacion.latidos().get(principal) or {}
            if espera.vencida(_lo_que_cambia(principal, del_principal), avanza=self._avanza(del_principal)):
                self._avisar(
                    run,
                    f"El principal {equipo_en_palabras(principal)} lleva {espera.tope / 60:.0f} min sin avanzar "
                    "ni empezar a cerrar: cierra la corrida este equipo.",
                )
                break
            if del_principal.get("estado") == "cerrando":
                # Antes de decir «cerrando»: éste no cierra, y en la lista de
                # equipos no tiene que salir como el que cierra.
                self._avisar(
                    run,
                    f"Este equipo terminó su parte. La corrida la cierra el principal "
                    f"{equipo_en_palabras(principal)}: la auditoría y los Excel generales finales.",
                )
                return False
            if not run.active or run.parando is not None:
                return False
            run.etapa = "Esperando al principal"
            run.etapa_detalle = (
                f"el principal {equipo_en_palabras(principal)} cierra la corrida; "
                "este equipo espera por si no pudiera"
            )
            self._publish(run)
            await asyncio.sleep(self.ESPERA_DE_LOS_OTROS)
            try:
                await asyncio.to_thread(coordinacion.mirar_ahora)
            except Exception:  # noqa: BLE001 - sin poder mirar, decide la última foto
                logger.debug("no se pudo mirar a los demás equipos esperando al principal", exc_info=True)
        if run.etapa == "Esperando al principal":
            run.etapa, run.etapa_detalle = "", ""
        coordinacion.estado = "cerrando"
        if not await asyncio.to_thread(coordinacion.tomar_rol, "cierre"):
            self._avisar(run, "Este equipo terminó su parte; la auditoría y los Excel generales los cierra otro equipo.")
            return False
        espera = _EsperaSinAvance(self._tope_de_la_compartida())
        while run.active and not await asyncio.to_thread(coordinacion.los_demas_terminaron):
            if espera.vencida(self._foto_de_los_otros(run), avanza=self._otros_avanzan(run)):
                # Colgados, o el destino sin dejarse leer (2026-11-28): se cierra
                # con lo que hay y se dice quién quedaba. Lo entregado está en el
                # disco; lo que no, se procesa al relanzar la carpeta.
                self._avisar(run, self._quienes_siguen(run, espera.tope))
                break
            run.etapa = "Esperando a otros equipos"
            run.etapa_detalle = "este equipo cierra la corrida cuando los demás terminen"
            self._publish(run)
            await asyncio.sleep(self.ESPERA_DE_LOS_OTROS)
        # Lo que falló en otro equipo y su reintento sí entregó.
        contados = await asyncio.to_thread(self._recontar_lo_de_los_otros, run)
        # Y la constancia de lo que los demás entregaron, para los generales finales.
        contados = await asyncio.to_thread(self._completar_lo_de_los_otros, run) or contados
        if contados:
            self._pedir_generales(run)
        if run.etapa == "Esperando a otros equipos":
            run.etapa, run.etapa_detalle = "", ""
        return True

    #: Lo más que se espera a otros equipos sin que nada cambie; ``None``: el de
    #: los ajustes (``_tope_de_la_compartida``). Las pruebas lo acortan.
    TOPE_DE_LA_COMPARTIDA: float | None = None

    def _tope_de_la_compartida(self) -> float:
        """Dos veces el tope sin avance de un documento más la espera máxima del turno de una carpeta.

        Un PDF de otro equipo que no avanza lo corta su vigilante en
        ``minutos_sin_avance``, y una entrega espera su turno como mucho
        ``ESPERA_MAXIMA_DEL_CERROJO``: pasado eso sin que nada cambie, nadie
        está trabajando en él.
        """
        if self.TOPE_DE_LA_COMPARTIDA is not None:
            return self.TOPE_DE_LA_COMPARTIDA
        from ...adapters.coordinacion_en_disco import ESPERA_MAXIMA_DEL_CERROJO

        minutos = float(getattr(self._settings, "minutos_sin_avance", 0) or 0) or 20.0
        return 2 * minutos * 60 + ESPERA_MAXIMA_DEL_CERROJO

    def _avanza(self, latido: Mapping[str, object]) -> bool:
        """Si el latido de un equipo dice que lo suyo avanza: un documento suyo dio noticias hace poco."""
        sin_avance = latido.get("sin_avance")
        if not isinstance(sin_avance, int | float):
            return False
        limite = float(getattr(self._settings, "minutos_sin_avance", 0) or 0) or 20.0
        return float(sin_avance) < limite * 60

    def _otros_avanzan(self, run: FolderRun) -> bool:
        """Si algún otro equipo vivo de la corrida dice que lo suyo avanza (sin leer el disco)."""
        coordinacion = run.coordinacion
        return any(
            datos.get("vivo") and self._avanza(datos)
            for id_, datos in coordinacion.latidos().items()
            if id_ != coordinacion.id
        )

    @staticmethod
    def _foto_de_los_otros(run: FolderRun) -> tuple:
        """Lo que cambia cuando otro equipo trabaja: lo hecho, lo que tiene en curso y su estado."""
        coordinacion = run.coordinacion
        return tuple(
            sorted(
                _lo_que_cambia(id_, datos)
                for id_, datos in coordinacion.latidos().items()
                if id_ != coordinacion.id and datos.get("vivo")
            )
        )

    def _dejar_de_esperar_a_los_otros(self, run: FolderRun, tope: float) -> None:
        """Los PDF que otros equipos tienen sin avanzar pasan a fallidos en otro equipo, con su lista en los avisos."""
        pendientes = sorted((str(self._relative(run, Path(clave))), equipo) for clave, equipo in run.ajenos.items())
        self._avisar(
            run,
            f"Se dejó de esperar a otros equipos: {len(pendientes)} PDF siguen en curso en ellos sin avanzar "
            f"desde hace {tope / 60:.0f} min. La corrida cierra sin ellos; relanzar la carpeta los procesa.",
        )
        for relativa, equipo in pendientes:
            run.fallidos_en_otro[relativa] = f"{equipo}: seguía en curso sin avanzar al cerrar"
        run.ajenos.clear()

    @staticmethod
    def _quienes_siguen(run: FolderRun, tope: float) -> str:
        """El aviso de cerrar sin esperar más: qué equipos seguían y con qué PDF."""
        coordinacion = run.coordinacion
        siguen = [
            f"{equipo_en_palabras(id_)} ({', '.join(datos.get('en_curso') or []) or 'sin PDF en curso'})"
            for id_, datos in coordinacion.latidos().items()
            if id_ != coordinacion.id and datos.get("vivo") and datos.get("estado") != "terminado"
        ]
        quienes = "; ".join(siguen) or "equipos cuyo latido no se pudo leer"
        return (
            f"Se cierra la corrida sin esperar más: en {tope / 60:.0f} min nada cambió en {quienes}. "
            "Lo que no hayan entregado se procesa al relanzar la carpeta."
        )

    def _sin_avance_de_lo_suyo(self, run: FolderRun) -> float | None:
        """Los segundos sin noticias del documento de esta corrida que avanzó más recientemente; ``None`` si no lee ninguno.

        Va en el latido de este equipo (``Coordinacion.medir_el_avance``): quien
        lo espera distingue un libro largo que avanza de uno colgado.
        """
        silencios = []
        for job_id in list(run.en_curso):
            job = self._registry.get(job_id)
            if job is not None and job.state is JobState.RUNNING and job.progress.last_event_monotonic is not None:
                silencios.append(job.progress.silent_seconds)
        return min(silencios) if silencios else None

    def _recontar_lo_de_los_otros(self, run: FolderRun) -> bool:
        contados = False
        for relativa in list(run.fallidos_en_otro):
            path = run.source / relativa
            vigencia, constancia = self._vigencia(run, path)
            if vigencia is Vigencia.VIGENTE:
                run.fallidos_en_otro.pop(relativa, None)
                contados = self._entregado_por_otro(run, path, "otro equipo", constancia=constancia) or contados
        for relativa, motivo in run.fallidos_en_otro.items():
            self._avisar(run, f"«{relativa}» falló en el equipo {motivo}")
        return contados

    def _buscar_repetidos(self, run: FolderRun) -> None:
        """Los archivos y carpetas repetidos del destino, como avisos de la corrida."""
        from ..repetidos import buscar_repetidos

        def en_la_fuente(relativa: str) -> bool:
            ruta = run.source / relativa
            try:
                if red_smb.por_smb(run.source):
                    return Path(relativa).name in set(red_smb.carpetas(str(ruta.parent)))
                return ruta.is_dir()
            except Exception:  # noqa: BLE001 - sin poder mirarlo, se avisa
                return False

        try:
            repetidos = buscar_repetidos(run.destination, detener=lambda: not run.active, en_la_fuente=en_la_fuente)
        except Exception as error:  # noqa: BLE001 - el control no tumba la corrida
            self._avisar(run, f"No se pudo buscar archivos repetidos en el destino: {explicar_fallo(error)}")
            return
        run.repetidos = [repetido.en_palabras() for repetido in repetidos]
        if not repetidos:
            self._avisar(run, "Control de repetidos: ningún archivo ni carpeta repetidos en el destino.")
            return
        self._avisar(run, f"Control de repetidos: {len(repetidos)} repetido(s) en el destino. Revíselos:")
        for repetido in repetidos[:20]:
            self._avisar(run, f"Repetido — {repetido.en_palabras()}")

    async def _dejar_los_generales_al_que_cierra(self, run: FolderRun) -> None:
        """El equipo que no cierra no reescribe los generales al final: los escribe el que cierra, con todo."""
        run.generales_pendientes = False
        escritor = run.escritor
        if escritor is not None and not escritor.done():
            escritor.cancel()
            try:
                await escritor
            except asyncio.CancelledError:
                pass

    def equipos(self, run_id: str) -> dict | None:
        """Los equipos de la corrida compartida, para el monitoreo; ``None`` si la corrida no existe.

        Sin E/S: lo que vio la última mirada de la coordinación
        (``Coordinacion.latidos``), que es de hace un latido como mucho. Con el
        principal, la velocidad y el aviso de recursos (2026-11-27), sacados de
        esa misma foto y de quién empezó la corrida (``corrida.json``).
        """
        from ..corrida_compartida import version_del_bot

        run = self._runs.get(run_id)
        if run is None:
            return None
        coordinacion = run.coordinacion
        if coordinacion is None:
            return resumen_de_la_corrida_sola(version=version_del_bot(), activa=run.active)
        corrida = coordinacion.corrida or {}
        return resumen_de_los_equipos(
            coordinacion.latidos(),
            este=coordinacion.id,
            corrida=corrida.get("id"),
            version=coordinacion.version,
            activa=run.active,
            creador_id=corrida.get("creada_por_id"),
            creador_nombre=corrida.get("creada_por"),
        )

    def ordenar_parar(self, run_id: str, equipo_id: str, modo: str, operador: str | None = None) -> dict:
        """Ordena parar a un equipo de la corrida compartida; devuelve la lista, como ``equipos``.

        «calma» termina lo que tiene en curso y no toma nada nuevo; «ya» es
        «Detener». Al propio equipo, directo; a otro, con un archivo en el
        destino que su mirada lee en el siguiente latido: hay E/S, así que se
        llama desde un hilo. Lo que no se puede, con ``EquipoNoEncontrado`` u
        ``OrdenNoPermitida`` y el motivo para el operador.

        No hay «quitar» un caído, a propósito: sus PDF los toman los demás a
        los 90 s y su latido se borra solo a los 3 min, y marcarlo «terminado»
        a mano lo dejaba fuera para siempre si en realidad seguía vivo.
        """
        if modo not in MODOS_DE_PARAR:
            raise ValueError(f"modo de parar desconocido: {modo!r}")
        run = self._runs.get(run_id)
        if run is None:
            raise EquipoNoEncontrado("El proceso de carpeta no existe")
        if not run.active:
            raise OrdenNoPermitida(CORRIDA_TERMINADA)
        coordinacion = run.coordinacion
        if coordinacion is None:
            raise OrdenNoPermitida(NO_ES_COMPARTIDA)
        resumen = self.equipos(run_id) or {}
        equipo = next((e for e in resumen.get("equipos", []) if e["id"] == equipo_id), None)
        if equipo is None or not equipo["de_esta_corrida"]:
            raise EquipoNoEncontrado(NO_ESTA_EN_LA_CORRIDA)
        motivo = por_que_no_se_puede_parar(equipo, activa=run.active)
        if motivo is not None:
            raise OrdenNoPermitida(motivo)
        orden = coordinacion.ordenar_parar(equipo_id, modo, operador)
        logger.info("%s: %s ordenó «%s» a %s", run.source, coordinacion.id, orden.get("modo"), equipo_id)
        return self.equipos(run_id) or resumen

    def _al_recibir_orden(self, run_id: str) -> Callable[[dict], None]:
        """Lo que hace la coordinación con una orden de parar: pasarla al bucle, que es donde se cumple."""
        bucle = self._loop

        def recibir(orden: dict) -> None:
            if bucle is not None and not bucle.is_closed():
                bucle.call_soon_threadsafe(self._obedecer, run_id, orden)

        return recibir

    @staticmethod
    def _quien_ordena(orden: Mapping[str, object]) -> str:
        """Quién dio la orden, para completar «Detenido por …»: «el equipo SIAR (operador Juan)»."""
        equipo = orden.get("equipo_que_ordena") or orden.get("por") or "otro"
        operador = str(orden.get("operador") or "").strip()
        return f"el equipo {equipo}" + (f" (operador {operador})" if operador else "")

    def _obedecer(self, run_id: str, orden: dict) -> None:
        """Cumple, en el bucle, la orden de parar que recibió este equipo.

        «ya» es «Detener»: lo que se estaba leyendo se suelta y lo toman los
        demás. «calma» deja terminar lo que tiene en curso y no toma nada
        nuevo: ``_esperar_turno`` retiene a los trabajadores, la segunda pasada
        y el cierre no empiezan, y ``_parar_al_vaciarse`` la detiene cuando ya
        no le queda nada.
        """
        run = self._runs.get(run_id)
        if run is None or not run.active:
            # Una corrida que ya no está activa pero cuya coordinación sigue
            # latiendo (se detuvo en un mal momento): la orden la retira, o los
            # demás la esperarían para siempre (2026-11-26).
            coordinacion = getattr(run, "coordinacion", None)
            if run is not None and coordinacion is not None and not coordinacion.retirado:
                asyncio.get_running_loop().run_in_executor(None, self._retirarse, run)
            return
        quien = self._quien_ordena(orden)
        al_empezar = quien[:1].upper() + quien[1:]
        if orden.get("modo") == "ya":
            run.detenido_por = f"{quien}, con «Parar ya»"
            self._avisar(
                run,
                f"{al_empezar} ordenó «Parar ya»: este equipo se detiene ahora y lo que estaba leyendo "
                "lo retoman los otros equipos.",
            )
            self.stop(run_id)
            return
        if run.parando is not None:
            return
        run.parando = dict(orden)
        # Los tomados por delante (H1) no están en curso: se devuelven sin leer.
        en_curso = len(run.tomados - run.por_delante)
        por_delante = len(run.tomados & run.por_delante)
        lo_suyo = (
            f"termina los {en_curso} PDF que tiene en curso"
            if en_curso > 1
            else "termina el PDF que tiene en curso"
            if en_curso == 1
            else "no tiene nada en curso"
        )
        if por_delante:
            lo_suyo += (
                f", devuelve sin leer los {por_delante} que tenía tomados por delante"
                if por_delante > 1
                else ", devuelve sin leer el que tenía tomado por delante"
            )
        self._avisar(
            run,
            f"{al_empezar} ordenó «Parar con calma»: este equipo {lo_suyo}, no toma ninguno nuevo y se "
            "detiene; lo demás lo hacen los otros equipos.",
        )
        self._publish(run)
        tarea = asyncio.get_running_loop().create_task(self._parar_al_vaciarse(run))
        self._paradas.add(tarea)
        tarea.add_done_callback(self._paradas.discard)
