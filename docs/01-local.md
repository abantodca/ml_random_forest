# Local: copiar, pegar y ejecutar

Ejecuta en Bash de Linux/WSL, desde la carpeta que contiene `main.py`; no ejecutes los bloques dentro de Python.

| Marca | Qué hacer |
| --- | --- |
| `ARCHIVO` | Abre la ruta indicada en VS Code y pega solo el contenido del bloque. |
| `TERMINAL` | Pega el bloque completo, incluidas las líneas `PY` cuando aparezcan. |
| Agregar dentro de `tasks:` o `vars:` | Conserva lo anterior y pega al final de esa sección, con la indentación mostrada. |

## 1. Verificar herramientas y AWS

TERMINAL: verifica Git, Docker, Compose, Task y AWS CLI.

```bash
git --version
docker version
docker compose version
docker compose up --help
docker info
aws --version
task --version
```

TERMINAL: usa el perfil AWS local `default`.

```bash
export AWS_PROFILE=default
export AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity --profile "$AWS_PROFILE"
```

## 2. Preparar carpetas y datos

TERMINAL: crea carpetas y conserva tu `.env` si ya existe.

```bash
mkdir -p docker/mlflow docker/postgres/initdb data logs artifacts reports scripts
test -f .env || (umask 077; cp .env.example .env)
```

TERMINAL: coloca primero el Excel histórico en esta ruta y verifica que exista.

```bash
test -f data/BD_HISTORICO_ACUMULADO.xlsx
```

## 3. Definir las imágenes y servicios

ARCHIVO `.dockerignore`: crea o actualiza con este contenido.

```gitignore
.git/
.gitignore
.gitattributes

data/

artifacts/
logs/
reports/

mlruns/

notebooks/

ui-react/

__pycache__/
**/__pycache__/
*.py[cod]
*.pyo

tests/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/

.venv/
venv/
env/

.vscode/
.idea/

docs/
*.md
LICENSE

Taskfile.yml
Taskfile.*.yml
docker-compose.yml
docker-compose.*.yml
docker/*
Dockerfile
.dockerignore

requirements-dev.txt

.env
.env.*
!.env.example

.claude/

.DS_Store
Thumbs.db

*.log
*.tmp
*.bak

infra/
release/
tasks/
.github/
.codex/
.agents/
```

ARCHIVO `Dockerfile`: crea o actualiza con este contenido.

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

ARCHIVO `docker/mlflow/Dockerfile`: crea o actualiza con este contenido.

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

ARCHIVO `docker-compose.yml`: crea o actualiza con este contenido.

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
      DATABASE_URL: postgresql://mlflow:${POSTGRES_PASSWORD:-mlflow}@postgres:5432/${FORECASTS_DB:-forecasts}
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
      MODEL_REGISTRY_PREFIX: ${MODEL_REGISTRY_PREFIX:-rnd-forest-}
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

ARCHIVO `docker/postgres/initdb/01-create-forecasts.sql`: crea o actualiza con este contenido.

```sql
SELECT 'CREATE DATABASE forecasts'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'forecasts')\gexec
```

## 4. Crear el Taskfile base

ARCHIVO `Taskfile.yml`: crea la base; en los siguientes pasos agrega sin sobrescribir.

```yaml
version: "3"
dotenv: [".env"]

tasks:
  default:
    desc: "Listar las tareas incorporadas hasta este paso"
    cmds:
      - task --list
```

TERMINAL: comprueba que aparece `default`.

```bash
task --list
```

## 5. Agregar setup

ARCHIVO `Taskfile.yml`: agrega `vars:` en la raíz, después de `dotenv:`.

```yaml
vars:
  PROJECT: '{{.PROJECT | default "ml-training-local"}}'
  REGION: '{{.AWS_DEFAULT_REGION | default "us-east-1"}}'
```

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

```yaml
  setup:
    desc: "Preparar .env, directorios y bucket sandbox de artefactos"
    vars:
      PROFILE: '{{.AWS_PROFILE | default "default"}}'
    cmds:
      - bash scripts/local-setup.sh '{{.PROJECT}}' '{{.REGION}}' '{{.PROFILE}}'
```

TERMINAL: comprueba que aparece `setup`.

```bash
task --list
```

## 6. Agregar arranque y operación

ARCHIVO `Taskfile.yml`: agrega dentro de `vars:`, sin repetir la clave.

```yaml
  HOST_UID: { sh: id -u }
  HOST_GID: { sh: id -g }
```

