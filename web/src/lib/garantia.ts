/** Funciones puras para la garantía de la corrida. */

import type { GarantiaDeLaCorrida } from './types';

/** Resumen legible: «1.234 de 1.240 PDF cerrados · 3 retenidos · 2 fallidos». */
export function resumenDeLaGarantia(g: GarantiaDeLaCorrida): string {
  const conPuntos = (n: number) => n.toLocaleString('es-CO');
  const partes: string[] = [];
  partes.push(`${conPuntos(g.cerrados)} de ${conPuntos(g.descubiertos)} PDF cerrados`);
  if (g.retenidos > 0) partes.push(`${conPuntos(g.retenidos)} retenidos`);
  if (g.fallidos > 0) partes.push(`${conPuntos(g.fallidos)} fallidos`);
  return partes.join(' · ');
}

/** Tono visual para el dictamen: ok | aviso | error | neutro. */
export function tonoDelDictamen(dictamen: GarantiaDeLaCorrida['dictamen']): 'ok' | 'aviso' | 'error' | 'neutro' {
  switch (dictamen) {
    case 'completa':
      return 'ok';
    case 'con retenidos':
      return 'aviso';
    case 'con faltantes':
      return 'error';
    case 'en curso':
      return 'neutro';
  }
}

/** Etiqueta amigable para la etapa: toma → «Toma», etc. */
export function etapaEnPalabras(etapa: string): string {
  const mapa: Record<string, string> = {
    toma: 'Toma',
    proceso: 'Proceso',
    escritura: 'Escritura',
    entrega: 'Entrega en la red',
    constancia: 'Constancia',
    original: 'Original',
    fuid: 'FUID',
  };
  return mapa[etapa] ?? etapa;
}