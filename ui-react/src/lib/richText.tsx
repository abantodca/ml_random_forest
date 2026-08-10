/**
 * Render de los textos que en Streamlit iban a `st.info`/`st.caption` como
 * markdown ligero. Soporta el subconjunto que realmente usa la app —
 * `**negrita**` y `` `codigo` `` — y devuelve JSX, nunca HTML crudo: nada de
 * `dangerouslySetInnerHTML` con texto que puede venir del backend.
 */

import { Fragment, type ReactNode } from 'react';

const TOKEN = /(\*\*[^*]+\*\*|`[^`]+`)/g;

export function richText(text: string): ReactNode {
  return text.split(TOKEN).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    return <Fragment key={index}>{part}</Fragment>;
  });
}

/** Igual que `richText` pero respetando los saltos de linea del texto. */
export function richBlock(text: string): ReactNode {
  return text.split('\n').map((line, index, lines) => (
    <Fragment key={index}>
      {richText(line)}
      {index < lines.length - 1 && <br />}
    </Fragment>
  ));
}
