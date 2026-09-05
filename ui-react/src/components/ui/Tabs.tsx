/** Pestanas accesibles — equivalente a `st.tabs`. */

import { useId, useState, type ReactNode } from 'react';

export interface TabDefinition {
  id: string;
  label: string;
  render: () => ReactNode;
}

export function Tabs({ tabs, initialId }: { tabs: readonly TabDefinition[]; initialId?: string }) {
  const baseId = useId();
  const [activeId, setActiveId] = useState(initialId ?? tabs[0]?.id);
  const active = tabs.find((tab) => tab.id === activeId) ?? tabs[0];

  return (
    <div>
      <div className="tablist" role="tablist">
        {tabs.map((tab, index) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            tabIndex={tab.id === active?.id ? 0 : -1}
            onKeyDown={event => {
              let next = index;
              if (event.key === 'ArrowRight') next = (index+1)%tabs.length;
              else if (event.key === 'ArrowLeft') next = (index-1+tabs.length)%tabs.length;
              else if (event.key === 'Home') next = 0;
              else if (event.key === 'End') next = tabs.length-1;
              else return;
              event.preventDefault(); setActiveId(tabs[next].id);
              document.getElementById(`${baseId}-${tabs[next].id}`)?.focus();
            }}
            id={`${baseId}-${tab.id}`}
            aria-selected={tab.id === active?.id}
            aria-controls={`${baseId}-${tab.id}-panel`}
            className="tab"
            onClick={() => setActiveId(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {active ? (
        <div tabIndex={0} role="tabpanel" id={`${baseId}-${active.id}-panel`} aria-labelledby={`${baseId}-${active.id}`}>
          {active.render()}
        </div>
      ) : null}
    </div>
  );
}
