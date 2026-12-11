"""La constancia de entrega: qué salió de un PDF de origen y si sigue entero en el destino.

Volver a lanzar una carpeta de veinte mil PDF después de un corte -- la luz, la
red, un reinicio -- no puede costar volver a leer y a pagar lo que ya está
entregado. Hasta ahora se saltaba un PDF si su carpeta del destino tenía
**algún** PDF, y eso daba por entregado lo que se cortó a la mitad de la copia,
no servía para las actas (que se entregan en la carpeta espejo) y no veía un
origen que se volvió a escanear con el mismo nombre.

Cada PDF entregado deja ahora, junto a lo suyo, un JSON pequeño:

* ``estado`` «entregando» mientras se copia y «completa» cuando terminó. Una
  constancia que se quedó en «entregando» es una entrega cortada: se rehace.
* El tamaño y la fecha del PDF de origen. Si cambian, el origen es otro y se
  vuelve a procesar.
* Los archivos que se entregaron, con su tamaño. Si falta alguno o cambió, la
  entrega ya no está entera y se rehace.
* Lo que los inventarios generales necesitan de ese PDF -- su fila del
  inventario de procesos, las filas de sus actas, sus unidades --, para que una
  corrida que lo salta lo siga contando.

Comprobarla cuesta mirar el tamaño del origen y listar una carpeta: nada del
contenido del PDF se lee, ni del origen ni del destino.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PureWindowsPath
from uuid import uuid4

from ..adapters import red_smb
from ..adapters.coordinacion_en_disco import reintentar_si_esta_en_uso

logger = logging.getLogger(__name__)

#: El nombre de la constancia en la carpeta de un PDF. Con punto delante, para
#: que no estorbe al abrir la carpeta, y no es un PDF: ningún `*.pdf` la cuenta.
NOMBRE = ".bot-entrega.json"
#: Un segundo, en nanosegundos: la precisión de la fecha más gruesa que da un
#: sistema de archivos montado.
_SEGUNDO_NS = 1_000_000_000


def misma_fecha(una: int, otra: int) -> bool:
    """Si dos fechas del origen son la misma, leída cada una con su precisión.

    Un equipo la lee por SMB (en centenas de nanosegundos) y otro, a veces, por
    una unidad montada que la da en segundos enteros: la misma copia parecía
    «cambiada» en cada equipo, que volvía a leerla entera por la red (2026-11-25,
    varios PC). Sólo se igualan si una de las dos viene en segundos enteros y
    caen en el mismo segundo; cualquier otra diferencia se comprueba con la
    firma del PDF, como siempre.
    """
    if una == otra:
        return True
    gruesa = una % _SEGUNDO_NS == 0 or otra % _SEGUNDO_NS == 0
    return gruesa and una // _SEGUNDO_NS == otra // _SEGUNDO_NS
#: Las actas se entregan en una carpeta espejo que comparten todos los PDF de
#: una subcarpeta; ahí la constancia de cada uno va en esta carpeta, con su
#: nombre.
CARPETA_DE_ACTAS = ".bot-entregas"
#: La versión del formato, por si un día cambia lo que se guarda.
VERSION = 1


class EstadoDeEntrega(StrEnum):
    ENTREGANDO = "entregando"
    COMPLETA = "completa"
    #: Entregado lo que salió, pero el libro no se pudo dividir (la garantía de
    #: la entrega lo retiene): no cuenta como entregado y la corrida siguiente
    #: lo vuelve a intentar. Su original se queda donde está.
    RETENIDA = "retenida"


class Vigencia(StrEnum):
    """Qué dice la constancia de un PDF cuando se vuelve a lanzar la carpeta."""

    #: Entregado entero y el origen es el mismo: no se vuelve a procesar.
    VIGENTE = "vigente"
    #: No hay constancia.
    SIN_CONSTANCIA = "sin constancia"
    #: La copia se cortó, o falta o cambió algún archivo entregado.
    INCOMPLETA = "incompleta"
    #: El PDF de origen no es el que se entregó: otro tamaño u otra fecha.
    ORIGEN_CAMBIADO = "origen cambiado"


@dataclass(slots=True)
class Constancia:
    origen: str
    tamano: int
    modificado_ns: int
    estado: str = EstadoDeEntrega.ENTREGANDO
    #: Lo entregado, relativo a la carpeta de la constancia: {"ruta", "bytes"}.
    archivos: list[dict] = field(default_factory=list)
    habilidad: str = ""
    job_id: str = ""
    fecha: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    #: La fila del inventario general de procesos de este PDF.
    proceso: dict | None = None
    #: Las filas de sus actas, para el Excel de la carpeta.
    actas: list[dict] = field(default_factory=list)
    #: Sus unidades, para la planilla de la entrega entera.
    unidades: list[dict] = field(default_factory=list)
    #: Su Índice Electrónico -- «nic», «territorial», «expediente» y «filas» --,
    #: para rehacer el de la carpeta del NIC con todos sus UPD sin volver a
    #: procesar ninguno (la caja de correspondencia, desde el 2026-10-22).
    indice: dict | None = None
    #: Lo que un lector leyó en el papel para fechar un documento cuando la capa
    #: del PDF no lo trae -- la fecha a mano del reconocimiento que transcribió
    #: la IA, la del sello de tinta --: {"paginas", "texto"}, por las hojas del
    #: origen. La auditoría de cierre lo suma al papel de esas hojas; sin él,
    #: daba por «no escrita» la fecha que la IA leyó bien (2026-11-11).
    lo_leido: list[dict] = field(default_factory=list)
    #: Los PDF entregados con dos o más sellos de RE distinto, con lo que hizo el
    #: agente (``correspondencia.pdf_con_varios_sellos``): la auditoría de cierre
    #: los avisa todos, y duda de los que el agente dejó en revisión (2026-11-12).
    varios_sellos: list[dict] = field(default_factory=list)
    #: El folio escrito a mano en la esquina de cada hoja del origen y lo que
    #: cada hoja trae fuera de su texto (folio, sello): con ellos razona la
    #: auditoría de cierre como razonó el revisor al procesar (2026-11-12).
    folios: dict = field(default_factory=dict)
    marcas: dict = field(default_factory=dict)
    #: La evidencia de cada parámetro de cada documento -- el RE, la fecha --,
    #: con su estado, su lectura, su página y sus candidatos
    #: (``domain.evidencia``, 2026-11-18): sobrevive a la corrida y la leen las
    #: métricas, la Revisión y la auditoría.
    evidencia: dict = field(default_factory=dict)
    #: La cola de Revisión del trabajo, con sus motivos: sin ella, tras la
    #: corrida no quedaba por qué un documento estaba en Revisión.
    revision: list[dict] = field(default_factory=list)
    #: Las hojas del origen de cada documento entregado, en el orden de sus
    #: archivos: {"hojas"}. Con ellas la auditoría casa cada fila del índice con
    #: su evidencia y su Revisión sin adivinar (2026-11-20).
    documentos: list[dict] = field(default_factory=list)
    #: Lo que el agente decidió por su cuenta -- el RE que la evidencia no dejó
    #: creer --, con la regla, la confianza y el veredicto de su auditor
    #: (``domain.resolutor_del_re``, 2026-11-23).
    decisiones_del_agente: list[dict] = field(default_factory=list)
    #: Cada anexo y con qué documento quedó -- la secuencia, la persona o la
    #: IA --, con sus pruebas y su aviso (F5g, 2026-11-23).
    secuencia_de_anexos: list[dict] = field(default_factory=list)
    #: Las hojas del origen que no van en ningún PDF a propósito -- la portada
    #: sin estudiante, fecha ni número (2026-12-11) --: {"hojas", "motivo"}.
    #: La auditoría de cierre no las cuenta como faltantes.
    omitidas: list[dict] = field(default_factory=list)
    #: El principio y el final del PDF de origen (``firma_del_origen``): dice si
    #: es el mismo aunque se haya copiado y tenga otra fecha.
    firma: str | None = None
    version: int = VERSION

    def as_dict(self) -> dict:
        return asdict(self)


def huella_del_origen(path: Path) -> tuple[int, int]:
    """Tamaño y fecha de modificación del PDF de origen, sin abrirlo.

    De una carpeta de red leída con SMB, se le pregunta al servidor.
    """
    if red_smb.por_smb(path):
        return red_smb.huella(str(path))
    datos = path.stat()
    return datos.st_size, datos.st_mtime_ns


def leer(ruta: Path) -> Constancia | None:
    """La constancia en ``ruta``, o ``None`` si no hay o no se entiende."""
    return leer_si_hay(ruta)[0]


def leer_si_hay(ruta: Path) -> tuple[Constancia | None, bool]:
    """La constancia en ``ruta`` y si el archivo está: ``(None, False)`` si no hay.

    ``(None, True)``: está y no se entiende (dañada). Así quien verifica no
    pregunta después al destino si existe: con tres rutas posibles por PDF,
    eran tres idas y vueltas más por cada uno, en cada equipo (2026-11-26).
    """
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, False
    except (OSError, ValueError):
        logger.warning("constancia ilegible en %s", ruta, exc_info=True)
        return None, True
    return _de_los_datos(datos, ruta), True


def como_se_leeria(constancia: Constancia, ruta: Path) -> Constancia | None:
    """La constancia que ``leer`` daría tras ``escribir`` esta: el mismo JSON, sin ir al disco.

    Para quien la acaba de escribir con el turno de su carpeta tomado y la
    necesita otra vez (el orden del NIC, H3a 2026-12-09): una copia propia, que
    puede cambiar sin tocar la de quien la escribió.
    """
    return _de_los_datos(json.loads(json.dumps(constancia.as_dict(), ensure_ascii=False)), ruta)


def _de_los_datos(datos: object, ruta: Path) -> Constancia | None:
    if not isinstance(datos, dict):
        return None
    conocidos = set(Constancia.__dataclass_fields__)
    try:
        constancia = Constancia(**{clave: valor for clave, valor in datos.items() if clave in conocidos})
    except (TypeError, ValueError):
        return None
    if (
        not isinstance(constancia.origen, str)
        or type(constancia.tamano) is not int
        or constancia.tamano < 0
        or type(constancia.modificado_ns) is not int
        or not isinstance(constancia.estado, str)
        or not isinstance(constancia.fecha, str)
        or not isinstance(constancia.archivos, list)
        or not all(isinstance(archivo, dict) for archivo in constancia.archivos)
        or not isinstance(constancia.habilidad, str)
        or not isinstance(constancia.job_id, str)
        or (constancia.proceso is not None and not isinstance(constancia.proceso, dict))
        or not isinstance(constancia.actas, list)
        or not isinstance(constancia.unidades, list)
        or (constancia.indice is not None and not isinstance(constancia.indice, dict))
        or not isinstance(constancia.lo_leido, list)
        or not isinstance(constancia.varios_sellos, list)
        or not isinstance(constancia.folios, dict)
        or not isinstance(constancia.marcas, dict)
        or not isinstance(constancia.evidencia, dict)
        or not isinstance(constancia.revision, list)
        or not isinstance(constancia.decisiones_del_agente, list)
        or not isinstance(constancia.secuencia_de_anexos, list)
        or (constancia.firma is not None and not isinstance(constancia.firma, str))
        or type(constancia.version) is not int
    ):
        logger.warning("constancia con datos inválidos en %s", ruta)
        return None
    return constancia


def escribir(ruta: Path, constancia: Constancia, *, carpeta_existe: bool = False) -> None:
    """La escribe entera o no la escribe: a un temporal y luego en su sitio.

    Un corte a media escritura dejaría un JSON roto, que se leería como «sin
    constancia» y daría por entregado lo que no se sabe si lo está.

    ``carpeta_existe``: quien la llama acaba de crear o listar la carpeta, y
    preguntarlo otra vez son dos idas y vueltas más a un destino de red.
    """
    if not carpeta_existe:
        nueva = not ruta.parent.exists()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if nueva and ruta.parent.name == CARPETA_DE_ACTAS:
            _ocultar(ruta.parent, carpeta=True)
    # Con nombre único: dos equipos -- o dos hilos -- que escriben la misma
    # constancia no se pisan el temporal (2026-11-25, varios PC en un destino).
    temporal = ruta.with_name(f"{ruta.name}.{uuid4().hex[:8]}.tmp")
    temporal.write_text(json.dumps(constancia.as_dict(), ensure_ascii=False), encoding="utf-8")
    # Windows no deja reemplazar un archivo oculto: se le quita la marca antes.
    _ocultar(ruta, oculto=False)
    # Ni uno que otro equipo está leyendo en ese momento (comprueba si ya está
    # entregado): se reintenta. Sin esto, la constancia «completa» no se
    # escribía y el PDF quedaba como entrega cortada (2026-11-25, varios PC).
    try:
        reintentar_si_esta_en_uso(lambda: os.replace(temporal, ruta))
    except OSError:
        with contextlib.suppress(OSError):
            temporal.unlink()
        raise
    _ocultar(ruta)


#: El atributo de Windows que esconde un archivo en el explorador.
_OCULTO = 0x2
_NORMAL = 0x80
_CARPETA = 0x10


def _ocultar(ruta: Path, *, oculto: bool = True, carpeta: bool = False) -> None:
    """Esconde la constancia en el explorador de Windows: es del bot, no del cliente.

    En otros sistemas el punto delante del nombre ya la esconde.

    Sin preguntar antes si está ni si es carpeta -- lo dice ``carpeta`` --:
    eran tres idas y vueltas más al destino en cada llamada, y cada
    constancia escrita hace dos (H8, 2026-12-09). Si no está, Windows no
    cambia nada y lo dice con un 0, que aquí no importa.
    """
    if os.name != "nt" or (carpeta and not oculto):
        return
    try:
        import ctypes

        atributos = (_OCULTO if oculto else _NORMAL) | (_CARPETA if carpeta else 0)
        ctypes.windll.kernel32.SetFileAttributesW(str(ruta), atributos)
    except Exception:  # noqa: BLE001 - esconderla es cortesía, no requisito
        logger.debug("no se pudo cambiar la visibilidad de %s", ruta, exc_info=True)


def archivos_de(carpeta: Path, rutas: list[Path], *, tamanos: Mapping[Path, int] | None = None) -> list[dict]:
    """Lo entregado, con su tamaño, relativo a ``carpeta``.

    ``tamanos``: los que la copia ya comprobó (``_copiar``); sin preguntar otra
    vez al destino por cada archivo.
    """
    archivos = []
    for ruta in rutas:
        tamano = (tamanos or {}).get(ruta)
        if tamano is None:
            try:
                tamano = ruta.stat().st_size
            except OSError:
                continue
        try:
            relativa = ruta.relative_to(carpeta)
        except ValueError:
            relativa = Path(ruta.name)
        archivos.append({"ruta": relativa.as_posix(), "bytes": tamano})
    return archivos


def vigencia(
    constancia: Constancia | None,
    origen: Path,
    carpeta: Path,
    *,
    huella: tuple[int, int] | None = None,
) -> Vigencia:
    """Si lo que dice la constancia sigue siendo verdad en el disco.

    Los archivos se comprueban con un solo listado de la carpeta cuando están
    en ella -- lo normal --, y uno por uno sólo los que van en subcarpetas.
    ``huella`` es la del origen si ya se sabe -- la trajo el listado de la
    carpeta --; si no, se mira.
    """
    return verificar(constancia, origen, carpeta, huella=huella).vigencia


@dataclass(frozen=True, slots=True)
class Verificacion:
    """Lo que dice la constancia de un PDF, y por qué: lo que lee el operador."""

    vigencia: Vigencia
    motivo: str
    #: Si algún archivo está con el nombre de paso de un orden de la carpeta del
    #: NIC que se cortó: está entregado, pero hay que terminar de ordenarla.
    a_medio_ordenar: bool = False
    #: La fecha del origen, si cambió y su SHA-256 dice que es el mismo PDF: se
    #: guarda en la constancia para no volver a leerlo entero en cada vuelta.
    fecha_nueva: int | None = None


#: Lo que Windows y Office dejan en una carpeta mientras alguien la mira: no lo
#: entregó el bot, y que aparezca o desaparezca no dice nada de la entrega.
_AJENOS = frozenset({"thumbs.db", "desktop.ini", ".ds_store"})


def es_ajeno(nombre: str) -> bool:
    """Si un archivo de la carpeta de destino es del sistema y no del bot.

    El bloqueo de un Excel abierto -- «~$planilla.xlsx» -- y las miniaturas de
    Windows. Si entraban en la constancia, al cerrar Excel la corrida
    siguiente daba la entrega por incompleta y volvía a pagar el OCR del PDF
    entero (2026-10-27).
    """
    return nombre.startswith("~$") or nombre.lower() in _AJENOS


#: El nombre de paso de un archivo mientras se ordena la carpeta de un NIC:
#: «.ordenando-<puesto>-<nombre>» (ver ``FolderRunner._ordenar_la_caja``).
PREFIJO_DE_PASO = ".ordenando-"


def ruta_de_entrega(carpeta: Path, ruta: object) -> Path | None:
    """Resuelve sólo rutas relativas y contenidas en la carpeta de entrega."""
    if not isinstance(ruta, str):
        return None
    normalizada = ruta.replace("\\", "/")
    partes = normalizada.split("/")
    relativa_windows = PureWindowsPath(normalizada)
    if (
        not normalizada
        or relativa_windows.is_absolute()
        or relativa_windows.drive
        or any(parte in ("", ".", "..") for parte in partes)
    ):
        return None
    return carpeta.joinpath(*partes)


def _cuando(fecha: str) -> str:
    """La fecha de la constancia -- guardada en UTC -- en la hora local, que es la que lee el operador.

    Sin esto el análisis decía «entregado completo el … 18:46» de algo
    entregado a la 13:46 en Colombia.
    """
    try:
        return datetime.fromisoformat(fecha).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(fecha)[:16].replace("T", " ")


def _peso(tamano: int) -> str:
    return f"{tamano / 1024 / 1024:.1f} MB" if tamano >= 1024 * 1024 else f"{max(1, tamano // 1024)} KB"


def _salidas_del_proceso(constancia: Constancia) -> int:
    """Los PDF que su proceso dijo haber escrito (``proceso["salidas"]``); 0 si no lo dice."""
    salidas = (constancia.proceso or {}).get("salidas")
    return salidas if type(salidas) is int and salidas > 0 else 0


def _sin_los_pdf_que_declaro(constancia: Constancia) -> bool:
    """Si una constancia completa no lista ningún PDF y su proceso declaró que escribió alguno.

    Una completa sin archivos sigue siendo válida cuando su proceso declara 0
    salidas -- el inventario de actas sin dividir no copia ningún PDF --, y
    también la de antes de que el proceso lo declarara.
    """
    if not _salidas_del_proceso(constancia):
        return False
    return not any(
        isinstance(archivo, dict) and str(archivo.get("ruta") or "").lower().endswith(".pdf")
        for archivo in constancia.archivos
    )


def verificar(
    constancia: Constancia | None,
    origen: Path,
    carpeta: Path,
    *,
    huella: tuple[int, int] | None = None,
) -> Verificacion:
    """Si lo que dice la constancia sigue siendo verdad en el disco, y por qué no si no lo es.

    Lo pidió el operador el 2026-10-22: que la verificación de lo ya procesado
    sea «más detallada, más informativa», y que cubra «todas las posibles
    excepciones». Cada respuesta dice qué la decidió: el archivo que falta, el
    que cambió de tamaño, el origen que cambió, la entrega que se cortó.

    Un origen con el mismo tamaño y otra fecha -- se copió o se movió, no se
    volvió a escanear -- no se rehace si su SHA-256 completo coincide con el
    que se entregó.
    """
    if constancia is None:
        return Verificacion(Vigencia.SIN_CONSTANCIA, "no tiene constancia de entrega: no se había entregado")
    if not isinstance(constancia.fecha, str):
        return Verificacion(Vigencia.INCOMPLETA, "la constancia tiene una fecha inválida")
    # Una entrega completa sin archivos es válida si su proceso no declaró
    # PDF: el inventario de actas sin dividir no copia ninguno. Rehacerla
    # volvería a pagar su lectura (``_sin_los_pdf_que_declaro``).
    if not isinstance(constancia.archivos, list):
        return Verificacion(Vigencia.INCOMPLETA, "la constancia tiene una lista de archivos inválida")
    if constancia.estado == EstadoDeEntrega.RETENIDA:
        return Verificacion(
            Vigencia.INCOMPLETA,
            f"el libro no se pudo dividir y quedó retenido ({_cuando(constancia.fecha)}): se vuelve a intentar",
        )
    if constancia.estado != EstadoDeEntrega.COMPLETA:
        return Verificacion(
            Vigencia.INCOMPLETA, f"la entrega anterior se cortó a mitad ({_cuando(constancia.fecha)})"
        )
    if _sin_los_pdf_que_declaro(constancia):
        # La búsqueda de las salidas falló y la constancia salió «completa» sin
        # un solo PDF (la fuga F1 de la garantía de la entrega): no es una entrega.
        return Verificacion(
            Vigencia.INCOMPLETA,
            f"la entrega anterior quedó sin sus PDF: su proceso declaró {_salidas_del_proceso(constancia)}",
        )
    try:
        tamano, modificado = huella if huella and huella != (0, 0) else huella_del_origen(origen)
    except (OSError, red_smb.CredencialesDeRed) as error:
        # Sin poder mirar el origen no se sabe si cambió: se procesa, y será su
        # lectura la que diga qué le pasa.
        return Verificacion(Vigencia.ORIGEN_CAMBIADO, f"no se pudo mirar el PDF de origen ({error})")
    if tamano != constancia.tamano:
        return Verificacion(
            Vigencia.ORIGEN_CAMBIADO,
            f"el PDF de origen cambió de tamaño: {_peso(constancia.tamano)} → {_peso(tamano)}",
        )
    fecha_nueva = None
    if not misma_fecha(modificado, constancia.modificado_ns):
        if not (constancia.firma and _firma_o_nada(origen) == constancia.firma):
            return Verificacion(Vigencia.ORIGEN_CAMBIADO, "el PDF de origen tiene otra fecha de modificación")
        fecha_nueva = modificado
    try:
        en_la_carpeta = {entrada.name: entrada for entrada in os.scandir(carpeta)}
    except OSError as error:
        return Verificacion(Vigencia.INCOMPLETA, f"no se pudo leer la carpeta de destino ({error})")
    # Los que un orden cortado de la carpeta del NIC dejó con su nombre de paso:
    # están entregados, con otro nombre por un momento.
    de_paso = {
        nombre.split("-", 2)[2]: entrada
        for nombre, entrada in en_la_carpeta.items()
        if nombre.startswith(PREFIJO_DE_PASO) and nombre.count("-") >= 2
    }
    a_medio_ordenar = False
    for archivo in constancia.archivos:
        if (
            not isinstance(archivo, dict)
            or not isinstance(archivo.get("ruta"), str)
            or type(archivo.get("bytes")) is not int
            or archivo["bytes"] < 0
        ):
            return Verificacion(Vigencia.INCOMPLETA, "la constancia tiene un registro de archivo inválido")
        ruta = archivo["ruta"].replace("\\", "/")
        destino = ruta_de_entrega(carpeta, ruta)
        if destino is None:
            return Verificacion(Vigencia.INCOMPLETA, "la constancia tiene una ruta de archivo inválida")
        if es_ajeno(destino.name):
            # Una constancia de antes que anotó el bloqueo de un Excel abierto.
            continue
        try:
            if "/" in ruta:
                if not destino.is_file():
                    return Verificacion(Vigencia.INCOMPLETA, f"falta «{ruta}» en el destino")
                tamano = destino.stat().st_size
            else:
                nombre = destino.name
                entrada = en_la_carpeta.get(nombre)
                if entrada is None and nombre in de_paso:
                    entrada, a_medio_ordenar = de_paso[nombre], True
                if entrada is None:
                    return Verificacion(Vigencia.INCOMPLETA, f"falta «{ruta}» en el destino")
                tamano = entrada.stat().st_size
        except FileNotFoundError:
            return Verificacion(Vigencia.INCOMPLETA, f"falta «{ruta}» en el destino")
        except OSError as error:
            return Verificacion(Vigencia.INCOMPLETA, f"no se pudo verificar «{ruta}» en el destino ({error})")
        if tamano != archivo["bytes"]:
            return Verificacion(
                Vigencia.INCOMPLETA,
                f"«{ruta}» cambió en el destino: {_peso(archivo['bytes'])} → {_peso(tamano)}",
            )
    pdfs = sum(1 for archivo in constancia.archivos if str(archivo.get("ruta") or "").lower().endswith(".pdf"))
    motivo = f"entregado completo el {_cuando(constancia.fecha)} ({pdfs} PDF)"
    if a_medio_ordenar:
        motivo += "; su carpeta quedó a medio ordenar y se termina de ordenar"
    return Verificacion(Vigencia.VIGENTE, motivo, a_medio_ordenar=a_medio_ordenar, fecha_nueva=fecha_nueva)


def firma_del_origen(path: Path) -> str:
    """SHA-256 del PDF: permite reconocer una copia idéntica aunque cambie su fecha."""
    import hashlib

    resumen = hashlib.sha256()
    if red_smb.por_smb(path):
        return red_smb.firma(str(path))
    with path.open("rb") as archivo:
        while bloque := archivo.read(1024 * 1024):
            resumen.update(bloque)
    return resumen.hexdigest()


def _firma_o_nada(path: Path) -> str | None:
    try:
        return firma_del_origen(path)
    except (OSError, red_smb.CredencialesDeRed):
        return None
