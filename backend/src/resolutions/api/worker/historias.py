"""Las historias académicas: un PDF por estudiante y su fila en el FUID FO-GD-008.

Ver ``domain/historia_academica.py`` para cómo se reconoce cada expediente. Aquí
se lee cada página, se relee con el OCR de casa la que no se dejó clasificar por
su capa de texto, y se entrega como las actas de grado: los PDF y una fila por
estudiante, que la corrida de carpeta reúne en el FUID de cada subcarpeta.

El corte nunca paga: sale de la capa de texto y del OCR de casa. La IA, si se
pidió, lee la ficha y la primera hoja de notas de cada estudiante -- dos páginas
facturadas -- y concilia su nombre entre todo lo leído; ninguna por los
certificados. Lo pidió el operador el 2026-10-30: el nombre, la cédula y las
fechas, perfectos y del papel.

Los libros de calificaciones de Odontología (2026-11-27) pasan también por
aquí: si la capa de texto dice que el PDF es uno (``es_libro_de_calificaciones``),
se reparte con ``domain/calificaciones.py`` -- cada lista y cada alumno, un PDF
«NN_<asunto>.pdf» y una fila -- y se asegura con las mismas piezas
(``_libro_de_calificaciones``); el informe dice ``habilidad = "Calificaciones"``.
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
from collections.abc import Collection
from pathlib import Path

from ...application.progress import Stage
from .taller import Taller, _anunciar

logger = logging.getLogger(__name__)


def _sin_tildes(texto: str) -> str:
    plano = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", "-", plano).strip("-")


#: Lo más largo que se deja ser al nombre de un PDF de estudiante, sin la
#: extensión: con la carpeta del destino, la de la caja y la del documento
#: delante, uno de 150 pasaba el límite de Windows y la entrega no se escribía
#: («EGRESADOS 1996», 2026-10-30).
LARGO_DEL_NOMBRE = 80


def asunto_de_la_historia(
    ficha,
    especialidad: str | None = None,
    *,
    paginas: tuple[int, int] | None = None,
    conocidas: Collection[str] = (),
) -> str:
    """«CASTELLAR MEZA TULIO - MEDICINA»: el asunto de la historia y el nombre de su PDF, el mismo texto.

    El formato que dictó el operador el 2026-11-28 para toda la Universidad:
    «primero número consecutivo, después nombre y apellido tal cual salen en
    el documento, en la misma posición de nombre y apellido, y luego la
    especialidad». El nombre, como lo escribe la ficha -- no se reordena ni se
    le cambia una palabra --, y detrás el programa de la historia o, en una
    hoja suelta de Medicina, su clase («… - CERTIFICADO DE MATRICULA»). La
    cédula, la tarjeta o la libreta van en su columna del FUID, no en el nombre.

    Sin los parámetros, la regla verídica (``con_identificador``): sin nombre,
    sus páginas en el lugar del nombre -- «PAGINAS 3-4 - MEDICINA», como las
    calificaciones --; un nombre que no es de una persona -- una palabra sola,
    el rótulo de la ficha -- con sus páginas detrás; lo de antes de la primera
    ficha, «SIN FICHA DE ESTUDIANTE - PAGINAS 1-2». Nunca un nombre simple.
    """
    from ...domain.historia_academica import HISTORIA_ACADEMICA
    from ...domain.nombre_con_identificador import (
        con_identificador,
        es_nombre_simple,
        paginas_del_pdf,
    )
    from ...domain.nombres import una_vez

    if ficha is None:
        return con_identificador("SIN FICHA DE ESTUDIANTE", paginas=paginas)
    especialidad = (especialidad or HISTORIA_ACADEMICA).strip()
    nombre = una_vez(" ".join((ficha.nombre or "").split()))
    if not nombre:
        persona = (paginas_del_pdf(*paginas) if paginas else None) or "NOMBRE POR REVISAR"
        return f"{persona} - {especialidad}"
    asunto = f"{nombre} - {especialidad}"
    if paginas and es_nombre_simple(nombre, conocidas):
        asunto = f"{asunto} - {paginas_del_pdf(*paginas)}"
    return asunto


#: Los programas cuyas historias llegan a esta habilidad, como los escribe la
#: carpeta o la oficina productora: el que la nombre va tras el nombre.
_PROGRAMAS = ("MEDICINA", "ENFERMERIA", "ODONTOLOGIA")


def _programa_de(payload: dict, taller, *, de_medicina: bool) -> str:
    """El programa de las historias de este PDF, para ponerlo tras el nombre: «MEDICINA», «ENFERMERIA».

    Medicina lo dice su ficha (``es_de_medicina``); las demás, la oficina
    productora que escribió el operador o la ruta de la carpeta del cliente
    -- la carpeta «ENFERMERIA» de la caja --. Nunca se inventa: si ni la oficina
    ni la carpeta lo dicen, el tipo documental, «HISTORIA ACADEMICA».
    """
    from ...domain.historia_academica import HISTORIA_ACADEMICA

    if de_medicina:
        return "MEDICINA"
    for donde in (payload.get("oficina") or "", str(taller.source)):
        if hallado := next((programa for programa in _PROGRAMAS if programa in _sin_tildes(donde)), None):
            return hallado
    return HISTORIA_ACADEMICA


def _nombre_del_pdf(
    orden: int,
    ficha,
    *,
    carpeta: Path | None = None,
    paginas: tuple[int, int] | None = None,
    conocidas: Collection[str] = (),
    especialidad: str | None = None,
) -> str:
    """«04_BARRIOS RIVERA HELIDA - ENFERMERIA.pdf»: el orden y el asunto de su fila (``asunto_de_la_historia``).

    Hasta el 2026-11-28 era «04_BARRIOS-RIVERA-HELIDA-45427277.pdf», con la
    cédula; desde el formato que dictó el operador ese día, el de toda la
    Universidad, con espacios y la especialidad detrás, recortado por el
    nombre para caber en ``carpeta`` (``_nombre_del_pdf_estandar``).
    """
    asunto = asunto_de_la_historia(ficha, especialidad, paginas=paginas, conocidas=conocidas)
    return _nombre_del_pdf_estandar(orden, asunto, carpeta=carpeta)


def historias_academicas_job(payload: dict) -> dict:
    """Divide e inventaría un PDF de historias académicas, un expediente por estudiante."""
    from dataclasses import replace

    import pymupdf

    from ...adapters.huellas_pdf import huellas_de
    from ...adapters.pymupdf_source import PyMuPDFPageSource
    from ...adapters.tesseract_ocr import HeaderAndPageOcr
    from ...application.acta_consejo import nombres_conocidos
    from ...application.entrega import comprobar_archivos
    from ...application.integridad_de_los_datos import revisar_los_datos
    from ...application.perfiles_de_revision import perfil_de
    from ...application.revisor_de_cortes import anotar_en_el_informe, revisar_sin_romper
    from ...application.task import TaskKind
    from ...domain.datos_esperados import (
        MAXIMO_DE_ANIOS,
        anio_del_codigo,
        apellidos_al_derecho,
        codigo_por_el_patron,
        patron_de_los_codigos,
    )
    from ...domain.historia_academica import (
        HISTORIA_ACADEMICA,
        SIN_ESTUDIANTE,
        abre_expediente,
        anios,
        codigo_sin_rotulo,
        es_de_notas,
        es_ficha,
        expedientes,
        plano,
        plantilla_de_apertura,
        ventana_de_anios,
    )
    from ...domain.historia_medicina import (
        FICHA_DE_MEDICINA,
        MARGEN_DE_MEDICINA,
        al_reves,
        anios_del_legajo,
        clase_de_pagina,
        es_de_hojas_sueltas,
        es_de_medicina,
        nombre_del_renglon,
    )
    from ...domain.naming import document_folder

    taller = Taller.desde(payload)
    carpeta = taller.source.parent.name if payload.get("destination") else ""
    nombre = Path(taller.name).name
    local = HeaderAndPageOcr(language=taller.settings["ocr_language"])
    de_pago = taller.lector_de_pago()
    # Un nombre leído gratis -- de la capa de texto o del OCR de casa -- sólo
    # vale si dos de sus palabras están en la lista de nombres conocidos: sin
    # ella pasaban «EGISTRO DEL TUDIANTE» o «SEMESTA ANO» (Enfermería,
    # 2026-10-30). El de la IA no pasa por la lista.
    conocidas = nombres_conocidos()
    # El padrón de la Universidad (2026-11-17): sus apellidos y nombres cuentan
    # en la lista que desempata -- TORREGROZA, CAMACHO no estaban --, y sus
    # personas son las candidatas que se le muestran a la IA.
    padron = _padron_del_trabajo(taller)
    conocidas = set(conocidas) | padron.palabras

    source = PyMuPDFPageSource(taller.source, taller.name)
    try:
        total = source.page_count
        # Cuántas páginas trae, para que la pantalla dibuje sus cuadritos; y
        # luego cada una al leerla, con de dónde salió su texto.
        _anunciar(payload, Stage.OPENED, page_count=total)
        # La capa de texto de todas las páginas, gratis, antes de releer nada:
        # con ella se decide si el PDF es un libro de calificaciones
        # (2026-11-27), que se lee y se reparte con sus propias reglas.
        capas: list[str] = []
        for numero in range(1, total + 1):
            taller.control.check()
            capas.append(source.text_of(numero) or "")
        de_calificaciones = _es_libro_de_calificaciones(payload, taller, capas, nombre)
        textos: list[str] = []
        for numero in range(1, total + 1):
            taller.control.check()
            texto = capas[numero - 1]
            procedencia = "text_layer"
            if de_calificaciones:
                texto, procedencia = _hoja_de_calificaciones(source, local, numero, texto, nombre)
                textos.append(texto)
                _anunciar(
                    payload, Stage.PAGE, page_count=total, detail="leyendo cada página", done=numero, total=total,
                    page_number=numero, provenance=procedencia,
                )
                continue
            if al_reves(texto):
                # Una hoja de Medicina escaneada cabeza abajo: se endereza, y su
                # texto es el de Tesseract leyéndola derecha. Gratis.
                source.enderezar(numero)
                try:
                    texto = local.read(source.render(numero, dpi=200)).text
                    procedencia = "ocr_full_page"
                except Exception:  # noqa: BLE001 - sin relectura sigue con su capa
                    logger.debug("no se pudo releer derecha la página %s de %s", numero, nombre, exc_info=True)
            # La ficha y las notas de Medicina se reconocen por su capa: releída,
            # la hoja «ASIGNAITURAS» de Espinosa Buelvas perdía su clase y su
            # nombre (internados 1978-1984, pág. 24).
            if not abre_expediente(texto) and not es_de_notas(texto) and clase_de_pagina(texto) is None:
                # Ni ficha ni notas según la capa de texto: o es una carta, o es
                # una ficha con la capa dañada (la 29 de «EGRESADOS 1996», que
                # dice «NOMBRE DEL ESTU'DIANTE»). El OCR de casa lo decide, sin
                # pagar nada.
                try:
                    leido = local.read(source.render(numero, dpi=200)).text
                    if len(plano(leido)) > len(plano(texto)) // 2:
                        texto = leido
                        procedencia = "ocr_full_page"
                except Exception:  # noqa: BLE001 - una página que no se deja leer sigue con su capa
                    logger.debug("no se pudo releer la página %s de %s", numero, nombre, exc_info=True)
            textos.append(texto)
            _anunciar(
                payload, Stage.PAGE, page_count=total, detail="leyendo cada página", done=numero, total=total,
                page_number=numero, provenance=procedencia,
            )

        if de_calificaciones:
            return _libro_de_calificaciones(
                payload, taller, source, de_pago, textos, nombre, carpeta, total, conocidas, padron, local=local
            )

        # Medicina se corta por el nombre de cada ficha y de cada hoja de notas,
        # que lee la IA si se pidió (2026-11-03). Lo demás, sin pagar nada: de
        # lo que dicen las páginas.
        # Los legajos de matrículas, certificados y recibos de Medicina, un PDF
        # por hoja (2026-10-30), con lo que la IA lee de cada una.
        de_medicina = es_de_medicina(textos)
        de_hojas = not de_medicina and es_de_hojas_sueltas(textos)
        hojas, portada = {}, ""
        #: Lo que la IA leyó de cada hoja suelta: el papel del revisor de fechas (2026-11-10).
        leidas_de_las_hojas: dict[int, str] = {}
        # Las lecturas del nombre de cada estudiante -- por su primera página --
        # y los renglones de donde salieron, para votarlas y corregirlas.
        lecturas: dict[int, list[str]] = {}
        renglones: dict[int, list[tuple[object, int]]] = {}
        #: Lo que dice el campo del nombre de su ficha -- «Nombre del estudiante»,
        #: «Nombre del alumno» -- en cada lectura que lo recorta: el orden del
        #: nombre que se entrega (el operador, 2026-11-28: «tal cual el papel»).
        del_campo: dict[int, list[str | None]] = {}
        if de_medicina:
            unidades, lecturas, renglones, del_campo = _expedientes_de_medicina(
                payload, taller, source, local, textos, nombre
            )
        elif de_hojas:
            unidades, hojas, portada = _hojas_sueltas(
                payload, taller, source, de_pago, textos, nombre, lo_leido=leidas_de_las_hojas
            )
            lecturas = {u.paginas[0]: [u.ficha.nombre] for u in unidades if u.ficha is not None and u.ficha.nombre}
        else:
            unidades = expedientes(textos, conocidas=conocidas)

        # Los años, de las hojas de notas y los certificados, no de la ficha:
        # la ficha trae la fecha de nacimiento y la del bachillerato. Y dentro
        # de la ventana del PDF, para que un año suelto mal leído no lo extienda.
        def es_la_ficha(texto: str) -> bool:
            if de_medicina:
                return clase_de_pagina(texto) == FICHA_DE_MEDICINA
            return es_ficha(plantilla_de_apertura(texto))

        def sin_la_ficha(paginas: list[int]) -> list[str]:
            return [textos[n - 1] for n in paginas if not es_la_ficha(textos[n - 1])]

        ventana = ventana_de_anios(
            sin_la_ficha(list(range(1, total + 1))),
            nombre=nombre,
            **({"margen": MARGEN_DE_MEDICINA} if de_medicina else {}),
        )

        # Y la IA, si se pidió: la ficha y la hoja de notas de cada estudiante
        # al que le falte algo. Medido sobre 24 fichas de UPD3859718 contra el
        # papel (2026-10-30): con sólo la ficha, 10 nombres de 24 salían bien y
        # el año final se quedaba en el anotado («1983-86») y no en el último
        # semestre. La hoja de notas trae los años y el nombre otra vez, y la IA
        # concilia el nombre entre todo lo leído, sólo con palabras del papel.
        # En Medicina las notas van a máquina: la IA lee las de quien no deja
        # leer sus años en la capa de texto, y nada más.
        textos_de_la_ficha: dict[int, str] = {}
        notas_de_la_ia: dict[int, str] = {}
        #: Cómo se decidió un número que la página y el renglón leyeron distinto.
        notas_de_lo_releido: dict[int, list[str]] = {}
        if de_pago is not None and not de_hojas:
            _leer_las_fichas_con_la_ia(
                payload, taller, source, de_pago, unidades, textos_de_la_ficha, notas_de_la_ia, nombre,
                de_medicina=de_medicina,
                leer_las_notas=lambda unidad: not de_medicina
                or anios(sin_la_ficha(unidad.paginas), ventana=ventana) == (None, None),
            )
            # Y la segunda lectura del nombre, la cédula y el código, de otra
            # imagen: cada renglón ampliado. Sus franjas son las de la ficha de
            # Enfermería; el nombre se vota abajo, con las de Medicina.
            if not de_medicina:
                lecturas, renglones = _segunda_lectura(
                    payload, taller, source, unidades, conocidas, notas_de_la_ia, notas_de_lo_releido,
                    del_campo=del_campo,
                )

        # La cédula de Medicina, buscada en todo el expediente, con IA o sin
        # ella: «siempre que un documento tenga cédula y nombre de una persona,
        # y la encuentres, va en el nombre» (el operador, 2026-11-03).
        if de_medicina:
            _buscar_las_cedulas(payload, taller, unidades, textos, textos_de_la_ficha, source)

        # El nombre, votado entre sus lecturas y corregido a lo más cercano de
        # lo que dice el renglón: Medicina y las hojas sueltas (el operador,
        # 2026-11-03) y, con la IA, la ficha de Enfermería (2026-11-17: «que
        # esté la IA para saber aproximar el nombre y acertar comparando»).
        notas_del_nombre: dict[int, str] = {}
        #: Cómo quedó el nombre de cada estudiante y sus lecturas: para la Revisión.
        detalle_del_nombre: dict[int, dict] = {}
        #: Lo que decidió el revisor de nombres de cada estudiante: sus cuentas van al informe.
        nombres_revisados: dict = {}
        de_enfermeria = not de_medicina and not de_hojas and bool(lecturas)
        if de_medicina or de_hojas or de_enfermeria:
            if de_medicina:
                for unidad in unidades:
                    # La ficha que leyó entera la IA dice el nombre otra vez.
                    texto = textos_de_la_ficha.get(unidad.pagina_de_la_ficha) if unidad.pagina_de_la_ficha else None
                    if texto and (leido := nombre_del_renglon(texto)):
                        lecturas.setdefault(unidad.paginas[0], []).append(leido)
            nombres_revisados = _corregir_los_nombres(
                payload, taller, source, de_pago, unidades, lecturas, renglones, hojas, conocidas, nombre,
                notas_del_nombre,
                releer=_releer_en_la_ficha(taller, source, conocidas) if de_enfermeria else None,
                a_revision=de_enfermeria,
                mirar=(lambda unidad: _imagen_del_nombre(source, unidad)) if de_enfermeria else None,
                padron=padron if de_enfermeria else None,
                detalle=detalle_del_nombre if de_enfermeria else None,
            )

        # El agente se asegura (2026-11-06): ningún estudiante con el número de
        # otro, y lo que falta -- cédula, TI o libreta, código --, buscado otra
        # vez en todo lo leído y, con la IA, en su ficha, antes de darlo por
        # faltante. Lo que de verdad no está queda dicho como tal.
        candado_de_la_fuente = threading.Lock()

        def leer_la_ficha(numero: int) -> str:
            # Una página con el OCR de pago, para verificar sobre lo que dice el papel.
            if de_pago is None:
                return ""
            try:
                with candado_de_la_fuente:
                    imagen = source.render(numero, dpi=200, formato="jpeg")
                return de_pago.read(imagen).text or ""
            except Exception:  # noqa: BLE001 - sin la lectura, la casilla queda sin verificar
                logger.warning("la IA no pudo leer la ficha de la página %s de %s", numero, nombre, exc_info=True)
                return ""

        asegurador = _Asegurador(taller, textos, textos_de_la_ficha, notas_de_la_ia, leer_pagina=leer_la_ficha)
        if not de_hojas:
            _sin_numeros_ajenos(unidades, asegurador)
            asegurador.numeros(payload, unidades)
            _sin_numeros_ajenos(unidades, asegurador)
            # El nombre que el operador ya corrigió o confirmó para esa cédula,
            # tal cual: una persona miró el papel (2026-11-17).
            _nombres_del_operador(unidades, padron, notas_del_nombre, detalle_del_nombre)
            # Y en el orden en que lo escribe el campo del nombre de su ficha,
            # completo (el operador, 2026-11-28: «tal cual el papel»): lo
            # demás -- el voto, la IA, el padrón, el operador -- eligió la
            # grafía de cada palabra, no su sitio.
            _tal_cual_el_papel(
                unidades,
                _lecturas_del_campo(unidades, del_campo, textos, textos_de_la_ficha, conocidas, de_medicina=de_medicina),
                detalle_del_nombre if de_enfermeria else None,
                de_medicina=de_medicina,
                del_operador=_del_operador(unidades, padron),
            )
            # Los apellidos al derecho, por el orden alfabético de la caja: la
            # IA ponía a veces el segundo delante (2026-11-06). Desde el
            # 2026-11-28 el nombre va tal cual lo escribe el papel -- «en la
            # misma posición de nombre y apellido», el operador --: el orden de
            # la caja sólo avisa, a Revisión, y no cambia el nombre.
            for indice, sugerido in apellidos_al_derecho([u.ficha.nombre if u.ficha else None for u in unidades]).items():
                unidades[indice].dudas.append(
                    f"el orden alfabético de la caja sugiere «{sugerido}» para el nombre «{unidades[indice].ficha.nombre}»: "
                    "revise los apellidos en el papel; el PDF lleva el nombre como lo escribe la ficha"
                )
        # Cómo empiezan los códigos de esta caja -- «54» en Enfermería --: un
        # código que difiere en una cifra y cuyo año cuadra se corrige.
        patron = patron_de_los_codigos([u.ficha.codigo for u in unidades if u.ficha is not None])

        if not any(unidad.es_de_un_estudiante for unidad in unidades):
            # Ni una ficha reconocible: un formato que esta habilidad todavía no
            # conoce. El PDF se entrega entero, con su nombre, y lleva su fila
            # con el asunto y los años de su nombre, como el inventario del
            # cliente: ningún PDF se queda sin fila (2026-10-30).
            return _sin_estudiantes(payload, taller, nombre, carpeta, total)

        pidio_dividir = payload.get("task") in (str(TaskKind.SPLIT), str(TaskKind.BOTH))
        # El agente revisor (2026-11-05), con el perfil de las historias: cada
        # costura entre estudiantes contra lo que dice el papel -- dos cédulas
        # distintas son dos personas --, se divida o sólo se inventaríe, porque
        # cada estudiante es una fila. Señala y no mueve: el nombre y la fila
        # salen de leer su ficha. Lo que sale del margen lo decide la IA si se
        # eligió.
        del_revisor = perfil_de("historias")
        revision = aviso_del_revisor = None
        if unidades:
            # Con un solo estudiante no hay costuras: sale validado, no «sin revisar».
            por_pagina = dict(enumerate(textos, start=1))
            revision, aviso_del_revisor = revisar_sin_romper(
                _reparto(unidades), por_pagina, del_revisor.patrones(por_pagina), juez=taller.juez_de_costuras()
            )
        #: Qué hojas del original lleva cada PDF escrito, en su orden: con ellas
        #: se comprueba lo que quedó en el disco.
        esperado: dict[str, list[int]] = {}
        comprobacion = None
        salidas: list[str] = []
        filas: list[dict] = []
        # Para el revisor de fechas (2026-11-10): lo ya leído de cada estudiante
        # y si su fecha inicial o su final salieron de fuera de sus hojas.
        from .nominas import el_papel_de_la_fila

        textos_de_las_filas: list[list[str]] = []
        derivadas: list[tuple[bool, bool]] = []
        carpeta_de_salida = taller.destination / document_folder(nombre)
        if pidio_dividir:
            carpeta_de_salida.mkdir(parents=True, exist_ok=True)
        # La especialidad que va tras el nombre (2026-11-28): el programa de la historia.
        programa = _programa_de(payload, taller, de_medicina=de_medicina or de_hojas)
        # «NN_NOMBRE - PROGRAMA», o la clase de la hoja suelta: el mismo texto en
        # el PDF y en el asunto de su fila (2026-11-28). Todos antes de escribir:
        # la misma estudiante en dos historias lleva sus páginas en las dos, que
        # las distinguen (el estándar de nombres, 2026-12-07).
        from ...application.agente_del_estandar import unicos_por_sus_paginas

        especialidades = [(unidad.plantilla if de_hojas else None) or programa for unidad in unidades]
        asuntos = unicos_por_sus_paginas(
            [
                asunto_de_la_historia(
                    unidad.ficha, especialidad, paginas=(unidad.paginas[0], unidad.paginas[-1]), conocidas=conocidas
                )
                for unidad, especialidad in zip(unidades, especialidades, strict=True)
            ],
            [(unidad.paginas[0], unidad.paginas[-1]) for unidad in unidades],
            documento=nombre,
        )
        _anunciar(payload, Stage.ASSEMBLING, detail=f"escribiendo {len(unidades)} PDF", done=0, total=len(unidades))
        with pymupdf.open(taller.source) as original:
            for orden, unidad in enumerate(unidades, start=1):
                taller.control.check()
                especialidad = especialidades[orden - 1]
                asunto = asuntos[orden - 1]
                archivo = _nombre_del_pdf_estandar(orden, asunto, carpeta=carpeta_de_salida)
                if pidio_dividir:
                    en_orden = _con_la_ficha_primero(unidad, textos, de_medicina)
                    # La ficha principal primero, con su reverso: «la primera
                    # página del PDF dividido debe ser la página principal del
                    # estudiante» (el operador, 2026-11-03). Por tramos y con
                    # ``garbage=1``: guardar con ``garbage=3`` era lo lento.
                    from .nominas import escribir_paginas

                    escribir_paginas(original, taller.source, list(en_orden), carpeta_de_salida / archivo)
                    esperado[archivo] = list(en_orden)
                    salidas.append((carpeta_de_salida / archivo).relative_to(taller.destination).as_posix())
                hoja = hojas.get(unidad.paginas[0])
                if de_hojas:
                    # La fecha de la hoja, o el año de su período; si no, los
                    # años del legajo -- su nombre o su portada --, como el
                    # inventario del cliente: ninguna fila sin fecha.
                    inicial = final = hoja.anio if hoja else None
                    if inicial is None and unidad.ficha is not None:
                        inicial, final = anios_del_legajo(nombre, portada)
                else:
                    # Con lo que la IA leyó de su hoja de notas, si la leyó: ahí
                    # están los años de cada semestre, escritos a mano.
                    notas_leidas = notas_de_la_ia.get(unidad.pagina_de_la_ficha)
                    de_las_hojas = sin_la_ficha(unidad.paginas)
                    inicial, final = _anios_del_expediente(
                        unidad, textos, textos_de_la_ficha,
                        [notas_leidas, *de_las_hojas] if notas_leidas else de_las_hojas,
                        ventana, source, local,
                    )
                if not de_hojas and unidad.ficha is not None and not unidad.ficha.codigo and unidad.pagina_de_la_ficha:
                    # El código sin rótulo, que empieza por el año de ingreso.
                    texto_de_la_ficha = textos_de_la_ficha.get(unidad.pagina_de_la_ficha) or textos[unidad.pagina_de_la_ficha - 1]
                    if codigo := codigo_sin_rotulo(texto_de_la_ficha, inicial):
                        unidad.ficha = replace(unidad.ficha, codigo=codigo)
                del_codigo = None
                if (
                    not de_hojas
                    and inicial is None
                    and unidad.ficha is not None
                    and (ingreso := anio_del_codigo(re.sub(r"\D", "", unidad.ficha.codigo or "")))
                    and (final is None or 0 <= final - ingreso <= MAXIMO_DE_ANIOS)
                ):
                    # Sin fecha inicial en las notas, el año de ingreso que dice
                    # el código -- «549310044», ingreso en 1993 --: ninguna fila
                    # sin fecha (el operador, 2026-11-06: «necesitamos muy bien
                    # las fechas extremas»).
                    inicial = del_codigo = ingreso
                # Los años que aún falten, de lo que la IA lee en su ficha y sus
                # notas, si se eligió: ninguna fila sin fecha.
                de_la_ia = None
                if not de_hojas:
                    inicial, final, de_la_ia = asegurador.anios(unidad, inicial, final)
                if (
                    not de_hojas
                    and unidad.ficha is not None
                    and (corregido := codigo_por_el_patron(unidad.ficha.codigo, patron, inicial))
                ):
                    # «599010022» entre veinte «54…»: una cifra mal leída
                    # (SOTO CHAQUIR, 2026-11-06). Corregido, y dicho.
                    unidad.dudas.append(
                        f"código {unidad.ficha.codigo} corregido a {corregido} por el patrón de la caja "
                        f"({patron}…): revíselo en el papel"
                    )
                    unidad.ficha = replace(unidad.ficha, codigo=corregido)
                ficha = unidad.ficha
                # Lo ya leído de sus hojas -- la capa, el OCR de casa, la ficha y
                # las notas que leyó la IA --, cada texto una vez y con sus años
                # cortos («AÑO 90», «IPA/05», «1977-83») escritos enteros desde
                # ese mismo texto. No lo que dedujeron los lectores de la
                # historia: la fila se confirmaba consigo misma (la revisión
                # adversarial, 2026-11-10). Fuera de sus hojas: el año del
                # código y los años del legajo de una hoja sin fecha.
                # Y sin la ficha, como los años del propio trabajo: trae el
                # nacimiento y el bachillerato, que mandaban a Revisión filas
                # buenas y, con IA, las «corregían» a ese año (la revisión, otra
                # vez el 2026-11-10). En las hojas sueltas lo que la IA leyó como
                # ficha es la hoja misma, con su fecha: ahí sí vale.
                textos_de_las_filas.append(
                    el_papel_de_la_fila(
                        [
                            *(asegurador.propios(unidad) if de_hojas else ()),
                            notas_de_la_ia.get(unidad.pagina_de_la_ficha) or "",
                            *sin_la_ficha(unidad.paginas),
                            *(
                                leida
                                for p in unidad.paginas
                                if (leida := leidas_de_las_hojas.get(p))
                                and not es_la_ficha(textos[p - 1])
                                and not es_la_ficha(leida)
                            ),
                        ],
                        ventana,
                    )
                )
                del_legajo = de_hojas and not (hoja and (hoja.anio or hoja.fecha))
                derivadas.append((bool(del_codigo) or del_legajo, del_legajo))
                faltan = []
                if ficha is not None and de_hojas:
                    # Una matrícula, un certificado o un recibo no traen cédula.
                    if not ficha.nombre:
                        faltan.append("el nombre")
                    if not (hoja and hoja.anio):
                        faltan.append("la fecha de la hoja" + (" (van los años del legajo)" if inicial else ""))
                elif ficha is not None:
                    if not ficha.nombre:
                        faltan.append("el nombre")
                    if not ficha.cedula:
                        faltan.append(
                            "la cédula"
                            + (f" (código {ficha.codigo})" if ficha.codigo else "")
                            + (f" (la ficha trae la tarjeta de identidad {ficha.tarjeta})" if ficha.tarjeta else "")
                            + (
                                f" (la ficha trae la libreta militar {ficha.libreta})"
                                if ficha.libreta and not ficha.tarjeta
                                else ""
                            )
                        )
                    if inicial is None and final is None:
                        faltan.append("los años de las notas")
                    elif final is None:
                        faltan.append("el año de grado (sólo se leyó el de ingreso)")
                    elif inicial is None:
                        faltan.append("el año de ingreso (sólo se leyó el de grado)")
                donde = (
                    f"la página {unidad.paginas[0]}"
                    if len(unidad.paginas) == 1
                    else f"las páginas {unidad.paginas[0]} a {unidad.paginas[-1]}"
                )
                filas.append(
                    {
                        "tipo": HISTORIA_ACADEMICA if ficha is not None else SIN_ESTUDIANTE,
                        "asunto": asunto,
                        "especialidad": especialidad,
                        "nombre": ficha.nombre if ficha else None,
                        "cedula": ficha.cedula if ficha else None,
                        "codigo": ficha.codigo if ficha else None,
                        "tarjeta": ficha.tarjeta if ficha else None,
                        "libreta": ficha.libreta if ficha else None,
                        # Cómo quedó cada casilla que el agente buscó otra vez:
                        # en blanco, no aparece, ilegible o sin verificar.
                        "verificado": asegurador.estados.get(unidad.paginas[0], {}),
                        "anio_inicial": inicial,
                        "anio_final": final,
                        # Las hojas sueltas dicen qué hoja son, y su fecha entera si la traen.
                        "clase": unidad.plantilla if de_hojas else None,
                        "fecha_exacta": (
                            f"{hoja.fecha[0]:02d}/{hoja.fecha[1]:02d}/{hoja.fecha[2]}" if hoja and hoja.fecha else None
                        ),
                        "folios": len(unidad.paginas),
                        "pagina_inicial": unidad.paginas[0],
                        "pagina_final": unidad.paginas[-1],
                        "archivo": nombre,
                        "carpeta": carpeta,
                        "archivo_generado": archivo if pidio_dividir else None,
                        # Cómo quedó su nombre y qué se leyó: lo que enseña la
                        # Revisión de nombres (2026-11-17). No va al FUID.
                        **(
                            {"revision_del_nombre": detalle_del_nombre[unidad.paginas[0]]}
                            if unidad.paginas[0] in detalle_del_nombre
                            else {}
                        ),
                        "observaciones": "; ".join(
                            [
                                *([f"no se leyó {', '.join(faltan)} en {donde} del PDF: revíselo en el papel"] if faltan else []),
                                *(
                                    [f"fecha inicial {del_codigo}: el año de ingreso que dice el código {ficha.codigo}"]
                                    if del_codigo and ficha is not None
                                    else []
                                ),
                                *([nota] if (nota := notas_del_nombre.get(unidad.paginas[0])) else []),
                                *notas_de_lo_releido.get(unidad.paginas[0], []),
                                *asegurador.notas.get(unidad.paginas[0], []),
                                *([de_la_ia] if de_la_ia else []),
                                *(f"{duda}: revísela" for duda in unidad.dudas),
                            ]
                        ),
                    }
                )
                _anunciar(payload, Stage.ASSEMBLING, detail=f"escribiendo {len(unidades)} PDF", done=orden, total=len(unidades))
        if pidio_dividir:
            # Cada PDF escrito, vuelto a abrir y casado hoja por hoja con el
            # original en el orden en que se escribió; y que ninguna hoja se
            # quede fuera de todos ni vaya en dos.
            comprobacion = comprobar_archivos(
                taller.source, esperado, carpeta_de_salida, huellas_de, paginas_del_original=total
            )
    finally:
        source.close()

    estudiantes = sum(1 for fila in filas if fila["tipo"] == HISTORIA_ACADEMICA)
    report: dict = {
        "document": nombre,
        "page_count": total,
        "tipo": "historia-academica",
        "task": str(TaskKind.INVENTORY_FILE),
        "inventario_actas": filas,
        "historias": estudiantes,
        "groups": [{"code": fila["archivo_generado"] or str(orden)} for orden, fila in enumerate(filas, start=1)],
        # Lo que las dos lecturas no confirmaron, en la cola de revisión de
        # siempre: la pantalla y el general de procesos ya la cuentan.
        "review_queue": [
            {"page": unidad.pagina_de_la_ficha, "reason": duda}
            for unidad in unidades
            if unidad.pagina_de_la_ficha
            for duda in unidad.dudas
        ],
    }
    if nombres_revisados:
        # Las cuentas del revisor de nombres, como las de fechas: sus dudas ya
        # van en la cola por las de cada estudiante.
        from ...application.revisor_de_nombres import (
            anotar_en_el_informe as anotar_los_nombres,
        )

        anotar_los_nombres(report, nombres_revisados, nombre, a_la_cola=False)
    if pidio_dividir:
        report["outputs"] = salidas
        report["dividido"] = True
    # El revisor de fechas (el operador, 2026-11-10: «estar muy seguro de cada
    # fecha en cada documento»), antes del agente de los datos y del FUID: los
    # años de cada estudiante contra lo ya leído de sus hojas, con la ventana
    # de años del PDF. Lo corregido con prueba va a la fila; lo dudoso, a Revisión.
    from .nominas import asegurar_las_fechas

    asegurar_las_fechas(
        report, filas, textos_de_las_filas, habilidad="historias", taller=taller,
        ventana=ventana, derivadas=derivadas,
    )
    # El agente también en los datos (2026-11-06): de cada estudiante, el
    # nombre, la cédula -- o la tarjeta, o la libreta militar --, el código y
    # las fechas extremas, antes de que vayan al FUID. Lo que no cuadra, a la
    # cola de revisión con su página.
    integridad = revisar_los_datos(filas, del_revisor.datos, aceptable=del_revisor.margen) if del_revisor.datos else None
    if revision is not None or aviso_del_revisor or comprobacion or integridad is not None:
        anotar_en_el_informe(
            report, revision, aviso_del_revisor, comprobacion, perfil=del_revisor.as_dict(), integridad=integridad
        )

    _escribir_el_fuid(payload, taller, nombre, filas, report)
    return report


def _reparto(unidades):
    """Las unidades -- un estudiante, una hoja suelta -- como grupos de páginas para el revisor."""
    from ...domain.grouping import GroupingResult, PageGroup
    from ...domain.resolution_code import ResolutionCode

    return GroupingResult(
        groups=[
            PageGroup(
                code=ResolutionCode(value=f"{orden:03d}", raw=f"{orden:03d}"),
                page_numbers=sorted(unidad.paginas),
            )
            for orden, unidad in enumerate(unidades, start=1)
        ]
    )


#: Cuántos renglones del nombre de Medicina van en cada mosaico, y a qué
#: resolución: van a máquina, y ocho a 300 ppp los leyó todos en internados
#: (2026-11-03).
RENGLONES_POR_MOSAICO = 8
DPI_DEL_RENGLON = 300


def _ubicar_en_la_capa(desde: float):
    """A qué altura está el rótulo, según la capa de texto: el renglón más alto desde ``desde``.

    La mitad de arriba de la ficha de Medicina es el «Registro de
    actividades», impreso al revés; su capa no dice nada que sirva. Sin
    Tesseract: la capa ya trae el rótulo impreso, y ubicarlo con Tesseract
    costaba una lectura de página entera por cada una.
    """
    from ...domain.historia_academica import plano

    def localizar(source, pagina, leyendas):
        alturas = [
            caja.top
            for caja in source.boxes_of(pagina)
            if caja.top >= desde and any(leyenda in plano(caja.text or "") for leyenda in leyendas)
        ]
        return min(alturas) if alturas else None

    return localizar


def _expedientes_de_medicina(payload, taller, source, local, textos, nombre):
    """Los expedientes de un PDF de Medicina, por el nombre de cada ficha y de cada hoja de notas.

    El nombre se lee del renglón: «Nombre del alumno» en la ficha y «Nombre»
    al pie de las notas. Con «OCR + IA», la IA, ``RENGLONES_POR_MOSAICO`` por
    página facturada; con «Solo OCR», el OCR de casa, renglón por renglón.
    """
    from ...adapters.mosaico_de_nombres import MosaicoDeCampo
    from ...domain.historia_medicina import (
        DESDE_LA_ALTURA,
        FICHA_DE_MEDICINA,
        FRANJA_DEL_ALUMNO,
        FRANJA_DEL_PIE,
        NOTAS_DE_MEDICINA,
        clase_de_pagina,
        expedientes_de_medicina,
        nombre_del_renglon,
    )

    clases = [clase_de_pagina(texto) for texto in textos]
    nombres: dict[int, str] = {}
    for franja, clase in ((FRANJA_DEL_ALUMNO, FICHA_DE_MEDICINA), (FRANJA_DEL_PIE, NOTAS_DE_MEDICINA)):
        taller.control.check()
        paginas = [numero for numero, de in enumerate(clases, start=1) if de == clase]
        if not paginas:
            continue
        localizar = _ubicar_en_la_capa(DESDE_LA_ALTURA[franja.campo])
        _anunciar(payload, Stage.IDENTIFYING, detail=f"leyendo {franja.campo}", done=0, total=len(paginas))
        # Sólo por el orden de los rótulos: el nombre decide el corte, y la
        # etiqueta de cada franja la devuelve el proveedor a veces cambiada.
        mosaico = taller.mosaico_de_campo(
            franja, localizar=localizar, tamano=RENGLONES_POR_MOSAICO, dpi=DPI_DEL_RENGLON, por_etiqueta=False
        )
        if mosaico is None:
            # Solo OCR: el mismo renglón, uno por imagen, con el OCR de casa.
            mosaico = MosaicoDeCampo(
                franja, localizar=localizar, leer=lambda imagen: local.read(imagen).text,
                tamano=1, dpi=DPI_DEL_RENGLON, lectores=2,
            )
        leidos = mosaico.leer_franjas(source, paginas)
        for numero in paginas:
            if leido := nombre_del_renglon(leidos.get(numero, "")):
                nombres[numero] = leido
        # Lo que no se leyó se vuelve a mirar antes de cortar, con otro recorte
        # y más zoom: un pie sin leer dejaba pegada la cartulina de VELASQUEZ
        # CANO RAFAEL a la de RAMON VILLALOBOS LOPEZ (UPD 3859597, 2026-11-03).
        # Las fichas en blanco no traen nombre y se vuelven a mirar igual: es
        # una franja por cada una, y no se sabe cuáles lo están.
        if sin_leer := [numero for numero in paginas if numero not in nombres]:
            releidos = mosaico.otra_mirada().leer_franjas(source, sin_leer)
            for numero in sin_leer:
                if leido := nombre_del_renglon(releidos.get(numero, "")):
                    nombres[numero] = leido
        logger.info("%s: %s leído en %d de %d páginas", nombre, franja.campo, sum(1 for n in paginas if n in nombres), len(paginas))
    unidades = expedientes_de_medicina(clases, nombres)
    # Las lecturas del nombre de cada estudiante: primero las del pie, a
    # máquina, que votan la grafía, y luego las de la ficha. Y los renglones de
    # donde salieron, por si hay que volver a mirarlos. El orden del nombre que
    # se entrega no es el del pie (apellidos primero) sino el de la ficha, que
    # lo escribe en «Nombre del alumno» con los nombres primero: sus lecturas
    # van aparte, en ``del_campo`` (el operador, 2026-11-28: «tal cual el papel»).
    lecturas: dict[int, list[str]] = {}
    renglones: dict[int, list[tuple[object, int]]] = {}
    del_campo: dict[int, list[str | None]] = {}
    for unidad in unidades:
        if unidad.ficha is None:
            continue
        de_cada = {
            clase: [numero for numero in unidad.paginas if clases[numero - 1] == clase]
            for clase in (NOTAS_DE_MEDICINA, FICHA_DE_MEDICINA)
        }
        lecturas[unidad.paginas[0]] = [
            nombres[numero] for clase in (NOTAS_DE_MEDICINA, FICHA_DE_MEDICINA) for numero in de_cada[clase] if numero in nombres
        ]
        renglones[unidad.paginas[0]] = [
            (franja, de_cada[clase][0])
            for franja, clase in ((FRANJA_DEL_PIE, NOTAS_DE_MEDICINA), (FRANJA_DEL_ALUMNO, FICHA_DE_MEDICINA))
            if de_cada[clase]
        ]
        del_campo[unidad.paginas[0]] = [nombres[numero] for numero in de_cada[FICHA_DE_MEDICINA] if numero in nombres]
    return unidades, lecturas, renglones, del_campo


def _con_la_ficha_primero(unidad, textos, de_medicina: bool) -> list[int]:
    """Las páginas del PDF del estudiante, con su ficha principal primero.

    El operador (2026-11-03): «la primera página del PDF dividido debe ser la
    página principal del estudiante». En Medicina el escaneo pone a veces las
    notas antes que la ficha (Ferrer Triana, internados, págs. 3 y 4) o una
    ficha en blanco delante (Castillo, UPD 3859597, pág. 1): la ficha con su
    nombre va primero, con su reverso -- la hoja de notas que la sigue --, y
    luego lo demás en el orden del escaneo. Sin ficha, como venía.
    """
    from ...domain.historia_medicina import NOTAS_DE_MEDICINA, clase_de_pagina

    ficha = unidad.pagina_de_la_ficha
    if not ficha or ficha not in unidad.paginas or ficha == unidad.paginas[0]:
        return list(unidad.paginas)
    primero = [ficha]
    reverso = ficha + 1
    if de_medicina and reverso in unidad.paginas and clase_de_pagina(textos[reverso - 1]) == NOTAS_DE_MEDICINA:
        primero.append(reverso)
    return primero + [numero for numero in unidad.paginas if numero not in primero]


def _buscar_las_cedulas(payload, taller, unidades, textos, textos_de_la_ficha, source) -> None:
    """La cédula de cada estudiante de Medicina que todavía no la tiene, buscada en todo su expediente.

    Primero lo que ya se leyó, gratis: la capa de texto de cada página suya y
    la ficha que leyó la IA (``cedula_del_expediente``). Y si se pidió la IA,
    el último intento: el renglón de la cédula de sus fichas, ampliado
    (``FRANJA_DE_LA_CEDULA``). El OCR de casa no: cambia cifras. Antes la
    cédula de Medicina sólo salía de la ficha leída por la IA (el operador,
    2026-11-03: «si un diploma, una historia académica debería llevar cédula…
    obligatoriamente; si no la lleva, déjalo así»).
    """
    from dataclasses import replace

    from ...domain.historia_medicina import (
        DESDE_LA_ALTURA,
        FICHA_DE_MEDICINA,
        FRANJA_DE_LA_CEDULA,
        cedula_de_la_ficha,
        cedula_del_expediente,
        clase_de_pagina,
    )

    sin_cedula = [unidad for unidad in unidades if unidad.ficha is not None and not unidad.ficha.cedula]
    for hecho, unidad in enumerate(sin_cedula, start=1):
        _anunciar(payload, Stage.IDENTIFYING, detail="buscando la cédula de cada estudiante", done=hecho, total=len(sin_cedula))
        leidos = [textos[numero - 1] for numero in unidad.paginas]
        leidos += [textos_de_la_ficha[numero] for numero in unidad.paginas if numero in textos_de_la_ficha]
        # Sin Tesseract: cambia cifras de la cédula -- «377851» por 877851,
        # «312325» por 4312325 (UPD 3859597, págs. 5 y 58) --, y una cédula
        # equivocada en el nombre del archivo es peor que ninguna.
        if cedula := cedula_del_expediente(leidos):
            unidad.ficha = replace(unidad.ficha, cedula=cedula)

    # El último intento, con la IA: el renglón de la cédula de cada ficha de
    # quien sigue sin ella, ampliado, tres por imagen.
    faltan = [unidad for unidad in sin_cedula if not unidad.ficha.cedula]
    fichas = {
        numero: unidad
        for unidad in faltan
        for numero in unidad.paginas
        if clase_de_pagina(textos[numero - 1]) == FICHA_DE_MEDICINA
    }
    mosaico = (
        taller.mosaico_de_campo(
            FRANJA_DE_LA_CEDULA,
            localizar=_ubicar_en_la_capa(DESDE_LA_ALTURA[FRANJA_DE_LA_CEDULA.campo]),
            por_etiqueta=False,
        )
        if fichas
        else None
    )
    if mosaico is None:
        return
    _anunciar(payload, Stage.IDENTIFYING, detail="leyendo con la IA el renglón de la cédula que falta")
    for numero, leido in mosaico.leer_franjas(source, sorted(fichas)).items():
        unidad = fichas[numero]
        if not unidad.ficha.cedula and (cedula := cedula_de_la_ficha(leido)):
            unidad.ficha = replace(unidad.ficha, cedula=cedula)


#: Cuántos renglones van por imagen al volver a mirarlos: menos que la primera
#: vez, para que la letra salga más grande.
RENGLONES_AL_RELEER = 3
#: La franja de la hoja suelta que se vuelve a mirar, en fracción de la hoja: la
#: mitad de arriba, donde va el nombre en la matrícula, el certificado y el recibo.
CABECERA_DE_LA_HOJA = (0.0, 0.05, 1.0, 0.6)


def _releer_en_medicina(taller, source):
    """Quien vuelve a mirar el pie o la ficha de Medicina con otro recorte y más zoom, y saca su nombre."""
    from ...domain.historia_medicina import DESDE_LA_ALTURA, nombre_del_renglon

    def releer(franja, paginas: list[int]) -> dict[int, str]:
        mosaico = taller.mosaico_de_campo(
            franja, localizar=_ubicar_en_la_capa(DESDE_LA_ALTURA[franja.campo]),
            tamano=RENGLONES_AL_RELEER, dpi=DPI_DEL_RENGLON, por_etiqueta=False,
        )
        if mosaico is None:
            return {}
        leidos = mosaico.otra_mirada().leer_franjas(source, paginas)
        return {pagina: leido for pagina, texto in leidos.items() if (leido := nombre_del_renglon(texto))}

    return releer


def _padron_del_trabajo(taller):
    """El padrón de la Universidad para este trabajo (``nombres_asegurados.padron_del_trabajo``)."""
    from .nombres_asegurados import padron_del_trabajo

    return padron_del_trabajo(taller)


def _nombres_del_operador(unidades, padron, notas_del_nombre, detalle) -> None:
    """El nombre que el operador corrigió o confirmó para esa cédula, tal cual: una persona miró el papel.

    Sólo lo del operador y sólo con la misma cédula y un nombre del mismo
    estudiante (``IndiceDelPadron.por_la_cedula``). Lo que el bot leyó en otro
    documento no corrige por su cuenta: va a la IA como candidato.
    """
    from dataclasses import replace

    if not len(padron):
        return
    for unidad in unidades:
        ficha = unidad.ficha
        if ficha is None or not ficha.nombre or not ficha.cedula:
            continue
        persona = padron.por_la_cedula(ficha.nombre, ficha.cedula)
        if persona is None or not persona.del_operador or persona.nombre == ficha.nombre:
            continue
        clave = unidad.paginas[0]
        notas_del_nombre[clave] = (
            f"nombre {persona.fuente} para la cédula {persona.cedula}"
            + (f" en «{persona.documento}»" if persona.documento else "")
            + f"; se leyó «{ficha.nombre}»"
        )
        detalle[clave] = {**detalle.get(clave, {}), "estado": "padron", "leido": ficha.nombre}
        unidad.ficha = replace(ficha, nombre=persona.nombre)
        # Lo que el operador ya decidió no vuelve a la cola.
        unidad.dudas[:] = [duda for duda in unidad.dudas if not duda.startswith("el nombre se leyó distinto")]


#: Dónde escribe la ficha de Medicina el nombre que da su orden.
CAMPO_DEL_ALUMNO = "el renglón «Nombre del alumno» de la ficha"


def _lecturas_del_campo(
    unidades, del_campo, textos, textos_de_la_ficha, conocidas, *, de_medicina: bool
) -> dict[int, list[str]]:
    """Lo que dice el campo del nombre de la ficha de cada estudiante en cada lectura, de la más fiable a la menos.

    * **Enfermería**: el renglón «Nombre del estudiante» ampliado
      (``_segunda_lectura``) y la página que leyó la IA (``leer_ficha``). Sin
      la IA, la capa de texto o el OCR de casa de la ficha, que es de donde ya
      salió el nombre.
    * **Medicina**: el renglón «Nombre del alumno» de cada ficha, el que leyó la
      IA o Tesseract para cortar (``_expedientes_de_medicina``), y la ficha que
      leyó entera la IA (``nombre_del_renglon``).

    Lo que lee gratis la capa de texto no entra si hay lecturas de la IA: es la
    más pobre, y una palabra suya de más completaría el nombre con basura.
    """
    from ...domain.historia_academica import leer_ficha
    from ...domain.historia_medicina import nombre_del_renglon

    salida: dict[int, list[str]] = {}
    for unidad in unidades:
        if unidad.ficha is None:
            continue
        clave = unidad.paginas[0]
        suyas = list(del_campo.get(clave, []))
        pagina = unidad.pagina_de_la_ficha
        if pagina and (de_la_ia := textos_de_la_ficha.get(pagina)):
            suyas.append(nombre_del_renglon(de_la_ia) if de_medicina else leer_ficha(de_la_ia).nombre)
        if pagina and not de_medicina and not any(suyas):
            suyas.append(leer_ficha(textos[pagina - 1], conocidas).nombre)
        salida[clave] = [lectura for lectura in suyas if lectura]
    return salida


def _del_operador(unidades, padron) -> set[int]:
    """Los estudiantes -- por su primera página -- cuyo nombre dio el operador para su cédula en el padrón."""
    if padron is None or not len(padron) or not hasattr(padron, "del_operador"):
        return set()
    return {
        unidad.paginas[0]
        for unidad in unidades
        if unidad.ficha is not None and unidad.ficha.cedula and padron.del_operador(unidad.ficha.cedula) is not None
    }


def _tal_cual_el_papel(
    unidades, lecturas_del_campo, detalle=None, *, de_medicina: bool = False, del_operador: Collection[int] = ()
) -> None:
    """El nombre de cada estudiante en el orden de su campo en la ficha, y completo; lo que no, a Revisión.

    El operador, 2026-11-28: «primero número consecutivo, después nombre y
    apellido tal cual salen en el documento, en la misma posición de nombre y
    apellido»; y de las historias, preguntado, «Tal cual el papel», aunque la
    carpeta quede mezclada. Medido en UPD3859724 (1982): «Betty Luz Zabaleta
    Muñoz» salía ZABOTA MUNOZ BETTY LUZ, y «Arroyo Vitola Elsa», ARROYO VITOLO.

    Lo decide ``tal_cual_el_papel`` de ``domain/revision_de_nombres.py``: la
    grafía de cada palabra es la que ya eligieron el voto, la IA, el padrón o
    el operador; el sitio, el del campo. El nombre al que le faltan palabras
    del campo va a Revisión con su motivo (``unidad.dudas``) y, con ``detalle``,
    como duda en la Revisión de nombres. El de los estudiantes ``del_operador``
    -- el nombre que él dio para su cédula -- sólo se ordena: lo que lee el
    OCR no le añade palabras ni lo devuelve a Revisión.
    """
    from dataclasses import replace

    from ...domain.revision_de_nombres import (
        A_REVISION,
        CAMPO_DEL_ESTUDIANTE,
        ESTADO_DE_LA_FILA,
        tal_cual_el_papel,
    )

    campo = CAMPO_DEL_ALUMNO if de_medicina else CAMPO_DEL_ESTUDIANTE
    for unidad in unidades:
        ficha = unidad.ficha
        if ficha is None or not ficha.nombre:
            continue
        clave = unidad.paginas[0]
        del_papel = tal_cual_el_papel(
            ficha.nombre, lecturas_del_campo.get(clave, []), campo=campo, completar=clave not in del_operador
        )
        if del_papel.nombre and del_papel.nombre != ficha.nombre:
            logger.info("nombre en el orden del papel: «%s» → «%s»", ficha.nombre, del_papel.nombre)
            unidad.ficha = replace(ficha, nombre=del_papel.nombre)
        if not del_papel.motivo:
            continue
        unidad.dudas.append(del_papel.motivo)
        if detalle is not None:
            suyo = detalle.get(clave) or {
                "pagina_de_la_ficha": unidad.pagina_de_la_ficha, "leido": ficha.nombre, "lecturas": [ficha.nombre],
            }
            leidas = list(suyo.get("lecturas") or [])
            if del_papel.del_campo and del_papel.del_campo not in leidas:
                leidas.append(del_papel.del_campo)
            detalle[clave] = {**suyo, "estado": ESTADO_DE_LA_FILA[A_REVISION], "lecturas": leidas}


def _imagen_del_nombre(source, unidad) -> bytes | None:
    """El renglón del nombre de la ficha y, debajo, Observaciones y el pie de la hoja de notas, en un JPEG.

    Es lo que mira el juez del nombre (``taller.juez_del_nombre``): el renglón
    donde Tesseract ubica «Nombre del estudiante» justo encima de «Dirección»
    (si no, la quinta parte de arriba de la ficha, donde va en todas sus
    plantillas), la zona de Observaciones, que en la tarjeta de 1968 repite el
    nombre en mayúsculas, y el pie de la hoja que sigue, donde la hoja de
    notas lo escribe otra vez. A 200 ppp: se lee la letra sin pasar de dos mil
    puntos de ancho.
    """
    import io

    from PIL import Image

    from ...adapters.mosaico_de_nombres import ubicar_con_tesseract, ubicar_encima_de
    from ...application.ports import Band
    from ...domain.historia_academica import FRANJA_DE_OBSERVACIONES, FRANJA_DEL_NOMBRE

    ficha = unidad.pagina_de_la_ficha
    if not ficha:
        return None
    try:
        arriba = ubicar_encima_de(FRANJA_DEL_NOMBRE.encima_de)(source, ficha, FRANJA_DEL_NOMBRE.leyendas)
        bandas = [
            (ficha, Band(0.0, max(0.0, arriba - 0.03), 1.0, min(1.0, arriba + 0.035)))
            if arriba is not None
            else (ficha, Band(0.0, 0.05, 1.0, 0.2))
        ]
        if (observaciones := ubicar_con_tesseract(source, ficha, FRANJA_DE_OBSERVACIONES.leyendas)) is not None:
            bandas.append((ficha, Band(0.0, max(0.0, observaciones - 0.005), 1.0, min(1.0, observaciones + 0.11))))
        if siguiente := next((numero for numero in unidad.paginas if numero > ficha), None):
            bandas.append((siguiente, Band(0.0, 0.9, 1.0, 1.0)))
        recortes = [Image.open(io.BytesIO(source.render(pagina, banda, 200))).convert("RGB") for pagina, banda in bandas]
    except Exception:  # noqa: BLE001 - sin imagen, el nombre queda votado
        logger.debug("no se pudo recortar el nombre de la página %s", ficha, exc_info=True)
        return None
    ancho = max(recorte.width for recorte in recortes)
    lienzo = Image.new("RGB", (ancho, sum(recorte.height + 10 for recorte in recortes)), "white")
    y = 0
    for recorte in recortes:
        lienzo.paste(recorte, (0, y))
        y += recorte.height + 10
    lienzo.thumbnail((2000, 2000))
    salida = io.BytesIO()
    lienzo.save(salida, "JPEG", quality=85)
    return salida.getvalue()


def _corregir_los_nombres(
    payload, taller, source, de_pago, unidades, lecturas, renglones, hojas, conocidas, nombre, notas_del_nombre,
    *, releer=None, a_revision=False, mirar=None, padron=None, detalle=None,
) -> dict:
    """El nombre de cada estudiante, con el revisor de nombres común a todas las habilidades.

    Lo pidió el operador el 2026-11-03: «que si el nombre está mal escrito, la
    IA tenga la habilidad de colocarle una aproximación correcta y muy
    cercana… lo más parecido a lo que se pueda leer en el renglón». El
    2026-11-17, para Enfermería: «que esté la IA para saber aproximar el nombre
    y acertar con el nombre comparando». Y ese mismo día, que la herramienta
    sea una para todas las habilidades: la decisión vive en
    ``application/revisor_de_nombres.py`` (el voto, la otra mirada de lo
    dudoso, la IA que mira el renglón, el padrón y lo que va a Revisión).

    Lo de las historias es de dónde sale cada cosa:

    * **la otra mirada** (``releer``): el pie y la ficha en Medicina, el renglón
      del nombre y Observaciones en la ficha de Enfermería, o la cabecera de la
      hoja a más resolución en las hojas sueltas;
    * **la imagen** que mira la IA (``mirar``, sólo la ficha de Enfermería);
    * **el padrón**, cuyas personas parecidas van a la IA como candidatas.

    Si el nombre cambia, la fila dice qué se leyó; con ``a_revision``, lo que
    no se confirma va a la cola con sus lecturas; en ``detalle`` queda cómo
    quedó cada nombre para la pantalla de Revisión. Devuelve lo revisado, para
    el informe.
    """
    from dataclasses import replace

    from ...application.ports import Band
    from ...application.revisor_de_nombres import PorRevisar
    from ...domain.historia_medicina import leer_hoja
    from ...domain.revision_de_nombres import A_REVISION
    from .nombres_asegurados import asegurar_los_nombres

    por_unidad = {unidad.paginas[0]: unidad for unidad in unidades if unidad.ficha is not None}

    def otra_mirada(dudosos: list) -> dict:
        _anunciar(payload, Stage.IDENTIFYING, detail="volviendo a mirar el renglón de los nombres dudosos")
        nuevas: dict[int, list[str]] = {}
        if renglones:
            # El renglón de cada uno, con otra mirada.
            de_la_franja = releer or _releer_en_medicina(taller, source)
            por_franja: dict[object, list[tuple[int, int]]] = {}
            for clave in dudosos:
                for franja, pagina in renglones.get(clave, []):
                    por_franja.setdefault(franja, []).append((clave, pagina))
            for franja, pares in por_franja.items():
                taller.control.check()
                leidos = de_la_franja(franja, [pagina for _, pagina in pares])
                for clave, pagina in pares:
                    if leido := leidos.get(pagina):
                        nuevas.setdefault(clave, []).append(leido)
        else:
            # Hojas sueltas: su cabecera, a más resolución.
            cabeceras = _leer_paginas_con_la_ia(
                payload, taller, source, de_pago, dudosos, nombre, "volviendo a mirar el nombre de cada hoja",
                banda=Band(*CABECERA_DE_LA_HOJA), dpi=300,
            )
            for clave, texto in cabeceras.items():
                if leido := leer_hoja(texto, por_unidad[clave].plantilla).nombre:
                    nuevas.setdefault(clave, []).append(leido)
        return nuevas

    personas = [
        PorRevisar(
            clave=clave,
            lecturas=lecturas.get(clave, []),
            cedula=unidad.ficha.cedula,
            imagen=(lambda unidad=unidad: mirar(unidad)) if mirar else None,
            pagina=unidad.pagina_de_la_ficha,
        )
        for clave, unidad in por_unidad.items()
    ]
    # Con ``mirar``, la IA mira el renglón de cada estudiante, con sus lecturas
    # al lado: también el de los confirmados, porque el OCR se equivoca igual
    # en la página y en el renglón ampliado (CORTEZ por CORTES, en las dos).
    revisados = asegurar_los_nombres(
        None,
        personas,
        taller=taller,
        documento=nombre,
        conocidas=conocidas,
        padron=padron,
        de_pago=de_pago is not None,
        mirar=bool(mirar),
        releer=otra_mirada if de_pago is not None else None,
        a_revision=a_revision,
    )
    for clave, revisado in revisados.items():
        if not revisado.nombre:
            continue
        unidad = por_unidad[clave]
        unidad.ficha = replace(unidad.ficha, nombre=revisado.nombre)
        if revisado.cambio:
            notas_del_nombre[clave] = f"nombre corregido; se leyó «{revisado.leido}»"
            logger.info("%s: «%s» → «%s» (lecturas: %s)", nombre, revisado.leido, revisado.nombre, list(revisado.lecturas))
        if revisado.estado == A_REVISION and revisado.motivo:
            # Ni otra mirada ni la IA lo confirman, y las lecturas no dicen
            # igual: a revisión con todas.
            unidad.dudas.append(revisado.motivo)
        if detalle is not None:
            detalle[clave] = revisado.detalle
    logger.info(
        "%s: %d nombres, %d a revisión, %d corregidos", nombre, len(revisados),
        sum(1 for revisado in revisados.values() if revisado.estado == A_REVISION), len(notas_del_nombre),
    )
    return revisados


def _leer_paginas_con_la_ia(
    payload, taller, source, de_pago, paginas, nombre, detalle, *, banda=None, dpi=200
) -> dict[int, str]:
    """Cada una de esas páginas, entera o su ``banda``, leída por la IA: una página facturada por página.

    Se rasterizan de a una -- el documento no se lee desde dos hilos -- y se
    piden de a ``LECTORES_DE_IA``. La que falla queda sin leer.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    candado = threading.Lock()

    def leer(numero: int) -> tuple[int, str]:
        try:
            with candado:
                imagen = source.render(numero, banda, dpi=dpi, formato="jpeg")
            return numero, de_pago.read(imagen).text or ""
        except Exception:  # noqa: BLE001 - sin la IA queda la capa de texto
            logger.warning("la IA no pudo leer la página %s de %s", numero, nombre, exc_info=True)
            return numero, ""

    leidas: dict[int, str] = {}
    pool = ThreadPoolExecutor(max_workers=LECTORES_DE_IA)
    try:
        futuros = [pool.submit(leer, numero) for numero in paginas]
        for hecho, futuro in enumerate(as_completed(futuros), start=1):
            taller.control.check()
            _anunciar(payload, Stage.IDENTIFYING, detail=detalle, done=hecho, total=len(futuros))
            numero, texto = futuro.result()
            if texto:
                leidas[numero] = texto
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return leidas


