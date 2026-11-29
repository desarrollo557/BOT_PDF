<script lang="ts">
  /**
   * «Aprendizaje»: lo que sabe cada uno de los cuatro modelos del aprendizaje
   * automático local (2026-11-28).
   *
   * El operador eligió que el bot aprenda solo al cerrar cada corrida, sólo con
   * modelos locales, y que un modelo nuevo reemplace al anterior sólo si acierta
   * más con margen -- y vuelva solo al anterior si después empeora --. Aquí se
   * ve, por modelo, qué versión manda, desde cuándo, cuánto acierta contra lo
   * que había antes, con qué datos aprendió y su historial; y qué aprendió y
   * qué cambió en la última corrida. Con la verdad por delante: hay pocas
   * etiquetas de oro y el margen mejora a medida que hay datos.
   */
  import { onDestroy, onMount } from 'svelte';
  import { cancelarAprendizaje, fetchAprendizaje } from '$lib/api';
  import {
    datosTexto,
    describirSuceso,
    estadoDelModelo,
    fechaCorta,
    porcentaje,
    puntos,
    referenciaDe,
    tonoDelSuceso
  } from '$lib/aprendizaje';
  import EncabezadoDePagina from '$lib/components/EncabezadoDePagina.svelte';
  import type { EstadoDelAprendizaje } from '$lib/types';

  /** Cada cuánto se vuelve a preguntar mientras hay un entrenamiento en curso. */
  const CADA = 5000;

  let estado = $state<EstadoDelAprendizaje | null>(null);
  let cargando = $state(true);
  let error = $state<string | null>(null);
  let cancelando = $state(false);
  let reloj: ReturnType<typeof setInterval> | null = null;

  async function cargar(): Promise<void> {
    const nuevo = await fetchAprendizaje();
    cargando = false;
    if (nuevo === null) {
      error = 'El servicio no contestó. Si se acaba de actualizar, reinícielo.';
      return;
    }
    error = null;
    estado = nuevo;
  }

  async function cancelar(): Promise<void> {
    cancelando = true;
    try {
      await cancelarAprendizaje();
    } catch (fallo) {
      error = fallo instanceof Error ? fallo.message : String(fallo);
    } finally {
      cancelando = false;
      await cargar();
    }
  }

  onMount(() => {
    void cargar();
    reloj = setInterval(() => {
      if (estado?.en_curso) void cargar();
    }, CADA);
  });
  onDestroy(() => {
    if (reloj) clearInterval(reloj);
  });

  const ultimo = $derived(estado?.ultimo_entrenamiento ?? null);
</script>

<svelte:head><title>Aprendizaje · Folia</title></svelte:head>

