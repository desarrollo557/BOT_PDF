import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, corregirDato, fetchDatosPorRevisar, recorteDelDatoUrl, REQUIRED_API_REVISION, setIdentidad } from './api';
import {
  agruparPorLibro,
  armarElPut,
  camposPresentes,
  candidatosDistintos,
  claveDelDato,
  contarPorCampo,
  datoDelNombre,
  datosDeLaRevision,
  esConfirmacion,
  esDuda,
  filtrarPorCampo,
  lecturasDistintas,
  normalizarDato,
  primeros,
  radicadosQueFaltan,
  rotuloDelCampo,
  trabajosAConsultar,
  validarDato,
  type DatoDelTrabajo
} from './datos';
import { nombresPorMirar, type RePorMirar } from './revision';
import type { DatoPorRevisar, Job, Report } from './types';

/**
 * La Revisión por campo (2026-11-28, el agente que aprende, fase 1): cómo se
 * nombra, se escribe y se valida cada dato, qué se manda al servicio y cómo se
 * ordena la lista -- por libro, por campo, con las dudas primero --.
 *
 * Todos los nombres, cédulas y RE son inventados.
 */

function dato(parcial: Partial<DatoPorRevisar>): DatoPorRevisar {
  return {
    n: 1,
    campo: 'nombre',
    pagina: 1,
    leido: null,
    lecturas: [],
    ia: null,
    candidatos: [],
    motivo: 'Sin confirmar: las lecturas no coincidieron.',
    archivo: null,
    ...parcial
  };
}

function item(jobId: string, documento: string, parcial: Partial<DatoPorRevisar>): DatoDelTrabajo {
  return { jobId, documento, dato: dato(parcial) };
}

function job(id: string, report: Partial<Report> | null, filename = `${id}.pdf`): Job {
  return {
    id,
    batch_id: null,
    filename,
    bytes: 1,
    operator: null,
    task: 'split',
    state: 'done',
    created_at: '2026-11-28T08:00:00Z',
    started_at: '2026-11-28T08:00:00Z',
    finished_at: '2026-11-28T08:01:00Z',
    error: null,
    report: report ? ({ document: filename, page_count: 4, ...report } as Report) : null,
    progress: {
      stage: 'done',
      page_count: 4,
      pages_done: 4,
      failed_pages: 0,
      by_provenance: {},
      ribbon: '',
      percent: 100,
      pages_per_second: 1,
      elapsed_seconds: 1
    }
  } as Job;
}

describe('cada campo en el lenguaje del operador', () => {
  it('los seis rótulos, y uno desconocido se enseña tal cual', () => {
    expect(['nombre', 'cedula', 'fecha', 'numero', 'folio', 're'].map(rotuloDelCampo)).toEqual([
      'Nombre',
      'Cédula',
      'Fecha',
      'Número del acta',
      'Folio',
      'RE'
    ]);
    expect(rotuloDelCampo('ciudad')).toBe('ciudad');
  });
});

