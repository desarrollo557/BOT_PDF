"""El recorrido del origen por lotes: local o en la red, con lo pendiente primero.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from ...adapters import red_smb
from ...application.orden_del_recorrido import lo_pendiente_primero, nombre_de_la_carpeta
from ..constancia import Constancia
from ..retomar import Retomar
from . import listados
from .listados import (
    _FIN_DEL_LISTADO,
    _NADA_TODAVIA,
    DestinoListado,
    _FalloDelListado,
    _ListadoEnSuHilo,
    _primer_nivel,
)
from .modelo import CONSUMED_DIR, FolderError, FolderRun, RunState

logger = logging.getLogger(__name__)


class RecorridoDelOrigen:
    """Descubrir los PDF del origen lote a lote, sin esperar a recorrer el árbol entero."""

    #: Cuántos PDF del origen se reparten y se ponen a procesar de una vez. Con
    #: un millón en el árbol, juntar la lista entera antes de empezar el primero
    #: eran minutos de recorrido y cientos de megas de memoria (lo pidió el
    #: operador el 2026-10-20: «hagámoslo por conteo por lotes»).
    LOTE_DEL_ORIGEN = 1000

    #: El primero, más corto: el primer PDF nuevo no espera a que se verifiquen
    #: mil ya entregados. Relanzando una caja de mil, empezaba a los 14 s
    #: (2026-10-28).
    PRIMER_LOTE = 50

    #: Y ninguno espera más que esto a llenarse: en una carpeta de red cada
    #: listado es una ida y vuelta, y un PDF nuevo hallado tras el primer lote
    #: esperaba a que se listaran otros mil antes de empezar (2026-10-28).
    #: Cortado antes, el contador de la pantalla avanza a la vez que el recorrido.
    SEGUNDOS_POR_LOTE = 1.0

    async def _descubrir_por_lotes(self, run: FolderRun):
        """Los lotes del origen, uno tras otro; si el origen no se deja, espera a que vuelva.

        El recorrido avanza un lote cada vez que se pide el siguiente: mientras
        se procesa el primero, el resto del árbol todavía no se ha leído. El
        listado va como mucho dos lotes por delante, en su propio hilo
        (``_ListadoEnSuHilo``, 2026-11-26), y lo que falla en él sale por aquí.

        La carpeta de origen suele estar en una unidad de red, y una unidad de
        red se desconecta: la VPN que se cae, el servidor que se reinicia. Eso
        tumbaba la corrida entera. Ahora se espera -- treinta segundos, luego
        el doble, hasta cinco minutos entre intentos -- hasta
        ``minutos_de_espera_del_origen``; sólo entonces la corrida falla. Al
        volver, el recorrido empieza otra vez y salta lo ya tomado.
        """

        def plazo() -> float:
            return time.monotonic() + 60 * float(
                getattr(self._settings, "minutos_de_espera_del_origen", 0) or 0
            )

        limite, espera = plazo(), 30.0
        lotes = None
        while True:
            try:
                if lotes is None:
                    lotes = self._lotes_del_origen(run)
                lote = await asyncio.get_running_loop().run_in_executor(
                    self._hilos_del_recorrido, next, lotes, None
                )
            except (FolderError, OSError) as error:
                lotes = None
                if not run.active or time.monotonic() + espera > limite:
                    raise
                self._avisar(
                    run,
                    f"No se pudo recorrer el origen ({error}). Se vuelve a intentar en "
                    f"{espera:.0f} s; la corrida espera a que vuelva la unidad.",
                )
                run.state = RunState.RECOVERING
                self._publish(run)
                await asyncio.sleep(espera)
                espera = min(espera * 2, 300.0)
                continue
            if run.state is RunState.RECOVERING:
                run.state = RunState.PROCESSING
            if lote is None:
                return
            limite, espera = plazo(), 30.0
            yield lote

    def _discover(self, run: FolderRun) -> tuple[list[Path], list[tuple[Path, Constancia | None]]]:
        """Todo el origen de una vez: los lotes juntos (lo usa quien no procesa)."""
        pendientes: list[Path] = []
        entregados: list[tuple[Path, Constancia | None]] = []
        for lote, ya in self._lotes_del_origen(run):
            pendientes.extend(lote)
            entregados.extend(ya)
        return pendientes, entregados

    def _lotes_del_origen(self, run: FolderRun):
        """Los PDF del árbol de origen que nadie ha tomado todavía, y los ya entregados, por lotes.

        Por todo el árbol y no sólo por la carpeta que se indicó: el archivo se
        entrega en cajas -- una carpeta por expediente, y cien expedientes en la
        ruta que el operador señala -- y pedirle que apunte cien veces, una por
        carpeta, es pedirle que haga a mano lo que la máquina sabe hacer.

        En orden de ruta: carpeta por carpeta, por nombre, que es lo que mantiene
        juntos los documentos de una misma caja mientras se procesan. Pero lo
        pendiente primero (2026-11-26): las carpetas de la raíz que ya están en
        el destino van al final (``_pdfs_locales``, ``_pdfs_en_la_red``). Cada
        equipo tardaba de 3 a 28 min en tomar su primer PDF: lo pendiente de
        Magangué quedaba detrás de unos 35.000 PDF ya entregados, y recorrer y
        verificar iban en serie. Ahora el listado va en su propio hilo
        (``_ListadoEnSuHilo``) y aquí se verifica mientras tanto.

        Lo ya entregado se sabe por su constancia (ver ``constancia.py``), sin
        abrir ni el origen ni lo entregado. Sin constancia, una carpeta del
        destino con algún PDF es una entrega de antes de que existiera, y se da
        por buena como hasta ahora. Un PDF cuya carpeta no está en el destino no
        tiene constancia que leer: va por el carril rápido
        (``_sin_carpeta_en_el_destino``), en lotes aparte, para que no espere a
        que se verifiquen los ya entregados que vienen detrás de él.
        """
        destino = DestinoListado(run.destination)
        # Sólo cuando se verifica al recorrer: al retomar lo que falta o al
        # revisar, cada PDF se compara con el destino al procesarlo.
        rapido = run.retomar in (Retomar.NO, Retomar.TODO)
        listado: _ListadoEnSuHilo | None = None
        lote: list[Path] = []
        huellas: dict[str, tuple[int, int]] = {}
        sin_carpeta = False
        tope = min(self.PRIMER_LOTE, self.LOTE_DEL_ORIGEN)
        desde = time.monotonic()

        def cortar() -> tuple[list[Path], list[tuple[Path, Constancia | None]]]:
            nonlocal lote, huellas, tope, desde
            repartido = self._repartir(run, lote, huellas)
            lote, huellas = [], {}
            tope, desde = self.LOTE_DEL_ORIGEN, time.monotonic()
            return repartido

        try:
            run.destino_listado = destino
            fuente = self._pdfs_en_la_red(run) if red_smb.por_smb(run.source) else self._pdfs_locales(run)
            # Uno o dos lotes por delante, no más: la memoria no se llena de rutas.
            listado = _ListadoEnSuHilo(fuente, tope=2 * max(1, self.LOTE_DEL_ORIGEN))
            # La raíz del destino aquí, mientras el hilo del listado lee la del origen.
            destino.nombres_de_la_raiz()
            while True:
                espera = max(0.0, desde + self.SEGUNDOS_POR_LOTE - time.monotonic()) if lote else None
                elemento = listado.siguiente(espera)
                if elemento is _NADA_TODAVIA:
                    # Ningún lote espera más de ``SEGUNDOS_POR_LOTE`` a llenarse.
                    yield cortar()
                    continue
                if elemento is _FIN_DEL_LISTADO:
                    break
                if isinstance(elemento, _FalloDelListado):
                    # Lo listado antes del fallo sale primero; el fallo, después.
                    if lote:
                        yield cortar()
                    raise elemento.error
                path, huella = elemento
                # Lo ya tomado y lo que ya está en la cola o en la segunda pasada:
                # al recorrer otra vez tras una caída del origen, se encolaba de
                # nuevo y se leía (y pagaba) dos veces (2026-11-25).
                if str(path) in run.seen or str(path) in run.encolados:
                    continue
                nuevo = rapido and self._sin_carpeta_en_el_destino(run, path, destino)
                if lote and nuevo != sin_carpeta:
                    # Cada lote, de un solo carril y en orden de ruta.
                    yield cortar()
                sin_carpeta = nuevo
                if nuevo:
                    destino.sin_carpeta.add(str(path))
                lote.append(path)
                if huella is not None:
                    huellas[str(path)] = huella
                if len(lote) >= tope or time.monotonic() - desde >= self.SEGUNDOS_POR_LOTE:
                    yield cortar()
            if lote:
                yield cortar()
        finally:
            # Cerrar el recorrido -- relanzarlo, detener la corrida -- detiene el listado.
            if listado is not None:
                listado.cerrar()
            if run.destino_listado is destino:
                run.destino_listado = None

    def _sin_carpeta_en_el_destino(self, run: FolderRun, path: Path, destino: DestinoListado) -> bool:
        """Si un PDF va por el carril rápido: no están en el destino ni su carpeta ni la de su constancia.

        Son las carpetas donde ``_vigencia`` busca su constancia -- la suya (la
        de ``_output_dir``), la de sus actas en el espejo y, en la entrega
        plana, la de su subcarpeta de antes -- y donde ``_tiene_pdf_entregado``
        busca lo entregado sin constancia. Si de ninguna está en el destino su
        carpeta de la raíz (``DestinoListado.existe``), no hay nada que leer: es
        nuevo. Ante la duda -- la carpeta de la raíz sí está, la raíz no se dejó
        listar, una ruta que no se puede calcular --, el carril normal, que lo
        verifica como siempre.
        """
        try:
            # La suya primero: en un relanzamiento casi todo está, y basta con ella.
            if destino.existe(self._output_dir(run, path)) is not False:
                return False
            otras = [self._ruta_de_la_constancia(run, path, actas=True).parent]
            if self._plana(run):
                otras.append(self._entrega_de_antes(run, path))
            return all(destino.existe(carpeta) is False for carpeta in otras)
        except Exception:  # noqa: BLE001 - sin poder saberlo, se verifica como siempre
            logger.debug("no se pudo saber si «%s» tiene su carpeta en el destino", path, exc_info=True)
            return False

    def _avisar_por_donde_empieza(self, run: FolderRun, faltan: int, estan: int) -> None:
        """Lo que dice la pantalla al empezar por lo pendiente: sólo si hay carpetas de los dos lados."""
        if not faltan or not estan:
            return
        delante = "1 carpeta que no está" if faltan == 1 else f"{faltan} carpetas que no están"
        detras = "la otra se verifica" if estan == 1 else f"las otras {estan} se verifican"
        self._avisar(run, f"Se empieza por {delante} en el destino; {detras} mientras tanto.")

    def _pdfs_locales(self, run: FolderRun):
        """Los PDF de una carpeta del equipo, a medida que se leen.

        Con ``os.walk`` y no con ``rglob``: ``rglob`` se salta en silencio una
        subcarpeta que no se deja leer -- la red que parpadea, un permiso --, y
        sus PDF desaparecían de la corrida sin un error que mirar. Ahora cada
        una queda en los avisos de la corrida. ``_procesados`` no se recorre.

        Con el destino listado del recorrido (``run.destino_listado``), lo
        pendiente primero (``_lo_pendiente_primero_en_el_equipo``); sin él -- la
        auditoría de cierre --, en orden de ruta, como siempre.
        """

        def no_se_pudo(error: OSError) -> None:
            if Path(str(error.filename or "")) == run.source:
                raise FolderError(f"No se pudo leer la carpeta de origen: {error}")
            carpeta = str(self._relative(run, Path(str(error.filename))))
            run.garantia.carpeta_sin_leer(carpeta, str(error.strerror or error))
            self._avisar(
                run,
                f"No se pudo leer la carpeta «{carpeta}»: "
                f"{error.strerror or error}. Sus PDF no entraron en esta corrida.",
            )

        destino = run.destino_listado
        try:
            if destino is None:
                rutas = listados.en_orden_de_ruta(run.source, no_se_pudo)
            else:
                rutas = self._lo_pendiente_primero_en_el_equipo(run, destino, no_se_pudo)
            for path in rutas:
                yield path, None
        except FolderError:
            raise
        except OSError as error:
            raise FolderError(f"No se pudo leer la carpeta de origen: {error}") from None

    def _lo_pendiente_primero_en_el_equipo(
        self, run: FolderRun, destino: DestinoListado, no_se_pudo: Callable[[OSError], None]
    ) -> Iterator[Path]:
        """Los PDF de una carpeta del equipo, lo pendiente primero (2026-11-26).

        La raíz se lista una vez (``_primer_nivel``); sus subcarpetas que ya
        están en el destino (``lo_pendiente_primero``) van al final, y lo demás
        -- las que faltan y los PDF sueltos de la raíz -- delante, en su orden de
        ruta de siempre: sin nada en el destino, el orden de antes. Dentro de
        cada subcarpeta, ``en_orden_de_ruta`` con el mismo ``no_se_pudo``: la
        raíz que no se deja leer es un error; una subcarpeta, un aviso.
        """
        raiz = str(run.source)
        entradas = _primer_nivel(raiz, no_se_pudo)
        faltan, estan = lo_pendiente_primero(
            [nombre for nombre, es_carpeta in entradas if es_carpeta], destino.nombres_de_la_raiz() or ()
        )
        self._avisar_por_donde_empieza(run, len(faltan), len(estan))
        al_final = set(estan)
        delante = [(nombre, es_carpeta) for nombre, es_carpeta in entradas if not (es_carpeta and nombre in al_final)]
        for nombre, es_carpeta in [*delante, *((nombre, True) for nombre in estan)]:
            ruta = os.path.join(raiz, nombre)
            if es_carpeta:
                yield from listados.en_orden_de_ruta(Path(ruta), no_se_pudo)
            else:
                yield Path(ruta)

    def _pdfs_en_la_red(self, run: FolderRun):
        """Lo mismo, para una carpeta de red leída con SMB, con la huella de cada PDF.

        Un listado por carpeta con el tamaño y la fecha de cada PDF: la huella
        sale de ahí, sin otra pregunta al servidor por archivo. Con el destino
        listado del recorrido, lo pendiente primero
        (``_lo_pendiente_primero_en_la_red``); sin él, ``red_smb.iterar``.
        """

        def no_se_pudo(carpeta: str, error: OSError) -> None:
            run.garantia.carpeta_sin_leer(str(self._relative(run, Path(carpeta))), str(error.strerror or error))
            self._avisar(
                run,
                f"No se pudo leer la carpeta «{self._relative(run, Path(carpeta))}»: "
                f"{error.strerror or error}. Sus PDF no entraron en esta corrida.",
            )

        destino = run.destino_listado
        try:
            if destino is None:
                archivos = red_smb.iterar(str(run.source), saltar=frozenset({CONSUMED_DIR}), al_fallar=no_se_pudo)
            else:
                archivos = self._lo_pendiente_primero_en_la_red(run, destino, no_se_pudo)
            # Cerrado al cerrar éste: los listados pedidos por delante se cancelan.
            with contextlib.closing(archivos):
                for archivo in archivos:
                    yield Path(archivo.ruta), (archivo.tamano, archivo.modificado_ns)
        except red_smb.CredencialesDeRed as error:
            # A mitad de una corrida no hay a quién preguntar: se espera a que
            # el operador vuelva a entrar, como con una unidad que se cayó.
            raise FolderError(
                f"{error.motivo}: {error.recurso}. Vuelva a conectar la carpeta de red."
            ) from None
        except OSError as error:
            raise FolderError(f"No se pudo leer la carpeta de red: {error}") from None

    def _lo_pendiente_primero_en_la_red(
        self, run: FolderRun, destino: DestinoListado, no_se_pudo: Callable[[str, OSError], None]
    ) -> Iterator[red_smb.ArchivoDeRed]:
        """Lo de ``_lo_pendiente_primero_en_el_equipo``, para una carpeta de red leída con SMB.

        La raíz, con un solo listado (``red_smb.listar_nivel``: 7,8 s la de
        Magangué, ~32.000 carpetas). Las subcarpetas, con
        ``red_smb.iterar_carpetas``, que pide por delante el listado de las
        siguientes: una tras otra, a 21 ms cada una, eran unos 10 min antes de
        llegar a lo pendiente (2026-11-26). Los PDF sueltos de la raíz, en su
        sitio entre lo que falta; cada tramo de carpetas seguidas va de una vez.
        """
        saltar = frozenset({CONSUMED_DIR})
        sueltos, subcarpetas = red_smb.listar_nivel(str(run.source), saltar=saltar)
        faltan, estan = lo_pendiente_primero(subcarpetas, destino.nombres_de_la_raiz() or ())
        self._avisar_por_donde_empieza(run, len(faltan), len(estan))
        delante = sorted(
            [*((archivo.ruta, archivo) for archivo in sueltos), *((carpeta, None) for carpeta in faltan)],
            key=lambda entrada: nombre_de_la_carpeta(entrada[0]).lower(),
        )
        tramo: list[str] = []
        for ruta, archivo in delante:
            if archivo is None:
                tramo.append(ruta)
                continue
            if tramo:
                yield from red_smb.iterar_carpetas(tramo, saltar=saltar, al_fallar=no_se_pudo)
                tramo = []
            yield archivo
        yield from red_smb.iterar_carpetas([*tramo, *estan], saltar=saltar, al_fallar=no_se_pudo)