def _hojas_sueltas(payload, taller, source, de_pago, textos, nombre, *, lo_leido: dict[int, str] | None = None):
    """Un expediente por hoja suelta, y lo que dice cada una: nombre, código y fecha.

    Con «OCR + IA» la IA lee cada hoja entera: los nombres van a máquina en
    tablas que la capa de texto revuelve, o a mano en los recibos. Una página
    facturada por hoja. Con «Solo OCR», lo que deje leer la capa. ``lo_leido``
    recoge lo que leyó la IA de cada hoja: el papel del revisor de fechas
    (2026-11-10).
    """
    from ...domain.historia_academica import Ficha
    from ...domain.historia_medicina import (
        hojas_sueltas,
        leer_hoja,
        tipo_de_hoja,
        ventana_del_legajo,
    )

    leidas = {}
    if de_pago is not None:
        leidas = _leer_paginas_con_la_ia(
            payload, taller, source, de_pago, list(range(1, len(textos) + 1)), nombre, "leyendo con la IA cada hoja"
        )
        if lo_leido is not None:
            lo_leido.update(leidas)
    tipos = [tipo_de_hoja(leidas.get(numero, "")) or tipo_de_hoja(texto) for numero, texto in enumerate(textos, start=1)]
    unidades = hojas_sueltas(tipos)
    # La portada, si la hay: lo de antes de la primera hoja.
    portada = "\n".join(
        leidas.get(numero) or textos[numero - 1] for numero in (unidades[0].paginas if unidades[0].ficha is None else [])
    )
    ventana = ventana_del_legajo(nombre, portada)
    hojas = {}
    for unidad in unidades:
        if unidad.ficha is None:
            continue
        primera = unidad.paginas[0]
        hoja = leer_hoja(leidas.get(primera) or textos[primera - 1], unidad.plantilla, ventana=ventana)
        unidad.ficha = Ficha(nombre=hoja.nombre, codigo=hoja.codigo)
        hojas[primera] = hoja
    logger.info(
        "%s: %d hojas sueltas, %d con nombre y %d con fecha", nombre, len(hojas),
        sum(1 for hoja in hojas.values() if hoja.nombre), sum(1 for hoja in hojas.values() if hoja.anio),
    )
    return unidades, hojas, portada


