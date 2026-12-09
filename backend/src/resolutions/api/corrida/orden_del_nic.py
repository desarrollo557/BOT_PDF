"""El orden de la carpeta del NIC: numerar sus UPD seguidos, un solo índice y apartar lo anterior.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from .. import constancia as constancias
from ..constancia import Constancia, EstadoDeEntrega, Vigencia
from ..errores import explicar_fallo
from . import archivos as disco
from .archivos import _relativa_a, unique_path
from .modelo import (
    _INDICE_POR_UPD,
    EXTENSIONES_DEL_BOT,
    PREFIJO_DE_PASO,
    REEMPLAZADOS_DIR,
    FolderRun,
    _huella_de_la_constancia,
    _indice_a_dict,
    _numeracion_del_nic,
    _sin_el_prefijo,
)

logger = logging.getLogger(__name__)


class OrdenDelNic:
    """Ordenar la caja del NIC tras cada entrega."""

    def _ordenar_la_caja(
        self,
        run: FolderRun,
        carpeta: Path,
        *,
        listado: list[str] | None = None,
        recien: tuple[Path, Constancia] | None = None,
    ) -> None:
        """La carpeta de un NIC como un solo expediente: sus PDF seguidos y un índice.

        Lo dictó el operador el 2026-10-22 ante «DESTINO\\1002194» con dos UPD:
        «no hay necesidad de que crees otro índice electrónico, o que en el
        nombre le coloques primero la UPD; la idea es que por NIC estén sus
        archivos en la raíz de la carpeta del NIC con la estructura número-título».

        - Los PDF de todos sus UPD entregados se numeran seguidos: «01_…»,
          «02_…», «03_…» (renombrando en dos pasos, para que ningún nombre pise
          a otro mientras se mueve). Por la fecha de su documento, en el mismo
          orden que el índice (lo dictó el operador el 2026-11-11), si cada UPD
          los trae numerados así (``indice["por_fecha"]``); si no -- una
          entrega de antes --, por el orden de su ruta y de sus hojas.
        - Un solo «00.INDICE ELECTRONICO.xlsx», con las filas de todos por la
          fecha de cada documento, lo antiguo primero, y el NIC también como
          «Nombre del Expediente» (lo dictó el operador el 2026-11-04); las de
          cada UPD están en su constancia, así que también cuenta el que se
          entregó en una corrida anterior.
        - Lo que se entregaba hasta el 2026-10-21 -- el UPD delante del nombre y
          un índice por UPD -- queda así también: el índice suelto de cada UPD se
          aparta a ``_reemplazados``.

        Sólo toca lo que las constancias completas dicen que entregó el bot: lo
        de una entrega en curso o cortada se ordena cuando termine. Un fallo
        aquí no deshace ninguna entrega: se avisa y la carpeta queda como esté.

        ``listado`` y ``recien``: lo que la entrega plana ya sabe de la carpeta
        -- qué hay en ella y la constancia que acaba de cerrar --, con el
        turno de la carpeta tomado desde entonces. Tras cada UPD se volvía a
        listar la carpeta y a leer esa constancia por la red; en un NIC nuevo
        era todo lo que se leía (H3a, 2026-12-09).
        """
        from ...adapters.indice_electronico import (
            NOMBRE_DEL_INDICE,
            en_orden_cronologico,
            escribir_indice,
            leer_indice,
        )
        from ..correccion_del_re import cerrojo_de_la_carpeta, corregir_con_el_expediente

        # El turno de la carpeta entre equipos y su cerrojo en este proceso: la
        # corrección del RE sin la corrida (``correccion_del_re``) no se cruza
        # con la renumeración, y dos PC con UPD del mismo NIC no renumeran a la
        # vez. Sin el cerrojo de la corrida: con él, cada orden paraba todas las
        # entregas del equipo (2026-11-25). Su memoria, un momento al final.
        with self._turno_de(run, carpeta), cerrojo_de_la_carpeta(carpeta):
            # Un solo listado de la carpeta para todo el orden: qué constancias
            # hay, qué nombres están tomados, qué dejó un orden cortado.
            listado = disco._listado(carpeta) if listado is None else dict.fromkeys(listado)
            sello_de_las_constancias = f"{Path(constancias.NOMBRE).stem}-"
            rutas = sorted(
                carpeta / nombre
                for nombre in listado
                if nombre.startswith(sello_de_las_constancias) and nombre.endswith(".json")
            )
            todas = []
            for ruta in rutas:
                if recien is not None and ruta == recien[0]:
                    # La que se acaba de escribir: la misma que se leería del disco.
                    constancia, esta = constancias.como_se_leeria(recien[1], ruta), True
                else:
                    constancia, esta = constancias.leer_si_hay(ruta)
                if constancia is None and esta:
                    # Una constancia que está y no se dejó leer: sin saber qué es
                    # de quién no se renumera ni se aparta nada. Al relanzar la
                    # carpeta se vuelve a ordenar.
                    logger.warning("no se ordena %s: no se pudo leer %s", carpeta, ruta.name)
                    return
                if constancia is not None:
                    todas.append((ruta, constancia))
            completas = [(ruta, c) for ruta, c in todas if c.estado == EstadoDeEntrega.COMPLETA]
            # Lo que nombran las entregas cortadas («entregando»), que se rehacen:
            # con el turno de la carpeta tomado, ninguna está en marcha.
            de_las_cortadas = {
                str(archivo.get("ruta") or "")
                for _, c in todas
                if c.estado != EstadoDeEntrega.COMPLETA
                for archivo in c.archivos
                if isinstance(archivo, dict)
            }
            # El RE leído a mano que otro documento del NIC cita distinto: aquí
            # están ya todos sus UPD (4251556, 2026-11-24). Antes de renumerar,
            # para que lo numerado lleve el corregido; con las constancias ya
            # leídas, que corrige en su sitio.
            try:
                hechos = corregir_con_el_expediente(carpeta, leidas=completas, en_el_orden=True)
                for hecho in hechos:
                    self._avisar(run, f"RE corregido por el expediente del NIC {carpeta.name}: {hecho}")
                if hechos:
                    listado = disco._listado(carpeta)
            except Exception:  # noqa: BLE001 - el cruce nunca deja la carpeta sin ordenar
                logger.warning("no se pudo cruzar los RE del NIC %s", carpeta, exc_info=True)
            leidas = [
                (ruta, constancia)
                for ruta, constancia in completas
                if all(
                    isinstance(archivo, dict)
                    and type(archivo.get("bytes")) is int
                    and archivo["bytes"] >= 0
                    and constancias.ruta_de_entrega(carpeta, archivo.get("ruta")) is not None
                    for archivo in constancia.archivos
                )
            ]
            if not leidas:
                return
            # Con la barra de Linux: una constancia escrita en Windows -- «5940155\NIC…» --
            # y otra en Docker -- «5940155/NIC…» -- se ordenan por su nombre y no por la
            # barra, que en el texto pone «/» antes que «\» (la revisión, 2026-11-10).
            leidas.sort(key=lambda par: par[1].origen.replace("\\", "/").casefold())
            # Cómo estaba cada una: al final se escriben sólo las que cambiaron.
            como_estaban = [_huella_de_la_constancia(constancia) for _, constancia in leidas]
            de_las_completas = {
                str(archivo.get("ruta") or "") for _, constancia in leidas for archivo in constancia.archivos
            }
            nombres = set(listado)

            def existe(relativa: Path) -> bool:
                if len(relativa.parts) == 1:
                    return relativa.name in nombres
                return (carpeta / relativa).exists()

            def mover(desde: Path, hasta: Path) -> None:
                disco._mover(desde, hasta)
                if desde.parent == carpeta:
                    nombres.discard(desde.name)
                if hasta.parent == carpeta:
                    nombres.add(hasta.name)

            sello = datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                # 0. Lo que un orden cortado a medias dejó con su nombre de paso,
                #    a su nombre: es el que sigue en su constancia.
                for nombre in sorted(n for n in listado if n.startswith(PREFIJO_DE_PASO)):
                    paso = carpeta / nombre
                    original = paso.with_name(nombre.split("-", 2)[2])
                    if original.name not in nombres:
                        mover(paso, original)
                # 1. El índice suelto de cada UPD, como se entregaba antes: sus
                #    filas a la constancia y el archivo, apartado.
                for _, constancia in leidas:
                    sueltos = [a for a in constancia.archivos if _INDICE_POR_UPD.match(str(a.get("ruta") or ""))]
                    for archivo in sueltos:
                        relativa = Path(str(archivo.get("ruta")))
                        hoja = carpeta / relativa
                        if constancia.indice is None and existe(relativa):
                            try:
                                constancia.indice = _indice_a_dict(leer_indice(hoja))
                            except Exception:  # noqa: BLE001 - un índice ilegible no para la carpeta
                                logger.warning("no se pudo leer el índice %s", hoja, exc_info=True)
                        if existe(relativa):
                            apartado = carpeta / REEMPLAZADOS_DIR / sello / hoja.name
                            apartado.parent.mkdir(parents=True, exist_ok=True)
                            mover(hoja, apartado)
                        constancia.archivos.remove(archivo)
                # 2. Los PDF, numerados seguidos por el orden de su UPD (o por la
                #    fecha de cada documento: ``_numeracion_del_nic``).
                plan, filas = _numeracion_del_nic([constancia for _, constancia in leidas])
                cambios = [(archivo, actual, nuevo) for archivo, actual, nuevo in plan if nuevo != actual and existe(actual)]
                # Primero todos a un nombre de paso, después a su número: así el
                # «02» de un UPD no pisa el «02» que otro está dejando libre.
                de_paso = []
                try:
                    for puesto, (archivo, actual, nuevo) in enumerate(cambios):
                        paso = carpeta / actual.with_name(f"{PREFIJO_DE_PASO}{puesto}-{actual.name}")
                        mover(carpeta / actual, paso)
                        de_paso.append((archivo, paso, nuevo))
                    for archivo, paso, nuevo in de_paso:
                        destino = carpeta / nuevo
                        if existe(nuevo):
                            if nuevo.as_posix() in de_las_cortadas and nuevo.as_posix() not in de_las_completas:
                                # El resto de una entrega cortada con su nombre final:
                                # se aparta -- ese PDF se rehace entero -- y no sale «(2)».
                                apartado = carpeta / REEMPLAZADOS_DIR / sello / nuevo.name
                                apartado.parent.mkdir(parents=True, exist_ok=True)
                                mover(destino, apartado)
                            else:
                                # Un archivo que no es del bot ocupa el nombre: no se pisa.
                                destino = unique_path(destino.parent, destino.name)
                        mover(paso, destino)
                        archivo["ruta"] = destino.relative_to(carpeta).as_posix()
                finally:
                    # Cortado a medias -- un PDF que sigue abierto en un visor --:
                    # lo que quedó con su nombre de paso vuelve al suyo, sin pisar
                    # nada, y las constancias dicen dónde quedó cada uno. Sin esto
                    # la corrida siguiente veía «falta … en el destino» y rehacía
                    # un UPD que ya estaba entregado.
                    for archivo, paso, _ in de_paso:
                        try:
                            if paso.exists():
                                vuelta = carpeta / str(archivo["ruta"])
                                if vuelta.exists():
                                    vuelta = unique_path(vuelta.parent, vuelta.name)
                                os.replace(paso, vuelta)
                                archivo["ruta"] = vuelta.relative_to(carpeta).as_posix()
                        except OSError:
                            logger.warning("no se pudo devolver %s a su nombre", paso, exc_info=True)
                    # Sólo las que cambiaron: con cuatro UPD en el NIC, reescribir
                    # las cuatro en cada entrega eran cuatro renombres de casi un
                    # segundo cada uno (2026-11-25).
                    for (ruta, constancia), antes in zip(leidas, como_estaban, strict=True):
                        if _huella_de_la_constancia(constancia) != antes:
                            constancias.escribir(ruta, constancia, carpeta_existe=True)
                # 3. Un solo índice, con las filas de todos sus UPD.
                nic = territorial = None
                for _, constancia in leidas:
                    datos = constancia.indice or {}
                    nic = nic or datos.get("nic")
                    territorial = territorial or datos.get("territorial")
                if any(constancia.indice for _, constancia in leidas):
                    # Por la fecha de cada documento, lo antiguo primero, y
                    # «Nombre del Expediente» = el NIC (lo dictó el operador el
                    # 2026-11-04). Nunca el UPD (2026-10-22). Los PDF llevan el
                    # mismo puesto que su fila (2026-11-11), salvo los de una
                    # entrega de antes, que guardan el orden de sus hojas. Se
                    # arma en este equipo y va de una sola copia (``guardar_libro``).
                    indice = escribir_indice(
                        carpeta,
                        en_orden_cronologico(filas),
                        nic=nic,
                        territorial=territorial,
                        nombre_del_expediente=nic,
                        armado_en_local=True,
                    )
                    with run.cerrojo:
                        # En el libro general, una hoja por NIC y no una por UPD.
                        for _, constancia in leidas:
                            run.indices.pop(Path(constancia.origen).stem, None)
                        run.anotar_indice(carpeta.name, indice)
                    if len(filas) != len(plan):
                        self._avisar(
                            run,
                            f"«{carpeta.name}»: el índice lleva {len(filas)} filas y la carpeta "
                            f"{len(plan)} PDF; revise el índice.",
                        )
                elif NOMBRE_DEL_INDICE in nombres:
                    with run.cerrojo:
                        run.anotar_indice(carpeta.name, carpeta / NOMBRE_DEL_INDICE)
            except Exception as error:  # noqa: BLE001 - las entregas ya están hechas
                logger.warning("no se pudo ordenar la carpeta %s", carpeta, exc_info=True)
                self._avisar(run, f"«{carpeta.name}»: no se pudo ordenar la carpeta del NIC: {explicar_fallo(error)}")

    def _apartar_lo_anterior(
        self,
        run: FolderRun,
        base: Path,
        constancia: Constancia | None,
        vigencia: Vigencia,
        *,
        prefijo: str = "",
        listado: Mapping[str, os.DirEntry] | None = None,
        proteger: set[str] | None = None,
    ) -> bool:
        """Aparta lo que se entregó antes de rehacer un PDF, para no dejar «(2)». Dice si apartó algo.

        ``listado``: el de ``base`` que ya tiene quien llama (``_listado``), para
        no volver a listarla ni preguntar por cada archivo al destino.
        ``proteger``: lo que nombra la constancia completa de otro PDF de la
        carpeta (``_nombrados_por_otros``): eso nunca se aparta.

        Con constancia, exactamente lo que ella dice que se entregó. Sin ella
        (una entrega de antes de que existiera), sólo lo que el bot produce --
        los PDF y los Excel de la carpeta del PDF --: un archivo que el operador
        dejó ahí por su cuenta no es del bot y no se toca (lo pidió el operador
        el 2026-10-20: «que actúe estrictamente según lo seleccionado»).
        Se mueve a ``_reemplazados/<fecha>``, no se borra: es trabajo entregado,
        y si sobra lo decide el operador.
        """
        sello = datetime.now().strftime("%Y%m%d-%H%M%S")
        apartado = base / REEMPLAZADOS_DIR / sello
        if constancia is None:
            try:
                # Del listado (``DirEntry.is_file`` sale de él): sin una pregunta
                # al destino por cada archivo de la carpeta del NIC.
                entradas = list(listado.values()) if listado is not None else list(os.scandir(base))
                rutas = [
                    base / entrada.name
                    for entrada in entradas
                    if entrada.is_file()
                    and Path(entrada.name).suffix.lower() in EXTENSIONES_DEL_BOT
                    # El bloqueo de un Excel abierto no es una entrega.
                    and not constancias.es_ajeno(entrada.name)
                    # En la carpeta compartida de una caja, sólo lo de este PDF. Con
                    # `_sin_el_prefijo`: al entregar «02.pdf», el «02_RESPUESTA.pdf»
                    # ya numerado de «01.pdf» no es suyo (la revisión, 2026-11-10).
                    and (
                        not prefijo
                        or _sin_el_prefijo(entrada.name, prefijo) != entrada.name
                        # Su índice suelto de antes, «00.INDICE ELECTRONICO UPD….xlsx».
                        # Sólo el Excel y con el espacio delante: con un origen de
                        # sólo dígitos («1.pdf») atrapaba el PDF de otro UPD cuyo
                        # RE acaba en esa cifra (la revisión, 2026-11-26).
                        or (
                            Path(entrada.name).suffix.lower() == ".xlsx"
                            and Path(entrada.name).stem.endswith(" " + prefijo.rstrip("_"))
                        )
                    )
                ]
            except OSError:
                rutas = []
        else:
            rutas = [
                ruta
                for archivo in constancia.archivos
                if (ruta := constancias.ruta_de_entrega(base, archivo.get("ruta"))) is not None
            ]
        movidos = 0
        for ruta in rutas:
            if ruta.name.startswith(Path(constancias.NOMBRE).stem):
                continue
            if proteger and _relativa_a(ruta, base) in proteger:
                continue
            if listado is not None and ruta.parent == base:
                if ruta.name not in listado:
                    continue
            elif not ruta.exists():
                continue
            if ruta.suffix.lower() not in EXTENSIONES_DEL_BOT or constancias.es_ajeno(ruta.name):
                # Una constancia de antes del 2026-10-27 anotaba todo lo que
                # hubiera en la carpeta, también lo del operador: eso no se aparta.
                continue
            try:
                relativa = ruta.relative_to(base)
                (apartado / relativa).parent.mkdir(parents=True, exist_ok=True)
                disco._mover(ruta, apartado / relativa)
                movidos += 1
            except (OSError, ValueError) as error:
                logger.warning("no se pudo apartar %s: %s", ruta, error)
        if movidos:
            self._avisar(
                run,
                f"«{base.name}»: la entrega anterior ({vigencia}) se rehízo; lo que había "
                f"quedó en {REEMPLAZADOS_DIR}\\{sello}.",
            )
        return movidos > 0