ARCHIVO `Taskfile.yml`: agrega `env:` en la raíz.

```yaml
env:
  HOST_UID: '{{.HOST_UID}}'
  HOST_GID: '{{.HOST_GID}}'
```

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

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
    desc: "Reconstruir imágenes y arrancar servicios locales"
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
        if [ -z "$(docker compose ps -q)" ]; then
          echo ""
          echo "  Ningun servicio corriendo. Levanta el stack con:  task up"
        fi
      - task: _print_urls
      - |
        cat <<'EOF'
         Si un servicio no dice "running" o "healthy":
           task logs                           el error concreto
           docs/01-local.md paso 20             fallos comunes

        EOF
  urls:
    desc: "Imprime las URLs locales (UI, API, MLflow)"
    silent: true
    cmds:
      - task: _print_urls
```

TERMINAL: valida las tareas sin arrancar todavía los servicios.

```bash
task --list
```

## 7. Agregar preparación de datos y EDA

ARCHIVO `Taskfile.yml`: agrega dentro de `vars:`, sin repetir la clave.

```yaml
  VARIETIES: '{{.VARIETIES | default "POP"}}'
  DC_PY: docker compose run --rm --no-deps --user "{{.HOST_UID}}:{{.HOST_GID}}" -e MPLCONFIGDIR=/tmp --entrypoint python trainer
```

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

```yaml
  reports:index:
    desc: "Regenerar el índice de reportes locales"
    cmds:
      - '{{.DC_PY}} -m src.diagnostics.dashboard_index'
  data:split:
    preconditions:
      - sh: test -f data/BD_HISTORICO_ACUMULADO.xlsx
        msg: "Falta data/BD_HISTORICO_ACUMULADO.xlsx"
    desc: "Generar data/training/DB-HISTORICA.xlsx"
    cmds:
      - >-
        {{.DC_PY}} -m scripts.prepare_data
        --input  data/BD_HISTORICO_ACUMULADO.xlsx
        --output data/training/DB-HISTORICA.xlsx
        --min-rows 100
  eda:
    desc: "Generar EDA sin entrenar; VARIETIES=POP por defecto"
    cmds:
      - "{{.DC_PY}} -m src.diagnostics.eda --variety {{.VARIETIES}}"
```

TERMINAL: comprueba `data:split` y `eda`.

```bash
task --list
```

## 8. Agregar entrenamiento y smoke

ARCHIVO `Taskfile.yml`: agrega dentro de `vars:`, sin repetir la clave.

```yaml
  PARALLEL: '{{.PARALLEL | default "1"}}'
```

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

```yaml
  _up:
    internal: true
    cmds:
      - task: _ensure_dirs
      - docker compose up -d --wait --wait-timeout 180 postgres mlflow
      - task: _print_urls
  train:
    desc: "Entrenar y generar reportes; TUNING=dev por defecto"
    preconditions:
      - sh: test -f data/training/DB-HISTORICA.xlsx
        msg: "Ejecuta task data:split antes de entrenar"
    vars:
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

TERMINAL: comprueba `train`, `train:verify` y `local:smoke`.

```bash
task --list
```

## 9. Agregar checks Python y UI

ARCHIVO `Taskfile.yml`: agrega dentro de `vars:`, sin repetir la clave.

```yaml
  DC_CHECK: >-
    docker compose run --rm --no-deps --user "{{.HOST_UID}}:{{.HOST_GID}}"
    -e MPLCONFIGDIR=/tmp -e PYTHONDONTWRITEBYTECODE=1
    -v ml-training-checks:/opt/checks -v '{{.ROOT_DIR}}:/workspace:ro'
    -w /workspace --entrypoint /usr/bin/env trainer
```

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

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
        /opt/checks/bin/pip install -r /workspace/requirements-dev.txt'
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

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

```yaml
  ui:check:
    desc: "Lint, tipos, contratos y build UI con Node 22; sin Node en el host"
    cmds:
      - >-
        docker run --rm -v '{{.ROOT_DIR}}/ui-react:/source:ro'
        node:22-alpine sh -ec '
        mkdir /work;
        cp /source/package.json /source/package-lock.json /work/;
        cd /work;
        npm ci;
        cp -R /source/src /source/tests /source/public .;
        cp /source/index.html /source/*.json /source/*.ts /source/*.js .;
        npm run lint && npm run typecheck && npm test && npm run build'
```

