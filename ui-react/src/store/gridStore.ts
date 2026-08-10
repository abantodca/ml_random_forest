/**
 * Estado de la grilla editable de Pronosticar.
 *
 * Es el equivalente a `st.session_state["prono_grid_df"]`: sobrevive a la
 * navegacion entre paginas (persistido en `sessionStorage`) pero no al cierre
 * de la pestana. Nada se envia al backend hasta que el usuario aprieta
 * «Predecir y guardar lote».
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

import { blankRow, seedRow, type GridColumn, type GridRow } from '@/services/gridSchema';

export interface GridDefaults {
  variety: string;
  fundo: string;
  formato: string;
}

interface GridState {
  rows: GridRow[];
  selectedIds: string[];
  defaults: GridDefaults;

  setDefaults: (defaults: Partial<GridDefaults>) => void;
  /** Siembra la grilla la primera vez que hay catalogos disponibles. */
  seedIfEmpty: (defaults: GridDefaults) => void;
  setCell: (rowId: string, column: GridColumn, value: string | number | null) => void;
  addRow: () => void;
  replaceRows: (rows: GridRow[]) => void;
  deleteSelected: () => void;
  toggleSelected: (rowId: string) => void;
  toggleSelectAll: () => void;
  clearSelection: () => void;
  reset: () => void;
}

const EMPTY_DEFAULTS: GridDefaults = { variety: '', fundo: '', formato: '' };

export const useGridStore = create<GridState>()(
  persist(
    (set, get) => ({
      rows: [],
      selectedIds: [],
      defaults: EMPTY_DEFAULTS,

      setDefaults: (defaults) => set((state) => ({ defaults: { ...state.defaults, ...defaults } })),

      seedIfEmpty: (defaults) =>
        set((state) =>
          state.rows.length > 0
            ? state
            : {
                defaults,
                rows: [seedRow(defaults.variety, defaults.fundo, defaults.formato)],
              },
        ),

      setCell: (rowId, column, value) =>
        set((state) => ({
          rows: state.rows.map((row) =>
            row.rowId === rowId ? ({ ...row, [column]: value } as GridRow) : row,
          ),
        })),

      addRow: () =>
        set((state) => {
          const { variety, fundo, formato } = state.defaults;
          return { rows: [...state.rows, blankRow(variety, fundo, formato)] };
        }),

      replaceRows: (rows) => set({ rows, selectedIds: [] }),

      deleteSelected: () =>
        set((state) => {
          const doomed = new Set(state.selectedIds);
          return { rows: state.rows.filter((row) => !doomed.has(row.rowId)), selectedIds: [] };
        }),

      toggleSelected: (rowId) =>
        set((state) => ({
          selectedIds: state.selectedIds.includes(rowId)
            ? state.selectedIds.filter((id) => id !== rowId)
            : [...state.selectedIds, rowId],
        })),

      toggleSelectAll: () =>
        set((state) => ({
          selectedIds:
            state.selectedIds.length === state.rows.length
              ? []
              : state.rows.map((row) => row.rowId),
        })),

      clearSelection: () => set({ selectedIds: [] }),

      reset: () => {
        const { variety, fundo, formato } = get().defaults;
        set({ rows: [seedRow(variety, fundo, formato)], selectedIds: [] });
      },
    }),
    {
      name: 'rnd-forest:grid',
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({ rows: state.rows, defaults: state.defaults }),
    },
  ),
);
