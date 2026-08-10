/**
 * Micro-graficos de tarjeta.
 *
 * Son HTML/SVG y no Plotly a proposito: una barra de bala o una sparkline de
 * 40px no necesitan un motor de graficos, necesitan alinearse con el texto que
 * tienen al lado. Plotly sigue siendo el motor de las figuras analiticas.
 *
 * Todos cumplen las mismas reglas que las figuras grandes: marcas finas, el
 * color nunca comunica solo (siempre hay valor escrito), y cada pieza lleva
 * `role="img"` con una descripcion que dice lo mismo que el dibujo.
 */

import type { ReactNode } from 'react';

/* ───────────────────────────── Barra de bala ──────────────────────────── */

export interface BulletBand {
  /** Limite superior de la banda, en las unidades del eje. */
  readonly to: number;
  readonly tone: 'good' | 'warn' | 'bad' | 'neutral';
  readonly label?: string;
}

export interface BulletProps {
  value: number;
  max: number;
  bands: readonly BulletBand[];
  /** Objetivo o referencia (linea vertical). */
  target?: number;
  targetLabel?: string;
  /** Texto del valor; si falta se escribe el numero crudo. */
  valueLabel?: string;
  /** Marcas del eje. */
  ticks?: readonly number[];
  formatTick?: (value: number) => string;
  ariaLabel: string;
}

/**
 * Barra de bala (Tufte): reemplaza al medidor de aguja. Tres capas —
 * bandas cualitativas de fondo, la medida como barra fina, y el objetivo como
 * una marca vertical— en una fraccion del espacio de un gauge.
 */
