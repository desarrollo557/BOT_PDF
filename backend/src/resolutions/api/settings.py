from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ROOT = Path(os.environ.get("RESOLUTIONS_DATA_DIR", "./data")).resolve()

#: Los procesos del servicio -- el tope de «Archivos en paralelo» -- y cuántos
#: PDF de una carpeta lee «Automático», iguales en todos los equipos (el
#: operador, 2026-11-25). Cada equipo los cambia con RESOLUTIONS_DOCUMENT_WORKERS
#: y RESOLUTIONS_FOLDER_DOCUMENTS en su .env.
PROCESOS_POR_OMISION = 31
EN_PARALELO_POR_OMISION = 8


def _float_opcional(name: str) -> float | None:
    """Un número decimal del entorno, o nada. Un valor ilegible es nada, no cero."""
    raw = os.environ.get(name)
    if not raw:
        return None
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


#: Los modos de la lectura probabilística (``Settings.certeza``).
MODOS_DE_LA_CERTEZA = ("apagada", "sombra", "activa")


def _int_opcional(name: str) -> int | None:
    """Un entero del entorno, o nada. Un valor ilegible es nada, no cero.

    Nada y cero son cosas distintas aquí: en un tope de páginas, "nada"
    significa sin tope y cero significa no gastar ni una. Un `RESOLUTIONS_TOPE_
    PAGINAS_OCR=abc` que se interpretara como cero apagaría el motor de pago en
    silencio, que es exactamente la clase de degradación callada que esta casa
    no admite.
    """
    raw = os.environ.get(name)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _int(name: str, fallback: int) -> int:
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return fallback


