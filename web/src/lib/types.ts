import type { LecturaChoice } from './lectura';
import type { OracleChoice } from './oracles';

export type JobState = 'queued' | 'running' | 'paused' | 'done' | 'failed' | 'cancelled';

export interface Group {
  code: string;
  title: string | null;
  pages: number[];
  size: number;
  /**
   * Qué clase de papel resultó ser, con el nombre del catálogo del archivo.
   * Sólo lo traen los documentos cortados de una caja, y vale "DOCUMENTO"
   * cuando el papel no dijo qué era: sin tipo es mejor que con el de al lado.
   */
  type?: string | null;
  /**
   * La fecha más reciente escrita en el documento, en ISO. Es la que lo fecha
   * -- la fecha extrema final del FUID -- y se lee de sus páginas, porque
   * estos papeles son escaneos y no traen metadatos.
   */
  fecha?: string | null;
}

export interface Repair {
  page: number;
  observed: string;
  applied: string;
  distance: number;
}

export interface ReviewItem {
  page: number;
  reason: string;
  /** Los candidatos de un RE por confirmar (2026-11-18), con su porqué. */
  candidatos?: CandidatoDelRe[];
  /** Lo que hizo el agente con el aviso (2026-11-23): ya no espera a nadie. */
  resuelto?: { accion: string; conclusion: string };
}

/** Un RE que la máquina propone y no pone: lo confirma el operador. */
export interface CandidatoDelRe {
  valor: string;
  motivo: string;
  pagina: number | null;
}

export interface InventoryItem {
  file_name: string;
  code: string;
  title: string | null;
  /** El tipo documental con el nombre del catálogo («ACTA DE CONSEJO», …). */
  type?: string | null;
  page_count: number;
  first_page: number;
  last_page: number;
  page_numbers: number[];
}

export interface Inventory {
  source_document: string;
  source_pages: number;
  generated_files: number;
  pages_accounted_for: number;
  items: InventoryItem[];
  quarantine_pages: number[];
  review_pages: number[];
}

export type DocumentTypeId = 'resolucion' | 'diploma' | 'matricula' | 'desconocido';

export interface Stats {
  by_provenance: Record<string, number>;
  escalated: number;
  vision_requests: number;
  resolved_by_context: number;
  vision_page_ratio: number;
  failed_pages: Record<string, string>;
  /** Páginas que declaran un número y se releyeron con OCR para contrastarlas. */
  verified?: number;
  /** Página → las dos lecturas que no coincidieron. */
  disagreements?: Record<string, string>;
  /** Qué resultó ser el documento, decidido sobre lo que se leyó de él. */
  document_type?: DocumentTypeId;
  type_confidence?: number;
  /**
   * Las caras que no hizo falta leer porque pertenecen a la hoja anterior.
   *
   * Opcional porque sólo la produce la ruta de los libros de registro, y
   * porque un informe guardado por una versión anterior no la trae.
   */
  no_leidas?: number[];
}

/** Una cosa que no cuadra en la lectura, con el sitio exacto donde no cuadra. */
export interface Issue {
  field: string;
  reason: string;
  severity: 'error' | 'aviso';
  page: number | null;
  observed: string | null;
}

/** El recuento de la comprobación, para no tener que contar en la pantalla. */
export interface Validation {
  total: number;
  errores: number;
  avisos: number;
  por_campo: Record<string, number>;
  paginas: number[];
}

/**
 * Lo que devuelve un trabajo terminado.
 *
 * Los tres tipos de documento producen el mismo informe, pero no todos llenan
 * las mismas casillas: un libro de folios no tiene cuarentena porque ninguna
 * página hereda de otra, y un inventario no escribe salidas. Por eso todo lo
 * que puede faltar se declara opcional -- lo era de hecho desde que existen los
 * libros de diplomas, y no decirlo hacía que la pantalla se rompiera al
 * terminar uno en vez de fallar al compilar.
 */
/**
 * Lo que el trabajo le pidió a los proveedores de pago, en sus unidades.
 *
 * El OCR cobra por página procesada -- es él quien lleva la cuenta, y es lo
 * que se anota --; los modelos de chat cobran por token. No se suman entre sí
 * porque no son la misma cosa ni cuestan lo mismo. El dinero sólo aparece si
 * el operador configuró un precio: una cifra inventada sería la única de la
 * pantalla que no sale de una medida.
 */
export interface Consumo {
  proveedores: Record<
    string,
    {
      peticiones: number;
      paginas_facturadas: number;
      tokens_entrada: number;
      tokens_salida: number;
      tokens_cache: number;
      rechazos: number;
      fallos: number;
    }
  >;
  peticiones: number;
  paginas_facturadas: number;
  tokens_entrada: number;
  tokens_salida: number;
  tokens_cache: number;
  tokens: number;
  rechazos: number;
  fallos: number;
  coste_estimado: number | null;
  moneda: string;
}

export interface Report {
  document: string;
  page_count: number;
  groups?: Group[];
  quarantine?: number[];
  repairs?: Repair[];
  review_queue?: ReviewItem[];
  /** Lo que el agente decidió del RE (2026-11-23), con su regla, su confianza y su auditor. */
  decisiones_del_agente?: DecisionDelAgente[];
  outputs?: string[];
  stats?: Stats;
  inventory?: Inventory | null;
  /** Qué resultó ser el documento. Ausente en los informes anteriores al tipo. */
  document_type?: DocumentTypeId;
  document_type_label?: string;
  type_confidence?: number;
  /** Cuántas filas tiene el inventario levantado, cuando se levantó uno. */
  records?: number;
  /** Presente en los informes nuevos; los guardados antes no lo traen. */
  task?: TaskKind;
  /**
   * Lo que el worker quiso decir del trabajo en una frase: que la caja se
   * agrupó por mes y cuántas páginas quedaron sin fecha, o que no encontró
   * ninguna y la entregó por documento. Estaba en el informe y no lo pintaba
   * ninguna pantalla.
   */
  notices?: string[];
  /** Qué se entregó como un archivo en una caja de correspondencia. */
  agrupar?: 'documento' | 'mes';
  validation?: Validation;
  issues?: Issue[];
  /** Nombre del FUID escrito, cuando la acción lo incluía. */
  fuid?: string;
  fuid_error?: string;
  /** El Excel sencillo que deja un acta de consejo, y su única fila. */
  inventario?: string;
  inventario_error?: string;
  inventario_actas?: FilaDeActa[];
  /** Las filas del FUID ya hechas (libros de diplomas, legajos de matrículas…). */
  filas_del_fuid?: FilaDelFuid[];
  /** El Índice Electrónico que dejó una caja de correspondencia, si lo dejó. */
  indice_electronico?: string;
  /** Por qué no se escribió el índice o la planilla; también va en `notices`. */
  indice_electronico_error?: string;
  planilla_error?: string;
  /** Si el libro de actas se dividió en un PDF por sesión. */
  dividido?: boolean;
  /** Las sesiones del libro, con sus páginas y las piezas que traen. */
  sesiones?: {
    orden: number;
    nombre: string;
    desde: number;
    hasta: number;
    piezas: { tipo: string; nombre: string; desde: number; hasta: number }[];
  }[];
  /** Lo que costó producir este documento. Ausente en los informes anteriores. */
  consumo?: Consumo | null;
  /** Lo que hizo el agente revisor con cada costura (2026-11-05). Ausente en los anteriores. */
  revision_de_cortes?: RevisionDeCortes | null;
  /** Cada PDF escrito, vuelto a abrir y casado hoja por hoja con el original. */
  comprobacion_de_la_entrega?: ComprobacionDeLaEntrega | null;
  /** Los datos de cada documento contra lo que espera su habilidad (2026-11-06). */
  integridad_de_los_datos?: IntegridadDeLosDatos | null;
  /** La fecha inicial y la final de cada documento contra su papel (2026-11-10). */
  revision_de_fechas?: RevisionDeFechas | null;
  /** El nombre de cada persona contra su renglón (2026-11-17). */
  revision_de_nombres?: RevisionDeNombres | null;
}

