"""La constancia de cada PDF y lo que se hace con su original al cerrar.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import asdict
from pathlib import Path

from ...adapters import red_smb
from ...domain.garantia import Etapa, Hallazgo, Severidad, salidas_declaradas
from .. import constancia as constancias
from ..constancia import Constancia, EstadoDeEntrega
from ..errores import explicar_fallo
from ..jobs import Job
from . import archivos as disco
from .archivos import unique_path
from .modelo import (
    CONSUMED_DIR,
    EXTENSIONES_DEL_BOT,
    Entrega,
    FolderRun,
    SourceDisposition,
)

logger = logging.getLogger(__name__)


class ConstanciaDeLaCorrida:
    """Escribir la constancia, disponer el original y avisar a la pantalla."""

    def _dispose(self, run: FolderRun, path: Path, huella: tuple[int, int] = (0, 0)) -> bool:
        """Leave, move aside, or delete the original, as the operator chose. Dice si lo movió o lo borró."""
        # El original de una carpeta de red no se toca nunca (`start` ya sólo
        # admite «Dejarlo» ahí; esto es la segunda llave).
        if run.disposition is SourceDisposition.LEAVE or red_smb.por_smb(path):
            return False
        relativa = self._relative(run, path)
        if tuple(huella) == (0, 0):
            # Sin huella no se puede probar que el original de ahora es el que
            # se leyó y se entregó (F9): se deja y se anota.
            run.garantia.anotar(
                str(relativa), Hallazgo(Etapa.ORIGINAL, Severidad.ANOTA, "sin huella: el original se dejó en su sitio")
            )
            self._avisar(
                run,
                f"El original «{relativa}» se dejó en su sitio: no se tomó su huella al leerlo y no se "
                "puede probar que es el mismo que se entregó.",
            )
            return False
        # Sólo el PDF que se leyó. Si cambió desde entonces -- una copia que
        # seguía llegando, alguien que lo sobrescribió --, lo entregado no es
        # lo que hay ahora y borrarlo o apartarlo perdería lo que se añadió.
        if huella != (0, 0):
            try:
                cambio = constancias.huella_del_origen(path) != huella
            except OSError:
                cambio = False  # ya no está: no hay nada que tocar
            if cambio:
                self._avisar(
                    run,
                    f"El original «{relativa}» cambió mientras se procesaba: se dejó en su sitio. "
                    "Vuelva a lanzar la carpeta para procesar la versión nueva.",
                )
                return False
        verbo = "borrar" if run.disposition is SourceDisposition.DELETE else "mover"
        # El libro de la garantía, en el disco antes de lo que no tiene vuelta atrás.
        run.garantia.vaciar()
        try:
            if run.disposition is SourceDisposition.DELETE:
                path.unlink(missing_ok=True)
                return True
            # Bajo `_procesados`, con la misma estructura que tenían. Aplanarlo
            # mezclaría cien expedientes en una carpeta y haría irreversible lo
            # que hasta ahora sólo era moverlos de sitio.
            consumed = run.source / CONSUMED_DIR / relativa.parent
            consumed.mkdir(parents=True, exist_ok=True)
            # Con la espera de quien lo tenga abierto, como al ordenar.
            disco._mover(path, unique_path(consumed, path.name))
        except OSError as error:
            # No poder recoger el original nunca deshace lo ya entregado; pero
            # el operador eligió que no quedara ahí, y tiene que saberlo.
            self._avisar(
                run, f"El original «{relativa}» no se pudo {verbo}: {explicar_fallo(error)}"
            )
            return False
        return True

    def _publish(self, run: FolderRun) -> None:
        """Avisa a la pantalla. Desde un hilo de entrega, a través del bucle.

        Las colas de quienes miran son de asyncio y no se pueden tocar desde
        otro hilo: el aviso se perdía o despertaba tarde a quien esperaba.
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            if self._loop is not None and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._publicar_ya, run)
                return
        self._publicar_ya(run)

    def _publicar_ya(self, run: FolderRun) -> None:
        try:
            self._registry.announce(run.as_dict())
        except Exception:  # noqa: BLE001 - telemetry never breaks the work
            logger.debug("could not publish folder run state", exc_info=True)

    @staticmethod
    def _escribir_constancia(
        ruta: Path, constancia: Constancia, entrega: Entrega, *, carpeta_existe: bool = False
    ) -> None:
        try:
            constancias.escribir(ruta, constancia, carpeta_existe=carpeta_existe)
        except OSError as error:
            logger.warning("no se pudo escribir la constancia %s: %s", ruta, error)
            entrega.fallos.append(f"la constancia de entrega: {explicar_fallo(error)}")

    def _constancia_completa(
        self,
        run: FolderRun,
        job: Job,
        origin: Path,
        huella: tuple[int, int],
        entrega: Entrega,
        *,
        firma: str | None = None,
    ) -> Constancia:
        """La constancia «completa» de un PDF entregado entero, sin escribirla.

        Lleva lo que los generales necesitan de él -- su fila de procesos, sus
        filas del FUID, sus unidades --, para que la corrida que lo salte lo
        siga contando sin abrir nada. Las filas son las que este PDF sumó a la
        corrida, de la habilidad que sea: con sólo las de las actas, relanzar una
        carpeta dejaba sin sus filas a las resoluciones, las matrículas y los
        archivos enteros ya entregados (2026-10-30).

        El tamaño de cada archivo, el que la copia ya comprobó; y con cada PDF,
        sus citas de trece cifras (``Entrega.citas``), para cruzar el RE con el
        expediente sin volver a abrirlo por la red.
        """
        from ..indices import fila_de_proceso, habilidad_del_proceso

        if entrega.archivos is None:
            try:
                rutas = [
                    ruta
                    for ruta in entrega.base.iterdir()
                    if ruta.is_file()
                    and not ruta.name.startswith(Path(constancias.NOMBRE).stem)
                    and not ruta.name.endswith((".part", ".tmp"))
                    # Sólo lo que el bot entrega (PDF y Excel), sin el bloqueo
                    # de un Excel abierto: lo demás aparece y desaparece sin
                    # que la entrega cambie, y anotarlo hacía rehacer el PDF.
                    and ruta.suffix.lower() in EXTENSIONES_DEL_BOT
                    and not constancias.es_ajeno(ruta.name)
                ]
            except OSError:
                rutas = []
        else:
            rutas = entrega.archivos
        informe = job.report or {}
        carpeta = self._carpeta_de(run, origin)
        with run.cerrojo:
            aportadas = [dict(fila) for fila in (run.aportes.get(str(origin)) or ([], [], 0))[0]]
        constancia = Constancia(
            origen=str(self._relative(run, origin)),
            tamano=huella[0],
            modificado_ns=huella[1],
            # Un libro que no se pudo dividir queda retenido: la corrida
            # siguiente lo vuelve a intentar (F4).
            estado=EstadoDeEntrega.RETENIDA if informe.get("division_error") else EstadoDeEntrega.COMPLETA,
            archivos=constancias.archivos_de(entrega.base, sorted(rutas), tamanos=entrega.tamanos),
            habilidad=habilidad_del_proceso(job),
            job_id=job.id,
            # Con los PDF que declaró haber escrito: una completa sin ninguno
            # sólo vale si declaró 0 (F1, ``constancia.verificar``).
            proceso={
                **asdict(fila_de_proceso(job, self._destino_relativo(run, job))),
                "salidas": salidas_declaradas(informe),
            },
            actas=aportadas or [{**fila, "carpeta": carpeta} for fila in informe.get("inventario_actas") or []],
            unidades=[
                {**item, "source_document": origin.name}
                for item in ((informe.get("inventory") or {}).get("items") or [])
            ]
            if not informe.get("indice_electronico")
            else [],
            indice=entrega.indice,
            # Lo que la IA o el sello leyeron para fechar cada documento cuando
            # la capa no lo trae: la auditoría de cierre lo suma a su papel.
            lo_leido=[f for f in informe.get("lo_leido") or [] if isinstance(f, dict)],
            # Los PDF con dos o más sellos de RE distinto: la auditoría los avisa.
            varios_sellos=[v for v in informe.get("varios_sellos") or [] if isinstance(v, dict)],
            # El folio a mano y las marcas de cada hoja: la auditoría razona con ellos.
            folios=dict(informe.get("folios_de_la_esquina") or {}),
            marcas=dict(informe.get("marcas") or {}),
            # La evidencia de cada parámetro y la Revisión con sus motivos
            # (2026-11-18): las métricas y la Revisión las leen después.
            evidencia=dict(informe.get("evidencia") or {}),
            revision=[r for r in informe.get("review_queue") or [] if isinstance(r, dict)],
            decisiones_del_agente=[d for d in informe.get("decisiones_del_agente") or [] if isinstance(d, dict)],
            secuencia_de_anexos=[d for d in informe.get("secuencia_de_anexos") or [] if isinstance(d, dict)],
            # Las hojas de cada documento, para la auditoría (2026-11-20).
            documentos=[
                {"hojas": list(grupo.get("pages") or [])}
                for grupo in informe.get("groups") or []
                if isinstance(grupo, dict)
            ],
            # De la copia que se procesó, que es la del origen: sin otra lectura
            # de la red. La que ya se calculó fuera de los turnos, si la hay.
            firma=firma or self._firma_de(job, origin),
        )
        # Dónde quedó, para corregir el RE en la Revisión aunque la corrida ya no
        # esté en memoria (2026-11-23, ``api.correccion_del_re``).
        if isinstance(job.report, dict):
            job.report["donde_se_entrega_el_re"] = {
                "carpeta": str(entrega.base),
                "constancia": str(entrega.constancia),
                # La raíz del destino, por su índice general.
                "raiz": str(run.destination),
            }
        if entrega.citas:
            citas = {}
            for ruta, suyas in entrega.citas.items():
                try:
                    citas[ruta.relative_to(entrega.base).as_posix()] = suyas
                except ValueError:
                    citas[ruta.name] = suyas
            for archivo in constancia.archivos:
                if str(archivo.get("ruta")) in citas:
                    archivo["citas"] = citas[str(archivo.get("ruta"))]
        return constancia

    def _dejar_constancia(
        self, run: FolderRun, job: Job, origin: Path, huella: tuple[int, int], entrega: Entrega
    ) -> bool:
        """La constancia «completa» de un PDF entregado entero: la próxima corrida lo salta.

        La entrega plana por el camino rápido ya la dejó en su turno
        (``Entrega.cerrada``). Si no, aquí: en la entrega plana, con el turno de
        entregas, el de la carpeta y su cerrojo -- nunca el de la corrida con el
        destino de por medio --; en las demás habilidades, con el cerrojo de
        su carpeta espejo (H6), o con el de la corrida si está apagado.
        """
        if entrega.cerrada is not None:
            cerrada = entrega.cerrada
        else:
            # El libro de la garantía, en el disco antes de lo que no tiene vuelta atrás.
            run.garantia.vaciar()
            constancia = self._constancia_completa(run, job, origin, huella, entrega)
            cerrada = True
            if self._plana(run):
                from ..correccion_del_re import cerrojo_de_la_carpeta

                with self._turno_de(run, entrega.base), cerrojo_de_la_carpeta(entrega.base), self._entregas:
                    self._confirmar(run, origin)
                    try:
                        constancias.escribir(entrega.constancia, constancia)
                    except OSError as error:
                        cerrada = False
                        logger.warning("no se pudo cerrar la constancia de %s: %s", origin.name, error)
                        self._avisar(
                            run, f"No se pudo guardar la constancia de «{origin.name}»: {explicar_fallo(error)}"
                        )
                    # La carpeta del NIC, con este UPD ya dentro: numerada seguida y con
                    # un solo índice.
                    self._ordenar_la_caja(run, entrega.base)
            else:
                from ..correccion_del_re import cerrojo_de_la_carpeta

                with contextlib.ExitStack() as cerrojos:
                    cerrojos.enter_context(self._turno_de(run, entrega.base))
                    if self._entrega_por_espejo(run):
                        cerrojos.enter_context(cerrojo_de_la_carpeta(entrega.base))
                        cerrojos.enter_context(self._entregas)
                    self._confirmar(run, origin)
                    try:
                        with contextlib.nullcontext() if self._entrega_por_espejo(run) else run.cerrojo:
                            constancias.escribir(entrega.constancia, constancia)
                    except OSError as error:
                        cerrada = False
                        logger.warning("no se pudo cerrar la constancia de %s: %s", origin.name, error)
                        self._avisar(
                            run, f"No se pudo guardar la constancia de «{origin.name}»: {explicar_fallo(error)}"
                        )
        if getattr(self._settings, "liberar_salidas", False):
            self._liberar_salidas(job)
        return cerrada

    @staticmethod
    def _firma_de(job: Job, origin: Path) -> str | None:
        """La firma del PDF que se procesó: de su copia local si la hay, si no del origen."""
        for candidata in (Path(str(job.source)) if job.source else None, origin):
            if candidata is None:
                continue
            try:
                if red_smb.por_smb(candidata) or candidata.exists():
                    return constancias.firma_del_origen(candidata)
            except (OSError, red_smb.CredencialesDeRed):
                continue
        return None

    def _liberar_salidas(self, job: Job) -> None:
        """Borra de salidas los PDF que ya están en el destino (ver ``liberar_salidas``)."""
        producido = self._settings.output_dir / job.id
        try:
            for pdf in producido.rglob("*.[pP][dD][fF]"):
                pdf.unlink(missing_ok=True)
        except OSError as error:
            logger.warning("no se pudieron liberar las salidas de %s: %s", job.filename, error)