def _float(name: str, fallback: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return fallback


def _encendido(name: str, por_omision: bool = True) -> bool:
    """Un interruptor del entorno. «no», «0», «false» u «off» lo apagan; «si», «1», «true» u «on» lo encienden.

    Lo demás -- vacío, ilegible -- deja el valor por omisión: un cambio que se
    pone detrás de un interruptor para poder volver atrás sin otra imagen no
    se apaga por una errata.
    """
    valor = os.environ.get(name, "").strip().lower()
    if valor in ("0", "no", "false", "off"):
        return False
    if valor in ("1", "si", "sí", "true", "on", "yes"):
        return True
    return por_omision


@dataclass(frozen=True, slots=True)
class Settings:
    upload_dir: Path = DEFAULT_ROOT / "uploads"
    output_dir: Path = DEFAULT_ROOT / "outputs"

    #: Documents processed concurrently. One OS process each, because a 400-page
    #: PDF is CPU-bound work and processes are the only way past the GIL.
    #: El mismo en todos los equipos (el operador, 2026-11-25: «la misma
    #: cantidad de procesos en todas las imágenes»): salía de los procesadores
    #: que Docker deja ver, y un equipo ofrecía «1, 2, 3» y otro hasta 11.
    document_workers: int = PROCESOS_POR_OMISION

    #: Threads inside a worker, fanning pages out across the OCR engine. Native
    #: code releases the GIL, so this scales without another process boundary.
    #: Es el tope de un documento solo: con varios a la vez el planificador
    #: reparte los hilos de la máquina entre ellos (ver `planificador.py`).
    page_workers: int = 8

    #: Cuántos documentos de carpeta se procesan a la vez, sumando todas las
    #: carpetas en marcha. Uno los ponía en fila y dejaba parados los demás
    #: procesos del pool: una carpeta de 103 PDF tardó 41 minutos con diez de
    #: once procesos sin trabajo. Por defecto, uno por cada cuatro hilos de la
    #: máquina -- tres en una de doce --, que deja hilos de OCR a cada uno.
    folder_documents: int = 0

    #: Cuántos PDF de una carpeta se verifican a la vez contra su constancia
    #: al recorrerla. Cada uno son unas cuantas lecturas del destino, y en el
    #: disco que Docker monta cada lectura tarda un milisegundo esperando, no
    #: trabajando: una tras otra, relanzar mil PDF ya entregados eran 16 s
    #: (2026-10-28). Uno lo deja en fila, como antes.
    verificar_a_la_vez: int = 8
    #: Cuántas entregas planas (la caja de correspondencia) escriben a la vez en
    #: el destino, entre todas las carpetas de este equipo; a una misma carpeta
    #: de NIC, siempre de una en una. Iban todas en fila: con un destino de red
    #: lento, ~20 s cada PDF y los ya leídos esperando 14-29 min (2026-11-25,
    #: siete PC sobre el Escritorio de un Windows). Uno lo deja en fila.
    entregas_a_la_vez: int = 4
    #: La ranura de la carpeta (``Planificador.ranuras``), sólo mientras el PDF
    #: se lee -- el trabajo de CPU --: tomarlo, bajarlo de la red, entregarlo,
    #: su constancia y su original van fuera de ella (H1, 2026-12-09). Eran de
    #: 2,5 a 8 s de red por PDF frente a 20-60 s de CPU: un 10-30 % de cada
    #: ranura ocioso y, con la red atascada, todas paradas. Apagado
    #: (``RESOLUTIONS_RANURA_SOLO_PARA_LEER=no``), la ranura envuelve todo el
    #: PDF, como antes.
    ranura_solo_para_leer: bool = True
    #: Con la ranura sólo para leer, cuántos PDF más que «Archivos en paralelo»
    #: se toman y se bajan por delante mientras los demás se leen o se
    #: entregan. Cada uno deja su copia en el disco local hasta entregarse: con
    #: poco disco libre no se adelanta ninguno, ni tras una racha de fallos.
    #: Cero, sin adelanto.
    adelanto_de_la_toma: int = 3
    #: En la entrega plana, la vigencia de un PDF no lee la constancia de sus
    #: actas ni la de su entrega de antes cuando el listado de la raíz del
    #: destino (``DestinoListado``) asegura que su carpeta no está (H2,
    #: 2026-12-09): eran idas y vueltas a la red en la toma que no podían
    #: encontrar nada. Apagado (``RESOLUTIONS_TOMA_CON_LO_LISTADO=no``), las
    #: tres, como antes.
    toma_con_lo_listado: bool = True
    #: La entrega de las demás habilidades -- actas, diplomas, Kingspan,
    #: historias --, cada una con el cerrojo de su carpeta espejo para lo que
    #: escribe y el de la corrida sólo para la memoria (H6, 2026-12-09): dos
    #: PDF de espejos distintos entregan a la vez; dos del mismo, en fila.
    #: Apagado (``RESOLUTIONS_ENTREGA_POR_ESPEJO=no``), de una en una con el de
    #: la corrida, como antes.
    entrega_por_espejo: bool = True

    #: Cuántas llamadas a la IA de pago a la vez, sumando todos los documentos.
    #: Con varios documentos en paralelo cada uno pide las suyas, y el
    #: proveedor contesta 429 si se le pisa: este tope común marca el paso.
    #: 24 desde el 2026-11-30: con 8, la corrida entera de la carpeta 13 de
    #: Medicina hacía unas 21 consultas por minuto y cada una esperaba turno,
    #: mientras la cuenta de Mistral admite 4.000 por minuto y 4 millones de
    #: tokens (cabeceras ``x-ratelimit-*``) y no dio ni un 429.
    ia_a_la_vez: int = 24

    #: La lectura probabilística de los manuscritos (2026-12-02): «apagada»;
    #: «sombra» -- cada dato del acta manuscrita lleva su porcentaje, su estado
    #: y sus alternativas en el informe, sin cambiar nada de lo que se entrega
    #: --; o «activa», cuando la medida lo respalde. Sin gasto: se arma con las
    #: lecturas que ya se pagan.
    certeza: str = "sombra"

    #: Cuántas veces más se intenta un documento cuyo fallo no dice nada del
    #: papel -- la red que se cayó, el proceso del pool que murió, un tiempo
    #: agotado -- (ver `reintentos.py`). Cero lo apaga.
    reintentos: int = 2
    #: Cuántos segundos se espera antes del segundo intento; el tercero espera
    #: el triple. Da tiempo a que vuelva la red sin dejar la carpeta parada.
    espera_de_reintento: float = 15.0
    #: Cuántos minutos puede pasar un documento sin avanzar una página antes de
    #: darlo por atascado: se le ordena parar y se marca fallido, y la carpeta
    #: sigue. Generoso a propósito: escribir trescientos PDF o esperar a la IA
    #: tampoco produce avisos. Cero lo apaga. Por debajo, cada espera entre
    #: hilos tiene su propio tope de quince minutos (``control.TOPE_SIN_NOVEDAD``).
    minutos_sin_avance: float = 20.0
    #: Cuántos documentos procesa cada proceso del pool antes de cambiarlo por
    #: uno nuevo (``max_tasks_per_child``). Apagado (cero) por omisión: es la
    #: pieza del pool con más historia de cuelgues en CPython, y un pool colgado
    #: deja la carpeta parada sin un error. Se enciende con
    #: RESOLUTIONS_DOCUMENTOS_POR_PROCESO si la memoria crece en corridas de días.
    documentos_por_proceso: int = 0
    #: Cuántos documentos seguidos pueden fallar en una carpeta antes de
    #: pausarla. Diez seguidos casi nunca son diez papeles malos: es la red,
    #: el disco o la cuenta del proveedor, y seguir quemaría la carpeta entera
    #: en minutos. No la detiene: la pausa, sigue de uno en uno y los fallidos
    #: vuelven al final (ver `folders.py`). Cero lo apaga.
    fallos_seguidos: int = 10
    #: Cuántos segundos dura la primera pausa; cada pausa seguida dobla la
    #: anterior, hasta quince minutos.
    pausa_tras_fallos: float = 60.0
    #: Cuántas vueltas más se dan, al final de la carpeta, a los documentos que
    #: fallaron por algo que no dice nada del papel. Cero lo apaga.
    vueltas_de_reintento: int = 1
    #: Cuántos minutos se espera a que vuelva la carpeta de origen -- la unidad
    #: de red que se desconectó -- antes de dar la corrida por fallida.
    minutos_de_espera_del_origen: float = 30.0
    #: Cuántos documentos terminados de una carpeta se guardan enteros en la
    #: pantalla. Los más viejos salen del registro -- su fila sigue en los
    #: inventarios, que la corrida guarda aparte -- para que una carpeta de
    #: veinte mil PDF no se quede con el informe de cada uno en memoria.
    trabajos_en_memoria: int = 300
    #: Si, tras entregar un documento de carpeta, se borran sus PDF de la
    #: carpeta de salidas. La copia buena está en el destino; la de salidas
    #: duplica el disco (un millón de páginas son cientos de GB) pero es la que
    #: usa el Archivo para descargar o corregir un archivo suelto. Apagado por
    #: omisión.
    liberar_salidas: bool = False

    #: Documents in flight before the API pushes back. Not a limit on how much
    #: can be processed -- the pool drains it steadily -- only on how much may be
    #: accepted and not yet started, since each waiting job holds its upload on
    #: disk. Raise it freely; the memory per queued job is a few kilobytes.
    queue_limit: int = 10_000

    ocr_language: str = "spa"
    mosaic_size: int = 12
    anthropic_api_key: str | None = None
    vision_model: str = "claude-sonnet-5"

    #: La otra llave que puede juzgar las costuras de una caja revuelta. Se usa
    #: sólo cuando no hay llave de Anthropic: Claude puede cachear el prompt, que
    #: en una caja se paga una vez por página, y Gemini no. Sin ninguna de las
    #: dos el sistema sigue separando todo lo que la estructura decida sola.
    gemini_api_key: str | None = None

    #: La tercera, y la última en preferencia. No cachea el prompt como Claude ni
    #: trae la capa gratuita de Gemini, así que se usa cuando es la llave que
    #: hay. Sin ninguna de las tres el sistema sigue separando todo lo que la
    #: estructura decida sola.
    mistral_api_key: str | None = None

    #: Cuánto cuesta una página del OCR de pago, para estimar el gasto de un
    #: trabajo. Opcional a propósito: el precio cambia, varía por cuenta y por
    #: moneda, y una cifra inventada aquí sería la única de la pantalla que no
    #: sale de una medida. Sin él se enseñan páginas y tokens, que sí se miden.
    precio_ocr_por_pagina: float | None = None

    #: Cuántas páginas facturadas como máximo puede gastar **un trabajo**.
    #:
    #: ``None`` es sin tope, que es lo que había y sigue siendo lo normal. Se
    #: pone cuando importa más no pasarse de una cifra que leerlo todo: una caja
    #: son cientos de páginas y el motor remoto cobra por cada una, de modo que
    #: sin tope la única señal de que un trabajo se comió el crédito llegaba
    #: cuando el proveedor contestaba "sin presupuesto" en mitad del libro
    #: siguiente.
    #:
    #: Alcanzarlo no cancela nada: el motor de pago deja de pedirse y lo que
    #: falte se lee con el local. En un libro de diplomas eso significa que los
    #: documentos salen igual -- el corte sale de medir tinta y no necesita OCR
    #: -- sólo que nombrados por su folio o su orden en vez de por su cédula.
    tope_paginas_ocr: int | None = None

    #: Cuántos tokens de chat -- de entrada y de salida, de todos los chats --
    #: como máximo puede gastar **un trabajo** (2026-11-28).
    #:
    #: ``None`` es sin tope, como el de páginas, que es lo que había. El OCR de
    #: pago tenía su tope y los chats no: el juez del nombre, el lector del acta
    #: de grado, el del sello… pagan por token y un libro de cientos de actas
    #: los llama cientos de veces. Pasado el tope no se pregunta más a ningún
    #: chat del resumidor de Mistral, lo que dependía de ellos queda como lo
    #: leyó el OCR y el informe lo avisa (``application/consumo.py``).
    tope_tokens_de_chat: int | None = None

    #: Uploads are streamed to disk in chunks and never held in memory, so this
    #: bounds disk use rather than RAM. Four gigabytes covers a full archive box
    #: scanned at 300 dpi; set it higher when the scanner disagrees.
    max_upload_bytes: int = 4 * 1024 * 1024 * 1024

    #: How often the idle janitor looks for scratch to reclaim. It does nothing
    #: at all unless the queue is empty and something has changed since the last
    #: pass, so this is a poll of one integer comparison in the common case.
    sweep_seconds: float = 30.0

    #: The durable record of every resolution PDF ever produced. It outlives the
    #: job registry, so clearing the screen never erases the history of the work.
    ledger_path: Path = DEFAULT_ROOT / "inventory.jsonl"

    #: Quién está dado de alta y con qué perfil. Junto al libro mayor y por el
    #: mismo motivo: es el otro dato que tiene que sobrevivir a limpiar la
    #: pantalla, a reiniciar el servicio y a borrar las salidas.
    users_path: Path = DEFAULT_ROOT / "usuarios.jsonl"

    #: El padrón de personas de la Universidad: nombre y cédula de lo que se lee
    #: a máquina y de lo que el operador corrige (2026-11-17). Junto a los
    #: usuarios y por lo mismo: tiene que sobrevivir a reiniciar y a borrar las
    #: salidas. Lo escribe el servicio y lo leen los trabajos.
    padron_path: Path = DEFAULT_ROOT / "padron.jsonl"
    #: Los nombres por confirmar de cada trabajo (2026-11-17): la Revisión de
    #: nombres sobrevive a reiniciar y a que la corrida saque de la memoria los
    #: trabajos viejos. Junto al padrón, por lo mismo.
    nombres_por_revisar_dir: Path = DEFAULT_ROOT / "nombres-por-revisar"
    #: Los RE que el agente decidió en cada trabajo, con dónde se entregó
    #: (2026-11-23): el operador los audita y los cambia aunque el bot se haya
    #: reiniciado.
    re_por_revisar_dir: Path = DEFAULT_ROOT / "re-por-revisar"
    #: La memoria de lecturas del agente que aprende (2026-11-28): cada dato que
    #: el operador corrige o confirma, con lo que se había leído y su recorte.
    #: Junto al padrón y por lo mismo: tiene que sobrevivir a reiniciar y a
    #: borrar las salidas.
    memoria_de_lecturas_path: Path = DEFAULT_ROOT / "aprendizaje.sqlite3"
    #: El aprendizaje automático local (2026-11-28): las versiones de cada
    #: modelo, cuál está activa y su historial (``adapters/almacen_de_modelos``),
    #: y lo que cada trabajo deja para que aprendan -- el texto de unas hojas,
    #: los rasgos de cada costura -- (``adapters/muestras_para_aprender``).
    #: Junto al padrón y por lo mismo.
    modelos_dir: Path = DEFAULT_ROOT / "modelos"
    muestras_para_aprender_path: Path = DEFAULT_ROOT / "muestras_para_aprender.sqlite3"
    #: Si al cerrar cada corrida se entrenan los modelos. El operador lo eligió
    #: así, y el servicio lo enciende al leer el entorno (``from_env``);
    #: ``RESOLUTIONS_APRENDER_AL_CERRAR=0`` lo apaga sin tocar el código. Unos
    #: ajustes hechos a mano -- los de las pruebas -- no entrenan: un hilo de
    #: fondo escribiendo en la carpeta de datos de la máquina no es lo que pide
    #: una prueba de la corrida de carpetas.
    aprender_al_cerrar: bool = False

    #: La plantilla oficial del FUID. Vacío significa la que viaja con el
    #: programa; se pone una ruta cuando la Universidad publique otra versión
    #: del formato y no se quiera esperar a un despliegue.
    fuid_template: str | None = None

    #: Datos de ubicación física que el PDF no puede saber y que se repiten en
    #: todas las filas de un lote. Lo que no se conoce va como N/A, que es lo
    #: que manda el instructivo del formato.
    #:
    #: La caja la dice la ruta del PDF en una corrida de carpeta («3220\\UPD…»).
    #: RESOLUTIONS_FUID_CAJA la fija para todo, cuando el archivo llega suelto.
    #: Valía «3269» por omisión, y esa caja de diplomas se colaba en todas.
    fuid_caja: str = ""
    fuid_otro: str = "N/A"
    fuid_codigo_trd: str = "N/A"
    fuid_oficina: str | None = None

    def __post_init__(self) -> None:
        # Cero es «lo que aguante la máquina»: uno por cada cuatro hilos, sin
        # pasar de los procesos del pool, que son quienes de verdad los leen.
        if self.folder_documents <= 0:
            # Lo mismo en todos los equipos, como los procesos (2026-11-25).
            por_defecto = max(1, min(self.document_workers, EN_PARALELO_POR_OMISION))
            object.__setattr__(self, "folder_documents", por_defecto)
        else:
            object.__setattr__(
                self, "folder_documents", min(self.folder_documents, self.document_workers)
            )
        object.__setattr__(self, "ia_a_la_vez", max(1, self.ia_a_la_vez))
        modo = (self.certeza or "").strip().lower()
        object.__setattr__(self, "certeza", modo if modo in MODOS_DE_LA_CERTEZA else "sombra")

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            upload_dir=Path(os.environ.get("RESOLUTIONS_UPLOAD_DIR", DEFAULT_ROOT / "uploads")),
            output_dir=Path(os.environ.get("RESOLUTIONS_OUTPUT_DIR", DEFAULT_ROOT / "outputs")),
            document_workers=_int("RESOLUTIONS_DOCUMENT_WORKERS", PROCESOS_POR_OMISION),
            page_workers=_int("RESOLUTIONS_PAGE_WORKERS", 8),
            folder_documents=_int("RESOLUTIONS_FOLDER_DOCUMENTS", 0),
            verificar_a_la_vez=_int("RESOLUTIONS_VERIFICAR_A_LA_VEZ", 8),
            entregas_a_la_vez=_int("RESOLUTIONS_ENTREGAS_A_LA_VEZ", 4),
            ranura_solo_para_leer=_encendido("RESOLUTIONS_RANURA_SOLO_PARA_LEER"),
            adelanto_de_la_toma=_int("RESOLUTIONS_ADELANTO_DE_LA_TOMA", 3),
            toma_con_lo_listado=_encendido("RESOLUTIONS_TOMA_CON_LO_LISTADO"),
            entrega_por_espejo=_encendido("RESOLUTIONS_ENTREGA_POR_ESPEJO"),
            ia_a_la_vez=_int("RESOLUTIONS_IA_A_LA_VEZ", 24),
            certeza=os.environ.get("RESOLUTIONS_CERTEZA", "sombra"),
            queue_limit=_int("RESOLUTIONS_QUEUE_LIMIT", 10_000),
            reintentos=_int("RESOLUTIONS_REINTENTOS", 2),
            espera_de_reintento=_float("RESOLUTIONS_ESPERA_REINTENTO", 15.0),
            minutos_sin_avance=_float("RESOLUTIONS_MINUTOS_SIN_AVANCE", 20.0),
            documentos_por_proceso=_int("RESOLUTIONS_DOCUMENTOS_POR_PROCESO", 0),
            fallos_seguidos=_int("RESOLUTIONS_FALLOS_SEGUIDOS", 10),
            pausa_tras_fallos=_float("RESOLUTIONS_PAUSA_TRAS_FALLOS", 60.0),
            vueltas_de_reintento=_int("RESOLUTIONS_VUELTAS_DE_REINTENTO", 1),
            minutos_de_espera_del_origen=_float("RESOLUTIONS_ESPERA_DEL_ORIGEN", 30.0),
            trabajos_en_memoria=_int("RESOLUTIONS_TRABAJOS_EN_MEMORIA", 300),
            liberar_salidas=os.environ.get("RESOLUTIONS_LIBERAR_SALIDAS", "").strip().lower()
            in ("1", "si", "sí", "true", "yes"),
            ocr_language=os.environ.get("RESOLUTIONS_OCR_LANG", "spa"),
            mosaic_size=_int("RESOLUTIONS_MOSAIC_SIZE", 12),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
            vision_model=os.environ.get("RESOLUTIONS_VISION_MODEL", "claude-sonnet-5"),
            gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
            mistral_api_key=os.environ.get("MISTRAL_API_KEY") or None,
            precio_ocr_por_pagina=_float_opcional("RESOLUTIONS_PRECIO_OCR_POR_PAGINA"),
            tope_paginas_ocr=_int_opcional("RESOLUTIONS_TOPE_PAGINAS_OCR"),
            tope_tokens_de_chat=_int_opcional("RESOLUTIONS_TOPE_TOKENS_DE_CHAT"),
            max_upload_bytes=_int("RESOLUTIONS_MAX_UPLOAD_BYTES", 4 * 1024 * 1024 * 1024),
            ledger_path=Path(
                os.environ.get("RESOLUTIONS_LEDGER", DEFAULT_ROOT / "inventory.jsonl")
            ),
            users_path=Path(
                os.environ.get("RESOLUTIONS_USERS", DEFAULT_ROOT / "usuarios.jsonl")
            ),
            padron_path=Path(os.environ.get("RESOLUTIONS_PADRON", DEFAULT_ROOT / "padron.jsonl")),
            nombres_por_revisar_dir=Path(
                os.environ.get("RESOLUTIONS_NOMBRES_POR_REVISAR", DEFAULT_ROOT / "nombres-por-revisar")
            ),
            re_por_revisar_dir=Path(os.environ.get("RESOLUTIONS_RE_POR_REVISAR", DEFAULT_ROOT / "re-por-revisar")),
            memoria_de_lecturas_path=Path(
                os.environ.get("RESOLUTIONS_MEMORIA_DE_LECTURAS", DEFAULT_ROOT / "aprendizaje.sqlite3")
            ),
            modelos_dir=Path(os.environ.get("RESOLUTIONS_MODELOS", DEFAULT_ROOT / "modelos")),
            muestras_para_aprender_path=Path(
                os.environ.get("RESOLUTIONS_MUESTRAS_PARA_APRENDER", DEFAULT_ROOT / "muestras_para_aprender.sqlite3")
            ),
            aprender_al_cerrar=os.environ.get("RESOLUTIONS_APRENDER_AL_CERRAR", "1").strip().lower()
            not in ("0", "no", "false"),
            sweep_seconds=_float("RESOLUTIONS_SWEEP_SECONDS", 30.0),
            fuid_template=os.environ.get("RESOLUTIONS_FUID_TEMPLATE") or None,
            fuid_caja=os.environ.get("RESOLUTIONS_FUID_CAJA", ""),
            fuid_otro=os.environ.get("RESOLUTIONS_FUID_OTRO", "N/A"),
            fuid_codigo_trd=os.environ.get("RESOLUTIONS_FUID_TRD", "N/A"),
            fuid_oficina=os.environ.get("RESOLUTIONS_FUID_OFICINA") or None,
        )

    def ensure_directories(self) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.users_path.parent.mkdir(parents=True, exist_ok=True)
        self.padron_path.parent.mkdir(parents=True, exist_ok=True)
        self.nombres_por_revisar_dir.mkdir(parents=True, exist_ok=True)
        self.re_por_revisar_dir.mkdir(parents=True, exist_ok=True)
        self.memoria_de_lecturas_path.parent.mkdir(parents=True, exist_ok=True)
        self.modelos_dir.mkdir(parents=True, exist_ok=True)

    def as_worker_payload(self) -> dict[str, object]:
        """Only what a worker process needs, and nothing that cannot be pickled."""
        return {
            "output_dir": str(self.output_dir),
            "page_workers": self.page_workers,
            "ocr_language": self.ocr_language,
            "mosaic_size": self.mosaic_size,
            "anthropic_api_key": self.anthropic_api_key,
            "vision_model": self.vision_model,
            "gemini_api_key": self.gemini_api_key,
            "mistral_api_key": self.mistral_api_key,
            "precio_ocr_por_pagina": self.precio_ocr_por_pagina,
            "tope_paginas_ocr": self.tope_paginas_ocr,
            "tope_tokens_de_chat": self.tope_tokens_de_chat,
            "fuid_template": self.fuid_template,
            "fuid_caja": self.fuid_caja,
            "fuid_otro": self.fuid_otro,
            "fuid_codigo_trd": self.fuid_codigo_trd,
            "fuid_oficina": self.fuid_oficina,
            "padron_path": str(self.padron_path),
            # Los modelos adoptados que usa el trabajo (2026-11-28): sólo se leen.
            "modelos_dir": str(self.modelos_dir),
            # La lectura probabilística de los manuscritos (2026-12-02).
            "certeza": self.certeza,
        }
