<script lang="ts">
  import { pendientes, resueltos } from '$lib/pendientes';
  import {
    downloadUrl,
    fetchDatosPorRevisar,
    fetchNombresGuardados,
    fetchReDecididos,
    withConcurrency
  } from '$lib/api';
  import EncabezadoDePagina from '$lib/components/EncabezadoDePagina.svelte';
  import Icono from '$lib/components/Icono.svelte';
  import { jobStore } from '$lib/jobs.svelte';
  import DatoAMirar from '$lib/components/DatoAMirar.svelte';
  import ReAMirar from '$lib/components/ReAMirar.svelte';
  import {
    agruparPorLibro,
    camposPresentes,
    claveDelDato,
    contarPorCampo,
    datosDeLaRevision,
    filtrarPorCampo,
    primeros,
    radicadosQueFaltan,
    rotuloDelCampo,
    trabajosAConsultar,
    type DatoDelTrabajo,
    type RespuestasDeDatos
  } from '$lib/datos';
  import { nombresPorMirar, radicadosPorMirar, reDecididosPorAuditar, whereItLanded } from '$lib/revision';
  import { enlaceAlDocumento } from '$lib/navegacion.svelte';
  import type { DatoPorRevisar, Job, NombreGuardado, ReDecididoGuardado } from '$lib/types';

  /**
   * The queue of what the machine refused to guess at.
   *
   * Every other screen answers "what did it do". This one answers "what needs
   * me", which for the person running the archive is the only question with a
   * deadline attached. Buried one document at a time it was invisible; gathered
   * here it is a morning's work with an end.
   */

  interface Item {
    job: Job;
    page: number;
    reason: string;
    family: string;
    /** El PDF en el que quedó archivada la página, si se llegó a escribir uno. */
    file: string | null;
    /** El número de la unidad documental que se llevó la página. */
    code: string | null;
  }


  /** Reasons collapse into families, because the fix differs by family. */
  const FAMILIES: { key: string; match: RegExp; label: string; advice: string }[] = [
    // Los dos revisores comunes a todas las habilidades (2026-11-17), primero:
    // su nota puede citar otras palabras de la lista («conflicto»…).
    {
      key: 'revisor-de-nombres',
      match: /^revisor de nombres|se leyó distinto en cada zona/i,
      label: 'Revisor de nombres',
      advice:
        'Nombres que las lecturas no confirmaron. Se miran arriba, en «Datos por confirmar», con la imagen del renglón: confirmar o corregir quita la página de esta lista.'
    },
    {
      key: 'revisor-de-re',
      match: /^RE por confirmar|RE escrito a mano|sin su RE|el RE leído a mano/i,
      label: 'Revisor de RE',
      advice:
        'El RE del documento no se pudo asegurar con la evidencia de sus hojas: un solo lector, una corrección o el de su trámite. Se confirma arriba, en «RE por confirmar», viendo la hoja del sello.'
    },
    {
      key: 'revisor-de-fechas',
      match: /^revisor de fechas/i,
      label: 'Revisor de fechas',
      advice:
        'La fecha inicial o la final del documento no se pudo confirmar en su papel, o la que trae choca con la del documento. Hay que mirar la hoja y corregir el FUID si hace falta.'
    },
    {
      key: 'sin-codigo',
      match: /sin código de resolución/i,
      label: 'Sin resolución antes de la página',
      advice:
        'Páginas que llegaron antes del primer encabezado. Están en el PDF de cuarentena del documento; hay que decidir a qué resolución pertenecen.'
    },
    {
      key: 'conflicto',
      match: /conflicto/i,
      label: 'Números en conflicto',
      advice:
        'La página tenía más de un número candidato y ninguno ganó con claridad. Suele ser una cita en el cuerpo compitiendo con el encabezado.'
    },
    {
      key: 'no-copiada',
      match: /no pudo copiarse/i,
      label: 'No se pudo copiar al PDF',
      advice:
        'El PDF de origen tiene objetos dañados en esa página. El resto del documento sí se escribió; esa página falta en su resolución.'
    },
    {
      key: 'no-procesada',
      match: /no pudo procesarse/i,
      label: 'No se pudo leer',
      advice: 'La página no se pudo abrir ni rasterizar. Suele necesitar volver a escanearse.'
    }
  ];

  function familyOf(reason: string): string {
    return FAMILIES.find((family) => family.match.test(reason))?.key ?? 'otro';
  }

  const items = $derived.by((): Item[] => {
    const out: Item[] = [];
    for (const job of jobStore.reviewable) {
      for (const entry of pendientes(job.report)) {
        out.push({
          job,
          page: entry.page,
          reason: entry.reason,
          family: familyOf(entry.reason),
          ...whereItLanded(job, entry.page)
        });
      }
    }
    return out;
  });

  const resueltosDelAgente = $derived.by(() =>
    jobStore.reviewable.flatMap((job) =>
      resueltos(job.report).map((aviso) => ({
        job,
        page: aviso.page,
        accion: aviso.resuelto?.accion ?? '',
        conclusion: aviso.resuelto?.conclusion ?? ''
      }))
    )
  );

  let filter = $state<string>('todas');
  const shown = $derived(filter === 'todas' ? items : items.filter((i) => i.family === filter));

  const counts = $derived.by(() => {
    const tally: Record<string, number> = {};
    for (const item of items) tally[item.family] = (tally[item.family] ?? 0) + 1;
    return tally;
  });

  /** Grouped by document, because that is the unit somebody opens to fix it. */
  const byDocument = $derived.by(() => {
    const buckets = new Map<string, { job: Job; items: Item[] }>();
    for (const item of shown) {
      let bucket = buckets.get(item.job.id);
      if (!bucket) buckets.set(item.job.id, (bucket = { job: item.job, items: [] }));
      bucket.items.push(item);
    }
    for (const bucket of buckets.values()) bucket.items.sort((a, b) => a.page - b.page);
    return [...buckets.values()];
  });

  const failedDocuments = $derived(jobStore.reviewable.filter((job) => job.state === 'failed'));

  /**
   * Los nombres que la máquina no aseguró, de cualquier habilidad con persona
   * (2026-11-17): se confirman o se corrigen aquí, viendo el renglón. Los de la
   * cola de siempre se quedan abajo, con su motivo.
   *
   * Los de los trabajos que ya no están en memoria llegan guardados en disco:
   * tras un reinicio, o porque la corrida sacó de la memoria a los viejos. Se
   * piden al entrar y tras corregir uno de ellos.
   */
  let guardados = $state<NombreGuardado[]>([]);
  async function pedirLosGuardados() {
    try {
      guardados = await fetchNombresGuardados();
    } catch {
      // Sin ellos, la pantalla enseña los de los trabajos en memoria, como antes.
    }
  }
  $effect(() => {
    void pedirLosGuardados();
  });
  const nombres = $derived(nombresPorMirar(jobStore.reviewable, guardados));

  /**
   * Los datos por confirmar de cada trabajo -- nombre, cédula, fecha, número
   * del acta, folio y RE -- (2026-11-28, el agente que aprende). Se piden uno
   * por trabajo, cuatro a la vez, y sólo se vuelven a pedir cuando cambia lo
   * que el trabajo tiene por revisar (`firma`) o tras guardar uno de los suyos.
   * Un trabajo cuyo servicio no los da (anterior a la revisión 29) enseña sus
   * nombres como antes: los nombres siguen funcionando con cualquier servicio.
   */
  const trabajos = $derived(trabajosAConsultar(jobStore.reviewable, guardados));
  let respuestas = $state<RespuestasDeDatos>({});
  /** La firma con que se pidió cada trabajo: no es estado de la pantalla, sólo memoria de lo pedido. */
  const pedidos = new Map<string, string>();
  /** El turno de la última petición de cada trabajo: una respuesta vieja no pisa una nueva. */
  const turnos = new Map<string, number>();

  async function pedirLosDatos(jobId: string) {
    const turno = (turnos.get(jobId) ?? 0) + 1;
    turnos.set(jobId, turno);
    let lista: DatoPorRevisar[] | null;
    try {
      lista = await fetchDatosPorRevisar(jobId);
    } catch {
      // Un servicio anterior a la revisión 29, o un fallo: sus nombres, como antes.
      lista = null;
    }
    if (turnos.get(jobId) === turno) respuestas[jobId] = lista;
  }

  $effect(() => {
    const nuevos = trabajos.filter((trabajo) => pedidos.get(trabajo.jobId) !== trabajo.firma);
    if (!nuevos.length) return;
    for (const trabajo of nuevos) pedidos.set(trabajo.jobId, trabajo.firma);
    void withConcurrency(nuevos, 4, (trabajo) => pedirLosDatos(trabajo.jobId));
  });

  /** Tras guardar un dato: su trabajo otra vez y, si era de los guardados en disco, la lista guardada. */
  function trasGuardar(item: DatoDelTrabajo) {
    void pedirLosDatos(item.jobId);
    if (item.guardado) void pedirLosGuardados();
  }

  const datos = $derived(datosDeLaRevision(trabajos, respuestas, nombres));
  const cuentaPorCampo = $derived(contarPorCampo(datos));
  const campos = $derived(camposPresentes(datos));
  let campoElegido = $state('todos');
  /** Si el campo elegido se quedó sin datos, se vuelve a «Todos». */
  const campoVisto = $derived(campoElegido === 'todos' || cuentaPorCampo[campoElegido] ? campoElegido : 'todos');
  const libros = $derived(agruparPorLibro(filtrarPorCampo(datos, campoVisto)));
  /** Cuántos se enseñan a la vez: cada uno trae su imagen. */
  const DATOS_A_LA_VEZ = 24;
  let datosVisibles = $state(DATOS_A_LA_VEZ);
  const enPantalla = $derived(primeros(libros, datosVisibles));
  const totalVisto = $derived(libros.reduce((suma, libro) => suma + libro.total, 0));

  /** Los RE que la máquina sólo propone (2026-11-18): se confirman viendo la hoja del sello. */
  const radicados = $derived(radicadosQueFaltan(radicadosPorMirar(jobStore.reviewable), datos));
  let radicadosVisibles = $state(24);
  /**
   * Los RE que el agente decidió con confianza baja (2026-11-23): se auditan por
   * muestreo y se cambian aquí si hace falta. Los de los trabajos que ya no
   * están en memoria llegan guardados en disco, como los nombres.
   */
  let reGuardados = $state<ReDecididoGuardado[]>([]);
  $effect(() => {
    fetchReDecididos()
      .then((lista) => (reGuardados = lista))
      .catch(() => {
        // Sin ellos, los de los trabajos en pantalla.
      });
  });
  const reDecididos = $derived(reDecididosPorAuditar(jobStore.finished, reGuardados));
  let reDecididosVisibles = $state(24);

