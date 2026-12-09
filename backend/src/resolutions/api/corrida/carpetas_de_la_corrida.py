"""Las carpetas de la corrida: validar el origen y el destino, el destino «- PROCESADO» y el Excel del cliente con su oficina.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas). ``folders`` reexporta cada nombre.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from pathlib import Path

from ...adapters import red_smb
from ..errores import explicar_fallo
from ..rutas_del_equipo import al_operador, al_servicio, por_que_no_se_ve
from .modelo import FolderError

logger = logging.getLogger(__name__)


#: Lo que lleva detrás del nombre de la carpeta elegida la carpeta de la corrida
#: en el destino: «14. ENFERMERIA 3277-3283 P - PROCESADO».
SUFIJO_DE_LA_CORRIDA = " - PROCESADO"


def destino_de_la_corrida(source: str, destination: str) -> str:
    """La carpeta de la corrida dentro del destino elegido en la pantalla.

    Lo pidió el operador el 2026-10-30, para todo el software: en la raíz del
    destino, una carpeta con el nombre de la elegida y «- PROCESADO», y dentro
    sus cajas, sus UPD y todos sus Excel. Si ya eligió esa carpeta, se respeta;
    y también si eligió una entrega anterior de esa misma carpeta
    (``es_entrega_anterior``), aunque se llame de otra manera.
    """
    import ntpath

    # Como en `validate_folders`: una ruta pegada con comillas o espacios.
    source, destination = clean_path(source), clean_path(destination)
    nombre = ntpath.basename(source.rstrip("\\/")) or "RAIZ"
    destino = destination.rstrip("\\/")
    if not source.strip() or not destino or ntpath.basename(destino) == f"{nombre}{SUFIJO_DE_LA_CORRIDA}":
        return destination
    if es_entrega_anterior(source, destination):
        return destination
    separador = "/" if "/" in destino and "\\" not in destino else "\\"
    return f"{destino}{separador}{nombre}{SUFIJO_DE_LA_CORRIDA}"


def _nombre_plano(texto: str) -> str:
    """«Magangüe_procesado» -> «MAGANGUE PROCESADO»: sin tildes, en mayúsculas, con espacios."""
    import unicodedata

    sin_tildes = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", sin_tildes.upper()).split())


def es_entrega_anterior(source: str, destination: str) -> bool:
    """Si el destino elegido ya es una entrega del bot de esa misma carpeta: se sigue en ella.

    Lo pidió el operador el 2026-11-04. MAGANGUE se entregó el 2026-10-28 en
    «MAGANGUE PROCESADO», antes de la regla de «- PROCESADO»; al relanzarla
    para las cajas que faltaban, el bot abría «MAGANGUE PROCESADO\\MAGANGUE -
    PROCESADO», vacía: no veía las constancias de las 29 971 cajas entregadas
    y las habría vuelto a procesar -- y a pagar --. Con el destino tal cual,
    cada PDF encuentra su constancia y se salta lo ya entregado.

    Es una entrega si en su raíz están los Excel generales que deja el bot, y es
    de esa carpeta si su nombre empieza por el de la carpeta elegida
    («MAGANGUE PROCESADO» para «MAGANGUE»): una entrega de otra carpeta no se
    mezcla con ésta. Una carpeta de red que el servicio lee por su cliente SMB
    no se mira: ahí no se puede entregar.
    """
    import ntpath

    from ...adapters.analisis_de_la_entrega import NOMBRE_DEL_ANALISIS
    from ...adapters.excel_inventory import NOMBRE_DEL_INVENTARIO_DE_PROCESOS
    from ...adapters.indice_electronico import NOMBRE_DEL_INDICE

    source, destination = clean_path(source), clean_path(destination)
    nombre = _nombre_plano(ntpath.basename(source.rstrip("\\/")))
    elegido = _nombre_plano(ntpath.basename(destination.rstrip("\\/")))
    if not nombre or not (elegido == nombre or elegido.startswith(f"{nombre} ")):
        return False
    ruta = al_servicio(destination)
    if red_smb.por_smb(ruta):
        return False
    carpeta = Path(ruta).expanduser()
    try:
        return any(
            (carpeta / general).is_file()
            for general in (NOMBRE_DEL_ANALISIS, NOMBRE_DEL_INVENTARIO_DE_PROCESOS, NOMBRE_DEL_INDICE)
        )
    except OSError:
        return False


#: Every quote character a pasted path realistically arrives wrapped in. The
#: curly ones come from paths that passed through Word, Outlook or a chat app,
#: which substitute them silently.
_QUOTES = "\"'“”‘’«»"


def clean_path(raw: str) -> str:
    """Take a path the way a person actually supplies one.

    Windows Explorer's "Copy as path" -- the normal way anybody gets a path onto
    the clipboard -- wraps it in double quotes. Pasted straight in, those quotes
    become part of the folder name and the folder "does not exist", which is a
    baffling thing to be told about a folder you are looking at.

    So the quotes come off, and so does surrounding whitespace, and so do the
    curly quotes a path picks up passing through a chat window. This is not
    leniency for its own sake: it is refusing to make somebody debug a clipboard.
    """
    value = (raw or "").strip()
    while len(value) >= 2 and value[0] in _QUOTES and value[-1] in _QUOTES:
        value = value[1:-1].strip()
    return value


def validate_folders(
    source: str, destination: str, *, internas: Iterable[Path] = ()
) -> tuple[Path, Path]:
    """Resolve and check both folders before a single file is touched.

    The containment check is the important one. If the destination sits inside
    the source, every delivered resolution is a new PDF in the folder being
    watched, and the run feeds on its own output forever.

    ``internas`` son las carpetas del propio servicio -- sus datos, subidas y
    salidas --: ni el origen ni el destino pueden caer dentro, y el origen
    tampoco puede contenerlas. El servicio está en la red sin contraseña, y
    con «Borrarlo» sobre una carpeta que las contiene se borraban las subidas
    de los demás (2026-10-27).
    """
    source = clean_path(source)
    destination = clean_path(destination)
    if not source or not destination:
        raise FolderError("Indique la carpeta de origen y la de destino")
    # En Docker, «C:\…» del operador está montada en otra ruta del contenedor,
    # y «Y:\…» o «Z:\…» pueden ser unidades que se leen por la red (ver
    # `rutas_del_equipo.py`). Fuera de Docker no cambia nada. Se traduce antes
    # de nada: lo de abajo pregunta si cada carpeta es de red.
    escrito = destination
    # Una unidad que el contenedor no tiene: el origen «no existía» y el
    # destino se creaba dentro del contenedor, donde nadie lo ve.
    for ruta in (source, destination):
        if motivo := por_que_no_se_ve(ruta):
            raise FolderError(motivo)
    source = al_servicio(source)
    destination = al_servicio(destination)
    # Una carpeta de red se comprueba antes de nada: si el servidor pide usuario
    # y clave, `CredencialesDeRed` sube y la pantalla los pide.
    if red_smb.es_de_red(source):
        red_smb.asegurar(source)
    if red_smb.por_smb(destination):
        # Una carpeta de red como destino (el operador, 2026-11-25: «la idea es
        # colocar como ruta destino rutas en red»): se escribe por donde está
        # montada en el contenedor. El cliente SMB propio sólo lee.
        from ...adapters.acceso import montaje_de_la_red

        montada = montaje_de_la_red(destination)
        if montada is None:
            partes = red_smb.partes(destination)
            raiz = partes.raiz if partes else escrito
            raise FolderError(
                f"Para entregar en la carpeta de red {escrito}, el bot tiene que tenerla montada "
                "en este equipo (una sola vez). En CMD, dentro de la carpeta BOT_PDF: "
                f"«net use W: {raiz} /persistent:yes» y después «powershell -NoProfile "
                "-ExecutionPolicy Bypass -File scripts\\montar-unidad-de-red.ps1 W». Luego vuelva "
                "a pegar la ruta de red. Revise también que la ruta esté bien escrita (por ejemplo "
                "«Users» y no «User»)."
            )
        destination = montada

    target = Path(destination).expanduser()
    if red_smb.por_smb(source):
        origin = Path(source)
        try:
            existe = red_smb.es_carpeta(source)
        except red_smb.RedNoDisponible as error:
            raise FolderError(str(error)) from None
        except OSError as error:
            raise FolderError(f"No se pudo leer la carpeta de red: {error}") from None
        if not existe:
            raise FolderError(f"La carpeta de origen no existe: {al_operador(source)}")
    else:
        origin = Path(source).expanduser()
        try:
            origin = origin.resolve(strict=True)
        except (OSError, FileNotFoundError):
            raise FolderError(f"La carpeta de origen no existe: {source}") from None
        if not origin.is_dir():
            raise FolderError(f"El origen no es una carpeta: {origin}")

    propias = [Path(carpeta).resolve() for carpeta in internas]

    def es_propia(ruta: Path, *, o_las_contiene: bool = False) -> bool:
        # Dentro de una propia, o -- para el origen -- conteniéndola.
        return any(
            ruta == propia or propia in ruta.parents or (o_las_contiene and ruta in propia.parents)
            for propia in propias
        )

    if not red_smb.por_smb(origin) and es_propia(origin, o_las_contiene=True):
        raise FolderError("El origen no puede ser ni contener las carpetas de trabajo del servicio")
    if any(propia == target.resolve() or propia in target.resolve().parents for propia in propias):
        raise FolderError("El destino no puede estar dentro de las carpetas de trabajo del servicio")

    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise FolderError(f"No se pudo crear la carpeta de destino: {explicar_fallo(error)}") from None
    target = target.resolve()

    if target == origin:
        raise FolderError("El destino no puede ser la misma carpeta que el origen")
    if origin in target.parents:
        raise FolderError(
            "El destino no puede estar dentro del origen: los PDF generados se "
            "volverían a procesar"
        )
    if not red_smb.por_smb(origin) and target in origin.parents:
        # Al revés tampoco: con el origen dentro del destino, la carpeta de un
        # PDF entregado podía caer sobre el propio origen, y el bot sólo
        # escribe y aparta dentro del destino lo que él produjo.
        raise FolderError(
            "El origen no puede estar dentro del destino: elija una carpeta de destino "
            "aparte (por ejemplo, junto al origen y no por encima de él)"
        )
    return origin, target


#: Cuántos Excel sueltos de una carpeta de red se bajan buscando la oficina.
EXCELS_DE_LA_RED = 5


def _leer_del_cliente(carpeta: str, leer: Callable[[Path], object]) -> object:
    """Lo que ``leer`` saca del primer Excel del cliente suelto en la carpeta que lo diga; ``None`` si ninguno.

    Por la red se bajan como mucho ``EXCELS_DE_LA_RED``. Nunca falla: uno que
    no se abre o no baja se salta.
    """
    import tempfile

    from ...adapters.inventario_del_cliente import es_del_bot

    try:
        if red_smb.por_smb(carpeta):
            remotos = [r for r in red_smb.archivos(carpeta, ".xlsx") if not es_del_bot(Path(r).name)]
            with tempfile.TemporaryDirectory(prefix="cliente-") as temporal:
                for indice, remoto in enumerate(remotos[:EXCELS_DE_LA_RED]):
                    try:
                        copia = red_smb.traer(remoto, Path(temporal) / f"{indice}.xlsx")
                    except Exception:  # noqa: BLE001 - uno que no baja no tapa a los demás
                        logger.debug("no se pudo bajar %s", remoto, exc_info=True)
                        continue
                    if hallado := leer(copia):
                        return hallado
            return None
        excels = sorted(
            (r for r in Path(carpeta).glob("*.xlsx") if r.is_file() and not es_del_bot(r.name)),
            key=lambda r: r.name.lower(),
        )
        for excel in excels:
            if hallado := leer(excel):
                return hallado
    except Exception:  # noqa: BLE001 - sin el Excel del cliente se sigue sin él
        logger.debug("no se pudo mirar el Excel del cliente en %s", carpeta, exc_info=True)
    return None


def _padre_de(ruta: str) -> str:
    """La carpeta de arriba de una ruta del servicio o de red; vacío si no tiene."""
    limpia = ruta.rstrip("/\\")
    separador = "/" if "/" in limpia else "\\"
    return limpia.rsplit(separador, 1)[0] if separador in limpia else ""


def por_upd_de_la_carpeta_de_origen(ruta: str) -> tuple[dict[str, int], dict[str, str]]:
    """Los folios y la caja que el inventario del cliente anota de cada UPD: el de la carpeta o el de la de arriba.

    De una vez: por la red, cada Excel que se mira se baja una sola vez.
    """
    from ...adapters.inventario_del_cliente import cajas_por_upd, folios_por_upd

    def leer(excel: Path) -> tuple[dict[str, int], dict[str, str]] | None:
        folios, cajas = folios_por_upd(excel), cajas_por_upd(excel)
        return (folios, cajas) if folios or cajas else None

    padre = _padre_de(ruta)
    hallados = _leer_del_cliente(ruta, leer) or (_leer_del_cliente(padre, leer) if padre and padre != ruta else None)
    return hallados if isinstance(hallados, tuple) else ({}, {})


def oficina_de_la_carpeta_de_origen(ruta: str) -> str | None:
    """La oficina productora de una carpeta: su inventario del cliente o, si no, su nombre.

    La cabecera de su FUID (ver ``domain/oficina_productora.py``). Nunca
    falla: una carpeta que no se deja mirar se queda con la de la plantilla.
    """
    import tempfile

    from ...adapters.inventario_del_cliente import (
        es_del_bot,
        oficina_de_la_carpeta,
        oficina_del_excel,
    )
    from ...domain.oficina_productora import oficina_de_la_ruta

    def del_excel(carpeta: str) -> str | None:
        try:
            if red_smb.por_smb(carpeta):
                remotos = [r for r in red_smb.archivos(carpeta, ".xlsx") if not es_del_bot(Path(r).name)]
                with tempfile.TemporaryDirectory(prefix="oficina-") as temporal:
                    for indice, remoto in enumerate(remotos[:EXCELS_DE_LA_RED]):
                        try:
                            copia = red_smb.traer(remoto, Path(temporal) / f"{indice}.xlsx")
                        except Exception:  # noqa: BLE001 - uno que no baja no tapa a los demás
                            logger.debug("no se pudo bajar %s", remoto, exc_info=True)
                            continue
                        if hallada := oficina_del_excel(copia):
                            return hallada
                return None
            return oficina_de_la_carpeta(Path(carpeta))
        except Exception:  # noqa: BLE001 - sin el Excel del cliente queda el nombre de la carpeta
            logger.debug("no se pudo mirar la oficina de %s", carpeta, exc_info=True)
            return None

    # La carpeta elegida y, si no lo trae, la de arriba: una caja lanzada
    # suelta -- «18-RESOLUCIONES INTERNAS Y ACTAS 3303\00C003303» -- tiene el
    # Excel del cliente un nivel más arriba (2026-10-30).
    separador = "/" if "/" in ruta else "\\"
    padre = ruta.rstrip("/\\").rsplit(separador, 1)[0] if separador in ruta.rstrip("/\\") else ""
    oficina = del_excel(ruta) or (del_excel(padre) if padre and padre != ruta else None)
    return oficina or oficina_de_la_ruta(al_operador(ruta)) or oficina_de_la_ruta(ruta)
