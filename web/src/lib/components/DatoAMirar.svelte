<script lang="ts">
  import { corregirDato, corregirNombre, recorteDelDatoUrl, renglonDelNombreUrl } from '$lib/api';
  import { avisos as avisosFlotantes } from '$lib/avisos.svelte';
  import {
    armarElPut,
    campoConocido,
    candidatosDistintos,
    esConfirmacion,
    esDuda,
    lecturasDistintas,
    normalizarDato,
    rotuloDelCampo,
    validarDato
  } from '$lib/datos';
  import { enlaceAlDocumento } from '$lib/navegacion.svelte';
  import type { DatoPorRevisar } from '$lib/types';

  /**
   * Un dato que la máquina no aseguró -- nombre, cédula, fecha, número del
   * acta, folio o RE -- con la zona del papel donde está escrito (2026-11-28,
   * el agente que aprende, fase 1). Generaliza lo que era la tarjeta del nombre.
   *
   * El operador lo mira, pulsa la lectura buena o lo escribe, y lo confirma o
   * lo corrige. El servicio lo aplica a la fila, al PDF, al FUID, a la entrega
   * y a la constancia, y lo anota en la memoria del agente: cada corrección le
   * enseña a leer esa mano. La lógica -- escribir, validar, armar el PUT -- está
   * en `datos.ts`; aquí sólo se pinta.
   */
  interface Props {
    jobId: string;
    /** El documento del trabajo, como lo reconoce el operador. */
    documento: string;
    dato: DatoPorRevisar;
    /**
     * Si llegó por la Revisión de nombres de antes (un servicio anterior a la
     * revisión 29): el renglón y el PUT del nombre en lugar de los del dato.
     */
    viejo?: boolean;
    /** Tras guardar: la página vuelve a pedir los datos del trabajo, y éste sale de la lista. */
    onguardado?: () => void;
  }

  let { jobId, documento, dato, viejo = false, onguardado }: Props = $props();

  const id = $props.id();
  const conocido = $derived(campoConocido(dato.campo));
  const rotulo = $derived(rotuloDelCampo(dato.campo));
  const dudoso = $derived(esDuda(dato));
  const recorte = $derived(
    viejo && dato.campo === 'nombre' ? renglonDelNombreUrl(jobId, dato.n) : recorteDelDatoUrl(jobId, dato.n, dato.campo)
  );

  // Se siembra con lo leído, y se vuelve a sembrar si el servicio lo cambia.
  let valor = $state('');
  let sembrado = $state<string | null>(null);
  $effect(() => {
    const actual = dato.leido ?? '';
    if (actual !== sembrado) {
      sembrado = actual;
      valor = actual;
    }
  });

  let casilla = $state<HTMLInputElement | null>(null);
  let ocupado = $state(false);
  let hecho = $state(false);
  let error = $state<string | null>(null);
  let avisos = $state<string[]>([]);
  let sinImagen = $state(false);

  const falta = $derived(validarDato(dato.campo, valor));
  const confirma = $derived(esConfirmacion(dato, valor));
  const escrito = $derived(normalizarDato(dato.campo, valor));
  const lecturas = $derived(lecturasDistintas(dato));
  const deLaIa = $derived(dato.ia ? normalizarDato(dato.campo, dato.ia) : '');
  const candidatos = $derived(candidatosDistintos(dato));

  /** Lo que pulsó el operador entra en la casilla, y la casilla queda lista para Enter. */
  function elegir(opcion: string) {
    valor = opcion;
    error = null;
    casilla?.focus();
  }

  async function guardar() {
    const cuerpo = armarElPut(dato, valor);
    if (ocupado || hecho || !cuerpo) return;
    ocupado = true;
    error = null;
    try {
      const respuesta =
        viejo && dato.campo === 'nombre'
          ? await corregirNombre(jobId, dato.n, cuerpo.valor)
          : await corregirDato(jobId, dato.n, dato.campo, cuerpo);
      avisos = respuesta.avisos ?? [];
      hecho = true;
      // La tarjeta sale de la lista al volver a pedirla: lo que no se pudo
      // hacer se dice también en un aviso flotante, para que no se pierda.
      if (avisos.length) {
        avisosFlotantes.mostrar('aviso', `${rotulo} de ${documento}: guardado con avisos`, avisos.join(' · '));
      }
      onguardado?.();
    } catch (problema) {
      error = (problema as Error).message;
    } finally {
      ocupado = false;
    }
  }
</script>