describe('escribir y validar cada campo', () => {
  it('el nombre: mayúsculas sin tildes, y al menos dos palabras de tres letras', () => {
    expect(normalizarDato('nombre', '  Peña   Ríos, maría ')).toBe('PENA RIOS MARIA');
    expect(validarDato('nombre', 'Peña Ríos María')).toBeNull();
    expect(validarDato('nombre', 'Peña')).toMatch(/al menos dos palabras/);
    expect(validarDato('nombre', 'Al de Ro')).toMatch(/al menos dos palabras/);
  });

  it('la cédula: sólo cifras, con o sin puntos', () => {
    expect(normalizarDato('cedula', '12.345.678')).toBe('12345678');
    expect(normalizarDato('cedula', ' 1 047 000 000 ')).toBe('1047000000');
    expect(validarDato('cedula', '12.345.678')).toBeNull();
    expect(validarDato('cedula', '12.34S.678')).toBe('La cédula lleva sólo cifras.');
    expect(validarDato('cedula', '')).toBe('Escriba la cédula.');
    expect(validarDato('cedula', '12')).toMatch(/de 3 a 12 cifras/);
    expect(validarDato('cedula', '123456789012')).toBeNull();
    expect(validarDato('cedula', '1234567890123')).toMatch(/de 3 a 12 cifras/);
    // Una cédula vieja, de las de los libros de 1930, también vale.
    expect(validarDato('cedula', '4321')).toBeNull();
  });

  it('la fecha: dd/mm/aaaa, aunque se escriba con guiones, puntos, sin ceros o pegada', () => {
    expect(normalizarDato('fecha', '5/3/1952')).toBe('05/03/1952');
    expect(normalizarDato('fecha', '05-03-1952')).toBe('05/03/1952');
    expect(normalizarDato('fecha', '5.3.1952')).toBe('05/03/1952');
    expect(normalizarDato('fecha', '05031952')).toBe('05/03/1952');
    expect(validarDato('fecha', '5/3/1952')).toBeNull();
    expect(validarDato('fecha', '29/02/1952')).toBeNull();
  });

  it('la fecha que no existe se dice por qué', () => {
    expect(validarDato('fecha', 'marzo de 1952')).toMatch(/día\/mes\/año/);
    expect(validarDato('fecha', '5/3/52')).toMatch(/día\/mes\/año/);
    expect(validarDato('fecha', '05/13/1952')).toBe('No hay mes 13.');
    expect(validarDato('fecha', '30/02/1952')).toBe('Ese mes no tiene día 30.');
    expect(validarDato('fecha', '29/02/1953')).toBe('Ese mes no tiene día 29.');
    expect(validarDato('fecha', '01/01/1700')).toMatch(/no es de ningún papel/);
    expect(validarDato('fecha', '')).toBe('Escriba la fecha.');
  });

  it('el número del acta: al menos una cifra, y letras si las lleva', () => {
    expect(normalizarDato('numero', ' 12-a ')).toBe('12-A');
    expect(validarDato('numero', '045')).toBeNull();
    expect(validarDato('numero', '12-A')).toBeNull();
    expect(validarDato('numero', 'bis')).toMatch(/al menos una cifra/);
    expect(validarDato('numero', '')).toBe('Escriba el número del acta.');
    expect(validarDato('numero', '12 #')).toMatch(/cifras y, si acaso, letras/);
  });

  it('el folio: un número, o dos cuando el acta ocupa dos hojas', () => {
    expect(normalizarDato('folio', ' 1.204 ')).toBe('1204');
    expect(validarDato('folio', '12')).toBeNull();
    expect(validarDato('folio', '140-141')).toBeNull();
    expect(validarDato('folio', '141-140')).toBe('El segundo folio va después del primero: 140-141.');
    expect(validarDato('folio', '12v')).toBe('El folio es un número, o dos: 140-141.');
    expect(validarDato('folio', '0')).toBe('El folio es un número, o dos: 140-141.');
    expect(validarDato('folio', '')).toBe('Escriba el folio.');
  });

  it('el RE: «RE» y trece cifras, sin blancos ni guiones', () => {
    expect(normalizarDato('re', 're 1234-5678-90123')).toBe('RE1234567890123');
    expect(validarDato('re', 're 1234-5678-90123')).toBeNull();
    expect(validarDato('re', 'RE123')).toBe('Un RE es «RE» y trece cifras.');
  });

  it('un campo que la pantalla no conoce sólo pide que no vaya vacío', () => {
    expect(validarDato('ciudad', ' Cartagena ')).toBeNull();
    expect(validarDato('ciudad', '  ')).toBe('Escriba el valor.');
  });
});

describe('qué se manda al servicio', () => {
  it('lo mismo que se leyó es confirmar; con otra forma de escribirlo también', () => {
    const cedula = { campo: 'cedula' as const, leido: '12345678' };
    expect(armarElPut(cedula, '12.345.678')).toEqual({ valor: '12345678', confirmar: true });
    expect(esConfirmacion(cedula, '12.345.678')).toBe(true);
    const nombre = { campo: 'nombre' as const, leido: 'PENA RIOS MARIA' };
    expect(armarElPut(nombre, 'Peña Ríos María')).toEqual({ valor: 'PENA RIOS MARIA', confirmar: true });
  });

  it('otro valor es corregir, y va normalizado', () => {
    expect(armarElPut({ campo: 'fecha', leido: '05/08/1952' }, '5/3/1952')).toEqual({
      valor: '05/03/1952',
      confirmar: false
    });
    expect(armarElPut({ campo: 're', leido: null }, 're1234567890123')).toEqual({
      valor: 'RE1234567890123',
      confirmar: false
    });
  });

  it('sin nada leído no hay qué confirmar; lo que no vale no se manda', () => {
    expect(esConfirmacion({ campo: 'folio', leido: null }, '12')).toBe(false);
    expect(armarElPut({ campo: 'folio', leido: '12' }, '12v')).toBeNull();
    expect(armarElPut({ campo: 'cedula', leido: '12345678' }, '')).toBeNull();
  });
});

