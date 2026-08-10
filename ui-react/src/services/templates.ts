/**
 * Plantillas Excel descargables (port de `template_xlsx` y
 * `build_real_template_xlsx`). Una fila de ejemplo con los mismos valores que
 * usaba el UI Streamlit, para que quien la abre entienda el formato esperado.
 */

import { today } from '@/core/format';
import { downloadBlob, writeXlsx } from '@/lib/spreadsheet';
import type { Catalogs } from '@/schemas/models';
import { GRID_COLUMNS, REAL_COLUMNS, seedRow } from './gridSchema';

/** Plantilla del Excel de PRONOSTICOS (inputs a predecir, sin KG/JR_H). */
export async function downloadForecastTemplate(
  variety: string,
  fundo: string,
  formato: string,
): Promise<void> {
  const { rowId: _rowId, ...row } = seedRow(variety, fundo, formato);
  const blob = await writeXlsx('pronosticos', GRID_COLUMNS, [row]);
  downloadBlob(blob, 'plantilla_pronosticos.xlsx');
}

/** Plantilla del Excel de datos REALES (= inputs del pronostico + KG/JR_H). */
export async function downloadRealTemplate(catalogs: Catalogs): Promise<void> {
  const fundo = catalogs.fundos[0] ?? 'C5';
  const formato = catalogs.formatoDefault || catalogs.formatos[0] || 'GRANEL';

  const blob = await writeXlsx('reales', REAL_COLUMNS, [
    {
      FECHA: today(),
      FUNDO: fundo,
      FORMATO: formato,
      'KG/HA': 4800,
      'KG/JR_H': 3.9,
      DPC: 118,
      HA: 9,
      DIA_COSECHA: 32,
      '%INDUS': 5,
      'P/BAYA': 2.4,
    },
  ]);
  downloadBlob(blob, 'plantilla_datos_reales.xlsx');
}