<article class="panel dato" aria-label={`${rotulo} de ${documento}${dato.pagina ? `, página ${dato.pagina}` : ''}`}>
  {#if !sinImagen}
    <img
      class="recorte"
      src={recorte}
      alt={`${rotulo}: donde está escrito en el papel${dato.pagina ? `, página ${dato.pagina}` : ''}`}
      loading="lazy"
      onerror={() => (sinImagen = true)}
    />
  {:else}
    <p class="sin-imagen">El PDF de este dato ya no está en el servicio: mírelo en el destino.</p>
  {/if}

  <div class="cabeza">
    <span class="pill {dudoso ? 'pill-warn' : 'pill-neutral'}">{dudoso ? 'Sin confirmar' : 'Corregido'}</span>
    <a class="documento" href={enlaceAlDocumento(jobId, 'revision')} title={documento}>{documento}</a>
    {#if dato.pagina}
      <span class="paginas tabular">pág. {dato.pagina}</span>
    {/if}
    {#if typeof dato.seguridad === 'number'}
      <span class="pill pill-neutral tabular" title="Lo que el bot confía en esta lectura">
        Seguridad {Math.round(dato.seguridad * 100)} %
      </span>
    {/if}
  </div>
  {#if dato.alternativas?.length}
    <p class="nota-del-dato">
      También podría decir:
      {dato.alternativas.map((a) => `${a.valor}${typeof a.probabilidad === 'number' ? ` (${Math.round(a.probabilidad * 100)} %)` : ''}`).join(' · ')}
    </p>
  {/if}
  {#if dato.motivo}
    <p class="nota-del-dato">{dato.motivo}</p>
  {/if}
  {#if dato.archivo}
    <p class="nota-del-dato">Quedó en {dato.archivo}.</p>
  {/if}

  {#if lecturas.length}
    <div class="opciones" role="group" aria-label="Lo que leyó cada lector">
      <span class="caps">Lecturas</span>
      {#each lecturas as opcion (opcion.valor)}
        <button
          class="btn btn-ghost btn-sm"
          title={`Lo leyó: ${opcion.motores.join(', ')}`}
          aria-pressed={opcion.valor === escrito}
          onclick={() => elegir(opcion.valor)}
          disabled={ocupado || hecho}
        >
          {opcion.valor}
          {#if opcion.motores.length > 1}
            <span class="coinciden tabular" aria-label={`${opcion.motores.length} lectores coinciden`}
              >×{opcion.motores.length}</span
            >
          {/if}
        </button>
      {/each}
    </div>
  {/if}

  {#if deLaIa}
    <div class="opciones" role="group" aria-label="Lo que dijo la IA mirando el recorte">
      <span class="caps">La IA</span>
      <button
        class="btn btn-ghost btn-sm"
        aria-pressed={deLaIa === escrito}
        onclick={() => elegir(deLaIa)}
        disabled={ocupado || hecho}>{deLaIa}</button
      >
    </div>
  {/if}

  {#if candidatos.length}
    <div class="opciones" role="group" aria-label="Otras formas posibles">
      <span class="caps">{dato.campo === 'nombre' ? 'Padrón' : 'Candidatos'}</span>
      {#each candidatos as candidato (candidato)}
        <button
          class="btn btn-ghost btn-sm"
          aria-pressed={candidato === escrito}
          onclick={() => elegir(candidato)}
          disabled={ocupado || hecho}>{candidato}</button
        >
      {/each}
    </div>
  {/if}

  <label class="campo">
    <span class="caps">{conocido?.etiqueta ?? rotulo}</span>
    <input
      bind:this={casilla}
      class="input input-sm"
      class:tabular={dato.campo !== 'nombre'}
      bind:value={valor}
      spellcheck="false"
      autocomplete="off"
      inputmode={conocido?.teclado ?? 'text'}
      placeholder={conocido?.ejemplo}
      aria-invalid={!!falta}
      aria-describedby={falta ? `${id}-falta` : undefined}
      disabled={hecho}
      onkeydown={(evento) => evento.key === 'Enter' && guardar()}
    />
  </label>

  <div class="acciones">
    <button class="btn btn-primary btn-sm" onclick={guardar} disabled={ocupado || hecho || !!falta}>
      {ocupado ? 'Guardando…' : hecho ? 'Guardado' : confirma ? 'Confirmar' : 'Corregir'}
    </button>
    {#if falta && !hecho}
      <span class="falta" id={`${id}-falta`}>{falta}</span>
    {/if}
  </div>

  {#if error}
    <p class="error" role="alert">{error}</p>
  {/if}
  {#each avisos as aviso (aviso)}
    <p class="aviso">{aviso}</p>
  {/each}
</article>

<style>
  .dato {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
  }
  .recorte {
    display: block;
    width: 100%;
    max-height: 22rem;
    object-fit: contain;
    object-position: top left;
    border: 1px solid var(--rule);
    border-radius: var(--radius-sm);
    background: #fff;
  }
  .sin-imagen,
  .nota-del-dato {
    margin: 0;
    font-size: var(--text-xs);
    color: var(--muted);
  }
  .cabeza {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem 0.6rem;
  }
  .documento {
    overflow: hidden;
    flex: 1;
    min-width: 8rem;
    font-size: var(--text-sm);
    font-weight: 600;
    color: inherit;
    text-decoration: none;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .documento:hover {
    color: var(--accent);
  }
  .paginas {
    font-size: var(--text-xs);
    color: var(--muted);
  }
  .campo {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }
  .opciones {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.3rem;
  }
  .opciones .btn {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* La opción que está en la casilla: el mismo tinte que la elegida de un control segmentado. */
  .opciones .btn[aria-pressed='true'] {
    background: var(--accent-soft);
    color: var(--accent);
  }
  .coinciden {
    margin-left: 0.25rem;
    font-size: var(--text-xs);
    color: var(--muted);
  }
  .acciones {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.6rem;
  }
  .falta,
  .aviso {
    margin: 0;
    font-size: var(--text-xs);
    color: var(--warning-ink);
  }
  .error {
    margin: 0;
    font-size: var(--text-sm);
    color: var(--critical);
  }
</style>
