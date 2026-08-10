/** Panel colapsable — equivalente a `st.expander` (usa `<details>` nativo). */

import type { ReactNode } from 'react';

export function Expander({
  title,
  defaultOpen = false,
  children,
}: {
  title: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="expander" open={defaultOpen}>
      <summary>{title}</summary>
      <div className="expander-body">{children}</div>
    </details>
  );
}
