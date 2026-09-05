# UI React — RND Forest

> **Antes de escribir código acá, leé los [invariantes](#invariantes-a-respetar) del final.** El #1
> (endpoints solo en `src/client/endpoints.ts`) es el que más se rompe.
> **Para validar tus cambios**: `npm run typecheck && npm run lint && npm run build` — el build de
> Docker corre `tsc -b`, así que un error de tipos rompe la imagen.

**Única UI del stack desde 2026-08-07**: la que levantan `task build` / `task up` y la que se
despliega en ECS. Es el port del dashboard Streamlit (`ui/`), retirado en ese mismo cambio.
**Las referencias a `ui/app/…` de más abajo son históricas**: ese directorio ya no existe.

## Stack

| Pieza | Elección | Por qué |
|---|---|---|
| Framework | **React 19** + TypeScript estricto + Vite 7 | — |
| Estado servidor | **TanStack Query v5** | reemplaza `@st.cache_data(ttl=…)`: mismos TTL, invalidación por clave |
| Estado cliente | **Zustand v5** | reemplaza `st.session_state` (grilla, filtros, selección, toasts) |
| Estilos | **Tailwind CSS v4** (CSS-first) | tokens portados de `ui/assets/css/style.css` |
| Gráficos | **plotly.js** (wrapper propio) | las figuras son el port 1:1 de `ui/app/components/charts/*.py` |
| Excel | **ExcelJS** (carga diferida) | leer uploads, generar plantillas y el `.xlsx` de datos reales |
| Rutas | **React Router v7** | conserva los `url_path` de `st.Page` |

### Sobre Redux — no lo agregues

El pedido mencionaba Zustand *y* Redux. Está implementado con **Zustand**
únicamente: TanStack Query ya posee todo el estado de servidor (caché,
reintentos, invalidación) y Zustand el de cliente. Sumar Redux Toolkit encima
duplicaría los mismos datos en un tercer contenedor sin agregar capacidad — la
guía oficial de RTK desaconseja usarlo como caché de datos remotos. Los stores
siguen igual el patrón que se le pide a Redux: estado plano, acciones con
nombre, selectores (`useGridStore((s) => s.rows)`) y cero mutación directa.

## Estructura

Espejaba la del UI Streamlit para que un cambio se ubicara en el mismo lugar;
esa correspondencia se mantiene como criterio de organización:

```
src/
  core/         config, constantes (TEMA, paleta), errores, formato, logger
  client/       endpoints + cliente HTTP (timeouts, normalización de errores)
  schemas/      entidades del dominio (mirror de los DTOs del backend)
  services/     casos de uso (health, variedades, pronósticos, seguimiento,
                validación del lote, payloads, plantillas)
  presenters/   agregación pura → view-models (home, models, forecast, tracking)
  hooks/        TanStack Query: queries, mutaciones, claves de caché
  store/        Zustand: grilla, filtros de seguimiento, historial, toasts
  components/   layout · ui · charts · drift · forecast · tracking
  pages/        una por página de `st.navigation`
  lib/          utilidades sin dominio (concurrencia, planillas, pegado, richText)
```

## Correspondencia de páginas

De dónde vino cada página (histórico — `ui/` ya no existe). Las rutas siguen
siendo las mismas que usaba Streamlit; se registran en `src/components/layout/navigation.ts`.

| Streamlit (`ui/app/views/`) | Ruta | React (`src/pages/`) |
|---|---|---|
| `home.py` | `/` | `DashboardPage.tsx` |
| `forecast.py` | `/pronosticar` | `ForecastPage.tsx` |
| `tracking.py` | `/seguimiento` | `TrackingPage.tsx` |
| `models.py` | `/modelos` | `ModelsPage.tsx` |
| `model_report.py` | `/dashboard` | `ModelReportPage.tsx` |
| `system.py` | `/sistema` | `SystemPage.tsx` |

Widgets equivalentes: `st.data_editor` → `components/ui/EditableGrid.tsx`
(incluye pegar desde Excel con Ctrl+V), `st.dataframe` → `DataTable`,
`st.tabs` → `Tabs`, `st.expander` → `Expander`, `st.plotly_chart` → `Plot`,
`st.success/warning/error/info` → `Banner` + toasts.

## Conexión con la API (sin CORS)

**Nunca pongas una URL absoluta de la API en el front.** El navegador siempre pega a `/api/*` del
mismo origen y el reenvío al FastAPI lo hace el proxy del dev-server de Vite (`DEV_API_URL`) en
desarrollo, o nginx (`API_URL`, `nginx/default.conf.template`) en el contenedor. Por eso
**tampoco hace falta tocar `CORS_ORIGINS`** de la API.

`docker-entrypoint.sh` reescribe el proxy y `config.js` en cada arranque: cambiar `API_URL` o los
timeouts **no** requiere reconstruir la imagen.

## Comandos

```bash
# Desarrollo (necesita la API arriba en :8000 — p. ej. `task up`)
npm install
npm run dev            # http://localhost:5173

npm run build          # tsc -b && vite build
npm run lint
npm run typecheck
```

Con el stack de compose:

```bash
docker compose up -d --build ui-react   # http://localhost:3000
docker compose logs -f ui-react
docker compose down
```

## Variables de entorno

Ver `.env.example`. En el contenedor las lee `docker-entrypoint.sh`:
`API_URL`, `API_BASE_PATH`, `TIMEOUT_*`, `CACHE_TTL_*`,
`API_PROXY_READ_TIMEOUT`, `MAX_UPLOAD_SIZE`.

## Invariantes a respetar

**Los 6 son bloqueantes en review.**

1. **Los endpoints son contrato**: viven solo en `src/client/endpoints.ts` y son
   el espejo de la superficie de la API (`api/app/routers/`). No inventar rutas
   en componentes. Si cambia un router, cambia este archivo (CLAUDE.md #10).
2. **Las páginas no hacen cuentas**: la agregación va en `presenters/`, la
   lógica de negocio en `services/`. Igual que la regla de "vista delgada" del
   UI Streamlit.
3. **Las figuras Plotly son funciones puras** en `components/charts/figures/`;
   los componentes las envuelven en `useMemo` y `Plot` las memoiza.
4. **`schemas/` no importa de `services/` ni de `client/`** — es la misma regla
   que evitaba el ciclo `client.mappers ⇄ schemas` en Python.
5. **La validación del lote replica el esquema pandera del backend**
   (`services/batchValidation.ts`). Si cambian los rangos en la API, cambian
   también acá.
6. **Nada de `dangerouslySetInnerHTML`** con datos del backend: el markdown
   ligero se renderiza como JSX en `lib/richText.tsx`; el reporte HTML del
   modelo va en un `<iframe sandbox>`.

## Verificación de la auditoría de interfaz (2026-09-05)

```bash
npm ci
npm test
npm run lint
npm run build
```

`npm test` ejecuta contratos de métricas ausentes, bandas, corte temporal,
paginación, agregaciones y contraste. No necesita API ni datos reales.

Para revisar las seis pantallas con respuestas simuladas:

```bash
npx playwright install chromium
npm run dev -- --host 127.0.0.1
# En otra terminal:
npm run test:browser
```

Playwright necesita las bibliotecas de sistema compatibles con Chromium.
`UI_BASE_URL` permite cambiar el puerto local; la prueba rechaza destinos que
no sean localhost/127.0.0.1. Todas las rutas `/api/**` se interceptan, incluidas
las escrituras de prueba. Capturas y resumen quedan en `/tmp/rnd-ui-review`
(o `UI_SCREENSHOT_DIR`). No ejecutarla contra producción.

La prueba comprueba cuatro anchos (1440/1024/720/390), teclado, errores de
JavaScript, datos vacíos y fallos, además de bandas API/legacy. El ancho 720
comprueba reflujo equivalente a reducir a la mitad 1440; no sustituye una
prueba de zoom nativo ni una auditoría con lector de pantalla.

El seguimiento aplica un corte conservador: emisión y última modificación
anteriores al día objetivo. Excluye cambios posteriores sin reconstruir
revisiones sobrescritas. La sensibilidad retrospectiva es opcional y usa el
modelo actual; no constituye atribución causal. La portada separa evidencia
operativa de métricas de entrenamiento.

La API todavía debe exponer versión de emisión, metadata de calibración,
protocolo temporal y telemetría para completar esas capacidades. La UI muestra
su ausencia y no genera resultados sustitutivos. Consulte la
[auditoría y remediación](../docs/10-auditoria-ui-react-2026-09-05.md).
