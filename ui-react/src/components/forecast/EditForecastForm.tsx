/**
 * Formulario de edicion de un pronostico guardado (port de `_render_edit_form`).
 *
 * Al guardar, el backend vuelve a predecir con los inputs corregidos: el PATCH
 * devuelve el registro con el nuevo KGHORA.
 */

import { useState, type FormEvent } from 'react';

import { Icon } from '@/components/layout/icons';
import { Expander } from '@/components/ui/Expander';
import { Button, DateInput, NumberInput, Select, TextInput } from '@/components/ui/controls';
import { today } from '@/core/format';
import { useUpdateForecast } from '@/hooks/useForecasts';
import { useCatalogs } from '@/hooks/useVarieties';
import type { ForecastRecord } from '@/schemas/models';
import { buildForecastPayload } from '@/services/payloadBuilder';

interface FormState {
  fecha: string;
  externalId: string;
  formato: string;
  fundo: string;
  kgHa: number | null;
  dpc: number | null;
  ha: number | null;
  diaCosecha: number | null;
  indusPct: number | null;
  pBaya: number | null;
  horasEfectivas: number | null;
}

const initialState = (item: ForecastRecord): FormState => ({
  fecha: item.fecha || today(),
  externalId: item.externalId ?? '',
  formato: item.formato,
  fundo: item.fundo,
  kgHa: item.kgHa,
  dpc: item.dpc,
  ha: item.ha,
  diaCosecha: item.diaCosecha,
  indusPct: item.indusPct,
  pBaya: item.pBaya,
  horasEfectivas: item.horasEfectivas,
});

export function EditForecastForm({ item, onDone }: { item: ForecastRecord; onDone: () => void }) {
  const { data: catalogs } = useCatalogs();
  const update = useUpdateForecast();
  const [form, setForm] = useState<FormState>(() => initialState(item));

  const patch = <TKey extends keyof FormState>(key: TKey, value: FormState[TKey]) =>
    setForm((current) => ({ ...current, [key]: value }));

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const payload = buildForecastPayload({
      fecha: form.fecha,
      kgHa: form.kgHa ?? 0,
      dpc: form.dpc ?? 0,
      ha: form.ha ?? 0,
      diaCosecha: form.diaCosecha ?? 0,
      formato: form.formato,
      fundo: form.fundo,
      indusPct: form.indusPct,
      pBaya: form.pBaya,
      horasEfectivas: form.horasEfectivas,
      externalId: form.externalId,
    });
    update.mutate({ id: item.id, payload }, { onSuccess: onDone });
  };

  return (
    <Expander title={`Editar pronóstico #${item.id}`} defaultOpen>
      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <DateInput label="Fecha" value={form.fecha} onChange={(value) => patch('fecha', value)} />
        <TextInput
          label="External ID"
          value={form.externalId}
          onChange={(value) => patch('externalId', value)}
        />
        <Select
          label="Formato"
          value={form.formato}
          options={catalogs.formatos}
          onChange={(value) => patch('formato', value)}
        />
        <Select
          label="Fundo"
          value={form.fundo}
          options={catalogs.fundos}
          onChange={(value) => patch('fundo', value)}
        />
        <NumberInput
          label="KG/HA"
          value={form.kgHa}
          min={0.1}
          max={100_000}
          step={100}
          onChange={(value) => patch('kgHa', value)}
        />
        <NumberInput
          label="DPC"
          value={form.dpc}
          min={0}
          max={400}
          onChange={(value) => patch('dpc', value)}
        />
        <NumberInput
          label="HA"
          value={form.ha}
          min={0.1}
          max={10_000}
          step={0.5}
          onChange={(value) => patch('ha', value)}
        />
        <NumberInput
          label="DIA_COSECHA"
          value={form.diaCosecha}
          min={0}
          max={365}
          onChange={(value) => patch('diaCosecha', value)}
        />
        <NumberInput
          label="%INDUS"
          value={form.indusPct}
          min={0}
          max={100}
          step={0.5}
          placeholder="Opcional"
          onChange={(value) => patch('indusPct', value)}
        />
        <NumberInput
          label="P/BAYA (g)"
          value={form.pBaya}
          min={0}
          max={100}
          step={0.1}
          placeholder="Opcional"
          onChange={(value) => patch('pBaya', value)}
        />
        <NumberInput
          label="Horas Efectivas"
          value={form.horasEfectivas}
          min={0}
          max={24}
          step={0.5}
          placeholder="Opcional"
          onChange={(value) => patch('horasEfectivas', value)}
        />

        <div className="flex items-end gap-2">
          <Button type="submit" variant="primary" loading={update.isPending}>
            <Icon name="save" size={15} />
            Guardar cambios
          </Button>
          <Button onClick={onDone}>Cancelar</Button>
        </div>
      </form>
    </Expander>
  );
}
