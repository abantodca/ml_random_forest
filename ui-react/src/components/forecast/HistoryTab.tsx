/**
 * Pestana «Historial»: filtros, tabla y CRUD por seleccion.
 * Port de `components/forecast_tabs/tab_list.py` + `forms/search_filters.py`.
 */

import { useMemo, type FormEvent } from 'react';

import { Banner, Caption, EmptyState, SectionTitle } from '@/components/layout/primitives';
import { Icon } from '@/components/layout/icons';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { Expander } from '@/components/ui/Expander';
import { Button, DateInput, NumberInput, Select, Spinner } from '@/components/ui/controls';
import { fmt, fmtGrouped, fmtPct } from '@/core/format';
import { useDeleteForecast, useForecastList } from '@/hooks/useForecasts';
import type { ForecastRecord } from '@/schemas/models';
import { useHistoryStore } from '@/store/historyStore';
import { EditForecastForm } from './EditForecastForm';
import { ForecastRevisions } from './ForecastRevisions';

const TODAS = 'Todas';
/** El formato se muestra tal cual: una etiqueta legible vale mas que un icono. */

const COLUMNS: ReadonlyArray<Column<ForecastRecord>> = [
  { key: 'id', header: 'ID', render: (item) => item.id, numeric: true, width: '4rem' },
  { key: 'variedad', header: 'Variedad', render: (item) => item.variety },
  { key: 'fecha', header: 'Fecha', render: (item) => item.fecha },
  {
    key: 'formato',
    header: 'Formato',
    render: (item) => item.formato,
  },
  { key: 'fundo', header: 'Fundo', render: (item) => item.fundo || '—' },
  { key: 'kgha', header: 'KG/HA', render: (item) => fmtGrouped(item.kgHa, 0), numeric: true },
  { key: 'dpc', header: 'DPC', render: (item) => fmt(item.dpc, 0), numeric: true },
  { key: 'indus', header: '%INDUS', render: (item) => fmtPct(item.indusPct), numeric: true },
  {
    key: 'kghora',
    header: 'KGHORA Pred',
    render: (item) => fmt(item.kghoraPred),
    numeric: true,
    help: 'kg/jornal-hora',
  },
];

export function HistoryTab({ allNames }: { allNames: readonly string[] }) {
  const { draft, applied, selectedId, action, setDraft, submit, selectRow, setAction } =
    useHistoryStore();

  const query = useMemo(
    () => ({
      variety: applied?.variety ?? undefined,
      fecha: applied?.fecha ?? undefined,
      limit: applied?.limit ?? 100,
    }),
    [applied],
  );
  const { data, isFetching, error } = useForecastList(query, applied !== null);

  const items = data?.items ?? [];
  const selected = items.find((item) => item.id === selectedId) ?? null;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };

  return (
    <div className="flex flex-col gap-3">
      <SectionTitle>Buscar pronósticos</SectionTitle>
      <form onSubmit={handleSubmit} className="grid grid-cols-1 items-end gap-3 sm:grid-cols-4">
        <Select
          label="Filtrar por variedad"
          value={draft.variety ?? TODAS}
          options={[TODAS, ...allNames]}
          onChange={(value) => setDraft({ variety: value === TODAS ? null : value })}
        />
        <DateInput
          label="Filtrar por fecha (opcional)"
          value={draft.fecha ?? ''}
          onChange={(value) => setDraft({ fecha: value || null })}
        />
        <NumberInput
          label="Límite"
          value={draft.limit}
          min={10}
          max={5000}
          step={10}
          onChange={(value) => setDraft({ limit: value ?? 100 })}
        />
        <Button type="submit" variant="primary" loading={isFetching}>
          <Icon name="search" size={15} />
          Buscar
        </Button>
      </form>

      {error ? <Banner variant="danger" message={`Error: ${error.message}`} /> : null}
      {isFetching ? <Spinner text="Cargando pronósticos..." /> : null}

      {applied !== null && !isFetching && !error && items.length === 0 ? (
        <EmptyState
          title="Sin pronósticos con esos filtros"
          icon="search"
          help="Ajustá la variedad o la fecha y volvé a buscar."
        />
      ) : null}

      {items.length > 0 ? (
        <>
          <Banner
            variant="info"
            message={`Mostrando **${items.length}** de **${data?.total ?? 0}** pronósticos`}
          />
          <DataTable
            rows={items}
            columns={COLUMNS}
            rowKey={(item) => item.id}
            selectedKey={selectedId}
            onSelect={(item) => selectRow(item.id)}
            caption="Pronósticos guardados"
          />

          {selected ? (
            <>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => setAction('detail')}>
                  <Icon name="eye" size={15} />
                  Detalle
                </Button>
                <Button onClick={() => setAction('edit')}>
                  <Icon name="edit_note" size={15} />
                  Editar
                </Button>
                <Button onClick={() => setAction('delete')}>
                  <Icon name="trash" size={15} />
                  Eliminar
                </Button>
              </div>
              <ActionPanel item={selected} action={action} onClose={() => setAction(null)} />
            </>
          ) : (
            <Caption>Selecciona una fila para ver acciones.</Caption>
          )}
        </>
      ) : null}
    </div>
  );
}

