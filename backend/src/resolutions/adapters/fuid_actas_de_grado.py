"""El FUID de las actas de grado: una fila por graduado, en la plantilla oficial.

Es el formato que el operador entregó como modelo («16. SECRETARIA
INVENTARIO_ACTAS DE GRADO.xlsx»), que es el FO-GD-008 de la Universidad
rellenado así:

* **Nombre o asunto**: el nombre y la especialidad, «MARTHA LUCIA HERRERA
  VILLAMIZAR - ESPECIALISTA EN GESTION DE LA CALIDAD Y AUDITORIA EN SALUD»: el
  mismo texto con que se llama su PDF (``asunto_del_graduado``).
* **Consecutivo inicial**: el número del acta tal como va impreso, «01/05»;
  **final**: la cédula del graduado, sin puntos. Lo pidió el operador el
  2026-11-05 para todas las actas de grado; antes la cédula iba en la D.
  Lo que el papel no trae -- el formulario de 1958 no imprime número de acta;
  el acta antigua no trae cédula -- queda **vacío**, nunca N/A ni un número
  deducido de la serie (el operador, 2026-12-10).
* **Fechas extremas**: la fecha del acta, la misma en las dos, «03/03/2005».
* **Caja** y **carpeta**: «00C003292» y «UPD3859821», de dónde está el PDF.
* **No. de folios**: cuántos folios -- hojas -- tiene el acta, «1»; **No. de
  folios SIAR**: cuántas páginas se escanearon. No el folio manuscrito de la
  esquina, que es el lugar del acta en el libro y no su tamaño (2026-10-31).
* Las demás columnas -- código TRD, tomo, otro, soporte, frecuencia -- en
  blanco, como en el modelo. **Notas** lleva lo que no se
  pudo leer, para quien revise.

Una fila por PDF entregado, sin excepción (el operador, 2026-12-10: «es una
fila por PDF, una fila por archivo»). Las hojas de la ceremonia que no son de
ningún graduado -- listado, resolución, portada -- llevan la suya, con el
nombre de su PDF; hasta entonces no la llevaban, como en el modelo de
Secretaría, y la carpeta no cuadraba con el inventario.

El acta de varios -- la colectiva de grado del libro manuscrito (UPD3859802),
el examen de un curso o el supletorio de varios alumnos -- es un PDF y una
fila, con el nombre de su PDF por asunto (``del_acta_entera``). Hasta el
2026-12-10 daba una fila por graduado con los folios en la del primero y 0 en
las demás (``folios_en``): UPD3859689 salía con 188 PDF y 431 filas.

Las actas manuscritas de examen -- las de 1924-1946 de la caja 00C003362 y las
de Odontología de 1952-1971 -- van como cualquier persona desde el 2026-11-27
(el estándar único de la Universidad): «NOMBRE - DOCTOR EN ODONTOLOGIA»,
«NOMBRE - QUINTO PREPARATORIO»; desde, el número del acta si el papel lo trae
(vacío si no: el folio no es un número de acta, 2026-12-10); hasta, la cédula.
Antes (2026-11-04) eran «ACTA
DE EXAMEN PREPARATORIO DE GRADO - QUINTO PREPARATORIO - NOMBRE» con el folio en
desde y hasta.

Lo que el libro trae cosido entre las actas y no es una hoja de la ceremonia --
la lista de alumnos o de la promoción, la carta con que un graduado autoriza a
otro a recibir su diploma, la constancia de paz y salvo -- lleva su fila con su
título (``fila_de_la_ceremonia``, 2026-11-27).

La cabecera -- entidad, unidad administrativa, oficina productora, objeto -- es
la de la plantilla y no se toca: el operador la dio por fija.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass, replace
from pathlib import Path

from ..application.fuid import FuidRow
from ..application.inventory_document import template_for
from ..domain.acta_grado import (
    EXAMEN_QUE_NO_GRADUA,
    asunto_del_acta_de_grado,
    es_acta_de_examen,
    es_encabezado_con_fila,
    es_encabezado_de_lista,
    es_un_titulo,
    fecha_de_la_lista,
    fechas_extremas_de_la_lista,
    nombre_de_la_colectiva,
    nombre_de_lo_que_no_es_un_graduado,
    nombre_del_acta_de_grado,
    numero_impreso_del_acta,
)
from ..domain.doctype import DocumentType
from ..domain.esqueleto_de_nombres import (
    asunto_de_la_posesion,
    es_nombre_de_posesion,
    es_pdf_de_posesion,
)
from .fuid_inventory import FuidInventory

#: Lo que se escribe donde no se pudo leer un dato que el FUID pide.
NO_LEIDO = "N/A"
#: El consecutivo -- inicial y final, D y E -- que el papel no trae: vacío, nunca N/A ni un
#: número deducido. «El inventario debe estar muy limpio… si no están se dejan vacíos» (el
#: operador, 2026-12-10, con UPD3859688: el formulario de 1958 no imprime número de acta).
VACIO = ""
#: Las filas que no van al FUID: las hojas de la ceremonia.
CEREMONIA = "CEREMONIA DE GRADO"
ACTA_DE_GRADO = "ACTA DE GRADO"
#: Lo que lleva detrás el rótulo del acta anulada (``acta_consejo.ANULADA``).
ANULADA = "ANULADA"

#: «00C003284», también con el rótulo pegado: Medicina nombra sus cajas
#: «CAJA00C003268», sin espacio, y con ``\b`` delante no se encontraba ninguna.
_CAJA = re.compile(r"(?<!\d)(\d{2}C\d{6})(?!\d)")
#: «UPD3859771», también con un espacio en medio: Medicina escribe «UPD
#: 3859597 HISTORIAS ACADEMICAS 1948-1960.pdf». Se devuelve siempre junta.
_UPD = re.compile(r"\bUPD\s?(\d{7})(?!\d)")


def ubicacion(carpeta: str, archivo: str) -> tuple[str, str]:
    """La caja y la carpeta (UPD) del PDF, de su ruta: «00C003290», «UPD3859819».

    La carpeta va en el nombre del PDF cuando la caja trae los PDF sueltos
    («UPD3859819-ACTA DE GRADO 2023.pdf») y en la subcarpeta cuando van dentro
    de una («00C003284\\UPD3859771\\…»). Lo que no aparece queda en blanco: no
    se inventa una caja.
    """
    texto = f"{carpeta} {archivo}"
    caja = _CAJA.search(texto)
    upd = _UPD.search(f"{archivo} {carpeta}")
    return (caja.group(1) if caja else "", f"UPD{upd.group(1)}" if upd else "")


def _como_dict(fila: object) -> Mapping[str, object]:
    if is_dataclass(fila) and not isinstance(fila, type):
        return asdict(fila)
    return fila  # type: ignore[return-value]


def _fecha_del_fuid(fecha: object) -> str:
    """«03-03-2005» del inventario a «03/03/2005», como la escribe el modelo."""
    texto = str(fecha or "")
    if re.fullmatch(r"\d{2}-\d{2}-\d{4}", texto):
        return texto.replace("-", "/")
    return NO_LEIDO


def _es_numero(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _folio(inicial: object, final: object) -> int | str:
    """El folio de la fila: «140», o «140-141» si su acta ocupa dos hojas foliadas."""
    if not isinstance(inicial, int) or isinstance(inicial, bool):
        return NO_LEIDO
    if isinstance(final, int) and not isinstance(final, bool) and final != inicial:
        return f"{inicial}-{final}"
    return inicial


def _leido(valor: object) -> str | None:
    """El dato tal como se leyó, o ``None`` si no se leyó: vacío o N/A."""
    texto = str(valor or "").strip()
    return texto if texto and texto != NO_LEIDO else None


#: El PDF en que quedó la fila, en su columna de resultado: «Dividido en
#: 03_X.pdf» al partir un libro, o «Ya era un acta…; se entrega como 01_X.pdf»
#: (``acta_consejo.SE_ENTREGA_COMO``, 2026-11-13).
SU_PDF = re.compile(r"(?:^Dividido en |; se entrega como )(.+\.pdf)$", re.IGNORECASE)


def nombre_del_pdf(fila: Mapping[str, object]) -> str | None:
    """El nombre del PDF de la fila sin su orden ni su extensión: «ACTA DE GRADO NO. 01 - 27-11-1980».

    Es lo que el operador ve en la carpeta y busca desde el FUID; ``None`` si
    la fila no dice en qué PDF quedó (sólo se inventarió).
    """
    archivo = str(fila.get("archivo_generado") or "")
    if not archivo and (su_pdf := SU_PDF.search(str(fila.get("resultado") or ""))):
        archivo = su_pdf.group(1)
    nombre = re.split(r"[\\/]", archivo)[-1]
    nombre = re.sub(r"^\d+_", "", re.sub(r"\.pdf$", "", nombre, flags=re.IGNORECASE)).strip()
    return nombre or None


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.upper().split())


def _rango_de_la_colectiva(rotulo: str) -> str | None:
    """El número del acta colectiva de su rótulo: «05410249 A 05410253», «03»; ``None`` si no lo tiene.

    Va en el asunto del graduado sólo si su nombre no se leyó: «ACTA No.
    05410249 A 05410253 - ENFERMERA - cédula - fecha» (2026-11-28).
    """
    numero = re.sub(r"^\s*ACTA DE GRADO\s*(?:No\.\s*)?", "", rotulo, flags=re.IGNORECASE).strip()
    return None if not numero or numero.upper().startswith("SIN NUMERO") else numero


#: Un número de acta, o el rango de la colectiva: «03», «01/05», «082-2005 BIS»,
#: «05408120 A 05408124». No un rótulo con palabras.
_ES_UN_NUMERO_DE_ACTA = re.compile(r"^\s*[\d/.\-]+(?:\s+BIS)?(?:\s+A\s+[\d/.\-]+(?:\s+BIS)?)?\s*$", re.IGNORECASE)

def _numero_del_acta(fila: Mapping[str, object]) -> str:
    """El número del acta tal como va impreso -- «01/05», «082-2005», «054231116» --, o vacío.

    Del encabezado, que lo trae con su «BIS» si lo lleva; si no, del número
    suelto que guardan las filas de antes.
    """
    return numero_impreso_del_acta(fila.get("acta"), fila.get("numero")) or VACIO


#: Los exámenes que no gradúan: su asunto sigue siendo «NOMBRE - QUINTO
#: PREPARATORIO» (el operador, 2026-12-11: «examen preparatorio o anual»).
_EXAMEN_QUE_NO_GRADUA = EXAMEN_QUE_NO_GRADUA

#: El tipo del acta de grado de varios, el mismo que abre el nombre de su PDF.
ACTA_DE_GRADO_COLECTIVA = "ACTA DE GRADO COLECTIVA"


def asunto_en_su_colectiva(asunto: str) -> str:
    """«NOMBRE - TITULO - ACTA DE GRADO COLECTIVA»: la fila de un graduado del acta colectiva.

    El operador, 2026-12-07, con la fila «RUEDA SOTO MARINA» sola al lado de
    las de las actas de uno, «NOMBRE - DOCTOR EN MEDICINA Y CIRUGIA»: «no hay un
    estándar… ahí podrías colocar el nombre del alumno… y agregar acta de
    grado colectiva». Agregada detrás y no delante: el 2026-11-28 dijo del acta
    delante del nombre del graduado «así está muy mal». Así la fila de la
    colectiva es la de un alumno -- su nombre y su título, en ese orden -- y
    dice además de qué acta es. Si el nombre no se leyó a la perfección, el
    asunto es el identificador del acta (``asunto_del_graduado``), que ya dice
    qué es: no se le añade nada.
    """
    persona = asunto.split(" - ", 1)[0]
    if not persona or persona.startswith("ACTA") or re.search(r"\d", persona) or asunto.endswith(ACTA_DE_GRADO_COLECTIVA):
        return asunto
    return f"{asunto} - {ACTA_DE_GRADO_COLECTIVA}"


def _como_su_pdf(fila: Mapping[str, object]) -> str:
    """El asunto de la fila de una persona o un examen de una sola: el nombre de su PDF, o el que tendría.

    El agente del estándar puede reescribir el nombre del PDF antes de
    escribirlo -- «VICTOR SANCHEZ» en un libro de posesiones es «VICTOR
    SANCHEZ - DILIGENCIA DE POSESION» (2026-12-07) -- y el recorte para caber
    en la ruta lo acorta: la fila dice lo mismo que el PDF que el operador ve
    en la carpeta, no lo que se calculó antes.
    """
    if not fila.get("acta_colectiva") and (del_pdf := nombre_del_pdf(fila)):
        return del_pdf
    return asunto_del_acta_de_grado(fila)


def _nombre_que_tendria_su_pdf(fila: Mapping[str, object]) -> str | None:
    """El nombre que llevaría el PDF del acta, para la fila que sólo se inventarió: el mismo texto, con o sin PDF."""
    from dataclasses import fields

    from ..application.acta_consejo import FilaDeActa, nombre_de_la_sesion

    suyos = {campo.name for campo in fields(FilaDeActa)}
    try:
        return nombre_de_la_sesion(FilaDeActa(**{clave: valor for clave, valor in fila.items() if clave in suyos}))
    except TypeError:  # una fila de un informe de antes, sin los campos de hoy
        return None


def fila_del_fuid(fila: Mapping[str, object]) -> FuidRow | None:
    """La fila del FUID de un graduado, o la de la hoja de su ceremonia (``fila_de_la_ceremonia``).

    El número de orden lo pone quien junta las filas (``fuid_de_la_entrega``).
    """
    if fila.get("tipo") == CEREMONIA:
        return fila_de_la_ceremonia(fila)
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
    acta = str(fila.get("acta") or NO_LEIDO)
    examen = es_acta_de_examen(acta)
    cedula = _leido(fila.get("cedula")) or VACIO
    fecha = _fecha_del_fuid(fila.get("fecha"))
    # Cuántos folios tiene el acta y cuántas páginas se escanearon: no el
    # folio manuscrito de la esquina, que es su lugar en el libro.
    # Un acta con su vuelto es un folio y dos páginas.
    desde, hasta = fila.get("pagina_inicial"), fila.get("pagina_final")
    paginas = hasta - desde + 1 if isinstance(desde, int) and isinstance(hasta, int) and hasta >= desde else 1
    if fila.get("hojas_del_pdf"):
        # Las del PDF cuando no van seguidas: el libro colectivo en el orden de
        # su folio impreso, «98, 2» (UPD3859802, 2026-11-13).
        paginas = len(fila["hojas_del_pdf"])  # type: ignore[arg-type]
    inicial, final = fila.get("folio_inicial"), fila.get("folio_final")
    if _es_numero(inicial) and _es_numero(final) and final >= inicial:
        folios = final - inicial + 1
    else:
        folios = max(1, (paginas + 1) // 2)
    # La hoja que comparte con la siguiente acta va en los dos PDF y se cuenta
    # en la que empieza en ella: la carpeta no suma dos veces la misma hoja.
    en_otra = len(fila.get("hojas_contadas_en_otra") or ())  # type: ignore[arg-type]
    if en_otra:
        paginas, folios = max(0, paginas - en_otra), max(0, folios - en_otra)
    if fila.get("folios_en"):
        # Un graduado de un acta colectiva que no es el primero: el acta y sus
        # folios ya se cuentan en la fila del primero, y aquí van en 0 para que
        # la carpeta no sume la misma hoja treinta veces (UPD3859802,
        # 2026-11-12). Su nota dice en qué fila están.
        folios = paginas = 0
    # El acta de grado de una persona: su asunto lleva delante «ACTA DE GRADO»
    # y su número impreso (el operador, 2026-12-11), con su título al final: el
    # mismo texto que su PDF (2026-12-14; ``nombre_del_acta_de_grado``).
    de_un_graduado = False
    if fila.get("del_acta_entera"):
        # El acta de varios: una fila por PDF (el operador, 2026-12-07 con
        # UPD3859682 y 2026-12-10 para todos los libros). El asunto es el nombre
        # de su PDF, el mismo texto que el operador ve en la carpeta; desde, el
        # número del acta si el papel lo imprime -- la colectiva con rango,
        # «05408120 A 05408124», el primero y en hasta el último --; hasta,
        # vacío si no, porque el acta es de varios y no hay una cédula suya.
        # Sin PDF, el nombre que tendría, con la forma de entrega de la colectiva
        # (el operador, 2026-12-14; ``nombre_de_la_colectiva``).
        asunto = nombre_del_pdf(fila) or nombre_de_la_colectiva(
            _nombre_que_tendria_su_pdf(fila) or asunto_del_acta_de_grado(fila)
        )
        rango = _rango_de_la_colectiva(str(fila.get("acta_colectiva") or "")) if fila.get("acta_colectiva") else None
        if rango and not _ES_UN_NUMERO_DE_ACTA.match(rango):
            # El rótulo del examen de varios es su tipo -- «EXAMEN SUPLETORIO»,
            # «ACTA FOLIO 5 - EXAMEN DE REVISION» --, no un número: salía en
            # «CONSECUTIVO Inicial» (UPD3859689, 2026-12-10).
            rango = None
        extremos = re.fullmatch(r"(\S+)\s+A\s+(\S+)", rango or "")
        numero = _leido(fila.get("numero")) or rango
        desde_hasta = (extremos.group(1), extremos.group(2)) if extremos else (numero or VACIO, VACIO)
    elif examen:
        # El examen, como cualquier persona (el estándar único, 2026-11-27):
        # «NOMBRE - DOCTOR EN ODONTOLOGIA», «NOMBRE - QUINTO PREPARATORIO», el
        # mismo texto que su PDF. Desde, el número del acta si el papel lo trae
        # -- Odontología, «Acta No 132» --; hasta, la cédula. Lo que el papel no
        # trae queda vacío: el folio del libro no es el número del acta. Lo era
        # hasta el 2026-12-10, y el formulario de 1958 de UPD3859688, sin número,
        # salía con el folio deducido de la esquina -- 0, 1, 2, 3, 3, 4 -- en «desde»:
        # «¿ves aquí algún número de acta? el inventario debe estar muy limpio».
        # Sin nombre leído a la perfección, lo que identifica el acta: «ACTA No.
        # 38 - DOCTOR EN ODONTOLOGIA - 20-05-1953» (2026-11-28); el anulado lo
        # dice al final, «… - ANULADA».
        numero = _leido(fila.get("numero"))
        asunto = _como_su_pdf(fila)
        desde_hasta = (numero or VACIO, cedula)
        # El examen que confiere el título es el acta de grado de la persona
        # -- el «examen final de Grado» de 1958 --; el preparatorio, no.
        de_un_graduado = any(
            es_un_titulo(parte) and not _EXAMEN_QUE_NO_GRADUA.search(_plano(parte)) for parte in asunto.split(" - ")[1:]
        )
    elif acta.endswith(ANULADA) and not fila.get("acta_colectiva"):
        # El acta individual anulada, a máquina, con su graduado: el mismo texto
        # que su PDF, «PEDRO PEREZ GOMEZ - ODONTOLOGO - ANULADA». Antes iba por
        # la rama de la colectiva y el FUID decía «ACTA DE GRADO No. 5 ANULADA -
        # ODONTOLOGO», que no casa con su PDF (2026-11-28).
        asunto = asunto_del_acta_de_grado(fila)
        desde_hasta = (_numero_del_acta(fila).removesuffix(f" {ANULADA}"), cedula)
        de_un_graduado = True
    elif acta.endswith(ANULADA):
        # El acta anulada no gradúa a nadie (UPD3859802, 2026-11-13): su fila
        # es la del acta, que lo dice, y no la de un graduado en blanco. Con el
        # nombre de su PDF, que es el del acta con su fecha, para encontrarlo.
        rotulo = (nombre_del_pdf(fila) if fila.get("acta_colectiva") else None) or acta
        titulo = _leido(fila.get("titulo"))
        if titulo and _plano(titulo) in _plano(rotulo):
            # El PDF del acta de varios ya lleva su título: «ACTA DE GRADO
            # VARIOS ESTUDIANTES - <primero> - ENFERMERA - ANULADA» (2026-12-03).
            titulo = None
        asunto = " - ".join(parte for parte in (rotulo, titulo) if parte)
        desde_hasta = (_numero_del_acta(fila).removesuffix(f" {ANULADA}"), VACIO)
    else:
        # El graduado (2026-11-05): el asunto es el nombre y la especialidad,
        # el mismo texto con que se llama su PDF; desde, el número del acta; y
        # hasta, su cédula. Sin nombre leído a la perfección, lo que identifica
        # el acta: su número, su título, su cédula y su fecha (2026-11-28).
        if fila.get("acta_colectiva") and not _leido(fila.get("numero")):
            # El graduado del acta colectiva sin su número propio: el del acta,
            # «05410249 A 05410253», si su nombre no se leyó a la perfección.
            fila = {**fila, "numero": _rango_de_la_colectiva(str(fila["acta_colectiva"]))}
        # Sólo «NOMBRE - ESPECIALIDAD», también en el acta colectiva (el
        # operador, 2026-11-28, de «ACTA DE GRADO 05410249 A 05410253 -
        # 29-10-2010 - <NOMBRE> - ENFERMERA»: «así está muy mal»). Antes la
        # fila empezaba por el nombre del PDF de su acta (2026-11-13); el número
        # del acta va en «desde».
        if fila.get("acta_colectiva"):
            asunto = asunto_en_su_colectiva(asunto_del_acta_de_grado(fila))
        else:
            asunto = _como_su_pdf(fila)
            de_un_graduado = True
        desde_hasta = (_numero_del_acta(fila), cedula)
    if del_pdf := nombre_del_pdf(fila):
        # Una fila por PDF y con su nombre (el operador, 2026-12-10): la fila que
        # sabe en qué PDF quedó se llama como él, en todas las ramas. El acta de
        # varios sin alumno legible decía «ACTA FOLIO 1 - EXAMEN DE REVISION -
        # 11-02-1926» y su PDF «EXAMEN DE REVISION VARIOS ESTUDIANTES - 11-02-1926».
        asunto = del_pdf
    de_posesion = es_nombre_de_posesion(asunto) or es_pdf_de_posesion(asunto)
    if de_un_graduado and not de_posesion:
        asunto = nombre_del_acta_de_grado(asunto, desde_hasta[0])
    if de_posesion:
        # La posesión (el operador, 2026-12-11): «POSESION <persona> CARGO
        # <cargo>»; desde, el número de la diligencia; hasta, la cédula. Lo que
        # el papel no trae, vacío. Desde el 2026-12-15 su PDF ya se llama así
        # -- con la fecha detrás si el nombre se repite en el libro -- y el
        # asunto es su nombre sin el «NNN_» (``nombre_del_pdf_de_la_posesion``).
        numero = _leido(fila.get("numero"))
        if numero and (numero.upper() == ANULADA or not numero.strip("0")):
            numero = None
        if not es_pdf_de_posesion(asunto):
            asunto = asunto_de_la_posesion(asunto)
        desde_hasta = (numero or VACIO, cedula)
    return FuidRow(
        orden=0,
        asunto=asunto,
        codigo_trd="",
        consecutivo_inicial=desde_hasta[0],
        consecutivo_final=desde_hasta[1],
        fecha_inicial=fecha,
        fecha_final=fecha,
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=folios,
        folios_siar=paginas,
        soporte="",
        frecuencia="",
        notas=str(fila.get("observaciones") or ""),
        pagina_inicial=fila.get("pagina_inicial"),  # type: ignore[arg-type]
    )


def _asunto_como_su_pdf(acta: str, pdf: str | None) -> str:
    """El asunto de la resolución de la ceremonia: el nombre de su PDF, «RESOLUCION 02214 - … DE- ENFERMERO (A) - 15-12-2021».

    El asunto «… TITULO DE: ENFERMERO» no encontraba el PDF «… TITULO DE-
    ENFERMERO … - 15-12-2021»: Windows no deja «:» en un nombre y el PDF lleva
    la fecha (Odontología, 2026-11-13: 46 resoluciones). El mismo texto, también
    si el nombre se recortó para caber en la ruta: el asunto entero ya no se
    encontraba buscándolo en la carpeta (13 de las 46), y el operador pidió el
    2026-11-05 que el PDF y el FUID digan lo mismo.
    """
    return pdf or acta


def _fecha_del_fuid_de(fecha: object) -> str:
    return fecha.strftime("%d/%m/%Y") if fecha is not None else NO_LEIDO  # type: ignore[attr-defined]


def _fila_de_lo_cosido(fila: Mapping[str, object], acta: str) -> FuidRow:
    """La fila de una lista, una carta o una constancia cosida entre las actas (2026-11-27).

    El asunto es su título, el mismo que su PDF; desde y hasta, N/A en la lista
    y en el documento de una persona la cédula de quien lo firma en hasta. La
    lista lleva las fechas de su promoción, o del 1 de enero al 31 de diciembre
    del año de su periodo; el documento, la suya.
    """
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
    desde, hasta = fila.get("pagina_inicial"), fila.get("pagina_final")
    paginas = hasta - desde + 1 if isinstance(desde, int) and isinstance(hasta, int) and hasta >= desde else 1
    if es_encabezado_de_lista(acta):
        texto = str(fila.get("fecha") or "")
        leida = fecha_de_la_lista(texto) if re.fullmatch(r"\d{2}-\d{2}-\d{4}", texto) else None
        inicial, final = fechas_extremas_de_la_lista(acta, leida)
        fechas = (_fecha_del_fuid_de(inicial), _fecha_del_fuid_de(final))
        consecutivos = (VACIO, VACIO)
    else:
        fecha = _fecha_del_fuid(fila.get("fecha"))
        fechas = (fecha, fecha)
        consecutivos = (VACIO, _leido(fila.get("cedula")) or VACIO)
    return FuidRow(
        orden=0,
        # Sin su PDF, el mismo nombre que le daría la división: el título, y si
        # no la distingue -- «LISTA DE ALUMNOS» a secas --, sus páginas (2026-11-28).
        asunto=nombre_del_pdf(fila) or nombre_de_lo_que_no_es_un_graduado(fila),
        codigo_trd="",
        consecutivo_inicial=consecutivos[0],
        consecutivo_final=consecutivos[1],
        fecha_inicial=fechas[0],
        fecha_final=fechas[1],
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=max(1, (paginas + 1) // 2),
        folios_siar=paginas,
        soporte="",
        frecuencia="",
        notas=str(fila.get("observaciones") or ""),
        pagina_inicial=fila.get("pagina_inicial"),  # type: ignore[arg-type]
    )


def fila_de_la_ceremonia(fila: Mapping[str, object]) -> FuidRow | None:
    """La fila de la resolución que autoriza los grados, de lo cosido entre las actas y de toda hoja de la ceremonia.

    Lo pidió el operador el 2026-11-12 (Odontología): la «RESOLUCIÓN No. 01633,
    por medio de la cual se autorizan grados secretariales», con su lista de
    egresados, es un documento del libro y va al FUID con su número. El
    2026-11-27: la lista de alumnos o de la promoción, «su PDF y su fila», y la
    carta o la constancia de una persona, la suya. Y desde el 2026-12-10 también
    la portada y la hoja de la ceremonia: «es una fila por PDF, una fila por
    archivo… si un PDF tiene 40 páginas, 39 de estudiantes y 1 la portada, en el
    inventario deben existir 40 filas». Antes no llevaban fila, como en el
    modelo de Secretaría, y la carpeta no cuadraba con el inventario.
    """
    acta = str(fila.get("acta") or "")
    if es_encabezado_con_fila(acta) or not acta.startswith("RESOLUCION"):
        # Su asunto, el nombre de su PDF: «PORTADA - <libro>», «<libro> -
        # PAGINAS 1-1», la lista con su título; desde y hasta, vacíos salvo la
        # cédula de quien firma una carta o una constancia.
        return _fila_de_lo_cosido(fila, acta)
    # Con su BIS: «RESOLUCION 052 BIS» es la 052 BIS-1972 (2026-11-28). El
    # número es el que sigue al rótulo: la que no lo trae legible no toma el
    # año de lo que resuelve, «… 22 DE JULIO DE 2005» (Secretaría 3292, 2026-11-29).
    numero = re.match(r"RESOLUCION (\d{3,6}(?: BIS\b)?)", acta)
    fecha = _fecha_del_fuid(fila.get("fecha"))
    # El número completo, con su año, como en las resoluciones de la caja 3303:
    # «01633-2021» (el operador, 2026-11-12).
    anio = re.search(r"(19|20)\d{2}$", str(fila.get("fecha") or ""))
    completo = f"{numero.group(1)}-{anio.group(0)}" if numero and anio else (numero.group(1) if numero else VACIO)
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
    desde, hasta = fila.get("pagina_inicial"), fila.get("pagina_final")
    paginas = hasta - desde + 1 if isinstance(desde, int) and isinstance(hasta, int) and hasta >= desde else 1
    return FuidRow(
        orden=0,
        asunto=_asunto_como_su_pdf(acta, nombre_del_pdf(fila)),
        codigo_trd="",
        consecutivo_inicial=completo,
        consecutivo_final=completo,
        fecha_inicial=fecha,
        fecha_final=fecha,
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=max(1, (paginas + 1) // 2),
        folios_siar=paginas,
        soporte="",
        frecuencia="",
        notas=str(fila.get("observaciones") or ""),
        pagina_inicial=fila.get("pagina_inicial"),  # type: ignore[arg-type]
    )


def filas_del_fuid(filas: Sequence[object]) -> list[FuidRow]:
    """Las filas del FUID, una por graduado y en el orden en que llegan."""
    resultado: list[FuidRow] = []
    for fila in map(_como_dict, filas):
        convertida = fila_del_fuid(fila)
        if convertida is not None:
            resultado.append(replace(convertida, orden=len(resultado) + 1))
    return resultado


def escribir_fuid_de_actas_de_grado(
    filas: Sequence[object], destino: Path, *, plantilla: Path | None = None
) -> Path:
    """Escribe el FUID de las actas de grado en ``destino`` y devuelve su ruta."""
    return FuidInventory(plantilla or template_for(DocumentType.ACTA)).write(
        filas_del_fuid(filas), destino
    )