def _anios_del_expediente(unidad, textos, textos_de_la_ficha, de_las_hojas, ventana, source, local):
    """El primer y el último año del estudiante, de sus hojas y del ingreso y el grado de su ficha.

    Si con eso no sale ninguno -- en los PDF de 2004 las notas no traen años y la
    capa de texto de la ficha dice «AÑO INGRESO 2-000» --, se relee la ficha con
    el OCR de casa, que sí lee «AÑO INGRESO 2000». Gratis y sólo esa página.
    """
    from ...domain.historia_academica import anios, anios_de_la_ficha

    pagina = unidad.pagina_de_la_ficha
    de_la_ficha = anios_de_la_ficha(textos_de_la_ficha.get(pagina) or textos[pagina - 1]) if pagina else []
    inicial, final = _con_los_extremos_de_la_ficha(anios(de_las_hojas, ventana=ventana, de_la_ficha=de_la_ficha), de_la_ficha)
    if inicial is None and pagina and pagina not in textos_de_la_ficha:
        try:
            releida = local.read(source.render(pagina, dpi=200)).text
        except Exception:  # noqa: BLE001 - sin la relectura queda N/A, con su nota
            logger.debug("no se pudo releer la ficha de la página %s", pagina, exc_info=True)
            return inicial, final
        de_la_ficha = anios_de_la_ficha(releida)
        inicial, final = _con_los_extremos_de_la_ficha(anios(de_las_hojas, ventana=ventana, de_la_ficha=de_la_ficha), de_la_ficha)
    return inicial, final


