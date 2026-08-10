/**
 * Estado de la pestana «Historial» de Pronosticar: criterios de busqueda
 * aplicados, fila seleccionada y accion abierta (detalle / editar / eliminar).
 *
 * Espeja las claves `fc_*` que el UI Streamlit guardaba en `session_state`.
 */

import { create } from 'zustand';

export type RowAction = 'detail' | 'edit' | 'delete' | null;

export interface SearchCriteria {
  /** `null` == "Todas". */
  variety: string | null;
  fecha: string | null;
  limit: number;
}

export const DEFAULT_CRITERIA: SearchCriteria = { variety: null, fecha: null, limit: 100 };

interface HistoryState {
  /** Criterios del formulario (se editan libremente). */
  draft: SearchCriteria;
  /** Criterios efectivamente aplicados; `null` = todavia no se busco. */
  applied: SearchCriteria | null;
  selectedId: number | null;
  action: RowAction;

  setDraft: (patch: Partial<SearchCriteria>) => void;
  submit: () => void;
  selectRow: (id: number | null) => void;
  setAction: (action: RowAction) => void;
}

export const useHistoryStore = create<HistoryState>((set, get) => ({
  draft: DEFAULT_CRITERIA,
  applied: null,
  selectedId: null,
  action: null,

  setDraft: (patch) => set((state) => ({ draft: { ...state.draft, ...patch } })),
  submit: () => set({ applied: { ...get().draft }, selectedId: null, action: null }),
  selectRow: (selectedId) => set({ selectedId, action: null }),
  setAction: (action) => set({ action }),
}));
