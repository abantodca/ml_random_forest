/**
 * Marco de la aplicacion: sidebar fijo en escritorio, cajon en movil y el
 * `<main>` donde React Router monta la pagina activa.
 */

import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';

import { Icon } from './icons';
import { Sidebar } from './Sidebar';
import { StatusBar } from './StatusBar';
import { Toaster } from './Toaster';

export function AppShell() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { pathname } = useLocation();

  // Al cambiar de pagina: cerrar el cajon y volver al tope del contenido.
  useEffect(() => {
    setDrawerOpen(false);
    window.scrollTo({ top: 0 });
  }, [pathname]);

  return (
    <div className="flex min-h-screen">
      <div className="sticky top-0 hidden h-screen lg:block">
        <Sidebar />
      </div>

      {drawerOpen ? (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="absolute inset-0 bg-black/40"
            role="presentation"
            onClick={() => setDrawerOpen(false)}
          />
          <div className="relative h-full">
            <Sidebar onNavigate={() => setDrawerOpen(false)} />
          </div>
        </div>
      ) : null}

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

        <main className="min-w-0 flex-1 px-4 pb-4 pt-5 lg:px-8 lg:pt-7">
          <Outlet />
          <StatusBar />
        </main>
      </div>

      <Toaster />
    </div>
  );
}
