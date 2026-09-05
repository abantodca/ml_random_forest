/**
 * Registro de paginas.
 *
 * Las rutas conservan los `url_path` originales (`/pronosticar`, `/seguimiento`,
 * `/modelos`, `/dashboard`, `/sistema`) para que los enlaces que ya circulan por
 * el equipo sigan funcionando.
 *
 * El menu esta agrupado por TRABAJO, no por modulo: primero lo que se mira para
 * decidir, despues lo que se opera, al final el detalle del modelo. `Sistema` no
 * esta en el menu a proposito — es diagnostico de infraestructura y vive en la
 * barra de estado del pie (`SYSTEM_PAGE`), donde importa solo cuando falla.
 */

import type { IconName } from './icons';

export interface PageDefinition {
  path: string;
  title: string;
  icon: IconName;
  /** Una linea de para-que-sirve; se usa como `title` accesible del enlace. */
  hint: string;
}

export interface NavGroup {
  label: string;
  pages: readonly PageDefinition[];
}

export const NAV_GROUPS: readonly NavGroup[] = [
  {
    label: 'Decidir',
    pages: [
      {
        path: '/',
        title: 'Resumen ejecutivo',
        icon: 'dashboard',
        hint: 'Veredicto del pronóstico y dónde está el riesgo',
      },
      {
        path: '/seguimiento',
        title: 'Precisión',
        icon: 'monitoring',
        hint: 'Proyectado contra cosecha real, error y diagnóstico',
      },
    ],
  },
  {
    label: 'Operar',
    pages: [
      {
        path: '/pronosticar',
        title: 'Pronosticar',
        icon: 'edit_note',
        hint: 'Cargar inputs y generar pronósticos, individual o por lote',
      },
    ],
  },
  {
    label: 'Data Science',
    pages: [
      {
        path: '/modelos',
        title: 'Estado de modelos',
        icon: 'model_training',
        hint: 'Cobertura, calidad e hiperparámetros por variedad',
      },
      {
        path: '/dashboard',
        title: 'Reporte por variedad',
        icon: 'leaderboard',
        hint: 'Tarjeta gerencial generada en el entrenamiento',
      },
    ],
  },
  {label: 'ML Engineering', pages: [{path:'/sistema', title:'Operación del modelo', icon:'settings', hint:'Estado servido y diagnóstico operativo'}]},
];

/** Diagnostico de infraestructura — fuera del menu, en la barra de estado. */
export const SYSTEM_PAGE: PageDefinition = {
  path: '/sistema',
  title: 'Sistema',
  icon: 'settings',
  hint: 'Estado del backend, MLflow y base de datos',
};

/** Listado plano (rutas conocidas por la app). */
export const PAGES: readonly PageDefinition[] = [
  ...NAV_GROUPS.flatMap((group) => group.pages),

];
