/**
 * Notificaciones efimeras (equivalente a `st.success` / `st.error` tras una
 * mutacion). Store de Zustand para que cualquier hook o servicio pueda
 * empujar un toast sin pasar props ni context.
 */

import { create } from 'zustand';

export type ToastVariant = 'success' | 'warning' | 'danger' | 'info';

export interface Toast {
  id: number;
  variant: ToastVariant;
  message: string;
}

interface ToastState {
  toasts: Toast[];
  push: (toast: Omit<Toast, 'id'>) => number;
  dismiss: (id: number) => void;
  clear: () => void;
}

let nextId = 0;

export const useToasts = create<ToastState>((set) => ({
  toasts: [],
  push: (toast) => {
    const id = (nextId += 1);
    set((state) => ({ toasts: [...state.toasts, { ...toast, id }] }));
    return id;
  },
  dismiss: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
  clear: () => set({ toasts: [] }),
}));

/** Atajo para empujar toasts fuera de un componente (servicios, mutaciones). */
export const toast = {
  success: (message: string) => useToasts.getState().push({ variant: 'success', message }),
  warning: (message: string) => useToasts.getState().push({ variant: 'warning', message }),
  danger: (message: string) => useToasts.getState().push({ variant: 'danger', message }),
  info: (message: string) => useToasts.getState().push({ variant: 'info', message }),
};
