/**
 * Marco de la aplicacion: sidebar fijo en escritorio, cajon en movil y el
 * `<main>` donde React Router monta la pagina activa.
 */

import { useEffect, useRef, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';

import { Icon } from './icons';
import { Sidebar } from './Sidebar';
import { StatusBar } from './StatusBar';
import { Toaster } from './Toaster';

export function AppShell() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { pathname } = useLocation();

  // Al cambiar de pagina: cerrar el cajon y volver al tope del contenido.
  useEffect(() => {
    setDrawerOpen(false);
    window.scrollTo({ top: 0 });
  }, [pathname]);

  useEffect(() => {
    if (drawerOpen) dialog.current?.showModal(); else dialog.current?.close();
  }, [drawerOpen]);

  return (
    <div className="flex min-h-screen">
      <div className="sticky top-0 hidden h-screen lg:block">
        <Sidebar />
      </div>

      <a className="skip-link" href="#main-content">Saltar al contenido</a>
      <dialog ref={dialog} aria-label="Navegación principal" onCancel={() => setDrawerOpen(false)} onClose={() => setDrawerOpen(false)} className="mobile-nav">
        <button type="button" className="btn m-2" onClick={() => setDrawerOpen(false)}>Cerrar menú</button>
        <Sidebar onNavigate={() => setDrawerOpen(false)} />
      </dialog>

      <div className="flex min-w-0 flex-1 flex-col">
        <button
          type="button"
          className="btn no-print m-3 self-start lg:hidden"
          onClick={() => setDrawerOpen(true)}
          aria-expanded={drawerOpen}
        >
          <Icon name="menu" size={16} />
          Menú
        </button>

        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 px-4 pb-4 pt-5 lg:px-8 lg:pt-7">
          <Outlet />
          <StatusBar />
        </main>
      </div>

      <Toaster />
    </div>
  );
}
