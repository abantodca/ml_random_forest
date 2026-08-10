/**
 * Lectura y escritura de planillas en el navegador.
 *
 * Cubre lo que en Streamlit hacian `pandas.read_excel` / `ExcelWriter`:
 *  - leer el Excel/CSV que el usuario carga a la grilla,
 *  - generar las plantillas descargables,
 *  - reconstruir el `.xlsx` de datos reales que se sube al backend
 *    (`POST /history/{variety}/upload` solo acepta `.xlsx`).
 *
 * ExcelJS se carga con `import()` dinamico para que su bundle no entre en el
 * chunk inicial: solo pesa cuando el usuario realmente importa o exporta.
 */

export type SheetValue = string | number | boolean | Date | null | undefined;
export type SheetRow = Record<string, SheetValue>;

async function newWorkbook() {
  const { default: ExcelJS } = await import('exceljs/dist/exceljs.min.js');
  return new ExcelJS.Workbook();
}

/** Lee la primera hoja de un `.xlsx` (o un `.csv`) como objetos fila. */
export async function readSpreadsheet(file: File): Promise<SheetRow[]> {
  if (file.name.toLowerCase().endsWith('.csv')) {
    return parseCsv(await file.text());
  }
  return readXlsx(await file.arrayBuffer());
}

async function readXlsx(buffer: ArrayBuffer): Promise<SheetRow[]> {
  const workbook = await newWorkbook();
  await workbook.xlsx.load(buffer);

  const sheet = workbook.worksheets[0];
  if (!sheet) return [];

  const headerRow = sheet.getRow(1);
  const headers: string[] = [];
  headerRow.eachCell({ includeEmpty: true }, (cell, colNumber) => {
    headers[colNumber] = String(cell.value ?? '').trim();
  });

  const rows: SheetRow[] = [];
  sheet.eachRow({ includeEmpty: false }, (row, rowNumber) => {
    if (rowNumber === 1) return;
    const record: SheetRow = {};
    let hasValue = false;
    row.eachCell({ includeEmpty: true }, (cell, colNumber) => {
      const header = headers[colNumber];
      if (!header) return;
      const value = normalizeCell(cell.value);
      if (value !== null && value !== '') hasValue = true;
      record[header] = value;
    });
    if (hasValue) rows.push(record);
  });
  return rows;
}

/** ExcelJS devuelve objetos ricos (formulas, hipervinculos, rich text): los aplana. */
function normalizeCell(value: unknown): SheetValue {
  if (value === null || value === undefined) return null;
  if (value instanceof Date) return value;
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>;
    if ('result' in record) return normalizeCell(record.result);
    if ('text' in record) return String(record.text);
    if ('richText' in record && Array.isArray(record.richText)) {
      return record.richText.map((part) => String((part as { text?: string }).text ?? '')).join('');
    }
    if ('hyperlink' in record) return String(record.hyperlink);
    return null;
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return value;
  }
  return String(value);
}

/** Genera un `.xlsx` de una sola hoja con las columnas en el orden dado. */
export async function writeXlsx(
  sheetName: string,
  columns: readonly string[],
  rows: readonly SheetRow[],
): Promise<Blob> {
  const workbook = await newWorkbook();
  workbook.creator = 'RND Forest UI';
  workbook.created = new Date();

  const sheet = workbook.addWorksheet(sheetName);
  sheet.columns = columns.map((header) => ({ header, key: header, width: Math.max(12, header.length + 4) }));
  sheet.getRow(1).font = { bold: true };
  for (const row of rows) {
    sheet.addRow(columns.map((column) => row[column] ?? null));
  }

  const buffer = await workbook.xlsx.writeBuffer();
  return new Blob([buffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  });
}

/** Dispara la descarga de un Blob con el nombre indicado. */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/** Parser CSV suficiente para archivos exportados de Excel (comillas dobles + `,`). */
export function parseCsv(text: string): SheetRow[] {
  const table = parseDelimited(text, ',');
  if (table.length === 0) return [];
  const [headers, ...body] = table;
  return body
    .filter((cells) => cells.some((cell) => cell.trim() !== ''))
    .map((cells) => {
      const record: SheetRow = {};
      headers.forEach((header, index) => {
        const key = header.trim();
        if (key) record[key] = cells[index] ?? '';
      });
      return record;
    });
}

/**
 * Parsea texto delimitado respetando comillas y saltos de linea embebidos.
 * Con `\t` es exactamente lo que produce un copy/paste desde Excel.
 */
export function parseDelimited(text: string, delimiter: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let quoted = false;

  const pushCell = () => {
    row.push(cell);
    cell = '';
  };
  const pushRow = () => {
    pushCell();
    rows.push(row);
    row = [];
  };

  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    if (quoted) {
      if (char === '"') {
        if (text[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else {
          quoted = false;
        }
      } else {
        cell += char;
      }
      continue;
    }
    if (char === '"') {
      quoted = true;
    } else if (char === delimiter) {
      pushCell();
    } else if (char === '\r') {
      // Se ignora: el '\n' siguiente cierra la fila (CRLF de Windows).
    } else if (char === '\n') {
      pushRow();
    } else {
      cell += char;
    }
  }
  if (cell !== '' || row.length > 0) pushRow();

  return rows;
}
