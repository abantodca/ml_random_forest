# Guía local — Docker Compose y Taskfile incremental

Esta guía parte del código de aplicación del repositorio y construye el Taskfile **aquí**, sin
abrir la guía de producción. Los servicios corren en tu máquina: Postgres, MLflow, API, UI y trainer.
**El almacenamiento de artefactos sigue usando S3 real** según [ADR-003](adr/ADR-003-s3-real-sin-localstack.md):
este recorrido requiere cuenta AWS y conexión a Internet; no es un entorno offline.
No crea Terraform, ECS, Batch ni CI/CD.

El código de automatización se entrega en los bloques siguientes. Al editar esta guía no se
materializan Taskfiles ni scripts nuevos: tú los creas al seguir cada paso. Los archivos Docker
que ya existen se conservan; se incluye su código como referencia para reconstruirlos.

## Capítulo 1 · Recorrido y resultado

1. Prepara las herramientas, las credenciales sandbox y el Excel (Capítulo 3).
2. Conserva o crea los archivos Docker (#4.3–#4.5).
3. Crea el lanzador mínimo y agrega tareas por etapas (#4.6.1).
4. Crea los helpers antes del primer build (#4.6.3).
5. Ejecuta setup, build, split, EDA y smoke verificado (#4.9).
6. Ejecuta los checks y consulta el estado (#4.10). Luego continúa en producción (#4.13).

Todos los comandos se ejecutan desde la **raíz del repositorio**, en Linux o WSL Ubuntu.
Los bloques YAML/Python son contenido de archivos, no comandos para pegar en la terminal.
Los bloques Bash marcados EJECUTAR sí van en la terminal. Instalar herramientas y copiar el
Excel son prerrequisitos; a partir del Taskfile, las operaciones del proyecto se ejecutan con `task`.

## Capítulo 2 · Qué demuestra el entorno local

El modelo predice `KG/JR_H` por variedad con XGBoost y LightGBM. `task local:smoke` ejecuta ambos
backends con un identificador nuevo y verifica sus runs, artefactos y una predicción finita.
Los reportes quedan en `reports/` y en MLflow. El smoke **no registra ni promueve modelos**;
la UI puede abrir correctamente y mostrar que no hay modelo aprobado.

La API resuelve aliases aprobados (`champion`, o `production` durante migración), no el último run.
Un candidato requiere tuning no-smoke, `PRODUCT_MODE=nowcasting` y gates verdes; se registra
`pending`. `REGISTRY_STAGE=Production` solicita promoción explícita y sigue sujeto a los gates.
No es necesario promover nada para completar esta guía.

El tuning combina TPE multivariado con `MedianPruner`. Solo permite podar después de
evaluar al menos dos folds internos y cuando quedan folds pendientes; un ensayo que ya
evaluó todos sus folds se conserva completo. Los períodos temporales pueden producir
menos folds de los solicitados, por lo que esta regla usa las particiones reales.
El perfil smoke tiene cinco ensayos por fold externo y dos folds internos: verifica el
flujo, pero no ejercita la poda ni demuestra una mejora de precisión. La poda se cubre
con las pruebas de `tests/test_tuning_contract.py`, incluidas en `task check`.
Los cambios de tuning solo afectan a nuevos entrenamientos; los modelos registrados
conservan sus predicciones y métricas hasta entrenar y aprobar una nueva versión.

Los nuevos fits de LGB/XGB reservan el último año del train para elegir las iteraciones,
ajustan el preprocesador y el cap del target solo con el subtrain, y después reajustan
el pipeline con todo el train permitido y el número de árboles seleccionado, sin escalarlo.
Esto se aplica tanto a la evaluación externa como al ensemble final. Los wrappers antiguos
se conservan para cargar modelos existentes; `EARLY_STOPPING_REFIT_FULL` controla únicamente
su ruta legacy, no el nuevo fit de `TemporalTrainingPipeline`.

El inner temporal evalúa años completos y entrena con años anteriores. Si no hay dos
años, usa particiones por fechas como fallback descriptivo, reservando al menos el
50 % de fechas para el primer train (`TEMPORAL_CV_MIN_TRAIN_FRACTION=0.5`). Un
outer sin evaluación anual o con algún test de menos de 30 filas no acredita promoción. El perfil `dev` usa 30 ensayos
finales, con 10 de arranque por defecto (`OPTUNA_STARTUP_TRIALS`); smoke conserva 5/3.
TPE usa grupos para las ramas condicionales y una coordenada de ancho normalizada; los
parámetros guardados del modelo siguen usando `num_leaves`/`max_leaves` convencionales.
El warm-start convierte los parámetros históricos a esa coordenada y aplica los límites
reales del train final, incluidas las ramas de preprocesamiento.

Cada run guarda `tuning/outer-1.json`, los demás folds y `tuning/final.json`: estados,
parámetros, tiempos, scores e información de early stopping. El presupuesto cuenta intentos;
los JSON distinguen COMPLETE, PRUNED y FAIL. La reanudación secuencial deriva el RNG de la
semilla y del número de ensayo para continuar la secuencia sin repetir el arranque; una
búsqueda distribuida no garantiza el mismo orden de observación del historial.
Estos cambios de protocolo requieren un entrenamiento nuevo para comparar calidad y no
convierten el smoke en evidencia suficiente para promover un modelo.

La operación confirmada usa campañas cerradas y reentrenamiento anual: el historial
queda congelado hasta el siguiente entrenamiento. No se incorporan etiquetas de la
campaña abierta a los lags de fit ni al backtest. Cada fila de los nuevos fits usa
`ClosedYearLagTransformer` con etiquetas de años estrictamente anteriores; si no
hay historia, conserva los valores de ausencia. Los períodos del splitter y del reporte se identifican
como años calendario; no se infieren límites agronómicos de campaña.

Los nuevos modelos guardan las predicciones sobre las features exactas de su fit,
identificadas por contenido e índice de fila. `predict_training` las usa exclusivamente
para métricas históricas y gap; cada miembro del ensemble distingue sus filas vistas de
las no vistas. Copias, reordenamientos que conservan los índices y serialización mantienen
esa evaluación. `predict` y los artefactos anteriores conservan su comportamiento. Este
MAE sigue siendo de entrenamiento, no OOF. Las métricas históricas nuevas no son
intercambiables con las anteriores que reconstruían lags desde el historial. El Excel
usa la misma evaluación histórica y recarga categorías raw sin reagruparlas antes
del preprocesador, para conservar la identidad de las filas y la coherencia de métricas.

`dev`, `prod` y `prod_xl` reevalúan los dos mejores candidatos completos con el ensemble
dentro del inner CV (`ENSEMBLE_RERANK_TOP_K=2`). El outer-test nunca elige entre candidatos.
La misma selección se aplica a la ronda final, también al reanudar. Los resultados,
fallos y tiempos quedan en `tuning/outer-N-selection.json` y `tuning/final-selection.json`.
Esto añade fits; `ENSEMBLE_RERANK_TOP_K=1` conserva la selección individual. Smoke usa un
candidato, y las pruebas ejecutan la ruta de dos candidatos con ambos backends reales.

`diagnostics/groups_oof.json` registra MAE, RMSE, sesgo y soporte por año/fundo/formato en
KG/JR_H. Marca grupos con menos de 30 filas y cambios de signo del sesgo con soporte
suficiente. Es diagnóstico descriptivo, no una prueba de significancia ni una calibración
aprendida del test. Cada fit también registra duración y proximidad al límite de árboles;
el techo de 1.200 permanece igual y FUNDO×FORMATO sigue activo.

Los nuevos entrenamientos de XGBoost aplican por defecto un balance moderado por
FUNDO: multiplican los pesos existentes por `clip(sqrt(N / (G * n_fundo)), 0.5, 2)`
y normalizan a media uno. Las frecuencias se calculan solo con el train de cada
fold, también en el subtrain de early stopping; LightGBM conserva sus pesos.
La política queda guardada en el pipeline. Los modelos ya registrados mantienen
sus predicciones. `use_sample_weights=False` sigue desactivando todos los pesos.
La receta se aplica a las variedades entrenadas con XGBoost; su mejora se ha
medido únicamente en POP y debe evaluarse por variedad antes de promover.
Véase [balance por fundo](balance-fundo-2026-09-07.md): mejoró global y LN en POP,
pero empeoró C6 y ligeramente el global de 2026. La adopción de esta receta no
elimina los gates de calidad ni equivale a promover modelos.

La misma receta de imagen se usa después en AWS. Solo promover el mismo digest garantiza el
mismo binario; dos builds separados no lo garantizan. Un smoke local no valida IAM, red o cuotas AWS.

### 2.A Baseline de calidad MLOps

`task check` ejecuta lint, tipos y la suite de contratos. `task local:smoke` verifica integración.
Ninguno reemplaza los gates estadísticos ni la prueba de serving de producción.
El SHA completo del dataset se calcula en `src/diagnostics/run_metadata.py`; el helper de la guía
inyecta además commit, estado del árbol Git e identidad del intento. Un árbol modificado puede
entrenar localmente, pero no sirve como evidencia de release promovible.

## Capítulo 3 · Prerrequisitos del host

### 3.1 Herramientas

Necesitas Git, Bash, Docker con BuildKit y el plugin Compose con `up --wait`, AWS CLI v2 y Task v3.
Reserva al menos los 8 GiB y 4 CPU configurados para el trainer, más capacidad para los servicios.
Los checks Python también corren en contenedores; no requieren activar `.venv` en tu máquina.

EJECUTAR para verificar instalaciones:

```bash
git --version
docker version
docker compose version
docker compose up --help
docker info
aws --version
task --version
```

Si falta Task en Linux/WSL, instálalo siguiendo su [instalación oficial](https://taskfile.dev/docs/installation).
No puedes usar `task` para instalar su propio ejecutable antes de tenerlo disponible.

### 3.2 Windows

Usa WSL Ubuntu con Docker Desktop integrado. Abre la terminal del repositorio dentro de WSL;
preferiblemente guarda el checkout en su filesystem Linux. Todos los pasos siguientes asumen
esa terminal. No ejecutes comandos de renormalización Git sobre cambios existentes para instalar el stack.

### 3.3 Credenciales sandbox

Usa un perfil de desarrollo con permiso para crear/configurar buckets sandbox y leer/escribir
sus objetos. No uses el bucket de producción para las pruebas locales.

EJECUTAR una vez para configurar SSO, si tu organización lo usa:

```bash
aws configure sso --profile ml-training-dev
aws sso login --profile ml-training-dev
export AWS_PROFILE=ml-training-dev
export AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity
```

Si usas un perfil existente, exporta su nombre en `AWS_PROFILE`. Compose monta `~/.aws:ro` y
los SDK usan ese perfil. Renueva la sesión SSO cuando expire. No copies credenciales en `.env`.
`task setup` persiste el nombre del perfil y la región elegidos para las terminales posteriores.

### 3.4 Dataset

Obtén el Excel histórico del responsable de datos y cópialo a
`data/BD_HISTORICO_ACUMULADO.xlsx`. No se incluye ni se descarga públicamente desde esta guía.
Debe contener las hojas y columnas que valida `scripts/prepare_data.py`, incluida la variedad POP
para el smoke. `task setup` falla antes de crear el bucket si falta el archivo.

### 3.5 Variables de sesión

Local usa `.env`, preparado por `task setup`. No necesitas `scripts/prod.env`, Terraform,
cuotas de EC2 ni el contexto productivo. Esos pasos pertenecen a la Parte 2 de producción.

## Capítulo 4 · Entorno local desde cero

### 4.1 Punto de partida

Conserva `src/`, `main.py`, `scripts/`, `api/`, `ui-react/`, `tests/`, los requirements y
`pyproject.toml` del checkout. Esta guía crea automatización alrededor de esa aplicación;
no reconstruye sus fuentes desde un directorio vacío.

### 4.2 Archivos y orden de pegado

| Archivo | Acción |
|---|---|
| `.dockerignore`, `Dockerfile`, `docker/` | Conservar si existen; referencias completas abajo |
| `docker-compose.yml` | Actualizar con #4.5.2 para perfil SSO, permisos y prefijo de experimento |
| `api/Dockerfile`, `ui-react/Dockerfile`, `ui-react/nginx/` | Conservar las recetas y configuración del checkout |
| `Taskfile.yml` | Crear base, luego agregar dentro de las claves indicadas |
| `scripts/local-setup.sh`, `scripts/verify_training_run.py` | Crear en #4.6.3 antes del build |
| Helpers `metadata.sh`, `aws-suffix.sh`, `ensure-s3-bucket.sh` | Revisar o actualizar con #4.6.3 |
| `tasks/local.yml` | Opcional; solo para probar entrada S3 antes de AWS |
| `.env.example` | Conservar; `task setup` crea/actualiza `.env` |

No pegues dos claves `tasks:`, `vars:` o `env:`. Una etapa marcada AGREGAR se pega **una sola vez**;
repetir sus comandos operativos no significa volver a pegar las definiciones.
Si un archivo ya contiene cambios propios, integra la sección indicada en vez de sobrescribirlo.

### 4.3 `.dockerignore`

CONSERVAR si existe; para reconstruir, CREAR `.dockerignore` con este contenido:

```gitignore
# =============================================================================
# .dockerignore — qué NO entra al build context que se envia al daemon
# =============================================================================
# Filosofia: el Dockerfile usa COPY selectivo (solo src/, scripts/, main.py,
# requirements.txt). Este archivo acelera el envio al daemon ignorando todo
# lo que no se va a usar nunca durante el build.

# ── Git ──────────────────────────────────────────────────────────────────
.git/
.gitignore
.gitattributes

# ── Datos locales (se montan como volumen en runtime, no van en la imagen)
data/

# ── Salidas (se generan en runtime, montadas como volumen) ───────────────
artifacts/
logs/
reports/

# ── Legacy del modo file:// (ADR-001) ────────────────────────────────────
mlruns/

# ── Notebooks y experimentacion ──────────────────────────────────────────
notebooks/

# ── Subproyectos que NO entran al contexto raiz (trainer/api) ─────────────
# La UI buildea con su propio contexto (ui-react/). La API SI necesita api/ +
# src/ (no excluir), pero no ui-react/. Excluirla importa: node_modules/ + dist/
# son ~190 MB que se enviarian al daemon en cada build de trainer/api.
ui-react/

# ── Cache Python ─────────────────────────────────────────────────────────
__pycache__/
**/__pycache__/
*.py[cod]
*.pyo

# ── Tests y caches de tooling (no van a la imagen de runtime) ────────────
tests/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/

# ── Entornos virtuales ───────────────────────────────────────────────────
.venv/
venv/
env/

# ── IDE ──────────────────────────────────────────────────────────────────
.vscode/
.idea/

# ── Documentacion (no necesaria en runtime; el build context vuela menos) ─
docs/
*.md
LICENSE

# ── Meta de build / orquestacion del HOST (el container no las necesita) ──
Taskfile.yml
Taskfile.*.yml
docker-compose.yml
docker-compose.*.yml
# Excluye el contenido de docker/ (mlflow/, postgres/: solo host/compose; sus
# Dockerfiles se construyen con el contexto del repo pero no los necesita la
# imagen del trainer/api).
docker/*
Dockerfile
.dockerignore

# ── Dev-only deps (la imagen runtime usa solo requirements.txt) ──────────
requirements-dev.txt

# ── Variables de entorno locales (NUNCA en la imagen) ────────────────────
.env
.env.*
!.env.example

# ── Claude Code / agentes ────────────────────────────────────────────────
.claude/

# ── Sistema operativo ────────────────────────────────────────────────────
.DS_Store
Thumbs.db

# ── Archivos temporales ──────────────────────────────────────────────────
*.log
*.tmp
*.bak

# IaC, saved plans and release artifacts never belong in image contexts.
infra/
release/
tasks/
.github/
.codex/
.agents/
```

### 4.4 `Dockerfile`

CONSERVAR si existe; para reconstruir, CREAR `Dockerfile` con este contenido:

```dockerfile
ARG PYTHON_VERSION=3.13.1-slim-bookworm

FROM python:${PYTHON_VERSION} AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt ./

RUN --mount=type=cache,target=/root/.cache/pip \
    pip wheel --wheel-dir /wheels -r requirements.txt


FROM python:${PYTHON_VERSION} AS runtime

ARG GIT_SHA=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="ml-training" \
      org.opencontainers.image.description="Random Forest training pipeline" \
      org.opencontainers.image.source="https://github.com/abantodca/ml_training" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.version="${VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_HOME=/app

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates tini git \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 1001 mluser \
    && useradd  --system --uid 1001 --gid mluser --home ${APP_HOME} mluser

WORKDIR ${APP_HOME}

COPY --from=builder /wheels /wheels
COPY requirements.txt ./
RUN pip install --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels

COPY --chown=mluser:mluser src/    ./src/
COPY --chown=mluser:mluser scripts/ ./scripts/
COPY --chown=mluser:mluser main.py  ./

RUN mkdir -p data/training logs artifacts reports \
    && chown -R mluser:mluser ${APP_HOME}

ENV USER=mluser
USER mluser
STOPSIGNAL SIGTERM

ENTRYPOINT ["/usr/bin/tini", "--", "python", "main.py"]
CMD ["--varieties", "POP", "--tuning", "smoke"]
```

### 4.5 Servicios Docker

#### 4.5.1 `docker/mlflow/Dockerfile`

CONSERVAR si existe; para reconstruir, CREAR `docker/mlflow/Dockerfile` con este contenido:

```dockerfile
FROM ghcr.io/mlflow/mlflow:v3.12.0

RUN pip install --no-cache-dir \
        psycopg2-binary==2.9.9 \
        boto3==1.38.0

LABEL org.opencontainers.image.title="mlflow-with-pg-s3" \
      org.opencontainers.image.description="MLflow 3.12.0 + psycopg2-binary + boto3" \
      org.opencontainers.image.source="https://github.com/abantodca/ml_training" \
      org.opencontainers.image.base.name="ghcr.io/mlflow/mlflow:v3.12.0"
```

#### 4.5.2 `docker-compose.yml`

ACTUALIZAR el Compose existente o CREAR `docker-compose.yml` con este contenido:

```yaml
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"

services:
  postgres:
    image: postgres:15-alpine
    restart: unless-stopped
    environment:
      POSTGRES_DB: mlflow
      POSTGRES_USER: mlflow
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-mlflow}
    volumes:
      - pg-data:/var/lib/postgresql/data
      - ./docker/postgres/initdb:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U mlflow -d mlflow"]
      interval: 5s
      retries: 10
    logging: *default-logging

  mlflow:
    build:
      context: .
      dockerfile: docker/mlflow/Dockerfile
    restart: unless-stopped
    depends_on:
      postgres: { condition: service_healthy }
    environment:
      HOME: /tmp/aws-home
      AWS_SHARED_CREDENTIALS_FILE: /aws/credentials
      AWS_CONFIG_FILE: /aws/config
      AWS_PROFILE: ${AWS_PROFILE:-default}
      AWS_DEFAULT_REGION: ${AWS_DEFAULT_REGION:-us-east-1}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-mlflow}
      S3_MLFLOW_BUCKET: ${S3_MLFLOW_BUCKET:-}
    volumes:
      - ~/.aws:/aws:ro
      - ~/.aws:/tmp/aws-home/.aws:ro
    command: >
      sh -c "test -n \"$${S3_MLFLOW_BUCKET}\" ||
      { echo 'ERROR: falta S3_MLFLOW_BUCKET en .env. Corre: task setup' >&2; exit 1; };
      mlflow server
      --host 0.0.0.0 --port 5000
      --allowed-hosts mlflow,mlflow:*,localhost,localhost:*,127.0.0.1,127.0.0.1:*
      --backend-store-uri postgresql://mlflow:$${POSTGRES_PASSWORD}@postgres:5432/mlflow
      --artifacts-destination s3://$${S3_MLFLOW_BUCKET}/artifacts
      --serve-artifacts"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:5000/health',timeout=3).status==200 else 1)"]
      interval: 10s
      timeout: 5s
      retries: 12
      start_period: 30s
    ports:
      - "127.0.0.1:5000:5000"
    logging: *default-logging

  mlflow-init:
    build:
      context: .
      dockerfile: docker/mlflow/Dockerfile
    restart: "no"
    depends_on:
      mlflow: { condition: service_healthy }
    environment:
      MLFLOW_TRACKING_URI: http://mlflow:5000
      S3_MLFLOW_BUCKET: ${S3_MLFLOW_BUCKET:-}
      MODEL_REGISTRY_PREFIX: ${MODEL_REGISTRY_PREFIX:-rnd-forest-}
      MLFLOW_EXPERIMENT_PREFIX: ${MLFLOW_EXPERIMENT_PREFIX:-}
      HOME: /tmp/aws-home
      AWS_SHARED_CREDENTIALS_FILE: /aws/credentials
      AWS_CONFIG_FILE: /aws/config
      AWS_PROFILE: ${AWS_PROFILE:-default}
      AWS_DEFAULT_REGION: ${AWS_DEFAULT_REGION:-us-east-1}
    volumes:
      - ~/.aws:/aws:ro
      - ~/.aws:/tmp/aws-home/.aws:ro
      - ./scripts:/scripts:ro
    entrypoint: ["python", "/scripts/mlflow_reconcile.py"]
    logging: *default-logging

  api:
    user: "${HOST_UID:-1001}:${HOST_GID:-1001}"
    build:
      context: .
      dockerfile: api/Dockerfile
    image: ml-training-api:local
    restart: unless-stopped
    depends_on:
      postgres: { condition: service_healthy }
      mlflow:   { condition: service_healthy }
      mlflow-init: { condition: service_completed_successfully }
    environment:
      DATABASE_URL: postgresql://mlflow:${POSTGRES_PASSWORD:-mlflow}@postgres:5432/forecasts
      MLFLOW_TRACKING_URI: http://mlflow:5000
      MLFLOW_PRELOAD_MODELS: ${MLFLOW_PRELOAD_MODELS:-false}
      MLFLOW_HTTP_REQUEST_TIMEOUT: ${MLFLOW_HTTP_REQUEST_TIMEOUT:-900}
      EXPERIMENT_PREFIX: ${MODEL_REGISTRY_PREFIX:-rnd-forest-}
      CORS_ORIGINS: ${CORS_ORIGINS:-http://localhost:3000}
      LOG_LEVEL: ${LOG_LEVEL:-info}
      HOME: /tmp/aws-home
      AWS_SHARED_CREDENTIALS_FILE: /aws/credentials
      AWS_CONFIG_FILE: /aws/config
      AWS_PROFILE: ${AWS_PROFILE:-default}
      AWS_DEFAULT_REGION: ${AWS_DEFAULT_REGION:-us-east-1}
    volumes:
      - ~/.aws:/aws:ro
      - ~/.aws:/tmp/aws-home/.aws:ro
    ports:
      - "127.0.0.1:8000:8000"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost:8000/api/health"]
      interval: 10s
      timeout: 5s
      retries: 6
      start_period: 40s
    logging: *default-logging

  # nginx sirve el bundle y proxya /api/* al FastAPI. Unica UI desde 2026-08-07.
  ui-react:
    build:
      context: ui-react
      dockerfile: Dockerfile
    image: ml-training-ui-react:local
    restart: unless-stopped
    depends_on:
      api: { condition: service_healthy }
    environment:
      API_URL: ${UI_API_URL:-http://api:8000}
    ports:
      # En WSL2 con networkingMode=mirrored Windows no alcanza el loopback de WSL:
      # para abrirlo desde el navegador de Windows, UI_REACT_BIND=0.0.0.0 en .env.
      - "${UI_REACT_BIND:-127.0.0.1}:3000:80"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost/healthz"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 10s
    logging: *default-logging

  trainer:
    build: .
    # Escribe en bind-mounts del host: el uid 1001 de la imagen falla si el host
    # usa otro (1000 en Linux/WSL). El Taskfile exporta HOST_UID/HOST_GID; el
    # default 1001 sirve a quien corra `docker compose` a pelo. No aplica en Batch.
    user: "${HOST_UID:-1001}:${HOST_GID:-1001}"
    depends_on:
      mlflow: { condition: service_healthy }
    environment:
      MLFLOW_TRACKING_URI: ${MLFLOW_TRACKING_URI:-http://mlflow:5000}
      MLFLOW_HTTP_REQUEST_TIMEOUT: ${MLFLOW_HTTP_REQUEST_TIMEOUT:-900}
      MLFLOW_HTTP_REQUEST_MAX_RETRIES: ${MLFLOW_HTTP_REQUEST_MAX_RETRIES:-2}
      HOME: /tmp/aws-home
      AWS_SHARED_CREDENTIALS_FILE: /aws/credentials
      AWS_CONFIG_FILE: /aws/config
      AWS_PROFILE: ${AWS_PROFILE:-default}
      AWS_DEFAULT_REGION: ${AWS_DEFAULT_REGION:-us-east-1}
      S3_ARTIFACTS_BUCKET: ${S3_ARTIFACTS_BUCKET:-}
      S3_DATA_BUCKET: ${S3_DATA_BUCKET:-}
      S3_DATA_KEY: ${S3_DATA_KEY:-BD_HISTORICO_ACUMULADO.xlsx}
      S3_DATA_VERSION_ID: ${S3_DATA_VERSION_ID:-}
      MLFLOW_EXPERIMENT_PREFIX: ${MLFLOW_EXPERIMENT_PREFIX:-}
    volumes:
      - ~/.aws:/aws:ro
      - ~/.aws:/tmp/aws-home/.aws:ro
      - ./data:/app/data
      - ./logs:/app/logs
      - ./artifacts:/app/artifacts
      - ./reports:/app/reports
    mem_limit: ${TRAINER_MEM:-8g}
    cpus: ${TRAINER_CPUS:-4}
    command: ["--varieties", "${VARIETIES:-POP}", "--tuning", "${TUNING:-smoke}"]
    logging: *default-logging

volumes:
  pg-data:
```

#### 4.5.3 `docker/postgres/initdb/01-create-forecasts.sql`

CONSERVAR si existe; para reconstruir, CREAR `docker/postgres/initdb/01-create-forecasts.sql` con este contenido:

```sql
-- Crea la base `forecasts` (de la API) junto a la base `mlflow` en el MISMO
-- Postgres local. Idempotente: solo crea si no existe. El entrypoint de la
-- imagen postgres ejecuta este script una vez, al inicializar el volumen.
--
-- En producción NO se usa este script: la API auto-crea la base `forecasts`
-- en el RDS de MLflow en su primer arranque (app/models/database.ensure_database).
SELECT 'CREATE DATABASE forecasts'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'forecasts')\gexec
```

El montaje adicional bajo `$HOME/.aws` permite al SDK encontrar la caché SSO, que no se
resuelve únicamente con `AWS_CONFIG_FILE`. El UID/GID del host permite a API y trainer leer
los perfiles sin abrir sus permisos. Como el montaje es de solo lectura, renueva SSO desde el host.

El SQL de inicialización solo corre al crear el volumen Postgres por primera vez. Un volumen
previo no se reinicializa al reconstruir la imagen. El servicio `mlflow-init` ejecuta reconciliación
antes de arrancar la API; su salida debe ser exitosa. Consulta sus logs si el arranque se bloquea.

### 4.6 Taskfile incremental

#### 4.6.1 Base y ampliaciones locales

Crea primero la base y valida `task --list` después de cada etapa. No necesitas ningún include
para el recorrido obligatorio. Las reglas de variables e includes siguen la
[guía de Task](https://taskfile.dev/docs/guide). El arranque espera los healthchecks definidos en
Compose; ver [orden de inicio de Docker](https://docs.docker.com/compose/how-tos/startup-order/).

| Etapa | Agrega | Ejecutar después de crear helpers en #4.6.3 |
|---|---|---|
| 4.6.1.1 | `default` | `task --list` |
| 4.6.1.2 | `setup` y variables de proyecto | `task setup` |
| 4.6.1.3 | Docker, estado, URLs y logs | `task config`, `task build` |
| 4.6.1.4 | Split y EDA | `task data:split`, `task eda` |
| 4.6.1.5 | Entrenamiento y verificación | `task local:smoke` |
| 4.6.1.6 | Entorno y checks | `task dev:setup`, `task check` |
| 4.6.1.7 | Reconciliación manual opcional | `task mlflow:reconcile DRY=1` |

##### 4.6.1.1 Lanzador mínimo

Antes de usar cualquier comando `task`, crea únicamente el lanzador. Si el archivo ya existe por haber seguido esta guía, continúa desde tu último paso; no lo sobrescribas.

📝 **CREAR/COPIAR `Taskfile.yml` — raíz del proyecto cuando implementes la guía:**

```yaml
version: "3"
dotenv: [".env"]

tasks:
  default:
    desc: "Listar las tareas incorporadas hasta este paso"
    cmds:
      - task --list
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Debe aparecer `default`. Todavía no hay tareas Docker ni AWS. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.2 Preparación del entorno local

Cuando llegues al setup local, incorpora la configuración que consume `setup`. Esta tarea prepara `.env` y el bucket S3 de artefactos; ejecútala solo en el paso de preparación de la guía local.

➕ **AGREGAR `vars:` al nivel raíz de `Taskfile.yml`**, después de `dotenv:`. Esta es su primera aparición:

```yaml
vars:
  PROJECT: '{{.PROJECT | default "ml-training"}}'
  REGION: '{{.AWS_DEFAULT_REGION | default "us-east-1"}}'
```

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  setup:
    desc: "Preparar .env, directorios y bucket sandbox de artefactos"
    vars:
      PROFILE: '{{.AWS_PROFILE | default "default"}}'
    cmds:
      - bash scripts/local-setup.sh '{{.PROJECT}}' '{{.REGION}}' '{{.PROFILE}}'
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Debe aparecer `setup`. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.3 Construcción y operación del stack local

Con Docker y los archivos Compose del proyecto preparados, incorpora las tareas que crean directorios y levantan el stack. Los helpers se agregan junto con sus consumidores.

➕ **AGREGAR dentro del `vars:` existente**, sin repetir esa clave:

```yaml
  HOST_UID: { sh: id -u }
  HOST_GID: { sh: id -g }
```

➕ **AGREGAR `env:` al nivel raíz**; es su primera aparición:

```yaml
env:
  HOST_UID: '{{.HOST_UID}}'
  HOST_GID: '{{.HOST_GID}}'
```

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  _ensure_dirs:
    internal: true
    silent: true
    cmds:
      - mkdir -p artifacts reports logs data/training
  _print_urls:
    internal: true
    silent: true
    cmds:
      - |
        echo 'UI: http://localhost:3000'
        echo 'API: http://localhost:8000/docs'
        echo 'MLflow: http://localhost:5000'
        echo 'Smoke genera runs y reportes; no crea un modelo aprobado para la UI.'
  config:
    desc: "Validar Compose sin arrancar servicios"
    cmds:
      - docker compose config --quiet
  logs:
    desc: "Logs del stack; Ctrl+C termina el seguimiento"
    cmds:
      - docker compose logs --follow --tail=100
  build:
    preconditions:
      - sh: |
          test -f .env || exit 1
          case '{{.S3_MLFLOW_BUCKET | default ""}}' in
            ''|*XXXXXX*) exit 1 ;;
          esac
        msg: "Ejecuta task setup antes de construir el stack"
    desc: "Paso 2 (y tras cambiar codigo/Dockerfile): rebuild de todas las imágenes locales + levanta TODO el stack"
    cmds:
      - task: _ensure_dirs
      - docker compose build trainer mlflow mlflow-init api ui-react
      - docker compose up -d --wait --wait-timeout 180 postgres mlflow api ui-react
      - task: _print_urls
  up:
    desc: "Levanta el stack local completo (db + mlflow + api + ui-react) sin rebuild"
    cmds:
      - task: _ensure_dirs
      - docker compose up -d --wait --wait-timeout 180 postgres mlflow api ui-react
      - task: _print_urls
  down:
    desc: "LOCAL: detiene el stack docker-compose (preserva volumen Postgres)"
    cmds:
      - docker compose down
  status:
    desc: "Estado del stack local: que servicio corre, URLs y como leer los logs"
    silent: true
    cmds:
      - |
        echo ""
        docker compose ps
        # `ps -q` vacio = ningun contenedor del proyecto arriba: sin esto el
        # listado sale como una tabla de headers sola y no se entiende.
        if [ -z "$(docker compose ps -q)" ]; then
          echo ""
          echo "  Ningun servicio corriendo. Levanta el stack con:  task up"
        fi
      - task: _print_urls
      - |
        cat <<'EOF'
         Si un servicio no dice "running" o "healthy":
           task logs                           el error concreto
           docs/01-local.md #4.12               fallos comunes con su fix

        EOF
  urls:
    desc: "Imprime las URLs locales (UI, API, MLflow)"
    silent: true
    cmds:
      - task: _print_urls
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Deben aparecer `config`, `build`, `up`, `down`, `status`, `urls` y `logs`. Los helpers internos no se listan. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.4 Preparación de los datos y EDA

Antes de preparar el Excel de entrenamiento y revisar sus datos, agrega el comando Python del contenedor y las dos tareas consumidoras.

➕ **AGREGAR dentro del `vars:` existente:**

```yaml
  VARIETIES: '{{.VARIETIES | default "POP"}}'
  DC_PY: docker compose run --rm --no-deps --user "{{.HOST_UID}}:{{.HOST_GID}}" -e MPLCONFIGDIR=/tmp --entrypoint python trainer
```

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  reports:index:
    desc: "Regenerar el índice de reportes locales"
    cmds:
      - '{{.DC_PY}} -m src.diagnostics.dashboard_index'
  data:split:
    preconditions:
      - sh: test -f data/BD_HISTORICO_ACUMULADO.xlsx
        msg: "Falta data/BD_HISTORICO_ACUMULADO.xlsx"
    desc: "Paso 3: genera data/training/DB-HISTORICA.xlsx desde el Excel historico"
    cmds:
      - >-
        {{.DC_PY}} -m scripts.prepare_data
        --input  data/BD_HISTORICO_ACUMULADO.xlsx
        --output data/training/DB-HISTORICA.xlsx
        --min-rows 100
  eda:
    desc: "Opcional (antes del paso 4): EDA estadistico standalone, no entrena. Args: VARIETIES=POP"
    cmds:
      - "{{.DC_PY}} -m src.diagnostics.eda --variety {{.VARIETIES}}"
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Deben aparecer `data:split` y `eda`. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.5 Entrenamiento y smoke local

Con el dataset preparado, incorpora el entrenamiento. Su helper `_up` se define en este mismo paso. El smoke local es el prerrequisito para pasar al despliegue MLOps.

➕ **AGREGAR dentro del `vars:` existente:**

```yaml
  PARALLEL: '{{.PARALLEL | default "1"}}'
```

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  _up:
    internal: true
    cmds:
      - task: _ensure_dirs
      - docker compose up -d --wait --wait-timeout 180 postgres mlflow
      - task: _print_urls
  train:
    desc: "Paso 4: entrena + genera HTML estatico en reports/. La 1a vez: TUNING=smoke. Vars: VARIETIES TUNING (default dev) PARALLEL SEED"
    preconditions:
      - sh: test -f data/training/DB-HISTORICA.xlsx
        msg: "Ejecuta task data:split antes de entrenar"
    vars:
      # dev es el perfil de trabajo en local (~30 min): el default tiene que ser
      # algo que puedas correr y esperar.
      TUNING: '{{.TUNING | default "dev"}}'
      GIT_SHA:   { sh: bash scripts/metadata.sh git-sha }
      GIT_DIRTY: { sh: bash scripts/metadata.sh git-dirty }
      DATA_SHA:  { sh: bash scripts/metadata.sh data-sha }
      SEED: '{{.SEED | default "42"}}'
      INVOCATION_ID: '{{.INVOCATION_ID | default ""}}'
      PRODUCT_MODE: '{{.PRODUCT_MODE | default ""}}'
      REGISTRY_STAGE: '{{.REGISTRY_STAGE | default "None"}}'
    cmds:
      - 'echo ">> train: VARIETIES={{.VARIETIES}} TUNING={{.TUNING}} (default dev) SEED={{.SEED}} · backends LGB+XGB"'
      # src/config.py define dos perfiles mas largos que dev; prod_xl dura ~4-6 h
      # en una laptop, asi que se confirma. Solo con TTY, para no bloquear CI.
      - |
        if [ "{{.TUNING}}" = "prod_xl" ] && [ -t 0 ]; then
          printf ">> TUNING=prod_xl lanza un entrenamiento de ~4-6 h. Continuar? [y/N] "
          read ans
          case "$ans" in [yY]*) ;; *) echo "Abortado (usa TUNING=smoke|dev para correr mas corto)."; exit 1 ;; esac
        fi
      - |
        if [ "{{.DATA_SHA}}" = "missing" ]; then
          echo "ERROR: data/training/DB-HISTORICA.xlsx no existe. Correr 'task data:split' primero."
          exit 1
        fi
      - task: _up
      # --user/MPLCONFIGDIR: misma razon que DC_PY (ver vars).
      - >-
        docker compose run --rm
        --user "{{.HOST_UID}}:{{.HOST_GID}}"
        -e MPLCONFIGDIR=/tmp
        -e GIT_SHA={{.GIT_SHA}}
        -e GIT_DIRTY={{.GIT_DIRTY}}
        -e DATA_SHA={{.DATA_SHA}}
        -e SEED={{.SEED}}
        -e TRAINING_INVOCATION_ID='{{.INVOCATION_ID}}'
        -e PRODUCT_MODE='{{.PRODUCT_MODE}}'
        -e DATASET_S3_VERSION_ID=local
        trainer
        --varieties {{.VARIETIES}}
        --tuning {{.TUNING}}
        --parallel-varieties {{.PARALLEL}}
        --registry-stage {{.REGISTRY_STAGE}}
      - task: _print_urls
  train:verify:
    desc: "Verificar los dos backends del INVOCATION_ID indicado (una variedad)"
    requires:
      vars: [INVOCATION_ID]
    cmds:
      - >-
        {{.DC_PY}}
        -m scripts.verify_training_run
        --invocation-id '{{.INVOCATION_ID}}' --variety '{{.VARIETIES}}'
  local:smoke:
    desc: "Entrenar POP smoke y verificar exclusivamente ese intento"
    preconditions:
      - sh: test -z '{{.S3_DATA_BUCKET | default ""}}'
        msg: "El smoke de disco requiere S3_DATA_BUCKET vacío; prueba hydrate por separado"
    vars:
      INVOCATION_ID:
        sh: cat /proc/sys/kernel/random/uuid
    cmds:
      - task: train
        vars: {VARIETIES: POP, TUNING: smoke, INVOCATION_ID: '{{.INVOCATION_ID}}'}
      - task: train:verify
        vars: {VARIETIES: POP, INVOCATION_ID: '{{.INVOCATION_ID}}'}

```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Deben aparecer `train`, `train:verify` y `local:smoke`. Ejecuta el smoke según la guía local; listar la tarea no acredita un entrenamiento correcto. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.6 Comprobaciones de código

Antes de revisar un release, incorpora los controles locales. Las pruebas existentes del proyecto siguen siendo parte de la validación.

➕ **AGREGAR dentro de `vars:`**:

```yaml
  DC_CHECK: >-
    docker compose run --rm --no-deps --user "{{.HOST_UID}}:{{.HOST_GID}}"
    -e MPLCONFIGDIR=/tmp -e PYTHONDONTWRITEBYTECODE=1
    -v ml-training-checks:/opt/checks -v '{{.ROOT_DIR}}:/workspace:ro'
    -w /workspace --entrypoint /usr/bin/env trainer
```

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  dev:setup:
    desc: "Crear entorno de checks Python 3.13 en un volumen Docker"
    cmds:
      - docker compose build trainer
      - >-
        docker compose run --rm --no-deps --user 0:0
        -v ml-training-checks:/opt/checks -v '{{.ROOT_DIR}}:/workspace:ro'
        --entrypoint sh trainer -ec
        'python -m venv /opt/checks;
        /opt/checks/bin/pip install -r /workspace/requirements-dev.txt -r /workspace/api/requirements.txt'
  lint:
    desc: "Ruff sobre trainer, scripts, API y tests"
    cmds:
      - '{{.DC_CHECK}} /opt/checks/bin/ruff check src/ main.py scripts/ api/ tests/ --no-cache'
  test:
    desc: "Suite de contratos ML/MLOps"
    cmds:
      - '{{.DC_CHECK}} /opt/checks/bin/python -m pytest -q -p no:cacheprovider'
  typecheck:
    desc: "Tipos del trainer y la API"
    cmds:
      - '{{.DC_CHECK}} /opt/checks/bin/mypy --cache-dir=/tmp/mypy src api/app'
  check:
    desc: "Lint, tipos y tests; requiere task dev:setup"
    cmds:
      - task: lint
      - task: typecheck
      - task: test
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Deben aparecer `lint`, `test`, `typecheck` y `check`. Ejecuta `task dev:setup`, luego `task check` (no arranca MLflow ni requiere AWS). Repite `dev:setup` si cambian los requirements. No necesitas Python en el host. La lista debe conservar todas las tareas de los pasos anteriores.

##### 4.6.1.7 Reconciliación local de MLflow cuando haga falta

Solo si necesitas reconstruir referencias del backend local a partir de sus artefactos, incorpora esta tarea. No es un paso automático de entrenamiento ni de promoción.

➕ **AGREGAR al final de `tasks:` en `Taskfile.yml`**, con dos espacios antes del nombre de cada tarea. No copies otra clave `tasks:`.

```yaml
  mlflow:reconcile:
    desc: "Reconstruye en el backend MLflow los modelos huerfanos que solo viven en S3 (idempotente). Args: DRY=1 para solo reportar."
    vars:
      DRY: '{{.DRY | default "1"}}'
    cmds:
      - task: _up
      - docker compose run --rm --no-deps mlflow-init {{if eq .DRY "1"}}--dry-run{{end}}
```

✅ **VALIDAR — terminal local:**

```bash
task --list
```

Debe aparecer `mlflow:reconcile`. Usa primero `DRY=1` para revisar su diagnóstico. La lista debe conservar todas las tareas de los pasos anteriores.

#### 4.6.2 `tasks/local.yml` opcional

Omite esta etapa para el smoke con Excel en disco. Solo hace falta si quieres probar hydrate S3.
Crea el directorio `tasks/` en tu editor y después CREA `tasks/local.yml`:

```yaml
version: "3"

tasks:
  ensure-buckets:
    desc: "Crear buckets sandbox de data y artefactos; no carga datos"
    cmds:
      - |
        set -eu
        suffix=$(bash scripts/aws-suffix.sh)
        for kind in data artifacts; do
          bash scripts/ensure-s3-bucket.sh "{{.PROJECT}}-${kind}-${suffix}" '{{.REGION}}'
        done
  bucket-name:
    desc: "Mostrar nombre sandbox; KIND=data o artifacts"
    requires:
      vars: [KIND]
    cmds:
      - |
        set -eu
        case '{{.KIND}}' in data|artifacts) ;; *) exit 1 ;; esac
        suffix=$(bash scripts/aws-suffix.sh)
        echo "{{.PROJECT}}-{{.KIND}}-${suffix}"
  upload-data:
    desc: "Subir el acumulado al bucket sandbox para probar hydrate"
    cmds:
      - |
        set -eu
        suffix=$(bash scripts/aws-suffix.sh)
        aws s3 cp data/BD_HISTORICO_ACUMULADO.xlsx \
          "s3://{{.PROJECT}}-data-${suffix}/BD_HISTORICO_ACUMULADO.xlsx"
```

AGREGAR al nivel raíz de `Taskfile.yml`, una vez guardado el módulo:

```yaml
includes:
  local:
    taskfile: ./tasks/local.yml
    vars:
      PROJECT: '{{.PROJECT}}'
      REGION: '{{.REGION}}'
```

Si `includes:` ya existe, agrega únicamente `local:` dentro. Ejecuta `task --list`:
las tareas nuevas deben convivir con todas las anteriores, incluido `local:smoke`.
El módulo no crea buckets al listar tareas; los crea al ejecutar `local:ensure-buckets`.

#### 4.6.3 Helpers — crear antes de `task setup` y `task build`

Los scripts se invocan con `bash` o `python`; no necesitan `chmod +x`.

CREAR `scripts/local-setup.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
project="${1:?falta project}"
region="${2:?falta region}"
profile="${3:?falta profile}"
export AWS_PROFILE="$profile" AWS_DEFAULT_REGION="$region"
for tool in docker aws git; do
  command -v "$tool" >/dev/null || { echo "ERROR: falta $tool" >&2; exit 1; }
done
docker compose version >/dev/null
docker info >/dev/null
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}'
# Evita crear recursos antes de detectar que falta la entrada de entrenamiento.
test -f data/BD_HISTORICO_ACUMULADO.xlsx || {
  echo 'ERROR: copia el Excel en data/BD_HISTORICO_ACUMULADO.xlsx' >&2; exit 1;
}
test -f .env || (umask 077; cp .env.example .env)
suffix=$(bash scripts/aws-suffix.sh)
bucket="${project}-artifacts-${suffix}"
bash scripts/ensure-s3-bucket.sh "$bucket" "$region"
# Solo actualiza estas claves; conserva contraseñas y overrides existentes.
tmp=$(mktemp .env.local.XXXXXX)
trap 'rm -f "$tmp"' EXIT
cp .env "$tmp"
for entry in "AWS_PROFILE=$profile" "AWS_DEFAULT_REGION=$region" \
  "S3_MLFLOW_BUCKET=$bucket" "S3_ARTIFACTS_BUCKET=$bucket"; do
  key=${entry%%=*}
  awk -v key="$key" -v entry="$entry" '
    index($0, key "=") == 1 { next }
    { print }
    END { print entry }
  ' "$tmp" > "$tmp.next"
  mv "$tmp.next" "$tmp"
done
chmod 600 "$tmp"
mv "$tmp" .env
mkdir -p artifacts reports logs data/training
echo 'Setup OK. Siguiente: task build'
```

ACTUALIZAR `scripts/metadata.sh` (incluye archivos Git sin seguimiento y SHA completo):

```bash
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  git-sha) git rev-parse HEAD 2>/dev/null || echo unknown ;;
  git-dirty)
    if status=$(git status --porcelain --untracked-files=normal 2>/dev/null); then
      if [ -n "$status" ]; then echo true; else echo false; fi
    else
      echo unknown
    fi
    ;;
  data-sha)
    file=data/training/DB-HISTORICA.xlsx
    if [ -f "$file" ]; then sha256sum "$file" | cut -d' ' -f1; else echo missing; fi
    ;;
  *) echo 'Uso: metadata.sh {git-sha|git-dirty|data-sha}' >&2; exit 1 ;;
esac
```

CONSERVAR si existe; para reconstruir, CREAR `scripts/aws-suffix.sh` con este contenido:

```bash
#!/usr/bin/env bash
set -euo pipefail

acct=$(aws sts get-caller-identity --query Account --output text)
echo "${acct#?????}"
```

CONSERVAR si existe; para reconstruir, CREAR `scripts/ensure-s3-bucket.sh` con este contenido:

```bash
#!/usr/bin/env bash
set -euo pipefail

name="${1:?falta <name>}"
region="${2:?falta <region>}"

if aws s3api head-bucket --bucket "$name" >/dev/null 2>&1; then
  echo "  $name  EXISTE (reaplicando hardening)"
else
  echo "  $name  no existe -> creando..."
  if [ "$region" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$name" --region "$region"
  else
    aws s3api create-bucket --bucket "$name" --region "$region" \
      --create-bucket-configuration "LocationConstraint=$region"
  fi
fi

aws s3api put-bucket-versioning --bucket "$name" \
  --versioning-configuration Status=Enabled

aws s3api put-bucket-encryption --bucket "$name" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

aws s3api put-public-access-block --bucket "$name" \
  --public-access-block-configuration \
  'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'

echo "  $name  OK (versioning + AES256 + no public)"
```

CREAR `scripts/verify_training_run.py` (también se reutiliza en producción):

```python
"""Verify this invocation, never an artifact left by a previous training attempt."""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path


def validate_run_identity(run, invocation_id, variety):
    tags = run.data.tags
    if (
        run.info.status != "FINISHED"
        or tags.get("training_invocation_id") != invocation_id
        or tags.get("variety") != variety
    ):
        raise ValueError("Run fallido o de otro intento/variedad")
    for tag in ("git_commit", "dataset_sha256", "seed", "run_key", "model_uri", "pipeline_sha256"):
        if tags.get(tag, "") in {"", "unknown", "missing"}:
            raise ValueError(f"Tag obligatorio ausente: {tag}")


def main():
    import joblib
    import mlflow
    import numpy as np

    from src.step_01_load.data_loader import load_data

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--invocation-id", required=True)
    parser.add_argument("--variety", default="POP")
    parser.add_argument("--data", default="data/training/DB-HISTORICA.xlsx")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.invocation_id):
        parser.error("invocation-id inválido")
    client = mlflow.MlflowClient()
    from src.config import MLFLOW_EXPERIMENT_PREFIX

    experiment = client.get_experiment_by_name(MLFLOW_EXPERIMENT_PREFIX + args.variety)
    if experiment is None:
        raise ValueError("Experimento inexistente")
    runs = client.search_runs(
        [experiment.experiment_id],
        filter_string=f"tags.training_invocation_id = '{args.invocation_id}'",
    )
    if len(runs) != 2 or {r.data.tags.get("model_type") for r in runs} != {"xgb", "lgb"}:
        raise ValueError("Se requieren exactamente los dos backends del intento actual")
    X, _ = load_data(Path(args.data), args.variety, collapse_rare_categories=False)
    for run in runs:
        validate_run_identity(run, args.invocation_id, args.variety)
        info = mlflow.models.get_model_info(run.data.tags["model_uri"])
        if not info.signature or not info.saved_input_example_info:
            raise ValueError("Modelo sin signature/input example")
        files = [
            a.path
            for a in client.list_artifacts(run.info.run_id, "pipeline")
            if a.path.endswith(".joblib") and not a.is_dir
        ]
        if len(files) != 1:
            raise ValueError("Pipeline ausente o ambiguo en el run")
        artifact = Path(client.download_artifacts(run.info.run_id, files[0]))
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != run.data.tags["pipeline_sha256"]:
            raise ValueError("Hash de pipeline remoto no coincide")
        prediction = np.asarray(joblib.load(artifact).predict(X.head(1)))
        if prediction.shape != (1,) or not np.isfinite(prediction).all():
            raise ValueError("Predict remoto inválido")
        print("OK", run.info.run_id, run.data.tags["model_type"])
    print("Smoke verificado por intento; no implica registro ni serving aprobado")


if __name__ == "__main__":
    main()
```

El verificador descarga y carga los pipelines de tus propios runs sandbox. No lo apuntes a
artefactos de origen desconocido. Comprueba exactamente XGB y LGB del intento solicitado;
no usa «el último run» ni un archivo anterior en `artifacts/`.

### 4.7 `.env.example` y `.env`

La plantilla ya está en el checkout. `task setup` la copia solo si `.env` no existe y actualiza
perfil, región y ambos nombres S3. Conserva el resto de tus variables. No vuelvas a copiar la
plantilla encima de un `.env` configurado. No cambies el profile a producción para repetir el setup local.

Los parámetros del trainer se pasan a Task: `VARIETIES=POP`, `TUNING=smoke|dev|prod|prod_xl`,
`PARALLEL=1`, `SEED=42`, `PRODUCT_MODE=nowcasting` y `REGISTRY_STAGE=None|Staging|Production`.
El default de `train` es `dev`; `local:smoke` fija POP y smoke. Los perfiles largos pueden ejecutarse
localmente, pero requieren más tiempo y recursos. `prod_xl` pide confirmación si hay terminal interactiva.

### 4.8 S3 sandbox

`task setup` crea un bucket `ml-training-artifacts-<últimos-7-dígitos-cuenta>` y aplica versionado,
cifrado SSE-S3 y bloqueo público. Solo usa una cuenta de desarrollo; el naming histórico coincide
con producción si reutilizas proyecto y cuenta. Si compartes cuenta, ejecuta
`task setup PROJECT=ml-training-local` y utiliza ese mismo PROJECT en las tareas sandbox opcionales.
El setup no sube el Excel. MLflow almacena metadata en Postgres y artefactos en S3.
No se borra el bucket al ejecutar `task down`.

### 4.9 Primera ejecución — copiar en orden

Con todos los bloques anteriores guardados y el Excel disponible, EJECUTAR uno por uno.
Si uno falla, corrige antes de continuar:

```bash
task --list
task setup
task config
task build
task data:split
task eda VARIETIES=POP
task local:smoke
```

`build` construye trainer, MLflow, init, API y UI y espera servicios saludables. `data:split`
produce `data/training/DB-HISTORICA.xlsx`. EDA genera reportes para revisar antes de entrenar;
terminar el comando no significa aprobar automáticamente todos los diagnósticos estadísticos.
`local:smoke` termina con dos líneas `OK <run_id> <backend>` y la confirmación de verificación.
Guarda esa salida: es la evidencia del intento que acabas de ejecutar.

### 4.10 Verificación y cierre local

EJECUTAR después del smoke:

```bash
task dev:setup
task check
task status
task urls
```

Abre MLflow en `http://localhost:5000`, API Swagger en `http://localhost:8000/docs` y UI en
`http://localhost:3000`. Verifica los dos run IDs impresos, sus artifacts y los HTML de `reports/`.
La UI sin modelo aprobado es un resultado esperado después de smoke; no equivale a fallo de Docker.
Los checks usan las dependencias de trainer, desarrollo y API dentro de un volumen Docker.
La primera preparación construye el trainer y requiere descargas; no se ejecuta implícitamente en cada test.

Para verificar de nuevo un intento concreto, copia su UUID de la salida de Task:

```bash
task train:verify INVOCATION_ID=UUID_DEL_INTENTO VARIETIES=POP
```

Sustituye `UUID_DEL_INTENTO` por el valor real; este último bloque es una plantilla.
Para entrenar otra variedad con identidad propia, pasa `INVOCATION_ID` tanto a `train` como a
`train:verify`, usando un identificador nuevo por intento. Un ID reutilizado falla si encuentra más de dos runs.

### 4.11 Trabajo cotidiano

```bash
task up
task train VARIETIES=POP TUNING=dev
task logs
```

`task logs` sigue abierto hasta Ctrl+C. Después puedes ejecutar:

```bash
task build
task reports:index
task down
```

Reconstruye al cambiar código: el trainer ejecuta las fuentes de la imagen, no un montaje de `src/`.
`down` conserva el volumen Postgres, archivos locales y S3. Entrenar otra vez sí crea nuevos runs;
no todas las operaciones son idempotentes. Para probar un candidato explícito sin promover:

```bash
task train VARIETIES=POP TUNING=dev PRODUCT_MODE=nowcasting
```

Si no supera los gates no se registrará. Una predicción de la API requiere un modelo aprobado
mediante el proceso de promoción; esta guía no lo sustituye por el modelo del smoke.

### 4.12 Solución de problemas

| Síntoma | Acción |
|---|---|
| `task --list` falla | Revisa espacios, claves únicas y que cada include tenga su archivo; conserva el último paso válido |
| Falta Excel | Copia el acumulado en `data/BD_HISTORICO_ACUMULADO.xlsx`; repite `task setup` |
| Falta bucket o credenciales | Revisa el perfil sandbox, renueva SSO y repite `task setup` |
| `build` alcanza timeout | `task logs`; revisa especialmente postgres, mlflow-init, mlflow y api |
| Fallo al importar `scripts.verify_training_run` | Guarda el helper de #4.6.3 y repite `task build` |
| El trainer no encuentra el split | `task data:split` |
| Exit 137/OOM | Reduce PARALLEL; aumenta `TRAINER_MEM` en `.env` y la memoria disponible en Docker |
| Puerto 5000, 8000 o 3000 ocupado | Libera el puerto antes de `task up`; si lo cambias, actualiza URLs/CORS |
| Permission denied en reportes | Revisa el propietario de los archivos existentes; Task ejecuta con UID/GID del host |
| API indica que no existe `forecasts` | El volumen precede al SQL init: respalda y aplica la inicialización a esa DB; no borres el volumen como reparación automática |
| UI sin modelo | Smoke no registra: revisa runs en MLflow; serving requiere gates y promoción |
| Checks no encuentran ejecutables | Ejecuta `task dev:setup` tras `task build` |

### 4.A Re-ejecución por etapa

| Cambio | Comandos |
|---|---|
| YAML de Task | `task --list`, `task config` |
| Código o Dockerfile | `task build`, `task local:smoke` |
| Requirements | `task build`, `task dev:setup`, `task check` |
| Excel | `task data:split`, `task eda VARIETIES=POP`, `task local:smoke` |
| Reiniciar servicios conservando datos | `task down`, `task up` |

### 4.13 Continuar con producción

Con checks y smoke verificado, continúa en [la guía de producción](02-produccion-aws.md).
Conserva el Taskfile local: allí se agregan namespaces `infra`, `ops`, `ecr` y `batch` cuando sus
archivos estén completos. `status`, `urls` y `local:smoke` siguen siendo locales; los comandos
productivos usan `prod:status`, `prod:urls` y `batch:smoke`.

Opcionalmente, antes de Batch puedes probar hydrate desde S3: incorpora #4.6.2 y ejecuta:

```bash
task local:ensure-buckets
task local:upload-data
task local:bucket-name KIND=data
```

Copia el nombre impreso a `S3_DATA_BUCKET` en `.env` y establece
`S3_DATA_KEY=BD_HISTORICO_ACUMULADO.xlsx`. Ejecuta `task train VARIETIES=POP TUNING=smoke`.
Después elimina ambas claves para volver al Excel montado. Esta prueba valida la entrada S3;
no sustituye el smoke de Batch ni su evidencia de versión de objeto y digest de imagen.

## Diagnóstico activo de condiciones similares

El EDA incluye por defecto `local_variation` en el JSON y una tabla de variación
entre condiciones similares en el HTML. Usa las X numéricas disponibles, fundo,
formato y año calendario; no usa Y para elegir vecinos. Requiere tres vecinos como
mínimo, toma los cinco más próximos incluyendo todos los empates del borde y excluye
la propia fila. Reordenar observaciones idénticas no cambia el diagnóstico. Cada variable debe diferir
como máximo en 25 % del IQR anual (rango anual si IQR=0), y la fecha en 30 días.
Son tolerancias descriptivas, no umbrales agronómicos validados. No se agrupan
campañas distintas ni se imputan filas incompletas para inventar cercanía.

Muestra soporte, IQR de Y entre vecinos y diferencia absoluta frente a su mediana,
en KG/JR_H. Falta de vecinos no significa ausencia de variación. No identifica el
efecto causal de personas ni modifica etiquetas, pesos o predicciones. No consumir
este diagnóstico del histórico completo como calibración de un backtest.

Se retiraron los experimentos SAMPLE_WEIGHT_STRENGTH, OPTUNA_OBJECTIVE_GROUP_BLEND,
OPTUNA_OBJECTIVE_GROUP_MIN_ROWS y CONFORMAL_BY_FORMAT, incluidos sus tests exclusivos.
El smoke anterior no justificó activarlos para ambos modelos. Se mantienen el tuning
vigente y las bandas por fundo. No dejar esas variables retiradas en el entorno.

## Correcciones de la auditoría del 7 de septiembre

Un backend fallido produce estado parcial/fallido y salida no cero, también en paralelo.
Los artefactos individuales incluyen el run_id; la versión visible se obtiene del máximo
histórico, con paginación y runs borrados. Cada resumen tiene copia en
`artifacts/executions/<execution_id>/` y se adjunta a MLflow después de finalizar el
registro. `variety_summary_<variedad>.json` sigue disponible como último resumen.

Las métricas y el Excel de negocio comparten la máscara `0 < H-EF <= 24` y
`KG/JR > 0`, ambos finitos. Se distinguen datos business inválidos de filas sin OOF
por falta de historia. El veredicto del HTML describe error; no autoriza despliegue.

El EDA guarda el SHA del Excel y la variedad. Solo se adjunta si coincide con el dataset
del run; `eda_status=pending_dataset_match` indica que hace falta regenerarlo.
Se retiraron el backend experimental mixed y `--inner-cv-n-jobs`. La clase serializable
`ResidualHybridRegressor` permanece solo para cargar posibles artefactos históricos.

Las bandas se evalúan con la misma cascada del servicio: cuantiles por fundo, fallback
global y ajuste de combinaciones nuevas. Cada año usa residuos OOF de años anteriores.
Se registran cobertura y soporte por año/fundo/formato. El servicio solo muestra bandas
con `coverage_status=passed`; una banda antigua sin esta evaluación, con cobertura
insuficiente o sin historia no se publica. La predicción central permanece disponible.
El umbral de soporte es operativo, no demuestra por sí solo estabilidad estadística.
Las bandas globales descriptivas del Excel no son equivalentes a esta banda de serving.

### Comparar dos modelos de campañas distintas

Si los hashes del dataset/contrato OOF difieren, la promoción sigue bloqueada salvo
evidencia común independiente. El comando carga los dos pipelines congelados,
verifica sus hashes y evalúa solamente años posteriores al último año de entrenamiento
de ambos. Requiere al menos 30 observaciones válidas; para acreditar promoción, cada
año evaluado debe tener ese soporte. No se puede usar la campaña con que se ajustó
el candidato. Si aún no existe una campaña posterior cerrada, esta ruta queda pendiente.

Ejecutar dentro del trainer de la guía, con los identificadores y el Excel correspondiente:

```bash
docker compose run --rm --no-deps --entrypoint python trainer \
  -m src.orchestration.common_evaluation \
  --candidate-run ID_CANDIDATO --incumbent-run ID_ACTUAL \
  --variety POP --data data/training/DB-HISTORICA.xlsx \
  --output artifacts/comparacion-comun.json
```

Revisar el JSON. Añadir `--publish` al mismo comando adjunta esa evidencia al candidato,
sin promoverlo. La política recalcula las métricas pareadas y exige mejora conjunta de
MAPE/R², además de los gates habituales. Este flujo compara modelos ya congelados;
no sustituye un backtest de recetas reentrenadas ni fabrica un holdout retrospectivo.

## Refactorización de composición

Las fábricas de preprocesamiento, modelo temporal y ensemble están en `src.pipeline`.
Optuna, outer CV, selección de candidatos y fit final usan esa composición común.
No cambian los algoritmos, el orden de transformaciones, los nombres de parámetros
ni las rutas de las clases serializadas. El detalle y un ejemplo están en
[Composición de pipelines ML](03-arquitectura.md#composición-de-pipelines-ml).

`tests/test_pipeline_composition.py` compara la composición anterior con la actual
para ambos backends, incluidos predicción, evaluación de entrenamiento, clonación
y serialización. Ejecutar también `task check` y `task local:smoke` según esta guía.
Una refactorización estructural no corrige por sí sola la regresión de LN observada
en la auditoría: conservar las métricas anteriores es el resultado esperado.

Validación del 2026-09-07: 259 pruebas aprobadas, Ruff y mypy sin errores.
El smoke `cfceee10-7a14-48d6-938a-2f008385f62d` completó ambos backends y verificó
sus artefactos remotos. Frente al smoke anterior, los hiperparámetros, arrays OOF,
predicciones de entrenamiento y las 9.990 predicciones de inferencia por backend
fueron exactamente iguales (diferencia máxima 0). También se conservan las 19.980
predicciones de los artefactos históricos anteriores a la auditoría.
La evidencia temporal está en `/tmp/pipeline-refactor/`; los resultados del smoke,
en `/tmp/ml-pruning-validation/artifacts-refactor/` y `reports-refactor/`.

La extracción posterior de pesos y objetivo también se validó en Docker: **265 pruebas
aprobadas**, incluidos fits reales con pesos en LGB/XGB que comprueban que no se carga
`src.step_04_train.tuning`. La comparación con las funciones previas produjo igualdad
exacta en 48 combinaciones de pesos y las cuatro rutas del objetivo (incluido fallback).
Los logs de esta validación están en `/tmp/tuning-decoupling/`. No modifica las fórmulas,
las opciones activas ni la disponibilidad temporal de los datos.

## Contratos de integración y prueba aislada (2026-09-07)

La API conserva la versión y el run usados en cada emisión, junto con bandas, método y
alcance de incertidumbre. `GET /api/forecasts/{id}/revisions` devuelve las emisiones anteriores
conservadas al editar. Cambiar solamente horas o ID externo conserva el modelo de la emisión;
cambiar una feature recalcula con el modelo aprobado y registra el estado anterior.
Vaciar un campo opcional mediante PATCH requiere `null`; omitirlo conserva su valor.

Al iniciar, PostgreSQL recibe columnas nuevas mediante una migración aditiva e idempotente
y la tabla de revisiones. No se inventan bandas o linaje para registros antiguos.
La aprobación se comprueba al predecir: un modelo revocado deja de servirse aunque estuviera
cargado. Predicción y drift corresponden al mismo modelo.

`GET /api/varieties/{variety}/diagnostics` expone el diagnóstico OOF por grupo del run aprobado.
Modelos antiguos sin ese artefacto devuelven `available: false`. Sus MAE/RMSE no equivalen al
MAPE de Seguimiento. Seguimiento excluye y cuenta claves `FUNDO × FORMATO × FECHA` con
varias observaciones reales; no selecciona una por orden ni promedia objetivos distintos.

Para probar una versión sin aprobarla para uso normal, configure una API y base aisladas con
`EXPERIMENT_PREFIX=integration-local-` y registre únicamente bajo ese prefijo. El smoke de
entrenamiento habitual sigue sin registrar modelos. Un artefacto real enviado a S3 contiene
información de entrenamiento y requiere el destino y autorización correspondientes.
La prueba de esta sesión utiliza `integration-local-POP`, no `rnd-forest-POP`.
Véase [validación de integración local](validacion-integracion-local-2026-09-07.md).
