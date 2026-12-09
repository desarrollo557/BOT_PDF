/**
 * El Archivo recarga por lo que termina fuera como mucho una vez por intervalo,
 * y sólo a la vista (2026-12-09): antes, una petición por PDF y por pestaña.
 */
import { describe, expect, it } from 'vitest';
import { recargaAcotada, type Reloj } from './recarga_acotada';

function relojFalso() {
  let ahora = 0;
  let siguiente: { cuando: number; hacer: () => void } | undefined;
  const reloj: Reloj = {
    ahora: () => ahora,
    esperar: (ms, hacer) => (siguiente = { cuando: ahora + ms, hacer }),
    cancelar: () => (siguiente = undefined)
  };
  return {
    reloj,
    avanzar(ms: number) {
      ahora += ms;
      if (siguiente && siguiente.cuando <= ahora) {
        const { hacer } = siguiente;
        siguiente = undefined;
        hacer();
      }
    }
  };
}

describe('recargaAcotada', () => {
  it('cien PDF terminados seguidos son una recarga ahora y otra al cumplirse el intervalo', () => {
    const { reloj, avanzar } = relojFalso();
    let recargas = 0;
    const recarga = recargaAcotada(() => recargas++, { intervalo: 8000, visible: () => true, reloj });
    for (let n = 0; n < 100; n++) {
      recarga.pedir();
      avanzar(50);
    }
    expect(recargas).toBe(1);
    avanzar(8000);
    expect(recargas).toBe(2);
  });

  it('lo que el operador cargó cuenta como la recarga del intervalo', () => {
    const { reloj, avanzar } = relojFalso();
    let recargas = 0;
    const recarga = recargaAcotada(() => recargas++, { intervalo: 8000, visible: () => true, reloj });
    recarga.cargado();
    recarga.pedir();
    expect(recargas).toBe(0);
    avanzar(8000);
    expect(recargas).toBe(1);
  });

  it('la pestaña oculta no pide nada y recarga al volver', () => {
    const { reloj } = relojFalso();
    let recargas = 0;
    let aLaVista = false;
    const recarga = recargaAcotada(() => recargas++, { intervalo: 8000, visible: () => aLaVista, reloj });
    recarga.pedir();
    recarga.pedir();
    expect(recargas).toBe(0);
    aLaVista = true;
    recarga.alVolver();
    expect(recargas).toBe(1);
    recarga.alVolver();
    expect(recargas).toBe(1);
  });

  it('cancelar deja de recargar', () => {
    const { reloj, avanzar } = relojFalso();
    let recargas = 0;
    const recarga = recargaAcotada(() => recargas++, { intervalo: 8000, visible: () => true, reloj });
    recarga.pedir();
    recarga.pedir();
    recarga.cancelar();
    avanzar(9000);
    expect(recargas).toBe(1);
  });
});