describe('las lecturas, la IA y los candidatos como botones', () => {
  it('dos lectores que leyeron lo mismo escrito distinto son una opción con los dos, y va primero', () => {
    const opciones = lecturasDistintas(
      dato({
        campo: 'cedula',
        lecturas: [
          { motor: 'página', texto: '12345673' },
          { motor: 'renglón', texto: '12.345.678' },
          { motor: 'ampliada', texto: '12345678' },
          { motor: 'ampliada', texto: '12 345 678' },
          { motor: 'otra', texto: '  ' }
        ]
      })
    );
    expect(opciones).toEqual([
      { valor: '12345678', motores: ['renglón', 'ampliada'] },
      { valor: '12345673', motores: ['página'] }
    ]);
  });

  it('los candidatos, normalizados y sin repetir', () => {
    expect(
      candidatosDistintos(dato({ campo: 'nombre', candidatos: ['Peña Ríos María', 'PENA RIOS MARIA', '', 'RUIZ DIAZ ANA'] }))
    ).toEqual(['PENA RIOS MARIA', 'RUIZ DIAZ ANA']);
  });
});

describe('qué es una duda', () => {
  it('lo que la máquina corrigió se audita después; lo demás es duda', () => {
    expect(esDuda({ motivo: 'Corregido por la IA.' })).toBe(false);
    expect(esDuda({ motivo: 'fecha corregida por el revisor de fechas' })).toBe(false);
    expect(esDuda({ motivo: 'Sin confirmar: las lecturas no coincidieron.' })).toBe(true);
    expect(esDuda({ motivo: 'la cédula no se pudo leer' })).toBe(true);
    expect(esDuda({ motivo: '' })).toBe(true);
  });
});

describe('por libro y por campo, con las dudas primero', () => {
  const corregido = 'Corregido por la IA.';
  const items: DatoDelTrabajo[] = [
    item('b', 'UPD200.pdf', { n: 3, campo: 'fecha', pagina: 4, motivo: corregido }),
    item('a', 'UPD100.pdf', { n: 1, campo: 'nombre', pagina: 2, motivo: corregido }),
    item('a', 'UPD100.pdf', { n: 2, campo: 'cedula', pagina: 3 }),
    item('a', 'UPD100.pdf', { n: 4, campo: 'nombre', pagina: 5 }),
    item('a', 'UPD100.pdf', { n: 5, campo: 're', pagina: null }),
    item('a', 'UPD100.pdf', { n: 6, campo: 'nombre', pagina: 1, motivo: corregido }),
    item('c', 'UPD050.pdf', { n: 1, campo: 'folio', pagina: 1, motivo: corregido })
  ];

  it('el libro con más dudas arriba; en empate, por su nombre', () => {
    const libros = agruparPorLibro(items);
    expect(libros.map((libro) => [libro.documento, libro.total, libro.dudas])).toEqual([
      ['UPD100.pdf', 5, 3],
      ['UPD050.pdf', 1, 0],
      ['UPD200.pdf', 1, 0]
    ]);
  });

  it('los campos en su orden, y en cada uno las dudas antes que lo corregido y luego por página', () => {
    const [libro] = agruparPorLibro(items);
    expect(libro.campos.map((grupo) => [grupo.rotulo, grupo.dudas])).toEqual([
      ['Nombre', 1],
      ['Cédula', 1],
      ['RE', 1]
    ]);
    expect(libro.campos[0].datos.map(({ dato }) => dato.n)).toEqual([4, 6, 1]);
  });

  it('un campo nuevo del servicio va al final, con su clave por rótulo', () => {
    const [libro] = agruparPorLibro([
      item('a', 'UPD100.pdf', { n: 1, campo: 'ciudad' as DatoPorRevisar['campo'] }),
      item('a', 'UPD100.pdf', { n: 2, campo: 'folio' })
    ]);
    expect(libro.campos.map((grupo) => grupo.rotulo)).toEqual(['Folio', 'ciudad']);
  });

  it('los filtros por campo: cuántos hay de cada uno, en su orden, y sólo los de uno', () => {
    expect(contarPorCampo(items)).toEqual({ fecha: 1, nombre: 3, cedula: 1, re: 1, folio: 1 });
    expect(camposPresentes(items)).toEqual(['nombre', 'cedula', 'fecha', 'folio', 're']);
    expect(filtrarPorCampo(items, 'nombre')).toHaveLength(3);
    expect(filtrarPorCampo(items, 'todos')).toBe(items);
  });

  it('se enseñan de a unos pocos sin romper el orden, y lo que queda sin datos no sale', () => {
    const libros = agruparPorLibro(items);
    const cuatro = primeros(libros, 4);
    expect(cuatro.map((libro) => libro.campos.map((grupo) => [grupo.campo, grupo.datos.length]))).toEqual([
      [
        ['nombre', 3],
        ['cedula', 1]
      ]
    ]);
    // Los totales del libro siguen siendo los suyos: dicen cuánto falta.
    expect(cuatro[0].total).toBe(5);
    expect(primeros(libros, 0)).toEqual([]);
    expect(primeros(libros, 99).flatMap((libro) => libro.campos.flatMap((grupo) => grupo.datos))).toHaveLength(7);
  });

  it('cada dato tiene su clave, distinta si llegó por la Revisión de antes', () => {
    expect(claveDelDato(items[1])).toBe('d-a-1-nombre');
    expect(claveDelDato({ ...items[1], viejo: true })).toBe('v-a-1-nombre');
  });
});