</script>

<EncabezadoDePagina
  titulo="Revisión"
  descripcion="Lo que el separador no quiso adivinar. Nada de esto es un error del programa: son páginas donde la evidencia no alcanzó, y adivinar habría metido páginas ajenas en una resolución real sin que nadie se enterara. Una página sin encabezado no aparece aquí: es la vuelta de un folio o un anexo, y su sitio es el PDF de la resolución que venía abierta."
/>

{#if failedDocuments.length}
  <section class="failed">
    <h2 class="caps band">
      Documentos que no se pudieron procesar (<span class="tabular">{failedDocuments.length}</span>)
    </h2>
    <ul>
      {#each failedDocuments as job (job.id)}
        <li>
          <a href={enlaceAlDocumento(job.id, 'revision')}>{job.filename}</a>
          <span class="motivo">{job.error}</span>
        </li>
      {/each}
    </ul>
  </section>
{/if}

{#if datos.length}
  <section class="nombres-por-mirar" aria-labelledby="datos-por-confirmar">
    <h2 class="caps band" id="datos-por-confirmar">
      Datos por confirmar (<span class="tabular">{datos.length}</span>)
    </h2>
    <p class="advice">
      Nombres, cédulas, fechas, números de acta, folios y RE que la máquina no pudo asegurar: las lecturas no
      coincidieron, no se leyeron o la máquina los corrigió. Van por libro y, dentro, por dato, con las dudas
      primero. Mire el recorte, pulse la lectura buena o escríbala, y pulse «Confirmar» o «Corregir». Cambian a la
      vez la fila, el PDF, el FUID y la entrega, y lo que usted diga queda para que el agente aprenda a leer esa
      letra.
    </p>

    {#if campos.length > 1}
      <!-- Los filtros por dato son el control segmentado común, como los de la cola. -->
      <div class="segmented filters" role="tablist" aria-label="Dato">
        <button
          role="tab"
          aria-selected={campoVisto === 'todos'}
          class:current={campoVisto === 'todos'}
          onclick={() => (campoElegido = 'todos')}
        >
          Todos <b class="tabular">{datos.length}</b>
        </button>
        {#each campos as campo (campo)}
          <button
            role="tab"
            aria-selected={campoVisto === campo}
            class:current={campoVisto === campo}
            onclick={() => (campoElegido = campo)}
          >
            {rotuloDelCampo(campo)} <b class="tabular">{cuentaPorCampo[campo]}</b>
          </button>
        {/each}
      </div>
    {/if}

    {#each enPantalla as libro (libro.jobId)}
      <section class="libro" aria-label={`Datos por confirmar de ${libro.documento}`}>
        <header class="doc">
          <a class="name" href={enlaceAlDocumento(libro.jobId, 'revision')} title={libro.documento}>
            {libro.documento}
          </a>
          <span class="pill {libro.dudas ? 'pill-warn' : 'pill-neutral'} tabular count">
            {libro.total}
            {libro.total === 1 ? 'dato' : 'datos'}{libro.dudas ? ` · ${libro.dudas} sin confirmar` : ''}
          </span>
        </header>
        {#each libro.campos as grupo (grupo.campo)}
          <h3 class="caps campo-del-libro">
            {grupo.rotulo} <span class="tabular">({grupo.datos.length})</span>
          </h3>
          <div class="grid-de-nombres">
            {#each grupo.datos as item (claveDelDato(item))}
              <DatoAMirar
                jobId={item.jobId}
                documento={item.documento}
                dato={item.dato}
                viejo={item.viejo}
                onguardado={() => trasGuardar(item)}
              />
            {/each}
          </div>
        {/each}
      </section>
    {/each}
    {#if totalVisto > datosVisibles}
      <button class="btn btn-tonal btn-sm mas" onclick={() => (datosVisibles += DATOS_A_LA_VEZ)}>
        Ver {Math.min(DATOS_A_LA_VEZ, totalVisto - datosVisibles)} más
      </button>
    {/if}
  </section>
{/if}

{#if radicados.length}
  <section class="nombres-por-mirar">
    <h2 class="caps band">
      RE por confirmar (<span class="tabular">{radicados.length}</span>)
    </h2>
    <p class="advice">
      Documentos cuyo RE no se pudo asegurar con la evidencia de sus propias hojas: los dos lectores no coincidieron,
      una regla lo corrigió o es el de su trámite. La máquina no lo pone: lo propone. Mire la hoja del sello, pulse
      el candidato correcto o escriba el RE, y pulse «Confirmar». Cambian a la vez el nombre del PDF, el índice y la
      entrega.
    </p>
    <div class="grid-de-nombres">
      {#each radicados.slice(0, radicadosVisibles) as { jobId, documento, pagina, motivo, candidatos, archivo } (`${jobId}-${pagina}`)}
        <ReAMirar {jobId} {documento} {pagina} {motivo} {candidatos} {archivo} />
      {/each}
    </div>
    {#if radicados.length > radicadosVisibles}
      <button class="btn btn-tonal btn-sm mas" onclick={() => (radicadosVisibles += 24)}>
        Ver {Math.min(24, radicados.length - radicadosVisibles)} más
      </button>
    {/if}
  </section>
{/if}

{#if reDecididos.length}
  <section class="nombres-por-mirar">
    <h2 class="caps band">
      RE decididos con confianza baja — para auditar (<span class="tabular">{reDecididos.length}</span>)
    </h2>
    <p class="advice">
      El agente los puso solo: las lecturas no coincidían y eligió el más probable, o su auditor no sostuvo lo que
      propuso. No hace falta confirmarlos; mire una muestra y, si alguno no es, escriba el RE de la hoja y pulse
      «Confirmar»: cambian a la vez el PDF, la constancia y los índices.
    </p>
    <div class="grid-de-nombres">
      {#each reDecididos.slice(0, reDecididosVisibles) as { jobId, documento, pagina, motivo, candidatos, archivo } (`d-${jobId}-${pagina}`)}
        <ReAMirar {jobId} {documento} {pagina} {motivo} {candidatos} {archivo} />
      {/each}
    </div>
    {#if reDecididos.length > reDecididosVisibles}
      <button class="btn btn-tonal btn-sm mas" onclick={() => (reDecididosVisibles += 24)}>
        Ver {Math.min(24, reDecididos.length - reDecididosVisibles)} más
      </button>
    {/if}
  </section>
{/if}

{#if resueltosDelAgente.length}
  <!-- Lo que el agente resolvió por su cuenta (2026-11-23): sólo se mira, no
       se confirma. El detalle va también al Excel «Decisiones del agente». -->
  <details class="panel resueltos">
    <summary>
      Resueltos por el agente <b class="tabular">{resueltosDelAgente.length}</b>
    </summary>
    <ul class="reasons">
      {#each resueltosDelAgente as item, index (`${item.job.id}-${item.page}-${index}`)}
        <li>
          <span class="page-no tabular">Pág. {item.page}</span>
          <span class="detail">
            <span class="why">{item.job.filename} · {item.accion}: {item.conclusion}</span>
          </span>
        </li>
      {/each}
    </ul>
  </details>
{/if}

{#if !items.length && datos.length}
  <!-- Sólo hay datos por confirmar: la cola de siempre está vacía. -->
{:else if !items.length}
  <div class="empty-state">
    <strong>No hay nada pendiente de revisión.</strong>
    {jobStore.reviewable.length
      ? `Los ${jobStore.finished.length} documentos en pantalla se resolvieron enteros.`
      : 'Todavía no se procesó ningún documento en esta sesión.'}
  </div>
{:else}
  <!-- Los filtros por motivo son el control segmentado común: el elegido lo
       marca `aria-selected`, que es lo que la clase ya sabe pintar. -->
  <div class="segmented filters" role="tablist" aria-label="Motivo">
    <button
      role="tab"
      aria-selected={filter === 'todas'}
      class:current={filter === 'todas'}
      onclick={() => (filter = 'todas')}
    >
      Todas <b class="tabular">{items.length}</b>
    </button>
    {#each FAMILIES as family (family.key)}
      {#if counts[family.key]}
        <button
          role="tab"
          aria-selected={filter === family.key}
          class:current={filter === family.key}
          onclick={() => (filter = family.key)}
        >
          {family.label} <b class="tabular">{counts[family.key]}</b>
        </button>
      {/if}
    {/each}
  </div>

  {#if filter !== 'todas'}
    {@const family = FAMILIES.find((f) => f.key === filter)}
    {#if family}
      <p class="advice">{family.advice}</p>
    {/if}
  {/if}

  <div class="documents">
    {#each byDocument as bucket (bucket.job.id)}
      <article class="panel">
        <header class="doc">
          <a
            class="name"
            href={enlaceAlDocumento(bucket.job.id, 'revision')}
            title={bucket.job.filename}
          >
            {bucket.job.filename}
          </a>
          <!-- El total del documento, no el del filtro: es un hecho del PDF y
               tiene que decir lo mismo se esté mirando el motivo que se esté. -->
          <span class="pill pill-warn tabular count">
            {pendientes(bucket.job.report).length || bucket.items.length} de {bucket.job
              .report?.page_count ?? '?'} páginas
          </span>
          {#if bucket.job.report?.quarantine?.length}
            <a
              class="btn btn-tonal btn-sm"
              href={downloadUrl(bucket.job.id, '_quarantine.pdf')}
              download
              title={`${bucket.job.report.quarantine?.length} páginas en cuarentena`}
            >
              <Icono nombre="descargar" />
              Descargar cuarentena (PDF)
            </a>
          {/if}
        </header>

        <ul class="reasons">
          {#each bucket.items as item, index (`${item.page}-${index}`)}
            <li>
              <span class="page-no tabular">Pág. {item.page}</span>
              <span class="detail">
                <span class="why">{item.reason}</span>
                {#if item.file}
                  <a class="landed" href={downloadUrl(item.job.id, item.file)} download>
                    Quedó en {item.file}
                  </a>
                {:else if item.code}
                  <span class="landed">Quedó en {item.code}</span>
                {/if}
              </span>
            </li>
          {/each}
        </ul>
      </article>
    {/each}
  </div>
{/if}

<style>
  .band {
    margin: 0 0 0.6rem;
    border-bottom: 1px solid var(--rule);
    padding-bottom: 0.4rem;
  }

  .failed {
    margin-bottom: 1.5rem;
  }

  .nombres-por-mirar {
    margin-bottom: 1.5rem;
  }
  .grid-de-nombres {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 26rem), 1fr));
    gap: 0.8rem;
  }
  .mas {
    margin-top: 0.8rem;
  }
  /* Un libro de la Revisión por campo: su nombre arriba y sus datos, campo por campo. */
  .libro {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
    margin-bottom: 1.2rem;
  }
  .libro + .libro {
    border-top: 1px solid var(--rule);
    padding-top: 0.9rem;
  }
  .libro .doc {
    border-bottom: none;
    padding-bottom: 0;
  }
  .campo-del-libro {
    margin: 0.2rem 0 0;
    color: var(--ink-2);
  }
  .failed ul {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .failed li {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.6rem;
    border-left: 2px solid var(--critical);
    padding-left: 0.7rem;
  }
  .failed a {
    font-size: var(--text-md);
    font-weight: 600;
    color: var(--critical);
  }
  /* El motivo del fallo, apagado y en una línea: el documento es lo que se
     busca; el porqué se lee al abrirlo. */
  .motivo {
    overflow: hidden;
    font-size: var(--text-xs);
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .filters {
    margin-bottom: 0.9rem;
  }
  .filters button {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  .filters b {
    font-size: var(--text-xs);
    font-weight: 600;
    color: var(--warning-ink);
  }

  .advice {
    margin: 0 0 1rem;
    max-width: 72ch;
    border-left: 2px solid var(--warning);
    padding-left: 0.75rem;
    font-size: var(--text-md);
    line-height: 1.5;
    color: var(--ink-2);
  }

  .documents {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(23rem, 1fr));
    gap: 0.8rem;
  }
  .doc {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem 0.6rem;
    border-bottom: 1px solid var(--rule);
    padding-bottom: 0.5rem;
  }
  .doc .name {
    overflow: hidden;
    flex: 1;
    min-width: 8rem;
    font-size: var(--text-md);
    font-weight: 600;
    color: inherit;
    text-decoration: none;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .doc .name:hover {
    color: var(--accent);
  }
  .count {
    flex-shrink: 0;
  }

  .reasons {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    margin: 0.6rem 0 0;
    padding: 0;
    list-style: none;
  }
  .reasons li {
    display: grid;
    align-items: baseline;
    gap: 0 0.6rem;
    grid-template-columns: 4.4rem 1fr;
    padding-bottom: 0.3rem;
    border-bottom: 1px solid var(--rule);
    font-size: var(--text-sm);
  }
  .reasons li:last-child {
    padding-bottom: 0;
    border-bottom: none;
  }
  .page-no {
    flex-shrink: 0;
    font-size: var(--text-xs);
    font-weight: 600;
    color: var(--warning-ink);
  }
  .detail {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    min-width: 0;
  }
  .why {
    color: var(--ink-2);
    line-height: 1.4;
  }
  .landed {
    overflow: hidden;
    font-family: var(--font-mono);
    font-size: var(--text-xs);
    color: var(--accent);
    text-decoration: none;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  a.landed:hover {
    text-decoration: underline;
  }
</style>
