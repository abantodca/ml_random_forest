import { Link } from 'react-router-dom';

import { EmptyState, PageHeader } from '@/components/layout/primitives';

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Página no encontrada" subtitle="La ruta solicitada no existe." />
      <EmptyState
        title="No hay nada en esta dirección"
        icon="search"
        help="Puede que el enlace esté viejo o que la sección se haya movido."
        action={
          <Link className="btn primary" to="/">
            Ir al resumen ejecutivo
          </Link>
        }
      />
    </>
  );
}
