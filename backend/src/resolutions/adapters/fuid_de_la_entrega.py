"""El FUID de cualquier habilidad: una plantilla, una forma de fila y un escritor.

Lo pidió el operador el 2026-10-29 sobre el REPOSITORIO UDC: «estandarízame
todas esas habilidades, que la idea es volver a usarlo», con el mismo FUID para
cada carpeta y su inventario general. Las habilidades que inventarían papel de
la Universidad -- actas de consejo, actas de grado, historias académicas,
matrículas, recibos, archivos que no se parten -- escriben todas el FO-GD-008
(``assets/fuid-fo-gd-008.xlsx``, la plantilla que dio el operador), con la
oficina productora de su carpeta en la cabecera.

Cada habilidad deja sus filas en el informe de cada PDF (``inventario_actas``),
cada una con su ``tipo``. Aquí se juntan:

* ``fila_del_fuid`` convierte una fila a la del FUID según su tipo. La que no
  lleva fila -- las hojas de una ceremonia de grado, lo de antes de la primera
  ficha de un estudiante -- da ``None``.
* ``filas_del_fuid`` convierte las de una carpeta o una corrida entera,
  numeradas desde 1 y con el nombre de su archivo en NOTAS («Archivo: …»), que
  es lo que deja cruzar la planilla con la carpeta.
* ``escribir_fuid`` las escribe en la plantilla.

Las columnas siguen la fila guía de la plantilla del operador: el orden desde
1; «nombre - título» en el asunto; la cédula y el código en el consecutivo; la
caja y la UPD; los folios. Lo que cada tipo pone en ellas está en su adaptador:
``fuid_actas_de_consejo``, ``fuid_actas_de_grado``, ``fuid_historias``,
``fuid_nominas``. Un tipo
nuevo que no necesite reglas propias usa ``fila_generica`` con los nombres de
campo de abajo, sin tocar nada más.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from ..application.acta_consejo import TIPO_DOCUMENTAL
from ..application.fuid import VACIO, Cabecera, FuidRow
from ..application.inventory_document import template_for
from ..domain.doctype import DocumentType
from ..domain.historia_academica import HISTORIA_ACADEMICA, SIN_ESTUDIANTE
from ..domain.nomina import NOMINA
from . import fuid_actas_de_consejo, fuid_actas_de_grado, fuid_historias, fuid_nominas
from .fuid_actas_de_grado import CEREMONIA, NO_LEIDO, ubicacion
from .fuid_inventory import FuidInventory

logger = logging.getLogger(__name__)

#: El sufijo del FUID de cada subcarpeta: «UPD3859753__FUID.xlsx», como el de
#: cada libro de diplomas.
SUFIJO_DEL_FUID = "__FUID.xlsx"

#: Y el del FUID que deja cada PDF junto a su trabajo: «libro__inventario.xlsx».
#: Es el sufijo que busca el botón «Inventario en Excel» de la pantalla
#: (``routers/salidas.py``). Vivía en el Excel de actas de consejo, que se quitó
#: el 2026-11-11: el inventario de la Universidad es el FUID y nada más.
SUFIJO_JUNTO_AL_TRABAJO = "__inventario.xlsx"

#: Cómo firmaba el bot el Excel de actas de consejo que escribía hasta el
#: 2026-11-11: el nombre, la hoja y el autor del libro. Por los tres se
#: reconoce lo suyo para retirarlo sin tocar un Excel que dejó otro.
_EXCEL_DE_ACTAS = "ACTAS *__inventario*.xlsx"
_HOJA_DE_ACTAS = "Inventario de actas"
_AUTOR_DE_ACTAS = "División de documentos AFINIA"

#: «Dividido en 03_X.pdf», o el acta suelta que se entrega con el nombre de su
#: fila: «Ya era un acta…; se entrega como 01_X.pdf» (2026-11-13).
_DIVIDIDO = fuid_actas_de_grado.SU_PDF
_FECHA = re.compile(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})")


def _entero(valor: object) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def _fecha(valor: object, *, final: bool) -> str:
    """«03-03-2005», «3/3/2005» o un año suelto a «03/03/2005»; N/A si no hay fecha."""
    if anio := _entero(valor):
        return f"31/12/{anio}" if final else f"01/01/{anio}"
    if hallada := _FECHA.fullmatch(str(valor or "").strip()):
        dia, mes, anio_texto = hallada.groups()
        return f"{int(dia):02d}/{int(mes):02d}/{anio_texto}"
    return NO_LEIDO


def fila_generica(fila: Mapping[str, object]) -> FuidRow:
    """La fila de un tipo sin reglas propias: matrícula, recibo, un archivo entero.

    Campos que lee: ``asunto`` (si no, el tipo y el ``nombre``), ``cedula``,
    ``codigo`` (o, si no hay, ``consecutivo``), ``fecha_inicial`` y
    ``fecha_final`` (fecha o año), ``folios``, ``observaciones``, ``carpeta`` y
    ``archivo``.
    """
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
    asunto = str(fila.get("asunto") or "").strip()
    if not asunto:
        # Su nombre y su tipo; sin ellos, el de su PDF. Nunca «DOCUMENTO», que
        # no es el nombre de nada (2026-11-28, el reglamento del 2026-12-09).
        from ..domain.nombre_con_identificador import raiz_del_nombre

        leidos = [str(fila.get(campo) or "").strip() for campo in ("nombre", "tipo")]
        asunto = " - ".join(p for p in leidos if p and p != NO_LEIDO) or raiz_del_nombre(_pdf_generado(fila)) or NO_LEIDO
    consecutivo = str(fila.get("consecutivo") or "").strip()
    folios = _entero(fila.get("folios"))
    # D/E vacíos si no hay dato (lo pide el operador para FUID limpio)
    ci = str(fila.get("cedula") or "").strip() or consecutivo
    cf = str(fila.get("codigo") or "").strip() or consecutivo
    return FuidRow(
        orden=0,
        asunto=asunto,
        codigo_trd="",
        consecutivo_inicial=ci if ci else VACIO,
        consecutivo_final=cf if cf else VACIO,
        fecha_inicial=_fecha(fila.get("fecha_inicial"), final=False),
        fecha_final=_fecha(fila.get("fecha_final") or fila.get("fecha_inicial"), final=True),
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=folios if folios else NO_LEIDO,  # type: ignore[arg-type]
        folios_siar=folios if folios else NO_LEIDO,  # type: ignore[arg-type]
        soporte="",
        frecuencia="",
        notas=str(fila.get("observaciones") or ""),
        pagina_inicial=_entero(fila.get("pagina_inicial")),
    )


def _sin_estudiante(fila: Mapping[str, object]) -> FuidRow:
    """La fila de las hojas de antes de la primera ficha de un libro de historias: su PDF, su fila.

    «Es una fila por PDF, una fila por archivo» (el operador, 2026-12-10): lo
    que no es de ningún estudiante sale en su PDF, «SIN FICHA DE ESTUDIANTE -
    PAGINAS 1-2», y desde entonces también con su fila, con ese asunto.
    """
    return fila_generica(
        {
            **fila,
            "cedula": None,
            "codigo": None,
            "fecha_inicial": fila.get("fecha_inicial") or fila.get("anio_inicial"),
            "fecha_final": fila.get("fecha_final") or fila.get("anio_final"),
        }
    )


#: El tipo de las filas que llegan ya hechas: las del FUID que escribió su
#: propia habilidad -- un legajo de resoluciones, un archivo inventariado entero,
#: un legajo de matrículas --, guardadas en ``fuid`` tal cual.
FILA_HECHA = "FILA DEL FUID"

#: El tipo de la fila de un PDF que su habilidad no supo partir -- unas
#: historias académicas sin una ficha reconocible -- y se inventaría entero:
#: ningún PDF de la Universidad se queda sin su fila (2026-10-30).
PDF_ENTERO = "PDF ENTERO"

_CAMPOS = frozenset(FuidRow.__dataclass_fields__)

#: Lo que lleva delante el nombre de un PDF y no es su asunto: la UPD
#: («UPD3859752-», «UPD 3859601 », «UPD0077188 - ») y el número de orden pegado
#: («1HISTORIAS ACADEMICAS 1993»).
_UPD_DELANTE = re.compile(r"^\s*UPD\s?\d{7}\s*[-–_]?\s*", re.IGNORECASE)
_ORDEN_PEGADO = re.compile(r"^\d{1,2}(?=[^\W\d_])")
#: Un año del nombre: 1900 a 2030. Pegados («19441969») o con el segundo en dos
#: cifras detrás de un guion («1924-46»).
_ANIO = r"(?:19\d{2}|20[0-3]\d)"
_DOS_PEGADOS = re.compile(rf"(?<!\d)({_ANIO})({_ANIO})(?!\d)")
_CON_CORTO = re.compile(rf"(?<!\d)({_ANIO})\s*-\s*(\d{{2}})(?!\d)")
_CUATRO_CIFRAS = re.compile(r"(?<!\d)(\d{4})(?!\d)")


def asunto_del_nombre(archivo: str) -> str:
    """«UPD3860000-EXAMENES PREPARATORIOS DE GRADO 1924-46.pdf» → «EXAMENES PREPARATORIOS DE GRADO 1924-46»."""
    nombre = Path(str(archivo or "")).stem
    nombre = _ORDEN_PEGADO.sub("", _UPD_DELANTE.sub("", nombre))
    return " ".join(nombre.split()).upper() or NO_LEIDO


def anios_del_nombre(archivo: str) -> tuple[int | None, int | None]:
    """El primer y el último año que dice el nombre del PDF.

    Un número de cuatro cifras que no es un año posible -- «1926-1395», que
    el cliente inventarió como 1926 a 1935 -- deja ese extremo en ``None``: no
    se adivina cuál quiso escribir.
    """
    nombre = Path(str(archivo or "")).stem
    #: Cada año por dónde aparece, y ``None`` donde hay un número imposible.
    vistos: list[tuple[int, int | None]] = []
    for hallado in _DOS_PEGADOS.finditer(nombre):
        vistos += [(hallado.start(1), int(hallado.group(1))), (hallado.start(2), int(hallado.group(2)))]
    nombre = _DOS_PEGADOS.sub(lambda m: " " * len(m.group(0)), nombre)
    for hallado in _CON_CORTO.finditer(nombre):
        largo = int(hallado.group(1))
        corto = int(hallado.group(1)[:2] + hallado.group(2))
        vistos += [(hallado.start(1), largo), (hallado.start(2), corto if corto >= largo else corto + 100)]
    nombre = _CON_CORTO.sub(lambda m: " " * len(m.group(0)), nombre)
    for hallado in _CUATRO_CIFRAS.finditer(nombre):
        numero = int(hallado.group(1))
        vistos.append((hallado.start(1), numero if 1900 <= numero <= 2030 else None))
    vistos.sort()
    anios = [anio for _donde, anio in vistos if anio is not None]
    if not anios:
        return None, None
    if len(anios) == 1 and len(vistos) > 1:
        # Uno se lee y el otro no: el que se lee dice el extremo de su lado.
        return (anios[0], None) if vistos[0][1] is not None else (None, anios[0])
    return min(anios), max(anios)


#: «TOMO I», «TOMO 2», «tomo 2», «-TOMO 1», «TOMO N° 3»: el número del tomo, en
#: cifras o en romanos. Un año pegado («TOMO 2003») no es un tomo, y un romano
#: tiene que ser uno válido: «TOMO CIVIL» no dice ninguno.
_TOMO = re.compile(
    r"(?<![A-Z0-9])TOMO[\s._#:-]*(?:N[°ºO]\.?\s*)?"
    r"(?P<tomo>\d{1,3}(?!\d)|(?=[IVXLC])C{0,3}(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))"
    r"(?![A-Z0-9])",
    re.IGNORECASE,
)


def tomo_de_la_ruta(carpeta: str, archivo: str) -> str:
    """El tomo que dice el nombre del PDF o, si no, su carpeta; vacío si ninguno lo dice.

    El operador, 2026-11-27, sobre «8. ACTA 9 FACULTAD DE ODONTOLOGIA
    CALIFICACIONES 3194 - 3198»: la columna «Tomo» del FUID lleva el tomo que
    dice la ruta del libro. «ACTAS DECADA. 1990-1994 TOMO II.pdf» → «II»,
    «1992-2002- tomo 2.pdf» → «2», «TOMO 1 2003-2010.pdf» → «1», y en
    «RESOLUCIONES DECANATURA 2003-2010 TOMO 1\\…» la carpeta dice «1». Se
    escribe como lo dice la ruta -- romano o en cifras, sin pasar de uno a
    otro --, en mayúsculas y sin ceros delante («TOMO 05» → «5»). Primero el
    nombre del PDF, que es lo más cercano al libro;
    después sus carpetas, de la más honda a la elegida. **Nada inventado**: si
    ninguna lo dice, vacío, como las demás columnas que la Universidad deja en
    blanco (caja y UPD también salen sólo de la ruta, ``ubicacion``).
    """
    partes = [parte for parte in re.split(r"[\\/]", str(archivo or "")) if parte]
    sitios = partes[-1:] + partes[-2::-1]
    sitios += [parte for parte in reversed(re.split(r"[\\/]", str(carpeta or ""))) if parte]
    for sitio in sitios:
        if hallado := _TOMO.search(sitio):
            tomo = hallado.group("tomo").upper()
            return str(int(tomo)) if tomo.isdigit() else tomo
    return ""


def _fechas_del_nombre(archivo: str) -> tuple[str, str]:
    inicial, final = anios_del_nombre(archivo)
    return (
        f"01/01/{inicial}" if inicial else NO_LEIDO,
        f"31/12/{final}" if final else NO_LEIDO,
    )


def fila_del_pdf_entero(fila: Mapping[str, object]) -> FuidRow:
    """La fila de un PDF inventariado entero: el asunto y los años de su nombre.

    Es lo que ya hace el inventario del cliente -- «HISTORIAS ACADEMICAS
    1948-1960», 95 folios, 1948 a 1960 --, y lo que queda cuando el papel no se
    deja partir: mejor una fila por PDF que dice de dónde sacó cada dato que un
    PDF sin fila.
    """
    archivo = str(fila.get("archivo") or "")
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), archivo)
    inicial, final = _fechas_del_nombre(archivo)
    folios = _entero(fila.get("folios"))
    hojas = _entero(fila.get("folios_del_cliente"))
    notas = str(fila.get("observaciones") or "")
    if hojas:
        notas = "; ".join(parte for parte in (notas, _NOTA_DE_LOS_FOLIOS) if parte)
    # D/E vacíos para PDF entero (lo pide el operador para FUID limpio)
    return FuidRow(
        orden=0,
        asunto=asunto_del_nombre(archivo),
        codigo_trd="",
        consecutivo_inicial=VACIO,
        consecutivo_final=VACIO,
        fecha_inicial=inicial,
        fecha_final=final,
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=hojas or (folios if folios else NO_LEIDO),  # type: ignore[arg-type]
        folios_siar=folios if folios else NO_LEIDO,  # type: ignore[arg-type]
        soporte="",
        frecuencia="",
        notas=notas,
        pagina_inicial=_entero(fila.get("pagina_inicial")),
    )


#: Lo que dice la nota cuando los folios son los del inventario del cliente.
_NOTA_DE_LOS_FOLIOS = (
    "No. de folios: las hojas del inventario del cliente; No. de folios SIAR: las páginas escaneadas"
)


def fila_hecha(fila: Mapping[str, object]) -> FuidRow | None:
    """La fila que ya escribió su habilidad, con la caja y la UPD de su carpeta.

    Su habilidad no sabe en qué caja está el PDF -- la saca de los ajustes,
    que en una corrida de carpeta no la dicen -- y aquí sí se sabe, por la
    ruta: «00C003303» y «UPD3859990». Lo demás se respeta, salvo lo que un
    archivo inventariado entero no dejó leer de su encabezado -- un libro
    manuscrito de 1924 --: el asunto y los años salen entonces de su nombre, y
    la nota lo dice.
    """
    from ..application.archivo_fuid import SIN_ASUNTO

    datos = fila.get("fuid")
    if not isinstance(datos, Mapping):
        return None
    hecha = FuidRow(**{campo: valor for campo, valor in datos.items() if campo in _CAMPOS})
    archivo = str(fila.get("archivo") or "")
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), archivo)
    hecha = replace(hecha, caja=caja or hecha.caja, carpeta=upd or hecha.carpeta)
    if not fila.get("entero") or not archivo:
        return hecha
    # Opción B del operador (2026-10-30): las hojas del cliente en «No. de
    # folios» y las páginas escaneadas en «No. de folios SIAR».
    if hojas := _entero(fila.get("folios_del_cliente")):
        paginas = hecha.folios_siar if _entero(hecha.folios_siar) else hecha.folios
        hecha = replace(
            hecha,
            folios=hojas,
            folios_siar=paginas,
            notas="; ".join(parte for parte in (hecha.notas, _NOTA_DE_LOS_FOLIOS) if parte),
        )
    tomado: list[str] = []
    if hecha.asunto.strip() in ("", SIN_ASUNTO, NO_LEIDO):
        hecha = replace(hecha, asunto=asunto_del_nombre(archivo))
        tomado.append("el asunto")
    inicial, final = _fechas_del_nombre(archivo)
    if hecha.fecha_inicial == NO_LEIDO and inicial != NO_LEIDO:
        hecha = replace(hecha, fecha_inicial=inicial)
        tomado.append("la fecha inicial")
    if hecha.fecha_final == NO_LEIDO and final != NO_LEIDO:
        hecha = replace(hecha, fecha_final=final)
        tomado.append("la fecha final")
    if tomado:
        nota = f"{', '.join(tomado)}, del nombre del archivo: el papel no los dejó leer"
        hecha = replace(hecha, notas="; ".join(parte for parte in (hecha.notas, nota[0].upper() + nota[1:]) if parte))
    return hecha


#: Qué adaptador convierte cada tipo de fila. El que no está aquí va a
#: ``fila_generica``; una fila sin tipo es de un acta de consejo, que es como
#: llegan las de los informes viejos.
CONVERSORES: dict[str, Callable[[Mapping[str, object]], FuidRow | None]] = {
    TIPO_DOCUMENTAL: fuid_actas_de_consejo.fila_del_fuid,
    fuid_actas_de_grado.ACTA_DE_GRADO: fuid_actas_de_grado.fila_del_fuid,
    # La resolución que autoriza los grados, la portada y la hoja de la
    # ceremonia: cada PDF su fila (2026-12-10).
    fuid_actas_de_grado.CEREMONIA: fuid_actas_de_grado.fila_de_la_ceremonia,
    HISTORIA_ACADEMICA: fuid_historias.fila_del_fuid,
    # Los libros de calificaciones (2026-11-27): el alumno y la lista de la
    # promoción, que sí lleva fila, con el estándar único de la Universidad.
    fuid_historias.CALIFICACIONES: fuid_historias.fila_del_fuid,
    fuid_historias.LISTA_DE_ALUMNOS: fuid_historias.fila_del_fuid,
    NOMINA: fuid_nominas.fila_del_fuid,
    # Lo de antes de la primera ficha, su PDF y su fila (2026-12-10).
    SIN_ESTUDIANTE: _sin_estudiante,
    FILA_HECHA: fila_hecha,
    PDF_ENTERO: fila_del_pdf_entero,
}


def _pdf_generado(fila: Mapping[str, object]) -> str:
    """El PDF en que quedó la fila al dividir, o ``""`` si no se escribió uno suyo."""
    generado = str(fila.get("archivo_generado") or "")
    if not generado and (dividido := _DIVIDIDO.search(str(fila.get("resultado") or ""))):
        generado = dividido.group(1)
    return generado


def archivo_de(fila: Mapping[str, object]) -> str:
    """El archivo de la fila: el PDF en que quedó, o el original y sus páginas."""
    if generado := _pdf_generado(fila):
        return generado
    archivo = str(fila.get("archivo") or "")
    desde, hasta = _entero(fila.get("pagina_inicial")), _entero(fila.get("pagina_final"))
    if not archivo or desde is None or fila.get("entero"):
        return archivo
    if hasta is None or hasta == desde:
        return f"{archivo}, pág. {desde}"
    return f"{archivo}, págs. {desde} a {hasta}"


#: Lo que dice el acta que se inventarió sin partir su PDF (``YA_ERA_UN_ACTA`` de
#: ``application/acta_consejo``).
_SIN_DIVIDIR = "Ya era un acta: inventariada sin dividir"


def _libro_sin_leer(fila: Mapping[str, object]) -> bool:
    """Si es un PDF que se entregó entero sin que se leyera de él ni el número ni la fecha.

    «UPD3859693 ACTAS CONSEJO DIRECTIVO 1925-1945», 296 hojas manuscritas con
    «Solo OCR»: salía «ACTA DE CONSEJO DE FACULTAD - PAGINAS 1-296», un asunto
    que no es el de su PDF, y sin los años que su nombre sí dice (2026-12-10).
    Es un PDF entero, y su fila la del PDF entero.
    """
    if str(fila.get("resultado") or "").strip() != _SIN_DIVIDIR:
        return False
    return all(str(fila.get(campo) or "").strip() in ("", NO_LEIDO) for campo in ("acta", "numero", "fecha"))


def fila_del_fuid(fila: Mapping[str, object]) -> FuidRow | None:
    """La fila del FUID de cualquier tipo, con su archivo en NOTAS; ``None`` si no lleva fila."""
    conversor = (
        fila_del_pdf_entero
        if _libro_sin_leer(fila)
        else CONVERSORES.get(str(fila.get("tipo") or TIPO_DOCUMENTAL), fila_generica)
    )
    convertida = conversor(fila)
    if convertida is None:
        return None
    # La caja que anota el cliente cuando la ruta no la dice: «20.ACTAS DE
    # GRADO 3362» trae sus PDF sueltos, sin subcarpeta de caja (2026-10-30).
    if convertida.caja in ("", NO_LEIDO) and fila.get("caja_del_cliente"):
        convertida = replace(convertida, caja=str(fila["caja_del_cliente"]))
    # El tomo que dice la ruta del PDF, en todas las habilidades (2026-11-27);
    # el que su conversor ya sacó del papel, si sacó uno, se respeta. Sin tomo
    # en la ruta queda vacío también en las filas hechas que traían «N/A»: la
    # columna del tomo no mezcla las dos formas en un mismo FUID.
    if str(convertida.tomo or "").strip() in ("", NO_LEIDO):
        convertida = replace(
            convertida, tomo=tomo_de_la_ruta(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
        )
    convertida = _sin_asunto_simple(fila, convertida)
    convertida = _asunto_al_reglamento(fila, convertida)
    archivo = archivo_de(fila)
    # Una fila hecha que ya dice su archivo -- la resolución partida en
    # «03_RESOLUCION-00031.pdf» -- no lleva además el del original.
    if archivo and "Archivo: " not in convertida.notas:
        convertida = replace(
            convertida, notas="; ".join(parte for parte in (convertida.notas, f"Archivo: {archivo}") if parte)
        )
    return convertida


#: Las filas cuyo asunto no pasa por la red de los nombres simples: la historia
#: académica, cuyo asunto es el nombre del estudiante o N/A (lo lee así la
#: auditoría de los datos); el acta de consejo, que lleva su resumen; el PDF
#: entregado entero con el nombre del cliente; y la fila que ya hizo su
#: habilidad (resoluciones, diplomas), que nombra con la regla en su origen.
_SIN_LA_RED = frozenset({HISTORIA_ACADEMICA, SIN_ESTUDIANTE, TIPO_DOCUMENTAL, PDF_ENTERO, FILA_HECHA})


def _sin_asunto_simple(fila: Mapping[str, object], convertida: FuidRow) -> FuidRow:
    """La fila sin un asunto simple: la red del FUID de la regla de los nombres (2026-11-28).

    Cada habilidad ya nombra con lo que distingue al documento
    (``con_identificador``). Si a una fila se le escapa un asunto que no dice
    nada -- «CEREMONIA DE GRADO», «N/A - ODONTOLOGIA», «LISTA DE ALUMNOS» --,
    aquí se corrige y se dice en el registro: si su PDF sí lleva un nombre que
    lo distingue, el asunto es ése (el asunto dice lo mismo que el PDF, el
    estándar único de la Universidad); si no, sus páginas, las mismas que le
    añade al PDF el escritor (``sin_nombre_simple``). Sin nota en el FUID: las
    NOTAS van al cliente vacías.
    """
    from ..domain.estandar_de_nombres import lo_distingue_su_papel
    from ..domain.nombre_con_identificador import (
        con_identificador,
        es_nombre_simple,
        raiz_del_nombre,
    )

    tipo = str(fila.get("tipo") or TIPO_DOCUMENTAL)
    if tipo in _SIN_LA_RED or not es_nombre_simple(convertida.asunto) or lo_distingue_su_papel(convertida.asunto):
        return convertida
    del_pdf = raiz_del_nombre(_pdf_generado(fila))
    if del_pdf and not es_nombre_simple(del_pdf):
        asunto = del_pdf
    else:
        base = convertida.asunto if convertida.asunto.strip() not in ("", NO_LEIDO) else tipo
        # Sin sus páginas desde el 2026-12-11 (el operador: «nada de PAGINAS en
        # el nombre»), como su PDF: lo que el papel no distingue va a Revisión.
        asunto = con_identificador(base)
    if asunto == convertida.asunto:
        return convertida
    logger.warning(
        "%s: el asunto «%s» es un nombre simple; en el FUID va «%s»", fila.get("archivo") or "fila", convertida.asunto, asunto
    )
    return replace(convertida, asunto=asunto)


#: Las filas cuyo asunto no es un nombre del estándar: la historia académica,
#: cuyo asunto es el estudiante o N/A (lo lee así la auditoría de los datos), y
#: el PDF entregado entero, con el nombre que le puso el cliente.
_SIN_EL_REGLAMENTO = frozenset({HISTORIA_ACADEMICA, SIN_ESTUDIANTE, PDF_ENTERO})


def _asunto_al_reglamento(fila: Mapping[str, object], convertida: FuidRow) -> FuidRow:
    """El asunto de la fila con la forma del reglamento de nombres: el inventario cumple lo mismo que el PDF.

    El operador, 2026-12-09: «en el inventario, haz también que se hagan
    cumplir las reglas». Se arregla sólo con la verdad: el asunto cortado en un
    conector -- «… DOCTOR EN MEDICINA Y» -- lo pierde; la persona sola lleva lo
    que dice su PDF, si ése la completa, o lo que es su papel
    (``lo_que_es_el_papel``). Lo demás lo mide la puerta del estándar sobre su
    PDF, que en la Universidad se llama igual que su asunto.
    """
    from ..domain.acta_grado import lo_que_es_el_papel
    from ..domain.esqueleto_de_nombres import es_asunto_de_una_persona
    from ..domain.estandar_de_nombres import (
        CONECTOR_AL_FINAL,
        MAS_DE_UNA_PERSONA,
        PERSONA_SOLA,
        faltas_de_la_forma,
    )
    from ..domain.nombre_con_identificador import raiz_del_nombre, sin_conector_al_final
    from ..domain.nombres import una_vez

    asunto = convertida.asunto
    if str(fila.get("tipo") or "") in _SIN_EL_REGLAMENTO or asunto.strip() in ("", NO_LEIDO):
        return convertida
    if es_asunto_de_una_persona(asunto):
        # «ACTA DE GRADO No. 2 NOMBRE», «POSESION NOMBRE CARGO …»: la forma del
        # FUID que dictó el operador el 2026-12-11, no la de un nombre de PDF.
        return convertida
    reglas = {falta.regla for falta in faltas_de_la_forma(asunto)}
    if MAS_DE_UNA_PERSONA in reglas:
        cabeza, *resto = asunto.split(" - ")
        asunto = " - ".join([una_vez(cabeza), *resto])
        reglas = {falta.regla for falta in faltas_de_la_forma(asunto)}
    if CONECTOR_AL_FINAL in reglas:
        asunto = sin_conector_al_final(asunto)
    if PERSONA_SOLA in reglas:
        del_pdf = raiz_del_nombre(_pdf_generado(fila))
        if del_pdf.startswith(f"{asunto} - ") and not faltas_de_la_forma(del_pdf):
            asunto = del_pdf
        else:
            asunto = f"{asunto} - {lo_que_es_el_papel(fila.get('acta'), libro=str(fila.get('archivo') or ''))}"
    if asunto == convertida.asunto:
        return convertida
    logger.warning(
        "%s: el asunto «%s» no cumple el reglamento de nombres; en el FUID va «%s»",
        fila.get("archivo") or "fila",
        convertida.asunto,
        asunto,
    )
    return replace(convertida, asunto=asunto)


#: Las columnas del formato que nunca van en blanco: lo que no se sabe o el
#: papel no trae, «N/A» (el operador, 2026-12-11: «no quiero campos blancos en
#: el Excel; si un documento no tiene fecha o cédula, va N/A»). Revierte el
#: «se dejan vacíos» del 2026-12-10.
_NUNCA_EN_BLANCO = (
    "asunto",
    "codigo_trd",
    "consecutivo_inicial",
    "consecutivo_final",
    "fecha_inicial",
    "fecha_final",
    "caja",
    "carpeta",
    "tomo",
    "otro",
    "soporte",
    "frecuencia",
    "notas",
)


#: Un consecutivo lleva cifras -- «002-1951», «01/05», «81» -- o es romano, «XII».
_ES_UN_CONSECUTIVO = re.compile(r"\d|^\s*[IVXLCDM]+\s*$")
#: Y no lleva palabras: «ACTA FOLIO 5 - EXAMEN DE REVISION» no es un número de
#: acta (UPD3859689, 2026-12-10). Salvo «BIS», la «A» de un rango y la letra
#: pegada al número, «052A».
_PALABRA_QUE_NO_ES_DE_UN_NUMERO = re.compile(r"(?<![A-Z])(?!BIS\b)[A-Z]{2,}", re.IGNORECASE)


def _es_consecutivo(valor: str) -> bool:
    """Si el valor puede ir en «CONSECUTIVO»: un número, un rango, una cédula o un romano."""
    if re.fullmatch(r"\s*[IVXLCDM]+\s*", valor):
        return True
    return bool(_ES_UN_CONSECUTIVO.search(valor)) and not _PALABRA_QUE_NO_ES_DE_UN_NUMERO.search(valor)


def al_estandar(fila: FuidRow) -> FuidRow:
    """La fila con el estándar único del FUID de la Universidad, sea cual sea la habilidad que la hizo.

    El operador, 2026-12-10, al auditar «prueba»: las resoluciones llevaban
    «N/A» en el código, la caja y otro, y las actas esas celdas vacías; y un
    examen de varios alumnos llevaba «EXAMEN SUPLETORIO» en «CONSECUTIVO
    Inicial». Aquí, la última puerta antes del Excel: ninguna celda en blanco
    -- lo que no se sabe, «N/A» (2026-12-11) -- y un consecutivo sin ninguna
    cifra no es un consecutivo.
    """
    cambios = {
        campo: NO_LEIDO
        for campo in _NUNCA_EN_BLANCO
        if not str(getattr(fila, campo) or "").strip()
        or (
            campo.startswith("consecutivo")
            and str(getattr(fila, campo)).strip() != NO_LEIDO
            and not _es_consecutivo(str(getattr(fila, campo)))
        )
    }
    cambios = {campo: valor for campo, valor in cambios.items() if getattr(fila, campo) != valor}
    return replace(fila, **cambios) if cambios else fila


def _es_portada(fila: Mapping[str, object], convertida: FuidRow) -> bool:
    """La portada del libro: la hoja de la ceremonia de la página 1 o la que se llama «PORTADA»."""
    return convertida.asunto.upper().startswith("PORTADA") or (
        fila.get("tipo") == CEREMONIA and _entero(fila.get("pagina_inicial")) == 1
    )


def _clave_de_fecha(fecha: str) -> tuple[str, str, str] | None:
    partes = fecha.split("/")
    return (partes[2], partes[1], partes[0]) if len(partes) == 3 and all(p.isdigit() for p in partes) else None


def _con_las_fechas_del_libro(filas: list[tuple[Mapping[str, object], FuidRow]]) -> list[FuidRow]:
    """La portada sin fecha, con las fechas extremas de su carpeta: cubre el libro entero (2026-12-10)."""
    por_carpeta: dict[str, list[tuple[str, str, str]]] = {}
    for _fila, convertida in filas:
        for fecha in (convertida.fecha_inicial, convertida.fecha_final):
            if clave := _clave_de_fecha(str(fecha or "")):
                por_carpeta.setdefault(convertida.carpeta, []).append(clave)
    resultado = []
    for fila, convertida in filas:
        fechas = por_carpeta.get(convertida.carpeta)
        if fechas and _clave_de_fecha(str(convertida.fecha_inicial or "")) is None and _es_portada(fila, convertida):
            primera, ultima = min(fechas), max(fechas)
            convertida = replace(
                convertida,
                fecha_inicial="/".join(reversed(primera)),
                fecha_final="/".join(reversed(ultima)),
            )
        resultado.append(convertida)
    return resultado


def filas_del_fuid(filas: Sequence[Mapping[str, object]]) -> list[FuidRow]:
    """Las filas del FUID, en el orden en que llegan, numeradas desde 1 y al estándar único (``al_estandar``)."""
    hechas: list[tuple[Mapping[str, object], FuidRow]] = []
    for fila in filas:
        convertida = fila_del_fuid(fila)
        if convertida is not None:
            hechas.append((fila, al_estandar(convertida)))
    return [replace(convertida, orden=orden) for orden, convertida in enumerate(_con_las_fechas_del_libro(hechas), start=1)]


def plantilla_del_fuid() -> Path:
    """La plantilla FO-GD-008 que dio el operador, la misma para todas las habilidades."""
    return template_for(DocumentType.ACTA)


def escribir_fuid(
    filas: Sequence[Mapping[str, object]] | Sequence[FuidRow],
    destino: Path,
    *,
    oficina: str | None = None,
    plantilla: Path | None = None,
) -> Path:
    """Escribe el FUID en ``destino`` con la oficina productora de su carpeta.

    ``filas`` son las de las habilidades (diccionarios con su ``tipo``) o filas
    del FUID ya hechas, que se escriben tal cual.
    """
    if all(isinstance(fila, FuidRow) for fila in filas):
        hechas = list(filas)
    else:
        hechas = filas_del_fuid(filas)  # type: ignore[arg-type]
    return FuidInventory(plantilla or plantilla_del_fuid()).write(
        hechas, destino, cabecera=Cabecera(oficina_productora=oficina or None)
    )


def ruta_del_fuid(carpeta: Path) -> Path:
    """«…\\UPD3859753\\UPD3859753__FUID.xlsx»: el FUID de una subcarpeta, dentro de ella."""
    from ..domain.naming import sheet_filename

    return carpeta / sheet_filename(carpeta.name, SUFIJO_DEL_FUID, directory_length=len(str(carpeta)))


def es_el_excel_de_actas(ruta: Path) -> bool:
    """Si es el Excel de actas de consejo que escribía el bot: su hoja y su autor, no sólo su nombre."""
    from openpyxl import load_workbook

    try:
        libro = load_workbook(ruta, read_only=True)
    except Exception:  # noqa: BLE001 - lo que no se abre como Excel no es suyo
        return False
    try:
        return libro.sheetnames[:1] == [_HOJA_DE_ACTAS] and (libro.properties.creator or "") == _AUTOR_DE_ACTAS
    finally:
        libro.close()


def retirar_el_excel_de_actas(carpeta: Path) -> list[tuple[Path, OSError]]:
    """Borra de ``carpeta`` el Excel de actas de consejo que escribió el bot. Devuelve los que no pudo.

    Desde el 2026-11-11 el inventario de la Universidad es el FUID y nada más
    («quita el de actas, ya que todo se unificará en uno solo y es el FUID»), y
    el operador eligió que una entrega de antes quede así al volver a pasar la
    carpeta. Sólo los de esta carpeta, no los de sus subcarpetas, y sólo los
    que llevan la firma del bot (``es_el_excel_de_actas``).
    """
    no_se_pudo: list[tuple[Path, OSError]] = []
    for ruta in sorted(carpeta.glob(_EXCEL_DE_ACTAS)):
        if not ruta.is_file() or not es_el_excel_de_actas(ruta):
            continue
        try:
            ruta.unlink()
        except FileNotFoundError:
            continue
        except OSError as error:
            no_se_pudo.append((ruta, error))
    return no_se_pudo