TERMINAL: comprueba `check` y `ui:check`.

```bash
task --list
```

## 10. Crear helpers antes del primer setup

ARCHIVO `scripts/local-setup.sh`: crea o actualiza con este contenido.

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
test -f data/BD_HISTORICO_ACUMULADO.xlsx || {
  echo 'ERROR: copia el Excel en data/BD_HISTORICO_ACUMULADO.xlsx' >&2; exit 1;
}
test -f .env || (umask 077; cp .env.example .env)
suffix=$(bash scripts/aws-suffix.sh)
bucket="${project}-artifacts-${suffix}"
bash scripts/ensure-s3-bucket.sh "$bucket" "$region"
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

ARCHIVO `scripts/metadata.sh`: crea o actualiza con este contenido.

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

ARCHIVO `scripts/aws-suffix.sh`: crea o actualiza con este contenido.

```bash
#!/usr/bin/env bash
set -euo pipefail

acct=$(aws sts get-caller-identity --query Account --output text)
echo "${acct#?????}"
```

ARCHIVO `scripts/ensure-s3-bucket.sh`: crea o actualiza con este contenido.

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

ARCHIVO `scripts/verify_training_run.py`: crea o actualiza con este contenido.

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

## 11. Ejecutar entrenamiento local

TERMINAL: ejecuta uno por uno; setup usa el bucket `ml-training-local-artifacts-<cuenta>` y smoke no promueve modelos.

```bash
task --list
task setup
task config
task build
task data:split
task eda VARIETIES=POP
task local:smoke
```

## 12. Validar código y abrir la aplicación

TERMINAL: ejecuta los checks y consulta las URLs.

```bash
task dev:setup
task check
task ui:check
task status
task urls
```

UI: http://localhost:3000 · API: http://localhost:8000/docs · MLflow: http://localhost:5000.

TERMINAL: reemplaza `UUID_DEL_INTENTO` por el ID impreso para verificar otra vez ese entrenamiento.

```bash
task train:verify INVOCATION_ID=UUID_DEL_INTENTO VARIETIES=POP
```

## 13. Aislar la prueba de aplicación

### 13.1 Comprobar servicios

TERMINAL: abre una nueva terminal Bash en la raíz y úsala hasta el paso 17; espera `healthy` en Postgres y MLflow.

```bash
docker compose ps postgres mlflow
```

### 13.2 Cambiar solamente la API y la UI al entorno de prueba

TERMINAL: pega el bloque completo; la API usará modelos `integration-local-*` y guardará en `integration_forecasts`, sin editar `.env`.

```bash
export MODEL_REGISTRY_PREFIX=integration-local-
export FORECASTS_DB=integration_forecasts
docker compose up -d --no-deps --force-recreate api ui-react
```

Resultado esperado: API y UI recreadas; PostgreSQL y MLflow siguen usando sus servicios y volúmenes existentes.

## 14. Registrar el modelo de prueba si falta

### 14.1 Comprobar si puedes omitir el registro

NAVEGADOR: abre http://localhost:5000 → Models → `integration-local-POP`; si una versión tiene alias `champion`, continúa en el paso 15.

### 14.2 Obtener el Run ID

NAVEGADOR: en MLflow → Experiments, abre un run POP terminado, revisa `Artifacts/model` y `Artifacts/diagnostics/groups_oof.json`, y copia su `Run ID` de 32 caracteres.

El modelo también debe incluir bandas; si no tienes un artefacto adecuado, vuelve al entrenamiento del paso 18 y revisa sus resultados antes de continuar.

TERMINAL: pega el Run ID cuando se solicite y pulsa Enter; no uses el `INVOCATION_ID` de Task, que identifica otro nivel del entrenamiento.

```bash
read -r -p "Pega el Run ID de POP: " LOCAL_TEST_RUN_ID
export LOCAL_TEST_RUN_ID
```

### 14.3 Crear la referencia de prueba

TERMINAL: pega todo el bloque hasta `PY`; reutiliza el artefacto existente y crea únicamente `integration-local-POP@champion`, sin reentrenar ni subir otro paquete.

