# ADR-003 — S3 real también en local; nunca LocalStack

**Estado:** accepted
**Relacionado:** [ADR-001](ADR-001-mlflow-backend-postgres-s3.md)

## Contexto

El stack local necesita un artifact store para MLflow y un origen de datos. La opción habitual es
emular S3 (LocalStack, MinIO) para no depender de la nube durante el desarrollo.

Acá se decidió lo contrario, y el motivo está en el argumento de fidelidad de la guía de producción:

> "El origen del dataset es la única ruta donde 'mismo binario' se rompe sutilmente: en local lee un
> bind-mount, en Batch baja desde S3. **Si nunca probaste el path S3 en local, lo descubrís recién en
> el primer `task batch:smoke`.**"

Es decir: emular S3 mueve el descubrimiento del fallo al peor momento posible —el primer despliegue—
en vez de al desarrollo.

La configuración S3 y el encabezado de arquitectura de `src/config.py` lo fijan:

> "Apunta SIEMPRE a un bucket S3 real (ADR-003: no usamos LocalStack). En local lo configurás vía
> `.env` (`S3_ARTIFACTS_BUCKET=<tu-bucket>`). En AWS Batch lo inyecta la job-def. El upload ocurre al
> final de `main.py` si el bucket esta configurado; `scripts/s3_sync.py` es defensivo: si S3 falla, el
> training termina OK igual y los artefactos quedan en disco local del container."

## Decisión

El entorno local usa **buckets S3 reales** con sufijo de cuenta, creados por
`task local:ensure-buckets`:

La implementación vigente (`scripts/ensure-s3-bucket.sh`) habilita **versioning**, cifrado y bloqueo
público también en el bucket sandbox. Esto permite ejercitar lineage por VersionId en local.

## Consecuencias

**Se gana:**

- El path de S3 —credenciales, permisos, nombres de bucket, serialización— se ejercita en cada
  corrida local. Los fallos de integración aparecen en tu máquina, no en el primer job de Batch.
- Coste despreciable: la guía estima el tramo local en **~$0.05/mes**, solo almacenamiento.

**Se pierde:**

- Hace falta una cuenta AWS y credenciales válidas para desarrollar. No hay modo offline.
- El `~/.aws` se monta `:ro` dentro de los contenedores; eso es una dependencia del host que hay que
  documentar en el onboarding.

**Mitigación:** `scripts/s3_sync.py` es deliberadamente **defensivo** — si S3 falla, el entrenamiento
termina OK y los artefactos quedan en el disco del contenedor. Un problema de red no te cuesta una
corrida de dos horas.

> **Enmienda 2026-08-11 — `scripts/s3_sync.py` ya no existe.** Se retiró junto con el servicio
> `reports` ([ADR-006](ADR-006-ruteo-alb-por-prefijos.md)): subía una copia **plana** de
> `artifacts/` y `reports/` a `s3://<bucket>/{artifacts,reports}/` que solo leía el nginx estático.
> Todo su contenido ya viajaba al mismo bucket como artifacts del run
> (`artifacts/<exp>/<run>/artifacts/{pipeline,hyperparameters,oof,champion,winner_dashboard}/`),
> que es lo que leen la API, la UI y `scripts/mlflow_reconcile.py`.
>
> **La decisión de esta ADR no cambia**: el backend sigue siendo S3 real, sin LocalStack, y el
> upload lo hace ahora el cliente MLflow. La mitigación tampoco: el trainer persiste el `.joblib` y
> el `.npz` **en disco antes** de tocar MLflow (`_run_outputs.persist_pipeline_and_oof_locally`), y
> los `log_artifact` van envueltos en el retry/tolerancia de `step_06_track/mlflow_registry.py`.

## Alternativas descartadas

| Alternativa | Por qué no |
|---|---|
| LocalStack | Emula la API pero no los permisos ni el comportamiento real; mueve el descubrimiento del fallo al primer deploy |
| MinIO | Mismo problema que LocalStack, más un servicio extra que mantener en el compose |
| Bind-mount en local y S3 en prod | Es exactamente la divergencia que el argumento de fidelidad busca evitar |

## Dónde vive en el código

- `src/config.py` — configuración S3 y contrato de backend
- `scripts/ensure-s3-bucket.sh` — creación idempotente del bucket
- `src/orchestration/_run_outputs.py::persist_pipeline_and_oof_locally` — persistencia local previa
  a MLflow (lo que antes cubría el comportamiento defensivo de `s3_sync.py`, ya retirado)
- `tasks/local.yml` — `local:ensure-buckets`
- `main.py::_hydrate_data_from_s3` — el path que Batch ejercita y que local también debe ejercitar
