"""La toma de cada PDF: bajarlo de la red a una copia local, medir la red y la garantía de la toma.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from ...adapters import red_smb
from ...domain.garantia import Etapa, Hallazgo, Severidad, auditar_la_toma
from ...domain.ritmo import AvanceDeLaDescarga
from ..errores import explicar_fallo
from .archivos import LARGO_DE_RUTA_EN_WINDOWS, _tamano_o_nada
from .modelo import FolderError, FolderRun, GarantiaFrena
from .rutas import RutasDeLaCorrida

logger = logging.getLogger(__name__)


class TomaDelPdf:
    """Traer el PDF del origen, medir lo que tarda y comprobar que la copia es la del origen."""

    @staticmethod
    def _frenar_la_toma(run: FolderRun, relativa: str, motivo: str) -> None:
        """Un PDF que no se pudo tomar: fallido para la garantía, con su motivo."""
        run.garantia.en_la_etapa(relativa, Etapa.TOMA, [Hallazgo(Etapa.TOMA, Severidad.FRENA, motivo)])

    async def _garantizar_la_toma(
        self, run: FolderRun, relativa: str, local: Path, huella: tuple[int, int]
    ) -> None:
        """Que lo que se va a leer sea el original que se descubrió. Lanza ``GarantiaFrena`` si no.

        El tamaño de la copia, en un hilo: puede ser el original mismo en una
        unidad de red. El del origen es el de su huella, sin otra pregunta a la red.
        """
        bytes_copia = await asyncio.to_thread(_tamano_o_nada, local)
        bytes_origen = huella[0] if tuple(huella) != (0, 0) else None
        veredicto = run.garantia.auditar(
            relativa, Etapa.TOMA, lambda: auditar_la_toma(bytes_origen, bytes_copia, tuple(huella))
        )
        if not veredicto.puede_seguir:
            raise GarantiaFrena(relativa, Etapa.TOMA, veredicto)

    #: Cada cuánto se vuelve a medir la lectura del origen con la corrida en
    #: marcha, y con cuánto: poco, para no quitarle red a la corrida.
    SEGUNDOS_ENTRE_MEDIDAS = 300.0

    MUESTRA_EN_VIVO = 2 * 1024 * 1024

    #: Cuánto se espera a que el recorrido encuentre un PDF para la prueba de lectura.
    ESPERA_AL_PRIMER_PDF = 600.0

    async def _medir_la_red(self, run: FolderRun) -> None:
        """Si el origen y el destino son de red, la prueba del arranque y la lectura en vivo.

        La prueba (el operador la eligió el 2026-11-05: «prueba al empezar + en
        vivo»): escribe y borra unos MB en el destino y lee unos MB del primer PDF
        que encuentre el recorrido. Después, cada ``SEGUNDOS_ENTRE_MEDIDAS``, una
        muestra pequeña del siguiente de la cola; las descargas y las entregas
        reales también se miden (``_al_bajar``, ``_al_entregar``). Nada de aquí
        toca la corrida: medir es para informar, y un fallo sólo se anota.
        """
        from ...adapters import acceso
        from ...domain.ritmo import mb_por_segundo

        prueba = run.prueba_de_red
        # Un origen que se baja con el cliente SMB ya se mide con cada descarga
        # (``_al_bajar``), y la primera sale en cuanto arranca la corrida: leer
        # además una muestra sería bajar dos veces, y de lo ya entregado, nunca.
        por_descargas = red_smb.por_smb(run.source)
        try:
            run.origen_de_red = await asyncio.to_thread(acceso.es_de_red, run.source)
            run.destino_de_red = await asyncio.to_thread(acceso.es_de_red, run.destination)
            prueba.clear()
            prueba["estado"] = "midiendo"
            self._publish(run)
            # Escribir: una muestra, si la carpeta ya está; si no, la primera
            # entrega, que la crea. La prueba no crea carpetas que no se eligieron.
            if await asyncio.to_thread(run.destination.is_dir):
                try:
                    escritos, segundos = await asyncio.to_thread(acceso.medir_escritura, run.destination)
                    prueba["escritura_mb_s"] = mb_por_segundo(escritos, segundos)
                except Exception as error:  # noqa: BLE001 - se informa, la corrida sigue
                    prueba["escritura_error"] = explicar_fallo(error)
            # Leer: la primera descarga, o una muestra del primer PDF pendiente
            # -- uno que se va a leer de todos modos, nunca uno ya entregado --.
            muestra = None if por_descargas else await self._un_pdf_del_origen(run)
            if muestra is not None:
                try:
                    leidos, segundos = await asyncio.to_thread(acceso.medir_lectura, muestra)
                    prueba["lectura_mb_s"] = mb_por_segundo(leidos, segundos)
                    prueba["muestra"] = re.split(r"[\\/]", muestra)[-1]
                except Exception as error:  # noqa: BLE001 - se informa, la corrida sigue
                    prueba["lectura_error"] = explicar_fallo(error)
            self._publish(run)
            if por_descargas or "escritura_mb_s" not in prueba:
                await self._lo_primero_que_se_mueva(run, leer=por_descargas)
            prueba["estado"] = "hecha"
            self._publish(run)
            while await self._dormir_mientras_siga(run, self.SEGUNDOS_ENTRE_MEDIDAS):
                if por_descargas:
                    continue
                siguiente = next(iter(list(run.huellas_del_origen)), None)
                if siguiente is None:
                    continue
                try:
                    leidos, segundos = await asyncio.to_thread(
                        acceso.medir_lectura, siguiente, self.MUESTRA_EN_VIVO
                    )
                except Exception:  # noqa: BLE001 - la próxima vez
                    logger.debug("no se pudo medir la lectura de %s", siguiente, exc_info=True)
                    continue
                fin = time.monotonic()
                run.ritmo_de_lectura.sumar(leidos, fin - segundos, fin)
                self._publish(run)
        except Exception:  # noqa: BLE001 - medir nunca tumba la corrida
            logger.warning("no se pudo medir la red de %s", run.source, exc_info=True)

    async def _un_pdf_del_origen(self, run: FolderRun) -> str | None:
        """El primer PDF pendiente que encuentre el recorrido; ``None`` si no aparece ninguno.

        Sólo pendientes: uno ya entregado no se vuelve a leer, ni para medir.
        """
        limite = time.monotonic() + self.ESPERA_AL_PRIMER_PDF
        while run.active and time.monotonic() < limite:
            primero = next(iter(list(run.huellas_del_origen)), None)
            if primero:
                return str(primero)
            if run.recorrido_terminado:
                return None
            await asyncio.sleep(0.5)
        return None

    async def _lo_primero_que_se_mueva(self, run: FolderRun, *, leer: bool) -> None:
        """Lo que falta de la prueba, de la primera descarga y la primera entrega reales.

        Se espera como mucho ``ESPERA_AL_PRIMER_PDF``: una corrida que no baja ni
        entrega nada -- todo ya estaba -- no tiene nada que medir, y la pantalla
        lo dice con «—».
        """
        prueba = run.prueba_de_red
        limite = time.monotonic() + self.ESPERA_AL_PRIMER_PDF
        while run.active and time.monotonic() < limite:
            if leer and "lectura_mb_s" not in prueba and run.ritmo_de_lectura.medidas:
                prueba["lectura_mb_s"] = run.ritmo_de_lectura.mb_por_segundo()
                prueba["muestra"] = "la primera descarga"
                self._publish(run)
            if "escritura_mb_s" not in prueba and "escritura_error" not in prueba and run.ritmo_de_escritura.medidas:
                prueba["escritura_mb_s"] = run.ritmo_de_escritura.mb_por_segundo()
                self._publish(run)
            listo_leer = not leer or "lectura_mb_s" in prueba
            listo_escribir = "escritura_mb_s" in prueba or "escritura_error" in prueba
            if listo_leer and listo_escribir:
                return
            await asyncio.sleep(0.5)

    @staticmethod
    async def _dormir_mientras_siga(run: FolderRun, segundos: float) -> bool:
        """Espera ``segundos`` o hasta que la corrida termine; dice si sigue."""
        limite = time.monotonic() + segundos
        while run.active and time.monotonic() < limite:
            await asyncio.sleep(min(1.0, max(0.0, limite - time.monotonic())))
        return run.active

    async def _bajar_sin_trabajo(self, run: FolderRun, path: Path, relativa: str, local: Path) -> None:
        """Baja de la red un PDF que todavía no tiene trabajo -- al retomar --, y dice cómo va.

        Su avance va en la corrida (``FolderRun.bajando``), como mucho una vez
        por segundo: esa trama pesa mucho más que la de un trabajo.
        """
        avance = AvanceDeLaDescarga(total=run.huellas_del_origen.get(str(path), (0, 0))[0], intervalo=1.0)
        run.bajando[relativa] = avance.esperando()
        self._publish(run)

        def anotar(datos: dict) -> None:
            if relativa in run.bajando:
                run.bajando[relativa] = datos
                # Una vez por segundo para toda la corrida, aunque bajen varios.
                ahora = time.monotonic()
                if ahora - run.bajando_publicado >= 1.0:
                    run.bajando_publicado = ahora
                    self._publish(run)

        try:
            await self._con_tope(
                asyncio.to_thread(
                    self._traer_de(path),
                    str(path),
                    local,
                    self._al_bajar(run, path),
                    al_avanzar=self._al_avanzar(avance, anotar),
                ),
                f"La descarga de «{relativa}»",
            )
        finally:
            run.bajando.pop(relativa, None)
            self._publish(run)

    @staticmethod
    def _traer_de(path: Path) -> Callable[..., Path]:
        """Con qué se baja a local un PDF de la red: el cliente SMB propio (Docker) o el sistema (Windows)."""
        return red_smb.traer if red_smb.por_smb(path) else red_smb.traer_del_sistema

    @staticmethod
    def _al_avanzar(avance: AvanceDeLaDescarga, entregar: Callable[[dict], None]) -> Callable[[int, int], None]:
        """Lo que hace el hilo que baja con cada bloque: contarlo y, si toca avisar, pasarlo al bucle.

        Se crea en el bucle y se llama desde el hilo de la descarga: lo que
        cambia en el trabajo o en la corrida se cambia siempre en el bucle,
        como ``_publish``.
        """
        bucle = asyncio.get_running_loop()

        def avanzar(copiados: int, total: int) -> None:
            datos = avance.avanzar(copiados, time.monotonic(), total)
            if datos is not None and not bucle.is_closed():
                bucle.call_soon_threadsafe(entregar, datos)

        return avanzar

    @staticmethod
    def _al_bajar(run: FolderRun, path: Path) -> Callable[[int, float, float], None]:
        """Lo que se anota de cada descarga de la red: la velocidad de la corrida y la de su PDF."""

        clave = str(RutasDeLaCorrida._relative(run, path))

        def anotar(bytes_: int, inicio: float, fin: float) -> None:
            run.ritmo_de_lectura.sumar(bytes_, inicio, fin)
            run.medidas_del_pdf.setdefault(clave, {})["lectura"] = (bytes_, fin - inicio)

        return anotar

    @staticmethod
    def _al_entregar(run: FolderRun, path: Path) -> Callable[[int, float, float], None]:
        """Lo que se anota de cada PDF que se copia al destino: suma a lo de su PDF de origen."""

        clave = str(RutasDeLaCorrida._relative(run, path))

        def anotar(bytes_: int, inicio: float, fin: float) -> None:
            run.ritmo_de_escritura.sumar(bytes_, inicio, fin)
            antes = run.medidas_del_pdf.setdefault(clave, {}).get("escritura", (0, 0.0))
            run.medidas_del_pdf[clave]["escritura"] = (antes[0] + bytes_, antes[1] + (fin - inicio))

        return anotar

    #: Dónde se dejan, mientras se procesan, las copias de los PDF de una carpeta de red.
    CARPETA_DE_COPIAS = "red"

    def _copia_local(self, run: FolderRun, path: Path) -> Path:
        """El PDF que se procesa: el mismo, o su copia local si viene de la red.

        La copia conserva la ruta entera del servidor -- «…/200.100.20.97/afinia/
        REPOSITORIO/AFINIA/BOLIVAR SUR/COMERCIAL/MAGANGUE/210847/UPD….pdf» --
        porque el Índice Electrónico lee de ella el municipio y el NIC.

        Desde el 2026-11-28 también la red que abre el sistema -- Windows, con
        «\\\\servidor\\…» o una unidad de red --: el worker leía el PDF de la red
        y una red callada lo congelaba dentro del lector nativo. Copiado antes
        (``red_smb.traer_del_sistema``, vigilado), un corte es un fallo pasajero.
        De una unidad de red se conserva la ruta sin la letra. Si con la
        carpeta de copias delante la ruta no cabe en Windows, se lee de la red
        como antes.
        """
        if red_smb.por_smb(path):
            partes = red_smb.partes(path)
        elif self._de_la_red_del_sistema(run):
            partes = None
        else:
            return path
        base = Path(self._settings.upload_dir) / self.CARPETA_DE_COPIAS / run.id
        if partes is not None:
            copia = base.joinpath(partes.servidor, partes.recurso, *partes.resto.split("\\"))
        elif (unc := red_smb.partes(path)) is not None:
            copia = base.joinpath(unc.servidor, unc.recurso, *unc.resto.split("\\"))
        else:
            ruta = Path(path)
            unidad = ruta.drive.rstrip(":\\/") or "raiz"
            copia = base.joinpath(unidad, *ruta.parts[1:])
        if partes is None and os.name == "nt" and len(str(copia)) + len(".part") > LARGO_DE_RUTA_EN_WINDOWS:
            return path
        # Segunda llave: pase lo que pase con la ruta, la copia no sale de aquí.
        if base.resolve() not in copia.resolve().parents:
            raise FolderError(f"La ruta de red no es válida: {path}")
        return copia

    def _de_la_red_del_sistema(self, run: FolderRun) -> bool:
        """Si el origen es de red y lo abre el sistema (no el cliente SMB propio): se mira una vez por corrida."""
        if run.copia_del_sistema is None:
            from ...adapters import acceso

            try:
                run.copia_del_sistema = not red_smb.por_smb(run.source) and acceso.es_de_red(run.source)
            except Exception:  # noqa: BLE001 - sin saberlo, se lee como siempre
                logger.debug("no se pudo saber si %s es de red", run.source, exc_info=True)
                run.copia_del_sistema = False
        return bool(run.copia_del_sistema)

    @staticmethod
    def _borrar_la_copia(path: Path, local: Path) -> None:
        """Una copia de la red no se queda ocupando disco cuando su PDF terminó."""
        if local == path:
            return
        try:
            local.unlink(missing_ok=True)
        except OSError:
            logger.warning("no se pudo borrar la copia local %s", local, exc_info=True)

    def _limpiar_las_copias(self, run: FolderRun) -> None:
        """Al terminar o detener una corrida de red, nada suyo queda en la carpeta de copias."""
        if red_smb.por_smb(run.source) or run.copia_del_sistema:
            shutil.rmtree(
                Path(self._settings.upload_dir) / self.CARPETA_DE_COPIAS / run.id, ignore_errors=True
            )
