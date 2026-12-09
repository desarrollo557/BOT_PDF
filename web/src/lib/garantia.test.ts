import { describe, it, expect } from 'vitest';
import { resumenDeLaGarantia, tonoDelDictamen, etapaEnPalabras } from './garantia';

describe('garantia', () => {
  const base = {
    descubiertos: 1240,
    cerrados: 1234,
    pendientes: 0,
    en_curso: 3,
    fallidos: 2,
    retenidos: 1,
    ya_entregados: 10,
    paginas_del_origen: 25000,
    paginas_entregadas: 24800,
    paginas_retenidas: 200,
    carpetas_sin_leer: 5,
    hallazgos: { toma: 2, proceso: 5, escritura: 1, entrega: 0, constancia: 0, original: 0, fuid: 0 },
    ultimos_hallazgos: [
      { pdf: '001/doc1.pdf', etapa: 'toma', severidad: 'frena' as const, motivo: 'no se pudo leer' },
      { pdf: '002/doc2.pdf', etapa: 'proceso', severidad: 'retiene' as const, motivo: 'fecha inválida' },
    ],
    dictamen: 'completa' as const,
    cuadra: true,
  };

  describe('resumenDeLaGarantia', () => {
    it('formatea con punto de miles es-CO', () => {
      const g = { ...base, cerrados: 1234, descubiertos: 1240, retenidos: 3, fallidos: 2 };
      expect(resumenDeLaGarantia(g)).toBe('1.234 de 1.240 PDF cerrados · 3 retenidos · 2 fallidos');
    });

    it('omite ceros', () => {
      const g = { ...base, cerrados: 1000, descubiertos: 1000, retenidos: 0, fallidos: 0 };
      expect(resumenDeLaGarantia(g)).toBe('1.000 de 1.000 PDF cerrados');
    });

    it('solo retenidos', () => {
      const g = { ...base, cerrados: 10, descubiertos: 10, retenidos: 1, fallidos: 0 };
      expect(resumenDeLaGarantia(g)).toBe('10 de 10 PDF cerrados · 1 retenidos');
    });

    it('solo fallidos', () => {
      const g = { ...base, cerrados: 10, descubiertos: 10, retenidos: 0, fallidos: 1 };
      expect(resumenDeLaGarantia(g)).toBe('10 de 10 PDF cerrados · 1 fallidos');
    });
  });

  describe('tonoDelDictamen', () => {
    it('completa → ok', () => expect(tonoDelDictamen('completa')).toBe('ok'));
    it('con retenidos → aviso', () => expect(tonoDelDictamen('con retenidos')).toBe('aviso'));
    it('con faltantes → error', () => expect(tonoDelDictamen('con faltantes')).toBe('error'));
    it('en curso → neutro', () => expect(tonoDelDictamen('en curso')).toBe('neutro'));
  });

  describe('etapaEnPalabras', () => {
    it('traduce las etapas conocidas', () => {
      expect(etapaEnPalabras('toma')).toBe('Toma');
      expect(etapaEnPalabras('proceso')).toBe('Proceso');
      expect(etapaEnPalabras('escritura')).toBe('Escritura');
      expect(etapaEnPalabras('entrega')).toBe('Entrega en la red');
      expect(etapaEnPalabras('constancia')).toBe('Constancia');
      expect(etapaEnPalabras('original')).toBe('Original');
      expect(etapaEnPalabras('fuid')).toBe('FUID');
    });

    it('desconocida la devuelve tal cual', () => {
      expect(etapaEnPalabras('otra')).toBe('otra');
    });
  });
});