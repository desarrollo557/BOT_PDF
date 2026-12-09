"""La verificación de lo ya entregado: repartir el lote, la vigencia de cada constancia y las filas que se suman o se retiran.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .. import constancia as constancias
from ..constancia import Constancia, Vigencia
from ..retomar import Retomar
from . import archivos as disco
from .modelo import (
    DECISION_NUEVO,
    DECISION_OTRA_VEZ,
    DECISION_SE_COMPARA,
    DECISION_SE_REHACE,
    DECISION_YA_ENTREGADO,
    MOTIVO_SIN_CARPETA,
    REEMPLAZADOS_DIR,
    FolderRun,
    _sin_el_prefijo,
)
from .rutas import RutasDeLaCorrida

logger = logging.getLogger(__name__)


class VerificacionDeLoEntregado:
    """Qué se salta, qué se rehace y qué filas del FUID cuentan."""

    def _repartir(
        self, run: FolderRun, encontrados: list[Path], huellas: dict[str, tuple[int, int]]
    ) -> tuple[list[Path], list[tuple[Path, Constancia | None]]]:
        """Lo pendiente y lo ya entregado, según la constancia de cada PDF.

        Las constancias se miran a la vez (``_mirar_las_constancias``); lo que
        se decide con ellas, en orden y en este hilo. Lo que el recorrido mandó
        por el carril rápido (``DestinoListado.sin_carpeta``: ni su carpeta ni
        la de su constancia están en el destino) es nuevo sin mirar nada, que
        es lo que diría su constancia: no hay ninguna (2026-11-26).
        """
        pending: list[Path] = []
        entregados: list[tuple[Path, Constancia | None]] = []
        por_mirar = [path for path in encontrados if str(path) not in run.seen and str(path) not in run.encolados]
        for path in por_mirar:
            if str(path) in huellas:
                run.huellas_del_origen[str(path)] = huellas[str(path)]
        destino = run.destino_listado
        nuevos = destino.sin_carpeta if destino is not None else set()
        sin_carpeta = [str(path) in nuevos for path in por_mirar]
        miradas = iter(
            self._mirar_las_constancias(
                run, [path for path, nuevo in zip(por_mirar, sin_carpeta, strict=True) if not nuevo]
            )
        )
        for path, nuevo in zip(por_mirar, sin_carpeta, strict=True):
            key = str(path)
            relativa = str(self._relative(run, path))
            if nuevo:
                nuevos.discard(key)
                # Su huella, como la de cualquier otro que se va a procesar.
                self._tomar_la_huella(run, path)
                self._anotar_la_verificacion(run, relativa, DECISION_NUEVO, MOTIVO_SIN_CARPETA)
                pending.append(path)
                continue
            vigencia, constancia, con_pdf_entregado = next(miradas)
            if run.retomar == Retomar.NO:
                motivo = run.motivos.pop(key, "")
                if vigencia is Vigencia.VIGENTE:
                    self._anotar_la_verificacion(run, relativa, DECISION_YA_ENTREGADO, motivo)
                    entregados.append((path, constancia))
                    # Su huella no hace falta: no se va a procesar.
                    run.huellas_del_origen.pop(key, None)
                    continue
                if vigencia is Vigencia.SIN_CONSTANCIA and con_pdf_entregado:
                    run.sin_constancia += 1
                    self._anotar_la_verificacion(
                        run,
                        relativa,
                        DECISION_YA_ENTREGADO,
                        "su carpeta ya trae PDF entregados por una corrida de antes, sin constancia",
                    )
                    entregados.append((path, None))
                    run.huellas_del_origen.pop(key, None)
                    continue
                if vigencia in (Vigencia.INCOMPLETA, Vigencia.ORIGEN_CAMBIADO):
                    run.a_rehacer[key] = (vigencia, constancia)
                    self._anotar_la_verificacion(run, relativa, DECISION_SE_REHACE, motivo)
                else:
                    self._anotar_la_verificacion(run, relativa, DECISION_NUEVO, motivo)
            elif run.retomar == Retomar.TODO:
                # Todo otra vez, y lo entregado antes se aparta para no dejar
                # cada archivo con su «(2)» al lado.
                motivo = run.motivos.pop(key, "")
                if constancia is not None or con_pdf_entregado:
                    run.a_rehacer[key] = (vigencia, constancia)
                    self._anotar_la_verificacion(
                        run, relativa, DECISION_OTRA_VEZ, f"se eligió procesar todo otra vez ({motivo})"
                    )
                else:
                    self._anotar_la_verificacion(run, relativa, DECISION_NUEVO, motivo)
            else:
                self._anotar_la_verificacion(
                    run,
                    relativa,
                    DECISION_SE_COMPARA,
                    "se eligió sólo revisar: se compara con el destino sin procesar nada"
                    if run.retomar == Retomar.REVISAR
                    else "se eligió retomar: se compara con el destino y se procesa sólo lo que falte",
                )
            pending.append(path)

        for path in pending:
            run.garantia.descubierto(str(self._relative(run, path)))
        return pending, entregados

    def _mirar_las_constancias(
        self, run: FolderRun, paths: list[Path]
    ) -> list[tuple[Vigencia | None, Constancia | None, bool]]:
        """Por cada PDF: qué dice su constancia, y si su carpeta ya trae PDF entregados.

        Varios a la vez (``verificar_a_la_vez``): cada uno son unas cuantas
        lecturas del destino -- la constancia, el listado de su carpeta, el
        tamaño de lo entregado -- y del origen, y en el disco que Docker monta
        cada lectura es un milisegundo de espera. Una tras otra, relanzar mil
        PDF ya entregados eran 16 s (2026-10-28). El orden de la respuesta es
        el de ``paths``. Cada hilo sólo escribe las entradas de su PDF.

        La huella del origen se toma aquí, una vez: la verificación la usa y
        la constancia la guarda al entregar.
        """
        if run.retomar not in (Retomar.NO, Retomar.TODO):
            # Retomar o revisar: se compara con el destino al procesar cada uno.
            for path in paths:
                self._tomar_la_huella(run, path)
            return [(None, None, False)] * len(paths)

        def mirar(path: Path) -> tuple[Vigencia | None, Constancia | None, bool]:
            self._tomar_la_huella(run, path)
            vigencia, constancia = self._vigencia(run, path)
            sin_constancia = constancia is None if run.retomar == Retomar.TODO else vigencia is Vigencia.SIN_CONSTANCIA
            return vigencia, constancia, sin_constancia and self._tiene_pdf_entregado(run, path)

        a_la_vez = max(1, int(getattr(self._settings, "verificar_a_la_vez", 1) or 1))
        if a_la_vez == 1 or len(paths) < 2:
            return [mirar(path) for path in paths]
        with ThreadPoolExecutor(max_workers=min(a_la_vez, len(paths)), thread_name_prefix="verificar") as hilos:
            return list(hilos.map(mirar, paths))

    @staticmethod
    def _tomar_la_huella(run: FolderRun, path: Path) -> None:
        """Tamaño y fecha del origen, si el listado no los trajo (una carpeta del equipo)."""
        if str(path) in run.huellas_del_origen:
            return
        try:
            run.huellas_del_origen[str(path)] = constancias.huella_del_origen(path)
        except OSError:
            run.huellas_del_origen[str(path)] = (0, 0)

    @staticmethod
    def _anotar_la_verificacion(run: FolderRun, relativa: str, decision: str, motivo: str) -> None:
        """Lo que se decidió de un PDF al verificarlo, para el análisis y para el registro del servicio."""
        run.verificaciones[relativa] = (decision, motivo)
        logger.info("verificación «%s»: %s — %s", relativa, decision, motivo or "sin detalle")

    def _vigencia(self, run: FolderRun, path: Path) -> tuple[Vigencia, Constancia | None]:
        """Qué dice la constancia de un PDF -- la suya o, si es de actas, la del espejo --."""
        rutas = [
            (self._ruta_de_la_constancia(run, path, actas=False), False),
            (self._ruta_de_la_constancia(run, path, actas=True), True),
        ]
        if self._plana(run):
            # Una entrega de antes del 2026-10-21, en su subcarpeta UPD: también
            # vale, para que «Saltar lo ya entregado» no repita lo ya pagado.
            rutas.append((self._entrega_de_antes(run, path) / constancias.NOMBRE, False))
            # Ni la de sus actas ni la de antes si el listado de la raíz asegura
            # que su carpeta no está (H2, 2026-12-09): una ida y vuelta a la red
            # por cada una, en la toma, que no podía encontrar nada.
            rutas = rutas[:1] + [
                (ruta, actas) for ruta, actas in rutas[1:] if not self._no_esta_en_el_destino(run, ruta.parent)
            ]
        danada = None
        for ruta, actas in rutas:
            constancia, esta = constancias.leer_si_hay(ruta)
            if constancia is not None:
                base = ruta.parent.parent if actas else ruta.parent
                # La huella que ya trajo el listado, si la hay: en una carpeta
                # de red, preguntarla otra vez es una ida y vuelta por PDF.
                huella = run.huellas_del_origen.get(str(path))
                verificacion = constancias.verificar(constancia, path, base, huella=huella)
                run.motivos[str(path)] = verificacion.motivo
                if verificacion.a_medio_ordenar:
                    run.cajas_por_ordenar.add(base)
                if verificacion.fecha_nueva is not None:
                    self._recordar_la_fecha(run, ruta, constancia, verificacion.fecha_nueva)
                return verificacion.vigencia, constancia
            if esta and danada is None:
                danada = ruta
        if danada is not None:
            run.motivos[str(path)] = f"la constancia de entrega está dañada y no se pudo leer («{danada.name}»)"
            return Vigencia.INCOMPLETA, None
        run.motivos[str(path)] = (
            "no tiene constancia de entrega: no se había entregado"
        )
        return Vigencia.SIN_CONSTANCIA, None

    def _no_esta_en_el_destino(self, run: FolderRun, carpeta: Path) -> bool:
        """Si el listado de la raíz del destino asegura que ``carpeta`` no está (H2, ``toma_con_lo_listado``).

        Sólo lo seguro: ``DestinoListado.existe`` dice ``False`` cuando la
        carpeta de la raíz donde iría no está. Lo que no sabe -- sin listado, o
        la de la raíz sí está -- se lee, como siempre. Vale mientras dura el
        recorrido (``run.destino_listado``): lo que esta corrida entrega después
        ya lo tomó, y la entrega plana no escribe ni en el espejo de las actas
        ni en la subcarpeta UPD de antes.
        """
        if not getattr(self._settings, "toma_con_lo_listado", False):
            return False
        destino = run.destino_listado
        return destino is not None and destino.existe(carpeta) is False

    def _recordar_la_fecha(self, run: FolderRun, ruta: Path, constancia: Constancia, fecha: int) -> None:
        """El origen se copió o se movió y su SHA-256 dice que es el mismo: se guarda su fecha nueva.

        Sin esto cada vuelta volvía a leer el PDF entero -- por la red, si es
        de la red -- para llegar a la misma conclusión. Es el archivo del bot
        en el destino; si no se deja escribir, la próxima vez se vuelve a
        comparar, que es lo de antes.

        La constancia se relee del disco dentro del cerrojo y del turno de su
        carpeta: la que se leyó al verificar pudo quedar vieja -- otro equipo, o
        el orden de la carpeta del NIC, la renumeró entretanto --, y escribirla
        tal cual deshacía esa renumeración (2026-11-25).
        """
        from ..correccion_del_re import cerrojo_de_la_carpeta

        constancia.modificado_ns = fecha
        # En la entrega plana, el cerrojo de su carpeta (el que toma el orden
        # del NIC) y no el de la corrida (``FolderRun.cerrojo``).
        cerrojo = cerrojo_de_la_carpeta(ruta.parent) if self._plana(run) else run.cerrojo
        try:
            with self._turno_de(run, ruta.parent), cerrojo:
                actual = constancias.leer(ruta) or constancia
                actual.modificado_ns = fecha
                constancias.escribir(ruta, actual)
        except OSError:
            logger.warning("no se pudo guardar la fecha nueva del origen en %s", ruta, exc_info=True)
        except Exception:  # noqa: BLE001 - el turno ocupado: se vuelve a comparar la próxima vez
            logger.warning("no se pudo guardar la fecha nueva del origen en %s", ruta, exc_info=True)

    def _tiene_pdf_entregado(self, run: FolderRun, path: Path) -> bool:
        carpeta = self._output_dir(run, path)
        try:
            if carpeta.is_dir() and any(carpeta.glob(f"{self._prefijo(run, path)}*.[pP][dD][fF]")):
                return True
            # Y la de antes, en su subcarpeta UPD.
            antes = self._entrega_de_antes(run, path)
            return self._plana(run) and antes.is_dir() and any(antes.glob("*.[pP][dD][fF]"))
        except OSError:
            return False

    def _entrega_de_antes(self, run: FolderRun, origin: Path) -> Path:
        """Dónde quedaba lo de un PDF antes de la entrega plana: «DESTINO\\caja\\UPD…»."""
        relativa = self._relative(run, origin)
        return run.destination / relativa.parent / relativa.stem

    def _apartar_la_entrega_de_antes(
        self, run: FolderRun, origin: Path, carpeta: Path, *, listado: Mapping[str, os.DirEntry] | None = None
    ) -> bool:
        """La subcarpeta UPD de una entrega de antes, apartada entera al rehacer el PDF.

        A `_reemplazados` de su caja, no a la basura: es trabajo entregado. Así la
        caja queda sólo con la forma nueva, sin el mismo documento dos veces.
        """
        antes = self._entrega_de_antes(run, origin)
        if antes == carpeta:
            return False
        if listado is not None and antes.parent == carpeta:
            # Del listado que ya se tiene de la carpeta del NIC: sin otra pregunta al destino.
            entrada = listado.get(antes.name)
            if entrada is None or not entrada.is_dir():
                return False
        elif not antes.is_dir():
            return False
        sello = datetime.now().strftime("%Y%m%d-%H%M%S")
        apartado = carpeta / REEMPLAZADOS_DIR / sello / antes.name
        try:
            apartado.parent.mkdir(parents=True, exist_ok=True)
            disco._mover(antes, apartado)
        except OSError as error:
            logger.warning("no se pudo apartar la entrega de antes %s: %s", antes, error)
            return False
        self._avisar(
            run,
            f"«{antes.name}»: la entrega de antes, en su subcarpeta, quedó en "
            f"{REEMPLAZADOS_DIR}\\{sello}; ahora sus archivos van en la carpeta de la caja.",
        )
        return True

    def _contar_lo_ya_entregado(
        self, run: FolderRun, path: Path, constancia: Constancia | None
    ) -> None:
        """Lo que un PDF ya entregado aporta a los inventarios generales, sin procesarlo.

        Sin esto, relanzar una carpeta para tomar diez PDF nuevos reescribía
        los generales con esos diez y nada más.
        """
        from ...adapters.excel_inventory import FilaDeProceso
        from ...adapters.indice_electronico import NOMBRE_DEL_INDICE

        relativa = str(self._relative(run, path))
        paginas = (constancia.proceso or {}).get("paginas") if constancia is not None else None
        run.garantia.ya_entregado(relativa, paginas if isinstance(paginas, int) else None)
        carpeta = self._output_dir(run, path)
        nota = (
            "ya estaba entregado: no se volvió a procesar"
            if constancia
            else "entregado por una corrida anterior, sin constancia de entrega"
        )
        fila = None
        if constancia and constancia.proceso:
            try:
                # Sólo sus campos: la constancia guarda además lo que declaró
                # para la garantía de la entrega («salidas»).
                campos = {k: v for k, v in constancia.proceso.items() if k in FilaDeProceso.__dataclass_fields__}
                fila = FilaDeProceso(**{**campos, "estado": "Ya entregado", "observaciones": nota})
            except TypeError:
                fila = None
        run.procesos[relativa] = fila or FilaDeProceso(
            pdf=path.name,
            habilidad=(constancia.habilidad if constancia else "") or "—",
            lectura="—",
            entrega="—",
            paginas=0,
            documentos=0,
            en_revision=0,
            estado="Ya entregado",
            inicio=None,
            duracion="—",
            paginas_pagadas=0,
            operador=run.operator or "",
            destino=self._relativa_al_destino(run, carpeta),
            observaciones=nota,
        )
        if constancia is None:
            if run.tipo == "diploma":
                run.carpetas_con_fuid[self._relativa_al_destino(run, carpeta)] = carpeta
            return
        if constancia.habilidad == "Libro de diplomas":
            run.carpetas_con_fuid[self._relativa_al_destino(run, carpeta)] = carpeta
        if constancia.actas:
            self._sumar_filas_de_actas(run, constancia.actas)
        if constancia.unidades:
            run.manifest.extend(constancia.unidades)
        nombre_del_indice = self._nombre_del_indice(run, path, NOMBRE_DEL_INDICE)
        entregados = {str(archivo.get("ruta")) for archivo in constancia.archivos}
        prefijo = f"{path.stem}_"
        if self._plana(run) and (
            nombre_del_indice in entregados
            # `_sin_el_prefijo` y no `startswith`: de «01.pdf», «01_RECLAMO.pdf»
            # ya está en su puesto y no se ordena en cada relanzamiento.
            or any(_sin_el_prefijo(r, prefijo) != r for r in entregados)
        ):
            # Entregado a la manera de antes -- su UPD delante y su propio
            # índice --, o mal numerado con el nombre de su origen dentro
            # («01_NIC 5940155-11_01_DOCUMENTO.pdf», 2026-11-10): se ordena la
            # carpeta del NIC sin volver a procesarlo.
            run.cajas_por_ordenar.add(carpeta)
        elif self._plana(run) and constancia.indice is not None:
            run.anotar_indice(carpeta.name, carpeta / NOMBRE_DEL_INDICE)
        elif nombre_del_indice in entregados:
            run.anotar_indice(self._clave_del_indice(run, path, carpeta), carpeta / nombre_del_indice)
        elif self._plana(run) and NOMBRE_DEL_INDICE in entregados:
            # Una entrega de antes, en su subcarpeta UPD: su índice está ahí.
            run.anotar_indice(path.stem, self._entrega_de_antes(run, path) / NOMBRE_DEL_INDICE)

    @staticmethod
    def _con_los_folios_del_cliente(run: FolderRun, fila: dict, origin: Path) -> dict:
        """Le pone a la fila la caja que el cliente anota de su UPD y, si es de un PDF entero, sus hojas."""
        from ...adapters.fuid_actas_de_grado import ubicacion
        from ...adapters.fuid_de_la_entrega import PDF_ENTERO

        _caja, upd = ubicacion(str(fila.get("carpeta") or ""), origin.name)
        if upd in run.cajas_del_cliente:
            fila["caja_del_cliente"] = run.cajas_del_cliente[upd]
        if not run.folios_del_cliente or not (fila.get("entero") or fila.get("tipo") == PDF_ENTERO):
            return fila
        if upd in run.folios_del_cliente:
            fila["folios_del_cliente"] = run.folios_del_cliente[upd]
        return fila

    @staticmethod
    def _sumar_filas_de_actas(run: FolderRun, filas: list[dict]) -> None:
        run.inventario_filas.extend(filas)
        for fila in filas:
            # Con la clave única de su carpeta en el destino: también las de
            # una constancia de antes, anotadas con la otra.
            carpeta = RutasDeLaCorrida._carpeta_canonica(run, str(fila.get("carpeta") or ""))
            if carpeta:
                fila["carpeta"] = carpeta
            run.filas_por_carpeta.setdefault(carpeta, []).append(fila)
            run.version_de_carpeta[carpeta] = run.version_de_carpeta.get(carpeta, 0) + 1

    @staticmethod
    def _apartar_hasta_cerrar(run: FolderRun, origin: Path, filas: list[dict], carpeta: str) -> None:
        """Las filas del FUID de un PDF, apartadas hasta que su constancia quede cerrada (F6).

        Se sumaban al copiar, antes de saber si el PDF llegaba: un PDF cuya
        entrega fallaba dejaba sus filas en el FUID de su carpeta. Con el
        cerrojo de la corrida tomado.
        """
        apartadas, carpetas = run.filas_por_sumar.setdefault(str(origin), ([], set()))
        apartadas.extend(filas)
        carpetas.add(carpeta)

    def _sumar_lo_cerrado(self, run: FolderRun, origin: Path) -> bool:
        """Las filas del FUID de un PDF ya cerrado, a la corrida. Dice si había alguna."""
        with run.cerrojo:
            filas, carpetas = run.filas_por_sumar.pop(str(origin), ([], set()))
            if filas:
                self._sumar_filas_de_actas(run, filas)
            # El FUID de cada subcarpeta, en cuanto se suelte el cerrojo.
            run.fuid_pendientes.update(carpetas)
        return bool(filas or carpetas)

    def _retirar_lo_no_cerrado(self, run: FolderRun, origin: Path) -> None:
        """Lo que sumó un PDF que no quedó cerrado sale de la corrida (F6).

        Sus filas no estaban en el FUID todavía; sus unidades y sus cuentas sí.
        Se quitan ahora, y no en su reintento: un PDF que no vuelve a
        intentarse no puede dejar nada suyo en lo que se entrega.
        """
        with run.cerrojo:
            if str(origin) in run.aportes or str(origin) in run.filas_por_sumar:
                self._retirar_lo_que_sumo(run, origin)

    @staticmethod
    def _retirar_lo_que_sumo(run: FolderRun, origin: Path) -> None:
        """Quita lo que este PDF sumó en un intento anterior de la misma corrida.

        Una entrega que quedó incompleta vuelve en la vuelta final y se suma
        otra vez: sin esto, sus actas salían dos veces en el Excel y sus
        unidades dos veces en el manifiesto (2026-10-27). Se quita por
        identidad, no por contenido: dos actas iguales de dos libros son dos.
        """
        # Lo que esperaba a que su PDF se cerrara, también (F6).
        run.filas_por_sumar.pop(str(origin), None)
        antes = run.aportes.pop(str(origin), None)
        if antes is None:
            return
        filas, unidades, resoluciones = antes
        if filas:
            fuera = {id(fila) for fila in filas}
            run.inventario_filas[:] = [f for f in run.inventario_filas if id(f) not in fuera]
            for suyas in run.filas_por_carpeta.values():
                suyas[:] = [f for f in suyas if id(f) not in fuera]
            for fila in filas:
                carpeta = str(fila.get("carpeta") or "")
                run.version_de_carpeta[carpeta] = run.version_de_carpeta.get(carpeta, 0) + 1
            # Mismo número de filas, otro contenido: que se vuelva a escribir.
            run.inventario_escritas = -1
        if unidades:
            fuera = {id(unidad) for unidad in unidades}
            run.manifest[:] = [u for u in run.manifest if id(u) not in fuera]
            run.manifiesto_escrito = -1
        run.resolutions -= resoluciones