/**
 * Lo que el revisor de nombres decidió de las personas de un trabajo (lo pidió
 * el operador el 2026-11-17: las herramientas de las fechas, también para los
 * nombres). Las claves son las del servicio (`revisor_de_nombres.anotar_en_el_informe`).
 */
export interface RevisionDeNombres {
  revisados: number;
  confirmado: number;
  corregido: number;
  'a revisión': number;
  'sin dato': number;
  preguntadas_a_la_ia: number;
  /** Sólo lo corregido y lo que va a Revisión. */
  detalle: {
    documento: string;
    pagina: number | null;
    estado: 'corregido' | 'a revisión';
    nombre: string | null;
    leido: string | null;
    motivo?: string;
  }[];
}

/**
 * Lo que el revisor de fechas decidió de los documentos de un trabajo (lo pidió
 * el operador el 2026-11-10: «estar muy seguro de cada fecha en cada documento»).
 * Las claves son las del servicio (`revisor_de_fechas.anotar_en_el_informe`).
 */
export interface RevisionDeFechas {
  revisados: number;
  confirmada: number;
  corregida: number;
  'a revisión': number;
  'sin dato': number;
  preguntadas_a_la_ia: number;
  /** Sólo lo corregido y lo que va a revisión, con su nota. */
  detalle: { documento: string; pagina: number | null; estado: 'corregida' | 'a revisión'; nota: string }[];
}

/** Las fechas de los documentos de una corrida, sumadas PDF a PDF (2026-11-10). */
export interface FechasDeLaCorrida {
  revisados: number;
  confirmadas: number;
  corregidas: number;
  a_revision: number;
  sin_dato: number;
  preguntadas_a_la_ia: number;
}

/** Los nombres de las personas de una corrida, sumados PDF a PDF (2026-11-17). */
export interface NombresDeLaCorrida {
  revisados: number;
  confirmados: number;
  corregidos: number;
  a_revision: number;
  sin_dato: number;
  preguntados_a_la_ia: number;
}

/** En cuántos documentos un dato está bien, para mirar o con error. */
export interface CuentasDeUnCampo {
  bien: number;
  dudas: number;
  errores: number;
  /** En blanco en el papel: el agente lo buscó otra vez y no está (2026-11-06). */
  en_blanco?: number;
}

/** Los datos de los documentos -- nombre, identificación, código, fechas --, contados. */
export interface CuentasDeLosDatos {
  documentos: number;
  completos: number;
  con_dudas: number;
  con_errores: number;
  /** Completos a los que alguna casilla les falta en el papel, verificado. */
  con_en_blanco?: number;
  por_campo: Record<string, CuentasDeUnCampo>;
}

/** Una cosa que no cuadra en los datos de un documento. */
export interface HallazgoDeDatos {
  documento: string;
  pagina?: number | null;
  campo: string;
  gravedad: 'error' | 'duda' | 'en blanco';
  texto: string;
}

/** Lo que dijo el agente de los datos de cada documento de un PDF. */
export interface IntegridadDeLosDatos extends CuentasDeLosDatos {
  estado: 'validado' | 'en revisión' | 'con errores';
  resumen: string;
  hallazgos: HallazgoDeDatos[];
  margen?: MargenDeLaCorrida;
}

/** Cómo quedó un PDF a ojos del agente revisor. */
export type EstadoDelRevisor = 'validado' | 'corregido' | 'en revisión' | 'no corrió';

/** Una costura -- dos hojas seguidas del original -- que salió del margen de error. */
export interface CosturaFuera {
  izq: number;
  der: number;
  /** Lo que había hecho el bot con esas dos hojas. */
  decision: 'corte' | 'union';
  /** Cuánto se fiaba el agente de lo que hizo el bot, de 0 a 1. */
  confianza: number;
  /** «confirmada»: la IA le dio la razón al bot. */
  resultado: 'corregida' | 'confirmada' | 'revision';
  motivo: string;
}

/** Una corrección del agente: qué hojas movió, de dónde a dónde y por qué. */
export interface MovimientoDelRevisor {
  paginas: number[];
  desde: number[];
  /** Las hojas del documento al que fueron; `null` si abrieron el suyo. */
  hacia: number[] | null;
  /** «dos pruebas del papel» o «la IA». */
  por: string;
  motivo: string;
  costura?: [number, number] | null;
}

/**
 * El agente revisor de un PDF (lo pidió el operador el 2026-11-05): cada costura
 * dentro del margen de error se valida, dos pruebas del papel corrigen, y lo de
 * fuera lo decide la IA o va a revisión.
 */
export interface RevisionDeCortes {
  estado: EstadoDelRevisor;
  resumen: string | null;
  costuras?: number;
  dentro_del_margen?: number;
  preguntadas_a_la_ia?: number;
  confirmadas_por_la_ia?: number;
  ia_no_respondio?: boolean;
  releidas?: number[];
  movimientos?: MovimientoDelRevisor[];
  en_revision?: ReviewItem[];
  /** Los PDF que salen, con sus hojas y su estado. */
  documentos?: { paginas: number[]; estado: EstadoDelRevisor }[];
  /** Sólo las costuras que salieron del margen; las demás se validaron. */
  fuera_del_margen?: CosturaFuera[];
  /** El perfil de la habilidad con cuyos patrones se revisó (`perfiles_de_revision`). */
  perfil?: PerfilDeRevision;
}

/** Los patrones de una habilidad, del registro central con que revisan el agente y la auditoría. */
export interface PerfilDeRevision {
  clave: string;
  nombre: string;
  una_persona_por_pdf: boolean;
  /** Si el agente corrige al procesar; si no, señala. */
  corrige: boolean;
  margen_aceptable: number;
  /** Los datos que espera de cada documento: «nombre», «identificacion», «codigo», «fechas». */
  datos?: string[];
}

export interface ComprobacionDeLaEntrega {
  comprobada: boolean;
  archivos?: number;
  hojas?: number;
  problemas: { archivo?: string; pagina?: number | null; texto: string }[];
  resumen: string;
}

