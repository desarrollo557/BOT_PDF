"""Inventariar actas de consejo: una fila por acta, con su número, su fecha, sus folios y su resumen.

No se parte nada: el PDF queda como llegó. Lo que sale son filas de un
inventario sencillo -- no el FUID --, con las columnas que el operador pidió:
la carpeta, el archivo, las páginas, el acta («ACTA ORDINARIA No. 022»), su
fecha («Lunes 17 de diciembre de 2012»), el folio inicial y el final, cuántos
folios son y un resumen de lo que se trató.

Un PDF puede traer un acta -- los de la carpeta UPD3859771 -- o un libro entero
de ellas -- los de UPD3859772 a UPD3859778, con doce a sesenta actas cada uno
--. `actas_del_pdf` decide cuáles son y qué páginas lleva cada una, y aquí se
lee cada una por separado: un acta es una fila, la traiga sola o encuadernada.

Cada cosa se lee con lo más barato que la sabe leer:

* el acta y la fecha están impresas, y salen de la capa de texto del escaneo o
  de Tesseract, gratis;
* qué hojas están foliadas se sabe contando tinta en la esquina, sin leer, y
  de ahí sale el número de folios;
* el folio está **escrito a mano** y Tesseract no lo lee -- sobre el acta de
  ejemplo acertó una esquina de veintiuna --, así que lo lee el OCR de pago,
  pero sólo la esquina de la primera hoja foliada y la de la última de cada
  acta, apiladas en una imagen: una página facturada por acta;
* el resumen lo escribe un modelo de lenguaje a partir del **texto que ya sacó
  el OCR de casa**, nunca de la imagen, limpio de membretes, de ruido y del
  llamado a lista, que el operador pidió no ver.

En un libro, las lecturas de pago de sus actas van varias a la vez: son esperas
al proveedor, y una tras otra harían de un libro de sesenta actas diez minutos.

Sin la ayuda de pago -- «Solo OCR», o sin llave -- se inventaría igual: el acta,
la fecha y el número de folios salen del papel, y las observaciones dicen qué
faltó y por qué.
"""

from __future__ import annotations

import difflib
import logging
import math
import re
import time
import unicodedata
from collections import Counter, deque
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from ..domain.acta_consejo import (
    BANDA_DEL_FOLIO,
    TRAZO_DE_FOLIO,
    ActaDeConsejo,
    ActasDelPdf,
    FoliosDelActa,
    TramoDeActa,
    acta_del_nombre,
    actas_del_pdf,
    depurar_resumen,
    encabezados_de_acta,
    fechas_fuera_de_lugar,
    foliacion_por_pagina,
    folio_de_la_pagina,
    folios_del_libro,
    folios_por_continuidad,
    folios_que_cuadran,
    leer_acta,
    numeros_del_nombre,
    numeros_escritos,
    organo_de_la_fila,
    organo_dominante,
    renglones_repetidos,
    serie_del_acta,
    sin_actas_ajenas_al_nombre,
    sin_anexos_anteriores,
    texto_para_resumir,
)
from ..domain.acta_grado import (
    CORREGIDO,
    DEDUCIDO,
    FRANJAS_DE_LA_LISTA,
    HOLGURA_DEL_ORDEN_DEL_LIBRO,
    NOMBRE_SIN_EVIDENCIA,
    PORTADA_DEL_LIBRO,
    ROTULO_DE_CALIFICACIONES,
    ROTULO_DE_CEREMONIA,
    TITULOS_QUE_NO_SON_DE_GRADO,
    ActaDelLibro,
    GraduadoDelActa,
    acta_anulada,
    acta_sin_terminar,
    actas_de_grado_del_pdf,
    actas_del_libro_colectivo,
    alumnos_de_la_nota_final,
    alumnos_de_la_tabla_de_notas,
    alumnos_de_las_calificaciones,
    antes_de_las_cuestiones,
    anulada_por_su_nota,
    asignatura_del_examen,
    asunto_del_acta_de_grado,
    asunto_del_graduado,
    calificaciones_del_alumno,
    casa_con_el_orden,
    cedulas_con_zoom,
    completar_acta,
    con_la_fecha_al_final,
    con_la_franja,
    datos_de_la_ia,
    dia_de_la_ceremonia,
    dice_cual_preparatorio,
    es_acta_abreviada,
    es_acta_colectiva,
    es_acta_de_examen,
    es_alumno_de_la_lista,
    es_de_ceremonia_colectiva,
    es_el_formulario_del_examen_de_grado,
    es_encabezado_con_fila,
    es_encabezado_de_lista,
    es_libro_de_actas_colectivas,
    es_nombre_de_persona,
    es_un_titulo,
    especialidad_del_examen,
    estudiantes_declarados,
    examen_de_la_frase,
    fecha_a_medias,
    fecha_de_grado,
    fecha_fuera_del_orden,
    folio_del_texto,
    folios_de_la_foliacion,
    graduados_de_la_lista,
    juntar_graduados,
    le_falta_algo,
    lectura_colectiva_de_la_ia,
    lecturas_del_nombre,
    leer_acta_de_grado,
    mejor_lectura,
    necesita_zoom,
    nombre_a_la_perfeccion,
    nombre_completo_en_la_tabla,
    nombre_con_evidencia,
    nombre_de_la_colectiva,
    nombre_de_lo_que_no_es_un_graduado,
    nombre_del_acta_de_grado,
    numero_en_el_encabezado,
    numero_impreso_del_acta,
    numero_y_rango,
    numeros_de_la_serie,
    numeros_de_los_graduados,
    numeros_por_series_anuales,
    orden_del_libro,
    ordinal_del_renglon,
    paginas_compartidas,
    palabras_en_comun,
    puestos_de_la_lista,
    rango_reparado,
    renglones_en_bucle,
    reparto_del_libro_colectivo,
    rotulo_del_acta_colectiva,
    sin_la_nota_en_letras,
    sin_quien_firma,
    sospechosas_de_anuladas,
    titulo_del_examen,
    titulos_del_examen,
    voto_de_tres_lecturas,
)
from ..domain.acta_grado import (
    FINAL as EXAMEN_FINAL,
)
from ..domain.acta_grado import (
    PREPARATORIO as EXAMEN_PREPARATORIO,
)
from ..domain.acta_grado import (
    ROTULO as ROTULO_DE_GRADO,
)
from ..domain.acta_grado import (
    SIN_DECIR as EXAMEN_SIN_DECIR,
)
from ..domain.acta_grado import (
    con_alguna_palabra_conocida as _con_alguna_palabra_conocida,
)
from ..domain.aprendizaje import libro_de
from ..domain.certeza_de_campos import Campo
from ..domain.certeza_de_campos import mismo_valor as mismo_valor_del_dato
from ..domain.diligencia_en_el_papel import (
    DEL_OCR_DE_CERCA_DE_LA_CEDULA,
    ELECCIONES_IGUALES_DEL_JUEZ,
    EN_LA_TIRA_DE_LA_CEDULA,
    ESQUEMA_DE_LA_FECHA,
    ESQUEMA_DE_LAS_OPCIONES,
    ESQUEMA_DEL_JUEZ,
    ESQUEMA_DEL_RENGLON,
    MIRADAS_DEL_JUEZ,
    OPCIONES_DE_LA_CEDULA,
    PEDIDO_DE_LA_DILIGENCIA,
    PEDIDO_DE_LA_TIRA,
    PEDIDO_DEL_RENGLON_DE_LA_CEDULA,
    PEDIDO_DEL_RENGLON_DE_LA_FECHA,
    PEDIDO_DEL_RENGLON_DEL_CARGO,
    PEDIDO_DEL_RENGLON_DEL_NUMERO,
    Comprobacion,
    DatosDeLaDiligencia,
    LoVistoEnElPapel,
    cedula_del_texto_de_cerca,
    cedulas_por_la_misma_persona,
    cedulas_que_no_casan,
    cedulas_votadas_por_la_persona,
    cifras_del_juez,
    comprobar_la_diligencia,
    eleccion_de_las_opciones,
    es_diligencia,
    hace_falta_otra_mirada,
    largo_de_las_cedulas_del_libro,
    le_falta_una_cifra,
    leer_lo_visto,
    numeros_por_la_serie,
    opciones_de_la_cifra,
    pedido_del_juez_de_la_cifra,
    pedido_del_juez_de_las_opciones,
    responde_al_esquema,
)
from ..domain.doble_lectura import decidir_con_la_ia
from ..domain.esqueleto_de_nombres import nombre_del_pdf_de_la_posesion
from ..domain.estandar_de_nombres import titulo_canonico
from ..domain.etiquetas_del_formato import CARGO as ETIQUETA_CARGO
from ..domain.etiquetas_del_formato import CEDULA as ETIQUETA_CEDULA
from ..domain.etiquetas_del_formato import (
    ETIQUETAS,
    banda_del_dato,
    cedula_del_renglon,
    franja_de_la_etiqueta,
    impresas_en_la_banda,
    trae_la_etiqueta,
    zonas_de_la_tinta,
)
from ..domain.etiquetas_del_formato import FECHA_DE_LA_DILIGENCIA as ETIQUETA_FECHA
from ..domain.etiquetas_del_formato import NUMERO_DE_LA_DILIGENCIA as ETIQUETA_NUMERO
from ..domain.fechas import fechas_de
from ..domain.ficha_de_la_hoja import (
    ABRE,
    SIGUE,
    VA_CON_OTRA,
    FichaDeLaHoja,
    MarcasDeLaEsquina,
    actas_razonadas,
    ficha_de_la_hoja,
    hojas_de_muestra,
    numera_sus_actas,
    pide_otra_mirada,
    razonar_las_hojas,
)
from ..domain.formulario import recuadro_tras, texto_del_formulario
from ..domain.graduado import (
    VOCABULARIO_DE_LOS_TITULOS,
    dudas_de,
    firmantes_del_libro,
    nombre_con_la_cola_del_renglon,
    nombre_limpio,
    nombre_y_titulo_separados,
    parecido_de_la_letra,
    sin_el_relleno_del_renglon,
    sin_firmantes,
    titulo_del_vocabulario,
    titulo_limpio,
    titulos_unificados,
)
from ..domain.graduado import cedula as cedula_leida
from ..domain.grouping import GroupingResult, PageGroup
from ..domain.libro_de_posesiones import (
    numeros_que_rompen_la_serie,
    numeros_repetidos,
    una_forma_por_persona,
)
from ..domain.naming import es_del_orden, orden_con_su_ancho
from ..domain.nombre_con_identificador import con_identificador
from ..domain.nombres import (
    alumnos_de_varios,
    calidad,
    clave,
    consenso,
    consenso_de_cedulas,
    habla_de_un_solo_alumno,
    habla_de_varios_alumnos,
    palabras_de,
    parece_palabra_de_nombre,
    sin_perder_conocidas,
    zona_del_nombre,
)
from ..domain.orden_de_las_fechas import fechas_que_rompen_el_orden, juzgar_el_orden
from ..domain.orden_por_el_folio import tramos_seguidos
from ..domain.piezas_de_acta import (
    ACTA,
    ANEXO,
    PORTADA,
    SIN_SESION,
    PiezaDeActa,
    piezas_de_la_sesion,
    resumen_de_piezas,
)
from ..domain.puntas_del_documento import abre_un_acta, tramos_por_las_puntas
from ..domain.razonamiento import (
    corregir_anio,
    igual_a_los_lados,
    mes_y_anio,
    mismo_numero,
    vecinas_de,
)
from ..domain.resolution_code import ResolutionCode
from ..domain.revision_de_nombres import (
    APELLIDO_REPARADO,
    ESTADO_DE_LA_FILA,
    con_los_apellidos_reparados,
    motivo_de_los_apellidos,
)
from ..domain.revision_de_nombres import CORREGIDO as NOMBRE_CORREGIDO
from ..domain.serie_del_legajo import anio_dentro_del_libro, rango_de_anios_del_nombre
from .certeza import (
    CONTROL_POR_DOCUMENTO,
    certeza_del_acta,
    es_de_control,
    modo_del_campo,
    muestras_seguras,
)
from .certeza import como_dict as certeza_como_dict
from .control import (
    ESPERA_ENTRE_CONSULTAS,
    Cancelled,
    NullRunControl,
    RunControl,
    aguardar,
    alguno_listo,
    completados,
    hilos,
    hilos_que_esperan_turno,
    mapear,
)
from .inventory_file import MIN_CHARS
from .lo_hallado_al_fuid import (
    el_anio_de_la_punta,
    el_anio_de_las_vecinas,
    el_nombre_de_la_vecina,
    llevar_lo_hallado,
    que_no_falte_nada,
)
from .ports import (
    Band,
    DocumentAssembler,
    HojasIguales,
    LectorDeAnuladas,
    LectorDeEsquinas,
    LectorDeMarcas,
    OcrEngine,
    OcrResult,
    PageSource,
    ResumenNoDisponible,
    Resumidor,
)
from .progress import NullProgressReporter, ProgressEvent, ProgressReporter, Stage

logger = logging.getLogger(__name__)

#: Cómo llama el archivo a lo que entra por aquí. Es lo que sale en la columna
#: de tipo de la pantalla de Archivo, junto a los demás documentos del sistema.
TIPO_DOCUMENTAL = "ACTA DE CONSEJO"
TIPO_DE_GRADO = "ACTA DE GRADO"
#: La fila de un libro que se entrega entero: el manuscrito leído sin la IA
#: (2026-11-27). Es el ``PDF_ENTERO`` de ``adapters/fuid_de_la_entrega``, que
#: la convierte con el asunto y los años del nombre del PDF.
PDF_ENTERO = "PDF ENTERO"
#: El aviso del libro manuscrito que se leyó sin la IA (2026-11-27).
SIN_IA_EL_MANUSCRITO = (
    "Libro manuscrito: con «Solo OCR» no se puede leer la letra a mano. Se entrega entero, con una fila con el "
    "asunto y los años de su nombre; para dividirlo por acta, procéselo con «OCR + IA»"
)
SIN_TEXTO_DE_LA_IA = (
    "Libro manuscrito: la IA no devolvió su texto y la letra a mano no se puede leer sin ella. Se entrega entero, "
    "con una fila con el asunto y los años de su nombre; vuelva a procesarlo con «OCR + IA»"
)

#: A qué resolución se pasa por OCR una página sin capa de texto. La misma que
#: usa `inventory_file`: el acta es mecanografiada y a 200 ppp se lee entera.
DPI_DE_LECTURA = 200
#: A cuánto lee la IA un libro escrito a mano: la letra pide más que la máquina.
DPI_DEL_MANUSCRITO = 300
def _renglon(source: PageSource, pagina: int, banda: Band, dpi: int, girar: bool) -> bytes:
    """La banda de la página, girada media vuelta si ``girar``: la hoja escaneada de cabeza.

    Gira la fuente al rasterizar (``render_girada``): aquí no se toca la
    imagen, porque el núcleo no depende de librerías de imagen. Una fuente que
    no sabe girar da la banda como está.
    """
    if girar and (render_girada := getattr(source, "render_girada", None)) is not None:
        return render_girada(pagina, banda, dpi)
    return source.render(pagina, banda, dpi)


#: Y el renglón del nombre, solo y más grande, para la tercera lectura.
DPI_DEL_RENGLON_DEL_NOMBRE = 500
#: Las dos mitades en que se relee, con más zoom, la hoja que la IA leyó en
#: bucle (``renglones_en_bucle``): la hoja 80 de UPD3859802 (2026-11-13).
MITADES_DE_LA_HOJA = (Band(0.0, 0.0, 1.0, 0.5), Band(0.0, 0.5, 1.0, 1.0))
DPI_DE_LA_MITAD = 400
#: La franja del medio del acta a mano de 1988-2012, donde va el nombre (2026-11-13).
DPI_DE_LA_FRANJA_DEL_NOMBRE = 400
#: A cuánto mira la IA la franja del graduado: la letra se lee y la imagen no
#: pasa de dos mil puntos de ancho (el revisor de nombres, 2026-11-17).
DPI_DE_LA_FRANJA_PARA_MIRAR = 200
#: Y a cuánto mira el renglón del nombre del formato, recortado por su rótulo
#: impreso: un renglón, así que cabe a más resolución (2026-12-01).
DPI_DEL_RENGLON_PARA_MIRAR = 300
#: Qué franja de la hoja mira el juez del nombre: la del graduado del acta a
#: máquina -- «al estudiante … portador», del 20 al 70 % --, y la del examen
#: manuscrito de 1924-1971, del 0 al 40 %: el nombre de arriba y «del alumno
#: …». Con la del 20 al 70 % el juez del examen no veía el nombre de arriba
#: (2026-11-28).
FRANJA_DEL_GRADUADO = Band(0.0, 0.2, 1.0, 0.7)
FRANJA_DEL_EXAMEN = Band(0.0, 0.0, 1.0, 0.4)
#: Los renglones del acta manuscrita donde va su fecha, leídos ampliados:
#: arriba, y si no, abajo con la hoja girada -- la escaneada de cabeza --.
RENGLONES_DE_LA_FECHA = ((Band(0.0, 0.05, 1.0, 0.25), False), (Band(0.0, 0.75, 1.0, 0.95), True))
#: Cómo empieza la observación de la fecha que no casa con el orden del libro
#: y la relectura no confirma: la busca la Revisión por campo (2026-11-28).
FECHA_FUERA_DEL_ORDEN = "la fecha no casa con el orden del libro"
#: Y la hoja entera del acta colectiva, donde la IA busca al graduado en su lista.
DPI_DE_LA_HOJA_PARA_MIRAR = 150
#: La hoja de la diligencia que la IA copia renglón por renglón: la letra a mano
#: del formulario necesita más que la hoja que se mira para buscar un nombre.
DPI_DE_LA_HOJA_DEL_PAPEL = 180
#: La segunda mirada: el cuerpo de la diligencia -- del número a la cédula --,
#: ampliado, donde la primera no dejó dos fuentes.
FRANJA_DEL_CUERPO_DE_LA_DILIGENCIA = Band(0.0, 0.18, 1.0, 0.75)
DPI_DEL_CUERPO_DEL_PAPEL = 300
#: El juez de la cifra mira sólo la parte del renglón donde va el número
#: escrito (desde este ancho hasta el borde), más ampliada, y algo más suelto
#: en las miradas siguientes a la primera (2026-12-11).
DPI_DEL_JUEZ_DE_LA_CIFRA = 400
#: Cuánto se estira a lo ancho el recorte de la cifra en las miradas que separan
#: las cifras manuscritas que se tocan (2026-12-11).
ENSANCHE_DE_LA_CIFRA = 1.6
#: A cuántos ppp se rasteriza el renglón de la cifra para partirlo en trazos.
DPI_DE_LOS_TRAZOS = 600
#: El recorte exacto de la cifra es pequeño: más ampliado.
DPI_DEL_DATO_EXACTO = 500
PARTE_DEL_NUMERO_EN_EL_RENGLON = 0.3
TEMPERATURA_DEL_JUEZ = 0.5
#: La tercera mirada: sólo el renglón del cargo -- con el del nombre encima y el
#: de «nombrado en» debajo, que el escáner corre la hoja --, donde el OCR
#: contradice el cargo de la IA (UPD3859677, 2026-12-11).
FRANJA_DEL_RENGLON_DEL_CARGO = Band(0.0, 0.27, 1.0, 0.45)
#: Las franjas de la lista de un acta colectiva, releídas con zoom para sus
#: cédulas (``_cedulas_de_las_colectivas_con_zoom``, 2026-11-13).
DPI_DE_LA_FRANJA_DE_LA_LISTA = 400
#: Cuánto se tienen que parecer los nombres de pila de dos lecturas para votarlos.
PARECIDO_DE_LOS_NOMBRES_DE_PILA = 0.75
#: Las palabras que deja en la capa cualquier acta impresa o a máquina.
_PALABRAS_DE_UN_ACTA_IMPRESA = (
    "UNIVERSIDAD", "CIUDAD", "CARTAGENA", "GRADO", "ACTA", "TITULO", "CEDULA", "PORTADOR", "ESTUDIANTE",
)
#: Un libro a máquina las trae en casi todas sus hojas; uno a mano, en sus
#: portadas impresas y nada más.
PARTE_IMPRESA_DE_UN_LIBRO_A_MAQUINA = 0.3
PAGINAS_PARA_JUZGAR_LA_LETRA = 5
#: A cuánto se rasteriza el recuadro de un dato: es pequeño, y las cifras a
#: máquina necesitan altura para que el OCR las distinga.
DPI_DE_RECUADRO = 400
#: Y la franja del graduado: la letra de máquina se lee bien a 300 ppp.
DPI_DE_LA_FRANJA = 300
#: Hasta dónde baja la franja si no se encuentra el renglón de la cédula.
FRANJA_POR_DEFECTO = 0.62


#: Cuántas imágenes se le pasan a Tesseract por arranque. Arrancarlo cuesta
#: 0,22 s, que es cargar el modelo del idioma; cuatro por arranque se lo
#: ahorran tres veces de cada cuatro sin dejar lectores sin trabajo.
IMAGENES_POR_LLAMADA = 4


#: Cuántas hojas releídas sin llenar un solo dato bastan para dejar la relectura
#: gratis de las demás, cuando la IA va a leer todas igual («OCR + IA»,
#: ``_verificar_con_la_ia``). UPD3859702 (exámenes de 1951-1954, 2026-12-04):
#: el número no está en el papel y la fecha va a mano; Tesseract releyó sus 401
#: hojas dos veces -- 51 minutos con la tinta realzada, otros diez sin ella --
#: para nada, y la IA las leyó después. Con «Solo OCR» no se deja: es la única
#: segunda lectura que tienen.
HOJAS_PARA_MEDIR_LA_RELECTURA = 24


def no_rinde(hechas: int, llenadas: int) -> bool:
    """Si la relectura ya mostró que no llena nada: ``HOJAS_PARA_MEDIR_LA_RELECTURA`` hojas sin un dato nuevo."""
    return hechas >= HOJAS_PARA_MEDIR_LA_RELECTURA and llenadas == 0


def _lotes(elementos: list, lectores: int, por_llamada: int) -> list[list]:
    """Los elementos en lotes de hasta ``por_llamada``, sin dejar lectores parados.

    Con pocas páginas el lote se achica: cinco páginas en lotes de cuatro
    serían dos lectores trabajando y seis mirando.
    """
    if not elementos:
        return []
    tamano = max(1, min(por_llamada, math.ceil(len(elementos) / max(1, lectores))))
    return [elementos[i : i + tamano] for i in range(0, len(elementos), tamano)]


def _leer_lote(motor, imagenes: list[bytes], *, varias: str = "read_varias", una: str = "read"):
    """Las imágenes leídas en un arranque si el motor sabe; si no, o si el lote falla, de una en una.

    Devuelve, por imagen, ``(lectura, None)`` o ``(None, error)``: de una en una
    se sabe cuál era la que no se dejaba leer, y las demás no pierden su texto.
    """
    lote = getattr(motor, varias, None)
    if lote is not None and len(imagenes) > 1:
        try:
            return [(leida, None) for leida in lote(imagenes)]
        except Exception:  # noqa: BLE001 - se reintenta imagen por imagen
            logger.warning("un lote de OCR falló; se lee imagen por imagen", exc_info=True)
    leer = getattr(motor, una)
    salida = []
    for imagen in imagenes:
        try:
            salida.append((leer(imagen), None))
        except Exception as error:  # noqa: BLE001 - cuenta para esa imagen sola
            salida.append((None, error))
    return salida


def _resultados_del_lote(futuro: Future, cuantos: int) -> list:
    """Lo que devolvió un lote, o el mismo fallo para cada una si el hilo reventó."""
    try:
        return futuro.result()
    except Exception as error:  # noqa: BLE001 - se anota en cada página del lote
        return [(None, error)] * cuantos


def _franja_del_graduado(trozos, ancho: float, alto: float) -> Band:
    """La parte de la hoja del encabezado al renglón de la cédula, en fracciones."""
    abajo = [t.y1 for t in trozos if "ciudadan" in t.texto.lower()]
    hasta = (max(abajo) + 12) / alto if abajo and alto else FRANJA_POR_DEFECTO
    return Band(0.0, 0.0, 1.0, min(1.0, hasta + 0.02))

def _partido_por_las_puntas(reparto: ActasDelPdf, paginas: Sequence[str]) -> ActasDelPdf:
    """Cada acta partida donde otra empieza: la hoja que cierra y la siguiente que abre un acta (2026-12-01).

    La red de abajo de las reglas de apertura: un acta que el bot pegó a la
    anterior porque su encabezado no se leyó -- «Octa 1st», el formulario
    revuelto, la letra de 1913 -- tiene igual sus puntas: la de delante cierra
    con «Para constancia firman» o las firmas, y ella abre con «Acta Nº» o «En
    la ciudad de Cartagena, a los…». Sólo abre un acta: la resolución, la carta
    o la lista que el libro trae cosidas no se parten aquí, y tampoco el acta
    de otro órgano, que es un anexo (``organo_dominante``). Ni la ceremonia ni
    el acta del libro colectivo, que tiene sus páginas contadas.
    """
    encabezados = encabezados_de_acta(paginas)
    dominante = organo_dominante(encabezados)
    de_otro_organo = {
        e.pagina for e in encabezados if e.organo is not None and dominante is not None and e.organo != dominante
    }
    tramos: list[TramoDeActa] = []
    partido = False
    for tramo in reparto.tramos:
        if tramo.ceremonia or tramo.paginas_del_pdf:
            tramos.append(tramo)
            continue
        partes = tramos_por_las_puntas(
            list(range(tramo.desde, tramo.hasta + 1)),
            lambda pagina: paginas[pagina - 1],
            abre_un_acta,
            no_abren=de_otro_organo,
        )
        if len(partes) <= 1:
            tramos.append(tramo)
            continue
        partido = True
        logger.info(
            "por sus puntas, el acta de las páginas %s-%s son %s actas", tramo.desde, tramo.hasta, len(partes)
        )
        tramos.extend(replace(tramo, desde=parte[0], hasta=parte[-1], hojas=None) for parte in partes)
    return replace(reparto, tramos=tuple(tramos)) if partido else reparto


def _tramo_de(base: TramoDeActa, hojas: Sequence[int]) -> TramoDeActa:
    """El tramo de ``base`` con las hojas ``hojas``, en ese orden: seguidas, o salteadas como el libro colectivo."""
    seguidas = list(hojas) == list(range(hojas[0], hojas[0] + len(hojas)))
    return replace(
        base,
        desde=hojas[0],
        hasta=hojas[-1],
        hojas=len(hojas),
        paginas_del_pdf=() if seguidas else tuple(hojas),
    )


@dataclass(frozen=True, slots=True)
class _HojasRazonadas:
    """Lo que sale de razonar hoja por hoja: el reparto, lo anotado de cada hoja y las que abren un acta."""

    reparto: ActasDelPdf
    anotado: list[dict]
    #: Las hojas que abren un acta con su «En la ciudad de Cartagena, a los…» o
    #: con su número de acta a mano: se leen como acta aunque las reglas de
    #: siempre no las reconozcan.
    abren: frozenset[int]


def _abre_por_si_sola(ficha: FichaDeLaHoja) -> bool:
    """Si la hoja trae lo que sólo trae la primera hoja de un acta: su número a mano, o su «En la ciudad de…, a los…».

    La apertura sola parte también un tramo de la ceremonia (el operador,
    2026-12-03: cada «En la ciudad de…, a los… días» es otra acta).
    """
    return ficha.marcas.numero_de_acta is not None or ficha.apertura


def _razonado_hoja_por_hoja(
    reparto: ActasDelPdf, paginas: Sequence[str], marcas: Mapping[int, MarcasDeLaEsquina] | None = None
) -> _HojasRazonadas:
    """Cada hoja con su ficha y cada corte razonado con todas sus pistas (``ficha_de_la_hoja``, 2026-12-03).

    El operador, con UPD3859700: «solo divides por seguir los patrones, pero no
    estás razonando al analizar las páginas… que vaya anotando cada
    característica, que analice cada página antes de procesarla». Las reglas del
    reparto miran una hoja y su vecina; aquí cada hoja se anota -- título,
    apertura y su fecha, «-2-», la lista numerada y dónde va, el cierre y su
    fecha -- y se razona con todas a la vez:

    * la hoja que **abre** otra acta con pruebas -- su apertura, o su título
      tras un cierre o con otra fecha -- parte el acta en que el reparto la
      dejó pegada (la hoja 88: su membrete tapaba el título a las reglas, que
      sólo miran cinco renglones);
    * la hoja que **prueba que sigue** al acta de delante -- su «Pág. Nº 2», su
      lista que sigue la de delante -- se une a ella aunque el reparto la
      hubiera separado (la 117, hoja 2 del acta colectiva Nº 0001 de la 116);
    * la hoja que **va con otra acta** -- su lista sigue la de otra que no ha
      cerrado -- sale del acta en que quedó y va con la suya: detrás de su
      primera hoja si se escaneó antes que ella (la 89, hoja 2 del acta de la
      90), o al final si hay otra acta cosida en medio (la 104, promoción de
      1971, detrás del acta especial de la 103).

    Sólo se aplica lo seguro, y sólo se lleva la última hoja de su tramo: la
    de en medio no se arranca. Las hojas que el reparto dejó como de la
    ceremonia sólo se parten por una hoja con su apertura -- «En la ciudad de…,
    a los… días» (el operador, 2026-12-03) -- o con su número de acta a mano en
    la esquina (``marcas``, si la IA las miró), y lo que esa hoja abre es un
    acta: deja de ser de la ceremonia y recibe su hoja 2. La ceremonia no
    recibe hojas de otra acta; el acta del libro colectivo, que tiene sus hojas
    contadas, no se toca. Lo razonado de cada hoja va al resultado para poder
    mirarlo.
    """
    marcas = marcas or {}
    fichas = [ficha_de_la_hoja(numero, texto, marcas.get(numero)) for numero, texto in enumerate(paginas, 1)]
    decisiones = razonar_las_hojas(fichas)
    anotado = [
        {"pagina": ficha.pagina, "rasgos": ficha.rasgos(), **decision.as_dict()}
        for ficha, decision in zip(fichas, decisiones, strict=True)
    ]
    por_hoja = {decision.pagina: decision for decision in decisiones}
    ficha_de = {ficha.pagina: ficha for ficha in fichas}
    abren = frozenset(
        d.pagina
        for d in decisiones
        if d.decision == ABRE and (ficha_de[d.pagina].apertura or ficha_de[d.pagina].marcas.numero_de_acta is not None)
    )
    #: El acta del razonamiento en que queda cada hoja.
    acta_de = {pagina: indice for indice, acta in enumerate(actas_razonadas(decisiones)) for pagina in acta}
    contadas = [tramo for tramo in reparto.tramos if tramo.paginas_del_pdf]

    def razonable(tramo: TramoDeActa) -> bool:
        return tramo not in contadas

    def parte_aqui(pagina: int, tramo: TramoDeActa) -> bool:
        decision = por_hoja.get(pagina)
        if decision is None or decision.decision != ABRE or not decision.segura:
            return False
        return not tramo.ceremonia or _abre_por_si_sola(ficha_de[pagina])

    # 1. La hoja que abre con pruebas parte su tramo.
    tramos: list[TramoDeActa] = []
    for tramo in reparto.tramos:
        if not razonable(tramo):
            tramos.append(tramo)
            continue
        partes: list[list[int]] = []
        for pagina in range(tramo.desde, tramo.hasta + 1):
            if not partes or parte_aqui(pagina, tramo):
                partes.append([pagina])
            else:
                partes[-1].append(pagina)
        if len(partes) > 1:
            logger.info(
                "razonando hoja por hoja, el acta de las páginas %s-%s son %s actas: abren %s",
                tramo.desde,
                tramo.hasta,
                len(partes),
                ", ".join(str(parte[0]) for parte in partes[1:]),
            )
        # Lo que abre una hoja con su apertura o su número es un acta, aunque
        # las reglas lo dejaran entre las hojas de la ceremonia: se lee como
        # acta y recibe su hoja 2 (UPD3859700 hojas 120-125, 2026-12-03).
        tramos.extend(
            tramo
            if len(partes) == 1
            else replace(_tramo_de(tramo, parte), ceremonia=tramo.ceremonia and indice == 0)
            for indice, parte in enumerate(partes)
        )

    # 2. La hoja que prueba que sigue al acta de delante se le une, con lo que
    # el reparto le había pegado detrás si nada de ello abre ni va con otra.
    unidos: list[TramoDeActa] = []
    for tramo in tramos:
        primera = tramo.en_el_pdf[0]
        decision = por_hoja.get(primera)
        delante = unidos[-1] if unidos else None
        if (
            delante is not None
            and razonable(tramo)
            and razonable(delante)
            and not delante.ceremonia
            and decision is not None
            and decision.decision == SIGUE
            and decision.prueba
            and delante.en_el_pdf[-1] == primera - 1
            and acta_de.get(primera) == acta_de.get(primera - 1)
            and all(por_hoja[p].decision == SIGUE for p in tramo.en_el_pdf if p in por_hoja)
        ):
            logger.info(
                "razonando hoja por hoja, la hoja %s sigue al acta de la hoja %s", primera, delante.en_el_pdf[0]
            )
            unidos[-1] = _tramo_de(delante, [*delante.en_el_pdf, *tramo.en_el_pdf])
            continue
        unidos.append(tramo)
    tramos = unidos

    # 3. La hoja que va con otra acta, a la suya.
    for decision in decisiones:
        if decision.decision != VA_CON_OTRA or not decision.segura or decision.con is None:
            continue
        de = next((t for t in tramos if razonable(t) and decision.pagina in t.en_el_pdf), None)
        a = next((t for t in tramos if razonable(t) and not t.ceremonia and decision.con in t.en_el_pdf), None)
        if de is None or a is None or de is a:
            continue
        hojas = list(de.en_el_pdf)
        suyas = list(a.en_el_pdf)
        # Sólo la última hoja de su tramo: la de en medio no se arranca, y la
        # primera de varias dejaría a las de detrás sin la que las abre.
        if decision.pagina != hojas[-1] or suyas[0] != decision.con:
            continue
        quedan = [hoja for hoja in hojas if hoja != decision.pagina]
        junto = [suyas[0], decision.pagina, *suyas[1:]] if decision.pagina < suyas[0] else [*suyas, decision.pagina]
        logger.info(
            "razonando hoja por hoja, la hoja %s va con el acta de la hoja %s", decision.pagina, decision.con
        )
        nuevos = []
        for tramo in tramos:
            if tramo is de:
                if quedan:
                    nuevos.append(_tramo_de(tramo, quedan))
            elif tramo is a:
                nuevos.append(_tramo_de(tramo, junto))
            else:
                nuevos.append(tramo)
        tramos = nuevos

    tramos.sort(key=lambda tramo: tramo.desde)
    nuevo = reparto if tramos == list(reparto.tramos) else replace(reparto, tramos=tuple(tramos))
    return _HojasRazonadas(nuevo, anotado, abren)


#: Hasta qué año los libros de grado son formularios impresos con los datos a
#: mano: el nombre, la fecha, el examen (Medicina 1946-1975, UPD3859684,
#: UPD3859700 y UPD3859702). Desde 1980 la máquina escribe los datos y la IA
#: lee la hoja entera, como se midió en Odontología el 2026-10-31.
ANIO_DEL_FORMULARIO_A_MAQUINA = 1980

#: Lo que se escribe en una celda cuyo dato no se pudo leer. Nunca en blanco:
#: una celda vacía no dice si no había dato o si alguien se olvidó de ponerlo.
NO_APLICA = "N/A"

#: Lo que se dice cuando el folio no se pudo leer porque no se pidió la IA.
SIN_IA_PARA_EL_FOLIO = "el folio está escrito a mano y sólo se lee con «OCR + IA»"

#: Cuántas lecturas de pago van a la vez en un libro: folios y resúmenes de
#: varias actas. Cuatro mantienen el ritmo sin que el proveedor pida esperar.
LECTURAS_A_LA_VEZ = 4

#: Cuántas esquinas van en un mosaico de folios de grado: una página
#: facturada por cada diez graduados.
FOLIOS_POR_MOSAICO = 10


@dataclass(frozen=True, slots=True)
class FilaDeActa:
    """Una fila del inventario de actas: lo que el operador pidió ver de cada acta."""

    archivo: str
    #: «ACTA ORDINARIA No. 022».
    acta: str
    #: Día-mes-año de la sesión: «17-12-2012».
    fecha: str
    folio_inicial: int | str
    folio_final: int | str
    #: Cuántos folios tiene: del primero al último leídos, o las hojas que
    #: llevan folio en la esquina si el número no se leyó.
    folios: int
    resumen: str
    #: Lo que no se pudo leer y por qué. Vacío cuando todo salió.
    observaciones: str = ""
    #: La carpeta de la que salió el PDF: la UPD, cuando una corrida recorre una
    #: caja con varias.
    carpeta: str = ""
    #: Qué páginas del PDF son esta acta. En un acta suelta, todas.
    pagina_inicial: int = 1
    pagina_final: int = 1
    #: El número del acta solo, para ordenar y buscar: «022».
    numero: str = ""
    #: Las piezas de la sesión con sus páginas: «Portada p. 42 · Citación p. 43
    #: · Registro de asistencia p. 44 · Acta pp. 46-48 · Resolución pp. 49-50».
    #: Es lo que deja ir de la fila al papel sin abrir el PDF entero.
    piezas: str = ""
    #: Qué se hizo con ella: «Dividido en 03_ACTA-….pdf», «Ya era un acta:
    #: inventariada sin dividir» o «Inventariado». Vacío en informes viejos.
    resultado: str = ""
    #: «ACTA DE CONSEJO» o «ACTA DE GRADO».
    tipo: str = TIPO_DOCUMENTAL
    #: De un acta de grado, el graduado: lo que lleva su fila del FUID.
    nombre: str = ""
    titulo: str = ""
    cedula: str = ""
    #: El orden del PDF en que va la fila. Un acta colectiva da una fila por
    #: graduado, todas en el PDF de su acta (UPD3859802, 2026-11-12); 0 en los
    #: informes de antes, donde la fila N es el PDF N.
    sesion: int = 0
    #: De un acta colectiva, su rótulo -- «ACTA DE GRADO 05408120 A 05408124» --,
    #: que con la fecha nombra su PDF.
    acta_colectiva: str = ""
    #: En las filas de un acta colectiva que no son la primera: el graduado en
    #: cuya fila van los folios del acta. En el FUID, sus folios van en 0.
    folios_en: str = ""
    #: De un acta colectiva con dos o más graduados, el segundo: el nombre de su
    #: PDF lleva los dos primeros (el operador, 2026-12-03: «cuando exista más
    #: de 3, coloca como límite siempre 2 estudiantes»).
    segundo_alumno: str = ""
    #: Las páginas de su PDF en su orden, cuando no son de ``pagina_inicial`` a
    #: ``pagina_final`` seguidas: el acta del libro colectivo que sigue en la
    #: hoja del folio siguiente, lejos en el escaneo -- «98, 2» --, o que lleva
    #: la hoja que comparte con la siguiente (UPD3859802, 2026-11-13).
    hojas_del_pdf: tuple[int, ...] = ()
    #: Las hojas de su PDF que van también en el de otra acta y se cuentan allí,
    #: en la que empieza en ella: la suma de los folios no las cuenta dos veces.
    hojas_contadas_en_otra: tuple[int, ...] = ()
    #: Cómo quedó el nombre del graduado y qué se leyó, del revisor de nombres
    #: común (2026-11-17): lo que enseña la Revisión de nombres. No va al FUID.
    revision_del_nombre: dict | None = None
    #: De la constancia de calificaciones que no es de ningún graduado del libro
    #: (tipo «CALIFICACIONES», 2026-11-27): lo que lee su FUID, como el de un
    #: libro de calificaciones -- el programa, el código, los años de sus notas
    #: y el PDF en que quedó --.
    especialidad: str = ""
    codigo: str = ""
    anio_inicial: int | None = None
    anio_final: int | None = None
    archivo_generado: str = ""
    #: Si la fila es el PDF entero (el libro manuscrito sin la IA): su archivo
    #: va sin páginas en el FUID.
    entero: bool = False
    #: El acta de consejo tachada a mano con «Anulada» encima, vista por la IA
    #: (``_con_las_anuladas``, 2026-12-03): su PDF lleva «- ANULADA» y la serie
    #: del libro no la cuenta.
    anulada: bool = False
    #: El órgano que el acta escribe en su encabezado, «CONSEJO DIRECTIVO» o
    #: «COMITE» (``organo_escrito``); vacío si no lo dice (2026-12-01).
    organo: str = ""
    #: Si el nombre del graduado se leyó a la perfección: entonces nombra su PDF
    #: y su asunto, «NOMBRE - TITULO». Si no -- el manuscrito que no se confirma,
    #: lo que no es el nombre de una persona --, los nombra lo que identifica el
    #: acta, «ACTA No. 38 - DOCTOR EN ODONTOLOGIA - 20-05-1953», y el nombre
    #: leído queda en su columna (el operador, 2026-11-28). En los informes de
    #: antes, el nombre manda.
    nombre_seguro: bool = True
    #: La lectura probabilística del acta manuscrita (2026-12-02): cada dato
    #: con su porcentaje, su estado, sus fuentes, sus alternativas y su cita
    #: (``application.certeza``). En sombra sólo se escribe; no va al FUID.
    certeza: dict | None = None
    #: La fila es la del acta entera aunque examine o gradúe a varios: una fila
    #: por PDF (el operador, 2026-12-07 con UPD3859682 y 2026-12-10 para todos
    #: los libros). Su asunto en el FUID es el nombre de su PDF.
    del_acta_entera: bool = False


@dataclass(slots=True)
class ActaOutcome:
    """Lo que se averiguó de un PDF, y la fila de cada una de sus actas."""

    document: str
    page_count: int
    filas: list[FilaDeActa]
    #: La primera acta, que en un PDF de un acta es la única.
    acta: ActaDeConsejo
    folios: FoliosDelActa
    reparto: ActasDelPdf
    resumen: str | None = None
    sin_resumen: str | None = None
    ocr_pages: int = 0
    unreadable: list[int] = field(default_factory=list)
    #: Cómo se reparte el PDF para dividirlo: un PDF por sesión, con sus piezas
    #: anotadas, y delante las páginas que no son de ninguna, si las hay.
    sesiones: list[SesionDeActa] = field(default_factory=list)
    #: «ACTA DE CONSEJO» o «ACTA DE GRADO»: lo que va en la columna de tipo.
    tipo_documental: str = TIPO_DOCUMENTAL
    #: El texto de cada página, ya leído para el inventario: con él el agente
    #: revisor mira las costuras del libro sin leer nada más. No va al informe.
    textos: dict[int, str] = field(default_factory=dict, repr=False)
    #: Si es un libro de actas colectivas (UPD3859802): sus PDF llevan a varios
    #: graduados, y el revisor no cuenta dos cédulas como dos personas.
    colectivo: bool = False
    #: Las hojas que van en dos PDF: la que comparten el cierre de un acta y el
    #: comienzo de la siguiente (lo decidió el operador el 2026-11-13). La
    #: comprobación, la auditoría de cierre y retomar no las cuentan como error.
    paginas_compartidas: list[int] = field(default_factory=list)
    #: Las hojas que van en su PDF lejos de su vecina del escaneo porque el
    #: libro sigue por su folio impreso: su salto no es un error de corte.
    cruces_por_el_folio: list[int] = field(default_factory=list)
    #: Lo que decidió el revisor de nombres de cada graduado (``NombreRevisado``),
    #: por su sesión: el trabajo lo lleva al informe.
    nombres_revisados: dict = field(default_factory=dict, repr=False)
    #: Lo que la pantalla tiene que avisar del libro entero: el manuscrito que
    #: necesita «OCR + IA» (2026-11-27).
    avisos: list[str] = field(default_factory=list)
    #: Los parámetros que anuncia cada hoja manuscrita con sus rótulos, con su
    #: probabilidad y su cita, por página (la lectura probabilística, 2026-12-02).
    parametros_de_las_hojas: dict[int, list[dict]] = field(default_factory=dict)
    #: Lo que el bot anotó de cada hoja antes de cortar -- sus rasgos -- y lo que
    #: decidió con ellos, con sus razones (``ficha_de_la_hoja``, 2026-12-03).
    razonamiento_de_las_hojas: list[dict] = field(default_factory=list)
    #: Lo que el agente de lo hallado llevó a las filas desde los parámetros de
    #: las hojas, y lo que dejó en duda (``lo_hallado_al_fuid``, 2026-12-10).
    lo_hallado_al_fuid: dict[str, object] = field(default_factory=dict)
    #: Lo que midió el agente del estándar sobre los nombres de los PDF: cuántos
    #: cumplen, por qué no los demás y lo que arregló (2026-12-07).
    estandar_de_nombres: dict[str, object] = field(default_factory=dict)
    #: Las hojas que no van en ningún PDF ni en ninguna fila, a propósito: la
    #: portada que no trae estudiante, fecha ni número (el operador,
    #: 2026-12-11). {"hojas", "motivo"}: la comprobación, la constancia y la
    #: auditoría de cierre no las cuentan como perdidas.
    hojas_omitidas: list[dict] = field(default_factory=list)

    @property
    def fila(self) -> FilaDeActa:
        """La primera fila; en un PDF de un acta, la única."""
        return self.filas[0]

    @property
    def incidents(self) -> list[str]:
        """Lo que hay que advertirle a quien revise, en su idioma."""
        avisos = [
            f"{fila.acta}: {fila.observaciones}" if self.reparto.es_libro else fila.observaciones
            for fila in self.filas
            if fila.observaciones
        ]
        return avisos

    def as_dict(self) -> dict[str, object]:
        fecha = self.acta.fecha.strftime("%d-%m-%Y") if self.acta.fecha else NO_APLICA
        libro = self.reparto.es_libro
        entero = bool(self.filas) and self.filas[0].tipo == PDF_ENTERO
        return {
            **({"notices": list(self.avisos)} if self.avisos else {}),
            "document": self.document,
            "page_count": self.page_count,
            "records": len(self.filas),
            # Lo que lee la pantalla de Archivo de un archivo inventariado
            # entero: el asunto, el tipo, la fecha y el número. De un libro, cuántas
            # actas trae y de cuál a cuál.
            "asunto": (
                f"LIBRO DE {len(self.filas)} ACTAS: {self.filas[0].acta} a {self.filas[-1].acta}"
                if libro
                else (Path(self.document).stem.upper() if entero else self.acta.asunto)
            ),
            "tipo_documental": self.tipo_documental,
            "fecha_inicial": fecha,
            "fecha_final": fecha,
            "consecutivo_inicial": self.acta.numero or NO_APLICA,
            "consecutivo_final": self.acta.numero or NO_APLICA,
            # Las páginas del PDF, que es lo que el libro mayor cuenta como
            # páginas. Los folios del archivo van aparte.
            "folios": self.page_count,
            "folio_inicial": self.folios.inicial,
            "folio_final": self.folios.final,
            "cantidad_folios": self.fila.folios,
            "paginas_foliadas": self.folios.foliadas,
            "actas": len(self.filas),
            "ocr_pages": self.ocr_pages,
            "unreadable_pages": list(self.unreadable),
            "incidents": self.incidents,
            "acta": {
                "numero": self.acta.numero,
                "sesion": self.acta.sesion,
                "fecha": self.acta.fecha.isoformat() if self.acta.fecha else None,
                "fecha_larga": self.acta.fecha_larga,
                "pagina": self.acta.pagina,
            },
            "resumen": self.resumen,
            "sin_resumen": self.sin_resumen,
            # Las filas, para que quien recorre una carpeta las junte en un solo
            # inventario sin volver a leer ninguna.
            "inventario_actas": [asdict(fila) for fila in self.filas],
            # Las piezas de cada sesión, con sus páginas: lo que se escribe al
            # dividir, y lo que la pantalla enseña aunque sólo se inventaríe.
            "sesiones": [sesion.as_dict() for sesion in self.sesiones],
            # Las hojas que van en dos PDF a propósito, y las que van lejos de su
            # vecina del escaneo por su folio: la constancia las guarda para la
            # auditoría de cierre y para retomar (2026-11-13).
            "paginas_compartidas": list(self.paginas_compartidas),
            "cruces_por_el_folio": list(self.cruces_por_el_folio),
            **(
                {"parametros_de_las_hojas": {str(k): v for k, v in sorted(self.parametros_de_las_hojas.items())}}
                if self.parametros_de_las_hojas
                else {}
            ),
            **({"razonamiento_de_las_hojas": self.razonamiento_de_las_hojas} if self.razonamiento_de_las_hojas else {}),
            **({"lo_hallado_al_fuid": self.lo_hallado_al_fuid} if self.lo_hallado_al_fuid else {}),
            **({"estandar_de_nombres": self.estandar_de_nombres} if self.estandar_de_nombres else {}),
            **({"hojas_omitidas": [dict(omitida) for omitida in self.hojas_omitidas]} if self.hojas_omitidas else {}),
        }


@dataclass(frozen=True, slots=True)
class SesionDeActa:
    """Una sesión del libro: el PDF en que se entrega y las piezas que lleva dentro."""

    #: El orden en el libro, que va delante del nombre del archivo.
    orden: int
    #: «ACTA EXTRAORDINARIA No. 017 - 16-08-2012».
    nombre: str
    piezas: tuple[PiezaDeActa, ...]
    #: Si el PDF lleva ``nombre`` tal cual, con sus espacios, y no en guiones: el
    #: del graduado se llama igual que su asunto en el FUID (2026-11-05).
    literal: bool = False
    #: Sus hojas que van también en el PDF de otra sesión: la que comparte el
    #: cierre de un acta colectiva con el comienzo de la siguiente (2026-11-13).
    compartidas: tuple[int, ...] = ()

    @property
    def desde(self) -> int:
        return self.piezas[0].desde

    @property
    def hasta(self) -> int:
        return self.piezas[-1].hasta

    @property
    def paginas(self) -> tuple[int, ...]:
        """Sus páginas en el orden en que van en su PDF: el de sus piezas, que en el libro colectivo es el del folio."""
        return tuple(pagina for pieza in self.piezas for pagina in pieza.paginas)

    def as_dict(self) -> dict[str, object]:
        datos: dict[str, object] = {
            "orden": self.orden,
            "nombre": self.nombre,
            "desde": self.desde,
            "hasta": self.hasta,
            "piezas": [
                {"tipo": pieza.tipo, "nombre": pieza.nombre, "desde": pieza.desde, "hasta": pieza.hasta}
                for pieza in self.piezas
            ],
        }
        if self.paginas != tuple(range(self.desde, self.hasta + 1)):
            # Las que no son de «desde» a «hasta» seguidas, en el orden del PDF.
            datos["paginas"] = list(self.paginas)
        if self.compartidas:
            datos["compartidas"] = list(self.compartidas)
        return datos


#: Lo que Windows no admite en el nombre de una carpeta.
_NO_VALE_EN_UNA_CARPETA = re.compile(r'[<>:"/\\|?*]+')


def nombre_de_la_frase_del_acta(textos: Sequence[str]) -> str | None:
    """El alumno que nombra la frase del acta -- «…del alumno N.», «…al Señor N.» -- en lo que se leyó de la hoja.

    Lo más repetido entre las lecturas, y si empatan, el más largo. Sólo un
    nombre de persona: nada del papel ni del formulario.
    """
    conocidas = nombres_conocidos()
    votos: Counter[str] = Counter()
    como: dict[str, str] = {}
    for texto in textos:
        if not texto:
            continue
        _arriba, del_texto = lecturas_del_nombre(texto, conocidas)
        zona = zona_del_nombre(texto, conocidas=conocidas)
        for candidato in (del_texto, " ".join(p for p in (zona or "").split() if len(p) >= 2) or None):
            if candidato and es_nombre_de_persona(candidato, conocidas):
                votos[clave(candidato)] += 1
                como.setdefault(clave(candidato), candidato)
                break
    if not votos:
        return None
    # Si empatan, el que tiene más palabras de nombre conocidas: «JUAN PEREZ
    # ROA» y no «ASNIE QA ISLAM CACA» (UPD3859700 pág. 2, 2026-12-02).
    mejor = max(votos, key=lambda c: (votos[c], sum(p in conocidas for p in c.split()), len(c)))
    return como[mejor]


def es_nombre_con_iniciales(nombre: str | None) -> bool:
    """Si es un nombre de persona contando sin sus iniciales sueltas: «JUAN B PEREZ ROA» lo es."""
    return es_nombre_de_persona(" ".join(p for p in (nombre or "").split() if len(p.strip(".")) >= 2))


def primer_alumno_del_pdf(fila: FilaDeActa) -> str | None:
    """El primer alumno de un documento de varios, tal como lo escribe el papel; ``None`` si no se leyó ninguno.

    Basta su apellido -- «por los alumnos Lara, Pino, Vega…» -- si es
    una palabra de nombre y no del papel: es lo que el acta escribe.
    """
    # Las filas que no son la primera dicen en ``folios_en`` quién es el primero:
    # todas dan el mismo PDF.
    return _alumno_que_nombra(_leido(fila.folios_en) or _leido(fila.nombre))


def _alumno_que_nombra(nombre: str | None) -> str | None:
    """El alumno tal como puede ir en el nombre de un PDF: una persona, no una palabra del papel; ``None`` si no."""
    from ..domain.acta_grado import es_nombre_de_persona, es_palabra_del_papel
    from ..domain.nombres import clave, parece_palabra_de_nombre

    if not nombre or nombre == SIN_NOMBRARLOS:
        return None
    palabras = [p for p in re.sub(r"[^A-ZÑ ]", " ", clave(nombre)).split() if p]
    propias = [p for p in palabras if len(p) >= 2]
    if not propias or any(es_palabra_del_papel(p) for p in propias) or not all(parece_palabra_de_nombre(p) for p in propias):
        return None
    # Una persona entera, con su nombre y su apellido, y una sola: ni el
    # apellido suelto -- «DE VILLAMAR», «QUINTERO» -- ni dos alumnos de la lista
    # pegados -- «TOMAS LARA RAFAEL PINO» -- (UPD3859683, el operador,
    # 2026-12-09: «necesito que seamos muy perfectos en los nombres»).
    if not es_nombre_de_persona(" ".join(propias)) or dos_personas_pegadas(propias):
        return None
    return " ".join(palabras)


def dos_personas_pegadas(palabras: Sequence[str]) -> bool:
    """Si las palabras son dos personas seguidas, las dos con el nombre de pila delante: «NOMBRE APELLIDO NOMBRE APELLIDO».

    «TOMAS LARA RAFAEL PINO» son dos alumnos de la lista leídos en un solo
    renglón. La lista que escribe los apellidos primero -- «LARA PINO TOMAS
    RAFAEL» -- es una sola persona: el nombre de pila tras sus apellidos no
    abre otra (2026-12-09). Sólo cuenta lo que el diccionario sabe sin duda:
    una palabra que es nombre de pila y apellido a la vez -- «MARTIN», «DAVID»
    -- no decide.
    """
    return _corte_entre_dos_personas(palabras) is not None


def _corte_entre_dos_personas(palabras: Sequence[str]) -> int | None:
    """Dónde empieza la segunda persona de ``dos_personas_pegadas``; ``None`` si son una."""
    de_pila, apellidos = _nombres_del_archivo()
    solo_de_pila = [p in de_pila and p not in apellidos for p in palabras]
    solo_apellido = [p in apellidos and p not in de_pila for p in palabras]
    if not palabras or not solo_de_pila[0]:
        return None
    return next(
        (
            otra
            for otra in range(2, len(palabras))
            if solo_de_pila[otra]
            and solo_apellido[otra - 1]
            and any(solo_apellido[despues] for despues in range(otra + 1, len(palabras)))
        ),
        None,
    )


#: Lo que dice el acta de varios alumnos aunque la capa no deje leer su lista:
#: «de los alumnos que finalizaron … señores:», «a los alumnos de esta Facultad, señores:».
_DE_VARIOS_EN_LA_CAPA = re.compile(r"\b(?:DE|A|POR)[\s\-]+L[OA]S\s+ALUMN[OA]S\b.{0,120}?\bSE\W?ORES\b|\bL[OA]S\s+ALUMN[OA]S\s*:")
#: El acta que habla de «los alumnos» y trae su lista numerada es de varios: «…la nota
#: final de grado de los alumnos que finalizaron su Internado… 1- N. N. 2- N. N.» (UPD3859700 pág. 90).
_LOS_ALUMNOS_EN_PLURAL = re.compile(r"\b(?:DE|A|POR)[\s\-]+LOS\s+(?:ALUMNOS|ESTUDIANTES|GRADUANDOS)\b")
#: Desde cuántos signos raros por cada mil letras está sucia la capa del escáner:
#: «d©», «®», «^», «■» (UPD3859700: 27 a 87 en las hojas que la IA lee bien).
RAROS_DE_UNA_CAPA_SUCIA = 20


def capa_sucia(texto: str) -> bool:
    """Si el texto de una hoja trae muchos signos que no son de un texto: la capa del escáner sucia."""
    if len(texto or "") < 200:
        return False
    raros = sum(1 for letra in texto if not (letra.isalnum() or letra.isspace() or letra in ".,;:-()/\"'°º#*|_"))
    return 1000 * raros / len(texto) >= RAROS_DE_UNA_CAPA_SUCIA


def _plano_del_texto(texto: str) -> str:
    return " ".join(unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper().split())


#: El tipo del acta de grado de varios estudiantes, el mismo en todas, sea
#: colectiva, especial o de una promoción. El operador, 2026-12-03 por la
#: tarde, con el «ACTA DE GRADO COLECTIVO Nº 0003» de UPD3859700 delante: «ya
#: no va ACTA DE GRADO VARIOS ESTUDIANTES, sino ACTA DE GRADO COLECTIVA» (así
#: en su ejemplo, «30_ACTA DE GRADO colectiva - …»), con
#: «consecutivo - acta de grado colectivo Nº, y el nombre del primer
#: estudiante… quiero parámetros reales». Y también la que no lo dice pero
#: gradúa a varios: «necesito que tengas la capacidad de decidir». La de uno
#: sigue «normal: 50_FRANCISCO DE RHENALS - DOCTOR EN MEDICINA Y CIRUGIA».
ACTA_DE_GRADO_DE_VARIOS = "ACTA DE GRADO COLECTIVA"


def tipo_del_documento_de_varios(fila: FilaDeActa) -> str:
    """El tipo oficial del documento de varios estudiantes: el examen que dice el acta, el del libro, o «ACTA DE GRADO VARIOS ESTUDIANTES».

    El operador, 2026-12-02: «si sabe que es un documento que contiene varios
    estudiantes, coloque el consecutivo - acta de grado - nombre del primer
    estudiante», y «que el bot sepa estandarizar cada tipo de documento… nombres
    profesionales y oficiales». El acta de calificación de un preparatorio es
    ese preparatorio -- «CUARTO PREPARATORIO» --; la que no dice cuál, en el
    libro de exámenes preparatorios, «EXAMEN PREPARATORIO» (``examen_del_libro``).
    El examen nunca es «ACTA DE GRADO».

    Y el acta de grado, siempre «ACTA DE GRADO VARIOS ESTUDIANTES»
    (``ACTA_DE_GRADO_DE_VARIOS``, 2026-12-03): un solo tipo para todas, en vez
    del que imprimía su título («ACTA DE GRADO ESPECIAL», «ACTA DE GRADO
    COLECTIVO»), que en este libro también llevan actas de un solo alumno.
    """
    from ..domain.acta_grado import (
        es_titulo_de_la_persona,
        examen_del_libro,
        tipo_y_materia_del_examen,
    )

    titulo = _leido(fila.titulo)
    # El examen con su nombre oficial y sin su materia: «EXAMEN SUPLETORIO DE
    # FISIOLOGIA HUMANA» rompía el bloque y salía «EXAMEN SUPLETORIO - NOMBRE»,
    # sin «VARIOS ESTUDIANTES» (UPD3859689 hoja 40, 2026-12-14).
    if (examen := tipo_y_materia_del_examen(titulo)) is not None:
        return examen[0]
    if titulo and re.search(r"PREPARATORI|\bEXAMEN\b|SUPLETORI|HABILITACION|REVALIDACION", titulo):
        return titulo
    libro = re.split(r"[\\/]", str(fila.archivo or ""))[-1]
    if es_acta_de_examen(fila.acta):
        if titulo and not es_titulo_de_la_persona(titulo):
            # Una materia -- «QUIMICA GENERAL» -- no es el tipo del examen: el del libro.
            return examen_del_libro(libro) or titulo
        return titulo or examen_del_libro(libro) or "EXAMEN DE GRADO"
    return examen_del_libro(libro) or ACTA_DE_GRADO_DE_VARIOS


def _nombre_del_acta_de_varios(fila: FilaDeActa, primero: str | None, *, anulada: bool = False) -> str:
    """«ACTA DE GRADO COLECTIVA No. 0003 - LARA PINO TOMAS - VEGA RUIZ ANA - DOCTOR EN MEDICINA Y CIRUGIA».

    El operador, 2026-12-03 por la tarde: «consecutivo - acta de grado
    colectiva Nº, y el nombre del primer estudiante», con «parámetros reales»,
    y después, con su ejemplo «30_ACTA DE GRADO colectiva - EFRAIM FRANCISCO
    SEBASTIAN PEREZ - DOCTOR EN MEDICINA Y CIRUGIA»: «cuando exista más de 3,
    coloca como límite siempre 2 estudiantes». El número que imprime el acta,
    los dos primeros estudiantes como los escribe el papel y el título. Sin
    ningún estudiante legible, lo que identifica el acta: su número y su
    fecha, o sus páginas (el identificador único, 2026-11-28): «ACTA DE GRADO
    COLECTIVA - 22-12-1966 - DOCTOR EN MEDICINA Y CIRUGIA».
    """
    numero = fila.acta_colectiva.replace(ANULADA, "").strip().removeprefix(ROTULO_DE_GRADO).strip()
    if numero == "SIN NUMERO":
        numero = ""
    elif numero and not re.match(r"NO\b", numero, re.IGNORECASE):
        # «05412321 A 05412348» a secas no dice qué es: «No. 05412321 A 05412348».
        numero = f"No. {numero}"
    tipo = f"{ACTA_DE_GRADO_DE_VARIOS} {numero}" if numero else ACTA_DE_GRADO_DE_VARIOS
    if primero:
        segundo = _alumno_que_nombra(_leido(fila.segundo_alumno))
        quien = [primero, *([segundo] if segundo and segundo != primero else [])]
    else:
        quien = [_leido(fila.fecha) or ""]
        if not re.search(r"\d", " ".join([tipo, *quien])):
            quien.append(f"PAGINAS {fila.pagina_inicial}-{fila.pagina_final}")
    partes = [tipo, *quien, _leido(fila.titulo) or "", ANULADA if anulada else ""]
    return _NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(parte for parte in partes if parte)).strip(" .")


def _la_correccion_deja_un_nombre(corregido: str, acta: ActaDeConsejo, conocidas: Collection[str]) -> bool:
    """Si el nombre que corrige la IA sigue siendo un nombre una vez limpio, o si lo leído tampoco lo era.

    La corrección no puede dejar al acta sin el nombre que ya tenía: la IA lee
    «VICTOR GUENERO R» donde el OCR y la frase del acta leen «VICTOR
    GUERRERO», y limpio queda «VICTOR» (UPD3859689 hoja 10, 2026-12-03).
    """
    corregido_limpio = nombre_limpio(corregido, acta.titulo, conocidas)
    if corregido_limpio and es_nombre_de_persona(corregido_limpio, conocidas):
        return True
    leido_limpio = nombre_limpio(acta.nombre, acta.titulo, conocidas)
    return not (leido_limpio and es_nombre_de_persona(leido_limpio, conocidas))


#: Lo que el bloque estándar pone detrás del tipo del documento de varios.
VARIOS_ESTUDIANTES = "VARIOS ESTUDIANTES"


def _nombre_del_examen_de_varios(fila: FilaDeActa, tipo: str, primero: str | None, *, anulada: bool = False) -> str:
    """«EXAMEN SUPLETORIO VARIOS ESTUDIANTES - TOMAS LARA»: el PDF del examen de varios estudiantes.

    El operador, 2026-12-03, eligió para el examen el mismo bloque que el acta
    de grado de varios: su tipo oficial -- «EXAMEN SUPLETORIO», «CUARTO
    PREPARATORIO» -- con «VARIOS ESTUDIANTES» y el primer estudiante. Nunca
    «ACTA DE GRADO»: no lo es. Sin ningún estudiante legible, lo que identifica
    el acta: su número o su folio y su fecha, o sus páginas.
    """
    if primero:
        quien = [primero]
    else:
        # «ACTA No. 2 - PRIMER PREPARATORIO», «ACTA FOLIO 12 - EXAMEN SUPLETORIO»:
        # del rótulo sólo su número o su folio, que el tipo ya va delante.
        cabeza = fila.acta_colectiva.replace(ANULADA, "").split(" - ")[0].strip()
        hallado = re.match(r"ACTA\s+(No\.\s*\S.*|FOLIO\s+\S+)$", cabeza)
        quien = [parte for parte in (hallado.group(1) if hallado else "", _leido(fila.fecha) or "") if parte]
        if not re.search(r"\d", " ".join(quien)):
            quien.append(f"PAGINAS {fila.pagina_inicial}-{fila.pagina_final}")
    partes = [f"{tipo} {VARIOS_ESTUDIANTES}", *quien, ANULADA if anulada else ""]
    return _NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(parte for parte in partes if parte)).strip(" .")


def nombre_de_la_sesion(fila: FilaDeActa) -> str:
    """«ACTA DE CONSEJO DE FACULTAD - EXTRAORDINARIA - 017 - 16-08-2012»: lo que dice su fila del FUID.

    Es lo que lleva el PDF de la sesión detrás de su número de orden, y es por
    lo que se busca. Nunca con sus páginas (el operador, 2026-12-11: «nada de
    PAGINAS en el nombre», ``sin_paginas``): lo que no distingue su papel lo
    dice el agente del estándar, y va a Revisión.
    """
    from ..domain.nombre_con_identificador import sin_paginas

    return sin_paginas(_nombre_de_la_sesion(fila))


def _nombre_de_la_sesion(fila: FilaDeActa) -> str:
    if fila.acta_colectiva:
        primero = primer_alumno_del_pdf(fila)
        anulada = fila.acta_colectiva.rstrip().endswith(ANULADA)
        tipo = tipo_del_documento_de_varios(fila)
        if tipo == ACTA_DE_GRADO_DE_VARIOS and (primero or not anulada):
            return _nombre_del_acta_de_varios(fila, primero, anulada=anulada)
        # El examen de varios estudiantes, con el mismo bloque: su tipo oficial,
        # «VARIOS ESTUDIANTES» y el PRIMER estudiante (el operador, 2026-12-03:
        # «EXAMEN SUPLETORIO VARIOS ESTUDIANTES - TOMAS LARA»).
        if tipo != ACTA_DE_GRADO_DE_VARIOS:
            return _nombre_del_examen_de_varios(fila, tipo, primero, anulada=anulada)
        # El acta de grado anulada que no gradúa a nadie: su rótulo y su fecha,
        # «ACTA DE GRADO No. 05 ANULADA - 12-12-2003» (2026-11-13).
        partes = [fila.acta_colectiva, *([fila.fecha] if fila.fecha != NO_APLICA else [])]
        if not re.search(r"\d", " ".join(str(parte) for parte in partes)):
            # Sin número ni fecha, «ACTA DE GRADO» a secas no la distingue: sus
            # páginas (el identificador único, 2026-11-28).
            partes.append(f"PAGINAS {fila.pagina_inicial}-{fila.pagina_final}")
        return _NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(partes)).strip(" .")
    if fila.tipo == TIPO_DE_GRADO:
        # El graduado y el examen, como cualquier persona: «MARTHA LUCIA
        # HERRERA VILLAMIZAR - ESPECIALISTA EN …», «NOMBRE - DOCTOR EN
        # ODONTOLOGIA», «NOMBRE - QUINTO PREPARATORIO». El mismo texto que su
        # asunto en el FUID: lo pidió el operador el 2026-11-05, «que el nombre
        # del PDF sea el mismo que vaya en el FUID», nombre y especialidad (el
        # estándar único, 2026-11-27). Sin un nombre leído a la perfección, lo
        # que identifica el acta -- su número, su título y su fecha, o su
        # cédula, o el libro y sus páginas --; nunca un nombre genérico
        # (2026-11-28, ``asunto_del_acta_de_grado``).
        return asunto_del_acta_de_grado(_datos_de_la_fila(fila))
    if fila.tipo == _tipo_de_calificaciones():
        # La constancia de calificaciones de un alumno que no es de ningún
        # graduado del libro: «NOMBRE - ODONTOLOGIA» (2026-11-27).
        return asunto_del_graduado(
            _leido(fila.nombre),
            _leido(fila.especialidad),
            acta=ROTULO_DE_CALIFICACIONES,
            paginas=(fila.pagina_inicial, fila.pagina_final),
        )
    if fila.tipo == ROTULO_DE_CEREMONIA:
        # Lo que no es un graduado: la lista, la carta, la constancia, su
        # título; la resolución, su número y lo que resuelve con su fecha; la
        # portada, «PORTADA - <libro>»; y lo que no dice qué es, el libro y sus
        # páginas. Nunca «CEREMONIA DE GRADO» sola (2026-11-28).
        return nombre_de_lo_que_no_es_un_graduado(_datos_de_la_fila(fila))
    if fila.tipo == TIPO_DOCUMENTAL:
        return nombre_del_acta_de_consejo(
            fila.acta,
            fila.numero,
            fila.fecha,
            (fila.pagina_inicial, fila.pagina_final),
            libro=fila.archivo,
            organo=fila.organo,
            anulada=fila.anulada,
        )
    partes = [fila.acta if fila.acta != NO_APLICA else "ACTA SIN NUMERO"]
    if fila.fecha != NO_APLICA:
        partes.append(fila.fecha)
    # Sin número, la fecha sola no la distingue: sus páginas (2026-11-28).
    return con_identificador(
        _NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(partes)).strip(" ."),
        paginas=(fila.pagina_inicial, fila.pagina_final),
    )


def nombre_del_acta_de_consejo(
    acta: object,
    numero: object,
    fecha: object,
    paginas: tuple[object, object],
    *,
    libro: object = None,
    organo: object = None,
    anulada: bool = False,
) -> str:
    """«ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012»: el PDF de un acta de consejo.

    Se llama con lo que dice su fila del FUID: el comienzo del asunto, el
    número de la columna D y la fecha de la F. Lo eligió el operador el
    2026-11-13: buscaba en la carpeta los PDF por lo que dice el FUID y
    «01_ACTA-ORDINARIA-NO-022-17-12-2012.pdf» no salía. Lo que no se leyó no
    entra: ni un «N/A» ni un número inventado.

    Sin número leído, «ACTA DE CONSEJO DE FACULTAD» -- o con su fecha sola,
    que no la distingue -- es un nombre simple: van sus páginas del libro,
    «ACTA DE CONSEJO DE FACULTAD - PAGINAS 5-9» (``con_identificador``, el
    operador, 2026-11-28). Es también el asunto de su fila del FUID cuando no
    lleva resumen (``fuid_actas_de_consejo``).

    El acta de otro órgano -- el que dice el nombre del ``libro`` --: «ACTA No.
    11 - CONSEJO DIRECTIVO - 24-02-1961», «ACTA No. 2 - COMITE DE EDUCACION
    MEDICA - fecha», «ACTA - CALIFICACION DE OPOSICION - fecha» (el operador,
    2026-11-30). Si el acta escribe otro en su encabezado -- «ACTA DEL CONSEJO
    DIRECTIVO» en el libro del Comité de Educación Médica --, el suyo
    (``organo_de_la_fila``, 2026-12-01).

    La anulada a mano lleva «ANULADA» al final, como la de grado: «ACTA No. 7
    - CONSEJO DIRECTIVO - 22-02-1961 - ANULADA» (2026-12-03).
    """
    del_numero = str(numero or "").strip()
    del_dia = str(fecha or "").strip()
    cola = [ANULADA] if anulada else []
    if organo := organo_de_la_fila(str(organo or "") or None, str(libro or "")):
        sesion = " - EXTRAORDINARIA" if "EXTRAORDINARI" in serie_del_acta(str(acta or "")) else ""
        partes = [
            f"ACTA No. {del_numero}" if del_numero and del_numero != NO_APLICA else "ACTA",
            f"{organo}{sesion}",
            *([del_dia] if del_dia and del_dia != NO_APLICA else []),
            *cola,
        ]
        return _con_lo_que_lo_distingue(_NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(partes)).strip(" ."), paginas)
    partes = [
        serie_del_acta(str(acta or "")),
        *([del_numero] if del_numero and del_numero != NO_APLICA else []),
        *([del_dia] if del_dia and del_dia != NO_APLICA else []),
        *cola,
    ]
    return _con_lo_que_lo_distingue(_NO_VALE_EN_UNA_CARPETA.sub("-", " - ".join(partes)).strip(" ."), paginas)


def _con_lo_que_lo_distingue(nombre: str, paginas: tuple[object, object]) -> str:
    """El nombre del acta tal cual si lo distingue su papel -- su número o el día de la sesión --; si no, con sus páginas.

    «ACTA DE CONSEJO DE FACULTAD - 18-09-1925» no lleva páginas de relleno: la
    fecha la dice el acta al constituirse y un libro lleva una sesión por día
    (UPD3859693, 2026-12-09). Sin número ni día, sus páginas; y si dos actas
    del libro dicen el mismo día, la repetida las lleva al escribirse
    (``_sin_repetir``).
    """
    from ..domain.estandar_de_nombres import lo_distingue_su_papel

    return nombre if lo_distingue_su_papel(nombre) else con_identificador(nombre, paginas=paginas)


def _leido(valor: object) -> str | None:
    texto = str(valor or "").strip()
    return texto if texto and texto != NO_APLICA else None


def _datos_de_la_fila(fila: FilaDeActa) -> dict[str, object]:
    """Lo que el nombre de su PDF lee de una fila de grado: lo mismo que lee el FUID de su informe."""
    return {
        "archivo": fila.archivo,
        "acta": fila.acta,
        "nombre": fila.nombre,
        "nombre_seguro": fila.nombre_seguro,
        "titulo": fila.titulo,
        "numero": fila.numero,
        "cedula": fila.cedula,
        "fecha": fila.fecha,
        "folio_inicial": fila.folio_inicial,
        "pagina_inicial": fila.pagina_inicial,
        "pagina_final": fila.pagina_final,
    }


def _tipo_de_calificaciones() -> str:
    """El tipo de fila de las calificaciones de un alumno, el mismo que el del libro de calificaciones."""
    from ..domain.calificaciones import CALIFICACIONES

    return CALIFICACIONES


def _con_nombre_literal(fila: FilaDeActa) -> bool:
    """Si el PDF de esta fila se llama con su nombre tal cual, con espacios y no en guiones.

    El graduado se llama igual que su asunto en el FUID, «01_MARTHA LUCIA
    HERRERA - ENFERMERA.pdf» (2026-11-05), y la ceremonia de su libro, con el
    mismo formato. El acta de consejo, como el comienzo de su fila del FUID,
    «01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf»
    (2026-11-13). El acta manuscrita de examen, también: desde el 2026-11-27
    su PDF es su asunto, «NOMBRE - DOCTOR EN ODONTOLOGIA», como el de todos.
    """
    if fila.tipo in (ROTULO_DE_CEREMONIA, TIPO_DOCUMENTAL, TIPO_DE_GRADO) or fila.acta_colectiva:
        return True
    return fila.tipo == _tipo_de_calificaciones()


#: Lo que va delante de la primera sesión de un libro de grado: portada,
#: cartas de remisión. Sale aparte. En uno de consejo son los anexos de la
#: primera sesión y van dentro de ella (``_con_las_previas``).
PAGINAS_PREVIAS = "PAGINAS PREVIAS"


@dataclass(slots=True)
class DivisionDeActas:
    """Lo que se escribió al dividir: rutas relativas a la carpeta del trabajo."""

    salidas: list[str] = field(default_factory=list)
    ilegibles: dict[int, str] = field(default_factory=dict)
    #: Cada PDF escrito, vuelto a abrir y casado hoja por hoja con el libro.
    comprobacion: dict[str, object] = field(default_factory=dict)


def reparto_de_las_actas(outcome: ActaOutcome, *, cada_hoja_una_vez: bool = False) -> GroupingResult:
    """El libro repartido en sesiones, como se va a escribir: un grupo por PDF.

    Con ``cada_hoja_una_vez``, la hoja compartida queda sólo en el acta que
    empieza en ella: es como la mira el revisor de cortes, que casa cada hoja
    con un documento (2026-11-13).
    """
    duenas: dict[int, int] = {}
    if cada_hoja_una_vez:
        for sesion in outcome.sesiones:
            if sesion.compartidas and sesion.paginas[0] in sesion.compartidas:
                duenas.setdefault(sesion.paginas[0], sesion.orden)
        for sesion in outcome.sesiones:
            for pagina in sesion.compartidas:
                duenas.setdefault(pagina, sesion.orden)
    grupos = []
    # Todos con el ancho del más alto: «005_» en un libro de 430 (2026-12-14).
    mas_alto = max((sesion.orden for sesion in outcome.sesiones), default=0)
    for sesion in outcome.sesiones:
        paginas = [p for p in sesion.paginas if duenas.get(p, sesion.orden) == sesion.orden]
        if not paginas:
            continue
        orden = orden_con_su_ancho(sesion.orden, mas_alto)
        grupos.append(
            PageGroup(
                code=ResolutionCode(value=orden, raw=orden),
                # En el orden del PDF: el del folio impreso en el libro colectivo.
                page_numbers=paginas,
                kind=sesion.nombre,
                nombre_literal=sesion.literal,
            )
        )
    return GroupingResult(groups=grupos)


def dividir_actas(
    outcome: ActaOutcome,
    *,
    assembler: DocumentAssembler,
    source: Path,
    destino: Path,
    raiz: Path,
    huellas: Callable[[Path], list] | None = None,
) -> DivisionDeActas:
    """Un PDF por sesión, con todo lo suyo dentro.

    Es el corte que pidió el operador: un libro sale en tantas sesiones como
    traiga, cada una con su portada, su citación, su asistencia, su acta y sus
    anexos, y nombrada por el acta y su fecha, ambas leídas del propio papel:
    ``03_ACTA-EXTRAORDINARIA-NO-017-16-08-2012.pdf``, con el orden del libro
    delante para que la carpeta se liste como venía. Las piezas no se parten:
    quedan anotadas con sus páginas en la fila del inventario.

    ``destino`` es la carpeta del PDF de origen dentro del trabajo, y ``raiz`` la
    del trabajo: las salidas se anotan relativas a ella, que es como las sirve
    la descarga. Ninguna hoja se queda fuera ni se repite: se comprobó al
    repartir, antes de llegar aquí. Con ``huellas``, cada PDF escrito se vuelve
    a abrir y se casa hoja por hoja con el libro, como en las demás rutas.
    """
    reparto = reparto_de_las_actas(outcome)
    escrito = assembler.write(source, reparto, destino)
    comprobacion: dict[str, object] = {}
    if huellas is not None:
        from .entrega import comprobar_en_el_disco

        comprobacion = comprobar_en_el_disco(source, reparto, escrito, destino, huellas)
    return DivisionDeActas(
        salidas=[ruta.relative_to(raiz).as_posix() for ruta in escrito.outputs],
        ilegibles=dict(escrito.unwritable_pages),
        comprobacion=comprobacion,
    )


YA_ERA_UN_ACTA = "Ya era un acta: inventariada sin dividir"
SE_ENTREGA_ENTERO = "Se entrega entero: el libro manuscrito necesita «OCR + IA» para dividirse por acta"
SOLO_INVENTARIADA = "Inventariada"
#: Lo que sigue a ``YA_ERA_UN_ACTA`` cuando el PDF se entrega con el nombre de
#: su fila y no con el del cliente: «…; se entrega como 01_ACTA DE….pdf».
SE_ENTREGA_COMO = "se entrega como"


def nombre_del_acta_suelta(outcome: ActaOutcome) -> str | None:
    """Con qué se nombra el PDF que ya era un acta, sin el orden: «ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012».

    Hasta el 2026-11-13 se entregaba con el nombre que le puso el cliente
    («1N°22-17 DE DICIEMBRE DE 2012.pdf») y su fila del FUID no se encontraba
    en la carpeta por nada de lo que dice. Ahora se llama como el PDF de un
    libro de una sola acta: con lo que dice su fila. ``None`` -- y el nombre
    del cliente -- si no es una sola sesión o si su nombre no va tal cual: el
    acta manuscrita de examen de la 3362 sigue como se entregó. Tampoco si su
    fila no dice nada que la distinga -- el acta de consejo sin número ni
    fecha leídos, el graduado sin nombre --: el del cliente dice más que
    «ACTA DE CONSEJO DE FACULTAD» (la revisión, 2026-11-13).
    """
    sesiones = [sesion for sesion in outcome.sesiones if sesion.orden]
    if len(sesiones) != 1 or not sesiones[0].literal or not outcome.filas:
        return None
    fila = outcome.filas[0]

    def leido(valor: str) -> bool:
        return bool(valor.strip()) and valor.strip() != NO_APLICA

    if fila.tipo == TIPO_DOCUMENTAL and not (leido(fila.numero) or leido(fila.fecha)):
        return None
    if fila.tipo == TIPO_DE_GRADO and not fila.acta_colectiva and not leido(fila.nombre):
        return None
    return sesiones[0].nombre


def resultado_de_cada_acta(
    filas: Sequence[FilaDeActa],
    salidas: Sequence[str] | None,
    *,
    pidio_dividir: bool,
    no_se_dividio: str | None = None,
    entregada_como: str | None = None,
) -> list[FilaDeActa]:
    """Las filas con lo que se hizo con cada acta escrito en su columna.

    De un libro dividido, el PDF en que quedó cada acta: el de su sesión
    (``fila.sesion``), que empieza por «NN_», el orden del libro; las filas de
    un acta colectiva, todas el mismo. En los informes de antes, sin sesión, la
    fila N es el PDF N. De un PDF que ya era un acta y se pidió dividir, que no
    hizo falta, y con qué nombre se entrega (``entregada_como``). Si dividir
    falló -- ``no_se_dividio`` --, por qué. Y si sólo se pidió inventariar, eso.
    """
    resultados: list[FilaDeActa] = []
    for puesto, fila in enumerate(filas, start=1):
        orden = fila.sesion or puesto
        if fila.entero:
            # El libro manuscrito sin la IA: no se partió, y no es un acta.
            resultados.append(replace(fila, resultado=SE_ENTREGA_ENTERO))
            continue
        if salidas:
            pdf = next(
                (ruta.rsplit("/", 1)[-1] for ruta in salidas if es_del_orden(ruta.rsplit("/", 1)[-1], orden)), None
            )
            texto = f"Dividido en {pdf}" if pdf else "Dividido: su PDF no se pudo escribir"
            if pdf and fila.tipo == _tipo_de_calificaciones():
                # Lo lee el FUID de las calificaciones, como el de su libro.
                fila = replace(fila, archivo_generado=pdf)
        elif no_se_dividio:
            texto = f"No se pudo dividir: {no_se_dividio}. Inventariada sin dividir"
        elif pidio_dividir:
            texto = f"{YA_ERA_UN_ACTA}; {SE_ENTREGA_COMO} {entregada_como}" if entregada_como else YA_ERA_UN_ACTA
        else:
            texto = SOLO_INVENTARIADA
        resultados.append(replace(fila, resultado=texto))
    return resultados


def es_portada_vacia(lectura: _Lectura) -> bool:
    """Si la hoja es una portada que no trae nada: ni estudiante, ni fecha, ni número.

    El operador, 2026-12-11, con «PORTADA - UPD3859689 EXAMENES SUPLETORIOS…» y
    «PORTADA - UPD3859677 LIBRO DE POSESION 1947-1951»: «no tienen nada, ni
    estudiante, ni fecha, ni resolución… son portadas: no irán ni en el
    inventario ni en el PDF». Es la hoja de la ceremonia que el libro nombraría
    «PORTADA - …» (``nombre_de_lo_que_no_es_un_graduado``):

    * la que se lee como portada -- la carátula «Libro de Actas de Grado», el
      rótulo del lomo «Supletorios 1927 al 1946», «ACTAS UNIVERSIDAD DE
      CARTAGENA» --, o el separador de una facultad, «PORTADA - FACULTAD DE …»;
    * la primera hoja del libro que no dice qué es («Libro de posesión
      1947-1951», a mano).

    Con una fecha, un nombre, una cédula o un número ya no está vacía: se queda.
    """
    acta = lectura.acta
    if not lectura.tramo.ceremonia or lectura.colectiva or acta.rotulo != ROTULO_DE_CEREMONIA:
        return False
    if acta.fecha or acta.nombre or acta.cedula or acta.numero:
        return False
    sesion = (acta.sesion or "").strip()
    if sesion == PORTADA_DEL_LIBRO or sesion.startswith(f"{PORTADA_DEL_LIBRO} - "):
        return True
    return not sesion and lectura.tramo.desde == 1


def _sin_las_portadas_vacias(lecturas: list[_Lectura]) -> tuple[list[_Lectura], list[dict]]:
    """Las lecturas sin las portadas vacías, y las hojas que se quitaron con su motivo.

    Un PDF que no trae más que su portada la conserva: no se entrega un PDF
    sin nada.
    """
    quedan = [lectura for lectura in lecturas if not es_portada_vacia(lectura)]
    if not quedan or len(quedan) == len(lecturas):
        return lecturas, []
    omitidas = [
        {
            "hojas": list(lectura.tramo.en_el_pdf),
            "motivo": (
                f"{(lectura.acta.sesion or PORTADA_DEL_LIBRO).strip()} (hoja "
                f"{', '.join(str(p) for p in lectura.tramo.en_el_pdf)}): una portada sin estudiante, "
                "fecha ni número; no va en el inventario ni en un PDF"
            ),
        }
        for lectura in lecturas
        if es_portada_vacia(lectura)
    ]
    for omitida in omitidas:
        logger.info("se omite %s", omitida["motivo"])
    return quedan, omitidas


def _comprobar_que_cubre(sesiones: Sequence[SesionDeActa], total: int, *, omitidas: Collection[int] = ()) -> None:
    """Cada página del PDF en exactamente una pieza, o se para antes de escribir.

    Salvo la hoja declarada compartida (``SesionDeActa.compartidas``): va en
    los dos PDF que la comparten, y en ninguno más (2026-11-13). Y la omitida a
    propósito -- la portada vacía, 2026-12-11 --, que no va en ninguno.
    """
    vistas = Counter(pagina for sesion in sesiones for pieza in sesion.piezas for pagina in pieza.paginas)
    omitidas = set(omitidas)
    if omitidas & set(vistas):
        raise ValueError(f"hojas omitidas que también van en un PDF: {sorted(omitidas & set(vistas))[:10]}")
    vistas.update(omitidas)
    declaradas = {pagina for sesion in sesiones for pagina in sesion.compartidas}
    de_mas = sorted(
        pagina
        for pagina, veces in vistas.items()
        if veces > 1 and (pagina not in declaradas or veces > sum(pagina in s.paginas for s in sesiones))
    )
    if sorted(vistas) != list(range(1, total + 1)) or de_mas:
        raise ValueError(
            "el reparto en piezas no cubre el PDF entero una sola vez: "
            f"{len(vistas)} páginas repartidas de {total}"
            + (f", repetidas sin declararlas compartidas: {de_mas[:10]}" if de_mas else "")
        )


@dataclass(slots=True)
class _PedidoDeFolios:
    """Los mosaicos de folios ya mandados a leer, y cómo volver de sus hojas a las actas."""

    orden: dict[int, int]
    hoja_de: dict[int, int]
    paginas: list[int]
    vuelo: list[Future]


@dataclass(slots=True)
class _Lectura:
    """Lo que se averiguó de un acta antes de volverse fila."""

    tramo: TramoDeActa
    acta: ActaDeConsejo
    foliadas: list[int]
    folios: FoliosDelActa = field(default_factory=FoliosDelActa)
    resumen: str | None = None
    sin_resumen: str | None = None
    deducido: str | None = None
    piezas: list[PiezaDeActa] = field(default_factory=list)
    #: Los números leídos en las esquinas, aunque no cuadraran: en un libro,
    #: la mitad buena de una lectura la confirma el acta vecina.
    numeros: list[int] = field(default_factory=list)
    #: La fecha que se leyó y se descartó por no cuadrar con las vecinas.
    fecha_descartada: str | None = None
    #: Y esa fecha tal cual, para intentar corregirle el año con las vecinas.
    fecha_leida: date | None = None
    #: «12-2006» cuando el acta sólo dice el mes y el año.
    fecha_parcial: str | None = None
    #: Lo que se completó razonando, dicho para observaciones.
    razonado: list[str] = field(default_factory=list)
    #: Cada lectura de la hoja del graduado -- la capa, la franja, la tinta
    #: realzada, la IA -- con su peso, para decidir el nombre y la cédula por
    #: consenso al final.
    textos: list[tuple[str, float]] = field(default_factory=list)
    #: Si el nombre quedó confirmado por más de una lectura o por el diccionario.
    nombre_confirmado: bool = True
    #: Las cifras que cada lector dijo del número de la diligencia: con ellas
    #: la serie del libro decide el que ningún segundo lector confirmó (2026-12-11).
    numeros_leidos: tuple[str, ...] = ()
    #: Si la cédula se leyó con esfuerzo, sin dos lectores que la confirmen
    #: (``_a_la_fuerza``): el libro la puede reparar con la de la misma persona.
    cedula_forzada: bool = False
    #: Lo que cada lector leyó de la cédula: el libro vota con ello la de la
    #: misma persona leída distinto en varias hojas (2026-12-11).
    cedulas_leidas: tuple[str, ...] = ()
    #: Si alguna palabra del nombre no la confirma nada: se dice en observaciones.
    nombre_dudoso: bool = False
    #: El nombre como se leyó antes de votar.
    nombre_leido: str | None = None
    #: Lo que se tomó del nombre del archivo, o en lo que discrepa del papel.
    nota_del_nombre: str | None = None
    #: Lo que dijo el revisor de nombres común, para la fila (``revision_del_nombre``).
    revision_del_nombre: dict | None = None
    #: Y de cada graduado de un acta colectiva, por su orden en la lista.
    revision_de_los_graduados: dict[int, dict] = field(default_factory=dict)
    #: La hoja leída por la IA, cuando se pidió: con ella se cruza cada campo.
    texto_de_la_ia: str | None = None
    #: Lo que el lector de texto de la IA entendió de esa hoja, validado.
    datos_de_la_ia: dict = field(default_factory=dict)
    #: Del libro de actas colectivas (UPD3859802): el tramo del libro con el
    #: texto de su acta, cortado donde empieza la siguiente.
    del_libro: ActaDelLibro | None = None
    #: Si el acta gradúa a varios: entonces da una fila por graduado, y no se
    #: le decide un nombre como a las demás.
    colectiva: bool = False
    #: Los graduados del acta colectiva, en el orden del acta.
    graduados: list[GraduadoDelActa] = field(default_factory=list)
    #: El último número del rango, «05408124» en «Nº 05408120 a 05408124».
    numero_hasta: str | None = None
    #: Por qué el acta está anulada (``acta_anulada``) o sin terminar
    #: (``acta_sin_terminar``): no gradúa a nadie.
    anulada: str | None = None
    #: Si no la anuló nadie: quedó sin terminar, y su rótulo no dice ANULADA.
    sin_terminar: bool = False
    #: El texto de sus hojas, de lo que no es un graduado (2026-11-27).
    paginas: list[str] = field(default_factory=list)
    #: Del nombre manuscrito, las palabras que el voto de tres lecturas dejó en
    #: empate: las que la Revisión tiene que mirar (2026-11-28; antes el empate
    #: quedaba en observaciones y el nombre no llegaba a la Revisión).
    palabras_sin_confirmar: tuple[str, ...] = ()
    #: Y las lecturas que votaron -- arriba, en el texto, ampliada --: las que
    #: ve el juez del nombre al mirar la franja, y la Revisión.
    lecturas_del_manuscrito: tuple[str, ...] = ()
    #: Si la fecha salió ya de los renglones ampliados (``_fechas_manuscritas``):
    #: releerla no diría nada nuevo.
    fecha_de_la_relectura: bool = False
    #: Si quien miró la hoja confirmó el nombre: ``True`` si la IA que mira la
    #: franja lo confirmó o lo corrigió, o si lo dio el operador; ``False`` si se
    #: le preguntó y no lo confirmó; ``None`` si nadie lo miró. Decide si el
    #: nombre del manuscrito nombra su PDF (``nombre_a_la_perfeccion``, 2026-11-28).
    nombre_mirado: bool | None = None
    #: El nombre que el acta de un solo alumno tenía que llevar y ninguna
    #: lectura traía, buscado a propósito (``_el_nombre_obligatorio``,
    #: 2026-12-01): nombra su PDF y su fila va a la Revisión de nombres.
    nombre_obligatorio: str | None = None
    #: Los nombres y apellidos del padrón de la Universidad, que también son
    #: evidencia de que lo leído es una persona (``nombre_con_evidencia``,
    #: 2026-12-14). No los del propio libro: ahí entra lo que el bot leyó.
    palabras_del_padron: frozenset[str] = frozenset()
    #: Si el nombre lo trajo la relectura de la hoja con la tinta realzada: una
    #: lectura de la misma imagen difícil, que no dice que sea una persona
    #: («CEL ZAC», 2026-12-14). Pide evidencia (``nombre_con_evidencia``).
    nombre_de_la_relectura: bool = False
    #: Los alumnos que nombra el acta de varios -- «por los alumnos A, B, C y
    #: D» -- (``_las_de_varios_alumnos``, 2026-12-01): no lleva el nombre de
    #: ninguno, ni se le busca uno.
    varios_alumnos: tuple[str, ...] = ()
    #: La certeza de sus datos (``_certeza_de_los_datos``, 2026-12-02).
    certeza: dict | None = None


@dataclass(frozen=True, slots=True)
class PerfilDeActas:
    """Lo que distingue a una clase de actas: cómo se reparten, cómo se leen y qué llevan.

    Todo lo demás -- leer el texto, los folios de la esquina y su cadena, la
    fila del inventario, la división en un PDF por acta, la entrega -- es lo
    mismo para un acta de consejo que para una de grado, y se escribe una vez.
    """

    tipo_documental: str
    repartir: Callable[[Sequence[str]], ActasDelPdf]
    leer: Callable[[Sequence[str]], ActaDeConsejo]
    #: Cómo se reparten en piezas las páginas de un acta; sin esto, el acta es
    #: una sola pieza.
    piezas: Callable[[Sequence[str], int], list[PiezaDeActa]] | None = None
    #: Si el inventario lleva el resumen del acta escrito por la IA.
    con_resumen: bool = True
    #: Si se lee el folio manuscrito de la esquina. El FUID de grados no lo
    #: pide -- sólo cuántos folios tiene cada acta --, y leerlo costaría una
    #: página de pago por graduado.
    lee_folio: bool = True
    #: Qué actas se vuelven a leer con otro motor porque les falta algo, y
    #: cómo se completan con lo que ese motor lea.
    le_falta_algo: Callable[[ActaDeConsejo], bool] | None = None
    completar: Callable[[ActaDeConsejo, str], ActaDeConsejo] | None = None
    #: Si el reparto mira qué hojas llevan folio manuscrito: en un libro de
    #: grados la hoja sin folio es el vuelto de la anterior.
    reparte_con_folios: bool = False
    #: Si el folio manuscrito de cada acta se lee hoja por hoja, muchas en una
    #: página facturada: el FUID de grados lleva el folio de cada graduado.
    folio_por_hoja: bool = False
    #: Si el nombre del archivo, cuando declara un acta con su fecha, decide
    #: qué actas de dentro son anexos suyos.
    respeta_el_nombre: bool = False
    #: Si cada hoja se lee también rehecha por su geometría -- el formulario
    #: relleno a máquina -- y se queda la lectura que más dice.
    lee_formulario: bool = False
    #: Si antes de cortar se anota la ficha de cada hoja -- título, apertura y
    #: su fecha, lista numerada, cierre -- y cada corte se razona con todo eso
    #: (``ficha_de_la_hoja``, 2026-12-03): la hoja que abre parte el acta, y la
    #: que sigue a otra acta vuelve con ella aunque el escáner la dejara lejos.
    razona_hoja_por_hoja: bool = False


#: Las actas de consejo: una por sesión, con su folio manuscrito y su resumen.
#: Su inventario es el FUID, con el resumen en el asunto (2026-11-09); el Excel
#: de actas que lo acompañaba se quitó el 2026-11-11.
CONSEJO = PerfilDeActas(
    tipo_documental=TIPO_DOCUMENTAL,
    repartir=actas_del_pdf,
    leer=leer_acta,
    piezas=piezas_de_la_sesion,
    con_resumen=True,
    respeta_el_nombre=True,
)

def _repartir_las_de_grado(paginas: Sequence[str], foliadas: Collection[int] | None = None) -> ActasDelPdf:
    """El reparto del libro de grados, con los nombres hispanos de la lista para saber de quién es cada carta."""
    return actas_de_grado_del_pdf(paginas, foliadas, conocidas=nombres_conocidos())


#: Las actas de grado: una por graduado, para el FUID de grados -- número del
#: acta, nombre y título, cédula, fecha --, sin resumen ni folio de pago. Lo
#: que la capa del escáner no trae se relee con Tesseract y, si se pidió, con
#: la IA.
GRADO = PerfilDeActas(
    tipo_documental=TIPO_DE_GRADO,
    repartir=_repartir_las_de_grado,
    leer=leer_acta_de_grado,
    piezas=None,
    con_resumen=False,
    lee_folio=False,
    le_falta_algo=le_falta_algo,
    completar=completar_acta,
    reparte_con_folios=True,
    folio_por_hoja=True,
    lee_formulario=True,
    razona_hoja_por_hoja=True,
)


class InventariarActa:
    """Lee un PDF de actas de punta a punta y devuelve la fila de cada una."""

    def __init__(
        self,
        ocr: OcrEngine | None = None,
        resumidor: Resumidor | None = None,
        lector_de_folios: LectorDeEsquinas | None = None,
        progress: ProgressReporter | None = None,
        control: RunControl | None = None,
        workers: int = 4,
        #: Por qué no hay resumidor, cuando quien monta el trabajo lo sabe: «se
        #: leyó con Solo OCR» no es lo mismo que «falta la llave».
        motivo_sin_resumidor: str | None = None,
        perfil: PerfilDeActas = CONSEJO,
        #: Quien relee con la IA la hoja de un acta a la que, después de
        #: Tesseract, todavía le falta algo. Sólo si el operador la pidió.
        relector_de_pago: OcrEngine | None = None,
        #: Quien lee las cifras escritas a máquina de un recuadro del
        #: formulario -- el número del acta, la cédula -- cuando la capa del
        #: escáner se las saltó.
        lector_de_cifras: OcrEngine | None = None,
        #: Quien relee la franja del graduado -- del encabezado a la cédula --
        #: con la confianza de cada palabra, para juntarla con la capa.
        lector_de_franja=None,
        #: Quienes releen la hoja entera con la tinta clara oscurecida, uno
        #: detrás de otro, para lo que a un acta todavía le falta antes de
        #: entregar el inventario: cada uno sólo con lo que dejó el anterior.
        lectores_de_tinta_clara: Sequence[OcrEngine] = (),
        #: Quien lee con la IA, del texto de la hoja, los datos del graduado
        #: (un ``Resumidor`` con las instrucciones del acta de grado).
        lector_de_datos: Resumidor | None = None,
        #: Cuánto se espera antes de volver a pedir los resúmenes que el
        #: proveedor no atendió por estar saturado.
        espera_para_reintentar: float | None = None,
        #: Quien lee con la IA, del texto de un acta colectiva, su número, su
        #: fecha y la lista de sus graduados (un ``Resumidor`` con
        #: ``INSTRUCCIONES_DEL_ACTA_COLECTIVA``). Sin él, la lista se lee por regla.
        lector_de_actas_colectivas: Resumidor | None = None,
        #: La IA que mira la franja del graduado con sus lecturas al lado (el
        #: revisor de nombres común, 2026-11-17). Sin ella, sólo el voto.
        juez_del_nombre=None,
        #: El padrón de la Universidad (``IndiceDelPadron``), para los candidatos.
        padron=None,
        #: El motor de la lectura probabilística (``MotorDeLectura``, 2026-12-02):
        #: arma el índice de cada hoja manuscrita con lo que leyó cada familia.
        motor_de_lectura=None,
        #: «apagada», «sombra» o «activa» (``Settings.certeza``).
        modo_certeza: str = "apagada",
        #: Quien mira con la IA el número de acta escrito a mano en la esquina
        #: de cada hoja, antes de cortar (2026-12-03). Sólo con «OCR + IA».
        lector_de_marcas: LectorDeMarcas | None = None,
        lector_de_anuladas: LectorDeAnuladas | None = None,
        #: Quien compara dos páginas de la fuente: el PDF que se llama como
        #: otro y es la misma hoja escaneada otra vez lleva «- COPIA» (2026-12-15).
        hojas_iguales: Callable[[PageSource], HojasIguales] | None = None,
        #: La IA con visión que copia cada renglón de la diligencia de posesión
        #: para comprobar cada parámetro contra el papel (2026-12-10). Sólo con
        #: «OCR + IA»; sin ella, lo leído queda sin comprobar.
        lector_del_papel: Resumidor | None = None,
        #: La IA que lee la cédula en la tira de sus trazos separados, como
        #: paleógrafo y sin la diligencia delante (2026-12-11).
        paleografo_de_cifras: Resumidor | None = None,
        #: El OCR de Mistral que lee la cédula en su recorte exacto (2026-12-11).
        ocr_de_cerca: OcrEngine | None = None,
    ) -> None:
        self._lector_del_papel = lector_del_papel
        self._paleografo_de_cifras = paleografo_de_cifras
        self._ocr_de_cerca = ocr_de_cerca
        self._lector_de_marcas = lector_de_marcas
        self._lector_de_anuladas = lector_de_anuladas
        self._hojas_iguales = hojas_iguales
        self._motor_de_lectura = motor_de_lectura
        self._modo_certeza = modo_certeza
        self._indices: dict = {}
        self._lecturas_por_familia: dict = {}
        self._parametros: dict = {}
        self._lo_hallado: dict = {}
        #: Lo razonado de cada hoja antes de cortar (``_razonado_hoja_por_hoja``).
        self._razonamiento: list[dict] = []
        self._juez_del_nombre = juez_del_nombre
        self._padron = padron
        self._nombres_revisados: dict = {}
        self._lector_de_actas_colectivas = lector_de_actas_colectivas
        self._orden_del_libro: list[int] | None = None
        self._espera_para_reintentar = (
            ESPERA_PARA_REINTENTAR if espera_para_reintentar is None else espera_para_reintentar
        )
        self._lector_de_cifras = lector_de_cifras
        self._lector_de_franja = lector_de_franja
        self._lectores_de_tinta_clara = tuple(lectores_de_tinta_clara)
        self._lector_de_datos = lector_de_datos
        self._perfil = perfil
        self._relector_de_pago = relector_de_pago
        self._ocr = ocr
        self._resumidor = resumidor
        self._lector_de_folios = lector_de_folios
        self._progress = progress or NullProgressReporter()
        self._control = control or NullRunControl()
        self._workers = max(1, workers)
        self._formulario_antiguo = False
        self._motivo_sin_resumidor = motivo_sin_resumidor

    def execute(
        self, source: PageSource, *, document_name: str, carpeta: str = ""
    ) -> ActaOutcome:
        total = source.page_count
        self._report(ProgressEvent(stage=Stage.OPENED, page_count=total))
        rango = rango_de_anios_del_nombre(document_name)
        #: El libro de formularios impresos con los datos a mano: la IA lee la
        #: franja del graduado y no la hoja entera (``_imagen_para_la_ia``).
        self._formulario_antiguo = rango is not None and rango[1] < ANIO_DEL_FORMULARIO_A_MAQUINA

        self._textos_de_la_ia: dict[int, str] = {}
        self._indices = {}
        self._lecturas_por_familia = {}
        self._parametros = {}
        self._lo_hallado = {}
        self._razonamiento = []
        if self._relector_de_pago is not None and self._es_manuscrito(source):
            # Un libro escrito a mano -- los exámenes de grado de 1924-1946 (20.
            # ACTAS DE GRADO 3362) --: ni la capa ni Tesseract leen la letra, y
            # pasarlo por Tesseract eran minutos para nada. Lo lee la IA
            # directamente, cada página, a más resolución (lo pidió el operador
            # el 2026-10-31: «para ese tipo de documentos, la IA directamente»).
            # Y el de las actas de consejo: el libro del Consejo Directivo de
            # Medicina 1945-1954 se leía con Tesseract, ninguna «Acta Nº 2» se
            # veía y salía entero como una sola acta (2026-11-30).
            self._textos_de_la_ia = self._leer_el_libro_con_la_ia(source, total, es_la_primera_lectura=True)
        if self._textos_de_la_ia:
            paginas = [self._textos_de_la_ia.get(numero) or self._capa(source, numero) for numero in range(1, total + 1)]
            con_ocr = len(self._textos_de_la_ia)
            ilegibles = [numero for numero, texto in enumerate(paginas, 1) if not texto.strip()]
        else:
            paginas, con_ocr, ilegibles = self._leer(source)
        if self._perfil.lee_formulario:
            paginas = self._por_formulario(source, paginas)
        foliadas = _paginas_foliadas(source)
        if self._perfil.reparte_con_folios:
            reparto = self._perfil.repartir(paginas, foliadas)
        else:
            reparto = self._perfil.repartir(paginas)
        if (
            self._perfil.reparte_con_folios
            and not self._textos_de_la_ia
            and not any(not tramo.ceremonia for tramo in reparto.tramos)
        ):
            # Un libro manuscrito -- los exámenes de grado de 1924-1946 (20.
            # ACTAS DE GRADO 3362) --: ni la capa ni Tesseract leen la letra a
            # mano y no se encontró ningún acta. Con la IA se lee cada página, y
            # se reparte con lo que dice.
            self._textos_de_la_ia = self._leer_el_libro_con_la_ia(source, total)
            if self._textos_de_la_ia:
                paginas = [self._textos_de_la_ia.get(numero) or texto for numero, texto in enumerate(paginas, 1)]
                reparto = self._perfil.repartir(paginas, foliadas)
        if self._perfil.reparte_con_folios and not self._textos_de_la_ia and _escrito_a_mano(paginas):
            # El libro manuscrito sin la IA (Odontología 1952-1959 y 1960-1965,
            # 2026-11-27): la capa es basura y Tesseract no lee la letra a mano.
            # Se partía en hojas «CEREMONIA DE GRADO» sin fila; se entrega entero,
            # con su fila y el aviso de que necesita «OCR + IA».
            return self._libro_entero(document_name, carpeta, paginas, con_ocr, ilegibles)
        # El libro de actas colectivas manuscrito (Odontología, UPD3859802,
        # 2026-11-12): cada acta gradúa a una promoción y empieza a mitad de la
        # hoja en que acaba la anterior. Se reconoce en lo que leyó la IA -- la
        # capa es basura --, y se reparte por acta y no por graduado.
        # Sus hojas van en el orden del folio impreso (2026-11-13): el escaneo de
        # UPD3859802 trae hojas fuera de su sitio, y el acta sigue en la del
        # folio siguiente aunque esté lejos en el PDF.
        del_libro: list[ActaDelLibro | None] = []
        self._orden_del_libro = None
        compartidas: list[int] = []
        abren_un_acta: frozenset[int] = frozenset()
        if self._perfil.reparte_con_folios and self._textos_de_la_ia:
            de_la_ia = [self._textos_de_la_ia.get(numero) or texto for numero, texto in enumerate(paginas, 1)]
            if es_libro_de_actas_colectivas(de_la_ia):
                paginas = self._con_todo_el_libro_leido(source, de_la_ia)
                self._orden_del_libro = orden_del_libro(paginas)
                partes = reparto_del_libro_colectivo(paginas, self._orden_del_libro)
                reparto = actas_del_libro_colectivo(partes, total)
                del_libro = [None if parte.ceremonia else parte for parte in partes]
                compartidas = paginas_compartidas(partes)
        declarada = acta_del_nombre(document_name) if self._perfil.respeta_el_nombre else None
        if declarada and reparto.es_libro:
            reparto = sin_anexos_anteriores(reparto, paginas, *declarada)
        del_nombre = numeros_del_nombre(document_name) if self._perfil.respeta_el_nombre else None
        if del_nombre and reparto.es_libro:
            reparto = sin_actas_ajenas_al_nombre(reparto, paginas, del_nombre)
        if not any(del_libro):
            # Las puntas de cada acta (2026-12-01): la hoja que cierra y la que
            # abre otra. El libro colectivo no: sus tramos van con su lista.
            reparto = _partido_por_las_puntas(reparto, paginas)
            if self._perfil.razona_hoja_por_hoja:
                # La ficha de cada hoja y cada corte razonado, con el número de
                # acta de la esquina si la IA lo miró (2026-12-03).
                razonado = _razonado_hoja_por_hoja(reparto, paginas, self._leer_las_marcas(source, paginas))
                reparto, self._razonamiento, abren_un_acta = razonado.reparto, razonado.anotado, razonado.abren
        if foliadas is None:
            # La fuente no sabe medir tinta: se dan por foliadas todas, que es
            # lo normal en estas actas -- cada hoja lleva su número -- y la
            # comprobación de los números sigue protegiendo de una lectura mala.
            foliadas = list(range(1, total + 1))

        lecturas = []
        for indice, tramo in enumerate(reparto.tramos):
            # Del libro colectivo, el tramo y su acta van a la par: dos actas que
            # empiezan en la misma hoja tienen el mismo «desde».
            parte = del_libro[indice] if del_libro and not tramo.ceremonia else None
            if parte is not None:
                lecturas.append(_lectura_del_libro_colectivo(tramo, parte, foliadas))
                continue
            # Sólo texto ya leído: repartir en piezas no cuesta una lectura más.
            piezas = (
                self._perfil.piezas(paginas[tramo.desde - 1 : tramo.hasta], tramo.desde)
                if self._perfil.piezas
                else _piezas_del_tramo(tramo)
            )
            # La portada que separa una sesión de la anterior no se folia. Una
            # mota en su esquina la hacía pasar por foliada: el acta se contaba
            # con una hoja de más y su folio inicial se buscaba en una hoja que
            # no lo tiene, así que no se leía nada.
            portadas = {
                pagina for pieza in piezas if pieza.tipo == PORTADA for pagina in pieza.paginas
            }
            lecturas.append(
                _Lectura(
                    tramo=tramo,
                    acta=self._perfil.leer([paginas[p - 1] for p in tramo.en_el_pdf]),
                    foliadas=[p for p in foliadas if p in tramo.en_el_pdf and p not in portadas],
                    piezas=piezas,
                    # Las hojas de lo que no es un graduado: su fila las lee (la
                    # constancia de calificaciones, sus años; 2026-11-27).
                    paginas=[paginas[p - 1] for p in tramo.en_el_pdf] if tramo.ceremonia else [],
                )
            )
            primera_hoja = tramo.en_el_pdf[0]
            if (
                not tramo.ceremonia
                and lecturas[-1].acta.rotulo == ROTULO_DE_CEREMONIA
                and (
                    primera_hoja in abren_un_acta
                    or es_el_formulario_del_examen_de_grado(paginas[primera_hoja - 1])
                )
            ):
                # La hoja que abre un acta con su «En la ciudad de Cartagena, a
                # los…» es un acta aunque las reglas de siempre no reconozcan su
                # título sucio -- «ACTA PE GRADO CORACTIVO» -- y la leyeran como
                # una hoja de la ceremonia (UPD3859700 hoja 88, 2026-12-03). Y el
                # formulario impreso del examen final de grado, aunque el OCR
                # rompa su apertura (UPD3859688 hojas 58, 96 y 116, 2026-12-10).
                lecturas[-1].acta = completar_acta(
                    ActaDeConsejo(rotulo=ROTULO_DE_GRADO, pagina=1), paginas[primera_hoja - 1]
                )
        for lectura in lecturas:
            if lectura.del_libro is not None:
                continue  # el acta del libro colectivo ya trae su texto, cortado
            if lectura.acta.rotulo == ROTULO_DE_GRADO and not lectura.tramo.ceremonia:
                # El acta que su vuelto anula: «El presente acta fue anulada por
                # no ajustarse a las normas legales» (1952-1959, 2026-11-28).
                lectura.anulada = anulada_por_su_nota([paginas[p - 1] for p in lectura.tramo.en_el_pdf])
                hoja = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
                if hoja in self._textos_de_la_ia:
                    # Ya la leyó la IA para repartir el libro: no se paga dos veces.
                    lectura.texto_de_la_ia = self._textos_de_la_ia[hoja]
                    lectura.textos.append((paginas[hoja - 1], PESO_DE_LA_IA))
                else:
                    lectura.textos.append((paginas[hoja - 1], PESO_DE_UNA_LECTURA))
        # Los folios de la IA se piden ya, con el reparto hecho, y se recogen
        # al final: mientras el proveedor contesta por la red, Tesseract relee
        # las franjas en la CPU. Uno detrás del otro eran dos esperas.
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            # El libro manuscrito ya trae el folio en el texto que leyó la IA
            # (``_folios_del_texto``): no se paga otra lectura de las esquinas.
            pedido = (
                self._pedir_folios(source, lecturas, foliadas, proveedor)
                if self._perfil.folio_por_hoja and not self._manuscrito
                else None
            )
            self._releer_lo_que_falta(source, lecturas)
            self._verificar_con_la_ia(source, lecturas)
            self._leer_las_actas_colectivas(lecturas)
            self._cedulas_de_las_colectivas_con_zoom(source, lecturas)
            if declarada and len(lecturas) == 1:
                _contrastar_con_el_nombre(lecturas[0], paginas, *declarada)
            if not self._manuscrito:  # la IA leyó la fecha; la regla es contra el OCR gratis
                _descartar_fechas_fuera_de_lugar(lecturas)
            self._razonar_lo_que_falta(source, paginas, lecturas)
            self._nombres_por_consenso(source, paginas, lecturas)
            self._nombres_manuscritos(source, lecturas)
            self._releer_los_nombres_dudosos(source, lecturas)
            self._releer_las_colectivas(source, lecturas)
            _las_de_varios_alumnos(lecturas, paginas)
            self._el_nombre_junto_a_alumno(lecturas)
            self._revisar_los_nombres(source, lecturas, paginas)
            self._el_nombre_obligatorio(source, lecturas)
            self._fechas_manuscritas(source, lecturas)
            _los_examenes(lecturas)
            # Después de que las vecinas corrijan el año: lo que aún no casa
            # con el orden del libro se relee ampliado (2026-11-28).
            self._fechas_fuera_del_orden(source, lecturas, document_name)
            # La lectura probabilística (2026-12-02): el porcentaje de cada dato.
            self._certeza_de_los_datos(lecturas, document_name)
            # Lo último antes de las filas: ningún dato vacío sin buscarlo en la
            # hoja entera, en cada una de sus lecturas (el operador, 2026-12-10).
            self._que_no_falte_nada(lecturas)
            # Y cada parámetro de la diligencia, contra el papel (el operador,
            # 2026-12-10): «el papel como fuente principal».
            self._comprobar_con_el_papel(source, lecturas)
            # Y la segunda puerta de las cédulas, el libro entero (2026-12-11).
            self._cedulas_del_libro(lecturas)
            # Y el número que ningún segundo lector confirmó, por la serie del
            # libro, si un lector lo leyó (2026-12-11).
            self._numeros_de_la_serie(lecturas)
            # Y la de las fechas: ninguna fuera de los años del libro (2026-12-11).
            self._fechas_dentro_del_libro(lecturas, document_name)
            # Y la última del nombre: ningún apellido que no existe y que, con
            # su «z» final, es uno conocido -- «FERNANDER» -- (2026-12-11).
            self._apellidos_reparados(lecturas)
            # Y el libro uniforme: una persona, una sola forma (el operador,
            # 2026-12-14), y cada fecha en el orden del libro.
            self._personas_del_libro(lecturas)
            self._fechas_del_orden_del_libro(lecturas)
            self._report(
                ProgressEvent(
                    stage=Stage.IDENTIFYING,
                    done=1,
                    total=1,
                    detail=(
                        f"libro de {len(lecturas)} actas"
                        if reparto.es_libro
                        else lecturas[0].acta.asunto
                    ),
                )
            )

            self._leer_folios_y_resumenes(source, paginas, lecturas)
            if pedido is not None:
                self._recoger_folios(pedido, lecturas)
            elif self._perfil.folio_por_hoja and self._manuscrito:
                self._folios_del_texto(lecturas, total)
        if reparto.es_libro:
            _encadenar_folios(lecturas)
        self._folios_hoja_por_hoja(source, lecturas)
        _completar_por_continuidad(lecturas)
        # La portada que no trae nada -- ni estudiante, ni fecha, ni número --
        # no va ni en el inventario ni en un PDF (el operador, 2026-12-11).
        # Antes de las filas y las sesiones: el resto se numera desde 01_.
        lecturas, hojas_omitidas = _sin_las_portadas_vacias(lecturas)

        self._report(
            ProgressEvent(
                stage=Stage.INVENTORYING,
                done=0,
                total=1,
                detail="anotando las actas en el inventario",
            )
        )
        # Cada lectura da su fila, con el orden de su PDF (``sesion``), que es
        # el de su lectura: una fila por PDF, también el acta de varios
        # (``_por_acta``; el operador, 2026-12-10).
        filas = [
            replace(
                # La hoja de la ceremonia y las calificaciones de un alumno
                # conservan su tipo: su fila del FUID es otra (2026-11-27).
                fila
                if fila.tipo in (ROTULO_DE_CEREMONIA, _tipo_de_calificaciones())
                else replace(fila, tipo=self._perfil.tipo_documental),
                sesion=orden,
            )
            for orden, lectura in enumerate(lecturas, start=1)
            for fila in (
                _por_acta(
                    _filas_de_la_colectiva(
                        lectura,
                        archivo=document_name,
                        carpeta=carpeta,
                        ilegibles=[p for p in ilegibles if p in lectura.tramo.en_el_pdf],
                    )
                )
                if lectura.colectiva
                else [
                    _con_la_certeza(
                        _fila(
                            lectura,
                            archivo=document_name,
                            carpeta=carpeta,
                            ilegibles=[p for p in ilegibles if p in lectura.tramo.en_el_pdf],
                            por_eleccion=self._motivo_sin_resumidor,
                        ),
                        lectura,
                    )
                ]
            )
        ]
        # Las hojas de cada PDF en su orden y las que se cuentan en otro: las
        # del libro colectivo que no van seguidas o que comparte con otra acta, y
        # las del acta que se llevó la hoja que la continuaba (2026-12-03).
        if self._orden_del_libro is not None or any(tramo.paginas_del_pdf for tramo in reparto.tramos):
            filas = _con_sus_hojas(filas, lecturas, compartidas)
        # El rector o el decano del pie que se pegó detrás del graduado: las
        # mismas tres palabras al final de tres nombres o más del libro
        # (Odontología, 2026-11-12: «CARLOS VILLALBA BUSTILLO»).
        # Y con una vez basta si son de quien el libro muestra firmando sobre su
        # cargo (UPD3859813, fila 1802; 2026-11-13).
        sin_el_pie = sin_firmantes([fila.nombre for fila in filas], firmantes_del_libro(paginas))
        filas = [
            replace(fila, nombre=nombre) if nombre != fila.nombre else fila
            for fila, nombre in zip(filas, sin_el_pie, strict=True)
        ]
        if self._perfil.tipo_documental == TIPO_DE_GRADO:
            # Lo que se sabe por el libro entero (Odontología 3194-3198, 2026-11-27).
            filas = _con_el_titulo_del_libro(
                filas,
                {
                    orden: "\n".join(paginas[p - 1] for p in lectura.tramo.en_el_pdf if 0 < p <= len(paginas))
                    for orden, lectura in enumerate(lecturas, start=1)
                },
            )
            filas = _listas_con_su_anio(filas)
        if reparto.es_libro and self._perfil.tipo_documental != TIPO_DE_GRADO:
            if self._lector_de_anuladas is not None:
                self._report(
                    ProgressEvent(stage=Stage.INVENTORYING, done=0, total=1, detail="mirando si hay actas anuladas a mano")
                )
                filas = _con_las_anuladas(source, filas, self._lector_de_anuladas, self._control)
            filas = _con_el_numero_de_la_serie(filas)
        if reparto.previas and filas[0].tipo != TIPO_DE_GRADO and filas[0].tipo != ROTULO_DE_CEREMONIA:
            filas[0] = _con_las_previas(filas[0], lecturas[0], reparto.previas)
        # Un PDF por lectura, nombrado por su primera fila: la del graduado, la
        # de la sesión o la del acta colectiva con todos sus graduados.
        primera_de: dict[int, FilaDeActa] = {}
        for fila in filas:
            primera_de.setdefault(fila.sesion, fila)
        sesiones = [
            SesionDeActa(
                orden,
                nombre_de_la_sesion(primera_de[orden]),
                tuple(lectura.piezas),
                literal=_con_nombre_literal(primera_de[orden]),
                compartidas=tuple(p for p in lectura.tramo.en_el_pdf if p in compartidas),
            )
            for orden, lectura in enumerate(lecturas, start=1)
        ]
        if reparto.previas and sesiones[0].desde != reparto.previas[0]:
            desde, hasta = reparto.previas
            # Con el mismo formato de nombre que las del libro que preceden, y
            # con sus páginas: «PAGINAS PREVIAS» sola es un nombre simple
            # (2026-11-28).
            sesiones.insert(
                0,
                SesionDeActa(
                    0,
                    con_identificador(PAGINAS_PREVIAS, paginas=(desde, hasta)),
                    (PiezaDeActa(SIN_SESION, desde, hasta),),
                    literal=sesiones[0].literal,
                ),
            )
        _comprobar_que_cubre(sesiones, total, omitidas=[p for omitida in hojas_omitidas for p in omitida["hojas"]])
        # El agente del estándar (2026-12-07): ningún PDF sale con un nombre que
        # no lo identifica, y lo que no cumple el estándar se dice.
        sesiones, filas, estandar = _con_el_estandar(
            sesiones,
            filas,
            document_name,
            textos={
                orden: "\n".join(paginas[p - 1] for p in lectura.tramo.en_el_pdf if 0 < p <= len(paginas))
                for orden, lectura in enumerate(lecturas, start=1)
            },
        )
        # El acta de grado con su forma nueva, al final: el agente del estándar
        # razona con la persona primero (el operador, 2026-12-14).
        sesiones = _con_el_formato_del_acta_de_grado(sesiones, filas)
        # Y la posesión, «POSESION NOMBRE CARGO …», igual a su asunto (2026-12-15).
        sesiones = _con_el_formato_de_la_posesion(sesiones, filas)
        # Y lo que se llama como otro PDF del libro y es la misma hoja escaneada
        # dos veces, «- COPIA», con el nombre ya en su forma de entrega (2026-12-15).
        if self._hojas_iguales is not None:
            sesiones = con_las_copias(sesiones, self._hojas_iguales(source))

        primera = lecturas[0]
        return ActaOutcome(
            document=document_name,
            page_count=total,
            filas=filas,
            acta=primera.acta,
            folios=primera.folios,
            reparto=reparto,
            resumen=primera.resumen,
            sin_resumen=primera.sin_resumen,
            ocr_pages=con_ocr,
            unreadable=ilegibles,
            sesiones=sesiones,
            tipo_documental=self._perfil.tipo_documental,
            textos=dict(enumerate(paginas, start=1)),
            colectivo=any(lectura.colectiva for lectura in lecturas),
            paginas_compartidas=compartidas,
            cruces_por_el_folio=_cruces_por_el_folio(lecturas),
            nombres_revisados=dict(self._nombres_revisados),
            parametros_de_las_hojas=dict(self._parametros),
            razonamiento_de_las_hojas=list(self._razonamiento),
            lo_hallado_al_fuid=dict(self._lo_hallado),
            estandar_de_nombres=estandar,
            hojas_omitidas=hojas_omitidas,
        )

    def _libro_entero(
        self, document_name: str, carpeta: str, paginas: list[str], con_ocr: int, ilegibles: list[int]
    ) -> ActaOutcome:
        """El libro manuscrito que no se pudo leer: una fila para el PDF entero y el aviso (2026-11-27).

        Lo que hace el inventario del cliente -- «ACTAS DE GRADO 1952 - 1959»,
        sus folios y sus años -- y lo que pide la regla del operador: sin IA un
        manuscrito no se lee, se entrega entero con su fila y se avisa. Antes
        salían cientos de hojas como «CEREMONIA DE GRADO», sin fila ni nombre.
        """
        total = len(paginas)
        aviso = SIN_IA_EL_MANUSCRITO if self._relector_de_pago is None else SIN_TEXTO_DE_LA_IA
        fila = FilaDeActa(
            archivo=document_name,
            acta=Path(document_name).stem.upper(),
            fecha=NO_APLICA,
            folio_inicial=NO_APLICA,
            folio_final=NO_APLICA,
            folios=total,
            resumen=NO_APLICA,
            observaciones=aviso,
            carpeta=carpeta,
            pagina_inicial=1,
            pagina_final=total,
            tipo=PDF_ENTERO,
            sesion=1,
            entero=True,
        )
        tramo = TramoDeActa(1, total, ceremonia=True, hojas=total)
        self._report(ProgressEvent(stage=Stage.IDENTIFYING, done=1, total=1, detail=aviso))
        return ActaOutcome(
            document=document_name,
            page_count=total,
            filas=[fila],
            acta=ActaDeConsejo(rotulo=ROTULO_DE_CEREMONIA),
            folios=FoliosDelActa(),
            reparto=ActasDelPdf(tramos=(tramo,)),
            ocr_pages=con_ocr,
            unreadable=list(ilegibles),
            sesiones=[SesionDeActa(1, Path(document_name).stem.upper(), (PiezaDeActa(ACTA, 1, total),))],
            tipo_documental=self._perfil.tipo_documental,
            textos=dict(enumerate(paginas, start=1)),
            avisos=[aviso],
        )

    # -- leer -----------------------------------------------------------------

    def _leer(self, source: PageSource) -> tuple[list[str], int, list[int]]:
        """El texto de cada página: de su capa si la tiene, del OCR si no.

        La página entera y todas las páginas: el resumen es del acta entera, y
        lo que se trató va de la primera hoja a la última. Primero la capa de
        todas, que cuesta milésimas, y así se sabe cuántas piden OCR. Ésas se
        rasterizan aquí, en este hilo -- MuPDF no admite más de uno --, y se
        leen en paralelo, que es lo que tarda.

        En flujo continuo: en cuanto un lector termina recibe lo siguiente.
        Iba por tandas, esperando a que acabara la tanda entera antes de
        preparar la próxima, y los lectores se quedaban quietos esperando a la
        página más lenta. Y por lotes de unas pocas páginas por arranque de
        Tesseract, que es lo que cuesta cargar el modelo del idioma.
        """
        total = source.page_count
        textos: list[str] = [""] * total
        con_ocr = 0
        leidas = 0

        sin_capa: list[int] = []
        for numero in range(1, total + 1):
            self._control.check()
            texto = self._capa(source, numero)
            textos[numero - 1] = texto
            if len(texto.strip()) < MIN_CHARS and self._ocr is not None:
                sin_capa.append(numero)
            else:
                leidas += 1
                self._pagina(leidas, total, numero, "text_layer" if texto.strip() else "none")

        por_llamada = IMAGENES_POR_LLAMADA if hasattr(self._ocr, "read_varias") else 1
        # Los lectores en vuelo, los de quien espera turno (OCR o IA), no los del
        # reparto con que el documento empezó: UPD3859677 empezó con otros
        # cuatro libros, le tocaron 2 hilos y siguió con 2 los quince minutos
        # que corrió solo (2026-12-11). El turno común ya pone el tope del equipo.
        with hilos(hilos_que_esperan_turno(self._workers)) as lectores:
            vuelo: dict[Future, list[int]] = {}

            def recoger(futuro: Future) -> None:
                nonlocal con_ocr, leidas
                del_lote = vuelo.pop(futuro)
                for pagina, (resultado, error) in zip(
                    del_lote, _resultados_del_lote(futuro, len(del_lote)), strict=True
                ):
                    con_ocr += 1
                    fallo = None
                    if error is not None:
                        logger.warning("no se pudo pasar por OCR la página %s: %s", pagina, error)
                        leido = ""
                        fallo = "falló el OCR de la página"
                    else:
                        leido = resultado.text
                    # Lo que diera la capa se conserva junto a lo del OCR: a
                    # veces una trae el número y el otro la fecha.
                    textos[pagina - 1] = f"{textos[pagina - 1]}\n{leido}".strip()
                    leidas += 1
                    self._pagina(leidas, total, pagina, "ocr_full_page", fallo=fallo)

            for lote in _lotes(sin_capa, hilos_que_esperan_turno(self._workers), por_llamada):
                self._control.check()
                imagenes: list[bytes] = []
                suyas: list[int] = []
                for numero in lote:
                    try:
                        imagenes.append(source.render(numero, None, DPI_DE_LECTURA))
                        suyas.append(numero)
                    except Exception:  # noqa: BLE001 - una página no tumba el acta
                        logger.warning("no se pudo rasterizar la página %s", numero, exc_info=True)
                        leidas += 1
                        self._pagina(leidas, total, numero, "none", fallo="no se pudo rasterizar")
                if imagenes:
                    vuelo[lectores.submit(_leer_lote, self._ocr, imagenes)] = suyas
                # Uno más en cola que lectores: nadie espera trabajo, y no hay
                # un libro entero rasterizado ocupando memoria.
                while len(vuelo) > hilos_que_esperan_turno(self._workers):
                    for futuro in alguno_listo(vuelo, self._control):
                        recoger(futuro)
            for futuro in completados(list(vuelo), self._control):
                recoger(futuro)

        ilegibles = [numero for numero, texto in enumerate(textos, start=1) if not texto.strip()]
        return textos, con_ocr, ilegibles

    def _por_formulario(self, source: PageSource, paginas: list[str]) -> list[str]:
        """Cada hoja leída también por zonas, quedándose con la lectura que más dice.

        En los libros de grados de 1980 a 2005 los datos se rellenaron a máquina
        por encima del renglón impreso, y la capa del escáner los saca fuera de
        sitio: «03» antes de «ACTA DE GRADO No.», el nombre partido a ambos
        lados de «al estudiante». Rehecha la página por la caja de cada trozo,
        cada dato queda junto a su rótulo.
        """
        trozos_de = getattr(source, "trozos_of", None)
        if trozos_de is None:
            return paginas
        leidas = list(paginas)
        for numero, capa in enumerate(paginas, start=1):
            self._control.check()
            try:
                formulario = texto_del_formulario(trozos_de(numero))
            except Exception:  # noqa: BLE001 - se queda la capa
                logger.debug("no se pudo rehacer la página %s", numero, exc_info=True)
                continue
            leidas[numero - 1] = mejor_lectura(capa, formulario)
        return leidas

    def _leer_las_marcas(self, source: PageSource, textos: Sequence[str]) -> dict[int, MarcasDeLaEsquina]:
        """El número de acta a mano en la esquina de cada hoja, mirado por la IA antes de cortar (2026-12-03).

        Primero las dos esquinas de una muestra repartida por el libro
        (``hojas_de_muestra``): si no numera sus actas (``numera_sus_actas``), el
        resto no se paga. Si numera, las de las demás hojas; y a la hoja sin
        número cuyo número decidiría algo (``pide_otra_mirada``), la franja de
        arriba entera: el número también va en el centro. La hoja que no se pudo
        mirar queda como sin mirar -- su silencio no dice nada --, y sin
        «OCR + IA» no se mira ninguna.
        """
        total = len(textos)
        if self._lector_de_marcas is None or total < 2:
            return {}
        muestra = hojas_de_muestra(total)
        marcas = self._marcas_de(source, muestra, total)
        if not numera_sus_actas(marcas.values()):
            logger.info("en %s hojas de muestra no hay número de acta a mano: no se miran las demás", len(muestra))
            return marcas
        marcas.update(self._marcas_de(source, [p for p in range(1, total + 1) if p not in marcas], total))
        otra = [p for p, marca in sorted(marcas.items()) if pide_otra_mirada(ficha_de_la_hoja(p, textos[p - 1], marca))]
        for pagina, marca in self._marcas_de(source, otra, total, entera=True).items():
            if marca.numero_de_acta is not None:
                marcas[pagina] = marca
        return marcas

    def _marcas_de(
        self, source: PageSource, paginas: Sequence[int], total: int, *, entera: bool = False
    ) -> dict[int, MarcasDeLaEsquina]:
        """Las marcas de esas hojas. Se recortan aquí -- MuPDF no admite más de un hilo -- y se miran a la vez."""
        lector = self._lector_de_marcas
        if lector is None or not paginas:
            return {}
        marcas: dict[int, MarcasDeLaEsquina] = {}
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo: list[tuple[int, Future]] = []
            for pagina in paginas:
                self._control.check()
                imagen = lector.armar(source, pagina, entera=entera)
                if imagen:
                    vuelo.append((pagina, proveedor.submit(lector.leer, imagen, pagina)))
            for hechas, (pagina, futuro) in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    marca = futuro.result()
                except Exception:  # noqa: BLE001 - la hoja se queda sin mirar
                    logger.warning("no se pudo mirar la esquina de la página %s", pagina, exc_info=True)
                    continue
                if marca.leida:
                    marcas[pagina] = marca
                self._report(
                    ProgressEvent(
                        stage=Stage.INVENTORYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"mirando el número de acta en la esquina de {len(vuelo)} de {total} hoja(s)",
                    )
                )
        return marcas

    def _pedir_folios(
        self, source: PageSource, lecturas: list[_Lectura], foliadas: list[int], proveedor
    ) -> _PedidoDeFolios | None:
        """Manda a leer el folio manuscrito de la hoja de cada graduado, sin esperarlo.

        Diez hojas por página facturada: las esquinas van en mosaicos con la
        página impresa al lado de cada una («P147»), así que una esquina
        ilegible no descuadra las demás. Los mosaicos se arman aquí -- MuPDF no
        admite más de un hilo -- y se leen en ``proveedor`` mientras el trabajo
        sigue; ``_recoger_folios`` los espera al final. Sin la IA no se pide
        nada y el folio queda en N/A: Tesseract no lee la letra a mano, y contar
        hojas no da el número -- en UPD3859820 la hoja 146 es el folio 139 y
        contando salía 136 --.
        """
        armar = getattr(self._lector_de_folios, "armar_mosaico_etiquetado", None)
        leer = getattr(self._lector_de_folios, "leer_mosaico_etiquetado", None)
        if armar is None or leer is None:
            return None
        orden = {pagina: puesto for puesto, pagina in enumerate(sorted(foliadas), start=1)}
        hoja_de: dict[int, int] = {}
        for indice, lectura in enumerate(lecturas):
            if lectura.tramo.ceremonia:
                continue
            hoja = next(
                (p for p in range(lectura.tramo.desde, lectura.tramo.hasta + 1) if p in orden),
                None,
            )
            if hoja is not None:
                hoja_de[indice] = hoja
        paginas = sorted(hoja_de.values())
        vuelo: list[Future] = []
        for inicio in range(0, len(paginas), FOLIOS_POR_MOSAICO):
            self._control.check()
            tanda = paginas[inicio : inicio + FOLIOS_POR_MOSAICO]
            imagen = armar(source, tanda)
            if imagen:
                vuelo.append(proveedor.submit(leer, imagen, tanda))
        return _PedidoDeFolios(orden=orden, hoja_de=hoja_de, paginas=paginas, vuelo=vuelo)

    def _recoger_folios(self, pedido: _PedidoDeFolios, lecturas: list[_Lectura]) -> None:
        """Lo que leyó la IA de las esquinas, pasado por la foliación seguida del libro.

        La foliación confirma cada lectura, corrige la que no cuadra y da el
        folio de la hoja que no se leyó.
        """
        orden, hoja_de, paginas = pedido.orden, pedido.hoja_de, pedido.paginas
        vuelo = pedido.vuelo
        leidos: dict[int, int] = {}
        for hechas, futuro in enumerate(vuelo, start=1):
            aguardar(futuro, self._control)
            try:
                leidos.update(futuro.result())
            except Exception:  # noqa: BLE001 - esas hojas se quedan sin folio
                logger.warning("no se pudo leer un mosaico de folios", exc_info=True)
            self._report(
                ProgressEvent(
                    stage=Stage.INVENTORYING,
                    done=hechas,
                    total=len(vuelo),
                    detail=f"leyendo el folio de {len(paginas)} hoja(s)",
                )
            )
        folios = folios_de_la_foliacion(leidos, orden)
        for indice, hoja in hoja_de.items():
            if hoja not in folios:
                continue
            folio, como, leido = folios[hoja]
            lectura = lecturas[indice]
            lectura.folios = FoliosDelActa(inicial=folio, final=folio, foliadas=len(lectura.foliadas))
            if como == CORREGIDO:
                lectura.deducido = (
                    f"en la esquina se leyó el folio {leido}, pero por la foliación seguida "
                    f"es el {folio}: revíselo en el papel"
                )
            elif como == DEDUCIDO:
                lectura.deducido = (
                    "el folio no se pudo leer y se dedujo de la foliación seguida de las hojas vecinas"
                )

    def _folios_del_texto(self, lecturas: list[_Lectura], total: int) -> None:
        """El folio de cada acta de un libro manuscrito, del número que la IA ya leyó en sus páginas.

        En los libros de exámenes de 1924-1946 la esquina trae dos números, el
        impreso del libro y la foliación del archivista («1» y «1/V»), y el
        lector de esquinas tomaba uno en unas hojas y el otro en otras: las diez
        primeras actas de UPD3860000 salían sin folio. La IA lee la página
        entera y trae arriba el impreso (``folio_del_texto``). Cada página lleva
        el suyo, así que el acta va del folio de su primera página al de la
        última, y la foliación seguida confirma, corrige o deduce cada uno.
        """
        leidos = {
            pagina: folio
            for pagina, texto in self._textos_de_la_ia.items()
            if (folio := folio_del_texto(texto)) is not None
        }
        # En el orden del libro: en el colectivo, el del folio impreso. Con el
        # del escaneo, el folio 42 de la hoja 1 de UPD3859802 se «corregía» a
        # 39 por la foliación seguida, y era el bueno (2026-11-13).
        orden = self._orden_del_libro or range(1, total + 1)
        folios = folios_de_la_foliacion(leidos, {pagina: puesto for puesto, pagina in enumerate(orden, start=1)})
        for lectura in lecturas:
            if lectura.tramo.ceremonia:
                continue
            hojas = lectura.tramo.en_el_pdf
            desde, hasta = hojas[0], hojas[-1]
            if desde not in folios:
                continue
            inicial, como, leido = folios[desde]
            final = folios[hasta][0] if hasta in folios else inicial + len(hojas) - 1
            lectura.folios = FoliosDelActa(inicial=inicial, final=max(inicial, final), foliadas=len(lectura.foliadas))
            if como == CORREGIDO:
                lectura.deducido = (
                    f"en la esquina se leyó el folio {leido}, pero por la foliación seguida "
                    f"es el {inicial}: revíselo en el papel"
                )
            elif como == DEDUCIDO:
                lectura.deducido = (
                    "el folio no se pudo leer y se dedujo de la foliación seguida de las hojas vecinas"
                )

    def _leer_franjas(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """La franja de cada graduado releída con Tesseract y juntada con la capa.

        La capa del escáner de los libros de 2003 a máquina sale con las letras
        cambiadas -- «MAHUEL MAKTUIEZ CEFFIÍEÍLO» por PEDRO MANUEL MARTINEZ
        CERMEÑO --, y Tesseract sobre la franja a 300 ppp lo lee bien en medio
        segundo y gratis. Pero también se equivoca a veces, y por eso no se
        reemplaza una lectura por la otra: se juntan palabra a palabra, por la
        confianza con que Tesseract leyó cada una.
        """
        leer = getattr(self._lector_de_franja, "read_con_confianza", None)
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if leer is None or trozos_de is None or medida_de is None:
            return
        pendientes = [
            lectura
            for lectura in lecturas
            if not lectura.tramo.ceremonia and lectura.acta.rotulo == ROTULO_DE_GRADO
        ]
        lector = self._lector_de_franja
        por_llamada = (
            IMAGENES_POR_LLAMADA if hasattr(lector, "read_con_confianza_varias") else 1
        )
        hechas = 0
        with hilos(hilos_que_esperan_turno(self._workers)) as lectores:
            vuelo: dict[Future, list[_Lectura]] = {}

            def recoger(futuro: Future) -> None:
                nonlocal hechas
                del_lote = vuelo.pop(futuro)
                for lectura, (leido, error) in zip(
                    del_lote, _resultados_del_lote(futuro, len(del_lote)), strict=True
                ):
                    hechas += 1
                    if error is not None:
                        # Se queda con la capa.
                        logger.debug("no se pudo leer una franja: %s", error)
                        continue
                    texto, confianza = leido
                    lectura.textos.append((texto, PESO_DE_UNA_LECTURA))
                    lectura.acta = con_la_franja(lectura.acta, texto, confianza)
                    if hechas % 10 == 0 or hechas == len(pendientes):
                        self._report(
                            ProgressEvent(
                                stage=Stage.VERIFYING,
                                done=hechas,
                                total=len(pendientes),
                                detail=f"releyendo el graduado de {len(pendientes)} acta(s)",
                            )
                        )

            for lote in _lotes(pendientes, hilos_que_esperan_turno(self._workers), por_llamada):
                self._control.check()
                imagenes: list[bytes] = []
                suyas: list[_Lectura] = []
                for lectura in lote:
                    pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
                    try:
                        banda = _franja_del_graduado(trozos_de(pagina), *medida_de(pagina))
                        imagenes.append(source.render(pagina, banda, DPI_DE_LA_FRANJA))
                        suyas.append(lectura)
                    except Exception:  # noqa: BLE001 - se queda con la capa
                        logger.debug(
                            "no se pudo recortar la franja de la página %s", pagina, exc_info=True
                        )
                        hechas += 1
                if imagenes:
                    futuro = lectores.submit(
                        _leer_lote,
                        lector,
                        imagenes,
                        varias="read_con_confianza_varias",
                        una="read_con_confianza",
                    )
                    vuelo[futuro] = suyas
                while len(vuelo) > hilos_que_esperan_turno(self._workers):
                    for listo in alguno_listo(vuelo, self._control):
                        recoger(listo)
            for listo in completados(list(vuelo), self._control):
                recoger(listo)

    # -- razonar lo que falta --------------------------------------------------

    def _razonar_lo_que_falta(
        self, source: PageSource, paginas: list[str], lecturas: list[_Lectura]
    ) -> None:
        """Lo último antes de escribir el inventario: buscar lo que falta y, si no está, razonarlo.

        Ninguna celda se entrega vacía sin haberlo intentado todo. Primero se
        vuelve al papel -- la hoja entera con la tinta clara oscurecida --; lo
        que siga faltando se razona con las actas vecinas: el año mal leído que
        las vecinas corrigen, la fecha y el número de la misma ceremonia, el día
        que el encabezado no trae y el cuerpo sí. Cada cosa razonada se dice en
        observaciones; lo que el papel de verdad no trae, también.
        """
        if self._perfil.completar is None:
            # El de grado ya releyó con tinta clara, antes de la IA.
            self._releer_con_tinta_clara(source, lecturas)
        # Lo releído puede traer una fecha que tampoco cuadra.
        if not self._manuscrito:  # la IA leyó la fecha; la regla es contra el OCR gratis
            _descartar_fechas_fuera_de_lugar(lecturas)
        _corregir_anios(lecturas)
        _por_la_ceremonia(lecturas)
        _por_la_resolucion_de_la_ceremonia(lecturas, paginas)
        _fechas_del_cuerpo(paginas, lecturas)
        # Lo que el buscador de parámetros ya halló en las hojas y otra lectura
        # confirma llega a la fila: no se queda en el informe (2026-12-10).
        hallado = llevar_lo_hallado(lecturas, self._parametros)
        hallado = el_nombre_de_la_vecina(lecturas, hallado)
        hallado = el_anio_de_las_vecinas(lecturas, hallado)
        hallado = el_anio_de_la_punta(lecturas, hallado)
        if hallado.llevados or hallado.en_duda:
            self._lo_hallado = hallado.como_dict()

    def _que_no_falte_nada(self, lecturas: list[_Lectura]) -> None:
        """Cada dato vacío, buscado en la hoja entera; lo hallado se suma a ``lo_hallado_al_fuid``."""
        hallado = que_no_falte_nada(lecturas)
        if not (hallado.llevados or hallado.en_duda):
            return
        previo = self._lo_hallado or {"llevados": 0, "en_duda": 0, "detalle": []}
        nuevo = hallado.como_dict()
        self._lo_hallado = {
            "llevados": int(previo["llevados"]) + nuevo["llevados"],
            "en_duda": int(previo["en_duda"]) + nuevo["en_duda"],
            "detalle": [*previo["detalle"], *nuevo["detalle"]],
        }

    def _comprobar_con_el_papel(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """Cada parámetro de cada diligencia de posesión, comparado con lo que la IA copia de la hoja.

        La IA mira la hoja a ciegas -- sin lo extraído -- y copia cada renglón;
        ``comprobar_la_diligencia`` decide campo por campo. En paralelo, con el
        turno común de la IA y «Detener».
        """
        if self._lector_del_papel is None:
            return
        por_mirar = [lectura for lectura in lecturas if es_diligencia(lectura.acta.titulo)]
        if not por_mirar:
            return
        self._report(
            ProgressEvent(stage=Stage.VERIFYING, detail=f"comprobando con el papel {len(por_mirar)} diligencia(s)")
        )

        def mirar(
            lectura: _Lectura,
            franja: Band | None = None,
            dpi: int = DPI_DE_LA_HOJA_DEL_PAPEL,
            pedido: str = PEDIDO_DE_LA_DILIGENCIA,
            esquema: dict | None = None,
        ) -> LoVistoEnElPapel | None:
            self._control.check()
            pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
            try:
                imagen = source.render(pagina, franja, dpi, formato="jpeg")
            except TypeError:
                imagen = source.render(pagina, franja, dpi)
            except Cancelled:
                raise
            except Exception:  # noqa: BLE001 - sin imagen, queda sin comprobar y se dice
                logger.debug("no se pudo renderizar la hoja %s para comprobarla", pagina, exc_info=True)
                return None
            try:
                # El renglón de una etiqueta se pide con su esquema: la
                # respuesta llega siempre como {"cedula", "numero"} (2026-12-11).
                preguntar = getattr(self._lector_del_papel, "preguntar", None) if esquema else None
                if preguntar is not None:
                    return leer_lo_visto(
                        preguntar(pedido, imagenes=(imagen,), esquema=esquema, validar=responde_al_esquema(esquema))
                    )
                return leer_lo_visto(self._lector_del_papel.resumir(pedido, imagen=imagen))
            except Cancelled:
                raise
            except ResumenNoDisponible:
                return None
            except Exception:  # noqa: BLE001 - una consulta que falla no tumba el libro
                logger.warning("no se pudo comprobar con el papel la hoja %s", pagina, exc_info=True)
                return None

        def leido_de(lectura: _Lectura) -> DatosDeLaDiligencia:
            acta = lectura.acta
            return DatosDeLaDiligencia(acta.titulo, acta.nombre, acta.numero, acta.fecha, acta.cedula)

        def textos_de(lectura: _Lectura) -> list[str]:
            return [texto for texto, _peso in lectura.textos] + list(lectura.lecturas_del_manuscrito)

        with hilos(hilos_que_esperan_turno(self._workers)) as pool:
            vistos = mapear(pool, mirar, por_mirar, self._control)
            # Lo que el papel, mirado una vez, no deja con dos fuentes se mira
            # otra vez: el cuerpo de la hoja ampliado. Una sola mirada de la IA
            # leía «PARDA» por «PARDO» (UPD3859677, 2026-12-10).
            otra_vez = [
                indice
                for indice, (lectura, visto) in enumerate(zip(por_mirar, vistos, strict=True))
                if visto is not None
                and hace_falta_otra_mirada(comprobar_la_diligencia(leido_de(lectura), visto, textos_de(lectura)))
            ]
            segundas = dict(
                zip(
                    otra_vez,
                    mapear(
                        pool,
                        lambda indice: mirar(por_mirar[indice], FRANJA_DEL_CUERPO_DE_LA_DILIGENCIA, DPI_DEL_CUERPO_DEL_PAPEL),
                        otra_vez,
                        self._control,
                    ),
                    strict=True,
                )
            )
            hechos = {
                indice: comprobar_la_diligencia(leido_de(lectura), visto, textos_de(lectura), segundas.get(indice))
                for indice, (lectura, visto) in enumerate(zip(por_mirar, vistos, strict=True))
                if visto is not None
            }
            # Y donde el OCR contradice el cargo de la IA, una tercera mirada,
            # sólo al renglón del cargo y ampliada: la IA leía «Profesor» donde
            # la mano escribe «Interno» (UPD3859677, 2026-12-11).
            en_disputa = [indice for indice, hecho in hechos.items() if hecho.cargo_en_disputa]
            renglones = dict(
                zip(
                    en_disputa,
                    mapear(
                        pool,
                        lambda indice: mirar(
                            por_mirar[indice],
                            # El renglón de su etiqueta, «posesión del cargo de»;
                            # sin capa que la diga, la franja de siempre.
                            self._franja_de_la_etiqueta(source, por_mirar[indice], ETIQUETA_CARGO)
                            or FRANJA_DEL_RENGLON_DEL_CARGO,
                            DPI_DEL_CUERPO_DEL_PAPEL,
                            PEDIDO_DEL_RENGLON_DEL_CARGO,
                        ),
                        en_disputa,
                        self._control,
                    ),
                    strict=True,
                )
            )
            # Cada parámetro que la hoja entera no dejó con evidencia se busca
            # por su etiqueta (el operador, 2026-12-11: «que busque por
            # etiquetas»): el renglón de «Cédula de Ciudadanía No.» o de
            # «Diligencia de Posesión No.», recortado, lo leen el OCR y la IA.
            por_leer = [
                (indice, campo, franja)
                for indice, hecho in hechos.items()
                if "en_blanco" not in hecho.confirmados
                for campo, falta in (
                    (ETIQUETA_CEDULA, not hecho.datos.cedula),
                    (ETIQUETA_NUMERO, not hecho.datos.numero),
                    # La fecha que el papel no confirmó: la del renglón de «En
                    # Cartagena, a los …», no la de la resolución (la 603).
                    (ETIQUETA_FECHA, "la fecha" not in hecho.confirmados),
                )
                if falta and (franja := self._franja_de_la_etiqueta(source, por_mirar[indice], campo)) is not None
            ]
            pedidos = {
                ETIQUETA_CEDULA: (PEDIDO_DEL_RENGLON_DE_LA_CEDULA, ESQUEMA_DEL_RENGLON),
                ETIQUETA_NUMERO: (PEDIDO_DEL_RENGLON_DEL_NUMERO, ESQUEMA_DEL_RENGLON),
                ETIQUETA_FECHA: (PEDIDO_DEL_RENGLON_DE_LA_FECHA, ESQUEMA_DE_LA_FECHA),
            }

            def leer_la_etiqueta(tarea: tuple[int, str, Band]) -> tuple[LoVistoEnElPapel | None, str]:
                indice, campo, franja = tarea
                lectura = por_mirar[indice]
                return (
                    mirar(lectura, franja, DPI_DEL_CUERPO_DEL_PAPEL, *pedidos[campo]),
                    self._ocr_de_la_franja(source, lectura, franja),
                )

            por_etiqueta: dict[int, dict[str, LoVistoEnElPapel]] = {}
            ocr_por_etiqueta: dict[int, dict[str, list[str]]] = {}
            for (indice, campo, _franja), (visto_alli, ocr_alli) in zip(
                por_leer, mapear(pool, leer_la_etiqueta, por_leer, self._control), strict=True
            ):
                if visto_alli is not None:
                    por_etiqueta.setdefault(indice, {})[campo] = visto_alli
                if ocr_alli:
                    ocr_por_etiqueta.setdefault(indice, {})[campo] = [ocr_alli]
        for indice in {*renglones, *por_etiqueta, *ocr_por_etiqueta}:
            lectura = por_mirar[indice]
            hechos[indice] = comprobar_la_diligencia(
                leido_de(lectura),
                vistos[indice],
                textos_de(lectura),
                segundas.get(indice),
                renglones.get(indice),
                por_etiqueta.get(indice),
                ocr_por_etiqueta.get(indice),
            )
        # Cuántas cifras llevan las cédulas del libro: la lectura que perdió
        # una no le gana a la entera (2026-12-11).
        largo_del_libro = largo_de_las_cedulas_del_libro([hecho.cedulas_leidas for hecho in hechos.values()])

        def recomprobar(
            indice: int, del_juez: Mapping[str, Sequence[str]], forzar: bool = True
        ) -> Comprobacion:
            return comprobar_la_diligencia(
                leido_de(por_mirar[indice]),
                vistos[indice],
                textos_de(por_mirar[indice]),
                segundas.get(indice),
                renglones.get(indice),
                por_etiqueta.get(indice),
                ocr_por_etiqueta.get(indice),
                del_juez,
                # El último escalón: la cédula que tiene lecturas no queda vacía
                # (el operador, 2026-12-11: «obligado a procesar una cédula por
                # más difícil que sea»).
                forzar=forzar,
                largo_del_libro=largo_del_libro,
            )

        # La cédula que la primera pasada dio por buena con una cifra menos que
        # las del libro, si otra lectura la trae entera: otra vez, con el largo
        # (UPD3859677 hoja 329, 2026-12-11). Sin forzar: queda vacía y pasa por
        # el juez y el esfuerzo como las demás.
        if largo_del_libro:
            for indice, hecho in list(hechos.items()):
                cedula = re.sub(r"\D", "", hecho.datos.cedula or "")
                if len(cedula) == largo_del_libro - 1 and any(
                    len(otra) == largo_del_libro and le_falta_una_cifra(cedula, otra) for otra in hecho.cedulas_leidas
                ):
                    hechos[indice] = recomprobar(indice, {}, False)
        self._juzgar_las_cifras(source, por_mirar, hechos, recomprobar)
        confirmados = corregidos = en_duda = sin_mirar = 0
        for indice, (lectura, visto) in enumerate(zip(por_mirar, vistos, strict=True)):
            if visto is None:
                sin_mirar += 1
                lectura.razonado.append("no se pudo comprobar con el papel: revíselo en el papel")
                # Sin la IA mirando la hoja, el número y la cédula no tienen una
                # segunda clase de lector que los confirme: vacíos (2026-12-11).
                self._numeros_sin_evidencia(lectura)
                continue
            acta = lectura.acta
            leido = leido_de(lectura)
            hecho = hechos[indice]
            nuevo = hecho.datos
            lectura.acta = replace(
                acta,
                titulo=nuevo.titulo,
                nombre=nuevo.nombre,
                numero=nuevo.numero,
                fecha=nuevo.fecha,
                cedula=nuevo.cedula,
                dudas=(*acta.dudas, *(d for d in hecho.dudas if d not in acta.dudas)),
            )
            lectura.numeros_leidos = hecho.numeros_leidos
            lectura.cedulas_leidas = hecho.cedulas_leidas
            lectura.cedula_forzada = bool(nuevo.cedula) and "la cédula" not in hecho.confirmados
            if "el nombre" not in hecho.confirmados and visto.nombre:
                lectura.nombre_confirmado = False
            lectura.razonado.extend(nota for nota in (*hecho.notas, *hecho.dudas) if nota not in lectura.razonado)
            confirmados += len(hecho.confirmados)
            corregidos += int(nuevo != leido)
            en_duda += int(bool(hecho.dudas))
        self._report(
            ProgressEvent(
                stage=Stage.VERIFYING,
                detail=(
                    f"comprobadas con el papel {len(por_mirar) - sin_mirar} de {len(por_mirar)} diligencia(s): "
                    f"{confirmados} dato(s) confirmados, {corregidos} con algo corregido, {en_duda} para revisar"
                ),
            )
        )

    def _juzgar_las_cifras(
        self,
        source: PageSource,
        por_mirar: list[_Lectura],
        hechos: dict[int, Comprobacion],
        recomprobar: Callable[[int, Mapping[str, Sequence[str]]], Comprobacion],
    ) -> None:
        """La cédula o el número que sigue sin evidencia y tiene lecturas, juzgados en su renglón ampliado (2026-12-11).

        El operador: «pon al bot a que se esfuerce… si el documento tiene
        cédula, el bot esté obligado a extraerla». Los lectores casi siempre
        traen la buena entre sus lecturas, que difieren en una cifra. El juez
        mira el renglón de la etiqueta a ``DPI_DEL_JUEZ_DE_LA_CIFRA``, sólo la
        parte donde va el número, y elige entre ellas hasta ``MIRADAS_DEL_JUEZ``
        veces, cada una con las lecturas en otro orden. Para en cuanto dos
        miradas coinciden. Lo que decide ``decidir_la_cifra`` (``_por_el_juez``).
        """
        del_juez: dict[int, dict[str, list[str]]] = {}
        # Toda cédula que siga vacía con lecturas se recomprueba al final, con
        # lo que haya dicho el juez o sin él: ahí se fuerza (``_a_la_fuerza``).
        por_forzar = [
            indice
            for indice, hecho in hechos.items()
            if "en_blanco" not in hecho.confirmados and not hecho.datos.cedula and hecho.cedulas_leidas
        ]
        preguntar = getattr(self._lector_del_papel, "preguntar", None)
        por_juzgar = [] if preguntar is None else [
            (indice, campo, franja, leidas)
            for indice, hecho in hechos.items()
            if "en_blanco" not in hecho.confirmados
            for campo, falta, leidas in (
                (ETIQUETA_CEDULA, not hecho.datos.cedula, hecho.cedulas_leidas),
                (ETIQUETA_NUMERO, not hecho.datos.numero, hecho.numeros_leidos),
            )
            if falta and leidas and (franja := self._franja_de_la_etiqueta(source, por_mirar[indice], campo)) is not None
        ]

        def juzgar(tarea: tuple[int, str, Band, tuple[str, ...]]) -> tuple[list[str], dict[str, str]]:
            indice, campo, franja, leidas = tarea
            pagina = por_mirar[indice].tramo.desde + (por_mirar[indice].acta.pagina or 1) - 1
            # Primero, las dos lecturas de apoyo de la cédula -- la tira de sus
            # trazos y el OCR de cerca --: van a la nota, no entre las
            # candidatas del juez (``decidir_la_cifra``).
            independientes = (
                self._lecturas_independientes(source, pagina, campo, franja) if campo == ETIQUETA_CEDULA else {}
            )
            imagen = self._recorte_de_la_cifra(source, pagina, campo, franja)
            if imagen is None:
                return [], independientes
            # La segunda mirada, ensanchada: separa las cifras que se tocan
            # (2026-12-11, las cédulas en que todos los lectores perdían una).
            ensanchada = self._recorte_de_la_cifra(source, pagina, campo, franja, ENSANCHE_DE_LA_CIFRA) or imagen
            etiqueta = ETIQUETAS[campo][0]
            elegidas: list[str] = []
            for vuelta in range(MIRADAS_DEL_JUEZ):
                self._control.check()
                try:
                    respuesta = preguntar(
                        pedido_del_juez_de_la_cifra(etiqueta, leidas, vuelta),
                        imagenes=(ensanchada if vuelta == 1 else imagen,),
                        esquema=ESQUEMA_DEL_JUEZ,
                        validar=responde_al_esquema(ESQUEMA_DEL_JUEZ),
                        temperatura=None if vuelta == 0 else TEMPERATURA_DEL_JUEZ,
                        muestra=vuelta,
                    )
                    elegidas.append(cifras_del_juez(respuesta))
                except Cancelled:
                    raise
                except Exception:  # noqa: BLE001 - una mirada que falla no tumba el libro
                    logger.debug("el juez de la cifra no contestó en la hoja %s", pagina, exc_info=True)
                    break
                limpias = [re.sub(r"\D", "", e) for e in elegidas if re.sub(r"\D", "", e)]
                if len(limpias) >= ELECCIONES_IGUALES_DEL_JUEZ and len(set(limpias)) < len(limpias):
                    break
            return elegidas, independientes

        if por_juzgar:
            with hilos(hilos_que_esperan_turno(self._workers)) as pool:
                for (indice, campo, _franja, _leidas), (elegidas, independientes) in zip(
                    por_juzgar, mapear(pool, juzgar, por_juzgar, self._control), strict=True
                ):
                    if elegidas:
                        del_juez.setdefault(indice, {})[campo] = elegidas
                    for llave, valor in independientes.items():
                        del_juez.setdefault(indice, {})[llave] = [valor]
        for indice in {*del_juez, *por_forzar}:
            hechos[indice] = recomprobar(indice, del_juez.get(indice, {}))
        if preguntar is not None:
            self._elegir_entre_opciones(source, por_mirar, hechos, del_juez, recomprobar, preguntar)

    def _elegir_entre_opciones(
        self,
        source: PageSource,
        por_mirar: list[_Lectura],
        hechos: dict[int, Comprobacion],
        del_juez: dict[int, dict[str, list[str]]],
        recomprobar: Callable[[int, Mapping[str, Sequence[str]]], Comprobacion],
        preguntar: Callable[..., str],
    ) -> None:
        """La cédula leída con esfuerzo, elegida por el juez entre las lecturas enteras posibles (2026-12-11).

        El operador: «arregla el orden del 4·7… un flujo en que sí logre tomar
        los datos a la perfección». Cuando ni la mayoría ni el juez abierto la
        confirman, se arman las lecturas enteras que dejan los lectores
        (``opciones_de_la_cifra``) y el juez mira la cifra ensanchada y elige
        cuál está escrita, hasta ``MIRADAS_DEL_JUEZ`` veces con las opciones en
        otro orden. Con dos elecciones iguales queda esa (``_por_las_opciones``).
        """
        por_elegir: list[tuple[int, list[str], Band]] = []
        for indice, hecho in hechos.items():
            cedula = re.sub(r"\D", "", hecho.datos.cedula or "")
            if not cedula or "la cédula" in hecho.confirmados:
                continue
            leidas = (*hecho.cedulas_leidas, *del_juez.get(indice, {}).get(ETIQUETA_CEDULA, ()), cedula)
            opciones = opciones_de_la_cifra(leidas, len(cedula))
            franja = self._franja_de_la_etiqueta(source, por_mirar[indice], ETIQUETA_CEDULA)
            if len(opciones) >= 2 and franja is not None:
                por_elegir.append((indice, opciones, franja))
        if not por_elegir:
            return
        etiqueta = ETIQUETAS[ETIQUETA_CEDULA][0]

        def elegir(tarea: tuple[int, list[str], Band]) -> list[str]:
            indice, opciones, franja = tarea
            pagina = por_mirar[indice].tramo.desde + (por_mirar[indice].acta.pagina or 1) - 1
            imagen = self._recorte_de_la_cifra(source, pagina, ETIQUETA_CEDULA, franja, ENSANCHE_DE_LA_CIFRA)
            if imagen is None:
                return []
            elegidas: list[str] = []
            for vuelta in range(MIRADAS_DEL_JUEZ):
                self._control.check()
                try:
                    respuesta = preguntar(
                        pedido_del_juez_de_las_opciones(etiqueta, opciones, vuelta),
                        imagenes=(imagen,),
                        esquema=ESQUEMA_DE_LAS_OPCIONES,
                        validar=responde_al_esquema(ESQUEMA_DE_LAS_OPCIONES),
                        temperatura=None if vuelta == 0 else TEMPERATURA_DEL_JUEZ,
                        muestra=vuelta,
                    )
                    elegidas.append(eleccion_de_las_opciones(respuesta, opciones))
                except Cancelled:
                    raise
                except Exception:  # noqa: BLE001 - una mirada que falla no tumba el libro
                    logger.debug("el juez de opciones no contestó en la hoja %s", pagina, exc_info=True)
                    break
                validas = [e for e in elegidas if e]
                if len(validas) >= ELECCIONES_IGUALES_DEL_JUEZ and len(set(validas)) < len(validas):
                    break
            return elegidas

        with hilos(hilos_que_esperan_turno(self._workers)) as pool:
            for (indice, _opciones, _franja), elegidas in zip(
                por_elegir, mapear(pool, elegir, por_elegir, self._control), strict=True
            ):
                if any(elegidas):
                    del_juez.setdefault(indice, {})[OPCIONES_DE_LA_CEDULA] = elegidas
                    hechos[indice] = recomprobar(indice, del_juez[indice])

    def _lecturas_independientes(self, source: PageSource, pagina: int, campo: str, franja: Band) -> dict[str, str]:
        """Las dos lecturas de la cédula que no saben lo que leyeron los demás, por su llave (2026-12-11).

        El operador: «haz zoom definitivamente en cada área, cada carácter…
        haz el esfuerzo que sea necesario». Medido en 15 cédulas difíciles con
        su verdad: el OCR de Mistral sobre el recorte exacto acierta 7, la IA
        en la tira de los trazos 6, y entre las dos traen la buena en 9.
        """
        lecturas: dict[str, str] = {}
        en_la_tira = self._leer_la_tira(source, pagina, campo)
        if en_la_tira:
            lecturas[EN_LA_TIRA_DE_LA_CEDULA] = en_la_tira
        de_cerca = self._leer_con_el_ocr_de_cerca(source, pagina, campo, franja)
        if de_cerca:
            lecturas[DEL_OCR_DE_CERCA_DE_LA_CEDULA] = de_cerca
        return lecturas

    def _leer_con_el_ocr_de_cerca(self, source: PageSource, pagina: int, campo: str, franja: Band) -> str:
        """Lo que lee el OCR de Mistral en el recorte exacto de la cifra (``cedula_del_texto_de_cerca``); vacío sin él."""
        if self._ocr_de_cerca is None:
            return ""
        imagen = self._recorte_de_la_cifra(source, pagina, campo, franja)
        if imagen is None:
            return ""
        self._control.check()
        try:
            return cedula_del_texto_de_cerca(self._ocr_de_cerca.read(imagen).text)
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin OCR de cerca, sin esta lectura
            logger.debug("el OCR de cerca no contestó en la hoja %s", pagina, exc_info=True)
            return ""

    def _leer_la_tira(self, source: PageSource, pagina: int, campo: str) -> str:
        """La cifra leída por la IA en la tira de sus trazos, cada uno enderezado, ampliado y separado (2026-12-11).

        La fuente parte la tinta del dato en trazos (``trazos_de_la_cifra``),
        sin las palabras impresas ni la raya, y los pone en un renglón con
        blanco entre ellos. El paleógrafo la lee sin saber qué leyeron los
        demás lectores. Leer cada trazo por separado acertaba 1 de 15: sin sus
        vecinos, la IA no sabe qué cifra es un trazo partido.
        """
        preguntar = getattr(self._paleografo_de_cifras, "preguntar", None)
        partir = getattr(source, "tira_de_la_cifra", None)
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if preguntar is None or partir is None or trozos_de is None or medida_de is None:
            return ""
        try:
            trozos = [(t.texto, t.x0, t.y0, t.x1, t.y1) for t in trozos_de(pagina)]
            ancho, alto = medida_de(pagina)
            banda = banda_del_dato(trozos, ancho, alto, campo)
            if banda is None:
                return ""
            tira = partir(
                pagina,
                Band(*banda),
                DPI_DE_LOS_TRAZOS,
                impresas_en_la_banda(trozos, ancho, alto, banda),
                zonas_de_la_tinta(trozos, ancho, alto, banda, campo),
            )
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin trazos, sin esta lectura
            logger.debug("no se pudo partir la cifra de la hoja %s", pagina, exc_info=True)
            return ""
        if not tira:
            return ""
        self._control.check()
        try:
            return cifras_del_juez(
                preguntar(
                    PEDIDO_DE_LA_TIRA,
                    imagenes=(tira,),
                    esquema=ESQUEMA_DEL_JUEZ,
                    validar=responde_al_esquema(ESQUEMA_DEL_JUEZ),
                )
            )
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - la tira sin respuesta deja la cifra sin esta lectura
            logger.debug("la tira de la cifra de la hoja %s no contestó", pagina, exc_info=True)
            return ""

    def _recorte_de_la_cifra(
        self, source: PageSource, pagina: int, campo: str, franja: Band, ensanchar: float = 1.0
    ) -> bytes | None:
        """Justo donde va escrita la cifra, tras el «No.» de su etiqueta y con la que monta sobre la raya.

        ``banda_del_dato``; sin capa que lo diga, la parte del renglón donde va
        el número. ``ensanchar`` lo estira a lo ancho si la fuente sabe.
        """
        exacta = self._banda_del_dato(source, pagina, campo)
        banda = exacta or Band(PARTE_DEL_NUMERO_EN_EL_RENGLON, franja.y0, 0.98, franja.y1)
        dpi = DPI_DEL_DATO_EXACTO if exacta is not None else DPI_DEL_JUEZ_DE_LA_CIFRA
        try:
            try:
                if ensanchar != 1.0:
                    return source.render(pagina, banda, dpi, formato="jpeg", ensanchar=ensanchar)
                return source.render(pagina, banda, dpi, formato="jpeg")
            except TypeError:
                return None if ensanchar != 1.0 else source.render(pagina, banda, dpi)
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin imagen, sin juez
            logger.debug("no se pudo recortar la cifra de la hoja %s", pagina, exc_info=True)
            return None

    @staticmethod
    def _banda_del_dato(source: PageSource, pagina: int, campo: str) -> Band | None:
        """Dónde está escrita la cifra del ``campo`` en la hoja (``banda_del_dato``); ``None`` sin capa que lo diga."""
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if trozos_de is None or medida_de is None:
            return None
        try:
            trozos = [(t.texto, t.x0, t.y0, t.x1, t.y1) for t in trozos_de(pagina)]
            hallada = banda_del_dato(trozos, *medida_de(pagina), campo)
        except Exception:  # noqa: BLE001 - sin capa, la franja del renglón
            return None
        return Band(*hallada) if hallada is not None else None

    @staticmethod
    def _franja_de_la_etiqueta(source: PageSource, lectura: _Lectura, campo: str) -> Band | None:
        """El renglón de la hoja donde está la etiqueta impresa del ``campo`` (``etiquetas_del_formato``); ``None`` sin capa que la diga."""
        pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
        try:
            renglones = [(caja.text, caja.top) for caja in source.boxes_of(pagina)]
        except Exception:  # noqa: BLE001 - sin capa, sin etiqueta
            return None
        alto = franja_de_la_etiqueta(renglones, campo)
        return Band(0.0, alto[0], 1.0, alto[1]) if alto is not None else None

    def _ocr_de_la_franja(self, source: PageSource, lectura: _Lectura, franja: Band) -> str:
        """Lo que el OCR local lee en la franja ampliada de la hoja; vacío si no hay lector o falla."""
        lector = self._lector_de_franja
        leer = getattr(lector, "read", None)
        if leer is None:
            return ""
        pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
        try:
            return str(getattr(leer(source.render(pagina, franja, DPI_DEL_CUERPO_DEL_PAPEL)), "text", "") or "")
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - una franja que no se lee no tumba el libro
            logger.debug("no se pudo leer la franja de la etiqueta en la hoja %s", pagina, exc_info=True)
            return ""

    def _apellidos_reparados(self, lecturas: list[_Lectura]) -> None:
        """El nombre de cada acta con el apellido deformado en su «z» final reparado (``con_los_apellidos_reparados``).

        La puerta última, también para lo que el revisor de nombres no vio: el
        operador, 2026-12-11, «ese FERNANDER no cuadra, es FERNANDEZ». Va a
        Revisión con su motivo.
        """
        from ..domain.padron import IndiceDelPadron

        vocabulario = nombres_conocidos() | IndiceDelPadron(list(getattr(self._padron, "personas", []) or [])).palabras
        for lectura in lecturas:
            antes = lectura.acta.nombre
            nombre, cambios = con_los_apellidos_reparados(antes, vocabulario)
            if not cambios:
                continue
            motivo = motivo_de_los_apellidos(cambios)
            # Lo leído y la regla, en la fila: el aprendizaje de cada trabajo lo
            # toma solo (``aprendizaje.verdades_de_lo_confirmado``) y el
            # entrenador lo practica al cerrar la carpeta (2026-12-11).
            lectura.revision_del_nombre = {
                **(lectura.revision_del_nombre or {"pagina_de_la_ficha": lectura.tramo.desde, "lecturas": [antes]}),
                "estado": ESTADO_DE_LA_FILA[NOMBRE_CORREGIDO],
                "leido": antes,
                "regla": motivo,
            }
            lectura.acta = replace(
                lectura.acta,
                nombre=nombre,
                dudas=(*lectura.acta.dudas, motivo) if motivo not in lectura.acta.dudas else lectura.acta.dudas,
            )
            lectura.razonado.append(motivo)

    @staticmethod
    def _numeros_de_la_serie(lecturas: list[_Lectura]) -> None:
        """El número de la diligencia que quedó en «N/A»: el de la serie del libro, si un lector lo leyó (``numeros_por_la_serie``)."""
        diligencias = [lectura for lectura in lecturas if es_diligencia(lectura.acta.titulo)]
        if len(diligencias) < 2:
            return
        resueltos = numeros_por_la_serie(
            [lectura.acta.numero for lectura in diligencias],
            [lectura.numeros_leidos for lectura in diligencias],
        )
        for indice, numero, nota in resueltos:
            lectura = diligencias[indice]
            lectura.acta = replace(lectura.acta, numero=numero)
            lectura.razonado.append(nota)
        # Y el que se leyó con un trazo cambiado -- «1» por la 5, «937» por la
        # 237 --, cuando sus vecinas, seguidas, dicen cuál le toca (el operador,
        # 2026-12-14). Va a Revisión con lo leído.
        for indice, numero, nota in numeros_que_rompen_la_serie([lectura.acta.numero for lectura in diligencias]):
            _con_la_duda(diligencias[indice], nota, numero=numero)
        # Y dos con el mismo número: no se decide cuál está mal; se dice en las dos.
        for indice, nota in numeros_repetidos([lectura.acta.numero for lectura in diligencias]):
            _con_la_duda(diligencias[indice], nota)

    def _personas_del_libro(self, lecturas: list[_Lectura]) -> None:
        """Una persona, una sola forma en todo el libro de actas (``una_forma_por_persona``, 2026-12-14).

        «ALFEDRO PINZUELA» en una hoja y «ALFREDO PINZUELA» en otra: queda la
        forma confirmada o la de más palabras conocidas, y va a Revisión como
        corregida, con lo leído. Primero en el libro de posesiones; el mismo
        día, a pedido del operador, en todo libro de actas de personas: los
        exámenes de UPD3859689 traían nueve personas con dos formas, como
        «JOSE RUIZ» y «TOSE RUIZ». El acta de varios alumnos no: no lleva el nombre de uno.
        """
        from ..domain.padron import IndiceDelPadron

        diligencias = [
            lectura
            for lectura in lecturas
            if lectura.acta.nombre and not lectura.tramo.ceremonia and not lectura.colectiva
        ]
        if len(diligencias) < 2:
            return
        conocidas = nombres_conocidos() | IndiceDelPadron(list(getattr(self._padron, "personas", []) or [])).palabras
        for indice, forma, nota in una_forma_por_persona(
            [(lectura.acta.nombre, lectura.acta.cedula, lectura.nombre_mirado is True) for lectura in diligencias],
            conocidas,
        ):
            lectura = diligencias[indice]
            antes = lectura.acta.nombre
            lectura.revision_del_nombre = {
                **(lectura.revision_del_nombre or {"pagina_de_la_ficha": lectura.tramo.desde, "lecturas": [antes]}),
                "estado": ESTADO_DE_LA_FILA[NOMBRE_CORREGIDO],
                "leido": antes,
                "motivo": nota,
            }
            lectura.acta = replace(lectura.acta, nombre=forma)
            _con_la_duda(lectura, nota)

    @staticmethod
    def _fechas_del_orden_del_libro(lecturas: list[_Lectura]) -> None:
        """La fecha del acta de consejo que rompe el orden del libro, con la única que cabe cambiando una cifra.

        El operador, 2026-12-14, ante UPD3859693: el año o el mes escritos a
        mano se leen con una cifra cambiada -- el 16-02-1936 entre dos de 1934,
        el «09-1936» entre dos de 1934 -- y el libro va en orden
        (``fechas_que_rompen_el_orden``). También la que sólo dice el mes y el
        año. Lo que se cambia, y lo que no se puede cambiar, va a Revisión.
        Sólo las actas de consejo: el libro de grado tiene su relectura
        (``_fechas_fuera_del_orden``).
        """
        actas = [lectura for lectura in lecturas if lectura.acta.rotulo == "ACTA" and not lectura.tramo.ceremonia]
        if len(actas) < 3:
            return
        parciales: list[tuple[int, int] | None] = []
        for lectura in actas:
            hallada = re.fullmatch(r"(\d{2})-(\d{4})", lectura.fecha_parcial or "")
            parciales.append((int(hallada.group(1)), int(hallada.group(2))) if hallada else None)
        for indice, nueva, nota in fechas_que_rompen_el_orden([lectura.acta.fecha for lectura in actas], parciales):
            lectura = actas[indice]
            if isinstance(nueva, date):
                lectura.acta = replace(lectura.acta, fecha=nueva, dia_impreso=None)
            elif nueva is not None:
                lectura.fecha_parcial = f"{nueva[0]:02d}-{nueva[1]}"
            _con_la_duda(lectura, nota)

    @staticmethod
    def _cedulas_del_libro(lecturas: list[_Lectura]) -> None:
        """Las cédulas de las diligencias del libro que otra contradice: «N/A» y la razón (``cedulas_que_no_casan``)."""
        diligencias = [lectura for lectura in lecturas if es_diligencia(lectura.acta.titulo)]

        def pagina_de(lectura: _Lectura) -> int:
            return lectura.tramo.desde + (lectura.acta.pagina or 1) - 1

        # Primero, la misma persona con su cédula leída distinto en varias
        # hojas: la de más lecturas en todas (``cedulas_votadas_por_la_persona``).
        for indice, cedula, nota in cedulas_votadas_por_la_persona(
            [
                (lectura.acta.nombre, lectura.acta.cedula, pagina_de(lectura), lectura.cedula_forzada, lectura.cedulas_leidas)
                for lectura in diligencias
            ]
        ):
            lectura = diligencias[indice]
            lectura.acta = replace(lectura.acta, cedula=cedula)
            lectura.cedula_forzada = False  # la respaldan las hojas de la misma persona
            lectura.razonado.append(nota)
        # Luego, la leída con esfuerzo que la misma persona tiene confirmada en
        # otra hoja salvo en una cifra (``cedulas_por_la_misma_persona``).
        for indice, cedula, nota in cedulas_por_la_misma_persona(
            [(lectura.acta.nombre, lectura.acta.cedula, pagina_de(lectura), lectura.cedula_forzada) for lectura in diligencias]
        ):
            lectura = diligencias[indice]
            lectura.acta = replace(lectura.acta, cedula=cedula)
            lectura.cedula_forzada = False  # la respalda la confirmada de la misma persona
            lectura.razonado.append(nota)
        registros = [
            (lectura.acta.nombre, lectura.acta.cedula, pagina_de(lectura), lectura.cedula_forzada)
            for lectura in diligencias
        ]
        for retirada in cedulas_que_no_casan(registros):
            lectura = diligencias[retirada.indice]
            lectura.acta = replace(lectura.acta, cedula=None)
            lectura.razonado.append(retirada.nota)

    @staticmethod
    def _fechas_dentro_del_libro(lecturas: list[_Lectura], documento: str) -> None:
        """La fecha fuera de los años que dice el nombre del libro: con el año que casa con sus vecinas, o «N/A» y la razón.

        El operador, 2026-12-11, ante 48 posesiones de «LIBRO DE POSESION
        1947-1951» fechadas en 1944, 1957 o 1940: «todos los registros cumplen
        con el estándar?». El año escrito a mano se lee mal en una cifra. Las
        vecinas son las actas más cercanas con su fecha dentro del libro; el
        año se cambia sólo si uno solo casa con ellas (``anio_dentro_del_libro``),
        y se dice. Si no, la fecha queda vacía -- «N/A» en el FUID -- con lo que
        se leyó en observaciones: nunca una fecha que el libro no puede tener.
        """
        rango = rango_de_anios_del_nombre(documento)
        if rango is None:
            return
        fechadas = [lectura for lectura in lecturas if not lectura.tramo.ceremonia and lectura.acta.fecha is not None]
        fechas = [lectura.acta.fecha for lectura in fechadas]
        dentro = [fecha if rango[0] <= fecha.year <= rango[1] else None for fecha in fechas]
        libro = f"{rango[0]}-{rango[1]}"
        for orden, lectura in enumerate(fechadas):
            leida = fechas[orden]
            if dentro[orden] is not None:
                continue
            anterior, siguiente = _vecinas_con_fecha(dentro, orden)
            antes = [fecha.year for fecha in reversed(dentro[:orden]) if fecha is not None][:VECINAS_DEL_LUGAR]
            despues = [fecha.year for fecha in dentro[orden + 1 :] if fecha is not None][:VECINAS_DEL_LUGAR]
            corregida = anio_dentro_del_libro(leida, anterior, siguiente, rango, del_lugar=[*antes, *despues])
            vecinas = " y ".join(f"el {fecha:%d-%m-%Y}" for fecha in (anterior, siguiente) if fecha is not None)
            entre = f"(sus vecinas: {vecinas})" if vecinas else "(sin vecinas con fecha)"
            if corregida is not None:
                lectura.acta = replace(lectura.acta, fecha=corregida)
                lectura.razonado.append(
                    f"la fecha: se leyó {leida:%d-%m-%Y}, fuera de los años del libro ({libro}); con el año "
                    f"{corregida.year} es la única que casa con el orden del libro {entre}, y se dejó "
                    f"{corregida:%d-%m-%Y}: revísela en el papel"
                )
            else:
                lectura.acta = replace(lectura.acta, fecha=None)
                lectura.razonado.append(
                    f"la fecha: se leyó {leida:%d-%m-%Y}, fuera de los años del libro ({libro}), y ningún año "
                    f"del libro casa sin dudas con el orden {entre}: queda en N/A, revísela en el papel"
                )

    @staticmethod
    def _numeros_sin_evidencia(lectura: _Lectura) -> None:
        """El número y la cédula que sólo dijo el OCR: sin evidencia de otra clase de lector, quedan vacíos."""
        acta = lectura.acta
        if acta.numero:
            # Lo que dijo el OCR, para que la serie del libro lo confirme.
            lectura.numeros_leidos = (re.sub(r"\D", "", acta.numero).lstrip("0"),)
        cambios: dict[str, None] = {}
        for campo, como in (("numero", "el número"), ("cedula", "la cédula")):
            if valor := getattr(acta, campo, None):
                cambios[campo] = None
                lectura.razonado.append(
                    f"{como}: sólo el OCR leyó «{valor}» y nadie más lo confirma: queda en N/A, revíselo en el papel"
                )
        if cambios:
            lectura.acta = replace(acta, **cambios)

    def _releer_con_tinta_clara(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """La hoja de cada acta a la que le falta algo, leída otra vez con la tinta oscurecida.

        A 300 ppp y con lo gris pasado a negro: los datos rellenados a máquina en
        gris claro se pierden en la lectura normal. Lo releído sólo llena
        huecos; lo que ya estaba no se toca. En paralelo y por lotes.
        """
        for lector in self._lectores_de_tinta_clara:
            pendientes = [
                lectura
                for lectura in lecturas
                if not lectura.tramo.ceremonia and _faltan(lectura.acta)
            ]
            if not pendientes:
                return
            self._releer_con(lector, source, pendientes)

    def _releer_con(self, lector: OcrEngine, source: PageSource, pendientes: list[_Lectura]) -> None:
        """Una pasada de relectura de la hoja entera, en paralelo y por lotes.

        Se deja de releer si las primeras hojas no llenaron nada
        (``no_rinde``): en UPD3859702 (exámenes de 1951-1954) el número no
        está en el papel y la fecha va a mano, y releer sus 401 hojas con la
        tinta realzada costó 51 minutos sin llenar un dato (2026-12-04).
        """
        por_llamada = IMAGENES_POR_LLAMADA if hasattr(lector, "read_varias") else 1
        a_la_vez = hilos_que_esperan_turno(self._workers)
        hechas = 0
        llenadas = 0
        with hilos(a_la_vez) as lectores:
            vuelo: dict[Future, list[_Lectura]] = {}

            def recoger(futuro: Future) -> None:
                nonlocal hechas, llenadas
                del_lote = vuelo.pop(futuro)
                for lectura, (leido, error) in zip(
                    del_lote, _resultados_del_lote(futuro, len(del_lote)), strict=True
                ):
                    hechas += 1
                    if error is not None or not (leido.text or "").strip():
                        continue
                    antes = lectura.acta
                    lectura.textos.append((leido.text, PESO_DE_UNA_LECTURA))
                    lectura.acta = self._con_lo_releido(antes, leido.text)
                    nuevos = [
                        nombre
                        for campo, nombre in _CAMPOS_DEL_ACTA
                        if getattr(antes, campo) is None and getattr(lectura.acta, campo) is not None
                    ]
                    if nuevos:
                        llenadas += 1
                        if antes.nombre is None and lectura.acta.nombre is not None:
                            lectura.nombre_de_la_relectura = True
                        verbo = "se leyó" if len(nuevos) == 1 else "se leyeron"
                        lectura.razonado.append(
                            f"{_enumerar(nuevos)} {verbo} en una segunda lectura de la hoja con "
                            "la tinta realzada: revíselo en el papel"
                        )
                self._report(
                    ProgressEvent(
                        stage=Stage.VERIFYING,
                        done=hechas,
                        total=len(pendientes),
                        detail=f"buscando en el papel lo que falta de {len(pendientes)} acta(s)",
                    )
                )

            for lote in _lotes(pendientes, a_la_vez, por_llamada):
                if self._relector_de_pago is not None and no_rinde(hechas, llenadas):
                    logger.info(
                        "la relectura con la tinta realzada no llenó nada en las primeras %d hojas: "
                        "no se releen las %d restantes",
                        hechas,
                        len(pendientes) - hechas,
                    )
                    break
                self._control.check()
                imagenes: list[bytes] = []
                suyas: list[_Lectura] = []
                for lectura in lote:
                    pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
                    try:
                        imagenes.append(source.render(pagina, None, DPI_DE_LA_FRANJA))
                        suyas.append(lectura)
                    except Exception:  # noqa: BLE001 - se queda con lo que tenía
                        logger.debug("no se pudo rasterizar la página %s", pagina, exc_info=True)
                        hechas += 1
                if imagenes:
                    vuelo[lectores.submit(_leer_lote, lector, imagenes)] = suyas
                while len(vuelo) > a_la_vez:
                    for listo in alguno_listo(vuelo, self._control):
                        recoger(listo)
            for listo in completados(list(vuelo), self._control):
                recoger(listo)

    def _con_lo_releido(self, acta: ActaDeConsejo, texto: str) -> ActaDeConsejo:
        """El acta con los huecos llenados de una relectura; lo ya leído no se toca."""
        if self._perfil.completar is not None:
            return self._perfil.completar(acta, texto)
        nuevo = self._perfil.leer([texto])
        return replace(
            acta,
            numero=acta.numero or nuevo.numero,
            sesion=acta.sesion or nuevo.sesion,
            fecha=acta.fecha or nuevo.fecha,
            dia_impreso=acta.dia_impreso or (nuevo.dia_impreso if acta.fecha is None else None),
        )

    def _folios_por_la_pagina(self, source: PageSource, lecturas: list[_Lectura]) -> bool:
        """Los folios de todas las actas, leídos en la esquina de cada página y encadenados.

        La primera lectura -- las dos esquinas de cada acta en un mosaico, sin
        decir de qué hoja es cada número -- falla donde la esquina trae también
        el folio viejo tachado: en UPD3859792 dejó sin folio 8 de 9 actas, y la
        relectura exigía que la cuenta cuadrara exacta con las hojas con tinta,
        que se equivocan por una. Aquí se leen todas las páginas, diez por
        página facturada y con su etiqueta, con todos los números de cada
        esquina, y ``foliacion_por_pagina`` elige la cadena que sigue al libro.

        Devuelve si el libro resultó foliado página a página. Si no -- un libro
        foliado por hoja, con el vuelto sin número --, no toca nada.
        """
        armar = getattr(self._lector_de_folios, "armar_mosaico_etiquetado", None)
        leer = getattr(self._lector_de_folios, "leer_candidatos_etiquetados", None)
        if armar is None or leer is None:
            return False
        paginas = sorted({p for lectura in lecturas for p in range(lectura.tramo.desde, lectura.tramo.hasta + 1)})
        candidatos: dict[int, list[int]] = {}
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo: list[Future] = []
            for inicio in range(0, len(paginas), FOLIOS_POR_MOSAICO):
                self._control.check()
                tanda = paginas[inicio : inicio + FOLIOS_POR_MOSAICO]
                imagen = armar(source, tanda)
                if imagen:
                    vuelo.append(proveedor.submit(leer, imagen, tanda))
            for hechas, futuro in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    candidatos.update(futuro.result())
                except Exception:  # noqa: BLE001 - esas hojas se quedan sin leer
                    logger.warning("no se pudo leer un mosaico de folios", exc_info=True)
                self._report(
                    ProgressEvent(
                        stage=Stage.INVENTORYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"leyendo el folio de cada una de las {len(paginas)} páginas",
                    )
                )
        self._candidatos_de_folio = candidatos
        elegidos = foliacion_por_pagina(candidatos)
        if elegidos is None:
            return False
        for lectura in lecturas:
            # Las hojas con tinta en la esquina, si se midieron: un vuelto en
            # blanco al final no lleva folio y no se cuenta.
            primera = min(lectura.foliadas) if lectura.foliadas else lectura.tramo.desde
            ultima = max(lectura.foliadas) if lectura.foliadas else lectura.tramo.hasta
            inicial, final = folio_de_la_pagina(elegidos, primera), folio_de_la_pagina(elegidos, ultima)
            if inicial is None or final is None or final[0] < inicial[0]:
                continue
            antes = lectura.folios
            lectura.folios = FoliosDelActa(
                inicial=inicial[0], final=final[0], foliadas=len(lectura.foliadas)
            )
            deducidos = [
                que for que, (_folio, leido) in (("inicial", inicial), ("final", final)) if not leido
            ]
            if deducidos:
                lectura.deducido = (
                    f"el folio {' y el '.join(deducidos)} no se leyó en su esquina y se dedujo de la "
                    "foliación seguida del libro: revíselo en el papel"
                )
            elif antes.inicial is not None and (antes.inicial, antes.final) != (inicial[0], final[0]):
                lectura.deducido = (
                    f"en la primera lectura de las esquinas salió {antes.inicial} a {antes.final}; "
                    f"leídas hoja por hoja y encadenadas con el libro son {inicial[0]} a {final[0]}"
                )
            else:
                lectura.deducido = None
        return True

    def _folios_hoja_por_hoja(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """Las actas de consejo que se quedaron sin folio: la esquina de cada hoja suya, leída.

        La primera y la última esquina no cuadraron con las hojas del acta --
        «en las esquinas de las hojas 92 y 101 se leyó 290, 309» --, y entre
        dos lecturas malas no hay a cuál creerle. Leídas todas sus hojas, diez
        por página facturada y con la página impresa al lado de cada esquina, la
        foliación seguida del libro dice cuál está bien: confirma las que
        cuadran, corrige la que no y deduce la que no se leyó. Sólo con la IA, y
        sólo para las actas que lo necesitan.
        """
        if not self._perfil.lee_folio or self._perfil.folio_por_hoja:
            return
        if self._folios_por_la_pagina(source, lecturas):
            return
        armar = getattr(self._lector_de_folios, "armar_mosaico_etiquetado", None)
        leer = getattr(self._lector_de_folios, "leer_mosaico_etiquetado", None)
        if armar is None or leer is None:
            return
        sin_folio = [
            lectura for lectura in lecturas if lectura.folios.inicial is None and lectura.foliadas
        ]
        if not sin_folio:
            return
        orden = {
            pagina: puesto
            for puesto, pagina in enumerate(
                sorted({p for lectura in lecturas for p in lectura.foliadas}), start=1
            )
        }
        # Lo que ya se sabe, de las actas bien leídas: ancla la foliación.
        leidos: dict[int, int] = {}
        for lectura in lecturas:
            if lectura.foliadas and lectura.folios.inicial is not None:
                leidos[min(lectura.foliadas)] = lectura.folios.inicial
                if lectura.folios.final is not None:
                    leidos[max(lectura.foliadas)] = lectura.folios.final
        paginas = sorted({p for lectura in sin_folio for p in lectura.foliadas})
        ya_leidas = getattr(self, "_candidatos_de_folio", None)
        if ya_leidas:
            # Ya se leyeron todas las páginas buscando la foliación página a
            # página: no se paga dos veces la misma esquina.
            leidos.update({p: ya_leidas[p][0] for p in paginas if ya_leidas.get(p)})
            paginas = []
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo: list[Future] = []
            for inicio in range(0, len(paginas), FOLIOS_POR_MOSAICO):
                self._control.check()
                tanda = paginas[inicio : inicio + FOLIOS_POR_MOSAICO]
                imagen = armar(source, tanda)
                if imagen:
                    vuelo.append(proveedor.submit(leer, imagen, tanda))
            for hechas, futuro in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    leidos.update(futuro.result())
                except Exception:  # noqa: BLE001 - esas hojas se quedan sin folio
                    logger.warning("no se pudo leer un mosaico de folios", exc_info=True)
                self._report(
                    ProgressEvent(
                        stage=Stage.INVENTORYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"releyendo hoja por hoja el folio de {len(sin_folio)} acta(s)",
                    )
                )
        folios = folios_de_la_foliacion(leidos, orden)
        for lectura in sin_folio:
            primera, ultima = min(lectura.foliadas), max(lectura.foliadas)
            if primera not in folios or ultima not in folios:
                continue
            inicial, final = folios[primera][0], folios[ultima][0]
            # Cada hoja foliada es un folio: el acta los ocupa seguidos.
            if final - inicial + 1 != len(lectura.foliadas):
                continue
            lectura.folios = FoliosDelActa(
                inicial=inicial, final=final, foliadas=len(lectura.foliadas)
            )
            lectura.deducido = (
                "folios leídos hoja por hoja en las esquinas y cuadrados con la foliación "
                "seguida del libro (la primera lectura no cuadraba)"
            )

    # -- el nombre y la cédula, por consenso ----------------------------------

    def _nombres_por_consenso(
        self, source: PageSource, paginas: list[str], lecturas: list[_Lectura]
    ) -> None:
        """El nombre y la cédula de cada graduado, votados entre todas las lecturas de su hoja.

        Cada lectura se equivoca en un sitio distinto, y casi siempre alguna
        trae bien cada palabra. Se votan palabra a palabra (``consenso``); lo
        que no queda confirmado se lee otra vez -- la franja del nombre, gratis,
        y con la IA si se pidió -- y se vuelve a votar. Lo que siga dudoso lo
        dicen las observaciones.
        """
        # El acta colectiva no se vota: no decide un nombre sino una lista.
        graduados = [
            lectura
            for lectura in lecturas
            if lectura.acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.acta.constancia
            and not lectura.colectiva
        ]
        # Las constancias no se votan -- su nombre lo dice la constancia --,
        # pero sí se cruzan con la lectura de la IA, como lo demás.
        for constancia_ in lecturas:
            if constancia_.acta.rotulo == ROTULO_DE_GRADO and constancia_.acta.constancia and not constancia_.colectiva:
                _nombre_de_la_ia(constancia_, nombres_conocidos())
        if not graduados:
            return
        conocidas = nombres_conocidos() | _palabras_del_libro(graduados, paginas, lecturas)
        self._de_pila, self._apellidos = _nombres_del_archivo()
        for lectura in graduados:
            self._decidir_nombre(lectura, conocidas)
        dudosos = [lectura for lectura in graduados if not lectura.nombre_confirmado and not self._manuscrito]
        if dudosos:
            self._releer_franjas_del_nombre(source, dudosos)
            for lectura in dudosos:
                self._decidir_nombre(lectura, conocidas)
        dudosos = [lectura for lectura in graduados if not lectura.nombre_confirmado and not self._manuscrito]
        if dudosos:
            self._nombres_con_la_ia(source, dudosos)
            for lectura in dudosos:
                self._decidir_nombre(lectura, conocidas)
        for lectura in graduados:
            _nombre_de_la_ia(lectura, conocidas)
            if lectura.nombre_dudoso and lectura.acta.nombre:
                lectura.razonado.append(
                    "nombre dudoso: las lecturas de la hoja no coinciden del todo; "
                    "revíselo en el papel"
                )

    def _decidir_nombre(self, lectura: _Lectura, conocidas: set[str]) -> None:
        acta = lectura.acta
        if lectura.nombre_leido is None:
            # Lo que se leyó antes de votar: cada votación parte de ahí y se
            # compara con eso, para que dos pasadas no lo vayan desviando.
            lectura.nombre_leido = acta.nombre or ""
        original = lectura.nombre_leido or None
        candidatos: list[tuple[str | None, float]] = [(original, PESO_DE_UNA_LECTURA)]
        candidatos += [
            (zona_del_nombre(texto, titulo=acta.titulo, conocidas=conocidas), peso)
            for texto, peso in lectura.textos
        ]
        votado = consenso(
            candidatos,
            conocidas,
            titulo=acta.titulo,
            de_pila=getattr(self, "_de_pila", ()),
            apellidos=getattr(self, "_apellidos", ()),
        )
        lectura.nombre_confirmado = votado.confirmado
        lectura.nombre_dudoso = votado.dudoso
        # Sólo se cambia por algo que parezca un nombre al menos tanto como lo
        # que había: el voto no puede empeorar una lectura buena.
        leidas = palabras_de(original, titulo=acta.titulo)
        repuestas = (
            sin_perder_conocidas(leidas, palabras_de(votado.nombre), conocidas)
            if votado.nombre
            else None
        )
        votado = replace(votado, nombre=" ".join(repuestas) if repuestas else None)
        mejora = votado.nombre is not None and calidad(
            palabras_de(votado.nombre), conocidas
        ) >= calidad(leidas, conocidas)
        if not mejora and acta.nombre != original:
            # Una pasada anterior lo cambió y ésta no lo sostiene: vuelve el leído.
            lectura.acta = replace(acta, nombre=original)
        if votado.nombre and votado.nombre != acta.nombre and mejora:
            lectura.acta = replace(
                acta,
                nombre=votado.nombre,
                dudas=(
                    *dudas_de(votado.nombre, acta.titulo),
                    *(d for d in acta.dudas if not d.startswith("el nombre")),
                ),
            )
        cedulas = [(lectura.acta.cedula, PESO_DE_UNA_LECTURA)]
        cedulas += [(cedula_leida(texto), peso) for texto, peso in lectura.textos]
        ganadora, acuerdo = consenso_de_cedulas(cedulas)
        if ganadora and acuerdo and ganadora != lectura.acta.cedula:
            lectura.acta = replace(lectura.acta, cedula=ganadora)

    def _releer_franjas_del_nombre(self, source: PageSource, dudosos: list[_Lectura]) -> None:
        """La franja del nombre de los graduados dudosos, leída otra vez con la tinta realzada."""
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if not self._lectores_de_tinta_clara or trozos_de is None or medida_de is None:
            return
        trabajo: list[tuple[_Lectura, bytes]] = []
        for lectura in dudosos:
            self._control.check()
            pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
            try:
                banda = _banda_del_nombre(trozos_de(pagina), *medida_de(pagina))
                if banda is None:
                    continue
                trabajo.append((lectura, source.render(pagina, banda, DPI_DE_RECUADRO)))
            except Exception:  # noqa: BLE001 - se queda con lo que tenía
                logger.debug("no se pudo recortar el nombre de la página %s", pagina, exc_info=True)
        if not trabajo:
            return
        with hilos(hilos_que_esperan_turno(self._workers)) as lectores:
            vuelo = [
                (lectura, lectores.submit(_leer_lote, lector, [imagen], varias="read_varias"))
                for lector in self._lectores_de_tinta_clara
                for lectura, imagen in trabajo
            ]
            for lectura, futuro in vuelo:
                aguardar(futuro, self._control)
                [(leido, error)] = _resultados_del_lote(futuro, 1)
                if error is None and leido is not None and leido.text.strip():
                    lectura.textos.append((leido.text, PESO_DE_UNA_LECTURA))
        self._report(
            ProgressEvent(
                stage=Stage.VERIFYING,
                done=len(trabajo),
                total=len(trabajo),
                detail=f"releyendo el nombre de {len(trabajo)} graduado(s) dudoso(s)",
            )
        )

    def _nombres_con_la_ia(self, source: PageSource, dudosos: list[_Lectura]) -> None:
        """La franja del nombre de los que siguen dudosos, leída por la IA: diez por página facturada.

        Sólo si el operador pidió la IA -- sin ella no hay lector -- y sólo para
        los nombres que las lecturas gratuitas no confirmaron.
        """
        armar = getattr(self._lector_de_folios, "armar_mosaico_de_franjas", None)
        leer = getattr(self._lector_de_folios, "leer_textos_etiquetados", None)
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if armar is None or leer is None or trozos_de is None or medida_de is None:
            return
        franjas: list[tuple[int, Band, _Lectura]] = []
        for lectura in dudosos:
            pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
            try:
                banda = _banda_del_nombre(trozos_de(pagina), *medida_de(pagina))
            except Exception:  # noqa: BLE001 - se queda con lo que tenía
                banda = None
            if banda is not None:
                franjas.append((pagina, banda, lectura))
        if not franjas:
            return
        de_la_pagina = {pagina: lectura for pagina, _b, lectura in franjas}
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo: list[Future] = []
            for inicio in range(0, len(franjas), FOLIOS_POR_MOSAICO):
                self._control.check()
                tanda = franjas[inicio : inicio + FOLIOS_POR_MOSAICO]
                imagen = armar(source, [(pagina, banda) for pagina, banda, _l in tanda])
                if imagen:
                    vuelo.append(proveedor.submit(leer, imagen, [pagina for pagina, _b, _l in tanda]))
            for hechas, futuro in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    textos = futuro.result()
                except Exception:  # noqa: BLE001 - esos nombres se quedan como estaban
                    logger.warning("no se pudo leer un mosaico de nombres", exc_info=True)
                    continue
                for pagina, texto in textos.items():
                    de_la_pagina[pagina].textos.append((texto, PESO_DE_LA_IA))
                self._report(
                    ProgressEvent(
                        stage=Stage.VERIFYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"leyendo con la IA el nombre de {len(franjas)} graduado(s) dudoso(s)",
                    )
                )

    def _leer_recuadros(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """El número del acta y la cédula leídos en su recuadro, cuando faltan.

        La capa del escáner a veces se salta un dato escrito a máquina -- el
        «04» de «ACTA DE GRADO No. 04» --, y releer la hoja entera no siempre lo
        recupera. El recuadro se sabe por el rótulo impreso, que sí está en la
        capa, y leer sólo ese trozo, con dígitos y a buena resolución, es lo
        que mejor lee el OCR de casa.
        """
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if self._lector_de_cifras is None or trozos_de is None or medida_de is None:
            return
        for lectura in lecturas:
            acta = lectura.acta
            if lectura.tramo.ceremonia or acta.rotulo != ROTULO_DE_GRADO:
                continue
            if acta.numero and acta.cedula:
                continue
            self._control.check()
            pagina = lectura.tramo.desde + (acta.pagina or 1) - 1
            try:
                trozos = trozos_de(pagina)
                ancho, alto = medida_de(pagina)
            except Exception:  # noqa: BLE001 - se queda con lo que tenía
                continue
            leido = []
            if not acta.numero:
                cifras = self._cifras_en(source, pagina, recuadro_tras(trozos, "ACTA DE GRADO"), ancho, alto)
                if cifras:
                    leido.append(f"ACTA DE GRADO No. {cifras}")
            if not acta.cedula:
                cifras = self._cifras_en(source, pagina, recuadro_tras(trozos, "", antes="CIUDADANIA"), ancho, alto)
                if cifras:
                    leido.append(f"cedula de ciudadania No. {cifras}")
            if leido:
                lectura.acta = self._perfil.completar(acta, "\n".join(leido))

    def _cifras_en(self, source: PageSource, pagina: int, caja, ancho: float, alto: float) -> str | None:
        """Lo que el lector de cifras lee dentro de una caja de la página."""
        if caja is None or not ancho or not alto:
            return None
        x0, y0, x1, y1 = caja
        banda = Band(max(0.0, x0 / ancho), max(0.0, y0 / alto), min(1.0, x1 / ancho), min(1.0, y1 / alto))
        try:
            texto = self._lector_de_cifras.read(source.render(pagina, banda, DPI_DE_RECUADRO)).text
        except Exception:  # noqa: BLE001 - el recuadro no se leyó
            logger.debug("no se pudo leer el recuadro de la página %s", pagina, exc_info=True)
            return None
        return texto.strip() or None

    def _imagen_para_la_ia(
        self, source: PageSource, lectura: _Lectura, pagina: int, lector
    ) -> tuple[bytes, Callable[[bytes], OcrResult]]:
        """Lo que la IA lee de un acta: la hoja entera o, en un formulario antiguo, la franja del graduado.

        En los formularios impresos de antes de 1980 lo escrito a mano es el
        nombre, la fecha y el examen, y van todos en la franja del graduado.
        La hoja entera pasaba por las tres lecturas del lector de manuscritos
        -- OCR, paleógrafo y conciliador -- para sacar dos renglones: 3702
        releía así sus 399 actas, a unos 2,5 minutos por hoja (2026-12-01).
        La franja la lee sólo el OCR, en una consulta (``read_franja``): en una
        hoja de oficio es más alta que ancha y ``read`` la tomaba por una hoja.
        Lo que quede fuera de la franja no se pierde: si la IA no lo lee, se
        queda lo del OCR (``decidir_con_la_ia``).

        Devuelve la imagen y con qué la lee ``lector``.
        """
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        acta = lectura.acta
        if (
            trozos_de is not None
            and medida_de is not None
            and acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.colectiva
            and not acta.constancia
            and (self._formulario_antiguo or acta.examen is not None)
        ):
            try:
                banda = _franja_del_graduado(trozos_de(pagina), *medida_de(pagina))
                imagen = source.render(pagina, banda, DPI_DE_LA_FRANJA)
                return imagen, getattr(lector, "read_franja", lector.read)
            except Exception:  # noqa: BLE001 - se lee la hoja entera
                logger.debug("no se pudo recortar la franja de la página %s", pagina, exc_info=True)
        return source.render(pagina, None, DPI_DE_LECTURA), lector.read

    def _releer_lo_que_falta(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """Vuelve a leer la hoja de las actas a las que les falta algo.

        La capa de texto del escáner de los libros antiguos sale desordenada y
        rota: el nombre partido, la cédula con letras. Esas hojas se leen otra
        vez con Tesseract, que es gratis, y lo que todavía falte, con la IA si
        el operador la pidió: cada motor llena sólo los huecos que dejó el
        anterior, y la IA se paga sólo por las hojas que de verdad la necesitan.
        """
        falta = self._perfil.le_falta_algo
        completar = self._perfil.completar
        if falta is None or completar is None or self._manuscrito:
            # Un libro manuscrito ya lo leyó la IA entero: Tesseract no lee la
            # letra a mano, y a sus actas les «falta» siempre lo que el papel no
            # trae -- número, cédula --; releerlas era pagar dos veces por nada.
            return
        self._leer_franjas(source, lecturas)
        _unificar_titulos(lecturas)
        self._leer_recuadros(source, lecturas)
        # Gratis antes que de pago: lo que la tinta clara deja leer no se paga.
        self._releer_con_tinta_clara(source, lecturas)
        for motor in (self._ocr, self._relector_de_pago):
            if motor is None:
                continue
            pendientes = [
                lectura
                for lectura in lecturas
                if not lectura.tramo.ceremonia and falta(lectura.acta)
            ]
            if not pendientes:
                return
            self._releer_con_el_motor(source, motor, pendientes, completar)

    def _releer_con_el_motor(
        self,
        source: PageSource,
        motor: OcrEngine,
        pendientes: list[_Lectura],
        completar: Callable[[ActaDeConsejo, str], ActaDeConsejo],
    ) -> None:
        """Una pasada de ``_releer_lo_que_falta``: varias hojas en vuelo, nunca todas a la vez.

        Las lecturas esperan su turno de Tesseract o de la IA, así que van
        ``hilos_que_esperan_turno`` a la vez, y sólo el doble rasterizadas:
        antes se rasterizaban todas las hojas del libro antes de leer la
        primera. La de Tesseract se deja si no rinde (``no_rinde``).
        """
        de_pago = motor is self._relector_de_pago
        a_la_vez = hilos_que_esperan_turno(self._workers)
        hechas = 0
        llenadas = 0

        def recoger(lectura: _Lectura, futuro: Future) -> None:
            nonlocal hechas, llenadas
            aguardar(futuro, self._control)
            hechas += 1
            try:
                texto = futuro.result().text
            except Exception:  # noqa: BLE001 - se queda con lo que tenía
                logger.warning("no se pudo releer un acta", exc_info=True)
                return
            antes = lectura.acta
            if de_pago:
                lectura.texto_de_la_ia = texto
            lectura.textos.append((texto, PESO_DE_LA_IA if de_pago else PESO_DE_UNA_LECTURA))
            lectura.acta = completar(antes, texto)
            if any(
                getattr(antes, campo) is None and getattr(lectura.acta, campo) is not None
                for campo, _ in _CAMPOS_DEL_ACTA
            ):
                llenadas += 1
            self._report(
                ProgressEvent(
                    stage=Stage.VERIFYING,
                    done=hechas,
                    total=len(pendientes),
                    detail=f"releyendo {len(pendientes)} acta(s) a las que les faltaba algo",
                )
            )

        with hilos(a_la_vez) as lectores:
            vuelo: deque[tuple[_Lectura, Future]] = deque()
            for lectura in pendientes:
                if not de_pago and self._relector_de_pago is not None and no_rinde(hechas, llenadas):
                    logger.info(
                        "la relectura con Tesseract no llenó nada en las primeras %d hojas: no se releen "
                        "las %d restantes; la IA las lee todas",
                        hechas,
                        len(pendientes) - hechas,
                    )
                    break
                self._control.check()
                pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
                try:
                    imagen, leer = (
                        self._imagen_para_la_ia(source, lectura, pagina, motor)
                        if de_pago
                        else (source.render(pagina, None, DPI_DE_LECTURA), motor.read)
                    )
                except Exception:  # noqa: BLE001 - se queda con lo que tenía
                    logger.warning("no se pudo rasterizar la página %s", pagina, exc_info=True)
                    continue
                vuelo.append((lectura, lectores.submit(leer, imagen)))
                while len(vuelo) > 2 * a_la_vez:
                    recoger(*vuelo.popleft())
            while vuelo:
                recoger(*vuelo.popleft())

    def _verificar_con_la_ia(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """Con «OCR + IA», la IA lee toda hoja que da una fila, y cada dato se cruza con el OCR.

        Hasta aquí la IA leía sólo las hojas a las que les faltaba algo: un
        número de acta o una cédula mal leídos pero completos se entregaban sin
        aviso. Lo pidió el operador el 2026-10-31: «que el bot se asegure de
        que lo que entrega sí es lo que está en el PDF». La hoja del encabezado
        de cada acta -- o la del graduado -- se lee otra vez con la IA, que
        cobra por página (del orden de un dólar por mil), y cada campo se
        decide con ``decidir_con_la_ia``: lo que discrepa va a observaciones
        con las dos lecturas.
        """
        lector = self._relector_de_pago
        if lector is None:
            return
        # Las constancias también: su capa es la peor del libro (UPD3859800,
        # 1981-1983: «ESPERAN^ VIAM» por ESPERANZA VIANA).
        propias = [lectura for lectura in lecturas if not lectura.tramo.ceremonia]
        pendientes = [lectura for lectura in propias if lectura.texto_de_la_ia is None]
        # Cada hoja espera a la IA, no a la CPU: varias en vuelo, con el tope
        # global de turnos de la IA, y sólo el doble rasterizadas (2026-12-04).
        a_la_vez = hilos_que_esperan_turno(self._workers)
        hechas = 0

        def recoger(lectura: _Lectura, futuro: Future) -> None:
            nonlocal hechas
            aguardar(futuro, self._control)
            hechas += 1
            try:
                lectura.texto_de_la_ia = futuro.result().text or ""
            except Exception:  # noqa: BLE001 - se queda con lo del OCR
                logger.warning("la IA no pudo leer un acta", exc_info=True)
                return
            if lectura.acta.rotulo == ROTULO_DE_GRADO:
                lectura.textos.append((lectura.texto_de_la_ia, PESO_DE_LA_IA))
            self._report(
                ProgressEvent(
                    stage=Stage.VERIFYING,
                    done=hechas,
                    total=len(pendientes),
                    detail=f"comprobando con la IA {len(pendientes)} acta(s)",
                )
            )

        with hilos(a_la_vez) as lectores:
            vuelo: deque[tuple[_Lectura, Future]] = deque()
            for lectura in pendientes:
                self._control.check()
                pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
                try:
                    imagen, leer = self._imagen_para_la_ia(source, lectura, pagina, lector)
                except Exception:  # noqa: BLE001 - se queda con lo del OCR
                    logger.warning("no se pudo rasterizar la página %s", pagina, exc_info=True)
                    continue
                vuelo.append((lectura, lectores.submit(leer, imagen)))
                while len(vuelo) > 2 * a_la_vez:
                    recoger(*vuelo.popleft())
            while vuelo:
                recoger(*vuelo.popleft())
        self._leer_los_datos_con_la_ia(propias)
        for lectura in propias:
            # El acta colectiva no se cruza campo a campo: su nombre y su cédula
            # son los de cada graduado de la lista, no los de la hoja.
            if lectura.texto_de_la_ia and not lectura.colectiva:
                self._cruzar_con_la_ia(lectura)
        self._cedulas_con_zoom(source, [lectura for lectura in propias if not lectura.colectiva])

    def _cedulas_con_zoom(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """La cédula que ni la página entera ni la IA leyeron, buscada en su zona ampliada.

        La máquina de escribir la dejó a veces encima de «juramento», y leída
        con la hoja entera se pierde: «22.793.650» y «45.760.742» en UPD3859808
        (págs. 138 y 156, comprobadas en el papel). Se recorta la franja de
        «portador» a «juramento», se amplía y la lee la IA. Una página
        facturada por hoja, sólo para las que siguen sin cédula.
        """
        lector = self._relector_de_pago
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if lector is None or trozos_de is None or medida_de is None or self._manuscrito:
            return  # las actas manuscritas de 1924-1946 no llevan cédula
        sin_cedula = [
            lectura
            for lectura in lecturas
            if lectura.acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.acta.constancia
            and not lectura.acta.cedula
        ]
        for lectura in sin_cedula:
            self._control.check()
            pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
            try:
                banda = _banda_de_la_cedula(trozos_de(pagina), *medida_de(pagina))
                if banda is None:
                    continue
                texto = lector.read(source.render(pagina, banda, DPI_DE_LA_ZONA)).text or ""
            except Exception:  # noqa: BLE001 - se queda sin cédula, y lo dice
                logger.warning("no se pudo leer la zona de la cédula de la página %s", pagina, exc_info=True)
                continue
            cedula = cedula_leida(texto) or _cedula_suelta(texto) or cedula_del_renglon(texto, solo_tras_la_etiqueta=True)
            if cedula:
                lectura.acta = replace(lectura.acta, cedula=cedula)
                lectura.razonado.append(
                    "la cédula se leyó con la IA en su zona ampliada (la máquina la escribió "
                    "encima del texto impreso): revísela en el papel"
                )

    @property
    def _manuscrito(self) -> bool:
        """Si el libro que se lee es manuscrito y ya lo leyó entero la IA."""
        return bool(getattr(self, "_textos_de_la_ia", None))

    def _es_manuscrito(self, source: PageSource) -> bool:
        """Si el libro está escrito a mano: casi ninguna página trae en su capa las palabras de un acta impresa.

        Un acta a máquina o impresa, por mal escaneada que esté, deja en la capa
        «UNIVERSIDAD», «CIUDAD», «GRADO»… La letra a mano de 1924-1946 deja
        basura («•V- ) 'ñ (P i*!?»). Cuesta milésimas: es la capa.
        """
        total = source.page_count
        if total < PAGINAS_PARA_JUZGAR_LA_LETRA:
            return False
        impresas = 0
        for numero in range(1, total + 1):
            plano = unicodedata.normalize("NFD", self._capa(source, numero)).encode("ascii", "ignore").decode().upper()
            if sum(1 for palabra in _PALABRAS_DE_UN_ACTA_IMPRESA if palabra in plano) >= 2:
                impresas += 1
        return impresas < total * PARTE_IMPRESA_DE_UN_LIBRO_A_MAQUINA

    def _nombres_manuscritos(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """El nombre de cada acta manuscrita, confirmado entre tres lecturas o mandado a revisión.

        El acta lo escribe dos veces a mano -- arriba como título y en «del
        alumno …» --; si las dos coinciden y el diccionario conoce cada
        palabra, está confirmado. Si no, se lee una tercera vez el renglón de
        arriba, recortado y ampliado, y se vota (``voto_de_tres_lecturas``).
        Lo que no se confirma va a revisión con las tres lecturas: el operador
        pidió cero errores, y con letra de 1925 eso es no dar por seguro lo que
        no lo es (UPD3860000: «Espiulla», «Espinella», en el papel Espriella).
        Desde el 2026-11-28 las palabras en empate quedan sin confirmar
        (``palabras_sin_confirmar``) y el revisor de nombres las manda a la
        Revisión; antes el nombre se daba por bueno y sólo lo decía la nota.
        """
        if not self._manuscrito or self._relector_de_pago is None:
            return
        conocidas = nombres_conocidos()
        pendientes: list[tuple[_Lectura, str | None, str | None]] = []
        for lectura in lecturas:
            if lectura.tramo.ceremonia or lectura.acta.rotulo != ROTULO_DE_GRADO or not lectura.texto_de_la_ia:
                continue
            if lectura.colectiva:
                continue  # sus graduados son los de su lista, no un nombre por hoja
            # En el libro colectivo el acta no repite el nombre arriba, y lo que
            # hay arriba de su hoja es la cola de la anterior: se lee de su
            # frase, sin pagar el renglón ampliado (UPD3859802, 2026-11-12).
            arriba, del_texto = (None, None) if lectura.del_libro is not None else lecturas_del_nombre(lectura.texto_de_la_ia, conocidas)
            if not (arriba or del_texto):
                # El acta a mano de 1988-2012, que no repite el nombre arriba:
                # «… a la estudiante NURY VARELA ESCUDERO, portadora de la
                # cédula» en el texto que leyó la IA (UPD3859802 pág. 110,
                # 2026-11-12; se quedaba con la nota al margen «Post-grado»).
                leido = nombre_limpio(
                    leer_acta_de_grado([lectura.texto_de_la_ia]).nombre, lectura.acta.titulo, conocidas
                )
                # El nombre de pila en cursiva se lee mal en la página entera
                # («REARMÉN SIGRÍA» por CARMEN SOFÍA, pág. 1): si el diccionario
                # no confirma cada palabra, se relee la franja del medio
                # ampliada y se vota (el operador, 2026-11-13: «releer el
                # renglón del nombre»). Lo que no se confirma va a revisión.
                sin_confirmar: tuple[str, ...] = ()
                if leido and not all(clave(p) in conocidas for p in leido.split()):
                    ampliado = self._franja_del_nombre(source, lectura, leido)
                    voto = voto_de_tres_lecturas(None, leido, ampliado, conocidas)
                    if voto.nombre:
                        leido = nombre_limpio(voto.nombre, lectura.acta.titulo, conocidas) or leido
                    if voto.duda:
                        lectura.razonado.append(voto.duda)
                    sin_confirmar = voto.sin_confirmar
                    lectura.lecturas_del_manuscrito = voto.lecturas
                if leido and len(leido.split()) >= 2 and clave(leido) != clave(lectura.acta.nombre or ""):
                    if lectura.acta.nombre:
                        lectura.razonado.append(
                            f"el nombre: se leyó «{lectura.acta.nombre}» y la IA leyó en el acta manuscrita "
                            f"«{leido}»; se dejó lo de la IA: revíselo en el papel"
                        )
                    lectura.acta = replace(lectura.acta, nombre=leido)
                    lectura.nombre_dudoso = False
                if sin_confirmar and clave(leido or "") == clave(lectura.acta.nombre or ""):
                    # El empate de las lecturas va a la Revisión con ellas, no
                    # sólo a observaciones (2026-11-28).
                    lectura.nombre_dudoso = True
                    lectura.palabras_sin_confirmar = sin_confirmar
                continue
            # Las notas del voto general no valen aquí: éste decide el nombre.
            lectura.razonado = [
                r for r in lectura.razonado if not r.startswith(("el nombre:", "nombre dudoso"))
            ]
            if arriba and arriba == del_texto and all(clave(p) in conocidas for p in arriba.split()):
                lectura.acta = replace(lectura.acta, nombre=arriba)
                lectura.nombre_dudoso = False
                lectura.lecturas_del_manuscrito = (arriba,)
                continue
            pendientes.append((lectura, arriba, del_texto))
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo = [
                (lectura, arriba, del_texto, proveedor.submit(self._renglon_del_nombre, source, lectura, arriba or del_texto))
                for lectura, arriba, del_texto in pendientes
            ]
            for hechas, (lectura, arriba, del_texto, futuro) in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    ampliado, renglon = futuro.result()
                except Exception:  # noqa: BLE001 - se vota con las dos que hay
                    logger.warning("no se pudo leer ampliado el nombre de un acta", exc_info=True)
                    ampliado, renglon = None, ""
                voto = voto_de_tres_lecturas(arriba, del_texto, ampliado, conocidas)
                if voto.nombre:
                    lectura.acta = replace(lectura.acta, nombre=voto.nombre)
                # Este voto decide el nombre: lo que deja en empate va a la
                # Revisión con las tres lecturas -- también al juez que mira la
                # franja --, no sólo a observaciones (2026-11-28).
                lectura.nombre_dudoso = bool(voto.sin_confirmar)
                lectura.palabras_sin_confirmar = voto.sin_confirmar
                lectura.lecturas_del_manuscrito = voto.lecturas
                if voto.duda:
                    lectura.razonado.append(voto.duda)
                # El renglón ya pagado dice también cuál preparatorio fue.
                self._con_el_ordinal_del_renglon(lectura, renglon)
                self._report(
                    ProgressEvent(
                        stage=Stage.VERIFYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"confirmando el nombre de {len(vuelo)} acta(s) manuscrita(s)",
                    )
                )

    def _fechas_manuscritas(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """La fecha de un acta manuscrita que la página entera no dejó leer, en sus renglones ampliados.

        «a ter de Septiembre de 1935», «a parte de setiembre» (UPD3859999): el
        día escrito a mano no se entiende a página entera. Se leen ampliados
        los primeros renglones del acta, sólo de las que siguen sin fecha; si
        tampoco así, queda N/A: no se inventa el día.
        """
        if self._relector_de_pago is None:
            return
        # Las del libro colectivo no: empiezan a mitad de hoja, y los renglones
        # de arriba son la cola de la anterior; se pagaría para leer su fecha.
        sin_fecha = [
            lectura
            for lectura in lecturas
            if not lectura.tramo.ceremonia
            and lectura.acta.rotulo == ROTULO_DE_GRADO
            and lectura.acta.fecha is None
            and lectura.del_libro is None
        ]
        for lectura in sin_fecha:
            # El formulario impreso llenado a mano también (2026-12-10): el día y
            # el año se leyeron y el mes no -- «a los 23 días del mes de 16 de
            # 1958», UPD3859688 hoja 27 --, y el libro no es de los manuscritos.
            medias = next(
                (m for texto, _peso in lectura.textos if texto and (m := fecha_a_medias(texto)) is not None), None
            )
            if not self._manuscrito and medias is None:
                continue
            self._control.check()
            fecha = self._fecha_ampliada(source, lectura)
            if fecha is None:
                continue
            if medias is not None and (fecha.day, fecha.year) != (medias.dia, medias.anio):
                # Dos fuentes: lo que ya se leyó en la hoja y la relectura ampliada.
                lectura.razonado.append(
                    f"la fecha: la relectura ampliada de sus renglones lee {fecha:%d-%m-%Y}, que no casa con el día "
                    f"{medias.dia} y el año {medias.anio} que leyó la hoja entera: revísela en el papel"
                )
                continue
            lectura.acta = replace(lectura.acta, fecha=fecha)
            lectura.fecha_de_la_relectura = True
            lectura.razonado.append(
                f"la fecha {fecha:%d-%m-%Y}: el mes se leyó en los renglones ampliados del acta (a página entera "
                f"se leía «{medias.mes_leido}»), y el día y el año los dicen también las lecturas de la hoja entera"
                if medias is not None
                else "la fecha se leyó en los renglones ampliados del acta (a página entera no se entendía): "
                "revísela en el papel"
            )

    def _fecha_ampliada(self, source: PageSource, lectura: _Lectura) -> date | None:
        """La fecha del acta manuscrita leída en sus renglones ampliados; ``None`` si tampoco así se lee.

        Arriba, y si ahí no está, abajo con la hoja girada (``RENGLONES_DE_LA_FECHA``):
        una página pagada por renglón leído.
        """
        pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
        for banda, girar in RENGLONES_DE_LA_FECHA:
            try:
                texto = self._relector_de_pago.read(_renglon(source, pagina, banda, DPI_DEL_RENGLON_DEL_NOMBRE, girar)).text or ""
            except Exception:  # noqa: BLE001 - se queda sin fecha, y lo dice
                logger.warning("no se pudo leer ampliada la fecha de la página %s", pagina, exc_info=True)
                return None
            fecha = fecha_de_grado(texto)
            if fecha is not None:
                return fecha
        return None

    def _fechas_fuera_del_orden(self, source: PageSource, lecturas: list[_Lectura], documento: str = "") -> None:
        """La fecha manuscrita que no casa con el orden del libro, releída ampliada: se cambia sólo si la relectura lo confirma.

        La fecha que la IA leyó a página entera puede estar presente y mal: un
        mes o un día cambiados -- el 21-08-1926 entre el 20 y el 25 de marzo de
        1926 -- no los corregía nadie (``_los_examenes`` corrige sólo el año a
        dos o más de las vecinas). Si cae fuera de las de su anterior y su
        siguiente (``fecha_fuera_del_orden``), se leen ampliados sus renglones,
        como ``_fechas_manuscritas``: una página pagada por acta así.

        * Si la relectura lee otra fecha y ésa casa con el libro, se cambia, y
          se dice.
        * Si no -- lee la misma, otra que tampoco casa, o nada --, la fecha se
          deja como se leyó y va a la Revisión (``FECHA_FUERA_DEL_ORDEN`` en
          observaciones): el libro puede ir de verdad fuera de orden, y el
          mismo motor sobre otro recorte no es una segunda opinión.

        La holgura del orden es la que aprendió el modelo de series para ese
        libro, si hay uno adoptado (2026-11-28, ``_holgura_del_libro``); sin él,
        la de siempre. Cambia qué fechas se releen, no lo que se cambia: eso
        sigue pidiendo la relectura que lo confirme.
        """
        if not self._manuscrito or self._relector_de_pago is None:
            return
        holgura, aprendida = _holgura_del_libro(documento)
        posiciones = [
            indice
            for indice, lectura in enumerate(lecturas)
            if not lectura.tramo.ceremonia
            and lectura.acta.rotulo == ROTULO_DE_GRADO
            and lectura.del_libro is None
            and not lectura.colectiva
        ]
        fechas = [lecturas[indice].acta.fecha for indice in posiciones]
        fuera = [
            (orden, *_vecinas_con_fecha(fechas, orden))
            for orden in range(len(fechas))
            if fecha_fuera_del_orden(fechas[orden], *_vecinas_con_fecha(fechas, orden), holgura)
        ]
        for hechas, (orden, anterior, siguiente) in enumerate(fuera, start=1):
            self._control.check()
            lectura = lecturas[posiciones[orden]]
            leida = lectura.acta.fecha
            # La que ya salió de los renglones ampliados no se paga otra vez: diría lo mismo.
            releida = leida if lectura.fecha_de_la_relectura else self._fecha_ampliada(source, lectura)
            entre = f"entre el {anterior:%d-%m-%Y} y el {siguiente:%d-%m-%Y} de las actas vecinas"
            if aprendida:
                entre += f", con {aprendida}"
            if releida is not None and releida != leida and casa_con_el_orden(releida, anterior, siguiente, holgura):
                lectura.acta = replace(lectura.acta, fecha=releida)
                lectura.fecha_de_la_relectura = True
                lectura.razonado.append(
                    f"la fecha: a página entera se leyó {leida:%d-%m-%Y}, que no casa con el orden del libro "
                    f"({entre}); la relectura ampliada de sus renglones lee {releida:%d-%m-%Y}, que sí casa, "
                    "y se dejó ésa"
                )
            else:
                dijo = (
                    "no la leyó"
                    if releida is None
                    else "leyó la misma"
                    if releida == leida
                    else f"leyó {releida:%d-%m-%Y}, que tampoco casa"
                )
                lectura.razonado.append(
                    f"{FECHA_FUERA_DEL_ORDEN}: se leyó {leida:%d-%m-%Y} {entre}, y la relectura ampliada {dijo}; "
                    "se dejó como se leyó: revísela en el papel"
                )
            self._report(
                ProgressEvent(
                    stage=Stage.VERIFYING,
                    done=hechas,
                    total=len(fuera),
                    detail=f"releyendo {len(fuera)} fecha(s) que no casan con el orden del libro",
                )
            )

    def _releer_los_nombres_dudosos(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """El nombre en que el OCR y la IA no coinciden, releído en su franja ampliada y votado.

        Lo eligió el operador el 2026-11-13 ante la pág. 1 de UPD3859802: la IA
        leyó «REARMÉN SIGRÍA MENDOZA MORENO» por CARMEN SOFÍA. Sólo con «OCR +
        IA», sólo si las lecturas discreparon en el nombre y el diccionario no
        conoce sus nombres de pila: donde coinciden -- las actas a máquina -- no
        se gasta nada. Una página pagada por acta releída; lo que el voto no
        confirma va a revisión con las lecturas.
        """
        if self._relector_de_pago is None:
            return
        conocidas = nombres_conocidos()
        for lectura in lecturas:
            acta = lectura.acta
            if lectura.tramo.ceremonia or acta.rotulo != ROTULO_DE_GRADO or lectura.colectiva or not acta.nombre:
                continue
            discreparon = any(r.startswith("el nombre:") for r in lectura.razonado)
            de_pila = [clave(p) for p in acta.nombre.split()[:2]]
            if not discreparon or all(p in conocidas for p in de_pila):
                continue
            ampliado = self._franja_del_nombre(source, lectura, acta.nombre)
            if not ampliado:
                continue
            # Si los nombres de pila no se parecen entre las dos lecturas y el
            # diccionario no conoce ninguno, no se adivina: «REARMÉN SIGRÍA»,
            # «KARMAN SIGIA» y el papel dice CARMEN SOFÍA. Va a revisión con las
            # lecturas; los apellidos, que coinciden, se quedan.
            pila_ampliada = [clave(p) for p in ampliado.split()[:2]]
            if not any(p in conocidas for p in pila_ampliada) and any(
                difflib.SequenceMatcher(None, a, b).ratio() < PARECIDO_DE_LOS_NOMBRES_DE_PILA
                for a, b in zip(de_pila, pila_ampliada, strict=False)
            ):
                lectura.razonado.append(
                    f"los nombres de pila no se confirmaron: la página leyó «{acta.nombre}» y su franja ampliada "
                    f"«{ampliado}»; la letra a mano no se deja leer con certeza: revíselo en el papel"
                )
                lectura.nombre_dudoso = True
                continue
            voto = voto_de_tres_lecturas(None, acta.nombre, ampliado, conocidas)
            votado = nombre_limpio(voto.nombre, acta.titulo, conocidas) if voto.nombre else None
            if votado and clave(votado) != clave(acta.nombre):
                lectura.razonado.append(
                    f"el nombre: la página dio «{acta.nombre}» y su franja ampliada «{ampliado}»; se votó «{votado}»"
                )
                lectura.acta = replace(acta, nombre=votado)
            if voto.duda:
                lectura.razonado.append(voto.duda)
                # Lo que el voto no confirma va de verdad a la Revisión, con las
                # dos lecturas: hasta el 2026-11-28 sólo lo decía la nota.
                lectura.nombre_dudoso = True
                lectura.palabras_sin_confirmar = voto.sin_confirmar
                lectura.lecturas_del_manuscrito = voto.lecturas

    def _revisar_los_nombres(self, source: PageSource, lecturas: list[_Lectura], paginas: Sequence[str] = ()) -> None:
        """El nombre de cada graduado, con el revisor de nombres común a todas las habilidades.

        El operador, 2026-11-17: «centralizarlas y conectarlas a todas las
        habilidades». El voto ya lo hizo el acta (``consenso``, con sus pesos y
        sus relecturas): el revisor común lo recibe votado y pone lo demás. La
        IA mira la franja del graduado -- del 20 al 70 % de su hoja, donde va
        «al estudiante … portador»; en el examen manuscrito, del 0 al 40 %, con
        el nombre de arriba y «del alumno …» (2026-11-28) -- con todas sus
        lecturas y los candidatos del padrón al lado, a todos los graduados, y
        sólo se acepta una corrección de letras o una elección entre lecturas.
        Lo que no se confirma va a la cola de Revisión, que hasta hoy no recibía
        las dudas del nombre del acta, sólo sus observaciones.

        Los candidatos salen también del padrón del propio libro (2026-11-28,
        ``personas_del_libro``): su lista impresa, sus actas colectivas y los
        graduados de sus actas ya confirmados. Y lo que el operador ya dio para
        una cédula manda, como en las demás habilidades.
        """
        from ..domain.historia_medicina import NombreVotado
        from ..domain.padron import IndiceDelPadron
        from .revisor_de_nombres import A_REVISION, PorRevisar, revisar_los_nombres

        graduados = [
            (indice, lectura)
            for indice, lectura in enumerate(lecturas)
            if lectura.acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.colectiva
            and not lectura.varios_alumnos
            and lectura.acta.nombre
        ]
        colectivas = [(indice, lectura) for indice, lectura in enumerate(lecturas) if lectura.colectiva and lectura.graduados]
        if not graduados and not colectivas:
            return
        # El padrón de la Universidad y el del propio libro (2026-11-28).
        padron = IndiceDelPadron([*getattr(self._padron, "personas", []), *personas_del_libro(lecturas, paginas)])
        conocidas = nombres_conocidos() | padron.palabras
        personas = []
        for indice, lectura in graduados:
            acta = lectura.acta
            pagina = lectura.tramo.desde + (acta.pagina or 1) - 1
            lecturas_del_nombre = [
                acta.nombre,
                # Del manuscrito, sus tres lecturas -- arriba, en el texto,
                # ampliada --: el juez las ve todas (2026-11-28).
                *lectura.lecturas_del_manuscrito,
                lectura.nombre_leido,
                *(zona_del_nombre(texto, titulo=acta.titulo, conocidas=conocidas) for texto, _peso in lectura.textos),
            ]
            # Lo que el voto del acta no confirmó, palabra por palabra: del
            # manuscrito, las que quedaron en empate entre sus tres lecturas.
            sin_confirmar = (
                (lectura.palabras_sin_confirmar or tuple(palabras_de(acta.nombre))) if lectura.nombre_dudoso else ()
            )
            # El examen manuscrito lleva el nombre arriba y en «del alumno …»:
            # el juez mira del 0 al 40 % de la hoja, no la franja del graduado.
            franja = FRANJA_DEL_EXAMEN if acta.examen is not None else FRANJA_DEL_GRADUADO
            personas.append(
                PorRevisar(
                    indice,
                    [nombre for nombre in lecturas_del_nombre if nombre],
                    cedula=acta.cedula,
                    imagen=(lambda pagina=pagina, franja=franja: self._franja_para_mirar(source, pagina, franja)),
                    pagina=pagina,
                    votado=NombreVotado(acta.nombre, lectura.nombre_leido or acta.nombre, sin_confirmar),
                    origen=en_el_libro(indice),
                )
            )
        # Las actas colectivas: cada graduado de su lista, mirado en la hoja del
        # acta que lo nombra. Hasta hoy su nombre no tenía ningún control.
        for indice, lectura in colectivas:
            for graduado in lectura.graduados:
                if not graduado.nombre:
                    continue
                pagina = self._hoja_del_graduado(lectura, graduado)
                personas.append(
                    PorRevisar(
                        (indice, graduado.orden),
                        [graduado.nombre],
                        cedula=graduado.cedula,
                        imagen=(lambda pagina=pagina: self._hoja_para_mirar(source, pagina)),
                        pagina=pagina,
                        origen=en_el_libro((indice, graduado.orden)),
                    )
                )
        if not personas:
            return
        self._report(
            ProgressEvent(stage=Stage.VERIFYING, detail=f"asegurando el nombre de {len(personas)} graduado(s)")
        )
        def avance(que: str, hechos: int, total: int) -> None:
            # Por dónde va, para que la pantalla no se quede en «425 de 425»
            # la media hora que tarda un libro colectivo (2026-11-28).
            self._report(
                ProgressEvent(
                    stage=Stage.VERIFYING, detail=f"asegurando el nombre: {que} {hechos} de {total} graduado(s)",
                    done=hechos, total=total,
                )
            )

        # El nombre de pila se juzga con los nombres de siempre y los del padrón
        # de la Universidad, no con los del propio libro: ahí entra lo que el
        # bot leyó de cada acta, y «<LEIDO>» se daba por conocido a sí mismo
        # (UPD3859683 hoja 228, 2026-12-04). Con ellos también se repara el
        # apellido deformado en su «z» final, «FERNANDER» (2026-12-11).
        de_pila_conocidos = nombres_conocidos() | IndiceDelPadron(list(getattr(self._padron, "personas", []) or [])).palabras
        del_padron = frozenset(de_pila_conocidos - nombres_conocidos())
        for _indice, lectura in graduados:
            lectura.palabras_del_padron = del_padron
        revisados = revisar_los_nombres(
            personas, conocidas=conocidas, padron=padron, juez=self._juez_del_nombre, control=self._control,
            avance=avance, vocabulario=de_pila_conocidos,
        )
        segunda = self._el_mismo_alumno_en_el_libro(
            personas, revisados, conocidas, avance, lecturas, de_pila_conocidos=de_pila_conocidos
        )
        revisados.update(segunda)
        for de_quien, revisado in revisados.items():
            if isinstance(de_quien, tuple):
                self._con_el_graduado_revisado(lecturas[de_quien[0]], de_quien[1], revisado)
                self._nombres_revisados[de_quien] = revisado
                continue
            indice = de_quien
            lectura = lecturas[indice]
            acta = lectura.acta
            if revisado.nombre and revisado.nombre != acta.nombre and _la_correccion_deja_un_nombre(
                revisado.nombre, acta, conocidas
            ):
                # Lo que puso la segunda vuelta dice de dónde salió: el libro
                # no es la IA mirando la hoja.
                de_donde = (
                    revisado.motivo
                    if revisado.motivo and (de_quien in segunda or revisado.motivo.startswith(APELLIDO_REPARADO))
                    else f"la IA, mirando la hoja, leyó «{revisado.nombre}»"
                )
                lectura.razonado.append(f"el nombre: {de_donde}; se había leído «{acta.nombre}»")
                lectura.acta = replace(acta, nombre=revisado.nombre)
            elif revisado.nombre and revisado.nombre != acta.nombre:
                # «VICTOR GUENERO R» por «VICTOR GUERRERO», que leyeron el OCR y
                # la frase del acta: limpio queda «VICTOR», que no es un nombre,
                # y el PDF salía genérico (UPD3859689 hoja 10, 2026-12-03).
                lectura.razonado.append(
                    f"el nombre: la IA, mirando la hoja, leyó «{revisado.nombre}», que no queda como nombre; "
                    f"se dejó «{acta.nombre}»: revíselo en el papel"
                )
            if revisado.estado == A_REVISION:
                lectura.nombre_dudoso = True
            elif revisado.por_la_ia:
                # La IA, mirando el papel, lo confirmó: ya no es un nombre dudoso.
                lectura.nombre_dudoso = False
                lectura.razonado = [r for r in lectura.razonado if not r.startswith("nombre dudoso")]
            lectura.revision_del_nombre = revisado.detalle
            if str(revisado.motivo or "").startswith("el nombre que dio el operador"):
                lectura.nombre_mirado = True
            elif revisado.preguntado_a_la_ia:
                lectura.nombre_mirado = revisado.por_la_ia
            self._nombres_revisados[indice + 1] = revisado
            self._con_lo_leido_en_el_renglon_del_formato(source, lectura, revisado)

    def _el_mismo_alumno_en_el_libro(
        self, personas, revisados, conocidas, avance, lecturas=(), *, de_pila_conocidos=None
    ) -> dict:
        """El nombre que quedó en duda con el de pila ilegible, con el mismo alumno de las otras actas del libro.

        El operador, 2026-12-04, con «191_<LEIDO> - SEGUNDO PREPARATORIO»
        (UPD3859683 hoja 228): «la IA coloca mal el nombre; allí se ve decir
        <NOMBRE>». La cursiva parte el nombre en dos renglones -- como «Ma-/teo
        J. de la Barrionuevo» -- y las dos lecturas dijeron otro nombre de
        pila y el apellido con una letra de menos («ISFATEZ … BARRIONEVO»). El
        padrón del libro sólo da candidatos del mismo estudiante por palabras
        bien escritas, y aquí no quedaba ninguna: la IA miró sin candidatos y
        contestó NINGUNO. El mismo alumno, en sus otros preparatorios, quedó
        confirmado.

        Cuando el libro ya está revisado, lo dudoso cuyo nombre de pila no es un
        nombre conocido:

        1. **Vuelve a la IA** con los confirmados del libro que traen sus
           apellidos al lado (``con_sus_apellidos``). Lo que ella lee mirando la
           hoja manda. Una pregunta más, sólo por nombre dudoso con candidatos.
        2. **Si el nombre de pila sigue sin leerse**, el libro elige, con la
           regla del margen mínimo (el operador, 2026-12-01): un ancla fuerte
           -- los apellidos --, unicidad y el orden del libro. Sólo si **un solo
           alumno** confirmado trae esos apellidos en actas de esos años
           (``ANIOS_DE_UN_MISMO_ALUMNO``); con dos, nada. Medido en la hoja 228:
           el modelo mediano de Mistral, con los candidatos delante, contestó
           «J DE LA BARRIONEVO»; la «Mi» cursiva no la ve. El PDF lleva ese nombre
           y la fila **sigue en Revisión** diciendo de dónde salió.

        Lo dudoso es lo que quedó en duda **y** lo que la IA miró sin poder
        leerlo: la hoja 228 quedó «confirmado» por el voto con la IA contestando
        «NINGUNO» (una negativa no cuenta como mirada), y la duda se la ponía
        después la fila. Eso tampoco es referencia del libro para nadie. El
        nombre de pila se juzga con ``de_pila_conocidos`` -- los nombres de
        siempre y el padrón de la Universidad --, no con lo que el bot leyó en
        el propio libro, donde «<LEIDO>» se daba por conocido a sí mismo.
        """
        from ..domain.historia_medicina import mismo_estudiante
        from ..domain.padron import IndiceDelPadron, Persona, nombre_de_persona
        from ..domain.revision_de_nombres import es_una_negativa
        from .revisor_de_nombres import (
            A_REVISION,
            CONFIRMADO,
            SIN_DATO,
            revisar_los_nombres,
        )

        def mirada_sin_leer(revisado) -> bool:
            # La IA miró y no lo leyó. Su negativa («NINGUNO») no cuenta como
            # mirada -- ``preguntado_a_la_ia`` queda en falso --, pero queda
            # dicha en ``de_la_ia``.
            dijo_que_no = revisado.de_la_ia is not None and es_una_negativa(revisado.de_la_ia)
            return not revisado.por_la_ia and (revisado.preguntado_a_la_ia or dijo_que_no)

        documentos: dict[str, object] = {}
        confirmadas = []
        for de_quien, revisado in revisados.items():
            referencia = revisado.por_la_ia or (revisado.estado == CONFIRMADO and not mirada_sin_leer(revisado))
            if referencia and (nombre := nombre_de_persona(revisado.nombre)):
                documentos[en_el_libro(de_quien)] = de_quien
                confirmadas.append(Persona(nombre, None, DE_UN_ACTA_DEL_LIBRO, en_el_libro(de_quien)))
        del_libro = IndiceDelPadron(confirmadas)
        if not len(del_libro):
            return {}
        conocidos = conocidas if de_pila_conocidos is None else de_pila_conocidos

        def ilegible(nombre: str | None) -> bool:
            de_pila = next(iter(palabras_de(nombre)), None)
            # El nombre de pila que se leyó como un nombre: quien trae esos
            # apellidos es otro alumno, no el de esta hoja.
            return de_pila is not None and de_pila not in conocidos

        def en_duda(revisado) -> bool:
            return revisado.estado == A_REVISION or (revisado.estado != SIN_DATO and mirada_sin_leer(revisado))

        dudosas = [
            persona
            for persona in personas
            if not isinstance(persona.clave, tuple)
            and (revisado := revisados.get(persona.clave)) is not None
            and en_duda(revisado)
            and ilegible(revisado.nombre)
            and del_libro.con_sus_apellidos(revisado.nombre)
        ]
        if not dudosas:
            return {}
        mirados = {}
        if self._juez_del_nombre is not None:
            segunda = revisar_los_nombres(
                dudosas, conocidas=conocidas, padron=del_libro, juez=self._juez_del_nombre, control=self._control,
                avance=avance, por_los_apellidos=True,
            )
            for de_quien, revisado in segunda.items():
                # Sólo si leyó un nombre de pila, que es lo que se le preguntó:
                # con los candidatos delante contestó «J DE LA BARRIONEVO», una
                # inicial y los apellidos.
                de_pila = next(iter(palabras_de(revisado.nombre)), "")
                if revisado.por_la_ia and len(de_pila) >= LETRAS_DE_UN_NOMBRE_DE_PILA:
                    candidatos = " / ".join(f"«{candidato}»" for candidato in revisado.candidatos)
                    mirados[de_quien] = replace(
                        revisado,
                        motivo=f"el mismo alumno en otra acta del libro ({candidatos}): la IA, mirando la hoja, "
                        f"leyó «{revisado.de_la_ia}»",
                    )

        def anio(de_quien: object) -> int | None:
            indice = de_quien[0] if isinstance(de_quien, tuple) else de_quien
            if not isinstance(indice, int) or not 0 <= indice < len(lecturas):
                return None
            fecha = getattr(lecturas[indice].acta, "fecha", None)
            return getattr(fecha, "year", None)

        for persona in dudosas:
            # Lo que la IA ya leyó mirando la hoja no lo pisa el libro.
            if persona.clave in mirados:
                continue
            actual = revisados[persona.clave]
            suyo = anio(persona.clave)
            if suyo is None or not ilegible(actual.nombre):
                continue
            # Una persona por estudiante (``con_sus_apellidos``), y de ellas las
            # que tienen alguna acta del libro en esos años.
            cerca = [
                candidata
                for candidata in del_libro.con_sus_apellidos(actual.nombre, len(del_libro))
                if any(
                    otra.nombre == candidata.nombre or mismo_estudiante(otra.nombre, candidata.nombre)
                    for otra in confirmadas
                    if (otro := anio(documentos[otra.documento])) is not None
                    and abs(otro - suyo) <= ANIOS_DE_UN_MISMO_ALUMNO
                )
            ]
            if len(cerca) != 1:
                continue
            elegido = cerca[0].nombre
            mirados[persona.clave] = replace(
                actual,
                estado=A_REVISION,
                nombre=elegido,
                candidatos=tuple(candidata.nombre for candidata in del_libro.con_sus_apellidos(actual.nombre)),
                motivo=(
                    f"el nombre de pila no se lee («{actual.nombre}»); el libro tiene un solo alumno con esos "
                    f"apellidos en esos años, «{elegido}», en sus otras actas: revíselo en el papel"
                ),
            )
        return mirados

    def _con_lo_leido_en_el_renglon_del_formato(self, source: PageSource, lectura: _Lectura, revisado) -> None:
        """En el formato que dice dónde va el nombre, lo que la IA leyó en ese renglón manda.

        El operador, 2026-12-01, con la Forma F3-19: «asegúrate que absolutamente
        siempre este formato venga con su nombre, porque lo tiene y ya sabes la
        posición: obliga al bot». La IA mira el renglón de «del Alumno ____»
        (``_renglon_del_formato``), pero su respuesta sólo se aceptaba si se
        parecía a lo leído, y lo leído en esas hojas sale a veces de otra parte
        -- «QUE LO ACREDITA COMO TAL», del pie del formulario --: el nombre
        bien leído en su renglón se perdía. Aquí manda el renglón. Lo leyó una
        sola fuente, así que la fila va a la Revisión de nombres.
        """
        from ..domain.revision_de_nombres import (
            A_REVISION,
            ESTADO_DE_LA_FILA,
            dice_lo_mismo,
            es_una_negativa,
            palabras,
        )

        respuesta = revisado.de_la_ia
        if revisado.por_la_ia or not respuesta or es_una_negativa(respuesta):
            return
        en_el_renglon = " ".join(palabras(respuesta))
        acta = lectura.acta
        if not es_nombre_de_persona(en_el_renglon) or dice_lo_mismo(en_el_renglon, acta.nombre):
            return
        pagina = lectura.tramo.desde + (acta.pagina or 1) - 1
        if self._renglon_del_formato(source, pagina) is None:
            return
        lectura.razonado.append(
            f"el nombre: la IA leyó «{en_el_renglon}» en el renglón del alumno del formato; "
            f"las lecturas de la hoja decían «{acta.nombre}»: revíselo en el papel"
        )
        lectura.acta = replace(acta, nombre=en_el_renglon)
        lectura.nombre_mirado = True
        lectura.nombre_obligatorio = en_el_renglon
        lectura.revision_del_nombre = {
            **(lectura.revision_del_nombre or {}),
            "estado": ESTADO_DE_LA_FILA[A_REVISION],
            "motivo": f"la IA leyó «{en_el_renglon}» en el renglón del alumno; las lecturas de la hoja decían «{acta.nombre}»",
        }

    def _releer_las_colectivas(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """El acta colectiva o de varios alumnos cuya capa del escáner está sucia, leída por la IA: su lista no se lee en la capa.

        UPD3859700 (2026-12-02): el acta de 1962 «de los alumnos que finalizaron
        su Internado … señores:» traía en la capa «3FRAIM FRANGIGCO GEBAGTlAN
        PEREE», y el «ACTA DE GRADO COLECTIVO» su tabla de notas revuelta. Sólo
        la hoja donde empieza el acta, sólo con «OCR + IA», y sólo si la capa
        está sucia y no dejó leer a sus alumnos: una página pagada por acta.
        """
        if self._relector_de_pago is None:
            return
        pendientes: dict[int, _Lectura] = {}
        for lectura in lecturas:
            if (
                lectura.acta.rotulo != ROTULO_DE_GRADO
                or lectura.tramo.ceremonia
                or lectura.colectiva
                or lectura.texto_de_la_ia
                or lectura.del_libro is not None
            ):
                continue
            textos = [texto for texto, _peso in lectura.textos]
            junto = " ".join(textos)
            plano = _plano_del_texto(junto)
            # El acta de varios estudiantes, siempre: de la capa del escáner sus
            # nombres salen partidos -- «CARRILLO CFFL BALLERO GONZA LO» (pág. 110)
            # -- y el primero nombra el PDF. También el «ACTA DE GRADO COLECTIVO»
            # con su tabla de notas, que la capa revuelve a dos columnas.
            de_varios = (
                any(alumnos_de_varios(texto) for texto in textos)
                or _DE_VARIOS_EN_LA_CAPA.search(plano)
                or (_LOS_ALUMNOS_EN_PLURAL.search(plano) and len(graduados_de_la_lista(junto)) >= 2)
                or (es_de_ceremonia_colectiva(junto) and len(alumnos_de_la_tabla_de_notas(junto)) >= 2)
            )
            if de_varios or (capa_sucia(junto) and _LOS_ALUMNOS_EN_PLURAL.search(plano)):
                pendientes[lectura.tramo.desde + (lectura.acta.pagina or 1) - 1] = lectura
        if not pendientes:
            return
        for hoja, texto in self._leer_el_libro_con_la_ia(source, 0, solo=sorted(pendientes)).items():
            if texto.strip():
                self._textos_de_la_ia[hoja] = texto
                pendientes[hoja].texto_de_la_ia = texto
                pendientes[hoja].textos.insert(0, (texto, PESO_DE_LA_IA))

    def _el_nombre_junto_a_alumno(self, lecturas: list[_Lectura]) -> None:
        """En el acta de un solo alumno, el nombre que va al lado de la palabra «alumno» manda sobre uno que no se le parece.

        El operador, 2026-12-02: «al lado de la palabra alumno en las actas, la
        mayoría de las veces siempre está el nombre del estudiante». La hoja 42
        de UPD3859700 dice «…del Alumno Andres B. Lopez A.» y el voto se
        quedaba con «FACUIFACI CIE MECLLCINA», el membrete leído arriba. Si el
        nombre elegido no comparte ni una palabra con el de al lado de «alumno»,
        se toma el de «alumno», y la fila va a la Revisión de nombres. Lo que la
        IA o el operador ya confirmaron mirando el papel no se toca.
        """
        conocidas = nombres_conocidos()
        for lectura in lecturas:
            if (
                lectura.acta.rotulo != ROTULO_DE_GRADO
                or lectura.tramo.ceremonia
                or lectura.colectiva
                or lectura.varios_alumnos
                or lectura.acta.constancia
                or lectura.nombre_mirado
                or not _es_de_un_solo_alumno(lectura)
            ):
                continue
            # Sólo en la hoja donde empieza el acta: en el «ACTA DE GRADO
            # COLECTIVO» de 1963 cada hoja nombra a otro alumno (UPD3859700 págs. 46-48).
            junto = nombre_de_la_frase_del_acta(
                [texto for texto, _peso in lectura.textos] + [self._textos_de_la_ia.get(lectura.tramo.desde, "")]
            )
            elegido = lectura.acta.nombre
            if not junto or not elegido or palabras_en_comun(junto, elegido) > 0:
                continue
            # Sólo se cambia lo que no tiene ni un nombre ni un apellido conocido
            # -- «FACUIFACI CIE MECLLCINA» --, por uno de «alumno» que sí lo tiene:
            # «PEDRO RUIZ VELA», que eligió la IA, se queda; «ANTES
            # MENCIONADO» nunca entra.
            if any(palabra in conocidas for palabra in clave(elegido).split()) or not any(
                palabra in conocidas for palabra in clave(junto).split()
            ):
                continue
            lectura.razonado.append(
                f"el nombre: al lado de «alumno» el acta dice «{junto}» y se había leído «{elegido}», que no se le "
                "parece; se tomó el de «alumno»: revíselo en el papel"
            )
            lectura.acta = replace(lectura.acta, nombre=junto)
            lectura.nombre_dudoso = True
            lectura.lecturas_del_manuscrito = tuple(dict.fromkeys((*lectura.lecturas_del_manuscrito, junto, elegido)))

    def _el_nombre_obligatorio(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """El acta de grado lleva su nombre: si ninguna lectura lo trajo, se busca a propósito.

        El operador, 2026-12-01: «que el bot sepa cuándo un documento está
        dedicado a un solo estudiante y cuándo no… y cuando sepa que está el
        nombre, que se obligue». Y el 2026-12-03: «no necesito nombres
        genéricos». Toda acta de grado o de examen que no sea de varios se
        busca: la que nombra a su alumno en singular («del Alumno», «al
        estudiante», ``habla_de_un_solo_alumno``) y también la que no se
        reconoce como tal, que sin nombre saldría con un PDF genérico. La
        ceremonia, el acta colectiva y la constancia no.

        * Con la IA, ella mira el renglón del nombre -- el que marca el rótulo
          impreso del formato, o la franja -- y lo lee.
        * Si no hay manera, se dice: el acta va a la Revisión sin nombre.

        Lo que sale de aquí nombra el PDF y va siempre a la Revisión: lo leyó
        una sola fuente. Ningún inventario del cliente sirve de referencia
        (el operador, 2026-12-01).
        """
        from ..domain.revision_de_nombres import (
            A_REVISION,
            ESTADO_DE_LA_FILA,
            es_una_negativa,
            palabras,
        )
        from .control import Cancelled

        sin_nombre = [
            lectura
            for lectura in lecturas
            if lectura.acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.colectiva
            and not lectura.acta.constancia
            and not lectura.varios_alumnos
            and not es_nombre_con_iniciales(lectura.acta.nombre)
            # También la que no se reconoce como de un solo alumno: sin nombre,
            # su PDF sería genérico (el operador, 2026-12-03: «no necesito
            # nombres genéricos»).
        ]
        for lectura in sin_nombre:
            self._control.check()
            acta = lectura.acta
            pagina = lectura.tramo.desde + (acta.pagina or 1) - 1
            nombre, respuesta = None, None
            # Primero, gratis: la frase del acta en todo lo que ya se leyó de la
            # hoja -- «…del Alumno Andres F. Lopez Mora. Presidió el
            # acto…» -- aunque el voto se quedara con otra cosa (el operador,
            # 2026-12-02: «no tomas el nombre del acta aun así existiendo»).
            de_la_frase = nombre_de_la_frase_del_acta(
                [texto for texto, _peso in lectura.textos] + [self._textos_de_la_ia.get(lectura.tramo.desde, "")]
            )
            de_quien = "acta de un solo alumno" if _es_de_un_solo_alumno(lectura) else "acta de grado"
            if de_la_frase and not con_alguna_palabra_conocida(de_la_frase):
                # Lo que sigue a «del alumno» en una hoja a mano leída sin la IA:
                # el formulario mal leído, no un nombre (2026-12-10).
                lectura.razonado.append(
                    f"{de_quien}: tras «del alumno» se leyó «{de_la_frase}», que no trae ningún nombre ni "
                    "apellido conocido: no nombra el PDF; revíselo en el papel"
                )
                de_la_frase = None
            if de_la_frase:
                lectura.acta = replace(acta, nombre=de_la_frase)
                lectura.nombre_obligatorio = de_la_frase
                lectura.razonado.append(
                    f"{de_quien}: el nombre «{de_la_frase}» se tomó de la frase del acta («del alumno …»); "
                    "revíselo en el papel"
                )
                lectura.revision_del_nombre = {
                    "estado": ESTADO_DE_LA_FILA[A_REVISION],
                    "pagina_de_la_ficha": pagina,
                    "leido": acta.nombre or "",
                    "lecturas": [de_la_frase],
                    "motivo": f"{de_quien}: el nombre se tomó de la frase del acta",
                }
                continue
            if self._juez_del_nombre is not None:
                franja = FRANJA_DEL_EXAMEN if acta.examen is not None else FRANJA_DEL_GRADUADO
                imagen = self._franja_para_mirar(source, pagina, franja)
                try:
                    respuesta = (
                        self._juez_del_nombre.resumir("Ninguna lectura del OCR trae el nombre de este alumno.", imagen=imagen)
                        if imagen
                        else None
                    )
                except Cancelled:
                    raise
                except Exception:  # noqa: BLE001 - sin la IA, se dice que falta
                    logger.warning("la IA no miró el nombre del acta de la página %s", pagina, exc_info=True)
                leido = " ".join(palabras(respuesta)) if respuesta and not es_una_negativa(respuesta) else None
                if leido and es_nombre_de_persona(leido):
                    nombre = leido
                    lectura.nombre_mirado = True
            detalle = {
                "estado": ESTADO_DE_LA_FILA[A_REVISION],
                "pagina_de_la_ficha": pagina,
                "leido": acta.nombre or "",
                "lecturas": [],
                **({"de_la_ia": respuesta} if respuesta else {}),
            }
            if nombre:
                lectura.acta = replace(acta, nombre=nombre)
                lectura.nombre_obligatorio = nombre
                lectura.razonado.append(
                    f"{de_quien} sin nombre leído: el nombre lo dio la IA, mirando el renglón del alumno; revíselo en el papel"
                )
                detalle["motivo"] = f"{de_quien} sin nombre leído: el nombre lo dio la IA, mirando el renglón del alumno"
            else:
                lectura.razonado.append(f"{de_quien}: no se encontró su nombre en el papel; revíselo y escríbalo")
                detalle["motivo"] = f"{de_quien}: no se encontró su nombre en el papel"
            lectura.revision_del_nombre = detalle

    @staticmethod
    def _con_el_graduado_revisado(lectura: _Lectura, orden: int, revisado) -> None:
        """El graduado de la lista con el nombre que dejó el revisor, y su detalle para la fila."""
        for posicion, graduado in enumerate(lectura.graduados):
            if graduado.orden != orden:
                continue
            if revisado.nombre and revisado.nombre != graduado.nombre:
                nota = f"nombre corregido; se leyó «{graduado.nombre}»"
                lectura.graduados[posicion] = replace(
                    graduado, nombre=revisado.nombre, nota="; ".join(n for n in (graduado.nota, nota) if n)
                )
            lectura.revision_de_los_graduados[orden] = revisado.detalle
            return

    def _hoja_del_graduado(self, lectura: _Lectura, graduado) -> int:
        """La hoja del acta colectiva que nombra al graduado: la que trae su cédula o más palabras de su nombre."""
        hojas = list(lectura.tramo.en_el_pdf) or [lectura.tramo.desde]
        cedula = re.sub(r"\D", "", graduado.cedula or "")
        palabras = set(palabras_de(graduado.nombre or ""))

        def cuanto(hoja: int) -> tuple[int, int]:
            texto = self._textos_de_la_ia.get(hoja) or ""
            sin_puntos = re.sub(r"(?<=\d)[.,\s](?=\d)", "", texto)
            return (int(bool(cedula) and cedula in sin_puntos), len(palabras & set(palabras_de(texto))))

        return max(hojas, key=cuanto)

    def _hoja_para_mirar(self, source: PageSource, pagina: int) -> bytes | None:
        """La hoja entera del acta colectiva, en JPEG, para la IA que busca en ella el nombre del graduado."""
        if self._juez_del_nombre is None:
            return None
        try:
            return source.render(pagina, None, DPI_DE_LA_HOJA_PARA_MIRAR, formato="jpeg")
        except TypeError:
            return source.render(pagina, None, DPI_DE_LA_HOJA_PARA_MIRAR)
        except Exception:  # noqa: BLE001 - sin imagen, el nombre queda como se leyó
            logger.debug("no se pudo recortar la hoja %s del acta colectiva", pagina, exc_info=True)
            return None

    @staticmethod
    def _renglon_del_formato(source: PageSource, pagina: int) -> Band | None:
        """El renglón donde el formato impreso de un solo alumno pone su nombre, por su rótulo; ``None`` si no lo trae."""
        trozos_de = getattr(source, "trozos_of", None)
        medida_de = getattr(source, "size_of", None)
        if trozos_de is None or medida_de is None:
            return None
        try:
            return _banda_del_nombre(trozos_de(pagina), *medida_de(pagina))
        except Exception:  # noqa: BLE001 - sin rótulo, la franja de siempre
            logger.debug("no se pudo ubicar el renglón del nombre en la página %s", pagina, exc_info=True)
            return None

    def _franja_para_mirar(self, source: PageSource, pagina: int, franja: Band = FRANJA_DEL_GRADUADO) -> bytes | None:
        """La franja de la hoja donde está el nombre, en JPEG, para la IA que lo mira.

        La del graduado -- del 20 al 70 % --, o la que se le pida: la del examen
        manuscrito, del 0 al 40 % (``FRANJA_DEL_EXAMEN``).
        """
        if self._juez_del_nombre is None:
            return None
        dpi = DPI_DE_LA_FRANJA_PARA_MIRAR
        if (renglon := self._renglon_del_formato(source, pagina)) is not None:
            # El formato de un solo alumno dice dónde va el nombre: su rótulo
            # impreso («del Alumno ___», «al estudiante … portador»). La IA mira
            # ese renglón ampliado, no la franja fija: la del examen, del 0 al
            # 40 %, cortaba por la mitad el renglón del alumno de la Forma F3-19
            # (38-43 %), y la IA contestaba que no veía ningún nombre
            # (UPD3859700 pág. 18, 2026-12-01).
            franja, dpi = renglon, DPI_DEL_RENGLON_PARA_MIRAR
        try:
            return source.render(pagina, franja, dpi, formato="jpeg")
        except TypeError:
            # Una fuente que no sabe de formatos: el PNG de siempre.
            return source.render(pagina, franja, dpi)
        except Exception:  # noqa: BLE001 - sin imagen, el nombre queda votado
            logger.debug("no se pudo recortar la franja del graduado de la página %s", pagina, exc_info=True)
            return None

    def _franja_del_nombre(self, source: PageSource, lectura: _Lectura, referencia: str) -> str | None:
        """El nombre del acta a mano de 1988-2012, de la franja del medio ampliada y leída por la IA.

        En estas actas «al estudiante … portador» cae a media hoja, a una altura
        que cambia de una a otra: se lee la franja del 20 al 70 % de la hoja a
        ``DPI_DE_LA_FRANJA_DEL_NOMBRE``, una página pagada. Vale si comparte
        alguna palabra -- un apellido -- con lo leído en la página entera.
        """
        if self._relector_de_pago is None:
            return None
        pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
        try:
            imagen = source.render(pagina, Band(0.0, 0.2, 1.0, 0.7), DPI_DE_LA_FRANJA_DEL_NOMBRE)
            texto = self._relector_de_pago.read(imagen).text or ""
        except Exception:  # noqa: BLE001 - se vota con lo que hay
            logger.warning("no se pudo releer la franja del nombre", exc_info=True)
            return None
        leido = leer_acta_de_grado([texto]).nombre
        if leido and set(clave(p) for p in referencia.split()) & set(clave(p) for p in leido.split()):
            return leido
        return None

    def _renglon_del_nombre(self, source: PageSource, lectura: _Lectura, referencia: str) -> tuple[str | None, str]:
        """El nombre del renglón de arriba del acta, recortado, ampliado y leído por la IA, y el texto de ese renglón.

        Arriba; y si ahí no está -- la hoja escaneada de cabeza --, abajo, con
        la imagen girada. Vale si comparte alguna palabra con lo leído en la
        página. El texto es el del renglón donde se encontró el nombre o, si no
        se encontró, el de arriba: trae también «(5º Preparatorio)», que ya
        está pagado (``_con_el_ordinal_del_renglon``, 2026-11-28).
        """
        from ..domain.acta_grado import _nombre_de_arriba

        pagina = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
        palabras = set(referencia.split())
        textos: list[str] = []
        for banda, girar in ((Band(0.1, 0.0, 0.9, 0.1), False), (Band(0.1, 0.9, 0.9, 1.0), True)):
            imagen = _renglon(source, pagina, banda, DPI_DEL_RENGLON_DEL_NOMBRE, girar)
            texto = self._relector_de_pago.read(imagen).text or ""
            textos.append(texto)
            leido = _nombre_de_arriba(texto)
            if leido and palabras & set(leido.split()):
                return leido, texto
        return None, textos[0] if textos else ""

    @staticmethod
    def _con_el_ordinal_del_renglon(lectura: _Lectura, renglon: str) -> None:
        """El preparatorio que no dice cuál, con el ordinal del renglón de arriba ya pagado.

        «(5º Preparatorio)» va arriba, junto al nombre, y a página entera la IA
        a veces no lo lee: quince actas de la 3362 quedaban sin decir cuál
        preparatorio (2026-11-04). El renglón ampliado que se pagó para el
        nombre lo trae (``ordinal_del_renglon``). Sólo en el examen que es
        preparatorio o que no dice cuál; el final y el que ya dice cuál, no.
        """
        acta = lectura.acta
        if acta.examen not in (EXAMEN_PREPARATORIO, EXAMEN_SIN_DECIR) or dice_cual_preparatorio(acta.titulo):
            return
        titulo = ordinal_del_renglon(renglon)
        if titulo is None:
            return
        # Las dudas del título leído se van con él, como en ``_los_examenes``.
        viejas, nuevas = dudas_de(acta.nombre, acta.titulo), dudas_de(acta.nombre, titulo)
        dudas = tuple(d for d in acta.dudas if d not in viejas or d in nuevas)
        lectura.acta = replace(
            acta,
            examen=EXAMEN_PREPARATORIO,
            titulo=titulo,
            dudas=(*dudas, *(d for d in nuevas if d not in dudas)),
        )
        lectura.razonado.append(
            f"cuál preparatorio: la página entera no lo dejaba leer; el renglón de arriba, leído ampliado, "
            f"dice «{titulo}»"
        )

    def _leer_el_libro_con_la_ia(
        self,
        source: PageSource,
        total: int,
        solo: Sequence[int] | None = None,
        *,
        es_la_primera_lectura: bool = False,
    ) -> dict[int, str]:
        """Cada página del libro leída por la IA: lo que dice, por número de página.

        Sólo con «OCR + IA». La IA lee la letra a mano de los años 20 y 40, y
        también la hoja escaneada de cabeza. Una página facturada por página.
        Con ``solo``, únicamente esas páginas.

        Cada hoja recogida se avisa como página leída (``_pagina``), para que
        «Páginas en vivo» la pinte: el libro manuscrito que la IA lee
        directamente no pasa por ``_leer``, y la cinta se quedaba gris entera
        mientras el contador decía «91 de 289» (2026-12-07). Con
        ``es_la_primera_lectura`` -- ninguna hoja avisada todavía -- esa es la
        lectura del libro y basta con la página; en una relectura las hojas ya
        estaban pintadas, se repintan sin cambiar de etapa y el avance va en
        «Leyendo lo que falta».
        """
        lector = self._relector_de_pago
        if lector is None:
            return {}
        leidas: dict[int, str] = {}
        paginas = list(solo if solo is not None else range(1, total + 1))
        # Cada hoja espera a Mistral (OCR, paleógrafo y conciliador), no a la
        # CPU: varias a la vez, con el tope global de turnos de la IA, y sólo el
        # doble rasterizadas -- a 300 ppp el libro entero en memoria eran
        # cientos de megas --. UPD3859714 leía de a una, 16 s por hoja, porque el
        # reparto le dio un hilo al empezar (2026-12-04).
        a_la_vez = hilos_que_esperan_turno(self._workers)
        hechas = 0

        def recoger(numero: int, futuro: Future) -> None:
            nonlocal hechas
            aguardar(futuro, self._control)
            hechas += 1
            try:
                leidas[numero] = futuro.result().text or ""
            except Exception:  # noqa: BLE001 - esa página se queda como estaba
                logger.warning("la IA no pudo leer la página %s", numero, exc_info=True)
                self._pagina(hechas, len(paginas), numero, "none", fallo="la IA no pudo leer la página")
            else:
                self._pagina(hechas, len(paginas), numero, "vision_model")
            if es_la_primera_lectura:
                return
            self._report(
                ProgressEvent(
                    stage=Stage.VERIFYING,
                    done=hechas,
                    total=len(paginas),
                    detail=f"leyendo con la IA el libro manuscrito ({len(paginas)} páginas)",
                )
            )

        with hilos(a_la_vez) as lectores:
            vuelo: deque[tuple[int, Future]] = deque()
            for numero in paginas:
                self._control.check()
                try:
                    imagen = source.render(numero, None, DPI_DEL_MANUSCRITO)
                except Exception:  # noqa: BLE001 - esa página se queda como estaba
                    logger.warning("no se pudo rasterizar la página %s", numero, exc_info=True)
                    self._pagina(0, len(paginas), numero, "none", fallo="no se pudo rasterizar")
                    continue
                vuelo.append((numero, lectores.submit(self._leer_la_hoja, lector, imagen, numero)))
                while len(vuelo) > 2 * a_la_vez:
                    recoger(*vuelo.popleft())
            while vuelo:
                recoger(*vuelo.popleft())
        self._releer_los_bucles(source, leidas)
        return leidas

    def _leer_la_hoja(self, lector: OcrEngine, imagen: bytes, numero: int):
        """La hoja leída por la IA y, con la lectura probabilística, su índice (2026-12-02).

        El índice se arma con lo que ya leyó cada familia -- el OCR y la visión
        --: no se paga nada más. Un fallo del índice deja la hoja como se leyó.
        """
        resultado = lector.read(imagen)
        if self._motor_de_lectura is not None and self._modo_certeza != "apagada":
            try:
                leida = self._motor_de_lectura.leer(imagen, resultado)
                self._indices[numero] = leida.indice
                self._lecturas_por_familia[numero] = leida.lecturas
                if leida.parametros:
                    self._parametros[numero] = [hallado.como_dict() for hallado in leida.parametros]
            except Exception:  # noqa: BLE001 - el índice es un extra: sin él la hoja sigue igual
                logger.warning("no se pudo armar el índice de la hoja %s", numero, exc_info=True)
        return resultado

    def _certeza_de_los_datos(self, lecturas: list[_Lectura], document_name: str = "") -> None:
        """Cada dato del acta manuscrita con su porcentaje, su estado y sus alternativas (2026-12-02).

        En sombra sólo se calcula y se escribe en la fila: ningún nombre,
        fecha ni PDF cambia. Un dato cuya autonomía certificó el entrenador
        (``modo_del_campo``) decide solo (``_con_la_certeza``). Además:

        * la **muestra de control** -- una parte pequeña de lo confirmado, fija
          para cada dato -- va igual a la Revisión: lo que el operador diga de
          ella mide el error real del bot sin sesgo;
        * lo confirmado con muchísima seguridad queda como ejemplo débil para
          que el modelo de palabra aprenda (``muestras_seguras``).

        El acta de varios alumnos queda para después.
        """
        if not self._indices or self._modo_certeza == "apagada":
            return
        from . import modelos_en_uso

        adoptada = modelos_en_uso.activo("certeza")
        calibracion = getattr(adoptada, "modelo", None)
        libro = libro_de(document_name) or document_name or None
        de_control = 0
        # Las fechas de las actas vecinas, para el orden del libro de cada una, y
        # el juicio del libro entero (``orden_de_las_fechas``): el mes mal leído
        # en varias actas seguidas sólo se delata mirando todo el libro.
        fechas = [lectura.acta.fecha if not lectura.colectiva else None for lectura in lecturas]
        juicios = juzgar_el_orden(fechas)
        for posicion, lectura in enumerate(lecturas):
            if lectura.colectiva or lectura.anulada:
                continue
            acta = lectura.acta
            try:
                decisiones = certeza_del_acta(
                    nombre=acta.nombre or lectura.nombre_obligatorio,
                    fecha=acta.fecha,
                    numero=acta.numero,
                    examen=acta.titulo if acta.examen is not None else None,
                    paginas=list(lectura.tramo.en_el_pdf),
                    indices=self._indices,
                    lecturas=self._lecturas_por_familia,
                    fecha_casa_con_el_libro=False
                    if any(FECHA_FUERA_DEL_ORDEN in nota for nota in lectura.razonado)
                    else None,
                    calibracion=calibracion,
                    vecinas=(
                        next((f for f in reversed(fechas[:posicion]) if f), None),
                        next((f for f in fechas[posicion + 1 :] if f), None),
                    ),
                    orden=juicios[posicion],
                )
            except Exception:  # noqa: BLE001 - la certeza es un extra: sin ella el acta sigue igual
                logger.warning("no se pudo calcular la certeza del acta %s", acta.numero, exc_info=True)
                continue
            if not decisiones:
                continue
            sitio = f"{document_name}:{lectura.tramo.desde}"
            certeza = certeza_como_dict(decisiones, modo=self._modo_certeza)
            for campo, dato in certeza["campos"].items():
                dato["modo"] = modo_del_campo(self._modo_certeza, campo, calibracion)
                if (
                    dato.get("estado") == "confirmado"
                    and de_control < CONTROL_POR_DOCUMENTO
                    and es_de_control(f"{sitio}:{campo}")
                ):
                    dato["control"] = True
                    de_control += 1
            lectura.certeza = certeza
            for muestra in muestras_seguras(decisiones, libro=libro, fecha=date.today().isoformat(), sitio=sitio):
                modelos_en_uso.anotar("palabra", muestra)

    def _releer_los_bucles(self, source: PageSource, leidas: dict[int, str]) -> None:
        """La hoja que la IA leyó en bucle, releída en dos mitades con más zoom.

        La IA a veces lee bien el principio de la hoja y se queda repitiendo un
        trozo -- «1.1.1.1…» --: la hoja 80 de UPD3859802 trae ocho graduados y
        devolvió uno; los otros siete no llegaban al inventario (2026-11-13).
        Cada mitad es media hoja: la imagen más pequeña no la hace entrar en el
        bucle. Se queda la relectura sólo si trae menos renglones en bucle; si
        no, la de antes, y el acta avisa de los graduados que faltan. Dos
        lecturas de pago por hoja en bucle, nunca más.
        """
        lector = self._relector_de_pago
        en_bucle = sorted(numero for numero, texto in leidas.items() if renglones_en_bucle(texto))
        if lector is None or not en_bucle:
            return
        for numero in en_bucle:
            self._control.check()
            try:
                mitades = [lector.read(source.render(numero, banda, DPI_DE_LA_MITAD)).text or "" for banda in MITADES_DE_LA_HOJA]
            except Exception:  # noqa: BLE001 - la hoja se queda con su primera lectura
                logger.warning("la IA no pudo releer la hoja %s en dos mitades", numero, exc_info=True)
                continue
            releida = "\n".join(mitad for mitad in mitades if mitad.strip())
            if all(mitad.strip() for mitad in mitades) and renglones_en_bucle(releida) < renglones_en_bucle(leidas[numero]):
                logger.info("la hoja %s se leyó en bucle y se releyó en dos mitades", numero)
                leidas[numero] = releida

    def _con_todo_el_libro_leido(self, source: PageSource, paginas: list[str]) -> list[str]:
        """El libro colectivo con todas sus hojas leídas por la IA: la que falló, leída otra vez.

        En el libro colectivo una hoja sin leer parte un acta -- su lista sigue
        en ella -- y la capa no la suple: es basura. Sólo las que la IA no
        devolvió, una vez; no se paga dos veces la misma hoja.
        """
        faltan = [numero for numero in range(1, len(paginas) + 1) if numero not in self._textos_de_la_ia]
        if faltan:
            self._textos_de_la_ia.update(self._leer_el_libro_con_la_ia(source, len(paginas), faltan))
        return [self._textos_de_la_ia.get(numero) or texto for numero, texto in enumerate(paginas, 1)]

    def _leer_las_actas_colectivas(self, lecturas: list[_Lectura]) -> None:
        """El número, la fecha, el título y los graduados de cada acta colectiva, leídos por la IA y por regla.

        El lector de texto de la IA lee el acta entera -- su texto cortado
        donde empieza la siguiente -- como una persona: junta el nombre partido
        entre renglones y no toma al rector por graduado. Lo que devuelve se
        valida contra el texto (``lectura_colectiva_de_la_ia``) y se completa con
        lo que la regla lee de la lista numerada (``graduados_de_la_lista``),
        que es también lo que queda sin la IA. Se paga por tokens, no por página.
        """
        colectivas = [lectura for lectura in lecturas if lectura.colectiva and lectura.del_libro is not None]
        if not colectivas:
            return
        lector = self._lector_de_actas_colectivas
        respuestas: dict[int, str] = {}
        if lector is not None:
            with hilos(LECTURAS_A_LA_VEZ) as proveedor:
                # La anulada y la que quedó sin terminar no traen lista: no se
                # paga por leerla (hojas 138 y 144-145).
                vuelo = [
                    (indice, proveedor.submit(lector.resumir, lectura.del_libro.texto))  # type: ignore[union-attr]
                    for indice, lectura in enumerate(colectivas)
                    if not lectura.anulada
                ]
                for hechas, (indice, futuro) in enumerate(vuelo, start=1):
                    aguardar(futuro, self._control)
                    try:
                        respuestas[indice] = futuro.result()
                    except Exception:  # noqa: BLE001 - se queda con la lista leída por regla
                        logger.warning("la IA no pudo leer la lista de un acta colectiva", exc_info=True)
                    self._report(
                        ProgressEvent(
                            stage=Stage.VERIFYING,
                            done=hechas,
                            total=len(vuelo),
                            detail=f"leyendo con la IA los graduados de {len(vuelo)} acta(s) colectiva(s)",
                        )
                    )
        leidas = {
            id(lectura): lectura_colectiva_de_la_ia(respuestas.get(indice, ""), lectura.del_libro.texto)  # type: ignore[union-attr]
            for indice, lectura in enumerate(colectivas)
        }
        # En el orden del libro: el número de cada acta sigue la serie de la
        # anterior -- 054… las de Enfermería, 120… las de posgrado, que se
        # alternan -- y la abreviada lleva la fecha de la ceremonia de arriba.
        con_respuesta = {id(colectivas[indice]) for indice in respuestas}
        ultimo_de_la_serie: dict[str, str] = {}
        fecha_anterior: date | None = None
        for lectura in lecturas:
            if lectura.del_libro is None or lectura.tramo.ceremonia:
                continue
            if lectura.colectiva:
                self._leer_una_colectiva(
                    lectura,
                    leidas[id(lectura)],
                    sin_la_ia=lector is not None and id(lectura) not in con_respuesta,
                    ultimo_de_la_serie=ultimo_de_la_serie,
                    fecha_anterior=fecha_anterior,
                )
            numero = lectura.acta.numero or ""
            if len(numero) >= LARGO_DE_LA_SERIE:
                ultimo_de_la_serie[numero[:3]] = lectura.numero_hasta or numero
            fecha_anterior = lectura.acta.fecha or fecha_anterior
        _titulo_comun_del_libro(colectivas)

    def _cedulas_de_las_colectivas_con_zoom(self, source: PageSource, lecturas: list[_Lectura]) -> None:
        """La cédula de cada graduado de un acta colectiva, releída con zoom en su renglón.

        El agente que mira de cerca la letra a mano: la hoja entera leída por
        la IA corría al graduado de al lado la cédula escrita en el margen
        izquierdo, no veía la escrita en alto entre dos renglones ni la de tinta
        tenue (UPD3859802, 2026-11-13: 28 cédulas que el papel trae salían N/A,
        y otras once en el graduado de al lado). Cada hoja de un acta con un graduado sin cédula --
        y sin «no aparece» -- se relee en franjas de punta a punta, margen
        incluido (``FRANJAS_DE_LA_LISTA``, a ``DPI_DE_LA_FRANJA_DE_LA_LISTA``),
        y ``cedulas_con_zoom`` casa cada cédula con el nombre de su renglón. Se
        paga una página por franja, y una hoja compartida por dos actas se
        relee una vez. Sólo con «OCR + IA».
        """
        lector = self._relector_de_pago
        if lector is None:
            return
        pendientes = [
            lectura
            for lectura in lecturas
            if lectura.colectiva
            and lectura.del_libro is not None
            and not lectura.anulada
            and any(necesita_zoom(graduado_) for graduado_ in lectura.graduados)
        ]
        hojas = sorted(
            {
                hoja
                for lectura in pendientes
                for hoja in lectura.del_libro.en_el_pdf  # type: ignore[union-attr]
                # La hoja que la IA leyó sin un renglón de la lista -- el cuerpo
                # del acta, la portada -- no tiene cédulas que buscar.
                if puestos_de_la_lista(self._textos_de_la_ia.get(hoja, "")) or graduados_de_la_lista(self._textos_de_la_ia.get(hoja, ""))
            }
        )
        if not hojas:
            return
        franjas: dict[int, list[str]] = {}
        with hilos(hilos_que_esperan_turno(self._workers)) as lectores:
            vuelo: list[tuple[int, Future]] = []
            for hoja in hojas:
                for arriba, abajo in FRANJAS_DE_LA_LISTA:
                    self._control.check()
                    try:
                        imagen = source.render(hoja, Band(0.0, arriba, 1.0, abajo), DPI_DE_LA_FRANJA_DE_LA_LISTA)
                    except Exception:  # noqa: BLE001 - esa franja no se relee
                        logger.warning("no se pudo rasterizar la franja de la hoja %s", hoja, exc_info=True)
                        continue
                    vuelo.append((hoja, lectores.submit(lector.read, imagen)))
            for hechas, (hoja, futuro) in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    franjas.setdefault(hoja, []).append(futuro.result().text or "")
                except Exception:  # noqa: BLE001 - la hoja se queda con lo que ya se leyó
                    logger.warning("la IA no pudo releer una franja de la hoja %s", hoja, exc_info=True)
                self._report(
                    ProgressEvent(
                        stage=Stage.VERIFYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"mirando con zoom las cédulas de {len(hojas)} hoja(s) de actas colectivas",
                    )
                )
        for lectura in pendientes:
            suyas = [franja for hoja in lectura.del_libro.en_el_pdf for franja in franjas.get(hoja, [])]  # type: ignore[union-attr]
            texto = "\n".join(self._textos_de_la_ia.get(hoja, "") for hoja in lectura.del_libro.en_el_pdf)  # type: ignore[union-attr]
            lectura.graduados, hecho = cedulas_con_zoom(lectura.graduados, suyas, texto)
            lectura.razonado.extend(hecho)

    def _leer_una_colectiva(
        self,
        lectura: _Lectura,
        leida,
        *,
        sin_la_ia: bool,
        ultimo_de_la_serie: Mapping[str, str],
        fecha_anterior: date | None,
    ) -> None:
        """Los graduados, el número, la fecha y el título de un acta colectiva, con lo que la IA leyó y lo que dice la lista.

        Cada cédula con su nombre por su renglón (``juntar_graduados``); el
        número, el del encabezado -- la IA sólo si su número está en el
        encabezado, no el de la resolución -- arreglado con la lista y la serie
        (``rango_reparado``); la lista contra lo que el acta numera o declara:
        el graduado que falta se dice. El acta anulada no lleva graduados.
        """
        texto = lectura.del_libro.texto  # type: ignore[union-attr]
        if lectura.anulada:
            lectura.graduados = []
        else:
            lectura.graduados = sin_quien_firma(
                juntar_graduados(leida.graduados, graduados_de_la_lista(texto), texto), texto
            )
        if sin_la_ia and lectura.graduados:
            lectura.razonado.append(
                "la IA no pudo leer el acta: sus graduados se leyeron de la lista por regla; revíselos en el papel"
            )
        acta = lectura.acta
        desde, hasta = acta.numero, lectura.numero_hasta
        if not desde and leida.desde and numero_en_el_encabezado(leida.desde, texto):
            desde, hasta = leida.desde, leida.hasta
        elif desde and not hasta and leida.hasta and leida.desde == desde:
            # El rango que la regla no vio y la IA sí, empezando por el mismo número.
            hasta = leida.hasta
        cuantos = len(lectura.graduados)
        if desde and len(desde) >= LARGO_DE_LA_SERIE - 1 and cuantos:
            desde, hasta, nota = rango_reparado(desde, hasta, cuantos, ultimo_de_la_serie.get(desde[:3]))
            if nota:
                lectura.razonado.append(nota)
        lectura.numero_hasta = hasta
        if not lectura.anulada:
            esperados = max(puestos_de_la_lista(texto), estudiantes_declarados(texto) or 0)
            if esperados > cuantos:
                lectura.razonado.append(
                    f"la lista del acta numera {esperados} graduado(s) y se leyeron {cuantos}: faltan "
                    f"{esperados - cuantos}; revíselos en el papel"
                )
        fecha = acta.fecha or leida.fecha
        if fecha is None and fecha_anterior is not None and es_acta_abreviada(texto):
            fecha = fecha_anterior
            lectura.razonado.append(
                f"el acta no repite la fecha: es la de la ceremonia del acta anterior "
                f"({fecha_anterior.strftime('%d-%m-%Y')}); revísela en el papel"
            )
        lectura.acta = replace(acta, numero=desde, fecha=fecha, titulo=leida.titulo or acta.titulo)

    def _leer_los_datos_con_la_ia(self, lecturas: list[_Lectura]) -> None:
        """Número, fecha, título, nombre y cédula de cada graduado, leídos por la IA como una persona.

        El texto ya lo sacó el OCR de pago; el lector de texto lo entiende aunque
        la máquina de escribir dejara los datos corridos de sus renglones -- «al
        estudiante FAIMA / LUZ FELFLE CASTILLA», el título en dos renglones
        (UPD3859808, 2026-10-31) --. Se paga por tokens, unos centavos por libro,
        y ``datos_de_la_ia`` sólo deja lo que la hoja dice.
        """
        lector = self._lector_de_datos
        # El acta colectiva no: no tiene un graduado sino una lista, y la lee
        # su propio lector (``_leer_las_actas_colectivas``).
        graduados = [
            lectura
            for lectura in lecturas
            if lectura.texto_de_la_ia
            and lectura.acta.rotulo == ROTULO_DE_GRADO
            and not lectura.tramo.ceremonia
            and not lectura.colectiva
        ]
        if lector is None or not graduados:
            return
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            vuelo = [(lectura, proveedor.submit(lector.resumir, lectura.texto_de_la_ia)) for lectura in graduados]
            for hechas, (lectura, futuro) in enumerate(vuelo, start=1):
                aguardar(futuro, self._control)
                try:
                    lectura.datos_de_la_ia = datos_de_la_ia(futuro.result(), lectura.texto_de_la_ia or "")
                except Exception:  # noqa: BLE001 - se queda con lo que leyeron el OCR y la IA
                    logger.warning("la IA no pudo leer los datos de un acta", exc_info=True)
                self._report(
                    ProgressEvent(
                        stage=Stage.VERIFYING,
                        done=hechas,
                        total=len(vuelo),
                        detail=f"leyendo con la IA los datos de {len(vuelo)} graduado(s)",
                    )
                )

    def _cruzar_con_la_ia(self, lectura: _Lectura) -> None:
        """Cada campo del acta decidido entre el OCR y la IA; lo que discrepe, a observaciones."""
        acta = lectura.acta
        leida = self._perfil.leer([lectura.texto_de_la_ia or ""])
        datos = lectura.datos_de_la_ia
        # Lo que el lector de texto entendió manda sobre lo que la regla saca
        # del mismo texto: con los datos corridos, la regla toma el pedazo de
        # otro renglón («FAIMA» por título).
        de_la_ia = replace(leida, **{campo: datos[campo] for campo in ("numero", "fecha", "titulo", "cedula") if campo in datos})
        gratuitas = [
            self._perfil.leer([texto]) for texto, peso in lectura.textos if peso < PESO_DE_LA_IA
        ]
        cambios: dict[str, object] = {}
        for campo, nombre, igual, mostrar in _CAMPOS_QUE_CRUZA_LA_IA:
            if campo == "cedula" and acta.rotulo != ROTULO_DE_GRADO:
                continue
            actual = getattr(acta, campo)
            if campo == "titulo" and actual is not None and not es_un_titulo(actual):
                actual = None  # «FAIMA», «FECHA»: un pedazo de otro renglón, no un título
            if campo == "titulo" and actual is not None:
                # El OCR leyó el examen y la IA su materia: las dos tienen razón (2026-12-14).
                juntos, _, nota_del_examen = titulos_del_examen(actual, getattr(de_la_ia, campo))
                if nota_del_examen:
                    cambios[campo] = juntos
                    lectura.razonado.append(nota_del_examen)
                    continue
            apoyos = sum(
                1
                for otra in gratuitas
                if getattr(otra, campo) is not None and actual is not None and igual(getattr(otra, campo), actual)
            )
            # Si el lector de texto y la regla leen lo mismo en la hoja de la IA,
            # son dos lecturas que lo confirman: el «8» que tres lecturas del OCR
            # sacaron de la misma capa rota no les gana (UPD3859808, acta 03).
            confirmada = campo in datos and getattr(leida, campo) is not None and igual(getattr(leida, campo), datos[campo])
            valor, nota = decidir_con_la_ia(
                nombre, actual, getattr(de_la_ia, campo), 0 if confirmada else apoyos, igual=igual, mostrar=mostrar
            )
            if valor is not actual:
                cambios[campo] = valor
            if nota:
                lectura.razonado.append(nota)
        if cambios.get("numero") is not None and acta.rotulo != ROTULO_DE_GRADO:
            # El número de la IA trae su «BIS» y su clase de sesión con él.
            cambios["bis"] = de_la_ia.bis
            cambios["sesion"] = de_la_ia.sesion or acta.sesion
        if cambios:
            lectura.acta = replace(acta, **cambios)
        if self._perfil.completar is not None:
            # Los huecos que siguen -- el nombre, en un graduado -- los llena la IA.
            lectura.acta = self._perfil.completar(lectura.acta, lectura.texto_de_la_ia or "")

    @staticmethod
    def _capa(source: PageSource, numero: int) -> str:
        try:
            return source.text_of(numero)
        except Exception:  # noqa: BLE001 - una página ilegible no tumba el acta
            logger.debug("no se pudo leer la capa de texto de la página %s", numero, exc_info=True)
            return ""

    def _pagina(
        self,
        hechas: int,
        total: int,
        numero: int,
        procedencia: str,
        *,
        fallo: str | None = None,
    ) -> None:
        """Avisa de una página leída, diciendo de dónde salió su texto.

        Sin la procedencia, la pantalla toma la página por ilegible y la pinta
        «enviada a revisión»: así salían todas las páginas de todas las actas,
        leídas o no. Una cara en blanco que pasó por el OCR no es una página
        por revisar, es el reverso de una hoja; sólo lo es la que no se pudo
        rasterizar o leer.
        """
        self._report(
            ProgressEvent(
                stage=Stage.PAGE,
                done=hechas,
                total=total,
                page_number=numero,
                provenance=procedencia,
                failed=fallo is not None,
                detail=fallo,
            )
        )

    # -- folios y resúmenes ---------------------------------------------------

    def _leer_folios_y_resumenes(
        self, source: PageSource, paginas: list[str], lecturas: list[_Lectura]
    ) -> None:
        """El folio y el resumen de cada acta, con las lecturas de pago a la vez.

        Lo que toca el PDF -- recortar las esquinas -- se hace aquí, en orden;
        lo que es esperar al proveedor va en paralelo. Un acta sin folio
        escrito, o leída sin IA, no gasta nada.
        """
        repetidos = renglones_repetidos(paginas)
        total = len(lecturas)
        hechas = 0
        with hilos(LECTURAS_A_LA_VEZ) as proveedor:
            pendientes: list[tuple[_Lectura, str, Future]] = []
            for lectura in lecturas:
                self._control.check()
                lectura.folios, futuro = self._pedir_folio(source, lectura, proveedor)
                if futuro is not None:
                    pendientes.append((lectura, "folio", futuro))
                texto = texto_para_resumir(
                    paginas[lectura.tramo.desde - 1 : lectura.tramo.hasta], repetidos=repetidos
                )
                if not self._perfil.con_resumen:
                    # Las actas de grado no llevan resumen: no se pide ni se
                    # anota que falta.
                    lectura.sin_resumen = None
                elif self._resumidor is None:
                    lectura.sin_resumen = self._motivo_sin_resumidor or "no se pidió a la IA"
                elif not texto:
                    lectura.sin_resumen = "el acta no trae texto legible que resumir"
                else:
                    pendientes.append(
                        (lectura, "resumen", proveedor.submit(self._resumidor.resumir, texto))
                    )

            for lectura, que, futuro in pendientes:
                # Una lectura de la IA tarda lo que tarde el proveedor: se
                # espera preguntando, no de un tirón.
                aguardar(futuro, self._control)
                if que == "folio":
                    lectura.folios = self._folios_leidos(lectura, futuro)
                else:
                    lectura.resumen, lectura.sin_resumen = _resumen_de(futuro)
                hechas += 1
                self._report(
                    ProgressEvent(
                        stage=Stage.INVENTORYING,
                        done=min(hechas, len(pendientes)),
                        total=len(pendientes),
                        detail=f"leyendo folios y resúmenes de {total} acta(s)",
                    )
                )
            self._reintentar_resumenes(paginas, lecturas, repetidos, proveedor)

    def _reintentar_resumenes(self, paginas, lecturas, repetidos, proveedor) -> None:
        """Los resúmenes que el proveedor no atendió por estar saturado, pedidos otra vez.

        Un 429 -- «más despacio» -- o una caída de la red no son un «no»: con
        varios documentos a la vez el proveedor se satura un momento, y el acta
        se quedaba sin resumen para siempre. Se espera a que pase la ráfaga y se
        piden una vez más; lo que falle de nuevo queda dicho en observaciones.
        """
        otra_vez = [
            lectura
            for lectura in lecturas
            if lectura.resumen is None and _es_pasajero(lectura.sin_resumen)
        ]
        if not otra_vez or self._resumidor is None:
            return
        self._report(
            ProgressEvent(
                stage=Stage.INVENTORYING,
                done=0,
                total=len(otra_vez),
                detail=f"el proveedor estaba saturado: se piden otra vez {len(otra_vez)} resumen(es)",
            )
        )
        limite = time.monotonic() + self._espera_para_reintentar
        while time.monotonic() < limite:
            self._control.check()
            time.sleep(min(ESPERA_ENTRE_CONSULTAS, max(0.0, limite - time.monotonic())))
        vuelo = []
        for lectura in otra_vez:
            texto = texto_para_resumir(
                paginas[lectura.tramo.desde - 1 : lectura.tramo.hasta], repetidos=repetidos
            )
            vuelo.append((lectura, proveedor.submit(self._resumidor.resumir, texto)))
        for lectura, futuro in vuelo:
            aguardar(futuro, self._control)
            resumen, motivo = _resumen_de(futuro)
            if resumen:
                lectura.resumen, lectura.sin_resumen = resumen, None
            else:
                lectura.sin_resumen = f"{motivo} (también al pedirlo otra vez)"

    def _pedir_folio(
        self, source: PageSource, lectura: _Lectura, proveedor: ThreadPoolExecutor
    ) -> tuple[FoliosDelActa, Future | None]:
        """Lo que se sabe del folio sin leer, y la lectura pedida si hace falta."""
        foliadas = lectura.foliadas
        if not self._perfil.lee_folio:
            return FoliosDelActa(foliadas=len(foliadas)), None
        if not foliadas:
            return FoliosDelActa(motivo="ninguna hoja lleva folio escrito en la esquina"), None
        if self._lector_de_folios is None:
            return FoliosDelActa(foliadas=len(foliadas), motivo=SIN_IA_PARA_EL_FOLIO), None

        primera, ultima = foliadas[0], foliadas[-1]
        esquinas = [primera] if primera == ultima else [primera, ultima]
        base = FoliosDelActa(foliadas=len(foliadas))
        armar = getattr(self._lector_de_folios, "armar_mosaico", None)
        leer = getattr(self._lector_de_folios, "leer_mosaico", None)
        try:
            if armar is not None and leer is not None:
                imagen = armar(source, esquinas)
                if not imagen:
                    return replace(base, motivo="no se pudo recortar la esquina del folio"), None
                return base, proveedor.submit(leer, imagen)
            # Un lector que sólo sabe leer de una vez: en este hilo, en orden.
            texto = self._lector_de_folios.leer_esquinas(source, esquinas)
            hecho: Future = Future()
            hecho.set_result(texto)
            return base, hecho
        except Exception:  # noqa: BLE001 - sin folio, el acta se inventaría igual
            logger.warning("no se pudo leer la esquina del folio", exc_info=True)
            return replace(base, motivo="falló la lectura del folio"), None

    @staticmethod
    def _folios_leidos(lectura: _Lectura, futuro: Future) -> FoliosDelActa:
        """El par de folios que cuadra con las hojas foliadas, o el motivo de que no."""
        foliadas = lectura.foliadas
        try:
            texto = futuro.result()
        except Exception:  # noqa: BLE001 - sin folio, el acta se inventaría igual
            logger.warning("no se pudo leer la esquina del folio", exc_info=True)
            return FoliosDelActa(foliadas=len(foliadas), motivo="falló la lectura del folio")
        numeros = numeros_escritos(texto)
        lectura.numeros = numeros
        par = folios_que_cuadran(numeros, len(foliadas))
        if par is None:
            leido = ", ".join(str(numero) for numero in numeros) or "ningún número"
            return FoliosDelActa(
                foliadas=len(foliadas),
                motivo=(
                    f"en las esquinas de las hojas {foliadas[0]} y {foliadas[-1]} se leyó "
                    f"{leido}, que no cuadra con las {len(foliadas)} hojas foliadas"
                ),
            )
        return FoliosDelActa(inicial=par[0], final=par[1], foliadas=len(foliadas))

    def _report(self, event: ProgressEvent) -> None:
        try:
            self._progress.emit(event)
        except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
            logger.debug("no se pudo informar del progreso", exc_info=True)


#: Cuánto se espera a que pase una ráfaga de rechazos antes de pedir otra vez.
ESPERA_PARA_REINTENTAR = 20.0
#: Lo que dice un fallo que se arregla esperando: saturación o red.
_PASAJERO = re.compile(r"429|no respondi|sin atender|falló el resumen|5\d\d\)")


def _es_pasajero(motivo: str | None) -> bool:
    return bool(motivo) and bool(_PASAJERO.search(motivo))


def _resumen_de(futuro: Future) -> tuple[str | None, str | None]:
    """El resumen ya escrito y depurado, o por qué no lo hay."""
    try:
        resumen = depurar_resumen(futuro.result())
    except ResumenNoDisponible as error:
        return None, str(error)
    except Exception as error:  # noqa: BLE001 - sin resumen, el acta se inventaría igual
        logger.warning("no se pudo escribir el resumen del acta", exc_info=True)
        return None, f"falló el resumen ({type(error).__name__})"
    if not resumen:
        return None, "la IA no devolvió un resumen utilizable"
    return resumen, None


def _contrastar_con_el_nombre(
    lectura: _Lectura, paginas: Sequence[str], numero: int, fecha: date
) -> None:
    """Lo que el papel no dejó leer, del nombre del archivo; y lo que discrepa, dicho.

    El nombre lo puso el archivista -- «1SESION ORDINARIA N° 001 LUNES DE 19
    ENERO DE 2015» -- y casi siempre acierta, pero no siempre: «ACTA N°14 03
    JULIO 2013 (2)» es la sesión del 26 de junio. Así que manda el papel, y el
    nombre entra sólo donde el papel calla o para confirmar:

    * sin número legible -- el OCR deshizo «ACTA N° 001» en «liiiiia» --, el
      del nombre, y la fila lo dice;
    * con otra fecha, la del nombre si esa fecha está escrita en el papel -- el
      «FECHA: 23/05/2013» era de un formulario anexo, y el 19 de enero de 2015
      está en el acta --; si no está, se queda la leída y la fila avisa.
    """
    acta = lectura.acta
    avisos = []
    if acta.numero is None:
        acta = replace(acta, numero=f"{numero:03d}")
        avisos.append(
            "el número del acta no se pudo leer en su encabezado y se tomó del nombre del archivo"
        )
    if acta.fecha != fecha:
        escritas = {f for pagina in paginas for f in fechas_de(pagina)}
        if fecha in escritas or acta.fecha is None and fecha in escritas:
            acta = replace(acta, fecha=fecha, dia_impreso=None)
        elif acta.fecha is not None:
            avisos.append(
                f"el nombre del archivo dice {fecha.strftime('%d-%m-%Y')} y el acta "
                f"{acta.fecha.strftime('%d-%m-%Y')}: revise cuál es la fecha de la sesión"
            )
    lectura.acta = acta
    if avisos:
        lectura.nota_del_nombre = "; ".join(avisos)


def _unificar_titulos(lecturas: list[_Lectura]) -> None:
    """Los títulos mal leídos, llevados al que se repite en el libro (ver ``titulos_unificados``)."""
    de_grado = [x for x in lecturas if not x.tramo.ceremonia and x.acta.rotulo == ROTULO_DE_GRADO]
    for lectura, titulo in zip(de_grado, titulos_unificados([x.acta.titulo for x in de_grado]), strict=True):
        if titulo != lectura.acta.titulo:
            lectura.acta = replace(lectura.acta, titulo=titulo, dudas=dudas_de(lectura.acta.nombre, titulo))


def _descartar_fechas_fuera_de_lugar(lecturas: list[_Lectura]) -> None:
    """Quita la fecha de un acta que no cuadra con las de su libro, y dice cuál era.

    Una fecha mal puesta es peor que ninguna: el inventario se ordena y se
    filtra por ella. En la columna queda N/A y en observaciones lo que se leyó,
    para que quien mire el papel lo decida.
    """
    fuera = fechas_fuera_de_lugar([lectura.acta.fecha for lectura in lecturas])
    for indice, (desde, hasta) in fuera.items():
        lectura = lecturas[indice]
        leida = lectura.acta.fecha
        rango = str(desde) if desde == hasta else f"{desde} a {hasta}"
        lectura.fecha_descartada = (
            f"se leyó la fecha {leida.strftime('%d-%m-%Y')}, que no cuadra con las actas "
            f"vecinas ({rango}): revise la fecha en el papel"
        )
        lectura.fecha_leida = leida
        lectura.acta = replace(lectura.acta, fecha=None, dia_impreso=None)


#: Los datos de un acta que una relectura puede llenar, con su nombre para las notas.
def _mismo_numero(a: object, b: object) -> bool:
    return str(a).lstrip("0") == str(b).lstrip("0")


def _mismas_cifras(a: object, b: object) -> bool:
    return re.sub(r"\D", "", str(a)) == re.sub(r"\D", "", str(b))


def _mismo_titulo(a: object, b: object) -> bool:
    def letras(titulo: object) -> str:
        return re.sub(r"[^A-Z]", "", clave(titulo_limpio(str(titulo)) or str(titulo)))

    return letras(a) == letras(b)


#: Los campos que se cruzan con la lectura de la IA: cómo se dicen, cuándo dos
#: lecturas son la misma y cómo se escriben en la nota.
_CAMPOS_QUE_CRUZA_LA_IA = (
    ("numero", "el número del acta", _mismo_numero, str),
    ("fecha", "la fecha", lambda a, b: a == b, lambda f: f.strftime("%d-%m-%Y")),
    ("titulo", "el título", _mismo_titulo, str),
    ("cedula", "la cédula", _mismas_cifras, str),
)


_CAMPOS_DEL_ACTA = (
    ("numero", "el número"),
    ("fecha", "la fecha"),
    ("nombre", "el nombre"),
    ("titulo", "el título"),
    ("cedula", "la cédula"),
)


def _enumerar(cosas: list[str]) -> str:
    """«la fecha», «el número y la fecha», «el número, la fecha y la cédula»."""
    if len(cosas) == 1:
        return cosas[0]
    return ", ".join(cosas[:-1]) + " y " + cosas[-1]


#: Cuánto pesa cada lectura del graduado en el consenso; la de la IA, el doble.
PESO_DE_UNA_LECTURA = 1.0
PESO_DE_LA_IA = 2.0
#: Cuántos puntos de margen se dejan por encima y por debajo de la franja del nombre.
MARGEN_DE_LA_FRANJA_DEL_NOMBRE = 6.0


@lru_cache(maxsize=1)
def _nombres_del_archivo() -> tuple[frozenset[str], frozenset[str]]:
    """Los nombres de pila y los apellidos de la lista, cada uno en su sección."""
    ruta = Path(__file__).resolve().parents[1] / "assets" / "nombres_hispanos.txt"
    try:
        renglones = ruta.read_text(encoding="utf-8").splitlines()
    except OSError:
        logger.warning("no se encontró la lista de nombres %s", ruta)
        return frozenset(), frozenset()
    de_pila: set[str] = set()
    apellidos: set[str] = set()
    actual = de_pila
    for renglon in renglones:
        limpio = renglon.strip()
        if limpio.startswith("#"):
            if "apellidos" in limpio.lower():
                actual = apellidos
            elif "nombres de pila" in limpio.lower():
                actual = de_pila
            continue
        if limpio:
            actual.add(clave(limpio))
    return frozenset(de_pila), frozenset(apellidos)


def nombres_conocidos() -> set[str]:
    """Nombres y apellidos hispanos frecuentes: sólo para desempatar lecturas."""
    de_pila, apellidos = _nombres_del_archivo()
    return set(de_pila | apellidos)


def con_alguna_palabra_conocida(nombre: str | None) -> bool:
    """Si lo leído trae por lo menos un nombre o un apellido de la lista hispana (``domain.acta_grado``)."""
    return _con_alguna_palabra_conocida(nombre, nombres_conocidos())


def _palabras_del_libro(
    graduados: list[_Lectura], paginas: list[str], lecturas: list[_Lectura]
) -> set[str]:
    """Las palabras de nombre que el propio libro confirma.

    Las que aparecen en el nombre de dos graduados distintos -- MARIA, PEREZ,
    MENDOZA -- y las de los listados de graduandos de sus ceremonias, que van
    impresos y salen limpios.
    """
    cuenta: dict[str, int] = {}
    for lectura in graduados:
        for palabra in set(palabras_de(lectura.acta.nombre)):
            cuenta[palabra] = cuenta.get(palabra, 0) + 1
    del_libro = {p for p, n in cuenta.items() if n >= 2 and parece_palabra_de_nombre(p)}
    for lectura in lecturas:
        if not lectura.tramo.ceremonia:
            continue
        for hoja in paginas[lectura.tramo.desde - 1 : lectura.tramo.hasta]:
            for renglon in hoja.splitlines():
                if renglon.strip() and renglon.upper() == renglon and re.search(r"[A-ZÑ]{3}", renglon):
                    del_libro.update(
                        p for p in palabras_de(renglon) if len(p) >= 3 and parece_palabra_de_nombre(p)
                    )
    return del_libro


#: De dónde sale una persona del padrón del propio libro (2026-11-28): la lista
#: impresa de su ceremonia, o un acta del mismo libro que la nombra.
DE_LA_LISTA_DEL_LIBRO = "lista del mismo libro"
DE_UN_ACTA_DEL_LIBRO = "acta del mismo libro"
#: Cuántos años puede haber entre dos actas del mismo alumno en un libro de
#: exámenes: los cinco preparatorios y el examen final se dan en unos tres años
#: (UPD3859683, 1923-1925). Otro alumno con sus apellidos años antes o después
#: no cuenta para elegir (2026-12-04).
ANIOS_DE_UN_MISMO_ALUMNO = 4
#: Cuántas letras ha de tener la primera palabra de la respuesta de la IA para
#: ser un nombre de pila y no una inicial: «J DE LA BARRIONEVO» no lo lee
#: (UPD3859683 hoja 228, 2026-12-04).
LETRAS_DE_UN_NOMBRE_DE_PILA = 3


def en_el_libro(clave: object) -> str:
    """El documento con que va al padrón del libro la persona de la clave ``clave``: su propia lectura no es candidata de sí misma."""
    return f"este libro · {clave}"


def personas_del_libro(lecturas: Sequence[_Lectura], paginas: Sequence[str] = ()) -> list:
    """Las personas que el propio libro nombra: el padrón del libro, candidatas del revisor de nombres.

    El operador (2026-11-28) eligió que el agente aprenda también del padrón
    por libro, como ya hacía el libro de calificaciones con la lista de su
    promoción (``historias (worker)``). En un libro de actas de grado son:

    * **la lista impresa de la ceremonia**, renglón a renglón: va a máquina y
      sale limpia;
    * **los graduados de cada acta colectiva**, con su cédula;
    * **el graduado de cada acta cuyo nombre quedó confirmado**: el mismo
      alumno aparece en varias actas del libro -- sus preparatorios, su grado
      --, y la que se leyó bien enseña a la que no. La dudosa no entra.

    Lo leído en el libro también pudo leerse mal: como todo lo que no es del
    operador, sólo es candidato -- se le enseña a la IA que mira la hoja y
    desempata el voto --; nunca corrige por su cuenta.
    """
    from ..domain.padron import Persona, cedula_de_persona, nombre_de_persona

    personas = []
    for indice, lectura in enumerate(lecturas):
        if lectura.tramo.ceremonia:
            for hoja in paginas[lectura.tramo.desde - 1 : lectura.tramo.hasta]:
                for renglon in hoja.splitlines():
                    if not renglon.strip() or renglon.upper() != renglon:
                        continue
                    nombre = nombre_de_persona(renglon)
                    if nombre and all(parece_palabra_de_nombre(p) for p in nombre.split() if len(p) >= 3):
                        personas.append(Persona(nombre, None, DE_LA_LISTA_DEL_LIBRO, en_el_libro("lista")))
            continue
        if lectura.acta.rotulo != ROTULO_DE_GRADO:
            continue
        if lectura.colectiva:
            for graduado in lectura.graduados:
                if nombre := nombre_de_persona(graduado.nombre):
                    personas.append(
                        Persona(
                            nombre,
                            cedula_de_persona(graduado.cedula),
                            DE_UN_ACTA_DEL_LIBRO,
                            en_el_libro((indice, graduado.orden)),
                        )
                    )
            continue
        if not lectura.nombre_dudoso and (nombre := nombre_de_persona(lectura.acta.nombre)):
            personas.append(
                Persona(nombre, cedula_de_persona(lectura.acta.cedula), DE_UN_ACTA_DEL_LIBRO, en_el_libro(indice))
            )
    return personas


#: A cuánto se amplía la zona de la cédula para leerla otra vez.
DPI_DE_LA_ZONA = 400
#: Cuánto se toma por encima de «portador» y por debajo de «juramento»: la
#: máquina escribe un poco por encima o por debajo de su renglón.
MARGEN_DE_LA_ZONA = 18.0

#: Una cédula escrita con sus puntos, suelta en el texto: «22.793.650», «50'849.361».
_CEDULA_CON_PUNTOS = re.compile(r"(?<![\d.,'])(\d{1,3}(?:[.,']\d{3}){2,3})(?![\d.,'])")


def _cedula_suelta(texto: str) -> str | None:
    """La cédula con sus puntos que trae la zona, si trae una sola."""
    halladas = {re.sub(r"\D", "", m) for m in _CEDULA_CON_PUNTOS.findall(texto)}
    validas = [c for c in halladas if 6 <= len(c) <= 11]
    return validas[0] if len(validas) == 1 else None


def _banda_de_la_cedula(trozos, ancho: float, alto: float) -> Band | None:
    """La franja de la cédula en la hoja: del renglón de «portador», o de su etiqueta, al de «juramento».

    Desde el 2026-12-11 también la etiqueta del catálogo («Cédula de
    Ciudadanía No.», ``etiquetas_del_formato``): el formato que la imprime sin
    «portador» delante quedaba sin zona y sin cédula.
    """
    arriba = [t.y0 for t in trozos if "portador" in t.texto.lower() or trae_la_etiqueta(t.texto, ETIQUETA_CEDULA)]
    if not arriba or not alto:
        return None
    desde = min(arriba)
    abajo = [t.y1 for t in trozos if re.search(r"juramento|expedida", t.texto, re.IGNORECASE) and t.y0 >= desde]
    hasta = max(abajo) if abajo else desde + alto * 0.1
    return Band(
        0.0,
        max(0.0, (desde - MARGEN_DE_LA_ZONA) / alto),
        1.0,
        min(1.0, (hasta + MARGEN_DE_LA_ZONA) / alto),
    )


#: Cuánto sube la letra a mano por encima del renglón impreso de «Alumno», y
#: cuánto baja, en alturas de ese renglón.
SOBRE_EL_RENGLON_DEL_ALUMNO = 2.0
BAJO_EL_RENGLON_DEL_ALUMNO = 1.0
#: Si el rótulo cierra su renglón -- pasa de esta fracción del ancho --, el
#: nombre va en el renglón de debajo, de margen a margen: los preparatorios de
#: 1951-1954 (UPD3859702). La franja es entonces el ancho entero y estos
#: renglones más abajo.
ROTULO_AL_FINAL_DEL_RENGLON = 0.6
BAJO_EL_ROTULO_AL_FINAL = 3.5


def _es_el_rotulo_del_alumno(texto: str) -> bool:
    """Si el trozo de la capa es el rótulo «Alumno», entero o pisado por la letra a mano; nunca «alumnos»."""
    letras = re.sub(r"[^a-z]", "", unicodedata.normalize("NFD", texto.lower()))
    if letras.startswith("alumnos") or letras.endswith("alumnos"):
        return False
    return bool(re.fullmatch(r"[\W_]*alumn[oa][\W_]*", texto, re.IGNORECASE)) or bool(
        re.match(r"(?:del)?a?lumn", letras) and len(letras) <= 14
    )


def _banda_del_alumno(trozos, ancho: float, alto: float) -> Band | None:
    """El renglón de «del Alumno …» del formulario de 1946-1975, desde el rótulo hasta el borde derecho.

    El nombre va a mano a la derecha de la palabra impresa «Alumno», que la
    capa del escáner trae con su caja: el renglón recortado y ampliado se lee
    mejor que la hoja entera (el operador, 2026-12-01: «al lado de la palabra
    alumno siempre va el nombre del alumno»). El primero de la hoja: el de más
    abajo es «examinaron al alumno en la mencionada Tesis».
    """
    if not alto or not ancho:
        return None
    # «Alumno__»: la raya del formulario pegada al rótulo (UPD3859700 pág. 11).
    # Y el rótulo que la letra a mano pisa y la capa trae fundido o roto:
    # «Alumno^£;;^^», «Alumn», «Alumnc», «del,^lumno» (2026-12-02: 26 actas de
    # la Forma F3-19 sin su renglón). «Alumnos», en plural, no.
    rotulos = [t for t in trozos if _es_el_rotulo_del_alumno(t.texto)]
    # El renglón del formulario empieza con «practicar el examen final de Grado
    # del Alumno ____»: «practicar», en el margen, la capa lo trae entero aunque
    # el rótulo se pierda (UPD3859700 pág. 77).
    practicar = min((t for t in trozos if re.fullmatch(r"[\W_]*practicar[\W_]*", t.texto, re.IGNORECASE)), key=lambda t: t.y0, default=None)
    rotulo = min(rotulos, key=lambda t: t.y0) if rotulos else None
    if practicar is not None and (rotulo is None or rotulo.y0 > practicar.y1 + (practicar.y1 - practicar.y0)):
        # Sin rótulo, o el que hay es el de más abajo («examinaron al alumno en
        # la mencionada Tesis»): el renglón de «practicar», desde «Grado».
        grado = next(
            (t for t in trozos if re.match(r"[\W_]*grado", t.texto, re.IGNORECASE) and abs(t.y0 - practicar.y0) < 6),
            None,
        )
        desde = grado.x0 if grado is not None else practicar.x1
        rotulo = replace(practicar, x0=desde)
    if rotulo is None:
        return None
    renglon = max(rotulo.y1 - rotulo.y0, 1.0)
    al_final = rotulo.x0 / ancho > ROTULO_AL_FINAL_DEL_RENGLON
    return Band(
        0.0 if al_final else max(0.0, (rotulo.x0 - 4) / ancho),
        max(0.0, (rotulo.y0 - SOBRE_EL_RENGLON_DEL_ALUMNO * renglon) / alto),
        1.0,
        min(1.0, (rotulo.y1 + (BAJO_EL_ROTULO_AL_FINAL if al_final else BAJO_EL_RENGLON_DEL_ALUMNO) * renglon) / alto),
    )


def _banda_del_nombre(trozos, ancho: float, alto: float) -> Band | None:
    """La franja del nombre en la hoja: del renglón de «al estudiante» al de «portador».

    Sin ellos, el renglón de «del Alumno» del formulario antiguo (``_banda_del_alumno``):
    sin franja, la relectura y la IA no miraban el nombre de esas actas, y
    salían «ACTA No. 13» (UPD3859700, 2026-12-01).
    """
    arriba = [t.y0 for t in trozos if re.search(r"estudiante|profesional", t.texto, re.IGNORECASE)]
    abajo = [t.y1 for t in trozos if "portador" in t.texto.lower()]
    if not arriba or not abajo or not alto:
        return _banda_del_alumno(trozos, ancho, alto)
    desde, hasta = min(arriba), max(abajo)
    if hasta <= desde:
        return None
    return Band(
        0.0,
        max(0.0, (desde - MARGEN_DE_LA_FRANJA_DEL_NOMBRE) / alto),
        1.0,
        min(1.0, (hasta + MARGEN_DE_LA_FRANJA_DEL_NOMBRE) / alto),
    )


def _faltan(acta: ActaDeConsejo) -> bool:
    """Si al acta le falta algo que su fila del inventario pide y que el papel puede traer."""
    if acta.rotulo == ROTULO_DE_CEREMONIA:
        return False
    if acta.rotulo == ROTULO_DE_GRADO:
        if acta.constancia:
            return not all((acta.numero, acta.fecha, acta.nombre))
        return not all((acta.numero, acta.fecha, acta.nombre, acta.titulo, acta.cedula))
    return acta.numero is None or acta.fecha is None


def _de_graduado(lecturas: list[_Lectura]) -> list[int]:
    """La posición de las actas de graduados, sin las hojas de las ceremonias."""
    return [
        indice
        for indice, lectura in enumerate(lecturas)
        if not lectura.tramo.ceremonia and lectura.acta.rotulo != ROTULO_DE_CEREMONIA
    ]


def _corregir_anios(lecturas: list[_Lectura]) -> None:
    """La fecha descartada por el año, recuperada si las vecinas dicen cuál era.

    «04-04-1927» en medio de una ceremonia del 04-04-1997 es esa ceremonia con
    el 9 mal leído; «16-01-2000» entre actas de 2008 es el 16-01-2008. La regla
    está en `corregir_anio`, y exige que la fecha corregida caiga entre las de
    las vecinas.
    """
    posiciones = _de_graduado(lecturas)
    fechas = [lecturas[i].acta.fecha for i in posiciones]
    for orden, indice in enumerate(posiciones):
        lectura = lecturas[indice]
        if lectura.acta.fecha is not None or lectura.fecha_leida is None:
            continue
        corregida = corregir_anio(
            lectura.fecha_leida,
            vecinas_de(fechas, orden),
            a_los_lados=igual_a_los_lados(fechas, orden),
        )
        if corregida is None:
            continue
        leida = lectura.fecha_leida.strftime("%d-%m-%Y")
        lectura.acta = replace(lectura.acta, fecha=corregida)
        lectura.fecha_descartada = None
        lectura.razonado.append(
            f"en el papel se leyó {leida}; la fecha se corrigió a "
            f"{corregida.strftime('%d-%m-%Y')} por las actas vecinas: revísela en el papel"
        )
        fechas[orden] = corregida


#: Cuántos años lejos de todas sus vecinas tiene que estar la fecha de un acta
#: manuscrita para corregirla: a uno, puede ser de verdad de otro año.
SALTO_DE_ANIO_DE_UN_EXAMEN = 2
#: Cuántas actas finales del libro tienen que decir el mismo título para dárselo
#: a la que no se dejó leer.
TITULOS_PARA_EL_LIBRO = 3


def _fecha_suelta(fechas: Sequence[date | None], orden: int) -> bool:
    """Si la fecha está a dos años o más de la anterior y de la siguiente que se leyeron.

    La primera y la última del libro no lo son: con una sola vecina mal leída
    no se sabe cuál de las dos es la suelta, y dejaban sin vecina a la otra.
    """
    leida = fechas[orden]
    anterior = next((fecha for fecha in reversed(fechas[:orden]) if fecha is not None), None)
    siguiente = next((fecha for fecha in fechas[orden + 1 :] if fecha is not None), None)
    if leida is None or anterior is None or siguiente is None:
        return False
    return all(abs(vecina.year - leida.year) >= SALTO_DE_ANIO_DE_UN_EXAMEN for vecina in (anterior, siguiente))


#: Cuántas fechas del libro a cada lado dicen el año del lugar (``_fechas_dentro_del_libro``).
VECINAS_DEL_LUGAR = 6


def _holgura_del_libro(documento: str) -> tuple[timedelta, str | None]:
    """La holgura del orden de las fechas de ese libro: la aprendida por el modelo de series, o la de siempre.

    Con el rastro del modelo cuando es suya: «la holgura de 3 día(s) que
    aprendió el modelo series v2». Nunca lanza.
    """
    from . import modelos_en_uso

    modelo = modelos_en_uso.activo("series")
    if modelo is None:
        return HOLGURA_DEL_ORDEN_DEL_LIBRO, None
    try:
        dias = int(modelo.modelo.holgura(libro_de(documento)))
    except Exception:  # noqa: BLE001 - sin modelo, la holgura de siempre
        logger.warning("el modelo de series no dio la holgura de %s", documento, exc_info=True)
        return HOLGURA_DEL_ORDEN_DEL_LIBRO, None
    # Nunca por debajo de la de siempre: una holgura menor relee más fechas, y
    # en un manuscrito con «OCR + IA» eso se paga. El operador eligió que el
    # bot aprenda sólo con modelos locales, sin gasto (2026-11-28): el modelo
    # puede hacerlo más tolerante, nunca más caro.
    if timedelta(days=dias) <= HOLGURA_DEL_ORDEN_DEL_LIBRO:
        return HOLGURA_DEL_ORDEN_DEL_LIBRO, None
    modelos_en_uso.contar_uso(modelo, decidio=True)
    return timedelta(days=dias), f"la holgura de {dias} día(s) que aprendió el modelo {modelo.nombre} v{modelo.version}"


def _vecinas_con_fecha(fechas: Sequence[date | None], orden: int) -> tuple[date | None, date | None]:
    """La fecha del acta anterior y la de la siguiente del libro, las más cercanas que la tienen."""
    anterior = next((fecha for fecha in reversed(fechas[:orden]) if fecha is not None), None)
    siguiente = next((fecha for fecha in fechas[orden + 1 :] if fecha is not None), None)
    return anterior, siguiente


def _con_el_anio_de_las_vecinas(leida: date, anterior: date, siguiente: date) -> date | None:
    """La fecha con el año de una vecina, si con él cae entre las dos; o con el de las dos, si es el mismo."""
    entre = []
    for anio in sorted({anterior.year, siguiente.year}):
        try:
            candidata = leida.replace(year=anio)
        except ValueError:  # un 29 de febrero
            continue
        if anterior <= candidata <= siguiente:
            entre.append(candidata)
    if len(entre) == 1:
        return entre[0]
    if anterior.year == siguiente.year:
        try:
            return leida.replace(year=anterior.year)
        except ValueError:
            return None
    return None


def _nombra_a_uno_en_su_ceremonia(texto: str) -> bool:
    """Si el acta de una ceremonia colectiva nombra a un solo alumno: «…del alumno: N. N.», sin lista de varios.

    «ACTA DE GRADO - Promoción - 1.972 - Graduación - Junio 29/73 … con el fin de
    acordar la nota final de grado del alumno: ROBERTO N. N.» es de un alumno:
    la promoción es la de la ceremonia (UPD3859700 pág. 108, 2026-12-02). El
    operador: «cuando es un documento dedicado a un estudiante, que se obligue a
    buscar el nombre… ya que sólo hay uno».
    """
    return (
        es_de_ceremonia_colectiva(texto)
        and not alumnos_de_varios(texto)
        and nombre_de_la_frase_del_acta([texto]) is not None
    )


def _es_de_un_solo_alumno(lectura: _Lectura) -> bool:
    """Si el acta es de un solo alumno: lo dice su hoja, o es un examen que no nombra a varios.

    La hoja lo dice en singular -- «del alumno N.», «el examen del Sr. N.» --
    (``habla_de_un_solo_alumno``). El examen de grado es de un alumno aunque
    el OCR no deje leer su frase: la pág. 67 de UPD3859683 salió en bucle,
    «de la V. de Francisco y Francisco…», y el papel dice «…del alumno Antonio
    N.» (2026-12-02). El de varios lo muestra con su lista (``varios_alumnos``).
    """
    if lectura.colectiva or lectura.varios_alumnos:
        return False
    if any(_nombra_a_uno_en_su_ceremonia(texto) for texto, _peso in lectura.textos):
        return True
    if any(habla_de_varios_alumnos(texto) for texto, _peso in lectura.textos):
        return False
    if any(habla_de_un_solo_alumno(texto) for texto, _peso in lectura.textos):
        return True
    return lectura.acta.examen is not None


#: Lo que dice la observación del acta de varios que no los nombra.
SIN_NOMBRARLOS = "sin nombrarlos"


def _las_de_varios_alumnos(lecturas: list[_Lectura], paginas: Sequence[str] = ()) -> None:
    """El acta que nombra a varios alumnos no lleva el nombre de uno solo.

    El operador, 2026-12-01, con un acta de calificación de 1913 que dice «los
    trabajos presentados por los alumnos A, B, C y D» (UPD3859683 pág. 27):
    salía con «CALIFICACION» y el nombre de uno de ellos, como si fuera de uno. La de varios lleva su identificador
    -- el acta, el examen, la fecha -- y la observación dice a quiénes nombra.
    No se le busca un nombre ni se le pregunta a la IA por uno solo.

    Si su primera hoja no los nombra, se buscan en las demás hojas del acta
    (``paginas``, el texto de cada hoja del libro): el acta de los exámenes de
    revisión de 1926 abre con las cuestiones y trae la lista -- «1º N. N., de
    18 años de edad…» -- en su segunda hoja (UPD3859689 hojas 62-65,
    2026-12-11). Salía «EXAMEN DE REVISION VARIOS ESTUDIANTES - fecha», sin
    ningún alumno, teniéndolos en el papel.
    """
    for lectura in lecturas:
        if lectura.acta.rotulo != ROTULO_DE_GRADO or lectura.tramo.ceremonia or lectura.colectiva:
            continue
        if str(lectura.acta.titulo or "").startswith(TITULOS_QUE_NO_SON_DE_GRADO):
            # La diligencia de posesión y el Jurado de Tesis son de una persona:
            # «Miembro del Jurado para los exámenes de admisión» no la hace de
            # varios alumnos (UPD3859678 hoja 25, 2026-12-07).
            continue
        # Lo que leyó la IA antes que la capa del escáner, y la capa limpia antes
        # que la sucia: de la capa sucia los nombres salen partidos -- «CARRILLO
        # CFFL BALLERO GONZA LO» -- y el primero nombra el PDF (UPD3859700 págs.
        # 110 y 112, 2026-12-02).
        textos = [texto for texto, _peso in sorted(lectura.textos, key=lambda par: (-par[1], capa_sucia(par[0])))]
        # Que es de varios lo dice cualquiera de sus lecturas: «de los alumnos que
        # finalizaron…» se lee a veces en una sola (UPD3859700 pág. 30).
        de_varios = any(
            habla_de_varios_alumnos(texto)
            or _LOS_ALUMNOS_EN_PLURAL.search(_plano_del_texto(texto))
            or es_de_ceremonia_colectiva(texto)
            for texto in textos
        )
        # Cada lectura con todo lo suyo, la mejor primero: la lista que la capa
        # sucia parte no gana a la tabla que leyó la IA (UPD3859700 pág. 29).
        alumnos = _la_lista_mas_entera(
            [
                (hallados, capa_sucia(texto))
                for texto in textos
                if len(hallados := _alumnos_de_la_lectura(texto, de_varios=de_varios)) >= 2
            ]
        )
        # Sólo lo que puede ser un alumno -- ni «DECLARO» ni «LAS MATERIAS DE
        # EXAMEN FUERON» --, y el apellido suelto con su nombre entero si la
        # tabla de calificaciones lo trae: «LARA» es «TOMAS R LARA» (2026-12-02).
        alumnos = [
            next(
                (entero for texto, _peso in lectura.textos if (entero := nombre_completo_en_la_tabla(alumno, texto))),
                alumno,
            )
            for alumno in alumnos
            if es_alumno_de_la_lista(alumno)
        ]
        alumnos = _sin_personas_pegadas(lectura, alumnos)
        if len(alumnos) < 2:
            alumnos = []
        if not alumnos:
            if not any(habla_de_varios_alumnos(texto) for texto, _peso in lectura.textos):
                continue
            if textos and habla_de_un_solo_alumno(textos[0]):
                # La mejor lectura -- la de la IA -- dice «del Alumno»: lo que
                # leyó otra, sucia, no la hace de varios sin nombrarlos
                # (UPD3859702 pág. 367, 2026-12-03).
                continue
            if any(_nombra_a_uno_en_su_ceremonia(texto) for texto, _peso in lectura.textos):
                # La de la ceremonia colectiva que nombra a uno es de uno: lleva su nombre.
                continue
            if de_la_nota := next((uno for texto in textos if len(uno := alumnos_de_la_nota_final(texto)) == 1), None):
                # «…la nota final de Grado de los alumnos que finalizaron…» con
                # un solo renglón de nota, «"<NOMBRE>--Tres setenta y tres
                # (3.73)"»: el formulario habla en plural, el acta es de uno
                # (UPD3859700 hoja 122; el operador, 2026-12-03: «esta está
                # dedicada a un solo estudiante»). Lleva su nombre.
                if not lectura.acta.nombre or not es_nombre_de_persona(lectura.acta.nombre):
                    lectura.acta = replace(lectura.acta, nombre=de_la_nota[0])
                continue
            # «El examen supletorio de los alumnos de Biología»: de varios, sin
            # nombrarlos (UPD3859689 págs. 15 y 17, 2026-12-02); salvo que su
            # lista venga en otra de sus hojas (2026-12-11).
            alumnos = _alumnos_de_sus_otras_hojas(lectura, paginas) or [SIN_NOMBRARLOS]
        lectura.varios_alumnos = tuple(alumnos)
        lectura.acta = replace(lectura.acta, nombre=None)
        lectura.nombre_dudoso = False
        lectura.razonado = [r for r in lectura.razonado if not r.startswith("nombre dudoso")]
        lectura.razonado.append(f"acta de varios alumnos ({'; '.join(alumnos)}): no lleva el nombre de uno solo")
        if alumnos != [SIN_NOMBRARLOS]:
            # Un PDF del acta y una fila del FUID por alumno, «NOMBRE - EXAMEN»
            # (el operador, 2026-11-30): como el libro colectivo de grado, con
            # la lista que escribe la frase del acta (``_filas_de_la_colectiva``).
            lectura.colectiva = True
            lectura.graduados = [
                GraduadoDelActa(orden=orden, nombre=nombre, puesto=orden) for orden, nombre in enumerate(alumnos, start=1)
            ]


def _sin_personas_pegadas(lectura: _Lectura, alumnos: list[str]) -> list[str]:
    """La lista de alumnos con cada persona en su renglón: la que la lectura juntó con otra, partida.

    «TELMO LARA RAFAEL PINO» son dos alumnos (UPD3859689 hoja 229,
    2026-12-14), y el primero nombra el PDF del acta. Se parten
    (``dos_personas_pegadas``) y va a Revisión: el corte se razonó, no se leyó.
    """
    partidos: list[str] = []
    for alumno in alumnos:
        palabras = alumno.split()
        if (corte := _corte_entre_dos_personas(palabras)) is None:
            partidos.append(alumno)
            continue
        dos = (" ".join(palabras[:corte]), " ".join(palabras[corte:]))
        partidos.extend(dos)
        _con_la_duda(
            lectura,
            f"el alumno «{alumno}» son dos personas juntas en la lectura: «{dos[0]}» y «{dos[1]}»; "
            "revíselo en el papel",
        )
    return partidos


def _alumnos_de_sus_otras_hojas(lectura: _Lectura, paginas: Sequence[str]) -> list[str]:
    """La lista numerada de alumnos que el acta de varios trae en otra de sus hojas; vacía si no trae una.

    Sólo la lista numerada -- «1º N. N., de 18 años de edad, natural de…» --,
    en el orden del papel y con las hojas seguidas, que la lista pasa de una a
    otra; cada alumno con forma de alumno (``es_alumno_de_la_lista``), y al
    menos dos. Las hojas de capa sucia no cuentan: parten los nombres.
    """
    hoja = lectura.tramo.desde + (lectura.acta.pagina or 1) - 1
    otras = [
        paginas[numero - 1]
        for numero in lectura.tramo.en_el_pdf
        if numero != hoja and 0 < numero <= len(paginas)
    ]
    texto = "\n".join(otra for otra in otras if otra and not capa_sucia(otra))
    if not texto or not (habla_de_varios_alumnos(texto) or _LOS_ALUMNOS_EN_PLURAL.search(_plano_del_texto(texto))):
        return []
    alumnos = [
        nombre
        for graduado in graduados_de_la_lista(texto)
        if (nombre := sin_la_nota_en_letras(graduado.nombre)) and es_alumno_de_la_lista(nombre)
    ]
    return alumnos if len(alumnos) >= 2 else []


def _alumnos_de_la_lectura(texto: str, *, de_varios: bool) -> list[str]:
    """Los alumnos que nombra una lectura del acta de varios: su lista numerada, su frase o su tabla de notas.

    La lista numerada, si la lectura habla de «los alumnos» -- «1- N. N. 2- N.
    N.», en su orden: el primero es el número 1 (UPD3859700 págs. 90, 93 y
    102) --, con el nombre entero de su renglón de la tabla cuando la lista lo
    corta en la inicial: «ELJAIEK G.» era el primero de «1-ELJAIEK G. ROBERTO---4,17»
    (pág. 102, con otro apellido en las pruebas). La tabla de notas, si alguna
    lectura dice que el acta es de varios: «…de los alumnos que finalizaron su
    Internado…, señores: N. N. 3,82 N. N. 4,30» (pág. 30, 2026-12-02).

    Cada alumno, anclado en el papel y con forma de nombre (el operador,
    2026-12-07: «antes de colocar un nombre, analiza que sea real y que de
    verdad vaya anclado al papel»). La lista numerada sólo antes de las
    cuestiones del examen: «…de los alumnos de esta Facultad N. N. y N. N.
    Declarado abierto el Jurado se dio a los alumnos examinandos las
    siguientes cuestiones: 1ª Órganos de la fecundación…» nombra a dos
    alumnos y ninguna cuestión es uno (UPD3859683). Y el acta que no los
    nombra en una frase, por sus calificaciones si el papel los escribe
    también en otro sitio (``alumnos_de_las_calificaciones``, UPD3859689 hoja 43).
    """
    if habla_de_varios_alumnos(texto) or _LOS_ALUMNOS_EN_PLURAL.search(_plano_del_texto(texto)):
        de_la_lista = [
            nombre
            for g in graduados_de_la_lista(antes_de_las_cuestiones(texto))
            if (nombre := sin_la_nota_en_letras(g.nombre)) and es_alumno_de_la_lista(nombre)
        ]
        if len(de_la_lista) >= 2:
            tabla = alumnos_de_la_tabla_de_notas(texto)
            return [
                next((entero for entero in tabla if clave(entero).startswith(f"{clave(nombre)} ")), nombre)
                for nombre in de_la_lista
            ]
    if len(de_la_frase := alumnos_de_varios(texto)) >= 2:
        return de_la_frase
    if len(calificados := alumnos_de_las_calificaciones(texto)) >= 2:
        return calificados
    return alumnos_de_la_tabla_de_notas(texto) if de_varios else []


#: Cuánto se parecen dos lecturas del mismo alumno de la lista: «ELJAIEK» y «ELJALEK».
PARECIDO_DEL_MISMO_ALUMNO = 0.8


def _mismo_de_la_lista(uno: str, otro: str) -> bool:
    """Si dos lecturas son el mismo alumno de la lista: casi iguales, o una es la otra cortada."""
    uno, otro = clave(uno), clave(otro)
    return (
        uno.startswith(f"{otro} ")
        or otro.startswith(f"{uno} ")
        or difflib.SequenceMatcher(None, uno, otro).ratio() >= PARECIDO_DEL_MISMO_ALUMNO
    )


def _la_lista_mas_entera(listas: list[tuple[list[str], bool]]) -> list[str]:
    """La lista de la mejor lectura, seguida con lo que otra lectura limpia lee de más.

    Cada lista va con si salió de una capa sucia. La IA a veces deja la lista a
    medias -- «1- N. N. 2- N. N.» y nada más -- y la capa limpia la trae entera
    (UPD3859700 pág. 102, 2026-12-02). La sigue sólo una lista que empieza con
    los mismos alumnos en el mismo orden, y nunca la de una capa sucia, que
    parte los nombres.
    """
    if not listas:
        return []
    principal = listas[0][0]
    for otra, sucia in sorted(listas[1:], key=lambda par: -len(par[0])):
        if not sucia and len(otra) > len(principal) and all(map(_mismo_de_la_lista, principal, otra)):
            return [*principal, *otra[len(principal) :]]
    return principal


def _los_examenes(lecturas: list[_Lectura]) -> None:
    """Las actas manuscritas de examen (1924-1946), con el título completo y el año que corrigen sus vecinas.

    La IA lee la cifra a mano y a veces la cambia: «21-03-1921» entre actas del
    20 y el 25 de marzo de 1926 es el 21-03-1926 (UPD3859999). En un libro
    manuscrito no se descarta ninguna fecha -- la leyó la IA, y la regla de las
    fuera de lugar es contra el OCR gratis --: sólo se corrige la que sus
    vecinas corrigen sin dudas, y se dice.

    Sin dudas es: la leída está a dos años o más de la anterior y de la
    siguiente, y con el año de una de ellas cae entre las dos; o las dos son
    del mismo año, y es ése -- en el libro van casi en orden, el 22, el 21, el
    25 de marzo --. A un año, el acta puede ser de verdad del año de al lado; y
    la primera del libro no tiene anterior: el 04-07-1924 que abre UPD3860000
    va antes de las de 1925, y corregido a 1925 quedaba mal. Una fecha suelta
    no sirve de vecina de otra: 05-08-1916 y 16-08-1906 seguidas, entre
    octubre de 1925 y septiembre de 1926 (UPD3860000), son agosto de 1926.
    """
    posiciones = [
        indice
        for indice, lectura in enumerate(lecturas)
        if not lectura.tramo.ceremonia and lectura.acta.examen is not None
    ]
    # El examen que la hoja no dice -- «Preparatorio» ilegible -- es el de sus
    # vecinas, si las dos dicen el mismo: el libro va por tramos, los finales y
    # después los preparatorios. Si discrepan, queda «ACTA DE EXAMEN DE GRADO».
    dichos = [lecturas[indice].acta.examen for indice in posiciones]
    for orden, indice in enumerate(posiciones):
        if dichos[orden] != EXAMEN_SIN_DECIR:
            continue
        anterior = next((examen for examen in reversed(dichos[:orden]) if examen), None)
        siguiente = next((examen for examen in dichos[orden + 1 :] if examen), None)
        examen = anterior if siguiente is None or anterior == siguiente else siguiente if anterior is None else None
        if examen is None:
            continue
        lectura = lecturas[indice]
        lectura.acta = replace(lectura.acta, examen=examen)
        lectura.razonado.append(
            f"la hoja no deja leer qué examen fue; se tomó {examen.lower()}, como las actas vecinas: revíselo en el papel"
        )
    for indice in posiciones:
        acta = lecturas[indice].acta
        titulo = titulo_del_examen(acta.examen, acta.titulo)
        if titulo != acta.titulo:
            # Las dudas del título leído se van con él; las del nombre se quedan.
            viejas, nuevas = dudas_de(acta.nombre, acta.titulo), dudas_de(acta.nombre, titulo)
            dudas = tuple(d for d in acta.dudas if d not in viejas or d in nuevas)
            lecturas[indice].acta = replace(
                acta, titulo=titulo, dudas=(*dudas, *(d for d in nuevas if d not in dudas))
            )
    # El título del final que no se leyó es el que confieren todas las demás
    # actas finales del libro, si todas dicen el mismo: DOCTOR EN MEDICINA Y
    # CIRUGIA en las 136 de UPD3860000 que se leyeron. Se dice.
    finales = [lecturas[indice] for indice in posiciones if lecturas[indice].acta.examen == EXAMEN_FINAL]
    conferidos = {lectura.acta.titulo for lectura in finales if lectura.acta.titulo}
    if len(conferidos) == 1 and sum(1 for lectura in finales if lectura.acta.titulo) >= TITULOS_PARA_EL_LIBRO:
        (conferido,) = conferidos
        for lectura in finales:
            if not lectura.acta.titulo:
                lectura.acta = replace(lectura.acta, titulo=conferido)
                lectura.razonado.append(
                    f"el título no se pudo leer; es el que confieren todas las actas finales del libro, "
                    f"{conferido}: revíselo en el papel"
                )
    # El número del examen de Odontología que la IA leyó mal -- «Acta No.
    # 1520» por la 152, «Acta 49» por la 9 --, por la serie del libro: van de
    # uno en uno (2026-11-28). Se dice. El que no se leyó no se rellena: el
    # inventario lleva sólo lo que el papel imprime (el operador, 2026-12-10);
    # el de la serie va a la nota, para quien revise.
    leidos = [lecturas[indice].acta.numero for indice in posiciones]
    for orden, corregido in enumerate(numeros_de_la_serie(leidos)):
        if corregido is None:
            continue
        lectura = lecturas[posiciones[orden]]
        leido = lectura.acta.numero
        if not leido:
            lectura.razonado.append(
                f"el número del acta no se leyó; por la serie del libro sería el {corregido}: "
                "no va al inventario, revíselo en el papel"
            )
            continue
        lectura.acta = replace(lectura.acta, numero=corregido)
        lectura.razonado.append(
            f"el número del acta se leyó «{leido}» y es el {corregido} de la serie del libro: revíselo en el papel"
        )
    fechas = [lecturas[indice].acta.fecha for indice in posiciones]
    sueltas = {orden for orden in range(len(fechas)) if _fecha_suelta(fechas, orden)}
    for orden in sorted(sueltas):
        leida = fechas[orden]
        anterior = next((fechas[otro] for otro in range(orden - 1, -1, -1) if fechas[otro] and otro not in sueltas), None)
        siguiente = next((fechas[otro] for otro in range(orden + 1, len(fechas)) if fechas[otro] and otro not in sueltas), None)
        if leida is None or anterior is None or siguiente is None:
            continue
        corregida = _con_el_anio_de_las_vecinas(leida, anterior, siguiente)
        if corregida is None or corregida == leida:
            continue
        indice = posiciones[orden]
        lectura = lecturas[indice]
        lectura.acta = replace(lectura.acta, fecha=corregida)
        lectura.razonado.append(
            f"en el papel se leyó {leida.strftime('%d-%m-%Y')}; la fecha se corrigió a "
            f"{corregida.strftime('%d-%m-%Y')} por las actas vecinas: revísela en el papel"
        )
        fechas[orden] = corregida


def _es_lo_cosido(encabezado: object) -> bool:
    """Si la hoja que no es un acta es una lista, una carta o una constancia cosida en el libro (2026-11-27)."""
    return es_encabezado_con_fila(encabezado) or str(encabezado or "").startswith(ROTULO_DE_CALIFICACIONES)


def _por_la_resolucion_de_la_ceremonia(lecturas: list[_Lectura], paginas: Sequence[str] = ()) -> None:
    """La fecha de un acta de grado que no se leyó: la de las hojas de su ceremonia.

    Cada ceremonia del libro va precedida de su resolución, que dice el día:
    «el día viernes 22 de julio del año 2005». En UPD3859825 35 de 81 actas
    salían sin fecha y sus vecinas tampoco la traían (Secretaría 3292,
    2026-10-31). Sólo para las que no la tienen: una fecha leída no se pisa.

    El día es el que la resolución autoriza (``dia_de_la_ceremonia``), no el
    de su firma: con sus dos hojas en un PDF, la resolución de UPD3859821 págs.
    81-82 se firmó el 01-04-2005 para la ceremonia del 15 (2026-11-29).
    """
    de_la_ceremonia = None
    for lectura in lecturas:
        if lectura.tramo.ceremonia:
            # La lista, la carta, la constancia cosidas en el libro no dicen el
            # día de la ceremonia: el 01-01-1984 de una lista del periodo o el
            # 15-04-1999 de una carta no son la fecha de un grado (2026-11-27).
            if not _es_lo_cosido(lectura.acta.sesion):
                propia = lectura.acta.fecha
                textos = [paginas[p - 1] for p in lectura.tramo.en_el_pdf if 0 < p <= len(paginas)]
                autorizado = dia_de_la_ceremonia(" ".join([*textos, lectura.acta.sesion or ""]), propia.year if propia else None)
                de_la_ceremonia = autorizado or propia or de_la_ceremonia
            continue
        acta = lectura.acta
        if acta.rotulo != ROTULO_DE_GRADO or acta.fecha is not None or de_la_ceremonia is None:
            continue
        if str(acta.titulo or "").startswith(TITULOS_QUE_NO_SON_DE_GRADO):
            # La diligencia de posesión y el Jurado de Tesis no son de ninguna
            # ceremonia: la portada del libro de posesiones de 1946-1947 le daba
            # su 25-04-1946 a la del 3 de mayo (UPD3859676 hoja 9, 2026-12-10).
            continue
        if acta.examen is not None:
            # El examen manuscrito no es de una ceremonia: la resolución de 1972
            # que abre «ACTAS DE GRADO 1960-1965» le daba su fecha a los
            # exámenes de 1961 a 1965 que no la dejaban leer (2026-11-28).
            continue
        lectura.acta = replace(acta, fecha=de_la_ceremonia)
        lectura.fecha_descartada = None
        lectura.razonado.append(
            f"la fecha no se pudo leer y es la de la resolución de su ceremonia ({de_la_ceremonia.strftime('%d-%m-%Y')})"
        )


def _por_la_ceremonia(lecturas: list[_Lectura]) -> None:
    """La fecha y el número de un acta de grado, de las de su misma ceremonia.

    En un libro de grados las actas de una ceremonia van seguidas y comparten
    número y fecha: decenas de «ACTA DE GRADO No. 03» del 10-09-1999. Un acta
    sin fecha legible entre dos del 10-09-1999 que llevan su mismo número es
    del 10-09-1999; y una sin número entre dos «No. 03» de su misma fecha es la
    03. Con vecinas que no coinciden no se deduce nada.
    """
    # Las actas colectivas no: cada una es su propia ceremonia, con su número
    # (UPD3859802, 2026-11-12).
    posiciones = [
        i for i in _de_graduado(lecturas)
        if lecturas[i].acta.rotulo == ROTULO_DE_GRADO and not lecturas[i].acta.constancia and not lecturas[i].colectiva
    ]
    if len(posiciones) < 3:
        return
    actas = [lecturas[i].acta for i in posiciones]
    fechas = [acta.fecha for acta in actas]
    numeros = [acta.numero for acta in actas]
    for orden, indice in enumerate(posiciones):
        lectura = lecturas[indice]
        acta = lectura.acta
        if acta.fecha is None:
            fecha = igual_a_los_lados(fechas, orden)
            anterior = next((n for f, n in zip(reversed(fechas[:orden]), reversed(numeros[:orden]), strict=True) if f is not None), None)
            if fecha is not None and (acta.numero is None or mismo_numero(acta.numero, anterior)):
                lectura.acta = replace(lectura.acta, fecha=fecha)
                lectura.fecha_descartada = None
                lectura.razonado.append(
                    f"la fecha no se pudo leer y es la de su ceremonia ({fecha.strftime('%d-%m-%Y')}): "
                    "la llevan las actas de antes y de después"
                )
        if acta.numero is None:
            claves = [str(int(re.sub(r"\D", "", n))) if n and re.sub(r"\D", "", n) else None for n in numeros]
            clave = igual_a_los_lados(claves, orden)
            if clave is None:
                continue
            anterior = next(n for n, c in zip(reversed(numeros[:orden]), reversed(claves[:orden]), strict=True) if c == clave)
            fechas_al_lado = {f for f, c in zip(fechas, claves, strict=True) if c == clave and f is not None}
            propia = lectura.acta.fecha
            if propia is None or propia in fechas_al_lado:
                lectura.acta = replace(lectura.acta, numero=anterior)
                lectura.razonado.append(
                    f"el número no se pudo leer y es el de su ceremonia (No. {anterior}): "
                    "lo llevan las actas de antes y de después"
                )


#: El formulario de las actas de 2003 a 2006 con la fecha sin llenar: «FECHA: HORA: 07:00».
_FECHA_EN_BLANCO = re.compile(r"\bFECHA\s*:\s*HORA\s*:")
#: La cabecera de una hoja que no es la primera del acta: «Pagina 02».
_PAGINA_DE_EN_MEDIO = re.compile(r"\bP[AÁ]GINA\s*(0?[2-9]|[1-9]\d)\b")


def _fechas_del_cuerpo(paginas: list[str], lecturas: list[_Lectura]) -> None:
    """La fecha de un acta de consejo cuyo encabezado no trae el día.

    «ACTA CONSEJO DE FACULTAD ORDINARIO No. 017 — Diciembre de 2006»: el día
    se busca en el cuerpo del acta, en una fecha de ese mismo mes y año. Si no
    aparece, se entrega el mes y el año -- «12-2006» --, que es lo que el papel
    dice, en vez de una celda vacía.
    """
    for lectura in lecturas:
        acta = lectura.acta
        if acta.fecha is not None or acta.rotulo != "ACTA" or lectura.fecha_leida is not None:
            continue
        hojas = paginas[lectura.tramo.desde - 1 : lectura.tramo.hasta]
        if not hojas:
            continue
        cabeza = hojas[(acta.pagina or 1) - 1] if acta.pagina and acta.pagina <= len(hojas) else hojas[0]
        parcial = mes_y_anio(cabeza)
        if parcial is None:
            # La capa pone las etiquetas en una columna y los valores en otra
            # -- «FECHA: HORA: LUGAR:» y luego «Diciembre de 2006 07:00» --, así
            # que el campo sólo está en blanco si además no hay fecha ninguna.
            plana = " ".join(cabeza.upper().split())
            sin_primera = _PAGINA_DE_EN_MEDIO.search(plana[:300])
            if sin_primera:
                lectura.razonado.append(
                    f"falta la primera hoja del acta en el escaneo: la primera que hay dice "
                    f"«Página {sin_primera.group(1)}», y la fecha va en la hoja que falta"
                )
            elif _FECHA_EN_BLANCO.search(plana):
                lectura.razonado.append(
                    "el papel trae el campo «FECHA:» en blanco: el acta no dice su fecha"
                )
            continue
        mes, anio = parcial
        del_cuerpo = next(
            (f for hoja in hojas for f in fechas_de(hoja) if (f.month, f.year) == (mes, anio)),
            None,
        )
        if del_cuerpo is not None:
            lectura.acta = replace(acta, fecha=del_cuerpo)
            lectura.razonado.append(
                "el encabezado sólo dice el mes y el año; el día se tomó de la fecha "
                f"del mismo mes que trae el cuerpo del acta ({del_cuerpo.strftime('%d-%m-%Y')}): revísela"
            )
        else:
            lectura.fecha_parcial = f"{mes:02d}-{anio}"
            lectura.razonado.append(
                f"el acta sólo dice el mes y el año ({mes:02d}-{anio}), sin el día"
            )


def _encadenar_folios(lecturas: list[_Lectura]) -> None:
    """Los folios de un libro, cuadrados acta con acta por la foliación seguida.

    Cada frontera entre dos actas se lee dos veces -- el final de una, el
    principio de la siguiente --, y donde coinciden es segura. Lo que no se leyó
    o se leyó mal se deduce contando hojas desde la frontera segura más cercana,
    y esa acta lo dice en sus observaciones para que alguien lo mire.
    """
    cadena = folios_del_libro([(lectura.numeros, len(lectura.foliadas)) for lectura in lecturas])
    if cadena is None:
        return
    for lectura, folio in zip(lecturas, cadena, strict=True):
        if (lectura.folios.inicial, lectura.folios.final) == (folio.inicial, folio.final):
            continue
        leido = ", ".join(str(numero) for numero in lectura.numeros) or "ningún número"
        lectura.folios = FoliosDelActa(
            inicial=folio.inicial, final=folio.final, foliadas=len(lectura.foliadas)
        )
        lectura.deducido = (
            _AJUSTADO if folio.leido else _ENCADENADO
        ).format(leido=leido)


def _completar_por_continuidad(lecturas: list[_Lectura]) -> None:
    """Los folios de las actas de un libro que no se leyeron, deducidos de las vecinas."""
    if len(lecturas) < 2:
        return
    tramos = [
        (lectura.folios.inicial, lectura.folios.final, len(lectura.foliadas))
        for lectura in lecturas
    ]
    for indice, (inicial, final, deducido) in enumerate(folios_por_continuidad(tramos)):
        if not deducido:
            continue
        antes = next(t[1] for t in reversed(tramos[:indice]) if t[1] is not None)
        despues = next(t[0] for t in tramos[indice + 1 :] if t[0] is not None)
        lectura = lecturas[indice]
        lectura.folios = FoliosDelActa(inicial=inicial, final=final, foliadas=len(lectura.foliadas))
        lectura.deducido = _DEDUCIDO.format(antes=antes, despues=despues)


def _paginas_foliadas(source: PageSource) -> list[int] | None:
    """Las páginas con tinta en la esquina del folio, contando píxeles y sin leer.

    ``None`` cuando la fuente no sabe medir, que no es lo mismo que «ninguna
    está foliada»: quien pregunta decide qué hacer sin la medida.
    """
    medir = getattr(source, "ink_of", None)
    if medir is None:
        return None
    banda = Band(*BANDA_DEL_FOLIO)
    foliadas: list[int] = []
    for pagina in range(1, source.page_count + 1):
        try:
            trazo = medir(pagina, banda)
        except Exception:  # noqa: BLE001 - una esquina sin medir no es una sin folio
            logger.debug("no se pudo medir la esquina de la página %s", pagina)
            continue
        if trazo is not None and trazo[0] >= TRAZO_DE_FOLIO:
            foliadas.append(pagina)
    return foliadas


def _fila(
    lectura: _Lectura,
    *,
    archivo: str,
    carpeta: str,
    ilegibles: list[int],
    por_eleccion: str | None = None,
) -> FilaDeActa:
    """La fila del inventario de un acta.

    Lo que falta porque el operador eligió leer sin la ayuda de pago -- el
    folio manuscrito, el resumen -- no se anota en cada fila: no es una falta
    de esa acta sino de la corrida, y repetido en ciento setenta filas tapaba
    las observaciones que sí piden mirar el papel. Lo dice una vez la cabecera
    del Excel.
    """
    acta, folios, tramo = lectura.acta, lectura.folios, lectura.tramo
    if acta.rotulo in (ROTULO_DE_CEREMONIA, ROTULO_DE_GRADO):
        fila = _fila_de_grado(lectura, archivo=archivo, carpeta=carpeta, ilegibles=ilegibles)
        return replace(fila, revision_del_nombre=lectura.revision_del_nombre) if lectura.revision_del_nombre else fila
    sin_resumen = None if lectura.sin_resumen == por_eleccion else lectura.sin_resumen
    if folios.motivo == SIN_IA_PARA_EL_FOLIO:
        folios = replace(folios, motivo=None)
    avisos = _advertencias(acta, folios, ilegibles, sin_resumen)
    if lectura.fecha_descartada:
        avisos = [
            lectura.fecha_descartada if aviso == "no se encontró la fecha de la sesión" else aviso
            for aviso in avisos
        ]
    if lectura.deducido:
        avisos = [lectura.deducido, *[a for a in avisos if not a.startswith("sin folio inicial")]]
    if lectura.nota_del_nombre:
        avisos.insert(0, lectura.nota_del_nombre)
    if lectura.fecha_parcial or any(
        "«FECHA:» en blanco" in r or "falta la primera hoja" in r for r in lectura.razonado
    ):
        avisos = [a for a in avisos if a != "no se encontró la fecha de la sesión"]
    avisos.extend(lectura.razonado)
    return FilaDeActa(
        archivo=archivo,
        acta=acta.encabezado or NO_APLICA,
        # Día, mes y año: «25-10-2012». Es como lo pidió el operador para el
        # inventario, y como se ordena y se filtra en Excel sin traducir nada.
        fecha=(
            acta.fecha.strftime("%d-%m-%Y") if acta.fecha else (lectura.fecha_parcial or NO_APLICA)
        ),
        folio_inicial=folios.inicial if folios.inicial is not None else NO_APLICA,
        folio_final=folios.final if folios.final is not None else NO_APLICA,
        folios=folios.cantidad or folios.foliadas or tramo.paginas,
        resumen=lectura.resumen or NO_APLICA,
        observaciones="; ".join(avisos),
        carpeta=carpeta,
        pagina_inicial=tramo.desde,
        pagina_final=tramo.hasta,
        # «15 BIS»: el número es el de la sesión anterior, y lo que la distingue
        # tiene que llegar al consecutivo del FUID.
        numero=f"{acta.numero} BIS" if acta.numero and acta.bis else acta.numero or "",
        piezas=resumen_de_piezas(lectura.piezas),
        organo=acta.organo or "",
    )


#: Cuántas palabras puede tener un nombre completo.
PALABRAS_DE_UN_NOMBRE = 6


def _lo_completa(nombre: str, otro: str) -> bool:
    """Si ``otro`` es ``nombre`` con más palabras -- todas con forma de nombre --, en el mismo orden."""
    una, otra = [clave(p) for p in nombre.split()], [clave(p) for p in otro.split()]
    if len(otra) <= len(una) or len(otra) > PALABRAS_DE_UN_NOMBRE:
        return False
    sobrantes = list(otra)
    for palabra in una:
        if palabra not in sobrantes:
            return False
        sobrantes.remove(palabra)
    orden = [p for p in otra if p in una]
    return orden == una and all(parece_palabra_de_nombre(p) for p in sobrantes)


def _con_la_cola_del_renglon(lectura: _Lectura) -> None:
    """El nombre del OCR completado con el apellido que la IA ve delante de «portador» (``nombre_con_la_cola_del_renglon``)."""
    acta = lectura.acta
    completo = nombre_con_la_cola_del_renglon(acta.nombre, lectura.texto_de_la_ia or "", acta.titulo)
    if completo is None:
        return
    lectura.razonado.append(
        f"el nombre sigue en el renglón de «portador», que la IA sí leyó: «{acta.nombre}» quedó «{completo}»; "
        "revíselo en el papel"
    )
    lectura.acta = replace(acta, nombre=completo)


def _nombre_de_la_ia(lectura: _Lectura, conocidas: set[str]) -> None:
    """El nombre del graduado, cruzado con el que leyó la IA en su hoja, como los demás datos.

    El voto entre lecturas se quedaba a veces con el del OCR aunque la IA lo
    leyera bien: «IIEI ANA ESTHER» por LILIANA ESTHER, «… SALGUEDO MNANNE» por
    LUZ MARINA HOWARD SALGUEDO (UPD3859803, Odontología, devuelto por el
    cliente; comprobado en el papel el 2026-10-31). Si la IA leyó en la frase
    «al estudiante …» un nombre de dos palabras o más, todas con forma de
    nombre, manda la IA; si discrepa del OCR, se anota para revisarlo.
    """
    if not lectura.texto_de_la_ia:
        return
    acta = lectura.acta
    # La frase «al estudiante …» de los libros de los 90, o el renglón propio
    # del nombre en las actas de hoy, que sólo ve el lector del acta de grado.
    # En una constancia, el que ella señala: la frase de la zona tomaría a la
    # decana o a la secretaria que firman.
    de_la_hoja = leer_acta_de_grado([lectura.texto_de_la_ia]).nombre
    de_la_zona = zona_del_nombre(lectura.texto_de_la_ia, titulo=acta.titulo, conocidas=conocidas)
    if lectura.datos_de_la_ia.get("nombre"):
        # Lo que el lector de texto entendió, ya validado contra la hoja: con
        # el nombre partido o corrido de su renglón es el único que lo junta.
        leido = str(lectura.datos_de_la_ia["nombre"])
    elif acta.constancia:
        leido = de_la_hoja
    else:
        leido = de_la_zona or de_la_hoja
    # «LUZ FELFLE CASTILLA» y, en otra lectura de la misma hoja, «FAIMA LUZ
    # FELFLE CASTILLA»: la que lo dice entero (UPD3859808 pág. 96), si lo que
    # añade tiene forma de nombre.
    for otro in (de_la_hoja, de_la_zona):
        if leido and otro and _lo_completa(leido, otro) and not acta.constancia:
            leido = otro
    palabras = (leido or "").split()
    if len(palabras) < 2 or not all(parece_palabra_de_nombre(clave(palabra)) for palabra in palabras):
        _con_la_cola_del_renglon(lectura)
        return
    # Un renglón del título no es un nombre: la IA leyó «CON ENFASIS EN
    # NEUROCIRUGIA» en el renglón del graduado, ganó, y la limpieza dejó el
    # nombre vacío (Odontología, UPD3859813 pág. 163, 2026-11-12).
    del_titulo = {clave(p) for p in (acta.titulo or "").split()} | VOCABULARIO_DE_LOS_TITULOS | {"CON", "EN"}
    if sum(clave(p) in del_titulo for p in palabras) * 2 >= len(palabras):
        lectura.razonado.append(f"el nombre: la IA leyó «{leido}», que es del título; se dejó el del OCR")
        _con_la_cola_del_renglon(lectura)
        return
    lectura.nombre_dudoso = False
    actual = acta.nombre or ""
    if [clave(p) for p in actual.split()] == [clave(p) for p in palabras]:
        return
    lectura.acta = replace(
        acta, nombre=leido, dudas=tuple(d for d in acta.dudas if not d.startswith("el nombre"))
    )
    if actual:
        lectura.razonado.append(
            f"el nombre: el OCR leyó {actual} y la IA {leido}; se dejó lo de la IA: revíselo en el papel"
        )


def _con_las_anuladas(
    source: PageSource, filas: list[FilaDeActa], lector: LectorDeAnuladas, control: RunControl
) -> list[FilaDeActa]:
    """Las filas del libro con las actas anuladas a mano marcadas: se mira entera la primera hoja de las sospechosas.

    UPD3859712, Consejo Directivo de Medicina, 1961: las hojas 74-77 (Acta 7)
    y 78-81 (Acta 8) van tachadas con una X y «Anulada» en diagonal, y las
    82-90 las reescriben en limpio. Sólo se miran las sesiones que repiten
    número en su serie y la anterior a cada una (``sospechosas_de_anuladas``),
    con la IA y una hoja por consulta. Lo que no se pudo mirar se queda como
    estaba.
    """
    numeros = [fila.numero for fila in filas]
    anios = [fecha.year if (fecha := _fecha_de_la_fila(fila.fecha)) else None for fila in filas]
    sospechosas = sospechosas_de_anuladas(numeros, anios)
    if not sospechosas:
        return filas
    hechas = list(filas)
    with hilos(LECTURAS_A_LA_VEZ) as proveedor:
        vuelo: list[tuple[int, Future]] = []
        for indice in sospechosas:
            control.check()
            pagina = filas[indice].pagina_inicial
            imagen = lector.armar_la_hoja(source, pagina)
            if imagen:
                vuelo.append((indice, proveedor.submit(lector.esta_anulada, imagen, pagina)))
        for indice, futuro in vuelo:
            aguardar(futuro, control)
            try:
                anulada = futuro.result()
            except Exception:  # noqa: BLE001 - la hoja se queda sin mirar
                logger.warning("no se pudo ver si la página %s está anulada", filas[indice].pagina_inicial, exc_info=True)
                continue
            if anulada is not True:
                continue
            fila = filas[indice]
            nota = (
                f"acta anulada: la hoja {fila.pagina_inicial} va tachada a mano con «Anulada» encima "
                "(lo vio la IA); revísela en el papel"
            )
            hechas[indice] = replace(
                fila, anulada=True, observaciones="; ".join(p for p in (nota, fila.observaciones) if p)
            )
    return hechas


def _con_la_duda(lectura: _Lectura, nota: str, *, numero: str | None = None) -> None:
    """La lectura con lo que hay que mirar en el papel: en sus dudas (a Revisión) y en lo razonado; y su número, si cambia."""
    dudas = lectura.acta.dudas if nota in lectura.acta.dudas else (*lectura.acta.dudas, nota)
    lectura.acta = replace(lectura.acta, dudas=dudas, **({"numero": numero} if numero is not None else {}))
    lectura.razonado.append(nota)


def _con_el_numero_de_la_serie(filas: list[FilaDeActa]) -> list[FilaDeActa]:
    """Las filas de un libro con el número truncado deducido de sus vecinas, ya en el trabajo.

    La deducción se hacía sólo al juntar la carpeta: el FUID decía la 013, pero
    el PDF dividido ya se había escrito «04_ACTA-EXTRAORDINARIA-NO-01…»
    (UPD3859789, 2026-10-31). Ahora se hace antes de nombrar las sesiones.
    """
    # La anulada no cuenta en la serie: repite el número de su copia en limpio.
    vivas = [fila for fila in filas if not fila.anulada]
    datos = [
        {"archivo": "", "numero": fila.numero, "fecha": fila.fecha, "observaciones": fila.observaciones}
        for fila in vivas
    ]
    _anio_por_las_vecinas(datos)
    _numero_por_la_serie(datos)
    _numero_por_la_serie_del_anio(datos)
    corregidas = {id(fila): dato for fila, dato in zip(vivas, datos, strict=True)}
    hechas = []
    for fila in filas:
        dato = corregidas.get(id(fila))
        if dato is None:
            hechas.append(fila)
            continue
        if dato["fecha"] != fila.fecha:
            fila = replace(fila, fecha=str(dato["fecha"]), observaciones=str(dato["observaciones"]))
        numero = str(dato["numero"])
        if numero != fila.numero and fila.numero:
            fila = replace(
                fila,
                numero=numero,
                acta=re.sub(rf"No\. {re.escape(fila.numero)}\b", f"No. {numero}", fila.acta),
                observaciones=str(dato["observaciones"]),
            )
        elif numero != fila.numero:
            fila = replace(
                fila,
                numero=numero,
                acta=f"ACTA No. {numero}" if fila.acta in ("", NO_APLICA) else fila.acta,
                observaciones=str(dato["observaciones"]),
            )
        hechas.append(fila)
    return hechas


def _con_las_previas(fila: FilaDeActa, lectura: _Lectura, previas: tuple[int, int]) -> FilaDeActa:
    """La primera sesión del libro con las hojas que se escanearon delante de ella.

    En los libros de Odontología medidos (UPD3859787, 3859789, 3859793, 3859796:
    de 31 a 93 páginas) lo que va delante de la primera acta son sus anexos,
    escaneados antes que ella. Salían en un PDF aparte y sin fila, y la UPD
    sumaba en el FUID menos folios de los que cuenta el cliente. Ahora van
    dentro de la primera sesión, como un anexo más, y su fila los cuenta.
    """
    desde, hasta = previas
    lectura.piezas = [PiezaDeActa(ANEXO, desde, hasta), *lectura.piezas]
    paginas = hasta - desde + 1
    aviso = (
        f"lleva delante, como anexo, las páginas {desde} a {hasta} del PDF, "
        "escaneadas antes que el acta"
    )
    return replace(
        fila,
        pagina_inicial=desde,
        folios=fila.folios + paginas,
        observaciones="; ".join(a for a in (aviso, fila.observaciones) if a),
        piezas=resumen_de_piezas(lectura.piezas),
    )


def _escrito_a_mano(paginas: Sequence[str]) -> bool:
    """Si el libro está escrito a mano, por lo que ya se leyó: casi ninguna hoja trae las palabras de un acta impresa.

    La misma medida que ``_es_manuscrito``, pero sobre el texto leído (la capa
    y, donde no había, Tesseract): un libro a máquina escaneado sin capa no es
    un manuscrito.
    """
    if len(paginas) < PAGINAS_PARA_JUZGAR_LA_LETRA:
        return False
    impresas = 0
    for texto in paginas:
        plano = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()
        if sum(1 for palabra in _PALABRAS_DE_UN_ACTA_IMPRESA if palabra in plano) >= 2:
            impresas += 1
    return impresas < len(paginas) * PARTE_IMPRESA_DE_UN_LIBRO_A_MAQUINA


#: Lo que completa el título del libro y no es una cola del formulario:
#: «ODONTOLOGO CIRUJANO», el del acta del Consejo Directivo de 1980.
_COLA_DEL_TITULO = frozenset({"CIRUJANO", "CIRUJANA"})
#: Desde cuántas actas el título que más se repite es el del libro, y qué
#: parte de ellas tiene que llevarlo (2026-11-27: 723 de 1.101 ODONTOLOGO).
ACTAS_PARA_EL_TITULO_DEL_LIBRO = 5
PARTE_PARA_EL_TITULO_DEL_LIBRO = 0.5
#: Cuánto se tiene que parecer, letra por letra y con las confusiones del OCR,
#: un título mal leído al del libro: «OOONTOLOSO», «QD0NT0U3B0», «COOITOLOCO».
PARECIDO_AL_TITULO_DEL_LIBRO = 0.6
#: Qué parte de las actas con título tiene que decir el del libro, bien o mal
#: leído, para que lo que no es un título se tome por él.
PARTE_DE_UN_LIBRO_DE_UN_TITULO = 0.8


def _con_el_estandar(
    sesiones: list[SesionDeActa],
    filas: list[FilaDeActa],
    documento: str,
    *,
    textos: Mapping[int, str] | None = None,
) -> tuple[list[SesionDeActa], list[FilaDeActa], dict[str, object]]:
    """Los PDF del libro con el nombre que exige el estándar, y lo que midió el agente.

    El agente del estándar (``agente_del_estandar``) arregla con la verdad lo
    que no identifica a un PDF -- un nombre genérico, prohibido o repetido en
    otro PDF del libro: «ACTA - CALIFICACION DE OPOSICION» ciento nueve veces
    en UPD3859695 (2026-12-04) -- y dice, en la fila de cada PDF, lo que aún no
    cumple: el alumno que no se ancló en el papel, el título que falta.

    ``textos``, por sesión, el texto de sus hojas: de él sale la asignatura
    del examen, lo que distingue dos actas del mismo alumno el mismo día.
    """
    from .agente_del_estandar import asegurar_la_entrega, motivos_del_nombre

    if not sesiones:
        return sesiones, filas, {}
    primera_de: dict[int, FilaDeActa] = {}
    for fila in filas:
        primera_de.setdefault(fila.sesion, fila)
    de_grado = [
        (fila := primera_de.get(sesion.orden)) is not None and fila.tipo == TIPO_DE_GRADO for sesion in sesiones
    ]
    titulos = [fila.titulo for fila in filas if fila.tipo == TIPO_DE_GRADO and fila.titulo]
    conocidas = nombres_conocidos()
    # Los años que dice cubrir el libro: la fecha que no cabe es una mala lectura.
    anios = rango_de_anios_del_nombre(documento)
    asegurada = asegurar_la_entrega(
        [sesion.nombre for sesion in sesiones],
        paginas=[(sesion.desde, sesion.hasta) for sesion in sesiones],
        de_grado=de_grado,
        titulos=titulos,
        conocidas=conocidas,
        documento=documento,
        anios=anios,
        del_papel=[_lo_del_papel(primera_de.get(sesion.orden), (textos or {}).get(sesion.orden, "")) for sesion in sesiones],
    )
    # La fecha al final, tras la materia (el operador, 2026-12-14).
    nuevas = [
        replace(sesion, nombre=nombre) if (nombre := con_la_fecha_al_final(dado)) != sesion.nombre else sesion
        for sesion, dado in zip(sesiones, asegurada.nombres, strict=True)
    ]
    motivos_de: dict[int, list[str]] = {}
    for sesion, antes, es_de_grado in zip(nuevas, sesiones, de_grado, strict=True):
        motivos = motivos_del_nombre(
            sesion.nombre, de_grado=es_de_grado, titulos=titulos, conocidas=conocidas, anios=anios, documento=documento
        )
        if sesion.nombre != antes.nombre:
            motivos.insert(0, f"el nombre «{antes.nombre}» no cumplía el estándar: se escribe «{sesion.nombre}»")
        if motivos:
            motivos_de[sesion.orden] = motivos
    con_nota = [
        replace(fila, observaciones="; ".join([*([fila.observaciones] if fila.observaciones else []), *(
            f"estándar: {motivo}" for motivo in motivos_de[fila.sesion]
        )]))
        if fila.sesion in motivos_de and fila is primera_de.get(fila.sesion)
        else fila
        for fila in filas
    ]
    return nuevas, con_nota, asegurada.as_dict()


def _con_el_formato_del_acta_de_grado(sesiones: list[SesionDeActa], filas: list[FilaDeActa]) -> list[SesionDeActa]:
    """Los PDF de las actas de grado con su forma de entrega: «ACTA DE GRADO NO. 2 NOMBRE - TITULO».

    El operador, 2026-12-14: «de ahora las actas de grado se llamarán acta de
    grado número y el nombre de la persona… y cuando no tenga número, acta de
    grado y el nombre», con el título al final; la colectiva, igual: «ACTA DE
    GRADO COLECTIVA NO. 3 PRIMERO - SEGUNDO - TITULO». Se aplica después del
    agente del estándar, que razona con la persona en su bloque. El número es
    el impreso, el mismo que va en «desde» del FUID (``numero_impreso_del_acta``).
    Lo que no gradúa -- el preparatorio, la posesión, el jurado -- no cambia.
    """
    primera_de: dict[int, FilaDeActa] = {}
    for fila in filas:
        primera_de.setdefault(fila.sesion, fila)
    nuevas: list[SesionDeActa] = []
    for sesion in sesiones:
        fila = primera_de.get(sesion.orden)
        nombre = sesion.nombre
        if fila is not None and fila.tipo == TIPO_DE_GRADO:
            if fila.acta_colectiva:
                nombre = nombre_de_la_colectiva(nombre)
            else:
                numero = _leido(fila.numero) if es_acta_de_examen(fila.acta) else numero_impreso_del_acta(fila.acta, fila.numero)
                nombre = nombre_del_acta_de_grado(nombre, numero)
        nuevas.append(replace(sesion, nombre=nombre) if nombre != sesion.nombre else sesion)
    return nuevas


def _con_el_formato_de_la_posesion(sesiones: list[SesionDeActa], filas: list[FilaDeActa]) -> list[SesionDeActa]:
    """Los PDF de las posesiones con su forma de entrega: «POSESION PEDRO PEREZ CARGO PREPARADOR DE QUIMICA».

    El operador, 2026-12-15: «POSESION + NOMBRE + CARGO», el mismo texto en el
    PDF -- con su «NNN_» delante -- y en el asunto del FUID; el número de la
    diligencia en «desde» y la fecha en sus columnas. Si dos posesiones del
    libro quedan con el mismo nombre -- la misma persona en el mismo cargo --,
    las dos llevan su fecha detrás, «… - 22-04-1997» (``nombre_del_pdf_de_la_posesion``).
    Se aplica después del agente del estándar, que razona con el esqueleto de
    siempre, «PERSONA - POSESION No. N - CARGO».
    """
    primera_de: dict[int, FilaDeActa] = {}
    for fila in filas:
        primera_de.setdefault(fila.sesion, fila)
    nuevos = [nombre_del_pdf_de_la_posesion(sesion.nombre, fecha="") for sesion in sesiones]
    veces = Counter(" ".join(nombre.upper().split()) for nombre in nuevos)
    nuevas: list[SesionDeActa] = []
    for sesion, nuevo in zip(sesiones, nuevos, strict=True):
        if nuevo == sesion.nombre:
            nuevas.append(sesion)
            continue
        if veces[" ".join(nuevo.upper().split())] > 1:
            fila = primera_de.get(sesion.orden)
            fecha = fila.fecha if fila is not None and _FECHA_ENTERA.match(str(fila.fecha or "")) else None
            nuevo = nombre_del_pdf_de_la_posesion(sesion.nombre, fecha=fecha)
        nuevas.append(replace(sesion, nombre=nuevo))
    return nuevas


#: Lo que lleva detrás el PDF de la misma hoja escaneada otra vez.
COPIA = "COPIA"


def con_las_copias(sesiones: list[SesionDeActa], hojas: HojasIguales) -> list[SesionDeActa]:
    """Las sesiones, con «- COPIA» detrás del PDF que se llama como otro y es la misma hoja escaneada otra vez.

    La carpeta 13 de Medicina (2026-12-15): 41 de los 115 PDF de actas que se
    llamaban como otro eran la misma hoja escaneada dos veces -- «MANUEL
    PEREZ - CUARTO PREPARATORIO - 12-09-1950» (nombre inventado) en los PDF 90 y 92 de
    UPD3859699, con la misma letra, las mismas firmas y el mismo folio --. El
    primero queda como estaba; el que repite la hoja de uno anterior, «- COPIA».
    Sólo se compara la primera hoja de los que se llaman igual: lo demás no
    cuesta nada. Lo que no es la misma hoja queda igual y lo dice la puerta del
    estándar.
    """
    por_nombre: dict[str, list[int]] = {}
    for indice, sesion in enumerate(sesiones):
        if sesion.piezas:
            por_nombre.setdefault(" ".join(sesion.nombre.upper().split()), []).append(indice)
    nuevas = list(sesiones)
    for indices in (i for i in por_nombre.values() if len(i) > 1):
        originales: list[int] = []
        for indice in indices:
            primera = sesiones[indice].paginas[0]
            # La hoja compartida con la sesión anterior es la misma página, no
            # una copia: sólo cuentan dos páginas distintas del libro.
            if any(
                sesiones[o].paginas[0] != primera and hojas.misma_hoja(sesiones[o].paginas[0], primera)
                for o in originales
            ):
                nuevas[indice] = replace(sesiones[indice], nombre=f"{sesiones[indice].nombre} - {COPIA}")
                logger.info("«%s» en la página %s es la misma hoja escaneada otra vez", sesiones[indice].nombre, primera)
                continue
            originales.append(indice)
    return nuevas


#: La fecha de una fila de acta, «22-04-1997».
_FECHA_ENTERA = re.compile(r"^\d{2}-\d{2}-\d{4}$")


def _lo_del_papel(fila: FilaDeActa | None, texto: str = "") -> list[str]:
    """Lo que la fila leyó en su papel y distingue a su PDF: su número, la fecha, la asignatura y el folio de la esquina.

    La diligencia de posesión y el acta del Jurado de Tesis llevan su número
    impreso, «Diligencia de Posesión No. 12»: es lo que la identifica en el
    libro, antes que el folio de la esquina («18_JUAN PEREZ - DILIGENCIA DE
    POSESION - FOLIO 9», UPD3859677, 2026-12-10).
    """
    if fila is None:
        return []
    numero = fila.numero if fila.numero and str(fila.titulo or "").startswith(TITULOS_QUE_NO_SON_DE_GRADO) else None
    fecha = fila.fecha if fila.fecha and fila.fecha != NO_APLICA else None
    folio = fila.folio_inicial if isinstance(fila.folio_inicial, int) and fila.folio_inicial > 0 else None
    # La asignatura del examen: el mismo alumno, el mismo día, «BIOLOGIA
    # GENERAL» y «DIBUJO ANATOMICO» (UPD3859689 hojas 223 y 224, 2026-12-11).
    asignatura = asignatura_del_examen(texto) if fila.tipo == TIPO_DE_GRADO else None
    return [
        *([f"No. {numero}"] if numero else []),
        *([fecha] if fecha else []),
        *([asignatura] if asignatura else []),
        *([f"FOLIO {folio}"] if folio and not fecha else []),
    ]


def _con_el_titulo_del_libro(
    filas: list[FilaDeActa], del_papel: Mapping[int, str] | None = None
) -> list[FilaDeActa]:
    """El título mal leído, o que no es un título, llevado al que confieren las demás actas del libro.

    En los libros de Odontología de 1980 a 1999 todas las actas confieren el
    de ODONTOLOGO, a máquina sobre la raya del formulario; «Solo OCR» lo leyó
    de 80 maneras -- «ODCMOLOSO», «QD0NT0U3B0», «ODONTOLOGO DE FECHA»,
    «CEREMONIA», un apellido -- en 378 de 1.101 actas (2026-11-27). Un título
    que sí lo es y no se le parece -- «ESPECIALISTA EN ORTODONCIA» -- se queda:
    puede ser el único de su promoción. Lo hecho se dice en observaciones.
    """
    de_grado = [
        indice
        for indice, fila in enumerate(filas)
        if fila.tipo == TIPO_DE_GRADO and not fila.acta_colectiva and not es_acta_de_examen(fila.acta)
    ]
    cuenta = Counter(filas[indice].titulo for indice in de_grado if filas[indice].titulo)
    if not cuenta:
        return filas
    del_libro, veces = cuenta.most_common(1)[0]
    if veces < ACTAS_PARA_EL_TITULO_DEL_LIBRO:
        return filas

    def mal_leido(titulo: str) -> bool:
        # No es un título y se le parece letra por letra: «OOONTOLOSO», «QD0NT0U3B0».
        return not es_un_titulo(titulo) and parecido_de_la_letra(titulo, del_libro) >= PARECIDO_AL_TITULO_DEL_LIBRO

    def lo_lleva(titulo: str) -> bool:
        # El del libro con una cola del formulario: «ODONTOLOGO DE FECHA». No
        # el título más completo que confiere el acta del Consejo Directivo de
        # 1980, «ODONTOLOGO CIRUJANO» (2026-11-28).
        resto = f" {titulo} ".replace(f" {del_libro} ", " ").split()
        return f" {del_libro} " in f" {titulo} " and not (resto and set(resto) <= _COLA_DEL_TITULO)

    con_titulo = [filas[indice].titulo for indice in de_grado if filas[indice].titulo]
    # Un libro de un solo título -- casi todas sus actas lo dicen, bien o mal
    # leído --: lo que no es un título es ése sin leer. En uno con varias
    # especialidades no se adivina cuál (Secretaría 3292).
    suyos = sum(1 for t in con_titulo if t == del_libro or mal_leido(t) or lo_lleva(t))
    if suyos < len(de_grado) * PARTE_PARA_EL_TITULO_DEL_LIBRO:
        # El título del libro, bien o mal leído, en menos de la mitad: no hay uno.
        return filas
    homogeneo = suyos >= len(con_titulo) * PARTE_DE_UN_LIBRO_DE_UN_TITULO
    resultado = list(filas)
    for indice in de_grado:
        fila = filas[indice]
        leido = fila.titulo
        if leido == del_libro:
            continue
        # Un título de verdad que no es el del libro se queda -- «ODONTOLOGA»,
        # «MEDICO Y CIRUJANO» (1980-1984 TOMO I pág. 134, de Medicina) --.
        # Y el del libro con la frase que lo sigue pegada: «DOCTOR EN MEDICINA Y
        # CIRUGIA, SEIGIINLO DISPUESTO EN EL ACUERDO NO» (UPD3859700, 2026-12-07).
        con_la_frase = bool(leido) and titulo_canonico(leido, (del_libro,)) is not None
        if not (leido and (lo_lleva(leido) or mal_leido(leido) or con_la_frase)) and not (
            homogeneo and not es_un_titulo(leido)
        ):
            continue
        nota = (
            f"el título se leyó «{leido}» y es el de las demás actas del libro ({del_libro}): revíselo en el papel"
            if leido
            else f"el título no se leyó: es el de las demás actas del libro ({del_libro}); revíselo en el papel"
        )
        # La duda del título leído ya la dice la nota: no se repite.
        previas = [parte for parte in fila.observaciones.split("; ") if parte and not parte.startswith("el título trae signos")]
        resultado[indice] = replace(fila, titulo=del_libro, observaciones="; ".join([*previas, nota]))
    if homogeneo:
        resultado = _colectivas_con_el_titulo_del_libro(resultado, del_libro, del_papel or {})
    return resultado


def _colectivas_con_el_titulo_del_libro(
    filas: list[FilaDeActa], del_libro: str, del_papel: Mapping[int, str]
) -> list[FilaDeActa]:
    """El acta colectiva que no trae su título, con el del libro de un solo título.

    El operador, 2026-12-07, con «29_ACTA DE GRADO COLECTIVA - RUEDA SOTO
    MARINA - LARA PABLO» al lado de las demás actas del libro, todas «…
    DOCTOR EN MEDICINA Y CIRUGIA»: «no hay un estándar». Ocho colectivas de
    UPD3859700 salían sin él, y sus filas del FUID con el nombre solo. Si el
    texto del acta lo dice -- «…conceder el título de doctor en Medicina y
    Cirugía» --, va sin más (``del_papel``, el texto de cada sesión); si sólo
    lo dicen las demás actas del libro, va con la nota para revisarlo.
    """
    palabras = [palabra[:6] for palabra in _plano_del_titulo(del_libro).split() if len(palabra) >= 5]
    resultado = list(filas)
    for indice, fila in enumerate(filas):
        if fila.tipo != TIPO_DE_GRADO or not fila.acta_colectiva or es_acta_de_examen(fila.acta) or fila.titulo:
            continue
        if fila.acta_colectiva.rstrip().endswith(ANULADA):
            continue
        texto = _plano_del_texto(del_papel.get(fila.sesion, ""))
        if palabras and all(palabra in texto for palabra in palabras):
            nota = f"el título se leyó en el texto del acta: {del_libro}"
        else:
            nota = f"el título no se leyó: es el de las demás actas del libro ({del_libro}); revíselo en el papel"
        observaciones = "; ".join(parte for parte in (fila.observaciones, nota) if parte)
        resultado[indice] = replace(fila, titulo=del_libro, observaciones=observaciones)
    return resultado


def _listas_con_su_anio(filas: list[FilaDeActa]) -> list[FilaDeActa]:
    """La lista de alumnos cuyo año no se lee, con el de la ceremonia que la sigue en el libro.

    «LISTA DEL DECIMO SEMESTRE … AL SEGUNDO PERIODO DE l.SfQ 3» va delante de
    las actas de su promoción: su año es el de ellas (1980-1984 TOMO I pág. 156,
    2026-11-27). Lo razonado se dice en observaciones.
    """
    resultado = list(filas)
    for indice, fila in enumerate(filas):
        if fila.tipo != ROTULO_DE_CEREMONIA or not es_encabezado_de_lista(fila.acta) or fila.fecha != NO_APLICA:
            continue
        siguiente = next(
            (otra for otra in filas[indice + 1 :] if otra.tipo == TIPO_DE_GRADO and otra.fecha != NO_APLICA), None
        )
        if siguiente is None:
            continue
        anio = siguiente.fecha[-4:]
        nota = (
            f"el año de la lista no se lee: es el de las actas que la siguen (pág. {siguiente.pagina_inicial}, "
            f"{siguiente.fecha}); revíselo en el papel"
        )
        resultado[indice] = replace(
            fila, fecha=f"01-01-{anio}", observaciones="; ".join(parte for parte in (fila.observaciones, nota) if parte)
        )
    return resultado


def _especialidad_del_papel(paginas: Sequence[str]) -> str:
    """El programa que dice el papel de una constancia de calificaciones: «semestre de Odontología» es ODONTOLOGIA."""
    plano = unicodedata.normalize("NFD", " ".join(paginas)).encode("ascii", "ignore").decode().upper()
    for raiz, programa in (("ODONTOLOG", "ODONTOLOGIA"), ("ENFERMER", "ENFERMERIA"), ("MEDICINA", "MEDICINA")):
        if raiz in plano:
            return programa
    return ""


def _fila_de_calificaciones(lectura: _Lectura, *, archivo: str, carpeta: str, ilegibles: list[int]) -> FilaDeActa:
    """La fila de la constancia de calificaciones de un alumno que no es de ningún graduado del libro (2026-11-27).

    Como la de un alumno del libro de calificaciones: «NOMBRE - ODONTOLOGIA»,
    los años de sus notas y el programa del papel. La convierte el FUID de las
    calificaciones (``CONVERSORES``).
    """
    tramo = lectura.tramo
    calificaciones = calificaciones_del_alumno(lectura.paginas)
    avisos = ["constancia de calificaciones cosida en el libro de actas: no es de ningún graduado del libro"]
    if calificaciones is None or not calificaciones.anio_inicial:
        avisos.append("no se leyeron los años de sus notas")
    if ilegibles:
        avisos.append(f"{len(ilegibles)} página(s) sin texto legible: " + ", ".join(str(n) for n in ilegibles[:10]))
    return FilaDeActa(
        archivo=archivo,
        acta=lectura.acta.sesion or ROTULO_DE_CALIFICACIONES,
        fecha=NO_APLICA,
        folio_inicial=NO_APLICA,
        folio_final=NO_APLICA,
        folios=tramo.paginas,
        resumen=NO_APLICA,
        observaciones="; ".join(avisos),
        carpeta=carpeta,
        pagina_inicial=tramo.desde,
        pagina_final=tramo.hasta,
        tipo=_tipo_de_calificaciones(),
        nombre=(calificaciones.nombre if calificaciones else None) or "",
        especialidad=_especialidad_del_papel(lectura.paginas),
        anio_inicial=calificaciones.anio_inicial if calificaciones else None,
        anio_final=calificaciones.anio_final if calificaciones else None,
    )


def _con_la_certeza(fila: FilaDeActa, lectura: _Lectura) -> FilaDeActa:
    """La fila con la certeza de los datos de su acta, si se calculó (2026-12-02).

    Si el nombre ya decide solo -- el operador puso la certeza «activa» o el
    entrenador certificó su autonomía --: confirmado, nombra su PDF y no espera
    a la Revisión; sin confirmar, va a la Revisión con su porcentaje. El de la
    muestra de control queda como estaba: lo mira el operador igual.
    """
    if not lectura.certeza:
        return fila
    fila = replace(fila, certeza=lectura.certeza)
    nombre = (lectura.certeza.get("campos") or {}).get("nombre")
    if not isinstance(nombre, dict) or nombre.get("modo") != "activa" or nombre.get("control") or not fila.nombre:
        return fila
    revision = dict(fila.revision_del_nombre or {})
    if nombre.get("estado") == "confirmado" and mismo_valor_del_dato(Campo.NOMBRE, nombre.get("valor"), fila.nombre):
        revision.update(estado="confirmado", motivo=f"lo decidió el bot: {nombre.get('motivo')}")
        return replace(fila, nombre_seguro=True, revision_del_nombre=revision)
    if nombre.get("estado") in ("revision", "segunda mirada"):
        revision.update(
            estado="duda",
            motivo=f"seguridad {round(100 * float(nombre.get('probabilidad') or 0))} %: {nombre.get('motivo')}",
        )
        return replace(fila, revision_del_nombre=revision)
    return fila


def _fila_de_grado(
    lectura: _Lectura, *, archivo: str, carpeta: str, ilegibles: list[int]
) -> FilaDeActa:
    """La fila de un graduado -- o de las hojas de su ceremonia -- para el FUID.

    Lo que el FUID pide y no se pudo leer se dice en las notas, una cosa por
    falta, para que quien revise sepa qué buscar en el papel.
    """
    acta, tramo = lectura.acta, lectura.tramo
    ceremonia = acta.rotulo == ROTULO_DE_CEREMONIA
    if ceremonia and str(acta.sesion or "").startswith(ROTULO_DE_CALIFICACIONES):
        return _fila_de_calificaciones(lectura, archivo=archivo, carpeta=carpeta, ilegibles=ilegibles)
    avisos: list[str] = []
    if not ceremonia and acta.examen is not None:
        # El acta manuscrita de examen no trae número ni cédula: no es una falta.
        for valor, falta in (
            # El acta de varios alumnos no tiene el nombre de uno que leer.
            (acta.nombre or lectura.varios_alumnos, "no se pudo leer el nombre del alumno"),
            (
                acta.titulo,
                "no se pudo leer el título: cuál preparatorio fue"
                if acta.examen == EXAMEN_PREPARATORIO
                else "no se pudo leer el título conferido",
            ),
        ):
            if not valor:
                avisos.append(falta)
    elif not ceremonia:
        for valor, falta in (
            (acta.numero, "no se pudo leer el número del acta"),
            (acta.nombre, "no se pudo leer el nombre del graduado"),
            (
                acta.titulo,
                "la constancia no dice el título" if acta.constancia else "no se pudo leer el título",
            ),
            (
                acta.cedula,
                "la constancia no trae la cédula" if acta.constancia else "no se pudo leer la cédula",
            ),
        ):
            if not valor:
                avisos.append(falta)
    if not ceremonia:
        if lectura.fecha_descartada:
            avisos.append(lectura.fecha_descartada)
        elif acta.fecha is None:
            avisos.append(f"no se pudo leer la fecha del {'examen' if acta.examen else 'grado'}")
        avisos.extend(acta.dudas)
        # Lo que el verificador del papel dejó en duda está en las dos: una vez
        # basta (106 de 431 filas de UPD3859677 lo decían dos veces, 2026-12-11).
        avisos.extend(nota for nota in lectura.razonado if nota not in avisos)
        if lectura.deducido:
            avisos.append(lectura.deducido)
    if ilegibles:
        avisos.append(
            f"{len(ilegibles)} página(s) sin texto legible: "
            + ", ".join(str(numero) for numero in ilegibles[:10])
        )
    # La hoja que no es un acta dice lo que es: la resolución de los grados con
    # su número, o la ceremonia con sus actas (Odontología, 2026-11-12).
    encabezado = (acta.sesion or ROTULO_DE_CEREMONIA) if ceremonia else (acta.encabezado or NO_APLICA)
    nombre_separado, titulo_separado = nombre_y_titulo_separados(acta.nombre, acta.titulo)
    if not ceremonia and not lectura.varios_alumnos and not nombre_limpio(nombre_separado, titulo_separado, nombres_conocidos()):
        # Ninguna acta sin nombre si alguna lectura de su hoja lo trae: la de la
        # IA primero y después las demás, por su peso (UPD3859802 pág. 110: la
        # nota al margen «Post-grado» ganaba a «a la estudiante NURY VARELA
        # ESCUDERO», que la IA sí leyó; 2026-11-12).
        lecturas_de_la_hoja = [lectura.texto_de_la_ia or "", *(t for t, _ in sorted(lectura.textos, key=lambda x: -x[1]))]
        for texto in lecturas_de_la_hoja:
            hallado = nombre_limpio(leer_acta_de_grado([texto]).nombre, titulo_separado, nombres_conocidos()) if texto else None
            # Del examen manuscrito, sólo el nombre de una persona: la lectura
            # general toma el membrete, «SIDAD DE CARTAGENA» (2026-11-28).
            if acta.examen is not None and not es_nombre_de_persona(hallado):
                continue
            if hallado and len(hallado.split()) >= 2:
                avisos.append(f"el nombre se tomó de otra lectura de la hoja («{hallado}»): revíselo en el papel")
                nombre_separado = hallado
                break
    nombre = (
        sin_el_relleno_del_renglon(nombre_limpio(nombre_separado, titulo_separado, nombres_conocidos()), nombres_conocidos())
        or ""
    )
    seguro = True
    if not ceremonia and nombre and lectura.nombre_obligatorio:
        # El nombre que el acta de un solo alumno se obligó a buscar
        # (2026-12-01): nombra su PDF; su fila ya va a la Revisión de nombres.
        pass
    elif not ceremonia and nombre:
        # El nombre nombra su PDF sólo si se leyó a la perfección (el operador,
        # 2026-11-28: «cuando logres a la primera el nombre, adelante; pero
        # cuando no, coloca el número de acta»). Si no, lo que identifica el
        # acta, y el nombre leído queda en su columna y se dice.
        seguro = nombre_a_la_perfeccion(
            nombre,
            nombres_conocidos(),
            manuscrito=acta.examen is not None,
            dudoso=lectura.nombre_dudoso,
            lecturas=lectura.lecturas_del_manuscrito,
            mirado=lectura.nombre_mirado,
        )
        if (
            not seguro
            and es_nombre_de_persona(nombre)
            # El que las lecturas de la hoja no dan igual, además, trae un nombre
            # conocido, de la lista o del padrón: si no, es el formulario mal
            # leído (2026-12-10).
            and (
                not lectura.nombre_dudoso
                or _con_alguna_palabra_conocida(nombre, nombres_conocidos() | lectura.palabras_del_padron)
            )
        ):
            # El acta lleva el nombre de su alumno en el PDF, siempre (el
            # operador, 2026-12-01: «cuando esté dedicado a un solo estudiante,
            # asegúrate de que el nombre del PDF lleve el nombre del
            # estudiante»; y 2026-12-03, ante «ACTA DE GRADO - DOCTOR EN
            # MEDICINA Y CIRUGIA - 25-01-1974 - PAGINAS 126-126»: «no necesito
            # nombres genéricos»). También la que no se reconoció como de un
            # solo alumno: el número y las páginas no dicen de quién es. Lo que
            # no está confirmado va a la Revisión de nombres, donde una persona
            # lo corrige, y el PDF con él.
            seguro = True
            de_quien = "acta de un solo alumno" if _es_de_un_solo_alumno(lectura) else "acta de grado"
            motivo = f"{de_quien}: el nombre leído «{nombre}» no está confirmado"
            avisos.append(f"{motivo}; el PDF lo lleva igual: revíselo en el papel")
            lectura.revision_del_nombre = {
                **(lectura.revision_del_nombre or {"pagina_de_la_ficha": tramo.desde, "leido": nombre, "lecturas": [nombre]}),
                "estado": "duda",
                "motivo": motivo,
            }
        elif not seguro:
            avisos.append(
                f"el nombre leído «{nombre}» no es seguro: el PDF y el asunto llevan el número del acta; revíselo en el papel"
            )
    if (
        seguro
        and not ceremonia
        and nombre
        # Lo pide el nombre que ya da qué dudar: las lecturas de la hoja no
        # dicen igual, o lo trajo la relectura con la tinta realzada. El que se
        # leyó limpio a la primera nombra su PDF aunque no esté en la lista --
        # «ZOILO URQUIJO TUBARA» a máquina con «Solo OCR» (2026-12-10).
        and (lectura.nombre_dudoso or lectura.nombre_de_la_relectura)
        and not nombre_con_evidencia(nombre, nombres_conocidos() | lectura.palabras_del_padron, mirado=lectura.nombre_mirado)
    ):
        # Un nombre sin evidencia no nombra el PDF (el operador, 2026-12-14):
        # tener forma de nombre no basta -- «CEL ZAC», «PALOIA ZAC PESDO» de la
        # letra a mano con «Solo OCR»; el segundo pasaba por la rama «a máquina»
        # de ``nombre_a_la_perfeccion``, que no mira si es dudoso --. Va lo que identifica el acta, y la
        # fila, a la Revisión, con lo leído para corregirlo.
        seguro = False
        motivo = (
            f"{NOMBRE_SIN_EVIDENCIA}: «{nombre}» no trae ningún nombre ni apellido conocido "
            "y nadie lo confirmó mirando la hoja"
        )
        avisos = [aviso for aviso in avisos if "el PDF lo lleva igual" not in aviso]
        avisos.append(f"{motivo}: el PDF y el asunto llevan lo que identifica el acta; revíselo en el papel")
        lectura.revision_del_nombre = {
            **(lectura.revision_del_nombre or {"pagina_de_la_ficha": tramo.desde, "leido": nombre, "lecturas": [nombre]}),
            "estado": "duda",
            "motivo": motivo,
        }
    if lectura.anulada and not ceremonia and not lectura.colectiva:
        # El acta que su vuelto anula (1952-1959, actas 129 a 140): su nombre lo
        # dice al final, «… - ANULADA», como el de la colectiva (2026-11-28).
        encabezado = f"{encabezado} {ANULADA}"
        avisos.insert(0, f"acta anulada: {lectura.anulada}")
    return FilaDeActa(
        archivo=archivo,
        acta=encabezado,
        nombre_seguro=seguro,
        fecha=acta.fecha.strftime("%d-%m-%Y") if acta.fecha else NO_APLICA,
        folio_inicial=lectura.folios.inicial if lectura.folios.inicial is not None else NO_APLICA,
        folio_final=lectura.folios.final if lectura.folios.final is not None else NO_APLICA,
        folios=tramo.hojas or 1,
        resumen=NO_APLICA,
        observaciones="; ".join(avisos),
        carpeta=carpeta,
        pagina_inicial=tramo.desde,
        pagina_final=tramo.hasta,
        numero=acta.numero or "",
        tipo=ROTULO_DE_CEREMONIA if ceremonia else TIPO_DE_GRADO,
        # Sin el título pegado, la basura ni la «X» de chequeo; y el título,
        # sin los renglones del formulario (Secretaría 3292, 2026-10-31).
        # Y sin la cédula vuelta letras, el lugar de expedición ni la cola del
        # título partida en su renglón; el título con sus palabras del
        # vocabulario (Odontología, 2026-11-12).
        # Sin la raya del formulario que el OCR leyó como letras detrás del
        # nombre: «ROCIO CRISTINA MENDOZA BALLESTAS EEMANNMEMNON» (2026-11-27).
        nombre=nombre,
        titulo=titulo_limpio(titulo_del_vocabulario(titulo_separado)) or "",
        cedula=acta.cedula or "",
        acta_colectiva=_rotulo_del_examen_sin_nombrarlos(lectura) or _rotulo_si_se_imprime_colectiva(lectura),
    )


def _rotulo_si_se_imprime_colectiva(lectura: _Lectura) -> str:
    """«ACTA DE GRADO No. 0003» si el papel imprime «ACTA DE GRADO COLECTIVO» aunque gradúe a uno solo; «» si no.

    El operador, 2026-12-03, con el «ACTA DE GRADO COLECTIVO Nº 0003» de
    UPD3859700 (hoja 119), que gradúa a un solo alumno: «consecutivo - acta de
    grado colectivo Nº, y el nombre del primer estudiante», nunca «ACTA DE
    GRADO - DOCTOR EN MEDICINA - 20-12-1974 - PAGINAS 119-119». Con el rótulo,
    ``nombre_de_la_sesion`` la nombra como al acta de varios. La que imprime
    «ACTA DE GRADO» a secas y gradúa a uno sigue «NOMBRE - TÍTULO».
    """
    if lectura.acta.examen is not None or lectura.acta.rotulo != ROTULO_DE_GRADO or lectura.tramo.ceremonia:
        return ""
    textos = [texto for texto, _peso in sorted(lectura.textos, key=lambda par: (-par[1], capa_sucia(par[0])))]
    if not any(ficha_de_la_hoja(lectura.tramo.desde, texto).titulo == TITULO_COLECTIVO for texto in textos[:2]):
        return ""
    return rotulo_del_acta_colectiva(lectura.acta.numero, None)


#: El título impreso del acta de grado colectiva, como lo reconoce la ficha de la hoja.
TITULO_COLECTIVO = f"{ROTULO_DE_GRADO} COLECTIVO"


def _rotulo_del_examen_sin_nombrarlos(lectura: _Lectura) -> str:
    """«EXAMEN SUPLETORIO»: el rótulo del examen de varios alumnos que no los nombra, o «» si no lo es.

    «El examen supletorio de los alumnos de Biología», sin una lista legible
    (UPD3859689 págs. 17 y 179): su PDF salía «EXAMEN SUPLETORIO - fecha -
    PAGINAS», como el de un alumno sin nombre. Con el rótulo, ``nombre_de_la_sesion``
    le da el bloque del examen de varios, «EXAMEN SUPLETORIO VARIOS ESTUDIANTES
    - fecha» (el operador, 2026-12-03: «no necesito nombres genéricos»).
    """
    if lectura.varios_alumnos != (SIN_NOMBRARLOS,) or lectura.acta.examen is None:
        return ""
    # Sin el tipo leído, el del libro (``tipo_del_documento_de_varios``).
    return especialidad_del_examen(lectura.acta.titulo) or "EXAMEN"


def _lectura_del_libro_colectivo(tramo: TramoDeActa, parte: ActaDelLibro, foliadas: Sequence[int]) -> _Lectura:
    """La lectura de un acta del libro colectivo, de su texto cortado: la de toda la promoción, o la de un graduado.

    El acta que nombra a uno solo -- «a la estudiante NURY VARELA ESCUDERO»
    (UPD3859802 pág. 110) -- sigue como las demás actas de grado: su nombre se
    decide entre las lecturas y su PDF lleva su nombre. La que gradúa a varios
    (``es_acta_colectiva``) no lleva nombre: lleva su lista, que lee
    ``_leer_las_actas_colectivas``. Las dos leen sólo su texto, sin la cola de
    la anterior que va en su primera hoja.

    Su número es el de su encabezado -- «Acta (de Grado) Nº X» --, nunca el de
    la resolución que la autoriza: el lector general tomaba «Resolución Nº
    1813» cuando el encabezado decía «# Acta 02.» (2026-11-13). El acta anulada
    -- lo dice el papel o su lista está en blanco -- no gradúa a nadie.
    """
    texto = parte.texto
    acta = completar_acta(ActaDeConsejo(rotulo=ROTULO_DE_GRADO, pagina=1), texto)
    desde, hasta = numero_y_rango(texto)
    lectura = _Lectura(
        tramo=tramo,
        acta=acta,
        foliadas=[p for p in foliadas if p in tramo.en_el_pdf],
        piezas=_piezas_del_tramo(tramo),
        del_libro=parte,
        texto_de_la_ia=texto,
    )
    lectura.textos.append((texto, PESO_DE_LA_IA))
    anulada = acta_anulada(texto)
    colectiva = es_acta_colectiva(texto)
    # La colectiva con su lista sin cédulas -- «Con Énfasis en …: Rosio
    # Rodriguez Castro» (hoja 20) -- no está sin terminar: su lista la lee la IA.
    sin_terminar = None if anulada or colectiva else acta_sin_terminar(texto)
    if colectiva or (anulada and not leer_acta_de_grado([texto]).nombre) or sin_terminar:
        lectura.colectiva = True
        lectura.anulada = anulada or sin_terminar
        lectura.sin_terminar = sin_terminar is not None
        lectura.numero_hasta = hasta
        lectura.acta = replace(
            acta, numero=desde, nombre=None, cedula=None, examen=None, constancia=False, dudas=()
        )
    else:
        if desde:
            lectura.acta = replace(acta, numero=desde)
        if anulada:
            lectura.razonado.append(f"{anulada}: revísela en el papel")
    if parte.cierre and not lectura.colectiva:
        lectura.razonado.append(_CIERRE_EN_LA_SIGUIENTE.format(hoja=parte.cierre))
    lectura.razonado.extend(parte.notas)
    return lectura


#: Cuántas cifras tiene el número de un acta de la serie larga del libro --
#: «05408120», «12007003» --: el que sigue la serie de la anterior.
LARGO_DE_LA_SERIE = 8


def _titulo_comun_del_libro(colectivas: Sequence[_Lectura]) -> None:
    """El título de las actas colectivas que no lo dicen: el más común del libro, con su nota.

    El Acta 04 del 26-02-1982 (UPD3859802, hojas 66-68) gradúa «48
    estudiantes» sin escribir el título, y su fila salía sin título (2026-11-13).
    """
    titulos = Counter(
        titulo_limpio(lectura.acta.titulo) for lectura in colectivas if lectura.acta.titulo and not lectura.anulada
    )
    if not titulos:
        return
    comun = titulos.most_common(1)[0][0]
    for lectura in colectivas:
        if not lectura.acta.titulo and not lectura.anulada and comun:
            lectura.acta = replace(lectura.acta, titulo=comun)
            lectura.razonado.append(
                f"el acta no dice el título: se le puso el más común del libro («{comun}»); revíselo en el papel"
            )


#: La nota del acta cuya lista o cuyas firmas siguen en la hoja en que empieza
#: la siguiente: esa hoja va en los dos PDF y se cuenta en el de la siguiente.
_CIERRE_EN_LA_SIGUIENTE = (
    "el cierre del acta (su lista o sus firmas) sigue en la hoja {hoja}, donde empieza la siguiente acta: "
    "va en los dos PDF y se cuenta en el de la siguiente"
)


def _piezas_del_tramo(tramo: TramoDeActa) -> list[PiezaDeActa]:
    """El acta en una pieza por cada tramo seguido de sus hojas, en el orden de su PDF: «98, 2» son dos."""
    return [PiezaDeActa(ACTA, desde, hasta) for desde, hasta in tramos_seguidos(tramo.en_el_pdf)]


def _con_sus_hojas(filas: list[FilaDeActa], lecturas: Sequence[_Lectura], compartidas: Sequence[int]) -> list[FilaDeActa]:
    """Las filas del libro colectivo con las hojas de su PDF y las que se cuentan en otro.

    La hoja compartida se cuenta en el acta que empieza en ella -- la primera,
    si empiezan dos --: su folio y su página no se suman dos veces en el FUID
    (2026-11-13).
    """
    duenos: dict[int, int] = {}
    for orden, lectura in enumerate(lecturas, start=1):
        primera = lectura.tramo.en_el_pdf[0]
        if primera in compartidas:
            duenos.setdefault(primera, orden)
    for orden, lectura in enumerate(lecturas, start=1):
        for pagina in lectura.tramo.en_el_pdf:
            if pagina in compartidas:
                duenos.setdefault(pagina, orden)
    con_hojas: list[FilaDeActa] = []
    for fila in filas:
        hojas = lecturas[fila.sesion - 1].tramo.en_el_pdf
        en_otra = tuple(p for p in hojas if p in compartidas and duenos.get(p) != fila.sesion)
        seguidas = hojas == tuple(range(fila.pagina_inicial, fila.pagina_final + 1))
        con_hojas.append(
            replace(fila, hojas_del_pdf=() if seguidas and not en_otra else hojas, hojas_contadas_en_otra=en_otra)
        )
    return con_hojas


def _cruces_por_el_folio(lecturas: Sequence[_Lectura]) -> list[int]:
    """Las hojas que van en su PDF detrás de una que no es su vecina del escaneo: el acta siguió por su folio."""
    return sorted(
        {
            siguiente
            for lectura in lecturas
            for anterior, siguiente in zip(lectura.tramo.en_el_pdf, lectura.tramo.en_el_pdf[1:], strict=False)
            if siguiente != anterior + 1
        }
    )



def _filas_de_la_colectiva(
    lectura: _Lectura, *, archivo: str, carpeta: str, ilegibles: list[int]
) -> list[FilaDeActa]:
    """Las filas de un acta colectiva: una por graduado, todas en el PDF del acta (UPD3859802, 2026-11-12).

    Lo eligió el operador: un PDF por acta y una fila del FUID por graduado,
    con su asunto «NOMBRE - TÍTULO» como las demás, desde = su número de acta
    -- el del rango que le toca, si el rango cuadra con la lista -- y hasta =
    su cédula. Los folios del acta, sólo en la fila del primero: en las demás
    se dice dónde están, y el FUID las cuenta en 0 (``folios_en``). Sin lista
    legible, una fila del acta, con la nota.
    """
    acta, tramo = lectura.acta, lectura.tramo
    graduados = lectura.graduados or [GraduadoDelActa(orden=1, nombre=None)]
    numeros, nota_del_rango = numeros_de_los_graduados(acta.numero, lectura.numero_hasta, len(graduados))
    rotulo = rotulo_del_acta_colectiva(acta.numero, lectura.numero_hasta)
    # El examen de varios alumnos (2026-11-30): el PDF del acta se llama por su
    # número o su folio y el examen, «ACTA No. 2 - PRIMER PREPARATORIO - fecha»,
    # «ACTA FOLIO 12 - …», o «PRIMER PREPARATORIO - fecha» sin ninguno; nunca
    # «ACTA DE GRADO». Y cada fila, «NOMBRE DEL ALUMNO - PRIMER PREPARATORIO».
    # El examen que dice la frase del acta de calificación -- «en el 4º
    # preparatorio de grado» -- aunque el acta no se leyera como examen: es su
    # tipo en el nombre del PDF (2026-12-02, UPD3859683 págs. 36 y 39).
    de_la_frase = (
        next((hallado for texto, _peso in lectura.textos if (hallado := examen_de_la_frase(texto))), None)
        if lectura.varios_alumnos and not dice_cual_preparatorio(acta.titulo)
        else None
    )
    de_examen = (acta.examen is not None or de_la_frase is not None) and bool(lectura.varios_alumnos)
    if de_examen:
        folio = lectura.folios.inicial if lectura.folios.inicial not in (None, 0) else None
        cabeza = f"ACTA No. {acta.numero}" if acta.numero else f"ACTA FOLIO {folio}" if folio else None
        del_examen = especialidad_del_examen(de_la_frase or acta.titulo)
        rotulo = " - ".join(parte for parte in (cabeza, del_examen) if parte) or (acta.encabezado or NO_APLICA)
    comunes: list[str] = []
    anulada = lectura.anulada and not lectura.sin_terminar
    if lectura.sin_terminar:
        # Nadie la anuló: quedó a medio escribir (hoja 138). Su fila lo dice y
        # el rótulo no dice ANULADA, porque el papel no lo dice.
        comunes.append(f"{lectura.anulada}; no gradúa a nadie: revísela en el papel")
    elif anulada:
        # No gradúa a nadie: una fila del acta, sin graduado, que lo dice
        # (UPD3859802, Acta 05 del 12-12-2003; 2026-11-13).
        rotulo = f"{rotulo} {ANULADA}"
        comunes.append(f"acta anulada: {lectura.anulada}; no gradúa a nadie")
    elif not lectura.graduados:
        comunes.append("acta colectiva: no se pudo leer la lista de sus graduados; revísela en el papel")
    if acta.numero is None:
        comunes.append("no se pudo leer el número del acta")
    if lectura.fecha_descartada:
        comunes.append(lectura.fecha_descartada)
    elif acta.fecha is None:
        comunes.append("no se pudo leer la fecha del grado")
    if nota_del_rango:
        comunes.append(nota_del_rango)
    comunes.extend(lectura.razonado)
    if lectura.deducido:
        comunes.append(lectura.deducido)
    if lectura.del_libro is not None and lectura.del_libro.cierre:
        comunes.append(_CIERRE_EN_LA_SIGUIENTE.format(hoja=lectura.del_libro.cierre))
    if ilegibles:
        comunes.append(
            f"{len(ilegibles)} página(s) sin texto legible: " + ", ".join(str(numero) for numero in ilegibles[:10])
        )
    conocidas = nombres_conocidos()
    # Las actas que no escriben cédulas no avisan que no se leyó ninguna: no hay
    # nada que leer (Acta 05410249 a 05410253, hoja 186).
    trae_cedulas = any(g.cedula for g in lectura.graduados)
    filas: list[FilaDeActa] = []
    primero = ""
    # El segundo graduado también nombra el PDF del acta: los dos primeros
    # (el operador, 2026-12-03, «límite siempre 2 estudiantes»).
    segundo = (
        _nombre_de_la_lista(graduados[1].nombre, _titulo_del_graduado(graduados[1].titulo, acta.titulo), conocidas)[0]
        if len(lectura.graduados) >= 2
        else ""
    )
    for puesto, (graduado_, numero) in enumerate(zip(graduados, numeros, strict=True)):
        nombre, titulo_separado = _nombre_de_la_lista(
            graduado_.nombre, _titulo_del_graduado(graduado_.titulo, acta.titulo), conocidas
        )
        avisos = list(comunes)
        if lectura.graduados:
            if not nombre:
                avisos.append("no se pudo leer el nombre del graduado")
            elif len(nombre.split()) < 2:
                avisos.append(f"el nombre se leyó de una sola palabra («{nombre}»): revíselo en el papel")
            if not graduado_.cedula and trae_cedulas:
                avisos.append("no se pudo leer la cédula")
            if graduado_.nota:
                avisos.append(graduado_.nota)
        if puesto == 0:
            primero = nombre or f"el graduado {graduado_.orden} del acta"
        else:
            avisos.insert(0, f"acta colectiva: folios en la fila de {primero}")
        filas.append(
            FilaDeActa(
                archivo=archivo,
                acta=(acta.encabezado or NO_APLICA)
                if de_examen
                else (f"{ROTULO_DE_GRADO} No. {numero}" if numero else NO_APLICA) + (f" {ANULADA}" if anulada else ""),
                fecha=acta.fecha.strftime("%d-%m-%Y") if acta.fecha else NO_APLICA,
                folio_inicial=lectura.folios.inicial if lectura.folios.inicial is not None else NO_APLICA,
                folio_final=lectura.folios.final if lectura.folios.final is not None else NO_APLICA,
                folios=tramo.hojas or tramo.paginas,
                resumen=NO_APLICA,
                observaciones="; ".join(avisos),
                carpeta=carpeta,
                pagina_inicial=tramo.desde,
                pagina_final=tramo.hasta,
                numero=numero or "",
                tipo=TIPO_DE_GRADO,
                nombre=nombre,
                titulo=(del_examen or "")
                if de_examen
                else _con_su_parentesis(titulo_limpio(titulo_del_vocabulario(titulo_separado)) or ""),
                cedula=graduado_.cedula or "",
                acta_colectiva=rotulo,
                folios_en=primero if puesto else "",
                segundo_alumno=segundo,
                revision_del_nombre=lectura.revision_de_los_graduados.get(graduado_.orden),
            )
        )
    return filas


#: Las notas de la fila del primer alumno que son suyas y no del acta.
_DEL_ALUMNO_Y_NO_DEL_ACTA = (
    "no se pudo leer el nombre del graduado",
    "no se pudo leer la cédula",
    "el nombre se leyó de una sola palabra",
)


def _por_acta(filas: list[FilaDeActa]) -> list[FilaDeActa]:
    """La fila única del acta de varios: un PDF, una fila.

    El operador, 2026-12-07, del libro de exámenes anuales de 1912-1926
    (UPD3859682): «lleva una fila por acta, por documento»; y el 2026-12-10,
    para todos los libros, al ver los supletorios de UPD3859689 con 188 PDF y
    431 filas: «es una fila por PDF, una fila por archivo». La fila es la del
    primero -- con los folios del acta --, marcada del acta entera: su asunto
    es el nombre de su PDF, y la nota dice a cuántos alumnos examina.
    """
    if not filas:
        return filas
    primera = filas[0]
    alumnos = [fila.nombre for fila in filas if fila.nombre]
    nota = f"acta de {len(filas)} alumnos" + (f": {', '.join(alumnos)}" if alumnos else "")
    # Lo de la fila del primero que es suyo y no del acta: no va en la del acta.
    observaciones = [
        o
        for o in primera.observaciones.split("; ")
        if o and not o.startswith(_DEL_ALUMNO_Y_NO_DEL_ACTA)
    ]
    return [
        replace(
            primera,
            del_acta_entera=True,
            folios_en="",
            observaciones="; ".join([*observaciones, nota]),
        )
    ]


#: Lo que lleva detrás el rótulo de un acta anulada.
ANULADA = "ANULADA"
#: Lo que la limpieza puede quitarle a un nombre de la lista: lo que no es nombre.
_NO_ES_NOMBRE_DE_LA_LISTA = re.compile(r"^(?:C|CC|CE|NO|N|DE|DEL|LA|Y|COMPLEMENTARI\w*|PROGRAMA|.{1,2})$")


def _nombre_de_la_lista(
    nombre: str | None, titulo: str | None, conocidas: Collection[str]
) -> tuple[str, str | None]:
    """El nombre de un graduado de la lista con la limpieza de siempre, si no le quita nada que sea nombre.

    La limpieza (``nombre_y_titulo_separados``, ``nombre_limpio``) está hecha
    para la frase «al estudiante …» del acta de uno, donde se pegan el título y
    la cédula. En la lista le quitaba palabras del nombre: «EDGAR MERA
    MONTALVO» quedaba EDGAR MONTALVO (por ENFERMERA), «MEDINA ARNEDO JULIA
    TERESA», ARNEDO JULIA TERESA, y «MARÍA DEL CARMEN SÁBADO FREYOS», MARÍA DEL
    CARMEN (UPD3859802, 2026-11-13). Si lo quitado es de su título, de la
    cédula o basura de dos letras, vale; si no, el nombre va como se leyó.
    """
    separado, titulo_separado = nombre_y_titulo_separados(nombre, titulo)
    limpio = nombre_limpio(separado, titulo_separado, conocidas) or ""
    quedan = set(limpio.split())
    quitadas = [palabra for palabra in (nombre or "").split() if palabra not in quedan]
    if any(not es_un_titulo(palabra) and not _NO_ES_NOMBRE_DE_LA_LISTA.match(_plano_del_titulo(palabra)) for palabra in quitadas):
        return " ".join((nombre or "").split()), titulo
    return limpio, titulo_separado


def _titulo_del_graduado(suyo: str | None, del_acta: str | None) -> str | None:
    """El título del graduado: el suyo, el del acta con su énfasis detrás, o el del acta.

    «Con énfasis en Neurocirugía» bajo el título común del acta es «ESPECIALISTA
    EN … CON ENFASIS EN NEUROCIRUGIA» (UPD3859802, hoja 16; 2026-11-13).
    """
    if suyo and _plano_del_titulo(suyo).startswith("CON ENFASIS") and del_acta:
        return f"{del_acta} {suyo}"
    return suyo or del_acta


def _plano_del_titulo(titulo: str) -> str:
    return unicodedata.normalize("NFD", titulo).encode("ascii", "ignore").decode().upper().strip()


def _con_su_parentesis(titulo: str) -> str:
    """El título con el paréntesis que le falta cerrado: «ENFERMERA (O» es «ENFERMERA (O)»."""
    return f"{titulo})" if titulo.count("(") > titulo.count(")") else titulo


def _advertencias(
    acta: ActaDeConsejo,
    folios: FoliosDelActa,
    ilegibles: list[int],
    sin_resumen: str | None,
) -> list[str]:
    avisos: list[str] = []
    if acta.numero is None:
        avisos.append("no se encontró el número del acta en su encabezado")
    if acta.fecha is None:
        avisos.append("no se encontró la fecha de la sesión")
    elif acta.dia_no_cuadra:
        avisos.append(
            f"el papel dice «{acta.dia_impreso}» y el {acta.fecha.strftime('%d-%m-%Y')} "
            "no cae en ese día: revise la fecha"
        )
    if folios.motivo:
        avisos.append(f"sin folio inicial y final: {folios.motivo}")
    if ilegibles:
        avisos.append(
            f"{len(ilegibles)} página(s) sin texto legible: "
            + ", ".join(str(numero) for numero in ilegibles[:10])
        )
    if sin_resumen:
        avisos.append(f"sin resumen: {sin_resumen}")
    return avisos


#: Lo que se escribe en observaciones de un acta cuyos folios se dedujeron.
_ENCADENADO = (
    "folios deducidos de la foliación seguida del libro: en la esquina se leyó "
    "{leido}, y se cuentan las hojas desde el acta vecina bien leída"
)
_AJUSTADO = (
    "folios ajustados a la foliación seguida del libro: en la esquina se leyó "
    "{leido}, y el acta vecina confirma el folio que sigue"
)

_DEDUCIDO = (
    "folios deducidos: la lectura de la esquina no cuadró, y las hojas de las actas "
    "sin leer llenan exacto el hueco entre el folio {antes} y el {despues}"
)


def inventario_de_la_carpeta(filas: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """Las filas de las actas de una carpeta, en su orden y con los folios que se deducen.

    En el orden natural -- carpeta, archivo y página --: «1N°…», «2N°…», …,
    «10N°…», que es como se numeran las actas en la carpeta y como va su
    foliación; el orden de las rutas pondría la décima delante de la primera.

    Y con los folios que la lectura no dio pero la carpeta sí: cada carpeta va
    foliada seguida, así que un acta sin leer entre dos bien leídas ocupa el
    hueco que dejan, si sus hojas lo llenan exacto. La continuidad se busca
    dentro de cada carpeta y nunca de una a otra: cada UPD se folia aparte.
    """
    ordenadas = sorted((dict(fila) for fila in filas), key=_orden_natural)
    por_carpeta: dict[str, list[dict[str, object]]] = {}
    for fila in ordenadas:
        if not es_de_actas(fila):
            continue
        por_carpeta.setdefault(str(fila.get("carpeta") or ""), []).append(fila)
    for grupo in por_carpeta.values():
        _numero_por_la_serie(grupo)
        _deducir_en(grupo)
    # Lo último antes de escribir: ninguna celda vacía sin su porqué. Lo que no
    # es un acta -- una historia académica, una matrícula -- no tiene acta ni
    # folio que deducir: trae ya su porqué.
    return [explicar_lo_que_falta(fila) if es_de_actas(fila) else fila for fila in ordenadas]


#: Las clases de fila que son actas: las de consejo, las de grado y las hojas
#: de su ceremonia. Una fila sin tipo es de un informe viejo de consejo.
_DE_ACTAS = frozenset({TIPO_DOCUMENTAL, TIPO_DE_GRADO, ROTULO_DE_CEREMONIA})


def es_de_actas(fila: Mapping[str, object]) -> bool:
    """Si la fila es de un acta, la única clase con folios encadenados y datos que deducir.

    Las demás habilidades -- historias académicas, matrículas, lo que venga --
    dejan sus filas en el mismo inventario, pero cada una llega ya con su porqué.
    """
    return (fila.get("tipo") or TIPO_DOCUMENTAL) in _DE_ACTAS


#: Lo que cada clase de acta lleva en su fila y el papel puede traer, con su
#: nombre para las notas. El folio y el resumen no: con «Solo OCR» no se leen,
#: y eso lo dice una vez la cabecera del Excel y no cada fila.
_DATOS_DE_CONSEJO = (("acta", "el número del acta"), ("fecha", "la fecha"))
_DATOS_DE_GRADO = (
    ("numero", "el número del acta"),
    ("fecha", "la fecha"),
    ("nombre", "el nombre"),
    ("titulo", "el título"),
    ("cedula", "la cédula"),
)
#: El acta manuscrita de examen (1924-1946) no trae número ni cédula.
_DATOS_DEL_EXAMEN = (("fecha", "la fecha"), ("nombre", "el nombre"), ("titulo", "el título"))
#: Con qué palabra la nota de una fila ya habla de cada dato.
_YA_DICHO = {
    "acta": "número",
    "numero": "número",
    "fecha": "fecha",
    "nombre": "nombre",
    "titulo": "título",
    "cedula": "cédula",
}
#: Lo que en observaciones dice que un dato se completó razonando.
_RAZONADO = re.compile(
    r"se corrigi|de su ceremonia|segunda lectura|hoja por hoja|deducid|ajustad|se tomó"
)


def _vacio(valor: object) -> bool:
    return valor is None or str(valor).strip() in ("", NO_APLICA)


def _datos_de(fila: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    tipo = fila.get("tipo")
    # Lo que no es un acta dice en su nota lo que le falta, con sus campos.
    if tipo == ROTULO_DE_CEREMONIA or not es_de_actas(fila):
        return ()
    if tipo == TIPO_DE_GRADO and es_acta_de_examen(fila.get("acta")):
        return _DATOS_DEL_EXAMEN
    return _DATOS_DE_GRADO if tipo == TIPO_DE_GRADO else _DATOS_DE_CONSEJO


def explicar_lo_que_falta(fila: dict[str, object]) -> dict[str, object]:
    """La fila con el porqué de cada dato que le falta, si su nota no lo decía ya.

    El operador pidió que ninguna celda llegue vacía sin explicación: si el
    papel no deja leer un dato, la fila dice cuál y en qué páginas buscarlo.
    """
    nota = str(fila.get("observaciones") or "")
    faltan = [
        nombre
        for campo, nombre in _datos_de(fila)
        if _vacio(fila.get(campo)) and _YA_DICHO[campo] not in nota
    ]
    if faltan:
        desde, hasta = fila.get("pagina_inicial"), fila.get("pagina_final")
        donde = f"la página {desde}" if desde == hasta else f"las páginas {desde} a {hasta}"
        aviso = f"no se encontró {_enumerar(faltan)} en {donde} del PDF: revíselo en el papel"
        fila["observaciones"] = f"{nota}; {aviso}" if nota else aviso
    return fila


def validar_inventario(filas: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """El control de calidad del inventario antes de entregarlo: qué tan completo va.

    Cuenta las filas completas, las que se completaron razonando -- un año
    corregido, la fecha de la ceremonia, una segunda lectura -- y las que
    llevan algún dato que el papel no trae o no deja leer, por dato. Las hojas
    de ceremonia no cuentan: el FUID no les da fila.
    """
    total = completas = razonadas = pendientes = nombres_dudosos = 0
    por_dato: dict[str, int] = {}
    for fila in filas:
        datos = _datos_de(fila)
        if not datos:
            continue
        total += 1
        faltan = [nombre for campo, nombre in datos if _vacio(fila.get(campo))]
        if faltan:
            pendientes += 1
            for nombre in faltan:
                por_dato[nombre] = por_dato.get(nombre, 0) + 1
        else:
            completas += 1
        if _RAZONADO.search(str(fila.get("observaciones") or "")):
            razonadas += 1
        if "nombre dudoso" in str(fila.get("observaciones") or ""):
            nombres_dudosos += 1
    return {
        "filas": total,
        "completas": completas,
        "razonadas": razonadas,
        "pendientes": pendientes,
        "por_dato": por_dato,
        # Los nombres que las lecturas de la hoja no confirmaron del todo.
        "nombres_dudosos": nombres_dudosos,
    }


def _fecha_de_la_fila(valor: object) -> date | None:
    """«12-07-2017» de la fila a una fecha; ``None`` si no hay."""
    hallada = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", str(valor or ""))
    if not hallada:
        return None
    try:
        return date(int(hallada.group(3)), int(hallada.group(2)), int(hallada.group(1)))
    except ValueError:
        return None


def _numero_por_la_serie(filas: list[dict[str, object]]) -> None:
    """El número de un acta que el OCR truncó, deducido de las sesiones vecinas del mismo libro.

    «ACTA N'l?» del 12/07/2017 entre la 16 (07/07) y la 18 (14/08) es la 17;
    «ACTA N° 01.'^» del 11/09/2015 entre la 012 y la 014, la 013 (Odontología,
    UPD3859796 y UPD3859789, 2026-10-30). Sólo cuando falta un número y uno
    solo entre las dos vecinas, lo leído es su comienzo y la fecha cae entre
    las de ellas. Se anota.
    """
    por_libro: dict[str, list[dict[str, object]]] = {}
    for fila in filas:
        por_libro.setdefault(str(fila.get("archivo") or ""), []).append(fila)
    for suyas in por_libro.values():
        for antes, fila, despues in zip(suyas, suyas[1:], suyas[2:], strict=False):
            leidos = [str(x.get("numero") or "") for x in (antes, fila, despues)]
            if not all(leido.isdigit() for leido in leidos):
                continue
            previo, leido, siguiente = (int(x) for x in leidos)
            falta = previo + 1
            if siguiente != falta + 1 or leido == falta or not str(falta).startswith(str(leido)):
                continue
            fechas = [_fecha_de_la_fila(x.get("fecha")) for x in (antes, fila, despues)]
            if None in fechas or not fechas[0] <= fechas[1] <= fechas[2]:
                continue
            ancho = max(len(leidos[0]), len(leidos[2]))
            fila["numero"] = str(falta).zfill(ancho)
            nota = (
                f"el número del acta se leyó «{leidos[1]}» y se dedujo de la serie: "
                f"va entre la {leidos[0]} y la {leidos[2]}"
            )
            fila["observaciones"] = "; ".join(parte for parte in (nota, str(fila.get("observaciones") or "")) if parte)


def _anio_por_las_vecinas(filas: list[dict[str, object]]) -> None:
    """La fecha de una sesión con el año mal leído, corregida por las sesiones vecinas del libro.

    «30-01-1968» entre la 3 del 23-01-1961 y la 5 del 04-02-1961 es el
    30-01-1961: la mano escribe «Enero 30/61» y el 1 sale 8 (UPD3859712). La
    regla es la de grado: la fecha tiene que estar lejos de las de sus vecinas
    (``fechas_fuera_de_lugar``) y el año corregido, a una cifra del leído, caer
    entre ellas (``corregir_anio``). En el libro manuscrito la fecha la lee la
    IA y no se descarta: aquí se corrige si se ve claro, y se anota.
    """
    fechas = [_fecha_de_la_fila(fila.get("fecha")) for fila in filas]
    for indice in sorted(fechas_fuera_de_lugar(fechas)):
        leida = fechas[indice]
        if leida is None:
            continue
        corregida = corregir_anio(leida, vecinas_de(fechas, indice))
        if corregida is None:
            continue
        fechas[indice] = corregida
        fila = filas[indice]
        fila["fecha"] = corregida.strftime("%d-%m-%Y")
        nota = (
            f"en el papel se leyó {leida.strftime('%d-%m-%Y')}; la fecha se corrigió a "
            f"{fila['fecha']} por las actas vecinas: revísela en el papel"
        )
        fila["observaciones"] = "; ".join(parte for parte in (nota, str(fila.get("observaciones") or "")) if parte)


def _numero_por_la_serie_del_anio(filas: list[dict[str, object]]) -> None:
    """El número de cada sesión de un libro que numera desde 1 cada año, por la serie de su año.

    UPD3859712 (Consejo Directivo de Medicina, 1960-1963, a mano): «Acta # 4»
    leído «44», «Acta f 6» sin número, la 27 leída «24». La regla es
    ``numeros_por_series_anuales``: sólo cambia el acta que cabe justa entre
    dos números de su serie, o la que no se leyó. Se anota lo leído.
    """
    leidos = [str(fila.get("numero") or "") for fila in filas]
    anios = [fecha.year if (fecha := _fecha_de_la_fila(fila.get("fecha"))) else None for fila in filas]
    ancho = max((len(leido) for leido in leidos if leido.startswith("0") and leido.isdigit()), default=0)
    for fila, leido, corregido in zip(filas, leidos, numeros_por_series_anuales(leidos, anios), strict=True):
        if corregido is None:
            continue
        fila["numero"] = corregido.zfill(ancho)
        nota = (
            f"el número del acta se leyó «{leido}» y es el {fila['numero']} de la serie de su año"
            if leido
            else f"el número del acta no se leyó y es el {fila['numero']} de la serie de su año"
        )
        fila["observaciones"] = "; ".join(parte for parte in (nota, str(fila.get("observaciones") or "")) if parte)


def _deducir_en(filas: list[dict[str, object]]) -> None:
    tramos = [
        (
            _folio(fila.get("folio_inicial")),
            _folio(fila.get("folio_final")),
            # Un acta de grado puede traer «140-141», el rango de su folio
            # manuscrito, y no un número: entonces no hay folios que encadenar.
            _folio(fila.get("folios")) or 0,
        )
        for fila in filas
    ]
    for indice, (inicial, final, deducido) in enumerate(folios_por_continuidad(tramos)):
        if not deducido:
            continue
        fila = filas[indice]
        antes = next(t[1] for t in reversed(tramos[:indice]) if t[1] is not None)
        despues = next(t[0] for t in tramos[indice + 1 :] if t[0] is not None)
        fila["folio_inicial"], fila["folio_final"] = inicial, final
        fila["folios"] = final - inicial + 1
        avisos = [
            aviso
            for aviso in str(fila.get("observaciones") or "").split("; ")
            if aviso and not aviso.startswith("sin folio inicial y final")
        ]
        fila["observaciones"] = "; ".join(
            [_DEDUCIDO.format(antes=antes, despues=despues), *avisos]
        )


def _folio(valor: object) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def clave_natural(nombre: str) -> list[tuple[int, int | str]]:
    """El nombre con sus números como números: «2N°…» antes que «10N°…»."""
    return [(0, int(trozo)) if trozo.isdigit() else (1, trozo.lower()) for trozo in re.split(r"(\d+)", nombre) if trozo]


def puesto_en_su_carpeta(nombre: str, hermanos: Collection[str]) -> int:
    """El puesto de un PDF entre los de su carpeta, desde 1, en el orden natural del FUID.

    Es el «NN_» del acta suelta (el operador, 2026-12-10, UPD3859771): las diez
    actas sueltas de la UPD salían todas «01_» porque cada PDF de origen se
    numeraba solo, y la carpeta quedaba en otro orden que su FUID. Con su
    puesto, la carpeta y el inventario van en el mismo orden: el de
    ``inventario_de_la_carpeta``, que es el de los archivos del cliente.
    """
    todos = sorted({*hermanos, nombre}, key=clave_natural)
    return todos.index(nombre) + 1


#: El PDF de una fila en su columna de resultado: «Dividido en 03_X.pdf» o
#: «Ya era un acta…; se entrega como 01_X.pdf».
_SU_PDF = re.compile(r"(?:^Dividido en |; se entrega como )((\d+)_.+\.pdf)$", re.IGNORECASE)


def orden_que_no_casa(filas: Sequence[Mapping[str, object]]) -> list[str]:
    """Dónde el orden del FUID no es el de los PDF en su carpeta; vacío si casan (el operador, 2026-12-10).

    «Que la posición en la que estén en la carpeta esté en el orden en el
    inventario, y como estén en el inventario, que estén en la carpeta.» Con
    las filas ya en el orden del FUID, cada PDF lleva delante su «NN_», que es
    su sitio en la carpeta donde queda: el acta suelta en la de su UPD, el
    acta de un libro dividido en la del libro. En cada carpeta, el «NN_» tiene
    que crecer fila a fila; puede repetirse sólo en filas seguidas del mismo
    PDF (el acta colectiva). Cada desorden se dice con los dos PDF.
    """
    fallas: list[str] = []
    ultimo: dict[str, tuple[int, str]] = {}
    for fila in filas:
        hallado = _SU_PDF.search(str(fila.get("resultado") or "").strip())
        if hallado is None:
            continue
        pdf, numero = hallado.group(1), int(hallado.group(2))
        carpeta = str(fila.get("carpeta") or "")
        if hallado.group(0).lower().startswith("dividido"):
            carpeta = f"{carpeta}/{Path(str(fila.get('archivo') or '')).stem}"
        antes = ultimo.get(carpeta)
        if antes is not None and (numero < antes[0] or (numero == antes[0] and pdf != antes[1])):
            fallas.append(f"«{pdf}» va en el FUID después de «{antes[1]}», pero en la carpeta va antes o en el mismo puesto")
        ultimo[carpeta] = (numero, pdf)
    return fallas


def _orden_natural(fila: Mapping[str, object]) -> list[object]:
    """Por carpeta, archivo y página; los números del nombre como números."""
    clave: list[object] = []
    for campo in ("carpeta", "archivo"):
        clave.extend(
            (0, int(trozo)) if trozo.isdigit() else (1, trozo.lower())
            for trozo in re.split(r"(\d+)", str(fila.get(campo) or ""))
            if trozo
        )
        clave.append((2, ""))
    clave.append((0, int(fila.get("pagina_inicial") or 0)))
    return clave