<section class="pagina">
  <EncabezadoDePagina
    titulo="Aprendizaje"
    descripcion="Lo que el bot aprende solo, al cerrar cada corrida, con modelos que corren en este equipo."
  />

  {#if cargando}
    <div class="panel"><p class="muted">Cargando…</p></div>
  {:else if error && !estado}
    <div class="panel panel-bad" role="alert">{error}</div>
  {:else if estado}
    <p class="nota">{estado.aviso}</p>
    {#if error}<p class="inline-error" role="alert">{error}</p>{/if}

    <div class="panel resumen">
      <div class="cifras">
        <div class="stat">
          <span class="stat-label">Al cerrar cada corrida</span>
          <span class="stat-value">{estado.al_cerrar ? 'Aprende' : 'Apagado'}</span>
        </div>
        <div class="stat">
          <span class="stat-label">Adopta si mejora</span>
          <span class="stat-value tabular">{porcentaje(estado.reglas.margen_de_adopcion)}</span>
          <span class="stat-note">con {estado.reglas.minimo_de_casos} casos o más</span>
        </div>
        <div class="stat">
          <span class="stat-label">Vuelve atrás si cae</span>
          <span class="stat-value tabular">{porcentaje(estado.reglas.caida_para_retroceder)}</span>
          <span class="stat-note">medido con {estado.reglas.minimo_en_vivo} casos nuevos</span>
        </div>
        <div class="stat">
          <span class="stat-label">Muestras guardadas</span>
          <span class="stat-value tabular">{estado.muestras.formato ?? 0} hojas</span>
          <span class="stat-note">{estado.muestras.costuras ?? 0} costuras · {estado.muestras.corridas ?? 0} corridas</span>
        </div>
      </div>
      {#if estado.en_curso}
        <div class="en-curso">
          <span class="status-dot" aria-hidden="true"></span>
          <span>Aprendiendo de la corrida {estado.en_curso.corrida ?? ''} desde {fechaCorta(estado.en_curso.inicio)}</span>
          <button class="btn btn-sm btn-ghost" onclick={cancelar} disabled={cancelando || estado.en_curso.cancelando}>
            {estado.en_curso.cancelando || cancelando ? 'Parando…' : 'Parar'}
          </button>
        </div>
      {/if}
    </div>

    <h2 class="caps">Los cuatro modelos</h2>
    <div class="modelos">
      {#each estado.modelos as modelo (modelo.nombre)}
        {@const suyo = estadoDelModelo(modelo)}
        {@const referencia = referenciaDe(modelo)}
        <article class="panel modelo">
          <header>
            <h3>{modelo.titulo}</h3>
            <span class="pill pill-sm {suyo.tono === 'good' ? 'pill-good' : suyo.tono === 'warn' ? 'pill-warn' : 'pill-neutral'}">
              {suyo.etiqueta}
            </span>
          </header>
          <p class="muted">Se mide: {modelo.metrica}.</p>
          {#if modelo.activo}
            <p>
              En uso la <strong>v{modelo.activo.version}</strong> desde {fechaCorta(modelo.activo.desde)}, que al
              adoptarla acertaba <strong class="tabular">{porcentaje(modelo.activo.metrica_al_adoptar)}</strong>.
            </p>
          {/if}
          {#if modelo.ultima}
            <dl class="medidas">
              <div>
                <dt>Última versión</dt>
                <dd>v{modelo.ultima.version} · {fechaCorta(modelo.ultima.creado)}</dd>
              </div>
              <div>
                <dt>Acierta</dt>
                <dd class="tabular">{porcentaje(modelo.ultima.metricas.metrica)} en {modelo.ultima.metricas.casos ?? 0} casos</dd>
              </div>
              <div>
                <dt>Antes ({referencia.etiqueta})</dt>
                <dd class="tabular">
                  {porcentaje(referencia.valor)} · {puntos(modelo.ultima.metricas.metrica, referencia.valor)}
                </dd>
              </div>
              <div>
                <dt>Aprendió con</dt>
                <dd>{datosTexto(modelo.ultima.datos)}</dd>
              </div>
            </dl>
            {#if modelo.ultima.veredicto}<p class="veredicto">{modelo.ultima.veredicto}</p>{/if}
          {:else}
            <p class="muted">Todavía no hay datos para entrenarlo: los irá juntando cada corrida.</p>
          {/if}
          {#if modelo.historial.length}
            <details>
              <summary>Historial ({modelo.historial.length})</summary>
              <ol class="historial">
                {#each [...modelo.historial].reverse() as suceso, i (i)}
                  <li>
                    <span class="status-dot status-dot-sm {tonoDelSuceso(suceso.evento)}" aria-hidden="true"></span>
                    <span class="cuando">{fechaCorta(suceso.fecha)}</span>
                    <span>{describirSuceso(suceso)}</span>
                  </li>
                {/each}
              </ol>
            </details>
          {/if}
        </article>
      {/each}
    </div>

    <h2 class="caps">La última corrida</h2>
    {#if ultimo}
      <div class="panel">
        <p class="muted">
          Corrida {ultimo.corrida ?? '—'} · de {fechaCorta(ultimo.inicio)} a {fechaCorta(ultimo.fin)}
        </p>
        <ul class="ultima">
          {#each estado.modelos as modelo (modelo.nombre)}
            {@const hizo = ultimo.modelos[modelo.nombre]}
            {#if hizo}
              <li>
                <strong>{modelo.titulo}:</strong>
                {describirSuceso({ modelo: modelo.nombre, evento: hizo.estado, version: hizo.version, motivo: hizo.motivo })}
                {#if hizo.retroceso}<span class="pill pill-sm pill-warn">volvió atrás</span>{/if}
              </li>
            {/if}
          {/each}
        </ul>
      </div>
    {:else}
      <div class="panel empty-state">
        <p>Todavía no ha cerrado ninguna corrida con el aprendizaje encendido.</p>
      </div>
    {/if}
  {/if}
</section>

<style>
  .pagina {
    display: grid;
    gap: 1rem;
    max-width: 72rem;
    margin: 0 auto;
    padding: 0 1rem 2rem;
  }
  .resumen {
    display: grid;
    gap: 0.75rem;
  }
  .cifras {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
    gap: 0.75rem;
  }
  .en-curso {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
  }
  .modelos {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr));
    gap: 1rem;
  }
  .modelo {
    display: grid;
    gap: 0.5rem;
    align-content: start;
  }
  .modelo header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }
  .modelo h3 {
    margin: 0;
    font-size: 1rem;
  }
  .medidas {
    display: grid;
    gap: 0.25rem;
    margin: 0;
  }
  .medidas div {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0.5rem;
  }
  .medidas dt {
    color: var(--muted, inherit);
  }
  .medidas dd {
    margin: 0;
  }
  .veredicto {
    font-size: 0.875rem;
    margin: 0;
  }
  .historial,
  .ultima {
    display: grid;
    gap: 0.35rem;
    margin: 0.5rem 0 0;
    padding: 0;
    list-style: none;
    font-size: 0.875rem;
  }
  .historial li {
    display: flex;
    gap: 0.5rem;
    align-items: baseline;
  }
  .cuando {
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .muted {
    margin: 0;
    opacity: 0.8;
  }
  h2 {
    margin: 0.5rem 0 0;
  }
</style>
