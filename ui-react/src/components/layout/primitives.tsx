/**
 * Vocabulario visual de la aplicacion.
 *
 * Cada primitivo existe porque resuelve UN trabajo de lectura distinto; si dos
 * bloques dicen lo mismo con distinta caja, sobra uno. El orden de abajo es el
 * de jerarquia: veredicto (que decido) → metrica (cuanto) → riesgo (donde) →
 * detalle tecnico (por que) → estado del sistema (con que).
 *
 * Regla que atraviesa a todos: **el color es estado, no decoracion**. Una
 * tarjeta neutra es lo normal; una tenida significa algo y siempre viene
 * acompanada de icono + texto (nunca color solo).
 */

import type { ReactNode } from 'react';

import { Icon, type IconName } from './icons';
import { richText } from '@/lib/richText';

/* ─────────────────────────── Encabezados ──────────────────────────────── */

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
      {actions ? <div className="page-head-actions">{actions}</div> : null}
    </header>
  );
}

/** Titulo de seccion: eyebrow + regla. `aside` va alineado a la derecha. */
export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="section-head">
      <h2>{children}</h2>
      {aside ? <span className="section-aside">{aside}</span> : null}
    </div>
  );
}

/* ──────────────────────────── Metricas ────────────────────────────────── */

export type MetricStatus = 'neutral' | 'success' | 'warning' | 'danger' | 'brand' | 'muted';

export interface MetricProps {
  label: string;
  value: string;
  /** Unidad pequena pegada al valor (kg, %, …). */
  unit?: string;
  /** Linea de contexto: que significa el numero o de donde sale. */
  foot?: ReactNode;
  status?: MetricStatus;
  icon?: IconName;
  /** Variacion contra un periodo nombrado. */
  delta?: { value: string; direction: 'up' | 'down' | 'flat'; label?: string };
}

/**
 * Stat tile. Contrato: label · value · delta? · foot?.
 * El valor usa figuras proporcionales a proposito (`tabular-nums` solo alinea
 * columnas; en una cifra grande suelta se ve floja).
 */
export function Metric({ label, value, unit, foot, status = 'neutral', icon, delta }: MetricProps) {
  return (
    <article className={status === 'neutral' ? 'metric' : `metric is-${status}`}>
      <div className="metric-label">
        {icon ? <Icon name={icon} size={14} /> : null}
        {label}
      </div>
      <div className="metric-value">
        {value}
        {/* La unidad no se pinta si no hay valor: «— kg/jornal-h» no dice nada. */}
        {unit && value !== '—' ? <span className="unit">{unit}</span> : null}
      </div>
      {delta ? (
        <span className={`delta ${delta.direction}`}>
          {delta.direction !== 'flat' ? (
            <Icon name={delta.direction === 'up' ? 'trend_up' : 'trend_down'} size={13} />
          ) : null}
          {delta.value}
          {delta.label ? <span className="font-normal opacity-80">{delta.label}</span> : null}
        </span>
      ) : null}
      {foot ? <div className="metric-foot">{foot}</div> : null}
    </article>
  );
}

/** Rejilla de metricas. */
export function CardGrid({
  columns = 4,
  children,
}: {
  columns?: 2 | 3 | 4 | 5;
  children: ReactNode;
}) {
  const template = {
    2: 'sm:grid-cols-2',
    3: 'sm:grid-cols-2 lg:grid-cols-3',
    4: 'sm:grid-cols-2 xl:grid-cols-4',
    5: 'sm:grid-cols-2 xl:grid-cols-5',
  }[columns];
  return <div className={`grid grid-cols-1 gap-3 ${template}`}>{children}</div>;
}

/* ──────────────────────────── Veredicto ───────────────────────────────── */

export type VerdictTone = 'ok' | 'warning' | 'alert' | 'neutral';

const VERDICT_ICON: Record<VerdictTone, IconName> = {
  ok: 'check_circle',
  warning: 'alert',
  alert: 'error',
  neutral: 'info',
};

/**
 * Cabecera de decision. Responde una pregunta con una etiqueta, una frase y
 * (opcionalmente) LA cifra de la vista — una sola por pantalla.
 */
