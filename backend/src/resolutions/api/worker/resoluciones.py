"""Partir un legajo de resoluciones: un número impreso manda hasta que aparece otro.

La ruta más antigua del sistema y la única que usa la cascada de lectura
entera -- capa de texto, OCR de la banda, OCR de la página, contexto y visión
-- porque lo único que distingue una resolución de la siguiente es justo el
número que hay que leer.
"""

from __future__ import annotations

from ...application.progress import Stage
from .planillas import _escribir_fuid, _escribir_planilla
from .taller import Taller, _anunciar


def _split_job(payload: dict, task) -> dict:
    """Partir el documento en uno por resolución, y dejar su FUID si se pidió.

    El texto de las páginas da el asunto de cada resolución en su fila del FUID
    -- lo que ordena su RESUELVE --, y por eso la fuente se abre antes de
    escribir y se cierra al terminar. El PDF se llama por su número, sin frases
    («01_RESOLUCION 007-1998.pdf», el operador, 2026-11-30).
    """
    from ...adapters.pymupdf_source import PyMuPDFDocumentStore

    taller = Taller.desde(payload)
    from ...application import lo_leido

    fuente = PyMuPDFDocumentStore(taller.name).open(taller.source)
    try:
        return _partir_y_fichar(payload, task, taller, fuente)
    finally:
        # Lo leído de sus hojas manuscritas, fuera: el trabajo terminó.
        lo_leido.olvidar(fuente)
        fuente.close()


#: Lo que dice la fila de la cuarentena de un libro del que no se reconoció nada.
NOTA_DE_LA_CUARENTENA = (
    "Ninguna hoja se reconoció como resolución: el libro se entrega entero en su PDF de cuarentena; "
    "revíselo en el papel"
)
#: Lo que sigue al asunto cuando sólo parte del libro quedó en cuarentena.
HOJAS_SIN_RESOLUCION = "HOJAS SIN RESOLUCION"


def fila_de_la_cuarentena(paginas, *, nombre_del_archivo: str, todo_el_libro: bool, ubicacion, orden: int):
    """La fila del PDF de cuarentena, o ``None`` si no hay hojas en cuarentena.

    Antes ese PDF se entregaba sin fila: UPD3859691 con «Solo OCR», 192 hojas
    en «…_quarantine.pdf» y el FUID sin nada de él (2026-12-10). Si es el libro
    entero, su fila es la del PDF entero -- el asunto y los años de su nombre
    --; si es sólo una parte, el asunto lo dice y las fechas no se deducen.
    """
    from dataclasses import replace

    from ...adapters.fuid_actas_de_grado import NO_LEIDO
    from ...adapters.fuid_de_la_entrega import fila_del_pdf_entero

    if not paginas:
        return None
    fila = fila_del_pdf_entero(
        {
            "archivo": nombre_del_archivo,
            "folios": len(paginas),
            "observaciones": NOTA_DE_LA_CUARENTENA
            if todo_el_libro
            else f"Páginas {', '.join(str(p) for p in paginas)} sin resolución reconocida: revíselas en el papel",
            "pagina_inicial": paginas[0],
        }
    )
    if not todo_el_libro:
        fila = replace(fila, asunto=f"{fila.asunto} - {HOJAS_SIN_RESOLUCION}", fecha_inicial=NO_LEIDO, fecha_final=NO_LEIDO)
    return replace(
        fila,
        orden=orden,
        codigo_trd=ubicacion.codigo_trd,
        caja=ubicacion.caja_de(nombre_del_archivo),
        carpeta=ubicacion.carpeta_de(nombre_del_archivo) or fila.carpeta,
        otro=ubicacion.otro,
    )


