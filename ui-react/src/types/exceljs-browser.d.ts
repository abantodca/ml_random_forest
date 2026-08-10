/**
 * ExcelJS se importa por su bundle de navegador (`dist/exceljs.min.js`): es un
 * UMD autocontenido que no arrastra los modulos de Node (`fs`, `stream`) del
 * entry por defecto, asi Vite no necesita polyfills.
 *
 * Se toma el **export por defecto** (= `module.exports` del UMD) a proposito:
 * el bundle esta minificado y el analisis estatico de CJS no logra detectar sus
 * named exports, con lo que `import { Workbook }` llegaria `undefined` en
 * runtime. El default siempre es el objeto real `{ Workbook, ValueType, ... }`.
 */
declare module 'exceljs/dist/exceljs.min.js' {
  import type { Workbook } from 'exceljs';

  const ExcelJS: {
    Workbook: new () => Workbook;
  };
  export default ExcelJS;
}
