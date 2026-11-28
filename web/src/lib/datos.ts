import { nombresPorMirar, type NombrePorMirar, type RePorMirar } from './revision';
import { pendientes } from './pendientes';
import type { CampoDelDato, CorreccionDelDato, DatoPorRevisar, Job, NombreGuardado } from './types';

/**
 * La Revisión por campo (2026-11-28, el agente que aprende, fase 1).
 *
 * El operador: «leer los manuscritos a la perfección». La máquina no asegura
 * todos los datos; los que no, llegan aquí con su recorte, lo que leyó cada
 * lector y lo que dijo la IA, y el operador los confirma o los corrige. Cada
 * confirmación y cada corrección quedan en la memoria del agente: es de lo que
 * aprende, y por eso pesan más que cualquier consenso.
 *
 * Aquí vive la lógica, en funciones puras: cómo se nombra cada campo para el
 * operador, cómo se escribe y se valida, qué se manda al servicio y cómo se
 * ordena la lista -- por libro, por campo y con las dudas primero --. La
 * pantalla (`DatoAMirar.svelte`, `routes/revision`) sólo la pinta.
 */

/** Lo que la pantalla sabe de cada campo: cómo se llama y qué se le pide al operador. */
export interface CampoConocido {
  campo: CampoDelDato;
  /** El nombre corto, el de los títulos y los filtros. */
  rotulo: string;
  /** Lo que dice encima de la casilla: qué escribir y cómo. */
  etiqueta: string;
  /** El teclado del teléfono que conviene. */
  teclado: 'text' | 'numeric';
  /** Un ejemplo de la forma, sin datos de nadie. */
  ejemplo?: string;
}

/** Los campos, en el orden en que la Revisión los enseña. */
export const CAMPOS: readonly CampoConocido[] = [
  { campo: 'nombre', rotulo: 'Nombre', etiqueta: 'Nombre, con los apellidos primero', teclado: 'text' },
  { campo: 'cedula', rotulo: 'Cédula', etiqueta: 'Cédula, sólo las cifras', teclado: 'numeric' },
  { campo: 'fecha', rotulo: 'Fecha', etiqueta: 'Fecha, día/mes/año', teclado: 'text', ejemplo: 'dd/mm/aaaa' },
  { campo: 'numero', rotulo: 'Número del acta', etiqueta: 'Número del acta', teclado: 'text' },
  { campo: 'folio', rotulo: 'Folio', etiqueta: 'Folio, el número (o dos: 140-141)', teclado: 'numeric' },
  { campo: 're', rotulo: 'RE', etiqueta: 'El RE que dice el sello', teclado: 'text', ejemplo: 'RE2310202402908' }
];

/** El campo como lo conoce la pantalla; `undefined` si el servicio manda uno nuevo. */
export function campoConocido(campo: string): CampoConocido | undefined {
  return CAMPOS.find((conocido) => conocido.campo === campo);
}

/** Cómo se nombra el campo para el operador: «Cédula», «Número del acta»… */
export function rotuloDelCampo(campo: string): string {
  return campoConocido(campo)?.rotulo ?? campo;
}