def _partir_y_fichar(payload: dict, task, taller: Taller, fuente) -> dict:
    """La división y el FUID de ``_split_job``, con la fuente de los asuntos abierta."""
    from ...adapters.file_inventory import FileInventoryStore
    from ...adapters.hojas_iguales import ComparadorDeHojas
    from ...adapters.huellas_pdf import huellas_de
    from ...adapters.pymupdf_assembler import PyMuPDFAssembler
    from ...adapters.pymupdf_source import PyMuPDFDocumentStore
    from ...application.lo_leido import texto_de_la_hoja
    from ...application.process_document import ProcessDocument
    from ...application.resolution_fuid import (
        fecha_del_grupo,
        nombre_del_pdf,
        nombres_sin_repetir,
    )

    # El texto de cada hoja: su capa, o -- la escrita a mano, cuya capa es
    # basura -- lo que la cascada leyó de ella con el lector de pago
    # (``application.lo_leido``, 2026-11-30). Sin esto la resolución
    # manuscrita salía sin fecha y sin lo que resuelve.
    def texto_de(pagina: int) -> str:
        return texto_de_la_hoja(fuente, pagina)

    # Las resoluciones que repiten número en el legajo, distinguidas antes de
    # escribir (el operador, 2026-12-15): la misma hoja escaneada dos veces es
    # «- COPIA»; la tachada, «- ANULADA», mirada por la IA sólo si la fecha no
    # las distingue; las demás, con su fecha. El nombre que sale pasa por la
    # puerta del estándar como cualquier otro.
    comparador = ComparadorDeHojas(fuente, taller.name)
    lector_de_anuladas = taller.lector_de_anuladas()

    def anulada(pagina: int) -> bool | None:
        if lector_de_anuladas is None:
            return None
        imagen = lector_de_anuladas.armar_la_hoja(fuente, pagina)
        return lector_de_anuladas.esta_anulada(imagen, pagina) if imagen is not None else None

    def distinguir(grupos, asuntos):
        return nombres_sin_repetir(
            grupos,
            asuntos,
            fecha_de=lambda grupo: fecha_del_grupo(grupo, texto_de),
            misma_hoja=comparador.misma_hoja,
            anulada=anulada,
            documento=taller.name,
        )

    # 1. Decidir los grupos: la cascada lee el número de cada página y el
    #    agrupador decide quién manda sobre quién. Lo demás -- describir,
    #    comprobar, escribir e inventariar -- lo hace el caso de uso por el
    #    mismo camino que las otras tres rutas.
    use_case = ProcessDocument(
        store=PyMuPDFDocumentStore(taller.name),
        pipeline=taller.pipeline(taller.ocr()),
        assembler=PyMuPDFAssembler(
            control=taller.control,
            nombre=taller.name,
            # Cada PDF se llama por su número, con el orden delante,
            # «01_RESOLUCION 007-1998.pdf», sin frases: lo que resuelve va en
            # el asunto de su fila del FUID (el operador, 2026-11-30).
            asunto_de=lambda grupo: nombre_del_pdf(grupo, nombre_del_archivo=taller.name),
            distinguir=distinguir,
            # Y recortado para caber en la carpeta a la que la corrida lo copia.
            entregado_en=taller.delivered_to,
        ),
        inventory=FileInventoryStore(),
        progress=taller.progress,
        control=taller.control,
        # Cada PDF escrito, vuelto a abrir y casado con el original.
        huellas=huellas_de,
        # Lo que el revisor deja fuera del margen, a la IA si se eligió.
        juez=taller.juez_de_costuras(),
        # La lectura probabilística de las resoluciones manuscritas (2026-12-02):
        # el porcentaje de su número y su fecha, en sombra.
        motor_de_lectura=taller.motor_de_lectura(),
        modo_certeza=taller.modo_certeza(),
    )
    resultado = use_case.execute(taller.source, taller.destination, source_name=taller.name)
    report = resultado.as_dict()
    report["task"] = str(task)

    # 2. Las planillas: el FUID sobre la misma lectura -- las páginas ya están
    #    agrupadas y no hace falta volver a abrir el documento -- y la planilla
    #    del documento, junto a los PDF. El revisor de fechas corre también al
    #    sólo dividir (2026-11-17): la planilla que va junto a los PDF lleva la
    #    fecha de cada resolución, y el operador pidió asegurarla «sin importar
    #    la habilidad». El FUID, sólo si se pidió.
    if task.writes_inventory or task.writes_documents:
        from ...application.fuid import con_los_archivos
        from ...application.resolution_fuid import filas_de_resoluciones
        from ...domain.fechas_extremas import EXPEDICION
        from .fechas_aseguradas import (
            asegurar_las_filas_del_fuid,
            juez_del_trabajo,
            regla_de,
        )

        archivos = (
            {item.first_page: item.file_name for item in resultado.inventory.items}
            if resultado.inventory is not None
            else {}
        )
        # Lo que resuelve cada resolución leída a mano, resumido por la IA en la
        # ortografía de siempre (el operador, 2026-12-02): la capa del escáner
        # de la mecanografiada ya lo trae bien escrito y no se paga por ella.
        from ...application.acta_consejo import nombres_conocidos
        from ...application.lo_leido import leido
        from ...application.resolution_fuid import resumenes_del_resuelve

        resumidor = taller.resumidor_del_resuelve()
        resumenes = (
            resumenes_del_resuelve(
                resultado.grouping.groups,
                texto_de,
                resumidor.resumir,
                cuales=lambda grupo: any(leido(fuente, pagina) for pagina in grupo.page_numbers),
            )
            if resumidor is not None
            else {}
        )
        filas = filas_de_resoluciones(
            resultado.grouping.groups,
            nombre_del_archivo=taller.name,
            ubicacion=taller.ubicacion(),
            texto_de=texto_de,
            resumenes=resumenes,
            conocidas=nombres_conocidos(),
        )
        # El revisor de fechas (2026-11-10), con la fuente todavía abierta: la
        # fecha de cada resolución contra su fórmula «Dada en…», en el mismo
        # texto de sus páginas con que se fechó y se le leyó el asunto (la
        # fuente lo guarda: no se relee). La de la serie, que no está en su
        # papel, va a Revisión con su motivo.
        filas = asegurar_las_filas_del_fuid(
            report,
            filas,
            resultado.grouping.groups,
            texto_de,
            regla=regla_de("resoluciones", EXPEDICION),
            juez=juez_del_trabajo(taller),
            # «Detener» entre una fila y la siguiente (2026-11-10).
            control=taller.control,
            archivos=archivos,
        )
        # Cada fila diciendo cómo se llama su archivo, cuando se escribió alguno.
        # El inventario y la carpeta son las dos mitades de la misma entrega, y
        # esto es lo que permite cruzarlas sin contar filas.
        if archivos:
            # Y por su número: la 002 y la 003 de un libro manuscrito pueden
            # abrir en la misma hoja (2026-11-30).
            filas = con_los_archivos(
                filas,
                archivos,
                por_numero={item.code: item.file_name for item in resultado.inventory.items}
                if resultado.inventory is not None
                else None,
            )

        # Las hojas en cuarentena salen en su PDF, y ese PDF lleva su fila como
        # todos (una fila por PDF, 2026-12-10).
        if cuarentena := fila_de_la_cuarentena(
            list(resultado.grouping.quarantine),
            nombre_del_archivo=taller.name,
            todo_el_libro=not resultado.grouping.groups,
            ubicacion=taller.ubicacion(),
            orden=len(filas) + 1,
        ):
            filas = [*filas, cuarentena]

        if task.writes_inventory:
            _escribir_fuid(
                report,
                filas,
                settings=taller.settings,
                destination=taller.destination,
                name=taller.name,
                document_type=None,
                control=taller.control,
                payload=payload,
            )
    _escribir_planilla(report, taller.destination, payload)

    _anunciar(payload, Stage.DONE)
    return report