```bash
docker compose exec -T -e LOCAL_TEST_RUN_ID api python - <<'PY'
import os
from mlflow import MlflowClient
client = MlflowClient()
run_id = os.environ['LOCAL_TEST_RUN_ID']
assert len(run_id) == 32 and all(c in '0123456789abcdef' for c in run_id), 'Usa el Run ID de MLflow, no el INVOCATION_ID de Task'
run = client.get_run(run_id)
assert run.info.status == 'FINISHED', run.info.status
assert any(a.path == 'model' and a.is_dir for a in client.list_artifacts(run_id)), 'El run elegido no contiene model/'
assert any(a.path == 'diagnostics/groups_oof.json' for a in client.list_artifacts(run_id, 'diagnostics')), 'El run elegido no contiene el diagnóstico OOF'
name = 'integration-local-POP'
assert os.environ['EXPERIMENT_PREFIX'] == 'integration-local-'
existing = client.search_registered_models(filter_string=f"name = '{name}'")
if not existing:
    client.create_registered_model(name, tags={'purpose': 'local_integration_only'})
version = client.create_model_version(name, source=f'{run.info.artifact_uri}/model', run_id=run_id)
client.set_model_version_tag(name, version.version, 'purpose', 'local_integration_only')
client.set_registered_model_alias(name, 'champion', version.version)
print(f'Modelo de prueba: {name}, versión {version.version}, run {run_id}')
PY
```

Resultado esperado: `Modelo de prueba: integration-local-POP, versión ..., run ...`; si falla, corrige el error antes del paso 15.

## 15. Probar nginx, API, base y modelo

TERMINAL: en la misma terminal del paso 13, pega todo el bloque hasta `PY`; comprueba la integración y guarda tres pronósticos de prueba.

```bash
docker compose exec -T api python - <<'PY'
import json
import os
import urllib.request
from uuid import uuid4
assert os.environ['EXPERIMENT_PREFIX'] == 'integration-local-'
assert os.environ['DATABASE_URL'].endswith('/integration_forecasts')
base = 'http://ui-react/api'
def request(path, payload=None, method=None):
    req = urllib.request.Request(
        base + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'}, method=method,
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        return json.load(response)

health = request('/health')
assert health['database_connected'] and health['mlflow_connected'], health
reload = request('/health/models/reload', method='POST')
assert reload['summary']['failed'] == 0, reload
assert 'POP' in request('/varieties/available')['varieties']
assert 'CLAMSHELL 6 OZ' in request('/varieties/catalogs')['formatos']
payload = {
    'FECHA': '2027-01-03', 'KG/HA': 1000., '%INDUS': 5., 'DPC': 100.,
    'P/BAYA': 2., 'HA': 1., 'DIA_COSECHA': 20,
    'FORMATO': 'CLAMSHELL 6 OZ', 'FUNDO': 'LN', 'HORAS_EFECTIVAS': 6,
    'EXTERNAL_ID': 'integration-' + uuid4().hex,
}
one = request('/forecasts/POP', payload)
assert one['model_name'] == 'integration-local-POP'
assert one['model_run_id'] and one['model_version']
path = '/forecasts/' + str(one['id'])
stored = request(path)
for key in ('model_name', 'model_version', 'model_run_id', 'kghora_std',
            'kghora_lo', 'kghora_hi', 'uncertainty_method', 'uncertainty_scope'):
    assert stored[key] == one[key], key
assert one['kghora_lo'] is not None, 'Modelo sin bandas: revisar artefacto, no inventar límites'
cleared = request(path, {'HORAS_EFECTIVAS': None, 'EXTERNAL_ID': None}, 'PATCH')
assert cleared['horas_efectivas'] is None and cleared['kgjn_pred'] is None
assert cleared['external_id'] is None and cleared['model_run_id'] == one['model_run_id']
request(path, {'DPC': 110}, 'PATCH')
revisions = request(path + '/revisions')['items']
assert len(revisions) == 2
assert revisions[0]['snapshot']['model_run_id'] == one['model_run_id']
batch = request('/forecasts/POP/batch', {'forecasts': [payload, payload]})
assert len(batch['items']) == 2
for item in batch['items']:
    assert request('/forecasts/' + str(item['id']))['kghora_lo'] == item['kghora_lo']
diag = request('/varieties/POP/diagnostics')
assert diag['available'] and diag['model_run_id'] == one['model_run_id'], diag
print(json.dumps({'passed': True, 'forecast_id': one['id'],
                  'model_version': one['model_version'], 'run_id': one['model_run_id'],
                  'revisions': len(revisions), 'diagnostics': True}))
PY
```

Resultado esperado: JSON con `"passed": true`, `"revisions": 2` y `"diagnostics": true`; conserva el `run_id` y la versión impresos.