/** Mayúsculas y sin tildes, como lo escribe el FUID: así se compara un nombre con otro. */
export function plano(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toUpperCase()
    .replace(/[^A-Z\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ');
}

/** Día, mes y año de una fecha escrita con barras, guiones, puntos o pegada (ddmmaaaa). */
function partesDeLaFecha(texto: string): [number, number, number] | null {
  const limpio = texto.trim();
  const separada = /^(\d{1,2})\s*[\/.\-\s]\s*(\d{1,2})\s*[\/.\-\s]\s*(\d{4})$/.exec(limpio);
  const pegada = /^(\d{2})(\d{2})(\d{4})$/.exec(limpio);
  const partes = separada ?? pegada;
  return partes ? [Number(partes[1]), Number(partes[2]), Number(partes[3])] : null;
}

function diasDelMes(mes: number, anio: number): number {
  return new Date(Date.UTC(anio, mes, 0)).getUTCDate();
}

/** Los años que puede traer un papel del archivo: de los libros de 1800 a lo de hoy. */
const PRIMER_ANIO = 1800;
const ULTIMO_ANIO = 2100;

/**
 * El dato escrito en la forma en que se guarda y se compara: el nombre en
 * mayúsculas sin tildes, la cédula y el folio sin puntos ni blancos, la fecha
 * en dd/mm/aaaa, el RE sin blancos. Es lo mejor que se puede hacer con lo
 * escrito; si sigue sin valer, lo dice `validarDato`.
 */
export function normalizarDato(campo: string, texto: string): string {
  const crudo = (texto ?? '').trim();
  switch (campo) {
    case 'nombre':
      return plano(crudo);
    case 'cedula':
      return crudo.replace(/[\s.,'-]/g, '');
    case 'folio':
      return crudo.replace(/[\s.]/g, '');
    case 'fecha': {
      const partes = partesDeLaFecha(crudo);
      if (!partes) return crudo;
      const [dia, mes, anio] = partes;
      return `${String(dia).padStart(2, '0')}/${String(mes).padStart(2, '0')}/${anio}`;
    }
    case 'numero':
      return crudo.toUpperCase().replace(/\s+/g, ' ');
    case 're':
      return crudo.replace(/[\s.-]/g, '').toUpperCase();
    default:
      return crudo;
  }
}

/**
 * Por qué lo escrito no vale como ese campo, en una frase; `null` si vale.
 *
 * Validación ligera, a propósito: sólo la forma. Si el dato es el correcto lo
 * sabe quien tiene el papel delante, y una regla de más le impediría escribir
 * lo que ve (una cédula vieja de cuatro cifras, un acta «12-A»).
 */
export function validarDato(campo: string, texto: string): string | null {
  const valor = normalizarDato(campo, texto);
  switch (campo) {
    case 'nombre':
      return valor.split(' ').filter((palabra) => palabra.length >= 3).length >= 2
        ? null
        : 'Escriba el nombre completo: al menos dos palabras.';
    case 'cedula':
      if (!valor) return 'Escriba la cédula.';
      if (!/^\d+$/.test(valor)) return 'La cédula lleva sólo cifras.';
      // De 3 a 12, como acepta el servicio: la tarjeta de identidad lleva once.
      return valor.length >= 3 && valor.length <= 12 ? null : 'Una cédula tiene de 3 a 12 cifras.';
    case 'fecha': {
      if (!valor) return 'Escriba la fecha.';
      const partes = partesDeLaFecha(valor);
      if (!partes) return 'Escriba la fecha como día/mes/año: 05/03/1952.';
      const [dia, mes, anio] = partes;
      if (anio < PRIMER_ANIO || anio > ULTIMO_ANIO) return `El año ${anio} no es de ningún papel del archivo.`;
      if (mes < 1 || mes > 12) return `No hay mes ${mes}.`;
      if (dia < 1 || dia > diasDelMes(mes, anio)) return `Ese mes no tiene día ${dia}.`;
      return null;
    }
    case 'numero':
      if (!valor) return 'Escriba el número del acta.';
      if (!/\d/.test(valor)) return 'El número del acta lleva al menos una cifra.';
      return /^[0-9A-Z][0-9A-Z\s\/.-]{0,19}$/.test(valor) ? null : 'El número del acta lleva cifras y, si acaso, letras.';
    case 'folio': {
      if (!valor) return 'Escriba el folio.';
      // Un folio o dos, «140-141», cuando el acta ocupa dos hojas foliadas:
      // así lo escribe el servicio, y confirmarlo tal cual tiene que valer.
      const folios = /^(\d{1,5})(?:-(\d{1,5}))?$/.exec(valor);
      if (!folios || Number(folios[1]) < 1) return 'El folio es un número, o dos: 140-141.';
      return folios[2] === undefined || Number(folios[2]) > Number(folios[1])
        ? null
        : 'El segundo folio va después del primero: 140-141.';
    }
    case 're':
      return /^RE\d{13}$/.test(valor) ? null : 'Un RE es «RE» y trece cifras.';
    default:
      return valor ? null : 'Escriba el valor.';
  }
}

/** Si guardar `escrito` es confirmar lo que quedó leído: lo mismo, una vez normalizado. */
export function esConfirmacion(dato: Pick<DatoPorRevisar, 'campo' | 'leido'>, escrito: string): boolean {
  return Boolean(dato.leido) && normalizarDato(dato.campo, dato.leido ?? '') === normalizarDato(dato.campo, escrito);
}

/**
 * El cuerpo del PUT del dato: el valor normalizado y si es una confirmación.
 * `null` si lo escrito no vale: no se manda nada que el servicio vaya a rechazar.
 */
export function armarElPut(dato: Pick<DatoPorRevisar, 'campo' | 'leido'>, escrito: string): CorreccionDelDato | null {
  if (validarDato(dato.campo, escrito) !== null) return null;
  return { valor: normalizarDato(dato.campo, escrito), confirmar: esConfirmacion(dato, escrito) };
}

/** Una forma del dato que el operador puede pulsar, con quién la leyó. */
export interface OpcionDelDato {
  /** Lo que entra en la casilla al pulsarla, ya normalizado. */
  valor: string;
  /** Los lectores que la leyeron así; más de uno es que coincidieron. */
  motores: string[];
}

/**
 * Las lecturas distintas del dato, una vez normalizadas: dos lectores que
 * leyeron «45.466.499» y «45466499» leyeron lo mismo. Las más repetidas
 * primero, y en empate en el orden en que llegaron.
 */
export function lecturasDistintas(dato: Pick<DatoPorRevisar, 'campo' | 'lecturas'>): OpcionDelDato[] {
  const porValor = new Map<string, OpcionDelDato>();
  for (const lectura of dato.lecturas ?? []) {
    const valor = normalizarDato(dato.campo, lectura?.texto ?? '');
    if (!valor) continue;
    const opcion = porValor.get(valor) ?? { valor, motores: [] };
    if (!opcion.motores.includes(lectura.motor)) opcion.motores.push(lectura.motor);
    porValor.set(valor, opcion);
  }
  return [...porValor.values()].sort((a, b) => b.motores.length - a.motores.length);
}

/** Los candidatos del dato, normalizados y sin repetir. */
export function candidatosDistintos(dato: Pick<DatoPorRevisar, 'campo' | 'candidatos'>): string[] {
  const valores = (dato.candidatos ?? []).map((candidato) => normalizarDato(dato.campo, candidato ?? ''));
  return [...new Set(valores.filter(Boolean))];
}

/**
 * Un motivo que dice que la máquina ya lo corrigió («Corregido por la IA»,
 * «corregida por el revisor de fechas»): se enseña para auditarlo, después de
 * las dudas. Todo lo demás es una duda.
 */
const CORREGIDO = /^corregid[oa]\b|\bcorregid[oa] por\b/i;

/** Si el dato es una duda -- nadie lo aseguró -- y no una corrección de la máquina para auditar. */
export function esDuda(dato: Pick<DatoPorRevisar, 'motivo'>): boolean {
  return !CORREGIDO.test((dato.motivo ?? '').trim());
}

/** Un dato por revisar con el trabajo del que es. */
export interface DatoDelTrabajo {
  jobId: string;
  /** El documento del trabajo, como lo reconoce el operador: el libro. */
  documento: string;
  dato: DatoPorRevisar;
  /**
   * Si llegó por la Revisión de nombres de antes, porque el servicio no
   * contestó `datos-por-revisar` (anterior a la revisión 29): se mira con el
   * renglón y se corrige con el PUT del nombre.
   */
  viejo?: boolean;
  /** De un trabajo que ya no está en memoria: tras guardar se vuelve a pedir la lista guardada. */
  guardado?: boolean;
}

/** Un trabajo cuyos datos hay que pedir, con la firma que dice si cambió desde la última vez. */
export interface TrabajoAConsultar {
  jobId: string;
  documento: string;
  /** Cambia cuando cambia lo que el trabajo tiene por revisar: entonces se vuelve a pedir. */
  firma: string;
  guardado: boolean;
}

/**
 * La firma de un trabajo en memoria: cuándo terminó, cuántos nombres tiene por
 * mirar y cuántos avisos esperan a alguien. Una corrección que llega por el
 * canal en vivo la cambia, y la lista del trabajo se vuelve a pedir.
 */
export function firmaDelTrabajo(job: Job): string {
  return `${job.finished_at ?? ''}|${nombresPorMirar([job]).length}|${pendientes(job.report).length}`;
}

/**
 * Los trabajos cuyos datos se piden: los de la pantalla que tienen informe y
 * los guardados en disco que ya no están en memoria (los de
 * `GET /api/nombres-por-revisar`), una vez cada uno.
 */
export function trabajosAConsultar(jobs: Job[], guardados: NombreGuardado[] = []): TrabajoAConsultar[] {
  const salida: TrabajoAConsultar[] = [];
  const enMemoria = new Set<string>();
  for (const job of jobs) {
    if (!job.report || enMemoria.has(job.id)) continue;
    enMemoria.add(job.id);
    salida.push({ jobId: job.id, documento: job.filename, firma: firmaDelTrabajo(job), guardado: false });
  }
  const deDisco = new Map<string, { documento: string; cuantos: number }>();
  for (const guardado of guardados) {
    if (enMemoria.has(guardado.job_id)) continue;
    const entrada = deDisco.get(guardado.job_id) ?? { documento: guardado.documento, cuantos: 0 };
    entrada.cuantos += 1;
    deDisco.set(guardado.job_id, entrada);
  }
  for (const [jobId, { documento, cuantos }] of deDisco) {
    salida.push({ jobId, documento, firma: `guardado|${cuantos}`, guardado: true });
  }
  return salida;
}

/**
 * Un nombre de la Revisión de antes, con la forma de un dato: es lo que se
 * enseña de un trabajo cuyo servicio no contestó `datos-por-revisar`. Lo que
 * quedó es lo leído; las lecturas no dicen su lector.
 */
export function datoDelNombre(nombre: NombrePorMirar): DatoPorRevisar {
  const revision = nombre.fila.revision_del_nombre;
  const lecturas = [...(revision?.lecturas ?? [])];
  if (revision?.leido && !lecturas.includes(revision.leido)) lecturas.unshift(revision.leido);
  return {
    n: nombre.numero,
    campo: 'nombre',
    pagina: revision?.pagina_de_la_ficha ?? nombre.fila.pagina_inicial ?? null,
    leido: nombre.fila.nombre ?? null,
    lecturas: lecturas.map((texto) => ({ motor: 'lectura', texto })),
    ia: revision?.de_la_ia ?? null,
    candidatos: revision?.padron ?? [],
    motivo:
      revision?.estado === 'duda' ? 'Sin confirmar: las lecturas no coincidieron.' : 'Corregido por la IA.',
    archivo: null
  };
}

/** Lo que contestó el servicio por cada trabajo: la lista, `null` si falló o `undefined` mientras se pide. */
export type RespuestasDeDatos = Record<string, DatoPorRevisar[] | null | undefined>;

/**
 * Todos los datos por revisar. De cada trabajo, los que dio el servicio; si el
 * servicio no los dio (`null`: es anterior a la revisión 29, o falló), sus
 * nombres como en la Revisión de antes. Así los nombres siguen saliendo con
 * cualquier servicio, y nunca dos veces: un trabajo da unos o los otros.
 */
export function datosDeLaRevision(
  trabajos: TrabajoAConsultar[],
  respuestas: RespuestasDeDatos,
  nombresViejos: NombrePorMirar[]
): DatoDelTrabajo[] {
  const salida: DatoDelTrabajo[] = [];
  for (const trabajo of trabajos) {
    const datos = respuestas[trabajo.jobId];
    if (!Array.isArray(datos)) continue;
    for (const dato of datos) {
      salida.push({ jobId: trabajo.jobId, documento: trabajo.documento, dato, guardado: trabajo.guardado });
    }
  }
  for (const nombre of nombresViejos) {
    if (respuestas[nombre.jobId] !== null) continue;
    salida.push({
      jobId: nombre.jobId,
      documento: nombre.documento,
      dato: datoDelNombre(nombre),
      viejo: true,
      guardado: Boolean(nombre.guardado)
    });
  }
  return salida;
}

/** Los datos de un campo dentro de un libro. */
export interface GrupoDelCampo {
  campo: string;
  rotulo: string;
  datos: DatoDelTrabajo[];
  dudas: number;
}

/** Un libro -- un trabajo -- con sus datos por revisar, campo por campo. */
export interface LibroPorRevisar {
  jobId: string;
  documento: string;
  campos: GrupoDelCampo[];
  total: number;
  dudas: number;
}

function ordenDelCampo(campo: string): number {
  const indice = CAMPOS.findIndex((conocido) => conocido.campo === campo);
  return indice === -1 ? CAMPOS.length : indice;
}

/** Dentro de un campo: las dudas primero, luego en el orden del papel. */
function compararDatos(a: DatoDelTrabajo, b: DatoDelTrabajo): number {
  return (
    Number(esDuda(b.dato)) - Number(esDuda(a.dato)) ||
    (a.dato.pagina ?? Number.MAX_SAFE_INTEGER) - (b.dato.pagina ?? Number.MAX_SAFE_INTEGER) ||
    a.dato.n - b.dato.n
  );
}

/**
 * La lista agrupada como se revisa: por libro y, dentro, por campo, en el
 * orden de `CAMPOS`. Las dudas van primero en cada nivel: el libro con más
 * dudas arriba, y en cada campo las dudas antes que lo que corrigió la
 * máquina. Es la misma mano la que se repite en un libro, y mirarla junta es
 * aprender a leerla.
 */
export function agruparPorLibro(items: DatoDelTrabajo[]): LibroPorRevisar[] {
  const libros = new Map<string, LibroPorRevisar>();
  for (const item of items) {
    let libro = libros.get(item.jobId);
    if (!libro) {
      libro = { jobId: item.jobId, documento: item.documento, campos: [], total: 0, dudas: 0 };
      libros.set(item.jobId, libro);
    }
    let grupo = libro.campos.find((candidato) => candidato.campo === item.dato.campo);
    if (!grupo) {
      grupo = { campo: item.dato.campo, rotulo: rotuloDelCampo(item.dato.campo), datos: [], dudas: 0 };
      libro.campos.push(grupo);
    }
    grupo.datos.push(item);
    libro.total += 1;
    if (esDuda(item.dato)) {
      grupo.dudas += 1;
      libro.dudas += 1;
    }
  }
  for (const libro of libros.values()) {
    libro.campos.sort((a, b) => ordenDelCampo(a.campo) - ordenDelCampo(b.campo) || a.campo.localeCompare(b.campo));
    for (const grupo of libro.campos) grupo.datos.sort(compararDatos);
  }
  return [...libros.values()].sort(
    (a, b) => b.dudas - a.dudas || a.documento.localeCompare(b.documento, 'es') || a.jobId.localeCompare(b.jobId)
  );
}

/** Cuántos datos hay de cada campo, para los filtros. */
export function contarPorCampo(items: DatoDelTrabajo[]): Record<string, number> {
  const cuenta: Record<string, number> = {};
  for (const item of items) cuenta[item.dato.campo] = (cuenta[item.dato.campo] ?? 0) + 1;
  return cuenta;
}

/** Los campos que tienen algo, en el orden de `CAMPOS` y los desconocidos al final. */
export function camposPresentes(items: DatoDelTrabajo[]): string[] {
  return Object.keys(contarPorCampo(items)).sort(
    (a, b) => ordenDelCampo(a) - ordenDelCampo(b) || a.localeCompare(b)
  );
}

/** Sólo los de un campo; `'todos'` los deja todos. */
export function filtrarPorCampo(items: DatoDelTrabajo[], campo: string): DatoDelTrabajo[] {
  return campo === 'todos' ? items : items.filter((item) => item.dato.campo === campo);
}

/**
 * Los primeros `cuantos` datos de la lista agrupada, sin romper el orden: cada
 * dato trae su imagen, así que se enseñan de a unos pocos. Un libro o un campo
 * que se queda sin ninguno no sale.
 */
export function primeros(libros: LibroPorRevisar[], cuantos: number): LibroPorRevisar[] {
  const salida: LibroPorRevisar[] = [];
  let quedan = cuantos;
  for (const libro of libros) {
    if (quedan <= 0) break;
    const campos: GrupoDelCampo[] = [];
    for (const grupo of libro.campos) {
      if (quedan <= 0) break;
      const datos = grupo.datos.slice(0, quedan);
      quedan -= datos.length;
      campos.push({ ...grupo, datos });
    }
    salida.push({ ...libro, campos });
  }
  return salida;
}

/**
 * Los RE por confirmar de la Revisión de antes, sin los de los trabajos cuyo
 * RE ya llegó como dato: así no sale dos veces. Los de los trabajos que no lo
 * trajeron siguen con su hoja y sus candidatos (`ReAMirar`).
 */
export function radicadosQueFaltan(radicados: RePorMirar[], items: DatoDelTrabajo[]): RePorMirar[] {
  const conRe = new Set(items.filter((item) => item.dato.campo === 're' && !item.viejo).map((item) => item.jobId));
  return radicados.filter((radicado) => !conRe.has(radicado.jobId));
}

/** La clave estable de un dato en la pantalla. */
export function claveDelDato(item: DatoDelTrabajo): string {
  return `${item.viejo ? 'v' : 'd'}-${item.jobId}-${item.dato.n}-${item.dato.campo}`;
}