/** Lo que el agente revisor lleva hecho en una corrida de carpeta. */
export interface AgenteDeLaCorrida {
  pdf: number;
  validados: number;
  corregidos: number;
  en_revision: number;
  sin_revisar: number;
  costuras: number;
  dentro_del_margen: number;
  preguntadas_a_la_ia: number;
  confirmadas_por_la_ia: number;
  correcciones: number;
  hojas_comprobadas: number;
  problemas_de_entrega: number;
  /** Los datos de cada documento de la corrida (2026-11-06). Ausente en las anteriores. */
  datos?: CuentasDeLosDatos;
  /** Las fechas de cada documento de la corrida (2026-11-10). Ausente en las anteriores. */
  fechas?: FechasDeLaCorrida;
  /** Los nombres de cada persona de la corrida (2026-11-17). Ausente en las anteriores. */
  nombres?: NombresDeLaCorrida;
  /** Lo último que corrigió, mandó a revisión o no cuadró en el disco; lo más nuevo primero. */
  sucesos: { pdf: string; estado: EstadoDelSuceso; texto: string }[];
}

/** Lo que cuenta un suceso del registro en vivo del agente. */
export type EstadoDelSuceso =
  | EstadoDelRevisor
  | 'problema'
  | 'datos'
  | 'fecha corregida'
  | 'fecha a revisión'
  | 'nombre corregido'
  | 'nombre a revisión';

/** Una fila del inventario de actas de consejo: lo que se ve de cada PDF. */
export interface FilaDeActa {
  archivo: string;
  acta: string;
  fecha: string;
  folio_inicial: number | string;
  folio_final: number | string;
  folios: number;
  resumen: string;
  observaciones: string;
  /** La carpeta (UPD) del PDF, cuando viene de una corrida de carpeta. */
  carpeta?: string;
  /** Qué páginas del PDF son esta acta: en un libro, sólo las suyas. */
  pagina_inicial?: number;
  pagina_final?: number;
  /** Las piezas de la sesión con sus páginas, en una línea. */
  piezas?: string;
  numero?: string;
  /** El tipo de la fila: «ACTA DE GRADO», «HISTORIA ACADEMICA»… */
  tipo?: string;
  /** La persona de la fila, en las habilidades que la traen (historias, actas de grado). */
  nombre?: string | null;
  cedula?: string | null;
  /** El PDF que se escribió para esta fila, si se dividió. */
  archivo_generado?: string | null;
  /** Cómo quedó el nombre de un estudiante y qué se leyó (2026-11-17). */
  revision_del_nombre?: RevisionDelNombre;
}

/**
 * Una fila del FUID ya hecha, como la deja el informe de un libro de diplomas o
 * de un legajo de matrículas. Sólo lo que lee la pantalla: el asunto, dónde
 * empieza y, si es de una persona, quién es y cómo se revisó su nombre.
 */
export interface FilaDelFuid {
  orden: number;
  asunto: string;
  folios?: number;
  notas?: string;
  pagina_inicial?: number | null;
  nombre?: string | null;
  revision_del_nombre?: RevisionDelNombre | null;
}

/**
 * Una persona por mirar de un trabajo que ya no está en memoria, como se guardó
 * en disco (`GET /api/nombres-por-revisar`, 2026-11-17): tras un reinicio, o
 * porque la corrida sacó de la memoria a los trabajos viejos.
 */
/** Una decisión del agente sobre el RE de un documento (2026-11-23). */
export interface DecisionDelAgente {
  page: number;
  paginas?: number[];
  valor: string | null;
  propuesto?: string;
  regla: string;
  confianza: string;
  por_que: string;
  auditor: string;
  opciones?: string[];
}

/** Un RE decidido por el agente en un trabajo que ya no está en memoria, como se guardó. */
export interface ReDecididoGuardado {
  job_id: string;
  documento: string;
  pagina: number;
  motivo: string;
  candidatos: CandidatoDelRe[];
  valor: string | null;
  archivo: string | null;
}

export interface NombreGuardado {
  job_id: string;
  documento: string;
  numero: number;
  fila: FilaConPersona;
}

/** Lo que la Revisión de nombres necesita de una fila, sea de actas o del FUID. */
export interface FilaConPersona {
  nombre?: string | null;
  pagina_inicial?: number | null;
  pagina_final?: number;
  revision_del_nombre?: RevisionDelNombre | null;
}

/**
 * Cómo quedó el nombre de un estudiante de historias académicas: lo que enseña
 * la Revisión de nombres para que una persona lo confirme o lo corrija.
 */
export interface RevisionDelNombre {
  /** «duda», «corregido» (por la IA), «confirmado», «padron», o lo que hizo el operador. */
  estado: string;
  pagina_de_la_ficha?: number;
  /** Lo que se leyó antes de votar y corregir. */
  leido?: string | null;
  /** Cada lectura del nombre: la página, el pie de las notas, el renglón, Observaciones. */
  lecturas?: string[];
  /** Lo que contestó la IA mirando el renglón. */
  de_la_ia?: string;
  /** Las personas parecidas del padrón de la Universidad. */
  padron?: string[];
}

/**
 * Los campos que la Revisión deja confirmar o corregir viendo su recorte
 * (2026-11-28, el agente que aprende, fase 1): lo que el operador enseña.
 * Son las claves del servicio; en pantalla se nombran en su lenguaje
 * (`rotuloDelCampo` en `datos.ts`).
 */
export type CampoDelDato = 'nombre' | 'cedula' | 'fecha' | 'numero' | 'folio' | 're';

/** Lo que leyó un lector de un dato: quién lo leyó y qué. */
export interface LecturaDelDato {
  motor: string;
  texto: string;
}

/**
 * Un dato que la máquina no aseguró, como lo da `GET /api/jobs/{id}/datos-por-revisar`
 * (2026-11-28). Con `n` y `campo` se pide su recorte y se confirma o corrige.
 */
export interface DatoPorRevisar {
  /** Su número en el trabajo: lo pone el servicio y la pantalla sólo lo devuelve. */
  n: number;
  campo: CampoDelDato;
  pagina: number | null;
  /** Lo que quedó leído; `null` si no se leyó nada. */
  leido: string | null;
  /** Cada lectura, con el lector que la dio. */
  lecturas: LecturaDelDato[];
  /** Lo que contestó la IA mirando el recorte, si se le preguntó. */
  ia: string | null;
  /** Otras formas posibles: las personas del padrón, los RE del trámite… */
  candidatos: string[];
  /** Por qué está aquí, en una frase. */
  motivo: string;
  /** El PDF en que quedó, si se escribió. */
  archivo: string | null;
  /** La seguridad del dato, de 0 a 1, de la lectura probabilística (2026-12-02); ausente en informes de antes. */
  seguridad?: number | null;
  /** Las otras lecturas posibles del dato, cada una con su seguridad. */
  alternativas?: { valor: string; probabilidad: number | null }[];
}

/** La respuesta entera de `GET /api/jobs/{id}/datos-por-revisar`. */
export interface DatosPorRevisar {
  datos: DatoPorRevisar[];
}

