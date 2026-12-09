/**
 * Recargar por lo que pasa fuera de la pantalla, sin martillar al servicio.
 *
 * El Archivo recargaba el inventario con cada PDF que terminaba, en cada
 * pestaña abierta: en una corrida de miles de PDF, una petición por PDF y por
 * pestaña, cada una con el libro entero detrás (2026-12-09: 0,5 s con 22 709
 * filas). Lo que el operador hace -- buscar, cambiar de pestaña -- sigue
 * recargando al momento; lo que termina en otra pantalla, como mucho una vez
 * por `intervalo`, y sólo con la pestaña a la vista: la oculta recarga al volver.
 */
export interface RecargaAcotada {
  /** Algo terminó fuera: recargar cuando toque. */
  pedir(): void;
  /** Se acaba de cargar por otra razón: cuenta como la recarga de este intervalo. */
  cargado(): void;
  /** La pestaña volvió a verse: lo que quedó pedido se recarga ya. */
  alVolver(): void;
  cancelar(): void;
}

export interface Reloj {
  ahora(): number;
  esperar(ms: number, hacer: () => void): unknown;
  cancelar(espera: unknown): void;
}

const RELOJ: Reloj = {
  ahora: () => Date.now(),
  esperar: (ms, hacer) => setTimeout(hacer, ms),
  cancelar: (espera) => clearTimeout(espera as ReturnType<typeof setTimeout>)
};

/** Cada cuánto, como mucho, recarga el Archivo por lo que termina en otra pantalla. */
export const INTERVALO_DE_RECARGA_MS = 8000;

export function recargaAcotada(
  recargar: () => void,
  {
    intervalo = INTERVALO_DE_RECARGA_MS,
    visible = () => typeof document === 'undefined' || document.visibilityState === 'visible',
    reloj = RELOJ
  }: { intervalo?: number; visible?: () => boolean; reloj?: Reloj } = {}
): RecargaAcotada {
  let ultima = Number.NEGATIVE_INFINITY;
  let espera: unknown = undefined;
  let pendiente = false;

  const ahoraSi = () => {
    espera = undefined;
    pendiente = false;
    ultima = reloj.ahora();
    recargar();
  };

  return {
    pedir() {
      if (!visible()) {
        pendiente = true;
        return;
      }
      if (espera !== undefined) return;
      const falta = ultima + intervalo - reloj.ahora();
      if (falta <= 0) ahoraSi();
      else espera = reloj.esperar(falta, ahoraSi);
    },
    cargado() {
      ultima = reloj.ahora();
    },
    alVolver() {
      if (pendiente && visible()) {
        pendiente = false;
        this.pedir();
      }
    },
    cancelar() {
      if (espera !== undefined) reloj.cancelar(espera);
      espera = undefined;
      pendiente = false;
    }
  };
}
