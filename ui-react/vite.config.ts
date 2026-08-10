import { fileURLToPath, URL } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

/**
 * En dev, el navegador pega a `/api/*` del propio dev-server y Vite lo
 * reenvia al FastAPI (`DEV_API_URL`, por defecto el puerto que expone
 * docker-compose). Asi el front nunca necesita CORS ni una URL absoluta:
 * en produccion es nginx quien hace el mismo proxy (ver nginx/default.conf.template).
 */
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const apiTarget = env.DEV_API_URL || 'http://localhost:8000';
  // En prod el ALB sirve la UI bajo /app/* (mismo prefijo que usaba Streamlit).
  // El base va horneado en el bundle: las URLs de los assets se generan en build.
  const base = env.BASE_PATH || '/';

  return {
    base,
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      host: true,
      port: 5173,
      proxy: {
        '/api': { target: apiTarget, changeOrigin: true },
      },
    },
    preview: {
      port: 4173,
      proxy: {
        '/api': { target: apiTarget, changeOrigin: true },
      },
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
      chunkSizeWarningLimit: 1400,
      rollupOptions: {
        output: {
          // Plotly y ExcelJS son las dos dependencias pesadas y ambas se cargan
          // bajo demanda. Los helpers de interop CommonJS van a su propio chunk:
          // si quedaran dentro del de Plotly, descargar una plantilla Excel
          // arrastraria los ~5 MB de Plotly sin necesidad.
          manualChunks(id) {
            if (id.includes('commonjsHelpers')) return 'cjs-interop';
            if (id.includes('node_modules/plotly.js-dist-min')) return 'plotly';
            if (id.includes('node_modules/exceljs')) return 'exceljs';
            return undefined;
          },
        },
      },
    },
  };
});