/** El cuerpo de `PUT /api/jobs/{id}/datos/{n}/{campo}`: el valor y si es una confirmación. */
export interface CorreccionDelDato {
  valor: string;
  confirmar: boolean;
}

/**
 * Lo que contesta el PUT de un dato. El contrato de la fase 1 no lo fija, así
 * que todo es opcional y la pantalla sólo lee los `avisos`, como con el nombre.
 */
export interface DatoGuardado {
  valor?: string;
  estado?: string;
  archivo?: string | null;
  avisos?: string[];
}

/** Lo que devuelve un trabajo de inventario, que no escribe ningún PDF. */
export interface InventoryReport {
  document: string;
  page_count: number;
  task: 'inventory';
  /** Qué resultó ser el documento, decidido por lo que está impreso en él. */
  document_type: 'resolucion' | 'diploma' | 'matricula' | 'desconocido';
  document_type_label: string;
  type_confidence: number;
  /** Cuántas filas tiene el inventario. */
  records: number;
  /** Nombre del Excel escrito, ausente si no se pudo escribir. */
  fuid?: string;
  fuid_error?: string;
  validation: Validation;
  issues: Issue[];
  incidents: string[];
}

/** Live state of one document while it is being processed. */
export interface Progress {
  stage:
    | 'queued'
    | 'analysing'
    | 'identifying'
    | 'verifying'
    | 'grouping'
    | 'assembling'
    | 'inventorying'
    | 'delivering'
    | 'done'
    | 'failed';
  page_count: number;
  pages_done: number;
  failed_pages: number;
  by_provenance: Record<string, number>;
  /**
   * Por qué hay que mirar cada página marcada, indexado por número de página.
   *
   * Una página marcada casi nunca es una página ilegible: es una que se leyó y
   * cuyo contenido no se sostiene -- el folio del encabezado que no coincide
   * con el del pie, un nombre que no se pudo aislar. Sin este motivo la
   * pantalla sólo puede decir que algo pasa, y quien mira tiene que abrir el
   * documento para averiguar qué.
   *
   * Ausente en cualquier servicio anterior a que esto existiera.
   */
  review?: Record<string, string>;
  /** Lo gastado hasta ahora con los proveedores de pago, según el último aviso del worker. */
  consumo?: Consumo | null;
  /** One character per page: . pending, t text, h header OCR, f full OCR, v model, x needs review. */
  ribbon: string;
  percent: number;
  pages_per_second: number;
  elapsed_seconds: number;
  /**
   * Qué está haciendo ahora mismo, en palabras.
   *
   * La etapa sola dice lo mismo en el archivo 1 que en el 287. Esto dice cuál,
   * y es lo que convierte "Escribiendo los PDF" en una frase que responde a
   * "¿por qué tarda?". Ausente en cualquier servicio anterior a que existiera.
   */
  detail?: string | null;
  /** Cuánto lleva hecho la etapa actual y de cuánto. No siempre son páginas. */
  stage_done?: number;
  stage_total?: number;
  /** Cuánto lleva en la etapa actual. Es la cifra que explica una espera. */
  stage_elapsed_seconds?: number;
  /** Cuánto hace que no llega noticia del worker. */
  silent_seconds?: number;
  /** Salud operativa del trabajo: ok, slow, stalled, warning, done, failed. */
  health?: 'ok' | 'slow' | 'stalled' | 'warning' | 'done' | 'failed';
  /** Avisos relevantes para el operador, sin forzar un fallo del documento. */
  warnings?: string[];
  /**
   * Mientras su PDF se baja de la red, cómo va (el operador, 2026-11-09).
   * `null` en cuanto termina, y ausente si no viene de la red o con un
   * servicio anterior.
   */
  descarga?: DescargaDeRed | null;
}

/**
 * Lo que se le pidió al sistema que hiciera con el documento.
 *
 * `split` parte el PDF en uno por unidad documental, que es lo que hacía
 * siempre. `inventory` sólo lo lee y levanta su FUID, dejando el original
 * entero: es la única opción para un libro empastado, que no se desencuaderna.
 * `both` hace las dos cosas sobre una sola lectura.
 *
 * `inventory_file` también deja el original entero, pero la unidad documental
 * es el archivo: sale una sola fila con su asunto, sus fechas extremas y sus
 * folios. Se distingue de `inventory` en eso -- aquél saca una fila por registro
 * de dentro del libro -- y es lo que se usa cuando el PDF ya es un documento.
 */
export type TaskKind = 'split' | 'inventory' | 'both' | 'segment' | 'inventory_file';

export interface Job {
  id: string;
  /** Set on the frame that announces the job was cleared from the workspace. */
  deleted?: boolean;
  batch_id: string | null;
  filename: string;
  /** Size of the source PDF, recorded at intake. */
  bytes: number;
  /** Who was at the console. Attribution, never authorisation. */
  operator: string | null;
  /** Qué se pidió hacer con él. Decidido al cargarlo. */
  task: TaskKind;
  /** A qué modelo se le pidió juzgar los bordes dudosos de esta caja. */
  oracle?: OracleChoice;
  lectura?: LecturaChoice;
  /** La carpeta local o el lote del que salió. Nulo si se cargó suelto. */
  origen?: Origen | null;
  state: JobState;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  report: Report | null;
  progress: Progress;
}

export interface Batch {
  id: string;
  name: string;
  created_at: string;
  documents: number;
  done: number;
  failed: number;
  running: number;
  paused: number;
  cancelled: number;
  queued: number;
  pages_total: number;
  pages_done: number;
  bytes_total: number;
  percent: number;
  resolutions: number;
  review_items: number;
  job_ids: string[];
}

/** One generated resolution PDF, as the durable inventory recorded it. */
export interface InventoryRow {
  recorded_at: string;
  source_document: string;
  code: string;
  title: string | null;
  /**
   * Qué clase de papel es, con el nombre del catálogo del archivo. Lo pone la
   * clasificación, que corre después del corte; nulo cuando nadie lo
   * reconoció, y nulo a propósito -- sin tipo es mejor que con el de al lado.
   */
  type?: string | null;
  /** La fecha del documento, leída de sus páginas. */
  fecha?: string | null;
  file_name: string;
  page_count: number;
  first_page: number;
  last_page: number;
  pages: string;
  /** Cuáles de esas páginas entraron como anexo, en rangos: "4-7". */
  attachments?: string;
  job_id: string;
  operator: string | null;
}

export interface InventorySummary {
  resolutions: number;
  documents: number;
  codes: number;
  pages: number;
}

export interface InventoryPage {
  rows: InventoryRow[];
  total: number;
  offset: number;
  limit: number;
  summary: InventorySummary;
}

export type RunState =
  | 'scanning'
  | 'processing'
  | 'watching'
  /** En pausa tras una racha de fallos, o esperando a que vuelva el origen: retoma sola. */
  | 'recovering'
  | 'done'
  | 'stopped'
  | 'failed';
export type SourceDisposition = 'leave' | 'move' | 'delete';

/**
 * Qué hacer con lo que ya está en el destino, en una carpeta de libros de
 * diplomas: procesar todo, retomar sólo lo que falta, o sólo revisarlo.
 */
