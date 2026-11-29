"""Lo que los routers necesitan del servicio, en un solo sitio.

El estado del servicio -- los ajustes, la cola de trabajos, el libro mayor, el
barrendero, la corrida de carpetas y los cabos del pool de procesos -- vivía
como globales de `main.py`, y cada endpoint los leía por su nombre. Al partir
`main.py` en routers eso no escala: un router no puede importar `main` sin
cerrar un círculo, y un global que se lee desde diez archivos no se puede
sustituir en una prueba.

Aquí queda como un objeto que la aplicación cuelga de `app.state` y que cada
endpoint recibe por `Depends`. Las pruebas cambian lo que necesitan sobre ese
objeto y todos los routers lo ven, porque todos leen del mismo sitio.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request

from ..adapters.almacen_de_modelos import AlmacenDeModelos
from ..adapters.ledger import InventoryLedger
from ..adapters.memoria_de_lecturas import MemoriaDeLecturas
from ..adapters.muestras_para_aprender import MuestrasParaAprender
from ..adapters.nombres_por_revisar import NombresPorRevisarEnDisco
from ..adapters.padron_jsonl import PadronEnArchivo
from ..application.usuarios import Usuarios
from .folders import FolderRunner
from .janitor import IdleJanitor
from .jobs import JobRegistry
from .planificador import Planificador
from .settings import Settings


@dataclass
class Contexto:
    """El puesto de trabajo del servicio: con qué atiende cada petición."""

    settings: Settings
    registry: JobRegistry
    #: El libro mayor. Se tipa por el adaptador de archivo porque es el
    #: contrato que los dos almacenes cumplen; MySQL entra por la misma puerta.
    ledger: InventoryLedger
    inventory_backend: str
    janitor: IdleJanitor
    #: Quién está dado de alta y qué se le deja hacer. Va aquí y no como global
    #: por lo mismo que lo demás: cada router pregunta por el perfil de quien
    #: manda la petición, y una prueba tiene que poder dar de alta a dos
    #: personas sin escribir en el archivo de la máquina.
    usuarios: Usuarios
    #: Con qué se procesa un documento en el proceso worker. Es un campo y no
    #: un import para que una prueba pueda poner un doble sin levantar MuPDF.
    procesar: Callable[[dict], dict]
    #: Lo que sólo existe con la aplicación arrancada.
    folders: FolderRunner | None = None
    pool: Any = None
    #: Cambia el pool roto por uno nuevo (ver `main.rehacer_pool`). Sin él --
    #: en las pruebas --, un pool roto sigue roto.
    rehacer_pool: Callable[[Any], None] | None = None
    manager: Any = None
    progress_queue: Any = None
    #: Órdenes de pausa, reanudación y cancelación por trabajo, compartidas
    #: con los workers a través del Manager.
    controls: Any = None
    #: Quién reparte ranuras, hilos y llamadas a la IA entre lo que corre a la vez.
    planificador: Planificador | None = None
    #: El tope común de llamadas a la IA, en el Manager para que lo vean todos
    #: los procesos del pool.
    turnos_de_ia: Any = None
    #: Qué documentos están levantando su FUID, y con qué error terminó cada
    #: uno: `None` mientras trabaja, la frase cuando falló.
    fuid_jobs: dict[str, str | None] = field(default_factory=dict)
    #: El padrón de personas de la Universidad (2026-11-17): lo alimenta cada
    #: trabajo terminado y cada nombre que el operador corrige. Sin él -- en
    #: las pruebas que no lo ponen --, no se anota nada.
    padron: PadronEnArchivo | None = None
    #: Los nombres por confirmar de cada trabajo, en disco (2026-11-17): la
    #: Revisión de nombres los enseña aunque el trabajo ya no esté en memoria.
    #: Sin él -- en las pruebas que no lo ponen --, la Revisión vive en memoria.
    nombres_por_revisar: NombresPorRevisarEnDisco | None = None
    #: Los RE que el agente decidió, en disco (2026-11-23): mismo almacén, otra
    #: carpeta. Sin él, el «Confirmar» del RE vive en memoria.
    re_por_revisar: NombresPorRevisarEnDisco | None = None
    #: La memoria de lecturas del agente que aprende (2026-11-28): cada dato
    #: que el operador corrige o confirma en la Revisión queda como verdad. Sin
    #: ella -- en las pruebas que no la ponen --, no se anota nada.
    memoria: MemoriaDeLecturas | None = None
    #: El aprendizaje automático local (2026-11-28): las versiones de cada
    #: modelo y su historial, y lo que cada trabajo terminado deja para que
    #: aprendan. Sin ellos -- en las pruebas que no los ponen --, no se guarda
    #: nada y la pantalla «Aprendizaje» sale vacía.
    modelos: AlmacenDeModelos | None = None
    muestras: MuestrasParaAprender | None = None


def contexto_de(request: Request) -> Contexto:
    return request.app.state.contexto


#: El tipo que pone cada endpoint en su firma para recibir el contexto.
Ctx = Annotated[Contexto, Depends(contexto_de)]