function ActionPanel({
  item,
  action,
  onClose,
}: {
  item: ForecastRecord;
  action: 'detail' | 'edit' | 'delete' | null;
  onClose: () => void;
}) {
  if (action === 'detail') return <DetailPanel item={item} />;
  if (action === 'edit') return <EditForecastForm item={item} onDone={onClose} />;
  if (action === 'delete') return <DeleteConfirmation item={item} onClose={onClose} />;
  return null;
}

function DetailPanel({ item }: { item: ForecastRecord }) {
  const fields: Array<[string, string]> = [
    ['ID', String(item.id)],
    ['Variedad', item.variety],
    ['Fecha', item.fecha || '—'],
    ['External ID', item.externalId ?? '—'],
    ['Fundo', item.fundo || '—'],
    ['Formato', item.formato],
    ['KG/HA', fmtGrouped(item.kgHa)],
    ['DPC', String(item.dpc)],
    ['HA', String(item.ha)],
    ['DIA_COSECHA', String(item.diaCosecha)],
    ['%INDUS', fmtPct(item.indusPct, 2)],
    ['P/BAYA', item.pBaya === null ? '—' : String(item.pBaya)],
    ['Horas Efectivas', item.horasEfectivas === null ? '—' : String(item.horasEfectivas)],
    ['KGHORA Pred', fmt(item.kghoraPred, 4)],
    ['KGJN Pred', fmt(item.kgjnPred, 4)],
    ['Límite inferior API', fmt(item.kghoraLo, 4)],
    ['Límite superior API', fmt(item.kghoraHi, 4)],
    ['Versión de emisión', item.modelVersion ?? 'No disponible'],
    ['Modelo', item.modelName ?? 'No disponible'],
    ['Run de emisión', item.modelRunId ?? 'No disponible'],
    ['Método de banda', item.uncertaintyMethod ?? 'No disponible'],
    ['Alcance de banda', item.uncertaintyScope ?? 'No disponible'],
  ];

  return (
    <Expander title={`Detalle del pronóstico #${item.id}`} defaultOpen>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {fields.map(([label, value]) => (
          <div key={label} className="card p-3">
            <p className="kpi-head">{label}</p>
            <p className="text-base font-bold text-[var(--color-ink)]">{value}</p>
          </div>
        ))}
      </div>
      <Caption>
        Creado: {item.createdAt} · Actualizado: {item.updatedAt}
      </Caption>
      <ForecastRevisions id={item.id} updatedAt={item.updatedAt} />
    </Expander>
  );
}

function DeleteConfirmation({ item, onClose }: { item: ForecastRecord; onClose: () => void }) {
  const remove = useDeleteForecast();

  return (
    <div className="flex flex-col gap-2">
      <Banner
        variant="warning"
        message={`¿Eliminar pronóstico **#${item.id}** (${item.variety} — ${item.fecha})?`}
      />
      <div className="flex gap-2">
        <Button
          variant="danger"
          loading={remove.isPending}
          onClick={() => remove.mutate(item.id, { onSuccess: onClose })}
        >
          Sí, eliminar
        </Button>
        <Button onClick={onClose}>Cancelar</Button>
      </div>
    </div>
  );
}