export type RetomarChoice = 'no' | 'faltantes' | 'revisar' | 'todo';

/** Lo que hay de un PDF de origen en el destino, contado página a página. */
export interface ConciliacionDeLibro {
  estado: 'sin procesar' | 'incompleto' | 'completo';
  paginas_del_origen: number;
  entregadas: number;
  faltantes: number;
  /** «1-206, 210». */
  faltantes_rangos: string;
  repetidas: string;
  archivos: number;
  ajenos: string[];
  sin_partir: { archivo: string; paginas: number }[];
}

/** Un PDF de una carpeta retomada: qué había, qué se hizo y cómo quedó. */
export interface ControlDeLibro {
  pdf: string;
  carpeta: string;
  antes: ConciliacionDeLibro | null;
  accion: string;
  despues: ConciliacionDeLibro | null;
  observaciones: string;
}

/** One generated PDF copied into the destination folder. */
export interface Delivery {
  file_name: string;
  source_document: string;
  destination: string;
  at: string;
}

/** A local source folder being drained into a local destination folder. */
export interface FolderRun {
  kind: 'folder_run';
  id: string;
  source: string;
  destination: string;
  disposition: SourceDisposition;
  watch: boolean;
  /** Qué se le pidió hacer a cada documento de la carpeta. */
  task?: TaskKind;
  /** Y a qué modelo se le preguntó por los bordes dudosos. */
  oracle?: OracleChoice;
  lectura?: LecturaChoice;
  operator: string | null;
  state: RunState;
  started_at: string;
  finished_at: string | null;
  error: string | null;
  /** Los primeros de la cola, no todos: una carpeta real trae catorce mil. */
  queue: string[];
  /** Cuántos esperan de verdad, contados en el servicio. */
  queued?: number;
  current: string | null;
  current_job_id: string | null;
  /**
   * Todos los que se procesan ahora, en el orden en que se tomaron: la carpeta
   * lleva varios a la vez. Ausente en un servicio anterior, que sólo daba
   * `current`.
   */
  en_curso?: { job_id: string; nombre: string }[];
  /**
   * Los PDF que se bajan de la red antes de tener trabajo -- al retomar se baja
   * primero para ver qué falta en el destino --, con cómo va su descarga. Los
   * que ya tienen trabajo lo llevan en `progress.descarga`. Ausente en un
   * servicio anterior.
   */
  bajando?: { nombre: string; descarga: DescargaDeRed }[];
  /**
   * Los últimos documentos que la corrida creó, en el orden en que los tomó.
   * Sólo los últimos: con veinte mil PDF mandarlos todos en cada aviso eran
   * cientos de KB. El total va en `job_count`.
   */
  job_ids: string[];
  /** Cuántos documentos creó la corrida. Ausente en un servicio anterior. */
  job_count?: number;
  /**
   * Lo que sumaban los documentos que ya salieron del registro de la pantalla,
   * para que el panel de la carpeta no encoja sus cifras al sacarlos.
   */
  retirados?: {
    procedencias: Record<string, number>;
    revision: number;
    fallidas: number;
    consumo: Consumo | null;
  };
  /** Ya entregados por una corrida anterior sin constancia de entrega. */
  sin_constancia?: number;
  /** Los que tenían la entrega cortada o el origen cambiado y se rehicieron. */
  rehechos?: number;
  /** Los PDF cuya copia al destino no terminó (cuentan también como fallidos). */
  entregas_incompletas?: number;
  /** Lo que conviene saber de la corrida y no es el fallo de un documento. */
  avisos?: string[];
  /** Los que fallaron y salieron bien en una vuelta de reintento. */
  recuperados?: number;
  /** Los que fallaron y esperan la vuelta de reintento del final. */
  por_reintentar?: number;
  /** Cuántas veces se pausó por una racha de fallos. */
  pausas?: number;
  /** Cuántos PDF a la vez eligió el operador; ausente o null es el automático. */
  paralelo?: number | null;
  discovered: number;
  processed: number;
  bytes_total: number;
  pages_total: number;
  failed: number;
  delivered: number;
  resolutions: number;
  deliveries: Delivery[];
  /**
   * El inventario general de la carpeta, por su nombre, cuando ya está
   * escrito: el FUID FO-GD-008 «00.FUID GENERAL.xlsx» con las filas de todas
   * las habilidades (actas, graduados, estudiantes, resoluciones…) desde el
   * 2026-10-29; antes, el Excel de las actas de consejo.
   */
  inventario?: string | null;
  /** Dónde quedó, en el disco del servicio. */
  inventario_ruta?: string | null;
  /** Cuántas filas lleva. */
  inventario_filas?: number;
  /**
   * La oficina productora que lleva la cabecera de sus FUID: la que escribió
   * el operador o la que el servicio averiguó de la carpeta. Nula, la de la
   * plantilla.
   */
  oficina?: string | null;
  /** Por qué no se pudo escribir, si falló. */
  inventario_error?: string | null;
  /**
   * El control de calidad del inventario antes de entregarlo: filas completas,
   * completadas razonando con las vecinas y con algún dato que el papel no
   * trae o no deja leer, por dato. Ausente en un servicio anterior.
   */
  inventario_validacion?: {
    filas: number;
    completas: number;
    razonadas: number;
    pendientes: number;
    por_dato: Record<string, number>;
    /** Nombres que las lecturas de la hoja no confirmaron del todo. */
    nombres_dudosos?: number;
  } | null;
  /** Si la corrida retoma una entrega anterior. Ausente en un servicio anterior. */
  retomar?: RetomarChoice;
  /** Los PDF que ya estaban completos en el destino y no se volvieron a leer. */
  ya_entregados?: number;
  /** A cuántos minutos sin avance se da un documento por atascado. Ausente en un servicio anterior. */
  minutos_sin_avance?: number;
  /** Hasta cuántos archivos a la vez se pueden elegir en marcha. Ausente en un servicio anterior. */
  paralelo_maximo?: number;
  /** «00.CONTROL DE ENTREGA.xlsx», cuando ya se escribió. */
  control?: string | null;
  control_ruta?: string | null;
  /** «00.ANALISIS DE LA ENTREGA.xlsx», cuando ya se escribió. */
  analisis?: string | null;
  analisis_ruta?: string | null;
  controles?: ControlDeLibro[];
  /** Red o local, la velocidad medida y lo que falta (2026-11-05). Ausente en un servicio anterior. */
  red?: RedDeLaCorrida;
  /** Lo que el agente revisor lleva hecho; `null` hasta que revisa el primer PDF. */
  agente?: AgenteDeLaCorrida | null;
  /** La auditoría de cierre (2026-11-05): el origen contra el destino. */
  comparacion?: ComparacionDeLaEntrega | null;
  /** Y la muestra de 100 PDF revisada otra vez, mientras se hace y al terminar. */
  auditoria?: AuditoriaDeCierre | null;
  /** La garantía que produce el motor de garantía (paralelo a la auditoría). */
  garantia?: GarantiaDeLaCorrida | null;
  /** Cómo terminó por la auditoría: «Terminado», «Terminado con faltantes»… */
  etapa?: string | null;
  etapa_detalle?: string;
  /**
   * La corrida compartida con otros equipos sobre el mismo destino, dicha en
   * palabras (quién la empezó, qué equipo es este); null si este equipo va
   * solo. Ausente en un servicio anterior.
   */
  compartida?: string | null;
  /** El id de este equipo en la corrida compartida («DESARROLLADOR-fa12b8»). Ausente en un servicio anterior. */
  equipo?: string | null;
  /** Cuántos equipos laten en la corrida, este incluido. Ausente en un servicio anterior. */
  equipos_vivos?: number;
  /**
   * La orden de parar que cumple este equipo (2026-11-26): con «calma» termina
   * lo que está leyendo, lo entrega y se retira. Ausente en un servicio anterior.
   */
  parando?: OrdenDeParar | null;
  /** Quién la detuvo con una orden de parar, ya terminada. Ausente en un servicio anterior. */
  detenido_por?: string | null;
}