describe('de qué trabajos se piden los datos', () => {
  const historias = {
    inventario_actas: [
      { tipo: 'HISTORIA ACADEMICA', nombre: 'PENA RIOS MARIA', pagina_inicial: 1, revision_del_nombre: { estado: 'duda' } }
    ]
  } as unknown as Partial<Report>;

  it('los de la pantalla con informe y los guardados que ya no están en memoria, una vez cada uno', () => {
    const fila = { nombre: 'RUIZ DIAZ ANA', revision_del_nombre: { estado: 'duda' as const } };
    const trabajos = trabajosAConsultar(
      [job('vivo', historias), job('sin-informe', null), job('vivo', historias)],
      [
        { job_id: 'viejo', documento: 'UPD9.pdf', numero: 1, fila },
        { job_id: 'viejo', documento: 'UPD9.pdf', numero: 3, fila },
        { job_id: 'vivo', documento: 'vivo.pdf', numero: 1, fila }
      ]
    );
    expect(trabajos.map(({ jobId, documento, guardado }) => [jobId, documento, guardado])).toEqual([
      ['vivo', 'vivo.pdf', false],
      ['viejo', 'UPD9.pdf', true]
    ]);
    expect(trabajos[1].firma).toBe('guardado|2');
  });

  it('la firma cambia cuando el canal en vivo trae el nombre ya confirmado', () => {
    const antes = trabajosAConsultar([job('vivo', historias)])[0].firma;
    const confirmado = {
      inventario_actas: [{ ...historias.inventario_actas![0], revision_del_nombre: { estado: 'confirmado por el operador' } }]
    } as unknown as Partial<Report>;
    expect(trabajosAConsultar([job('vivo', confirmado)])[0].firma).not.toBe(antes);
  });
});

