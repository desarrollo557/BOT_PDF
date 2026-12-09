"""Las correcciones desde la pantalla: el nombre de un PDF, el del FUID y el RE.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

import os
from pathlib import Path

from .. import constancia as constancias
from ..errores import explicar_fallo
from ..jobs import Job
from .modelo import FolderRun, _orden_del_archivo, _prefijo_de_la_constancia


class CorreccionesDeLaCorrida:
    """Corregir lo ya entregado de una corrida sin volver a leerlo."""

    def tiene_la_corrida(self, job) -> bool:
        """Si la corrida del trabajo sigue en memoria: sus correcciones van por ella."""
        run = self._runs.get(str((getattr(job, "origen", None) or {}).get("id") or ""))
        return run is not None and job.id in run.job_ids

    def donde_se_entrega(self, job) -> dict[str, str] | None:
        """Dónde deja la corrida lo de este trabajo en el destino; ``None`` fuera de una corrida en memoria.

        Para la Revisión de nombres (2026-11-17): se guarda con los nombres por
        confirmar del trabajo, y con ello se corrige en el destino aunque la
        corrida ya no esté -- tras un reinicio --. Son las rutas que usa la
        entrega, no unas que se le parezcan: el espejo de sus actas, la carpeta
        de sus PDF, sus dos constancias y el FUID general.
        """
        run = self._runs.get(str((getattr(job, "origen", None) or {}).get("id") or ""))
        if run is None or job.id not in run.job_ids:
            return None
        origen = run.source / job.filename
        return {
            "espejo": str(self._espejo(run, origen)),
            "carpeta": str(self._output_dir(run, origen, job)),
            "constancia_de_actas": str(self._ruta_de_la_constancia(run, origen, actas=True)),
            "constancia": str(self._ruta_de_la_constancia(run, origen, actas=False)),
            "general": str(self._ruta_del_inventario(run)),
            # La raíz, por su índice general (la corrección del RE, 2026-11-23).
            "raiz": str(run.destination),
        }

    def corregir_nombre(self, job: Job, pagina: int, viejo: dict, nuevo: dict) -> list[str]:
        """Lleva al destino el nombre que el operador corrigió en la Revisión (2026-11-17).

        Todo junto, porque una corrección que aterriza en uno solo es peor que
        ninguna: el PDF del estudiante en el espejo, la constancia de su PDF de
        origen -- sin ella, la corrida siguiente daría el PDF por faltante y lo
        volvería a procesar y a pagar -- y su fila en la corrida, de donde salen
        el FUID de la subcarpeta y el general, que se reescriben.

        ``viejo`` y ``nuevo`` traen «nombre», «archivo_generado» y «salida» (la
        ruta del PDF dentro del trabajo, que es la misma dentro del espejo).
        Devuelve lo que no se pudo hacer, para decírselo al operador. Fuera de
        una corrida de carpeta, nada. Desde la Revisión por campo (2026-11-28),
        ``nuevo`` puede traer «datos»: las demás claves de la fila que cambian
        -- la cédula, la fecha, el número del acta, el folio --, que van igual a
        su fila en la corrida y en la constancia.
        """
        avisos: list[str] = []
        run = self._runs.get(str((job.origen or {}).get("id") or ""))
        if run is None or job.id not in run.job_ids:
            return avisos
        origen: Path | None = None
        carpeta = ""
        with run.cerrojo:
            for clave, (suyas, _registro, _unidades) in run.aportes.items():
                for fila in suyas:
                    if (
                        fila.get("pagina_inicial") == pagina
                        and fila.get("archivo_generado") == viejo.get("archivo_generado")
                        and fila.get("nombre") == viejo.get("nombre")
                        and str(fila.get("archivo") or "") == Path(clave).name
                    ):
                        fila["nombre"] = nuevo["nombre"]
                        fila["archivo_generado"] = nuevo.get("archivo_generado")
                        for campo in ("revision_del_nombre", "asunto"):
                            if campo in nuevo:
                                fila[campo] = nuevo[campo]
                        fila.update(nuevo.get("datos") or {})
                        origen, carpeta = Path(clave), str(fila.get("carpeta") or "")
                        break
                if origen is not None:
                    break
            if origen is not None:
                run.version_de_carpeta[carpeta] = run.version_de_carpeta.get(carpeta, 0) + 1
        if origen is None:
            return ["la corrida ya no trae la fila de este estudiante: el FUID de su carpeta no se reescribió"]

        espejo = self._espejo(run, origen)
        if viejo.get("salida") and nuevo.get("salida") and viejo["salida"] != nuevo["salida"]:
            antes, despues = espejo / viejo["salida"], espejo / nuevo["salida"]
            try:
                if despues.exists():
                    avisos.append(f"en el destino ya hay un «{despues.name}»: no se renombró «{antes.name}»")
                elif antes.exists():
                    os.replace(antes, despues)
            except OSError as error:
                avisos.append(f"no se pudo renombrar «{antes.name}» en el destino: {explicar_fallo(error)}")

        ruta = self._ruta_de_la_constancia(run, origen, actas=True)
        constancia = constancias.leer(ruta)
        if constancia is not None:
            for archivo in constancia.archivos:
                if viejo.get("salida") and archivo.get("ruta") == viejo["salida"]:
                    archivo["ruta"] = nuevo.get("salida")
            for fila in constancia.actas:
                if (
                    fila.get("pagina_inicial") == pagina
                    and fila.get("archivo_generado") == viejo.get("archivo_generado")
                    and fila.get("nombre") == viejo.get("nombre")
                ):
                    fila["nombre"] = nuevo["nombre"]
                    fila["archivo_generado"] = nuevo.get("archivo_generado")
                    if "asunto" in nuevo:
                        fila["asunto"] = nuevo["asunto"]
                    fila.update(nuevo.get("datos") or {})
            try:
                with run.cerrojo:
                    constancias.escribir(ruta, constancia)
            except OSError as error:
                avisos.append(f"no se pudo actualizar la constancia de «{origen.name}»: {explicar_fallo(error)}")

        error_de_antes = run.inventario_error
        self._escribir_inventario_de_actas(run, solo_carpeta=carpeta)
        if run.inventario_error and run.inventario_error != error_de_antes:
            avisos.append(f"el FUID de la carpeta: {run.inventario_error}")
        self._pedir_generales(run)
        return avisos

    def corregir_nombre_del_fuid(self, job: Job, pagina: int, viejo: dict, nuevo: dict) -> list[str]:
        """Lleva al destino el nombre corregido de un diploma o una matrícula (2026-11-17).

        Sus filas son ya del formato (``filas_del_fuid``) y se entregan por otro
        camino que las actas: sus PDF en la carpeta del documento
        (``_output_dir``), con su constancia al lado. Todo junto otra vez:

        - el PDF entregado, si su nombre lleva el de la persona;
        - la constancia, para que la corrida siguiente no lo dé por faltante;
        - su fila en la corrida (las matrículas), de donde salen el FUID de la
          subcarpeta y el general;
        - el FUID del libro junto a sus PDF (los diplomas), que es el que lee
          el general.

        ``viejo`` y ``nuevo`` traen «nombre», «asunto» y «archivo»; ``nuevo``,
        además, «notas» y «revision_del_nombre». Devuelve lo que no se pudo
        hacer. Fuera de una corrida de carpeta, nada.
        """
        avisos: list[str] = []
        run = self._runs.get(str((job.origen or {}).get("id") or ""))
        if run is None or job.id not in run.job_ids:
            return avisos
        origen = run.source / job.filename
        carpeta_de_entrega = self._output_dir(run, origen, job)
        antes_de, despues_de = viejo.get("archivo"), nuevo.get("archivo")

        if antes_de and despues_de and antes_de != despues_de:
            antes, despues = carpeta_de_entrega / antes_de, carpeta_de_entrega / despues_de
            try:
                if despues.exists():
                    avisos.append(f"en el destino ya hay un «{despues.name}»: no se renombró «{antes.name}»")
                elif antes.exists():
                    os.replace(antes, despues)
            except OSError as error:
                avisos.append(f"no se pudo renombrar «{antes.name}» en el destino: {explicar_fallo(error)}")
            ruta = self._ruta_de_la_constancia(run, origen, actas=False)
            constancia = constancias.leer(ruta)
            if constancia is not None:
                for archivo in constancia.archivos:
                    entregado = str(archivo.get("ruta") or "")
                    if entregado == antes_de or entregado.endswith(("/" + antes_de, "\\" + antes_de)):
                        archivo["ruta"] = entregado[: len(entregado) - len(antes_de)] + despues_de
                try:
                    with run.cerrojo:
                        constancias.escribir(ruta, constancia)
                except OSError as error:
                    avisos.append(f"no se pudo actualizar la constancia de «{origen.name}»: {explicar_fallo(error)}")

        # Su fila en la corrida: la de una matrícula va al FUID de su subcarpeta.
        carpeta: str | None = None
        with run.cerrojo:
            for clave, aportado in run.aportes.items():
                if Path(clave).name != Path(job.filename).name:
                    continue
                for fila in aportado[0]:
                    datos = fila.get("fuid")
                    if (
                        isinstance(datos, dict)
                        and datos.get("pagina_inicial") == pagina
                        and datos.get("asunto") == viejo.get("asunto")
                    ):
                        datos["nombre"] = nuevo.get("nombre")
                        datos["revision_del_nombre"] = nuevo.get("revision_del_nombre")
                        if nuevo.get("asunto"):
                            datos["asunto"] = nuevo["asunto"]
                        if antes_de and despues_de:
                            datos["notas"] = str(datos.get("notas") or "").replace(
                                f"Archivo: {antes_de}", f"Archivo: {despues_de}"
                            )
                        carpeta = str(fila.get("carpeta") or "")
                        break
                if carpeta is not None:
                    run.version_de_carpeta[carpeta] = run.version_de_carpeta.get(carpeta, 0) + 1
                    break
        if carpeta is not None:
            error_de_antes = run.inventario_error
            self._escribir_inventario_de_actas(run, solo_carpeta=carpeta)
            if run.inventario_error and run.inventario_error != error_de_antes:
                avisos.append(f"el FUID de la carpeta: {run.inventario_error}")

        # El FUID del libro, junto a sus PDF: el general lo lee de ahí.
        from ..retomar import corregir_el_asunto, fuid_del_libro

        libro = fuid_del_libro(carpeta_de_entrega)
        if libro is not None and viejo.get("asunto") and nuevo.get("asunto") and viejo["asunto"] != nuevo["asunto"]:
            try:
                with run.cerrojo:
                    corregir_el_asunto(libro, viejo["asunto"], nuevo["asunto"])
            except Exception as error:  # noqa: BLE001 - lo demás ya se corrigió; se dice qué faltó
                avisos.append(f"no se pudo reescribir el FUID de «{libro.name}»: {explicar_fallo(error)}")
        self._pedir_generales(run)
        return avisos

    def corregir_re(self, job: Job, posicion: int, radicado: str, quien: str | None = None) -> list[str]:
        """Lleva al destino el RE que el operador confirmó o escribió en la Revisión (2026-11-18).

        Todo junto, como la Revisión de nombres: el PDF entregado en la carpeta
        del NIC, su constancia -- la ruta del archivo y el nombre de su fila,
        sin las cuales la corrida siguiente lo daría por faltante y lo volvería
        a pagar --, el índice del NIC, que se rehace desde las constancias
        (``_ordenar_la_caja``), y los generales.

        ``posicion`` es el puesto del documento entre los PDF de su UPD, por su
        número: el mismo en la constancia y en sus filas del índice. Devuelve lo
        que no se pudo hacer. Fuera de una corrida de carpeta, nada.
        """
        run = self._runs.get(str((job.origen or {}).get("id") or ""))
        if run is None or job.id not in run.job_ids:
            return []
        origen = run.source / job.filename
        carpeta = self._output_dir(run, origen, job)
        from ..correccion_del_re import cerrojo_de_la_carpeta

        # Leer, renombrar, escribir y ordenar, con el turno de la carpeta y su
        # cerrojo: una entrega o un orden del mismo NIC no se cruzan en medio.
        with self._turno_de(run, carpeta), cerrojo_de_la_carpeta(carpeta):
            avisos = self._corregir_re_en_la_carpeta(run, job, origen, carpeta, posicion, radicado, quien)
        self._pedir_generales(run)
        return avisos

    def _corregir_re_en_la_carpeta(
        self, run: FolderRun, job: Job, origen: Path, carpeta: Path, posicion: int, radicado: str, quien: str | None
    ) -> list[str]:
        from ...domain.nombre_oficial import con_su_re_en_la_ruta

        avisos: list[str] = []
        ruta = self._ruta_de_la_constancia(run, origen, actas=False)
        constancia = constancias.leer(ruta)
        if constancia is None:
            return [f"no está la constancia de «{origen.name}» en el destino: el PDF entregado no se renombró"]
        if constancia.job_id and constancia.job_id != job.id:
            # La carpeta se reprocesó: lo entregado es de otro trabajo.
            return [f"la entrega de «{origen.name}» es ahora de otro trabajo (se reprocesó): lo entregado no se tocó"]
        prefijo = _prefijo_de_la_constancia(constancia)
        pdfs = sorted(
            (a for a in constancia.archivos if str(a.get("ruta") or "").lower().endswith(".pdf")),
            key=lambda a: _orden_del_archivo(a, prefijo),
        )
        if posicion >= len(pdfs):
            return [f"la constancia de «{origen.name}» no trae ese documento: el PDF entregado no se renombró"]
        archivo = pdfs[posicion]
        actual = str(archivo.get("ruta") or "")
        renombrado = con_su_re_en_la_ruta(actual, radicado)
        antes = constancias.ruta_de_entrega(carpeta, actual)
        despues = constancias.ruta_de_entrega(carpeta, renombrado)
        if antes is None or despues is None:
            return [f"la ruta de «{Path(actual).name}» no es de la carpeta del NIC: no se renombró"]
        try:
            if despues.exists() and despues != antes:
                return [f"en el destino ya hay un «{despues.name}»: no se renombró «{antes.name}»"]
            if antes.exists():
                os.replace(antes, despues)
        except OSError as error:
            return [f"no se pudo renombrar «{antes.name}» en el destino: {explicar_fallo(error)}"]
        # El archivo, su fila, su evidencia, su Revisión y la decisión del
        # agente, todo junto (2026-11-23).
        from ..correccion_del_re import re_en_la_constancia

        avisos += re_en_la_constancia(constancia, posicion, radicado, quien)
        try:
            constancias.escribir(ruta, constancia)
        except OSError as error:
            avisos.append(f"no se pudo actualizar la constancia de «{origen.name}»: {explicar_fallo(error)}")
        self._ordenar_la_caja(run, carpeta)
        return avisos
