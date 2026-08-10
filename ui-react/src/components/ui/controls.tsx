/**
 * Controles de formulario — los equivalentes de `st.selectbox`, `st.button`,
 * `st.number_input`, `st.text_input`, `st.date_input`, `st.checkbox`,
 * `st.file_uploader`, `st.progress` y `st.spinner`.
 *
 * Todos son controlados y accesibles (label asociado por `id`), para que la
 * pagina solo se ocupe de la composicion.
 */

import { useId, type ChangeEvent, type ReactNode } from 'react';

export type ButtonVariant = 'default' | 'primary' | 'danger' | 'ghost';

export function Button({
  children,
  onClick,
  variant = 'default',
  type = 'button',
  disabled = false,
  loading = false,
  fullWidth = false,
  className = '',
  title,
}: {
  children: ReactNode;
  onClick?: () => void;
  variant?: ButtonVariant;
  type?: 'button' | 'submit';
  disabled?: boolean;
  loading?: boolean;
  fullWidth?: boolean;
  className?: string;
  title?: string;
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      title={title}
      aria-busy={loading || undefined}
      className={`btn ${variant} ${fullWidth ? 'w-full' : ''} ${className}`}
    >
      {loading ? <span className="spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

interface FieldProps {
  label: string;
  /** Oculta el label visualmente pero lo conserva para lectores de pantalla. */
  hideLabel?: boolean;
  help?: string;
  children: (id: string) => ReactNode;
}

export function Field({ label, hideLabel = false, help, children }: FieldProps) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className={hideLabel ? 'sr-only' : 'field-label'}>
        {label}
      </label>
      {children(id)}
      {help ? <p className="caption mt-1">{help}</p> : null}
    </div>
  );
}

export function Select({
  label,
  value,
  options,
  onChange,
  hideLabel = false,
  disabled = false,
  placeholder,
}: {
  label: string;
  value: string;
  options: readonly string[];
  onChange: (value: string) => void;
  hideLabel?: boolean;
  disabled?: boolean;
  placeholder?: string;
}) {
  return (
    <Field label={label} hideLabel={hideLabel}>
      {(id) => (
        <select
          id={id}
          className="input"
          value={value}
          disabled={disabled}
          onChange={(event: ChangeEvent<HTMLSelectElement>) => onChange(event.target.value)}
        >
          {placeholder !== undefined && <option value="">{placeholder}</option>}
          {options.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export function TextInput({
  label,
  value,
  onChange,
  hideLabel = false,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hideLabel?: boolean;
  placeholder?: string;
}) {
  return (
    <Field label={label} hideLabel={hideLabel}>
      {(id) => (
        <input
          id={id}
          type="text"
          className="input"
          value={value}
          placeholder={placeholder}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  );
}

export function NumberInput({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  hideLabel = false,
  placeholder,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  step?: number;
  hideLabel?: boolean;
  placeholder?: string;
}) {
  return (
    <Field label={label} hideLabel={hideLabel}>
      {(id) => (
        <input
          id={id}
          type="number"
          className="input"
          value={value ?? ''}
          min={min}
          max={max}
          step={step}
          placeholder={placeholder}
          onChange={(event) =>
            onChange(event.target.value === '' ? null : Number(event.target.value))
          }
        />
      )}
    </Field>
  );
}

export function DateInput({
  label,
  value,
  onChange,
  hideLabel = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hideLabel?: boolean;
}) {
  return (
    <Field label={label} hideLabel={hideLabel}>
      {(id) => (
        <input
          id={id}
          type="date"
          className="input"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  );
}

export function Checkbox({
  label,
  checked,
  onChange,
  help,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  help?: string;
}) {
  const id = useId();
  return (
    <div>
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="checkbox"
          className="size-4 accent-[var(--color-brand)]"
          checked={checked}
          onChange={(event) => onChange(event.target.checked)}
        />
        <label htmlFor={id} className="text-sm text-[var(--color-ink-body)]">
          {label}
        </label>
      </div>
      {help ? <p className="caption mt-1">{help}</p> : null}
    </div>
  );
}

/** Equivalente a `st.multiselect` — lista de casillas con «todos / ninguno». */
export function MultiSelect({
  label,
  options,
  selected,
  onChange,
}: {
  label: string;
  options: readonly string[];
  selected: readonly string[];
  onChange: (values: string[]) => void;
}) {
  const allSelected = selected.length === options.length && options.length > 0;

  const toggle = (option: string) =>
    onChange(
      selected.includes(option)
        ? selected.filter((value) => value !== option)
        : [...selected, option],
    );

  return (
    <fieldset className="min-w-0">
      <legend className="field-label">{label}</legend>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          className="btn ghost !px-2 !py-0.5 !text-xs"
          onClick={() => onChange(allSelected ? [] : [...options])}
        >
          {allSelected ? 'Ninguno' : 'Todos'}
        </button>
        {options.map((option) => {
          const active = selected.includes(option);
          return (
            <button
              key={option}
              type="button"
              aria-pressed={active}
              onClick={() => toggle(option)}
              className={`badge cursor-pointer border transition-colors ${
                active
                  ? 'border-[var(--color-brand)] bg-[var(--color-brand-soft)] text-[var(--color-brand)]'
                  : 'border-transparent'
              }`}
            >
              {option}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

export function FileInput({
  label,
  accept,
  onSelect,
  selectedName,
}: {
  label: string;
  accept: string;
  onSelect: (file: File | null) => void;
  selectedName?: string | null;
}) {
  return (
    <Field label={label}>
      {(id) => (
        <>
          <input
            id={id}
            type="file"
            accept={accept}
            className="input file:mr-3 file:rounded file:border-0 file:bg-[var(--color-brand-soft)] file:px-3 file:py-1 file:text-sm file:font-semibold file:text-[var(--color-brand)]"
            onChange={(event) => onSelect(event.target.files?.[0] ?? null)}
          />
          {selectedName ? <p className="caption mt-1">Seleccionado: {selectedName}</p> : null}
        </>
      )}
    </Field>
  );
}

export function ProgressBar({ value, text }: { value: number; text?: string }) {
  const pct = Math.round(Math.min(1, Math.max(0, value)) * 100);
  return (
    <div>
      <div
        className="progress-track"
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div className="progress-bar" style={{ width: `${pct}%` }} />
      </div>
      {text ? <p className="caption mt-1">{text}</p> : null}
    </div>
  );
}

/** Equivalente a `st.spinner`: mensaje con indicador mientras se resuelve algo. */
export const Spinner = ({ text }: { text: string }) => (
  <p className="caption flex items-center gap-2" role="status">
    <span className="spinner text-[var(--color-brand)]" aria-hidden="true" />
    {text}
  </p>
);