| Si aparece | Qué revisar antes de repetir |
| --- | --- |
| `AssertionError` al comprobar entorno | Repite el paso 13.2 para recrear la API con el prefijo y la base de prueba. |
| HTTP 503 | Comprueba el alias `champion`, la conexión a MLflow y la descarga del modelo. |
| `Modelo sin bandas` | El artefacto elegido no incluye bandas; selecciona otro modelo válido, sin modificar la comprobación. |
| Diagnóstico ausente o run diferente | Revisa el artefacto OOF y evita cambiar el alias durante la prueba. |

## 16. Verificar en el navegador

1. Abre las seis pantallas: no debe haber errores JS ni HTTP en `/api`.
2. En Modelos → Residuos e incertidumbre, comprueba run, versión y diagnóstico por grupo.
3. En Pronosticar, guarda POP / LN / CLAMSHELL 6 OZ y compara bandas y versión en Historial.
4. Edita un opcional a vacío y después una feature; comprueba las revisiones anteriores.
5. En Seguimiento, las coincidencias ambiguas deben quedar excluidas y contabilizadas.
6. En MLflow, anota la versión de `integration-local-POP@champion`, retira solo ese alias y verifica 503; restaura la misma versión y verifica predicción exitosa.

La prueba de revocación exige que `integration-local-POP` no tenga otro alias aprobado como `production`.

## 17. Volver al entorno habitual

TERMINAL: en la misma terminal del paso 13, pega el bloque para volver a la configuración de `.env`; no borra pronósticos ni artefactos de prueba.

```bash
unset MODEL_REGISTRY_PREFIX FORECASTS_DB LOCAL_TEST_RUN_ID
docker compose up -d --no-deps --force-recreate api ui-react
```

## 18. Trabajo cotidiano

TERMINAL: arranca, entrena y consulta logs; sal de logs con Ctrl+C.

```bash
task up
task train VARIETIES=POP TUNING=dev
task logs
```

TERMINAL: reconstruye tras cambiar código y detén conservando datos cuando termines.

```bash
task build
task reports:index
task down
```

TERMINAL: entrena un candidato sin solicitar promoción; el registro sigue sujeto a gates.

```bash
task train VARIETIES=POP TUNING=dev PRODUCT_MODE=nowcasting
```

## 19. Reconciliar MLflow solamente si hace falta

ARCHIVO `Taskfile.yml`: agrega dentro de `tasks:`, conservando la indentación.

```yaml
  mlflow:reconcile:
    desc: "Reconciliar referencias MLflow; DRY=1 solo diagnostica"
    vars:
      DRY: '{{.DRY | default "1"}}'
    cmds:
      - task: _up
      - docker compose run --rm --no-deps mlflow-init {{if eq .DRY "1"}}--dry-run{{end}}
```

TERMINAL: revisa primero el diagnóstico; `DRY=0` aplica la reconciliación local.

```bash
task mlflow:reconcile DRY=1
```

## 20. Resolver fallos

| Problema | Acción |
| --- | --- |
| Falta Taskfile, Compose o helper | Completa los pasos 3–10 antes de ejecutar setup. |
| AWS o S3 falla | Verifica perfil, región y bucket local en `.env`; no reutilices el bucket de producción. |
| Puerto ocupado | Detén el stack anterior antes de arrancar el nuevo. |
| Permission denied | Revisa UID/GID y propietario de `data`, `logs`, `artifacts` y `reports`. |
| Exit 137 | Reduce `PARALLEL` o aumenta `TRAINER_MEM`. |
| API no inicializa la base | Revisa `DATABASE_URL` y permisos; no borres el volumen. |
| UI sin modelos | Smoke no promueve; completa los pasos 13–15. |
| Disponible pero no cargado | La primera predicción carga el modelo cuando la precarga está desactivada. |
| Predicción 503 | Revisa conectividad al registro y alias aprobado; la caché no evita la revocación. |
| Historial antiguo sin bandas/run | Esos campos conservan NULL; no se reconstruyen. |
| Diagnóstico OOF ausente | Comprueba `diagnostics/groups_oof.json` del run aprobado. |
| Seguimiento ambiguo | Se necesita una clave compartida de cosecha para recuperar los pares excluidos. |
| Cambios UI invisibles | Reconstruye y recrea `ui-react`. |
| Checks sin dependencias | Repite `task dev:setup`; UI instala con el lockfile en Docker. |

[Arquitectura del proyecto](03-arquitectura.md).
