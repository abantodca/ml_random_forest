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
    participant CI as GitHub Actions gate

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
    T->>ML: sync artifacts/ + reports/ a S3
    CI->>ML: valida lineage + métricas vs @champion
    CI->>CI: approval environment production
    CI->>ML: set alias champion -> nueva versión
    T-->>Op: champion + reporte
```

> `--tuning smoke` **nunca** registra modelos (invariante #2). El gate de champion
> es lex-order estricto: `gap_rel=|gap|/MAE_test` (constraint) →
> OOF business MAPE → wall time. Para promoción de forecast puede añadirse el
> gate temporal opt-in descrito en
> [`04-guia-validacion-estadistica.md`](04-guia-validacion-estadistica.md).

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
    API->>API: pipeline.predict + bandas conformes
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

### AWS (Terraform · `infra/modules/`)

```mermaid
graph TB
    alb["ALB<br/>ruteo por path-prefix"]
    subgraph ecs["ECS"]
        apis["api"] & uis["ui"] & mlflows["mlflow"]
    end
    batch["AWS Batch<br/>trainer job"]
    rds[("RDS Postgres")]
    s3[("S3")]
    ecr["ECR ×4"]
    alb --> apis & uis & mlflows
    mlflows --> rds & s3
    apis --> rds
    batch -->|HTTP interno · Cloud Map| mlflows
    batch --> s3
    ecr -.imágenes.-> ecs & batch
