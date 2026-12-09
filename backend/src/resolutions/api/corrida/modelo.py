"""El modelo de la corrida de carpeta: su estado (``FolderRun``), las entregas, las excepciones y las constantes.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas). ``folders`` reexporta cada nombre. Los que las pruebas parchean
-- ``FUID_DE_CARPETA_CADA``, ``INVENTARIO_GENERAL_CADA_COMPARTIDA``,
``ESPERA_TRAS_TROPIEZO`` -- se leen como ``modelo.X`` y se parchean aquí.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING

from ...application.motor_de_garantia import LibroEnMemoria, MotorDeGarantia, Veredicto
from ...application.revisor_de_cortes import AgenteDeLaCorrida
from ...domain.garantia import Etapa, Severidad
from ...domain.ritmo import Ritmo
from .. import constancia as constancias
from ..jobs import Job
from ..retomar import ControlDeUnLibro, HuellasDelOrigen
from ..rutas_del_equipo import al_operador

if TYPE_CHECKING:
    from .listados import DestinoListado


#: Deliveries kept for the live view. It is a window on a running job, not a
#: record -- the inventory is the record -- so it never grows without bound.
DELIVERY_WINDOW = 60


#: How often a watching run looks for new files. Long enough that an idle folder
#: costs one directory listing a few times a minute.
WATCH_INTERVAL = 5.0


#: Cada cuánto, como mucho, se reescribe el Excel general mientras la carpeta
#: corre. Con 2.600 filas cuesta doce segundos, y reescribirlo tras cada PDF
#: sumaba seis minutos a una corrida de 41. El de la subcarpeta del PDF que
#: acaba de terminar, como mucho cada ``FUID_DE_CARPETA_CADA``; y al terminar,
#: detener o vaciarse una carpeta vigilada se escriben todos.
INVENTARIO_GENERAL_CADA = 45.0


#: El FUID de una subcarpeta se reescribía entero tras cada PDF cerrado: con
#: k PDF en la carpeta, k reescrituras que crecen, cuadrático (H4,
#: 2026-12-09). A mitad de corrida se escribe como mucho cada tantos
#: segundos, con todo lo que se cerró entre tanto; el cierre, detener y la
#: carpeta vigilada que se vacía siguen escribiéndolos todos.
FUID_DE_CARPETA_CADA = 20.0


#: Y con varios equipos sobre el mismo destino: los escribe uno solo -- el
#: principal desde el 2026-11-27; antes, el del rol «generales» --, y menos a
#: menudo. Los siete reescribían los mismos Excel cada 45 s, cada reescritura
#: miraba unos 6 000 índices de NIC y tardaba más de 10 min, y los otros seis
#: preguntaban por el turno una vez por segundo: cerca de un millón de idas y
#: vueltas al día contra el destino (2026-11-25). Los definitivos, con todo,
#: los escribe el principal al cerrar.
INVENTARIO_GENERAL_CADA_COMPARTIDA = 15 * 60.0


#: La espera entre dos escrituras de los generales a mitad de corrida es, como
#: poco, tantas veces lo que duró la última: con 6 000 NIC una escritura podía
#: pasar de los 45 s y la siguiente empezaba al terminar, sin respiro para la
#: red (H7, 2026-12-09). Así escribir los generales es, como mucho, un cuarto
#: del tiempo de la corrida.
GENERALES_VECES_LO_QUE_DURAN = 3


#: A mitad de corrida, el índice de un NIC que la corrida no tocó desde que lo
#: leyó no se vuelve a mirar en el disco: era una consulta a la red por cada
#: NIC en cada escritura (H7). Cada tanto, y siempre al cerrar o detener, se
#: miran todos, por si otro -- otro equipo, la corrección del RE -- lo cambió.
INDICES_REVISADOS_CADA = 10 * 60.0


#: Cuánto espera el turno de los generales quien escribe los de a mitad de
#: corrida: si está ocupado, ya los está escribiendo otro.
ESPERA_DEL_TURNO_A_MITAD = 30.0


class RunState(StrEnum):
    SCANNING = "scanning"
    PROCESSING = "processing"
    #: Nothing left to do, still watching the folder for new arrivals.
    WATCHING = "watching"
    #: En pausa tras una racha de fallos, o esperando a que vuelva el origen:
    #: sigue viva y retoma sola.
    RECOVERING = "recovering"
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"


class SourceDisposition(StrEnum):
    """What happens to the original once its resolutions have been delivered."""

    LEAVE = "leave"
    MOVE = "move"
    DELETE = "delete"


#: Cuánta cola viaja a la pantalla en cada aviso. La pantalla enseña cuarenta
#: nombres y un "y N más", así que mandar los catorce mil de una carpeta real es
#: pagar 423 KB por aviso -- y hay un aviso por documento consumido -- para que
#: el navegador tire 14.263 de ellos. El total va aparte, en `queued`, que es lo
#: único que la vista necesita de los que no enseña.
QUEUE_PREVIEW = 40


#: Cuántos documentos de la corrida viajan, por su identificador, en cada aviso
#: a la pantalla: los últimos. Con veinte mil PDF mandar todos eran 700 KB por
#: aviso; el total va aparte, en ``job_count``.
JOB_IDS_EN_PANTALLA = 200


#: Y cuántos avisos de la corrida (una subcarpeta que no se deja leer…).
AVISOS_EN_PANTALLA = 50


#: Dónde se aparta, dentro de la carpeta de un PDF en el destino, lo que se
#: entregó antes cuando hay que rehacerlo: una copia cortada o un origen que
#: cambió. Apartar y no borrar: es trabajo entregado, y lo decide el operador.
REEMPLAZADOS_DIR = "_reemplazados"


#: Lo que el bot deja en la carpeta de un PDF entregado: sus PDF y sus Excel.
#: Sin constancia, sólo eso se aparta al rehacer; lo demás no es suyo.
EXTENSIONES_DEL_BOT = frozenset({".pdf", ".xlsx"})


#: Cuántas veces se reanuda una corrida tras un fallo que no es de ningún
#: documento antes de darla por fallida.
TROPIEZOS_DE_LA_CORRIDA = 3


#: Segundos de espera tras el primer tropiezo; el segundo espera el doble, y así.
ESPERA_TRAS_TROPIEZO = 30.0


class EntregaIncompleta(RuntimeError):
    """La copia al destino no terminó: el documento cuenta como fallido."""

    para_el_operador = True


class GarantiaFrena(RuntimeError):
    """Un auditor de la garantía de la entrega frenó el PDF.

    Ni constancia ni original: el PDF cuenta como fallido, se anota con lo que
    no cuadró y vuelve en la vuelta de reintento (``merece_otra_vuelta``).
    """

    para_el_operador = True

    def __init__(self, relativa: str, etapa: Etapa, veredicto: Veredicto) -> None:
        motivos = "; ".join(h.motivo for h in veredicto.hallazgos if h.severidad is Severidad.FRENA)
        super().__init__(
            f"La garantía de la entrega frenó «{relativa}» en la {etapa}: "
            f"{motivos or 'la etapa no se pudo cerrar'}. Se reintenta; el original no se tocó."
        )
        self.etapa = etapa
        self.veredicto = veredicto


class SinRespuestaDeLaRed(TimeoutError):
    """Lo que un PDF hacía contra la red -- bajarlo, entregarlo -- pasó de su tope (2026-11-28).

    Un ``TimeoutError``: un fallo pasajero que vuelve en la vuelta de reintento.
    """

    para_el_operador = True


class SoltadoSinLeer(Exception):
    """Un PDF tomado por delante que se suelta sin leer (H1, 2026-12-09).

    «Parar con calma», o la corrida que ya no sigue, llegó mientras esperaba su
    turno de leer. No es un fallo: no cuenta como fallido ni vuelve en la
    vuelta de reintento, y su reclamo se suelta limpio para quien siga.
    """


#: Where originals go under ``MOVE``. Inside the source folder, so the operator
#: finds them exactly where they left them.
CONSUMED_DIR = "_procesados"


def _now() -> str:
    return datetime.now(UTC).isoformat()


class FolderError(ValueError):
    """A source or destination that cannot be used, explained in Spanish."""


class EquipoNoEncontrado(LookupError):
    """La corrida o el equipo al que se le quiere ordenar parar no está; el motivo va en palabras."""


@dataclass(frozen=True, slots=True)
class Delivery:
    """One generated PDF copied into the destination folder."""

    file_name: str
    source_document: str
    destination: str
    at: str = field(default_factory=_now)

    def as_dict(self) -> dict[str, object]:
        return {
            "file_name": self.file_name,
            "source_document": self.source_document,
            "destination": al_operador(self.destination),
            "at": self.at,
        }


@dataclass(slots=True)
class FolderRun:
    """One local source folder being drained into one destination folder."""

    id: str
    source: Path
    destination: Path
    disposition: SourceDisposition = SourceDisposition.LEAVE
    watch: bool = False
    #: Qué hacer con cada documento de la carpeta. Es la misma decisión que se
    #: toma al subir un archivo a mano, y viaja igual: hasta ahora una carpeta
    #: sólo sabía dividir, así que un libro de diplomas tomado de una carpeta
    #: nunca podía dejar su inventario.
    task: str = "split"
    oracle: str = "auto"
    #: Con qué leer el papel de esta carpeta. Una corrida entera comparte motor
    #: porque una carpeta suele ser un mismo tipo de material: la caja de libros
    #: manuscritos se lee con ayuda y la de expedientes mecanografiados no la
    #: necesita.
    lectura: str = "local"
    #: Con qué señal se parte cada libro de diplomas de esta carpeta. Una
    #: estantería suele ser homogénea, así que declararlo una vez vale para
    #: todos sus archivos.
    corte: str = "pagina"
    #: Qué se entrega como un archivo en una caja de correspondencia. Se fija
    #: para la corrida entera y se copia a cada archivo que entre, igual que el
    #: corte.
    agrupar: str = "documento"
    #: La territorial de las cajas de correspondencia de esta carpeta, para el
    #: encabezado de su Índice Electrónico. Se copia a cada archivo que entre.
    territorial: str | None = None
    #: El acta de transferencia del inventario de Kingspan, que el operador
    #: eligió para la carpeta. Se copia a cada archivo que entre.
    acta: str | None = None
    #: La oficina productora de la cabecera del FUID («FACULTAD DE MEDICINA»).
    #: La escribe el operador o se averigua al empezar (ver
    #: ``oficina_de_la_carpeta_de_origen``); se copia a cada archivo que entre.
    oficina: str | None = None
    #: Si ya se averiguó: una corrida que se reanuda no la vuelve a buscar.
    oficina_mirada: bool = False
    #: Si la escribió el operador: entonces manda en todos los FUID; si no, la
    #: de cada subcarpeta que nombre su facultad pasa por delante.
    oficina_del_operador: bool = False
    #: Los folios -- las hojas de papel -- que el inventario del cliente anota
    #: de cada UPD, para la fila de un PDF inventariado entero (opción B del
    #: operador, 2026-10-30); la caja de cada UPD, para la fila que no la tiene
    #: en su ruta; y si ya se miraron.
    folios_del_cliente: dict[str, int] = field(default_factory=dict, repr=False)
    cajas_del_cliente: dict[str, str] = field(default_factory=dict, repr=False)
    folios_mirados: bool = False
    #: Y qué clase de documento trae esta carpeta, cuando el operador lo sabe.
    #: Una carpeta suele ser homogénea -- una estantería de libros de diplomas
    #: --, así que declararlo una vez vale para todos sus archivos.
    tipo: str = "auto"
    #: Y qué plantilla de inventario llevar para una caja de correspondencia:
    #: el índice electrónico de siempre (``None``), el inventario Kingspan o
    #: «mixto», que deja decidir al contenido. Vale para toda la corrida, como
    #: el corte, porque una caja suele ser un mismo material.
    tipo_documento: str | None = None
    #: Si esta corrida retoma una entrega anterior: ``faltantes`` procesa sólo
    #: lo que no está en el destino, ``revisar`` sólo lo mira. Sólo para
    #: libros de diplomas (ver ``retomar.py``).
    retomar: str = "no"
    #: Cuántos PDF de esta carpeta a la vez, si el operador lo eligió. ``None``
    #: es el automático del planificador.
    paralelo: int | None = None
    #: Si el destino ya es la carpeta de la corrida aunque no se llame
    #: «<carpeta> - PROCESADO»: una entrega anterior de la misma carpeta
    #: (``es_entrega_anterior``). Dentro no se repite el nombre de la elegida.
    en_su_carpeta: bool = False
    #: A cuántos minutos sin avance el vigilante da un documento por atascado.
    #: La pantalla lo dice tal cual: «si sigue así» no decía cuándo.
    minutos_sin_avance: float = 0.0
    #: Hasta cuántos archivos a la vez se pueden elegir en marcha: los procesos del equipo.
    paralelo_maximo: int = 0
    #: Lo que había de cada PDF de origen en el destino, qué se hizo y cómo
    #: quedó, en el orden en que se tomaron. Con esto se escribe el control.
    controles: dict[str, ControlDeUnLibro] = field(default_factory=dict)
    #: Los PDF que ya estaban completos en el destino y no se volvieron a leer.
    ya_entregados: int = 0
    #: De ellos, cuántos no traían constancia de entrega: entregas de antes de
    #: que existiera, que se dan por buenas porque su carpeta trae PDF.
    sin_constancia: int = 0
    #: Los que tenían la entrega cortada o el origen cambiado y se rehicieron.
    rehechos: int = 0
    #: Los PDF cuya copia al destino no terminó. Cuentan también como fallidos.
    entregas_incompletas: int = 0
    incompletas: set[str] = field(default_factory=set, repr=False)
    #: Cuántos fallaron seguidos, para pausar la carpeta antes de quemarla.
    fallos_seguidos: int = 0
    #: Hasta cuándo (reloj monótono) está en pausa, y cuántas pausas lleva.
    pausa_hasta: float = 0.0
    pausas: int = 0
    #: Cuántos documentos a la vez mientras se recupera: uno, hasta que uno
    #: salga bien. ``None`` es lo normal, los que deje el planificador.
    a_la_vez: int | None = None
    #: Los que fallaron por algo que merece otra vuelta: ruta -> motivo.
    fallidos: dict[str, str] = field(default_factory=dict)
    #: Los que fallaron y salieron bien en una vuelta posterior.
    recuperados: int = 0
    #: Cuántas veces se reanudó tras un fallo que no era de un documento.
    tropiezos: int = 0
    #: Lo que hay que contar de la corrida y no es el fallo de un documento: una
    #: subcarpeta del origen que no se dejó leer, por ejemplo.
    avisos: list[str] = field(default_factory=list)
    #: Dónde quedó «00.CONTROL DE ENTREGA.xlsx», cuando ya se escribió.
    control: str | None = None
    huellas: HuellasDelOrigen = field(default_factory=HuellasDelOrigen, repr=False)
    #: Who started it. Attribution, never authorisation.
    operator: str | None = None
    state: RunState = RunState.SCANNING
    started_at: str = field(default_factory=_now)
    finished_at: str | None = None
    error: str | None = None

    #: Files already taken. Without this a watching run would re-consume every
    #: document on its next pass whenever the originals are left in place.
    seen: set[str] = field(default_factory=set)
    queue: list[str] = field(default_factory=list)
    #: Los que se están procesando ahora, por su trabajo y su ruta. Varios a la
    #: vez: la carpeta toma tantos como ranuras le deje el planificador.
    en_curso: dict[str, str] = field(default_factory=dict)
    #: Los PDF que se bajan de la red antes de tener trabajo -- al retomar se
    #: baja primero para ver qué falta en el destino --, por su ruta, con cómo
    #: va su descarga. Los que ya tienen trabajo lo llevan en él
    #: (``JobProgress.descarga``). Sólo se toca desde el bucle.
    bajando: dict[str, dict] = field(default_factory=dict)
    #: Cuándo se publicó la corrida por última vez por lo que baja: una vez por segundo.
    bajando_publicado: float = 0.0
    #: Every document this run created, in the order it took them. The screen
    #: needs it to report on the run as a whole once it settles.
    job_ids: list[str] = field(default_factory=list)
    #: One entry per delivered resolution, for the spreadsheet that is left in
    #: the destination folder. Kept whole -- unlike `deliveries`, which is a
    #: window for the live view -- because the sheet has to list every file.
    manifest: list[dict] = field(default_factory=list)
    #: Las filas del inventario de cada PDF -- un acta, un graduado, un
    #: estudiante --, en el orden en que se tomaron. Con ellas se escribe el
    #: FUID de cada subcarpeta y el general de la corrida: una carpeta de cien
    #: actas son cien filas de una planilla, no cien planillas de una fila.
    inventario_filas: list[dict] = field(default_factory=list)
    #: Dónde quedó el FUID general, cuando ya se escribió.
    inventario: str | None = None
    #: El FUID de cada subcarpeta: si se escribió con otro nombre porque el
    #: suyo estaba abierto, los PDF siguientes vuelven a ése en vez de dejar un
    #: «(3)», un «(4)»… por cada uno.
    inventarios_de_carpeta: dict[str, str] = field(default_factory=dict)
    #: Las subcarpetas cuyo FUID hay que reescribir. La entrega sólo las apunta,
    #: bajo el cerrojo, y se escriben fuera de él: escribir un FUID tarda de uno
    #: a cuatro segundos, y dentro del cerrojo las entregas en paralelo hacían
    #: cola detrás (diez actas: 22 s en vez de 3, medido el 2026-10-30).
    fuid_pendientes: set[str] = field(default_factory=set, repr=False)
    #: Cuándo se escribieron por última vez los FUID de las subcarpetas, y la
    #: tarea que escribe los que esperan (``FUID_DE_CARPETA_CADA``).
    fuid_escrito_en: float = 0.0
    escritor_fuid: asyncio.Task | None = field(default=None, repr=False)
    #: Cuántas veces cambiaron las filas de cada subcarpeta, y en qué versión se
    #: escribió su FUID: al terminar se reescriben sólo las que cambiaron.
    version_de_carpeta: dict[str, int] = field(default_factory=dict, repr=False)
    version_escrita: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)
    #: Uno solo escribe los FUID de la corrida a la vez.
    cerrojo_de_escritura: threading.Lock = field(default_factory=threading.Lock, repr=False)
    #: El nombre de cada acta suelta entregada con el de su fila, por carpeta
    #: espejo: {nombre en minúsculas: el origen que lo tiene}. Dos sueltas que
    #: se llamaran igual se pisaban al copiar (la revisión, 2026-11-13).
    nombres_de_sueltas: dict[str, dict[str, str]] = field(default_factory=dict, repr=False)
    #: Qué orígenes reclaman cada nombre en las constancias de cada carpeta
    #: espejo, con la versión de su carpeta de constancias: se leían todas
    #: por cada acta suelta, bajo el cerrojo de la corrida (H5, 2026-12-09).
    duenos_por_espejo: dict[str, tuple[int, dict[str, list[str]]]] = field(default_factory=dict, repr=False)
    #: Por qué no se pudo escribir, si falló.
    inventario_error: str | None = None
    #: El control de calidad del último inventario escrito: filas completas,
    #: completadas razonando y con algún dato que el papel no deja leer.
    inventario_validacion: dict | None = None
    #: Cuántas filas llevaba la última vez que se escribió, para no reescribirlo
    #: mientras una carpeta vigilada espera sin novedades.
    inventario_escritas: int = 0

    #: Tamaño y fecha de cada PDF pendiente, tomados al descubrirlo.
    huellas_del_origen: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)

    #: Si el origen y el destino están en la red o en este equipo, y a qué
    #: velocidad se leen y se escriben de verdad. Lo pidió el operador el
    #: 2026-11-05: «que si es por red el bot me diga y estime en realidad cuánto
    #: es la velocidad de la red y cuánto podría demorar». Ver
    #: ``domain/ritmo.py`` y ``adapters/acceso.py``.
    origen_de_red: bool | None = None
    destino_de_red: bool | None = None
    #: Si los PDF de un origen de red que abre el sistema (Windows: «\\servidor\…»
    #: o «Z:») se procesan desde una copia local (2026-11-28). Se mira una vez.
    copia_del_sistema: bool | None = None
    ritmo_de_lectura: Ritmo = field(default_factory=Ritmo, repr=False)
    ritmo_de_escritura: Ritmo = field(default_factory=Ritmo, repr=False)
    #: La prueba del arranque: su estado («midiendo», «hecha») y lo que dio.
    prueba_de_red: dict = field(default_factory=dict)
    #: Si ya hay quien mide: una corrida que se reanuda no arranca otro.
    midiendo: bool = False
    #: Cuándo (reloj monótono) terminó cada PDF de la cola: el ritmo de la corrida.
    terminados_en: deque = field(default_factory=lambda: deque(maxlen=200), repr=False)
    #: Si el recorrido del origen terminó: hasta entonces lo que falta es «al menos».
    recorrido_terminado: bool = False
    #: Lo medido de cada PDF -- su descarga y su entrega, bytes y segundos --,
    #: para su fila del inventario general de procesos.
    medidas_del_pdf: dict[str, dict[str, tuple[int, float]]] = field(default_factory=dict, repr=False)
    #: Lo que hizo el revisor de cortes con cada PDF de la corrida, sumado, y lo
    #: último que corrigió o mandó a revisión (2026-11-05: «que se muestre el
    #: trabajo del agente revisando todo en el front»).
    agente: AgenteDeLaCorrida = field(default_factory=AgenteDeLaCorrida, repr=False)
    #: La auditoría de cierre (2026-11-05): el origen contra el destino
    #: (``comparacion``) y la muestra de 100 PDF revisada otra vez
    #: (``auditoria``), y cómo termina la corrida por ellas (``etapa``).
    comparacion: dict | None = None
    auditoria: dict | None = None
    etapa: str | None = None
    etapa_detalle: str = ""
    #: Los PDF que hay que rehacer y por qué: ruta -> (vigencia, constancia).
    a_rehacer: dict[str, tuple] = field(default_factory=dict, repr=False)
    #: La fila del inventario general de procesos de cada PDF, por su ruta
    #: relativa. La guarda la corrida y no se saca del registro, porque de
    #: allí salen los documentos viejos (ver ``trabajos_en_memoria``).
    procesos: dict[str, object] = field(default_factory=dict, repr=False)
    #: Las carpetas del destino con un libro de diplomas, para el FUID general.
    carpetas_con_fuid: dict[str, Path] = field(default_factory=dict, repr=False)
    #: El Índice Electrónico entregado de cada caja de correspondencia.
    indices: dict[str, Path] = field(default_factory=dict, repr=False)
    #: Lo ya leído de cada FUID del destino, para no releerlos todos cada vez.
    lecturas_de_fuid: dict = field(default_factory=dict, repr=False)
    #: Y de cada inventario de UPD de Kingspan, para su general (Excel #9).
    lecturas_de_kingspan: dict = field(default_factory=dict, repr=False)
    #: Y de cada Índice Electrónico entregado, para el libro general.
    lecturas_de_indices: dict = field(default_factory=dict, repr=False)
    #: La versión de cada índice de NIC, por su ruta: sube cada vez que la
    #: corrida lo escribe o lo anota (``anotar_indice``). Y la versión con la
    #: que se leyó por última vez para el libro general: si es la misma, a
    #: mitad de corrida no se vuelve a mirar el disco (H7, 2026-12-09).
    indices_version: dict[str, int] = field(default_factory=dict, repr=False)
    indices_vistos: dict[str, int] = field(default_factory=dict, repr=False)
    #: Cuándo se miraron en el disco todos los índices por última vez.
    indices_revisados_en: float = 0.0
    #: Lo que duró la última escritura de los generales (segundos).
    generales_duran: float = 0.0
    #: Lo que cada PDF entregado sumó a la corrida -- sus filas de actas, sus
    #: unidades del manifiesto, sus resoluciones --, para retirarlo si el mismo
    #: PDF se rehace en la vuelta final: se sumaba dos veces.
    aportes: dict[str, tuple[list, list, int]] = field(default_factory=dict, repr=False)
    #: Las filas de actas de cada subcarpeta, para escribir su Excel sin
    #: recorrer las de toda la corrida.
    filas_por_carpeta: dict[str, list[dict]] = field(default_factory=dict, repr=False)
    #: Los documentos terminados, en orden, para sacar del registro los viejos.
    terminados: deque = field(default_factory=deque, repr=False)
    #: Lo que sumaban los documentos que ya salieron del registro, para que el
    #: panel de la carpeta no encoja sus cifras al sacarlos.
    retirados: dict = field(
        default_factory=lambda: {"procedencias": {}, "revision": 0, "fallidas": 0, "consumo": None}
    )
    #: Si hay inventarios generales por escribir, y quién los escribe.
    generales_pendientes: bool = False
    escritor: asyncio.Task | None = field(default=None, repr=False)
    #: Los generales, de uno en uno; aparte de la entrega para no pararla.
    cerrojo_generales: threading.Lock = field(default_factory=threading.Lock, repr=False)
    #: Cuántas unidades llevaba la planilla de la entrega al escribirla.
    manifiesto_escrito: int = 0

    discovered: int = 0
    processed: int = 0
    #: Net weight of everything taken from the folder so far.
    bytes_total: int = 0
    #: Pages read across the run. Carried here because the report is read long
    #: after the jobs have left the registry, and a report that falls back to
    #: zero is worse than no report: it states something untrue.
    pages_total: int = 0
    failed: int = 0
    delivered: int = 0
    resolutions: int = 0
    deliveries: list[Delivery] = field(default_factory=list)
    #: Cuándo se escribió por última vez el Excel general (reloj monótono).
    inventario_general_en: float = 0.0
    #: Cuándo se escribió por última vez el Índice Electrónico general de la
    #: carpeta, que lee el de cada caja y no se rehace con cada PDF.
    generales_en: float = 0.0
    #: La memoria de la corrida -- sus filas, sus cuentas, sus entregas --, de
    #: un hilo a la vez. Es de hilos y no de asyncio porque la entrega corre en
    #: un hilo, y uno que ya arrancó no se detiene aunque se cancele quien lo
    #: esperaba.
    #:
    #: En la entrega plana (la caja de correspondencia) **sólo guarda la
    #: memoria**: con él tomado no se escribe en el destino ni se pide otro
    #: cerrojo. Lo que escribe en la carpeta de un NIC va con su turno, y así
    #: varias entregas a NIC distintos van a la vez. Hasta el 2026-11-25 cada
    #: entrega escribía en el destino con él tomado: un PC entregaba de uno en
    #: uno, unos 20 s cada PDF contra un servidor lento, y los ya leídos
    #: esperaban 14-29 min. **El orden de los cerrojos es siempre el mismo**:
    #:
    #: 1. el turno de la carpeta entre equipos (``_turno_de``);
    #: 2. el de la carpeta en este proceso (``cerrojo_de_la_carpeta``);
    #: 3. el turno de entregas del equipo (``FolderRunner._entregas``): sólo lo
    #:    pide quien ya puede escribir, y esperar la carpeta de otro equipo no
    #:    deja sin entregar a las demás;
    #: 4. éste, breve y sin nada dentro.
    #:
    #: Las demás habilidades -- actas, diplomas, Kingspan, historias --, igual
    #: desde el 2026-12-09 (H6, ``entrega_por_espejo``): lo que escriben, con
    #: el cerrojo de su carpeta espejo (``Entrega.base``), y éste sólo para la
    #: memoria. Con el ajuste apagado, de una en una con él, como antes.
    cerrojo: threading.RLock = field(default_factory=threading.RLock, repr=False)
    #: Lo que el recorrido ya metió en la cola o dejó para la segunda pasada y
    #: todavía no se tomó. Al volver a recorrer tras una caída del origen se
    #: salta como lo visto: lo encolaba otra vez y se leía y pagaba dos veces.
    encolados: set[str] = field(default_factory=set, repr=False)
    #: La raíz del destino, listada una vez por recorrido (2026-11-26): por dónde
    #: empezar y qué PDF van por el carril rápido. Sólo mientras dura el
    #: recorrido (``_lotes_del_origen``); sin ella, el orden de ruta de siempre.
    destino_listado: DestinoListado | None = field(default=None, repr=False)
    #: Los PDF que este equipo está leyendo o entregando ahora (su ruta).
    tomados: set[str] = field(default_factory=set, repr=False)
    #: Cuántos de ellos están en su turno de leer (H1): nunca más que «Archivos
    #: en paralelo», aunque haya más tomados por delante.
    leyendo: int = field(default=0, repr=False)
    #: Los que esperan ese turno, por orden de llegada (``_turno_de_leer``).
    esperan_leer: deque = field(default_factory=deque, repr=False)
    #: Los PDF tomados por delante que todavía no tienen su turno de leer (su
    #: ruta): no están «en curso» (``en_curso`` los anota al darles el turno)
    #: y «Parar con calma» los devuelve sin leer.
    por_delante: set[str] = field(default_factory=set, repr=False)
    #: Los entregados por otro equipo que se contaron sin leer su constancia
    #: (la segunda pasada, por su reclamo «hecho»): el que cierra la lee.
    contados_sin_constancia: set[str] = field(default_factory=set, repr=False)
    #: Las carpetas de NIC entregadas a la manera de antes -- con el UPD delante
    #: y un índice por UPD -- que hay que ordenar aunque no se procese nada.
    cajas_por_ordenar: set[Path] = field(default_factory=set, repr=False)
    #: Qué se decidió de cada PDF al verificar lo ya entregado, y por qué
    #: (ruta relativa → (decisión, motivo)): lo que lee el análisis de la entrega.
    verificaciones: dict[str, tuple[str, str]] = field(default_factory=dict, repr=False)
    #: El motivo de la última verificación de cada PDF (ruta → motivo).
    motivos: dict[str, str] = field(default_factory=dict, repr=False)
    #: Dónde quedó «00.ANALISIS DE LA ENTREGA.xlsx», cuando ya se escribió.
    analisis: str | None = None
    #: La corrida compartida con otros equipos sobre el mismo destino
    #: (``adapters.coordinacion_en_disco``), o ``None`` si este equipo va solo.
    coordinacion: object | None = field(default=None, repr=False)
    #: Lo que dice la pantalla de la corrida compartida: quién la empezó, cuántos equipos.
    compartida: str = ""
    #: Los PDF que tiene otro equipo en curso (ruta → equipo): se esperan al final.
    ajenos: dict[str, str] = field(default_factory=dict, repr=False)
    #: Los que este equipo dejó para la segunda pasada: su carpeta es de otro.
    diferidos: list[Path] = field(default_factory=list, repr=False)
    #: Los de la segunda pasada, que ya no se vuelven a diferir.
    segunda_pasada: set[str] = field(default_factory=set, repr=False)
    #: Los que se tomaron de un equipo caído: se hacen aquí aunque allí fallaran.
    de_caidos: set[str] = field(default_factory=set, repr=False)
    #: El reclamo de cada PDF que este equipo tiene en curso (ruta → reclamo).
    reclamos: dict[str, object] = field(default_factory=dict, repr=False)
    #: Los reclamos, de uno en uno y en el orden de la carpeta.
    orden_de_toma: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    #: Los que entregó otro equipo de la corrida y ya se contaron aquí.
    contados_de_otro: set[str] = field(default_factory=set, repr=False)
    de_otros_equipos: int = 0
    #: Los que fallaron en otro equipo (ruta relativa → equipo y motivo).
    fallidos_en_otro: dict[str, str] = field(default_factory=dict, repr=False)
    #: Lo repetido en el destino al cerrar (``api.repetidos``), en palabras.
    repetidos: list[str] = field(default_factory=list, repr=False)
    #: Los trabajos con que otros equipos entregaron sus PDF de esta corrida:
    #: la auditoría de la corrida es una sola, con los de todos.
    trabajos_de_otros: list[str] = field(default_factory=list, repr=False)
    #: El monitoreo de equipos (2026-11-26). La orden de «Parar con calma» que
    #: cumple este equipo: termina lo que tiene en curso y no toma nada nuevo.
    parando: dict | None = None
    #: Quién lo detuvo con una orden de parar, en palabras: completa «Detenido por …».
    detenido_por: str | None = None
    #: La garantía de la entrega (2026-12-09): el estado de cada PDF por etapa
    #: y el cuadre de la corrida, en vivo y sin releer la red. Con su libro en
    #: el disco local cuando la lanza ``FolderRunner.start``.
    garantia: MotorDeGarantia = field(default_factory=lambda: MotorDeGarantia(LibroEnMemoria()), repr=False)
    #: Las filas del FUID de cada PDF entregado y todavía sin cerrar, con las
    #: carpetas cuyo FUID tocan: se suman a la corrida sólo cuando su
    #: constancia queda cerrada (la fuga F6). Por la ruta del origen.
    filas_por_sumar: dict[str, tuple[list[dict], set[str]]] = field(default_factory=dict, repr=False)

    @property
    def current(self) -> str | None:
        """El primero de los que están en curso, para quien sólo enseña uno."""
        return next(iter(self.en_curso.values()), None)

    @property
    def current_job_id(self) -> str | None:
        return next(iter(self.en_curso), None)

    @property
    def active(self) -> bool:
        return self.state in (
            RunState.SCANNING,
            RunState.PROCESSING,
            RunState.WATCHING,
            RunState.RECOVERING,
        )

    def anotar_indice(self, clave: str, ruta: Path) -> None:
        """El índice de una caja en el libro general, con su versión al día: se volverá a leer."""
        self.indices[clave] = ruta
        self.indices_version[str(ruta)] = self.indices_version.get(str(ruta), 0) + 1

    def garantia_al_cerrar(self) -> dict[str, object]:
        """El cuadre final de la garantía de la entrega, con su libro ya en el disco."""
        self.garantia.vaciar()
        return self.garantia.as_dict(terminada=True)

    def record(self, delivery: Delivery) -> None:
        self.deliveries.append(delivery)
        if len(self.deliveries) > DELIVERY_WINDOW:
            del self.deliveries[: len(self.deliveries) - DELIVERY_WINDOW]
        self.delivered += 1

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": "folder_run",
            "id": self.id,
            # Como las reconoce el operador, también cuando el servicio corre
            # en Docker y las ve montadas en otra ruta.
            "source": al_operador(self.source),
            "destination": al_operador(self.destination),
            "disposition": str(self.disposition),
            "watch": self.watch,
            "task": self.task,
            "oracle": self.oracle,
            "lectura": self.lectura,
            "corte": self.corte,
            "agrupar": self.agrupar,
            "territorial": self.territorial,
            "acta": self.acta,
            "oficina": self.oficina,
            "tipo": self.tipo,
            "tipo_documento": self.tipo_documento,
            "retomar": self.retomar,
            "paralelo": self.paralelo,
            "paralelo_maximo": self.paralelo_maximo,
            "minutos_sin_avance": self.minutos_sin_avance,
            "ya_entregados": self.ya_entregados,
            "sin_constancia": self.sin_constancia,
            "rehechos": self.rehechos,
            "entregas_incompletas": self.entregas_incompletas,
            "recuperados": self.recuperados,
            "por_reintentar": len(self.fallidos),
            "pausas": self.pausas,
            "avisos": self.avisos[-AVISOS_EN_PANTALLA:],
            "retirados": self.retirados,
            "control": Path(self.control).name if self.control else None,
            "control_ruta": al_operador(self.control) if self.control else None,
            # Lo procesado y lo que no, por carpeta y por PDF, con el porqué.
            "analisis": Path(self.analisis).name if self.analisis else None,
            "analisis_ruta": al_operador(self.analisis) if self.analisis else None,
            "controles": [control.as_dict() for control in islice(self.controles.values(), 500)],
            "operator": self.operator,
            "state": str(self.state),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "queue": list(self.queue[:QUEUE_PREVIEW]),
            # Cuántos esperan de verdad, que es lo que la pantalla cuenta.
            "queued": len(self.queue),
            "current": self.current,
            "current_job_id": self.current_job_id,
            # Todos los que corren ahora, en el orden en que se tomaron.
            "en_curso": [
                {"job_id": job_id, "nombre": nombre} for job_id, nombre in self.en_curso.items()
            ],
            # Lo que se baja de la red sin trabajo todavía (al retomar).
            "bajando": [{"nombre": nombre, "descarga": dict(datos)} for nombre, datos in self.bajando.items()],
            # Los últimos: los demás ya salieron del registro o están por salir.
            "job_ids": self.job_ids[-JOB_IDS_EN_PANTALLA:],
            "job_count": len(self.job_ids),
            "discovered": self.discovered,
            "processed": self.processed,
            "bytes_total": self.bytes_total,
            "pages_total": self.pages_total,
            "failed": self.failed,
            "delivered": self.delivered,
            "resolutions": self.resolutions,
            # El Excel de las actas de la carpeta, por su nombre: la ruta
            # completa es del disco del servicio y la pantalla sólo la enseña.
            "inventario": Path(self.inventario).name if self.inventario else None,
            "inventario_ruta": al_operador(self.inventario) if self.inventario else None,
            "inventario_filas": len(self.inventario_filas),
            "inventario_error": self.inventario_error,
            "inventario_validacion": self.inventario_validacion,
            # Red o local, la velocidad medida y lo que falta (2026-11-05).
            "red": self.resumen_de_la_red(),
            # Lo que el revisor de cortes lleva hecho en la corrida (2026-11-05);
            # nada hasta que revisa el primer PDF.
            "agente": self.agente.as_dict() if self.agente.pdf else None,
            # La auditoría de cierre: el cuadre, la muestra y cómo terminó.
            "comparacion": self.comparacion,
            "auditoria": self.auditoria,
            "etapa": self.etapa,
            "etapa_detalle": self.etapa_detalle,
            # Varios equipos sobre el mismo destino (2026-11-25).
            "compartida": self.compartida or None,
            "equipo": getattr(self.coordinacion, "id", None),
            "equipos_vivos": len(self.coordinacion.equipos_vivos()) if self.coordinacion is not None else 0,
            # La orden de parar con calma que cumple, y quién lo detuvo con una (2026-11-26).
            "parando": dict(self.parando) if self.parando else None,
            "detenido_por": self.detenido_por,
            "de_otros_equipos": self.de_otros_equipos,
            "en_otro_equipo": len(self.ajenos),
            "fallidos_en_otro": len(self.fallidos_en_otro),
            "repetidos": self.repetidos[:50],
            # La garantía de la entrega: cada PDF por su estado y el cuadre.
            "garantia": self.garantia.as_dict(terminada=not self.active),
            # Newest first: the live view reads from the top.
            "deliveries": [item.as_dict() for item in reversed(self.deliveries)],
        }

    def velocidades(self) -> tuple[float | None, float | None]:
        """Lectura del origen y escritura en el destino, en MB/s: lo de en vivo, o si no aún, la prueba."""
        lectura = self.ritmo_de_lectura.mb_por_segundo() or self.prueba_de_red.get("lectura_mb_s")
        escritura = self.ritmo_de_escritura.mb_por_segundo() or self.prueba_de_red.get("escritura_mb_s")
        return lectura, escritura

    def resumen_de_la_red(self) -> dict[str, object]:
        """Lo que la pantalla enseña de la red: el acceso de cada lado, su velocidad y lo que falta."""
        from ...domain.ritmo import duracion_legible, estimar, velocidad_legible

        lectura, escritura = self.velocidades()
        # Una copia de los valores: el recorrido los añade desde su hilo.
        pendientes_en_bytes = sum(tamano for tamano, _fecha in list(self.huellas_del_origen.values()))
        activa = self.active
        estimacion = estimar(
            pendientes=len(self.queue) + len(self.en_curso) + len(self.por_delante) if activa else 0,
            terminados_en=tuple(self.terminados_en),
            ahora=time.monotonic(),
            bytes_pendientes=pendientes_en_bytes if activa else 0,
            lectura_mb_s=lectura,
            escritura_mb_s=escritura,
            origen_de_red=bool(self.origen_de_red),
            destino_de_red=bool(self.destino_de_red),
            recorrido_terminado=self.recorrido_terminado or not activa,
        )

        def acceso(de_red: bool | None) -> str | None:
            return None if de_red is None else ("red" if de_red else "local")

        return {
            "origen": {"acceso": acceso(self.origen_de_red), "mb_s": lectura, "velocidad": velocidad_legible(lectura)},
            "destino": {
                "acceso": acceso(self.destino_de_red),
                "mb_s": escritura,
                "velocidad": velocidad_legible(escritura),
            },
            "prueba": dict(self.prueba_de_red),
            "falta_s": estimacion.total,
            "falta": duracion_legible(estimacion.total),
            "red_s": estimacion.red,
            "falta_red": duracion_legible(estimacion.red),
            "al_menos": estimacion.al_menos,
        }


@dataclass(slots=True)
class Entrega:
    """Lo que dejó la copia de un PDF en el destino, y lo que no se pudo copiar."""

    #: La carpeta respecto de la que se listan los archivos de la constancia.
    base: Path
    #: Dónde va la constancia.
    constancia: Path
    #: Lo copiado, o ``None`` para tomar todo lo que hay en ``base``.
    archivos: list[Path] | None = None
    fallos: list[str] = field(default_factory=list)
    #: Las copias que fallaron y se pueden reintentar tal cual: (desde, hasta,
    #: si puede reemplazar lo que haya en ``hasta``). Si todos los fallos son
    #: de éstos, se reintenta sólo la copia antes de rehacer el PDF entero.
    pendientes: list[tuple[Path, Path, bool]] = field(default_factory=list)
    #: El Índice Electrónico de este PDF, leído, para su constancia: en la
    #: carpeta de un NIC va uno solo para todos sus UPD (``_ordenar_la_caja``).
    indice: dict | None = None
    #: El tamaño de cada archivo copiado, comprobado al copiarlo: la constancia
    #: no vuelve a preguntárselo al destino.
    tamanos: dict[Path, int] = field(default_factory=dict)
    #: Las citas de trece cifras de cada PDF copiado (``citas_del_pdf``), que
    #: van en su constancia para cruzar el RE con el expediente sin releerlo.
    citas: dict[Path, list] = field(default_factory=dict)
    #: La constancia completa que otro equipo dejó de este PDF mientras éste lo
    #: leía: ya está entregado y no se entrega otra vez.
    ya_estaba: object | None = None
    #: Si la entrega plana ya cerró su constancia en su turno (``True``/``False``);
    #: ``None`` si la cierra después ``_dejar_constancia``.
    cerrada: bool | None = None
    #: Lo que hay en la carpeta del NIC al terminar la entrega plana: el
    #: listado de antes de copiar, lo copiado y su constancia. Con su turno
    #: tomado nadie más escribe en ella, así que el orden del NIC no la
    #: vuelve a listar (H3a, 2026-12-09). ``None``: hay que listarla.
    listado: list[str] | None = None
    #: Cada PDF copiado, con la salida local de la que salió: (local, destino).
    #: Con ellos la garantía lee de vuelta lo entregado (``copia_exacta``).
    copias: list[tuple[Path, Path]] = field(default_factory=list)
    #: Lo que dijo la garantía de esta entrega, si ya la auditó; ``None`` si no.
    garantia: Veredicto | None = None


#: Lo que se decide de cada PDF al verificar lo ya entregado (el análisis de la entrega).
DECISION_YA_ENTREGADO = "Ya entregado: se salta"


DECISION_SE_REHACE = "Se rehace"


DECISION_NUEVO = "Nuevo: se procesa"


DECISION_OTRA_VEZ = "Se procesa otra vez"


DECISION_SE_COMPARA = "Se compara con el destino"


#: El motivo del carril rápido (2026-11-26): ni su carpeta ni la de su
#: constancia están en el destino, así que no hay constancia que leer.
MOTIVO_SIN_CARPETA = "su carpeta no está en el destino"


PREFIJO_DE_PASO = constancias.PREFIJO_DE_PASO


#: Un reclamo que no se pudo mirar en la segunda pasada: lo decide su toma.
_SIN_MIRAR = object()


#: Un archivo de la caja de correspondencia en la carpeta de su NIC: «03_RECLAMO.pdf»,
#: y como se entregaban hasta el 2026-10-21, con su UPD delante.
_NUMERO_DEL_ARCHIVO = re.compile(r"^(?:UPD\d+_)?(\d+)_(.+)$", re.IGNORECASE)


#: El índice de un UPD como se entregaba hasta el 2026-10-21: «00.INDICE ELECTRONICO UPD….xlsx».
_INDICE_POR_UPD = re.compile(r"^00\.INDICE ELECTRONICO \S+\.xlsx$", re.IGNORECASE)


@dataclass(slots=True)
class _EntregaPreparada:
    """Lo que la entrega plana de un PDF saca en este equipo antes de tomar ningún turno."""

    #: Los PDF que produjo su trabajo, en orden.
    archivos: list[Path]
    #: Su Índice Electrónico, leído, para su constancia.
    indice: dict | None
    #: Las citas de trece cifras de cada PDF (``citas_del_pdf``).
    citas: dict[Path, list]


def _huella_de_la_constancia(constancia) -> str:
    """Todo lo que dice una constancia, para saber si cambió sin escribirla otra vez."""
    return json.dumps(constancia.as_dict(), sort_keys=True, ensure_ascii=False, default=str)


def _numeracion_del_nic(constancias_del_nic: list) -> tuple[list[tuple[dict, Path, Path]], list]:
    """El nombre final de cada PDF de la carpeta de un NIC, con todos sus UPD: (archivo, actual, nuevo), y sus filas.

    Los PDF de todos los UPD -- ya ordenados por su origen -- van seguidos:
    «01_…», «02_…», en el orden de su UPD y de sus hojas. Si cada UPD los trae
    numerados por la fecha de su documento (``indice["por_fecha"]``) y tantas
    filas como PDF, el PDF y su fila van al mismo puesto, por esa fecha y
    cruzando los UPD (el operador, 2026-11-11: «como esté en el Excel, también
    estará en el orden de archivos y numeración»). Las filas salen en ese orden.

    La usan ``_ordenar_la_caja`` y la entrega a una carpeta de NIC nueva
    (``_nombres_en_el_nic``): el nombre con que se copia es el mismo que
    pondría el orden, y no hay que renombrar nada después.
    """
    from ...domain.orden_del_indice import orden_cronologico

    pdfs_de = [
        [
            (archivo, _prefijo_de_la_constancia(constancia))
            for archivo in sorted(
                (a for a in constancia.archivos if str(a.get("ruta") or "").lower().endswith(".pdf")),
                key=lambda a, c=constancia: _orden_del_archivo(a, _prefijo_de_la_constancia(c)),
            )
        ]
        for constancia in constancias_del_nic
    ]
    filas_de = [_filas_de_la_constancia(constancia) for constancia in constancias_del_nic]
    pdfs = [par for suyos in pdfs_de for par in suyos]
    filas = [fila for suyas in filas_de for fila in suyas]
    if all(
        (constancia.indice or {}).get("por_fecha") and len(suyas) == len(suyos)
        for constancia, suyas, suyos in zip(constancias_del_nic, filas_de, pdfs_de, strict=True)
    ):
        puestos = orden_cronologico([fila.fecha_creacion for fila in filas])
        pdfs = [pdfs[puesto] for puesto in puestos]
        filas = [filas[puesto] for puesto in puestos]
    ancho = max(2, len(str(len(pdfs))))
    plan = []
    for numero, (archivo, prefijo) in enumerate(pdfs, start=1):
        actual = Path(str(archivo["ruta"]))
        hallado = _NUMERO_DEL_ARCHIVO.match(_sin_el_prefijo(actual.name, prefijo))
        titulo = hallado.group(2) if hallado else _sin_el_prefijo(actual.name, prefijo)
        plan.append((archivo, actual, actual.with_name(f"{numero:0{ancho}d}_{titulo}")))
    return plan, filas


def _orden_del_archivo(archivo: dict, prefijo: str = "") -> tuple[int, str]:
    """El puesto de un PDF entre los de su UPD: el número con que empieza su nombre, sin su prefijo."""
    ruta = str(archivo.get("ruta") or "")
    hallado = _NUMERO_DEL_ARCHIVO.match(_sin_el_prefijo(Path(ruta).name, prefijo))
    return (int(hallado.group(1)) if hallado else 10**6, ruta)


def _prefijo_de_la_constancia(constancia) -> str:
    """El prefijo con que se entregaron los archivos de un PDF en la carpeta de su NIC: «NIC 5940155-11_»."""
    origen = str(getattr(constancia, "origen", "") or "").replace("\\", "/")
    return f"{Path(origen).stem}_" if origen else ""


def _sin_el_prefijo(nombre: str, prefijo: str) -> str:
    """El nombre sin el prefijo de su PDF de origen, si lo lleva: «01_DOCUMENTO.pdf».

    También como quedó mal numerado hasta el 2026-11-10 -- el número delante
    del prefijo, «01_NIC 5940155-11_01_DOCUMENTO.pdf» --: al relanzar la
    carpeta se arregla sin volver a procesarla.
    """
    if not prefijo:
        return nombre
    # De un origen de sólo dígitos -- «01.pdf» --, el prefijo «01_» es igual al
    # puesto en la caja de «01_RECLAMO.pdf». Sólo es prefijo si detrás viene el
    # número del documento, «01_01_RECLAMO.pdf» (los títulos nunca llevan «_»).
    # Sin esto cada relanzamiento lo quitaba y la caja cambiaba de orden (la
    # revisión, 2026-11-10).
    solo_digitos = prefijo[:-1].isdigit()
    numerado = re.match(r"^\d+_", nombre)
    for candidato in (nombre, nombre[numerado.end():] if numerado else ""):
        if candidato and candidato.casefold().startswith(prefijo.casefold()):
            resto = candidato[len(prefijo):]
            if not solo_digitos or re.match(r"^\d+_", resto):
                return resto
    return nombre


def _filas_de_la_constancia(constancia) -> list:
    """Las filas del índice de un UPD, de su constancia, en su orden («Orden Documento» lo pone el índice)."""
    from ...adapters.indice_electronico import FilaDelIndice

    def fecha(valor: object) -> date | None:
        return date.fromisoformat(str(valor)) if valor else None

    return [
        FilaDelIndice(
            nombre=str(fila.get("nombre") or ""),
            fecha_creacion=fecha(fila.get("fecha_creacion")),
            fecha_incorporacion=fecha(fila.get("fecha_incorporacion")),
            orden=puesto,
            paginas=int(fila.get("paginas") or 0),
            formato=str(fila.get("formato") or "pdf"),
            observaciones=str(fila.get("observaciones") or ""),
            responsable=str(fila.get("responsable") or ""),
        )
        for puesto, fila in enumerate((constancia.indice or {}).get("filas") or [], start=1)
    ]


def _indice_a_dict(indice) -> dict:
    """Un ``IndiceLeido`` como va en la constancia: fechas en ISO."""
    return {
        "nic": indice.nic,
        "territorial": indice.territorial,
        "expediente": indice.nombre_del_expediente,
        "filas": [
            {
                "nombre": fila.nombre,
                "fecha_creacion": fila.fecha_creacion.isoformat() if fila.fecha_creacion else None,
                "fecha_incorporacion": fila.fecha_incorporacion.isoformat() if fila.fecha_incorporacion else None,
                "paginas": fila.paginas,
                "formato": fila.formato,
                "observaciones": fila.observaciones,
                "responsable": fila.responsable,
            }
            for fila in indice.filas
        ],
    }


def _acumular(retirados: dict, job: Job) -> None:
    """Suma a ``retirados`` lo que un documento aportaba al panel de la carpeta."""
    from ..jobs import FAILED_MARK

    progreso = job.progress
    procedencias = retirados["procedencias"]
    for clave, cuantas in (progreso.by_provenance or {}).items():
        procedencias[clave] = procedencias.get(clave, 0) + int(cuantas or 0)
    retirados["revision"] += sum(1 for marca in progreso.marks if marca == FAILED_MARK)
    retirados["fallidas"] += int(progreso.failed_pages or 0)
    consumo = progreso.consumo or (job.report or {}).get("consumo")
    if isinstance(consumo, dict) and consumo.get("peticiones"):
        retirados["consumo"] = _sumar_consumo(retirados["consumo"], consumo)


_CAMPOS_DEL_CONSUMO = (
    "peticiones",
    "paginas_facturadas",
    "tokens_entrada",
    "tokens_salida",
    "tokens_cache",
    "tokens",
    "rechazos",
    "fallos",
)


def _sumar_consumo(total: dict | None, otro: dict) -> dict:
    """Dos consumos en uno, como ``sumarConsumos`` en la pantalla."""
    if total is None:
        return {
            "proveedores": {},
            **{campo: int(otro.get(campo) or 0) for campo in _CAMPOS_DEL_CONSUMO},
            "coste_estimado": otro.get("coste_estimado"),
            "moneda": otro.get("moneda"),
        }
    suma = {campo: int(total.get(campo) or 0) + int(otro.get(campo) or 0) for campo in _CAMPOS_DEL_CONSUMO}
    coste = (
        None
        if total.get("coste_estimado") is None or otro.get("coste_estimado") is None
        else float(total["coste_estimado"]) + float(otro["coste_estimado"])
    )
    return {"proveedores": {}, **suma, "coste_estimado": coste, "moneda": total.get("moneda") or otro.get("moneda")}
