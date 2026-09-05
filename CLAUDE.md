# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Production documentation scope

Production work requested as a guide or audit stays inside `docs/02-produccion-aws.md`.
Keep complete copy-paste blocks in incremental order. Do not materialize `infra/`, AWS
Taskfiles, workflows or deployment scripts while editing the guide. The user explicitly
required their removal on 2026-09-05, including the root `Taskfile.yml`. Its minimal launcher and incremental additions
live in production guide Part 0; do not recreate it when editing documentation. Preserve independent application changes.

## What this is

Monorepo for an MLOps system that forecasts harvest productivity (`KG/JR_H`, kg per
jornal-hour) per crop **variety**. Three deployables share one ML codebase (`src/`):

| Piece | Location | Role |
|---|---|---|
| Trainer | `src/` + `main.py` | trains XGB + LGB per variety, picks a champion, registers `rnd-forest-<variety>` in MLflow |
| API | `api/` (FastAPI) | serves the registered models + persists forecasts to Postgres |
| UI | `ui-react/` (React 19 + Vite) | management dashboard that consumes the API |

The repo is historically named `ml_random_forest` but trains **XGBoost + LightGBM**, not Random Forest.
(A third backend, GPBoost/mixed-effects, was evaluated and removed — see #N in README: the data
has no group structure that random effects capture beyond the per-group lag features.)

Code comments and docs are written in **Spanish** — match that when editing. In docs/comments
reference sections as `#N`, not `§N`.

## Authoritative docs (read before deep work — do not duplicate them here)

- **`README.md`** — the full ML design: pipeline flow, feature schema, champion selection,
  nested-CV, anti-overfitting, MLflow conventions, outputs. This is the deepest source.
- **`docs/01-local.md`** and **`docs/02-produccion-aws.md`** — step-by-step runbooks for local and
  AWS stand-up.
- **`docs/adr/`** — the ratified decisions (ADR-001..009), referenced throughout the code.
- **`docs/03-arquitectura.md`** — visual layer (Mermaid C4 + sequence + deployment diagrams) of the
  end-to-end system. Complements the README's ASCII map; does not duplicate it.
- **`docs/04-guia-validacion-estadistica.md`** — validation policy: nowcasting vs ex-ante, dual CV,
  which metrics to read together, temporal gate.
There is **no `docs/05`**: the ML audit (findings + prioritized experiment plan) was retired from
the tree in `c289abd`. Read it before touching tuning or feature flags with
`git show c289abd^:docs/05-auditoria-ml-2026-08-07.md`.

`tasks/` (the five namespaced taskfiles + shell helpers) is **not in the repo**: it is pasted from
`docs/01-local.md` #4.6.2 (`local.yml`) and `docs/02-produccion-aws.md` #4.1.3–4.1.7 (the rest).
Because of that, the documented base `Taskfile.yml` declares **no `includes:` at all** and ships only the
local (Tramo I) tasks — so `task` works after copying the base from production guide Part 0. When you paste a `tasks/*.yml`, you also
add its `includes:` entry; declaring one whose file is missing breaks *every* `task` invocation,
`task --list` included, since go-task resolves `includes:` before dispatching.
- **`CONTRIBUTING.md`** — onboarding/how-to-work: setup, dev loop, commit convention, and the
  invariants checklist for structural PRs.

## Commands

`Taskfile.yml` (go-task) is the command hub. The **documented base is local-only**: it loads `.env`,
declares no `includes:`, and mentions AWS nowhere. Going to prod *adds* layers on top of it
(`tasks/local.yml`, then the AWS namespaces `infra:`/`ecr:`/`batch:`/`ops:` + their shortcuts and
`data:upload`) — see `docs/01-local.md` #4.6 for the layer table. Run `task` (no args) for the full
menu, `task --list` for every task.

### Local dev (docker compose: postgres + mlflow + api + ui-react + trainer)

```bash
task setup                                  # one-off: checks host reqs, creates .env + the S3 artifacts bucket
task build                                  # build trainer+api+ui-react images + bring up the whole stack
task up                                     # bring up stack without rebuild
task data:split                             # generate data/training/DB-HISTORICA.xlsx (runs in trainer container)
task train VARIETIES=POP TUNING=smoke       # train (smoke ~1min); TUNING defaults to dev (~30min) locally
task eda VARIETIES=POP                       # standalone EDA (no training)
task status                                 # what's running + URLs + which log to read (`task urls` = URLs only)
docker compose logs -f mlflow api           # tail the stack (there is no `task logs`)
task down                                   # stop services (preserves the pg-data volume)
```

