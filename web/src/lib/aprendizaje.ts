/**
 * Cómo se dice en la pantalla «Aprendizaje» lo que sabe cada modelo (2026-11-28).
 *
 * Los cuatro modelos del aprendizaje automático local se entrenan solos al
 * cerrar cada corrida y sólo reemplazan al anterior si aciertan más con margen.
 * Aquí, sin pintar nada, las palabras: el porcentaje con coma, la diferencia
 * en puntos contra lo que mandaba antes, el estado de cada modelo y cada
 * suceso de su historial en lenguaje del operador.
 */
import type { DatosDelModelo, ModeloDeAprendizaje, SucesoDelModelo } from './types';

/** «73,0 %», o «—» si no hay número. */
export function porcentaje(valor: number | null | undefined): string {
  if (valor === null || valor === undefined || Number.isNaN(valor)) return '—';
  return `${(valor * 100).toFixed(1).replace('.', ',')} %`;
}

/** «+3,0 puntos», «−1,5 puntos» o «igual»: lo que el modelo gana a lo de antes. */
export function puntos(despues: number | null | undefined, antes: number | null | undefined): string {
  if (despues === null || despues === undefined || antes === null || antes === undefined) return '—';
  const diferencia = (despues - antes) * 100;
  if (Math.abs(diferencia) < 0.05) return 'igual';
  const signo = diferencia > 0 ? '+' : '−';
  return `${signo}${Math.abs(diferencia).toFixed(1).replace('.', ',')} puntos`;
}

export type Tono = 'good' | 'warn' | 'neutral';

/** El estado de un modelo en una línea, con su tono. */
export function estadoDelModelo(modelo: ModeloDeAprendizaje): { etiqueta: string; tono: Tono } {
  if (modelo.activo) return { etiqueta: `v${modelo.activo.version} en uso`, tono: 'good' };
  if (modelo.ultima) return { etiqueta: 'Aprendiendo: aún no mejora a la regla', tono: 'warn' };
  return { etiqueta: 'Sin datos todavía', tono: 'neutral' };
}

/** Contra qué se mide la última versión: la activa de antes o, sin ninguna, la regla de hoy. */
export function referenciaDe(modelo: ModeloDeAprendizaje): { etiqueta: string; valor: number | null } {
  const metricas = modelo.ultima?.metricas;
  if (metricas?.activo_antes !== null && metricas?.activo_antes !== undefined) {
    return { etiqueta: 'la versión que mandaba', valor: metricas.activo_antes };
  }
  return { etiqueta: 'la regla de hoy', valor: metricas?.linea_base ?? null };
}

/** «22 de oro · 1474 débiles». */
export function datosTexto(datos: DatosDelModelo | null | undefined): string {
  if (!datos) return '—';
  return `${datos.oro ?? 0} de oro · ${datos.debiles ?? 0} débiles`;
}

const EVENTOS: Record<string, string> = {
  adoptado: 'Adoptada',
  rechazado: 'No adoptada',
  retrocedido: 'Retroceso',
  'sin datos': 'Sin datos',
  fallo: 'Falló',
  cortado: 'Cortado'
};

/** Un suceso del historial en una línea: «Adoptada la v2: acierta 73,0 % contra 70,0 %…». */
export function describirSuceso(suceso: SucesoDelModelo): string {
  const que = EVENTOS[suceso.evento] ?? suceso.evento;
  let cual = '';
  if (suceso.evento === 'retrocedido') {
    cual = ` de la v${suceso.version ?? '?'} a ${suceso.a ? `la v${suceso.a}` : 'la regla de hoy'}`;
  } else if (suceso.version) {
    cual = ` la v${suceso.version}`;
  }
  return suceso.motivo ? `${que}${cual}: ${suceso.motivo}` : `${que}${cual}`;
}

/** El tono de un suceso: lo adoptado bien, el retroceso y el fallo en aviso. */
export function tonoDelSuceso(evento: string): Tono {
  if (evento === 'adoptado') return 'good';
  if (evento === 'retrocedido' || evento === 'fallo' || evento === 'cortado') return 'warn';
  return 'neutral';
}

/** «28/11/2026 22:21» de una fecha ISO; tal cual si no se deja leer. */
export function fechaCorta(iso: string | null | undefined): string {
  if (!iso) return '—';
  const hallada = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  return hallada ? `${hallada[3]}/${hallada[2]}/${hallada[1]} ${hallada[4]}:${hallada[5]}` : iso;
}
