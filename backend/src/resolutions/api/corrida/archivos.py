"""La E/S de archivos de la corrida de carpeta: copiar, mover y listar en el destino.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas). ``folders`` reexporta cada nombre. Las pruebas parchean aquí los que
fingen la red -- ``_copiar``, ``_mover``, ``_listado``… --, y ``folders`` los
llama como ``archivos.X``: un solo parche alcanza a todos.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from ...adapters import red_smb
from ...adapters.copia_vigilada import EscrituraVigilada, Vigilancia, vigilado
from .. import constancia as constancias
from ..errores import archivo_en_uso, explicar_fallo

logger = logging.getLogger(__name__)


def unique_path(directory: Path, name: str) -> Path:
    """A free path in ``directory``, never overwriting what is already there.

    Two source documents can legitimately produce the same resolution number,
    and silently overwriting one with the other loses a file nobody asked to
    lose.
    """
    candidate = directory / name
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    for index in range(2, 1000):
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
    return directory / f"{stem} ({uuid4().hex[:8]}){suffix}"


#: Cuánto se espera, intento tras intento, a que otro programa suelte un PDF.
ESPERAS_SI_ESTA_EN_USO = (1.0, 2.0, 4.0, 8.0)


_en_uso = archivo_en_uso


def _en_uso_al_escribir(error: BaseException) -> bool:
    """Si vale la pena esperar antes de dar por fallida una escritura o un renombrado.

    Reemplazar un archivo que Excel o un visor tiene abierto no siempre da el
    «en uso» de Windows (32): ``os.replace`` contesta «acceso denegado» (5).
    Al escribir se espera también por eso; si de verdad falta el permiso, se
    pierden unos segundos y el error sale igual. Al *leer* no, que ahí un
    permiso que falta no se arregla esperando.

    Y lo que contesta el cliente SMB de Linux cuando el servidor retiene el
    archivo un momento: EAGAIN («Resource temporarily unavailable») o EBUSY.
    Cortaba el orden de la carpeta del NIC a la mitad (2026-11-25).
    """
    from ...adapters.coordinacion_en_disco import es_pasajero

    return _en_uso(error) or es_pasajero(error)


def _esperar_a_que_se_libere(ruta: Path) -> None:
    """Abre el PDF para leerlo, y si otro programa lo tiene tomado espera y reintenta.

    Si sigue tomado, el error lo dice con palabras -- quién puede tenerlo -- y
    el PDF vuelve en la vuelta de reintento del final de la carpeta.
    """
    if red_smb.por_smb(ruta):
        return
    for espera in (*ESPERAS_SI_ESTA_EN_USO, None):
        try:
            with ruta.open("rb") as archivo:
                archivo.read(1)
            return
        except OSError as error:
            if not _en_uso(error):
                return  # otro fallo: lo dirá quien lo procese
            if espera is None:
                # Con el error de Windows debajo: ``explicar_fallo`` lo reconoce
                # y lo cuenta como un archivo abierto en otro programa.
                raise PermissionError(errno.EACCES, "el archivo está abierto en otro programa", str(ruta)) from error
        time.sleep(espera)


#: Cuánto tiene que llevar quieto un PDF recién llegado para darlo por copiado.
#: Uno escaneado hace horas no espera nada: sólo se mira el que se modificó
#: hace menos que esto.
SEGUNDOS_DE_CALMA = 2.0
#: Y hasta cuándo se le espera, para que una copia colgada no pare la carpeta.
TOPE_DE_LA_COPIA = 600.0


def _esperar_a_que_termine_de_copiarse(ruta: Path, calma: float | None = None) -> tuple[int, int] | None:
    """La huella del PDF cuando deja de cambiar, o ``None`` si es de la red.

    Explorer, robocopy o el escáner escriben el PDF poco a poco con su nombre
    definitivo; procesarlo en medio daba un documento al que le faltaban
    páginas -- MuPDF repara el truncado sin quejarse -- (2026-10-27). Se mira
    sólo el que cambió hace menos de ``calma`` segundos, y se espera a que dos
    miradas seguidas coincidan.
    """
    if red_smb.por_smb(ruta):
        return None
    calma = SEGUNDOS_DE_CALMA if calma is None else calma
    try:
        previa = constancias.huella_del_origen(ruta)
    except OSError:
        return None  # que lo diga quien lo abra
    limite = time.monotonic() + TOPE_DE_LA_COPIA
    while calma > 0 and time.time_ns() - previa[1] < calma * 1e9 and time.monotonic() < limite:
        time.sleep(calma)
        try:
            actual = constancias.huella_del_origen(ruta)
        except OSError:
            return previa
        if actual == previa:
            break
        previa = actual
    return previa


def _reintentar_si_esta_en_uso(escribir: Callable[[], object]) -> None:
    """Escribe, y si otro programa tiene el archivo tomado espera y reintenta.

    Las mismas esperas que un PDF abierto. Lo que no sea un archivo en uso
    sube a la primera.
    """
    for espera in (*ESPERAS_SI_ESTA_EN_USO, None):
        try:
            escribir()
            return
        except OSError as error:
            if espera is None or not _en_uso_al_escribir(error):
                raise
        time.sleep(espera)


def _mover(desde: Path, hasta: Path) -> None:
    """``os.replace`` que espera a que otro programa suelte el archivo antes de fallar.

    Ordenar la carpeta de un NIC o apartar una entrega renombra PDF que el
    operador puede tener abiertos en un visor; sin esperar, el orden se cortaba
    a medias («The process cannot access the file because it is being used by
    another process», 2026-10-22).
    """
    for espera in (*ESPERAS_SI_ESTA_EN_USO, None):
        try:
            os.replace(desde, hasta)
            return
        except OSError as error:
            if espera is None or not _en_uso_al_escribir(error):
                raise
        time.sleep(espera)


#: Lo más largo que Windows deja abrir sin las rutas largas activadas
#: (``LongPathsEnabled``, apagado en los equipos del archivo): MAX_PATH son 260
#: con el cero del final, y una carpeta 12 menos, para que quepa dentro un
#: nombre corto 8.3.
LARGO_DE_RUTA_EN_WINDOWS = 259
LARGO_DE_CARPETA_EN_WINDOWS = 247


def _parcial_de(hasta: Path) -> Path:
    """El «.part» de una copia: «<nombre>.<marca>.part», o «.<marca>.part» si con su nombre no cabe en Windows.

    El destino espejo de una carpeta con subcarpetas anidadas y un libro
    dividido por carpeta -- «… - PROCESADO\\RESOLUCIONES\\RESOLUCIONES
    DECANATURA 1995-2002\\RESOLUCIONES DECANATURA 1995-2002 TOMO 2\\1992-2002-
    tomo 2\\01_RESOLUCION….pdf» (Odontología, 2026-11-27) -- deja PDF cuya ruta
    cabe justa en el límite, y los 14 caracteres del «.part» la sacaban de él:
    la copia fallaba sin que el PDF final pasara del límite. Con la marca
    única igual, para que dos equipos no compartan el «.part».
    """
    marca = uuid4().hex[:8]
    parcial = hasta.with_name(f"{hasta.name}.{marca}.part")
    if os.name == "nt" and len(str(parcial)) > LARGO_DE_RUTA_EN_WINDOWS:
        return hasta.with_name(f".{marca}.part")
    return parcial


def _por_lo_largo(error: BaseException, ruta: Path) -> str | None:
    """Si una entrega falló porque su ruta no cabe en Windows, dicho para el operador; si no, ``None``.

    Sin las rutas largas activadas, Windows contesta a una ruta de más de 259
    caracteres «no se encuentra la ruta», y ``explicar_fallo`` decía «se movió,
    se renombró o se borró»: el operador habría buscado un archivo que nadie
    tocó. Con el destino espejo y una carpeta por libro, el árbol real de
    Odontología deja de 28 a 102 caracteres para el nombre de cada PDF en
    ``C:\\Users\\…\\Desktop\\PROCESADOS`` (medido el 2026-11-27). Sólo si lo
    que falló es la ruta larga: un origen que de verdad desapareció sigue con
    su explicación de siempre.
    """
    if os.name != "nt" or not isinstance(error, OSError) or isinstance(error, PermissionError):
        return None
    fallidas = [str(nombre) for nombre in (error.filename, getattr(error, "filename2", None)) if nombre]
    largo = max([len(str(ruta)), *map(len, fallidas)])
    # «El nombre del archivo o la extensión es demasiado largo» (WinError 206):
    # una carpeta de 248 a 259 caracteres, que como archivo cabría (medido).
    if not (getattr(error, "winerror", None) == 206 or error.errno == errno.ENAMETOOLONG):
        if not isinstance(error, FileNotFoundError):
            return None
        if fallidas and all(len(nombre) <= LARGO_DE_RUTA_EN_WINDOWS for nombre in fallidas):
            # Lo que falló cabe: no es el largo (un origen que se borró, por ejemplo).
            return None
        if largo <= LARGO_DE_RUTA_EN_WINDOWS and len(str(ruta.parent)) <= LARGO_DE_CARPETA_EN_WINDOWS:
            return None
    return (
        f"la ruta en el destino tiene {largo} caracteres y Windows no deja pasar de "
        f"{LARGO_DE_RUTA_EN_WINDOWS} sin las rutas largas activadas. Elija un destino más cerca de la "
        "raíz del disco, o active las rutas largas de Windows, y vuelva a lanzar la carpeta: sólo se "
        "procesa lo que falte."
    )


def _explicar_la_entrega(error: BaseException, ruta: Path) -> str:
    """``explicar_fallo``, salvo que lo que falló sea el largo de la ruta en Windows (``_por_lo_largo``)."""
    return _por_lo_largo(error, ruta) or explicar_fallo(error)


#: De a cuánto se copia al destino.
BLOQUE_DE_COPIA = 1024 * 1024


def _copiar_vigilado(desde: Path, hasta: Path, que: str) -> None:
    """``desde`` en ``hasta`` -- un «.part» de nombre único --, bloque a bloque y vigilada (``adapters/copia_vigilada.py``).

    Si la abandonan por no avanzar, su hilo borra el «.part» en cuanto la red le
    devuelve el control: desde aquí no se puede, Windows no borra un archivo
    abierto. Es de esta copia y de nadie más (``_parcial_de``).
    """

    def volcar(vigilancia: Vigilancia) -> None:
        try:
            with open(desde, "rb") as origen, open(hasta, "wb") as copia:
                shutil.copyfileobj(origen, EscrituraVigilada(copia, vigilancia), BLOQUE_DE_COPIA)
            # Abandonada mientras tanto: lo copiado ya no es de nadie.
            vigilancia.latir()
        except BaseException:
            with contextlib.suppress(OSError):
                hasta.unlink(missing_ok=True)
            raise

    vigilado(volcar, que=que)


def _copiar(desde: Path, hasta: Path, medir: Callable[[int, float, float], None] | None = None) -> None:
    """Copia entera o nada: primero a «.part» y luego, comprobada, a su nombre.

    Una copia que se cortaba -- la red, el disco lleno -- dejaba un PDF a medias
    con su nombre definitivo, y la corrida siguiente lo daba por entregado.

    ``medir`` recibe los bytes y de cuándo a cuándo se copiaron: la velocidad
    de escritura en el destino (2026-11-05).
    """
    # Con nombre único: dos equipos que entregan a la misma carpeta no
    # comparten el «.part» (2026-11-25, varios PC en un destino).
    parcial = _parcial_de(hasta)
    for espera in (*ESPERAS_SI_ESTA_EN_USO, None):
        try:
            inicio = time.monotonic()
            # Sin copiar fechas ni permisos (``copy2``): nadie las mira --la
            # constancia comprueba tamaños-- y en un destino de red eran uno o
            # dos cambios de atributos de casi un segundo por archivo (2026-11-25).
            # Vigilada (2026-11-28): un destino de red que se queda callado
            # dejaba la entrega esperando para siempre con el cerrojo tomado.
            _copiar_vigilado(desde, parcial, f"La copia de «{hasta.name}» al destino")
            fin = time.monotonic()
            tamano = parcial.stat().st_size
            if tamano != desde.stat().st_size:
                raise OSError(errno.EIO, "la copia quedó incompleta", str(hasta))
            os.replace(parcial, hasta)
            if medir is not None:
                try:
                    medir(tamano, inicio, fin)
                except Exception:  # noqa: BLE001 - medir nunca tumba una entrega
                    logger.debug("no se pudo anotar la velocidad de %s", hasta, exc_info=True)
            return
        except BaseException as error:
            try:
                parcial.unlink(missing_ok=True)
            except OSError:
                pass
            # El destino abierto en otro programa -- el PDF en un visor --: se
            # espera y se reintenta antes de dar la copia por fallida.
            if espera is None or not isinstance(error, OSError) or not _en_uso_al_escribir(error):
                raise
        time.sleep(espera)


def _copiar_directo(
    desde: Path,
    carpeta: Path,
    nombre: str,
    medir: Callable[[int, float, float], None] | None = None,
    *,
    encima_de: Path | None = None,
) -> tuple[Path, int]:
    """Copia ``desde`` a ``carpeta`` con su nombre final, sin pisar nunca nada; devuelve dónde y cuánto.

    Para la entrega plana, que ya dejó en la constancia «entregando» la lista
    de lo que va a copiar: una copia cortada se aparta entera al rehacer el
    PDF, así que no hace falta pasar por un «.part» y renombrarlo después -- un
    renombre de casi un segundo por archivo en un destino de red lento
    (2026-11-25) --. Se crea en exclusiva: si el nombre ya está tomado, el
    siguiente libre (``unique_path``), igual que antes.

    ``encima_de``: el archivo que dejó a medias un intento anterior de esta
    misma copia (la red se cortó y no se pudo borrar): se reescribe ése.

    Si falla, el error lleva en ``filename`` el archivo que se intentó: quien
    reintenta sabe cuál es suyo.
    """
    esperado = desde.stat().st_size
    hasta = encima_de or carpeta / nombre
    for intento in range(3):
        try:
            # Se cierra abajo, también si la copia falla.
            destino = open(hasta, "wb" if encima_de is not None else "xb")  # noqa: SIM115
        except FileExistsError:
            if intento == 2:
                raise
            hasta = unique_path(carpeta, nombre)
            continue
        except OSError as error:
            error.filename = str(hasta)
            raise
        inicio = time.monotonic()

        # Vigilada (2026-11-28): sin mover un byte en dos minutos, un fallo de
        # la red que ``_copiar_con_reintentos`` ya sabe esperar. El archivo lo
        # cierra el hilo de la copia: cerrarlo desde aquí esperaría a la
        # escritura colgada.
        def volcar(vigilancia: Vigilancia, destino=destino) -> int:
            with destino, desde.open("rb") as origen:
                shutil.copyfileobj(origen, EscrituraVigilada(destino, vigilancia), BLOQUE_DE_COPIA)
                return destino.tell()

        try:
            copiados = vigilado(volcar, que=f"La copia de «{hasta.name}» al destino")
            if copiados != esperado:
                raise OSError(errno.EIO, "la copia quedó incompleta", str(hasta))
        except BaseException as error:
            with contextlib.suppress(OSError):
                hasta.unlink(missing_ok=True)
            if isinstance(error, OSError):
                # Cuál se intentó: si no se pudo borrar, el reintento es suyo.
                error.filename = str(hasta)
            raise
        if medir is not None:
            try:
                medir(copiados, inicio, time.monotonic())
            except Exception:  # noqa: BLE001 - medir nunca tumba una entrega
                logger.debug("no se pudo anotar la velocidad de %s", hasta, exc_info=True)
        return hasta, copiados
    raise FileExistsError(errno.EEXIST, "no quedó un nombre libre", str(carpeta / nombre))


def _tamano_o_nada(ruta: Path) -> int | None:
    """El tamaño de ``ruta`` en bytes, o ``None`` si no se deja mirar."""
    try:
        return ruta.stat().st_size
    except OSError:
        return None


def _relativa_a(ruta: Path, base: Path) -> str:
    """La ruta de un archivo entregado como la guarda su constancia: relativa a su carpeta, con «/»."""
    try:
        return ruta.relative_to(base).as_posix()
    except ValueError:
        return ruta.name


def _listado(carpeta: Path, *, estricto: bool = False) -> dict[str, os.DirEntry]:
    """Lo que hay en una carpeta del destino, de una sola petición: nombre → entrada.

    ``DirEntry.is_file`` y ``is_dir`` salen del propio listado, sin preguntar
    al servidor por cada archivo. Vacío si la carpeta no está o no se deja
    leer; ``estricto``: si no se deja leer, el error sube -- quien va a escribir
    en ella no puede creer que está vacía --.
    """
    try:
        with os.scandir(carpeta) as entradas:
            return {entrada.name: entrada for entrada in entradas}
    except FileNotFoundError:
        return {}
    except OSError:
        if estricto:
            raise
        return {}