#: Cuántos estudiantes se leen con la IA a la vez: cada uno son dos páginas de
#: OCR y una consulta al chat, segundos de espera que no ocupan este proceso.
LECTORES_DE_IA = 4


def _leer_las_fichas_con_la_ia(
    payload, taller, source, de_pago, unidades, textos_de_la_ficha, notas_de_la_ia, nombre, *,
    de_medicina=False, leer_las_notas=lambda unidad: True,
):
    """La ficha y la primera hoja de notas de cada estudiante, leídas por la IA, y su nombre conciliado.

    En las de 1960 a 1990, escritas a mano, la capa de texto no deja leer ni el
    nombre, ni la cédula, ni los años: dos páginas facturadas por estudiante.
    Lo que lee la IA manda sobre lo de casa. Las páginas se renderizan de a una
    -- el documento no se lee desde dos hilos -- y se piden de a ``LECTORES_DE_IA``.

    En Medicina (``de_medicina``) la ficha, por la cédula, y las notas sólo de
    quien ``leer_las_notas``: van a máquina y su capa de texto suele traer los
    años. Y el nombre es el de sus renglones, que la IA ya leyó para cortar;
    su orden lo pone después la ficha (``_tal_cual_el_papel``, 2026-11-28).
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from ...domain.historia_academica import Ficha, leer_ficha
    from ...domain.historia_medicina import cedula_de_la_ficha

    nombrador = taller.lector_del_estudiante()
    candado = threading.Lock()
    con_ficha = [unidad for unidad in unidades if unidad.ficha is not None and unidad.pagina_de_la_ficha is not None]

    def leer_pagina(numero: int) -> str:
        try:
            with candado:
                imagen = source.render(numero, dpi=200, formato="jpeg")
            return de_pago.read(imagen).text or ""
        except Exception:  # noqa: BLE001 - sin la IA queda lo del OCR de casa
            logger.warning("la IA no pudo leer la página %s de %s", numero, nombre, exc_info=True)
            return ""

    def leer(unidad):
        ficha = leer_pagina(unidad.pagina_de_la_ficha)
        siguientes = [numero for numero in unidad.paginas if numero != unidad.pagina_de_la_ficha][:1]
        notas = leer_pagina(siguientes[0]) if siguientes and leer_las_notas(unidad) else ""
        conciliado = None
        if nombrador is not None and (ficha or notas) and not (de_medicina and unidad.ficha.nombre):
            conciliado = _nombre_por_la_ia(nombrador, f"{ficha}\n\n{notas}".strip(), nombre)
        return unidad, ficha, notas, conciliado

    pool = ThreadPoolExecutor(max_workers=LECTORES_DE_IA)
    try:
        futuros = [pool.submit(leer, unidad) for unidad in con_ficha]
        for hecho, futuro in enumerate(as_completed(futuros), start=1):
            taller.control.check()
            _anunciar(
                payload, Stage.IDENTIFYING, detail="leyendo con la IA la ficha y las notas de cada estudiante",
                done=hecho, total=len(futuros),
            )
            unidad, ficha, notas, conciliado = futuro.result()
            if ficha:
                textos_de_la_ficha[unidad.pagina_de_la_ficha] = ficha
            if notas:
                notas_de_la_ia[unidad.pagina_de_la_ficha] = notas
            de_la_ia, de_casa = leer_ficha(ficha), unidad.ficha
            # La cédula escrita al pie de la hoja de notas, si la ficha no la
            # trae: «CC 45444285 C/gena» (UPD3859718, pág. 144).
            de_las_notas = leer_ficha(notas)
            unidad.ficha = Ficha(
                nombre=(de_casa.nombre or conciliado) if de_medicina else (conciliado or de_la_ia.nombre or de_casa.nombre),
                cedula=de_la_ia.cedula
                or (cedula_de_la_ficha(ficha) if de_medicina else None)
                or de_casa.cedula
                or de_las_notas.cedula,
                codigo=de_casa.codigo or de_la_ia.codigo,
                anio_de_grado=de_la_ia.anio_de_grado or de_casa.anio_de_grado,
                tarjeta=de_la_ia.tarjeta or de_casa.tarjeta or de_las_notas.tarjeta,
                libreta=de_la_ia.libreta or de_casa.libreta,
            )
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


#: Cuánto texto de cada estudiante se le da a la IA para verificar: la ficha
#: entera y el principio de su hoja de notas.
TEXTO_PARA_VERIFICAR = 7000


class _Asegurador:
    """El agente se asegura antes de dar un dato por faltante.

    El operador, 2026-11-06, con las historias de Enfermería: «todavía hay falta
    de cédulas y de códigos… haz que los agentes se aseguren cuando en realidad
    no encuentren algo». A cada estudiante al que le falte la cédula (o la TI,
    o la libreta), el código o un año:

    1. **Otra vez, gratis**: en todo lo leído de sus hojas -- la capa de texto,
       la ficha y las notas que leyó la IA --, con todos los rótulos que se
       conocen («Código. 54-9010033», «Carné Estudiantil N°», «Documento de
       Identificación … N°»).
    2. **La IA, si se eligió**: sobre el texto que su OCR ya leyó (se paga por
       tokens, no por página), sólo por las casillas que faltan. Un número sólo
       se toma si está escrito en ese texto; si la casilla está en blanco, se
       dice que está en blanco.

    Lo que quede, queda con su estado -- «en blanco», «no aparece», «ilegible»
    o «sin verificar» -- en la fila (``verificado``), para que el agente de los
    datos y la auditoría digan la verdad de cada casilla.
    """

    def __init__(self, taller, textos, textos_de_la_ficha, notas_de_la_ia, leer_pagina=None):
        self._verificador = taller.verificador_de_fichas()
        #: Quien lee una página con el OCR de pago: sólo se verifica sobre una
        #: lectura de verdad, no sobre la capa de texto del escáner, que de la
        #: letra a mano trae basura y hacía decir «no aparece» a lo que estaba
        #: (págs. 13, 26 y 28 de UPD3859734, 2026-11-06).
        self._leer_pagina = leer_pagina
        self._textos = textos
        self._de_la_ficha = textos_de_la_ficha
        self._notas = notas_de_la_ia
        self._respuestas: dict[int, object] = {}
        #: Por estudiante (su primera página): casilla -> estado.
        self.estados: dict[int, dict[str, str]] = {}
        #: Por estudiante: lo que se encontró al asegurarse, para su fila.
        self.notas: dict[int, list[str]] = {}

    def propios(self, unidad) -> list[str]:
        """Todo lo leído de las hojas del estudiante: su capa de texto y lo que leyó la IA."""
        pagina = unidad.pagina_de_la_ficha
        return [
            *(texto for texto in (self._de_la_ficha.get(pagina), self._notas.get(pagina)) if texto),
            *(self._textos[numero - 1] for numero in unidad.paginas if 0 < numero <= len(self._textos)),
        ]

    def lectura_real(self, unidad) -> str:
        """La ficha leída por la IA; si aún no se leyó, se lee ahora (una página). Vacía si no se pudo."""
        pagina = unidad.pagina_de_la_ficha
        if (
            pagina
            and pagina not in self._de_la_ficha
            and self._leer_pagina is not None
            and (texto := self._leer_pagina(pagina))
        ):
            self._de_la_ficha[pagina] = texto
        return self._de_la_ficha.get(pagina) or ""

    def _para_la_ia(self, unidad) -> str:
        ficha = self.lectura_real(unidad)
        if not ficha.strip():
            return ""
        notas = self._notas.get(unidad.pagina_de_la_ficha) or ""
        return (f"FICHA:\n{ficha}\n\nHOJA DE NOTAS:\n{notas}" if notas else ficha)[:TEXTO_PARA_VERIFICAR]

    def _preguntar(self, unidad):
        """Lo que dice la IA de las casillas de su ficha, una vez por estudiante."""
        from ...domain.historia_academica import Verificacion, leer_la_verificacion

        clave = unidad.paginas[0]
        if clave not in self._respuestas:
            texto = self._para_la_ia(unidad)
            if not texto.strip():
                # Sin una lectura de verdad de su ficha no se verifica nada.
                self._respuestas[clave] = None
                return None
            try:
                respuesta = self._verificador.resumir(texto)
            except Exception:  # noqa: BLE001 - sin respuesta, la casilla queda sin verificar
                logger.warning("la IA no verificó la ficha de la página %s", unidad.pagina_de_la_ficha, exc_info=True)
                self._respuestas[clave] = None
            else:
                verificacion = leer_la_verificacion(respuesta, texto) if respuesta else Verificacion()
                self._respuestas[clave] = verificacion
                # Lo que dijo de cada casilla, sin sus números.
                logger.info(
                    "verificación de la ficha de la pág. %s: %s", unidad.pagina_de_la_ficha,
                    ", ".join(
                        f"{casilla} {estado}" + (f" ({verificacion.motivos[casilla]})" if casilla in verificacion.motivos else "")
                        for casilla, estado in verificacion.estados.items()
                    ),
                )
        return self._respuestas[clave]

    def _releer_gratis(self, unidad) -> None:
        from dataclasses import replace

        from ...domain.historia_academica import leer_ficha

        ficha = unidad.ficha
        for texto in self.propios(unidad):
            if ficha.identificacion and ficha.codigo:
                break
            otra = leer_ficha(texto)
            if not ficha.identificacion and otra.identificacion:
                ficha = replace(ficha, cedula=otra.cedula, tarjeta=otra.tarjeta, libreta=otra.libreta)
            if not ficha.codigo and otra.codigo and otra.codigo != re.sub(r"\D", "", ficha.cedula or ""):
                ficha = replace(ficha, codigo=otra.codigo)
        unidad.ficha = ficha

    def numeros(self, payload, unidades) -> None:
        """La identificación y el código de cada estudiante, asegurados."""
        from concurrent.futures import ThreadPoolExecutor
        from dataclasses import replace

        from ...domain.historia_academica import LEIDO, SIN_VERIFICAR

        faltan = []
        for unidad in unidades:
            if unidad.ficha is None or not unidad.pagina_de_la_ficha:
                continue
            self._releer_gratis(unidad)
            if not unidad.ficha.identificacion or not unidad.ficha.codigo:
                faltan.append(unidad)
        if not faltan:
            return
        if self._verificador is None:
            for unidad in faltan:
                self.estados[unidad.paginas[0]] = {
                    casilla: SIN_VERIFICAR for casilla in self._casillas_que_faltan(unidad.ficha)
                }
            return
        _anunciar(payload, Stage.IDENTIFYING, detail=f"asegurando con la IA los datos de {len(faltan)} estudiantes")
        # Antes de preguntar, una lectura de verdad de cada ficha que no la
        # tenga; con ella se vuelve a buscar gratis, y sólo lo que siga
        # faltando se le pregunta a la IA.
        for unidad in faltan:
            if self.lectura_real(unidad):
                self._releer_gratis(unidad)
        faltan = [u for u in faltan if not u.ficha.identificacion or not u.ficha.codigo]
        with ThreadPoolExecutor(max_workers=LECTORES_DE_IA) as pool:
            respuestas = list(pool.map(self._preguntar, faltan))
        for unidad, verificacion in zip(faltan, respuestas, strict=True):
            clave = unidad.paginas[0]
            casillas = self._casillas_que_faltan(unidad.ficha)
            if verificacion is None:
                self.estados[clave] = {casilla: SIN_VERIFICAR for casilla in casillas}
                continue
            ficha = unidad.ficha
            if not ficha.identificacion:
                for casilla in ("cedula", "tarjeta", "libreta"):
                    if numero := verificacion.numeros.get(casilla):
                        ficha = replace(ficha, **{casilla: numero})
                        self.notas.setdefault(clave, []).append(f"{casilla} {numero} leída al verificar con la IA")
                        break
            if (
                not ficha.codigo
                and (numero := verificacion.numeros.get("codigo"))
                and numero != re.sub(r"\D", "", ficha.cedula or "")
            ):
                ficha = replace(ficha, codigo=numero)
                self.notas.setdefault(clave, []).append(f"código {numero} leído al verificar con la IA")
            unidad.ficha = ficha
            self.estados[clave] = {
                casilla: verificacion.estados.get(casilla, SIN_VERIFICAR)
                for casilla in self._casillas_que_faltan(ficha)
                if verificacion.estados.get(casilla) != LEIDO
            }

    @staticmethod
    def _casillas_que_faltan(ficha) -> list[str]:
        casillas = [] if ficha.identificacion else ["cedula", "tarjeta", "libreta"]
        return casillas if ficha.codigo else [*casillas, "codigo"]

    def anios(self, unidad, inicial, final) -> tuple[int | None, int | None, str | None]:
        """Los años que le falten al estudiante, de lo que la IA lee en su ficha y sus notas."""
        from ...domain.datos_esperados import MAXIMO_DE_ANIOS
        from ...domain.historia_academica import anios as anios_de

        if (inicial and final) or self._verificador is None or unidad.ficha is None or not unidad.pagina_de_la_ficha:
            return inicial, final, None
        pagina = unidad.pagina_de_la_ficha
        if pagina not in self._notas and self._leer_pagina is not None:
            # Su hoja de notas, leída de verdad si no lo estaba: sus períodos
            # -- «IPA/05», «AÑO 90» -- son los años (TORRES PARERNINA, 2026-11-06).
            siguiente = next((numero for numero in unidad.paginas if numero != pagina), None)
            if siguiente and (texto := self._leer_pagina(siguiente)):
                self._notas[pagina] = texto
                self._respuestas.pop(unidad.paginas[0], None)  # se pregunta otra vez, con las notas
                desde, hasta = anios_de([texto])
                nuevo_inicial, nuevo_final = inicial or desde, final or hasta
                if (
                    (nuevo_inicial, nuevo_final) != (inicial, final)
                    and not (nuevo_inicial and nuevo_final and not 0 <= nuevo_final - nuevo_inicial <= MAXIMO_DE_ANIOS)
                ):
                    inicial, final = nuevo_inicial, nuevo_final
                    if inicial and final:
                        return inicial, final, "fechas extremas completadas con la hoja de notas leída al verificar"
        verificacion = self._preguntar(unidad)
        if verificacion is None:
            return inicial, final, None
        nuevo_inicial = inicial or verificacion.anio_ingreso
        nuevo_final = final or verificacion.anio_final
        if nuevo_inicial and nuevo_final and not 0 <= nuevo_final - nuevo_inicial <= MAXIMO_DE_ANIOS:
            return inicial, final, None
        if (nuevo_inicial, nuevo_final) == (inicial, final):
            return inicial, final, None
        return nuevo_inicial, nuevo_final, "fechas extremas completadas al verificar la ficha con la IA"


def _sin_numeros_ajenos(unidades, asegurador: _Asegurador) -> None:
    """Ningún estudiante se queda con la cédula, la TI, la libreta o el código de otro.

    CONDE DIAZ (Retirados 2003, 2026-11-06) salió con la cédula 22809768 de
    VILLALOBOS GARI, la de antes: su ficha la trae en blanco. Si dos estudiantes
    distintos comparten un número, se lo queda el que lo trae escrito en sus
    hojas; al otro se le quita, con su nota. Si ninguno o los dos lo traen, se
    queda como está y el agente de los datos lo marca como error.
    """
    from dataclasses import replace

    from ...domain.historia_academica import en_el_texto

    etiquetas = {"cedula": "la cédula", "tarjeta": "la tarjeta de identidad", "libreta": "la libreta militar", "codigo": "el código"}
    for casilla, etiqueta in etiquetas.items():
        por_numero: dict[str, list] = {}
        for unidad in unidades:
            if unidad.ficha is not None and (numero := re.sub(r"\D", "", getattr(unidad.ficha, casilla) or "")):
                por_numero.setdefault(numero, []).append(unidad)
        for numero, suyas in por_numero.items():
            if len(suyas) < 2 or len({(u.ficha.nombre or "").upper() for u in suyas}) < 2:
                continue
            propias = [u for u in suyas if any(en_el_texto(numero, t) for t in asegurador.propios(u))]
            if not propias or len(propias) == len(suyas):
                continue
            dueno = propias[0].ficha.nombre or f"la página {propias[0].paginas[0]}"
            for unidad in suyas:
                if unidad in propias:
                    continue
                unidad.ficha = replace(unidad.ficha, **{casilla: None})
                unidad.dudas.append(f"{etiqueta} {numero} es de {dueno} y no está en sus hojas: se quitó")
                logger.info("%s %s quitada de %s: es de %s", etiqueta, numero, unidad.ficha.nombre, dueno)


def _segunda_lectura(payload, taller, source, unidades, conocidas=(), notas_de_la_ia=None, notas=None, *, del_campo=None):
    """El nombre, la cédula y el código de cada ficha releídos con zoom en sus zonas.

    Tesseract ubica en la imagen el rótulo de cada zona -- «Nombre del
    estudiante», «Observaciones», «Cédula o tarjeta» -- y su renglón se lee
    ampliado, tres por página facturada (``domain/doble_lectura.py``).

    * **La cédula y la tarjeta**: si la página y el renglón discrepan, el
      renglón se mira otra vez con otro recorte y más zoom (``otra_mirada``),
      y vale lo que digan dos de las tres (``desempatar_numero``); si no, la
      de la página, a revisión.
    * **El código** que la página no leyó, de la zona de Observaciones:
      «código = 820414».
    * **El nombre** no se decide aquí: se devuelven sus lecturas -- la de la
      página, la del pie de la hoja de notas, la del renglón y la de
      Observaciones -- y los renglones de donde salieron, para votarlas,
      volver a mirar con zoom lo que no se confirme y que la IA lo aproxime,
      como en Medicina (``_corregir_los_nombres``; el operador, 2026-11-17).
      La del renglón «Nombre del estudiante» va además a ``del_campo``: es la
      que dice el orden del nombre que se entrega (2026-11-28).

    Las notas de cómo se decidió un número van a ``notas``, por estudiante.
    """
    from dataclasses import replace

    from ...domain.doble_lectura import desempatar_numero
    from ...domain.historia_academica import (
        FRANJA_DE_LA_CEDULA,
        FRANJA_DE_OBSERVACIONES,
        FRANJA_DEL_NOMBRE,
        leer_ficha,
        nombre_al_pie_de_las_notas,
        nombre_de_observaciones,
    )

    lecturas: dict[int, list[str | None]] = {}
    renglones: dict[int, list[tuple[object, int]]] = {}
    con_ficha = [unidad for unidad in unidades if unidad.ficha is not None and unidad.pagina_de_la_ficha]
    if not con_ficha:
        return lecturas, renglones
    paginas = [unidad.pagina_de_la_ficha for unidad in con_ficha]
    leidos = {}
    for franja in (FRANJA_DE_LA_CEDULA, FRANJA_DEL_NOMBRE, FRANJA_DE_OBSERVACIONES):
        taller.control.check()
        _anunciar(payload, Stage.IDENTIFYING, detail=f"releyendo {franja.campo} con zoom")
        mosaico = taller.mosaico_de_campo(franja)
        leidos[franja.campo] = mosaico.leer_franjas(source, paginas) if mosaico is not None else {}

    def discrepa(principal, segunda) -> bool:
        return bool(principal and segunda and principal != segunda)

    segundas = {pagina: leer_ficha(leidos[FRANJA_DE_LA_CEDULA.campo].get(pagina, "")) for pagina in paginas}
    en_disputa = [
        unidad.pagina_de_la_ficha
        for unidad in con_ficha
        if discrepa(unidad.ficha.cedula, segundas[unidad.pagina_de_la_ficha].cedula)
        or discrepa(unidad.ficha.tarjeta, segundas[unidad.pagina_de_la_ficha].tarjeta)
    ]
    terceras = {}
    if en_disputa and (mosaico := taller.mosaico_de_campo(FRANJA_DE_LA_CEDULA)) is not None:
        taller.control.check()
        _anunciar(payload, Stage.IDENTIFYING, detail=f"mirando otra vez {len(en_disputa)} cédulas que no coinciden")
        terceras = {
            pagina: leer_ficha(texto) for pagina, texto in mosaico.otra_mirada().leer_franjas(source, en_disputa).items()
        }

    for unidad in con_ficha:
        pagina = unidad.pagina_de_la_ficha
        segunda, tercera = segundas[pagina], terceras.get(pagina)
        cedula, duda_de_la_cedula, nota_de_la_cedula = desempatar_numero(
            unidad.ficha.cedula, segunda.cedula, tercera.cedula if tercera else None, "la cédula"
        )
        tarjeta, duda_de_la_tarjeta, nota_de_la_tarjeta = desempatar_numero(
            unidad.ficha.tarjeta, segunda.tarjeta, tercera.tarjeta if tercera else None, "la tarjeta de identidad"
        )
        observaciones = leidos[FRANJA_DE_OBSERVACIONES.campo].get(pagina, "")
        # El código que la página no leyó, con su rótulo en Observaciones.
        codigo = unidad.ficha.codigo or leer_ficha(observaciones).codigo
        unidad.ficha = replace(unidad.ficha, cedula=cedula, tarjeta=tarjeta, codigo=codigo)
        unidad.dudas.extend(duda for duda in (duda_de_la_cedula, duda_de_la_tarjeta) if duda)
        if notas is not None:
            notas.setdefault(unidad.paginas[0], []).extend(
                nota for nota in (nota_de_la_cedula, nota_de_la_tarjeta) if nota
            )
        del_renglon = leer_ficha(leidos[FRANJA_DEL_NOMBRE.campo].get(pagina, "")).nombre
        lecturas[unidad.paginas[0]] = [
            unidad.ficha.nombre,
            nombre_al_pie_de_las_notas((notas_de_la_ia or {}).get(pagina, ""), conocidas),
            del_renglon,
            nombre_de_observaciones(observaciones, conocidas),
        ]
        renglones[unidad.paginas[0]] = [(FRANJA_DEL_NOMBRE, pagina), (FRANJA_DE_OBSERVACIONES, pagina)]
        if del_campo is not None and del_renglon:
            del_campo.setdefault(unidad.paginas[0], []).append(del_renglon)
    return lecturas, renglones


def _releer_en_la_ficha(taller, source, conocidas):
    """Quien vuelve a mirar un renglón de la ficha de Enfermería con otro recorte y más zoom, y saca su nombre."""
    from ...domain.historia_academica import (
        FRANJA_DE_OBSERVACIONES,
        leer_ficha,
        nombre_de_observaciones,
    )

    def releer(franja, paginas: list[int]) -> dict[int, str]:
        mosaico = taller.mosaico_de_campo(franja, tamano=RENGLONES_AL_RELEER)
        if mosaico is None:
            return {}
        leidos = mosaico.otra_mirada().leer_franjas(source, paginas)
        if franja is FRANJA_DE_OBSERVACIONES:
            nombres = {pagina: nombre_de_observaciones(texto, conocidas) for pagina, texto in leidos.items()}
        else:
            nombres = {pagina: leer_ficha(texto).nombre for pagina, texto in leidos.items()}
        return {pagina: nombre for pagina, nombre in nombres.items() if nombre}

    return releer


def _con_los_extremos_de_la_ficha(de_las_notas, de_la_ficha):
    """Si la ficha dice los dos extremos -- «1965-1968» y el grado en 1970 --, mandan sobre el grupo de las notas.

    El grupo de años de ``anios`` parte en dos un ingreso y un grado separados
    más de cuatro años, y se quedaba con uno solo: «1961-1961» para quien
    entró en 1961 y se licenció en 1974 (caja 00C003277, 2026-10-30).
    """
    inicial, final = de_las_notas
    ingreso, grado = (list(de_la_ficha) + [None, None])[:2]
    if ingreso and grado and ingreso <= grado:
        inicial = min(ingreso, inicial or ingreso)
        final = max(grado, final or grado)
    return inicial, final


def _nombre_por_la_ia(nombrador, texto: str, nombre: str) -> str | None:
    """El nombre del estudiante que la IA saca del texto de su ficha, o ``None`` si no lo dice el papel."""
    from ...application.ports import ResumenNoDisponible
    from ...domain.historia_academica import nombre_de_la_ia

    try:
        respuesta = nombrador.resumir(texto)
    except ResumenNoDisponible as error:
        logger.warning("la IA no nombró a un estudiante de %s: %s", nombre, error)
        return None
    return nombre_de_la_ia(respuesta, texto)


# -- los libros de calificaciones (2026-11-27) ---------------------------------------
#
# El operador, sobre «8. ACTA 9 FACULTAD DE ODONTOLOGIA CALIFICACIONES 3194 -
# 3198»: dividir e inventariar cada libro, un PDF y una fila por alumno con «el
# nombre y la especialidad», y la lista de la promoción «su PDF y su fila».
# Las reglas del papel viven en ``domain/calificaciones.py``; aquí se lee, se
# asegura lo leído con las mismas piezas de las historias y se entrega con el
# estándar único de la Universidad: «NN_NOMBRE - ODONTOLOGIA.pdf».

#: La habilidad que dice el informe de un libro de calificaciones.
HABILIDAD_CALIFICACIONES = "Calificaciones"
#: Lo que se declara en la pantalla para un libro de calificaciones (``TipoPedido.CALIFICACIONES``).
_DECLARADO_CALIFICACIONES = "calificaciones"
#: Dónde escribe cada hoja el nombre del alumno, en fracción de la hoja: la
#: constancia «Que, ____ cursó y aprobó» (a mano en 1995) y la continuación
#: «Continuación calificaciones de ____». Lo que mira la IA si se eligió.
_RENGLON_DEL_NOMBRE = {"CONSTANCIA": (0.14, 0.32), "CONTINUACION": (0.06, 0.22)}


def _es_libro_de_calificaciones(payload: dict, taller, capas: list[str], nombre: str) -> bool:
    """Si el PDF es un libro de calificaciones, por su capa de texto y su ruta.

    El nombre del PDF y el de su carpeta desempatan cuando la capa no deja leer
    la lista («CALIFICACIONES», «PROMOCION»), y también lo que declaró el
    operador. Que el papel diga otra cosa manda: el dominio exige igual las
    hojas de cada alumno.
    """
    from ...domain.calificaciones import es_libro_de_calificaciones

    pista = f"{taller.source.parent.name} {nombre}"
    if str(payload.get("tipo") or "").strip().lower() == _DECLARADO_CALIFICACIONES:
        pista += " CALIFICACIONES"
    try:
        return es_libro_de_calificaciones(capas, pista)
    except Exception:  # noqa: BLE001 - si el reconocedor falla, el PDF sigue como historia
        logger.warning("no se pudo decidir si %s es un libro de calificaciones", nombre, exc_info=True)
        return False


def _hoja_de_calificaciones(source, local, numero: int, texto: str, nombre: str) -> tuple[str, str]:
    """El texto de una hoja de un libro de calificaciones y de dónde salió.

    * **De cabeza** (1995, pág. 81): se endereza, como en Medicina, y su texto es
      el de Tesseract leyéndola derecha.
    * **La lista**: Tesseract la relee y se queda la lectura con más filas
      legibles; la capa de 2003 separa las letras («ARAN DA 8 E TAN C O U R T»)
      y Tesseract lee «ARANDA BETANCOURT MILENA».
    * **Lo que no es ninguna hoja del libro** -- un anexo, o una hoja con la capa
      rota --: Tesseract decide, como en las historias.
    * Lo demás, su capa: gratis.
    """
    from ...domain.calificaciones import (
        LISTA,
        LISTA_SIGUE,
        de_cabeza,
        filas_legibles,
        plantilla_de_calificaciones,
    )
    from ...domain.historia_academica import plano
    from ...domain.historia_medicina import al_reves

    def releer(dpi: int = 200) -> str | None:
        try:
            return local.read(source.render(numero, dpi=dpi)).text
        except Exception:  # noqa: BLE001 - una página que no se deja leer sigue con su capa
            logger.debug("no se pudo releer la página %s de %s", numero, nombre, exc_info=True)
            return None

    if de_cabeza(texto) or al_reves(texto):
        source.enderezar(numero)
        if (leido := releer()) is not None:
            return leido, "ocr_full_page"
        return texto, "text_layer"
    cual = plantilla_de_calificaciones(texto)
    if cual in (LISTA, LISTA_SIGUE) or (cual is None and filas_legibles(texto)):
        # A dos resoluciones, y gana la que más filas deja leer: en la tabla de
        # 2003 Tesseract lee 29 filas a 200 ppp y 10 a 300, que en cambio leen
        # mejor la letra pequeña de otras listas (2026-11-27).
        mejor, de_donde = texto, "text_layer"
        for dpi in DPI_DE_LA_LISTA:
            leido = releer(dpi)
            if leido and filas_legibles(leido) > filas_legibles(mejor):
                mejor, de_donde = leido, "ocr_full_page"
        return mejor, de_donde
    if cual is None:
        # Un anexo, o una hoja con la capa rota. La relectura no convierte un
        # anexo con capa en una hoja del libro: la copia de la cédula de 2003,
        # pág. 84, releída, pasaba por un record y abría un alumno de más. Sólo
        # una capa casi vacía cede a lo que diga Tesseract.
        leido = releer()
        if leido and (
            (plantilla_de_calificaciones(leido) is None and len(plano(leido)) > len(plano(texto)) // 2)
            or (len(plano(texto)) < CAPA_ROTA and plantilla_de_calificaciones(leido) is not None)
        ):
            return leido, "ocr_full_page"
    return texto, "text_layer"


#: Desde cuántas letras de capa una hoja no está rota: menos, y lo que diga Tesseract manda.
CAPA_ROTA = 80
#: A qué resoluciones relee Tesseract la lista de la promoción.
DPI_DE_LA_LISTA = (200, 300)


def _nombre_del_pdf_estandar(orden: int, asunto: str, *, carpeta: Path | None = None) -> str:
    """«03_ALFARO ZOLA LIZELIA M - ODONTOLOGIA.pdf»: el orden y el asunto de su fila, en mayúsculas.

    El estándar único de la Universidad (2026-11-27): el nombre del PDF es el
    asunto de su fila, con espacios; sin los caracteres que Windows no admite
    y recortado para no pasar el límite de ruta. Lo que se recorta es el
    nombre, nunca la especialidad que va detrás del último « - ».
    """
    from ...domain.naming import WINDOWS_PATH_LIMIT

    limpio = unicodedata.normalize("NFD", asunto).encode("ascii", "ignore").decode().upper()
    limpio = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", limpio).split()).strip(" .")
    prefijo = f"{orden:02d}_"
    cabe = LARGO_DEL_NOMBRE + 20
    if carpeta is not None:
        cabe = min(cabe, WINDOWS_PATH_LIMIT - len(str(carpeta)) - 1 - len(".pdf"))
    cabe = max(cabe - len(prefijo), 16)
    if len(limpio) > cabe:
        cabeza, separador, cola = limpio.rpartition(" - ")
        if separador and len(cola) + 3 < cabe:
            limpio = cabeza[: cabe - len(cola) - 3].rstrip(" .-") + " - " + cola
        else:
            limpio = limpio[:cabe].rstrip(" .-")
    return f"{prefijo}{limpio}.pdf"


def _paginas_en_su_orden(unidad) -> list[int]:
    """La hoja A primero y la B detrás, aunque se escanearan al revés; luego lo demás en el orden del escaneo.

    El operador (2026-11-03): «la primera página del PDF dividido debe ser la
    página principal del estudiante».
    """
    primero = [*unidad.hojas_a, *unidad.hojas_b]
    return primero + [numero for numero in unidad.paginas if numero not in primero]


def _imagen_del_renglon_de_calificaciones(source, unidad) -> bytes | None:
    """El renglón del nombre del alumno, para la IA que lo mira: la ficha del record o la constancia y su continuación."""
    import io

    from PIL import Image

    from ...application.ports import Band
    from .nombres_asegurados import apilar

    if unidad.plantilla == "RECORD":
        return _imagen_del_nombre(source, unidad)
    piezas = [(pagina, _RENGLON_DEL_NOMBRE["CONSTANCIA"]) for pagina in unidad.hojas_a[:1]]
    piezas += [(pagina, _RENGLON_DEL_NOMBRE["CONTINUACION"]) for pagina in unidad.hojas_b[:1]]
    try:
        recortes = [
            Image.open(io.BytesIO(source.render(pagina, Band(0.0, arriba, 1.0, abajo), 200))).convert("RGB")
            for pagina, (arriba, abajo) in piezas
        ]
    except Exception:  # noqa: BLE001 - sin imagen, el nombre queda votado
        logger.debug("no se pudo recortar el nombre de la página %s", unidad.pagina_de_la_ficha, exc_info=True)
        return None
    return apilar(recortes) if recortes else None


#: La franja del record donde va la casilla «C.C. #», en fracción de la hoja,
#: y a qué resolución se relee: en 1998 va hacia el 27 % de la altura.
FRANJA_DE_LA_CEDULA_DEL_RECORD = (0.20, 0.34)
DPI_DE_LA_CEDULA = 300


def _cedulas_releidas(source, local, records, nombre: str) -> None:
    """La cédula de cada record, releída gratis en su franja ampliada y contrastada con la capa.

    La capa del record de ARRIETA VERGARA (1998, pág. 7) dice «C.C. #
    46.766 044» y el papel 45.766.044; la de ALCALA REVOLLEDO (pág. 3),
    «73.141.^30». Sin la IA nadie lo cruzaba. Tesseract relee la franja de la
    casilla a 300 ppp. Medido en los 62 records de 1998: 7 iguales, 1 distinta
    (la de ARRIETA, bien releída), 10 sólo en la capa, 5 sólo releídas (la de
    ALCALA, bien) y 39 sin cédula escrita a máquina.

    * **Distintas**: queda la de la capa y la fila va a Revisión con las dos.
    * **Sólo releída**: no se toma; va a Revisión con lo que se lee. Medido en
      el papel: la casilla escrita a mano «72.229.333» (1998, pág. 89) y
      «73.557.786» (1999, pág. 53) Tesseract las lee 92229333 y 92559786 --el
      7 a mano por un 9--, como cambiaba cifras en Medicina (UPD 3859597). Una
      cédula equivocada es peor que una por revisar; con «OCR + IA» la asegura
      el agente.
    """
    from ...application.ports import Band
    from ...domain.calificaciones import cedula_del_record

    for unidad in records:
        try:
            arriba, abajo = FRANJA_DE_LA_CEDULA_DEL_RECORD
            imagen = source.render(unidad.pagina_de_la_ficha, Band(0.0, arriba, 1.0, abajo), DPI_DE_LA_CEDULA)
            releida = cedula_del_record(local.read(imagen).text)
        except Exception:  # noqa: BLE001 - sin la relectura queda la de la capa
            logger.debug("no se pudo releer la cédula de la página %s de %s", unidad.pagina_de_la_ficha, nombre, exc_info=True)
            continue
        if not releida or releida == unidad.ficha.cedula:
            continue
        if unidad.ficha.cedula:
            unidad.dudas.append(f"la cédula se leyó {unidad.ficha.cedula} en la capa y {releida} releída con zoom")
        else:
            unidad.dudas.append(
                f"la casilla de la cédula se lee {releida} releída con zoom y la capa no la trae (puede ir a mano)"
            )


def _libro_de_calificaciones(payload, taller, source, de_pago, textos, nombre, carpeta, total, conocidas, padron, local=None) -> dict:
    """Divide e inventaría un libro de calificaciones: cada lista y cada alumno, un PDF y una fila.

    El reparto es el del dominio (``unidades_del_libro``). Luego, lo mismo que
    las historias para leer bien:

    * **la IA, si se pidió**, lee la hoja A de cada alumno (la constancia o el
      record) y su hoja B, y concilia el nombre; esa lectura entra en el
      nombre completo y se vota contra la lista;
    * **el revisor de nombres** vota cada nombre entre la lista, la hoja y la IA,
      con la lista de la promoción como padrón adicional, y lleva a Revisión
      lo que no se confirma;
    * **el asegurador de números** (cédula y código) en los records;
      la constancia no trae cédula: queda «no aparece»;
    * **los apellidos al derecho** por el orden alfabético del libro;
    * **el revisor de cortes**, la **comprobación del disco**, **el revisor de
      fechas** y **el agente de los datos**.

    El informe dice el cuadre de la lista contra los PDF de alumnos y cada
    nombre tomado de la lista o que no cuadra con la hoja.
    """
    from dataclasses import replace

    import pymupdf

    from ...adapters.huellas_pdf import huellas_de
    from ...application.entrega import comprobar_archivos
    from ...application.integridad_de_los_datos import revisar_los_datos
    from ...application.perfiles_de_revision import GENERICO, perfil_de
    from ...application.revisor_de_cortes import anotar_en_el_informe, revisar_sin_romper
    from ...application.revisor_de_nombres import PorRevisar
    from ...application.task import TaskKind
    from ...domain import calificaciones as cal
    from ...domain.datos_esperados import (
        apellidos_al_derecho,
        codigo_por_el_patron,
        patron_de_los_codigos,
    )
    from ...domain.historia_academica import NO_APARECE, ventana_de_anios
    from ...domain.naming import document_folder
    from ...domain.padron import IndiceDelPadron, Persona
    from ...domain.revision_de_nombres import A_REVISION
    from .nombres_asegurados import asegurar_los_nombres
    from .nominas import asegurar_las_fechas, el_papel_de_la_fila, escribir_paginas

    _anunciar(payload, Stage.IDENTIFYING, detail="libro de calificaciones: cada lista y cada alumno")
    unidades = cal.unidades_del_libro(textos)
    alumnos = [unidad for unidad in unidades if unidad.tipo == cal.CALIFICACIONES]
    listas = [unidad for unidad in unidades if unidad.tipo == cal.LISTA_DE_ALUMNOS]
    logger.info("%s: libro de calificaciones, %d listas y %d alumnos", nombre, len(listas), len(alumnos))

    # La lista de la promoción, padrón adicional: sus nombres desempatan el voto
    # y son candidatos para la IA que mira el renglón.
    de_la_lista = [
        Persona(nombre=fila.nombre, fuente="lista de la promoción", documento=nombre)
        for lista in listas
        for fila in lista.alumnos
        if len(fila.nombre.split()) >= 2
    ]
    padron_del_libro = IndiceDelPadron([*getattr(padron, "personas", []), *de_la_lista])
    conocidas = set(conocidas) | {p for persona in de_la_lista for p in persona.nombre.split() if len(p) >= 3}

    # La IA, si se pidió: la hoja A y la B de cada alumno, y su nombre conciliado.
    textos_de_la_ficha: dict[int, str] = {}
    notas_de_la_ia: dict[int, str] = {}
    if de_pago is not None and alumnos:
        antes = {unidad.paginas[0]: unidad.ficha.nombre for unidad in alumnos}
        _leer_las_fichas_con_la_ia(
            payload, taller, source, de_pago, alumnos, textos_de_la_ficha, notas_de_la_ia, nombre
        )
        for unidad in alumnos:
            nuevas = [
                leida
                for leida in (
                    unidad.ficha.nombre if unidad.ficha.nombre != antes[unidad.paginas[0]] else None,
                    cal.nombre_de_la_hoja(textos_de_la_ficha.get(unidad.pagina_de_la_ficha, ""), unidad.plantilla),
                    cal.nombre_de_la_hoja(notas_de_la_ia.get(unidad.pagina_de_la_ficha, "")),
                )
                if leida
            ]
            if nuevas:
                # Lo que leyó la IA entra en el nombre completo y se vota contra la lista.
                unidad.lecturas_de_la_hoja = [*dict.fromkeys([*nuevas, *unidad.lecturas_de_la_hoja])]
                unidad.ficha = replace(unidad.ficha, nombre=antes[unidad.paginas[0]])
                cal.datos_del_alumno(unidad, textos)

    # El revisor de nombres, el mismo de todas las habilidades.
    notas_del_nombre: dict[int, str] = {}
    detalle_del_nombre: dict[int, dict] = {}
    personas = [
        PorRevisar(
            clave=unidad.paginas[0],
            lecturas=[
                unidad.ficha.nombre,
                *([unidad.de_la_lista.nombre] if unidad.de_la_lista else []),
                *unidad.lecturas_de_la_hoja,
            ],
            cedula=unidad.ficha.cedula,
            imagen=(lambda unidad=unidad: _imagen_del_renglon_de_calificaciones(source, unidad)),
            pagina=unidad.pagina_de_la_ficha,
        )
        for unidad in alumnos
        if unidad.ficha is not None and unidad.ficha.nombre
    ]
    revisados = asegurar_los_nombres(
        None, personas, taller=taller, documento=nombre, conocidas=conocidas, padron=padron_del_libro,
        de_pago=de_pago is not None, mirar=de_pago is not None, releer=None, a_revision=True,
    )
    por_clave = {unidad.paginas[0]: unidad for unidad in alumnos}
    for clave, revisado in revisados.items():
        unidad = por_clave[clave]
        if revisado.nombre:
            if revisado.cambio:
                notas_del_nombre[clave] = f"nombre corregido; se leyó «{revisado.leido}»"
            unidad.ficha = replace(unidad.ficha, nombre=revisado.nombre)
        if revisado.estado == A_REVISION and revisado.motivo:
            unidad.dudas.append(revisado.motivo)
        detalle_del_nombre[clave] = revisado.detalle

    # Los números: el asegurador en los records; la constancia no trae cédula.
    candado = threading.Lock()

    def leer_la_ficha(numero: int) -> str:
        if de_pago is None:
            return ""
        try:
            with candado:
                imagen = source.render(numero, dpi=200, formato="jpeg")
            return de_pago.read(imagen).text or ""
        except Exception:  # noqa: BLE001 - sin la lectura, la casilla queda sin verificar
            logger.warning("la IA no pudo leer el record de la página %s de %s", numero, nombre, exc_info=True)
            return ""

    asegurador = _Asegurador(taller, textos, textos_de_la_ficha, notas_de_la_ia, leer_pagina=leer_la_ficha)
    records = [unidad for unidad in alumnos if unidad.plantilla == cal.RECORD]
    if local is not None:
        _anunciar(payload, Stage.IDENTIFYING, detail="releyendo con zoom la cédula de cada record")
        _cedulas_releidas(source, local, records, nombre)
    _sin_numeros_ajenos(alumnos, asegurador)
    asegurador.numeros(payload, records)
    for unidad in alumnos:
        if unidad.plantilla == cal.CONSTANCIA and not unidad.ficha.identificacion:
            asegurador.estados[unidad.paginas[0]] = {casilla: NO_APARECE for casilla in ("cedula", "tarjeta", "libreta")}
    _sin_numeros_ajenos(alumnos, asegurador)
    _nombres_del_operador(alumnos, padron, notas_del_nombre, detalle_del_nombre)
    # El nombre tal cual lo escribe el papel (el operador, 2026-11-28): el
    # orden alfabético del libro sólo avisa, a Revisión.
    for indice, sugerido in apellidos_al_derecho([unidad.ficha.nombre for unidad in alumnos]).items():
        alumnos[indice].dudas.append(
            f"el orden alfabético del libro sugiere «{sugerido}» para el nombre «{alumnos[indice].ficha.nombre}»: "
            "revise los apellidos en el papel; el PDF lleva el nombre como lo escribe la hoja"
        )
    patron = patron_de_los_codigos([unidad.ficha.codigo for unidad in alumnos])
    for unidad in alumnos:
        if corregido := codigo_por_el_patron(unidad.ficha.codigo, patron, unidad.anio_inicial):
            unidad.dudas.append(
                f"código {unidad.ficha.codigo} corregido a {corregido} por el patrón del libro ({patron}…): revíselo en el papel"
            )
            unidad.ficha = replace(unidad.ficha, codigo=corregido)
        if unidad.nombre_de_la_lista and unidad.de_la_lista is not None:
            unidad.dudas.append(
                f"nombre tomado de la fila {unidad.de_la_lista.orden} de la lista de la promoción: la hoja no deja "
                "leerlo (a mano); revíselo en el papel o léalo con «OCR + IA»"
            )

    # El revisor de cortes: cada costura entre documentos contra el papel.
    del_revisor = perfil_de("calificaciones")
    if del_revisor is GENERICO:
        del_revisor = perfil_de("historias")
    por_pagina = dict(enumerate(textos, start=1))
    revision, aviso_del_revisor = revisar_sin_romper(
        _reparto(unidades), por_pagina, del_revisor.patrones(por_pagina), juez=taller.juez_de_costuras()
    )

    pidio_dividir = payload.get("task") in (str(TaskKind.SPLIT), str(TaskKind.BOTH))
    carpeta_de_salida = taller.destination / document_folder(nombre)
    if pidio_dividir:
        carpeta_de_salida.mkdir(parents=True, exist_ok=True)
    # Los años posibles del libro: los de la carrera de la promoción, del
    # periodo de sus listas. Con la ventana de las historias (de las hojas que
    # no son ficha) el «1ER AÑO 1990» del record de 1998 caía fuera (1992-2000)
    # y 55 de 63 alumnos iban a Revisión.
    periodos = [unidad.titulo.anio for unidad in listas if unidad.titulo and unidad.titulo.anio]
    ventana = (
        (min(periodos) - cal.ANIOS_DE_CARRERA - 2, max(periodos) + 1)
        if periodos
        else ventana_de_anios(textos, nombre=nombre)
    )
    esperado: dict[str, list[int]] = {}
    salidas: list[str] = []
    filas: list[dict] = []
    textos_de_las_filas: list[list[str]] = []
    derivadas: list[tuple[bool, bool]] = []
    _anunciar(payload, Stage.ASSEMBLING, detail=f"escribiendo {len(unidades)} PDF", done=0, total=len(unidades))
    comprobacion = None
    with pymupdf.open(taller.source) as original:
        for orden, unidad in enumerate(unidades, start=1):
            taller.control.check()
            fila = _fila_de_calificaciones(unidad, nombre, carpeta, asegurador, notas_del_nombre, detalle_del_nombre)
            archivo = _nombre_del_pdf_estandar(orden, fila["asunto"], carpeta=carpeta_de_salida)
            if pidio_dividir:
                en_orden = _paginas_en_su_orden(unidad) if unidad.tipo == cal.CALIFICACIONES else list(unidad.paginas)
                escribir_paginas(original, taller.source, en_orden, carpeta_de_salida / archivo)
                esperado[archivo] = en_orden
                salidas.append((carpeta_de_salida / archivo).relative_to(taller.destination).as_posix())
            fila["archivo_generado"] = archivo if pidio_dividir else None
            filas.append(fila)
            # El papel de sus años: sus hojas, también el record, que escribe
            # el año de cada semestre («ASIGNATURAS Sem 1er Año 1990»). Los
            # años del alumno sólo salen de esas marcas (``anios_de_las_notas``),
            # nunca de la fecha de nacimiento ni de la del grado.
            textos_de_las_filas.append(
                el_papel_de_la_fila(
                    [
                        notas_de_la_ia.get(unidad.pagina_de_la_ficha) or "",
                        *(textos[n - 1] for n in unidad.paginas if n not in unidad.anexos),
                    ],
                    ventana,
                )
            )
            derivadas.append((unidad.inicial_del_codigo, unidad.final_de_la_lista))
            _anunciar(payload, Stage.ASSEMBLING, detail=f"escribiendo {len(unidades)} PDF", done=orden, total=len(unidades))
    if pidio_dividir:
        comprobacion = comprobar_archivos(
            taller.source, esperado, carpeta_de_salida, huellas_de, paginas_del_original=total
        )

    cuadre = cal.cuadre_con_la_lista(unidades)
    report: dict = {
        "document": nombre,
        "page_count": total,
        "tipo": "historia-academica",
        "habilidad": HABILIDAD_CALIFICACIONES,
        "task": str(TaskKind.INVENTORY_FILE),
        "inventario_actas": filas,
        "historias": len(alumnos),
        "calificaciones": {
            "listas": len(listas),
            "alumnos": len(alumnos),
            "cuadre_de_la_lista": cuadre,
            "nombres_de_la_lista": [
                fila["archivo_generado"] or fila["nombre"] for fila in filas if fila.get("nombre_de_la_lista")
            ],
            "nombres_que_no_cuadran": [
                fila["archivo_generado"] or fila["nombre"] for fila in filas if fila.get("no_cuadra_con_la_lista")
            ],
        },
        "groups": [{"code": fila["archivo_generado"] or str(orden)} for orden, fila in enumerate(filas, start=1)],
        "review_queue": [
            {"page": unidad.pagina_de_la_ficha or unidad.paginas[0], "reason": duda}
            for unidad in unidades
            for duda in unidad.dudas
        ],
    }
    if cuadre["en_la_lista"] != cuadre["alumnos"]:
        aviso = (
            f"La lista de la promoción trae {cuadre['en_la_lista']} filas legibles y salieron "
            f"{cuadre['alumnos']} PDF de alumnos ({cuadre['emparejados']} emparejados con su fila): revise el cuadre."
        )
        report["notices"] = [aviso]
        report["review_queue"].append({"page": listas[0].paginas[0] if listas else 1, "reason": aviso})
    if revisados:
        from ...application.revisor_de_nombres import (
            anotar_en_el_informe as anotar_los_nombres,
        )

        anotar_los_nombres(report, revisados, nombre, a_la_cola=False)
    if pidio_dividir:
        report["outputs"] = salidas
        report["dividido"] = True
    asegurar_las_fechas(
        report, filas, textos_de_las_filas, habilidad="historias", taller=taller, ventana=ventana, derivadas=derivadas
    )
    integridad = revisar_los_datos(filas, del_revisor.datos, aceptable=del_revisor.margen) if del_revisor.datos else None
    if revision is not None or aviso_del_revisor or comprobacion or integridad is not None:
        anotar_en_el_informe(
            report, revision, aviso_del_revisor, comprobacion, perfil=del_revisor.as_dict(), integridad=integridad
        )
    _escribir_el_fuid(payload, taller, nombre, filas, report)
    return report


def _fila_de_calificaciones(unidad, nombre: str, carpeta: str, asegurador, notas_del_nombre, detalle_del_nombre) -> dict:
    """La fila de una lista o de un alumno, con la estructura del estándar único (``fuid_historias``)."""
    from ...domain import calificaciones as cal
    from ...domain.nombre_con_identificador import con_identificador

    primera, ultima = unidad.paginas[0], unidad.paginas[-1]
    donde = f"la página {primera}" if primera == ultima else f"las páginas {primera} a {ultima}"
    comun = {
        "folios": len(unidad.paginas),
        "pagina_inicial": primera,
        "pagina_final": ultima,
        "archivo": nombre,
        "carpeta": carpeta,
        "especialidad": cal.ODONTOLOGIA,
    }
    if unidad.tipo == cal.LISTA_DE_ALUMNOS:
        titulo = unidad.titulo or cal.TituloDeLaLista("LISTA DE ALUMNOS DE ODONTOLOGIA")
        return {
            **comun,
            "tipo": cal.LISTA_DE_ALUMNOS,
            # El título que no dice de qué lista es -- «LISTA DE ALUMNOS DE
            # ODONTOLOGIA» a secas, o con su fecha sola -- lleva sus páginas:
            # nunca un nombre simple (2026-11-28). Es también el nombre de su PDF.
            "asunto": con_identificador(titulo.titulo, fecha=titulo.fecha, paginas=(primera, ultima)),
            "nombre": None,
            "anio_inicial": titulo.anio,
            "anio_final": titulo.anio,
            "fecha_exacta": titulo.fecha,
            "alumnos_en_la_lista": len(unidad.alumnos),
            "observaciones": "; ".join(
                [
                    f"{len(unidad.alumnos)} filas legibles en la lista",
                    *([] if titulo.anio else [f"no se leyó el año de la lista en {donde} del PDF: revíselo en el papel"]),
                ]
            ),
        }
    ficha = unidad.ficha
    persona = ficha.nombre or f"PAGINAS {primera}-{ultima}"
    faltan = []
    if not ficha.nombre:
        faltan.append("el nombre")
    if not ficha.codigo:
        faltan.append("el código")
    if unidad.plantilla == cal.RECORD and not ficha.identificacion:
        # El record trae la casilla «C.C. #»; la constancia, no.
        faltan.append("la cédula")
    if unidad.anio_inicial is None:
        faltan.append("el primer año de las notas")
    return {
        **comun,
        "tipo": cal.CALIFICACIONES,
        # Un nombre que no distingue -- una palabra sola, «MARTHA - ODONTOLOGIA»
        # -- lleva su cédula leída o sus páginas (2026-11-28).
        "asunto": con_identificador(
            cal.asunto_de_calificaciones(persona),
            persona=ficha.nombre,
            cedula=None if "cedula" in asegurador.estados.get(unidad.paginas[0], {}) else ficha.identificacion and ficha.identificacion[1],
            paginas=(primera, ultima),
        ),
        "nombre": ficha.nombre,
        "cedula": ficha.cedula,
        "codigo": ficha.codigo,
        "tarjeta": ficha.tarjeta,
        "libreta": ficha.libreta,
        "verificado": asegurador.estados.get(unidad.paginas[0], {}),
        "anio_inicial": unidad.anio_inicial,
        "anio_final": unidad.anio_final,
        "clase": None,
        "fecha_exacta": None,
        "fila_de_la_lista": unidad.de_la_lista.orden if unidad.de_la_lista else None,
        "nombre_de_la_lista": unidad.nombre_de_la_lista,
        "no_cuadra_con_la_lista": unidad.no_cuadra,
        **(
            {"revision_del_nombre": detalle_del_nombre[unidad.paginas[0]]}
            if unidad.paginas[0] in detalle_del_nombre
            else {}
        ),
        "observaciones": "; ".join(
            [
                *([f"no se leyó {', '.join(faltan)} en {donde} del PDF: revíselo en el papel"] if faltan else []),
                *(
                    [f"fecha inicial {unidad.anio_inicial}: el año de ingreso que dice el código {ficha.codigo}"]
                    if unidad.inicial_del_codigo
                    else []
                ),
                *(
                    [f"fecha final {unidad.anio_final}: el periodo de la lista de la promoción"]
                    if unidad.final_de_la_lista
                    else []
                ),
                *([nota] if (nota := notas_del_nombre.get(unidad.paginas[0])) else []),
                *unidad.notas,
                *asegurador.notas.get(unidad.paginas[0], []),
                *(f"{duda}: revísela" for duda in unidad.dudas),
            ]
        ),
    }


def _escribir_el_fuid(payload: dict, taller: Taller, nombre: str, filas: list[dict], report: dict) -> None:
    """El FUID del PDF junto al trabajo, con la oficina de su carpeta. Que falle no deshace lo leído."""
    from ...adapters.fuid_de_la_entrega import SUFIJO_JUNTO_AL_TRABAJO as SUFIJO
    from ...adapters.fuid_de_la_entrega import escribir_fuid
    from ...domain.naming import sheet_filename

    _anunciar(payload, Stage.INVENTORYING, detail="escribiendo el FUID", done=0, total=1)
    destino = taller.destination / sheet_filename(nombre, SUFIJO, directory_length=len(str(taller.destination)))
    try:
        report["inventario"] = escribir_fuid(filas, destino, oficina=payload.get("oficina")).name
    except Exception as error:  # noqa: BLE001 - lo leído sirve igual
        logger.warning("no se pudo escribir el FUID de %s", nombre, exc_info=True)
        report["inventario_error"] = f"{type(error).__name__}: {error}"
    _anunciar(payload, Stage.DONE)


def _sin_estudiantes(payload: dict, taller: Taller, nombre: str, carpeta: str, total: int) -> dict:
    """Un PDF sin ninguna ficha reconocible: una fila para el PDF entero, que se entrega tal cual."""
    from ...adapters.fuid_de_la_entrega import PDF_ENTERO
    from ...application.task import TaskKind

    logger.info("%s: ninguna ficha de estudiante reconocible; se inventaría el PDF entero", nombre)
    _anunciar(payload, Stage.ASSEMBLING, detail="ninguna ficha reconocible: el PDF se inventaría entero")
    filas = [
        {
            "tipo": PDF_ENTERO,
            "archivo": nombre,
            "carpeta": carpeta,
            "folios": total,
            "pagina_inicial": 1,
            "pagina_final": total,
            "entero": True,
            "observaciones": (
                "No se reconoció la ficha de ningún estudiante: se inventaría el PDF entero, "
                "con el asunto y los años de su nombre. Revíselo para dividirlo por estudiante."
            ),
        }
    ]
    report: dict = {
        "document": nombre,
        "page_count": total,
        "tipo": "historia-academica",
        "task": str(TaskKind.INVENTORY_FILE),
        "inventario_actas": filas,
        "historias": 0,
        "groups": [{"code": "1"}],
        "review_queue": [],
        "notices": ["Ninguna ficha de estudiante reconocible: el PDF se entregó entero, con una fila en el FUID."],
    }
    _escribir_el_fuid(payload, taller, nombre, filas, report)
    return report