export function Bullet({
  value,
  max,
  bands,
  target,
  targetLabel,
  valueLabel,
  ticks,
  formatTick = (v) => String(v),
  ariaLabel,
}: BulletProps) {
  const pct = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`;
  let previous = 0;

  return (
    <div className="bullet" role="img" aria-label={ariaLabel}>
      <div className="bullet-track">
        {bands.map((band) => {
          const width = `${((Math.min(band.to, max) - previous) / max) * 100}%`;
          const left = pct(previous);
          previous = Math.min(band.to, max);
          return (
            <span
              key={band.to}
              className={`bullet-band is-${band.tone}`}
              style={{ left, width }}
              title={band.label}
            />
          );
        })}
        <span className="bullet-measure" style={{ width: pct(value) }} />
        {target !== undefined ? (
          <span className="bullet-target" style={{ left: pct(target) }} title={targetLabel} />
        ) : null}
      </div>
      {ticks && ticks.length > 0 ? (
        <div className="bullet-scale">
          {ticks.map((tick) => (
            <span key={tick} style={{ left: pct(tick) }}>
              {formatTick(tick)}
            </span>
          ))}
        </div>
      ) : null}
      {valueLabel ? <div className="bullet-value">{valueLabel}</div> : null}
    </div>
  );
}

/* ─────────────────────────────── Sparkline ────────────────────────────── */

export interface SparklineProps {
  values: readonly number[];
  ariaLabel: string;
  /** Linea de referencia horizontal (cero, objetivo…). */
  baseline?: number;
  tone?: 'brand' | 'good' | 'warn' | 'bad';
  height?: number;
}

/**
 * Tendencia de 40px. `preserveAspectRatio="none"` estira el trazo a lo ancho,
 * asi que el grosor se fija con `vector-effect` para que no se deforme.
 */
export function Sparkline({
  values,
  ariaLabel,
  baseline,
  tone = 'brand',
  height = 38,
}: SparklineProps) {
  if (values.length < 2) return null;

  const min = Math.min(...values, baseline ?? Number.POSITIVE_INFINITY);
  const max = Math.max(...values, baseline ?? Number.NEGATIVE_INFINITY);
  const span = max - min || 1;
  const toY = (v: number) => 100 - ((v - min) / span) * 100;
  const stepX = 100 / (values.length - 1);

  const points = values.map((v, i) => `${(i * stepX).toFixed(2)},${toY(v).toFixed(2)}`).join(' ');
  const last = values[values.length - 1];

  return (
    <svg
      className={`sparkline is-${tone}`}
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      height={height}
      role="img"
      aria-label={ariaLabel}
    >
      {baseline !== undefined ? (
        <line
          x1="0"
          x2="100"
          y1={toY(baseline)}
          y2={toY(baseline)}
          className="sparkline-baseline"
          vectorEffect="non-scaling-stroke"
        />
      ) : null}
      <polyline points={points} vectorEffect="non-scaling-stroke" />
      <circle cx="100" cy={toY(last)} r="2.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/* ────────────────────────── Intervalo de predicción ───────────────────── */

export interface IntervalBarProps {
  point: number;
  lower: number;
  upper: number;
  /** Extremos del eje; por defecto se toma el intervalo con aire. */
  min?: number;
  max?: number;
  /** Referencia historica (mediana del baseline, por ejemplo). */
  reference?: number;
  referenceLabel?: string;
  format: (value: number) => string;
  ariaLabel: string;
}

/** Estimacion puntual con su banda: el numero y su incertidumbre, juntos. */
export function IntervalBar({
  point,
  lower,
  upper,
  min,
  max,
  reference,
  referenceLabel,
  format,
  ariaLabel,
}: IntervalBarProps) {
  const pad = (upper - lower) * 0.35 || 1;
  const lo = min ?? Math.min(lower - pad, reference ?? Number.POSITIVE_INFINITY);
  const hi = max ?? Math.max(upper + pad, reference ?? Number.NEGATIVE_INFINITY);
  const at = (v: number) => `${((v - lo) / (hi - lo || 1)) * 100}%`;

  return (
    <div className="interval" role="img" aria-label={ariaLabel}>
      <div className="interval-track">
        <span
          className="interval-band"
          style={{ left: at(lower), width: `${((upper - lower) / (hi - lo || 1)) * 100}%` }}
        />
        {reference !== undefined ? (
          <span className="interval-ref" style={{ left: at(reference) }} title={referenceLabel} />
        ) : null}
        <span className="interval-point" style={{ left: at(point) }} />
      </div>
      <div className="interval-scale">
        <span>{format(lower)}</span>
        <span className="interval-mid">{format(point)}</span>
        <span>{format(upper)}</span>
      </div>
    </div>
  );
}

/* ──────────────────────────────── Dumbbell ────────────────────────────── */

/** Dos valores del mismo item (entrenamiento vs prueba): una linea, dos puntos. */
export function Dumbbell({
  label,
  from,
  to,
  min,
  max,
  fromLabel,
  toLabel,
  format,
}: {
  label: string;
  from: number;
  to: number;
  min: number;
  max: number;
  fromLabel: string;
  toLabel: string;
  format: (value: number) => string;
}) {
  const at = (v: number) => `${((v - min) / (max - min || 1)) * 100}%`;
  const left = Math.min(from, to);
  const width = Math.abs(to - from);

  return (
    <div
      className="dumbbell"
      role="img"
      aria-label={`${label}: ${fromLabel} ${format(from)}, ${toLabel} ${format(to)}`}
    >
      <span className="dumbbell-label">{label}</span>
      <span className="dumbbell-track">
        <span
          className="dumbbell-link"
          style={{ left: at(left), width: `${(width / (max - min || 1)) * 100}%` }}
        />
        <span className="dumbbell-dot is-from" style={{ left: at(from) }} title={fromLabel} />
        <span className="dumbbell-dot is-to" style={{ left: at(to) }} title={toLabel} />
      </span>
      <span className="dumbbell-value">{format(to)}</span>
    </div>
  );
}

/* ─────────────────────────── Pie de figura ────────────────────────────── */

/** Nota metodologica al pie de un grafico: de donde sale y que supone. */
export const FigureNote = ({ children }: { children: ReactNode }) => (
  <p className="figure-note">{children}</p>
);