export function Verdict({
  tone,
  question,
  badge,
  headline,
  sub,
  figure,
  children,
}: {
  tone: VerdictTone;
  question: string;
  badge: string;
  headline: string;
  sub?: ReactNode;
  figure?: { value: string; label: string; foot?: ReactNode };
  children?: ReactNode;
}) {
  return (
    <section className={`verdict ${tone}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
        <div className="min-w-0 flex-1">
          <p className="verdict-question">{question}</p>
          <span className="verdict-badge">
            <Icon name={VERDICT_ICON[tone]} size={18} />
            {badge}
          </span>
          <p className="verdict-headline">{headline}</p>
          {sub ? <p className="verdict-sub">{sub}</p> : null}
        </div>
        {figure ? (
          <div className="shrink-0 text-right">
            <div className="hero-figure-label">{figure.label}</div>
            <div className="hero-figure">{figure.value}</div>
            {figure.foot ? <div className="hero-figure-foot">{figure.foot}</div> : null}
          </div>
        ) : null}
      </div>
      {children ? <div className="mt-4 border-t border-[var(--color-hairline)] pt-4">{children}</div> : null}
    </section>
  );
}

/* ────────────────────────── Riesgo por item ───────────────────────────── */

export interface RiskItem {
  name: string;
  /** Magnitud normalizada 0..1 que dibuja la barra. */
  ratio: number;
  value: string;
  status?: 'ok' | 'warning' | 'alert';
}

/**
 * Ranking por magnitud con barra. Es un grafico, pero de una sola serie: una
 * barra por item, mismo color, extremo de dato redondeado. El color cambia solo
 * cuando la fila cruza un umbral de estado.
 */
export function RiskList({ items }: { items: readonly RiskItem[] }) {
  return (
    <div className="card card-pad">
      {items.map((item) => (
        <div className="risk-row" key={item.name}>
          <span className="risk-name" title={item.name}>
            {item.name}
          </span>
          <span className="risk-track">
            <span
              className={
                item.status === 'alert'
                  ? 'risk-fill is-danger'
                  : item.status === 'warning'
                    ? 'risk-fill is-warning'
                    : 'risk-fill'
              }
              style={{ width: `${Math.max(2, Math.min(100, item.ratio * 100))}%` }}
            />
          </span>
          <span className="risk-value">{item.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Medidor de un ratio contra su limite (reemplaza al gauge). */
export function Meter({
  value,
  max = 100,
  status = 'brand',
}: {
  value: number;
  max?: number;
  status?: 'brand' | 'warning' | 'danger';
}) {
  const pct = max === 0 ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className={status === 'brand' ? 'meter' : `meter is-${status}`}>
      <span style={{ width: `${pct}%` }} />
    </div>
  );
}

/* ───────────────────────── Detalle tecnico ────────────────────────────── */

export interface TechItem {
  term: string;
  value: string;
  hint?: string;
}

/**
 * El rigor no se esconde, se subordina: las metricas de ML viven aca, a un
 * clic, para quien las quiera auditar.
 */
export function TechnicalDetails({
  title = 'Detalle técnico',
  items,
  children,
  open = false,
}: {
  title?: string;
  items?: readonly TechItem[];
  children?: ReactNode;
  open?: boolean;
}) {
  return (
    <details className="tech" open={open}>
      <summary>
        <Icon name="chevron_right" size={14} className="chev" />
        {title}
      </summary>
      <div className="tech-body">
        {items && items.length > 0 ? (
          <dl className="tech-grid">
            {items.map((item) => (
              <div className="tech-item" key={item.term}>
                <dt>{item.term}</dt>
                <dd>
                  {item.value}
                  {item.hint ? <span className="hint">{item.hint}</span> : null}
                </dd>
              </div>
            ))}
          </dl>
        ) : null}
        {children}
      </div>
    </details>
  );
}

/* ──────────────────────── Contexto / vacio ────────────────────────────── */

export function CtxPanel({ label, children }: { label: string; children: ReactNode }) {
  return (
    <aside className="ctx-panel">
      <div className="ctx-label">{label}</div>
      {children}
    </aside>
  );
}

export function EmptyState({
  title,
  help,
  icon = 'info',
  action,
}: {
  title: string;
  help?: ReactNode;
  icon?: IconName;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Icon name={icon} size={20} />
      </div>
      <div className="empty-title">{title}</div>
      {help ? <div className="empty-help">{help}</div> : null}
      {action ? <div className="mt-3 flex justify-center">{action}</div> : null}
    </div>
  );
}

/* ─────────────────────────────── Banners ──────────────────────────────── */

export type BannerVariant = 'success' | 'warning' | 'danger' | 'info';

const BANNER_ICON: Record<BannerVariant, IconName> = {
  success: 'check_circle',
  warning: 'alert',
  danger: 'error',
  info: 'info',
};

/** `message` admite el markdown ligero de `richText`. */
export function Banner({
  variant,
  message,
  children,
}: {
  variant: BannerVariant;
  message?: string;
  children?: ReactNode;
}) {
  const role = variant === 'danger' ? 'alert' : 'status';
  return (
    <div className={`banner ${variant}`} role={role}>
      <Icon name={BANNER_ICON[variant]} size={17} />
      <div>{children ?? (message ? richText(message) : null)}</div>
    </div>
  );
}

/** Texto secundario. */
export const Caption = ({ children }: { children: ReactNode }) => (
  <p className="caption">{children}</p>
);

/** Etiqueta compacta de estado (siempre con texto, nunca color solo). */
export function Badge({
  children,
  tone = 'neutral',
  icon,
}: {
  children: ReactNode;
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'brand';
  icon?: IconName;
}) {
  return (
    <span className={tone === 'neutral' ? 'badge' : `badge ${tone}`}>
      {icon ? <Icon name={icon} size={12} /> : null}
      {children}
    </span>
  );
}
