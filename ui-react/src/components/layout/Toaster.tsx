/**
 * Cola de notificaciones. En Streamlit el feedback de una mutacion se pintaba
 * en el flujo de la pagina y desaparecia con el siguiente rerun; aca se
 * muestra como toast y se auto-descarta a los 6 segundos.
 */

import { useEffect } from 'react';

import { Icon } from './icons';
import { useToasts, type Toast } from '@/store/toastStore';
import { richText } from '@/lib/richText';

const AUTO_DISMISS_MS = 6000;

function ToastItem({ toast }: { toast: Toast }) {
  const dismiss = useToasts((state) => state.dismiss);

  useEffect(() => {
    const timer = window.setTimeout(() => dismiss(toast.id), AUTO_DISMISS_MS);
    return () => window.clearTimeout(timer);
  }, [toast.id, dismiss]);

  return (
    <div className={`banner ${toast.variant} shadow-lg`}>
      <div className="flex-1">{richText(toast.message)}</div>
      <button
        type="button"
        onClick={() => dismiss(toast.id)}
        aria-label="Cerrar notificación"
        className="ml-2 shrink-0 opacity-60 hover:opacity-100"
      >
        <Icon name="close" size={15} />
      </button>
    </div>
  );
}

export function Toaster() {
  const toasts = useToasts((state) => state.toasts);
  if (toasts.length === 0) return null;

  return (
    <div
      className="no-print pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(26rem,calc(100vw-2rem))] flex-col gap-2"
      aria-live="polite"
    >
      {toasts.map((toast) => (
        <div key={toast.id} className="pointer-events-auto">
          <ToastItem toast={toast} />
        </div>
      ))}
    </div>
  );
}