/**
 * Una orden de parar un equipo de la corrida compartida (2026-11-26), como la
 * deja el servicio en el destino. «calma»: termina lo que está leyendo, lo
 * entrega y se retira; «ya»: se detiene en el acto, como con «Detener».
 */
export interface OrdenDeParar {
  modo: 'calma' | 'ya';
  /** El id del equipo al que va. */
  para?: string | null;
  /** El id del equipo desde cuya pantalla se dio. */
  por?: string | null;
  /** Y el nombre de ese equipo («SIAR»). */
  equipo_que_ordena?: string | null;
  /** Quién la dio, si se identificó. */
  operador?: string | null;
  /** Cuándo, en ISO. */
  cuando?: string | null;
}

/** Un equipo que late sobre el destino de la corrida (`GET /api/folder-runs/{id}/equipos`). */
export interface EquipoDeLaCorrida {
  /** El nombre del PC y su arranque: «COORDINADORTIC-1e52b0». Dos arranques son dos ids. */
  id: string;
  /** El nombre del PC: «COORDINADORTIC». */
  equipo: string;
  version: string | null;
  misma_version: boolean;
  corrida: string | null;
  de_esta_corrida: boolean;
  /** Lo que dice su latido: «uniéndose», «procesando», «cerrando» o «terminado». */
  estado: string;
  vivo: boolean;
  /** Si es el equipo de esta pantalla. */
  este: boolean;
  hechos: number;
  en_curso: number;
  unido: string | null;
  escrito: string | null;
  /** Segundos desde que se le vio latir, con el reloj de este equipo. */
  quieto_hace: number | null;
  /** Su ritmo; null sin datos o con menos de 5 min en la corrida. */
  pdf_por_hora: number | null;
  /** La orden de parar que cumple, o null. */
  orden: OrdenDeParar | null;
  /** Si se le puede ordenar parar; si no, `por_que_no` lo dice en palabras. */
  se_puede_parar: boolean;
  por_que_no: string | null;
  /**
   * Si es el principal (2026-11-27): el primero en lanzar la corrida -- si
   * cae, el que lleva más tiempo en ella --, que escribe los Excel generales y
   * la cierra. Ausente en un servicio anterior.
   */
  principal?: boolean;
  /**
   * Los PDF que este equipo procesó y entregó, sin los que encontró ya
   * entregados. Ausente en un servicio anterior.
   */
  entregados?: number;
  /**
   * Lo que procesa ahora, en PDF por minuto: los últimos 10 min, o desde que se
   * unió si va menos; null en sus 2 primeros minutos. Ausente en un servicio
   * anterior.
   */
  pdf_por_minuto?: number | null;
  /**
   * Su promedio desde que se unió, en PDF por minuto y con su propio reloj;
   * null en sus 5 primeros minutos. Ausente en un servicio anterior.
   */
  pdf_por_minuto_promedio?: number | null;
  /** Lo que midió de sí mismo en su último latido; null si no midió. Ausente en un servicio anterior. */
  recursos?: RecursosDelEquipo | null;
}

/**
 * Lo que mide un equipo de sí mismo en cada latido (2026-11-27): la RAM, el
 * disco y la CPU, para ver si el principal es el que más tiene. Lo que no se
 * pudo medir llega en null.
 */
export interface RecursosDelEquipo {
  nucleos: number | null;
  /** El uso de la CPU, de 0 a 100. */
  cpu: number | null;
  /** La carga media del último minuto; null donde no se mide (Windows). */
  carga: number | null;
  /** Bytes de RAM en uso y en total: la que ve Docker, que es lo que el bot puede usar. */
  memoria_usada: number | null;
  memoria_total: number | null;
  /** Bytes libres y en total del disco medido. */
  disco_libre: number | null;
  disco_total: number | null;
  /** Qué disco se midió: «/equipo/c» (el C: del equipo) o la carpeta de datos. */
  disco: string | null;
}

/**
 * La velocidad de una corrida compartida, en PDF por minuto (2026-11-27). El
 * operador: «llevar un promedio de velocidad de procesamiento de archivos por
 * minuto contando los PC activos». Cada una con el total de los PC que ya la
 * tienen y lo que toca a cada uno; null si ninguno la tiene todavía.
 */
export interface VelocidadDeLaCorrida {
  /** Los vivos de esta corrida, sin los que terminaron. `pc` de cada cifra: entre cuántos se
   * repartió (los que ya tienen cifra); ausente en un servicio anterior. */
  pc_activos: number;
  /** La de ahora: los últimos 10 min de cada PC. */
  actual: { total: number | null; por_pc: number | null; pc?: number };
  /** La acumulada: lo que entregó cada PC desde que se unió. */
  acumulada: { total: number | null; por_pc: number | null; pc?: number };
}

/** Quién está conectado a la corrida compartida (2026-11-26), en el orden en que se enseña. */
export interface EquiposDeLaCorrida {
  /** Falso si la corrida va sola: entonces no trae equipos. */
  compartida: boolean;
  corrida: string | null;
  version: string | null;
  /** El id de este equipo; null si la corrida no es compartida. */
  este: string | null;
  activa: boolean;
  /**
   * El id del principal (2026-11-27); null si la corrida va sola o si ningún
   * vivo puede serlo. Ausente en un servicio anterior.
   */
  principal?: string | null;
  /** La velocidad de ahora y la acumulada. Ausente en un servicio anterior. */
  velocidad?: VelocidadDeLaCorrida;
  /**
   * «El principal SIAR (ad21be) tiene menos RAM (8 GB) que COORDINADORTIC (16
   * GB): conviene lanzar primero en el PC con más recursos.»; null si no hace
   * falta. Ausente en un servicio anterior.
   */
  aviso_de_recursos?: string | null;
  equipos: EquipoDeLaCorrida[];
}

/** Algo del origen o del destino que no cuadra, con su evidencia. */
export interface HallazgoDelCuadre {
  carpeta: string;
  motivo?: string;
  evidencia?: string;
}