describe('los nombres siguen funcionando con un servicio anterior', () => {
  const historias = {
    inventario_actas: [
      {
        tipo: 'HISTORIA ACADEMICA',
        nombre: 'PENA RIOS MARIA',
        pagina_inicial: 7,
        revision_del_nombre: {
          estado: 'corregido',
          leido: 'PENA RIDS MARIA',
          lecturas: ['PENA RIOS MARIA', 'PENA RIDS MARlA'],
          de_la_ia: 'PEÑA RÍOS MARÍA',
          padron: ['PENA RIOS MARIA ISABEL'],
          pagina_de_la_ficha: 8
        }
      }
    ]
  } as unknown as Partial<Report>;

  it('un nombre de antes, con la forma de un dato', () => {
    const [nombre] = nombresPorMirar([job('vivo', historias)]);
    expect(datoDelNombre(nombre)).toEqual({
      n: 1,
      campo: 'nombre',
      pagina: 8,
      leido: 'PENA RIOS MARIA',
      lecturas: [
        { motor: 'lectura', texto: 'PENA RIDS MARIA' },
        { motor: 'lectura', texto: 'PENA RIOS MARIA' },
        { motor: 'lectura', texto: 'PENA RIDS MARlA' }
      ],
      ia: 'PEÑA RÍOS MARÍA',
      candidatos: ['PENA RIOS MARIA ISABEL'],
      motivo: 'Corregido por la IA.',
      archivo: null
    });
  });

  it('de cada trabajo, lo del servicio nuevo o, si no contestó, sus nombres de antes; nunca los dos', () => {
    const trabajos = trabajosAConsultar([job('nuevo', historias), job('viejo', historias), job('pidiendo', historias)]);
    const nombres = nombresPorMirar([job('nuevo', historias), job('viejo', historias), job('pidiendo', historias)]);
    const cedula = dato({ n: 2, campo: 'cedula', leido: '12345678' });
    const items = datosDeLaRevision(trabajos, { nuevo: [cedula], viejo: null }, nombres);
    expect(items.map(({ jobId, dato: d, viejo }) => [jobId, d.campo, Boolean(viejo)])).toEqual([
      ['nuevo', 'cedula', false],
      ['viejo', 'nombre', true]
    ]);
    // El que todavía se está pidiendo no enseña nada: así no salta de una forma a la otra.
    expect(items.some((i) => i.jobId === 'pidiendo')).toBe(false);
  });

  it('el RE que ya llegó como dato no sale otra vez en «RE por confirmar»', () => {
    const radicados: RePorMirar[] = [
      { jobId: 'a', documento: 'a.pdf', pagina: 1, motivo: 'RE por confirmar', candidatos: [], archivo: null },
      { jobId: 'b', documento: 'b.pdf', pagina: 2, motivo: 'RE por confirmar', candidatos: [], archivo: null }
    ];
    const items = [item('a', 'a.pdf', { campo: 're' }), item('b', 'b.pdf', { campo: 'nombre' })];
    expect(radicadosQueFaltan(radicados, items).map((r) => r.jobId)).toEqual(['b']);
  });
});

describe('las llamadas al servicio (revisión 29)', () => {
  function json(status: number, cuerpo: unknown): Response {
    return new Response(JSON.stringify(cuerpo), { status, headers: { 'content-type': 'application/json' } });
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    setIdentidad(null);
  });

  it('la pantalla pide la revisión 29 o una posterior', () => {
    expect(REQUIRED_API_REVISION).toBeGreaterThanOrEqual(29);
  });

  it('pide los datos por revisar del trabajo, y una respuesta sin lista es una lista vacía', async () => {
    const cedula = dato({ n: 2, campo: 'cedula', leido: '12345678' });
    const fetch = vi.fn(async (_url: string) => json(200, { datos: [cedula] }));
    vi.stubGlobal('fetch', fetch);
    expect(await fetchDatosPorRevisar('job 1')).toEqual([cedula]);
    expect(fetch.mock.calls[0][0]).toBe('/api/jobs/job%201/datos-por-revisar');
    vi.stubGlobal('fetch', vi.fn(async () => json(200, {})));
    expect(await fetchDatosPorRevisar('job-1')).toEqual([]);
  });

  it('un servicio sin la revisión 29 contesta 404, y llega como ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(404, { detail: 'Not Found' })));
    await expect(fetchDatosPorRevisar('job-1')).rejects.toBeInstanceOf(ApiError);
  });

  it('el recorte del dato y el PUT con el valor, si confirma, y quién lo hizo', async () => {
    expect(recorteDelDatoUrl('job-1', 3, 'cedula')).toBe('/api/jobs/job-1/datos/3/cedula/recorte.jpg');
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => json(200, { valor: '12345678', avisos: [] }));
    vi.stubGlobal('fetch', fetch);
    setIdentidad('1000000001');
    expect(await corregirDato('job-1', 3, 'cedula', { valor: '12345678', confirmar: false })).toEqual({
      valor: '12345678',
      avisos: []
    });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe('/api/jobs/job-1/datos/3/cedula');
    expect(init?.method).toBe('PUT');
    expect(JSON.parse(String(init?.body))).toEqual({ valor: '12345678', confirmar: false });
    expect((init?.headers as Record<string, string>)['X-Cedula']).toBe('1000000001');
  });

  it('un rechazo del PUT llega con la frase del servicio', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(422, { detail: 'La cédula lleva sólo cifras.' })));
    await expect(corregirDato('job-1', 3, 'cedula', { valor: 'x', confirmar: false })).rejects.toThrow(
      'La cédula lleva sólo cifras.'
    );
  });
});