```

**Fronteras de red**

- ALB es la única entrada. En producción escucha HTTPS y autentica; 80 solo
  redirige.
- ECS, Batch y RDS viven en subnets privadas y no reciben IP pública.
- API y Batch llaman a MLflow por Cloud Map; no hacen hairpin por el ALB.
- Solo MLflow y API llegan a RDS, cada uno con usuario de base separado.
- El artifact store de MLflow se consume por proxy. `/artifacts/*` no se
  publica como directorio navegable.

Módulos Terraform (11 + `_shared`, que solo lleva los trust policies JSON): `network · storage ·
mlflow · api · ui · batch · scheduler · lambdas · monitoring · cicd · consumer-iam`. Los dos últimos
son **opcionales**: con `enable_cicd=false` (default) el stack completo levanta sin depender del
bootstrap OIDC. Detalle en [`02-produccion-aws.md` #3.11](02-produccion-aws.md#parte-3--modulos-terraform).

**Modelo de costo (sin cambiar la topología).** El stack opera **miércoles y
jueves, 08:00-16:00 PET** (`workdays_cron = "WED,THU"`) y se destruye entre
ventanas. Los importes de `02-produccion-aws.md` son una estimación fechada y
deben recalcularse con Pricing Calculator + Cost Explorer. Las palancas, en
orden de impacto:
- **`task teardown` / `task rebuild`** — **el ciclo semanal**: `teardown` el
  jueves destruye los módulos volátiles (**el RDS incluido**, respaldándolo
  antes) y libera ALB + NAT preservando VPC/storage; `rebuild` el miércoles los
  recrea **restaurando el RDS del backup**. Piso ~$1/mes mientras tanto. Acá
  está el 90% del ahorro: ALB + NAT facturan mientras **existan**, aunque el
  scheduler haya apagado todo lo demás.
- **Scheduler (start/stop)** — dentro de esos dos días apaga Fargate + RDS fuera
  de la ventana. Solo alcanza la noche del miércoles: ~$5/mes.
- **`task wake/sleep`** — para pausas cortas de 1-2 noches, **no para el ciclo
  semanal** (la pausa jueves→miércoles roza el auto-arranque del RDS a los 7
  días). Libera ALB+NAT por default → piso ~$4/mes; con `RELEASE_NET=false`
  mantiene la red para wake instantáneo → piso ~$50/mes.
- **Fargate Spot** en `ui` (stateless, ~70% más barato); MLflow y
  API quedan on-demand a propósito (MLflow es crítico durante runs largos).
- **RDS** `db.t4g.small` (no `micro`): hostea MLflow + `forecasts`, con
  `deletion_protection` por default (las tareas de teardown lo levantan vía AWS
  CLI para permitir el destroy, tras haber respaldado).

**Ciclo backup → restauración.** `sleep` *para* el RDS; `teardown` lo
**destruye**. Como MLflow tracking/registry y la tabla `forecasts` viven en esa
instancia (invariante #7), su estado sobrevive únicamente vía **backup** (un
snapshot manual de RDS — no un objeto de S3):

```mermaid
graph LR
    td["task teardown<br/>task destroy"] -->|"1· ensure_backup<br/><i>ANTES de destruir</i>"| snap[("backup RDS<br/>manual, verificado")]
    td -->|"2· destroy<br/>skip_final_snapshot"| x(["infra volátil"])
    td -->|"3· assert_backup_exists<br/>4· prune (retiene 6)"| snap
    snap -->|"resolve_restore_snapshot()<br/>-var rds_snapshot_identifier"| rb["task deploy<br/>task rebuild"]
    rb --> rds[("RDS restaurado<br/>registry + forecasts")]
    sec["random_password + secret<br/><i>en la raíz, NO en module.mlflow</i>"] -.credencial válida.-> rds
    s3[("S3 artifacts<br/><i>nunca se fue</i>")] -.modelos + reports.-> rds
```

Cuatro piezas hacen que esto no se rompa:
- **El backup se toma ANTES del destroy**, no como `final_snapshot` de Terraform
  (que se materializa *durante* el destroy). Si el destroy falla a la mitad —el
  caso real es el RDS en `stopped` → `InvalidDBInstanceState`— con el orden
  viejo quedabas sin infra y sin backup. `ensure_rds_available`
  (`tasks/lib/nuke.sh`) re-arranca la instancia para poder respaldarla.
- **`deploy` y `rebuild` restauran con la misma función**
  (`resolve_restore_snapshot`). Antes sólo `rebuild` lo hacía, y un `deploy`
  posterior a un destroy levantaba un RDS vacío en silencio.
- La **credencial master vive en la raíz** (`infra/envs/prod/rds_secret.tf`), no
  en `module.mlflow`. Si viviera dentro, el teardown la destruiría y el rebuild
  generaría una password nueva incompatible con la del backup restaurado.
- `snapshot_identifier` lleva **`ignore_changes`** obligatorio: es `ForceNew`, y
  sin él cualquier apply posterior que no repita el `-var` recrearía el RDS.

Los artifacts de MLflow (modelos, reports) viven en S3 y **no participan de este
ciclo**: `teardown` no toca `module.storage`, así que siguen ahí sin necesidad de
restaurarlos. Ojo: `destroy` sí **vacía** esos buckets — respalda el RDS pero no
los artifacts, por eso no es el modo para apagar y volver.

> **En el primer stand-up no hay backup todavía** — el `task deploy` de una
> cuenta virgen crea el RDS vacío, y `task backups` sale vacío sin que sea un
> error. El primer backup lo produce el primer `task teardown`; recién desde ahí
> hay algo que restaurar. `latest_snapshot()` devuelve vacío en ese caso y el
> apply corre sin `-var`, así que las mismas tareas sirven para el estreno y para
> los ciclos siguientes. Detalle en [`02-produccion-aws.md` #8.5](02-produccion-aws.md#parte-8--runbook-operativo-extendido).

---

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
| 9 | Todo run registra commit, dirty, `dataset_sha256` y filas. **`seed`, `dataset_s3_key` y `dataset_s3_version_id` son deuda**: nadie los taggea aún | reproducibilidad y lineage recuperable | — |
| 10 | Serving registra la versión cargada e invalida cache al mover `@champion` | promoción efectiva y observable | — |

---

## 8. Qué NO usa (y por qué)

**No agregues ninguna de estas piezas sin que se cumpla su "punto de cruce"** — la condición
concreta que la volvería correcta. Las ausencias son decisiones tomadas, no olvidos.

| No se usa | Qué costaría | Por qué no, hoy | Punto de cruce |
|---|---|---|---|
| **SageMaker** (training o endpoints) | servicio y modelo operativo adicional | Batch ejecuta el mismo contrato OCI y ya satisface la escala actual | Cuando el valor de endpoints administrados, Model Monitor o capacidades específicas supere el costo de migración |
| **Step Functions** | ~$0 a este volumen | La orquestación cabe en Task + Lambda dispatcher. Una máquina de estados para "entrená N variedades" es infraestructura sin problema que resolver | Cuando el pipeline tenga ramas condicionales y reintentos por paso |
| **Feature store** (SageMaker FS / Feast) | ~$50+/mes + un servicio más | Las features se generan **dentro** del Pipeline y se serializan con él ([ADR-007](adr/ADR-007-lags-dentro-del-pipeline.md)). Un feature store agrega la sincronización train/serving que hoy no existe porque no hace falta | Cuando haya features online, o varios equipos consumiendo las mismas |
| **Kubernetes / EKS** | ~$73/mes solo el control plane | ECS Fargate cubre 4 servicios stateless sin plano de control que mantener | Cuando el equipo ya opere EKS para otra cosa |
| **Multi-AZ en RDS** | ~2× el costo del RDS | El RPO real lo da el backup del ciclo teardown/rebuild ([ADR-009](adr/ADR-009-rds-secret-fuera-del-modulo.md)). Una caída de AZ cuesta un rebuild, no datos | Cuando la API pase a ser crítica de negocio en horario continuo |
| **Airflow / MWAA** | otro plano de control | No hay DAGs: existe un job parametrizado con un único flujo | Cuando aparezcan dependencias, backfills y múltiples pipelines/equipos |
| **Suite de tests en el repo** | mantenimiento continuo | Se retiró junto con `pytest` el 2026-08-07 por decisión del owner ([ADR-008](adr/ADR-008-ci-sin-tests-todavia.md)); hoy la validación es lint + smoke | Cuando se declare un release productivo: el checklist de la Parte 10 la exige |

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
| 7 | `teardown` con el RDS parado | `InvalidDBInstanceState`: no se puede respaldar una instancia detenida | `ensure_rds_available` lo re-arranca antes de respaldar (`tasks/lib/nuke.sh`) |
| 8 | `snapshot_identifier` sin `ignore_changes` | cualquier apply posterior **recrea el RDS** | Es `ForceNew`: el `ignore_changes` es obligatorio |
| 9 | `destroy` usado para apagar y volver | respalda el RDS pero **vacía S3**: los artifacts no vuelven | Para el ciclo recurrente, `teardown` ([`02-produccion-aws.md` #8.2.0](02-produccion-aws.md)) |
| 10 | Cambiar `MODEL_REGISTRY_PREFIX` de un lado solo | la API no encuentra los modelos que el trainer registró | Es un contrato: se cambia en los dos lados a la vez |
| 11 | Correr `python main.py` en el host en vez del contenedor | resultados que no reproducen los de producción | Las dependencias pineadas viven en la imagen |
| 12 | Batch con ingress a RDS | rompe la frontera MLflow y amplía permisos | Batch → MLflow:5000 por Cloud Map; solo MLflow/API → RDS |
| 13 | `--default-artifact-root` junto con proxy | clientes reciben URI S3 y necesitan permisos inesperados | Proxy = `--artifacts-destination`; directo = `--default-artifact-root --no-serve-artifacts` |
| 14 | Desplegar `latest` o reconstruir después del gate | no se sabe qué bits están corriendo | tag SHA/digest único y registrado en MLflow |
| 15 | Mover `@champion` sin invalidar cache | API sigue sirviendo la versión anterior | cache versionada + redeploy/prediction smoke |
| 16 | ALB HTTP público sin auth | tracking, reportes o datos quedan expuestos | completar Parte 10 antes de Internet |
| 17 | `--allowed-hosts` sin `localhost` ni `10.*` | la task **nunca queda healthy**: `timeout waiting for steady state` | Pasar el flag reemplaza los defaults de MLflow; los dos health checks (container y ALB) mandan esos hosts ([#3.5.2.e](02-produccion-aws.md)) |
| 18 | `vars.MLFLOW_ALB_DNS` sin refrescar tras un `rebuild` | el training por CI le habla a un ALB que ya no existe | La var gana sobre `terraform output`; `deploy`/`wake` la republican con `ops:publish-alb-var` ([#6.2](02-produccion-aws.md)) |
| 19 | Esperar el aviso de job caído de la alarma CloudWatch | AWS Batch no publica métricas de job: la alarma nunca dispara | El canal real es EventBridge → lambda notifier |

---

*Para profundidad de cada decisión: `../README.md` (#305 Decisiones técnicas con
respaldo estadístico) y los [ADR](adr/).*