/** El origen contra el destino, contado en el disco al cerrar la corrida. */
export interface ComparacionDeLaEntrega {
  entradas_origen: number;
  carpetas_origen: number;
  carpetas_destino: number;
  /** Las carpetas del origen que traen PDF, y cuántas los tienen todos entregados. */
  carpetas_con_pdf: number;
  carpetas_completas: number;
  pdf_origen: number;
  pdf_entregados: number;
  documentos_entregados: number;
  filas_del_indice: number;
  sin_pdf: HallazgoDelCuadre[];
  archivos_en_la_raiz: HallazgoDelCuadre[];
  sobran: HallazgoDelCuadre[];
  faltan: HallazgoDelCuadre[];
  pdf_sin_entregar: { pdf: string; motivo: string; intentado: boolean }[];
  registros_que_no_cuadran: { pdf: string; motivo: string }[];
  /** Los PDF entregados con dos o más sellos de RE distinto, y lo que hizo el agente (2026-11-12). */
  pdf_con_varios_sellos?: number;
  varios_sellos?: { pdf: string; archivo: string; sellos: string; estado: string }[];
  completa: boolean;
}

/** Un PDF de la muestra, abierto y revisado otra vez. */
export interface PdfAuditado {
  pdf: string;
  estado: 'bien' | 'error' | 'dudoso' | 'no se pudo auditar';
  hallazgos: string[];
  paginas: number;
  archivos: number;
  costuras: number;
  dentro_del_margen: number;
  preguntadas_a_la_ia: number;
  habilidad: string;
}

/** El error de la corrida medido en la muestra, y si está dentro del margen aceptable. */
export interface MargenDeLaCorrida {
  errores: number;
  revisados: number;
  tasa: number;
  desde: number;
  hasta: number;
  confianza: number;
  aceptable: number;
  dictamen: 'dentro del margen' | 'fuera del margen' | 'sin certeza';
  texto: string;
  texto_del_dictamen: string;
}

export interface MuestraAuditada {
  semilla: number;
  candidatos: number;
  revisados: number;
  bien: number;
  errores: number;
  dudosos: number;
  no_auditados: number;
  /** Si encontró errores y revisó otros 100. */
  ampliada: boolean;
  margen: MargenDeLaCorrida;
  /** La muestra partida por habilidad, cada una contra el margen de su perfil. */
  por_habilidad?: MargenDeUnaHabilidad[];
  /**
   * Qué se muestreó (2026-11-09): PDF cortados o, si la corrida sólo levantó
   * inventario, filas del inventario contra sus páginas. Ausente = PDF, que es
   * lo que traen las auditorías anteriores.
   */
  unidad?: UnidadDeLaMuestra;
  /** Sólo en filas: si la corrida se hizo con IA y por eso la IA juzgó lo dudoso. */
  con_ia?: boolean;
  /** Sólo en filas: cuántos datos dudosos se le preguntaron a la IA. */
  preguntadas_a_la_ia?: number;
  /** Sólo en filas y con IA: lo que costó, que no se suma al de la corrida. */
  consumo_ia?: ConsumoDeLaAuditoria;
  /** En filas, cada elemento es una fila: «carpeta/archivo.pdf · págs. 1-22 · acta 022». */
  pdfs: PdfAuditado[];
}

/** Lo que muestrea la auditoría: PDF cortados o filas del inventario. */
export type UnidadDeLaMuestra = 'pdf' | 'filas';

/** Lo que costó la IA de la auditoría: se paga por token. */
export interface ConsumoDeLaAuditoria {
  peticiones: number;
  tokens_entrada: number;
  tokens_salida: number;
  tokens: number;
  /** Las peticiones que la IA no contestó: una llave mala, una caída (2026-11-09). */
  fallos?: number;
}

/** Lo que la muestra dice de una habilidad, juzgada contra su propio margen aceptable. */
export interface MargenDeUnaHabilidad {
  clave: string;
  habilidad: string;
  revisados: number;
  bien: number;
  errores: number;
  dudosos: number;
  no_auditados: number;
  margen: MargenDeLaCorrida;
}

export interface AuditoriaDeCierre {
  estado: 'auditando' | 'hecha' | 'no se pudo';
  fase?: 'cuadre' | 'muestra';
  /** Durante la fase muestra: si se están revisando PDF o filas del inventario. */
  unidad?: UnidadDeLaMuestra;
  hechos?: number;
  total?: number;
  semilla?: number;
  ultimo?: PdfAuditado;
  muestra?: MuestraAuditada;
  error?: string;
}

/** La garantía que produce el motor de garantía: qué pasó por etapa. */
export interface GarantiaDeLaCorrida {
  /** PDF que la corrida descubrió en el origen. */
  descubiertos: number;
  /** PDF entregados con constancia vigente. */
  cerrados: number;
  /** PDF descubiertos que todavía no se tomaron. */
  pendientes: number;
  /** PDF en proceso al terminar la corrida. */
  en_curso: number;
  /** PDF que fallaron al procesarse. */
  fallidos: number;
  /** PDF que se retuvieron (no se entregaron). */
  retenidos: number;
  /** PDF que ya estaban entregados antes de esta corrida. */
  ya_entregados: number;
  /** Páginas totales en el origen. */
  paginas_del_origen: number;
  /** Páginas totales entregadas. */
  paginas_entregadas: number;
  /** Páginas totales retenidas. */
  paginas_retenidas: number;
  /** Carpetas del origen que no se pudieron leer. */
  carpetas_sin_leer: number;
  /** Hallazgos por etapa: etapa -> cantidad. */
  hallazgos: Record<string, number>;
  /** Últimos hallazgos: PDF, etapa, severidad (frena/retiene/anota), motivo. */
  ultimos_hallazgos: { pdf: string; etapa: string; severidad: 'frena' | 'retiene' | 'anota'; motivo: string }[];
  /** Dictamen global: 'en curso' | 'completa' | 'con faltantes' | 'con retenidos'. */
  dictamen: 'en curso' | 'completa' | 'con faltantes' | 'con retenidos';
  /** Si el motor dice que cuadra. */
  cuadra: boolean;
}

/** Un lado de la corrida -- el origen que se lee o el destino en que se escribe --. */
export interface LadoDeLaRed {
  /** `null` mientras no se ha mirado. */
  acceso: 'red' | 'local' | null;
  mb_s: number | null;
  /** «4,2 MB/s», ya escrito por el servicio; «—» si no se ha medido. */
  velocidad: string;
}

/**
 * Lo que la corrida sabe de la red: el operador pidió el 2026-11-05 que dijera si
 * va por red o por local, a qué velocidad real y cuánto podría demorar.
 */
export interface RedDeLaCorrida {
  origen: LadoDeLaRed;
  destino: LadoDeLaRed;
  /** La prueba del arranque: `estado` «midiendo» o «hecha», y lo que dio. */
  prueba: {
    estado?: 'midiendo' | 'hecha';
    lectura_mb_s?: number | null;
    escritura_mb_s?: number | null;
    lectura_error?: string;
    escritura_error?: string;
    muestra?: string;
  };
  /** Segundos que faltan, o `null` mientras no hay ritmo con qué estimar. */
  falta_s: number | null;
  /** «3 h 10 min», ya escrito; «—» si no se sabe. */
  falta: string;
  /** De lo que falta, cuánto es mover los PDF por la red. */
  red_s: number | null;
  falta_red: string;
  /** Si el origen aún se está recorriendo: pueden aparecer más PDF. */
  al_menos: boolean;
}

