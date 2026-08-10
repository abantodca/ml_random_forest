/**
 * Seleccion y filtros de la pagina Seguimiento.
 *
 * Los filtros de FUNDO y SEMANA arrancan "todo seleccionado" (igual que los
 * `st.multiselect` con `default=fundos`); al cambiar de variedad se resetean
 * porque el universo de valores cambia.
 */

import { create } from 'zustand';

interface TrackingState {
  variety: string | null;
  selectedFundos: string[] | null;
  selectedWeeks: string[] | null;

  setVariety: (variety: string) => void;
  setSelectedFundos: (fundos: string[]) => void;
  setSelectedWeeks: (weeks: string[]) => void;
}

export const useTrackingStore = create<TrackingState>((set) => ({
  variety: null,
  selectedFundos: null,
  selectedWeeks: null,

  setVariety: (variety) => set({ variety, selectedFundos: null, selectedWeeks: null }),
  setSelectedFundos: (selectedFundos) => set({ selectedFundos }),
  setSelectedWeeks: (selectedWeeks) => set({ selectedWeeks }),
}));
