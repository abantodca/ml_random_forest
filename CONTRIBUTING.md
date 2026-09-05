# Contribuir a ml_training

> **Empezá por acá si vas a escribir código.** Corré el #1 una vez, seguí el ciclo del #2 en cada
> cambio, y **si tu PR es estructural, pasá el checklist del #5 antes de abrirlo** — romper uno de
> esos invariantes invalida modelos en producción.

**Dónde está lo demás**: el qué/por qué del ML en [`README.md`](README.md) · los invariantes en
[`CLAUDE.md`](CLAUDE.md) · los runbooks en [`docs/01-local.md`](docs/01-local.md) y
[`docs/02-produccion-aws.md`](docs/02-produccion-aws.md) · los diagramas en
[`docs/03-arquitectura.md`](docs/03-arquitectura.md) · las decisiones en [`docs/adr/`](docs/adr/).

## 1. Setup local (una vez)

```bash
# Dev deps (linter, hooks, type-checker y pytest; ver ADR-010)
pip install -r requirements.txt -r requirements-dev.txt
pre-commit install                 # instala los git hooks (ruff + higiene)

# Stack completo (postgres + mlflow + api + ui-react + trainer)
task setup                         # requisitos del host + .env + bucket S3 (idempotente)
task build                         # build de imágenes + levanta todo
task data:split                    # genera data/training/DB-HISTORICA.xlsx
task train VARIETIES=POP TUNING=smoke   # sanity ~1 min
```

URLs: UI `:3000` · API `:8000/docs` · MLflow `:5000`. Los reportes HTML se ven en la
UI o en los artifacts del run en MLflow (no hay servidor estático: ADR-006).
`task` (sin args) lista el menú; `task --list` muestra todo.

## 2. Ciclo de trabajo

1. **Rama** desde `main` (`git switch -c tipo/descripcion`).
2. Edita. Los hooks de `pre-commit` formatean/lint en cada commit.
3. **Lint** manual: `task lint` (== `ruff check …`). Formato: `ruff format .`.
4. Cambios estructurales: validar con el stack (`task build` → `task train …` → revisar
   UI/API/MLflow). La suite de contratos está versionada (ADR-010): ejecutá `task check` en cada
   cambio antes de abrir el PR.
5. **Commit** en español, `tipo(scope): resumen` (ver #4).

## 3. Convenciones de código

- **Idioma:** comentarios y docs en **español**. Referencias a secciones como
  `#N`, no `§N`.
- **Estilo:** `ruff` es el único formatter+linter (reemplaza black+isort+flake8+
  pyupgrade). Python 3.12, 100 columnas, comillas dobles. Config en `pyproject.toml`.
- **Typing:** gradual y opt-in (`mypy`, ver `pyproject.toml [tool.mypy]`). Aún no
  es gate. Al anotar un módulo, sube su rigor con un `override`.
- **Lee como el código vecino:** densidad de comentarios, naming e idioma del
  módulo que tocas.

## 4. Mensajes de commit

`tipo(scope): resumen en imperativo`. Tipos: `feat fix refactor perf chore docs
test`. Scope = área (`tuning`, `api`, `ui`, `taskfile`, `tooling`…). El cuerpo
explica el **porqué**, no el qué. Ejemplos reales del historial:
`perf(tuning): piso LR 1e-2 …`, `fix(taskfile): TUNING default prod_xl …`.

## 5. ⚠️ Checklist de invariantes (antes de un PR estructural)

**Marcá los 10 antes de abrir el PR.** Romper uno invalida modelos en producción o el despliegue, y
el error aparece lejos de la causa. Detalle en `CLAUDE.md` #1–#10.

- [ ] **No vendoricé lógica ML fuera de `src/`** — es la única fuente de verdad;
      la API la `COPY`a desde la raíz (#1).
- [ ] **No renombré ni moví paquetes `step_XX_verbo/`** — sus paths están
      horneados en los `.joblib` serializados y en los imports (#4).
- [ ] **No introduje `file://mlruns`, sqlite ni LocalStack** — MLflow es
      **siempre** Postgres + S3 (#3, ADR-001/003).
- [ ] **Los lags siguen DENTRO del Pipeline** (`LagFeatureTransformer`), no en el
      loader — mover rompe el anti-leakage de CV (#9).
- [ ] **No cambié `MODEL_REGISTRY_PREFIX` (`rnd-forest-`)** sin coordinar
      trainer **y** API (#8).
- [ ] **API ruteada por prefijos específicos**, nunca `/api/*` genérico — colisiona
      con `--serve-artifacts` de MLflow (#6).
- [ ] **UI: el front pega a `/api/*` del mismo origen** (nginx / proxy de Vite);
      no metí una URL absoluta de la API ni toqué `CORS_ORIGINS` por eso (#5).
- [ ] **Si toqué la superficie de la API, sincronicé `ui-react/src/client/endpoints.ts`** (#10).
- [ ] **UI: `npm run typecheck && npm run lint` en verde** (el build de Docker
      corre `tsc -b`, así que un error de tipos rompe la imagen).
- [ ] **¿Nuevo backend de modelo?** Un archivo en `src/step_04_train/` + entrada
      en `registry.py` y `search_spaces.py`. `tuning.py` queda intacto (#2).

## 6. Estructura del repo (mapa rápido)

| Carpeta | Qué |
|---|---|
| `src/` | pipeline ML (única fuente de verdad) — `step_01..06`, `orchestration/`, `pipeline/`, `diagnostics/` |
| `api/app/` | FastAPI en capas (`routers/ services/ models/ crud/ schemas/`) |
| `ui-react/src/` | React 19 + TS en capas (`core/ client/ schemas/ services/ presenters/ hooks/ store/ components/ pages/`) |
| `scripts/` | helpers, no lógica ML — ver abajo |
| `docs/` | runbooks (`01`/`02`), arquitectura (`03`), validación (`04`) y `adr/` |
| `infra/`, `tasks/` | **no están en el repo**: se pegan desde `docs/02-produccion-aws.md` #3 y #4.1. Por eso el `Taskfile.yml` base también se copia desde la Parte 0 de esa guía y no declara `includes:` |

`scripts/` mezcla tres cosas; cada archivo tiene un consumidor concreto:

| Archivo | Lo usa |
|---|---|
| `prepare_data.py` | `task data:split` |
| `mlflow_reconcile.py` | el servicio `mlflow-init` de `docker-compose.yml` |
| `aws-suffix.sh`, `ensure-s3-bucket.sh` | `task setup` |
| `metadata.sh` | `task train` (tags de trazabilidad del run) |
| `extract_infra_from_docs.py` | `task infra:validate-docs` (`02-produccion-aws.md` #4.1.3) y el job de CI que valida el HCL de la guía (#6.3) |
| `prod.env`, `ensure-env.sh` (**por crear**) | Retirados para reiniciar producción; plantillas en `01-local.md` §3.5. El flujo local no los requiere. |

El árbol detallado y el flujo del pipeline: `README.md`, secciones "Mapa de la
arquitectura" y "Flujo del pipeline". Los diagramas visuales: `docs/03-arquitectura.md`.
