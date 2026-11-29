import { describe, expect, it } from 'vitest';
import {
  datosTexto,
  describirSuceso,
  estadoDelModelo,
  fechaCorta,
  porcentaje,
  puntos,
  referenciaDe,
  tonoDelSuceso
} from './aprendizaje';
import { REQUIRED_API_REVISION } from './api';
import type { ModeloDeAprendizaje } from './types';

function modelo(parcial: Partial<ModeloDeAprendizaje> = {}): ModeloDeAprendizaje {
  return { nombre: 'series', titulo: 'Fechas y números', metrica: 'acierto', activo: null, ultima: null, historial: [], ...parcial };
}

describe('la pantalla «Aprendizaje» en palabras', () => {
  it('pide la revisión 30 del servicio', () => {
    expect(REQUIRED_API_REVISION).toBe(30);
  });

  it('porcentajes con coma y puntos de diferencia', () => {
    expect(porcentaje(0.7297)).toBe('73,0 %');
    expect(porcentaje(null)).toBe('—');
    expect(puntos(0.73, 0.7)).toBe('+3,0 puntos');
    expect(puntos(0.68, 0.7)).toBe('−2,0 puntos');
    expect(puntos(0.7, 0.7)).toBe('igual');
    expect(puntos(undefined, 0.7)).toBe('—');
  });

  it('el estado de cada modelo', () => {
    expect(estadoDelModelo(modelo())).toEqual({ etiqueta: 'Sin datos todavía', tono: 'neutral' });
    const ultima = { version: 2, metricas: { metrica: 0.6, linea_base: 0.7 }, datos: {} };
    expect(estadoDelModelo(modelo({ ultima })).tono).toBe('warn');
    expect(estadoDelModelo(modelo({ activo: { ...ultima, desde: null } })).etiqueta).toBe('v2 en uso');
  });

  it('se compara con la versión que mandaba o, sin ninguna, con la regla de hoy', () => {
    const contraLaRegla = modelo({ ultima: { version: 1, metricas: { metrica: 0.73, linea_base: 0.7, activo_antes: null }, datos: {} } });
    expect(referenciaDe(contraLaRegla)).toEqual({ etiqueta: 'la regla de hoy', valor: 0.7 });
    const contraLaActiva = modelo({ ultima: { version: 2, metricas: { metrica: 0.8, linea_base: 0.7, activo_antes: 0.75 }, datos: {} } });
    expect(referenciaDe(contraLaActiva)).toEqual({ etiqueta: 'la versión que mandaba', valor: 0.75 });
  });

  it('cada suceso del historial en una línea, con su tono', () => {
    expect(describirSuceso({ modelo: 'series', evento: 'adoptado', version: 2, motivo: 'acierta más' })).toBe(
      'Adoptada la v2: acierta más'
    );
    expect(describirSuceso({ modelo: 'series', evento: 'retrocedido', version: 3, a: null })).toBe(
      'Retroceso de la v3 a la regla de hoy'
    );
    expect(tonoDelSuceso('adoptado')).toBe('good');
    expect(tonoDelSuceso('retrocedido')).toBe('warn');
    expect(tonoDelSuceso('rechazado')).toBe('neutral');
  });

  it('datos y fechas', () => {
    expect(datosTexto({ oro: 22, debiles: 1474 })).toBe('22 de oro · 1474 débiles');
    expect(datosTexto(null)).toBe('—');
    expect(fechaCorta('2026-11-28T22:21:46')).toBe('28/11/2026 22:21');
    expect(fechaCorta(null)).toBe('—');
  });
});
