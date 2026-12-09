<script lang="ts">
  /**
   * El panel de la garantía que produce el motor de garantía (paralelo a la auditoría).
   *
   * Muestra: totales, hallazgos por etapa y últimos hallazgos.
   * Un aviso visible si `cuadra` es false.
   */
  import StatTile from '$lib/components/StatTile.svelte';
  import Icono from '$lib/components/Icono.svelte';
  import { resumenDeLaGarantia, tonoDelDictamen, etapaEnPalabras } from '$lib/garantia';
  import type { GarantiaDeLaCorrida } from '$lib/types';
  type Tone = 'neutral' | 'good' | 'warning';

  interface Props {
    garantia: GarantiaDeLaCorrida;
  }

  let { garantia }: Props = $props();

  const tono = $derived(tonoDelDictamen(garantia.dictamen));
  const cuadraNo = $derived(!garantia.cuadra);

  // Derivados: la corrida publica la garantía con cada cambio y el panel tiene que seguirla.
  const totales = $derived([
    { label: 'PDF descubiertos', value: garantia.descubiertos, tone: undefined as Tone | undefined },
    { label: 'Pendientes', value: garantia.pendientes ?? 0, tone: undefined as Tone | undefined },
    { label: 'En curso', value: garantia.en_curso, tone: undefined as Tone | undefined },
    { label: 'Cerrados (entregados con constancia)', value: garantia.cerrados, tone: undefined as Tone | undefined },
    { label: 'Ya entregados antes', value: garantia.ya_entregados, tone: undefined as Tone | undefined },
    { label: 'Fallidos', value: garantia.fallidos, tone: garantia.fallidos > 0 ? ('warning' as Tone) : undefined },
    { label: 'Retenidos', value: garantia.retenidos, tone: garantia.retenidos > 0 ? ('warning' as Tone) : undefined },
    { label: 'Páginas del origen', value: garantia.paginas_del_origen, tone: undefined as Tone | undefined },
    { label: 'Páginas entregadas', value: garantia.paginas_entregadas, tone: undefined as Tone | undefined },
    { label: 'Páginas retenidas', value: garantia.paginas_retenidas, tone: undefined as Tone | undefined },
    { label: 'Carpetas sin leer', value: garantia.carpetas_sin_leer, tone: garantia.carpetas_sin_leer > 0 ? ('warning' as Tone) : undefined },
  ]);

  const hallazgosPorEtapa = $derived(
    Object.entries(garantia.hallazgos)
      .filter(([, c]) => c > 0)
      .map(([etapa, cantidad]) => ({ etapa: etapaEnPalabras(etapa), cantidad }))
  );

  const ultimos = $derived(garantia.ultimos_hallazgos ?? []);
</script>

