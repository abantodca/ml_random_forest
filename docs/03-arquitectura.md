# Arquitectura — ml_training

> **Este documento es para MIRAR, no para ejecutar.** Son los diagramas (C4 + secuencia +
> despliegue) del sistema end-to-end.
> **Lo único que tenés que respetar** está en [#7 — Invariantes](#7-invariantes-que-la-arquitectura-debe-preservar)
> y [#9 — Gotchas](#9-los-gotchas-que-te-van-a-morder). Si vas a tocar código, leé esas dos secciones.

**Si buscás otra cosa**: el diseño ML a fondo está en [`../README.md`](../README.md); los pasos para
levantar el sistema, en [`01-local.md`](01-local.md) y [`02-produccion-aws.md`](02-produccion-aws.md);
el porqué de cada decisión, en [`adr/`](adr/).

> [!IMPORTANT]
> **Lo que ves acá es un laboratorio controlado, no producción expuesta.** El ALB es público por
> HTTP. Antes de abrirlo a Internet son obligatorios HTTPS, autenticación, pruebas y los controles
> de la Parte 10 de [`02-produccion-aws.md`](02-produccion-aws.md).
> El estado verificable y la responsabilidad de cada remediación viven en
> [`05-readiness-produccion.md`](05-readiness-produccion.md); las descripciones productivas son
> arquitectura objetivo, no recursos ya implementados.

---

## 1. Contexto del sistema (C4 · nivel 1)

Qué problema resuelve y con quién/qué habla. El sistema pronostica
**`KG/JR_H`** (kg por jornal-hora) por **variedad** de cultivo.

```mermaid
graph TB
    operador["👤 Operador ML<br/><i>entrena, tunea, promueve modelos</i>"]
    negocio["👤 Usuario de negocio<br/><i>consulta pronósticos por variedad</i>"]

    subgraph sistema["🟦 ml_training (sistema MLOps)"]
        direction LR
        trainer["Trainer<br/>XGB + LGB por variedad"]
        api["API<br/>sirve modelos + persiste forecasts"]
        ui["UI<br/>dashboard de gestión"]
    end

    s3[("☁️ S3<br/>artifacts + reports + data")]
    mlflow["MLflow<br/>tracking + Model Registry"]
    pg[("🐘 Postgres<br/>MLflow backend + forecasts")]

    operador -->|task train / CLI| trainer
    negocio -->|navegador| ui
    ui -->|REST interno| api
    trainer -->|registra rnd-forest-&lt;variety&gt;| mlflow
    api -->|carga models:/...@champion| mlflow
    trainer & mlflow --> s3
    mlflow & api --> pg
```

**Frontera clave:** el sistema **decide** el modelo campeón (ADR-002); no hay flag
para forzar un backend. El contrato entre piezas es el prefijo de registro
`rnd-forest-<variety>` (invariante #8 en `CLAUDE.md`).

---

## 2. Contenedores (C4 · nivel 2)

Tres deployables comparten **una sola** base de código ML (`src/`). Esto es
deliberado: el `api/Dockerfile` tiene como build-context la raíz del repo
para `COPY src/` — trainer y API cargan el **mismo** pipeline (invariante #1).

```mermaid
graph TB
    subgraph build["Código compartido"]
        src["📦 src/ — pipeline ML<br/><i>única fuente de verdad</i>"]
    end

    subgraph deployables["Deployables"]
        trainer["🐍 Trainer<br/>main.py + src/<br/>(Batch / docker run)"]
        api["⚡ API · FastAPI<br/>api/app + src/"]
        ui["📊 UI · React 19<br/>ui-react/src"]
    end

    subgraph estado["Estado / infra"]
        mlflowSrv["MLflow server<br/>--serve-artifacts"]
        pg[("Postgres<br/>mlflow + forecasts DB")]
        s3[("S3<br/>artifacts/ reports/ data/")]
    end

    src -.COPY build-time.-> trainer
    src -.COPY build-time.-> api
    trainer -->|log_model + HTML/Excel| mlflowSrv
    trainer --> s3
    api -->|MLflow API + artifacts proxy| mlflowSrv
    api -->|forecasts| pg
    ui -->|service discovery<br/>api.ml-training.local:8000| api
    mlflowSrv --> pg
    mlflowSrv -->|artifacts proxy| s3

    classDef shared fill:#dbeafe,stroke:#2563eb;
    class src shared;
```

| Contenedor | Puerto local | Rol | Doc |
|---|---|---|---|
| Trainer | — (job) | entrena XGB+LGB, elige champion, registra | README #264 |
| API (FastAPI) | `:8000/docs` | sirve modelos + persiste forecasts a Postgres | — |
| UI (React) | `:3000` | dashboard de gestión (nginx + proxy `/api/*`) | — |
| MLflow | `:5000` | tracking + registry (backend **siempre** PG+S3, ADR-001/003) | [ADR-001](adr/ADR-001-mlflow-backend-postgres-s3.md) |
| Postgres | interno | DB de MLflow **+** DB `forecasts` (separadas, invariante #7) | — |

> **Los reportes HTML/Excel no tienen servicio propio** (ADR-006): se ven en la UI
> (`GET /api/varieties/{v}/dashboard`, que baja el artifact de MLflow) o en el
> `winner_dashboard/` del run. En disco quedan en `reports/` — `file://`.

> **Ruteo en prod:** la API se enruta por prefijos específicos
> (`/api/health*`, `/api/forecasts*`, …), **nunca** `/api/*` genérico — MLflow
> con `--serve-artifacts` es dueño de `/api/2.0/mlflow-artifacts/*` (invariante #6).

---

## 3. Componentes (C4 · nivel 3)

### 3.1 Trainer — pipeline por pasos (`src/`)

Los paquetes `step_XX_verbo/` **codifican el orden del pipeline** y sus nombres
están horneados en los `.joblib` serializados → **no se renombran** (invariante #4).

```mermaid
graph LR
    load["step_01_load<br/>data_loader · validation"] -->
    clean["step_02_clean<br/>flags · imputer · outliers"] -->
    feat["step_03_features<br/>FeatureGenerator<br/>LagFeatureTransformer"] -->
    train["step_04_train<br/>registry · XGB · LGB<br/>tuning (nested-CV)"] -->
    eval["step_05_evaluate<br/>champion · conformal<br/>explainability · html"] -->
    track["step_06_track<br/>MLflow registry<br/>business_export"]

    orch["orchestration/<br/>variety_runner · single_run · runners"]
    orch -.orquesta.-> load
    orch -.orquesta.-> track
    pipe["pipeline/build_pipeline.py<br/>sklearn Pipeline"]
    feat -.dentro del Pipeline.-> pipe
```

**Invariante #9 (anti-leakage):** los lags se computan **dentro** del
`sklearn.Pipeline` (`LagFeatureTransformer`, paso 0), no en el loader — así cada
fold de CV calcula lags solo desde su propio slice de train.

### 3.2 API — capas (`api/app/`)

```mermaid
graph TB
    routers["routers/<br/>forecasts · varieties · history · health"]
    services["services/<br/>forecast · mlflow · drift · uncertainty<br/>excel · feature_pipeline · health"]
    models["models/ · crud/<br/>SQLAlchemy + Postgres"]
    schemas["schemas/<br/>Pydantic I/O"]
    routers --> services --> models
    routers -.valida.-> schemas
    services -->|carga rnd-forest-*| mlflowext["MLflow"]
    services -.usa.-> srcpkg["📦 src/ (mismo pipeline)"]
```

### 3.3 UI — capas (`ui-react/src/`)

`pages/` son las páginas reales (registradas en `components/layout/navigation.ts`,
conservando los `url_path` de la UI anterior). El `client/` espeja la superficie
de la API (mantener en sync, inv. #10). El estado se parte en dos: **TanStack
Query** para lo que vive en el servidor (reemplazó a `@st.cache_data`, mismos
TTL) y **Zustand** para lo del cliente (reemplazó a `st.session_state`).

```mermaid
graph LR
    pages["pages/<br/>Dashboard · Forecast · Models<br/>ModelReport · Tracking · System"]
    pres["presenters/<br/>view-models puros"]
    hooks["hooks/ (TanStack Query)<br/>queries · mutations"]
    store["store/ (Zustand)<br/>grid · filtros · toasts"]
    svc["services/<br/>casos de uso + validación"]
    client["client/<br/>endpoints · httpClient"]
    pages --> pres
    pages --> hooks
    pages --> store
    hooks --> svc --> client -->|REST vía nginx| apiext["API"]
```

---

## 4. Secuencia — un entrenamiento end-to-end

```mermaid
sequenceDiagram
    actor Op as Operador
    participant T as Trainer
    participant CV as nested-CV (step_04)
    participant CH as select_champion (step_05)
    participant ML as MLflow (PG+S3)
    participant CI as Gate externo (diseño pendiente R-17)

    Op->>T: task train VARIETIES=POP TUNING=prod
    T->>T: load → clean → features (Pipeline)
    loop por backend (XGB, LGB)
        T->>CV: nested-CV + Optuna
        CV-->>T: OOF MAPE + params + wall time
        T->>ML: log_model + métricas (run por backend)
    end
    T->>CH: gate gap → OOF MAPE → wall time
    CH-->>T: campeón de la variedad
    T->>ML: register rnd-forest-POP + validation_status=pending
    T->>ML: Winner_POP_*.html como artifact (winner_dashboard/)
    ML->>ML: artifacts proxy → S3
    CI->>ML: valida lineage + métricas vs @champion
    CI->>CI: approval environment production
    CI->>ML: set alias champion -> nueva versión
    T-->>Op: champion + reporte
```

> `--tuning smoke` **nunca** registra modelos (invariante #2). El gate de champion
> es lex-order estricto: `gap_rel=|gap|/MAE_test` (constraint) →
> OOF business MAPE → wall time. El registro exige además gate temporal nested
> activo y `PRODUCT_MODE=nowcasting`, como describe
> [`07-contrato-validacion-modelos.md`](07-contrato-validacion-modelos.md).
> La promoción explícita usa la política compartida de `scripts/promote_model.py` y
> `src/orchestration/promotion.py`. El workflow de entrenamiento no promueve automáticamente.

## 5. Secuencia — servir un pronóstico

```mermaid
sequenceDiagram
    actor U as Usuario
    participant UI as React
    participant API as FastAPI
    participant ML as MLflow
    participant PG as Postgres (forecasts)

    U->>UI: elige variedad + inputs
    UI->>API: POST /api/forecasts (service discovery)
    API->>ML: carga models:/rnd-forest-<variety>@champion
    API->>API: pipeline.predict + bandas empíricas temporales
    API->>PG: persiste forecast
    API-->>UI: punto + intervalo + drift
    UI-->>U: render
```

---

## 6. Despliegue

### Local (docker compose)

```mermaid
graph TB
    subgraph compose["docker compose · una red"]
        pg[(postgres)] --- mlflow
        mlflow --- api --- ui
        trainer
    end
    dev["👤 dev"] -->|:3000 :8000 :5000| compose
```

`postgres + mlflow + api + ui-react` levantan como bloque; el trainer corre
on-demand. URLs: UI `:3000`, API `:8000/docs`, MLflow `:5000`.
**No hay `:80` local** (eso es el ALB de prod) **ni servidor de reports** (ADR-006).

### AWS (Terraform documentado)

[La guía de producción](02-produccion-aws.md) contiene los bloques de red, storage, MLflow,
API, UI, Batch, scheduler, lambdas, observabilidad e IAM. La infraestructura, las tareas AWS
y los workflows no están materializados en este repositorio. El diagrama describe el diseño;
no acredita implementación ni aceptación en AWS.

```mermaid
flowchart LR
    operator[Operador autorizado] --> tls[ALB HTTPS + Cognito]
    tls --> ml[MLflow]
    tls --> api[API]
    tls --> ui[UI]
    batch[Batch] -->|Cloud Map privado| ml
    ml -->|mlflow_app| db[(RDS)]
    api -->|forecast_app| db
    ml -->|proxy| s3[(S3 artefactos)]
    scheduler[Scheduler] --> admission[(DDB admisión / lock)]
    dispatcher[Dispatcher] --> admission
    dispatcher --> batch
```

Acceso cerrado por defecto: ALB privado, CIDRs vacíos y HTTP 403 sin certificado. Exposición
pública requiere TLS, hostname y Cognito. MLflow y API reciben credenciales DB separadas;
Batch no accede a Postgres. ALB access logs y VPC Flow Logs conservan evidencia de acceso/red.

El lifecycle recurrente es pausa/reanudación. El scheduler comparte lock de admisión con el
dispatcher, rechaza apagado ante jobs activos/submits inciertos y espera ECS drenado antes de
parar RDS. `teardown` conserva red, secretos y datos; `rebuild` no restaura snapshots automáticamente.
Backups fallan de forma explícita y la restauración se ensaya por separado. Single-AZ puede implicar
indisponibilidad y pérdida desde el último punto recuperable; mide RTO/RPO.

El release construye cuatro imágenes una vez, registra digests/SBOM, revisa un plan completo y aplica
ese plan tras aprobación. No reconstruye en apply ni hace destrucción dirigida semanal. Costos,
bootstrap de roles y aceptación están en [la guía AWS](02-produccion-aws.md).

## 7. Invariantes que la arquitectura DEBE preservar

**Romper cualquiera de estas 10 rompe el sistema de forma no obvia.** Si tu cambio toca alguna,
necesitás un ADR antes. Detalle en `../CLAUDE.md` (#1–#10); rationale completo en los [ADR](adr/).

| # | Invariante | Por qué | ADR |
|---|---|---|---|
| 1 | `src/` única fuente de verdad; API la `COPY`a | evita drift trainer/API | [005](adr/ADR-005-nombres-step-xx-contrato-serializacion.md) |
| 2 | El sistema elige el candidato; el alias `@champion` solo cambia por el gate | decisión auditable y rollback simple | [002](adr/ADR-002-campeon-automatico.md) |
| 3 | No renombrar `step_XX_verbo/` sin migración | paths horneados en `.joblib` | [005](adr/ADR-005-nombres-step-xx-contrato-serializacion.md) |
| 4 | ALB por prefijos específicos, nunca `/api/*` | MLflow posee `/api/2.0/mlflow-artifacts/*` | [006](adr/ADR-006-ruteo-alb-por-prefijos.md) |
| 5 | `rnd-forest-<variety>` y alias `champion` son contrato trainer↔API | la API carga `models:/...@champion` | — |
| 6 | Lags y preprocessing se ajustan dentro del Pipeline | evita leakage entre folds | [007](adr/ADR-007-lags-dentro-del-pipeline.md) |
| 7 | MLflow backend siempre PG + artifacts proxy S3 | un solo camino local/prod; clientes sin acceso directo al store MLflow | [001](adr/ADR-001-mlflow-backend-postgres-s3.md) · [003](adr/ADR-003-s3-real-sin-localstack.md) |
| 8 | Batch habla con MLflow por Cloud Map, nunca con Postgres | mantiene la frontera del tracking server y least privilege | — |
| 9 | Todo run registra commit, dirty, SHA-256 completo, filas, seed y run_key; con S3 registra key/VersionId/ETag/tamaño | reproducibilidad y lineage recuperable; dispatcher fija VersionId e imagen y deduplica por request_key en R-14 | — |
| 10 | Serving registra la versión cargada e invalida cache al mover `@champion` | promoción efectiva y observable | — |

---

## 8. Qué NO usa (y por qué)

**No agregues ninguna de estas piezas sin que se cumpla su "punto de cruce"** — la condición
concreta que la volvería correcta. Las ausencias son decisiones tomadas, no olvidos.

| No se usa | Qué costaría | Por qué no, hoy | Punto de cruce |
|---|---|---|---|
| **SageMaker** (training o endpoints) | servicio y modelo operativo adicional | Batch ejecuta el mismo contrato OCI y ya satisface la escala actual | Cuando el valor de endpoints administrados, Model Monitor o capacidades específicas supere el costo de migración |
| **Step Functions** | Costo según transiciones | La orquestación cabe en Task + Lambda dispatcher. Una máquina de estados para "entrená N variedades" es infraestructura sin problema que resolver | Cuando el pipeline tenga ramas condicionales y reintentos por paso |
| **Feature store** (SageMaker FS / Feast) | Costo según capacidad/uso y otro servicio | Las features se generan **dentro** del Pipeline y se serializan con él ([ADR-007](adr/ADR-007-lags-dentro-del-pipeline.md)). Un feature store agrega la sincronización train/serving que hoy no existe porque no hace falta | Cuando haya features online, o varios equipos consumiendo las mismas |
| **Kubernetes / EKS** | costo y plano operativo adicional | ECS Fargate cubre tres servicios ECS; Batch ejecuta el trainer. MLflow externaliza persistencia, pero sigue siendo crítico operacionalmente | Cuando el equipo ya opere EKS para otra cosa |
| **Multi-AZ en RDS** | Costo adicional dependiente de región/configuración | Single-AZ requiere aceptar y medir indisponibilidad y RPO; no garantiza pérdida cero | Cuando el SLO/RTO de negocio lo requiera |
| **Airflow / MWAA** | otro plano de control | No hay DAGs: existe un job parametrizado con un único flujo | Cuando aparezcan dependencias, backfills y múltiples pipelines/equipos |
| **Cobertura exhaustiva** | mantenimiento continuo | Existe una suite mínima obligatoria ([ADR-010](adr/ADR-010-suite-contratos-obligatoria.md)); la ampliación se guía por riesgo | Antes de producción deben cerrarse los casos enumerados en Parte 10/R-05 |

## 9. Los gotchas que te van a morder

**Leé esta tabla antes de tocar el código**: son fallas reales cuyo mensaje de error no señala la
causa.

| # | Gotcha | Síntoma | Solución |
|---|---|---|---|
| 1 | Router nuevo en la API sin regla en el ALB | funciona local, **404 en prod** | Agregar el prefijo a la listener rule de priority 88 ([ADR-006](adr/ADR-006-ruteo-alb-por-prefijos.md)) |
| 2 | `/api/*` genérico en el ALB | MLflow UI carga pero **revienta al abrir un artifact** | Nunca comodín; enumerar prefijos ([ADR-006](adr/ADR-006-ruteo-alb-por-prefijos.md)) |
| 3 | Mover el cómputo de lags al loader | el MAPE de CV **mejora** — y es mentira | Los lags van dentro del Pipeline ([ADR-007](adr/ADR-007-lags-dentro-del-pipeline.md)) |
| 4 | Leer env flags en `transform()` | el `.joblib` produce columnas distintas en otra máquina | Hornear flags en `flags_` durante el `fit` ([ADR-007](adr/ADR-007-lags-dentro-del-pipeline.md)) |
| 5 | Renombrar un `step_XX_verbo/` | los `.joblib` viejos dejan de deserializar | No se renombran ([ADR-005](adr/ADR-005-nombres-step-xx-contrato-serializacion.md)) |
| 6 | `random_password` del RDS dentro de `module.mlflow` | el rebuild restaura el backup y no autentica hasta rotar | El secret del ciclo vive en `envs/prod/`; el state sigue siendo sensible ([ADR-009](adr/ADR-009-rds-secret-fuera-del-modulo.md)) |
| 7 | Backup con RDS parado | No puede tomar snapshot todavía | `rds_backup.py` inicia RDS y espera disponible; errores abortan |
| 8 | `snapshot_identifier` sin `ignore_changes` | cualquier apply posterior **recrea el RDS** | Es `ForceNew`: el `ignore_changes` es obligatorio |
| 9 | Confundir pausa con retiro | Un plan destructivo puede eliminar datos | `teardown` pausa; `destroy` solo prepara un plan sujeto a protecciones |
| 10 | Cambiar `MODEL_REGISTRY_PREFIX` de un lado solo | la API no encuentra los modelos que el trainer registró | Es un contrato: se cambia en los dos lados a la vez |
| 11 | Correr `python main.py` en el host en vez del contenedor | resultados que no reproducen los de producción | Las dependencias pineadas viven en la imagen |
| 12 | Batch con ingress a RDS | rompe la frontera MLflow y amplía permisos | Batch → MLflow:5000 por Cloud Map; solo MLflow/API → RDS |
| 13 | `--default-artifact-root` junto con proxy | clientes reciben URI S3 y necesitan permisos inesperados | Proxy = `--artifacts-destination`; directo = `--default-artifact-root --no-serve-artifacts` |
| 14 | Desplegar `latest` o reconstruir después del gate | no se sabe qué bits están corriendo | tag SHA/digest único y registrado en MLflow |
| 15 | Mover `@champion` sin invalidar cache | API sigue sirviendo la versión anterior | cache versionada + redeploy/prediction smoke |
| 16 | ALB HTTP público sin auth | tracking, reportes o datos quedan expuestos | completar Parte 10 antes de Internet |
| 17 | `--allowed-hosts` sin `localhost` ni `10.*` | la task **nunca queda healthy**: `timeout waiting for steady state` | Pasar el flag reemplaza los defaults de MLflow; los dos health checks (container y ALB) mandan esos hosts ([#3.5.2.e](02-produccion-aws.md)) |
| 18 | URL/alias cacheado tras release | Se sirve una versión anterior | Comprobar versión real, DNS y cache después del cambio |
| 19 | Esperar el aviso de job caído de la alarma CloudWatch | AWS Batch no publica métricas de job: la alarma nunca dispara | El canal real es EventBridge → lambda notifier |

---

*Para profundidad de cada decisión: `../README.md` (#305 Decisiones técnicas con
respaldo estadístico) y los [ADR](adr/).*

## Composición de pipelines ML

`src/pipeline/build_pipeline.py` es el punto de composición de estimadores. Su API
pública se importa desde `src.pipeline`; las clases de cada fase conservan sus
módulos `step_XX_*` para mantener compatibles los artefactos serializados.

```mermaid
flowchart TD
    P[create_preprocessing_pipeline] --> T[create_training_pipeline]
    T --> E[create_ensemble_pipeline]
    P --> C[Categorías raras → historial anual → limpieza → features → varianza]
    T --> M[TemporalTrainingPipeline: preprocessor + regressor con target transformado]
    E --> K[OOFEnsembleRegressor: K pipelines independientes]
    I[Optuna inner / diagnóstico temporal] --> T
    O[Outer CV / selección de candidatos / ajuste final] --> E
```

Cada fábrica construye estimadores sin ajustar. El preprocesador recibido se clona;
cada fold aprende sus propias categorías, lags, imputación y límites. Los nombres
`preprocessor__...` y `regressor__regressor__...` permanecen estables para Optuna,
warm-start y `set_params`. Las opciones por variedad y las semillas se propagan
igual en selección, evaluación y ajuste final.

Ejemplo de composición con los parámetros ya elegidos dentro del CV:

```python
from src.pipeline import create_ensemble_pipeline
from src.variety_config import for_variety

model = create_ensemble_pipeline(
    "xgb",
    variety_cfg=for_variety("POP"),
    params=best_params,
    n_models=5,
    random_state=42,
)
model.fit(X_train, y_train, sample_weight=weights_train)
predictions = model.predict(X_test)
```

El flujo oficial sigue entrando por `main.py`: decide folds y presupuestos antes
del fit. Carga, evaluación de negocio, reportes, MLflow y promoción permanecen en
`orchestration/`: tienen entradas y efectos distintos de un transformador sklearn.
Así, clonar o ajustar un modelo no dispara cargas, publicaciones ni promociones.

### Políticas numéricas independientes del tuning

El orquestador `tuning.py` consume dos funciones públicas:

- `objective_scoring.score_predictions`: calcula el objetivo del fold según la
  configuración (MAE, MAE logarítmico o MAPE con su piso de denominador).
- `sample_weights.prepare_sample_weights`: prepara pesos de entrenamiento, combinando
  densidad, inverso del target y temporada según la configuración y la variedad.

`ensemble_selection.py` usa las mismas funciones, con logger propio.
`temporal_pipeline.py` importa los pesos directamente de `sample_weights.py` para
recalcularlos exclusivamente sobre el subtrain de calibración. Ninguno necesita
importar el orquestador Optuna para evaluar candidatos o ajustar un modelo.
Las clases conservan el estado aprendido; estas políticas permanecen como funciones.