`task` with no args prints the curated first-run path (setup → build → data:split →
train smoke → UI); the task descriptions number the same four steps.

Local URLs once up: UI `:3000`, API Swagger `:8000/docs`, MLflow `:5000`.
There is **no `:80`** locally — that's the prod ALB. There is **no static reports
server** either (removed 2026-08-11, ADR-006): the champion report is read in the UI
("Reporte por variedad" → `GET /api/varieties/{v}/dashboard`, which pulls the artifact
from MLflow) or straight from the run's `winner_dashboard/` in MLflow. The HTML/Excel
still land in `reports/`+`artifacts/` on disk — open `reports/index.html` via `file://`.

### Lint

```bash
task lint          # == ruff check src/ main.py scripts/ api/ tests/   (ruff config in pyproject.toml; py312, 100 col)
task typecheck     # == mypy src api/app
                   # the React UI has its own: cd ui-react && npm run lint && npm run typecheck
```

`ruff` is the only formatter/linter (replaces black+isort+flake8+pyupgrade). Install dev deps with
`pip install -r requirements.txt -r requirements-dev.txt`.

### Tests

La suite mínima de contratos está committeada en `tests/` y es obligatoria (ADR-010, que supersede
ADR-008). `task check` ejecuta lint + mypy + tests; ampliar cobertura por riesgo antes de producción.

La validación es lint + stack local: `task build` → `task train VARIETIES=POP TUNING=smoke` →
revisar UI/MLflow. En `ui-react/` la validación es `npm run typecheck && npm run lint && npm run build`
(el build de Docker corre `tsc -b && vite build`, así que un error de tipos rompe la imagen).

El **CD** (GHA OIDC → ECR/ECS deploy) es deliberadamente Terraform pegable en
`docs/02-produccion-aws.md` #3.11 (`infra/modules/cicd/`), no un workflow committeado.

### Running the apps standalone (rarely needed; compose is the norm)

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000   # from api/  (or: fastapi dev app/main.py)
npm run dev                                        # from ui-react/ (Vite :5173, proxies /api -> :8000)
python main.py --tuning dev --varieties POP        # trainer CLI (needs a venv + a reachable MLflow server)
```

### AWS — **not in the repo**; pasted from the guide

Like `tasks/` and `infra/`, the AWS half of the command hub lives only in
`docs/02-produccion-aws.md` #4.1.8 (root shortcuts) and #4.1.3–4.1.7 (the namespaces). The
documented base `Taskfile.yml` is local-only, so none of the commands below exist until you paste them.
They are listed here because the invariants and the operating model below refer to them:

```bash
task deploy        # full stand-up: storage -> 4 ECR images -> rest of infra
task smoke         # deploy + one Batch POP smoke job
task rebuild / teardown  # THE weekly cycle: rebuild Wednesday, teardown Thursday
task wake / sleep  # short pauses only (1-2 nights); scheduler scales Fargate to 0 + stops RDS
task status        # terraform outputs + cluster state + public URLs
task destroy / nuke  # DESTRUCTIVE (nuke also removes tfstate + OIDC)
```

Pasting the AWS layer **deletes nothing**: the prod shortcuts that would collide with a local
YAML key are namespaced (`prod:status`, `prod:urls`) — a duplicate key makes the whole Taskfile
fail to parse. The one key that does change is `default`: #4.1.8.1 ships the merged menu (local
sections + the four AWS ones), so replace it wholesale rather than editing it by hand.
The `includes:` block grows one namespace per guide section (#4.1.3–#4.1.6), each bringing
only the vars it consumes.

**Operating model**: the prod stack lives only Wednesday-Thursday, window 08:00-16:00 PET
(`workdays_cron = "WED,THU"`), and is torn down in between — see `docs/02-produccion-aws.md` #9.
`teardown`/`rebuild` is the recurring cycle, **not** `destroy` (which empties the S3 buckets
holding models and reports) and **not** `sleep` (the ~6-day pause brushes against RDS's
7-day auto-restart, and the `keepstop` lambda that would re-stop it dies with the ALB).

## Non-obvious invariants (learned by reading across files — keep these intact)

1. **`src/` is the single source of truth for ML code.** `api/Dockerfile`'s build context is the
   **repo root** (not `api/`) specifically so it can `COPY src/` — the trainer and the API load the
   exact same pipeline code. Never vendor/copy ML logic into `api/`; it will silently drift.

2. **The pipeline always trains every backend in the registry; there is no flag to force one model**
   (ADR-002). `src/step_05_evaluate/champion.py::select_champion` decides the winner per variety via a
   strict lex-order: gap gate (`gap_rel = |gap|/MAE_test <= CHAMPION_MAX_GAP_REL`, a constraint — not minimized) →
   OOF business MAPE (honest generalization) → wall time. `full_mape` (in-sample) is informational
   only. Adding a backend = one new file in `src/step_04_train/` + its entry in `registry.py` and
   `search_spaces.py`; `tuning.py` is untouched. `--tuning smoke` runs never register models.

3. **The MLflow backend is ALWAYS Postgres + S3** (ADR-001/003). Never introduce `file://mlruns`,
   sqlite, or LocalStack. `mlruns/` in the tree is legacy.