<section class="garantia" data-tono={cuadraNo ? 'bad' : tono}>
  {#if cuadraNo}
    <div class="aviso-cuadre">
      <span class="icono-pequeño" aria-hidden="true"><Icono nombre="aviso" /></span>
      <span>El motor de garantía no cuadra con la auditoría de cierre</span>
    </div>
  {/if}

  <header class="cabeza">
    <span class="marca" aria-hidden="true"><Icono nombre="escudo" /></span>
    <div class="min-w-0">
      <span class="caps">Garantía de la corrida</span>
      <p class="titulo">
        <span class="dictamen" data-tono={tono}>{garantia.dictamen}</span>
        {#if cuadraNo}
          <span class="status-dot bad" aria-hidden="true" title="No cuadra"></span>
        {:else}
          <span class="status-dot good" aria-hidden="true" title="Cuadra"></span>
        {/if}
      </p>
      <p class="resumen">{resumenDeLaGarantia(garantia)}</p>
    </div>
  </header>

  <div class="totales-grid">
    {#each totales as t}
      <StatTile label={t.label} value={t.value} tone={t.tone} />
    {/each}
  </div>

  {#if hallazgosPorEtapa.length > 0}
    <div class="bloque">
      <h3 class="bloque-titulo">Hallazgos por etapa</h3>
      <table class="tabla-simple">
        <thead>
          <tr><th>Etapa</th><th class="num">Cantidad</th></tr>
        </thead>
        <tbody>
          {#each hallazgosPorEtapa as h}
            <tr><td>{h.etapa}</td><td class="num">{h.cantidad}</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}

  {#if ultimos.length > 0}
    <div class="bloque">
      <h3 class="bloque-titulo">Últimos hallazgos</h3>
      <table class="tabla-simple">
        <thead>
          <tr><th>PDF</th><th>Etapa</th><th>Severidad</th><th>Motivo</th></tr>
        </thead>
        <tbody>
          {#each ultimos as u}
            <tr class="severidad-{u.severidad}">
              <td>{u.pdf}</td>
              <td>{etapaEnPalabras(u.etapa)}</td>
              <td>
                <span class="badge severidad-{u.severidad}">{u.severidad}</span>
              </td>
              <td>{u.motivo}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
</section>

<style>
  .garantia {
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem;
    background: var(--bg-elevated);
  }

  .garantia[data-tono="ok"] { border-left: 4px solid var(--ok); }
  .garantia[data-tono="aviso"] { border-left: 4px solid var(--warn); }
  .garantia[data-tono="error"] { border-left: 4px solid var(--bad); }
  .garantia[data-tono="neutro"] { border-left: 4px solid var(--accent); }
  .garantia[data-tono="bad"] { border-left: 4px solid var(--bad); }

  .cabeza {
    display: flex;
    gap: 0.75rem;
    align-items: flex-start;
    margin-bottom: 1rem;
  }

  .marca {
    color: var(--accent);
    flex-shrink: 0;
  }

  .caps {
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--muted);
  }

  .titulo {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 1rem;
    font-weight: 600;
    margin: 0.25rem 0 0.5rem;
  }

  .dictamen {
    text-transform: capitalize;
  }

  .dictamen[data-tono="ok"] { color: var(--ok); }
  .dictamen[data-tono="aviso"] { color: var(--warn); }
  .dictamen[data-tono="error"] { color: var(--bad); }
  .dictamen[data-tono="neutro"] { color: var(--accent); }

  .resumen {
    margin: 0;
    font-size: 0.875rem;
    color: var(--muted);
  }

  .aviso-cuadre {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.5rem 0.75rem;
    margin: -1rem -1rem 1rem;
    background: var(--bad-bg);
    border-bottom: 1px solid var(--bad-border);
    border-radius: 8px 8px 0 0;
    color: var(--bad);
    font-size: 0.875rem;
    font-weight: 500;
  }

  .icono-pequeño { width: 1rem; height: 1rem; flex-shrink: 0; }

  .totales-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 0.5rem;
    margin-bottom: 1rem;
  }

  .bloque {
    margin-top: 1rem;
    padding-top: 1rem;
    border-top: 1px solid var(--border);
  }

  .bloque:first-of-type {
    margin-top: 0;
    padding-top: 0;
    border-top: none;
  }

  .bloque-titulo {
    margin: 0 0 0.5rem;
    font-size: 0.875rem;
    font-weight: 600;
    color: var(--fg);
  }

  .tabla-simple {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.8125rem;
  }

  .tabla-simple th,
  .tabla-simple td {
    padding: 0.375rem 0.5rem;
    text-align: left;
    border-bottom: 1px solid var(--border);
  }

  .tabla-simple th {
    font-weight: 600;
    color: var(--muted);
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }

  .tabla-simple td.num { text-align: right; }

  .badge {
    display: inline-block;
    padding: 0.125rem 0.375rem;
    border-radius: 9999px;
    font-size: 0.6875rem;
    font-weight: 600;
    text-transform: uppercase;
  }

  .badge.severidad-frena { background: var(--bad-bg); color: var(--bad); }
  .badge.severidad-retiene { background: var(--warn-bg); color: var(--warn); }
  .badge.severidad-anota { background: var(--accent-bg); color: var(--accent); }

  tr.severidad-frena td:first-child { border-left: 3px solid var(--bad); }
  tr.severidad-retiene td:first-child { border-left: 3px solid var(--warn); }
  tr.severidad-anota td:first-child { border-left: 3px solid var(--accent); }
</style>