/**
 * Cómo va la descarga de un PDF de la red (`domain/ritmo.AvanceDeLaDescarga`).
 * Llega hasta cuatro veces por segundo mientras baja.
 */
export interface DescargaDeRed {
  /** «esperando» su turno de descarga (tres por servidor) o «bajando». */
  estado: 'esperando' | 'bajando';
  /** Lo ya copiado. */
  bytes: number;
  /** El tamaño del archivo en el origen; 0 si no se supo. */
  total: number;
  /** MB por segundo (MB = 1024²) en los últimos segundos; `null` hasta medir. */
  mb_s: number | null;
  /** «3,5 MB/s», ya escrito por el servicio como en la línea «Red» y el Excel; vacío hasta medir. */
  velocidad: string;
  /** Segundos que le faltan, o `null` si no se sabe. */
  falta_s: number | null;
  /** 1 la primera vez; más si la red se cortó y la copia volvió a empezar. */
  intento?: number;
}

/** One source document ever processed, folded back out of the ledger. */
export interface ProcessedDocument {
  job_id: string;
  source_document: string;
  processed_at: string;
  resolutions: number;
  pages: number;
  codes: string[];
  operator: string | null;
  /** Facts about the source document, recorded alongside its resolutions. */
  source_pages: number;
  bytes: number;
  review: number;
  /** Los tipos documentales que salieron de él. Ausente en servicios anteriores. */
  types?: string[];
  /** De qué carpeta o lote salió. Nulos si se cargó suelto o en servicios anteriores. */
  origen_id?: string | null;
  origen?: string | null;
  origen_tipo?: string | null;
  origen_inventario?: string | null;
  /** Si es una caja de correspondencia con su Índice Electrónico en disco. */
  indice?: boolean;
}

/**
 * De qué corrida salió un documento: la carpeta local o el lote que lo trajo.
 *
 * Es lo que reúne sus PDF en una sola tarjeta del Archivo, con el nombre de la
 * carpeta raíz y no el de uno de sus archivos.
 */
export interface Origen {
  id: string;
  nombre: string;
  tipo: 'carpeta' | 'lote' | string;
  /** Dónde queda el Excel general de una carpeta de actas. */
  inventario?: string | null;
}

/** Una carpeta, tal como la lista el explorador del servicio. */
export interface FolderEntry {
  name: string;
  path: string;
}

export interface FolderListing {
  path: string | null;
  parent: string | null;
  drives: FolderEntry[];
  folders: FolderEntry[];
  /** Subcarpetas que no se mandaron: el explorador enseña las primeras 500. */
  omitidas?: number;
}


/** Si el inventario de un documento está escrito, y si algo falló al levantarlo. */
export interface FuidStatus {
  ready: boolean;
  name: string | null;
  error: string | null;
  working: boolean;
}

/** Una persona dada de alta, tal como la describe el servicio. */
export interface UsuarioApi {
  cedula: string;
  correo: string;
  nombre: string;
  perfil: 'administrador' | 'tecnico' | 'calidad';
  perfil_label: string;
  /** Sólo en la respuesta de entrar, y sólo la primera vez del archivo. */
  primer_administrador?: boolean;
}

/**
 * El FUID de un documento leído del disco, para enseñarlo en pantalla.
 *
 * `descargable` lo contesta el servicio y no lo deduce la pantalla: la decisión
 * de qué perfil se lleva la planilla vive en un solo sitio, y aquí se obedece.
 */
export interface FuidTabla {
  archivo: string;
  oficina_productora: string;
  objeto: string;
  /** Un nombre por columna, con los dos niveles ya juntos. */
  columnas: string[];
  /** El nivel de arriba del formato, con cuántas columnas abarca cada uno. */
  grupos: { titulo: string; ancho: number }[];
  /** El nivel de abajo, vacío donde la columna no tiene dos niveles. */
  subcolumnas: string[];
  filas: string[][];
  total: number;
  descargable: boolean;
}

// -- el aprendizaje automático local (2026-11-28) -------------------------------

/** Una métrica medida sobre la prueba, con lo de la regla de hoy y la versión activa al lado. */
export interface MetricasDelModelo {
  metrica?: number;
  casos?: number;
  detalle?: Record<string, unknown>;
  linea_base?: number;
  detalle_de_la_linea_base?: Record<string, unknown>;
  /** La métrica de la versión que mandaba, sobre la misma prueba; `null` sin ninguna. */
  activo_antes?: number | null;
  /** Lo que se mide aparte: la detección de un formato nunca visto. */
  aparte?: Record<string, unknown>;
}

/** Con qué datos aprendió: cuántos de oro (miró el operador) y cuántos débiles. */
export interface DatosDelModelo {
  oro?: number;
  debiles?: number;
  practica?: number;
  prueba?: number;
  [clave: string]: unknown;
}

export interface VersionDelModelo {
  version: number;
  creado?: string | null;
  corrida?: string | null;
  metricas: MetricasDelModelo;
  datos: DatosDelModelo;
  veredicto?: string | null;
}

export interface VersionActiva extends VersionDelModelo {
  desde?: string | null;
  metrica_al_adoptar?: number | null;
}

/** Un suceso del historial: adoptado, rechazado, retrocedido, sin datos, fallo, cortado. */
export interface SucesoDelModelo {
  fecha?: string;
  modelo: string;
  evento: string;
  version?: number | null;
  a?: number | null;
  metrica?: number | null;
  linea_base?: number | null;
  activo_antes?: number | null;
  casos?: number | null;
  motivo?: string | null;
  corrida?: string | null;
}

export interface ModeloDeAprendizaje {
  nombre: string;
  titulo: string;
  /** La métrica principal, en palabras. */
  metrica: string;
  activo: VersionActiva | null;
  ultima: VersionDelModelo | null;
  historial: SucesoDelModelo[];
}

/** Lo que hizo cada modelo en un entrenamiento al cerrar una corrida. */
export interface ResultadoDelEntrenamiento {
  estado: string;
  motivo?: string;
  version?: number;
  segundos?: number;
  metricas?: MetricasDelModelo;
  datos?: DatosDelModelo;
  retroceso?: { de: number | null; a: number | null; motivo: string };
}

export interface EstadoDelAprendizaje {
  aviso: string;
  modelos: ModeloDeAprendizaje[];
  ultimo_entrenamiento: {
    corrida: string | null;
    inicio: string;
    fin?: string;
    modelos: Record<string, ResultadoDelEntrenamiento>;
  } | null;
  en_curso: { corrida: string | null; inicio: string; cancelando: boolean } | null;
  muestras: Record<string, number>;
  reglas: {
    margen_de_adopcion: number;
    minimo_de_casos: number;
    caida_para_retroceder: number;
    minimo_en_vivo: number;
  };
  al_cerrar: boolean;
}