4. **`step_XX_verbo/` module names encode pipeline order and must not be renamed.** Renaming breaks
   every `from src.step_X import …` *and* the paths baked into already-serialized `.joblib` pipelines.

5. **The React UI never talks to the API cross-origin.** The browser always hits `/api/*` on its own
   origin; nginx (container, `ui-react/nginx/default.conf.template`) and the Vite dev proxy forward it
   to the FastAPI. That is why `CORS_ORIGINS` does not need to list the UI, and why `apiBasePath` is a
   relative path. Do not replace it with an absolute API URL. Pages live in `src/pages/` and are
   registered in `src/components/layout/navigation.ts`, which keeps the `url_path`s the Streamlit UI
   used (`/pronosticar`, `/seguimiento`, `/modelos`, `/dashboard`, `/sistema`).

6. **In production the API is routed by specific path prefixes** (`/api/health*`, `/api/forecasts*`,
   `/api/varieties*`, `/api/history*`, `/docs`, …), **never a generic `/api/*`** — MLflow with
   `--serve-artifacts` owns `/api/2.0/mlflow-artifacts/*` and a wildcard would steal it. Since the UI is
   React (2026-08-07) the **browser** calls those prefixes on the ALB origin — the container's nginx
   proxy (`http://api.ml-training.local:8000`) only serves requests that reach the container directly
   (i.e. locally). A new API router therefore needs its prefix added to the listener rule or the UI
   breaks in prod.

7. **The `forecasts` Postgres DB is separate from the MLflow DB.** Locally both live in one Postgres
   (initdb creates `forecasts`). In prod the API reuses MLflow's RDS and auto-creates `forecasts` on first
   boot (`api/app/models/database.py::ensure_database`, idempotent).

8. **`MODEL_REGISTRY_PREFIX` default `rnd-forest-` is a contract** between trainer and API: the API loads
   models as `rnd-forest-<variety>`. Changing it requires coordinating both sides.

9. **Lag features are computed INSIDE the sklearn Pipeline** (`LagFeatureTransformer`, step 0 of
   `build_preprocessing_pipeline`) so each CV fold computes lags only from its own train slice —
   `data_loader.py` returns the 9 raw columns only. Do not move lag computation back to the loader:
   computing lags over the full dataset before the CV split leaks future information across folds.
   The transformer bakes its feature flags into `flags_` at fit time (self-contained serialization);
   never read env flags at transform time.

10. Both API and UI follow the same layered structure (`core/`, `services/`, `schemas/`, `client/`,
    plus `routers/` in the API and `presenters/ hooks/ store/ pages/ components/` in the UI). The UI's
    `src/client/endpoints.ts` mirrors the API's surface; keep them in sync. Server state lives in
    TanStack Query (it replaced `@st.cache_data`, same TTLs) and client state in Zustand (it replaced
    `st.session_state`) — never duplicate server data into a Zustand store.
