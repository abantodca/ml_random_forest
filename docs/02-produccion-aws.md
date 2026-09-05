# Guía experta — Producción en AWS (Terraform, AWS Batch + ECS Fargate + MLflow)

## Alcance y recorrido

Esta guía construye un entorno **MLOps** con entrenamiento en AWS Batch, MLflow y Model Registry,
API FastAPI y UI React en ECS Fargate, PostgreSQL en RDS y artefactos en S3.
La metodología toma como referencia la guía DataOps: en cada etapa se indica qué necesitas,
qué archivo crear o ampliar, qué ejecutar y qué resultado comprobar antes de avanzar.
La arquitectura se mantiene propia de este proyecto; no se trasladan Airflow ni EMR a MLOps.

**Todo el código de despliegue se entrega aquí como copy-paste.** Auditar o editar este documento
no crea archivos en la raíz, infraestructura, Taskfiles ni workflows. El operador los materializa
solo cuando implementa cada paso. Los anexos conservan versiones de revisión; no son otra receta.

**Límite verificable:** esta edición corrige el orden y los contratos documentales; no acredita
un despliegue AWS. El camino histórico contiene controles productivos pendientes, identificados
en la matriz final. No declares producción aceptada hasta cerrar esos controles con evidencia.
El producto ML admitido es nowcasting: requiere disponer de las variables al inferir.

### Antes de ejecutar

1. Trabaja desde la raíz del proyecto. Completa primero el Taskfile y el smoke de `01-local.md`; la Parte 0 comprueba ese punto de partida.
2. Completa el smoke local y los checks antes de crear recursos de producción.
3. En #1.3 define el perfil de acceso; en #2.0 crea y valida el contexto AWS. No hagas `source`
   de un archivo que aún no has creado ni inventes outputs de recursos que todavía no existen.
4. No ejecutes una orden del mapa, de un ejemplo ni de un anexo. Ejecuta los bloques marcados
   como pasos operativos solo después de sus prerrequisitos.
5. Si un checkpoint falla, corrige esa etapa y repítelo. Un `apply` exitoso no demuestra
   entrenamiento, promoción, predicción ni recuperación.

### Mapa de avance y resultados

| Etapa | Entrada | Resultado que habilita continuar |
|---|---|---|
| [0 — Continuidad local](#parte-0--continuar-desde-el-taskfile-local) | Archivos de aplicación y Docker locales | Setup, datos, smoke local y checks preparados por etapas |
| [1 — Arquitectura](#parte-1--overview-del-lifecycle-y-stand-up) | Smoke local aprobado | Perfil de acceso y alcance de operación decididos |
| [2 — Contexto y bootstrap](#parte-2--bootstrap-irreversible) | Cuenta/región identificadas | Contexto cargado y backend privado/versionado comprobado |
| [3 — Contratos Terraform](#parte-3--modulos-terraform) | Backend disponible | Archivos de módulos completos, sin recursos aplicados aún |
| [4 — Despliegue incremental](#parte-4--apply-incremental--smoke-test) | Contratos completos | Storage → imágenes → servicios → Batch → smoke técnico |
| [5 — Métricas](#parte-5--patch-del-trainer-emitir-mape-a-cloudwatch) | Smoke técnico | Imagen revisada y telemetría del run identificable |
| [6 — CI/CD](#parte-6--cicd-con-github-actions) | Despliegue manual comprobado | Workflows y dependencias listos para validar un candidato |
| [7 — Modelo servido](#parte-7--promotion-gate-aliases-de-mlflow) | Candidato elegible, no smoke | Gate, aprobación, recarga y predicción comprobados |
| [8 — Operación y recuperación](#parte-8--runbook-operativo-extendido) | Modelo servido | Ensayo de recuperación y evidencia de continuidad |
| [9 — Costos](#parte-9--costos-detallados) | Inventario y mediciones | Presupuesto y política de encendido definidos |
| [10 — Aceptación](#parte-10--aseguramiento-mlops-y-hardening-mínimo) | Evidencia de todas las etapas | Seguridad, ML, serving y recuperación aceptados |
| [11 — Incidentes](#parte-11--troubleshooting-catalogo) y [12 — referencias](#parte-12--apendices) | Consulta según el síntoma | Diagnóstico; no agregan una ruta alternativa |

Las Partes 8–10 incluyen comprobaciones obligatorias para cerrar producción. Las acciones de
apagado o destrucción son condicionales al objetivo operativo; no son pasos del primer stand-up.

## Cómo leer esta guía

### Acciones de cada bloque

| Rótulo | Qué haces exactamente |
|---|---|
| 📝 CREAR/COPIAR | Crea el archivo indicado con el bloque completo; si existe por una etapa previa, no lo sobrescribas |
| ➕ AGREGAR | Incorpora el bloque en la clave o archivo indicado, conservando lo anterior |
| ♻️ REEMPLAZAR | Sustituye únicamente el bloque identificado |
| ▶️ EJECUTAR — terminal local | Ejecuta desde la raíz con el contexto de la etapa cargado |
| ✅ VALIDAR | Comprueba el resultado descrito; si falla, no avances |
| ℹ️ REFERENCIA | Explica una operación o conserva historia; no se copia ni ejecuta en el recorrido |

En Terraform, agregar un `module` al `main.tf` raíz no reemplaza módulos anteriores. Publica
sus outputs antes de consumirlos. Durante la Parte 3 se construye el grafo de archivos; la
Parte 4 aplica el grafo por olas. Validar el formato de un módulo aislado no prueba ese grafo.


**Cada bloque dice dónde corre — ejecutá cada uno donde dice, no donde te quede cómodo.** `[LOCAL]`
es tu máquina, parada en la raíz del repo, con tus credenciales AWS. `[AWS]` es un recurso gestionado
(una task de ECS, un job de Batch), que se toca por CLI o consola. `[CI]` corre dentro de GitHub
Actions con el rol asumido por OIDC — **no lo copies a tu terminal**: probado en local no demuestra
nada de lo que ese bloque valida. La distinción no es cosmética: `[LOCAL]` prueba que el recurso
**existe**; `[CI]` prueba que el **rol de OIDC** tiene los permisos, que es un fallo completamente
distinto y se diagnostica distinto.

**Terraform administra los recursos declarados.** La guía contiene los archivos de `infra/` que el operador crea por etapas; las tareas se agregan antes de utilizarlas. Si editás algo por consola, el próximo `apply` revierte
el cambio en silencio, y a los tres meses nadie sabe por qué el security group tiene esa regla. Si
algo ya lo creaste a mano y querés pasarlo a Terraform, corré `terraform import` **antes** del
siguiente apply.

**Seguí el orden de las Partes: son las dependencias reales, no un índice.** El bootstrap (Parte 2)
es irreversible y va primero porque crea el bucket del state; los módulos (Parte 3) se aplican en
olas (Parte 4) porque el grafo tiene puntos donde conviene frenar y verificar antes de seguir.
Saltarse el orden funciona hasta que falla, y cuando falla el error no señala la causa.

**No rediscutas las decisiones ya tomadas mientras seguís esta guía.** Están ratificadas en
[`docs/adr/`](adr/) y en el contrato local de
[`docs/01-local.md` Capítulo 2](01-local.md#capítulo-2--qué-demuestra-el-entorno-local). Cambiar alguna implica un
ADR previo y reescribir las secciones afectadas — no un parche local.

> **Estado real del repo, para que no busques archivos que no existen — ni asumas que ya están.**
> Nada de lo que esta guía construye está versionado: **lo creás vos, pegando los bloques de este
> documento.** No existen en el repo:
>
> | Ruta | Estado | Qué hacés vos |
> |---|---|---|
> | `infra/` (`envs/prod` + 11 módulos + `_shared/` + `lambdas/`) | **por crear** | **Escribirlo**, bloque por bloque, en la Parte 3 |
> | `tasks/` (`infra.yml`, `ecr.yml`, `batch.yml`, `ops.yml` + `lib/`) | **por crear** | **Pegarlo** de #4.1.3-4.1.7 (y `local.yml` de [`01-local.md` #4.6.2](01-local.md)) según el momento de uso; `task --list` funciona desde local #4.6.1.1 |
> | `.github/workflows/{deploy,training,destroy}.yml` | **por crear** | **Pegarlo** en la Parte 6 |
> | `tests/` | **existe en el proyecto** | Conservar la suite local; `task check` se agrega en local #4.6.1.6 |
>
> Lo que **sí** existe y no tenés que tocar: el código del trainer (`src/`, `main.py`), la API
> (`api/`), la UI (`ui-react/`), los Dockerfiles, `scripts/`, y
> los ADR en [`docs/adr/`](adr/). El módulo `infra/modules/cicd/` que vas a escribir viene con
> `enable_cicd = false` por defecto: el stand-up completo corre sin él, así que **no lo habilites**
> hasta la Parte 6.
>
> Corolario importante: como `infra/` no vive en el repo, un `terraform validate` normal **no
> comprueba el HCL de esta guía** — el documento sería inverificable por construcción y divergiría
> del código con el tiempo. Por eso existe `task infra:validate-docs` (#4.1.3): reconstruye el árbol
> desde los bloques de la Parte 3 con `scripts/extract_infra_from_docs.py` y lo valida. **Corrélo
> solo si editás un bloque HCL de esta guía**; en el camino normal no hace falta, porque ya corre en
> CI (#6.3) en cada push y PR, sin credenciales AWS.

> [!IMPORTANT]
> **Gate de entrada: no empieces el Tramo II sin haber pasado el smoke local del Capítulo 4**
> (`task train VARIETIES=POP TUNING=smoke` exitoso, MLflow UI mostrando el run, joblib del champion
> en `artifacts/`). Si el smoke local rompe, AWS sólo va a amplificar el problema y vas a pagar
> minutos de Batch para debuggear algo que es más rápido en Docker.

**Qué hacés en cada Parte** (leer / ejecutar / consultar — en este orden):

| Parte | Qué hacés | Detalle |
|---|---|---|
| **1** | **Leer** (~10 min) | Los 4 modos de lifecycle. En la primera pasada solo aplica STAND-UP; TEAR-DOWN/REBUILD/DESTROY **no los ejecutes ahora** |
| **2** | **Ejecutar una sola vez por cuenta AWS** | Bootstrap del backend + OIDC. **Irreversible**: leé la Parte entera antes de correr el primer comando |
| **3** | **Escribir** los 11 módulos Terraform + `_shared/` (copy-paste) | Incluye `api` + `ui` (Capa 4.5). Solo escribís archivos: **no se aplica nada todavía** |
| **4** | **Ejecutar**: pegar `tasks/`, apply incremental en olas, smoke en AWS | Es el único punto donde la infra se crea de verdad |
| **5-7** | **Ejecutar** | Patch del trainer (métricas), CI/CD, promotion gate |
| **8-10** | **Completar la aceptación** | Recuperación, presupuesto y controles de producción; apagado/destrucción solo si corresponde |
| **11-12** | **Consultar** | Troubleshooting y referencias |

---

### Criterio de cierre de esta guía

La ruta vigente es incremental: crear solo el archivo indicado, agregar los bloques señalados,
validar el checkpoint y continuar. El código de producción se materializa cuando ejecutes la
guía. Los anexos históricos conservan antecedentes y propuestas; no se copian sobre la ruta
vigente ni sustituyen sus versiones corregidas.

La revisión documental comprueba sintaxis y referencias, integración de los Taskfiles,
contratos de error y freeze de artifacts. Los casilleros de AWS, autenticación real, calidad,
serving, notificaciones y restauración son pruebas **que ejecutarás al implementar**, no
resultados atribuidos a esta edición del documento. Su evidencia se registra en #10.8.

**Validación documental de esta revisión (2026-09-05):** Terraform extraído en un entorno
temporal: válido, sin errores ni advertencias; tres planes con proveedores simulados aprobados
(primer bootstrap, activación pública y rechazo de release incompleto); 30 bloques YAML y catálogo incremental de
75 tareas sin referencias de tareas ausentes; 98 bloques Bash con sintaxis válida; 15 archivos
Python documentados con lint correcto. Pasaron 25 pruebas de contratos de admisión/backup/
scheduler y un ensayo local de freeze con MLflow 3.12 (modelo, reportes, métricas, alias intacto
y rechazo de alteraciones). Los 282 archivos de aplicación/configuración comparados permanecen
idénticos; no se materializaron `infra/`, `tasks/`, `.github/` ni `Taskfile.yml` en el proyecto.

## Parte 0 — Continuar desde el Taskfile local

La base se crea y amplía en [la guía local, #4.6.1](01-local.md#461-base-y-ampliaciones-locales).
Completa allí helpers, Docker, setup, datos, smoke verificado y checks. No copies un segundo
Taskfile ni reemplaces el que ya funciona. Esta guía incorpora únicamente las etapas AWS.

EJECUTAR antes de comenzar, usando el Taskfile construido en local:

```bash
task --list
task check
task status
```

Conserva la evidencia de `task local:smoke` del tramo anterior. Si cambió el código o el dataset,
repite el build/split que corresponda y `task local:smoke` antes de continuar.

| Momento | Incorporación | Acción |
|---|---|---|
| Guía local #4.6.1 | Base, Docker, datos, entrenamiento y checks | Ya incorporados |
| Guía local #4.6.2 | `tasks/local.yml` | Opcional; no depende de producción |
| #4.1.3 y #4.1.6 | Infraestructura y lifecycle | CREAR módulos y AGREGAR includes |
| #4.4 | Publicar imágenes ECR | CREAR módulo ECR y AGREGAR include |
| #4.6 | Entrenar en Batch | CREAR módulo Batch y AGREGAR include |
| #4.6.4 | Atajos y menú | AGREGAR después de completar Batch |

`version`, `dotenv`, `vars`, `env`, `includes` y `tasks` aparecen una sola vez al nivel raíz.
AGREGAR conserva las entradas previas; REEMPLAZAR afecta solo la tarea indicada.
Guarda cada módulo antes de declarar su include. Comprueba `task --list` después de cada paso.
`task local:smoke` permanece local aunque más adelante se incorpore el atajo AWS `smoke`.

El verificador compartido `scripts/verify_training_run.py` también se crea en
[local #4.6.3](01-local.md#463-helpers--crear-antes-de-task-setup-y-task-build), antes del build.
No depende de recuperar código de los anexos históricos.

## Parte 1 — Overview del lifecycle y stand-up

> **En esta Parte: LEER, ~10 min. No ejecutás ningún comando.**
> **Salís con**: saber cuál de los 4 modos estás por hacer (spoiler: STAND-UP) y qué NO tocar.

El recorrido tiene cuatro modos; el primero es el que ejecutarás al implementar la guía:

| Modo | Resultado | Continuación |
|---|---|---|
| STAND-UP | Infraestructura, identidades, release, smoke y candidato revisado | Partes 2–7 |
| PAUSA CON BACKUP (`teardown`) | Admisión cerrada, snapshot y cómputo detenido; recursos retenidos | #8.5 |
| VUELTA (`rebuild`) | Arranque verificado de los recursos conservados | #8.6 |
| RETIRO DEFINITIVO | Inventario de retención y plan de destrucción revisados | #8.7 |

La pausa conserva red, almacenamiento, identidades y state; esos recursos siguen teniendo
costo. No equivale a destruir toda la infraestructura. Los números históricos de #9 se
recalculan para este perfil antes de comprometer presupuesto.

> **Hacés STAND-UP (#1.1) y nada más.** Es el único modo que aplica sin nada construido.
> Los otros 3 (TEAR-DOWN / REBUILD / DESTROY) son operaciones del runbook, viven en #8.5-#8.7 y
> **no los ejecutes en la primera pasada**.
>
> **Regla de oro**: tear-down + rebuild es reversible; **destroy NO** (perdés state, modelos del
> Registry y snapshots del RDS si no los exportaste). Destruí solo cuando estés seguro.

### 1.1 STAND-UP — primera vez, de cero a produccion

**Cuándo**: la primera vez que desplegás, o tras un **DESTROY**. Es lo que vas a hacer ahora.

#### Camino completo

```
Capítulo 3 (prereqs validados)
       │
       ▼
Parte 2 (bootstrap: S3 backend + OIDC; lock nativo S3) — 15 min, IRREVERSIBLE
       │
       ▼
Parte 3 (escribir modulos Terraform) — 30-60 min (copy-paste)
       │
       ▼
Parte 4.1 (tasks/*.yml + lib: el Taskfile queda local+AWS) — 10 min (copy-paste)
       │
       ▼
Parte 4.2 (verificación sintáctica `task infra:validate`) — 10 s
       │
       ▼
Parte 4.3 (apply storage solo: ECR + buckets) — 5 min
       │
       ▼
Parte 4.4 (build + push 4 imagenes a ECR) — 20-30 min (primera vez)
       │
       ▼
Parte 4.5 (apply full: network + RDS + Fargate [MLflow/API/UI] + Batch + Lambdas + ...) — 15-25 min
       │
       ▼
Parte 4.6 (smoke test: 1 job de Batch end-to-end) — 15-20 min
       │
       ▼
Parte 5 (patch trainer + re-push) — 10 min
       │
       ▼
Parte 6 (CI/CD GitHub Actions) — 30 min
       │
       ▼
Parte 7 (promotion gate) — 20 min
       │
       ▼
OPERATING (~$27/mes según el escenario de referencia de la Parte 9)
```

**Tiempo total realista**: 2-3 horas la primera vez, con los prereqs (0.3) OK y la imagen Docker del
trainer ya probada en local (0.3.5).

#### Lo que NO hacés en el stand-up

- **TLS y autenticación**: no van en este camino. Son obligatorios **antes** de exponer el ALB a
  Internet → Parte 10. Multi-AZ, WAF, KMS-CMK y DR cross-region quedan como decisión tuya según
  criticidad.
- **Workflows extras** (cleanup, drift detection): no los escribas; son hardening futuro.
- **Promotion gate**: sí se hace (Parte 7). No lo saltes ni siquiera con el primer modelo: también
  tiene que recibir el alias `@champion`. En un entorno personal el approval lo das vos mismo.

### 1.2 Otros modos (TEAR-DOWN / REBUILD / DESTROY)

**Saltá esta sección en la primera pasada** — estos modos suponen el sistema ya construido. Volvé
cuando estés operando. Están documentados en la Parte 8:

- **#8.5 — TEAR-DOWN**: pausa con backup preservando state, datos y recursos retenidos (costo según #9
  hibernado — NAT liberado vía `enable_nat=false` —, reversible con rebuild).
  El RDS se **destruye** tomando un backup verificado antes; S3 (artifacts) intacto.
  Es el modo del ciclo recurrente de prender/apagar (#8.2.0).
- **#8.6 — REBUILD**: volver despues de un tear-down. **Restaura el RDS desde
  el ultimo backup** (Model Registry + tabla `forecasts`); cambia el ALB DNS.
  `task deploy` restaura igual: comparten el mismo resolver (#8.5).
- **#8.8 — VERIFICAR LIMPIO**: `task infra:verify-clean` tras cualquier
  destroy/nuke — `terraform destroy` deja residuos fuera del state.
- **#8.7 — DESTROY**: eliminar TODO de la cuenta AWS. Respalda el RDS solo,
  pero **vacía los buckets de S3**: los artifacts no vuelven. Requiere archivar
  a mano lo que quieras conservar. No es el modo para ahorrar — para eso,
  tear-down.

La matriz cruzada de costos entre modos (stand-up vs tear-down vs destroy)
esta en #9.3.

---

### 1.3 Decidir el acceso antes de crear infraestructura

**Entrada:** alcance del servicio y personas que accederán. **Salida:** perfil documentado y
condición de apertura acordada. El camino HTTP histórico solo es un laboratorio restringido.
Para producción, HTTPS y autenticación de UI, API, MLflow y artefactos son condiciones de entrada
al primer acceso; no una mejora que se deja para después de publicar el ALB.

Antes de #4.5.2 comprueba que los bloques del perfil elegido implementan esos controles. Si aún
faltan los bloques TLS/auth o su prueba, ese paso está bloqueado para producción expuesta.
La lista de controles de #10.2 no sustituye su implementación. Las discrepancias de esa
implementación se conservan en el anexo de revisión y la matriz final.

**Checkpoint:** cuenta, región, dominio/acceso, responsables y criterio de aceptación definidos.
No avances con una apertura pública implícita. Las estimaciones históricas de costo se revisan
contra el inventario real en #9, no se toman como presupuesto garantizado.

### 1.4 Contrato de producto y datos antes de dimensionar AWS

**Objetivo:** servir nowcasting de productividad por variedad, con variables disponibles en el
instante de decisión. No se transforma en pronóstico ex-ante por desplegarlo en AWS.
El responsable de negocio define momento de decisión, unidad, costo de error y población;
Data Science verifica disponibilidad de cada variable y validez del protocolo temporal.

| Campo del contrato | Cómo se fija antes de entrenar | Qué bloquea el avance |
|---|---|---|
| Target | `KG/JR_H` en el modelo; métricas de negocio `KG/JR` cuando el export aplica la conversión | Comparar números con distinta unidad o conversión |
| Población | Variedad, fundos, formatos y temporadas incluidos | Extrapolar resultados POP a otra variedad |
| Instante de decisión | Timestamp de predicción y timestamp de disponibilidad por feature | Usar producción final o variables corregidas después de ese instante |
| Clave de observación | Clave de negocio documentada; fecha no se asume única | Duplicados cruzando train/test o etiquetas emparejadas por posición |
| Etiqueta | Fuente, demora y política de correcciones de la productividad observada | Evaluar filas todavía sin etiqueta como error cero |
| Features | Lista efectiva de `RAW_FEATURE_COLUMNS`, tipos, unidades, missing y categorías | Columnas nuevas implícitas, identificadores con información futura |
| Exclusiones | `KG/JR`, `H-EF` y otras derivadas del target no entran al modelo | Fuga algebraica o temporal |
| Entrada reproducible | Bucket, key, VersionId, SHA-256, tamaño, máximo timestamp | Sobrescribir una key y comparar corridas como si fuera el mismo dataset |
| Uso permitido | Nowcasting, revisión humana y ámbito medido | Presentar incertidumbre como garantía o extrapolar a escenarios no evaluados |

**Checkpoint:** el owner de datos y el responsable de producto aprueban este contrato antes de
#4.6. Versiona la decisión junto al release; los datos y credenciales permanecen fuera de Git.
Las identidades, alias y prefijos de métricas se derivan de `PROJECT`; no uses `ml-training`
como constante cuando el proyecto tenga otro nombre.


## Parte 2 — Bootstrap irreversible

> **En esta Parte: EJECUTAR, ~15 min. Una sola vez por cuenta + región.**
> **Hacés 3 cosas**: (1) crear el bucket del tfstate, (2) crear el OIDC provider de GitHub,
> (3) commitear los dos scripts.
> **Antes de correr el primer comando**: `source scripts/prod.env` y leé el aviso de #2.3 — el
> bucket del tfstate es la base de toda la infra y borrarlo a mano rompe Terraform entero.
> **Si ya bootstrapeaste esta cuenta**: saltá a la Parte 3; solo verificá con #2.4.

### 2.0 Crear el contexto antes del primer comando AWS

**Entrada:** AWS CLI instalado, sesión del perfil disponible y cuenta/región elegidas.
**Decisiones humanas:** reemplaza `CAMBIAR_CUENTA_12_DIGITOS`, `default`, `us-east-1` y
`ml-training` por la cuenta, perfil, región y prefijo acordados. Usa el mismo prefijo/región
en Terraform. El Account ID es identificación, no una credencial.

📝 **CREAR/COPIAR `scripts/ensure-env.sh`:** deriva nombres; no lee secretos ni escribe `.env`.

```bash
#!/usr/bin/env bash
: "${PROJECT:?Carga primero scripts/prod.env}"
: "${ACCOUNT_SUFFIX:?Falta la identidad AWS validada}"
export DATA_BUCKET="${PROJECT}-data-${ACCOUNT_SUFFIX}"
export ARTIFACTS_BUCKET="${PROJECT}-artifacts-${ACCOUNT_SUFFIX}"
```

📝 **CREAR/COPIAR `scripts/prod.env`:** se carga con `source`; no contiene access keys.

```bash
export AWS_PROFILE="default"
export AWS_DEFAULT_REGION="us-east-1"
export AWS_REGION="$AWS_DEFAULT_REGION"
export REGION="$AWS_DEFAULT_REGION"
export PROJECT="ml-training"
export EXPECTED_ACCOUNT_ID="CAMBIAR_CUENTA_12_DIGITOS"

if [[ ! "$EXPECTED_ACCOUNT_ID" =~ ^[0-9]{12}$ ]]; then
  echo "Configura EXPECTED_ACCOUNT_ID con la cuenta acordada antes de continuar" >&2
  return 1
fi
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text) || return 1
if [[ "$ACCOUNT_ID" != "$EXPECTED_ACCOUNT_ID" ]]; then
  unset ACCOUNT_ID ACCOUNT_SUFFIX DATA_BUCKET ARTIFACTS_BUCKET
  echo "La sesión no pertenece a la cuenta acordada" >&2
  return 1
fi
export ACCOUNT_ID
export ACCOUNT_SUFFIX="${ACCOUNT_ID: -7}"
source "$(dirname "${BASH_SOURCE[0]}")/ensure-env.sh" || return 1
```

▶️ **EJECUTAR y VALIDAR — terminal local:**

```bash
bash -n scripts/ensure-env.sh scripts/prod.env
source scripts/prod.env
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
printf 'Proyecto=%s Región=%s Cuenta=%s\n' "$PROJECT" "$AWS_REGION" "$ACCOUNT_ID"
```

**Resultado:** cuenta y rol esperados, región/prefijo acordados y ningún error al cargar el
contexto. Si falla el login o la cuenta, corrige el perfil y repite antes del bootstrap.
En cada terminal nueva vuelve a cargar `source scripts/prod.env`. Los nombres derivados no
prueban que los buckets existan: el backend se verifica en #2.4 y los recursos en #4.
La `.env` de Docker local se prepara con `task setup`; estos helpers no la reemplazan.

### 2.1 Por que el bootstrap es a mano

*(Solo lectura — el porqué. Si no te interesa, saltá a #2.2.)*

Terraform necesita un backend remoto (S3 con locking), pero **el backend no se puede crear con el
mismo Terraform que lo usa** (chicken-and-egg). Por eso hay un script bash de <40 líneas, que corre
una vez y no está versionado en Terraform. Las alternativas (backend local + `state push`, o un seed
stack de CloudFormation) son más frágiles o suman otra herramienta. El riesgo de "perdés el state"
se mitiga con versioning del bucket, que #2.4 verifica.

Lo mismo aplica al **OIDC provider** de GitHub (#2.5): si lo creara Terraform, un `destroy` lo
borraría y el siguiente GitHub Actions fallaría.

Desde Terraform 1.10 el lock es un objeto `<key>.tflock` en el mismo bucket (`use_lockfile=true`):
**no se crea tabla DynamoDB**. Si venís de un stack viejo con `ml-training-tflock` huérfana,
borrala: `aws dynamodb delete-table --table-name ml-training-tflock --region us-east-1`.

### 2.2 Script de bootstrap (bash)

**Creá `infra/bootstrap.sh`** con el contenido de abajo. Si ya existe (este repo lo trae), compará
con `diff` antes de sobreescribir.

> **Convención de copy-paste, vale para toda la guía**: cada bloque de código va precedido del path
> destino. Creá el archivo en ese path (editor o `cat > path <<'EOF' … EOF`) y pegá el bloque
> completo. **No mezcles bloques de archivos distintos en un mismo archivo.**

<details>
<summary><strong>Equivalente en AWS Console</strong> — qué hace el script, click a click (opcional, no lo hagas a mano)</summary>

| Paso del script | Servicio AWS | Que estarias haciendo en Console |
|---|---|---|
| 1) `s3api create-bucket` | **S3** | `S3 > Create bucket` con nombre `ml-training-tfstate-<sufijo>` en `us-east-1`. Es donde Terraform va a guardar el archivo `.tfstate` (el "mapa" de que recursos AWS pertenecen a esta infra) **y** el lock file `<key>.tflock` (objeto efimero que Terraform crea/borra en cada apply para evitar applies concurrentes). |
| 2) `put-bucket-versioning` | **S3** | Dentro del bucket → `Properties > Bucket Versioning > Enable`. Guarda cada cambio del `.tfstate` como version nueva — si un `terraform apply` rompe el state, podes restaurar la version anterior. |
| 3) `put-bucket-encryption` + `put-public-access-block` | **S3** | `Properties > Default encryption > AES-256` y `Permissions > Block public access > All ON`. El state file tiene secrets en plano (passwords RDS, etc.); cifrarlo y bloquear acceso publico es mandatorio. |
| 4) `create-service-linked-role` (x3) | **IAM** | NO hay wizard "Create role" para esto — las **Service Linked Roles (SLR)** son especiales. En Console aparecen en `IAM > Roles` ya creadas (`AWSServiceRoleForEC2Spot`, `AWSServiceRoleForECS`, `AWSServiceRoleForBatch`) cuando AWS las genera **automaticamente** al primer uso del servicio. El script las pre-crea via API (`iam:CreateServiceLinkedRole`) para que el primer `terraform apply` (que las asume implicitamente al lanzar Spot/ECS/Batch) no falle con `role does not exist yet`. |

**Por qué no lo hacés desde Console**: estos recursos sostienen a Terraform mismo. Creados a mano y
borrados sin querer, perdés el state entero y Terraform ya no sabe qué recursos le pertenecen (los
huerfaniza: los seguís pagando sin poder destruirlos). El script es idempotente y deja audit trail.

</details>

```bash
#!/usr/bin/env bash

set -euo pipefail

PROJECT="${PROJECT:-ml-training}"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
ACCOUNT_SUFFIX="${ACCOUNT_SUFFIX:-$(bash scripts/aws-suffix.sh)}"
TFSTATE_BUCKET="${PROJECT}-tfstate-${ACCOUNT_SUFFIX}"

bash scripts/ensure-s3-bucket.sh "$TFSTATE_BUCKET" "$REGION"

aws iam create-service-linked-role --aws-service-name spot.amazonaws.com   2>/dev/null || true
aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com    2>/dev/null || true
aws iam create-service-linked-role --aws-service-name batch.amazonaws.com  2>/dev/null || true

echo "==> BOOTSTRAP COMPLETADO"
echo "    bucket=$TFSTATE_BUCKET  region=$REGION  (lock: nativo S3 via use_lockfile)"
```

> **Por qué reusa `scripts/ensure-s3-bucket.sh`**: ese helper ya encapsula
> creación + hardening (versioning + AES256 + public-access-block) y lo usa
> `tasks/local.yml` para `data`/`artifacts`; duplicar la lógica inline divergiría
> con el tiempo. Igual con el sufijo: `scripts/aws-suffix.sh` es la fuente única
> (POSIX `${acct#?????}` ⇒ últimos 7 chars), evitando que bootstrap calcule `-6`
> y el resto `-7`.

> **Gotcha #2.2**: `bash -n infra/bootstrap.sh` valida sintaxis sin tocar AWS (atrapa heredocs rotos `<<EOF` sin cierre o `$` sin escapar). Commit: `chore(infra): bootstrap script para S3 tfstate (lock nativo)`.

### 2.3 Ejecutar UNA vez

> [!IMPORTANT]
> **Corré esto una sola vez por cuenta + región.** Re-ejecutarlo es seguro (es idempotente).
> Lo que **nunca** hacés es borrar el bucket `tfstate` a mano: guarda el state de TODA la infra, y
> sin él el próximo `terraform plan` ve todo como "a crear" aunque ya exista. Se borra solo en
> `task nuke` (#8.7).

```bash
cd "$(git rev-parse --show-toplevel)"   # raiz del repo, sea cual sea tu ruta

mkdir -p infra

ls -la infra/bootstrap.sh

chmod +x infra/bootstrap.sh
bash infra/bootstrap.sh
```

> **Por que `bash` y no `task`**: en el stand-up de cero todavia no existe `tasks/infra.yml`
> (#4.1.3). Ya pegado, este paso es `task infra:bootstrap` — la via para re-bootstrapear tras un `nuke`.

Salida esperada (el script es silencioso; solo imprime el resumen final):

```
==> BOOTSTRAP COMPLETADO
    bucket=ml-training-tfstate-789012  region=us-east-1  (lock: nativo S3 via use_lockfile)
```

Si NO ves esa línea final, algún comando `aws` falló en silencio: repetí con
`bash -x infra/bootstrap.sh` para ver dónde. Re-ejecutar es seguro (idempotente): dice
"Ya existe. Skip create." donde el recurso ya está.

> **Gotcha #2.3**: si ya corriste bootstrap antes y el bucket tfstate existe con nombre distinto (account-id o region distinta), el script es idempotente PERO no detecta drift de nombre — vas a terminar con **dos buckets tfstate**. Revisar con `aws s3 ls | grep tfstate` antes de re-correr.

### 2.4 Verificacion post-bootstrap (3 checks)

**Corré los 3 checks.** Esperado: `Enabled`, `AES256`, `True`. Si los tres dan eso, el bootstrap
está OK y seguís. Si alguno falla, la causa más común es región equivocada (creaste en `us-east-1` y
consultás con un perfil cuyo default es otra).

```bash
export PROJECT="ml-training"
export ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export ACCOUNT_SUFFIX="${ACCOUNT_ID: -7}"
TFSTATE_BUCKET="${PROJECT}-tfstate-${ACCOUNT_SUFFIX}"

aws s3api get-bucket-versioning --bucket "$TFSTATE_BUCKET" --query Status --output text

aws s3api get-bucket-encryption --bucket "$TFSTATE_BUCKET" \
    --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm' \
    --output text

aws s3api get-public-access-block --bucket "$TFSTATE_BUCKET" \
    --query 'PublicAccessBlockConfiguration.BlockPublicAcls' --output text
```

> **No busques un "check 4" de DynamoDB**: ya no hay tabla de locks. El lock es un objeto efímero
> `envs/prod/terraform.tfstate.tflock` en el mismo bucket. Si un apply aborta de golpe puede quedar
> huérfano: lo liberás con `task infra:force-unlock LOCK_ID=<id>`.

### 2.5 OIDC provider para GitHub Actions (pre-Terraform)

**Creá `infra/bootstrap-oidc.sh` y ejecutalo una vez.** Va acá y no en Terraform por el mismo motivo
que #2.1: los IAM roles del módulo `cicd` confían en este provider, así que tiene que existir antes.

> **Si tu cuenta ya tiene el provider** (otro repo lo creó): **no lo recrees ni lo borres.** AWS
> permite uno solo por URL en toda la cuenta. Verificá con el check de abajo y seguí — lo que limita
> qué repo puede asumir qué rol es el claim `sub:` del trust policy (#3.11.2), no el provider.

<details>
<summary><strong>Qué es el OIDC provider y su equivalente en Console</strong> (opcional)</summary>

Es el puente de confianza entre GitHub Actions y tu cuenta AWS. Cuando un workflow corre, GitHub
emite un **JWT firmado** que dice "este job corre en el repo X, branch Y". El provider le dice a
AWS: "confío en los JWT firmados por `token.actions.githubusercontent.com`". Después, los roles del
módulo `cicd` (#3.11) declaran en su trust policy qué repo y branch aceptan. Resultado: GHA hace
`aws ecr push` **sin Access Key ni Secret Key guardados como secret**.

En Console sería `IAM > Identity providers > Add provider` → type **OpenID Connect**, URL
`https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`, thumbprint
`6938fd4d98bab03faadb97b34396831e3780aea1`. Desde mediados de 2023 AWS valida el certificado de
GitHub contra una CA pinneada, así que el thumbprint es un campo vestigial: la API lo exige pero no
lo usa. Si algún día lo rechaza, sirve cualquier hex válido de 40 chars.

</details>

#### Script `infra/bootstrap-oidc.sh`

Si ya existe, compará con `diff` antes de sobreescribir:

```bash
#!/usr/bin/env bash
set -euo pipefail

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
PROVIDER="arn:aws:iam::${ACCOUNT}:oidc-provider/token.actions.githubusercontent.com"

if aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$PROVIDER" >/dev/null 2>&1; then
    echo "OIDC provider ya existe: $PROVIDER"
else
    aws iam create-open-id-connect-provider \
        --url "https://token.actions.githubusercontent.com" \
        --client-id-list "sts.amazonaws.com" \
        --thumbprint-list "6938fd4d98bab03faadb97b34396831e3780aea1" >/dev/null
    echo "OIDC provider creado: $PROVIDER"
fi
```

#### Ejecutar UNA vez

```bash
chmod +x infra/bootstrap-oidc.sh
bash infra/bootstrap-oidc.sh
```

> Con los taskfiles ya pegados: `task infra:bootstrap-oidc`.

#### Verificacion

Esperado: `token.actions.githubusercontent.com`.

```bash
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
aws iam get-open-id-connect-provider \
    --open-id-connect-provider-arn "arn:aws:iam::${ACCOUNT}:oidc-provider/token.actions.githubusercontent.com" \
    --query 'Url' --output text
```

> **Gotcha #2.5**: si AWS rotó el thumbprint hardcodeado, `create-open-id-connect-provider` falla con
> `InvalidInput`. Compará contra el thumbprint publicado en la doc oficial de AWS (OIDC + GHA).

### 2.6 Snapshot del estado bootstrapped (commit + tag)

**Commiteá y tageá los dos scripts.** El bootstrap es irreversible y no vive en Terraform: el tag es
tu punto de retorno.

```bash
git add infra/bootstrap.sh infra/bootstrap-oidc.sh
git commit -m "infra: bootstrap scripts para S3 tfstate (lock nativo) + OIDC provider"
git tag -a "infra/bootstrap-done" -m "Bootstrap ejecutado en cuenta $ACCOUNT_ID region $AWS_DEFAULT_REGION"
git push origin main --tags
```

A partir de este punto, **toda la infra es Terraform**. Los `.sh` del
bootstrap no se vuelven a tocar salvo que destruyas la cuenta entera
(#8.7).

---

## Parte 3 — Modulos Terraform

> **En esta Parte: ESCRIBIR archivos, 30-60 min de copy-paste. No se aplica nada en AWS.**
> **Bucle, sección por sección**: pegás el archivo en el path que dice el encabezado → corrés el
> `validate` del módulo (#3.1) → apendeás el `module "X"` al `main.tf`.
> **No hagas**: `terraform apply`. El primer apply es #4.3 y hasta entonces no gastás un peso.
> **Salís con**: `infra/` completo y validando sintácticamente.

<details>
<summary><strong>Por qué módulos y no un solo archivo</strong> (opcional)</summary>

Cada módulo es una caja con interface pública (`variables.tf` + `outputs.tf`). El
`envs/prod/main.tf` solo compone — no contiene `resource "aws_..."` directos. Eso te deja tocar
`modules/batch/` sin re-aplicar el resto, crear `envs/dev/` copiando `envs/prod/` y cambiando solo
`terraform.tfvars`, y hacer reviews donde el diff de un cambio chico es chico.

</details>

### 3.1 Layout — el arbol de archivos

Este es el árbol que vas a tener al terminar la Parte 3 (los `.sh` ya están desde la Parte 2). **Creá
el esqueleto vacío con el bloque de abajo** y después andá llenando archivo por archivo:

```
ml_training/
├── infra/
│   ├── bootstrap.sh                       # Parte 2.2
│   ├── bootstrap-oidc.sh                  # Parte 2.5
│   ├── envs/
│   │   └── prod/
│   │       ├── versions.tf                 # 3.2.1
│   │       ├── backend.tf                  # 3.2.2
│   │       ├── variables.tf                # 3.2.3
│   │       ├── terraform.tfvars            # 3.2.4 (gitignored)
│   │       ├── main.tf                     # 3.2.5
│   │       └── outputs.tf                  # 3.2.6
│   ├── modules/
│   │   ├── _shared/                        # 3.4.5 (trust policies JSON compartidos)
│   │   │   ├── README.md
│   │   │   ├── assume-ecs-tasks.json
│   │   │   ├── assume-lambda.json
│   │   │   ├── assume-ec2.json
│   │   │   ├── assume-batch-service.json
│   │   │   └── assume-github-oidc.json.tftpl
│   │   ├── network/                        # 3.3 (split: main.tf + security_groups.tf)
│   │   ├── storage/                        # 3.4
│   │   ├── mlflow/                         # 3.5 (split: main.tf + alb.tf + ecs.tf + iam.tf + rds.tf)
│   │   ├── api/                            # 3.12 (Capa 4.5 — FastAPI)
│   │   ├── ui/                             # 3.12 (Capa 4.5 — React + nginx)
│   │   ├── batch/                          # 3.7 (split: main.tf + iam.tf)
│   │   ├── monitoring/                     # 3.8
│   │   ├── lambdas/                        # 3.9 (split: dispatcher.tf + notifier.tf, sin main.tf)
│   │   ├── scheduler/                      # 3.10
│   │   ├── cicd/                           # 3.11
│   │   └── consumer-iam/                   # 3.11.5 (Patch 13.5 — rol OIDC repo consumer)
│   └── lambdas/                            # Codigo Python de las Lambdas
│       ├── dispatcher.py                   # 3.9.5
│       ├── notifier.py                     # 3.9.6
│       └── scheduler.py                    # 3.10.4
├── docker/
│   └── mlflow/Dockerfile                   # ya existe (custom MLflow)
├── (resto del proyecto: src/, main.py, Dockerfile, ...)
```

Crear el esqueleto vacio:

```bash
dirs=(
    "infra/envs/prod"
    "infra/modules/_shared"
    "infra/modules/network"
    "infra/modules/storage"
    "infra/modules/mlflow"
    "infra/modules/api"
    "infra/modules/ui"
    "infra/modules/batch"
    "infra/modules/monitoring"
    "infra/modules/lambdas"
    "infra/modules/scheduler"
    "infra/modules/cicd"
    "infra/modules/consumer-iam"
    "infra/lambdas"
)
for d in "${dirs[@]}"; do mkdir -p "$d"; done

find infra/ -type d
```

> **🔄 Repetí esto después de CADA módulo (#3.2-#3.11.5)** — es el bucle de toda la Parte 3:
>
> ```bash
> terraform -chdir=infra/modules/<mod> init -backend=false && \
>   terraform -chdir=infra/modules/<mod> validate
> # Esperado: "Success! The configuration is valid."
> ```
>
> Si falla con "Module not installed", repetí el `init`. Commit sugerido por módulo:
> `feat(infra/<mod>): <descripción>`.
>
> **`envs/prod` no se valida acá** (tiene backend remoto): eso va en #4.2 con
> `task infra:validate`. Los gotchas por módulo están al pie de cada subsección.

### 3.2 `envs/prod/` — la composicion

#### 3.2.1 `infra/envs/prod/versions.tf`

Locks de versiones — toda la guia esta probada con estas versiones. Si
las cambias, vas a tener que ajustar sintaxis (p.ej. `for_each` map en
v5 vs v4 del provider AWS).

📝 **CREAR/COPIAR `infra/envs/prod/versions.tf`**. Copia el bloque completo.

```hcl
terraform {
  required_version = ">= 1.10.0, < 2.0.0" # ≥1.10 obligatorio: el backend usa use_lockfile=true (ignorado en silencio en 1.6–1.9)

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "Terraform"
      Env       = "prod"
    }
  }
}
```

#### 3.2.2 `infra/envs/prod/backend.tf`

📝 **CREAR/COPIAR `infra/envs/prod/backend.tf`**. Copia el bloque completo.

```hcl
terraform {
  backend "s3" {
    encrypt = true
  }
}
```

Como se usa (referencia — **NO correr a mano**): este es el patrón que
inyecta la task `infra:_init` (`tasks/infra.yml`) automáticamente cada vez
que disparás `task infra:plan`/`apply`/`validate`. Se muestra acá solo para
entender de dónde salen los 4 valores. En producción, el único comando
manual es `task infra:apply` (Parte 4.3 en adelante).

```bash
BUCKET="${PROJECT}-tfstate-${ACCOUNT_SUFFIX}"
terraform init \
    -backend-config="bucket=${BUCKET}" \
    -backend-config="key=envs/prod/terraform.tfstate" \
    -backend-config="region=${AWS_DEFAULT_REGION}" \
    -backend-config="use_lockfile=true"
```

> **Nota — `use_lockfile=true`**: reemplaza al deprecado
> `-backend-config="dynamodb_table=${PROJECT}-tflock"`. Requiere Terraform
> >= 1.10. El lock se materializa como objeto `envs/prod/terraform.tfstate.tflock`
> en el mismo bucket — un PUT con header `If-None-Match: *` (preconditions
> nativas de S3) que falla si otro apply ya tiene el lock. Sin DynamoDB.

#### 3.2.3 `infra/envs/prod/variables.tf`

📝 **CREAR/COPIAR `infra/envs/prod/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" {
  description = "Slug del proyecto (prefijo de todos los recursos)."
  type        = string
  default     = "ml-training"
}

variable "region" {
  description = "Region AWS para todo el deployment."
  type        = string
  default     = "us-east-1"
}

variable "vpc_cidr" {
  description = "CIDR de la VPC. /16 da espacio para 65k IPs."
  type        = string
  default     = "10.20.0.0/16"
}

variable "alert_email" {
  description = "Email que recibe notificaciones SNS (job FAILED, MAPE high)."
  type        = string
}

variable "enable_consumer_iam" {
  description = "Habilitar únicamente con identidad OIDC y alcance del consumidor revisados."
  type        = bool
  default     = false
}

variable "enable_cicd" {
  description = "Activa CI/CD (OIDC + module.cicd). Default false: el stand-up completo corre sin bootstrap-oidc.sh ni github_org/repo. Poner true tras #2.5 + re-apply."
  type        = bool
  default     = false
}

variable "github_org" {
  description = "Organizacion / usuario GitHub que aloja el repo (para OIDC trust). Solo requerido con enable_cicd=true."
  type        = string
  default     = ""
}

variable "github_repo" {
  description = "Nombre del repo (sin la org). Para trust policy OIDC. Solo requerido con enable_cicd=true."
  type        = string
  default     = ""
}

variable "enable_nat" {
  description = "Gate del NAT gateway + EIP + ruta privada default (modulo network). Default true. `task teardown` lo pone en false para LIBERAR el NAT (~$33/mes idle) preservando VPC/subnets/SGs; rebuild/deploy lo recrean."
  type        = bool
  default     = true
}

variable "rds_deletion_protection" {
  description = "deletion_protection del RDS MLflow. Default true (protectivo). teardown/destroy lo levantan via AWS CLI antes del destroy."
  type        = bool
  default     = true
}

variable "rds_skip_final_snapshot" {
  description = "skip_final_snapshot del RDS MLflow. Default false (protectivo: un destroy a mano igual deja copia). teardown/destroy lo pasan en TRUE porque ya tomaron un backup verificado ANTES del destroy (ensure_backup, #8.5) y el final_snapshot seria un duplicado de ~8 min."
  type        = bool
  default     = false
}

variable "rds_final_snapshot_identifier" {
  description = "Identificador del snapshot final del RDS (solo si rds_skip_final_snapshot=false). Red de seguridad para destroys manuales; las tareas del repo no lo usan (respaldan antes). Vacio = <project>-mlflow-final."
  type        = string
  default     = ""
}

variable "rds_snapshot_identifier" {
  description = "Backup desde el que RESTAURAR el RDS al crearlo. Vacio (default) = instancia nueva y vacia. Lo inyectan `task deploy` y `task ops:rebuild` via resolve_restore_snapshot(); ver tasks/lib/snapshot.sh y #8.5."
  type        = string
  default     = ""
}

variable "varieties_allowed" {
  description = "Allow-list defensivo para el Lambda dispatcher (rechaza submits con variety no listada). NO define las variedades del modelo: la verdad esta en las hojas del Excel (data/BD_HISTORICO_ACUMULADO.xlsx) y se descubre dinamicamente con src/step_01_load/data_loader.py::list_varieties(). Esta lista solo previene typos en `aws lambda invoke`."
  type        = list(string)
  default     = ["POP", "JUPITER", "VENTURA", "SEKOYA", "ALLISON", "STELLA"]
}

variable "spot_max_vcpus" {
  description = "Maximo de vCPUs simultaneas en la queue Spot."
  type        = number
  default     = 16
}

variable "ondemand_max_vcpus" {
  description = "Maximo de vCPUs simultaneas en la queue On-Demand (solo prod_xl)."
  type        = number
  default     = 16
}

variable "batch_instance_type" {
  description = "Tipo de instancia EC2 que arranca Batch."
  type        = string
  default     = "c6i.2xlarge"
}

variable "rds_instance_class" {
  description = "Clase RDS. Hostea DOS bases: MLflow backend + `forecasts` de la API (Capa 4.5). db.t4g.small da holgura de RAM/conexiones para el stack completo; db.t4g.micro alcanza a muy bajo trafico."
  type        = string
  default     = "db.t4g.small"
}

variable "mlflow_image_tag" {
  description = "Tag de la imagen MLflow en ECR (build manual una vez)."
  type        = string
  default     = "v3.12.0"
}

variable "trainer_image_tag" {
  description = "Tag de la imagen del trainer. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "mape_alarm_threshold" {
  description = "Umbral de MAPE (%) para disparar alarma CloudWatch."
  type        = number
  default     = 25
}

variable "log_retention_days" {
  description = "Dias que CloudWatch retiene logs."
  type        = number
  default     = 14
}

variable "work_start_hour_local" {
  description = "Hora local de arranque del scheduler (PET, UTC-5)."
  type        = number
  default     = 8
}

variable "work_end_hour_local" {
  description = "Hora local de apagado del scheduler."
  type        = number
  default     = 16
}

variable "workdays_cron" {
  description = "Dias con ventana encendida (ciclo miercoles+jueves)."
  type        = string
  default     = "WED,THU"
}

variable "consumer_org" {
  description = "OPCIONAL/LEGACY (Patch 13.5): org de GitHub de un repo serving EXTERNO que asume el rol cross-repo via OIDC. La API+UI in-repo (Capa 4.5) NO usan esto."
  type        = string
}

variable "consumer_repo" {
  description = "Nombre del repo consumer (ej. ml_serving). Junto con consumer_org arma el subject del trust policy."
  type        = string
}

variable "api_image_tag" {
  description = "Tag de la imagen de la API en ECR. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "ui_image_tag" {
  description = "Tag de la imagen de la UI en ECR. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "model_registry_prefix" {
  description = "Prefijo del registered model en MLflow. Debe coincidir con MODEL_REGISTRY_PREFIX del trainer (src/config.py)."
  type        = string
  default     = "rnd-forest-"
}

variable "api_preload_models" {
  description = "Precargar TODOS los modelos al boot de la API. false = lazy (recomendado en prod: arranque rapido y menos RAM)."
  type        = bool
  default     = false
}

variable "api_cpu" {
  type    = number
  default = 1024
}
variable "api_memory" {
  type    = number
  default = 2048
}
variable "ui_cpu" {
  type    = number
  default = 512
}
variable "ui_memory" {
  type    = number
  default = 1024
}
variable "public_access" {
  type    = bool
  default = false
}

variable "operator_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && cidr != "0.0.0.0/0"])
    error_message = "Usar CIDR IPv4 de operadores, nunca 0.0.0.0/0."
  }
}

variable "certificate_arn" {
  type    = string
  default = ""
}

variable "public_hostname" {
  type    = string
  default = ""
}

variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}


variable "database_bootstrap_complete" {
  type    = bool
  default = false
}

variable "release_images" {
  type    = map(string)
  default = {}
  validation {
    condition     = alltrue([for image in values(var.release_images) : can(regex("@sha256:[0-9a-f]{64}$", image))])
    error_message = "release_images debe contener URIs por digest."
  }
}

variable "cicd_apply_policy_json" {
  type        = string
  default     = null
  description = "Política aprobada específica de cuenta/ARN. No existe fallback administrador."
}

variable "cicd_plan_policy_json" {
  type        = string
  default     = null
  description = "Lecturas de recursos/state y locks limitados; sin permisos apply."
}
variable "dns_zone_id" {
  type        = string
  default     = ""
  description = "Zona pública Route 53 autorizada para public_hostname; requerida si se crea el certificado."
}
variable "work_schedule_enabled" {
  type        = bool
  default     = false
  description = "Activar solo tras bootstrap DB, identidades y smoke verificados."
}
```

#### 3.2.4 `infra/envs/prod/terraform.tfvars` (NO COMMITEAR)

📝 **CREAR/COPIAR `infra/envs/prod/terraform.tfvars`**. Copia el bloque completo.

```hcl
alert_email = "abantodca@gmail.com"
github_org  = "abantodca"
github_repo = "ml_training"

consumer_org  = "abantodca"  # <- tu org GH
consumer_repo = "ml_serving" # <- nombre del repo consumer

# Antes de activar servicios completa estos datos propios del entorno:
# public_hostname = "mlflow.tu-dominio.example"
# dns_zone_id = "Z..."
# operator_cidrs = ["IP_PUBLICA_OPERADOR/32"]
# public_access = true  # false requiere acceso privado a la VPC
database_bootstrap_complete = false
```

Agregar a `.gitignore`:

```bash
cat >> .gitignore <<'EOF'

**/terraform.tfvars
**/.terraform/
*.tfstate
*.tfstate.*
.terraformrc
terraform.rc

infra/modules/lambdas/*.zip
infra/modules/scheduler/*.zip
release/
*.tfplan
*.target
**/release.auto.tfvars.json
EOF
```

#### 3.2.5 `infra/envs/prod/main.tf` (esqueleto — crece incrementalmente)

> **Acá pegás SOLO el esqueleto** (los `data` sources). Este `main.tf` no se pega completo como los
> `variables.tf`/`outputs.tf`: **crece apendeando** un `module "X" {}` cada vez que terminás un
> módulo. Este es el mapa de dónde apendeás cada uno:
>
> | Bloque                | Se agrega en | Modulo creado en |
> |---|---|---|
> | `module "network"`    | #3.3.4       | #3.3             |
> | `module "storage"`    | #3.4.4       | #3.4             |
> | `module "mlflow"`     | #3.5.4       | #3.5             |
> | `module "batch"`      | #3.7.5       | #3.7             |
> | `module "monitoring"` | #3.8.4       | #3.8             |
> | `module "lambdas"`    | #3.9.7       | #3.9             |
> | `module "scheduler"`  | #3.10.5      | #3.10            |
> | `module "cicd"`       | #3.11.4      | #3.11            |
> | `module "consumer_iam"` (opcional) | #3.11.5.4 | #3.11.5  |
> | `module "api"` (Capa 4.5) | #3.12.9  | #3.12            |
> | `module "ui"` (Capa 4.5)  | #3.12.9  | #3.12            |
>
> **No intentes pegarlo completo de una**: cada `module "X" {}` referencia outputs de los anteriores
> (`module.network.vpc_id`), así que `validate` tronaría con "module not found". Apendeando por
> capas, el archivo queda válido al terminar cada sección.

Pegá **solo** este contenido inicial:

📝 **CREAR/COPIAR `infra/envs/prod/main.tf`**. Copia el bloque completo.

```hcl
data "aws_iam_openid_connect_provider" "github" {
  count = (var.enable_cicd || var.enable_consumer_iam) ? 1 : 0
  url   = "https://token.actions.githubusercontent.com"
}
```

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `data "aws_iam_openid_connect_provider"` | **IAM** | `IAM > Identity providers` → veras `token.actions.githubusercontent.com` (creado por `bootstrap-oidc.sh` en #2.5). El `data` lo "lee" para que `module.cicd` (#3.11) pueda asignar trust policies a los roles GHA sin hardcodear el ARN. Con `enable_cicd=false` (default) este `data` no se evalua y no necesitas haber corrido `bootstrap-oidc.sh`. |

</details>

> **Nota**: el root `main.tf` ya **no** declara `data "aws_caller_identity"` ni
> `data "aws_region"` compartidos — quedaron sin uso al nivel de composicion.
> Cada modulo que necesita Account ID / region (storage, mlflow, batch,
> lambdas, cicd) declara su propio `data` internamente para construir ARNs y
> regiones de logs.
>
> **Conceptualmente — `data` vs `resource`**: `data` source = lectura
> de algo que **ya existe** (creado fuera de Terraform o por otro
> stack). `resource` = Terraform **gestiona el ciclo de vida**
> (create/update/destroy). Por eso el OIDC provider esta como `data`:
> lo creamos a mano en #2.5 con `bootstrap-oidc.sh` para que cualquier
> `terraform destroy` accidental no te tire la confianza GHA-AWS
> (recrearlo cuesta rotar `vars.AWS_GHA_DEPLOY_ROLE_ARN` y arreglar
> branch protection — friccion innecesaria).

#### 3.2.6 `infra/envs/prod/outputs.tf`

📝 **CREAR/COPIAR `infra/envs/prod/outputs.tf`**. Copia el bloque completo.

```hcl
output "alb_dns" {
  description = "DNS publico del ALB (MLflow + API + UI)."
  value       = module.mlflow.alb_dns
}

output "tracking_uri" {
  description = "URL completa para MLFLOW_TRACKING_URI."
  value       = module.mlflow.tracking_uri
}

output "ecr_trainer_url" {
  description = "URL del repo ECR del trainer (para docker push)."
  value       = module.storage.ecr_trainer_url
}

output "ecr_mlflow_url" {
  description = "URL del repo ECR del MLflow custom."
  value       = module.storage.ecr_mlflow_url
}

output "ecr_api_url" {
  description = "URL del repo ECR de la API (FastAPI)."
  value       = module.storage.ecr_api_url
}

output "ecr_ui_url" {
  description = "URL del repo ECR de la UI (React + nginx)."
  value       = module.storage.ecr_ui_url
}

output "ui_url" {
  description = "URL publica de la UI (React) detras del ALB."
  value       = "${module.mlflow.tracking_uri}${module.ui.app_path}"
}

output "api_docs_url" {
  description = "URL publica del Swagger de la API."
  value       = "${module.mlflow.tracking_uri}/docs"
}

output "data_bucket" {
  value = module.storage.data_bucket
}

output "artifacts_bucket" {
  value = module.storage.artifacts_bucket
}

output "job_queue_spot" {
  value = module.batch.job_queue_spot
}

output "job_queue_ondemand" {
  value = module.batch.job_queue_ondemand
}

output "job_definition_name" {
  value = module.batch.job_definition_name
}

output "dispatcher_function_name" {
  value = module.lambdas.dispatcher_function_name
}

output "sns_topic_arn" {
  value = module.monitoring.sns_topic_arn
}

output "gha_deploy_role_arn" {
  description = "Role que asume GitHub Actions para `terraform apply`. null si enable_cicd=false."
  value       = var.enable_cicd ? module.cicd[0].gha_deploy_role_arn : null
}

output "gha_train_role_arn" {
  description = "Role que asume GitHub Actions para invocar Lambda dispatcher. null si enable_cicd=false."
  value       = var.enable_cicd ? module.cicd[0].gha_train_role_arn : null
}

output "consumer_role_arn" {
  description = "Role que asume el repo consumer (ml_serving) via OIDC para descargar artifacts."
  value       = var.enable_consumer_iam ? module.consumer_iam[0].consumer_role_arn : null
}
output "admission_table_name" { value = module.storage.admission_table_name }
output "promotion_lock_table" { value = module.storage.promotion_lock_table }
output "job_definition_arn" { value = module.batch.job_definition_arn }
output "ecs_cluster_name" { value = module.mlflow.cluster_name }
output "varieties_allowed" { value = var.varieties_allowed }
output "model_registry_prefix" { value = var.model_registry_prefix }
```

> **Gotcha #3.2**: `terraform.tfvars` debe existir con valores reales y NO commitearse (`.gitignore` debe contener `**/terraform.tfvars`). Sin el archivo `validate` aún pasa, pero `plan` falla con "No value for required variable".


✅ **Checkpoint documental de #3.2: composición y variables del entorno.**

```bash
terraform fmt -check -recursive infra/envs/prod
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.3 `modules/network/` — VPC + subnets + NAT + SGs

Single-AZ a proposito (Sec 0.2 lockeada). El SG matrix es:

- `sg_alb`: ingress :80 from 0.0.0.0/0 (futuro: WAF + TLS, hardening)
- `sg_mlflow`: ingress :5000 desde `sg_alb` (el task de MLflow escucha
  ahi). Nada desde 0.0.0.0/0.
- `sg_rds`: ingress :5432 desde `sg_mlflow` + `sg_api` (la API persiste
  pronósticos en la base `forecasts`, que vive en el MISMO RDS). **Batch NO
  entra a Postgres**: el trainer registra runs por la API HTTP de MLflow
  (`mlflow.<project>.local:5000`), no por conexión directa a la base.
- `sg_batch`: egress 443 a internet (S3, ECR, MLflow ALB)

#### 3.3.1 `modules/network/variables.tf`

📝 **CREAR/COPIAR `infra/modules/network/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "vpc_cidr" { type = string }

variable "enable_nat" {
  description = "Gate del NAT gateway + EIP + ruta privada default. false LIBERA el NAT (~$33/mes idle) preservando VPC/subnets/SGs. Lo pone en false `task teardown` (#8.5)."
  type        = bool
  default     = true
}
variable "operator_cidrs" {
  type    = list(string)
  default = []
}
```

> **No omitas `enable_nat`**: los tres recursos gateados de #3.3.2.c-d (`aws_eip.nat`,
> `aws_nat_gateway.main` y la ruta default privada) la usan. Sin declararla, `terraform
> validate` falla con `Reference to undeclared input variable`, y —más sutil— si la
> declarás acá pero no la cableás en #3.3.4, el `-var enable_nat=false` de `task teardown`
> queda en **no-op silencioso**: el NAT nunca se libera y el modo hibernado cuesta ~$34/mes
> en vez de ~$1 (#9.3).

#### 3.3.2 `modules/network/main.tf`

El módulo va **split en dos archivos**, como declara el layout de #3.1:

| Sub-bloque | Archivo destino |
|---|---|
| 3.3.2.a — AZs + VPC | `modules/network/main.tf` |
| 3.3.2.b — subnets | `modules/network/main.tf` |
| 3.3.2.c — IGW + NAT | `modules/network/main.tf` |
| 3.3.2.d — route tables | `modules/network/main.tf` |
| **3.3.2.e — security groups** | **`modules/network/security_groups.tf`** |

Los cuatro primeros van **uno a continuacion del otro** en `main.tf`; la separacion
en sub-bloques es solo para que puedas leer el "por que" de cada pieza. El quinto va
en su propio archivo. Terraform los procesa igual si los fundís todos en `main.tf`,
pero entonces el diff contra el repo de referencia crece sin motivo (Gotcha #3.3).

##### 3.3.2.a — Discovery de AZs + VPC

Necesitamos saber que AZs tiene esta region disponibles (sin
hardcodear `us-east-1a/b`, asi la guia funciona en cualquier region).
La VPC propia evita choques con default-VPC.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `data "aws_availability_zones"` | **EC2** | `EC2 > Account attributes > Availability Zones`. Lista las AZs disponibles (ej: `us-east-1a`, `us-east-1b`, `us-east-1c`...). El `data` es un "read-only lookup" — no crea nada, solo lee. |
| `aws_vpc.main` | **VPC** | `VPC > Your VPCs > Create VPC`. **Name tag**: `ml-training-vpc`. **IPv4 CIDR**: `10.20.0.0/16` (var.vpc_cidr). **Tenancy**: default. **DNS hostnames + DNS resolution**: enabled. Una VPC es tu "red privada en AWS" — todo lo demas (subnets, EC2, RDS, Fargate) vive adentro. |

**Conceptualmente**: una VPC es tu red privada en AWS; adentro definís subnets, route tables y security groups. El CIDR `10.20.0.0/16` da 65536 IPs. Usamos VPC propia (no la default) para aislamiento y no chocar con recursos preexistentes.

</details>

📝 **CREAR/COPIAR `infra/modules/network/main.tf`**. Copia el bloque completo.

```hcl
data "aws_availability_zones" "available" { state = "available" }

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.project}-vpc" }
}
```

##### 3.3.2.b — Subnets (public + private, x2 AZs)

2 public (ALB y NAT) + 2 private (Fargate, Batch, RDS). El offset `+10`
en cidrsubnet evita que los rangos public y private se toquen — facilita
debugging cuando ves una IP en CloudTrail.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_subnet.public[0..1]` | **VPC** | `VPC > Subnets > Create subnet`. **VPC**: la que creaste arriba. **Name**: `ml-training-public-0` / `-1`. **AZ**: una distinta por subnet (`us-east-1a`, `us-east-1b`). **CIDR**: `10.20.0.0/24` y `10.20.1.0/24`. Despues edit → `Auto-assign IPv4`: ON. |
| `aws_subnet.private[0..1]` | **VPC** | Mismo wizard pero **CIDR**: `10.20.10.0/24` y `10.20.11.0/24`. **Auto-assign IPv4**: OFF. |

**Conceptualmente** — la distinción public/private es CRÍTICA:
- **Public** (`0.0.0.0/0 → IGW`): sale a Internet Y es alcanzable desde Internet. Aquí viven el ALB y la NAT.
- **Private** (`0.0.0.0/0 → NAT`): sale a Internet (`docker pull` de ECR, CloudWatch) pero **no es alcanzable** desde afuera. Aquí viven MLflow Fargate, Batch y RDS.
- **Por qué 2 AZs**: el ALB exige 2 subnets en AZs distintas; el resto es single-AZ a propósito (NAT, RDS).

</details>

📝 **AGREGAR al final de `infra/modules/network/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true
  tags                    = { Name = "${var.project}-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${var.project}-private-${count.index}" }
}
```

##### 3.3.2.c — Internet Gateway + NAT (single, en public[0])

IGW para que las public subnets salgan a Internet. NAT (single, no HA)
para que las private salgan SIN ser alcanzables. NAT es **single porque
es el item caro** (~$32/mes); HA exigiria 2 NATs = $64/mes.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_internet_gateway.igw` | **VPC** | `VPC > Internet gateways > Create internet gateway`. **Name**: `ml-training-igw`. Despues `Actions > Attach to VPC > [tu VPC]`. Es el "portero de salida" para que cualquier IP publica de tu VPC pueda hablar con Internet. |
| `aws_eip.nat` | **EC2** | `EC2 > Elastic IPs > Allocate Elastic IP address`. Es una IP publica fija — necesaria porque la NAT Gateway debe tener una IP estable para que el trafico de salida siempre se vea con el mismo origen. |
| `aws_nat_gateway.main` | **VPC** | `VPC > NAT gateways > Create NAT gateway`. **Subnet**: la public-0 (tiene que estar en una subnet publica para acceder al IGW). **Elastic IP**: la que acabas de allocar. **Connectivity type**: Public. |

**Conceptualmente — por qué IGW Y NAT**: hacen cosas opuestas. **IGW** = tráfico **bidireccional** (sirve al ALB). **NAT** = **solo saliente** (Fargate/Batch en private salen a `docker pull`/CloudWatch sin aceptar conexiones entrantes). Sin NAT, Batch no podría pullear de ECR ni postear runs.

</details>

> **Por qué NAT es el item caro**: ~$32/mes encendida + $0.045/GB procesado (~$0.27 por job que baja 6 GB). Reemplazable con **VPC Endpoints** (gratis para S3/ECR) → casi cero (hardening, futuro).
>
> **Toggle `enable_nat`** (default `true`): el NAT gateway + EIP + la ruta privada default van gateados por `var.enable_nat`. `task teardown` corre `terraform apply -target=module.network -var enable_nat=false` tras destruir los volátiles → **libera el NAT (~$33/mes idle)** preservando VPC/subnets/SGs. `task rebuild`/`deploy` lo recrean (default `true`).

📝 **AGREGAR al final de `infra/modules/network/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_internet_gateway" "igw" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.project}-igw" }
}

resource "aws_eip" "nat" {
  count  = var.enable_nat ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.project}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  count         = var.enable_nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${var.project}-nat" }
  depends_on    = [aws_internet_gateway.igw]
}
```

##### 3.3.2.d — Route tables

Public RT: 0.0.0.0/0 → IGW. Private RT: 0.0.0.0/0 → NAT. La
asociacion x2 vincula las subnets a su RT correspondiente.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_route_table.public` | **VPC** | `VPC > Route tables > Create route table`. **Name**: `ml-training-rt-public`. **VPC**: la tuya. Despues editar `Routes > Edit routes > Add route`: **Destination**: `0.0.0.0/0`, **Target**: Internet Gateway → seleccionar el IGW. |
| `aws_route_table.private` | **VPC** | Mismo wizard, **Name**: `ml-training-rt-private`. **Route**: `0.0.0.0/0` → NAT Gateway. |
| `aws_route_table_association.*` | **VPC** | En cada subnet: `Subnet > Edit route table association > [seleccionar RT]`. Esto le dice a cada subnet "para salir a Internet, usa este camino". |

**Conceptualmente**: las route tables son el "GPS" de la VPC. Toda subnet tiene una RT (si no, hereda la main RT). Una subnet es "public" PORQUE su RT apunta `0.0.0.0/0 → IGW`, no por nada en la subnet misma.

</details>

📝 **AGREGAR al final de `infra/modules/network/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.igw.id
  }
  tags = { Name = "${var.project}-rt-public" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  dynamic "route" {
    for_each = var.enable_nat ? [1] : []
    content {
      cidr_block     = "0.0.0.0/0"
      nat_gateway_id = aws_nat_gateway.main[0].id
    }
  }
  tags = { Name = "${var.project}-rt-private" }
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
```

##### 3.3.2.e — Security Groups (6: alb, mlflow, batch, rds, api, ui)

> 📂 **Pegar este bloque en**: `infra/modules/network/security_groups.tf`
> (archivo propio, **no** en `main.tf` — ver la tabla de #3.3.2 y el Gotcha #3.3).

6 SGs en cascada (alb es la unica que acepta 0.0.0.0/0; las otras
solo aceptan trafico desde la anterior, formando una cadena de
defense-in-depth):

- `sg-alb`: Internet → :80.
- `sg-mlflow`: sg-alb → :5000 (MLflow), **+ sg-api y sg-batch → :5000**.
  API y trainer consultan MLflow por service discovery, sin pasar por el ALB
  público.
- `sg-batch`: solo egress (el trainer descarga de S3/ECR, escribe logs y
  llama a MLflow interno). No acepta ingress.
- `sg-rds`: 5432 desde sg-mlflow **+ sg-api** (la API persiste
  pronosticos en la base `forecasts`, que vive en el MISMO RDS de MLflow).
- `sg-api` (App stack, Capa 4.5): :8000 desde sg-alb (`/api/*` y `/docs`)
  **+ desde sg-ui** (el nginx de la UI reenvia `/api/*` por service discovery;
  en prod el ALB ya rutea esos prefijos antes, pero la regla mantiene vivo el
  proxy del contenedor).
- `sg-ui` (App stack, Capa 4.5): :80 desde sg-alb (`/app/*`). La UI no
  recibe trafico de nadie mas.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_security_group.alb` | **VPC** | `VPC > Security groups > Create security group`. **Name**: `ml-training-sg-alb`. **VPC**: la tuya. **Inbound rules > Add rule**: Type=HTTP, Source=Anywhere-IPv4 (`0.0.0.0/0`). **Outbound rules**: All traffic → 0.0.0.0/0 (default). |
| `aws_security_group.mlflow` | **VPC** | Mismo wizard. **Inbound rules**: dos reglas → (1) Custom TCP :5000 con Source=`sg-alb` (escribis el ID, no un CIDR); (2) HTTP :80 con Source=`sg-alb`. |
| `aws_security_group.batch` | **VPC** | **Inbound rules**: **vacio** (nadie debe poder conectarse a los jobs). **Outbound**: All traffic. |
| `aws_security_group.rds` | **VPC** | **Inbound rules**: PostgreSQL :5432 desde `sg-mlflow` y `sg-api`. Batch no entra a Postgres: registra por la API HTTP de MLflow. **Outbound**: vacío. |

**Conceptualmente — SGs son firewalls "stateful" a nivel recurso**:
- **Stateful**: si permitís el ingreso, la respuesta saliente se permite sola (a diferencia de los NACLs stateless).
- En `Source` podés poner **otro SG** en vez de un CIDR: `sg-rds` acepta a
  `sg-mlflow`/`sg-api` aunque sus IPs cambien.
- **Cadena de defense-in-depth**: Internet → ALB → MLflow → RDS. Romper el ALB no da acceso directo a RDS — corta el lateral movement a nivel red.

</details>

📝 **CREAR/COPIAR `infra/modules/network/security_groups.tf`**. Copia el bloque completo.

```hcl
resource "aws_security_group" "alb" {
  name        = "${var.project}-sg-alb"
  description = "ALB: acceso restringido por CIDR de operador"
  vpc_id      = aws_vpc.main.id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.operator_cidrs
  }
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = concat(var.operator_cidrs, [aws_vpc.main.cidr_block], [for ip in aws_eip.nat : "${ip.public_ip}/32"])
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "mlflow" {
  name   = "${var.project}-sg-mlflow"
  vpc_id = aws_vpc.main.id

  ingress {
    description     = "MLflow server desde ALB"
    from_port       = 5000
    to_port         = 5000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }


  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "batch" {
  name   = "${var.project}-sg-batch"
  vpc_id = aws_vpc.main.id

  egress {
    description = "Egress libre (S3, ECR, MLflow ALB, CloudWatch Logs)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "rds" {
  name   = "${var.project}-sg-rds"
  vpc_id = aws_vpc.main.id

  ingress {
    description     = "Postgres desde MLflow Fargate"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.mlflow.id]
  }
  ingress {
    description     = "Postgres desde la API (base forecasts en el mismo RDS)"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.api.id]
  }
}

resource "aws_security_group" "api" {
  name        = "${var.project}-sg-api"
  description = "API FastAPI: 8000 desde ALB y desde la UI"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "API desde ALB (/api/* y /docs)"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress {
    description     = "API desde la UI (llamada interna server-side)"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.ui.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "ui" {
  name        = "${var.project}-sg-ui"
  description = "UI React (nginx): 80 desde ALB"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "UI desde ALB (/app/*)"
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
```

> **Checkpoint despues de pegar los 5 sub-bloques (a-e)**: ejecuta
> `terraform fmt infra/modules/network/` sobre el **directorio**, para que
> formatee `main.tf` y `security_groups.tf` a la vez. Si reformatea, OK; si
> imprime error de parse, falta pegar un `}` o uniste dos resources sin
> separador.

#### 3.3.3 `modules/network/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/network/outputs.tf`**. Copia el bloque completo.

```hcl
output "vpc_id" { value = aws_vpc.main.id }
output "public_subnet_ids" { value = aws_subnet.public[*].id }
output "private_subnet_ids" { value = aws_subnet.private[*].id }
output "sg_alb_id" { value = aws_security_group.alb.id }
output "sg_mlflow_id" { value = aws_security_group.mlflow.id }
output "sg_batch_id" { value = aws_security_group.batch.id }
output "sg_rds_id" { value = aws_security_group.rds.id }
output "sg_api_id" { value = aws_security_group.api.id }
output "sg_ui_id" { value = aws_security_group.ui.id }
```

> **En consola AWS veras** despues del apply:
> - VPC → Your VPCs → `ml-training-vpc` (CIDR 10.20.0.0/16).
> - VPC → Subnets → 4 subnets: 2 public (`ml-training-public-0/1`) en
>   AZ-a/AZ-b + 2 private (`ml-training-private-0/1`).
> - VPC → NAT Gateways → 1 NAT en public[0] (`state=available`,
>   `eip=<X>`). **Cuesta ~$32/mes** + traffic — es el item caro de
>   este modulo.
> - VPC → Internet Gateways → 1 IGW.
> - VPC → Route Tables → 2 (public via IGW, private via NAT).
> - EC2 → Security Groups → 6 con tag `Project=ml-training`:
>   `sg-alb` (ingress 80 desde 0.0.0.0/0), `sg-mlflow` (ingress 80
>   desde sg-alb + 5000 desde sg-api y sg-batch), `sg-batch` (egress all),
>   `sg-rds` (ingress 5432 desde sg-mlflow + sg-api),
>   `sg-api` (ingress 8000 desde sg-alb + sg-ui), `sg-ui` (ingress
>   80 desde sg-alb).

#### 3.3.4 Apendear `module "network"` en `infra/envs/prod/main.tf`

Ahora que el modulo `network` esta definido (#3.3.2) y expone sus
outputs (#3.3.3), lo **cableamos desde el env `prod`**. Pegar AL
FINAL de `infra/envs/prod/main.tf` (a continuacion del bloque
`data` de #3.2.5):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "network" {
  source         = "../../modules/network"
  project        = var.project
  vpc_cidr       = var.vpc_cidr
  enable_nat     = var.enable_nat
  operator_cidrs = var.operator_cidrs
}
```

> **Checkpoint**: con esto el `main.tf` ya es valido. Podes correr
> `terraform fmt` y `terraform validate` (no `plan` todavia — falta
> el resto de los modulos). Si valida → seguir a #3.4.

> **Gotcha #3.3**: `security_groups.tf` debe quedar como archivo separado (no fundido en `main.tf`). `validate` pasa igual pero el diff vs repo crece (ver #3.1 layout).

---


✅ **Checkpoint documental de #3.3: red y security groups.**

```bash
terraform fmt -check -recursive infra/modules/network
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.4 `modules/storage/` — S3 buckets + ECR repos

#### 3.4.1 `modules/storage/variables.tf`

📝 **CREAR/COPIAR `infra/modules/storage/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
```

#### 3.4.2 `modules/storage/main.tf`

Pegar los bloques siguientes **uno a continuacion del otro** en el
mismo archivo `modules/storage/main.tf`. La separacion en sub-bloques
con `### 3.4.2.X` es solo para que puedas leer el "por que" de cada
pieza sin perderte; el archivo final es la concatenacion de los 5
bloques.

##### 3.4.2.a — Header: account suffix discovery

Calcula el sufijo de 7 chars que comparten todos los buckets (data,
artifacts) y el bucket de tfstate creado a mano por `bootstrap.sh`.
Equivalente bash: `${ACCOUNT: -7}` (idéntico a `scripts/aws-suffix.sh`,
fuente única usada por `task local:ensure-buckets`). Asi un mismo
`account_id` produce el mismo sufijo en todos los buckets — local y
prod comparten nombre, y operativamente no te confundis entre "cual
era el bucket de este proyecto".

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `data "aws_caller_identity"` | **IAM / STS** | `IAM > Dashboard` muestra arriba a la derecha tu **Account ID** de 12 digitos. El `data` es read-only — no crea nada, solo "pregunta a AWS quien soy" via STS (`sts:GetCallerIdentity`). |
| `locals.account_suffix` | — | No tiene UI: es compute puro de Terraform. Toma los ultimos 7 chars del account_id para usarlos de sufijo de bucket. |

**Conceptualmente — por qué un sufijo y no el nombre crudo**: los nombres de bucket S3 son **globalmente únicos** en todo S3. Sin sufijo, un segundo `terraform apply` con `project=ml-training` fallaría con "bucket already exists". El sufijo de 7 chars del account_id lo hace **prácticamente único** y a la vez **determinístico** dentro de una cuenta (no random).

</details>

📝 **CREAR/COPIAR `infra/modules/storage/main.tf`**. Copia el bloque completo.

```hcl
data "aws_caller_identity" "current" {}

locals {
  account_suffix = substr(data.aws_caller_identity.current.account_id, 5, 7)
}
```

##### 3.4.2.b — S3 bucket `data` (input Excels) + hardening

El bucket donde subis el Excel acumulado (`BD_HISTORICO_ACUMULADO.xlsx`)
antes de cada training. Los 3 sub-recursos (versioning, encryption,
public-block) son **obligatorios** en cualquier bucket post-2023 —
defaults seguros + auditoria.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_s3_bucket.data` | **🪣 S3** | `S3 > Buckets > Create bucket`. **Name**: `ml-training-data-<sufijo>`. **Region**: `us-east-1`. **ACLs**: disabled. **Object Ownership**: ACLs disabled, Bucket owner enforced. |
| `aws_s3_bucket_versioning.data` | **🪣 S3** | Mismo bucket → `Properties > Bucket Versioning > Edit > Enable`. Mismo mecanismo de rollback que ya explicado para el tfstate bucket en #2.2 (Equivalente en AWS Console, paso 2). |
| `aws_s3_bucket_server_side_encryption_configuration.data` | **🪣 S3** | `Properties > Default encryption > Edit > AES-256 (SSE-S3)`. **Bucket Key**: Enable (reduce costos de KMS si en el futuro migras a SSE-KMS). |
| `aws_s3_bucket_public_access_block.data` | **🪣 S3** | `Permissions > Block public access > Edit > Block all public access`. Las 4 sub-opciones ON: bloquea ACLs publicas y bucket policies publicas, tanto las que existen como las que se intenten crear. |

**Conceptualmente — por qué 4 recursos Terraform para "un bucket"**: la API REST de S3 expone cada faceta como un sub-endpoint (`PUT /?versioning`, `/?encryption`, `/?publicAccessBlock`) y Terraform la refleja 1-a-1. **Versioning** = rollback si suben un Excel roto; **AES-256** = cumple compliance sin costo; **public access block** = la red #1 contra el bucket público por error.

</details>

📝 **AGREGAR al final de `infra/modules/storage/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_s3_bucket" "data" {
  bucket = "${var.project}-data-${local.account_suffix}"
}

resource "aws_s3_bucket_versioning" "data" {
  bucket = aws_s3_bucket.data.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "data_tls_only" {
  bucket = aws_s3_bucket.data.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.data.arn, "${aws_s3_bucket.data.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}
```

##### 3.4.2.c — S3 bucket `artifacts` (modelos + reportes + MLflow store) + lifecycle

Almacen central de outputs: modelos `.joblib`, JSONs de metricas,
dashboards HTML, y el "artifact store" de MLflow (cuando
`mlflow.log_artifact()` sube algo, va aca). La lifecycle policy borra
**versiones no-current** a los 90 dias para que el bill S3 no se infle
indefinidamente.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_s3_bucket.artifacts` | **🪣 S3** | `Create bucket` con nombre `ml-training-artifacts-<sufijo>`. Mismas settings que el bucket data. |
| `aws_s3_bucket_versioning.artifacts` + `_server_side_encryption_configuration` + `_public_access_block` | **🪣 S3** | Mismos 3 sub-recursos de hardening (versioning, encryption AES-256, public access block) — identico al bloque .b. |
| `aws_s3_bucket_lifecycle_configuration.artifacts` | **🪣 S3** | `Management > Lifecycle rules > Create lifecycle rule`. **Name**: `expire-noncurrent`. **Scope**: Apply to all objects. **Permanently delete noncurrent versions**: after **90 days**. **Abort incomplete multipart uploads**: after 7 days. |

</details>

> **Que guarda este bucket** — estructura tipica:
> - `artifacts/POP/final_pipeline_POP_v1.joblib` (el modelo entrenado)
> - `artifacts/POP/run_summary_POP.json` (metricas del run)
> - Internamente MLflow tambien apunta sus `artifact_uri` aca.
>
> **Por qué 90 días y no 30 ni 365**: tres meses cubren un ciclo de A/B testing entre modelos. Más corto pierde auditoría de incidentes; más largo infla el bill sin valor. Nota: la lifecycle solo borra **noncurrent versions** — la versión actual del modelo nunca se borra automáticamente.
>
> **Por qué `abort_incomplete_multipart_upload`**: si la subida de un archivo grande se corta a la mitad, S3 cobra storage por los chunks parciales invisibles. La regla los limpia a los 7 días — seguro barato contra "fantasmas" en el bill.

📝 **AGREGAR al final de `infra/modules/storage/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_s3_bucket" "artifacts" {
  bucket = "${var.project}-artifacts-${local.account_suffix}"
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "artifacts_tls_only" {
  bucket = aws_s3_bucket.artifacts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.artifacts.arn,
        "${aws_s3_bucket.artifacts.arn}/*"
      ]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    id     = "expire-noncurrent"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = 90 }
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}
```

##### 3.4.2.d — ECR `trainer` + lifecycle policy

El "Docker Hub privado" donde vive la imagen del trainer
(`ml-training:v0.1.0`, `:sha-abc123`, `:latest`). El job de Batch hace
`docker pull` desde aca cuando arranca. La lifecycle policy evita que
ECR acumule decenas de GB de imagenes viejas.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_ecr_repository.trainer` | **ECR** | `ECR > Private repositories > Create repository`. **Name**: `ml-training`. **Tag immutability**: `Mutable`. **Scan on push**: Enabled. **Encryption**: AES-256. |
| `aws_ecr_lifecycle_policy.trainer` | **ECR** | `ECR > [repo trainer] > Lifecycle Policy > Edit > Add rule`. Definir 2 reglas: Priority 1 = keep last 10 tagged `v*`/`sha-*`, Priority 2 = expire untagged > 7 days. La consola muestra preview de "que imagenes se borrarian con esta regla". |

**Conceptualmente — MUTABLE vs IMMUTABLE**: `Mutable` deja que la **misma tag** apunte a otra imagen (ej: `latest` se mueve en cada push) — útil para CI/CD, pero un `docker pull :latest` hoy y mañana trae imágenes distintas (trampa para debug). Por eso siempre tagueamos también con el sha del commit (`sha-abc123`), inmutable de facto.

</details>

> **Por qué la lifecycle**: cada imagen pesa ~1-2 GB; 50 versiones sin limpiar = ~75 GB (~$7.50/mes). La policy mantiene ~20 GB (~$2/mes). Las reglas con `rulePriority` se evalúan ascendente: primero "keep last 10 tagged", el resto cae en "expire untagged > 7 days".
>
> **Sobre `scan_on_push`**: ECR escanea CVEs de la imagen subida (`ECR > [repo] > Images > Vulnerabilities`), pero **no bloquea el push** — es informativo. Bloquear requiere un step extra en CI (`aws ecr describe-image-scan-findings`).

📝 **AGREGAR al final de `infra/modules/storage/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_ecr_repository" "trainer" {
  name                 = var.project
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_lifecycle_policy" "trainer" {
  repository = aws_ecr_repository.trainer.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last 10 tagged"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["v", "sha-"]
          countType     = "imageCountMoreThan"
          countNumber   = 10
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Expire untagged > 7 days"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = { type = "expire" }
      }
    ]
  })
}
```

##### 3.4.2.e — ECR `mlflow` (IMMUTABLE) + `api` + `ui` (MUTABLE)

Tres repos mas. `mlflow` va con politica **opuesta** de tag immutability
(deliberado: el binario oficial nunca debe sobrescribirse); `api`
y `ui` son codigo nuestro que iteramos seguido → MUTABLE con lifecycle (keep
last 10 tags + expira untagged). Los repos `api`/`ui` son parte del App stack
(Capa 4.5) que se levanta junto con MLflow.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_ecr_repository.mlflow` | **ECR** | `Create repository`. **Name**: `ml-training-mlflow`. **Tag immutability**: **`IMMUTABLE`** (importante!). Scan on push: Enabled. Encryption: AES-256. |

</details>

> **Por qué MLflow va IMMUTABLE**: es un release oficial verificado. Si alguien sobrescribiera la tag `v3.12.0`, el ALB serviría una versión no auditada. **IMMUTABLE** = AWS rechaza cualquier push que reuse una tag existente, a nivel API — ni un admin puede sobrescribir.

📝 **AGREGAR al final de `infra/modules/storage/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_ecr_repository" "mlflow" {
  name                 = "${var.project}-mlflow"
  image_tag_mutability = "IMMUTABLE" # v3.12.0 nunca cambia
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_repository" "api" {
  name                 = "${var.project}-api"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_lifecycle_policy" "api" {
  repository = aws_ecr_repository.api.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last 10 tagged"
        selection    = { tagStatus = "tagged", tagPrefixList = ["v", "sha-"], countType = "imageCountMoreThan", countNumber = 10 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Expire untagged > 7 days"
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 7 }
        action       = { type = "expire" }
      }
    ]
  })
}

resource "aws_ecr_repository" "ui" {
  name                 = "${var.project}-ui"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_lifecycle_policy" "ui" {
  repository = aws_ecr_repository.ui.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last 10 tagged"
        selection    = { tagStatus = "tagged", tagPrefixList = ["v", "sha-"], countType = "imageCountMoreThan", countNumber = 10 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Expire untagged > 7 days"
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 7 }
        action       = { type = "expire" }
      }
    ]
  })
}
resource "aws_dynamodb_table" "admission" {
  name         = "${var.project}-admission"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "request_key"
  attribute {
    name = "request_key"
    type = "S"
  }
  point_in_time_recovery { enabled = true }
  server_side_encryption { enabled = true }
  lifecycle { prevent_destroy = true }
}

resource "aws_dynamodb_table" "promotion" {
  name         = "${var.project}-promotion-locks"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "lock_key"
  attribute {
    name = "lock_key"
    type = "S"
  }
  point_in_time_recovery { enabled = true }
  server_side_encryption { enabled = true }
  lifecycle { prevent_destroy = true }
}
```

> **Checkpoint despues de pegar los bloques**: ejecuta
> `terraform fmt infra/modules/storage/main.tf` para confirmar que el
> archivo es sintacticamente valido. Si reformatea, OK; si imprime
> error de parse, falta pegar un `}` o uniste dos resources sin
> separador.

#### 3.4.3 `modules/storage/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/storage/outputs.tf`**. Copia el bloque completo.

```hcl
output "data_bucket" { value = aws_s3_bucket.data.bucket }
output "data_bucket_arn" { value = aws_s3_bucket.data.arn }
output "artifacts_bucket" { value = aws_s3_bucket.artifacts.bucket }
output "artifacts_bucket_arn" { value = aws_s3_bucket.artifacts.arn }

output "ecr_trainer_url" { value = aws_ecr_repository.trainer.repository_url }
output "ecr_mlflow_url" { value = aws_ecr_repository.mlflow.repository_url }
output "ecr_api_url" { value = aws_ecr_repository.api.repository_url }
output "ecr_ui_url" { value = aws_ecr_repository.ui.repository_url }
output "admission_table_name" { value = aws_dynamodb_table.admission.name }
output "admission_table_arn" { value = aws_dynamodb_table.admission.arn }
output "promotion_lock_table" { value = aws_dynamodb_table.promotion.name }
output "promotion_lock_table_arn" { value = aws_dynamodb_table.promotion.arn }
```

> **En consola AWS veras**:
> - S3 → Buckets → `ml-training-data-<suffix>` (vacio; Excel se sube
>   en Ola A) y `ml-training-artifacts-<suffix>` (artifacts + reports
>   + MLflow artifact store). Ambos con Versioning=Enabled, Encryption
>   AES256, Block public access ON.
> - S3 → Bucket `ml-training-artifacts-...` → Management → Lifecycle
>   rule → "expira versiones non-current a los 90 dias".
> - ECR → Repositories → 4: `ml-training`, `ml-training-mlflow`,
>   `ml-training-api`, `ml-training-ui` (vacios
>   hasta Ola B). Cada uno con scan-on-push y lifecycle policy (keep
>   last 10 tags + borrar untagged >7 dias); solo `ml-training-mlflow`
>   es IMMUTABLE.

#### 3.4.4 Apendear `module "storage"` en `infra/envs/prod/main.tf`

Mismo patron: pegar AL FINAL de `infra/envs/prod/main.tf`
(despues del bloque `module "network"` de #3.3.4):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "storage" {
  source  = "../../modules/storage"
  project = var.project
}
```

> **Checkpoint**: `terraform fmt && terraform validate` debe pasar.
> Storage es independiente de network (no comparte inputs) — por eso
> en Parte 4 hay una "Ola A" que aplica storage **solo**, antes que
> todo lo demas (#4.2). Asi tenes ECR listo para hacer `docker push`
> antes de levantar ECS.

> **Gotcha #3.4**: nombres de buckets S3 con uppercase o underscores rompen `validate` con `BucketName ... is not valid`. Mantener `lowercase` + guión.

---


✅ **Checkpoint documental de #3.4: buckets y repositorios ECR.**

```bash
terraform fmt -check -recursive infra/modules/storage
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.4.5 `modules/_shared/` — Trust policies compartidos

Documentos de assume-role JSON que varios modulos repetian. Cada modulo los
carga con `file()` o `templatefile()` en vez de redeclarar el mismo `data
"aws_iam_policy_document"`. Cambio puramente de organizacion: AWS provider
normaliza JSON, asi que `terraform plan` queda no-op.

**Archivos a crear en este paso** (los contenidos completos estan en #3.4.5.1):

- `infra/modules/_shared/assume-ecs-tasks.json`      — Fargate / ECS task roles (mlflow, api, ui, batch job role)
- `infra/modules/_shared/assume-lambda.json`         — Lambda execution roles (dispatcher, notifier, scheduler)
- `infra/modules/_shared/assume-ec2.json`            — EC2 instance profile (batch compute env)
- `infra/modules/_shared/assume-batch-service.json`  — AWS Batch service role
- `infra/modules/_shared/assume-github-oidc.json.tftpl` — GHA OIDC trust (cicd + consumer-iam), parametriza provider_arn/org/repo
- `infra/modules/_shared/README.md`                  — documentacion inline del directorio

> **⚠️ Importante**: en esta seccion solo creas los **6 archivos** de arriba.
> Los dos bloques HCL que siguen son **ejemplos de referencia** — te muestran
> como los modulos `mlflow`, `batch`, `lambdas`, `cicd` y `consumer-iam` van
> a consumir estos JSON mas adelante (#3.5, #3.7, #3.8, #3.11). NO los pegues
> en ningun `.tf` ahora; el codigo de cada modulo ya viene con esas referencias
> cableadas cuando llegues a su seccion.

**Ejemplo de uso (referencia — aparece dentro de cada modulo en #3.5+, no lo crees aqui):**

```hcl
resource "aws_iam_role" "ejemplo" {
  name               = "${var.project}-ejemplo"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}
```

**Ejemplo del trust GHA-OIDC con variables interpoladas (tambien referencia, vive en `cicd`/`consumer-iam`):**

```hcl
locals {
  gha_oidc_trust = templatefile("${path.module}/../_shared/assume-github-oidc.json.tftpl", {
    provider_arn = var.oidc_provider_arn
    org          = var.github_org
    repo         = var.github_repo
  })
}
```

Si en el futuro necesitas un trust nuevo (ej. RDS, EventBridge), agregalo aqui
en vez de inlinearlo en el modulo.

#### 3.4.5.1 Contenido de los archivos

`modules/_shared/assume-ecs-tasks.json`:

📝 **CREAR/COPIAR `infra/modules/_shared/assume-ecs-tasks.json`**. Copia el bloque completo.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "ecs-tasks.amazonaws.com"
      }
    }
  ]
}
```

`modules/_shared/assume-lambda.json`:

📝 **CREAR/COPIAR `infra/modules/_shared/assume-lambda.json`**. Copia el bloque completo.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      }
    }
  ]
}
```

`modules/_shared/assume-ec2.json`:

📝 **CREAR/COPIAR `infra/modules/_shared/assume-ec2.json`**. Copia el bloque completo.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "ec2.amazonaws.com"
      }
    }
  ]
}
```

`modules/_shared/assume-batch-service.json`:

📝 **CREAR/COPIAR `infra/modules/_shared/assume-batch-service.json`**. Copia el bloque completo.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "batch.amazonaws.com"
      }
    }
  ]
}
```

`modules/_shared/assume-github-oidc.json.tftpl` (template — `${provider_arn}`,
`${org}` y `${repo}` se interpolan via `templatefile()`):

📝 **CREAR/COPIAR `infra/modules/_shared/assume-github-oidc.json.tftpl`**. Copia el bloque completo.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Principal": {
        "Federated": "${provider_arn}"
      },
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": [
            "repo:${org}/${repo}:ref:refs/heads/main",
            "repo:${org}/${repo}:environment:production"
          ]
        }
      }
    }
  ]
}
```

> **Gotcha #3.4.5**: los JSON deben validar como JSON estricto (sin comentarios, sin trailing commas). Diagnostico: `jq . infra/modules/_shared/assume-ecs-tasks.json` no debe errorizar.

---

### 3.5 `modules/mlflow/` — RDS + ECS Fargate + ALB

Este modulo es el mas pesado: arma el backend de tracking (RDS Postgres),
el server MLflow en Fargate y el ALB que expone todo. Aca lockean dos
contratos criticos del codigo del trainer:

- `--allowed-hosts` enumera el DNS del ALB, el nombre de Cloud Map **y los hosts de los dos health
  checks** (`localhost` para el del container, `10.*` para el del ALB, que manda la IP de la task
  como `Host`). Pasar el flag **reemplaza** los defaults de MLflow, que traían justamente esos dos;
  si los omitís, la task nunca queda healthy y el apply muere en `timeout waiting for steady state`.
- El usuario Postgres se llama `mlflow` y la DB se llama `mlflow`
  (igual que en docker-compose local, para que el trainer no tenga que
  cambiar la connection string entre local y prod).

#### 3.5.0 Decisiones de arquitectura (rationale para experto)

*(Solo lectura. Si querés avanzar, saltá a #3.5.1 — no hay nada que hacer acá.)*

<details>
<summary>Fargate vs EC2 · RDS single-AZ vs Aurora · ALB público vs interno</summary>

**Fargate vs EC2 para el server MLflow.** El server MLflow es una
aplicación Python con varios workers y throughput modesto (decenas de
requests por minuto en nuestro uso: el trainer lo golpea unas pocas
veces por run, y los humanos abren la UI esporadicamente). Fargate
da: zero gestion de hosts, scale-to-zero para el scheduler, e
integracion nativa con IAM Task Roles (credenciales rotadas
automaticamente, sin secrets en disco). El trade-off contra EC2 es
~30% mas caro por vCPU/hora **mientras corre**, pero como el
scheduler lo apaga 80% del tiempo (16h/dia + fines de semana), en
total Fargate sale **mas barato** que una EC2 t3.small reservada 24/7.
EC2 solo gana cuando necesitas GPU o sostenidamente >10 req/s — no
es nuestro caso.

**RDS Postgres single-AZ vs Aurora Serverless v2.** Aurora Serverless
v2 fue el candidato natural: escala a 0.5 ACU minima y matchea bien
el patron stop/start. El descarte fue economico: ACU minima costaba
~$45/mes solo en compute, mas storage; RDS `db.t4g.small` cuesta
~$23/mes corriendo y $0 stopped (que es como pasa la mayoria del
tiempo gracias al scheduler de #3.10). Para un Postgres que recibe
~1000 inserts por entrenamiento y queries esporadicas de la UI, la
elasticidad de Aurora no compensa el piso de precio. Multi-AZ
tampoco aplica: el trainer es idempotente y reproducible, la perdida
de tracking metadata no rompe modelos productivos — solo perdes
historial, recuperable desde los `joblib` + `run_summary.json` en S3.
Si en el futuro el equipo crece y la UI se vuelve critica, migrar a
Aurora es trivial (`engine = "aurora-postgresql"` + cambio de
instance_class).

**ALB publico vs interno.** El ALB nace **publico** (`internal =
false`) por simplicidad operativa: el dev abre `http://<alb-dns>/`
desde el browser sin VPN, GitHub Actions golpea `<alb-dns>/api/...`
desde sus runners managed sin route adicional. La superficie de
ataque se mitiga con Security Groups (solo :80 desde Internet) y
auth basica en la app (futuro). **Post-stand-up es candidato a
hardening**: una vez que tenes VPN corporativa o AWS Client VPN
configurada, pasar a `internal = true` + Route53 record privado es
una operacion de 30 min (hardening, futuro). La promesa de
"ALB interno-only" se cumple **entonces**, no antes.

</details>

#### 3.5.1 `modules/mlflow/variables.tf`

📝 **CREAR/COPIAR `infra/modules/mlflow/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "vpc_id" { type = string }
variable "public_subnet_ids" { type = list(string) }
variable "private_subnet_ids" { type = list(string) }
variable "sg_alb_id" { type = string }
variable "sg_mlflow_id" { type = string }
variable "sg_rds_id" { type = string }
variable "rds_instance_class" { type = string }
variable "rds_allocated_storage_gb" {
  type    = number
  default = 20
}
variable "mlflow_image" { type = string }
variable "artifacts_bucket" { type = string }
variable "artifacts_bucket_arn" { type = string }
variable "log_retention_days" { type = number }

# --- Credencial + ciclo de vida del RDS -------------------------------------
# La credencial NO se genera aca: nace en `infra/envs/prod/rds_secret.tf` (raiz)
# para sobrevivir a `task teardown`, que destruye este modulo entero. Ver #3.5.2.a
# y ADR-009. El modulo solo la RECIBE.

variable "rds_password" {
  description = "Password master del RDS. Viene de random_password.rds en la raiz."
  type        = string
  sensitive   = true
}

variable "rds_password_secret_arn" {
  description = "ARN del secret de Secrets Manager con la password. Lo consumen el exec role (iam.tf) y el container (ecs.tf)."
  type        = string
}

variable "rds_snapshot_identifier" {
  description = "Backup desde el que RESTAURAR al crear la instancia. Vacio = instancia nueva y vacia. Lo inyectan `task deploy` y `task ops:rebuild` via resolve_restore_snapshot() (#8.5)."
  type        = string
  default     = ""
}

variable "rds_deletion_protection" {
  description = "deletion_protection del RDS. Default true (protectivo). teardown/destroy lo levantan por AWS CLI antes del destroy."
  type        = bool
  default     = true
}

variable "rds_skip_final_snapshot" {
  description = "skip_final_snapshot del RDS. Default false (protectivo). teardown/destroy lo pasan TRUE porque ya tomaron un backup verificado ANTES (#8.5)."
  type        = bool
  default     = false
}

variable "rds_final_snapshot_identifier" {
  description = "Identificador del snapshot final (solo si rds_skip_final_snapshot=false). Vacio = <project>-mlflow-final."
  type        = string
  default     = ""
}
variable "public_access" {
  type    = bool
  default = false
}

variable "operator_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && cidr != "0.0.0.0/0"])
    error_message = "Usar CIDR IPv4 de operadores, nunca 0.0.0.0/0."
  }
}

variable "certificate_arn" {
  type    = string
  default = ""
}

variable "public_hostname" {
  type    = string
  default = ""
}

variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}


variable "mlflow_app_secret_arn" {
  type = string
}

variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
variable "mlflow_admin_secret_arn" { type = string }
variable "mlflow_session_secret_arn" { type = string }
variable "db_admin_security_group_id" { type = string }
variable "enable_https" {
  type        = bool
  default     = false
  description = "Decisión de configuración conocida al planificar, independiente del ARN ACM calculado."
}
```

> **Las seis `rds_*` no son opcionales.** `rds.tf` (#3.5.2.a) usa cinco de ellas y
> `iam.tf`/`ecs.tf` (#3.5.2.d-e) usan `rds_password_secret_arn`. Si falta alguna,
> `terraform validate` corta con `Reference to undeclared input variable`. Y si las
> declarás pero no las cableás en #3.5.4, el `-var "rds_skip_final_snapshot=true"` de
> `task teardown` queda en no-op: el **segundo** teardown falla con
> `DBSnapshotAlreadyExists` sobre `<project>-mlflow-final` — justo el fallo que el
> diseño de #8.5 existe para evitar.

#### 3.5.2 `modules/mlflow/` (split en 5 archivos)

Este modulo es el mas grande de la guia (~270 lineas). En el **repo
real** esta **split en 5 archivos** (consistente con #3.1):

- `rds.tf` ← sub-bloque 3.5.2.a (`data "aws_region"` + Postgres + Secrets Manager)
- `alb.tf` ← sub-bloque 3.5.2.b (ALB + target group + listener)
- `iam.tf` ← sub-bloque 3.5.2.d (roles ECS exec/task + policies)
- `ecs.tf` ← sub-bloques 3.5.2.c + 3.5.2.e (cluster + service discovery + task def + service)
- `main.tf` ← **vacio en el repo real** (solo existe como placeholder por convencion; el `data "aws_region" "current" {}` vive en `rds.tf`). Podes dejarlo sin crear o crearlo vacio.

Lee los 5 sub-bloques en orden, pegando cada uno **en su archivo
correspondiente** (cada bloque trae como primera linea un comentario
`# infra/modules/mlflow/<archivo>.tf` que indica el destino). Si
preferis un archivo unico, podes concatenar todos en `main.tf` y
borrar los otros — Terraform los procesa igual.

##### 3.5.2.a — `rds.tf` — RDS Postgres (subnet group + instance)

> ⚠️ **La credencial master NO va en este modulo.** Antes de pegar `rds.tf`,
> crear `infra/envs/prod/rds_secret.tf` (raiz, fuera de `modules/`):
>
> 📝 **CREAR/COPIAR `infra/envs/prod/rds_secret.tf`**. Copia el bloque completo.
>
> ```hcl
> # infra/envs/prod/rds_secret.tf
> # Vive en la RAIZ para SOBREVIVIR a `task ops:teardown`, que destruye
> # module.mlflow (el RDS incluido). Si la password se destruyera con el modulo,
> # el rebuild generaria una nueva y no coincidiria con la del snapshot
> # restaurado -> el rebuild fallaria hasta rotar la credencial. Ver #8.5.
> resource "random_password" "rds" {
>   length  = 32
>   special = false # algunos chars rompen connection strings -> evitar
> }
>
> resource "aws_secretsmanager_secret" "rds" {
>   name = "${var.project}-rds-password"
> }
>
> resource "aws_secretsmanager_secret_version" "rds" {
>   secret_id     = aws_secretsmanager_secret.rds.id
>   secret_string = random_password.rds.result
> }
>
> resource "random_password" "app" {
>   for_each = toset(["mlflow", "forecast"])
>   length   = 32
>   special  = false
> }
> resource "aws_secretsmanager_secret" "app" {
>   for_each = toset(["mlflow", "forecast"])
>   name     = "${var.project}-${each.key}-app-password"
> }
> resource "aws_secretsmanager_secret_version" "app" {
>   for_each      = toset(["mlflow", "forecast"])
>   secret_id     = aws_secretsmanager_secret.app[each.key].id
>   secret_string = random_password.app[each.key].result
> }
> resource "random_password" "mlflow_auth" {
>   for_each = toset(["admin", "trainer", "reader", "promoter", "session"])
>   length   = 48
>   special  = false
> }
> resource "aws_secretsmanager_secret" "mlflow_auth" {
>   for_each                = random_password.mlflow_auth
>   name                    = "${var.project}-mlflow-${each.key}-auth"
>   recovery_window_in_days = 30
> }
> resource "aws_secretsmanager_secret_version" "mlflow_auth" {
>   for_each      = random_password.mlflow_auth
>   secret_id     = aws_secretsmanager_secret.mlflow_auth[each.key].id
>   secret_string = each.value.result
> }
> ```
>
> Estos tres recursos los consume el bloque `module "mlflow"` de **#3.5.4**, que ya
> viene con las seis `rds_*` cableadas — no hay que agregar nada a mano ahi.
>
> `module.api` (#3.12.9) tambien toma `rds_password_secret_arn = aws_secretsmanager_secret.rds.arn`
> directamente de la raiz (antes venia por un output de `module.mlflow`, ya removido).
>
> **Si venis de una version anterior** donde estos 3 recursos vivian dentro de
> `module.mlflow`, correr **una sola vez** antes del primer apply:
>
> ```bash
> task infra:migrate-rds-secret   # terraform state mv, NO recrea nada
> task infra:plan                 # debe salir sin cambios en el RDS ni en la password
> ```
>
> Es `state mv` a proposito: un apply directo veria los recursos viejos como "a
> destruir" y los nuevos como "a crear" → **password nueva y RDS vivo inaccesible**.

> 📂 **Pegar este bloque en**: `infra/modules/mlflow/rds.tf`
> (incluye el `data "aws_region" "current" {}` — en el repo real ese
> data source vive aca, no en `main.tf`).

`random_password` + Secrets Manager evita hardcodear el password en HCL y evita
mostrarlo en salidas normales, pero **no evita que exista en el state**:
`random_password.result` y `secret_string` son atributos del estado. Por eso el
bucket de tfstate es un activo sensible, cifrado, versionado y con acceso
mínimo. **Ambos recursos viven en la raiz**
(`infra/envs/prod/rds_secret.tf`), **no en este modulo**: `task teardown`
destruye `module.mlflow` con el RDS dentro, y si la credencial se fuera con el,
el `rebuild` generaria una password nueva incompatible con la del backup
restaurado. El modulo las recibe como `var.rds_password` y
`var.rds_password_secret_arn`. Ver #8.5 "Ciclo backup → restauración".
`subnet_group` en private subnets x2
porque RDS exige 2 AZs aunque sea single-AZ. `skip_final_snapshot` y
`deletion_protection` son **variables con defaults protectivos**
(`deletion_protection=true`, `skip_final_snapshot=false`): el RDS arranca
protegido, de modo que un `terraform destroy` corrido a mano igual deja copia.
`task destroy`/`task teardown` levantan la protección vía AWS CLI
(`aws rds modify-db-instance --no-deletion-protection`, helper
`lift_rds_protection` en `tasks/lib/nuke.sh`) y pasan
`rds_skip_final_snapshot=true`, porque ellos ya tomaron un **backup verificado
antes** de empezar a destruir (#8.5).

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `random_password.rds` | **(local Terraform)** | No es un recurso AWS — Terraform genera un string aleatorio en memoria. En Console serias VOS quien tipea un password en el wizard de RDS. |
| `aws_secretsmanager_secret` + `_version` | **Secrets Manager** | `Secrets Manager > Secrets > Store a new secret > Other type`. **Key/value**: pega el password. **Name**: `ml-training-rds-password`. Encryption: `aws/secretsmanager` (default). |
| `aws_db_subnet_group.mlflow` | **RDS** | `RDS > Subnet groups > Create DB subnet group`. **Name**: `ml-training-rds-subnets`. **VPC**: la tuya. **AZs**: las 2 que tenes. **Subnets**: las 2 private. |
| `aws_db_instance.mlflow` | **RDS** | `RDS > Databases > Create database`. **Standard create > PostgreSQL > 15.x**. **Templates**: Production (o Dev/Test si querés single-AZ). **DB identifier**: `ml-training-mlflow`. **Master username**: `mlflow`. **Master password**: pega el secret. **Instance class**: `db.t4g.small`. **Storage**: 20 GB gp3. **Connectivity > VPC**: la tuya. **Subnet group**: el creado arriba. **VPC SGs**: `sg-rds`. **Public access**: No. **Backup retention**: 7 days. |

**Conceptualmente**:
- **RDS** = Postgres **managed** (backups, parches, replicación a cargo de AWS); vos solo usás la endpoint que te da.
- **Por qué Postgres acá**: MLflow lo usa como **backend store** (metadata de runs: params, metrics, tags). Los artifacts pesados (`.joblib`, `.html`) van a **S3**, no a Postgres — así la DB no crece a TB.
- **Por qué Secrets Manager y no env var**: el password queda **rotable** sin re-deploy y no aparece en plano en `terraform.tfstate` (solo el ARN).
- **`skip_final_snapshot` + `deletion_protection`**: variables con defaults protectivos (`deletion_protection=true`, `skip_final_snapshot=false`) → el RDS arranca protegido y un destroy manual igual deja copia. No hay que tocarlos: `task teardown`/`task destroy` levantan la protección por CLI (`lift_rds_protection`) y pasan `rds_skip_final_snapshot=true` porque ya respaldaron antes de destruir.
- **`snapshot_identifier`** (restauración): vacío = instancia nueva y vacía; con valor, el RDS **se crea a partir de ese backup**. Lo inyectan `task deploy` y `task ops:rebuild` vía `resolve_restore_snapshot()`. Lleva `ignore_changes` **obligatorio** porque es *ForceNew*: sin él, un apply posterior sin el mismo `-var` recrearía la instancia y perdería lo restaurado. Ver #8.5.

</details>

📝 **CREAR/COPIAR `infra/modules/mlflow/rds.tf`**. Copia el bloque completo.

```hcl
data "aws_region" "current" {}

resource "aws_db_subnet_group" "mlflow" {
  name       = "${var.project}-rds-subnets"
  subnet_ids = var.private_subnet_ids
}

resource "aws_db_instance" "mlflow" {
  identifier             = "${var.project}-mlflow"
  engine                 = "postgres"
  engine_version         = "15"
  instance_class         = var.rds_instance_class
  allocated_storage      = var.rds_allocated_storage_gb
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "mlflow"
  username               = "mlflow"
  password               = var.rds_password
  db_subnet_group_name   = aws_db_subnet_group.mlflow.name
  vpc_security_group_ids = [var.sg_rds_id, var.db_admin_security_group_id]
  publicly_accessible    = false
  apply_immediately      = true

  deletion_protection       = var.rds_deletion_protection
  skip_final_snapshot       = var.rds_skip_final_snapshot
  final_snapshot_identifier = var.rds_skip_final_snapshot ? null : (var.rds_final_snapshot_identifier != "" ? var.rds_final_snapshot_identifier : "${var.project}-mlflow-final")

  snapshot_identifier = var.rds_snapshot_identifier != "" ? var.rds_snapshot_identifier : null

  backup_retention_period = 7
  backup_window           = "06:00-07:00"
  maintenance_window      = "Mon:07:00-Mon:08:00"

  tags = { Name = "${var.project}-mlflow" }

  lifecycle {
    ignore_changes = [snapshot_identifier]
  }
}
```

##### 3.5.2.b — `alb.tf` — ALB (load balancer + target group + listener)

> 📂 **Pegar este bloque en**: `infra/modules/mlflow/alb.tf`

Un solo ALB sirve MLflow, API y UI — el listener default va a MLflow,
que agregan sus `listener_rule` por prefijo desde #3.12. `idle_timeout=60` es
suficiente para ML training UI; subir si subis dashboards pesados.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_lb.main` | **EC2 > Load Balancers** | `Create Load Balancer > Application Load Balancer`. **Name**: `ml-training-alb`. **Scheme**: Internet-facing. **VPC**: la tuya. **Mappings**: ambas public subnets. **SGs**: `sg-alb`. **Listener**: HTTP :80 (HTTPS: hardening, futuro). |
| `aws_lb_target_group.mlflow` | **EC2 > Target Groups** | `Create target group > IP addresses` (no Instances — Fargate usa IPs, no EC2 IDs). **Name**: `ml-training-tg-mlflow`. **Protocol/port**: HTTP/5000. **VPC**: la tuya. **Health check**: HTTP path `/health`, port 5000, healthy=2, unhealthy=5. |
| `aws_lb_listener.http` | **EC2 > Load Balancers > [tu ALB] > Listeners** | `Add listener`. **Protocol/port**: HTTP/80. **Default action**: Forward to → target group `ml-training-tg-mlflow`. |

**Conceptualmente**:
- **ALB** = el portero público: recibe HTTP :80 desde Internet y lo enruta a un target group según reglas (path, host, query).
- **Target Group** = lista de IPs con **health check** propio (`/health` cada 30s; 5 fallos → unhealthy). Por eso un scale-up tarda ~3 min: el ALB manda tráfico recién cuando el check pasa 2 veces.
- **Listener** = qué hacer con el tráfico de un puerto. El default forwarea todo a MLflow; en #3.12 se agregan **listener rules** por path (`/api/*`, `/app/*` → otros TG). Así UN ALB sirve varios services.
- **Por qué un solo ALB**: ~$16/mes base; con reglas por path sirve varios services. Multi-ALB solo si necesitás aislamiento total.

</details>

📝 **CREAR/COPIAR `infra/modules/mlflow/alb.tf`**. Copia el bloque completo.

```hcl
resource "aws_lb" "main" {
  name               = "${var.project}-alb"
  internal           = !var.public_access
  load_balancer_type = "application"
  security_groups    = [var.sg_alb_id]
  subnets            = var.public_access ? var.public_subnet_ids : var.private_subnet_ids
  idle_timeout       = 60
  access_logs {
    bucket  = aws_s3_bucket.access_logs.id
    prefix  = "alb"
    enabled = true
  }
  depends_on = [aws_s3_bucket_policy.access_logs]
  lifecycle {
    precondition {
      condition     = !var.public_access || (var.certificate_arn != "" && var.cognito != null && var.public_hostname != "")
      error_message = "Exposición pública requiere certificado ACM, hostname y Cognito."
    }
    precondition {
      condition     = var.cognito == null || var.certificate_arn != ""
      error_message = "Cognito requiere listener HTTPS."
    }
  }
}

resource "aws_lb_target_group" "mlflow" {
  name        = "${var.project}-tg-mlflow"
  port        = 5000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    enabled             = true
    path                = "/health"
    port                = "5000"
    matcher             = "200"
    interval            = 30
    timeout             = 10
    healthy_threshold   = 2
    unhealthy_threshold = 5
  }
  deregistration_delay = 30
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = "80"
  protocol          = "HTTP"

  default_action {
    type = var.enable_https ? "redirect" : "fixed-response"
    dynamic "redirect" {
      for_each = var.enable_https ? [1] : []
      content {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
    dynamic "fixed_response" {
      for_each = !var.enable_https ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
        message_body = "Configure HTTPS and authentication before access"
      }
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = var.enable_https ? 1 : 0
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  certificate_arn   = var.certificate_arn
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"

  default_action {
    type             = "forward"
    order            = 2
    target_group_arn = aws_lb_target_group.mlflow.arn
  }
}
```

##### 3.5.2.c — `ecs.tf` (parte 1/2) — ECS cluster + Service Discovery

> 📂 **Pegar este bloque en**: `infra/modules/mlflow/ecs.tf`
> (es la **primera mitad** del archivo; la segunda mitad —log group +
> task def + service— viene en #3.5.2.e y se pega **a continuacion**
> en el mismo `ecs.tf`).

Cluster compartido por MLflow, API y UI (un cluster, tres services).
`containerInsights=disabled` ahorra ~$2/mes (logs custom-metricas a
CloudWatch); activar si necesitas tracing detallado. Service Discovery
publica `mlflow.ml-training.local:5000` internamente para que el trainer en Batch
no tenga que conocer el ALB DNS.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_ecs_cluster.main` | **ECS** | `ECS > Clusters > Create cluster`. **Name**: `ml-training-cluster`. **Infrastructure**: AWS Fargate (no EC2). **Monitoring > Container Insights**: disabled (Off). |
| `aws_service_discovery_private_dns_namespace.main` | **Cloud Map** | `AWS Cloud Map > Namespaces > Create namespace`. **Name**: `ml-training.local`. **Type**: API calls and DNS queries in VPC. **VPC**: la tuya. |
| `aws_service_discovery_service.mlflow` | **Cloud Map** | Dentro del namespace: `Create service`. **Name**: `mlflow`. **DNS records**: A record, TTL 10s. **Routing policy**: MULTIVALUE. |

**Conceptualmente**:
- **ECS Cluster** = entidad organizadora de services + tasks. Aunque sea Fargate (sin EC2), igual necesitás un cluster. Es gratis: pagás las tasks, no el cluster.
- **Cloud Map / Service Discovery** = DNS interno automático de la VPC. El service `mlflow` (3.5.2.e) registra solo la IP de cada task, así otro container resuelve `mlflow.ml-training.local` sin importar los re-deploys.
- **Por qué no el ALB DNS directo**: clientes EXTERNOS (browser, GHA) → ALB; clientes INTERNOS (trainer en Batch) → Cloud Map, conexión task-to-task más barata y rápida (sin roundtrip por el ALB).

</details>

📝 **CREAR/COPIAR `infra/modules/mlflow/ecs.tf`**. Copia el bloque completo.

```hcl
resource "aws_ecs_cluster" "main" {
  name = "${var.project}-cluster"
  setting {
    name  = "containerInsights"
    value = "disabled" # ahorra ~$2/mes; activar si necesitas tracing detallado
  }
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  name        = "${var.project}.local"
  description = "Service discovery interno"
  vpc         = var.vpc_id
}

resource "aws_service_discovery_service" "mlflow" {
  name = "mlflow"

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main.id
    dns_records {
      ttl  = 10
      type = "A"
    }
    routing_policy = "MULTIVALUE"
  }
}
```

##### 3.5.2.d — `iam.tf` — IAM (execution role + task role)

> 📂 **Pegar este bloque en**: `infra/modules/mlflow/iam.tf`

ECS Fargate distingue dos roles:
- **exec role**: lo asume el agente Fargate ANTES del container —
  permite pullear de ECR, escribir logs, leer secrets.
- **task role**: lo asume el container — permite acceso a S3
  artifacts. Por que separados: si el container es comprometido, el
  atacante solo obtiene los perms del task role (no ECR/Secrets).

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_iam_role.mlflow_exec` + attachment + inline policy | **IAM** | `IAM > Roles > Create role`. **Trusted entity**: AWS service > **Elastic Container Service Task**. **Permissions**: `AmazonECSTaskExecutionRolePolicy` (managed) + inline policy custom para `secretsmanager:GetSecretValue` sobre el secret RDS. **Role name**: `ml-training-mlflow-exec`. |
| `aws_iam_role.mlflow_task` + inline policy | **IAM** | Mismo wizard. **Role name**: `ml-training-mlflow-task`. **Permissions**: inline policy con `s3:GetObject/PutObject/DeleteObject/ListBucket` sobre el bucket `ml-training-artifacts-*`. |

**Conceptualmente — exec role vs task role es defense-in-depth**:
- **Exec role**: lo usa el agente Fargate ANTES de tu código — `docker pull` de ECR, `kms:Decrypt` del secret, logs a CloudWatch. El código de MLflow nunca ve esas creds.
- **Task role**: lo usa **tu container** corriendo (creds temporales vía metadata endpoint). Un `boto3.client('s3')` adentro usa estas.
- **El ataque que bloquea**: un RCE en MLflow **solo** obtiene el task role (S3 artifacts), **no** Secrets Manager ni ECR (esos son del exec role, fuera del container).
- **Trust policy `ecs-tasks.amazonaws.com`**: solo ECS Fargate puede asumir el rol (no usuarios ni otros services).

</details>

📝 **CREAR/COPIAR `infra/modules/mlflow/iam.tf`**. Copia el bloque completo.

```hcl
resource "aws_iam_role" "mlflow_exec" {
  name               = "${var.project}-mlflow-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "mlflow_exec" {
  role       = aws_iam_role.mlflow_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "mlflow_exec_secret" {
  role = aws_iam_role.mlflow_exec.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [var.mlflow_app_secret_arn, var.mlflow_admin_secret_arn, var.mlflow_session_secret_arn]
    }]
  })
}

resource "aws_iam_role" "mlflow_task" {
  name               = "${var.project}-mlflow-task"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy" "mlflow_task_s3" {
  role = aws_iam_role.mlflow_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "s3:GetObject", "s3:PutObject", "s3:DeleteObject",
        "s3:ListBucket"
      ]
      Resource = [
        var.artifacts_bucket_arn,
        "${var.artifacts_bucket_arn}/*"
      ]
    }]
  })
}
```

> **Nota — assume policy centralizada**: los trust policies (`ecs-tasks`, `ec2`,
> `lambda`, `batch-service`, GHA-OIDC) viven como JSON estático en
> `infra/modules/_shared/`; cada módulo hace `file("${path.module}/../_shared/<archivo>.json")`.
> Antes se redeclaraban copy-paste en mlflow/api/batch — ahora una sola fuente, sin drift.

##### 3.5.2.e — `ecs.tf` (parte 2/2) — Log group + Task Definition + Service

> 📂 **Pegar este bloque en**: `infra/modules/mlflow/ecs.tf`
> **a continuacion** de #3.5.2.c (mismo archivo, debajo de los
> recursos `aws_ecs_cluster` + `aws_service_discovery_*`).

El task-def encapsula la receta del container (imagen, comando,
healthcheck, secrets). El service mantiene N replicas corriendo
(`desiredCount=1`) y se conecta al ALB target group. `ignore_changes
= [desired_count]` permite al scheduler bajar a 0 sin que el siguiente
`terraform apply` lo vuelva a subir.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_cloudwatch_log_group.mlflow` | **CloudWatch** | `CloudWatch > Log groups > Create log group`. **Name**: `/ecs/ml-training/mlflow`. **Retention**: 30 days (var.log_retention_days). |
| `aws_ecs_task_definition.mlflow` | **ECS** | `ECS > Task definitions > Create new task definition (JSON)`. **Family**: `ml-training-mlflow`. **Launch type**: Fargate. **OS/Arch**: Linux/x86_64. **CPU/Memory**: 1 vCPU / 3 GB (rightsizing de #9.4.2; antes 2 vCPU / 4 GB). **Task role**: el `mlflow_task` que creaste. **Task exec role**: el `mlflow_exec`. **Container**: name `mlflow`, image `<ecr-url>:v3.12.0`, port 5000, command `mlflow server ...`, env vars + secret `RDS_PASSWORD` desde Secrets Manager, log config awslogs, healthcheck `python urllib /health`. |
| `aws_ecs_service.mlflow` | **ECS** | `Cluster > Create service`. **Launch type**: Fargate. **Task definition**: el de arriba (latest revision). **Service name**: `mlflow`. **Desired tasks**: 1. **Networking > VPC**: la tuya, **subnets**: private, **SG**: `sg-mlflow`, **Public IP**: Disabled. **Load balancing**: enable, target group: `ml-training-tg-mlflow`. **Service discovery**: enable, namespace `ml-training.local`, service `mlflow`. |

**Conceptualmente — la trinidad ECS**:
- **Log group**: los stdout/stderr del container en CloudWatch (un stream por task, 30 días). Para debug post-mortem.
- **Task definition**: la "receta" inmutable (imagen, recursos, network, env). Cada cambio crea una revisión (`:1`, `:2`…); rollback = apuntar el service a una anterior.
- **Service**: el "manager" que mantiene N tasks vivas (self-healing) y hace **rolling deployment** (arranca la nueva, espera healthcheck, recién mata la vieja).
- **`ignore_changes = [desired_count]`**: clave — el scheduler (#3.10) baja a `0`/sube a `1`; sin esto, el próximo `terraform apply` lo re-encendería deshaciendo el scheduler.

</details>

📝 **AGREGAR al final de `infra/modules/mlflow/ecs.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_cloudwatch_log_group" "mlflow" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/mlflow"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_task_definition" "mlflow" {
  family                   = "${var.project}-mlflow"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "1024" # 1 vCPU
  memory                   = "3072" # 3 GB
  execution_role_arn       = aws_iam_role.mlflow_exec.arn
  task_role_arn            = aws_iam_role.mlflow_task.arn

  container_definitions = jsonencode([
    {
      name         = "mlflow"
      image        = var.mlflow_image
      essential    = true
      portMappings = [{ containerPort = 5000, protocol = "tcp" }]
      command      = ["python", "/opt/mlflow/start_server.py"]
      secrets = [{ name = "MLFLOW_ADMIN_PASSWORD", valueFrom = var.mlflow_admin_secret_arn },
        { name      = "MLFLOW_FLASK_SERVER_SECRET_KEY", valueFrom = var.mlflow_session_secret_arn }, {
          name      = "RDS_PASSWORD"
          valueFrom = var.mlflow_app_secret_arn
      }]
      environment = [
        { name = "RDS_HOST", value = aws_db_instance.mlflow.address },
        { name = "ARTIFACTS_DESTINATION", value = "s3://${var.artifacts_bucket}/artifacts" },
        { name = "TRACKING_ALLOWED_HOSTS", value = "${var.public_hostname},${aws_lb.main.dns_name},localhost,localhost:*,127.0.0.1,127.0.0.1:*,10.*" },
        { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.mlflow.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "mlflow"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "python -c 'import urllib.request,sys; sys.exit(0 if urllib.request.urlopen(\"http://localhost:5000/health\",timeout=3).status==200 else 1)'"]
        interval    = 30
        timeout     = 5
        retries     = 5
        startPeriod = 60
      }
    }
  ])
}

resource "aws_ecs_service" "mlflow" {
  name            = "mlflow"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.mlflow.arn
  desired_count   = var.database_bootstrap_complete ? 1 : 0
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  # El ALB no chequea hasta que MLflow conecto con el RDS (frio tras un rebuild).
  health_check_grace_period_seconds = 120

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_mlflow_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.certificate_arn != "" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.mlflow.arn
      container_name   = "mlflow"
      container_port   = 5000
    }
  }
  service_registries {
    registry_arn = aws_service_discovery_service.mlflow.arn
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
  depends_on = [aws_lb_listener.http, aws_lb_listener.https]
}
```

> **Checkpoint despues de pegar 3.5.2.a-e**: ejecutar
> `terraform fmt infra/modules/mlflow/` (sobre el **directorio**, no
> un archivo — asi formatea los 4 archivos: `rds.tf`, `alb.tf`,
> `ecs.tf`, `iam.tf`). Si reformatea sin errores, los bloques quedaron
> bien pegados. Despues `terraform -chdir=infra/modules/mlflow init
> -backend=false && terraform -chdir=infra/modules/mlflow validate`
> debe terminar con `Success! The configuration is valid.`

#### 3.5.3 `modules/mlflow/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/mlflow/outputs.tf`**. Copia el bloque completo.

```hcl
output "tracking_uri" { value = var.public_hostname != "" ? "https://${var.public_hostname}" : "http://${aws_lb.main.dns_name}" }
output "internal_tracking_uri" { value = "http://mlflow.${var.project}.local:5000" }
output "alb_dns" { value = aws_lb.main.dns_name }
output "alb_arn_suffix" { value = aws_lb.main.arn_suffix } # para CloudWatch dimensions
output "alb_listener_arn" { value = var.enable_https ? aws_lb_listener.https[0].arn : aws_lb_listener.http.arn }
output "cluster_id" { value = aws_ecs_cluster.main.id }
output "cluster_name" { value = aws_ecs_cluster.main.name }
output "service_name" { value = aws_ecs_service.mlflow.name }
output "rds_instance_id" { value = aws_db_instance.mlflow.id }

output "service_discovery_namespace_id" {
  description = "ID del namespace privado <project>.local para registrar la API."
  value       = aws_service_discovery_private_dns_namespace.main.id
}
output "rds_address" {
  description = "Host del RDS (la API monta su DATABASE_URL hacia la base forecasts)."
  value       = aws_db_instance.mlflow.address
}
output "alb_zone_id" { value = aws_lb.main.zone_id }
```

> **En consola AWS veras**:
> - RDS → Databases → `ml-training-mlflow` (engine=postgres15.4,
>   db.t4g.small, 20GB gp3, Single-AZ, Status=Available). **Es la unica
>   pieza con storage persistente del Model Registry** — hostea la base de
>   MLflow Y la base `forecasts` de la API. Apagarla con `task sleep` no
>   borra data, solo deja de cobrar compute.
> - EC2 → Load Balancers → `ml-training-alb` (internet-facing). DNS
>   `ml-training-alb-XXXX.us-east-1.elb.amazonaws.com` — este es el
>   `MLFLOW_ALB_DNS` que va a las GitHub vars.
> - EC2 → Target Groups → `ml-training-tg-mlflow` (health=200 en `/health`).
> - ECS → Clusters → `ml-training-cluster` → Services → `mlflow`
>   (desiredCount=1, runningCount=1, healthy).
> - ECS → Task Definitions → `ml-training-mlflow:N` (imagen custom de
>   ECR, env vars MLFLOW_BACKEND_STORE_URI + ARTIFACT_STORE).
> - Cloud Map (Service Discovery) → Namespaces → `<project>.local`
>   (interno, para que api/batch resuelvan `mlflow.ml-training.local:5000`).
> - Secrets Manager → `ml-training-rds-password` (con KMS aws/secretsmanager).
> - CloudWatch → Log groups → `/ecs/ml-training/mlflow` (logs Fargate).

#### 3.5.4 Apendear `module "mlflow"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues de
`module "storage"` de #3.4.4):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "mlflow" {
  enable_https                = var.public_hostname != ""
  db_admin_security_group_id  = aws_security_group.db_admin_target.id
  mlflow_admin_secret_arn     = aws_secretsmanager_secret.mlflow_auth["admin"].arn
  mlflow_session_secret_arn   = aws_secretsmanager_secret.mlflow_auth["session"].arn
  public_access               = var.public_access
  operator_cidrs              = var.operator_cidrs
  certificate_arn             = local.tracking_certificate
  public_hostname             = var.public_hostname
  cognito                     = local.tracking_cognito
  database_bootstrap_complete = var.database_bootstrap_complete
  mlflow_app_secret_arn       = aws_secretsmanager_secret.app["mlflow"].arn
  source                      = "../../modules/mlflow"

  project              = var.project
  vpc_id               = module.network.vpc_id
  public_subnet_ids    = module.network.public_subnet_ids
  private_subnet_ids   = module.network.private_subnet_ids
  sg_alb_id            = module.network.sg_alb_id
  sg_mlflow_id         = module.network.sg_mlflow_id
  sg_rds_id            = module.network.sg_rds_id
  rds_instance_class   = var.rds_instance_class
  mlflow_image         = lookup(var.release_images, "mlflow", "${module.storage.ecr_mlflow_url}:${var.mlflow_image_tag}")
  artifacts_bucket     = module.storage.artifacts_bucket
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  log_retention_days   = var.log_retention_days

  # Credencial: nace en infra/envs/prod/rds_secret.tf (raiz), NO en el modulo.
  rds_password            = random_password.rds.result
  rds_password_secret_arn = aws_secretsmanager_secret.rds.arn

  # Ciclo de vida: los tres defaults son protectivos; teardown/destroy los
  # sobreescriben por -var (#8.5). Sin cablearlos, esos -var son no-op.
  rds_snapshot_identifier       = var.rds_snapshot_identifier
  rds_deletion_protection       = var.rds_deletion_protection
  rds_skip_final_snapshot       = var.rds_skip_final_snapshot
  rds_final_snapshot_identifier = var.rds_final_snapshot_identifier
}
```

> [!IMPORTANT]
> **`infra/envs/prod/rds_secret.tf` tiene que existir ANTES de pegar este bloque.** Su
> contenido está en el aviso de #3.5.2.a. Es una dependencia de orden real: este `module
> "mlflow"` referencia `random_password.rds` y `aws_secretsmanager_secret.rds`, que viven
> en la raíz. Si no lo creaste, `validate` corta con `Reference to undeclared resource`.

> **Checkpoint**: este es el **primer modulo con dependencias** —
> consume outputs de `module.network` (VPC, subnets, SGs) y
> `module.storage` (ECR url, bucket de artifacts). Si `terraform
> validate` falla con "Unsupported attribute" o "Reference to
> undeclared module", revisa que pegaste #3.3.4 y #3.4.4 antes que
> esto.

> **Gotcha #3.5**: el módulo está SPLIT en 5 archivos (`alb.tf` / `ecs.tf` / `iam.tf` / `rds.tf` / `main.tf`). Pegarlos todos en `main.tf` funciona pero diverge del repo (ver #3.5.2).

---


✅ **Checkpoint documental de #3.5: RDS, ALB y servicio MLflow.**

```bash
terraform fmt -check -recursive infra/modules/mlflow
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

#### 3.5.90 `modules/mlflow/access_logs.tf` — accesos auditables

📝 **CREAR/COPIAR `infra/modules/mlflow/access_logs.tf`** antes de validar el módulo.

```hcl
data "aws_caller_identity" "logging" {}
resource "aws_s3_bucket" "access_logs" {
  bucket = "${var.project}-alb-logs-${data.aws_caller_identity.logging.account_id}"
  lifecycle {
    prevent_destroy = true
  }
}
resource "aws_s3_bucket_public_access_block" "access_logs" {
  bucket                  = aws_s3_bucket.access_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_server_side_encryption_configuration" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
resource "aws_s3_bucket_policy" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "logdelivery.elasticloadbalancing.amazonaws.com" }
      Action    = "s3:PutObject"
      Resource  = "${aws_s3_bucket.access_logs.arn}/alb/AWSLogs/${data.aws_caller_identity.logging.account_id}/*"
      }, {
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.access_logs.arn, "${aws_s3_bucket.access_logs.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}
```

#### 3.5.91 Inicio autenticado de MLflow

Solo MLflow recibe el usuario administrador y la clave de sesión. Trainer y API reciben identidades distintas; nunca la contraseña de RDS ni la de admin de MLflow.

📝 **CREAR/COPIAR `docker/mlflow/start_server.py`:**

```python
from __future__ import annotations

import configparser
import os
from pathlib import Path
from urllib.parse import quote

password = quote(os.environ.pop("RDS_PASSWORD"), safe="")
host = os.environ["RDS_HOST"]
base = f"postgresql://mlflow_app:{password}@{host}:5432"
os.environ["PGSSLMODE"] = "verify-full"
os.environ["PGSSLROOTCERT"] = "/etc/ssl/certs/rds-global-bundle.pem"
os.environ["MLFLOW_BACKEND_STORE_URI"] = base + "/mlflow"
conf = configparser.ConfigParser(interpolation=None)
conf["mlflow"] = {
    "default_permission": "NO_PERMISSIONS",
    "database_uri": base + "/mlflow_auth",
    "admin_username": "admin",
    "admin_password": os.environ.pop("MLFLOW_ADMIN_PASSWORD"),
    "authorization_function": "mlflow.server.auth:authenticate_request_basic_auth",
}
path = Path("/tmp/mlflow-auth.ini")
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as handle:
    conf.write(handle)
os.environ["MLFLOW_AUTH_CONFIG_PATH"] = str(path)
os.execvp(
    "mlflow",
    [
        "mlflow",
        "server",
        "--app-name",
        "basic-auth",
        "--host",
        "0.0.0.0",
        "--port",
        "5000",
        "--serve-artifacts",
        "--artifacts-destination",
        os.environ["ARTIFACTS_DESTINATION"],
        "--allowed-hosts",
        os.environ["TRACKING_ALLOWED_HOSTS"],
    ],
)
```

#### 3.5.92 Bootstrap de las bases y permisos

En una instalación nueva crea las bases y sus roles; no migra automáticamente tablas históricas de un administrador. En un restore se conservan roles y se ejecutan las pruebas antes de reabrir.

📝 **CREAR/COPIAR `scripts/bootstrap_database_roles.py`:**

```python
from __future__ import annotations

import os

import boto3
import psycopg2
from psycopg2 import sql


def connect(database, user, password):
    return psycopg2.connect(
        host=os.environ["PGHOST"],
        dbname=database,
        user=user,
        password=password,
        sslmode="verify-full",
        sslrootcert="/etc/ssl/certs/rds-global-bundle.pem",
        connect_timeout=10,
    )


def main():
    sm = boto3.client("secretsmanager")
    values = {
        k: sm.get_secret_value(SecretId=os.environ[k])["SecretString"]
        for k in ("ADMIN_SECRET", "MLFLOW_APP_SECRET", "FORECAST_APP_SECRET")
    }
    admin = connect("postgres", "mlflow", values["ADMIN_SECRET"])
    admin.autocommit = True
    assignments = [
        ("mlflow", "mlflow_app", "MLFLOW_APP_SECRET"),
        ("mlflow_auth", "mlflow_app", "MLFLOW_APP_SECRET"),
        ("forecasts", "forecast_app", "FORECAST_APP_SECRET"),
    ]
    with admin.cursor() as cur:
        for database, role, key in assignments:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,))
            if cur.fetchone() is None:
                cur.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
            cur.execute(
                sql.SQL("ALTER ROLE {} PASSWORD %s NOSUPERUSER NOCREATEDB NOCREATEROLE").format(
                    sql.Identifier(role)
                ),
                (values[key],),
            )
            cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(database), sql.Identifier(role)
                    )
                )
            cur.execute(
                sql.SQL("ALTER DATABASE {} OWNER {}").format(
                    sql.Identifier(database), sql.Identifier(role)
                )
            )
            cur.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
            )
            cur.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(database), sql.Identifier(role)
                )
            )
    admin.close()
    for database, role, key in assignments:
        conn = connect(database, role, values[key])
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user"
            )
            if any(cur.fetchone()):
                raise RuntimeError("Rol de aplicación con privilegios administrativos")
            cur.execute("CREATE TEMP TABLE bootstrap_probe (n integer)")
            cur.execute("INSERT INTO bootstrap_probe VALUES (1)")
        conn.rollback()
        conn.close()
    for database, role, key in [
        ("forecasts", "mlflow_app", "MLFLOW_APP_SECRET"),
        ("mlflow", "forecast_app", "FORECAST_APP_SECRET"),
    ]:
        try:
            conn = connect(database, role, values[key])
        except psycopg2.Error as exc:
            if exc.pgcode != "42501":
                raise RuntimeError(
                    "La prueba negativa no devolvió insufficient_privilege"
                ) from None
        else:
            conn.close()
            raise RuntimeError("Un rol de aplicación accedió a la base ajena")
    print("Bootstrap DB: permisos positivos y negativos comprobados")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Bootstrap DB falló; revisar estado y permisos, sin imprimir credenciales"
        ) from None
```

#### 3.5.93 `envs/prod/database_bootstrap.tf`

Esta identidad solo se usa durante bootstrap/recuperación. Los roles runtime de MLflow y API no reciben sus permisos. No usa una máquina con permisos implícitos dentro de la VPC.

📝 **CREAR/COPIAR `infra/envs/prod/database_bootstrap.tf`:**

```hcl
resource "aws_security_group" "db_bootstrap" {
  name   = "${var.project}-db-bootstrap"
  vpc_id = module.network.vpc_id
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_security_group_rule" "db_bootstrap" {
  type                     = "ingress"
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  security_group_id        = aws_security_group.db_admin_target.id
  source_security_group_id = aws_security_group.db_bootstrap.id
}
resource "aws_iam_role" "db_bootstrap" {
  name               = "${var.project}-db-bootstrap"
  assume_role_policy = file("${path.module}/../../modules/_shared/assume-ecs-tasks.json")
}
resource "aws_iam_role_policy_attachment" "db_bootstrap" {
  role       = aws_iam_role.db_bootstrap.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}
resource "aws_iam_role_policy" "db_bootstrap" {
  role = aws_iam_role.db_bootstrap.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = ["secretsmanager:GetSecretValue"],
    Resource = [aws_secretsmanager_secret.rds.arn, aws_secretsmanager_secret.app["mlflow"].arn, aws_secretsmanager_secret.app["forecast"].arn]
  }] })
}
resource "aws_cloudwatch_log_group" "db_bootstrap" {
  name              = "/ecs/${var.project}/db-bootstrap"
  retention_in_days = 30
  skip_destroy      = true
}
resource "aws_ecs_task_definition" "db_bootstrap" {
  family                   = "${var.project}-db-bootstrap"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.db_bootstrap.arn
  task_role_arn            = aws_iam_role.db_bootstrap.arn
  container_definitions = jsonencode([{
    name       = "bootstrap"
    image      = lookup(var.release_images, "api", "${module.storage.ecr_api_url}:${var.api_image_tag}")
    essential  = true
    entryPoint = ["python", "-c"]
    command    = [file("${path.module}/../../../scripts/bootstrap_database_roles.py")]
    environment = [
      { name = "PGHOST", value = module.mlflow.rds_address },
      { name = "ADMIN_SECRET", value = aws_secretsmanager_secret.rds.arn },
      { name = "MLFLOW_APP_SECRET", value = aws_secretsmanager_secret.app["mlflow"].arn },
      { name = "FORECAST_APP_SECRET", value = aws_secretsmanager_secret.app["forecast"].arn }
    ]
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group         = aws_cloudwatch_log_group.db_bootstrap.name
      awslogs-region        = var.region
      awslogs-stream-prefix = "bootstrap"
    } }
  }])
}
output "database_bootstrap_task" { value = aws_ecs_task_definition.db_bootstrap.arn }
output "database_bootstrap_network" {
  value = { awsvpcConfiguration = {
    subnets        = module.network.private_subnet_ids
    securityGroups = [aws_security_group.db_bootstrap.id]
    assignPublicIp = "DISABLED"
  } }
}
resource "aws_security_group" "db_admin_target" {
  name   = "${var.project}-db-admin-target"
  vpc_id = module.network.vpc_id
}
```

El listener se habilita con `enable_https` derivado del hostname configurado. Su `count`
no depende del ARN de ACM, que todavía es desconocido durante el primer plan. Conserva esta
separación para que el bootstrap no requiera crear el certificado manualmente por fuera de Terraform.

#### 3.5.94 `envs/prod/authentication.tf`

La zona Route 53 es un dato de la cuenta: define `dns_zone_id` y un subdominio que controles,
por ejemplo `mlops.ejemplo.com`. Si el DNS es externo, entrega certificado y configuración
Cognito mediante las variables existentes y crea el alias DNS equivalente antes de activar.
Para ALB privado necesitas conectividad del operador a la VPC; para público, fija los CIDR
permitidos. No uses `0.0.0.0/0`. La ruta privada del ALB sale por NAT hacia el IdP.

📝 **CREAR/COPIAR `infra/envs/prod/authentication.tf`:**

```hcl
data "aws_caller_identity" "auth" {}
locals {
  create_certificate   = var.public_hostname != "" && var.certificate_arn == ""
  tracking_certificate = var.certificate_arn != "" ? var.certificate_arn : try(aws_acm_certificate_validation.tracking[0].certificate_arn, "")
  tracking_cognito = var.cognito != null ? var.cognito : try({
    user_pool_arn       = aws_cognito_user_pool.operator[0].arn
    user_pool_client_id = aws_cognito_user_pool_client.operator[0].id
    user_pool_domain    = aws_cognito_user_pool_domain.operator[0].domain
  }, null)
}
resource "aws_acm_certificate" "tracking" {
  count             = local.create_certificate ? 1 : 0
  domain_name       = var.public_hostname
  validation_method = "DNS"
  lifecycle {
    create_before_destroy = true
    precondition {
      condition     = var.dns_zone_id != ""
      error_message = "Configura dns_zone_id antes de crear el certificado."
    }
  }
}
resource "aws_route53_record" "validation" {
  count   = local.create_certificate ? 1 : 0
  zone_id = var.dns_zone_id
  name    = one(aws_acm_certificate.tracking[0].domain_validation_options).resource_record_name
  type    = one(aws_acm_certificate.tracking[0].domain_validation_options).resource_record_type
  records = [one(aws_acm_certificate.tracking[0].domain_validation_options).resource_record_value]
  ttl     = 60
}
resource "aws_acm_certificate_validation" "tracking" {
  count                   = local.create_certificate ? 1 : 0
  certificate_arn         = aws_acm_certificate.tracking[0].arn
  validation_record_fqdns = [for record in aws_route53_record.validation : record.fqdn]
}
resource "aws_cognito_user_pool" "operator" {
  count = var.public_hostname != "" && var.cognito == null ? 1 : 0
  name  = "${var.project}-operators"
  admin_create_user_config { allow_admin_create_user_only = true }
  mfa_configuration = "ON"
  software_token_mfa_configuration { enabled = true }
  password_policy {
    minimum_length    = 14
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }
}
resource "aws_cognito_user_pool_domain" "operator" {
  count        = length(aws_cognito_user_pool.operator)
  domain       = "${var.project}-${data.aws_caller_identity.auth.account_id}"
  user_pool_id = aws_cognito_user_pool.operator[0].id
}
resource "aws_cognito_user_pool_client" "operator" {
  count                                = length(aws_cognito_user_pool.operator)
  name                                 = "${var.project}-alb"
  user_pool_id                         = aws_cognito_user_pool.operator[0].id
  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["https://${var.public_hostname}/oauth2/idpresponse"]
  logout_urls                          = ["https://${var.public_hostname}/app/"]
}
resource "aws_route53_record" "tracking" {
  count   = var.public_hostname != "" && var.dns_zone_id != "" ? 1 : 0
  zone_id = var.dns_zone_id
  name    = var.public_hostname
  type    = "A"
  alias {
    name                   = module.mlflow.alb_dns
    zone_id                = module.mlflow.alb_zone_id
    evaluate_target_health = true
  }
}
output "operator_user_pool_id" { value = try(aws_cognito_user_pool.operator[0].id, "externo") }
output "mlflow_auth_secret_arns" {
  value = { for name, secret in aws_secretsmanager_secret.mlflow_auth : name => secret.arn }
}
```

### 3.6 — RETIRADO (`modules/reports/`)

El módulo `reports` (Fargate nginx + sidecar `aws s3 sync` que servía
`s3://artifacts/{reports,artifacts}/` bajo `http://<ALB>/reports/*` y
`/artifacts/*`) **se eliminó el 2026-08-11**; ver
[ADR-006](adr/ADR-006-ruteo-alb-por-prefijos.md).

Servía HTML que ya vive en dos lugares: el reporte del campeón es un artifact
del run (`winner_dashboard/Winner_<VARIETY>.html`) que la UI embebe vía
`GET /api/varieties/{variety}/dashboard`, y MLflow —que corre con
`--serve-artifacts` en el mismo ALB— ya expone los artifacts de cualquier run.
Mantenerlo costaba un repo ECR, un target group + 2 listener rules, un service
Fargate, dos IAM roles, un log group y ~$1.70/mes.

El número de sección **no se recicla**: las referencias `#3.6` que sobrevivan en
otros documentos caen acá a propósito. La numeración de #3.7 en adelante queda
como estaba.

**Si necesitás recuperarlo**, el contenido íntegro (Terraform + Dockerfile +
nginx.conf + entrypoint.sh) está en el historial:
`git show <commit>^:docs/02-produccion-aws.md`.

---

### 3.7 `modules/batch/` — Compute envs + queues + job-def + IAM

Pieza critica donde se respeta el contrato del trainer: el container
recibe via CMD `--varieties X --tuning Y` (matchea
`src/orchestration/cli.py:parse_args`) y las env vars S3 que
`main.py:_hydrate_data_from_s3` lee.

#### 3.7.1 `modules/batch/variables.tf`

📝 **CREAR/COPIAR `infra/modules/batch/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "sg_batch_id" { type = string }
variable "ecr_trainer_url" { type = string }
variable "trainer_image_tag" { type = string }

variable "spot_max_vcpus" { type = number }
variable "ondemand_max_vcpus" { type = number }
variable "spot_bid_percentage" {
  type    = number
  default = 70
}
variable "instance_type" { type = string }

variable "tracking_uri" { type = string }
variable "artifacts_bucket" { type = string }
variable "artifacts_bucket_arn" { type = string }
variable "data_bucket_arn" { type = string }

variable "job_attempt_seconds" {
  type    = number
  default = 28800
}

variable "log_retention_days" { type = number }
variable "trainer_image" {
  type    = string
  default = ""
}
variable "mlflow_trainer_secret_arn" { type = string }
```

#### 3.7.2 `modules/batch/iam.tf`

> 📂 **Pegar este bloque en**: `infra/modules/batch/iam.tf`
> (el `main.tf` del mismo modulo lo cubrimos en #3.7.3 a continuacion).
>

<details>
<summary><strong>Equivalente en AWS Console</strong> — los 4 roles IAM del modulo batch y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_iam_role.batch_instance` + `aws_iam_instance_profile.batch` | **IAM** | `IAM > Roles > Create role`. **Trusted entity**: AWS service > **EC2**. **Permissions**: `AmazonEC2ContainerServiceforEC2Role` (managed). **Name**: `ml-training-batch-instance`. Despues `IAM > Instance Profiles` (deprecated en Console moderna — el wizard de role crea el instance profile automaticamente). |
| `aws_iam_role.job` + 2 inline policies (S3 + CloudWatch) | **IAM** | `Create role`. **Trusted entity**: AWS service > **Elastic Container Service Task**. **Permissions**: 2 inline policies — (a) S3: Get/Put/List sobre buckets data y artifacts; (b) CloudWatch: PutMetricData. **Name**: `ml-training-job-role`. |
| `aws_iam_role.exec` | **IAM** | Mismo wizard. **Permissions**: `AmazonECSTaskExecutionRolePolicy` (managed). **Name**: `ml-training-job-exec`. |
| `aws_iam_role.batch_service` | **IAM** | `Create role`. **Trusted entity**: AWS service > **AWS Batch**. **Permissions**: `AWSBatchServiceRole` (managed). **Name**: `ml-training-batch-service`. |

**Conceptualmente — por qué CUATRO roles distintos**:
- **instance**: lo asume **la EC2** que Batch arranca; le deja reportar al cluster ECS subyacente.
- **job (task role)**: lo asume **tu container** (el trainer). Permisos S3 read/write + CloudWatch PutMetric — lo único que tu código Python ve.
- **exec**: lo asume **el agente ECS** ANTES del container; pull de ECR + logs.
- **batch_service**: lo asume **AWS Batch** para gestionar los compute environments (crear/destruir/escalar EC2s).
- **Por qué tanta separación**: **least privilege**. Comprometer el trainer (job role) no da destruir EC2s (batch_service), modificar el cluster (instance) ni leer secrets.

</details>

📝 **CREAR/COPIAR `infra/modules/batch/iam.tf`**. Copia el bloque completo.

```hcl
resource "aws_iam_role" "batch_instance" {
  name               = "${var.project}-batch-instance"
  assume_role_policy = file("${path.module}/../_shared/assume-ec2.json")
}

resource "aws_iam_role_policy_attachment" "batch_instance" {
  role       = aws_iam_role.batch_instance.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEC2ContainerServiceforEC2Role"
}

resource "aws_iam_instance_profile" "batch" {
  name = "${var.project}-batch-instance"
  role = aws_iam_role.batch_instance.name
}

resource "aws_iam_role" "job" {
  name               = "${var.project}-job-role"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy" "job_s3" {
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket"]
        Resource = [var.data_bucket_arn, "${var.data_bucket_arn}/*"]
      },

    ]
  })
}

resource "aws_iam_role_policy" "job_cloudwatch" {
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["cloudwatch:PutMetricData"]
      Resource = "*"
    }]
  })
}

resource "aws_iam_role" "exec" {
  name               = "${var.project}-job-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "exec" {
  role       = aws_iam_role.exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "batch_service" {
  name               = "${var.project}-batch-service"
  assume_role_policy = file("${path.module}/../_shared/assume-batch-service.json")
}

resource "aws_iam_role_policy_attachment" "batch_service" {
  role       = aws_iam_role.batch_service.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBatchServiceRole"
}
resource "aws_iam_role_policy" "tracking_credentials" {
  role = aws_iam_role.exec.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = var.mlflow_trainer_secret_arn
  }] })
}
```

#### 3.7.3 `modules/batch/main.tf`

> 📂 **Pegar los 4 sub-bloques (a/b/c/d) en**: `infra/modules/batch/main.tf`
> (concatenados, en orden — cada sub-bloque trae el comentario
> `# infra/modules/batch/main.tf (parte N/4)` como recordatorio).

##### 3.7.3.a — Log group (parte 1/4 de `main.tf`)

Logs de TODOS los Batch jobs en un solo group. Retencion configurable
desde `envs/prod/terraform.tfvars` (default 14 dias).

📝 **CREAR/COPIAR `infra/modules/batch/main.tf`**. Copia el bloque completo.

```hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "batch" {
  name              = "/aws/batch/${var.project}"
  retention_in_days = var.log_retention_days
}
```

##### 3.7.3.b — Compute Environments (Spot + OnDemand) (parte 2/4 de `main.tf`)

2 CEs: Spot (default, ~70% mas barato, puede interrumpir) y OnDemand
(reservado para `prod_xl` que tarda 5-6h y no tolera Spot kills).
`min_vcpus=0` permite que Batch escale a 0 cuando no hay jobs (ahorro
total fuera de horario). `ignore_changes = desired_vcpus` evita
drift cuando Batch scaling lo cambia entre apply y apply.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_batch_compute_environment.spot` | **AWS Batch** | `Batch > Compute environments > Create`. **Type**: Managed. **Name**: `ml-training-ce-spot`. **Provisioning model**: **Spot** (importante). **Bid percentage**: 70 (paga max 70% del precio On-Demand, default de `var.spot_bid_percentage`). **Allocation strategy**: SPOT_CAPACITY_OPTIMIZED. **Min/Max vCPUs**: 0 / 16. **Instance types**: `c6i.2xlarge`. **VPC**: la tuya, **Subnets**: las private, **SG**: `sg-batch`. **Instance role**: `ml-training-batch-instance`. **Service role**: `ml-training-batch-service`. |
| `aws_batch_compute_environment.ondemand` | **AWS Batch** | Mismo wizard pero **Provisioning model**: **On-Demand** (EC2). **Allocation strategy**: BEST_FIT_PROGRESSIVE. Resto igual. |

**Conceptualmente — Compute Environment = "pool autoscaleable de EC2s"**:
- Al submitear un job, Batch mira la queue → su CE → si no hay capacidad **arranca una EC2** del tipo configurado, y la **apaga** al terminar (escala a `min_vcpus=0`). Pagás EC2 solo durante el job (~$0.03/h c6i.2xlarge Spot).
- **Spot vs On-Demand**: Spot = EC2 sobrantes a 60-90% off, pero AWS puede **interrumpir** con 2 min de aviso (Batch re-encola según `retry_strategy`). On-Demand = precio full, sin interrupción. Jobs cortos (<30 min) → Spot; largos (>4h) o HPO costoso → On-Demand. El dispatcher (#3.9) elige según `tuning`.
- **`min_vcpus=0`**: escala a cero sin jobs (sin esto, EC2s idle cuestan $$$).
- **`ignore_changes = desired_vcpus`**: Batch lo ajusta según carga; Terraform no debe "arreglarlo" en cada apply.

</details>

📝 **AGREGAR al final de `infra/modules/batch/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_batch_compute_environment" "spot" {
  # name_prefix, NO name: varios atributos del CE son ForceNew (service_role,
  # subnets, instance_role). Con `name` fijo + create_before_destroy, el reemplazo
  # intenta crear el nuevo CE con un nombre que el viejo todavia ocupa y AWS lo
  # rechaza. Con prefijo, AWS sufija y el swap es limpio.
  name_prefix  = "${var.project}-ce-spot-"
  service_role = aws_iam_role.batch_service.arn
  type         = "MANAGED"
  state        = "ENABLED"

  compute_resources {
    type                = "SPOT"
    bid_percentage      = var.spot_bid_percentage
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    min_vcpus           = 0
    max_vcpus           = var.spot_max_vcpus
    desired_vcpus       = 0
    instance_type       = [var.instance_type]
    subnets             = var.private_subnet_ids
    security_group_ids  = [var.sg_batch_id]
    instance_role       = aws_iam_instance_profile.batch.arn
    tags                = { Name = "${var.project}-batch-spot" }
  }

  lifecycle {
    create_before_destroy = true
    ignore_changes        = [compute_resources[0].desired_vcpus]
  }
}

resource "aws_batch_compute_environment" "ondemand" {
  name_prefix  = "${var.project}-ce-ondemand-" # ver nota en el bloque "spot"
  service_role = aws_iam_role.batch_service.arn
  type         = "MANAGED"
  state        = "ENABLED"

  compute_resources {
    type                = "EC2"
    allocation_strategy = "BEST_FIT_PROGRESSIVE"
    min_vcpus           = 0
    max_vcpus           = var.ondemand_max_vcpus
    desired_vcpus       = 0
    instance_type       = [var.instance_type]
    subnets             = var.private_subnet_ids
    security_group_ids  = [var.sg_batch_id]
    instance_role       = aws_iam_instance_profile.batch.arn
    tags                = { Name = "${var.project}-batch-od" }
  }

  lifecycle {
    create_before_destroy = true
    ignore_changes        = [compute_resources[0].desired_vcpus]
  }
}
```

##### 3.7.3.c — Job queues (1 por CE) (parte 3/4 de `main.tf`)

Una queue por CE. El Lambda dispatcher (#3.9.5) elige queue por
`tuning`: `prod_xl → ondemand`, resto → spot. Priority=1 en ambas
(no hay queueing entre ellas, son disjuntas).

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_batch_job_queue.spot` | **AWS Batch** | `Batch > Job queues > Create`. **Name**: `ml-training-job-queue-spot`. **State**: Enabled. **Priority**: 1. **Connected compute environments > Add**: `ml-training-ce-spot`, order 1. |
| `aws_batch_job_queue.ondemand` | **AWS Batch** | Mismo wizard, name `-ondemand`, conectado a `ml-training-ce-ondemand`. |

**Conceptualmente — Queue es donde "depositás" jobs**:
- El dispatcher hace `aws batch submit-job --job-queue …`; el job pasa `SUBMITTED → PENDING → RUNNABLE` y, cuando hay capacidad en el CE, `STARTING → RUNNING → SUCCEEDED/FAILED`.
- **Por qué 2 queues y no una con 2 CEs**: una queue multi-CE haría spillover (si CE-A se llena, usa CE-B). Con 2 queues separadas el dispatcher elige explícito — `prod_xl` SIEMPRE OD, resto SIEMPRE Spot, sin riesgo de spillover.

</details>

📝 **AGREGAR al final de `infra/modules/batch/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_batch_job_queue" "spot" {
  name     = "${var.project}-job-queue-spot"
  state    = "ENABLED"
  priority = 1

  compute_environment_order {
    order               = 1
    compute_environment = aws_batch_compute_environment.spot.arn
  }
}

resource "aws_batch_job_queue" "ondemand" {
  name     = "${var.project}-job-queue-ondemand"
  state    = "ENABLED"
  priority = 1

  compute_environment_order {
    order               = 1
    compute_environment = aws_batch_compute_environment.ondemand.arn
  }
}
```

##### 3.7.3.d — Job definition (contrato con el trainer) (parte 4/4 de `main.tf`)

El campo `command = ["--varieties","POP","--tuning","smoke"]` es default
— el dispatcher (#3.9.5) lo sobreescribe por job. `retry_strategy`
solo reintenta cuando AWS Spot mata el host (no en error del trainer).
`timeout = job_attempt_seconds` (default 28800 = 8h) corta jobs colgados.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_batch_job_definition.trainer` | **AWS Batch** | `Batch > Job definitions > Create`. **Type**: Single-node. **Platform type**: EC2 (no Fargate — necesitamos c6i.2xlarge). **Name**: `ml-training-trainer`. **Container properties**: **Image**: `<ecr-url>/ml-training:v0.1.0`, **vCPUs**: 8, **Memory**: 14000 MiB, **Command**: `["--varieties","POP","--tuning","smoke"]` (default; el dispatcher lo sobreescribe). **Job role**: `ml-training-job-role`. **Execution role**: `ml-training-job-exec`. **Network**: sin `networkConfiguration` (assignPublicIp es solo Fargate; en EC2 la IP publica la define la subnet/compute environment). **Environment variables**: `MLFLOW_TRACKING_URI`, `S3_ARTIFACTS_BUCKET`, etc. **Log configuration**: awslogs, group `/aws/batch/ml-training`. **Timeout**: 28800 sec (8h). **Retry strategy**: attempts=1; un reentrenamiento requiere nueva identidad explícita después de verificar el fallo. |

**Conceptualmente — Job Definition = "receta inmutable de cómo correr el trainer"**:
- Plantilla: al submitear, Batch lanza un container basado en ella; podés sobreescribir campos por submit (el dispatcher cambia `command` para variar `--varieties`).
- **Cada cambio crea una REVISION** (`:1`, `:2`…); rollback = apuntar a una anterior.
- **`retry_strategy` con `evaluate_on_exit`**: sin reglas, AWS reintenta cualquier fallo (incluido un bug) y gastás $$$. Con reglas: `Host EC2*` (Spot mató la EC2) → RETRY; `*` (cualquier otro, incl. exit code del trainer) → EXIT.
- **`timeout = 28800`** (8h): mata jobs colgados para no pagar EC2 de más.

</details>

📝 **AGREGAR al final de `infra/modules/batch/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_batch_job_definition" "trainer" {
  name = "${var.project}-trainer"
  type = "container"

  retry_strategy {
    attempts = 1
    evaluate_on_exit {
      action    = "EXIT"
      on_reason = "*"
    }
  }

  timeout {
    attempt_duration_seconds = var.job_attempt_seconds
  }

  container_properties = jsonencode({
    image            = var.trainer_image != "" ? var.trainer_image : "${var.ecr_trainer_url}:${var.trainer_image_tag}"
    vcpus            = 8
    memory           = 14000
    jobRoleArn       = aws_iam_role.job.arn
    executionRoleArn = aws_iam_role.exec.arn
    command          = ["--varieties", "POP", "--tuning", "smoke"]
    secrets          = [{ name = "MLFLOW_TRACKING_PASSWORD", valueFrom = var.mlflow_trainer_secret_arn }]
    environment = [
      { name = "REGISTER_ENABLED", value = "0" },
      { name = "MLFLOW_TRACKING_USERNAME", value = "trainer" },
      { name = "PROJECT", value = var.project },
      { name = "MLFLOW_TRACKING_URI", value = var.tracking_uri },
      { name = "S3_ARTIFACTS_BUCKET", value = var.artifacts_bucket },
      { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region },
      { name = "PYTHONUNBUFFERED", value = "1" }
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.batch.name
        awslogs-region        = data.aws_region.current.region
        awslogs-stream-prefix = "trainer"
      }
    }
  })

  propagate_tags = true
  tags = {
    Project = var.project
  }
}
```

> **Checkpoint despues de 3.7.3.a-d**: `terraform fmt
> infra/modules/batch/` (sobre el **directorio** — formatea `iam.tf` +
> `main.tf` + `outputs.tf` + `variables.tf`).

#### 3.7.4 `modules/batch/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/batch/outputs.tf`**. Copia el bloque completo.

```hcl
output "job_queue_spot" { value = aws_batch_job_queue.spot.name }
output "job_queue_spot_arn" { value = aws_batch_job_queue.spot.arn }
output "job_queue_ondemand" { value = aws_batch_job_queue.ondemand.name }
output "job_queue_ondemand_arn" { value = aws_batch_job_queue.ondemand.arn }
output "job_definition_name" { value = aws_batch_job_definition.trainer.name }
output "log_group_name" { value = aws_cloudwatch_log_group.batch.name }
output "job_definition_arn" { value = aws_batch_job_definition.trainer.arn }
```

> **En consola AWS veras**:
> - Batch → Compute environments → 2: `ml-training-ce-spot-<sufijo>` (instance
>   type `c6i.2xlarge` (var.instance_type), Spot allocationStrategy
>   SPOT_CAPACITY_OPTIMIZED) y `ml-training-ce-ondemand-<sufijo>` (mismo
>   instance type, EC2). Ambas con `state=ENABLED, status=VALID`.
> - Batch → Job queues → 2: `ml-training-job-queue-spot` (priority=1,
>   conecta a ce-spot) y `-ondemand` (priority=1). Ambas `VALID`.
> - Batch → Job definitions → `ml-training-trainer` (revision N, type
>   container, imagen del ECR `ml-training:latest`). Es lo que el Lambda
>   dispatcher (#3.9) invoca con SubmitJob.
> - IAM → Roles → `ml-training-batch-instance` (EC2 lanzadora),
>   `ml-training-job-role` (lo asume el container del trainer:
>   S3 r/w + CloudWatch PutMetricData), `ml-training-job-exec`
>   (ECR pull + logs write), `ml-training-batch-service`
>   (gestion del CE).
> - CloudWatch → Log groups → `/aws/batch/ml-training` con
>   `retention=14 days`.

#### 3.7.5 Apendear `module "batch"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues de
`module "mlflow"` de #3.5.4):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "batch" {
  mlflow_trainer_secret_arn = aws_secretsmanager_secret.mlflow_auth["trainer"].arn
  source                    = "../../modules/batch"

  project              = var.project
  private_subnet_ids   = module.network.private_subnet_ids
  sg_batch_id          = module.network.sg_batch_id
  ecr_trainer_url      = module.storage.ecr_trainer_url
  trainer_image_tag    = var.trainer_image_tag
  trainer_image        = lookup(var.release_images, "trainer", "${module.storage.ecr_trainer_url}:${var.trainer_image_tag}")
  spot_max_vcpus       = var.spot_max_vcpus
  ondemand_max_vcpus   = var.ondemand_max_vcpus
  instance_type        = var.batch_instance_type
  tracking_uri         = module.mlflow.tracking_uri
  artifacts_bucket     = module.storage.artifacts_bucket
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  data_bucket_arn      = module.storage.data_bucket_arn
  log_retention_days   = var.log_retention_days
}
```

> **Checkpoint**: batch depende de network (subnets/SG), storage (ECR
> + buckets) y MLflow (`internal_tracking_uri`). Batch llama a MLflow por
> Cloud Map dentro de la VPC; no sale por NAT ni vuelve a entrar por el ALB
> público.

> **Gotcha #3.7**: módulo split en `main.tf + iam.tf`. En AWS provider v6 el argumento
> es `name`/`name_prefix` (no el `compute_environment_name` deprecado de v5). Acá se usa
> **`name_prefix`** a propósito: los CE se reemplazan (no se actualizan) ante cambios de
> `service_role`, `subnets` o `instance_role`, y con `create_before_destroy` + nombre fijo
> el reemplazo choca contra el CE viejo que aún ocupa el nombre. Consecuencia visible: en
> consola los CE aparecen como `ml-training-ce-spot-<sufijo>`, no exactos. Las job queues
> los referencian por ARN, así que no se rompe nada.

> **Gotcha #3.7.b**: en la job definition NO pongas `networkConfiguration` (`assignPublicIp`) — es **solo Fargate**. Con compute environments EC2 el `RegisterJobDefinition` falla con `ClientException: networkConfiguration not applicable for EC2.` (HTTP 400) y el apply muere despues de crear las queues. En EC2 la IP publica la define la subnet/compute environment, no la job-def. `terraform validate` pasa igual porque el rechazo ocurre del lado de AWS, en apply.

---


✅ **Checkpoint documental de #3.7: colas, compute environments y job definition.**

```bash
terraform fmt -check -recursive infra/modules/batch
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.8 `modules/monitoring/` — SNS + alarmas

Genera **una alarma MAPE por variedad** (no hardcoded a POP como en V1).
La alarma escucha la custom metric que el trainer va a emitir en Parte 5.

#### 3.8.1 `modules/monitoring/variables.tf`

📝 **CREAR/COPIAR `infra/modules/monitoring/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "alert_email" { type = string }
variable "batch_job_queue_name" { type = string }
variable "alb_arn_suffix" {
  type        = string
  description = "Suffix del ALB ARN (formato 'app/<name>/<id>'). Usado por CloudWatch metrics."
}
variable "varieties" { type = list(string) }
variable "mape_alarm_threshold" { type = number }
```

> **Por qué `alb_arn_suffix` y no `alb_arn`**: CloudWatch espera el suffix exacto
> en la dimensión `LoadBalancer`, no el ARN completo. `aws_lb` expone `arn_suffix`
> nativo; extraerlo con `split()` del ARN sería frágil ante cambios de formato.

#### 3.8.2 `modules/monitoring/main.tf`

<details>
<summary><strong>Equivalente en AWS Console</strong> — el patron SNS + CloudWatch Alarms y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_sns_topic.alerts` | **SNS** | `SNS > Topics > Create topic`. **Type**: Standard. **Name**: `ml-training-alerts`. |
| `aws_sns_topic_subscription.email` | **SNS** | Dentro del topic: `Create subscription`. **Protocol**: Email. **Endpoint**: `abantodca@gmail.com`. Status queda en **PendingConfirmation** hasta que clickees el mail "AWS Notification - Subscription Confirmation". |
| `aws_cloudwatch_metric_alarm.batch_failed` | **CloudWatch** | `CloudWatch > Alarms > Create alarm > Select metric > Batch > By Job Queue`. Selecciona la metrica `FailedJobs` con dim `JobQueue=ml-training-job-queue-spot`. Statistic: Sum. Period: 5 min. Threshold: `>= 1`. Notification: SNS topic `ml-training-alerts`. |
| `aws_cloudwatch_metric_alarm.mape_high` (1 por variedad) | **CloudWatch** | Mismo wizard pero `Custom namespace > ml-training/Training > MAPE`, dimension `variety=<X>`. Threshold: `> 20%`. **Treat missing data**: notBreaching (importante: si no hay datos, no dispares falsa alarma — por defecto Console pone "missing" que causa false positives). |
| `aws_cloudwatch_metric_alarm.alb_5xx` | **CloudWatch** | Mismo wizard, namespace `AWS/ApplicationELB > Per AppELB Metrics`, metric `HTTPCode_Target_5XX_Count`. Threshold: `> 10` en 2 periodos consecutivos de 5 min. |

**Conceptualmente — el pipeline de alertas**:
- **SNS Topic** = canal pub/sub central: todas las alarmas (CloudWatch, dispatcher, EventBridge) publican acá y un solo subscriber (tu email) recibe todo. Agregar Slack/PagerDuty después no toca las alarmas.
- **CloudWatch Alarm** = evalúa una métrica; al pasar `OK → ALARM` publica al SNS de `alarm_actions`.
- **`for_each` en mape_high**: una alarma POR variedad, así el mail dice "MAPE de POP superó 20%" (debug instantáneo).
- **`treat_missing_data = notBreaching`**: sin datos (no entrenaste hoy) queda en `INSUFFICIENT_DATA`, no dispara (el default de Console daría falsa alarma).
- **`evaluation_periods = 2` en ALB 5xx**: exige 2 periodos consecutivos para no disparar por un spike transient. MAPE usa 1 (el trainer publica 1 valor por run).

</details>

📝 **CREAR/COPIAR `infra/modules/monitoring/main.tf`**. Copia el bloque completo.

```hcl
resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Red de seguridad, NO el canal principal: AWS Batch no publica metricas de job
# nativamente, asi que esta alarma solo vive si vos emitis FailedJobs. Lo que
# realmente avisa de un job caido es la EventBridge rule -> notifier de #3.9.3.
resource "aws_cloudwatch_metric_alarm" "batch_failed" {
  alarm_name          = "${var.project}-batch-job-failed"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "FailedJobs"
  namespace           = "AWS/Batch"
  period              = 300
  statistic           = "Sum"
  threshold           = 1
  alarm_description   = "Al menos un Batch job fallo (no por Spot interrupt)"
  treat_missing_data  = "notBreaching"
  dimensions = {
    JobQueue = var.batch_job_queue_name
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "mape_high" {
  for_each = toset(var.varieties)

  alarm_name          = "${var.project}-mape-${lower(each.value)}"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "MAPE"
  namespace           = "${var.project}/Training"
  period              = 3600
  statistic           = "Maximum"
  threshold           = var.mape_alarm_threshold
  alarm_description   = "MAPE de ${each.value} supero ${var.mape_alarm_threshold}%"
  treat_missing_data  = "notBreaching"
  dimensions = {
    variety = each.value
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "alb_5xx" {
  alarm_name          = "${var.project}-alb-5xx"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "HTTPCode_Target_5XX_Count"
  namespace           = "AWS/ApplicationELB"
  period              = 300
  statistic           = "Sum"
  threshold           = 10
  treat_missing_data  = "notBreaching"
  dimensions = {
    LoadBalancer = var.alb_arn_suffix
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}
```

#### 3.8.3 `modules/monitoring/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/monitoring/outputs.tf`**. Copia el bloque completo.

```hcl
output "sns_topic_arn" { value = aws_sns_topic.alerts.arn }
```

> **En consola AWS veras**:
> - SNS → Topics → `ml-training-alerts` con 1 subscription
>   (`Protocol=email`, `Endpoint=<alert_email>`, `Status=PendingConfirmation`
>   hasta que clickees el mail de #4.6).
> - CloudWatch → Alarms → **N + 2 alarmas** con prefijo `ml-training-`,
>   donde N = `length(var.varieties)`. El conteo escala automatic si
>   agregas/quitas variedades — `for_each` se reconcilia en el proximo
>   `terraform apply`:
>   - `ml-training-batch-job-failed` (Batch FailedJobs sum > 0 en 5 min) — 1 sola.
>   - `ml-training-mape-<variety>` — **una por variedad**
>     (`for_each = toset(var.varieties)`). Custom metric
>     namespace=`ml-training/Training`, dim=`variety`, threshold default
>     20%. En `INSUFFICIENT_DATA` hasta el primer training (esperable).
>   - `ml-training-alb-5xx` (HTTPCode_Target_5XX_Count del ALB) — 1 sola.
> - Cada alarma con `AlarmActions=[<topic-arn>]`. La de Batch tambien
>   tiene `OKActions` para mandar mail al recuperar.

#### 3.8.4 Apendear `module "monitoring"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues de
`module "batch"` de #3.7.5):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "monitoring" {
  source = "../../modules/monitoring"

  project              = var.project
  alert_email          = var.alert_email
  batch_job_queue_name = module.batch.job_queue_spot
  alb_arn_suffix       = module.mlflow.alb_arn_suffix
  varieties            = var.varieties_allowed
  mape_alarm_threshold = var.mape_alarm_threshold
}
```

> **Checkpoint**: monitoring lee el nombre de la queue de `module.batch`
> (para alarmas de jobs failed) y el `alb_arn_suffix` de `module.mlflow`
> (para alarma 5XX del ALB). El `sns_topic_arn` que genera lo consumira
> `module.lambdas` en #3.9.7 (notifier).

> **Gotcha #3.8**: si `varieties` está vacío en tfvars, el `for_each` de alarmas MAPE no crea ninguna alarma (silencioso).

---


✅ **Checkpoint documental de #3.8: topic y alarmas.**

```bash
terraform fmt -check -recursive infra/modules/monitoring
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.9 `modules/lambdas/` — dispatcher + notifier

Dos Lambdas:

- **dispatcher**: validacion de payload + `boto3.client('batch').submit_job`.
  Acepta `varieties` (CSV), `tuning` (`smoke|dev|prod|prod_xl`), y opcional
  `s3_data_key`. La queue se elige por `tuning`: `prod_xl` -> ondemand,
  el resto -> spot.
- **notifier**: recibe eventos EventBridge "Batch Job State Change FAILED"
  y publica un mensaje a SNS con el log link directo.

> **Orden de pegado importante**: los `.tf` de #3.9.2 y #3.9.3 usan
> `data "archive_file"` para empaquetar `infra/lambdas/dispatcher.py` y
> `infra/lambdas/notifier.py`. Si haces `terraform plan` antes de crear
> esos `.py`, falla con "no such file or directory". Para evitarlo:
>
> 1. **Crear primero los `.py`** — saltar a #3.9.5 (dispatcher.py) y
>    #3.9.6 (notifier.py), pegar el codigo en
>    `infra/lambdas/dispatcher.py` y `infra/lambdas/notifier.py`.
> 2. **Luego volver aca** y pegar los `.tf` (3.9.1 -> 3.9.4).
>
> El orden de presentacion (`.tf` antes que `.py`) es para leer la
> arquitectura primero (variables -> resources -> outputs); el orden
> de creacion de archivos es al reves.

#### 3.9.1 `modules/lambdas/variables.tf`

📝 **CREAR/COPIAR `infra/modules/lambdas/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "job_queue_spot_arn" { type = string }
variable "job_queue_ondemand_arn" { type = string }
variable "job_queue_spot_name" { type = string }
variable "job_queue_ondemand_name" { type = string }
variable "job_definition_name" { type = string }
variable "data_bucket" { type = string }
variable "varieties_allowed" { type = list(string) }
variable "sns_topic_arn" { type = string }
variable "batch_log_group_name" { type = string }
variable "log_retention_days" { type = number }
variable "lambdas_src_dir" { type = string }
variable "admission_table_name" { type = string }
variable "admission_table_arn" { type = string }
variable "job_definition_arn" { type = string }
```

#### 3.9.2 `modules/lambdas/dispatcher.tf`

> 📂 **Pegar este bloque en**: `infra/modules/lambdas/dispatcher.tf`
> (el modulo `lambdas/` esta split en 3 archivos: `dispatcher.tf`
> (esta seccion) + `notifier.tf` (#3.9.3) + `outputs.tf` (#3.9.4)).
>

<details>
<summary><strong>Equivalente en AWS Console</strong> — pieza por pieza del dispatcher y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `data "archive_file"` | **(local Terraform)** | NO es AWS — Terraform comprime localmente `dispatcher.py` → `dispatcher.zip`. En Console, vos tendrias que hacer el `zip` a mano antes de subir. |
| `aws_iam_role.dispatcher` + inline policy | **IAM** | `IAM > Roles > Create role > AWS service > Lambda`. **Permissions**: inline policy con `batch:SubmitJob`, `batch:DescribeJobs`, `batch:TagResource` sobre las 2 queues + job-def, y `logs:Create*/PutLogEvents` para CloudWatch. **Name**: `ml-training-dispatcher`. ⚠️ El ARN de la job-def debe ir **con y sin** `:revision` (`...trainer` y `...trainer:*`): SubmitJob por NAME autoriza contra el ARN sin revision, que no matchea el `:*`. Y `TagResource` es obligatorio porque `submit_job` pasa `tags={...}`. |
| `aws_cloudwatch_log_group.dispatcher` | **CloudWatch** | `Create log group`. Name: `/aws/lambda/ml-training-dispatcher`. (Lambda lo crea automaticamente la primera vez que loggeas, pero creandolo explicito te permite setear retention.) |
| `aws_lambda_function.dispatcher` | **λ Lambda** | `Lambda > Functions > Create function > Author from scratch`. **Name**: `ml-training-dispatcher`. **Runtime**: Python 3.12. **Architecture**: x86_64. **Execution role**: el creado arriba. **Upload from**: `.zip file` → subir `dispatcher.zip`. **Handler**: `dispatcher.handler` (formato `<filename>.<function>`). **Configuration > General**: Timeout 60s, Memory 256 MB. **Configuration > Environment variables**: agregar las 6 vars (PROJECT, JOB_QUEUE_SPOT, etc.). |

**Conceptualmente — Lambda como "REST endpoint para invocar Batch"**:
- Lambda es **serverless compute** — pagas SOLO por ejecucion (no por estar prendido). Cuando alguien la invoca, AWS arranca un container con tu codigo, corre tu funcion, devuelve resultado, y apaga el container. ~100ms cold-start, ~10ms warm.
- **Por que un dispatcher Lambda en vez de `aws batch submit-job` directo desde el cliente**:
  - **Punto unico de validacion**: el dispatcher chequea que `varieties` esten en `VARIETIES_ALLOWED`, que `tuning` sea un preset valido, que `s3_data_key` exista. Si vos invocas batch directo, podrias submitir `--tuning xxx` sin querer y gastar EC2 corriendo basura.
  - **Seleccion automatica de queue**: el dispatcher decide spot vs ondemand por `tuning`. Sin esto, cada caller tendria que conocer la regla.
  - **Permission boundary**: el rol `gha-train` (Parte 3.11) tiene SOLO permiso de `lambda:InvokeFunction` sobre el dispatcher. No tiene `batch:SubmitJob` directo. Si comprometen GHA, el atacante solo puede invocar el dispatcher con payloads validos (no puede submitir jobs ad-hoc con imagenes raras).
- **`source_code_hash`**: cuando cambia el .zip, Terraform lo detecta via hash y dispara redeploy. Sin esto, Terraform veria "el filename no cambio" y no haria nada (el zip se reconstruiria pero Lambda seguiria con la version vieja).

</details>

📝 **CREAR/COPIAR `infra/modules/lambdas/dispatcher.tf`**. Copia el bloque completo.

```hcl
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

data "archive_file" "dispatcher" {
  type = "zip"
  source {
    content  = file("${var.lambdas_src_dir}/dispatcher.py")
    filename = "dispatcher.py"
  }
  source {
    content  = file("${var.lambdas_src_dir}/admission.py")
    filename = "admission.py"
  }
  output_path = "${path.module}/dispatcher.zip"
}

resource "aws_iam_role" "dispatcher" {
  name               = "${var.project}-dispatcher"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "dispatcher" {
  role = aws_iam_role.dispatcher.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = "arn:aws:s3:::${var.data_bucket}/*" },
      { Effect = "Allow", Action = ["batch:DescribeJobDefinitions"], Resource = "*" },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:Scan"], Resource = var.admission_table_arn },
      {
        # Sin DescribeJobs: el dispatcher solo encola; el polling lo hace quien invoca.
        Effect = "Allow"
        Action = ["batch:SubmitJob", "batch:TagResource"]
        Resource = [
          var.job_queue_spot_arn,
          var.job_queue_ondemand_arn,
          "arn:aws:batch:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:job-definition/${var.job_definition_name}",
          "arn:aws:batch:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:job-definition/${var.job_definition_name}:*"
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "dispatcher" {
  name              = "/aws/lambda/${var.project}-dispatcher"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "dispatcher" {
  function_name    = "${var.project}-dispatcher"
  role             = aws_iam_role.dispatcher.arn
  runtime          = "python3.12"
  handler          = "dispatcher.handler"
  filename         = data.archive_file.dispatcher.output_path
  source_code_hash = data.archive_file.dispatcher.output_base64sha256
  timeout          = 60
  memory_size      = 256

  environment {
    variables = {
      ADMISSION_TABLE    = var.admission_table_name
      PROJECT            = var.project
      JOB_QUEUE_SPOT     = var.job_queue_spot_name
      JOB_QUEUE_ONDEMAND = var.job_queue_ondemand_name
      JOB_DEFINITION     = var.job_definition_arn
      DATA_BUCKET        = var.data_bucket
      VARIETIES_ALLOWED  = join(",", var.varieties_allowed)
    }
  }

  depends_on = [aws_cloudwatch_log_group.dispatcher]
}
```

#### 3.9.3 `modules/lambdas/notifier.tf`

> 📂 **Pegar este bloque en**: `infra/modules/lambdas/notifier.tf`
> (archivo distinto al `dispatcher.tf` de #3.9.2; ambos coexisten en
> el mismo modulo `lambdas/`).
>

<details>
<summary><strong>Equivalente en AWS Console</strong> — Lambda + EventBridge trigger y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_iam_role.notifier` + inline policy | **IAM** | Wizard de Lambda role. **Permissions**: inline policy con `sns:Publish` (al topic), `batch:DescribeJobs`, `logs:*`. **Name**: `ml-training-notifier`. |
| `aws_lambda_function.notifier` | **λ Lambda** | Mismo wizard que dispatcher. **Name**: `ml-training-notifier`. **Timeout**: 30s. **Memory**: 128 MB. Env: `SNS_TOPIC_ARN` + `BATCH_LOG_GROUP` (nombre real del log group, ej. `/aws/batch/ml-training`, propagado desde el output del modulo batch — antes era construido inline con `f"/aws/batch/{PROJECT}"`, frágil si cambia el patron). |
| `aws_cloudwatch_event_rule.batch_failed` | **EventBridge** | `EventBridge > Rules > Create rule`. **Name**: `ml-training-batch-failed`. **Event bus**: default. **Rule type**: Rule with an event pattern. **Event source**: AWS services > AWS Batch > Batch Job State Change. **Specific status(es)**: FAILED. La consola te muestra un preview del JSON pattern. |
| `aws_cloudwatch_event_target.notifier` | **EventBridge** | Dentro de la rule: `Add target > Lambda function > ml-training-notifier`. |
| `aws_lambda_permission.notifier_eventbridge` | **λ Lambda** | NO existe en Console como recurso aparte — la consola lo crea **automaticamente** al asociar el target (te pide "Add permission"). En Terraform es explicito. |

**Conceptualmente — el patrón event-driven con EventBridge**:
- **EventBridge** = bus de eventos central de AWS; casi todo servicio publica eventos (Batch "Job State Change", S3 "Object Created"…). Publicar es gratis; pagás $1/M consumidos.
- **Rule** = filtro (`event_pattern`: `{source: aws.batch, detail-type: Batch Job State Change, status: FAILED}`) + `target` (Lambda, SNS, SQS…).
- **Por qué no Batch → SNS directo**: SNS no filtra/transforma el payload ni hace DescribeJobs. El notifier recibe el evento, hace `batch.describe_jobs` para sacar nombre/queue/log stream, arma un mensaje legible con link al log y `sns.publish`.
- **`aws_lambda_permission`**: Lambda no acepta invocaciones por default; cada source (EventBridge, S3, API GW) necesita una resource policy explícita. En Console es automático; en Terraform, recurso aparte.

</details>

📝 **CREAR/COPIAR `infra/modules/lambdas/notifier.tf`**. Copia el bloque completo.

```hcl
data "archive_file" "notifier" {
  type        = "zip"
  source_file = "${var.lambdas_src_dir}/notifier.py"
  output_path = "${path.module}/notifier.zip"
}

resource "aws_iam_role" "notifier" {
  name               = "${var.project}-notifier"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "notifier" {
  role = aws_iam_role.notifier.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = var.sns_topic_arn
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "notifier" {
  name              = "/aws/lambda/${var.project}-notifier"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "notifier" {
  function_name    = "${var.project}-notifier"
  role             = aws_iam_role.notifier.arn
  runtime          = "python3.12"
  handler          = "notifier.handler"
  filename         = data.archive_file.notifier.output_path
  source_code_hash = data.archive_file.notifier.output_base64sha256
  timeout          = 30
  memory_size      = 128

  environment {
    variables = {
      SNS_TOPIC_ARN   = var.sns_topic_arn
      BATCH_LOG_GROUP = var.batch_log_group_name
    }
  }

  depends_on = [aws_cloudwatch_log_group.notifier]
}

resource "aws_cloudwatch_event_rule" "batch_failed" {
  name        = "${var.project}-batch-failed"
  description = "Captura Batch jobs en estado FAILED"
  event_pattern = jsonencode({
    source        = ["aws.batch"]
    "detail-type" = ["Batch Job State Change"]
    detail = {
      status = ["FAILED"]
    }
  })
}

resource "aws_cloudwatch_event_target" "notifier" {
  rule      = aws_cloudwatch_event_rule.batch_failed.name
  target_id = "notifier"
  arn       = aws_lambda_function.notifier.arn
}

resource "aws_lambda_permission" "notifier_eventbridge" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.notifier.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.batch_failed.arn
}
```

#### 3.9.4 `modules/lambdas/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/lambdas/outputs.tf`**. Copia el bloque completo.

```hcl
output "dispatcher_function_name" { value = aws_lambda_function.dispatcher.function_name }
```

#### 3.9.4.1 `infra/lambdas/admission.py` — exclusión y estado compartidos

📝 **CREAR/COPIAR `infra/lambdas/admission.py`** antes de guardar los handlers. Ambos ZIP
incluyen este helper. Los locks no expiran por TTL: una recuperación verifica primero que
la invocación propietaria haya terminado; el borrado es condicional al owner observado.

```python
"""Shared admission lock for dispatcher and scheduler; no unsafe lease expiry."""

import os
import time
import uuid
from contextlib import contextmanager

import boto3
from botocore.config import Config


def table():
    return boto3.resource(
        "dynamodb",
        config=Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2}),
    ).Table(os.environ["ADMISSION_TABLE"])


@contextmanager
def locked(context=None):
    db = table()
    owner = uuid.uuid4().hex
    db.put_item(
        Item={
            "request_key": "__lock",
            "owner": owner,
            "created_at": int(time.time()),
            "invocation": getattr(context, "aws_request_id", "operator"),
            "log_stream": os.environ.get("AWS_LAMBDA_LOG_STREAM_NAME", ""),
        },
        ConditionExpression="attribute_not_exists(request_key)",
    )
    try:
        yield db
    finally:
        db.delete_item(
            Key={"request_key": "__lock"},
            ConditionExpression="#o = :o",
            ExpressionAttributeNames={"#o": "owner"},
            ExpressionAttributeValues={":o": owner},
        )


def unresolved(db):
    args = {"ConsistentRead": True}
    while True:
        page = db.scan(**args)
        if any(item.get("state") == "SUBMITTING" for item in page.get("Items", [])):
            return True
        if not page.get("LastEvaluatedKey"):
            return False
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
```

#### 3.9.5 `infra/lambdas/dispatcher.py`

```python
"""Validated, version-pinned, idempotent Batch admission."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time

import boto3
from admission import locked
from botocore.config import Config


def normalize_payload(event, allowed):
    if not isinstance(event, dict):
        raise ValueError("event debe ser un objeto")
    payload = event.get("detail", event)
    if not isinstance(payload, dict):
        raise ValueError("detail debe ser un objeto")
    if len(json.dumps(payload).encode()) > 8192:
        raise ValueError("payload demasiado grande")
    raw = payload.get("varieties")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("varieties debe ser texto no vacío")
    varieties = sorted(
        allowed
        if raw.strip().lower() == "all"
        else {v.strip().upper() for v in raw.split(",") if v.strip()}
    )
    if not varieties or not set(varieties) <= allowed:
        raise ValueError("varieties vacío o fuera de allowlist")
    tuning = payload.get("tuning", "prod")
    mode = payload.get("mode", "train")
    if not isinstance(tuning, str) or tuning not in {"smoke", "dev", "prod", "prod_xl"}:
        raise ValueError("tuning inválido")
    if not isinstance(mode, str) or mode not in {"train", "eda"}:
        raise ValueError("mode inválido")
    key = payload.get("s3_data_key", "BD_HISTORICO_ACUMULADO.xlsx")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._/\-]{1,1000}\.xlsx", key):
        raise ValueError("s3_data_key inválido")
    parallel = payload.get("parallel", 1)
    if type(parallel) is not int or not 1 <= parallel <= 32:
        raise ValueError("parallel debe ser entero entre 1 y 32")
    token = payload.get("retrain_token", "")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,64}", token):
        raise ValueError("retrain_token inválido")
    return dict(
        varieties=varieties,
        tuning=tuning,
        mode=mode,
        key=key,
        parallel=parallel,
        retrain_token=token,
    )


def handler(event, _context):
    try:
        payload = normalize_payload(event, set(os.environ["VARIETIES_ALLOWED"].split(",")))
    except ValueError as exc:
        return {"statusCode": 400, "body": str(exc)}
    s3 = boto3.client(
        "s3", config=Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2})
    )
    batch = boto3.client(
        "batch",
        config=Config(connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 1}),
    )
    bucket = os.environ["DATA_BUCKET"]
    version = s3.head_object(Bucket=bucket, Key=payload["key"]).get("VersionId")
    if not version or version == "null":
        raise RuntimeError("Dataset debe estar versionado antes de submit")
    definition_arn = os.environ["JOB_DEFINITION"]
    if not re.fullmatch(
        r"arn:[^:]+:batch:[^:]+:[0-9]{12}:job-definition/[^:]+:[0-9]+", definition_arn
    ):
        raise RuntimeError("JOB_DEFINITION debe fijar ARN y revisión aprobados")
    definitions = batch.describe_job_definitions(jobDefinitions=[definition_arn])["jobDefinitions"]
    if len(definitions) != 1 or definitions[0].get("status") != "ACTIVE":
        raise RuntimeError("Definición aprobada ausente o inactiva")
    definition = definitions[0]
    image = definition["containerProperties"]["image"]
    if not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise RuntimeError("La job definition requiere imagen por digest")
    request_key = hashlib.sha256(
        json.dumps(
            {
                **payload,
                "bucket": bucket,
                "version": version,
                "definition": definition["jobDefinitionArn"],
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    with locked(_context) as db:
        control = db.get_item(Key={"request_key": "__control"}, ConsistentRead=True).get("Item", {})
        if not control.get("enabled", False):
            return {"statusCode": 409, "body": "Admisión cerrada; ejecutar start verificado"}
        existing = db.get_item(Key={"request_key": request_key}, ConsistentRead=True).get("Item")
        if existing:
            if existing.get("jobId"):
                return {
                    "statusCode": 200,
                    "body": {
                        "jobId": existing["jobId"],
                        "request_key": request_key,
                        "deduplicated": True,
                    },
                }
            return {"statusCode": 409, "body": "Submit incierto; reconciliar antes de reintentar"}
        db.put_item(
            Item={
                "request_key": request_key,
                "state": "SUBMITTING",
                "created_at": int(time.time()),
                "invocation": getattr(_context, "aws_request_id", "unknown"),
                "definition": definition_arn,
                "version_id": version,
            },
            ConditionExpression="attribute_not_exists(request_key)",
        )
        command = ["--varieties", ",".join(payload["varieties"])]
        command += (
            ["--eda"]
            if payload["mode"] == "eda"
            else ["--tuning", payload["tuning"], "--parallel-varieties", str(payload["parallel"])]
        )
        result = batch.submit_job(
            jobName=f"{os.environ['PROJECT']}-{request_key[:32]}",
            jobQueue=os.environ[
                "JOB_QUEUE_ONDEMAND" if payload["tuning"] == "prod_xl" else "JOB_QUEUE_SPOT"
            ],
            jobDefinition=definition["jobDefinitionArn"],
            containerOverrides={
                "command": command,
                "environment": [
                    {"name": "S3_DATA_BUCKET", "value": bucket},
                    {"name": "S3_DATA_KEY", "value": payload["key"]},
                    {"name": "S3_DATA_VERSION_ID", "value": version},
                    {"name": "PROJECT", "value": os.environ["PROJECT"]},
                    {"name": "IMAGE_DIGEST", "value": image.split("@", 1)[1]},
                    {"name": "TRAINING_INVOCATION_ID", "value": request_key},
                ],
            },
            tags={"request_key": request_key},
        )
        db.put_item(
            Item={"request_key": request_key, "state": "SUBMITTED", "jobId": result["jobId"]}
        )
        return {"statusCode": 200, "body": {"jobId": result["jobId"], "request_key": request_key}}
```

**Contrato de admisión:** la revisión de Batch y la imagen son las aprobadas por el release;
la versión S3 y el payload forman la identidad de la solicitud. `SubmitJob` tiene un solo
intento de transporte: una respuesta perdida deja `SUBMITTING`, no autoriza reenviar.
Conserva `request_key` y jobId. El cliente debe leer tanto FunctionError como statusCode del
handler. No hay garantía de exactly-once ante pérdida de respuesta de la API de Batch.

✅ **Pruebas obligatorias antes del smoke:** payload inválido → 400; admisión cerrada → 409;
misma solicitud → mismo jobId; dataset o revisión distinta → nueva identidad; timeout de submit
→ SUBMITTING sin segundo envío. Simula dos invocaciones concurrentes y un lock huérfano.
La repetición deliberada usa un nuevo `retrain_token`; nunca lo uses para saltar una incertidumbre.

Fuentes: [SubmitJob](https://docs.aws.amazon.com/batch/latest/APIReference/API_SubmitJob.html) y
[reintentos del SDK](https://docs.aws.amazon.com/boto3/latest/guide/retries.html).

#### 3.9.6 `infra/lambdas/notifier.py`

```python
"""Lambda notifier: traduce un evento de Batch FAILED a un email SNS legible."""

from __future__ import annotations

import json
import logging
import os

import boto3

log = logging.getLogger()
log.setLevel(logging.INFO)

sns = boto3.client("sns")

SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
AWS_REGION = os.environ["AWS_REGION"]
BATCH_LOG_GROUP = os.environ["BATCH_LOG_GROUP"]


def _cw_url_encode(s: str) -> str:
    """CloudWatch UI hace doble URL-decode del log group/stream name.

    "/" se vuelve "$252F" (% URL-encoded a %25, luego %25 + 2F = $252F).
    """
    return s.replace("/", "$252F")


def handler(event, _context):
    log.info("event: %s", json.dumps(event)[:1500])

    detail = event.get("detail", {})
    job_id = detail.get("jobId")
    if not job_id:
        return {"statusCode": 400, "body": "no jobId in event"}

    job_name = detail.get("jobName", "?")
    queue_arn = detail.get("jobQueue", "?")
    reason = detail.get("statusReason", "?")
    container = detail.get("container", {})
    exit_code = container.get("exitCode", "?")
    log_stream = container.get("logStreamName")

    log_url = "(no log stream)"
    if log_stream:
        log_url = (
            f"https://{AWS_REGION}.console.aws.amazon.com/cloudwatch/home"
            f"?region={AWS_REGION}#logsV2:log-groups/log-group/"
            f"{_cw_url_encode(BATCH_LOG_GROUP)}/log-events/"
            f"{_cw_url_encode(log_stream)}"
        )

    subject = f"[ml-training] Job FAILED: {job_name}"
    body = "\n".join(
        [
            f"Job ID:    {job_id}",
            f"Job name:  {job_name}",
            f"Queue:     {queue_arn.rsplit('/', 1)[-1]}",
            f"Exit code: {exit_code}",
            f"Reason:    {reason}",
            f"Logs:      {log_url}",
        ]
    )

    sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject[:100], Message=body)
    log.info("notified jobId=%s", job_id)
    return {"statusCode": 200, "body": "notified"}
```

#### 3.9.7 Apendear `module "lambdas"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues de
`module "monitoring"` de #3.8.4):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "lambdas" {
  admission_table_name = module.storage.admission_table_name
  admission_table_arn  = module.storage.admission_table_arn
  job_definition_arn   = module.batch.job_definition_arn
  source               = "../../modules/lambdas"

  project                 = var.project
  job_queue_spot_arn      = module.batch.job_queue_spot_arn
  job_queue_ondemand_arn  = module.batch.job_queue_ondemand_arn
  job_queue_spot_name     = module.batch.job_queue_spot
  job_queue_ondemand_name = module.batch.job_queue_ondemand
  job_definition_name     = module.batch.job_definition_name
  data_bucket             = module.storage.data_bucket
  varieties_allowed       = var.varieties_allowed
  sns_topic_arn           = module.monitoring.sns_topic_arn
  batch_log_group_name    = module.batch.log_group_name
  log_retention_days      = var.log_retention_days
  lambdas_src_dir         = "${path.module}/../../lambdas"
}
```

> **Checkpoint**: el `lambdas_src_dir` apunta a `infra/lambdas/`
> (donde estan los `.py` de #3.9.5 y #3.9.6). Si todavia no pegaste
> los `.py`, `terraform plan` truena al hacer `archive_file` del zip.
> Por eso #3.9 te dice **primero pegar los `.py`, despues los `.tf`**.

> **Gotcha #3.9**: el módulo NO tiene `main.tf`; tiene `dispatcher.tf + notifier.tf` (split). Verificar también `python3 -m py_compile infra/lambdas/dispatcher.py infra/lambdas/notifier.py` sin errores.

---


✅ **Checkpoint documental de #3.9: dispatcher y notifier.**

```bash
terraform fmt -check -recursive infra/modules/lambdas
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.10 `modules/scheduler/` — auto on/off RDS + Fargate

Una Lambda + 2 crons EventBridge. La Lambda hace `start`/`stop` segun
el payload. Antes de stop, chequea Batch jobs RUNNING — si hay, posterga
(no apaga). Lockeado a PET (UTC-5).

> **Orden de pegado**: igual que #3.9, `modules/scheduler/main.tf`
> empaca `infra/lambdas/scheduler.py` con `data "archive_file"`. Pegar
> **primero** #3.10.4 (`scheduler.py`) en `infra/lambdas/scheduler.py`,
> y **despues** #3.10.1-#3.10.3 (los `.tf`). Asi `task infra:validate` /
> el primer apply en Parte 4 no truena por archivo inexistente.

#### 3.10.1 `modules/scheduler/variables.tf`

📝 **CREAR/COPIAR `infra/modules/scheduler/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "ecs_cluster_name" { type = string }
variable "ecs_service_name_mlflow" { type = string }
variable "ecs_service_name_api" { type = string }
variable "ecs_service_name_ui" { type = string }
variable "rds_instance_id" { type = string }
variable "job_queue_spot_name" { type = string }
variable "job_queue_ondemand_name" { type = string }
variable "work_start_hour_local" { type = number }
variable "work_end_hour_local" { type = number }
variable "tz_offset_hours" {
  type    = number
  default = -5
}
variable "workdays_cron" {
  type    = string
  default = "WED,THU" # ciclo miercoles+jueves (antes: "MON,WED,FRI")
}
variable "log_retention_days" { type = number }
variable "lambdas_src_dir" { type = string }
variable "admission_table_name" { type = string }
variable "admission_table_arn" { type = string }
variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
variable "work_schedule_enabled" {
  type    = bool
  default = false
}
```

#### 3.10.2 `modules/scheduler/main.tf`

3 sub-bloques al mismo `modules/scheduler/main.tf`:

##### 3.10.2.a — Lambda function + IAM

Empaqueta `infra/lambdas/scheduler.py` (que ya creaste antes — ver
callout arriba). IAM con scope a ECS update-service, RDS start/stop,
y Batch describe — todo `Resource="*"` porque los recursos del proyecto
son los unicos en la cuenta con esos names; refinable a ARN especifico
en hardening (futuro).

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_iam_role.scheduler` + inline policy | **IAM** | `IAM > Roles > Create role > Lambda`. **Permissions**: inline policy con `ecs:UpdateService/DescribeServices`, `rds:StartDBInstance/StopDBInstance/DescribeDBInstances`, `batch:ListJobs/DescribeJobs`, `logs:*`. **Name**: `ml-training-scheduler`. |
| `aws_lambda_function.scheduler` | **λ Lambda** | `Create function > Author from scratch`. **Name**: `ml-training-scheduler`. **Runtime**: Python 3.12. **Execution role**: el de arriba. Subir `scheduler.zip`. **Handler**: `scheduler.handler`. **Timeout**: 900s / 15 min (cubre RDS cold start ~5-8 min + espera a MLflow running). **Memory**: 256 MB. **Env vars**: PROJECT, ECS_CLUSTER, ECS_SVC_MLFLOW, ECS_SVC_API, ECS_SVC_UI, RDS_INSTANCE, JOB_QUEUE_SPOT, JOB_QUEUE_ONDEMAND. |

**Conceptualmente — por qué UN Lambda con payload `action`, no DOS**:
- Dos Lambdas (`start`/`stop`) duplicarían el código compartido (auth ECS, espera de healthy, errores).
- **El patrón**: una sola Lambda que recibe `{"action": "start|stop"}` y despacha adentro (`if action == "start": _start_all()`). Reusa helpers + 1 IAM + 1 log group.
- **`timeout=900`**: RDS cold start no es instantáneo — la Lambda espera a `available` (loop ~8 min) antes de arrancar Fargate; con 60s/300s timeoutearía.
- **`Resource="*"` en IAM**: laxo pero los nombres son únicos al proyecto; en hardening (futuro) → ARNs específicos.

</details>

📝 **CREAR/COPIAR `infra/modules/scheduler/main.tf`**. Copia el bloque completo.

```hcl
locals {
  start_hour_utc = (var.work_start_hour_local - var.tz_offset_hours + 24) % 24
  stop_hour_utc  = (var.work_end_hour_local - var.tz_offset_hours + 24) % 24

  stop_wraps_day = (var.work_end_hour_local - var.tz_offset_hours) >= 24

  next_day = {
    MON = "TUE", TUE = "WED", WED = "THU", THU = "FRI",
    FRI = "SAT", SAT = "SUN", SUN = "MON"
  }
  stop_days = local.stop_wraps_day ? join(",", [
    for d in split(",", var.workdays_cron) : local.next_day[trimspace(upper(d))]
  ]) : var.workdays_cron
}

data "archive_file" "scheduler" {
  type = "zip"
  source {
    content  = file("${var.lambdas_src_dir}/scheduler.py")
    filename = "scheduler.py"
  }
  source {
    content  = file("${var.lambdas_src_dir}/admission.py")
    filename = "admission.py"
  }
  output_path = "${path.module}/scheduler.zip"
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.project}-scheduler"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:Scan"], Resource = var.admission_table_arn },
      {
        Effect   = "Allow"
        Action   = ["ecs:UpdateService", "ecs:DescribeServices"]
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "rds:StartDBInstance", "rds:StopDBInstance", "rds:DescribeDBInstances"
        ]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["batch:ListJobs", "batch:DescribeJobs"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "scheduler" {
  name              = "/aws/lambda/${var.project}-scheduler"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "scheduler" {
  function_name    = "${var.project}-scheduler"
  role             = aws_iam_role.scheduler.arn
  runtime          = "python3.12"
  handler          = "scheduler.handler"
  filename         = data.archive_file.scheduler.output_path
  source_code_hash = data.archive_file.scheduler.output_base64sha256
  timeout          = 900
  memory_size      = 256

  environment {
    variables = {
      DATABASE_BOOTSTRAP_COMPLETE = tostring(var.database_bootstrap_complete)
      ADMISSION_TABLE             = var.admission_table_name
      PROJECT                     = var.project
      ECS_CLUSTER                 = var.ecs_cluster_name
      ECS_SVC_MLFLOW              = var.ecs_service_name_mlflow
      ECS_SVC_API                 = var.ecs_service_name_api
      ECS_SVC_UI                  = var.ecs_service_name_ui
      RDS_INSTANCE                = var.rds_instance_id
      JOB_QUEUE_SPOT              = var.job_queue_spot_name
      JOB_QUEUE_ONDEMAND          = var.job_queue_ondemand_name
      WORKDAYS_CRON               = var.workdays_cron
      WORK_START_LOCAL            = tostring(var.work_start_hour_local)
      WORK_END_LOCAL              = tostring(var.work_end_hour_local)
      TZ_OFFSET_HOURS             = tostring(var.tz_offset_hours)
    }
  }

  depends_on = [aws_cloudwatch_log_group.scheduler]
}
```

##### 3.10.2.b — EventBridge rules (start, stop, keepstop)

3 crons: `start` (8 AM PET), `stop` (12 PM PET), `keepstop` (cada 6h
defensa contra el auto-arranque de RDS post-7-dias-stopped). El offset
PET→UTC se calcula en `locals` y se enchufa al `cron(0 H ? * WED,THU *)`.
El `stop` usa `local.stop_days` (los tokens corridos un dia) porque con corte
a las 20:00 PET la hora UTC cae al dia siguiente — ver el `locals` de #3.10.2.a.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_cloudwatch_event_rule.start` | **EventBridge** | `EventBridge > Rules > Create rule`. **Name**: `ml-training-start`. **Event bus**: default. **Rule type**: Schedule. **Schedule pattern**: A fine-grained schedule that runs at a specific time. **Cron expression**: `cron(0 13 ? * WED,THU *)` (13 UTC = 08:00 PET; default workdays_cron). |
| `aws_cloudwatch_event_target.start` | **EventBridge** | Dentro de la rule: `Add target > Lambda function > ml-training-scheduler`. **Configure target input**: Constant (JSON text): `{"action": "start"}`. |
| `aws_cloudwatch_event_rule.stop` + target | **EventBridge** | Mismo wizard, name `-stop`, cron `cron(0 21 ? * WED,THU *)` (21 UTC = 16:00 PET, mismo dia), input `{"action":"stop"}`. Si movés el corte a ≥19:00 PET los días se corren solos vía `local.stop_days` — ver #3.10.2.a. |
| `aws_cloudwatch_event_rule.rds_keepstop` + target | **EventBridge** | Mismo wizard, name `-rds-keepstop`, **Schedule pattern**: A schedule that runs at a regular rate. **Rate expression**: `rate(6 hours)`. Input `{"action":"keepstop"}`. |

**Conceptualmente — por qué 3 rules y no 1 sola**:
- Una sola rule con 3 targets ejecutaría los 3 inputs en cada tick. Cada rule tiene 1 propósito y 1 cron.
- **Cron de EventBridge**: `cron(min hour day-of-month month day-of-week year)` (6 campos, no los 5 de Linux). El `?` = "no me importa" (mutuamente excluyente entre day-of-month y day-of-week).
- **`WED,THU`**: este repo opera 2 días; cualquier subset funciona. Usa lista por comas, no rangos — `local.stop_days` no expande `MON-FRI`.
- **`rate(6 hours)` para keepstop**: RDS dejado `stopped` >7 días lo enciende AWS solo "por mantenimiento" (~$15 sorpresa/mes). El keepstop lo re-apaga si lo encuentra `available` fuera de ventana.

</details>

📝 **AGREGAR al final de `infra/modules/scheduler/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_cloudwatch_event_rule" "start" {
  state               = var.work_schedule_enabled ? "ENABLED" : "DISABLED"
  name                = "${var.project}-start"
  description         = "${var.workdays_cron} ${var.work_start_hour_local}:00 PET start RDS+Fargate"
  schedule_expression = "cron(0 ${local.start_hour_utc} ? * ${var.workdays_cron} *)"
}

resource "aws_cloudwatch_event_target" "start" {
  rule      = aws_cloudwatch_event_rule.start.name
  target_id = "scheduler-start"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "start" })
}

resource "aws_cloudwatch_event_rule" "stop" {
  state               = var.work_schedule_enabled ? "ENABLED" : "DISABLED"
  name                = "${var.project}-stop"
  description         = "${var.workdays_cron} ${var.work_end_hour_local}:00 PET stop RDS+Fargate"
  schedule_expression = "cron(0 ${local.stop_hour_utc} ? * ${local.stop_days} *)"
}

resource "aws_cloudwatch_event_target" "stop" {
  rule      = aws_cloudwatch_event_rule.stop.name
  target_id = "scheduler-stop"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "stop" })
}

resource "aws_cloudwatch_event_rule" "rds_keepstop" {
  state               = var.work_schedule_enabled ? "ENABLED" : "DISABLED"
  name                = "${var.project}-rds-keepstop"
  description         = "Cada 6h: re-stop RDS si quedo RUNNING fuera de ventana"
  schedule_expression = "rate(6 hours)"
}

resource "aws_cloudwatch_event_target" "rds_keepstop" {
  rule      = aws_cloudwatch_event_rule.rds_keepstop.name
  target_id = "scheduler-keepstop"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "keepstop" })
}
```

##### 3.10.2.c — Permissions (EventBridge → Lambda)

EventBridge no puede invocar Lambdas por defecto; cada rule necesita
su propia `lambda_permission` con `source_arn` matching. 3 rules =
3 permissions.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

En Console, cuando agregas una rule como target de una Lambda, el wizard pregunta automaticamente "Add the necessary permissions for the target to be invoked by this rule?" → al hacer click en "Confirm", la consola agrega esta resource policy a la Lambda. Por eso en Console no ves recursos `aws_lambda_permission` aparte — son **invisibles, gestionados por el wizard**.

En Terraform es **explicito** porque Terraform no infiere ese tipo de "side effect" — necesita un recurso declarativo. Si te olvidas el `aws_lambda_permission`, EventBridge dispara la rule, pero Lambda devuelve `403 AccessDenied` y nunca corre.

**Conceptualmente — el modelo de permisos cruzados de AWS**: dos lados autorizan la invocación:
- **Invocador (EventBridge)**: tiene `lambda:InvokeFunction` implícito, no requiere tf.
- **Invocado (Lambda)**: una "resource policy" que permite a `events.amazonaws.com` (con `source_arn` matching) invocarla — **ESTE** es el `aws_lambda_permission`.

Sin ella, Lambda rechaza aunque el caller tenga IAM. Mismo patrón que `aws_lambda_permission.notifier_eventbridge` (#3.9.3).

</details>

📝 **AGREGAR al final de `infra/modules/scheduler/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
resource "aws_lambda_permission" "start" {
  statement_id  = "AllowStart"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.start.arn
}

resource "aws_lambda_permission" "stop" {
  statement_id  = "AllowStop"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.stop.arn
}

resource "aws_lambda_permission" "keepstop" {
  statement_id  = "AllowKeepstop"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rds_keepstop.arn
}
```

> **Checkpoint despues de 3.10.2.a-c**: `terraform fmt
> infra/modules/scheduler/main.tf`.

#### 3.10.3 `modules/scheduler/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/scheduler/outputs.tf`**. Copia el bloque completo.

```hcl
```

#### 3.10.4 `infra/lambdas/scheduler.py`

> **NOTA**: este es el **archivo real de produccion** `infra/lambdas/scheduler.py`
> (paridad 1:1 con el repo). Incluye los patches integrados:
> - **Patch 13.1 — ventana configurable**: `_parse_workdays` parsea `WORKDAYS_CRON`
>   (`WED,THU`) y `_keepstop` usa `WORK_START_LOCAL`/`WORK_END_LOCAL`/`TZ_OFFSET_HOURS`
>   (inyectados por el modulo, #3.10.2) en vez de tener la ventana hardcodeada.
> - **Patch 13.3 — wake secuencial**: `_start` arranca **RDS → MLflow (con wait
>   hasta available/running) → API + UI**, no en paralelo. Asi el
>   container MLflow no falla el healthcheck por arrancar antes que RDS, y la API
>   (lazy-load) tolera que MLflow todavia este cargando.
> - **App stack (Capa 4.5)**: `_start`/`_stop` escalan tambien `api` + `ui`
>   (`ECS_SVC_API`/`ECS_SVC_UI`, con defaults tolerantes `"api"`/`"ui"`).

```python
"""Lambda scheduler: start/stop RDS + Fargate.

Acciones:
- start:    arranca RDS + ECS services secuencialmente (RDS -> MLflow -> API/UI)
- stop:     baja ECS services a 0 + para RDS. Antes chequea Batch jobs RUNNING.
- keepstop: cada 6h. Si RDS quedo RUNNING fuera de ventana, lo re-para.
            Ventana parametrizada via WORKDAYS_CRON + WORK_START_LOCAL +
            WORK_END_LOCAL + TZ_OFFSET_HOURS (se evalua en hora local, no UTC).
"""

from __future__ import annotations

import logging
import os
import time

import boto3
from admission import locked, unresolved
from botocore.config import Config

log = logging.getLogger()
log.setLevel(logging.INFO)

SDK = Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2})
ecs = boto3.client("ecs", config=SDK)
rds = boto3.client("rds", config=SDK)
batch = boto3.client("batch", config=SDK)

ECS_CLUSTER = os.environ["ECS_CLUSTER"]
ECS_SVC_MLFLOW = os.environ["ECS_SVC_MLFLOW"]
ECS_SVC_API = os.environ.get("ECS_SVC_API", "api")
ECS_SVC_UI = os.environ.get("ECS_SVC_UI", "ui")
RDS_INSTANCE = os.environ["RDS_INSTANCE"]
JOB_QUEUE_SPOT = os.environ["JOB_QUEUE_SPOT"]
JOB_QUEUE_ONDEMAND = os.environ["JOB_QUEUE_ONDEMAND"]

_WEEKDAY_MAP = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


def _parse_workdays(cron_token: str) -> set[int]:
    """Parsea 'MON,WED,FRI' o 'MON-FRI' a un set de tm_wday (0=lunes)."""
    cron_token = cron_token.strip().upper()
    if "-" in cron_token:
        a, b = cron_token.split("-", 1)
        ia, ib = _WEEKDAY_MAP[a.strip()], _WEEKDAY_MAP[b.strip()]
        return set(range(ia, ib + 1))
    return {_WEEKDAY_MAP[tok.strip()] for tok in cron_token.split(",") if tok.strip()}


def _running_jobs() -> list[str]:
    """Todos los jobs activos; un error de AWS impide continuar el apagado."""
    ids: list[str] = []
    paginator = batch.get_paginator("list_jobs")
    for queue in (JOB_QUEUE_SPOT, JOB_QUEUE_ONDEMAND):
        for status in ("SUBMITTED", "PENDING", "RUNNABLE", "STARTING", "RUNNING"):
            for resp in paginator.paginate(jobQueue=queue, jobStatus=status):
                ids.extend(j["jobId"] for j in resp.get("jobSummaryList", []))
    return ids


def _set_desired(service: str, count: int) -> bool:
    """Solicitar un cambio y reportar servicios ausentes explícitamente."""
    try:
        ecs.update_service(cluster=ECS_CLUSTER, service=service, desiredCount=count)
        log.info("ecs %s -> desiredCount=%d", service, count)
        return True
    except (ecs.exceptions.ServiceNotFoundException, ecs.exceptions.ServiceNotActiveException):
        log.warning("ecs %s no existe o esta INACTIVE (stack hibernado?) -> skip", service)
        raise RuntimeError(f"Servicio {service} ausente o inactivo") from None


_deadline = 0.0


def _pause(seconds):
    if time.monotonic() + seconds >= _deadline:
        raise TimeoutError(
            "Presupuesto de espera agotado; admisión sigue cerrada, repetir la misma acción"
        )
    time.sleep(seconds)


def _wait_services(services, zero=False):
    while True:
        result = ecs.describe_services(cluster=ECS_CLUSTER, services=services)
        rows = result.get("services", [])
        if result.get("failures") or len(rows) != len(services):
            raise RuntimeError("No se pudo observar todo el conjunto ECS")
        if zero:
            ready = all(
                x.get("desiredCount") == 0
                and x.get("runningCount") == 0
                and x.get("pendingCount") == 0
                for x in rows
            )
        else:
            ready = all(
                x.get("desiredCount") == 1
                and x.get("runningCount") == 1
                and x.get("pendingCount") == 0
                and len(x.get("deployments", [])) == 1
                and x["deployments"][0].get("rolloutState") == "COMPLETED"
                for x in rows
            )
        if ready:
            return
        _pause(10)


def _start():
    """Wake secuencial: RDS -> MLflow -> API/UI (Patch 13.3).

    Por que serializar y no lanzar todo en paralelo:
    1. El container MLflow intenta conectar a RDS al arrancar. Si RDS
       no esta available, falla healthcheck startPeriod -> ECS lo
       reinicia. Costoso en tiempo.
    2. La API hace lazy-load de los modelos desde MLflow: si arranca
       antes, la UI muestra el stack vacio. Mejor secuencial.
    """
    log.info("=== START (secuencial: RDS -> MLflow -> API/UI) ===")

    db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
    if db["DBInstanceStatus"] == "stopped":
        rds.start_db_instance(DBInstanceIdentifier=RDS_INSTANCE)
        log.info("rds start_db_instance ack")

    state = db["DBInstanceStatus"]
    for i in range(48):
        db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
        state = db["DBInstanceStatus"]
        log.info("rds[%d]=%s", i, state)
        if state == "available":
            break
        _pause(10)
    else:
        raise RuntimeError(f"RDS no available tras 8 min (estado={state})")

    log.info("rds OK -> arrancando MLflow")

    if _set_desired(ECS_SVC_MLFLOW, 1):
        for i in range(30):
            svc = ecs.describe_services(cluster=ECS_CLUSTER, services=[ECS_SVC_MLFLOW])["services"][
                0
            ]
            running = svc.get("runningCount", 0)
            log.info("mlflow[%d]: running=%d desired=%d", i, running, svc.get("desiredCount", 0))
            if running >= 1:
                break
            _pause(10)
        else:
            raise RuntimeError("MLflow no está running tras 5 min")

    for svc in (ECS_SVC_API, ECS_SVC_UI):
        _set_desired(svc, 1)
    log.info("=== START OK ===")


def _stop():
    log.info("=== STOP ===")
    running = _running_jobs()
    if running:
        log.warning(
            "Batch jobs activos (%d): %s. Postponiendo stop hasta proximo cron.",
            len(running),
            running[:5],
        )
        raise RuntimeError("Drain pendiente: hay jobs Batch activos")

    services = [ECS_SVC_MLFLOW, ECS_SVC_API, ECS_SVC_UI]
    for svc in services:
        _set_desired(svc, 0)
    _wait_services(services, zero=True)
    observed = ecs.describe_services(cluster=ECS_CLUSTER, services=services)
    if observed.get("failures") or len(observed.get("services", [])) != len(services):
        raise RuntimeError("No se pudo verificar el drain de ECS")
    if any(
        s.get("runningCount", 0) or s.get("pendingCount", 0) or s.get("desiredCount", 0)
        for s in observed["services"]
    ):
        raise RuntimeError("ECS aún tiene tareas; no apagar RDS")
    db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
    state = db["DBInstanceStatus"]
    if state == "available":
        rds.stop_db_instance(DBInstanceIdentifier=RDS_INSTANCE)
    elif state not in {"stopping", "stopped"}:
        raise RuntimeError(f"RDS no puede apagarse desde {state}")
    for _ in range(30):
        current = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
        if current["DBInstanceStatus"] == "stopped":
            return
        _pause(15)
    raise RuntimeError("Timeout esperando RDS stopped; admisión permanece cerrada")


def _handle(event, _context):
    action = (event or {}).get("action", "stop")
    if action == "start":
        _start()
    elif action == "stop":
        _stop()
    else:
        raise ValueError(f"action desconocida: {action}")
    return {"statusCode": 200, "body": action}


def handler(event, context):
    global _deadline
    _deadline = time.monotonic() + min(
        720, max(0, context.get_remaining_time_in_millis() / 1000 - 90)
    )
    action = (event or {}).get("action", "stop")
    # keepstop delegates to the same drain protocol; no independent DB stop.
    if action == "keepstop":
        now = time.gmtime(time.time() + int(os.environ.get("TZ_OFFSET_HOURS", "-5")) * 3600)
        if now.tm_wday in _parse_workdays(os.environ.get("WORKDAYS_CRON", "WED,THU")) and int(
            os.environ.get("WORK_START_LOCAL", "8")
        ) <= now.tm_hour < int(os.environ.get("WORK_END_LOCAL", "16")):
            return {"statusCode": 200, "body": "in-window"}
        action = "stop"
    if action not in {"start", "stop"}:
        raise ValueError("Acción inválida")
    if action == "start" and os.environ.get("DATABASE_BOOTSTRAP_COMPLETE") != "true":
        raise RuntimeError("Bootstrap DB y manifest deben verificarse antes de start")
    with locked(context) as db:
        control = db.get_item(Key={"request_key": "__control"}, ConsistentRead=True).get("Item", {})
        if action == "start" and control.get("maintenance", False):
            raise RuntimeError("Mantenimiento activo: no se abre admisión ni se arranca por cron")
        control.update(request_key="__control", enabled=False)
        db.put_item(Item=control)
        if action == "stop" and unresolved(db):
            raise RuntimeError("Submit incierto; no apagar hasta reconciliar")
        result = _handle({"action": action}, context)
        if action == "start":
            _wait_services([ECS_SVC_MLFLOW, ECS_SVC_API, ECS_SVC_UI])
            control.update(enabled=True)
            db.put_item(Item=control)
        return result
```

#### 3.10.5 Apendear `module "scheduler"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues de
`module "lambdas"` de #3.9.7):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "scheduler" {
  work_schedule_enabled       = var.work_schedule_enabled
  database_bootstrap_complete = var.database_bootstrap_complete
  admission_table_name        = module.storage.admission_table_name
  admission_table_arn         = module.storage.admission_table_arn
  source                      = "../../modules/scheduler"

  project                 = var.project
  ecs_cluster_name        = module.mlflow.cluster_name
  ecs_service_name_mlflow = module.mlflow.service_name
  ecs_service_name_api    = module.api.service_name
  ecs_service_name_ui     = module.ui.service_name
  rds_instance_id         = module.mlflow.rds_instance_id
  job_queue_spot_name     = module.batch.job_queue_spot
  job_queue_ondemand_name = module.batch.job_queue_ondemand
  work_start_hour_local   = var.work_start_hour_local
  work_end_hour_local     = var.work_end_hour_local
  workdays_cron           = var.workdays_cron
  log_retention_days      = var.log_retention_days
  lambdas_src_dir         = "${path.module}/../../lambdas"
}
```

> **Checkpoint**: scheduler consume `cluster_name` / `service_name` /
> `rds_instance_id` para escalar Fargate a 0 y parar RDS fuera de
> horario laboral. Igual que #3.9.7, depende de que `scheduler.py`
> (#3.10.4) ya este pegado.

> **Gotcha #3.10**: la guía muestra la versión **real de producción** de `scheduler.py` (paridad 1:1 con el repo): `WORKDAYS_CRON` + wake secuencial RDS→MLflow→API/UI. Validar tras pegar con `python3 -m py_compile infra/lambdas/scheduler.py`.

---


✅ **Checkpoint documental de #3.10: lifecycle programado.**

```bash
terraform fmt -check -recursive infra/modules/scheduler
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

**Checkpoint de lifecycle:** start abre admisión solo cuando ECS está estable; stop cierra
admisión antes del drain y rechaza jobs activos o submits inciertos. Todos los waits comparten
un presupuesto, reservando 90 segundos para cerrar la invocación y liberar su lock. Un timeout
no acredita éxito: conserva admisión cerrada y repite la misma acción tras revisar estado.
Si Lambda fue terminada a la fuerza, verifica request ID/log stream antes de recuperar el lock.
No liberes por antigüedad ni restaures una tabla de locks como si sus propietarios siguieran vivos.

### 3.11 `modules/cicd/` — OIDC trust + GHA roles

Dos roles: `gha-deploy` (terraform apply, push ECR) y `gha-train`
(invoke Lambda dispatcher). El trust acepta únicamente `main` y el GitHub
Environment `production`; una PR o cualquier branch no protegida no puede
obtener credenciales AWS.

> **🔗 Orden OIDC end-to-end** (cuándo se crea qué):
>
> 1. **#2.5** crea el OIDC provider en la cuenta AWS via CLI
>    (`aws iam create-open-id-connect-provider`). **Pre-Terraform**: si
>    falta este paso, el apply de Ola C3 (#4.5.3) explota con
>    `data "aws_iam_openid_connect_provider" ... no such entity`.
> 2. **#3.11.2** (este módulo) declara los 2 roles que **asumen** ese
>    provider (`gha-deploy` / `gha-train`) usando `var.oidc_provider_arn`.
> 3. **#3.11.5** (`consumer-iam`) declara un rol cross-repo que asume el
>    OIDC del repo consumer (`ml_serving`) — requiere que ese repo
>    haya creado su propio provider, no éste.
> 4. El `sub` debe coincidir exactamente con `main` o con el environment
>    `production`; no se usa el wildcard `repo:<org>/<repo>:*`.
>
> Si el repo en GitHub cambia de nombre/org, hay que **regenerar tanto**
> el OIDC provider (#2.5) **como** los roles (este módulo): el `sub`
> hardcoded del trust no se ajusta solo.

#### 3.11.1 `modules/cicd/variables.tf`

📝 **CREAR/COPIAR `infra/modules/cicd/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "github_org" { type = string }
variable "github_repo" { type = string }
variable "oidc_provider_arn" { type = string }
```

#### 3.11.2 `modules/cicd/main.tf`

<details>
<summary><strong>Equivalente en AWS Console</strong> — los 2 IAM Roles con trust OIDC y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_iam_role.deploy` con trust OIDC | **IAM** | Crear rol Web identity para GitHub, audience `sts.amazonaws.com`, limitado a `main` y al environment `production`. Nunca dejar branch vacía ni usar `repo:*`. |
| `aws_iam_role.train` con mismo trust | **IAM** | Mismo wizard de Web identity. **Permissions**: SOLO `lambda:InvokeFunction` sobre el dispatcher + `batch:Describe/ListJobs` + `logs:GetLogEvents`. **Name**: `ml-training-gha-train`. |

**Conceptualmente — el flujo OIDC paso a paso**:
1. GHA arranca un workflow con `permissions: id-token: write`.
2. GH genera un **JWT** firmado con claims `iss`, `aud=sts.amazonaws.com`, `sub=repo:org/ml_training:ref:refs/heads/main`, etc.
3. `aws-actions/configure-aws-credentials@v4` manda el JWT a STS (`sts:AssumeRoleWithWebIdentity`, `RoleArn=ml-training-gha-deploy`).
4. STS valida firma, `aud` y un `sub` exacto de `main` o `environment:production`.
5. STS devuelve credenciales temporales (~1h) con los permisos del rol.
6. **No hay secrets de larga duración en GitHub** — la gran ventaja vs `AWS_ACCESS_KEY_ID`/`SECRET` eternos como GH Secrets.
- **Trust exacto**: limita repo y contexto. Restringir solo el repo todavía
  permitiría que una PR o branch no protegida intentara asumir el rol.
- **`gha-deploy` es PODEROSO** (`iam:*`, `ec2:*`, `rds:*`): branch protection (#6.6) + Environments con approval (#6.5) son las únicas barreras entre `git push` y `terraform destroy`.
- **`gha-train` es MÍNIMO**: solo invoca el dispatcher; lo peor sería submitear un job (gasto acotado por `dispatcher.py`).

</details>

📝 **CREAR/COPIAR `infra/modules/cicd/main.tf`**. Copia el bloque completo.

```hcl
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  gha_oidc_trust = templatefile("${path.module}/../_shared/assume-github-oidc.json.tftpl", {
    provider_arn = var.oidc_provider_arn
    org          = var.github_org
    repo         = var.github_repo
  })
}

resource "aws_iam_role" "deploy" {
  name               = "${var.project}-gha-deploy"
  assume_role_policy = local.gha_oidc_trust
}

resource "aws_iam_role_policy" "deploy" {
  role = aws_iam_role.deploy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # Terraform: state remoto + lock nativo S3 (use_lockfile en backend "s3").
      {
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:PutObject", "s3:ListBucket", "s3:DeleteObject"]
        Resource = [
          "arn:aws:s3:::${var.project}-tfstate-*",
          "arn:aws:s3:::${var.project}-tfstate-*/*"
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "ecr:GetAuthorizationToken",
          "ecr:BatchCheckLayerAvailability",
          "ecr:GetDownloadUrlForLayer",
          "ecr:BatchGetImage",
          "ecr:InitiateLayerUpload",
          "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload",
          "ecr:PutImage"
        ]
        Resource = "*" # ECR scoping necesita el endpoint para auth, * es estandar
      },
      # Terraform: scope amplio a proposito. El limite real es el trust OIDC
      # (solo este repo, solo main/production), no la lista de acciones.
      # Ojo: no existe el prefijo `vpc:` en IAM; VPC vive bajo `ec2:`.
      {
        Effect = "Allow"
        Action = [
          "ec2:*", "iam:*", "rds:*", "logs:*",
          "ecs:*", "elasticloadbalancing:*", "servicediscovery:*",
          "batch:*", "lambda:*", "events:*", "sns:*",
          "cloudwatch:*", "secretsmanager:*", "kms:*",
          "dynamodb:*", "acm:*", "route53:*", "cognito-idp:*",
          "s3:GetBucketLocation", "s3:ListAllMyBuckets",
          "s3:CreateBucket", "s3:DeleteBucket", "s3:PutBucket*", "s3:GetBucket*",
          "ecr:*"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role" "train" {
  name               = "${var.project}-gha-train"
  assume_role_policy = local.gha_oidc_trust
}

resource "aws_iam_role_policy" "train" {
  role = aws_iam_role.train.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["lambda:InvokeFunction"]
        Resource = [
          "arn:aws:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${var.project}-dispatcher",
          "arn:aws:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${var.project}-scheduler"
        ]
      },
      {
        # DescribeJobDefinitions: lo necesita el preflight assert_jobdef_image (#4.1.7).
        Effect   = "Allow"
        Action   = ["batch:DescribeJobs", "batch:ListJobs", "batch:DescribeJobDefinitions"]
        Resource = "*"
      },
      {
        # La otra mitad del preflight: la tag existe en ECR.
        Effect   = "Allow"
        Action   = ["ecr:DescribeImages"]
        Resource = "arn:aws:ecr:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:repository/${var.project}"
      },
      {
        Effect   = "Allow"
        Action   = ["rds:DescribeDBInstances"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["ecs:DescribeServices"]
        Resource = "*"
      },
      {
        # `aws logs tail` usa FilterLogEvents; sin ella el tail sale vacio en CI.
        Effect   = "Allow"
        Action   = ["logs:FilterLogEvents", "logs:GetLogEvents", "logs:DescribeLogStreams"]
        Resource = "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/batch/${var.project}*"
      }
    ]
  })
}
```

#### 3.11.3 `modules/cicd/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/cicd/outputs.tf`**. Copia el bloque completo.

```hcl
output "gha_deploy_role_arn" { value = aws_iam_role.deploy.arn }
output "gha_train_role_arn" { value = aws_iam_role.train.arn }
```

> **En consola AWS veras**:
> - IAM → Roles → `ml-training-gha-deploy` y `ml-training-gha-train`.
>   Ambas con trust policy que confia en el OIDC provider de #2.5 y
>   limita el `sub` a `repo:<github_org>/<github_repo>:*`.
> - IAM → Roles → `gha-deploy` → Permissions tab: inline policy con
>   ec2/iam/s3/ecr/ecs/batch/lambda/cloudwatch/logs/events/sns
>   (scope amplio para que `terraform apply` pueda crear/modificar
>   cualquier modulo). **Blast radius**: si alguien compromete el OIDC
>   trust (e.g., un fork con write a `main`), puede destruir toda la
>   infra — por eso branch protection (#6.6) es load-bearing.
> - IAM → Roles → `gha-train` → Permissions: solo `lambda:InvokeFunction`
>   sobre el dispatcher. Scope minimo intencional.
> - Estos roles son los `vars.AWS_GHA_DEPLOY_ROLE_ARN` /
>   `AWS_GHA_TRAIN_ROLE_ARN` que se setean con `gh variable set` en #6.1.

---

#### 3.11.4 Apendear `module "cicd"` en `infra/envs/prod/main.tf`

Ultimo bloque. Pegar AL FINAL de `infra/envs/prod/main.tf` (despues
de `module "scheduler"` de #3.10.5):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "cicd" {
  source = "../../modules/cicd"
  count  = var.enable_cicd ? 1 : 0

  project           = var.project
  github_org        = var.github_org
  github_repo       = var.github_repo
  oidc_provider_arn = data.aws_iam_openid_connect_provider.github[0].arn
}
```

> **Nota CI/CD opcional**: tanto el `data "aws_iam_openid_connect_provider"` (#3.2.5)
> como `module.cicd` van gateados por `var.enable_cicd` (default `false`). Con el
> default, el stand-up completo (storage→network→mlflow→batch→api/ui) corre **sin**
> `bash infra/bootstrap-oidc.sh` y **sin** `github_org`/`github_repo`. Los outputs
> `gha_*_role_arn` devuelven `null` con CI/CD apagado. Para activarlo: corré
> `bootstrap-oidc.sh` (#2.5), poné `enable_cicd=true` (+ `github_org`/`github_repo`)
> y re-aplicá.

> **Checkpoint final**: con este bloque pegado, el `main.tf` esta
> **completo** (los 9 modulos + el `data` source del OIDC provider). La validación
> sintáctica (`fmt -check` + `validate`) se ejecuta en #4.2, justo antes
> del primer apply — no acá, porque entre que terminás Parte 3 y arrancás
> Parte 4 pueden pasar días.

> **Gotcha #3.11**: el modulo `cicd` solo recibe `project`, `github_org`, `github_repo` y `oidc_provider_arn`. Las vars `*_arn` (buckets, ECR, queues, job-def) que en versiones previas se pasaban como pass-through fueron **eliminadas** del modulo y de su `variables.tf` por estar sin uso — el `main.tf` de cicd construye los ARNs que necesita con su propio `data "aws_caller_identity"` / `data "aws_region"`.

---


✅ **Checkpoint documental de #3.11: roles y permisos CI.**

```bash
terraform fmt -check -recursive infra/modules/cicd
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.11.5 `modules/consumer-iam/` — Rol OIDC para repo consumer EXTERNO (Patch 13.5, OPCIONAL)

> **OPCIONAL / LEGACY**: este modulo nacio cuando la API+UI vivian en un repo
> APARTE (`ml_serving`) que descargaba modelos read-only. **Ahora la API+UI son
> parte de ESTE monorepo** (Capa 4.5, #3.12) y obtienen los artifacts via el
> `task role` de su propio modulo (S3 GetObject), sin necesitar este rol
> cross-repo. Mantenelo SOLO si todavia tenes un repo serving externo que
> consume el Model Registry. Si no, podes **omitir** este modulo: borra el
> bloque `module "consumer_iam"` de `main.tf`, el output `consumer_role_arn`
> (#3.2.6) y las vars `consumer_org`/`consumer_repo` (#3.2.3/#3.2.4).

Rol IAM que un repo consumer EXTERNO (otro repo que sirve modelos) asume via
GitHub OIDC para descargar artifacts de S3 read-only. Separado de `cicd/`
porque vive con permisos distintos y trust hacia otro repo.

Las vars `consumer_org` y `consumer_repo` ya estan declaradas en
`envs/prod/variables.tf` (Patch 13.5), y el OIDC provider es el mismo
`data "aws_iam_openid_connect_provider" "github"` que usa `cicd/` (#3.11),
asi que no hay que crear nada nuevo a nivel envs.

#### 3.11.5.1 `modules/consumer-iam/variables.tf`

📝 **CREAR/COPIAR `infra/modules/consumer-iam/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "artifacts_bucket_arn" { type = string }
variable "consumer_oidc_arn" { type = string }
variable "consumer_org" { type = string }
variable "consumer_repo" { type = string }
```

#### 3.11.5.2 `modules/consumer-iam/main.tf`

📝 **CREAR/COPIAR `infra/modules/consumer-iam/main.tf`**. Copia el bloque completo.

```hcl
resource "aws_iam_role" "consumer" {
  name = "${var.project}-consumer"
  assume_role_policy = templatefile("${path.module}/../_shared/assume-github-oidc.json.tftpl", {
    provider_arn = var.consumer_oidc_arn
    org          = var.consumer_org
    repo         = var.consumer_repo
  })
}

resource "aws_iam_role_policy" "consumer" {
  role = aws_iam_role.consumer.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:ListBucket"]
        Resource = [var.artifacts_bucket_arn, "${var.artifacts_bucket_arn}/*"]
      }
    ]
  })
}
```

#### 3.11.5.3 `modules/consumer-iam/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/consumer-iam/outputs.tf`**. Copia el bloque completo.

```hcl
output "consumer_role_arn" { value = aws_iam_role.consumer.arn }
```

#### 3.11.5.4 Apendear `module "consumer_iam"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf` (despues del `module "cicd"`
de #3.11.4):

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "consumer_iam" {
  count  = var.enable_consumer_iam ? 1 : 0
  source = "../../modules/consumer-iam"

  project              = var.project
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  consumer_oidc_arn    = data.aws_iam_openid_connect_provider.github[0].arn
  consumer_org         = var.consumer_org
  consumer_repo        = var.consumer_repo
}
```

> **En consola AWS veras**:
> - IAM → Roles → `ml-training-consumer` con trust policy que confia en
>   el OIDC provider de #2.5 y limita el `sub` a
>   `repo:<consumer_org>/<consumer_repo>:*` (repo distinto al de training).
> - IAM → Roles → `ml-training-consumer` → Permissions: inline policy con
>   `s3:GetObject` + `s3:ListBucket` sobre el bucket de artifacts (scope
>   minimo: el repo consumer **solo lee** modelos, no entrena ni publica).
> - El ARN se exporta como output `consumer_role_arn` (#3.2.6) — ese
>   ARN va al repo consumer como `vars.AWS_CONSUMER_ROLE_ARN` para que
>   su workflow GHA pueda hacer `aws-actions/configure-aws-credentials`
>   contra este rol.

> **Gotcha #3.11.5**: requiere `consumer_oidc_arn` válido — si el repo consumer aún no tiene OIDC trust setup, el `plan` falla con `InvalidIdentifier`. Bootstrapear el OIDC del consumer antes de aplicar este módulo.

---


✅ **Checkpoint documental de #3.11.5: contrato opcional del consumidor.**

```bash
terraform fmt -check -recursive infra/modules/consumer-iam
```

Resultado: archivos guardados y HCL con formato válido; si falla, corrige el archivo indicado
antes de seguir. Aquí no se aplica infraestructura. La resolución conjunta de providers,
variables y módulos se comprueba en #4.2, cuando el grafo está completo.

### 3.12 App stack — `modules/api` (FastAPI) + `modules/ui` (React) — Capa 4.5

**Qué escribís acá**: los módulos Terraform de la **API** (FastAPI) y la **UI** (React + nginx), más
sus dos Dockerfiles. **El código de la app ya existe** (`api/app/`, `ui-react/src/`) desde el Tramo I:
no se re-pega nada de eso. Ambos servicios corren en el **mismo cluster ECS + ALB que MLflow** — no
creás red ni balanceador nuevos.

> **La regla que rompe la UI en prod si la ignorás**: el ruteo del ALB es **por prefijos
> específicos** — `/api/health*`, `/api/forecasts*`, … y `/docs` → API; `/app/*` → UI; el resto →
> MLflow. El navegador llama a la API contra el origen del ALB, así que cae en esa listener rule, no
> en el proxy del contenedor. **Router nuevo en la API = prefijo nuevo en la regla**
> ([ADR-006](adr/ADR-006-ruteo-alb-por-prefijos.md)).

<details>
<summary><strong>Por qué "Capa 4.5"</strong> y las otras decisiones de arquitectura (opcional)</summary>

- **Capa 4.5**: va antes de batch (Capa 5) porque reusa el cluster, el ALB, el RDS y el namespace de
  service discovery que crea MLflow (Capa 3). El orden en `main.tf` es por claridad; Terraform
  resuelve por grafo de dependencias, no por orden textual.
- **API y UI comparten ALB con MLflow**: un solo balanceador para todo el stack ahorra ~$16/mes vs
  uno por servicio.
- **La API reusa el RDS de MLflow** (base `forecasts`, auto-creada al boot) en vez de un RDS
  dedicado. A bajo tráfico una instancia hostea ambas bases; dimensionamiento en #9.1.
- **La UI no toca AWS** (sin task role): sirve estáticos y, si le llega un `/api/*` directo, lo
  proxea por service discovery interno (`api.<project>.local:8000`). La API sí tiene task role
  (lee artifacts de S3 al cargar modelos).

</details>

#### 3.12.1 `modules/api/variables.tf`

📝 **CREAR/COPIAR `infra/modules/api/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "vpc_id" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "sg_api_id" { type = string }

variable "ecs_cluster_id" { type = string }
variable "alb_listener_arn" { type = string }
variable "service_discovery_namespace_id" { type = string }

variable "api_image" {
  description = "URI completa de la imagen ECR de la API (repo:tag)."
  type        = string
}

variable "mlflow_tracking_uri" {
  description = "URI interna del MLflow (service discovery): http://mlflow.<project>.local:5000."
  type        = string
}
variable "model_registry_prefix" {
  description = "Prefijo del registered model. Debe coincidir con el trainer."
  type        = string
  default     = "rnd-forest-"
}
variable "mlflow_preload_models" {
  description = "Precargar modelos al boot (true) o lazy (false). Lazy acota RAM."
  type        = bool
  default     = false
}

variable "rds_address" { type = string }
variable "rds_password_secret_arn" { type = string }

variable "artifacts_bucket" { type = string }
variable "artifacts_bucket_arn" { type = string }

variable "cors_origins" {
  description = "Origenes CORS permitidos (coma-separados)."
  type        = string
  # La UI React nunca cruza de origen (pide /api/* a su propio host: el ALB en
  # prod, nginx en local), asi que esto solo cubre clientes directos: el
  # contenedor local :3000 y el dev server de Vite :5173.
  default = "http://localhost:3000,http://localhost:5173"
}

variable "cpu" {
  type    = number
  default = 1024
}
variable "memory" {
  type    = number
  default = 2048
}
variable "desired_count" {
  description = "Replicas. El scheduler lo maneja (0 fuera de horario)."
  type        = number
  default     = 1
}

variable "log_retention_days" { type = number }
variable "certificate_arn" {
  type    = string
  default = ""
}

variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}

variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
variable "mlflow_reader_secret_arn" { type = string }
variable "enable_https" {
  type        = bool
  default     = false
  description = "Decisión de configuración conocida al planificar, independiente del ARN ACM calculado."
}
```

#### 3.12.2 `modules/api/main.tf`

La API es el patron espejo del service Fargate de MLflow (#3.5) + dos extras: **service discovery**
(para que la UI la resuelva por DNS interno) y **secret del RDS** (inyecta el
password al componer `DATABASE_URL` en runtime, sin persistirlo en la imagen).

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_cloudwatch_log_group.api` | **CloudWatch** | `Log groups > Create`. **Name**: `/ecs/ml-training/api`. Retention = 14 dias. |
| `aws_iam_role.api_exec` + `api_task` | **IAM** | Dos roles con trust `ecs-tasks.amazonaws.com`. **exec**: adjuntar `AmazonECSTaskExecutionRolePolicy` + inline `secretsmanager:GetSecretValue` sobre el secret del RDS. **task**: inline `s3:GetObject`+`s3:ListBucket` sobre el bucket de artifacts. |
| `aws_service_discovery_service.api` | **Cloud Map** | Dentro del namespace `ml-training.local`, `Create service` → **Name**: `api`. DNS A-record, TTL 10, routing MULTIVALUE. Resuelve `api.ml-training.local`. |
| `aws_lb_target_group.api` | **EC2 → Target Groups** | `Create` → target type **IP**, protocol HTTP :8000, VPC la tuya. Health check path `/api/health`, matcher 200. |
| `aws_lb_listener_rule.api_functional` + `api_docs` | **EC2 → Load Balancers → Listener :80 → Rules** | Dos reglas forward al TG api: prioridad 88 con paths `/api/health* /api/forecasts* /api/varieties* /api/history*`; prioridad 89 con `/docs /openapi.json /redoc`. |
| `aws_ecs_task_definition.api` | **ECS → Task definitions** | Fargate, `awsvpc`, cpu 1024 / mem 2048. Container `api` (imagen ECR), port 8000, secret `RDS_PASSWORD`, env MLFLOW_TRACKING_URI/EXPERIMENT_PREFIX/CORS_ORIGINS, logs a CloudWatch. |
| `aws_ecs_service.api` | **ECS → Services** | En el cluster `ml-training-cluster`: `Create` → launch type FARGATE, task def `ml-training-api`, desired 1, subnets privadas, SG `sg-api`, sin IP publica. Asociar al TG api + al service registry de Cloud Map. |

</details>

> **Por que ruteo por prefijos especificos (no `/api/*` a secas)**: MLflow es el
> default del ALB y con `--serve-artifacts` expone `/api/2.0/mlflow-artifacts/*`.
> Un `/api/*` generico le robaria esa ruta y rompe el preview de artifacts del
> MLflow UI. Por eso listamos solo los prefijos reales del FastAPI.
>
> **Por que `$RDS_PASSWORD` con UN solo `$`**: el `command` compone `DATABASE_URL`
> en runtime. Terraform solo escapa `$${`; `$RDS_PASSWORD` queda literal y lo
> expande el shell con la env var que ECS inyecta desde Secrets Manager. Usar
> `$$` rompe la auth (mismo gotcha que MLflow).

📝 **CREAR/COPIAR `infra/modules/api/main.tf`**. Copia el bloque completo.

```hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "api" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/api"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "api_exec" {
  name               = "${var.project}-api-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "api_exec" {
  role       = aws_iam_role.api_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "api_exec_secret" {
  role = aws_iam_role.api_exec.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [var.rds_password_secret_arn, var.mlflow_reader_secret_arn]
    }]
  })
}

resource "aws_iam_role" "api_task" {
  name               = "${var.project}-api-task"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_service_discovery_service" "api" {
  name = "api"
  dns_config {
    namespace_id = var.service_discovery_namespace_id
    dns_records {
      ttl  = 10
      type = "A"
    }
    routing_policy = "MULTIVALUE"
  }
}

resource "aws_lb_target_group" "api" {
  name        = "${var.project}-tg-api"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path                = "/api/health"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 5
    matcher             = "200"
  }
  deregistration_delay = 30
}

resource "aws_lb_listener_rule" "api_functional" {
  listener_arn = var.alb_listener_arn
  priority     = 88

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.enable_https ? "forward" : "fixed-response"
    target_group_arn = var.enable_https ? aws_lb_target_group.api.arn : null
    dynamic "fixed_response" {
      for_each = !var.enable_https ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/api/health*", "/api/forecasts*", "/api/varieties*", "/api/history*"]
    }
  }
}

resource "aws_lb_listener_rule" "api_docs" {
  listener_arn = var.alb_listener_arn
  priority     = 89

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.enable_https ? "forward" : "fixed-response"
    target_group_arn = var.enable_https ? aws_lb_target_group.api.arn : null
    dynamic "fixed_response" {
      for_each = !var.enable_https ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/docs", "/openapi.json", "/redoc"]
    }
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.project}-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = aws_iam_role.api_exec.arn
  task_role_arn            = aws_iam_role.api_task.arn

  container_definitions = jsonencode([
    {
      name         = "api"
      image        = var.api_image
      essential    = true
      portMappings = [{ containerPort = 8000, protocol = "tcp" }]
      command = [
        "sh", "-c",
        "export DATABASE_URL=postgresql://forecast_app:$RDS_PASSWORD@${var.rds_address}:5432/forecasts; exec uvicorn app.main:app --host 0.0.0.0 --port 8000"
      ]
      secrets = [{ name = "MLFLOW_TRACKING_PASSWORD", valueFrom = var.mlflow_reader_secret_arn }, {
        name      = "RDS_PASSWORD"
        valueFrom = var.rds_password_secret_arn
      }]
      environment = [
        { name = "PGSSLMODE", value = "verify-full" },
        { name = "PGSSLROOTCERT", value = "/etc/ssl/certs/rds-global-bundle.pem" },
        { name = "MLFLOW_TRACKING_USERNAME", value = "reader" },
        { name = "MLFLOW_TRACKING_URI", value = var.mlflow_tracking_uri },
        { name = "EXPERIMENT_PREFIX", value = var.model_registry_prefix },
        { name = "MLFLOW_PRELOAD_MODELS", value = tostring(var.mlflow_preload_models) },
        { name = "CORS_ORIGINS", value = var.cors_origins },
        { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.api.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "api"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS http://localhost:8000/api/health || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 40
      }
    }
  ])
}

resource "aws_ecs_service" "api" {
  depends_on      = [aws_lb_listener_rule.api_functional, aws_lb_listener_rule.api_docs]
  name            = "api"
  cluster         = var.ecs_cluster_id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.database_bootstrap_complete ? var.desired_count : 0
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  # Primer boot: crea la DB `forecasts` y puede cargar modelos.
  health_check_grace_period_seconds = 120

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_api_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.enable_https ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "api"
      container_port   = 8000
    }
  }
  service_registries {
    registry_arn = aws_service_discovery_service.api.arn
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
}
```

#### 3.12.3 `modules/api/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/api/outputs.tf`**. Copia el bloque completo.

```hcl
output "service_name" {
  description = "Nombre del servicio ECS (para el scheduler on/off)."
  value       = aws_ecs_service.api.name
}
output "target_group_arn" { value = aws_lb_target_group.api.arn }
output "internal_url" {
  description = "URL interna (service discovery) que usa la UI."
  value       = "http://api.${var.project}.local:8000"
}
```

#### 3.12.4 `api/Dockerfile` (contexto de build = RAÍZ del repo)

La imagen de la API necesita el paquete `src/` raiz para des-picklear los
modelos de MLflow (los transformers `LagFeatureTransformer`, `FeatureGenerator`,
etc. se serializan con rutas `src.step_03_features.*`). Por eso el **contexto de
build es la raiz** (`-f api/Dockerfile .`), no `api/`. Si ya hiciste el Tramo I
local, este archivo ya existe; se incluye aca para que la guia AWS sea standalone.

```dockerfile
FROM python:3.13-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY api/requirements.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements.txt

FROM python:3.13-slim AS runtime

ARG GIT_SHA=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="ml-training-api" \
      org.opencontainers.image.description="FastAPI de pronosticos (sirve modelos rnd-forest-* de MLflow)" \
      org.opencontainers.image.source="https://github.com/abantodca/ml_training" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.version="${VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 1001 appuser \
    && useradd  --system --uid 1001 --gid appuser --create-home appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv

COPY --chown=appuser:appuser src ./src
COPY --chown=appuser:appuser api/app ./app

USER appuser
STOPSIGNAL SIGTERM

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

#### 3.12.5 `modules/ui/variables.tf`

📝 **CREAR/COPIAR `infra/modules/ui/variables.tf`**. Copia el bloque completo.

```hcl
variable "project" { type = string }
variable "vpc_id" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "sg_ui_id" { type = string }

variable "ecs_cluster_id" { type = string }
variable "alb_listener_arn" { type = string }

variable "ui_image" {
  description = "URI completa de la imagen ECR de la UI (repo:tag)."
  type        = string
}

variable "api_internal_url" {
  description = "URL interna de la API (service discovery) que consume la UI."
  type        = string
}

variable "base_url_path" {
  description = <<-EOT
    Sub-path del ALB donde vive la UI (sin barras). Tiene que coincidir con el
    build-arg UI_BASE_PATH con el que se construyo la imagen (#4.4): el prefijo
    va horneado en el bundle de Vite, no se puede cambiar solo por env.
  EOT
  type        = string
  default     = "app"
}

variable "cpu" {
  type    = number
  default = 512
}
variable "memory" {
  type    = number
  default = 1024
}
variable "desired_count" {
  type    = number
  default = 1
}

variable "log_retention_days" { type = number }
variable "certificate_arn" {
  type    = string
  default = ""
}

variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}

variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
variable "enable_https" {
  type        = bool
  default     = false
  description = "Decisión de configuración conocida al planificar, independiente del ARN ACM calculado."
}
```

#### 3.12.6 `modules/ui/main.tf`

La UI es el patron mas simple del stack: Fargate + target group + una listener
rule en `/app/*`. **No tiene task role** (no toca AWS; a lo sumo proxea HTTP a
la API por service discovery).

> **El sub-path `/app` NO es solo runtime.** Vite hornea la `base` en el bundle
> (los `<script src>` y el `basename` del router salen del build), asi que la
> imagen se construye con `--build-arg UI_BASE_PATH=/app/` y el entrypoint del
> contenedor usa el `UI_BASE_PATH` homonimo solo para que nginx sirva bajo el
> mismo prefijo. Cambiar de prefijo = **rebuild**, no un `terraform apply`.
> Es la diferencia con Streamlit, que lo resolvia con
> `STREAMLIT_SERVER_BASE_URL_PATH` en caliente.

<details>
<summary><strong>Equivalente en AWS Console</strong> y concepto (opcional)</summary>

| Recurso Terraform | Servicio | Que harias click-a-click |
|---|---|---|
| `aws_cloudwatch_log_group.ui` | **CloudWatch** | `Log groups > Create`. **Name**: `/ecs/ml-training/ui`. Retention 14 dias. |
| `aws_iam_role.ui_exec` | **IAM** | Un solo rol (exec) con trust `ecs-tasks` + `AmazonECSTaskExecutionRolePolicy`. **Sin task role** (la UI no accede a AWS). |
| `aws_lb_target_group.ui` | **EC2 → Target Groups** | target type IP, HTTP :80. Health check path `/healthz`, matcher 200. |
| `aws_lb_listener_rule.ui` | **EC2 → Listener :80 → Rules** | prioridad 70, forward al TG ui, paths `/app` y `/app/*`. |
| `aws_ecs_task_definition.ui` | **ECS → Task definitions** | Fargate, cpu 512 / mem 1024. Container `ui` (imagen ECR), port 80, env `API_URL` (= service discovery de la API) + `UI_BASE_PATH=/app/`. |
| `aws_ecs_service.ui` | **ECS → Services** | cluster `ml-training-cluster`, FARGATE, desired 1, subnets privadas, SG `sg-ui`, sin IP publica, asociado al TG ui. |

</details>

> **Por que health check en `/healthz` y no bajo `/app/`**: el
> `location = /healthz` del nginx (`ui-react/nginx/default.conf.template`) vive
> **fuera** del base-path a proposito, para que el target group no dependa del
> prefijo con el que se compilo el bundle. Streamlit obligaba a lo contrario
> (`/app/_stcore/health`) porque exponia todo bajo el prefijo.

📝 **CREAR/COPIAR `infra/modules/ui/main.tf`**. Copia el bloque completo.

```hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "ui" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/ui"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "ui_exec" {
  name               = "${var.project}-ui-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "ui_exec" {
  role       = aws_iam_role.ui_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_lb_target_group" "ui" {
  name        = "${var.project}-tg-ui"
  port        = 80
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    # Fuera del base-path: no depende del prefijo horneado en el bundle.
    path                = "/healthz"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 5
    matcher             = "200"
  }
  deregistration_delay = 30
}

resource "aws_lb_listener_rule" "ui" {
  listener_arn = var.alb_listener_arn
  priority     = 70

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.enable_https ? "forward" : "fixed-response"
    target_group_arn = var.enable_https ? aws_lb_target_group.ui.arn : null
    dynamic "fixed_response" {
      for_each = !var.enable_https ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/${var.base_url_path}", "/${var.base_url_path}/*"]
    }
  }
}

resource "aws_ecs_task_definition" "ui" {
  family                   = "${var.project}-ui"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = aws_iam_role.ui_exec.arn

  container_definitions = jsonencode([
    {
      name         = "ui"
      image        = var.ui_image
      essential    = true
      portMappings = [{ containerPort = 80, protocol = "tcp" }]
      environment = [
        { name = "API_URL", value = var.api_internal_url },
        # Prefijo que sirve nginx. Debe coincidir con el UI_BASE_PATH del build.
        { name = "UI_BASE_PATH", value = "/${var.base_url_path}/" },
        { name = "LOG_LEVEL", value = "info"
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.ui.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "ui"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS http://localhost/healthz || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 30
      }
    }
  ])
}

resource "aws_ecs_service" "ui" {
  depends_on      = [aws_lb_listener_rule.ui]
  name            = "ui"
  cluster         = var.ecs_cluster_id
  task_definition = aws_ecs_task_definition.ui.arn
  desired_count   = var.database_bootstrap_complete ? var.desired_count : 0
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_ui_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.enable_https ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.ui.arn
      container_name   = "ui"
      container_port   = 80
    }
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
}
```

#### 3.12.7 `modules/ui/outputs.tf`

📝 **CREAR/COPIAR `infra/modules/ui/outputs.tf`**. Copia el bloque completo.

```hcl
output "service_name" {
  description = "Nombre del servicio ECS (para el scheduler on/off)."
  value       = aws_ecs_service.ui.name
}
output "target_group_arn" { value = aws_lb_target_group.ui.arn }
output "app_path" {
  description = "Sub-path publico del ALB donde vive la UI."
  value       = "/${var.base_url_path}/"
}
```

#### 3.12.8 `ui-react/Dockerfile` (contexto de build = `ui-react/`)

Igual que la API, este Dockerfile **ya existe en el repo** (Tramo I local); se
transcribe para que la guia sea auto-contenida. A diferencia de la API, la UI
**no** necesita `src/` ni nada de la raiz: su contexto es la carpeta `ui-react/`
(`-f ui-react/Dockerfile ui-react`).

Dos etapas: `node:22-alpine` compila el bundle (`tsc -b && vite build`) y
`nginx:1.27-alpine` lo sirve. El build-arg **`UI_BASE_PATH`** entra dos veces —
en el builder (es la `base` de Vite, se hornea en el HTML y en el `basename` del
router) y en el runtime (decide en que subcarpeta de `html/` se copia el bundle
y bajo que prefijo sirve nginx). Para el ALB de prod: `UI_BASE_PATH=/app/`.

```dockerfile
# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS builder

ENV npm_config_audit=false \
    npm_config_fund=false

WORKDIR /build

COPY package.json package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# Prefijo publico donde se sirve la UI. '/' en local; '/app/' detras del ALB.
ARG UI_BASE_PATH=/
ENV BASE_PATH=$UI_BASE_PATH

COPY . .
RUN npm run build

FROM nginx:1.27-alpine AS runtime

ARG GIT_SHA=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="ml-training-ui-react" \
      org.opencontainers.image.description="Dashboard React de pronosticos (consume la API)" \
      org.opencontainers.image.source="https://github.com/abantodca/ml_training" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.version="${VERSION}"

RUN apk add --no-cache curl gettext tini

# Con UI_BASE_PATH=/app/ los assets se generaron como /app/assets/..., asi que
# en disco tienen que vivir en html/app/.
ARG UI_BASE_PATH=/
ENV UI_BASE_PATH=$UI_BASE_PATH

COPY --from=builder /build/dist /tmp/dist
RUN target="/usr/share/nginx/html/${UI_BASE_PATH#/}" \
    && mkdir -p "$target" \
    && cp -a /tmp/dist/. "$target/" \
    && rm -rf /tmp/dist

COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.sh /docker-entrypoint-rnd.sh
RUN chmod +x /docker-entrypoint-rnd.sh

EXPOSE 80
STOPSIGNAL SIGQUIT

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost/healthz || exit 1

ENTRYPOINT ["/sbin/tini", "--", "/docker-entrypoint-rnd.sh"]
CMD ["nginx", "-g", "daemon off;"]
```

> **Que hace el entrypoint** (`ui-react/docker-entrypoint.sh`): corre `envsubst`
> sobre el template de nginx (inyecta `API_URL`, timeouts, `UI_BASE_PATH`) y
> escribe `config.js` junto al `index.html`. Por eso cambiar `API_URL` o los
> timeouts **no** requiere rebuild — solo cambiar el prefijo lo requiere.


#### 3.12.9 Apendear `module "api"` + `module "ui"` en `infra/envs/prod/main.tf`

Pegar AL FINAL de `infra/envs/prod/main.tf`. Logicamente es **Capa 4.5** (va
antes de batch); como el orden textual no afecta a Terraform, podes
pegarlo al final y queda igual de valido.

📝 **AGREGAR al final de `infra/envs/prod/main.tf`**. Conserva los bloques previos de este archivo.

```hcl
module "api" {
  enable_https                = var.public_hostname != ""
  mlflow_reader_secret_arn    = aws_secretsmanager_secret.mlflow_auth["reader"].arn
  certificate_arn             = local.tracking_certificate
  cognito                     = local.tracking_cognito
  database_bootstrap_complete = var.database_bootstrap_complete
  source                      = "../../modules/api"

  project                        = var.project
  vpc_id                         = module.network.vpc_id
  private_subnet_ids             = module.network.private_subnet_ids
  sg_api_id                      = module.network.sg_api_id
  ecs_cluster_id                 = module.mlflow.cluster_id
  alb_listener_arn               = module.mlflow.alb_listener_arn
  service_discovery_namespace_id = module.mlflow.service_discovery_namespace_id
  api_image                      = lookup(var.release_images, "api", "${module.storage.ecr_api_url}:${var.api_image_tag}")
  mlflow_tracking_uri            = module.mlflow.tracking_uri
  model_registry_prefix          = var.model_registry_prefix
  mlflow_preload_models          = var.api_preload_models
  rds_address                    = module.mlflow.rds_address
  # Del recurso de la RAIZ, no de un output de module.mlflow: ese output se
  # removio cuando el secret se movio a rds_secret.tf (#3.5.2.a, ADR-009).
  rds_password_secret_arn = aws_secretsmanager_secret.app["forecast"].arn
  artifacts_bucket        = module.storage.artifacts_bucket
  artifacts_bucket_arn    = module.storage.artifacts_bucket_arn
  cors_origins            = module.mlflow.tracking_uri
  cpu                     = var.api_cpu
  memory                  = var.api_memory
  log_retention_days      = var.log_retention_days
}

module "ui" {
  enable_https                = var.public_hostname != ""
  certificate_arn             = local.tracking_certificate
  cognito                     = local.tracking_cognito
  database_bootstrap_complete = var.database_bootstrap_complete
  source                      = "../../modules/ui"

  project            = var.project
  vpc_id             = module.network.vpc_id
  private_subnet_ids = module.network.private_subnet_ids
  sg_ui_id           = module.network.sg_ui_id
  ecs_cluster_id     = module.mlflow.cluster_id
  alb_listener_arn   = module.mlflow.alb_listener_arn
  ui_image           = lookup(var.release_images, "ui", "${module.storage.ecr_ui_url}:${var.ui_image_tag}")
  api_internal_url   = module.api.internal_url
  cpu                = var.ui_cpu
  memory             = var.ui_memory
  log_retention_days = var.log_retention_days
}
resource "terraform_data" "release_contract" {
  lifecycle {
    precondition {
      condition     = !var.database_bootstrap_complete || (local.tracking_certificate != "" && local.tracking_cognito != null && var.public_hostname != "")
      error_message = "Activar servicios exige hostname, HTTPS y autenticación configurados."
    }
    precondition {
      condition = !var.database_bootstrap_complete || alltrue([
        for name in ["trainer", "mlflow", "api", "ui"] : can(regex("@sha256:[0-9a-f]{64}$", lookup(var.release_images, name, "")))
      ])
      error_message = "Activar servicios requiere cuatro imágenes por digest, también en perfil privado."
    }
  }
}
```

> **Checkpoint**: consume outputs de `module.network` (sg_api/sg_ui),
> `module.mlflow` (cluster, listener, service discovery, `rds_address`) y
> `module.storage` (ecr_api/ui_url, artifacts). El `rds_password_secret_arn` **no**
> sale de `module.mlflow` — sale del recurso de la raíz (`rds_secret.tf`, #3.5.2.a).
> Si `validate` falla con "Unsupported attribute", revisa que ya pegaste los
> outputs nuevos de mlflow (#3.5.3) y los SGs api/ui (#3.3.2.e / #3.3.3).

> **Gotcha #3.12**: la API necesita que MLflow este **encendido** (RDS available
> + service discovery resolviendo `mlflow.<project>.local`) y que existan modelos
> `rnd-forest-*` registrados, o el `/api/health` devolvera degraded. En un
> stand-up de cero, primero entrena al menos 1 variedad (#4.6) — la API la
> servira en cuanto el run quede registrado.

---

> **Cierre Parte 3.**
>
> Estado actual: el repo tiene escritos `infra/envs/prod/` (6 archivos),
> 11 módulos en `infra/modules/` (incluye `api` + `ui` de la Capa 4.5),
> 3 archivos Python en `infra/lambdas/`
> y los 2 Dockerfiles de app (`api/Dockerfile`, `ui-react/Dockerfile`). Todo
> lockeado al contrato real del trainer (env vars S3, command `--varieties X --tuning Y`, variedades
> válidas, custom metric MAPE con dimension `variety`). La verificación
> sintáctica (`fmt -check` + `validate`) se ejecuta en #4.2, justo antes
> del primer apply — donde de verdad cobra sentido.

---

✅ **Checkpoint de salida de la Parte 3 — grafo documental completo:**

```bash
terraform fmt -check -recursive infra
```

Resultado: composición, módulos y archivos de aplicación de esta Parte están guardados y
el formato HCL pasa. Todavía no se han aplicado los recursos. Si falta un archivo, vuelve
al bloque CREAR/COPIAR con esa ruta; no lo sustituyas por un archivo del anexo histórico.
En #4.2 se inicializan los proveedores y se valida el contrato completo antes del plan.

## Parte 4 — Apply incremental + smoke test

> **En esta Parte: EJECUTAR, 40-60 min. Acá se crea la infra y empezás a pagar.**
> **Orden fijo, sin saltos**: pegar `tasks/` (#4.1) → validar (#4.2) → Ola A (#4.3) → Ola B (#4.4) →
> Ola C (#4.5) → smoke (#4.6) → confirmar SNS (#4.7).
> **Antes de empezar**: `source scripts/prod.env` y tener la Parte 3 completa.
> **No hagas** un `terraform apply` monolítico en el stand-up: Fargate arrancaría MLflow con una
> imagen que todavía no está en ECR y se muere en el timeout del deployment.

| Ola | Qué aplica | Tiempo |
|---|---|---|
| **A** (#4.3) | `storage` (S3 + ECR) — para tener dónde pushear | ~1 min |
| **B** (#4.4) | build + push de las 4 imágenes | 5-15 min (hasta 30 en frío) |
| **C** (#4.5) | el resto, en 4 sub-olas con checkpoint | ~15-20 min |

### 4.1 Setup Task (orquestador local)

**Qué haces aquí**: incorporar infraestructura, lifecycle y sus helpers. ECR se agrega al publicar imágenes (#4.4) y Batch al preparar el smoke (#4.6). Cada paso indica qué crear y qué agregar; copiar estos bloques no ejecuta AWS.

[Task](https://taskfile.dev) es un task runner single-binary (Go, ~10 MB) que orquesta Terraform +
Docker + Lambda + Batch desde una lista descubrible (`task --list`). Las tasks son **idempotentes**:
si algo falla a mitad, lo volvés a correr y sigue donde quedó.

#### 4.1.1 Verificar / instalar Task

```bash
task --version
```

Si falta (ya cubierto en Capítulo 3.1; recordatorio aqui):

```bash
sh -c "$(curl --location https://taskfile.dev/install.sh)" -- -d -b ~/bin
export PATH="$HOME/bin:$PATH"   # agregar a ~/.bashrc para persistir

brew install go-task
```

#### 4.1.2 Estructura final

Despues de seguir sección 4.1.3 a sección 4.1.8, tu proyecto va a tener:

```
Taskfile.yml                    # raiz: tasks LOCALES (Docker) + atajos AWS high-level
tasks/
├── infra.yml                   # infra:*    terraform wrapper + bootstrap
├── ecr.yml                     # ecr:*      build + push 4 imagenes
├── batch.yml                   # batch:*    submit (via Lambda dispatcher) + smoke + status + cancel
├── ops.yml                     # ops:*      lifecycle cluster + MLflow registry (Dia 2)
├── local.yml                   # local:*    sandbox dev (ensure-buckets, bucket-name)
└── lib/
    ├── batch_wait.sh           # polling Batch jobs
    ├── wake.sh                 # wake idempotente del cluster
    ├── mlflow_uri.sh           # resolver ALB DNS
    ├── nuke.sh                 # helpers para destroy/nuke
    └── snapshot.sh             # backup/restore del RDS (código en #4.1.7)
```

**Por que 5 archivos `tasks/*.yml` (4 AWS + `local`) + helpers en `lib/`**:

- **Namespacing**: cada `includes:` prefija con `<nombre>:`. `task build`
  (Docker local) no choca con `task ecr:build` (AWS).
- **Atajos high-level en root** (`deploy`, `smoke`, `wake`, `sleep`,
  `status`, `teardown`, `rebuild`, `destroy`, `nuke`): el flujo de runbook
  tipico esta a un comando. Detras llaman al namespace que corresponda.
  Orden = ciclo de vida: stand-up → day-2 ops → cleanup/recovery.
- **Bash largo extraido a `tasks/lib/*.sh`**: polling, wake, mlflow URI
  resolution y nuke viven como funciones sourceables. El YAML queda
  declarativo; la logica imperativa, testeable con `bash -n`.

#### 4.1.3 `tasks/infra.yml` — Terraform wrapper + bootstrap

📝 **CREAR/COPIAR `tasks/infra.yml`**. Primero guarda el módulo; después agrega las entradas raíz indicadas al final de esta sección.

```yaml
version: "3"

vars:
  TF_DIR: '{{.TF_DIR | default "infra/envs/prod"}}'
  RDS_ID: '{{.RDS_ID | default (printf "%s-mlflow" .PROJECT)}}'

tasks:

  bootstrap:
    desc: "Backend Terraform (S3 tfstate + SLRs; lock nativo S3). UNA VEZ por cuenta+region"
    cmds:
      - bash infra/bootstrap.sh

  bootstrap-oidc:
    desc: "Rol IAM para GitHub Actions via OIDC. UNA VEZ"
    cmds:
      - bash infra/bootstrap-oidc.sh

  _init:
    internal: true
    cmds:
      - |
        SUFFIX="$(bash scripts/aws-suffix.sh)"
        terraform -chdir={{.TF_DIR}} init \
          -backend-config=bucket={{.PROJECT}}-tfstate-${SUFFIX} \
          -backend-config=key=envs/prod/terraform.tfstate \
          -backend-config=region={{.REGION}} \
          -backend-config=use_lockfile=true \
          -reconfigure >&2

  plan:
    desc: "Guardar plan revisable; TARGET opcional para bootstrap"
    deps: [_init]
    cmds:
      - |
        set -euo pipefail
        umask 077
        terraform -chdir={{.TF_DIR}} plan {{if .TARGET}}-target={{.TARGET}}{{end}} -out=reviewed.tfplan
        printf '%s' '{{.TARGET}}' > {{.TF_DIR}}/reviewed.target
        terraform -chdir={{.TF_DIR}} show -no-color reviewed.tfplan

  apply:
    desc: "Aplicar exclusivamente el plan guardado por infra:plan"
    preconditions:
      - sh: test -f {{.TF_DIR}}/reviewed.tfplan
        msg: "Primero ejecuta infra:plan y revisa su resultado"
      - sh: test "$(cat {{.TF_DIR}}/reviewed.target)" = '{{.TARGET}}'
        msg: "TARGET no coincide con el plan revisado"
    cmds:
      - terraform -chdir={{.TF_DIR}} apply reviewed.tfplan
      - rm -f {{.TF_DIR}}/reviewed.tfplan {{.TF_DIR}}/reviewed.target

  verify-clean:
    desc: "Auditar que NO quede nada del proyecto en AWS tras un destroy/nuke. Var: PURGE=true borra los residuos borrables"
    silent: true
    vars:
      PURGE: '{{.PURGE | default "false"}}'
    cmds:
      - |
        set -uo pipefail
        P='{{.PROJECT}}'
        fail=0
        chk() {
          if [ "$2" = "0" ] || [ -z "$2" ] || [ "$2" = "None" ]; then
            printf "  OK    %-32s 0\n" "$1"
          else
            printf "  QUEDA %-32s %s\n" "$1" "$2"; fail=$((fail+1))
          fi
        }
        echo ">>> Auditoria post-destroy de '$P':"
        chk "buckets S3"        "$(aws s3 ls 2>/dev/null | grep -c "$P"; true)"
        chk "repos ECR"         "$(aws ecr describe-repositories --query "length(repositories[?starts_with(repositoryName,'$P')])" --output text 2>/dev/null)"
        chk "RDS instances"     "$(aws rds describe-db-instances --query "length(DBInstances[?starts_with(DBInstanceIdentifier,'$P')])" --output text 2>/dev/null)"
        chk "RDS subnet groups" "$(aws rds describe-db-subnet-groups --query "length(DBSubnetGroups[?starts_with(DBSubnetGroupName,'$P')])" --output text 2>/dev/null)"
        chk "ECS clusters"      "$(aws ecs list-clusters --query "length(clusterArns[?contains(@,'$P')])" --output text 2>/dev/null)"
        chk "ECS taskdefs INACTIVE" "$(aws ecs list-task-definitions --status INACTIVE --query "length(taskDefinitionArns[?contains(@,'$P')])" --output text 2>/dev/null)"
        chk "ALBs"              "$(aws elbv2 describe-load-balancers --query "length(LoadBalancers[?starts_with(LoadBalancerName,'$P')])" --output text 2>/dev/null)"
        chk "target groups"     "$(aws elbv2 describe-target-groups --query "length(TargetGroups[?starts_with(TargetGroupName,'$P')])" --output text 2>/dev/null)"
        chk "VPCs"              "$(aws ec2 describe-vpcs --query "length(Vpcs[?Tags[?Value=='$P-vpc']])" --output text 2>/dev/null)"
        chk "NAT gateways"      "$(aws ec2 describe-nat-gateways --filter Name=state,Values=available,pending --query 'length(NatGateways)' --output text 2>/dev/null)"
        chk "security groups"   "$(aws ec2 describe-security-groups --query "length(SecurityGroups[?starts_with(GroupName,'$P')])" --output text 2>/dev/null)"
        chk "lambdas"           "$(aws lambda list-functions --query "length(Functions[?starts_with(FunctionName,'$P')])" --output text 2>/dev/null)"
        chk "batch job queues"  "$(aws batch describe-job-queues --query "length(jobQueues[?starts_with(jobQueueName,'$P')])" --output text 2>/dev/null)"
        chk "IAM roles"         "$(aws iam list-roles --query "length(Roles[?starts_with(RoleName,'$P')])" --output text 2>/dev/null)"
        chk "log groups"        "$(aws logs describe-log-groups --query "length(logGroups[?contains(logGroupName,'$P')])" --output text 2>/dev/null)"
        chk "EventBridge rules" "$(aws events list-rules --query "length(Rules[?starts_with(Name,'$P')])" --output text 2>/dev/null)"
        chk "SNS topics"        "$(aws sns list-topics --query "length(Topics[?contains(TopicArn,'$P')])" --output text 2>/dev/null)"
        chk "CW alarms"         "$(aws cloudwatch describe-alarms --alarm-name-prefix "$P" --query 'length(MetricAlarms)' --output text 2>/dev/null)"
        chk "secrets"           "$(aws secretsmanager list-secrets --include-planned-deletion --filter Key=name,Values="$P" --query 'length(SecretList)' --output text 2>/dev/null)"
        chk "snapshots RDS"     "$(aws rds describe-db-snapshots --snapshot-type manual --query "length(DBSnapshots[?starts_with(DBSnapshotIdentifier,'$P')])" --output text 2>/dev/null)"
        echo ""
        if [ "$fail" -eq 0 ]; then
          echo "OK cuenta limpia: no queda nada de '$P'."
          exit 0
        fi
        echo "AVISO $fail categoria(s) con residuos."
        if [ '{{.PURGE}}' != "true" ]; then
          echo "      Reintentar con PURGE=true para borrar los residuos borrables"
          echo "      (task definitions INACTIVE, snapshots, target groups y subnet groups sueltos)."
          exit 1
        fi
        echo ">>> PURGE=true -> borrando residuos..."
        while :; do
          arns=$(aws ecs list-task-definitions --status INACTIVE --query "taskDefinitionArns[?contains(@,'$P')]" --output text 2>/dev/null | tr '\t' '\n' | grep . | head -10)
          [ -z "$arns" ] && break
          aws ecs delete-task-definitions --task-definitions $arns >/dev/null 2>&1 || break
          echo "  purgadas 10 task definitions INACTIVE"
        done
        for tg in $(aws elbv2 describe-target-groups --query "TargetGroups[?starts_with(TargetGroupName,'$P') && length(LoadBalancerArns)==\`0\`].TargetGroupArn" --output text 2>/dev/null); do
          aws elbv2 delete-target-group --target-group-arn "$tg" && echo "  borrado target group ${tg##*/}"
        done
        for sg in $(aws rds describe-db-subnet-groups --query "DBSubnetGroups[?starts_with(DBSubnetGroupName,'$P')].DBSubnetGroupName" --output text 2>/dev/null); do
          aws rds delete-db-subnet-group --db-subnet-group-name "$sg" && echo "  borrado db subnet group $sg"
        done
        for sn in $(aws rds describe-db-snapshots --snapshot-type manual --query "DBSnapshots[?starts_with(DBSnapshotIdentifier,'$P')].DBSnapshotIdentifier" --output text 2>/dev/null); do
          aws rds delete-db-snapshot --db-snapshot-identifier "$sn" >/dev/null && echo "  borrado snapshot $sn"
        done
        echo "OK purga completa. Re-auditar: task infra:verify-clean"

  migrate-rds-secret:
    desc: "MIGRACION (una sola vez): mueve random_password + secret del RDS de module.mlflow a la raiz, sin recrearlos"
    deps: [_init]
    cmds:
      - |
        set -euo pipefail
        moved=0
        for res in random_password.rds aws_secretsmanager_secret.rds aws_secretsmanager_secret_version.rds; do
          if terraform -chdir={{.TF_DIR}} state list "module.mlflow.$res" >/dev/null 2>&1 \
             && [ -n "$(terraform -chdir={{.TF_DIR}} state list "module.mlflow.$res" 2>/dev/null)" ]; then
            echo ">>> state mv module.mlflow.$res -> $res"
            terraform -chdir={{.TF_DIR}} state mv "module.mlflow.$res" "$res"
            moved=$((moved + 1))
          else
            echo "  module.mlflow.$res no esta en el state -> skip"
          fi
        done
        if [ "$moved" -eq 0 ]; then
          echo "OK nada que migrar (ya estaba hecho, o es un stand-up desde cero)."
        else
          echo "OK $moved recurso(s) migrados. Verificar con: task infra:plan"
          echo "    El plan NO debe mostrar cambios en random_password ni en el RDS."
        fi

  destroy:
    desc: "DESTRUCTIVO: terraform destroy completo. Considerar `task ops:teardown` antes (preserva storage)"
    prompt: "Esto borrara TODA la infra de envs/prod (incluso S3 + ECR). Continuar?"
    deps: [_init]
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/nuke.sh
        lift_rds_protection "{{.RDS_ID}}"
        terraform -chdir={{.TF_DIR}} destroy -auto-approve \
          -var "rds_skip_final_snapshot=true"

  destroy-target:
    desc: "terraform destroy parcial. Vars: TARGET=module.X (REQ)"
    prompt: "Destruir {{.TARGET}}? Asegurate que no tenga dependencias activas"
    requires:
      vars: [TARGET]
    deps: [_init]
    cmds:
      - terraform -chdir={{.TF_DIR}} destroy -target={{.TARGET}} -auto-approve

  output:
    desc: "Mostrar outputs de envs/prod (alb_dns, ecr_urls, rds_endpoint, ...)"
    deps: [_init]
    cmds:
      - terraform -chdir={{.TF_DIR}} output

  output-raw:
    desc: "Mostrar UN output crudo (para scripts). Var: NAME=alb_dns (REQ)"
    silent: true
    deps: [_init]
    requires:
      vars: [NAME]
    cmds:
      - |
        VAL="$(terraform -chdir={{.TF_DIR}} output -raw {{.NAME}} 2>/dev/null)"
        if [ -z "$VAL" ]; then
          echo "ERROR: output '{{.NAME}}' vacio o inexistente en el state de {{.TF_DIR}}." >&2
          echo "       La infra no esta aplicada todavia -> corre 'task deploy' primero." >&2
          exit 1
        fi
        printf '%s' "$VAL"

  upload-raw:
    desc: "Setup 1ª vez: sube el Excel raw al bucket de datos de PROD (deriva el bucket del state). Var opcional: FILE=data/BD_HISTORICO_ACUMULADO.xlsx"
    deps: [_init]
    vars:
      FILE: '{{.FILE | default "data/BD_HISTORICO_ACUMULADO.xlsx"}}'
    cmds:
      - |
        set -euo pipefail
        BUCKET="$(terraform -chdir={{.TF_DIR}} output -raw data_bucket 2>/dev/null || true)"
        if [ -z "$BUCKET" ]; then
          echo "ERROR: output 'data_bucket' vacio -> la infra no esta desplegada." >&2
          echo "       Corre 'task deploy' antes de subir el Excel raw." >&2
          exit 1
        fi
        if [ ! -f "{{.FILE}}" ]; then
          echo "ERROR: no existe el archivo local '{{.FILE}}'." >&2
          exit 1
        fi
        KEY="$(basename "{{.FILE}}")"
        echo "==> Subiendo {{.FILE}} -> s3://${BUCKET}/${KEY} ..." >&2
        aws s3 cp "{{.FILE}}" "s3://${BUCKET}/${KEY}" --region "{{.REGION}}"

  urls:
    desc: "Imprime las URLs publicas de PROD (derivadas del ALB DNS, que varia por deploy)."
    silent: true
    deps: [_init]
    cmds:
      - |
        ALB=$(terraform -chdir={{.TF_DIR}} output -raw alb_dns 2>/dev/null)
        if [ -z "$ALB" ]; then
          echo "  (sin outputs: la infra no esta aplicada todavia -> corre 'task deploy')"
          exit 0
        fi
        cat <<EOF

        ════════════════════════════════════════════════════════════════════
         Servicios PROD (ALB: $ALB)
           UI (dashboard gerencial)   $ALB/app/
           API (Swagger)              $ALB/docs
           MLflow runs                $ALB/
           MLflow Model Registry      $ALB/
        ────────────────────────────────────────────────────────────────────
         El reporte del campeon se ve en la UI (Reporte por variedad) o como
         artifact del run en MLflow: no hay ruta /reports/ (ADR-006).
         El acceso externo usa HTTPS :443 y autenticación (a diferencia de local, que usa
         un puerto por servicio). El DNS del ALB cambia si recreas el LB.
        ════════════════════════════════════════════════════════════════════
        EOF

  validate:
    desc: "terraform fmt -check + validate CONTRA el backend remoto (requiere credenciales AWS). Es la de #4.2, antes del primer apply"
    deps: [_init]
    cmds:
      - terraform fmt -check -recursive infra
      - terraform -chdir={{.TF_DIR}} validate

  validate-offline:
    desc: "fmt -check + validate SIN backend remoto ni credenciales AWS. Es la que corre CI (#6.3)"
    cmds:
      - terraform fmt -check -recursive infra
      - terraform -chdir={{.TF_DIR}} init -backend=false -input=false
      - terraform -chdir={{.TF_DIR}} validate

  validate-docs:
    desc: "Validar HCL publicado con sus archivos de soporte, exclusivamente en /tmp"
    vars:
      OUT: '{{.OUT | default "/tmp/mlrf-doc-validation"}}'
    cmds:
      - python3 scripts/extract_infra_from_docs.py --out {{.OUT}}/infra
      - mkdir -p {{.OUT}}/scripts
      - cp scripts/bootstrap_database_roles.py {{.OUT}}/scripts/bootstrap_database_roles.py
      - cp -R infra/lambdas {{.OUT}}/infra/
      - terraform -chdir={{.OUT}}/infra fmt -recursive
      - terraform -chdir={{.OUT}}/infra/envs/prod init -backend=false -input=false
      - terraform -chdir={{.OUT}}/infra/envs/prod validate

  reset-state:
    desc: "ARRANCAR DE CERO: borra el tfstate remoto de envs/prod en S3 (todas las versiones + lock) y el .terraform local. El proximo init/plan/apply genera un state nuevo. NO toca recursos AWS ya creados (Terraform simplemente los 'olvida')."
    prompt: "Esto BORRA el state remoto de envs/prod (todas las versiones + lock) y Terraform OLVIDARA toda la infra que ya tenga registrada. Si ya hay recursos vivos quedaran huerfanos (re-apply intentara recrearlos). Continuar?"
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/nuke.sh
        SUFFIX="$(bash scripts/aws-suffix.sh)"
        BUCKET="{{.PROJECT}}-tfstate-${SUFFIX}"
        echo "==> Borrando el state remoto bajo s3://$BUCKET/envs/prod/ (state + .tflock) ..."
        empty_bucket "$BUCKET" false "envs/prod/"
        rm -rf "{{.TF_DIR}}/.terraform" "{{.TF_DIR}}/.terraform.lock.hcl"
        echo "==> .terraform local limpiado. Siguiente paso: 'task deploy' (o 'task infra:plan') arranca de cero."

  force-unlock:
    desc: "Liberar state lock huerfano. Var: LOCK_ID=<id> (REQ)"
    requires:
      vars: [LOCK_ID]
    deps: [_init]
    cmds:
      - terraform -chdir={{.TF_DIR}} force-unlock -force {{.LOCK_ID}}
```

**Enganchar en el `Taskfile.yml` raiz** — cada namespace que pegas agrega solo su `includes:`
y las vars que consume. Nada se borra.

➕ **AGREGAR dentro de `includes:` en `Taskfile.yml`**. Si es el primer include, escribe primero `includes:` al nivel raíz; conserva los anteriores.

```yaml
  infra:
    taskfile: ./tasks/infra.yml
    vars: { PROJECT: '{{.PROJECT}}', REGION: '{{.REGION}}', TF_DIR: '{{.TF_DIR}}', RDS_ID: '{{.RDS_ID}}' }
```

➕ **AGREGAR dentro del `vars:` existente de `Taskfile.yml`**, sin repetir `vars:`:

```yaml
  TF_DIR: '{{.TF_DIR | default "infra/envs/prod"}}'
  RDS_ID: '{{.RDS_ID | default (printf "%s-mlflow" (.PROJECT | default "ml-training"))}}'
```

✅ **VALIDAR:** ejecuta `task --list`; debe aparecer el namespace recién agregado junto con los anteriores. Esto comprueba el catálogo, no ejecuta sus operaciones.

`_init` es `internal: true` (no aparece en `task --list`) y se dispara via `deps:` cuando hace falta. `SUFFIX` se resuelve dinamicamente con `aws sts get-caller-identity` — si cambias de cuenta AWS, el backend bucket name cambia con vos.

> **`validate-docs` — la que valida ESTA guía.** `infra/` no está versionado, así que
> ningún `validate` normal comprueba el HCL que publica este documento: diverge en
> silencio. `validate-docs` cierra el hueco — reconstruye el árbol desde los bloques de
> la Parte 3 con `scripts/extract_infra_from_docs.py` y lo valida como si fuera código.
> Corre en CI (#6.3) y no necesita credenciales AWS. Si agregás un bloque HCL nuevo a la
> guía sin un destino resoluble, el extractor **falla en vez de adivinar**: ponele un
> marcador `📂 Pegar este bloque en: \`<path>\`` y vuelve a pasar.

> **`validate` vs `validate-offline` — cuál usar dónde.** Son dos comprobaciones
> distintas y no intercambiables. `validate` lleva `deps: [_init]`, así que llama a
> `sts:GetCallerIdentity` y hace `terraform init` contra el bucket de tfstate: **exige
> credenciales AWS**. Es la correcta en local (#4.2), donde además querés confirmar que
> el backend resuelve. `validate-offline` corre `init -backend=false`: valida sintaxis,
> tipos, referencias entre módulos y outputs **sin tocar AWS**. Es la correcta en CI
> (#6.3), donde el job de `lint` y el de PR no asumen ningún rol — y es la que habría
> atrapado, en el primer push, una variable usada sin declarar o un `module.X.y`
> apuntando a un output inexistente.

#### 4.1.4 `tasks/ecr.yml` — build + push 4 imagenes

Este módulo se incorpora cuando se necesita, en [el paso de ecr](#tasks-ecr-incremental).
No crees todavía `tasks/ecr.yml` ni agregues su include. Continúa con la preparación.

#### 4.1.5 `tasks/batch.yml` — submit via Lambda dispatcher

Este módulo se incorpora cuando se necesita, en [el paso de batch](#tasks-batch-incremental).
No crees todavía `tasks/batch.yml` ni agregues su include. Continúa con la preparación.

#### 4.1.6 `tasks/ops.yml` — lifecycle cluster + MLflow registry (Dia 2)

📝 **CREAR/COPIAR `tasks/ops.yml`**. Primero guarda el módulo; después agrega las entradas raíz indicadas al final de esta sección.

```yaml
version: "3"

vars:
  SCHEDULER_FN: '{{.SCHEDULER_FN | default (printf "%s-scheduler" .PROJECT)}}'
  SNAPSHOT_KEEP: '{{.SNAPSHOT_KEEP | default "6"}}'
  # Reusa un backup mas nuevo que N minutos en vez de tomar otro (#8.5).
  BACKUP_MAX_AGE_MIN: '{{.BACKUP_MAX_AGE_MIN | default "0"}}'
  VOLATILE_MODULES: "module.scheduler module.lambdas module.monitoring module.batch module.api module.ui module.mlflow module.cicd"

tasks:

  status:
    desc: "Estado del cluster: RDS + ECS services + Batch jobs activos"
    silent: true
    cmds:
      - 'echo "=== RDS ==="'
      - aws rds describe-db-instances --db-instance-identifier {{.RDS_ID}}
        --query 'DBInstances[0].[DBInstanceStatus,DBInstanceClass,Endpoint.Address]'
        --output table 2>/dev/null || echo "  (RDS no existe o no accesible)"
      - 'echo ""'
      - 'echo "=== ECS Services ==="'
      - aws ecs describe-services --cluster {{.PROJECT}}-cluster
        --services mlflow api ui
        --query 'services[].[serviceName,desiredCount,runningCount,pendingCount]'
        --output table 2>/dev/null || echo "  (ECS no existe o servicios no creados)"
      - 'echo ""'
      - 'echo "=== Batch jobs activos ==="'
      - task: _batch-jobs
        vars: { ABORT_IF_RUNNING: "false" }

  _batch-jobs:
    internal: true
    silent: true
    vars:
      ABORT_IF_RUNNING: '{{.ABORT_IF_RUNNING | default "false"}}'
    cmds:
      - |
        source tasks/lib/batch_wait.sh
        total=0
        running=0
        for q in {{.QUEUE_SPOT}} {{.QUEUE_OD}}; do
          for s in $BATCH_ACTIVE_STATES; do
            n=$(aws batch list-jobs --job-queue "$q" --job-status $s --query 'length(jobSummaryList)' --output text 2>/dev/null || echo 0)
            [ "$n" -gt 0 ] && echo "  queue=$q  status=$s  count=$n"
            total=$((total + n))
            [ "$s" = "RUNNING" ] && running=$((running + n))
          done
        done
        echo "  TOTAL activos $total"
        if [ "{{.ABORT_IF_RUNNING}}" = "true" ] && [ "$running" -gt 0 ]; then
          echo "ERROR $running job(s) RUNNING. Cancelar primero:"
          echo "       task batch:status              (ver detalle)"
          echo "       task batch:cancel JOB_ID=<id>  (cancelar)"
          exit 1
        fi

  state-drift:
    desc: "Detectar+auto-importar drift de buckets S3: existen en AWS pero no en tfstate (evita BucketAlreadyExists en apply)"
    silent: true
    cmds:
      - |
        set -e
        echo ">>> Buckets S3 con prefijo {{.PROJECT}} en AWS:"
        aws_side=$(aws s3 ls | awk '/{{.PROJECT}}-/ {print $3}' | sort)
        echo "$aws_side" | sed 's/^/  /'
        echo ""
        echo ">>> Buckets S3 en tfstate ({{.TF_DIR}}):"
        tf_side=$(terraform -chdir={{.TF_DIR}} state list 2>/dev/null \
          | grep -E 'aws_s3_bucket\.[^.]+$' \
          | awk -F. '{print $NF}' \
          | while read r; do terraform -chdir={{.TF_DIR}} state show "module.storage.aws_s3_bucket.$r" 2>/dev/null \
              | awk -F\" '/^[[:space:]]+bucket[[:space:]]+=/ {print $2; exit}'; done \
          | sort)
        echo "$tf_side" | sed 's/^/  /'
        echo ""
        only_aws=$(comm -23 <(echo "$aws_side") <(echo "$tf_side"))
        only_aws=$(echo "$only_aws" | grep -v -- '-tfstate-' || true)
        if [ -n "$only_aws" ]; then
          echo "DRIFT: existen en AWS pero faltan en tfstate (causaria BucketAlreadyExists). Auto-importando:"
          for b in $only_aws; do
            res=$(echo "$b" | sed 's/^{{.PROJECT}}-//; s/-[^-]*$//')
            case "$res" in
              data|artifacts)
                echo "  - import module.storage.aws_s3_bucket.$res  <-  $b"
                terraform -chdir={{.TF_DIR}} import "module.storage.aws_s3_bucket.$res" "$b"
                ;;
              *)
                echo "  - $b: recurso '$res' no reconocido (no es data/artifacts); importar a mano." >&2
                exit 1
                ;;
            esac
          done
          echo "OK drift corregido via import; el apply ya puede crear los recursos auxiliares encima."
          exit 0
        fi
        echo "OK no drift detectado en buckets S3."

  secrets-pending:
    desc: "Purgar Secrets Manager secrets de este proyecto que quedaron en pending deletion (causan 'already scheduled for deletion' en apply)"
    silent: true
    cmds:
      - |
        set -e
        echo ">>> Buscando secrets de {{.PROJECT}} en pending deletion..."
        pending=$(aws secretsmanager list-secrets \
          --include-planned-deletion \
          --filter Key=name,Values={{.PROJECT}}- \
          --query 'SecretList[?DeletedDate!=null].Name' \
          --output text)
        if [ -z "$pending" ]; then
          echo "OK no hay secrets en pending deletion."
          exit 0
        fi
        source tasks/lib/nuke.sh
        for s in $pending; do
          purge_secret "$s"
        done
        echo "OK secrets purgados; apply puede re-crearlos."

  up:
    desc: "Arrancar mediante scheduler; verificar resultado y admisión"
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/wake.sh
        PROJECT={{.PROJECT}} TF_DIR={{.TF_DIR}} SCHEDULER_FN={{.SCHEDULER_FN}} wake_cluster

  down:
    desc: "Cerrar admisión, drenar Batch/ECS y detener RDS conservando la red"
    cmds:
      - PROJECT={{.PROJECT}} SCHEDULER_FN={{.SCHEDULER_FN}} python -m scripts.invoke_scheduler stop

  teardown:
    desc: "Pausa con backup: mantenimiento + drain + snapshot + RDS detenido; conserva recursos"
    cmds:
      - |
        set -euo pipefail
        export PROJECT={{.PROJECT}}
        export ADMISSION_TABLE=$(terraform -chdir={{.TF_DIR}} output -raw admission_table_name)
        python -m scripts.admission_admin maintenance-on
        python -m scripts.invoke_scheduler stop
        source tasks/lib/snapshot.sh
        backup_now "{{.RDS_ID}}" "pause"
        python -m scripts.invoke_scheduler stop

  apply-restore:
    desc: "Preparar plan de recuperación de RDS ausente; requiere snapshot explícito"
    requires:
      vars: [SNAPSHOT]
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        SNAP=$(resolve_restore_snapshot "{{.RDS_ID}}" "{{.SNAPSHOT}}")
        test -n "$SNAP"
        umask 077
        jq -n --arg snapshot "$SNAP" '{rds_snapshot_identifier: $snapshot, database_bootstrap_complete: false}' > {{.TF_DIR}}/restore.auto.tfvars.json
      - task: :infra:plan

  rebuild:
    desc: "Volver de la pausa con backup: salir de mantenimiento y verificar arranque"
    cmds:
      - |
        set -euo pipefail
        export PROJECT={{.PROJECT}}
        export ADMISSION_TABLE=$(terraform -chdir={{.TF_DIR}} output -raw admission_table_name)
        python -m scripts.admission_admin maintenance-off
        python -m scripts.invoke_scheduler start

  publish-alb-var:
    desc: "Republica vars.MLFLOW_ALB_DNS con el ALB actual (el DNS cambia en cada rebuild)"
    silent: true
    cmds:
      - |
        # Best-effort: no debe romper el rebuild si falta gh.
        ALB=$(terraform -chdir={{.TF_DIR}} output -raw alb_dns 2>/dev/null) || true
        if [ -z "${ALB:-}" ]; then
          echo "  aviso: sin alb_dns, salteo publish-alb-var" >&2
          exit 0
        fi
        if ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
          echo "  aviso: sin 'gh'. El CI apuntara al ALB viejo hasta que corras:" >&2
          echo "         gh variable set MLFLOW_ALB_DNS -b \"$ALB\"" >&2
          exit 0
        fi
        gh variable set MLFLOW_ALB_DNS -b "$ALB" && echo "  vars.MLFLOW_ALB_DNS -> $ALB"

  backups:
    desc: "Listar los backups del RDS (los que pueden consumir `deploy`/`rebuild`)"
    aliases: [snapshots]
    silent: true
    cmds:
      - |
        source tasks/lib/snapshot.sh
        list_snapshots "{{.RDS_ID}}"

  backup-now:
    desc: "Tomar un backup del RDS AHORA (sin destruir nada). Arranca el RDS si esta parado"
    aliases: [snapshot-now]
    silent: true
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        backup_now "{{.RDS_ID}}" "manual" >/dev/null

  verify-backup:
    desc: "Verificar que existe al menos un backup restaurable del RDS (exit 1 si no)"
    silent: true
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        assert_backup_exists "{{.RDS_ID}}"

  registry-list:
    desc: "Listar versiones con la identidad reader de #4.5.2.b"
    requires:
      vars: [MODEL_NAME]
    cmds:
      - |
        MODEL_NAME='{{.MODEL_NAME}}' python - <<'PY_REGISTRY'
        import os, mlflow
        for version in mlflow.MlflowClient().search_model_versions("name='"+os.environ['MODEL_NAME']+"'"):
            print(version.version, version.run_id, version.status)
        PY_REGISTRY

  promote:
    desc: "Revalidar la versión protegida y mover @champion; requiere identidad promoter"
    requires:
      vars: [MODEL_NAME, VERSION]
    cmds:
      - python -m scripts.promote_model {{.MODEL_NAME}} {{.VERSION}}
```

**Enganchar en el raíz** — reutiliza `TF_DIR`/`RDS_ID` (#4.1.3), define `QUEUE_*` para el drenaje y suma
`BACKUP_MAX_AGE_MIN`. El include solo pasa las vars que lista, por eso el default se declara
en los dos lados: si cambias uno, cambia el otro.

➕ **AGREGAR dentro de `includes:` en `Taskfile.yml`**. Si es el primer include, escribe primero `includes:` al nivel raíz; conserva los anteriores.

```yaml
  ops:
    taskfile: ./tasks/ops.yml
    vars: { PROJECT: '{{.PROJECT}}', REGION: '{{.REGION}}', QUEUE_SPOT: '{{.QUEUE_SPOT}}', QUEUE_OD: '{{.QUEUE_OD}}',
            TF_DIR: '{{.TF_DIR}}', RDS_ID: '{{.RDS_ID}}', BACKUP_MAX_AGE_MIN: '{{.BACKUP_MAX_AGE_MIN}}' }
```

➕ **AGREGAR dentro del `vars:` existente de `Taskfile.yml`**, sin repetir `vars:`:

```yaml
  QUEUE_SPOT: '{{.QUEUE_SPOT | default (printf "%s-job-queue-spot" (.PROJECT | default "ml-training"))}}'
  QUEUE_OD:   '{{.QUEUE_OD   | default (printf "%s-job-queue-ondemand" (.PROJECT | default "ml-training"))}}'
  BACKUP_MAX_AGE_MIN: '{{.BACKUP_MAX_AGE_MIN | default "0"}}'
```

✅ **VALIDAR:** ejecuta `task --list`; debe aparecer el namespace recién agregado junto con los anteriores. Esto comprueba el catálogo, no ejecuta sus operaciones.

**Decisiones clave** (resumidas — el codigo es la fuente):

- `ops:up` invoca el scheduler y verifica su respuesta; el scheduler espera estabilidad ECS antes de abrir admisión. CI no reclama la propiedad de servicios compartidos ni los apaga al terminar.
- `ops:down` con `COOLDOWN=N` (default 0) cubre el "down ahora" manual y el "espera N seg y apaga" del CI post-train con una sola task.
- `ops:teardown` cierra admisión, drena trabajos, toma backup y detiene RDS. Conserva red, logs, secretos y tablas de coordinación; no libera NAT ni promete costo mínimo.
- `ops:promote` delega en `scripts/promote_model.py` (Python con
  `MlflowClient`) — valida calidad absoluta y comparación contra
  `@champion`, luego usa `set_registered_model_alias`. En producción se invoca
  desde la terminal autorizada con identidad promoter y evidencia de revisión (#7).

#### 4.1.7 Helpers `tasks/lib/*.sh`

Bash compartido extraido del YAML para que sea testeable con `bash -n` y reusable:

**`tasks/lib/batch_wait.sh`** — preflight (`assert_jobdef_image`) + polling (`wait_job`):

```bash
BATCH_ACTIVE_STATES="SUBMITTED PENDING RUNNABLE STARTING RUNNING"

BATCH_LAST_JOB_FILE="${BATCH_LAST_JOB_FILE:-.batch-last-job}"

batch_record_job() {
  [ -n "$1" ] && [ "$1" != "None" ] && printf '%s\n' "$1" > "$BATCH_LAST_JOB_FILE" 2>/dev/null
  return 0
}

batch_resolve_job() {
  local jid="$1"
  if [ -z "$jid" ] && [ -f "$BATCH_LAST_JOB_FILE" ]; then
    jid=$(cat "$BATCH_LAST_JOB_FILE" 2>/dev/null)
  fi
  printf '%s' "$jid"
}

batch_need_job() {
  local jid; jid=$(batch_resolve_job "$1")
  if [ -z "$jid" ]; then
    echo "No hay JOB_ID. Pasa JOB_ID=<id>, o submitea con 'task batch:train ...' primero." >&2
    echo "Jobs activos: task batch:status" >&2
    return 1
  fi
  printf '%s' "$jid"
}

assert_jobdef_image() {
  # La Lambda valida ARN exacto, estado ACTIVE y digest; no seleccionar latest aquí.
  return 0
}

build_train_payload() {
  jq -nc --arg v "$1" --arg t "$2" --argjson p "${3:-1}" --arg token "${RETRAIN_TOKEN:-}" \
    '{varieties: $v, tuning: $t, parallel: $p, retrain_token: $token}'
}

build_eda_payload() {
  jq -nc --arg v "$1" '{varieties: $v, mode: "eda"}'
}

dispatch_job() {
  local jobdef="$1" region="$2" fn="$3" payload="$4" label="$5" wait="${6:-true}"
  assert_jobdef_image "$jobdef" "$region"
  local response metadata job_id
  response=$(mktemp) || return 1
  if ! metadata=$(AWS_MAX_ATTEMPTS=1 aws lambda invoke \
      --function-name "$fn" --cli-binary-format raw-in-base64-out \
      --payload "$payload" "$response"); then
    rm -f "$response"
    echo "ERROR: invocación incierta; reconciliar, no asumir éxito" >&2
    return 1
  fi
  if ! jq -e '.StatusCode == 200 and (.FunctionError == null)' <<<"$metadata" >/dev/null \
      || ! jq -e '.statusCode == 200 and (.body.jobId | type == "string" and length > 0)' "$response" >/dev/null; then
    cat "$response" >&2
    rm -f "$response"
    return 1
  fi
  job_id=$(jq -r '.body.jobId' "$response")
  cat "$response"
  rm -f "$response"
  echo ">>> Submitted  $label  job=$job_id"
  batch_record_job "$job_id"
  if [ "$wait" != "true" ]; then
    cat <<EOF

  El job corre en AWS Batch: podes cerrar la terminal / apagar la maquina
  sin afectarlo. Para volver a verlo despues:
    task batch:watch                  seguir ESTE job hasta SUCCEEDED/FAILED
    task batch:status                 todos los jobs activos en las queues
    task batch:logs                   tail de los logs (FOLLOW=true para vivo)
    task batch:cancel                 terminar el job
  (todos defaultean a job=$job_id; pasa JOB_ID=<id> para otro)
EOF
    return 0
  fi
  wait_job "$job_id" "$label"
}

wait_job() {
  local job_id="$1" label="$2"
  local deadline=$((SECONDS + ${BATCH_WAIT_TIMEOUT_SECONDS:-28800}))
  while (( SECONDS < deadline )); do
    local status
    status=$(aws batch describe-jobs --jobs "$job_id" --query 'jobs[0].status' --output text) || return 1
    case "$status" in
      None|"")
        echo "  job '$job_id' no encontrado (id invalido o ya purgado por Batch)"
        return 2
        ;;
    esac
    echo "  $(date +%H:%M:%S)  $label  $status"
    case "$status" in
      SUCCEEDED) return 0 ;;
      FAILED)
        local reason
        reason=$(aws batch describe-jobs --jobs "$job_id" --query 'jobs[0].statusReason' --output text 2>/dev/null)
        echo "FAIL $label  reason=$reason"
        return 1
        ;;
      *) sleep 30 ;;
    esac
  done
  echo "Timeout: el job sigue en AWS; consultar su estado, no reenviar" >&2
  return 1
}

follow_job() {
  wait_job "$1" "$2"
}

tail_job_logs() {
  local job_id="$1" log_group="$2" follow="${3:-false}"
  local stream
  stream=$(aws batch describe-jobs --jobs "$job_id" \
             --query 'jobs[0].container.logStreamName' --output text 2>/dev/null)
  if [ -z "$stream" ] || [ "$stream" = "None" ]; then
    echo "  el job '$job_id' todavia no tiene log stream (probablemente RUNNABLE/STARTING)."
    echo "  reintenta en ~1 min, o segui el estado con: task batch:watch JOB_ID=$job_id"
    return 0
  fi
  echo ">>> logs de job=$job_id  stream=$stream  (grupo $log_group)"
  local extra=""
  [ "$follow" = "true" ] && extra="--follow"
  aws logs tail "$log_group" --log-stream-names "$stream" --since 6h $extra 2>/dev/null \
    || echo "  (sin eventos aun; reintenta en unos segundos)"
}
```

**`tasks/lib/mlflow_uri.sh`** — resolver el ALB:

```bash
#!/usr/bin/env bash
mlflow_uri() {
  local uri="${MLFLOW_TRACKING_URI:-}"
  if [ -z "$uri" ]; then
    uri=$(terraform -chdir="${1:-infra/envs/prod}" output -raw tracking_uri) || return 1
  fi
  case "$uri" in
    https://*) printf '%s\n' "${uri%/}" ;;
    *) echo "ERROR: falta tracking_uri HTTPS con certificado válido" >&2; return 1 ;;
  esac
}
```

`MLFLOW_TRACKING_URI` contiene la URL HTTPS del dominio validado. Si no está definida, se lee `tracking_uri` del state; un error detiene la tarea.

📝 **CREAR/COPIAR `scripts/invoke_scheduler.py` antes del helper de arranque:**

```python
"""Invoke scheduler and verify both Lambda and application status."""

import argparse
import json
import os

import boto3
from botocore.config import Config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop"])
    args = parser.parse_args()
    result = boto3.client(
        "lambda",
        config=Config(read_timeout=910, connect_timeout=10, retries={"total_max_attempts": 1}),
    ).invoke(
        FunctionName=os.environ.get("SCHEDULER_FN")
        or f"{os.environ.get('PROJECT', 'ml-training')}-scheduler",
        Payload=json.dumps({"action": args.action}).encode(),
    )
    payload = json.load(result["Payload"])
    if (
        result.get("FunctionError")
        or result.get("StatusCode") != 200
        or payload.get("statusCode") != 200
    ):
        raise RuntimeError(f"Scheduler no completó {args.action}")
    print("OK", args.action)


if __name__ == "__main__":
    main()
```

El resultado exitoso exige respuesta de Lambda y de la aplicación. Un timeout es un resultado
incierto: consulta los logs y el control de admisión antes de repetir; no equivale a éxito.

**`tasks/lib/wake.sh`** — wake idempotente del cluster (47 lineas; extraido entero del YAML viejo para que el `ops:up` quede declarativo):

```bash
#!/usr/bin/env bash
wake_cluster() {
  local status_file="${STATUS_FILE:-/tmp/wake-status}"
  # No reclamar propiedad del ciclo de vida: CI no apagará servicios compartidos.
  printf '%s\n' true > "$status_file"
  python -m scripts.invoke_scheduler start || return 1
}
```

**`tasks/lib/nuke.sh`** — helpers para `destroy` / `nuke`: vaciar buckets versionados, purgar repos ECR y borrar el OIDC provider. Tres funciones independientes que `Taskfile.yml` sourcea en los targets destructivos.

> 📂 **Pegar este bloque en**: `tasks/lib/nuke.sh`

```bash
empty_bucket() {
  local bucket="$1" delete="${2:-false}" prefix="${3:-}"
  if ! aws s3api head-bucket --bucket "$bucket" 2>/dev/null; then
    echo "  $bucket no existe, skip"; return 0
  fi
  echo "  Vaciando s3://$bucket/${prefix} (versiones + delete markers)..."
  aws s3api delete-objects --bucket "$bucket" \
    --delete "$(aws s3api list-object-versions --bucket "$bucket" ${prefix:+--prefix "$prefix"} \
      --query '{Objects: [Versions[].{Key:Key,VersionId:VersionId},DeleteMarkers[].{Key:Key,VersionId:VersionId}][]}' \
      --max-items 1000)" 2>/dev/null || echo "  (ya vacio, nada que borrar)"
  if [ "$delete" = "true" ]; then
    if [ -n "$prefix" ]; then
      echo "  (prefix + delete=true: no se borra el bucket, solo el prefijo)"
      return 0
    fi
    echo "  Borrando bucket $bucket..."
    aws s3 rb "s3://$bucket"
  fi
}

lift_rds_protection() {
  local id="$1"
  if ! aws rds describe-db-instances --db-instance-identifier "$id" >/dev/null 2>&1; then
    echo "  RDS $id no existe, skip lift"; return 0
  fi
  echo "  Levantando deletion_protection de $id (para permitir destroy)..."
  aws rds modify-db-instance --db-instance-identifier "$id" \
    --no-deletion-protection --apply-immediately >/dev/null
}

ensure_rds_available() {
  local id="$1" st
  if ! aws rds describe-db-instances --db-instance-identifier "$id" >/dev/null 2>&1; then
    echo "  RDS $id no existe, skip"; return 0
  fi
  st=$(aws rds describe-db-instances --db-instance-identifier "$id" \
    --query 'DBInstances[0].DBInstanceStatus' --output text 2>/dev/null)
  case "$st" in
    available) echo "  RDS $id ya esta available."; return 0 ;;
    stopped)
      echo "  RDS $id esta stopped -> arrancando (necesario para el snapshot final)..."
      aws rds start-db-instance --db-instance-identifier "$id" >/dev/null
      ;;
    starting|stopping|modifying|backing-up|configuring-enhanced-monitoring)
      echo "  RDS $id en estado transitorio ($st) -> esperando..."
      if [ "$st" = "stopping" ]; then
        until [ "$(aws rds describe-db-instances --db-instance-identifier "$id" \
              --query 'DBInstances[0].DBInstanceStatus' --output text 2>/dev/null)" = "stopped" ]; do
          sleep 20
        done
        echo "  RDS $id ya stopped -> arrancando..."
        aws rds start-db-instance --db-instance-identifier "$id" >/dev/null
      fi
      ;;
    *) echo "  RDS $id en estado '$st' -> intentando esperar a available..." ;;
  esac
  echo "  Esperando a que $id quede available (puede tardar ~5-10 min)..."
  aws rds wait db-instance-available --db-instance-identifier "$id"
  echo "  OK RDS $id available."
}

purge_ecr() {
  local repo="$1"
  if ! aws ecr describe-repositories --repository-names "$repo" >/dev/null 2>&1; then
    echo "  $repo no existe, skip"; return 0
  fi
  local ids
  ids=$(aws ecr list-images --repository-name "$repo" --query 'imageIds[*]' --output json)
  if [ "$ids" = "[]" ]; then
    echo "  $repo vacio"; return 0
  fi
  echo "  Borrando todas las imagenes de $repo..."
  aws ecr batch-delete-image --repository-name "$repo" --image-ids "$ids" >/dev/null
}

purge_secret() {
  local name="$1"
  if ! aws secretsmanager describe-secret --secret-id "$name" >/dev/null 2>&1; then
    echo "  secret $name no existe, skip"; return 0
  fi
  echo "  Force-delete secret $name (sin recovery window)..."
  aws secretsmanager delete-secret \
    --secret-id "$name" \
    --force-delete-without-recovery >/dev/null
}

delete_oidc() {
  local arn
  arn=$(aws iam list-open-id-connect-providers \
    --query 'OpenIDConnectProviderList[?contains(Arn, `token.actions.githubusercontent.com`)].Arn' \
    --output text)
  if [ -z "$arn" ]; then
    echo "  OIDC provider no existe, skip"; return 0
  fi
  echo "  Borrando OIDC provider: $arn"
  aws iam delete-open-id-connect-provider --open-id-connect-provider-arn "$arn"
}
```

📝 **CREAR/COPIAR `scripts/rds_backup.py`:** solo `DBInstanceNotFound` significa
base ausente. Permisos insuficientes, timeout y errores del SDK detienen la operación.

```python
"""RDS backup/restore resolution: AWS errors never mean an absent database."""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import UTC, datetime

from botocore.exceptions import ClientError


def database(client, identifier):
    try:
        return client.describe_db_instances(DBInstanceIdentifier=identifier)["DBInstances"][0]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "DBInstanceNotFound":
            return None
        raise


def snapshots(client, identifier):
    rows = []
    for page in client.get_paginator("describe_db_snapshots").paginate(
        DBInstanceIdentifier=identifier, SnapshotType="manual"
    ):
        rows.extend(s for s in page["DBSnapshots"] if s["Status"] == "available")
    return sorted(rows, key=lambda row: row["SnapshotCreateTime"], reverse=True)


def ensure_backup(client, identifier, label="backup", max_age=0):
    db = database(client, identifier)
    if db is None:
        raise RuntimeError("La base no existe; no se puede crear un backup")
    existing = snapshots(client, identifier)
    if existing and max_age > 0:
        age = (datetime.now(UTC) - existing[0]["SnapshotCreateTime"]).total_seconds() / 60
        if 0 <= age <= max_age:
            return existing[0]["DBSnapshotIdentifier"]
    if db["DBInstanceStatus"] == "stopped":
        client.start_db_instance(DBInstanceIdentifier=identifier)
    client.get_waiter("db_instance_available").wait(DBInstanceIdentifier=identifier)
    name = f"{identifier}-{label}-{datetime.now(UTC):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}"
    client.create_db_snapshot(DBInstanceIdentifier=identifier, DBSnapshotIdentifier=name)
    client.get_waiter("db_snapshot_available").wait(DBSnapshotIdentifier=name)
    snapshot = client.describe_db_snapshots(DBSnapshotIdentifier=name)["DBSnapshots"][0]
    if snapshot["Status"] != "available" or snapshot["DBInstanceIdentifier"] != identifier:
        raise RuntimeError("Snapshot no disponible o de otra instancia")
    return name


def resolve_restore(client, identifier, preference=""):
    if database(client, identifier) is not None:
        return ""
    if preference == "none":
        return ""  # Explicit initial bootstrap; never inferred from an AWS failure.
    if preference:
        snapshot = client.describe_db_snapshots(DBSnapshotIdentifier=preference)["DBSnapshots"][0]
        if snapshot["Status"] != "available" or snapshot["DBInstanceIdentifier"] != identifier:
            raise ValueError("Snapshot no disponible o de otra instancia")
        return preference
    available = snapshots(client, identifier)
    if not available:
        raise RuntimeError(
            "No hay backup recuperable; primer inicio requiere SNAPSHOT=none explícito"
        )
    return available[0]["DBSnapshotIdentifier"]


def main():
    import boto3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["ensure", "resolve", "assert", "latest", "list", "prune"]
    )
    parser.add_argument("identifier")
    parser.add_argument("--label", default="backup")
    parser.add_argument("--max-age", type=int, default=0)
    parser.add_argument("--snapshot", default="")
    parser.add_argument("--keep", type=int, default=6)
    args = parser.parse_args()
    client = boto3.client("rds")
    if args.action == "ensure":
        print(ensure_backup(client, args.identifier, args.label, args.max_age))
    elif args.action == "resolve":
        print(resolve_restore(client, args.identifier, args.snapshot))
    else:
        available = snapshots(client, args.identifier)
        if args.action in {"assert", "latest"}:
            if not available:
                raise RuntimeError("No hay snapshots disponibles")
            print(available[0]["DBSnapshotIdentifier"])
        elif args.action == "list":
            for snapshot in available:
                print(snapshot["DBSnapshotIdentifier"], snapshot["SnapshotCreateTime"].isoformat())
        else:
            if args.keep < 1:
                raise ValueError("Retener al menos un snapshot")
            for snapshot in available[args.keep :]:
                client.delete_db_snapshot(DBSnapshotIdentifier=snapshot["DBSnapshotIdentifier"])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR backup/restore: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
```

📝 **CREAR/COPIAR `tasks/lib/snapshot.sh` — antes de usar las tareas de backup o restore:**

```bash
#!/usr/bin/env bash
# Sourced from repository root. Propagate every unexpected SDK error.
latest_snapshot() { python -m scripts.rds_backup latest "$1"; }
list_snapshots() { python -m scripts.rds_backup list "$1"; }
backup_now() { python -m scripts.rds_backup ensure "$1" --label "${2:-backup}"; }
ensure_backup() { python -m scripts.rds_backup ensure "$1" --label "${2:-backup}" --max-age "${3:-0}"; }
assert_backup_exists() { python -m scripts.rds_backup assert "$1"; }
resolve_restore_snapshot() { python -m scripts.rds_backup resolve "$1" --snapshot "${2:-}"; }
prune_snapshots() { python -m scripts.rds_backup prune "$1" --keep "${2:-6}"; }
```

✅ **VALIDAR — terminal local:**

```bash
bash -n tasks/lib/batch_wait.sh tasks/lib/wake.sh tasks/lib/mlflow_uri.sh tasks/lib/nuke.sh tasks/lib/snapshot.sh
```

Resultado: sin errores de sintaxis. Esto no crea backups ni acredita que un restore funcione;
el ensayo con datos se realiza en la Parte 8.

#### 4.1.8 Root `Taskfile.yml` — atajos high-level

Los atajos se incorporan en #4.6.4, después del smoke. En esta etapa continúa con #4.1.9:
usa las tareas de cada namespace en las olas, sin anticipar un `deploy` completo.

#### 4.1.9 Verificacion

✅ **VALIDAR — terminal local:**

```bash
task --list
```

En esta etapa deben aparecer las tareas locales, `infra:*` y `ops:*`. ECR se incorpora en
#4.4 y Batch en #4.6: su ausencia aquí es esperada. Si Task informa que falta un archivo
incluido, vuelve al paso que lo crea; no agregues includes de etapas que aún no completaste.
No ejecutes ni simules `deploy` o `nuke` para validar el catálogo.

#### 4.1.10 Mapa del camino: del plan al dashboard de POP visible

Tenés código, infra y taskfile listos. Acá arranca la ejecución real.

**Prerrequisitos** (los 5 con ✓ antes de seguir):

- Código del trainer (Tramo I, secciones 1-4): `task build` corre OK
- Módulos Terraform (Parte 3): `terraform validate` da Success en envs/prod
- Bootstrap backend (Parte 2): bucket `${PROJECT}-tfstate-${ACCOUNT_SUFFIX}` existe
- Taskfile (Parte 4, sección 4.1): `task` imprime el menú sin error
- Sesión AWS cargada (Capítulo 3, sección 3.5): `echo $ACCOUNT_SUFFIX` no vacío

```mermaid
flowchart TD
    P0["0. source scripts/prod.env<br/><i>vars del shell cargadas</i>"]
    P1["1. task infra:validate → task infra:plan<br/><i>fmt+validate y preview; no toca AWS</i>"]
    P2["2. task infra:apply TARGET=module.storage<br/><i>Ola A: 2 S3 + 4 ECR vacíos (~1 min)</i>"]
    P3["3. task infra:upload-raw<br/><i>Excel en bucket data</i>"]
    P4["4. task ecr:build-all<br/><i>Ola B: 4 imágenes pusheadas (~12 min)</i>"]
    P5["5. task infra:apply<br/><i>Ola C: red+RDS+ALB+Fargate+Batch+λ (~17 min)</i>"]
    P6["6. task batch:smoke<br/><i>1 job Batch POP smoke (~12 min)</i>"]
    P7["7. open $ALB/app/ → Reporte por variedad<br/><b>✅ Gate Tramo II: dashboard visible</b>"]
    P8["8. (opcional) terraform plan -destroy<br/><i>dry-run de la bajada, no destruye</i>"]

    P0 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7
    P7 -.-> P8

    style P7 fill:#d4edda,stroke:#155724
    style P8 fill:#f8f9fa,stroke:#6c757d,stroke-dasharray: 5 5
```

**Notas clave:**

- Los pasos 2 y 5 son ambos `task infra:apply`, pero el 2 usa `TARGET=module.storage` (solo S3+ECR) y el 5 es full. Esa separación es el corazón de Ola A → B → C.
- El paso 1 son dos comandos: `infra:validate` (fmt + validate, ~10 s) y despues `infra:plan` sin TARGET, informativo. El apply parcial real corre en el paso 2.
- Paso 8 es opcional y NO destructivo: `plan -destroy` muestra el grafo sin ejecutarlo. Distinto a `task infra:destroy` (ese sí borra todo).
- Tiempo total primer stand-up: ~45 min wall-clock, ~10 min de atención activa.
- Si falla el paso N, NO saltes a N+1. Cada subsección tiene su bloque de recovery.

**Referencias por paso** (sección donde está el detalle):

- Paso 0 → Capítulo 3, sección 3.5
- Paso 1 → Parte 4, sección 4.2 (`task infra:validate`) y sección 4.5 (`task infra:plan`)
- Pasos 2-3 → Parte 4, sección 4.3
- Paso 4 → Parte 4, sección 4.4
- Paso 5 → Parte 4, sección 4.5
- Paso 6 → Parte 4, sección 4.6
- Paso 7 → Parte 4, sección 4.6.3
- Paso 8 → Parte 4, sección 4.8.3

> **Gotcha #4.1.10**: empezar #4.3 sin `source scripts/prod.env` en terminal nueva → las verificaciones `aws s3api ...` fallan con `$ACCOUNT_SUFFIX` y `$PROJECT` vacíos.

### 4.2 Verificación sintáctica previa al apply

**Corré esto y no avances hasta que diga "Success".** Cuesta ~10 s y atrapa typos antes de un apply
de varios minutos.

```bash
task infra:validate
```

> Hace `_init` (providers + backend S3) → `terraform fmt -check -recursive` → `terraform validate`.
> Si falla `fmt -check`: `terraform fmt -recursive infra/`. Si falla `validate`: el error trae
> archivo y línea.

> **Gotcha #4.2**: `validate` cold (sin `.terraform/`) funciona porque la task lleva `deps: [_init]`. Si igual falla con "Module not installed", correr `task infra:plan` una vez para forzar el init.

---

### 4.3 Ola A — apply storage solo

Crea los 2 buckets S3 (con versioning + AES256 + public-access-block) + 4 repos ECR (trainer, mlflow, api, ui). Tiempo: ~1 min.

```bash
task infra:plan TARGET=module.storage
task infra:apply TARGET=module.storage
```

> **No uses `task local:ensure-buckets` acá.** Esa task es para el sandbox del Tramo I (crea los 2
> buckets sin versioning ni Terraform state). En el stand-up de prod va `task infra:apply`, que trae
> el hardening del módulo storage.

#### Verificacion Ola A

```bash
task infra:output

source scripts/prod.env   # define PROJECT/ACCOUNT_SUFFIX y llama a ensure-env.sh
for kind in data artifacts; do
  aws s3api get-bucket-versioning --bucket "${PROJECT}-${kind}-${ACCOUNT_SUFFIX}" \
      --query Status --output text
done
```

#### Subir el Excel inicial al bucket de data

Antes del primer training real, el bucket `data` necesita el Excel:

```bash
task infra:upload-raw     # deriva el bucket del output data_bucket; no hay que tipear nombres

source scripts/prod.env   # define PROJECT/ACCOUNT_SUFFIX y llama a ensure-env.sh
aws s3 ls "s3://${DATA_BUCKET}/" --human-readable
```

> **En consola AWS veras** despues de Ola A:
> - S3 → Buckets → `ml-training-data-<suffix>` (con
>   `BD_HISTORICO_ACUMULADO.xlsx` adentro) y `ml-training-artifacts-<suffix>`
>   (vacio).
> - ECR → Repositories → **4** (`ml-training`, `ml-training-mlflow`,
>   `ml-training-api`, `ml-training-ui`), los 4 vacíos — el push viene en Ola B.

> **Gotcha #4.3**: si Ola A falla con `BucketAlreadyExists`, hay dos escenarios:
> 1. **Drift de tfstate** (el más común): los buckets `*-data-*` / `*-artifacts-*` existen en AWS pero no en tfstate — pasa tras un `task nuke` parcial (los buckets con versiones sobreviven porque `force_destroy=false`), tras re-bootstrapear el backend, o tras borrar el state a mano. **Diagnóstico + fix**: `task ops:state-drift` lista qué buckets faltan e imprime el `terraform import` exacto. Después re-correr `task infra:apply TARGET=module.storage` (los `versioning/SSE/PAB/lifecycle` se crean encima sin tocar los objetos). `task deploy` ya corre este check como pre-step. Tiempo: ~30 s.
> 2. **Colisión real de nombre**: el `ACCOUNT_SUFFIX` choca con otra cuenta o con un bucket recién borrado que aún retiene el nombre. Revisar #3.5 (cálculo del suffix) y re-correr `source scripts/prod.env`. Tiempo: ~2 min.

#### 4.3.0 Habilitar autenticación persistente en la imagen MLflow

➕ **AGREGAR a `docker/mlflow/Dockerfile`, después de instalar sus dependencias:**

```dockerfile
RUN pip install --no-cache-dir "mlflow[auth]==3.12.0"
COPY docker/mlflow/start_server.py /opt/mlflow/start_server.py
```

El servidor se inicia con el script de #3.5.91 y su base `mlflow_auth`, no con SQLite efímero.
La clave de sesión persiste en Secrets Manager. Al rotarla se invalidan sesiones; registra la
rotación y prueba de nuevo clientes y UI. Las API de permisos se validan para la versión fijada.

#### 4.3.1 Preparar la CA de RDS en las imágenes consumidoras

➕ **AGREGAR a la etapa runtime de `api/Dockerfile` antes de `USER appuser`, y a
`docker/mlflow/Dockerfile` después de `FROM`:** ambos runtimes tienen Python.

```dockerfile
RUN python -c "import urllib.request; urllib.request.urlretrieve('https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem', '/etc/ssl/certs/rds-global-bundle.pem')"
```

La imagen publicada fija los bytes de este bundle por digest. En el inventario registra su
SHA-256 y planifica la renovación de CA antes de caducar. Las URI de aplicación usan
`sslmode=verify-full` y este archivo; no desactives validación para resolver un fallo de conexión.

### 4.4 Ola B — build + push 4 imagenes a ECR

<a id="tasks-ecr-incremental"></a>

#### 4.4.0 Construir un release inmutable una sola vez

Antes de construir el trainer, **AGREGAR en su `Dockerfile` existente**, inmediatamente
después de `ARG GIT_SHA=unknown`, estas dos instrucciones. Este paso se ejecuta al materializar
la guía; aquí solo se documenta. Sin ellas la etiqueta OCI no aporta lineage al proceso Python.

```dockerfile
ENV GIT_SHA=${GIT_SHA}
ENV GIT_DIRTY=false
```

📝 **CREAR/COPIAR `scripts/build_release.py`:** genera el manifest de cuatro imágenes y sus
SBOM. El checkout debe estar limpio y representar el commit revisado, incluidos los archivos
materializados desde esta guía. Un reintento reutiliza la imagen publicada por ese commit.

```python
"""Build once, scan, publish, and record four immutable release image digests."""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def main():
    import boto3

    project = os.environ["PROJECT"]
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
        raise RuntimeError("Build de release requiere checkout limpio del commit aprobado")
    ecr = boto3.client("ecr")
    auth = ecr.get_authorization_token()["authorizationData"][0]
    username, password = base64.b64decode(auth["authorizationToken"]).decode().split(":", 1)
    registry = auth["proxyEndpoint"].removeprefix("https://")
    run("docker", "login", "--username", username, "--password-stdin", registry, input=password)
    out = Path("release")
    out.mkdir(exist_ok=True)
    images = {}
    for name, dockerfile, context in [
        ("trainer", "Dockerfile", "."),
        ("mlflow", "docker/mlflow/Dockerfile", "."),
        ("api", "api/Dockerfile", "."),
        ("ui", "ui-react/Dockerfile", "ui-react"),
    ]:
        repository = project if name == "trainer" else f"{project}-{name}"
        repo = ecr.describe_repositories(repositoryNames=[repository])["repositories"][0]
        if repo["imageTagMutability"] != "IMMUTABLE":
            raise RuntimeError(f"Repositorio {repository} debe ser IMMUTABLE")
        tag = f"sha-{sha}"
        image = f"{registry}/{repository}:{tag}"
        # A retry reuses the published immutable image; it never rebuilds that tag.
        try:
            detail = ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": tag}])[
                "imageDetails"
            ][0]
            image = f"{registry}/{repository}@{detail['imageDigest']}"
            run("docker", "pull", image)
        except ecr.exceptions.ImageNotFoundException:
            args = [
                "docker",
                "build",
                "--build-arg",
                f"GIT_SHA={sha}",
                "--build-arg",
                f"VERSION={tag}",
                "-t",
                image,
                "-f",
                dockerfile,
            ]
            if name == "ui":
                args += ["--build-arg", "UI_BASE_PATH=/app/"]
            run(*args, context)
            # Scan before publication; failures abort the whole release.
            run("trivy", "image", "--exit-code", "1", "--severity", "HIGH,CRITICAL", image)
            run("docker", "push", image)
            detail = ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": tag}])[
                "imageDetails"
            ][0]
            image = f"{registry}/{repository}@{detail['imageDigest']}"
        run("trivy", "image", "--exit-code", "1", "--severity", "HIGH,CRITICAL", image)
        run(
            "trivy",
            "image",
            "--format",
            "cyclonedx",
            "--output",
            str(out / f"{name}.sbom.json"),
            image,
        )
        images[name] = image
    (out / "manifest.json").write_text(
        json.dumps({"commit": sha, "release_images": images}, indent=2) + "\n"
    )
    (out / "release.auto.tfvars.json").write_text(
        json.dumps({"release_images": images}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
```

El escaneo es bloqueante antes de publicar. `release/` y los planes son artefactos privados;
exclúyelos de Git y de los contextos Docker antes del primer build. Conserva el manifest para
rollback: no reconstruyas una imagen histórica a partir de un tag móvil.

#### Preparación incremental de ECR antes de publicar imágenes

📝 **CREAR/COPIAR `tasks/ecr.yml`** con el bloque completo siguiente, antes de agregar su include.

Cuatro imagenes: `trainer` + `mlflow` (training stack) + `api` + `ui`
(App stack, Capa 4.5). Siempre se construye el release completo de un commit limpio. **Ojo con el contexto de build**: `api` usa la **raiz** del repo
(necesita `src/` para des-picklear modelos), `ui` usa la carpeta `ui-react/`; el
resto usa la raiz.

```yaml
version: "3"
tasks:
  build-all:
    desc: "Construir, escanear y publicar las cuatro imágenes por commit"
    cmds:
      - python -m scripts.build_release
      - cp release/release.auto.tfvars.json {{.TF_DIR}}/release.auto.tfvars.json
  build:
    desc: "Compatibilidad: prepara siempre el release completo"
    cmds:
      - task: build-all
  login:
    desc: "El constructor obtiene credenciales temporales de ECR mediante stdin"
    cmds:
      - aws sts get-caller-identity --query Account --output text
  list:
    desc: "Consultar el manifest local generado"
    cmds:
      - python -m json.tool release/manifest.json

```

Cada imagen se publica con un único tag inmutable `sha-<commit completo>`. Terraform consume el digest del manifest. `IMG` y `TAG` no seleccionan releases; usa `ecr:build-all`.

**Enganchar en el raiz** — solo el include; los tags viven en `ecr.yml`:

➕ **AGREGAR dentro de `includes:` en `Taskfile.yml`**. Si es el primer include, escribe primero `includes:` al nivel raíz; conserva los anteriores.

```yaml
  ecr:
    taskfile: ./tasks/ecr.yml
    vars: { PROJECT: '{{.PROJECT}}', REGION: '{{.REGION}}' }
```

✅ **VALIDAR:** ejecuta `task --list`; debe aparecer el namespace recién agregado junto con los anteriores. Esto comprueba el catálogo, no ejecuta sus operaciones.



Las imágenes del manifest son `trainer`, `mlflow`, `api` y `ui`. Trainer, MLflow y API
usan contexto raíz; UI usa `ui-react/` y se construye para `/app/`.

#### 4.4.1 Cómo funciona

El constructor comprueba el commit limpio, reutiliza tags inmutables si ya existen,
escanea las cuatro imágenes y escribe sus digests y SBOM en `release/`. La tarea copia
`release.auto.tfvars.json` al entorno de Terraform. No construyas dentro del paso apply.

#### 4.4.2 Cambiar o restaurar un release

Para un cambio, materializa y revisa los archivos, haz commit y repite `ecr:build-all`.
Para rollback, recupera el manifest aprobado anterior y copia su `release.auto.tfvars.json`
al entorno; ejecuta `infra:plan`, revisa compatibilidad con DB/modelos y ejecuta `infra:apply`.
No reconstruyas el commit antiguo ni cambies solo una etiqueta en tfvars.

#### 4.4.3 Ejecutar

```bash
task ecr:build-all
```

#### Verificacion Ola B

```bash
task ecr:list     # los 4 repos con su tag default: si alguno sale vacio, ese build fallo
```

En ECR, cada repositorio debe mostrar `sha-<commit completo>` y el digest del manifest.
Un scan fallido impide completar el release. Los cuatro SBOM deben existir en `release/`.

#### 4.4.4 Entregar el release a Terraform

`ecr:build-all` ya copia `release/release.auto.tfvars.json` en `infra/envs/prod/`.
Conserva `database_bootstrap_complete=false` durante el primer arranque y continúa con #4.5.

### 4.5 Ola C — apply full (en 4 sub-olas con checkpoint)

**Corré las 4 sub-olas en orden (C1 → C4) y verificá el checkpoint de cada una antes de seguir.**
Total ~15-20 min; lo que más demora es el RDS (~8 min) más el warmup del ALB y las tasks Fargate
(~3 min).

**Por qué no de un saque**: si el módulo 5 de 8 explota en un apply monolítico, te enterás 18 min
después y sin saber dónde. Por capas, el feedback llega en 2-5 min y el error es localizable.

#### 4.5.1 Sub-ola C1 — `network` (red base, ~1-2 min)

```bash
task infra:plan TARGET=module.network
task infra:apply TARGET=module.network
```

> **En consola AWS**: VPC console → Your VPCs → `ml-training-vpc`;
> Subnets → 2 (public + private); NAT Gateways → 1 (state=available);
> Security Groups → 6 (`ml-training-sg-alb`, `-sg-mlflow`, `-sg-batch`,
> `-sg-rds`, `-sg-api`, `-sg-ui`).

#### 4.5.2 Sub-ola C2 — crear servicios detenidos e inicializar sus dependencias

Conserva `database_bootstrap_complete = false`. Configura antes `public_hostname`,
`dns_zone_id`, `operator_cidrs` y el manifest de imágenes de #4.4. El certificado y Cognito
se crean con los bloques de #3.5.94; si aportas identidades externas, completa esas variables.

```bash
task infra:plan
task infra:apply
```

Resultado esperado: RDS disponible, ALB y tareas definidos, servicios con cero réplicas.
Todavía no ejecutes smoke, scheduler.start ni pruebas de servicio. Completa #4.5.2.a y
#4.5.2.b en ese orden. El plan completo reconcilia también los recursos que no dependen
inmediatamente de un módulo; los planes por `TARGET` son solo checkpoints de bootstrap.

### 4.5.2.a Inicializar DB antes de encender servicios

Con el manifest de #4.4 copiado, conserva `database_bootstrap_complete=false` y aplica la
base. Luego aplica la tarea de administración y ejecútala desde la terminal del operador:

```bash
task infra:plan TARGET=aws_ecs_task_definition.db_bootstrap
task infra:apply TARGET=aws_ecs_task_definition.db_bootstrap
python - <<'PY_BOOTSTRAP'
import json, subprocess, boto3

def output(name):
    return json.loads(subprocess.check_output(["terraform", "-chdir=infra/envs/prod", "output", "-json", name], text=True))
ecs = boto3.client("ecs")
cluster = output("ecs_cluster_name")
result = ecs.run_task(cluster=cluster, taskDefinition=output("database_bootstrap_task"),
    launchType="FARGATE", networkConfiguration=output("database_bootstrap_network"), count=1)
if result.get("failures") or len(result.get("tasks", [])) != 1:
    raise SystemExit("No se pudo iniciar el bootstrap")
arn = result["tasks"][0]["taskArn"]
ecs.get_waiter("tasks_stopped").wait(cluster=cluster, tasks=[arn])
observed = ecs.describe_tasks(cluster=cluster, tasks=[arn])
if observed.get("failures") or len(observed.get("tasks", [])) != 1:
    raise SystemExit("No se pudo verificar el bootstrap")
containers = observed["tasks"][0].get("containers", [])
if len(containers) != 1 or containers[0].get("exitCode") != 0:
    raise SystemExit("Bootstrap DB falló: revisar sus logs")
print("OK bootstrap DB", arn)
PY_BOOTSTRAP
```

Resultado: roles separados, TLS y pruebas negativas aprobadas. Ahora fija
`database_bootstrap_complete=true` en tfvars, revisa un plan completo y aplica el plan guardado.
El scheduler arranca los servicios después de esta atestación; si falla el bootstrap, no cambies
la bandera. La identidad de administración no se entrega al trainer ni a los servicios.


Como el scheduler administra `desired_count` y Terraform ignora sus cambios, cambiar la
bandera a true **no sube automáticamente** las réplicas creadas a cero. Arranca solo MLflow
para configurar identidades, manteniendo Batch cerrado y los horarios desactivados:

```bash
CLUSTER=$(terraform -chdir=infra/envs/prod output -raw ecs_cluster_name)
aws ecs update-service --cluster "$CLUSTER" --service mlflow --desired-count 1 \
  --query 'service.serviceName' --output text
aws ecs wait services-stable --cluster "$CLUSTER" --services mlflow
```

### 4.5.2.b Crear las identidades de MLflow

Tras comprobar DB, permite el arranque de MLflow con la bandera del release aprobada.
Los horarios siguen desactivados y la admisión cerrada. Prepara las variables canónicas:

📝 **CREAR/COPIAR `tasks/lib/mlflow_identity.sh`:**

```bash
#!/usr/bin/env bash
mlflow_identity() {
  local role="${1:?Usar admin, reader o promoter}" arn
  case "$role" in admin|reader|promoter) ;; *) return 1 ;; esac
  MLFLOW_TRACKING_URI=$(terraform -chdir=infra/envs/prod output -raw tracking_uri) || return 1
  case "$MLFLOW_TRACKING_URI" in https://*) ;; *) return 1 ;; esac
  arn=$(terraform -chdir=infra/envs/prod output -json mlflow_auth_secret_arns | jq -er --arg r "$role" '.[$r]') || return 1
  MLFLOW_TRACKING_PASSWORD=$(aws secretsmanager get-secret-value --secret-id "$arn" --query SecretString --output text) || return 1
  MLFLOW_TRACKING_USERNAME="$role"
  VARIETIES_ALLOWED=$(terraform -chdir=infra/envs/prod output -raw varieties_allowed) || return 1
  MODEL_REGISTRY_PREFIX=$(terraform -chdir=infra/envs/prod output -raw model_registry_prefix) || return 1
  PROMOTION_LOCK_TABLE=$(terraform -chdir=infra/envs/prod output -raw promotion_lock_table) || return 1
  export MLFLOW_TRACKING_URI MLFLOW_TRACKING_PASSWORD MLFLOW_TRACKING_USERNAME
  export VARIETIES_ALLOWED MODEL_REGISTRY_PREFIX PROMOTION_LOCK_TABLE
}
```

No actives `set -x` mientras cargas identidades. Al terminar, ejecuta
`unset MLFLOW_TRACKING_PASSWORD MLFLOW_TRACKING_USERNAME`. El trainer recibe su identidad
mediante ECS secrets, nunca mediante esta terminal. Después de guardar el script Python siguiente, ejecuta este bloque (no antes):

```bash
source tasks/lib/mlflow_identity.sh
mlflow_identity admin
python -m scripts.bootstrap_mlflow_auth
mlflow_identity reader
```

📝 **CREAR/COPIAR `scripts/bootstrap_mlflow_auth.py`:**

```python
from __future__ import annotations

import json
import os
import subprocess

import boto3
import mlflow
from mlflow.exceptions import MlflowException
from mlflow.server.auth.client import AuthServiceClient

from src import config
from src.utils.model_registry import registered_model_name


def existing_or_create(create, update, **kwargs):
    try:
        return create(**kwargs)
    except MlflowException as exc:
        if exc.error_code != "RESOURCE_ALREADY_EXISTS":
            raise
        return update(**kwargs)


def main():
    uri = os.environ["MLFLOW_TRACKING_URI"]
    if not uri.startswith("https://"):
        raise ValueError("La administración remota requiere HTTPS")
    arns = json.loads(
        subprocess.check_output(
            ["terraform", "-chdir=infra/envs/prod", "output", "-json", "mlflow_auth_secret_arns"],
            text=True,
        )
    )
    sm = boto3.client("secretsmanager")
    passwords = {
        role: sm.get_secret_value(SecretId=arns[role])["SecretString"]
        for role in ["admin", "trainer", "reader", "promoter"]
    }
    os.environ["MLFLOW_TRACKING_USERNAME"] = "admin"
    os.environ["MLFLOW_TRACKING_PASSWORD"] = passwords["admin"]
    mlflow.set_tracking_uri(uri)
    auth, client = AuthServiceClient(uri), mlflow.MlflowClient()
    for role in ["trainer", "reader", "promoter"]:
        existing_or_create(
            auth.create_user, auth.update_user_password, username=role, password=passwords[role]
        )
    varieties = [v.strip().upper() for v in os.environ["VARIETIES_ALLOWED"].split(",") if v.strip()]
    if not varieties:
        raise ValueError("Configura al menos una variedad autorizada")
    for variety in varieties:
        exp_name = config.MLFLOW_EXPERIMENT_PREFIX + variety
        exp = client.get_experiment_by_name(exp_name)
        exp_id = exp.experiment_id if exp else client.create_experiment(exp_name)
        for role, permission in [("trainer", "EDIT"), ("reader", "READ"), ("promoter", "READ")]:
            existing_or_create(
                auth.create_experiment_permission,
                auth.update_experiment_permission,
                experiment_id=exp_id,
                username=role,
                permission=permission,
            )
        model = registered_model_name(variety)
        try:
            client.create_registered_model(model)
        except MlflowException as exc:
            if exc.error_code != "RESOURCE_ALREADY_EXISTS":
                raise
        for role, permission in [("trainer", "READ"), ("reader", "READ"), ("promoter", "MANAGE")]:
            existing_or_create(
                auth.create_registered_model_permission,
                auth.update_registered_model_permission,
                name=model,
                username=role,
                permission=permission,
            )
    name = "approved-candidates"
    exp = client.get_experiment_by_name(name)
    exp_id = exp.experiment_id if exp else client.create_experiment(name)
    for role, permission in [
        ("trainer", "NO_PERMISSIONS"),
        ("reader", "READ"),
        ("promoter", "EDIT"),
    ]:
        existing_or_create(
            auth.create_experiment_permission,
            auth.update_experiment_permission,
            experiment_id=exp_id,
            username=role,
            permission=permission,
        )
    print("Identidades y permisos configurados; ejecutar las pruebas negativas antes de promover")


if __name__ == "__main__":
    main()
```

✅ **Checkpoint de autenticación antes de abrir admisión:**

- Sin credenciales, la API de MLflow devuelve 401; con `reader`, puede leer modelos pero no
  escribir runs, versiones ni aliases. Con `trainer`, puede escribir en los experimentos de
  variedades, pero la creación de versiones y cambio de alias de un modelo canónico deben dar 403.
- `trainer` no puede leer/escribir `approved-candidates`. `promoter` puede congelar y validar.
  Prueba cada denegación con una versión de prueba existente; un 404 no demuestra autorización.
- UI/API pasan por Cognito: sin sesión no devuelven datos, una sesión vencida obliga a renovar
  autenticación y el logout invalida la sesión. Crea al operador autorizado en el user pool,
  completa MFA y prueba el recorrido en el navegador antes de #4.6.
- Desde Batch/API no se puede conectar directamente a `mlflow.<project>.local:5000`; su URI
  es HTTPS y la validación de certificado permanece habilitada. Los secretos solo van a los
  roles definidos; registra las pruebas de IAM y de aplicación como evidencias distintas.

Crea el usuario humano de Cognito, si elegiste el pool gestionado por esta guía:

```bash
export OPERATOR_EMAIL="tu-correo@tu-dominio.example"
aws cognito-idp admin-create-user \
  --user-pool-id "$(terraform -chdir=infra/envs/prod output -raw operator_user_pool_id)" \
  --username "$OPERATOR_EMAIL" \
  --user-attributes "Name=email,Value=$OPERATOR_EMAIL" "Name=email_verified,Value=true" \
  --desired-delivery-mediums EMAIL
```

Usa tu correo real; la invitación llega por email. Abre la URL HTTPS `/app/`, cambia la
clave temporal y configura TOTP. Si el pool es externo, el administrador de ese pool da
el alta. No pases al smoke hasta verificar login y las denegaciones indicadas arriba.
`work_schedule_enabled` permanece false; después del smoke podrás activarlo con plan/apply.

Con estos resultados usa `task ops:up`: el scheduler verifica servicios y abre admisión. No
borres ni edites directamente registros de control para sortear una prueba que falló.

#### 4.5.3 Sub-ola C3 — `batch` + `lambdas` (compute + orquestacion, ~3 min)

> **Nota de dependencias**: `module.lambdas` referencia `module.monitoring.sns_topic_arn` para el notifier. Al usar `terraform apply -target=module.lambdas`, Terraform arrastra `module.monitoring` automaticamente — asi que aunque el orden documentado es C3 (batch + lambdas) antes que C4 (monitoring), en la practica `monitoring` se crea durante C3 como dependencia transitiva. C4 entonces es no-op para `monitoring`.

```bash
task infra:plan TARGET=module.batch
task infra:apply TARGET=module.batch
task infra:plan TARGET=module.lambdas
task infra:apply TARGET=module.lambdas
```

> **En consola AWS**: Batch → Job queues (2: spot + ondemand, ambos
> VALID); Compute environments (2: ml-training-ce-spot, -ondemand);
> Job definitions → `ml-training-trainer`; Lambda → Functions (2:
> dispatcher + notifier).

#### 4.5.4 Sub-ola C4 — `monitoring` + `scheduler` + `cicd` (~2 min)

```bash
task infra:plan TARGET=module.monitoring
task infra:apply TARGET=module.monitoring
task infra:plan TARGET=module.scheduler
task infra:apply TARGET=module.scheduler
task infra:plan TARGET=module.cicd
task infra:apply TARGET=module.cicd
```

> **En consola AWS**: SNS → Topics → `ml-training-alerts`; CloudWatch
> → Alarms (**N + 2** donde N = `length(var.varieties)`: batch-failed +
> mape-<variety> × N + alb-5xx; el conteo escala automatico si agregas
> o quitas variedades); EventBridge → Rules (4: start, stop, rds-keepstop,
> batch-failed); Lambda → `ml-training-scheduler`.
>
> **IAM → Roles `gha-deploy` / `gha-train`: solo con `enable_cicd = true`.** Con el
> default (`false`, #3.2.3) `module.cicd` tiene `count = 0`, así que el
> `task infra:apply TARGET=module.cicd` de arriba es un **no-op esperado** y esos roles
> no existen todavía. Se crean cuando corras `bootstrap-oidc.sh` (#2.5), pongas
> `enable_cicd = true` en `terraform.tfvars` y re-apliques — que es el prerrequisito
> de la Parte 6.

#### 4.5.5 Apply full alternativo (cuando ya pasaste por C1-C4 una vez)

**No uses esto en el primer stand-up.** Es para re-deploys posteriores, cuando ya sabés que todo
existe y solo cambiaste algo menor:

```bash
task infra:plan
task infra:apply
```

#### Recovery comun durante Ola C

| Sintoma | Causa probable | Fix |
|---|---|---|
| `RDSCreate` cuelga 15+ min | Subnet group sin AZs distintas o no hay capacity en la AZ | Re-apply (idempotente); si persiste, reduce a 1 AZ en module.network |
| `aws_ecs_service.mlflow: timeout waiting for steady state` | La imagen MLflow no esta en ECR o el comando rompe en startup | Re-corre 4.4.3; revisa `aws logs tail /ecs/ml-training/mlflow --follow` |
| `aws_lambda_function: source_code_hash mismatch` | Editaste el .py pero no re-zip-eo | `terraform apply` lo detecta y re-zipea (idempotente) |
| `permission denied: iam:CreateRole` | Tu profile AWS no tiene IAM permissions | `aws sts get-caller-identity` y revisa que sea admin/role-with-IAM |
| State lock acquire timeout | Otro `terraform apply` corriendo / state lock huerfano | `terraform force-unlock <LOCK_ID>` (mostrado en el error) |

#### Verificación Ola C

```bash
task ops:status
task infra:urls
source tasks/lib/mlflow_identity.sh
mlflow_identity reader
python - <<'PY_READY'
import mlflow
print("MLflow accesible con reader; experimentos:", len(mlflow.MlflowClient().search_experiments()))
PY_READY
```

Abre la URL HTTPS `/app/` y `/docs` en el navegador, completa Cognito y consulta
`/api/health` con la sesión autenticada. Sin modelos aprobados puede reportar degraded:
no es un permiso para omitir #7. Comprueba también una solicitud sin sesión: API/UI debe
redirigir a autenticación o denegar, y las operaciones de MLflow deben rechazar anónimos.
Conserva sus códigos HTTP. Los health checks internos de contenedor/ALB usan HTTP privado;
no son instrucciones de acceso del operador.

### 4.6 Smoke test — entrenar 1 variedad end-to-end

<a id="tasks-batch-incremental"></a>

#### Preparación incremental de Batch antes del smoke

📝 **CREAR/COPIAR `tasks/batch.yml`** con el bloque completo siguiente, antes de agregar su include.

```yaml
version: "3"

vars:
  DISPATCHER_FN: '{{.DISPATCHER_FN | default (printf "%s-dispatcher" .PROJECT)}}'
  JOBDEF:        '{{.JOBDEF        | default (printf "%s-trainer" .PROJECT)}}'
  WAIT:          '{{.WAIT          | default "false"}}'
  LOG_GROUP:     '{{.LOG_GROUP     | default (printf "/aws/batch/%s" .PROJECT)}}'

tasks:

  train:
    desc: "Entrena en Batch (background). Vars: VARIETIES=POP[,VENTURA|all] (REQ), TUNING, PARALLEL=N (variedades a la vez), WAIT=true para bloquear"
    vars:
      TUNING: '{{.TUNING | default "prod_xl"}}'
    requires:
      vars: [VARIETIES]
    cmds:
      - |
        set -e
        source tasks/lib/batch_wait.sh
        PAYLOAD=$(build_train_payload "{{.VARIETIES}}" "{{.TUNING}}" "{{.PARALLEL | default 1}}")
        dispatch_job "{{.JOBDEF}}" "{{.REGION}}" "{{.DISPATCHER_FN}}" "$PAYLOAD" \
          "train {{.VARIETIES}} tuning={{.TUNING}} parallel={{.PARALLEL | default 1}}" "{{.WAIT}}"

  eda:
    desc: "EDA exploratorio en Batch (opcional, standalone, on-demand). Vars: VARIETIES=POP[,VENTURA] (REQ), WAIT"
    requires:
      vars: [VARIETIES]
    cmds:
      - |
        set -e
        source tasks/lib/batch_wait.sh
        PAYLOAD=$(build_eda_payload "{{.VARIETIES}}")
        dispatch_job "{{.JOBDEF}}" "{{.REGION}}" "{{.DISPATCHER_FN}}" "$PAYLOAD" \
          "eda {{.VARIETIES}}" "{{.WAIT}}"

  smoke:
    desc: "Sanity check end-to-end (~1 min). Equivalente a train VARIETIES=POP TUNING=smoke"
    cmds:
      - task: train
        vars: { VARIETIES: POP, TUNING: smoke, WAIT: "true" }

  watch:
    desc: "Seguir un job hasta SUCCEEDED/FAILED. Vars: JOB_ID (default: ultimo submiteado)"
    silent: true
    cmds:
      - |
        source tasks/lib/batch_wait.sh
        JOB_ID=$(batch_need_job "{{.JOB_ID}}") || exit 0
        follow_job "$JOB_ID" "watch"   # nunca rompe la terminal (exit 0 aun en FAILED)

  logs:
    desc: "Tail de logs (CloudWatch) de un job. Vars: JOB_ID (default: ultimo), FOLLOW=true para vivo"
    silent: true
    cmds:
      - |
        source tasks/lib/batch_wait.sh
        JOB_ID=$(batch_need_job "{{.JOB_ID}}") || exit 0
        tail_job_logs "$JOB_ID" "{{.LOG_GROUP}}" "{{.FOLLOW | default "false"}}"

  status:
    desc: "Jobs activos (SUBMITTED/PENDING/RUNNABLE/STARTING/RUNNING) en ambas queues"
    silent: true
    cmds:
      - |
        source tasks/lib/batch_wait.sh
        for queue in "{{.QUEUE_SPOT}}" "{{.QUEUE_OD}}"; do
          echo "=== $queue ==="
          for s in $BATCH_ACTIVE_STATES; do
            aws batch list-jobs --job-queue "$queue" --job-status $s \
              --query 'jobSummaryList[].[jobId,jobName,status,createdAt]' --output table 2>/dev/null || true
          done
          echo ""
        done

  cancel:
    desc: "Terminar un job. Vars: JOB_ID (default: ultimo submiteado), REASON=<texto>"
    silent: true
    cmds:
      - |
        source tasks/lib/batch_wait.sh
        JOB_ID=$(batch_need_job "{{.JOB_ID}}") || exit 0
        aws batch terminate-job --job-id "$JOB_ID" \
          --reason "{{.REASON | default "cancelled via task"}}" \
          && echo ">>> terminate enviado a job=$JOB_ID"
```

**Enganchar en el raiz** — los nombres de las dos queues los fija `module.batch` (#3.7.3):

➕ **AGREGAR dentro de `includes:` en `Taskfile.yml`**. Si es el primer include, escribe primero `includes:` al nivel raíz; conserva los anteriores.

```yaml
  batch:
    taskfile: ./tasks/batch.yml
    vars: { PROJECT: '{{.PROJECT}}', REGION: '{{.REGION}}', QUEUE_SPOT: '{{.QUEUE_SPOT}}', QUEUE_OD: '{{.QUEUE_OD}}' }
```

Las variables `QUEUE_*` ya se agregaron en #4.1.6 para el drenaje; reutilízalas sin duplicarlas.

✅ **VALIDAR:** ejecuta `task --list`; debe aparecer el namespace recién agregado junto con los anteriores. Esto comprueba el catálogo, no ejecuta sus operaciones.

Una sola via de submit (el Lambda dispatcher) — valida que la variety exista en `data/training/DB-HISTORICA.xlsx` antes de encolar y maneja hydrate desde S3. No envíes jobs por fuera del dispatcher: eludirías el control de admisión y la deduplicación.



> [!IMPORTANT]
> **Gate de salida del Tramo II.** Si pasa, avanzás a las Partes 5-7. Si falla, **no parches
> workarounds**: volvé a los checkpoints de #4.5. Cuesta centavos (~10 min de Spot `c6i.xlarge`).

Un solo comando ejercita la cadena entera: dispatcher valida el payload → Batch encola → Spot
arranca el container → el trainer hidrata la data de S3 → logs a CloudWatch → MLflow registra el run
→ artifacts a S3 → reporte visible en la UI. (La métrica MAPE a CloudWatch recién existe tras la
Parte 5; acá no se valida.)

#### 4.6.1 Como funciona la task `batch:smoke`

`batch:smoke` es un atajo a `batch:train VARIETIES=POP TUNING=smoke`. El path:

0. **Preflight del dispatcher:** describe el ARN y revisión aprobados y exige una imagen por digest. La comprobación local no busca una revisión alternativa.
1. **Lambda invoke** al `ml-training-dispatcher` con payload `{varieties:"POP", tuning:"smoke"}`.
2. El dispatcher valida variety + S3 key, llama `aws batch submit-job` con `S3_DATA_KEY` como env override, y devuelve el `jobId`. (El hydrate real ocurre dentro del trainer en `main.py::_hydrate_data_from_s3`.)
3. **Polling** via `aws batch describe-jobs` cada 30s hasta que `status` sea `SUCCEEDED` (exit 0) o `FAILED` (exit 1). Funcion `wait_job` en `tasks/lib/batch_wait.sh`.

Una sola via de submit (el dispatcher) — el dev local con `task batch:train` y el CI con `task batch:train` ejecutan IDENTICO el camino.

#### 4.6.2 Ejecutar

```bash
task batch:smoke
```

Tiempo total esperado: **10-15 min** desde invoke hasta `SUCCEEDED`.
Breakdown:
- Lambda invoke + submit: <5 s
- EC2 Spot provisioning: 2-5 min
- Container pull (primera vez ~3 GB): 3-5 min (cached despues)
- Trainer ejecucion `--tuning smoke`: 2-4 min (smoke = 5 iter Optuna)
- S3 sync + container shutdown: ~30 s

#### 4.6.3 Verificacion post-smoke

```bash
source tasks/lib/mlflow_identity.sh
mlflow_identity reader
python - <<'PY_RUNS'
import mlflow
client = mlflow.MlflowClient()
exp = client.get_experiment_by_name('POP')
if exp is None:
    raise SystemExit('Falta experimento POP')
for run in client.search_runs([exp.experiment_id], max_results=5, order_by=['start_time DESC']):
    print(run.info.run_id, run.info.status, run.data.tags.get('training_invocation_id'), run.data.tags.get('image_digest'))
PY_RUNS
```

El listado es diagnóstico. Para aprobar smoke, el run debe estar FINISHED y su `training_invocation_id` debe coincidir con el request_key del job SUCCEEDED. Comprueba que puedes descargar sus artifacts con reader; no elijas un run anterior solo por ser el más reciente.
El (4) exige ademas que el smoke haya **registrado** el modelo: con
`--tuning smoke` no registra (invariante #2), asi que ahi devuelve 503 — esperado.

> **Gotcha #4.6**: si el job queda en `RUNNABLE` eternamente → #8.3.1 (típicamente Spot bid bajo, sin capacity en la AZ del CE, o role Batch sin `ec2:RunInstances`). Tiempo: ~8 min (spin-up Spot + pull 3 GB + Optuna 5 iter).

> **Imagen ausente:** verifica el digest del manifest y el ARN/revisión exactos de la Lambda. No selecciones la última revisión ACTIVE ni construyas una etiqueta distinta para esquivar el error.

#### 4.6.4 Agregar atajos después de completar el recorrido

Los módulos `infra`, `ops`, `ecr` y `batch` ya están creados e incluidos. Ahora agrega los atajos que reúnen el recorrido comprobado; conserva las tareas locales.

Los includes se incorporaron en #4.1.3, #4.1.6, #4.4 y #4.6. El namespace `local:` es opcional para buckets sandbox; no es una dependencia del despliegue productivo. Falta la ultima capa: los **atajos de runbook** que
encadenan namespaces, `data:upload` (#4.1.8.2) y el menu `default` (#4.1.8.1).

**Nada del Tramo I se borra.** Los dos atajos que chocarian con una clave local van
namespaced (**`prod:status`**, **`prod:urls`**): el `status` de docker compose y el de
Terraform son distintos y se usan el mismo dia. La unica clave que cambia es `default`.

> **SUFFIX lazy** — Task evalua las vars `sh:` del `vars:` raiz en **cada** invocacion,
> incluso `task --list`. Poner ahi el sufijo de Account ID exigiria credenciales AWS para
> listar tasks, asi que se computa por-tarea, dentro de `destroy` y `nuke`.

Vars que agrega esta capa — el inventario que vacia `destroy`, en un solo lugar:

➕ **AGREGAR dentro del `vars:` existente de `Taskfile.yml`:**

```yaml
  S3_BUCKETS: "data artifacts"
  ECR_REPOS: '{{.PROJECT}} {{.PROJECT}}-mlflow {{.PROJECT}}-api {{.PROJECT}}-ui'
```

➕ **AGREGAR estas tareas al final del `tasks:` existente de `Taskfile.yml`**, después de completar #4.6:

```yaml
  # ── AWS · atajos high-level (encadenan infra:/ecr:/batch:/ops:) ───────────

  deploy:
    desc: "Preparar release y plan completo después del bootstrap; revisar y ejecutar infra:apply"
    cmds:
      - task: ecr:build-all
      - task: infra:plan

  smoke:
    desc: "Probar la infraestructura ya aplicada, sin desplegar ni promover"
    cmds:
      - task: ops:up
      - task: batch:smoke

  wake:
    desc: "AWS: encender stack (idempotente)"
    cmds:
      - task: ops:up

  sleep:
    desc: "AWS: apagar stack (pausa corta 1-2 noches; para idle largo usar teardown)"
    cmds:
      - task: ops:down

  prod:status:
    desc: "AWS: outputs de Terraform + estado del cluster + URLs publicas"
    cmds:
      - 'echo "=== Terraform outputs ==="'
      - task: infra:output
      - 'echo ""'
      - 'echo "=== Cluster ==="'
      - task: ops:status
      - task: infra:urls

  prod:urls:
    desc: "AWS: imprime las URLs publicas de produccion (derivadas del ALB)"
    cmds:
      - task: infra:urls

  backups:
    desc: "AWS: lista los backups del RDS que pueden consumir deploy/rebuild"
    cmds:
      - task: ops:backups

  teardown:
    desc: "AWS: pausa con backup y mantenimiento; conserva identidad, red y almacenamiento"
    cmds:
      - task: ops:teardown

  rebuild:
    desc: "AWS: volver de pausa con backup y verificar servicios"
    cmds:
      - task: ops:rebuild

  destroy:
    desc: "Retiro definitivo: preparar plan de destrucción para revisión (#8.7)"
    cmds:
      - terraform -chdir={{.TF_DIR}} plan -destroy -out=retirement.tfplan

  nuke:
    desc: "Retiro definitivo: seguir #8.7; nunca borrar el state automáticamente"
    cmds:
      - 'echo "Revisar #8.7: preservar evidencias, respaldos y state; no hay purga automática"'
      - exit 1

```

##### 4.6.4.1 Expandir el `default` (menu unico local + AWS)

♻️ **REEMPLAZAR únicamente `tasks.default` en `Taskfile.yml`**, después de incorporar los atajos anteriores. Conserva todas las demás tareas.

El `default` mínimo de local #4.6.1.1 lista las tareas disponibles. Aquí se reemplaza solo esa tarea por un menú de referencia local y AWS, ordenado por
ciclo de vida (bootstrap / primer stand-up / dia a dia / semanal-limpieza), para que `task`
sin args siga siendo el unico comando que hay que recordar:

```yaml
  default:
    desc: "Menu: quickstart local (4 comandos) + ciclo AWS. Catalogo completo: task --list"
    silent: true
    cmds:
      # Menu curado para alguien que llega nuevo: primero la secuencia exacta que
      # lleva de un clone a un modelo entrenado, despues la referencia. El
      # catalogo completo y exacto vive en `task --list`.
      - |
        cat <<'EOF'

          ml_training · pronostico de productividad de cosecha (KG/JR_H) por variedad
          Entrena XGBoost + LightGBM por variedad y elige un campeon por variedad.

          ── PRIMERA VEZ · corre estos 4 comandos EN ORDEN (~15 min) ───────────────
            1  task setup                             .env + bucket S3 (una sola vez)
            2  task build                             imagenes + stack arriba (~5 min)
            3  task data:split                        genera el Excel de entrenamiento
            4  task local:smoke                       entrenamiento + verificación del intento
            5  abri http://localhost:3000             UI; smoke no registra modelos

            Cada comando termina en OK o te dice exactamente que falta. Antes del
            paso 1 necesitas: Docker corriendo, `aws configure` hecho y el archivo
            data/BD_HISTORICO_ACUMULADO.xlsx (`task setup` verifica los tres).

          ── DIA A DIA ────────────────────────────────────────────────────────────
            task up                   levanta el stack (sin rebuild)
            task down                 lo apaga (Postgres conserva sus datos)
            task build                rebuild: solo si cambiaste codigo o Dockerfile
            task eda VARIETIES=POP    opcional: calidad de datos, sin entrenar
            task lint                 ruff sobre src/ main.py scripts/ api/

          ── ENTRENAR · task train VARIETIES=<var> TUNING=<perfil> ────────────────
            TUNING=smoke   ~1 min    prueba de humo; NO registra modelo
            TUNING=dev     ~30 min   perfil de trabajo local · DEFAULT si omitis TUNING
            smoke y dev son los dos perfiles que corren en una laptop.
            VARIETIES=POP (default) | POP,VENTURA | all
            PARALLEL=3   variedades en paralelo — nunca mas que tus vCPU
            SEED=42      semilla de reproducibilidad

          ── VER COMO VA ──────────────────────────────────────────────────────────
            task status   que servicio corre + URLs + como leer los logs
            task urls     solo las URLs (UI, API, MLflow)
            task --list   catalogo completo de tareas

          ══ AWS / PRODUCCION ═════════════════════════════════════════════════════
            Requiere infra/ pegado desde docs/02-produccion-aws.md (Partes 2 y 3)
            y `source scripts/prod.env` en cada terminal nueva.

          ── BOOTSTRAP · una vez por cuenta+region ────────────────────────────────
            task infra:bootstrap        backend tfstate en S3
            task infra:bootstrap-oidc   rol IAM para GitHub Actions

          ── PRIMER STAND-UP · seguir #4.2–#4.6 ──────────────────────────────────
            plan storage -> revisar -> apply -> subir datos -> build release
            plan completo -> revisar -> apply con servicios a cero
            bootstrap DB -> habilitar bandera -> arrancar MLflow
            bootstrap identidades -> verificar auth -> ops:up -> batch:smoke
            Cada apply consume su plan guardado. Ver comandos exactos en #4.

          ── DIA A DIA EN AWS ─────────────────────────────────────────────────────
            task deploy             prepara release + plan; luego revisar y task infra:apply
            task smoke              prueba la infraestructura ya aplicada
            task prod:status        estado y URLs HTTPS
            task wake / task sleep  arranque / drain verificados
            task batch:train VARIETIES=POP TUNING=prod
            task batch:watch / task batch:logs FOLLOW=true
            Promocion: identidad promoter + version explicita + revision (#7)

          ── PAUSA Y RECUPERACION · despues de #8.0 ────────────────────────────────
            task teardown   mantenimiento + backup + pausa; conserva recursos
            task rebuild    vuelve de la pausa y verifica arranque
            task backups    lista snapshots (no certifica restore)
            task destroy    prepara plan de retiro; revisar #8.7

        EOF
```

> **Por que ordenado por ciclo de vida** — "primer stand-up" repite la secuencia numerada de
> #4.1.10, asi que `task` muestra que ejecutar y en que orden; los atajos van al pie como resumen.

##### 4.6.4.2 `data:upload` — paridad del hydrate con Batch

En AWS Batch el trainer no ve tu disco: `main.py::_hydrate_data_from_s3` baja el
Excel acumulado desde `s3://$S3_DATA_BUCKET/$S3_DATA_KEY` al arrancar
(contrato `s3_hydrate`, [`01-local.md` #4.13](01-local.md)). Esta task sube ese
Excel para que el mismo camino funcione desde la laptop — útil para reproducir
un fallo de Batch localmente antes de encolar un job.

**Por qué no está en el Taskfile local**: en local `train` lee `./data` por
bind-mount y el hydrate está apagado (sin `S3_DATA_BUCKET` en `.env`), así que
la task no haría nada. Es código de paridad con producción, y por eso se pega
acá. Va junto a `data:split`, para que `task --list` las muestre agrupadas.

```yaml
  data:upload:
    desc: "Sube el Excel acumulado a s3://$S3_DATA_BUCKET/$S3_DATA_KEY. Habilita el hydrate S3 en local, igual que en Batch."
    cmds:
      # main.py::_hydrate_data_from_s3 baja este Excel al boot solo si
      # S3_DATA_BUCKET+S3_DATA_KEY estan en .env; sin el objeto en S3 -> 404.
      - |
        : "${S3_DATA_BUCKET:?S3_DATA_BUCKET no esta en .env -> hydrate S3 desactivado; nada que subir (train leeria ./data)}"
        KEY="${S3_DATA_KEY:-BD_HISTORICO_ACUMULADO.xlsx}"
        if [ ! -f data/BD_HISTORICO_ACUMULADO.xlsx ]; then
          echo "ERROR: data/BD_HISTORICO_ACUMULADO.xlsx no existe localmente."
          exit 1
        fi
        aws s3 cp data/BD_HISTORICO_ACUMULADO.xlsx "s3://${S3_DATA_BUCKET}/${KEY}" --region "{{.REGION}}"
```

> El bucket `data` lo crea `task local:ensure-buckets` ([`01-local.md` #4.6.2](01-local.md))
> en la cuenta sandbox, y el módulo `storage` de Terraform en la productiva.
> `task setup` **no** lo crea: en local solo hace falta el de artifacts.


### 4.7 Confirmar suscripcion SNS

**Andá a tu mail y clickeá "Confirm subscription".** SNS lo mandó al crear la suscripción (#3.8) y
hasta que lo confirmes **no recibís ninguna alerta**. Verificá con:

```bash
export TOPIC_ARN="$(task infra:output-raw NAME=sns_topic_arn)"

aws sns list-subscriptions-by-topic \
    --topic-arn "${TOPIC_ARN}" \
    --query 'Subscriptions[].[Endpoint,SubscriptionArn]' --output table
```

Mientras diga `PendingConfirmation`, la suscripción no está activa. Una vez confirmada, probá que
llega:

```bash
aws sns publish \
    --topic-arn "${TOPIC_ARN}" \
    --subject "TEST: ml-training alerts" \
    --message "Si recibis este mail, la suscripcion esta OK."
```

> **Gotcha #4.7**: el email de confirmación SNS puede caer en spam (remitente `no-reply@sns.amazonaws.com`). Si tampoco está ahí, re-disparar con `terraform apply -replace=module.monitoring.aws_sns_topic_subscription.email`. Validar luego con `aws sns list-subscriptions-by-topic --topic-arn "${TOPIC_ARN}"` (debe mostrar `SubscriptionArn` con ARN real, no `PendingConfirmation`).

### 4.8 Catalogo de tasks operativas

Las implementaciones viven en `tasks/*.yml` (definidas en sección 4.1.3-4.1.8). Esta seccion es referencia de uso.

#### 4.8.1 Re-entrenar (`task batch:train`)

Submit via Lambda dispatcher (valida variety + S3 key) y **fire-and-forget por defecto**: el job corre en AWS Batch, así que cerrar la terminal o apagar la máquina no lo detiene. Las varias variedades van en **un solo job** (el dispatcher las une en un `--varieties POP,JUPITER`). El hydrate de S3 corre dentro del trainer (`main.py::_hydrate_data_from_s3`), no en el dispatcher.

```bash
task batch:train VARIETIES=POP
task batch:train VARIETIES=POP,JUPITER
task batch:train VARIETIES=all
task batch:train VARIETIES=POP TUNING=prod_xl
task batch:train VARIETIES=POP WAIT=true
```

Ver el estado de un entrenamiento (watch/logs/cancel se defaultean al último job submiteado, persistido en `.batch-last-job`):

```bash
task batch:watch
task batch:logs
task batch:status
task batch:cancel
```

#### 4.8.1.1 EDA exploratorio on-demand (`task batch:eda`)

El EDA es una necesidad **aparte y opcional** del entrenamiento: lo corres cuando querés inspeccionar la calidad/drift de los datos de una variedad, tantas veces como haga falta. No forma parte del pipeline de `batch:train` — es standalone y repetible.

Mismo camino que `batch:train` (dispatcher → Batch → hydrate de S3), pero el dispatcher recibe `mode=eda` y arma `command=["--eda", "--varieties", ...]`. El trainer, con `--eda`, corre `src.diagnostics.eda.run_eda` por variedad en vez de entrenar y sincroniza los HTML a S3 — quedan como artifact `eda/` del run (`run_type=eda`) en la MLflow UI y en `s3://<artifacts>/reports/`.

```bash
task batch:eda VARIETIES=POP
task batch:eda VARIETIES=POP,JUPITER
task batch:eda VARIETIES=POP WAIT=true
```

> **Equivalente local**: `task eda VARIETIES=POP` (corre el mismo `run_eda` en docker compose contra la data local). El de Batch es para correrlo contra la data ya hidratada en S3, sin levantar el stack local.

> **Nota**: el `mode` lo agrega el dispatcher (`infra/lambdas/dispatcher.py`); si cambiás esa Lambda, redeployá con `task infra:apply TARGET=module.lambdas` para que el código nuevo quede activo.

#### 4.8.2 Lifecycle del cluster

```bash
task wake
task sleep
task ops:down COOLDOWN=600

task prod:status
task ops:status
task teardown
task rebuild
```

`ops:up` verifica el arranque a través del scheduler. `ops:down` cierra admisión, drena trabajos y detiene RDS; conserva ALB y NAT. No libera red ni destruye recursos automáticamente.

#### 4.8.3 Destroy total

```bash
task destroy
task nuke
```

#### 4.8.4 Resumen

| Operacion      | Comando                        |
|----------------|--------------------------------|
| Build todo     | `task deploy`                  |
| Smoke E2E      | `task smoke`                   |
| Encender       | `task wake`                    |
| Apagar         | `task sleep`                   |
| Estado         | `task prod:status`             |
| Teardown       | `task teardown`                |
| Rebuild        | `task rebuild`                 |
| Destroy / Nuke | `task destroy` / `task nuke`   |

`task --list` muestra el catalogo completo (`infra:*`, `ecr:*`, `batch:*`, `ops:*`).

---

> **Cierre Parte 4.** Infra arriba (ALB 200), smoke POP OK, SNS email
> confirmado. **Próximos pasos**: #5 (patch MAPE→CloudWatch) → #6 (3 workflows
> GHA) → #7 (promotion gate) → #8-12 (runbook/costos/hardening/troubleshooting).

---



## Parte 5 — Patch del trainer (emitir MAPE a CloudWatch)

### 5.0 Protocolo de evaluación reproducible: no cambiarlo después de ver el ganador

Conserva la implementación y los resultados ya corregidos del proyecto. Este paso añade el
contrato de aceptación; no cambia imputadores, lags, familias de modelos ni hiperparámetros.

**Orden de trabajo obligatorio:**

1. Congela VersionId y SHA-256 del dataset, selección de filas, fechas de corte, unidad,
   familias de features y presupuesto de búsqueda antes del experimento confirmatorio.
2. Separa el bloque temporal futuro que se utilizará una sola vez para confirmar la decisión.
   Si ya exploraste ese bloque para elegir features, se convierte en validación de desarrollo;
   necesitas otro período no usado para confirmar la selección.
3. Dentro del desarrollo, el outer temporal estima generalización y el inner temporal ajusta
   Optuna. Imputación, lags, outliers y selección de features se ajustan en el fold de training.
   Early stopping tampoco observa el outer test. Usa gap cuando ventanas, horizontes o demora
   de etiquetas puedan cruzar la frontera; justifica su longitud con el proceso de datos.
4. Compara candidato y baseline en las mismas observaciones, cortes y unidades. Conserva
   predicciones OOF, identidad de fila y fold; no compares métricas agregadas de datasets distintos.
5. Compara con el incumbent solo con procedencia compatible. Si no es compatible, evalúa ambos
   modelos en un nuevo conjunto común antes de decidir, sin modificar el gate para que pasen.
6. Registra también fallos y trials interrumpidos. Seed, librerías, plataforma, configuración y
   presupuesto hacen una corrida rastreable; no garantizan igualdad bit a bit entre máquinas.
7. Refita solo después de seleccionar el procedimiento. El modelo refitado no produce una nueva
   métrica independiente al predecir las mismas filas usadas para ajustarlo.

| Evidencia | Interpretación correcta | Condición de rechazo |
|---|---|---|
| MAE y WAPE | Error en unidad de negocio y ponderación agregada; WAPE requiere denominador no nulo | Métrica no finita o cambio de unidad |
| MAPE | Porcentaje con regla de denominador mínimo declarada | Comparar MAPE con políticas de ceros distintas |
| R² | Capacidad explicativa; puede ser negativo | Promover por MAPE sin revisar deterioro de R² |
| Baseline skill | Mejora contra un baseline temporal calculado con información pasada | Baseline calculado usando test o signo interpretado al revés |
| Folds temporales | Estabilidad entre períodos, no solo promedio | Fold omitido o evidencia temporal ausente |
| Slices | Variedad, fundo, formato, temporada y volumen | Ocultar un segmento material detrás del promedio |
| Intervalos | Cobertura y anchura sobre datos no usados para calibrarlos | Bandas in-sample o cobertura sin tamaño muestral |
| Intervalo de mejora | Remuestreo por bloques temporales/unidades dependientes cuando corresponda | Bootstrap iid aplicado a filas dependientes sin justificación |

Una mejora exploratoria es una hipótesis. Si probaste múltiples familias sobre los mismos
folds, nested tuning no elimina el sesgo de esa selección externa. Mantén la distinción entre
experimento diagnóstico, selección y confirmación; no renombres un diagnóstico como holdout.

### 5.0.1 Registrar la política efectiva sin duplicar umbrales

▶️ **EJECUTAR — entorno Python del release, antes del entrenamiento confirmatorio:**

```bash
python - <<'PY_POLICY'
import json
from src import config as c
names = [
    "CHAMPION_MAX_MAPE", "CHAMPION_MAX_GAP", "CHAMPION_MAX_GAP_REL",
    "CHAMPION_MIN_BASELINE_SKILL", "CHAMPION_MAX_TEMPORAL_MAPE",
    "CHAMPION_MIN_TEMPORAL_BASELINE_SKILL", "MIN_TEMPORAL_FOLDS",
    "PROMOTION_MIN_MAPE_IMPROVEMENT_PP", "PROMOTION_MIN_R2_IMPROVEMENT",
    "REQUIRE_TEMPORAL_GATE", "MAPE_MIN_DENOM", "RANDOM_STATE",
]
print(json.dumps({name: getattr(c, name) for name in names}, sort_keys=True, indent=2))
PY_POLICY
```

Guarda esta salida como evidencia del release y registra además los overrides por variedad.
No cambies esos umbrales durante la promoción. El proceso promotor debe cargar la misma política
que la evaluación; un cambio de política es una nueva decisión versionada y revisada.

### 5.0.2 Calibración y límites de incertidumbre

Calibra con residuos OOF temporales compatibles con el procedimiento que se sirve, sin reutilizar
el test final para ajustar cuantiles. Documenta nominal, cobertura observada, anchura, número de
observaciones y período por variedad. Reporta grupos pequeños como evidencia insuficiente.
La dependencia temporal y el cambio de distribución impiden prometer cobertura incondicional:
compruébala de nuevo cuando maduren las etiquetas. No inventes una banda si falta calibración.

Cold-start y categorías desconocidas siguen la política ya implementada; registra cuándo se
aplicó. No cambies esa política al desplegar ni presentes una ampliación heurística de banda
como una calibración nueva. El artefacto de calibración debe viajar con la misma versión del modelo.


> [!NOTE]
> **El código de esta Parte YA ESTÁ en el repo** (`src/utils/cloudwatch_metrics.py` +
> la llamada en `src/orchestration/variety_runner.py:114`), y `trainer_image_tag` ya está en
> `v0.2.0`. **Lo único que te queda por hacer es #5.5** (build + push del tag y verificar que llegan
> datapoints). Leé #5.1-#5.4 solo si vas a tocar ese código.

Sin este patch, las alarmas de `module.monitoring` (#3.8) escuchan un namespace vacío
(`ml-training/Training`, dimensión `variety`) y un MAPE alto pasa silencioso.

### Mapa del camino — Parte 5

Audita la implementación existente → comprueba IAM/namespace → publica un nuevo release
solo si cambió el código → identifica una corrida → compara datapoints con su run.
Conserva la política y el código ya corregidos. Esta sección no te pide reescribirlos.

### 5.1 Verificar la implementación existente sin reemplazarla

`src/utils/cloudwatch_metrics.py` y su llamada en `variety_runner.py` ya existen. Conserva
estas correcciones: namespace derivado de `PROJECT` (o `CLOUDWATCH_METRIC_NAMESPACE`),
emisión solo dentro de Batch y `champion.oof_mape`. No copies una versión histórica que
fije `ml-training/Training` cuando tu proyecto usa otro prefijo.

```bash
rg -n 'emit_mape_metric|oof_mape' src/orchestration/variety_runner.py
rg -n 'AWS_BATCH_JOB_ID|CLOUDWATCH_METRIC_NAMESPACE|PROJECT|put_metric_data' src/utils/cloudwatch_metrics.py
task check
```

### 5.2 Verificar permisos y correspondencia de la señal

El job role de #3.8 incluye `cloudwatch:PutMetricData`. El namespace de la alarma debe
coincidir con `${PROJECT}/Training`, métrica `MAPE`, dimensión `variety=POP`. Esta señal
resume OOF de entrenamiento: no es el error de inferencias con etiquetas futuras. La
publicación es best-effort; un job exitoso no demuestra que el datapoint llegó.

### 5.3 Publicar solo si cambió el código

Si corriges un hueco en tu implementación futura, revisa el diff, ejecuta `task check` y
haz commit antes de construir. Sigue el mismo recorrido de release de #4.4:

```bash
task ecr:build-all
task infra:plan
task infra:apply
```

### 5.4 Generar evidencia con un entrenamiento identificado

Ejecuta un entrenamiento deliberado mediante #4.6/#7.0, conserva jobId, request_key y
run_id, y anota inicio/fin UTC. No repitas un submit solo porque la métrica tarda en aparecer.
Un smoke verifica transporte; no convierte su MAPE en evidencia de calidad productiva.

### 5.5 Leer la ventana de métricas y decidir

```bash
aws cloudwatch get-metric-statistics \
  --namespace "${PROJECT}/Training" --metric-name MAPE \
  --dimensions Name=variety,Value=POP \
  --start-time "$(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)" \
  --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --period 60 --statistics Maximum --query Datapoints
```

Compara el valor con `business_oof_mape` del run en esa ventana. Si hubo varios jobs,
`Maximum` no identifica por sí solo cuál produjo la muestra: usa logs y timestamps.
Sin datapoints, revisa IAM, namespace, región y logs de publicación; marca la observabilidad
pendiente, no la calidad como aprobada. Continúa en #10.6 con drift y etiquetas reales.

---

## Parte 6 — CI/CD con GitHub Actions

> [!IMPORTANT]
> **Los 3 workflows de esta Parte los escribís vos: `.github/workflows/` NO existe en el repo.** Los
> YAML de abajo son material por crear, no archivos que puedas leer. Lo que **sí** está listo es la
> infra IAM (`module.cicd`, roles `gha-deploy` y `gha-train`). Hasta que los crees, el pipeline se
> opera 100% a mano con `task` — que es una opción válida: **esta Parte es opcional** si sos el
> único operador.

### Mapa del camino — Parte 6

**En esta Parte: ESCRIBIR 3 workflows + configurar GitHub, ~2-3 h** (incluye debuggear los primeros
runs). Pasás de disparar `task X` a mano a que GHA corra los mismos `task X` con OIDC.

**Antes de empezar, los 4 prerrequisitos**:

- OIDC provider creado (#2.5): `aws iam list-open-id-connect-providers` lista `token.actions.githubusercontent.com`.
- `module.cicd` aplicado **con `enable_cicd = true`** (#4.5.4): los roles `gha-deploy` y `gha-train` existen.
- Sos owner del repo: `gh auth status` OK y `gh repo view --json viewerCanAdminister` da `true`.
- Las tasks locales corren: `task ecr:build IMG=trainer` OK.

```mermaid
flowchart TD
    P1["1. Modelo de trust<br/><i>2 roles IAM (deploy + train),<br/>trust = solo este repo</i>"]
    P2["2. Filosofía Task=SSOT<br/><i>matriz: qué vive en Terraform,<br/>Task, GHA</i>"]
    P3["3. gh variable set ×9<br/><i>AWS_REGION, role ARNs, ECR,<br/>ALB DNS, ALERT_EMAIL...<br/>Secrets = 0 (OIDC)</i>"]
    P4["4. Crear deploy.yml<br/><i>push main → lint + build + push +<br/>plan + apply (5 jobs)</i>"]
    P5["5. Crear training.yml<br/><i>workflow_dispatch + auto-train<br/>on push (action=train|promote)</i>"]
    P6["6. Crear operations.yml<br/><i>pausa con backup / vuelta<br/>+ approval</i>"]
    P7["7. Branch protection<br/><i>main: require PR + deploy.yml verde</i>"]
    GATE["✅ Gate Parte 6<br/>Push trivial a main →<br/>deploy.yml verde → ALB 200"]

    P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7 --> GATE

    style GATE fill:#d4edda,stroke:#155724
```

**Reglas de esta Parte:**

- **Escribí los 3 workflows, no uno solo**: `deploy.yml` mueve código+infra, `training.yml` dispara
  modelos, `operations.yml` pausa con backup y vuelve con verificación. Si falta uno, esa operación queda a mano.
- **No uses `gh secret set` nunca acá**: todo va como `gh variable set`, porque OIDC reemplaza las
  access keys. Si sentís que necesitás un secret de AWS, frená — lo que falta es un permiso en el rol.
- **No saltees branch protection (#6.6)**: sin ella se puede pushear a main salteando el CI.

**Dónde está cada paso:** 1 → #6.0 · 2 → #6.1 · 3 → #6.2 · 4 → #6.3 · 5 → #6.4 · 6 → #6.5 · 7 → #6.6.

> **Gotcha Parte 6**: `Could not assume role` → el `sub` no coincide con
> `main` o `environment:production`. Revisar org/repo, branch y nombre exacto
> del GitHub Environment.

### 6.0 Modelo de trust

**Nada que hacer acá salvo anotar los 2 ARNs** — los vas a pegar como variables de GitHub en #6.2.
Ya existen: el OIDC provider lo creaste en #2.5 y `module.cicd` (#3.11) creó dos roles que confían en
él solo para tu `org/repo`:

- `ml-training-gha-deploy` — workflows que tocan infra (terraform apply, push ECR).
- `ml-training-gha-train` — workflows que solo invocan la Lambda dispatcher.

```bash
task infra:output-raw NAME=gha_deploy_role_arn; echo
task infra:output-raw NAME=gha_train_role_arn;  echo
```

### 6.0.1 Crear la dependencia de promoción antes del workflow

📝 **CREAR/COPIAR `scripts/promote_model.py`:** conserva la implementación siguiente para los
consumidores de CI y `ops:promote`. La aceptación de su política se verifica en la Parte 7.
No actives una promoción automática antes de completar sus gates.

```python
from __future__ import annotations

import argparse
import os
import subprocess
from urllib.parse import urlparse


def verify_frozen_candidate(client, model_name, version):
    import hashlib
    import json
    import tempfile
    from pathlib import Path

    import mlflow

    candidate = client.get_model_version(model_name, version)
    frozen = client.get_run(candidate.run_id)
    experiment = client.get_experiment_by_name("approved-candidates")
    if experiment is None or frozen.info.experiment_id != experiment.experiment_id:
        raise ValueError("El candidato no pertenece al experimento protegido")
    with tempfile.TemporaryDirectory() as directory:
        manifest_path = Path(
            client.download_artifacts(candidate.run_id, "model-files.json", directory)
        )
        raw = manifest_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != frozen.data.tags.get("frozen_model_sha256"):
            raise ValueError("Manifest del modelo alterado")
        expected = json.loads(raw)
        local = Path(
            mlflow.artifacts.download_artifacts(artifact_uri=candidate.source, dst_path=directory)
        )
        actual = {
            f.relative_to(local).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in local.rglob("*")
            if f.is_file()
        }
        if actual != expected:
            raise ValueError("El contenido del modelo no coincide con sus hashes")
    return candidate


def main() -> None:
    import mlflow

    from src.orchestration.promotion import promote_registered_model

    parser = argparse.ArgumentParser()
    parser.add_argument("model_name")
    parser.add_argument("version")
    parser.add_argument("--tf-dir", default="infra/envs/prod")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if not args.version.isdigit() or int(args.version) <= 0:
        parser.error("version debe ser una versión positiva explícita")
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        uri = subprocess.check_output(
            ["terraform", f"-chdir={args.tf_dir}", "output", "-raw", "tracking_uri"],
            text=True,
        ).strip()
    parsed = urlparse(uri)
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
        parser.error("La promoción remota requiere HTTPS; no usar el HTTP de service discovery")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error("La URI canónica no contiene credenciales, query ni fragment")
    mlflow.set_tracking_uri(uri)
    verify_frozen_candidate(mlflow.MlflowClient(), args.model_name, args.version)
    promote_registered_model(
        mlflow.MlflowClient(),
        args.model_name,
        args.version,
        uri,
        validate_only=args.validate_only,
    )
    print(
        f"OK {'validado' if args.validate_only else 'promovido'} {args.model_name} v{args.version}"
    )


if __name__ == "__main__":
    main()
```

✅ **VALIDAR — terminal local:**

```bash
python -c 'from pathlib import Path; compile(Path("scripts/promote_model.py").read_text(), "scripts/promote_model.py", "exec")'
```

Resultado: sintaxis Python válida; no consulta MLflow ni modifica aliases.

### 6.1 Filosofia: Task = single source of truth

**Regla al escribir los workflows: no pongas lógica en el YAML.** Todo vive en `Taskfile.yml` +
`tasks/*.yml`; el workflow solo autentica por OIDC, setea `TF_VAR_*` y llama `task X`. Consecuencia
práctica: si `task X` corre en tu laptop, corre en CI; y si rompe en CI, lo reproducís en local con
el mismo comando.

*(Las dos tablas que siguen son referencia para decidir dónde poner algo nuevo.)*

#### 6.1.1 Matriz de decision: donde vive cada operacion

| Operacion | Herramienta | Por que |
|---|---|---|
| Crear VPC, RDS, Batch queue, Lambda, alarmas | **Terraform** (`infra/modules/*`) | Declarativo, idempotente, state |
| Build + push imagen a ECR | **Task** (`task ecr:build-all`) | Construye una vez, escanea y registra cuatro digests |
| Submit Batch job + polling hasta SUCCEEDED | **Task** (`task batch:train`) | Encadena `lambda invoke` + `jq` + `describe-jobs` con loop |
| Apply Terraform en oleadas + smoke | **Task** (`task deploy`) | Orquesta oleadas A+B+C |
| Wake / sleep RDS+Fargate | **Task** (`task wake`/`sleep`) | `ops:up` idempotente con polling RDS+ALB |
| Disparar entreno bajo demanda | **GHA workflow_dispatch** | UI con dropdown, accesible sin AWS CLI |
| Approval antes de deploy o promote | **GHA `environment: production`** | Solo GHA tiene approval gates |
| Cron Mi+Ju 08-16 PET encender/apagar | **EventBridge + Lambda** (`scheduler.py`) | Serverless, sin runner |
| Quality gate + comparación vs `@champion` | **Task** (`task ops:promote`) llamado por GHA | Lógica reutilizable y auditable |
| Apagar todo con confirmacion textual | **GHA workflow** (`operations.yml`) + **Task** | Confirmacion + approval son features GHA; logica en Task |

#### 6.1.2 Anti-patrones (cuando NO meter en Taskfile)

| Anti-patron | Donde va en su lugar |
|---|---|
| Task que solo corre en CI (ej. `gha:upload-artifact`) | Step inline en el workflow |
| Task wrapper trivial de 1 linea (ej. `docker:build` = `docker build .`) | Eliminar |
| Logica que deberia ser Terraform (ej. `aws ec2 create-vpc`) | Modulo Terraform |

Regla: si un task no (a) encadena >=2 cosas, (b) usa vars computadas, o (c) agrega idempotencia/polling — no justifica el namespace.

### 6.2 Variables, secretos y prerrequisitos de GitHub

Esta Parte se materializa **después** del primer bootstrap manual, con el código de las
Partes 0–5 guardado, formateado y comprometido en Git. No ejecuta el bootstrap de usuarios
ni la aceptación científica de un modelo. OIDC elimina access keys, no los secretos de
configuración ni las credenciales de MLflow.

Configura las variables `AWS_REGION`, `PROJECT`, `EXPECTED_ACCOUNT_ID`,
`AWS_GHA_DEPLOY_ROLE_ARN` y `AWS_GHA_TRAIN_ROLE_ARN` con los outputs de tu cuenta.
Crea el environment `production`, permite despliegues solamente desde `main` y exige
revisores. Mantén las acciones y dependencias fijadas en tu revisión del release.

Crea dos secretos mediante entrada estándar desde la terminal del operador:

```bash
gh secret set PRODUCTION_TFVARS < infra/envs/prod/terraform.tfvars
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' | gh secret set PLAN_FERNET_KEY
```

`PRODUCTION_TFVARS` debe contener los valores **ya comprobados**, incluida
`database_bootstrap_complete=true`, dominio, zona, CIDRs, prefijos de modelos y perfil de red.
No incluye `release_images`: esos digests llegan del manifest de cada build. Conserva
`.terraform.lock.hcl` en Git, excluye `release/`, `*.tfplan`, `*.target`, tfvars y los ZIP
generados tanto de Git como de los contextos Docker. El runner necesita Trivy antes del build.

El rol deploy de #3.11 tiene permisos amplios para bootstrap. Antes de habilitar CI en una
cuenta compartida revisa su alcance; las variables `cicd_*_policy_json` por sí solas no
restringen un recurso IAM. El workflow usa el trust de `main` para preparar el plan y el de
`environment:production` para aplicarlo; nunca entrega credenciales a una PR.
Comprueba el formato `sub` de tu repositorio (puede incluir IDs inmutables) y adapta los dos
valores exactos de #3.1.2. [Referencia OIDC](https://docs.github.com/en/actions/reference/security/oidc).

### 6.3 `deploy.yml` — validar, construir una vez, revisar y aplicar ese plan

El primer job valida sin AWS. En `main`, el segundo construye las cuatro imágenes, prepara
el plan y cifra un paquete que contiene plan, manifest, tfvars y ZIP de Lambda. El tercer
job espera la aprobación de `production`, recupera **ese mismo paquete** y aplica **ese mismo
plan**, sin reconstruir ni volver a planificar. Un plan obsoleto falla: se prepara otro y se revisa.
Los planes pueden contener secretos, incluso con campos marcados sensitive.
[Plan guardado](https://developer.hashicorp.com/terraform/cli/commands/plan).

#### 6.3.0 Helper de cifrado, antes del workflow

📝 **CREAR/COPIAR `scripts/sealed_plan.py`:**

```python
"""Authenticated encryption of a sensitive Terraform plan for private CI artifacts."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def main():
    from cryptography.fernet import Fernet

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seal", "open"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    cipher = Fernet(os.environ["PLAN_FERNET_KEY"].encode())
    data = args.source.read_bytes()
    result = cipher.encrypt(data) if args.action == "seal" else cipher.decrypt(data)
    args.destination.write_bytes(result)
    args.destination.chmod(0o600)


if __name__ == "__main__":
    main()
```

La revisión del plan se hace en los logs privados del job `prepare`; no publiques el plan
completo ni `terraform show -json` en comentarios de PR. En repositorios públicos usa el
flujo manual de #4 para la revisión sensible o un canal privado de revisión.

#### 6.3.1 Archivo completo `.github/workflows/deploy.yml`

📝 **CREAR/COPIAR `.github/workflows/deploy.yml`:**

```yaml
name: Deploy
on:
  pull_request:
    branches: [main]
  push:
    branches: [main]
  workflow_dispatch: {}
permissions:
  contents: read
concurrency:
  group: production-lifecycle
  cancel-in-progress: false
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - uses: hashicorp/setup-terraform@v3
        with: {terraform_version: 1.10.5, terraform_wrapper: false}
      - uses: arduino/setup-task@v2
        with: {version: 3.x}
      - run: task dev:setup
      - run: task check
      - run: task infra:validate-offline
  prepare:
    needs: lint
    if: github.event_name != 'pull_request' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
    env:
      PROJECT: ${{ vars.PROJECT }}
      EXPECTED_ACCOUNT_ID: ${{ vars.EXPECTED_ACCOUNT_ID }}
      AWS_DEFAULT_REGION: ${{ vars.AWS_REGION }}
      TF_DIR: infra/envs/prod
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - uses: hashicorp/setup-terraform@v3
        with: {terraform_version: 1.10.5, terraform_wrapper: false}
      - uses: arduino/setup-task@v2
        with: {version: 3.x}
      - uses: aquasecurity/setup-trivy@v0.2.2
        with: {version: v0.61.1}
      - run: pip install boto3 cryptography
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_GHA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Private configuration
        env:
          TFVARS: ${{ secrets.PRODUCTION_TFVARS }}
        run: |
          umask 077
          test -n "$TFVARS"
          printf '%s\n' "$TFVARS" > infra/envs/prod/terraform.tfvars
      - run: task ecr:build-all
      - run: task infra:plan
      - name: Seal exact plan and local apply dependencies
        env:
          PLAN_FERNET_KEY: ${{ secrets.PLAN_FERNET_KEY }}
        run: |
          umask 077
          python - <<'PY_PACKAGE'
          import tarfile
          from pathlib import Path
          with tarfile.open('/tmp/reviewed.tar', 'w') as tar:
              for name in ['release', 'infra/envs/prod/terraform.tfvars',
                           'infra/envs/prod/release.auto.tfvars.json',
                           'infra/envs/prod/reviewed.tfplan', 'infra/envs/prod/reviewed.target']:
                  tar.add(name)
              for path in Path('infra/modules').rglob('*.zip'):
                  tar.add(path)
          PY_PACKAGE
          python -m scripts.sealed_plan seal /tmp/reviewed.tar /tmp/reviewed.enc
      - uses: actions/upload-artifact@v4
        with:
          name: reviewed-${{ github.sha }}
          path: /tmp/reviewed.enc
          retention-days: 1
  apply:
    needs: prepare
    runs-on: ubuntu-latest
    environment: production
    permissions:
      contents: read
      id-token: write
    env:
      PROJECT: ${{ vars.PROJECT }}
      EXPECTED_ACCOUNT_ID: ${{ vars.EXPECTED_ACCOUNT_ID }}
      AWS_DEFAULT_REGION: ${{ vars.AWS_REGION }}
      TF_DIR: infra/envs/prod
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - uses: hashicorp/setup-terraform@v3
        with: {terraform_version: 1.10.5, terraform_wrapper: false}
      - uses: arduino/setup-task@v2
        with: {version: 3.x}
      - run: pip install cryptography
      - uses: actions/download-artifact@v4
        with:
          name: reviewed-${{ github.sha }}
          path: /tmp/reviewed
      - name: Restore approved package
        env:
          PLAN_FERNET_KEY: ${{ secrets.PLAN_FERNET_KEY }}
        run: |
          python -m scripts.sealed_plan open /tmp/reviewed/reviewed.enc /tmp/reviewed.tar
          python - <<'PY_UNPACK'
          import tarfile
          with tarfile.open('/tmp/reviewed.tar') as tar:
              tar.extractall('.', filter='data')
          PY_UNPACK
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_GHA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Initialize backend without replacing provider selections
        run: |
          SUFFIX=$(bash scripts/aws-suffix.sh)
          terraform -chdir=infra/envs/prod init -input=false -lockfile=readonly \
            -backend-config="bucket=${PROJECT}-tfstate-${SUFFIX}" \
            -backend-config="key=envs/prod/terraform.tfstate" \
            -backend-config="region=${AWS_DEFAULT_REGION}" -backend-config=use_lockfile=true
      - run: task infra:apply
```

✅ **Salida:** el run conserva commit, manifest y aprobación del plan. Completa el smoke de
#4.6 y el checkpoint de serving #7.6 tras aplicar. `Deploy success` acredita apply, no calidad
de un modelo ni una predicción válida.

### 6.4 `training.yml` — entrenar sin promover ni apagar servicios compartidos

El workflow solo admite entrenamiento. Congelar y promover requiere la identidad `promoter`,
la revisión científica de #7 y conectividad HTTPS al ALB; se ejecuta desde la terminal autorizada
con #7.0.2 y #7.5. No se entrega el secret de promoción al rol `gha-train`.

#### 6.4.1 Archivo completo `.github/workflows/training.yml`

📝 **CREAR/COPIAR `.github/workflows/training.yml`:**

```yaml
name: Training
on:
  workflow_dispatch:
    inputs:
      varieties: {type: string, default: 'all', required: true}
      tuning: {type: choice, options: [smoke, dev, prod, prod_xl], default: smoke}
permissions:
  contents: read
  id-token: write
concurrency:
  group: production-lifecycle
  cancel-in-progress: false
jobs:
  train:
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    timeout-minutes: 480
    env:
      PROJECT: ${{ vars.PROJECT }}
      AWS_DEFAULT_REGION: ${{ vars.AWS_REGION }}
      VARIETIES: ${{ inputs.varieties }}
      TUNING: ${{ inputs.tuning }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - run: pip install boto3
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_GHA_TRAIN_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - run: python -m scripts.invoke_scheduler start
      - name: Admit exactly one request and verify Batch terminal status
        run: |
          python - <<'PY_TRAIN'
          import json, os, time, boto3
          from botocore.config import Config
          client = boto3.client('lambda', config=Config(read_timeout=120, retries={'total_max_attempts': 1}))
          result = client.invoke(FunctionName=os.environ['PROJECT']+'-dispatcher',
              Payload=json.dumps({'varieties': os.environ['VARIETIES'], 'tuning': os.environ['TUNING']}).encode())
          payload = json.load(result['Payload'])
          if result.get('FunctionError') or result.get('StatusCode') != 200 or payload.get('statusCode') != 200:
              raise RuntimeError('Admisión fallida o incierta: revisar logs antes de repetir')
          job_id = payload['body']['jobId']
          print(json.dumps(payload['body']))
          batch = boto3.client('batch')
          deadline = time.monotonic() + 7 * 3600
          while time.monotonic() < deadline:
              jobs = batch.describe_jobs(jobs=[job_id])['jobs']
              if len(jobs) != 1:
                  raise RuntimeError('No se pudo observar el job admitido')
              status = jobs[0]['status']
              if status == 'SUCCEEDED':
                  break
              if status == 'FAILED':
                  raise RuntimeError('Batch FAILED: '+jobs[0].get('statusReason', 'sin razón'))
              time.sleep(30)
          else:
              raise TimeoutError('El job sigue en AWS; consultar el mismo jobId, no reenviar')
          PY_TRAIN
```

✅ **Salida:** jobId y request_key explícitos, Batch SUCCEEDED y run verificable en MLflow.
Repetir los mismos datos/payload/revisión devuelve el job previo. Para un reentrenamiento
intencional usa `retrain_token` desde el procedimiento de admisión, después de resolver
cualquier incertidumbre. Este workflow no abre aliases ni dispara promoción automáticamente.

### 6.5 `operations.yml` — pausa con backup y vuelta verificadas

Materializa primero #8.0 (helper de mantenimiento). Después **CREAR/COPIAR
`.github/workflows/operations.yml`**. Comparte exclusión con deploy/training y requiere el
mismo environment protegido. No ejecuta el retiro definitivo de #8.7.

```yaml
name: Operations
on:
  workflow_dispatch:
    inputs:
      action: {type: choice, options: [pause, resume], required: true}
permissions:
  contents: read
  id-token: write
concurrency:
  group: production-lifecycle
  cancel-in-progress: false
jobs:
  operate:
    if: github.ref == 'refs/heads/main'
    environment: production
    runs-on: ubuntu-latest
    timeout-minutes: 60
    env:
      PROJECT: ${{ vars.PROJECT }}
      ADMISSION_TABLE: ${{ vars.PROJECT }}-admission
      AWS_DEFAULT_REGION: ${{ vars.AWS_REGION }}
      OPERATION: ${{ inputs.action }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - run: pip install boto3
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_GHA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Execute selected operation
        run: |
          set -euo pipefail
          case "$OPERATION" in
            pause)
              python -m scripts.admission_admin maintenance-on
              python -m scripts.invoke_scheduler stop
              python -m scripts.rds_backup ensure "${PROJECT}-mlflow" --label pause
              python -m scripts.invoke_scheduler stop
              ;;
            resume)
              python -m scripts.admission_admin maintenance-off
              python -m scripts.invoke_scheduler start
              ;;
            *) exit 1 ;;
          esac
```

Si existe un submit incierto o un job activo, la pausa falla conservando servicios y cierra
admisión. Reconcílialo con #8.0; no cambies el workflow para ignorar el error. Un backup
fallido nunca dispara destrucción. Después de `resume` ejecuta el checkpoint de serving.

### 6.6 Branch protection

**Último paso: cerrá `main`.** Sin esto, cualquiera pushea directo salteándose el CI.

```bash
gh api "repos/${GITHUB_OWNER}/ml_training/branches/main/protection" -X PUT --input - <<EOF
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["Deploy / lint"]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1
  },
  "restrictions": null
}
EOF
```

El job `lint` prepara `task dev:setup` y ejecuta `task check` en contenedores: lint, tipos y tests existentes. Conserva el
context real `Deploy / lint`; no inventes un context `test` si no hay un job con ese nombre.
Después de materializar los workflows, comprueba en un PR que ese job se ejecuta y que un
fallo bloquea el merge. Una regla de branch protection sin un check que reporte no prueba CI.

---

## Parte 7 — Promotion gate (aliases de MLflow)

> **En esta Parte: ESCRIBIR `scripts/promote_model.py` (#7.5) y usar el gate, ~20 min.**
> **Promové siempre con `training.yml action=promote`.** Reasignar el alias `@champion` a mano queda
> reservado al rollback de emergencia (#7.4) y se registra como incidente.
> **No uses Model Stages**: están deprecados desde MLflow 2.9. Acá se usan tags de validación + el
> alias `@champion`.

### Mapa del camino — Parte 7

```mermaid
flowchart TD
    TRAIN["Batch entrena y registra versión<br/>validation_status=pending"]
    AUTO{"Gates automáticos<br/>lineage + calidad + A/B"}
    REVIEW["Review de residuos, drift,<br/>explicabilidad y costo"]
    APPROVAL{"GitHub Environment<br/>approval"}
    RECHECK{"Revalidación<br/>anti-TOCTOU"}
    CHAMP["set_registered_model_alias<br/>alias=champion"]
    FAIL["Rechazo<br/>tag validation_status=rejected"]
    ROLLBACK["Rollback<br/>reasignar @champion<br/>a versión anterior"]

    TRAIN --> AUTO
    AUTO -->|pasa| REVIEW --> APPROVAL
    APPROVAL -->|aprobado| RECHECK
    RECHECK -->|pasa| CHAMP
    AUTO -->|falla| FAIL
    RECHECK -->|falla| FAIL
    CHAMP -.incidente.-> ROLLBACK
```

Son dos jobs: `validate-promotion` (sin environment protegido) corre los gates y publica un resumen;
`promote` (con `environment: production`) espera el approval, **vuelve a validar la misma versión** y
recién ahí reasigna `@champion`. La segunda validación existe para no promover algo que cambió
mientras esperaba aprobación.

### 7.0 Obtener un candidato real: el smoke no sirve modelos

**Entrada:** Batch y MLflow comprobados en #4.6, dataset versionado y release con lineage
completo. Elige `VARIETIES` y el perfil de entrenamiento permitido antes de ejecutar.
El siguiente ejemplo usa POP y `prod`; revisa presupuesto y duración para tu dataset.

▶️ **EJECUTAR — terminal local, una vez para el candidato elegido:**

```bash
task batch:train VARIETIES=POP TUNING=prod
```

✅ **VALIDAR:** conserva el job ID y el run ID de esta ejecución. En MLflow confirma que el run
finalizó, que sus artefactos y métricas corresponden a ese run. La versión candidata se crea después, mediante #7.0.2, y debe cumplir #7.1–#7.2. No selecciones
simplemente la versión de número mayor ni un run histórico. El trainer no registra versiones canónicas: `REGISTER_ENABLED=0` es parte de la separación de permisos. Si falla el freeze o el gate, revisa su motivo sin crear el alias manualmente.

**Resultado:** candidato identificado, todavía no una predicción aceptada. La promoción puede
rechazarse legítimamente por calidad o falta de evidencia; completar infraestructura no obliga a
aprobar el modelo. La política actual y el script documentado deben estar reconciliados antes de
mutar el alias; los controles pendientes están en la matriz final.

### 7.1 Contrato de una versión candidata

Antes de promover, revisa este contrato completo. El script aplica lineage, calidad operacional/temporal, comparabilidad y firma; MAE/WAPE, cobertura, residuos y adecuación de negocio requieren evidencia de revisión adicional:

- `validation_status=pending`;
- run terminado en `FINISHED`;
- `git_dirty=false`;
- commit completo y digest de imagen;
- `dataset_sha256`, key y VersionId de S3;
- signature e input example;
- métricas de negocio `business_oof_mape`, `business_oof_r2`, evidencia de gap y
  evaluación temporal nested exigida por la política, más revisión de MAE/WAPE;
- reporte asociado al mismo hash de dataset;
- ausencia de NaN/inf en métricas y outputs.

### 7.0.1 Separación de identidades: entrenamiento no publica modelos servidos

El trainer usa `REGISTER_ENABLED=0`: registra runs y Logged Models, pero no crea versiones en
los modelos canónicos servidos. Precrea esos modelos con la identidad de administración antes
del primer entrenamiento. Asigna READ a trainer/reader sobre ellos y MANAGE únicamente al
promotor. El permiso EDIT también permite cambiar aliases; no se lo concedas al trainer.

El promotor publica una copia del artefacto validado en un experimento reservado, inaccesible
para escritura del trainer, y crea la versión canónica contra esa copia. Esto evita que editar
el artefacto del run experimental cambie silenciosamente lo servido. El freeze y la creación
de versión preceden a la validación de #7.1.1; un candidato puede rechazarse sin mover el alias.

[Permisos de MLflow](https://mlflow.org/docs/latest/self-hosting/security/basic-http-auth/).

### 7.0.2 Congelar el artefacto antes de crear la versión candidata

Ejecuta con la identidad `promoter`, la URI HTTPS y el run ID exacto:
`python -m scripts.freeze_candidate RUN_ID`. No carga ni reentrena el pickle; copia los bytes,
registra hashes y crea una versión pendiente contra el experimento protegido. Solo artefactos
producidos por el entrenamiento autorizado son admisibles; un pickle externo no se vuelve
confiable por tener SHA-256. Conserva el manifest de salida y usa esa versión en el gate.
El intento repetido puede crear otra candidata, pero no mueve aliases: usa la versión registrada
en el manifest, nunca "la última". La limpieza de candidatas rechazadas se hace fuera del release.

📝 **CREAR/COPIAR `scripts/freeze_candidate.py`:**

```python
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

import mlflow
from mlflow.entities import Metric, Param

from src.utils.model_registry import registered_model_name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    args = parser.parse_args()
    client = mlflow.MlflowClient()
    run = client.get_run(args.run_id)
    if run.info.status != "FINISHED" or run.data.tags.get("tuning") == "smoke":
        raise ValueError("Se requiere un run terminado y no smoke")
    model_uri = run.data.tags.get("model_uri", "")
    if not re.fullmatch(r"models:/m-[A-Za-z0-9]+", model_uri):
        raise ValueError("El run debe identificar su Logged Model de MLflow 3")
    logged = client.get_logged_model(model_uri.split("/")[-1])
    if logged.source_run_id != args.run_id:
        raise ValueError("El Logged Model pertenece a otro run")
    model_name = registered_model_name(run.data.tags["variety"])
    exp = client.get_experiment_by_name("approved-candidates")
    if exp is None:
        raise ValueError("Falta bootstrap de identidades")
    tags = {k: v for k, v in run.data.tags.items() if not k.startswith("mlflow.")}
    tags.update(source_run_id=args.run_id, validation_status="pending")
    frozen = client.create_run(exp.experiment_id, tags=tags)
    try:
        with tempfile.TemporaryDirectory() as directory:
            evidence_dir = Path(directory) / "evidence"
            evidence_dir.mkdir()
            evidence = Path(client.download_artifacts(args.run_id, "", str(evidence_dir)))
            if any(path.is_symlink() for path in evidence.rglob("*")):
                raise ValueError("Evidencia con symlinks no admitida")
            client.log_artifacts(frozen.info.run_id, str(evidence))
            model_dir = Path(directory) / "logged-model"
            model_dir.mkdir()
            local = Path(
                mlflow.artifacts.download_artifacts(artifact_uri=model_uri, dst_path=str(model_dir))
            )
            hashes = {}
            for file in sorted(local.rglob("*")):
                if file.is_symlink():
                    raise ValueError("Artefacto con symlink no admitido")
                if file.is_file():
                    hashes[file.relative_to(local).as_posix()] = hashlib.sha256(
                        file.read_bytes()
                    ).hexdigest()
            if "MLmodel" not in hashes:
                raise ValueError("Modelo incompleto")
            manifest = json.dumps(hashes, sort_keys=True, separators=(",", ":"))
            client.log_artifacts(frozen.info.run_id, str(local), "model")
            client.log_text(frozen.info.run_id, manifest, "model-files.json")
            client.set_tag(
                frozen.info.run_id,
                "frozen_model_sha256",
                hashlib.sha256(manifest.encode()).hexdigest(),
            )
        metrics = [Metric(k, v, run.info.end_time, 0) for k, v in run.data.metrics.items()]
        params = [Param(k, v) for k, v in run.data.params.items()]
        for i in range(0, len(metrics), 100):
            client.log_batch(frozen.info.run_id, metrics=metrics[i : i + 100])
        for i in range(0, len(params), 100):
            client.log_batch(frozen.info.run_id, params=params[i : i + 100])
        uri = f"runs:/{frozen.info.run_id}/model"
        client.set_tag(frozen.info.run_id, "model_uri", uri)
        client.set_terminated(frozen.info.run_id, status="FINISHED")
        version = client.create_model_version(
            model_name, source=uri, run_id=frozen.info.run_id, tags={"validation_status": "pending"}
        )
        print(
            json.dumps(
                {
                    "model": model_name,
                    "version": version.version,
                    "run_id": frozen.info.run_id,
                    "source_run_id": args.run_id,
                }
            )
        )
    except Exception:
        client.set_terminated(frozen.info.run_id, status="FAILED")
        raise


if __name__ == "__main__":
    main()
```

▶️ **EJECUTAR después de registrar el run exacto del job admitido:**

```bash
source tasks/lib/mlflow_identity.sh
mlflow_identity promoter
export SOURCE_RUN_ID="RUN_ID_VERIFICADO_DEL_ENTRENAMIENTO"
python -m scripts.freeze_candidate "$SOURCE_RUN_ID"
```

Conserva la salida (modelo, versión, run protegido y source_run_id). El freeze copia también
los diagnósticos/reportes: la API los busca bajo el run de la versión servida. No basta copiar
solo el pickle. Valida el contenido antes de promover y mantén al trainer sin permisos S3
directos sobre el bucket de artifacts; el proxy de MLflow aplica los permisos del experimento.


### 7.1.1 Política única entre entrenamiento, revisión y promoción

El helper de #6.0.1 delega en `src/orchestration/promotion.py`; no mantiene una segunda fórmula
de MAPE/gap. Verifica la identidad del modelo y variedad, run terminado, producto nowcasting,
procedencia completa, evidencia temporal nested y mejora conjunta frente al incumbent cuando
existe. Comprueba signature e input example antes de mutar el alias.

`--validate-only` no escribe tags, alias ni locks. La mutación vuelve a validar dentro del lock;
no basta con que un job anterior haya aprobado. La ausencia de métricas, VersionId, digest,
contrato de evaluación o artefacto verificable produce rechazo. Una versión legacy no se
convierte en candidata válida rellenando tags retrospectivamente sin reproducir la evaluación.

La identidad de promoción es distinta de la de entrenamiento y serving. El lock coordina
promotores cooperantes; la autorización del servidor es la que impide que otra identidad
cambie el alias. Completa las pruebas negativas de #10.2 antes de permitir promoción remota.


### 7.2 Gates

| Gate | Condición |
|---|---|
| Integridad | Lineage completo, run finalizado, artifact y signature legibles |
| Calidad absoluta | MAPE y gap bajo umbral; MAE/WAPE dentro de política |
| Comparación | No degrada frente a `models:/<name>@champion` más allá de la tolerancia |
| Estabilidad | Resultados por ventana temporal y cobertura de intervalos aceptables |
| Operación | Latencia, tamaño y memoria compatibles con la API |
| Humano | Revisión de residuos, drift, explicabilidad y contexto de negocio |

El script escribe `validation_status=passed`, `validated_at` y `deployment_status=champion` después de mover el alias. `--validate-only` no modifica tags ni aliases. Guarda responsable, motivo y evidencia de revisión en el registro de aceptación; no inventes un `validated_by_workflow` que el script no emite. Los umbrales se revisan antes del entrenamiento, no para hacer pasar una promoción.

### 7.3 Carga y comprobación del modelo servido

El alias operativo es `@champion`. La aplicación conserva compatibilidad con `@production`:
no mantengas un alias legacy divergente. Comprueba el modelo/versión/run de la réplica y
asócialos al digest de su task definition y al dataset del run. `/api/health` por sí solo no
acredita toda esa identidad ni demuestra una predicción correcta.

▶️ **EJECUTAR después de promover o revertir**, para renovar todas las réplicas y su caché:

```bash
CLUSTER=$(terraform -chdir=infra/envs/prod output -raw ecs_cluster_name)
aws ecs update-service --cluster "$CLUSTER" --service api --force-new-deployment \
  --query 'service.taskDefinition' --output text
aws ecs wait services-stable --cluster "$CLUSTER" --services api
```

Después ejecuta #7.6 con la sesión Cognito. Si no puedes vincular la predicción con la versión
aprobada, el checkpoint falla. No reemplaces esa comprobación por un dashboard histórico.

### 7.4 Rollback

**Rollback no reentrena: reasignás el alias a una versión que ya funcionaba.**

```bash
source tasks/lib/mlflow_identity.sh
mlflow_identity promoter
export MODEL_NAME="rnd-forest-POP"
export ROLLBACK_VERSION="VERSION_PREVIAMENTE_APROBADA"
export ROLLBACK_REASON="INCIDENTE_Y_MOTIVO"
python - <<'PY_ROLLBACK'
import os
from datetime import datetime, UTC
from mlflow import MlflowClient
from scripts.promote_model import verify_frozen_candidate
from src.utils.promotion_lock import promotion_lock

name, version = os.environ['MODEL_NAME'], os.environ['ROLLBACK_VERSION']
client = MlflowClient()
with promotion_lock(name, os.environ['MLFLOW_TRACKING_URI']):
    candidate = verify_frozen_candidate(client, name, version)
    if candidate.tags.get('validation_status') != 'passed':
        raise RuntimeError('Rollback exige una versión previamente aprobada')
    previous = client.get_model_version_by_alias(name, 'champion')
    client.set_registered_model_alias(name, 'champion', version)
    client.set_model_version_tag(name, previous.version, 'rollback_reason', os.environ['ROLLBACK_REASON'])
    print(name, previous.version, '->', version, datetime.now(UTC).isoformat())
PY_ROLLBACK
```

**Después del rollback, hacé los 5 pasos** (si salteás el 1, la API sigue sirviendo el modelo malo):

1. reiniciar o invalidar la cache de la API;
2. verificar `/api/health`;
3. ejecutar un prediction smoke conocido;
4. etiquetar la versión retirada con `rollback_reason`;
5. abrir incidente con la evidencia de la reasignación.

### 7.5 Helper de promoción

`scripts/promote_model.py` se crea en #6.0, antes de los workflows que lo invocan.
No lo recrees aquí. Los gates escritos en esta Parte deben contrastarse con ese script:
un requisito narrado no implica que la implementación lo verifique.



> Este gate compara métricas ya registradas. Antes de usarlo, la suite debe
> probar los casos “primer champion”, versión inexistente, métrica NaN, tags
> ausentes, empate, regresión permitida y carrera entre validate/promote.

---

> **Cierre Partes 5-7.** Flujo MLOps funcional; la clasificación
> production-grade depende además de completar el gate de la Parte 10: trainer
> parchado
> emitiendo MAPE por variedad a CloudWatch, 3 workflows GHA consolidados
> (`deploy.yml` / `training.yml` / `operations.yml` con OIDC + confirmación
> textual), promotion ciclo A/B documentado. **Próximos pasos**: #8 (runbook)
> → #9 (costos/modos) → #11 (troubleshooting) →
> #12 (apéndices).

---

### 7.6 Checkpoint de salida: modelo aprobado y serving comprobado

**Entrada:** gates aprobados para la versión exacta y promoción completada por el flujo autorizado.

1. Comprueba en MLflow que `rnd-forest-POP@champion` apunta a la versión y run aprobados.
2. Recarga o redespliega cada réplica de la API siguiendo #7.3; no asumas que cambiar el alias
   actualiza un proceso que mantiene caché.
3. En la UI abre POP y ejecuta una predicción con un ejemplo válido del contrato de la API,
   o usa `POST /api/forecasts/POP/predict` desde su documentación interactiva. Elige la variante
   de predicción sin persistir para esta comprobación.
4. Comprueba una respuesta válida, finita, con la unidad de negocio esperada. Vincula la prueba
   con la versión aprobada y revisa los logs de la réplica que respondió. Un HTTP 200 de health
   o un dashboard histórico no prueban qué modelo atendió la solicitud.
5. Conserva commit/digest, job/run, modelo/versión, fecha, entrada de prueba y resultado. Si la
   aplicación no permite acreditar la identidad servida, deja esa condición pendiente.

**Resultado:** serving comprobado para el candidato aprobado. Si falla, revisa los logs y el
contrato de entrada; no declares completado el sistema por tener tres servicios ECS en running.
La recuperación de la Parte 8 y los controles de la Parte 10 siguen siendo necesarios para
aceptación productiva.

## Parte 8 — Runbook operativo extendido

> **En esta Parte: CONSULTAR, no ejecutar de corrido.** Es el manual de operación: buscá la
> subsección que matchea tu situación en el mapa de abajo y corré solo eso.
> **La confusión que cuesta caro**: `task teardown` (reversible) **no** es `task destroy`
> (irreversible, te vacía los buckets). Antes de correr cualquiera de los dos, leé el aviso de #8.5 o
> #8.7.

### Mapa del camino — Parte 8

**Para operar necesitás las Partes 4-7 hechas**: `curl $ALB/` da 200, `aws sts get-caller-identity`
y `gh auth status` OK, y la suscripción SNS confirmada (#4.7) — sin ella no te enterás de un
`FAILED`.

```mermaid
flowchart TD
    SIT([Tu situación])

    subgraph Diario[Diario / Frecuente]
        D1[Re-entrenar 1 variedad → 8.1.1]
        D2[Re-entrenar TODAS recovery → 8.1.2]
        D3[Spot vs On-Demand → 8.1.3]
        D4[Rollback imagen trainer → 8.1.4]
    end

    subgraph Semanal[Semanal / Mensual]
        S1[Tear-down vacaciones → 8.2.1]
        S2[Rebuild post-vacaciones → 8.2.2]
        S3[Subir Excel nuevo → 8.2.3]
    end

    subgraph Incidentes[Incidentes — algo rompió]
        I1[Job RUNNABLE eterno → 8.3.1]
        I2[MLflow 403 Invalid Host → 8.3.2]
        I3[RDS too many connections → 8.3.3]
        I4[Spot interrupt mid-training → 8.3.4]
        I5[Terraform state lock → 8.3.5]
        I6[S3 sync 403 → 8.3.6]
        I7[Job arrancó, MLflow apagado → 8.3.7]
        I8[Cold-start RDS lento → 8.3.8]
    end

    subgraph Lifecycle[Lifecycle del cluster]
        L1[Shutdown limpio SIGTERM → 8.4]
        L2[TEAR-DOWN reversible → 8.5]
        L3[REBUILD post-teardown → 8.6]
        L4[DESTROY irreversible → 8.7]
    end

    SIT --> Diario
    SIT --> Semanal
    SIT --> Incidentes
    SIT --> Lifecycle

    style L4 fill:#f8d7da,stroke:#721c24
    style L2 fill:#fff3cd,stroke:#856404
```

**Cuál usar según cuánto vas a estar sin usarlo:**

| Pausa | Comando | Vuelta | Costo mientras |
|---|---|---|---|
| 1-2 noches | `task sleep` | `task wake`, ~5 min | apaga RDS+Fargate, no borra nada |
| días o semanas | `task teardown` (#8.5) | `task rebuild` | red, almacenamiento e identidades retenidos |
| terminaste el proyecto | `task destroy` (#8.7) | re-crear de cero | $0/mes, **irreversible** |

Frecuencia esperada: #8.1 semanal · #8.2 mensual · #8.3 cuando algo rompe · #8.5-#8.7 raro.

### 8.0 Mantenimiento, admisión y recuperación de un submit incierto

**Entrada:** terminal del operador con permisos de lectura de Lambda/Batch, control de la
tabla de admisión y AWS de #2.0. No se entrega este permiso de recuperación al trainer.
El script importa el helper ya creado en #3.9.4.1; no lo copies una segunda vez.

📝 **CREAR/COPIAR `scripts/admission_admin.py`:**

```python
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infra" / "lambdas"))
from admission import locked, table


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["status", "maintenance-on", "maintenance-off", "recover-lock", "reconcile"],
    )
    parser.add_argument("--owner")
    parser.add_argument("--request-key")
    args = parser.parse_args()
    db = table()
    if args.action == "status":
        for key in ["__control", "__lock"]:
            print(
                json.dumps(
                    db.get_item(Key={"request_key": key}, ConsistentRead=True).get("Item", {}),
                    default=str,
                )
            )
        return
    if args.action == "recover-lock":
        row = db.get_item(Key={"request_key": "__lock"}, ConsistentRead=True).get("Item", {})
        if not args.owner or row.get("owner") != args.owner or row.get("invocation") == "operator":
            raise RuntimeError("Owner no coincide o es un proceso de operador; no borrar")
        client = boto3.client("lambda")
        maximum = max(
            client.get_function_configuration(FunctionName=os.environ["PROJECT"] + "-" + name)[
                "Timeout"
            ]
            for name in ["dispatcher", "scheduler"]
        )
        if time.time() - int(row["created_at"]) <= maximum + 120:
            raise RuntimeError("La invocación podría seguir viva; esperar timeout máximo y margen")
        # Expirada la duración máxima de Lambda, cerrar admisión antes de liberar el lock.
        db.update_item(
            Key={"request_key": "__control"},
            UpdateExpression="SET enabled = :off, maintenance = :on",
            ExpressionAttributeValues={":off": False, ":on": True},
        )
        db.delete_item(
            Key={"request_key": "__lock"},
            ConditionExpression="#o = :o AND created_at = :t",
            ExpressionAttributeNames={"#o": "owner"},
            ExpressionAttributeValues={":o": args.owner, ":t": row["created_at"]},
        )
        print("Lock recuperado; mantenimiento activo y admisión cerrada")
        return
    with locked() as db:
        control = db.get_item(Key={"request_key": "__control"}, ConsistentRead=True).get("Item", {})
        if args.action.startswith("maintenance-"):
            control.update(
                request_key="__control", enabled=False, maintenance=args.action == "maintenance-on"
            )
            db.put_item(Item=control)
            print("Admisión cerrada; maintenance=", control["maintenance"])
            return
        if not control.get("maintenance") or control.get("enabled"):
            raise RuntimeError("Reconciliar solo con mantenimiento activo y admisión cerrada")
        key = args.request_key
        if not key or len(key) != 64:
            raise ValueError("request-key SHA256 requerido")
        row = db.get_item(Key={"request_key": key}, ConsistentRead=True).get("Item", {})
        if row.get("state") != "SUBMITTING":
            raise RuntimeError("La solicitud no está SUBMITTING")
        batch = boto3.client("batch")
        job_name = os.environ["PROJECT"] + "-" + key[:32]
        ids = set()
        for queue in [os.environ["JOB_QUEUE_SPOT"], os.environ["JOB_QUEUE_ONDEMAND"]]:
            for status in [
                "SUBMITTED",
                "PENDING",
                "RUNNABLE",
                "STARTING",
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
            ]:
                for page in batch.get_paginator("list_jobs").paginate(
                    jobQueue=queue, jobStatus=status
                ):
                    ids.update(
                        job["jobId"] for job in page["jobSummaryList"] if job["jobName"] == job_name
                    )
        matches = []
        for job_id in ids:
            jobs = batch.describe_jobs(jobs=[job_id])["jobs"]
            if len(jobs) != 1:
                raise RuntimeError("No se pudo observar un job candidato")
            if jobs[0].get("tags", {}).get("request_key") == key:
                matches.append(jobs[0])
        if len(matches) != 1:
            raise RuntimeError("Cero o varios matches: conservar SUBMITTING; no reenviar ni borrar")
        job = matches[0]
        if job["jobDefinition"] != row["definition"]:
            raise RuntimeError("Revisión del job no coincide")
        db.update_item(
            Key={"request_key": key},
            UpdateExpression="SET #s = :submitted, jobId = :id",
            ConditionExpression="#s = :pending",
            ExpressionAttributeNames={"#s": "state"},
            ExpressionAttributeValues={
                ":submitted": "SUBMITTED",
                ":pending": "SUBMITTING",
                ":id": job["jobId"],
            },
        )
        print(json.dumps({"request_key": key, "jobId": job["jobId"], "status": job["status"]}))


if __name__ == "__main__":
    main()
```

▶️ **EJECUTAR para entrar en mantenimiento:**

```bash
export ADMISSION_TABLE="$(terraform -chdir=infra/envs/prod output -raw admission_table_name)"
export JOB_QUEUE_SPOT="$(terraform -chdir=infra/envs/prod output -raw job_queue_spot)"
export JOB_QUEUE_ONDEMAND="$(terraform -chdir=infra/envs/prod output -raw job_queue_ondemand)"
python -m scripts.admission_admin status
python -m scripts.admission_admin maintenance-on
task ops:down
```

Si hay jobs activos, `down` falla conservando el servicio y la admisión cerrada. Espera sus
estados terminales y repite `down`. Si hay `SUBMITTING`, guarda request_key, logs de la
invocación y owner; ejecuta `reconcile --request-key CLAVE_OBSERVADA`. Cero matches no prueba
que Batch nunca aceptó el envío: preserva el registro y resuelve el incidente con los logs de
CloudTrail/Batch dentro de su retención. No lo elimines para forzar un reintento.

Si el lock es de una Lambda terminada, consulta `status`, conserva evidencia de su REPORT y
usa `recover-lock --owner OWNER_OBSERVADO` después del timeout máximo más margen. Un lock
`operator` requiere confirmar que ese proceso terminó; el script no lo borra automáticamente.
No hay TTL que permita dos propietarios vivos. Para locks de promoción aplica la misma
regla: detener el proceso/runner propietario y borrar solo con condición de owner coincidente.

▶️ **EJECUTAR para volver después de resolver el incidente:**

```bash
python -m scripts.admission_admin maintenance-off
task ops:up
```

`maintenance-off` no abre admisión. Solo el arranque verificado lo hace. Para habilitar los
horarios tras la aceptación inicial, agrega `work_schedule_enabled=true` a tfvars y revisa/aplica
el plan completo. Conserva sus valores anteriores en el registro de la intervención.

### 8.1 Manual diario / mas frecuente

#### 8.1.1 Re-entrenar una variedad

**Por que se hace**: data nueva subida al bucket (`aws s3 cp` del Excel
acumulado), o pediste un re-train porque cambiaste hiperparametros.

▶️ **EJECUTAR una sola vez por entrenamiento deliberado:**

```bash
task batch:train VARIETIES=POP TUNING=prod WAIT=true

```

**Que pasa por debajo**: Lambda valida el payload (variedad esta en
allowlist, tuning es uno de los 4 validos) → boto3 `submit_job` con
queue Spot (o On-Demand si tuning=prod_xl) → Batch wakea un EC2 c6i.2xlarge
→ pull image → entrenamiento corre → champion log a MLflow → sync a S3
→ container muere → EC2 termina. Todo dura 30-60 min en prod.

El dispatcher ya se invoca dentro de `batch:train`; no ejecutes además un `aws lambda invoke` para el mismo entrenamiento.

#### 8.1.2 Re-entrenar TODAS las variedades en un dia (recovery)

**Por que se hace**: rollback de data, hubo un bug en `cli.py` que
hizo que los runs del ultimo mes no se loggearan, o necesitas refresh
total.

```bash
varieties=(POP JUPITER VENTURA SEKOYA ALLISON STELLA)
for v in "${varieties[@]}"; do
    echo "==> Retrain $v"
    task batch:train VARIETIES=$v TUNING=prod || {
        echo "WARN: $v fallo, continuando con el resto"
    }
done
```

**Por que secuencial y no paralelo**: las 6 en paralelo serian
6 × c6i.2xlarge ≈ 48 vCPUs simultaneos. Con `spot_max_vcpus=16`
default, Batch encolaria igual pero te llevarias el cap. Si queres
paralelo de verdad, subir `spot_max_vcpus=48` ANTES (via terraform.tfvars).

#### 8.1.3 Spot vs On-Demand por preset (cuando elegir cual)

| Preset | Tiempo estimado | Probabilidad de Spot interrupt | Recomendacion |
|---|---|---|---|
| `smoke`  | 2-4 min  | <1% | Spot SIEMPRE |
| `dev`    | 10-20 min | <2% | Spot SIEMPRE |
| `prod`   | 30-60 min | ~5% | Spot; un fallo requiere reentrenamiento deliberado |
| `prod_xl`| 4-6 h    | 15-30% | **On-Demand** (forzado por dispatcher: tuning=prod_xl → queue ondemand) |

**Por que la regla**: la probabilidad de interrupcion crece con el
tiempo en Spot. Para jobs de 6h, el retry-cost (perder 5h de
computo) supera al 70% de ahorro. La logica esta en `dispatcher.py`:

```python
queue = JOB_QUEUE_ONDEMAND if tuning == "prod_xl" else JOB_QUEUE_SPOT
```

#### 8.1.4 Rollback de imágenes sin reconstruir

Entra en mantenimiento con #8.0 y confirma que no quedan jobs activos. Recupera el manifest
del release anterior aprobado. Fija su ruta local y copia exactamente sus digests:

```bash
export APPROVED_RELEASE_DIR="/ruta/al/release-aprobado"
python -m json.tool "$APPROVED_RELEASE_DIR/manifest.json"
cp "$APPROVED_RELEASE_DIR/release.auto.tfvars.json" infra/envs/prod/release.auto.tfvars.json
task infra:plan
task infra:apply
```

Comprueba compatibilidad del esquema de DB y del modelo antes de aplicar; un cambio de datos
irreversible requiere restauración, no solo imagen antigua. Sal del mantenimiento con #8.0,
ejecuta smoke y #7.6, y conserva el plan/manifest del rollback. No muevas `latest`: el job
aprobado referencia una revisión exacta con digest inmutable.

### 8.2 Manual semanal / mensual

#### 8.2.0 Ciclo de trabajo recurrente (2 días por semana)

El patrón de uso real de este proyecto: **prender dos días, trabajar, apagar**.
No hay nada que recordar de un ciclo al otro — el estado viaja solo, vía el
backup del RDS (metadata) y S3 (artifacts). Ver #8.5 para el mecanismo.

```bash
task deploy
task prod:status

task batch:train VARIETIES=A,B,C,D PARALLEL=4
task batch:watch
task teardown
```

**Qué garantiza el ciclo**, y qué no:

| Al volver con `task deploy` | ¿Vuelve? |
|---|---|
| Runs de MLflow, métricas, params, tags | ✅ (backup del RDS) |
| Model Registry: versiones, stages, transitions | ✅ (backup del RDS) |
| Pronósticos persistidos por la API (`forecasts`) | ✅ (backup del RDS) |
| Modelos `.joblib` y reports HTML | ✅ (nunca se fueron: viven en S3) |
| Excels de entrada | ✅ (nunca se fueron: viven en S3) |
| DNS del ALB | ❌ **cambia en cada ciclo** — no lo pongas en bookmarks |

> [!TIP]
> **El único costo recurrente de este ciclo son ~30-40 min de espera** (destroy
> + backup al apagar; restore + cold start al prender). Si la pausa es de una o
> dos noches y no de días, `task sleep` / `task wake` es mucho más rápido (5 min)
> porque *para* el RDS en vez de destruirlo. La regla: **>1 semana → teardown;
> 1-2 noches → sleep**. Ojo: pasados 7 días AWS re-arranca solo un RDS parado, y
> ahí `sleep` deja de ahorrar (#8.5, "Período de gracia de RDS").
>
> **En el ciclo miércoles+jueves** la pausa es de ~6 días (jueves noche → miércoles
> mañana): roza el límite de los 7 días, así que va **`teardown` el jueves y
> `rebuild` el miércoles**, no `sleep`. Con `sleep` te quedarías a un día del
> auto-arranque de RDS y encima la lambda `keepstop` —que sería quien lo re-para—
> se destruye junto con el ALB, así que nadie lo apagaría.

> [!WARNING]
> **En este ciclo nunca uses `task destroy`.** `teardown` y `destroy` suenan
> parecido y hacen cosas muy distintas: `destroy` **vacía los buckets de S3**, y
> ahí viven los modelos y los reports. El backup del RDS te devolvería un Model
> Registry apuntando a artifacts que ya no existen. `destroy` es para cerrar el
> proyecto (#8.7), no para ahorrar.

#### 8.2.1 Bajar todo para ahorrar (tear-down)

**Por que se hace**: fin de mes, vacaciones, pausa del proyecto.
Conocido como "scale to near-zero".

```bash
task teardown
```

Antes de destruir nada toma un **backup del RDS y espera a que quede
`available`** — si eso falla, el teardown aborta con la infra intacta. Al
terminar verifica que el backup quedó y poda los viejos. El mecanismo completo
está en #8.5.

**Por que el orden importa** (ver Parte 4.8.3):
1. **scheduler primero**: si esta arriba, va a re-encender RDS+Fargate
   en el proximo cron y anular el tear-down.
2. **api + ui + mlflow despues**: son Fargate consumidores; bajan
   primero para que el ALB no tenga targets unhealthy.
3. **batch**: drena Spot CE a 0.
4. **network**: NAT GW es el ultimo en irse — `$32/mes` ahorro
   inmediato.

#### 8.2.2 Volver a levantar (rebuild)

```bash
task rebuild
```

Restaura el RDS desde el último backup. `task deploy` hace exactamente lo mismo
(comparten el resolver, #8.5): usá `rebuild` cuando volvés de un teardown y
`deploy` cuando además querés re-buildear imágenes.

**Por que cambia el ALB DNS**: el `aws_lb.main` se recrea con un nombre
distinto en su DNS. Si tenias bookmarks, actualizalos. Si quisieras
un DNS estable, TLS + Route 53 lo resuelve (hardening, futuro).

#### 8.2.3 Subir data nueva

**Por que se hace**: cada mes (o cada cierto periodo) llega un Excel
nuevo con los datos acumulados.

```bash
task infra:upload-raw     # sube el Excel al bucket data (deriva el nombre del state)

export BUCKET="${PROJECT}-data-${ACCOUNT_SUFFIX}"
aws s3api list-object-versions --bucket "$BUCKET" --prefix BD_HISTORICO_ACUMULADO.xlsx \
    --query 'Versions[0].[VersionId,LastModified,Size]' --output table

for v in POP JUPITER VENTURA SEKOYA ALLISON STELLA; do
    task batch:train VARIETIES=$v TUNING=prod WAIT=false
done
```

**Por que `wait=false` aca**: 6 jobs encolados, no querras esperar
cada uno secuencial. Los jobs corren en paralelo segun
`spot_max_vcpus`. El monitoreo es via SNS (notifier publica si alguno
FAILED) o `aws batch list-jobs`.

### 8.3 Manual de incidentes

#### 8.3.1 Job se quedo en RUNNABLE eternamente

**Sintoma**: `aws batch describe-jobs --jobs <id>` muestra `status =
RUNNABLE` por mas de 10 min sin pasar a `STARTING`.

**Por que pasa**: no hay capacity Spot en `us-east-1a` para
`c6i.2xlarge`, o tu quota de vCPUs esta llena.

**Que mirar**:

```bash
# El CE usa name_prefix (#3.7.3.b), asi que el nombre lleva sufijo: se resuelve
# por prefijo en vez de hardcodearlo.
CE_SPOT="$(task batch:status   # confirmar en que queue esta el job y desde cuando

aws batch describe-compute-environments \
    --query "computeEnvironments[?starts_with(computeEnvironmentName,'ml-training-ce-spot')].computeEnvironmentName | [0]" \
    --output text)"

aws batch describe-compute-environments \
    --compute-environments "$CE_SPOT" \
    --query 'computeEnvironments[0].status' --output text

aws service-quotas get-service-quota \
    --service-code ec2 \
    --quota-code L-1216C47A \
    --query 'Quota.Value'

aws ec2 describe-spot-instance-requests \
    --filters Name=state,Values=open,active \
    --query 'SpotInstanceRequests[].[InstanceType,State,Status.Code]' --output table
```

**Fix**:
- Si quota llena: pedir aumento (Capítulo 3.4).
- Si no hay capacity Spot: cancelar el job y resubmit con
  `tuning=prod_xl` (lo manda a la queue On-Demand). O esperar.

#### 8.3.2 MLflow 403 "Invalid Host header"

**Por que pasa**: MLflow 3.x rechaza todo `Host:` que no esté en `--allowed-hosts`, y **pasar el
flag reemplaza la lista default** (que traía `localhost` y los rangos privados `10.*`). Si el 403 lo
tiran los health checks —no un cliente— la task nunca queda healthy: el del container manda
`Host: localhost:5000` y el del ALB manda la IP de la task. Un dominio custom también hay que
agregarlo.

**Fix**: editar el `--allowed-hosts` de `modules/mlflow/ecs.tf` (#3.5.2.e) y
`task infra:apply TARGET=module.mlflow`. La lista mínima que funciona está en ese bloque.

#### 8.3.3 RDS "too many connections"

**Por que pasa**: `db.t4g.small` (default actual) tiene maximo ~200
conexiones. Ademas del trainer de Batch (cada variedad en paralelo abre
~5, worker pool), ahora la **API** mantiene su pool a la base `forecasts`
(mismo RDS). Si lanzas muchas variedades en paralelo con la API tambien
sirviendo, podes acercarte al techo.

**Fix temporal**: cancelar jobs activos en Batch hasta que el conteo baje.
**Fix permanente**: bajar el `pool_size`/`max_overflow` de la API (SQLAlchemy)
y/o subir `rds_instance_class` a `db.t4g.medium` (4 GB, ~400 conexiones) en
`terraform.tfvars`. (Con `db.t4g.micro`, 1 GB, el techo era ~85 — por eso el
default del stack completo es `small`.)

#### 8.3.4 Spot interrupt mid-training

**Sintoma**: job en FAILED con `statusReason = "Host EC2 ..."`.
**Por que pasa**: AWS necesito tu c6i.2xlarge para otro customer.
**Que pasa automaticamente**: `retry_strategy.attempts = 1` + filtro
`Host EC2*` (Parte 3.7.3). El job se re-encola en otra instancia.
**Que hace falta a mano**: nada si pasa una vez. Si pasa
sistematicamente (3+ jobs FAILED por Spot en un dia), considerar:

- Cambiar a `tuning=prod_xl` para esa variedad (queue OD).
- Ver `Best practices > Capacity` en consola Batch — quizas la AZ tiene
  presion. Cambiar `instance_type` a alternativa (`c6a.2xlarge`, `m6i.2xlarge`).

#### 8.3.5 `task infra:apply` falla con state lock

**Sintoma**: `Error acquiring the state lock` con un `LockID`.

**Por que pasa**: otra invocacion de `terraform apply` esta corriendo
(o crasheo sin liberar lock). Con `use_lockfile=true` (Parte 2.1) el lock
es un objeto `envs/prod/terraform.tfstate.tflock` en el bucket de tfstate.

**Fix**:

```bash
aws s3 ls "s3://${PROJECT}-tfstate-${ACCOUNT_SUFFIX}/envs/prod/" | grep tflock

aws s3 cp "s3://${PROJECT}-tfstate-${ACCOUNT_SUFFIX}/envs/prod/terraform.tfstate.tflock" -

LOCK_ID="reemplazar-con-el-id-real"
task infra:force-unlock LOCK_ID="$LOCK_ID"
```

#### 8.3.6 S3 sync del trainer falla con 403

**Por que pasa**: el job-role no tiene `s3:PutObject` sobre
`artifacts_bucket`, o el bucket esta en otra region.

**Que mirar**:

```bash
aws iam list-role-policies --role-name ml-training-job-role
POLICY_NAME="reemplazar-con-el-nombre-real"
aws iam get-role-policy --role-name ml-training-job-role --policy-name "$POLICY_NAME"
```

**Fix**: en Parte 3.7.2 el inline policy `job_s3` ya cubre PutObject
sobre el bucket. Si falla, verificar que el bucket creado matchea
`var.artifacts_bucket`.

#### 8.3.7 Job arranca pero MLflow esta apagado (fuera de ventana)

**Por que pasa**: lanzaste un train fuera de Mi+Ju 08-16 PET. El cron
de stop apago MLflow (Fargate desired_count=0). El trainer intenta
conectar a `tracking_uri` y obtiene timeout.

> Si el stack ya paso por el `teardown` del jueves, MLflow no esta apagado sino
> **destruido**: `task wake` no alcanza; sigue #8.6 (plan de recuperación +
> restaura el RDS del backup). Y si levantas fuera de ventana, ojo con `keepstop`
> (#3.10.2.b): cada 6h re-para el RDS si lo encuentra encendido fuera de horario.

**Fix manual** (sin parche de auto-wake integrado):

```bash
task wake
task batch:train VARIETIES=POP
```

> **Solucion permanente**: implementar auto-train on push con
> wake + cool-down). Ese workflow invoca Lambda scheduler antes del
> train y apaga 10 min despues si MLflow estaba abajo. La ampliacion
> de permisos del role `gha-train` para invocar el scheduler queda pendiente en este repo.

#### 8.3.8 Cold-start de RDS lento el primer request

**Por que pasa**: RDS post-`start_db_instance` tarda ~5 min en estar
disponible. El primer query desde MLflow puede demorar 10-20s extra
por warm-up de buffers.

**Que NO hacer**: no agregues timeout corto en el container — vas a
matar conexiones legitimas. **Que hacer**: el healthcheck del task
def tiene `startPeriod = 60`; aumentalo si tu RDS warmup es
consistentemente mas lento.

### 8.4 Shutdown limpio DENTRO del job de training

**Por que importa**: si Batch te interrumpe (Spot) o vos cancelas el
job, el contenedor recibe `SIGTERM`. El trainer tiene 30s para
limpiar antes de `SIGKILL`. Si en ese momento estabas en medio de
`mlflow.log_model`, el modelo queda corrupto o el run en estado
`RUNNING` para siempre.

El Dockerfile ya tiene `tini` y `STOPSIGNAL SIGTERM` (3.0.5 contracts).
`tini` reenvia el SIGTERM al child Python.

**Que falta en el codigo Python**: un handler de SIGTERM. Patch
opcional:

```python
import signal

def _graceful_exit(signum, _frame):
    import logging
    logging.getLogger().warning("SIGTERM recibido — abortando run en limpio")
    try:
        import mlflow
        if mlflow.active_run():
            mlflow.set_tag("mlflow.runStatus", "KILLED")
            mlflow.end_run(status="KILLED")
    except Exception:
        pass
    import sys
    sys.exit(143)

signal.signal(signal.SIGTERM, _graceful_exit)
```

**Por que NO matar el archivo con `pkill` o `kill -9`**: SIGKILL no
es interceptable. Cualquier estado a medio escribir queda corrupto.

### 8.5 Pausa con backup y ensayo de restauración aislada

El ciclo vigente conserva DB, secretos, tablas de coordinación, DNS, ALB y red. Evita destruir
el bucket protegido de logs dentro de `module.mlflow` o perder las credenciales necesarias
para una restauración. La red y almacenamiento conservados siguen teniendo costo (#9).

```bash
task teardown
```

La tarea de #4 cierra admisión bajo lock, drena Batch/ECS, crea y verifica el snapshot y
vuelve a detener RDS. Si falla un paso, termina con error; no destruye la base. El snapshot
`available` acredita existencia, **no recuperabilidad**. Completa el ensayo siguiente después
de contar con un candidato aprobado y al menos una predicción de prueba persistida.

#### 8.5.1 Crear una restauración aislada sin cambiar el endpoint productivo

En mantenimiento (#8.0), registra último run aprobado, versión/modelo, último forecast y
fecha UTC del corte. Conserva el snapshot exacto y el manifest. No podes un snapshot que
sea la única copia respaldando ese registro de aceptación.

```bash
source tasks/lib/snapshot.sh
export SNAPSHOT_ID=$(latest_snapshot "${PROJECT}-mlflow")
export DRILL_ID="${PROJECT}-restore-drill-$(date -u +%Y%m%d%H%M%S)"
python - <<'PY_RESTORE'
import os, time, json, boto3
rds = boto3.client('rds')
source = rds.describe_db_instances(DBInstanceIdentifier=os.environ['PROJECT']+'-mlflow')['DBInstances'][0]
snapshot = rds.describe_db_snapshots(DBSnapshotIdentifier=os.environ['SNAPSHOT_ID'])['DBSnapshots'][0]
if snapshot['Status'] != 'available' or snapshot['DBInstanceIdentifier'] != source['DBInstanceIdentifier']:
    raise RuntimeError('Snapshot no corresponde a la base esperada')
start = time.time()
rds.restore_db_instance_from_db_snapshot(
    DBInstanceIdentifier=os.environ['DRILL_ID'], DBSnapshotIdentifier=snapshot['DBSnapshotIdentifier'],
    DBInstanceClass=source['DBInstanceClass'], DBSubnetGroupName=source['DBSubnetGroup']['DBSubnetGroupName'],
    VpcSecurityGroupIds=[g['VpcSecurityGroupId'] for g in source['VpcSecurityGroups']],
    PubliclyAccessible=False, MultiAZ=False, DeletionProtection=True,
    Tags=[{'Key':'Project','Value':os.environ['PROJECT']},{'Key':'Purpose','Value':'restore-drill'}])
rds.get_waiter('db_instance_available').wait(DBInstanceIdentifier=os.environ['DRILL_ID'])
restored = rds.describe_db_instances(DBInstanceIdentifier=os.environ['DRILL_ID'])['DBInstances'][0]
print(json.dumps({'drill': restored['DBInstanceIdentifier'], 'host': restored['Endpoint']['Address'],
                  'snapshot_utc': snapshot['SnapshotCreateTime'].isoformat(),
                  'db_restore_seconds': time.time()-start}))
PY_RESTORE
```

No cambies Route 53, los secrets ni las URI de producción. Si el waiter vence, consulta esa
instancia antes de repetir: no crees otra por asumir que la primera no existe.

#### 8.5.2 Verificar las tres bases con la tarea de administración existente

El task definition de #3.5.93 ya tiene conectividad, CA y permiso para leer secrets. Sobrescribe
solo el comando y PGHOST para hacer lecturas en la copia; no ejecutes el bootstrap de roles
contra esta restauración antes de comprobar que las credenciales respaldadas funcionan.

```bash
python - <<'PY_DRILL'
import json, os, subprocess, boto3

def output(name):
    return json.loads(subprocess.check_output(['terraform','-chdir=infra/envs/prod','output','-json',name],text=True))
rds = boto3.client('rds')
restored = rds.describe_db_instances(DBInstanceIdentifier=os.environ['DRILL_ID'])['DBInstances'][0]
probe = r"""
import os, json, boto3, psycopg2
from psycopg2 import sql
sm=boto3.client('secretsmanager')
password=sm.get_secret_value(SecretId=os.environ['ADMIN_SECRET'])['SecretString']
for database, tables in [('mlflow',['runs','model_versions']),('mlflow_auth',['users']),('forecasts',['forecasts'])]:
    with psycopg2.connect(host=os.environ['PGHOST'],dbname=database,user='mlflow',password=password,
        sslmode='verify-full',sslrootcert='/etc/ssl/certs/rds-global-bundle.pem',connect_timeout=10) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            for table in tables:
                cur.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table)))
                count=cur.fetchone()[0]
                if count == 0:
                    raise RuntimeError('Falta evidencia de aceptación: '+database+'.'+table)
                print(json.dumps({'database':database,'table':table,'rows':count}), flush=True)
"""
ecs=boto3.client('ecs');cluster=output('ecs_cluster_name')
result=ecs.run_task(cluster=cluster,taskDefinition=output('database_bootstrap_task'),launchType='FARGATE',
    networkConfiguration=output('database_bootstrap_network'),overrides={'containerOverrides':[{
    'name':'bootstrap','command':[probe],'environment':[{'name':'PGHOST','value':restored['Endpoint']['Address']}]}]})
if result.get('failures') or len(result.get('tasks',[])) != 1:
    raise RuntimeError('No inició el probe')
arn=result['tasks'][0]['taskArn']
ecs.get_waiter('tasks_stopped').wait(cluster=cluster,tasks=[arn])
result=ecs.describe_tasks(cluster=cluster,tasks=[arn])
if result.get('failures') or len(result.get('tasks',[])) != 1:
    raise RuntimeError('No se pudo observar el probe')
containers=result['tasks'][0]['containers']
if len(containers)!=1 or containers[0].get('exitCode')!=0:
    raise RuntimeError('Restore no aceptado; consultar logs del probe')
print('Lecturas del restore OK; evidencia en task',arn)
PY_DRILL
```

Compara los conteos con el corte registrado, además de recuperar los IDs aprobados y el último
forecast. Usa la identidad reader de MLflow para descargar el modelo protegido y comprobar
sus hashes (#6.0.1); S3 conserva esos artifacts y sus versiones. Una DB restaurada sin el
artefacto correspondiente no permite recuperar serving. Registra por separado:

| Medición | Cómo se cierra |
|---|---|
| RPO observado | Diferencia entre último dato confirmado antes del incidente y último dato recuperado; no solo edad del snapshot |
| Tiempo de DB | Desde restore solicitado hasta lecturas correctas del probe |
| RTO del servicio | Desde incidente simulado hasta login, carga de modelo y predicción correcta tras recuperación (#7.6) |
| Integridad | IDs/conteos, alias/versión/run, hashes de artifacts y credenciales recuperadas |

El ensayo aislado de DB no acredita por sí solo el RTO completo. Completa #8.6 en el entorno
de ensayo cuando midas recuperación integral. Documenta el resultado con responsable y fecha.

Después de guardar evidencia, retira **solo la instancia de ensayo**:

```bash
aws rds modify-db-instance --db-instance-identifier "$DRILL_ID" --no-deletion-protection --apply-immediately
aws rds wait db-instance-available --db-instance-identifier "$DRILL_ID"
aws rds delete-db-instance --db-instance-identifier "$DRILL_ID" --skip-final-snapshot
aws rds wait db-instance-deleted --db-instance-identifier "$DRILL_ID"
```

El snapshot original y producción permanecen conservados.

### 8.6 Volver de una pausa y recuperar una pérdida real

Después de la pausa de #8.5:

```bash
task rebuild
task prod:status
```

Comprueba login y #7.6. Para una **DB perdida**, con state, secretos y artifacts preservados:
configura `SNAPSHOT` con el ID verificado del ensayo y ejecuta `task ops:apply-restore
SNAPSHOT=ID_VERIFICADO`. Esta tarea solo prepara el plan; revisa y ejecuta `task infra:apply`.
El JSON `restore.auto.tfvars.json` mantiene servicios detenidos. Verifica credenciales/roles
con #4.5.2.a, cambia en ese JSON `database_bootstrap_complete` a true y revisa/aplica otro plan.
Conserva el `rds_snapshot_identifier` utilizado: quitarlo sin revisar puede proponer reemplazar
la instancia. Verifica identidades persistidas sin recrearlas por intuición y completa #7.6.

Para medir RTO integral sin alterar producción, materializa esta misma guía con PROJECT,
backend, dominio, secrets y buckets independientes; usa copias verificadas de DB y artifacts
y no reutilices el estado ni el hostname productivos. Una contraseña o un artefacto faltante
es un fallo del ensayo que se resuelve antes de autorizar recuperación real.

### 8.7 Retiro definitivo y protecciones de retención

No forma parte del ciclo semanal. Define qué datos conservarás y exporta el registro de
aceptación, snapshots probados, artifacts versionados, inventario de secretos y state cifrado.
Detén productores con #8.0. Las tablas de coordinación y el bucket de logs tienen
`prevent_destroy=true`: el primer plan de retiro debe rechazar su borrado.

Solo después de aprobar el inventario de retiro, cambia los `prevent_destroy` de los recursos
seleccionados y la protección de RDS en los bloques originales. Aplica primero la modificación
de protección mediante plan revisado. Prepara después `task destroy`, revisa `retirement.tfplan`
y, si coincide exactamente con el inventario, aplica ese archivo:

```bash
terraform -chdir=infra/envs/prod apply retirement.tfplan
```

Los buckets versionados no vacíos requieren una decisión explícita sobre **todas sus versiones**;
no uses purgas genéricas de cuenta. Conserva state y OIDC hasta concluir el inventario; OIDC
puede ser compartido por otros proyectos. Un error de AWS impide declarar la cuenta limpia.
Las tareas históricas que vaciaban buckets antes de revisar el plan no son el flujo vigente.

### 8.8 Verificar el resultado operativo

En pausa: admisión cerrada, mantenimiento activo, jobs terminales, ECS a cero, RDS stopped y
snapshot disponible. ALB, NAT, almacenamiento, secrets, DNS y logs permanecen facturables.
Al volver: scheduler completado, ECS estable, login válido y predicción con identidad aprobada.
En retiro: compara el inventario final con el aprobado, incluyendo recursos retenidos; no
confundas un recurso retenido deliberadamente con un residuo ni un error de consulta con cero.

---

## Parte 9 — Costos detallados

> **Alcance de estos números:** las tablas conservadas describen el escenario histórico de
> destrucción semanal, con precios supuestos; no son una cotización vigente ni el costo del
> ciclo actual. `sleep` y `teardown` ahora conservan ALB, NAT, RDS storage, secrets y logs.
> Presupuesta esas horas retenidas (hasta el mes completo), más DynamoDB, Cognito y DNS.
> Recalcula en AWS Pricing Calculator para tu región/fecha y valida con Cost Explorer antes
> de aceptar presupuesto. Los totales históricos de ~$27/$1 no son metas ni garantías.


> [!IMPORTANT]
> Los importes son una estimación de referencia, no una cotización. Antes de
> desplegar, recalcular en AWS Pricing Calculator para la región, fecha, moneda
> y patrón reales. Incluir ALB LCU, NAT por hora y por GB, IPv4 pública,
> almacenamiento y snapshots RDS, CloudWatch ingestion/retention, métricas
> custom, ECR, transferencia inter-AZ e impuestos. Los tiempos de uso también
> deben salir de Cost Explorer, no de una suposición permanente de 69 horas.

> **En esta Parte: CONSULTAR. No hay comandos que ejecutar** (salvo habilitar Cost Explorer una vez).
> **Lo único accionable**: el escenario base es **~$27/mes** (#9.1) y depende de hacer el teardown
> semanal. Si no lo hacés, son ~$195/mes (#9.2).

### Mapa del camino — Parte 9

**Para que los números sean tuyos y no míos**: habilitá Cost Explorer una vez (Billing → Cost
Explorer → Enable) y verificá que los tags estén puestos con
`aws ce get-cost-and-usage --group-by Type=TAG,Key=Project` (debe mostrar `ml-training`).

```mermaid
flowchart TD
    Q([Tu pregunta de costos])

    subgraph Base[Presupuesto base]
        B1["Operar normal Mi+Ju 08-16<br/>≈ <b>$27/mes</b><br/>→ 9.1"]
    end

    subgraph Alt[Escenarios alternativos]
        A1["Hibernado (tear-down) ≈ $3/m<br/>(NAT liberado en teardown)<br/>→ 9.2"]
        A2["24/7 ≈ $195/m<br/>→ 9.2"]
        A3["No-NAT (VPC endpoints) ≈ $36/m<br/>→ 9.2"]
        A4["Multi-AZ RDS +$13/m<br/>→ 9.2"]
        A5["TLS + custom domain +$1/m<br/>→ 9.2"]
    end

    subgraph Delta[Delta por modo lifecycle]
        D1["Matriz 13 items × 3 modos<br/>(STAND-UP/TEAR-DOWN/DESTROY)<br/>→ 9.3"]
    end

    subgraph Futuro[Optimizaciones futuras]
        F1["VPC endpoints (post 60d)<br/>S3 Intelligent-Tiering<br/>ECR scan policies<br/>Fargate Spot MLflow<br/>→ 9.4"]
    end

    Q --> Base
    Q --> Alt
    Q --> Delta
    Q --> Futuro

    style B1 fill:#d1ecf1,stroke:#0c5460
```

**Tres cosas para leer estas tablas sin equivocarte:**

- **Encendido ≠ existencia.** Fargate y el cómputo del RDS facturan las ~69h que el scheduler los
  tiene arriba; el ALB y el NAT facturan las ~139h que el stack **existe**, apagado incluido — y 720h
  si te olvidás del `teardown` del jueves. Ese olvido son ~$42/mes.
- **El item más caro operando es Fargate** ($18.84/mes, ~48%), repartido en 3 tasks. Para bajarlo:
  recortá la ventana de 12h o apagá `ui` cuando no la uses.
- Los números asumen 10 trainings/mes y 5 GB en S3. Validá contra Cost Explorer (±20% de #9.1) y no
  toques #9.4 hasta tener 60 días de operación real.

### 9.1 Escenario lockeado: ciclo miércoles+jueves 08-16 PET — ~$27/mes

Hay **dos relojes distintos** y confundirlos es el error clásico al estimar:

| Reloj | Qué factura | Horas/mes |
|---|---|---|
| **Existencia** — el recurso existe en la cuenta | ALB, NAT GW, storage del RDS | ~139h (miércoles 08:00 → jueves 16:00 = 32h/semana × 4.3) |
| **Encendido** — el scheduler lo tiene arriba | Fargate ×3, cómputo del RDS | ~69h (8h × 2 días × 4.3) |

La diferencia son las ~16h de la noche del miércoles: el ALB y el NAT siguen
facturando (existen) mientras el scheduler tiene Fargate en 0 y el RDS parado.
Es exactamente lo que el auto-stop ahorra en este ciclo — nada más.

Asume además: 10 trainings/mes (1h cada uno), 5 GB de S3, ~3 GB de ECR (4 repos).

| Item | Calculo | Mensual (USD) |
|---|---|---|
| S3 (5 GB Standard) | 5 × $0.023 | $0.12 |
| S3 (versiones no-current con lifecycle 90d) | ~10 GB | $0.23 |
| ECR (~3 GB, 4 repos) | 3 × $0.10 | $0.30 |
| RDS db.t4g.small (69h encendido; hostea MLflow + forecasts) | 69 × $0.032 | $2.21 |
| RDS storage (20 GB gp3, solo mientras la instancia existe) | 20 × $0.115 × (139/720) | $0.44 |
| RDS snapshots (retencion 6 = ~6 semanas, ~10 GB) | 10 × $0.095 | $0.95 |
| Fargate MLflow (**1 vCPU, 3 GB** tras el rightsizing de #9.4.2, 69h) | 69 × ($0.04048 × 1 + $0.004445 × 3) | $3.71 |
| Fargate API (1 vCPU, 2 GB, 69h) | 69 × ($0.04048 × 1 + $0.004445 × 2) | $3.41 |
| Fargate UI (0.5 vCPU, 1 GB, 69h) — corre en **FARGATE_SPOT** (~70% más barato; el monto listado es el techo on-demand) | 69 × ($0.04048 × 0.5 + $0.004445 × 1) | $1.70 |
| ALB (139h de existencia, no 720) | 139 × $0.0225 | $3.13 |
| ALB LCU | <0.5 LCU promedio | $0.15 |
| NAT Gateway (139h de existencia, no 720) | 139 × $0.045 | $6.25 |
| NAT egress data | 10 GB | $0.45 |
| EC2 Spot c6i.2xlarge (10 jobs × 1h) | 10 × $0.102 | $1.02 |
| Lambdas (negligible) | ~1000 invocs/mes | $0.10 |
| EventBridge | ~50 events/mes | $0.10 |
| SNS | ~10 publishes/mes | $0.01 |
| CloudWatch Logs (14d retention, 1 GB) | 1 × $0.50 | $0.50 |
| CloudWatch Custom Metrics (N MAPE + 3 base; N=6 ejemplo) | (N+3) × $0.30 | $2.70 |
| CloudWatch PutMetricData API | ~10k calls/mes | $0.01 |
| Data transfer (ALB out a Internet) | 5 GB | $0.45 |
| **Total** | | **~$27** |

> **Notas del calculo**:
> - **Custom Metrics $0.30/serie**: cobro por metrica unica (combinacion
>   namespace + name + dimensiones). MAPE con `dim=variety` genera **N
>   series** (una por variedad en `var.varieties`) + 3 metricas base de
>   Batch/ALB = **N+3 series**. El ejemplo usa N=6 (default actual) → 9
>   series × $0.30 = $2.70. Si cambias `varieties`, este item escala
>   lineal: cada variedad nueva = +$0.30/mes. Si tu trafico de
>   PutMetricData superara 1M calls/mes, sumar $0.01/1000 calls
>   (despreciable aca).
> - **Data transfer ALB out 5 GB**: trafico de la UI MLflow + la UI React + el
>   dashboard React (`/app/`) + el Swagger de la API (`/docs`) hacia tu
>   browser desde Internet. NO se cuenta el egress AWS→AWS (Batch→S3, ECS→RDS,
>   UI→API por service discovery) porque va por la VPC interna sin costo. El
>   item "NAT egress 10 GB" de arriba ya cubre lo que SALE de la VPC.
> - **App stack (API + UI) = ~+$6/mes** sobre el escenario training-only: las dos tasks Fargate
>   ($3.41 + $1.70) prendidas las mismas 69h del scheduler, mas el delta de RDS micro→small (~+$1.1)
>   por hostear tambien `forecasts`. Con `api_preload_models=true` o `api_memory=4096`, la linea
>   "Fargate API" escala proporcional (+2 GB × 69h × $0.004445 ≈ +$0.6/mes).

**Por que el numero bajo de ~$75 a ~$27**, en cuatro movimientos:

| Movimiento | Delta | Acumulado |
|---|---|---|
| Baseline anterior (L-V 08-12, ALB+NAT 24/7) | — | $75 |
| **Teardown semanal**: ALB+NAT pasan de 720h a ~139h de existencia | **−$41** | $34 |
| **Ventana 8h × 2 dias** (69h encendido, antes 80h) | −$2 | $32 |
| **Rightsizing MLflow** 2 vCPU/4 GB → 1 vCPU/3 GB (#9.4.2) | −$3 | $29 |
| **Retiro del service `reports`** (ADR-006): un Fargate Spot + su repo ECR menos | −$2 | **$27** |

El 90% del ahorro vino del primer movimiento. ALB + NAT eran $48.60/mes —el 65%
del total— porque facturaban 24/7 **aunque el scheduler apagara todo lo demas**:
el auto-stop nunca los toco. Destruirlos cada jueves es lo que mueve la aguja.

Los otros dos son de segundo orden pero baratos de aplicar (dos numeros en
`envs/prod`, cero cambios de arquitectura). Post-rightsizing el reparto queda
mas parejo: Fargate $8.83 (33%), red $9.38 (35%), el resto observabilidad y
storage — ya no hay un item dominante que atacar.

### 9.2 Comparativa con escenarios alternativos

| Escenario | Cambio vs default | Costo total/mes | Cuando elegirlo |
|---|---|---|---|
| **Hibernado** | tear-down (sección 8.5; libera NAT vía `enable_nat=false`) | ~$3 | Las 5 semanas/mes que el stack no existe |
| **Default (lockeado)** | Ciclo Mi+Ju 08-16 PET + teardown semanal + MLflow rightsizeado | **~$27** | Operacion normal |
| **Ventana 12h (corte 20:00)** | `work_end_hour_local = 20` | ~$37 | Si necesitás las tardes; +$2/mes por hora de ventana |
| **Sin teardown** | Mismo scheduler, pero el stack queda parado en vez de destruido (ALB+NAT 24/7) | ~$71 | Nunca: son $42/mes de red ociosa |
| **24/7** | Scheduler OFF, stack (MLflow+API+UI) + RDS siempre on | ~$183 | Equipo distribuido multi-timezone |
| **No-NAT** | VPC endpoints en vez de NAT GW (hardening, futuro) | ~$36 | Trafico NAT < 10 GB/mes |
| **Multi-AZ RDS** | RDS Multi-AZ (hardening, futuro) | +$13 sobre default | Compliance / SLA estricto |
| **TLS + Custom Domain** | Route 53 zone + ACM cert (hardening, futuro) | +$1 sobre default | Exposicion publica |

### 9.3 Matriz de costos por modo de lifecycle

Tabla resumen que cruza los 4 modos (STAND-UP / TEAR-DOWN / DESTROY) con
los recursos: util para razonar "cuanto bajo apagando X" antes de
ejecutar `task teardown` o `task destroy` (los modos en si estan
documentados en secciones 8.5 a 8.7).

| Recurso | STAND-UP (operando) | TEAR-DOWN (hibernado) | DESTROY (vacio) |
|---|---|---|---|
| S3 (todos los buckets, ~5 GB) | $0.12 | $0.12 | $0 |
| ECR (4 repos, ~3 GB) | $0.30 | $0.30 | $0 |
| RDS db.t4g.small (Mi+Ju 08-16 PET ≈ 69h/mes) | $2.21 | $0 (destruido) | $0 |
| RDS allocated storage (20 GB gp3, prorrateado 139/720h) | $0.44 | $0 (instancia destruida) | $0 |
| RDS snapshots manuales (retencion 6 ≈ 6 semanas, ~10 GB) | $0.60 | $0.60 | $0 |
| ECS Fargate MLflow (1 vCPU, 3 GB, 69h/mes) | $3.71 | $0 | $0 |
| ECS Fargate API (1 vCPU, 2 GB, 69h/mes) | $3.41 | $0 | $0 |
| ECS Fargate UI (0.5 vCPU, 1 GB, 69h/mes) | $1.70 | $0 | $0 |
| ALB (139h de existencia) | $3.13 | $0 (borrado) | $0 |
| NAT Gateway (139h de existencia) | $6.25 | $0 (liberado vía `enable_nat=false`) | $0 |
| Batch EC2 (Spot c6i.2xlarge, ~10 jobs/mes × 1h) | $1.02 | $0 | $0 |
| Lambdas (negligible) | $0.10 | $0.10 | $0 |
| EventBridge / SNS / CloudWatch | $3.30 | $0.30 | $0 |
| Data transfer (NAT egress + ALB) | $0.90 | $0 | $0 |
| **Total mensual** | **~$27** | **~$1** | **$0** |

> **Ojo con la columna TEAR-DOWN**: no es un escenario alternativo al STAND-UP,
> es la otra mitad del mismo mes. En el ciclo Mi+Ju convivís con las dos: ~32h
> por semana en STAND-UP y el resto en TEAR-DOWN. El ~$27 de #9.1 **ya integra
> las dos columnas** — no las sumes.

> La suma directa de esta tabla da ~$39; los ~$40 de sección 9.1 incluyen
> items consolidados aca: ALB LCU + S3 lifecycle de versiones. La columna
> hibernado NO cambia con el App stack: el scheduler escala API+UI a 0 igual
> que MLflow. Tabla pensada como **delta entre modos**, no como suma
> auditable — para esa ver sección 9.1.
>
> **NAT $0 en hibernado ya no es aspiracional**: `task teardown` lo libera con
> `enable_nat=false` (`terraform apply -target=module.network`), preservando
> VPC/subnets/SGs; `task rebuild`/`deploy` lo recrean (default `true`).

Si queres bajar mas el modo operando, ver sección 9.4. El orden de palancas
cambio con el ciclo semanal: ahora manda **Fargate** (#9.4.2), no la red.

### 9.3.1 Dimensionar con carga representativa y presupuesto por corrida aceptada

No elijas `PARALLEL` por el número de CPUs del host. El costo incluye variedades simultáneas,
folds exteriores/interiores, trials, ensemble K y refit; cada proceso puede duplicar matrices y
modelos en memoria. Mide RSS pico del árbol de procesos, duración, cola, reintentos, OOM y GB de
artefactos por variedad/perfil. Conserva los límites ya corregidos hasta contar con esas mediciones.

Antes de aumentar concurrencia, ejecuta una prueba con la variedad y tamaño de datos más exigentes;
compara percentiles de memoria/latencia con los límites ECS/Batch y las cuotas reales de la cuenta.
Reserva capacidad para API/MLflow durante entrenamiento. Usa un presupuesto explícito y registra
costo por corrida aceptada, incluyendo intentos fallidos y recursos fijos ALB/NAT/RDS/EBS/IPv4.

**Checkpoint:** carga representativa completada, margen documentado, alertas de presupuesto
probadas y dueño de la decisión. Las tablas monetarias históricas son ejemplos fechados, no una
cotización ni un motivo para eliminar controles. Cotiza región, horario, tráfico y retención reales
antes de contratar capacidad; no cambies arquitectura basándote en diferencias de pocos dólares
sin medir su efecto en recuperación y disponibilidad.


### 9.4 Optimizaciones adicionales (futuro)

**Por que se llaman "futuras" en vez de aplicarlas dia 1**: cada una
tiene un costo de ingenieria o un trade-off. Aplicarlas dia 1 te frena
sin que aporten valor hasta que la operacion tenga datos.

#### 9.4.1 VPC endpoints en vez de NAT — ⚠️ DEJO DE CONVENIR

**Con el ciclo semanal esta optimizacion se dio vuelta y ahora sale mas cara.**
Se documenta el porque para que nadie la re-proponga leyendo cifras viejas.

El calculo original comparaba contra un NAT 24/7 ($32/mes). Con `teardown`
semanal el NAT solo existe ~139h/mes → **$6.25**. Del otro lado, los endpoints
de tipo *interface* facturan **$0.01/h por endpoint y por AZ**:

| Opcion | Calculo | Mensual |
|---|---|---|
| NAT GW (hoy) | 139h × $0.045 | **$6.25** |
| 3 interface endpoints (ECR api, ECR dkr, Logs) × 2 AZ | 6 × 139h × $0.01 | **$8.34** |
| Ídem con 1 sola AZ (pierde HA) | 3 × 139h × $0.01 | $4.17 |

El endpoint de S3 es *gateway* y es gratis — vale la pena solo por el egress
($0.45/mes), no por el NAT. **Conclusion**: el teardown semanal ya capturo el
ahorro que perseguian los endpoints; migrar ahora costaria ~100 lineas de
Terraform para gastar ~$2 mas al mes, o ahorrar ~$2 resignando multi-AZ.
No hacerlo.

#### 9.4.2 Rightsizing de las tasks Fargate — ✅ APLICADO (MLflow)

Fargate era el 49% de la factura. Estas opciones **no tocan la arquitectura**:
son cambios de valor, sin mover subredes, ALB, capacity providers ni el ruteo
por path del #6.

| Cambio | Donde | Ahorro/mes | Estado |
|---|---|---|---|
| MLflow 2 vCPU/4 GB → **1 vCPU/3 GB** | `aws_ecs_task_definition.mlflow` (#3.5) | **−$3.10** | ✅ aplicado |
| API 1 vCPU/2 GB → 0.5 vCPU/1 GB | `api_cpu=512`, `api_memory=1024` | −$1.70 | ❌ no aplicar sin medir |

**Por que MLflow quedo en 3 GB y no en 2**: `mlflow server` levanta 4 workers
gunicorn por defecto (no pasamos `--workers`) y el trainer loguea 4 variedades
en paralelo. A ~300 MB de RSS por worker, 2 GB no deja margen para el buffer de
artifacts de `--serve-artifacts`. El GB extra cuesta $0.30/mes; un OOM a mitad
de un run de 1h cuesta mucho mas. Si aparece `OOMKilled` en el log group de
mlflow, el rollback es volver a `2048`/`4096`.

**Por que la API NO se toca**: carga pipelines sklearn en memoria. Con
`api_preload_models=true` o varias variedades cargadas, 1 GB puede OOM — y a
diferencia de MLflow, aca el fallo es cara al usuario. Ahorra $1.70; no vale
el riesgo sin medir el RSS real primero.

La palanca mas grande no es tecnica sino de politica: **cada hora que le sacas
a la ventana diaria son ~$2/mes** (1h × 2 dias × 4.3 semanas × $0.23/h de
Fargate+RDS). El corte ya esta en 16:00 (8h); bajarlo mas empieza a comerse la
jornada util.

> **Lo que NO se recomienda tocar** (romperia la arquitectura, no solo el costo):
> mover las tasks a subredes publicas para eliminar el NAT, sacar el ALB, o
> pasar MLflow a Spot (#9.4.5). Los tres ahorran entre $3 y $7 y a cambio
> rompen, respectivamente, el aislamiento en subredes privadas, el ruteo por
> path que convive con `/api/2.0/mlflow-artifacts/*` (invariante #6), y la
> durabilidad de los runs largos de training.

#### 9.4.3 S3 Intelligent-Tiering

Auto-tier `artifacts/` despues de 90d a Standard-IA (-50% storage).
**Por que no dia 1**: tu volumen S3 es ~5 GB. Ahorro real: <$0.5/mes.
No vale la pena hasta que pases los 100 GB.

#### 9.4.4 ECR scan policies

Borrar imagenes con vulnerabilidades CVSS > 7. **Por que no dia 1**:
genera ruido (la imagen base puede tener CVEs que upstream parchea
en semanas). Aplicar despues de la primera vuelta.

#### 9.4.5 Fargate Spot para MLflow

**La UI YA corre en FARGATE_SPOT** (~70% más barata; es stateless,
una interrupción solo reinicia la task). El cluster expone capacity providers
`FARGATE` + `FARGATE_SPOT`. **MLflow y API quedan on-demand a propósito**:
MLflow es crítico durante runs largos de training — si Spot lo reclama mid-run,
se pierde el run. 50-70% off Fargate, pero interrupcion = MLflow caido.
**Por que no día 1 para MLflow**: es path-critical para CI/CD; downtime mid-day
rompe tu workflow. Mover MLflow a Spot solo en envs/dev.

---

## Parte 10 — Aseguramiento MLOps y hardening mínimo

> **En esta Parte: completar la aceptación del perfil elegido en #1.3.**
> Seguridad, calidad y recuperación requieren evidencia antes de declarar producción; un
> laboratorio restringido conserva su clasificación y no se certifica como producción.
> **No cambia el stack**: no agrega orquestadores ni reemplaza nada. Suma los controles que faltan
> para poder *demostrar* seguridad, calidad y recuperación.
> **Checklist final en #10.8**: eso es lo que se firma para declarar un release productivo.

### 10.1 Dos perfiles explícitos

| Control | Laboratorio controlado | Producción expuesta |
|---|---|---|
| ALB | HTTP temporal, acceso restringido | HTTPS obligatorio; HTTP solo redirige |
| Autenticación | Red privada o CIDR de operador | Auth para MLflow, API, UI y reportes |
| Artifacts | Navegación local | Sin autoindex público; descarga autorizada |
| RDS | single-AZ aceptado | Según SLO: Multi-AZ o RTO de restore probado |
| Tests | smoke + unitarios mínimos | unitarios, contratos, integración y restore |
| Imágenes | tags de desarrollo | SHA/digest inmutable + SBOM + scan |
| Monitoreo | logs y fallo de jobs | SLO, servicio, data, modelo y costo |
| Promoción | manual controlada | gates + approval + alias + rollback |

**Decidí en cuál columna estás y sé honesto**: si falta un control de la columna productiva, el
sistema sigue siendo útil, pero **lo documentás como laboratorio o preproducción**, no como
producción.

### 10.2 Seguridad mínima

**Los 8 controles obligatorios antes de abrir el ALB a Internet.** Ninguno es opcional en el perfil
productivo:

1. **TLS antes de Internet.** Crear certificado ACM y listener HTTPS; el
   listener 80 solo devuelve redirect 301 a 443. Nunca enviar credenciales,
   datos de predicción o cookies por HTTP.
2. **Autenticar todos los paths.** Proteger MLflow, API y UI. No basta
   con `--allowed-hosts`: ese flag evita DNS rebinding, no autentica usuarios.
3. **No publicar artifacts crudos.** Eliminar `/artifacts/*` del listener
   público y el `autoindex` productivo. La API entrega descargas autorizadas o
   URLs S3 prefirmadas de vida corta.
4. **Separar identidades de base de datos.** El master de RDS se usa solo para
   bootstrap/rotación. MLflow recibe un usuario limitado a la DB `mlflow`; la
   API recibe otro limitado a `forecasts`. Cada credencial vive en un secret
   distinto.
5. **Tratar el state como secreto.** `random_password` y `secret_string`
   aparecen en Terraform state aunque estén marcados sensibles. Restringir
   lectura del bucket, cifrar, auditar con CloudTrail y no copiar el state a
   logs, PRs o artifacts de CI.
6. **OIDC sin wildcard.** Los roles aceptan solo `main` y
   `environment:production`. Una PR no recibe el rol de apply. Si se desea un
   plan remoto en PR, crear un tercer rol de solo lectura.
7. **IAM por prefijo.** El trainer lee el dataset y escribe solo sus prefijos.
   La API no recibe permisos S3 cuando descarga modelos mediante el proxy de
   MLflow. Batch nunca entra directamente a RDS.
8. **Secretos fuera de comandos y archivos temporales.** No exportar passwords
   a `/tmp` ni S3. Para DR, conservarlos en custodia independiente o rotarlos
   después de restaurar.

**Gate de red verificable**

```bash
aws rds describe-db-instances \
  --db-instance-identifier "${PROJECT}-mlflow" \
  --query 'DBInstances[0].PubliclyAccessible' --output text

aws ecs describe-services \
  --cluster "${PROJECT}-cluster" \
  --services mlflow api ui \
  --query 'services[].networkConfiguration.awsvpcConfiguration.assignPublicIp'

ALB_ARN=$(aws elbv2 describe-load-balancers --names "${PROJECT}-alb" \
  --query 'LoadBalancers[0].LoadBalancerArn' --output text)

aws elbv2 describe-listeners --load-balancer-arn "$ALB_ARN" \
  --query 'Listeners[].{Port:Port,Protocol:Protocol,Actions:DefaultActions[].Type}'
```

> **Nota** — Los tres comandos dependen de `$PROJECT`. Si la terminal es nueva,
> `source scripts/prod.env` antes (#2.0): sin esa variable los tres fallan con
> un nombre de recurso vacío, no con un error de permisos.

### 10.3 Suite de pruebas por riesgo

La suite local existente se ejecuta con `task check` y en `Deploy / lint`. Los contratos AWS
y las pruebas de recuperación se ejecutan al materializar esta guía. La lista siguiente
es un inventario de riesgos que debes contrastar con resultados, no una afirmación de
que todos los ensayos de integración ya pasaron.

No se persigue cobertura por vanidad: se prueban los contratos que pueden producir un modelo
silenciosamente incorrecto.

**Unitarias**

- selector de campeón: empate, NaN, candidato sin métrica y violación de gap;
- transformaciones: fit/transform estable, columnas y dtypes;
- métrica MAPE con cero/casi cero y métrica robusta complementaria;
- normalización del dispatcher y rechazo de payloads;
- función de promoción: primer champion, regresión, alias y validate-only.

**Anti-leakage**

- cada fold usa solo timestamps anteriores;
- lags y estadísticas se ajustan dentro del `Pipeline`;
- imputadores, scalers y selección de features no se fitean globalmente;
- el holdout final no participa en Optuna ni en selección de campeón.

**Contratos**

- schema del Excel por hoja;
- columnas requeridas, rangos, nulos, unicidad y monotonía temporal;
- signature MLflow contra el payload real de la API;
- roundtrip `.joblib` dentro de la imagen;
- compatibilidad trainer ↔ API con `models:/<name>@champion`.

**Integración**

- compose completo con Postgres + MLflow + API + UI;
- artifact upload/download a través de `mlflow-artifacts:/`;
- Batch smoke con IAM real y MLflow interno;
- promoción seguida de invalidación de cache y prediction smoke;
- restore de RDS + reconexión de artifacts S3.

**No declares un release productivo sin la evidencia de estas pruebas.** La suite local ya existe y se ejecuta en `Deploy / lint`; los ensayos de integración, serving y recuperación requieren sus evidencias específicas. No se deducen de que pytest pase.

### 10.4 Lineage de datos e idempotencia

El input canónico no debe ser solamente una key mutable. Al enviar un job:

1. el dispatcher ejecuta `HeadObject`;
2. captura `VersionId` y exige versionado activo;
3. pasa `S3_DATA_VERSION_ID` al job;
4. el trainer descarga esa versión exacta;
5. calcula SHA-256 completo después de descargar;
6. registra key, VersionId, hash, filas y fecha máxima del dataset en MLflow.

La identidad de admisión `request_key` combina payload normalizado (incluye variedad,
preset, paralelismo y retrain_token), bucket/VersionId y ARN con revisión de Batch. El job
recibe esa clave como `TRAINING_INVOCATION_ID`; el run añade SHA de datos y commit/digest.
La revisión fija también el código/configuración. Batch usa un intento por solicitud:
una interrupción requiere un reentrenamiento deliberado identificado, después de verificar
el estado terminal anterior. No se afirma que reanude Optuna ni un run interrumpido.

El JSON de EDA incluye `dataset_sha256`. `task train` ignora cualquier EDA cuyo
hash no coincide con el dataset actual y exige regenerarlo.

### 10.5 Release y supply chain

- Construir una sola vez en CI y promover el mismo SHA/digest.
- Registrar `image_digest` en cada run y en `/api/health`.
- No desplegar `latest` ni `stable` en producción.
- Conservar `.terraform.lock.hcl` y hashes de dependencias Python.
- Generar SBOM por imagen y guardar el resultado asociado al commit.
- Bloquear HIGH/CRITICAL corregibles según una excepción con responsable y
  fecha de expiración; `scan_on_push` por sí solo es informativo.
- Fijar actions de terceros por commit SHA en un entorno regulado.
- Actualizar base images y providers mediante PR con tests y rollback.

### 10.6 Observabilidad MLOps

CloudWatch + SNS ya existen; se amplían las señales, no la plataforma.

**Servicio**

- ALB 4xx/5xx, latencia p50/p95/p99 y targets unhealthy;
- desired/running tasks de ECS y reinicios;
- CPU/memoria de ECS, conexiones/CPU/storage de RDS;
- jobs Batch por estado, tiempo RUNNABLE, duración y reintentos;
- Lambda errors, throttles, duration y DLQ.

**Datos**

- freshness de la última observación;
- filas por variedad, nulos, valores fuera de rango y cambios de schema;
- hash/VersionId no observado anteriormente;
- distribución por ventana temporal.

**Modelo**

- versión y alias cargados;
- distribución de predicciones y features;
- PSI/KS como señales, no como verdad universal;
- error real cuando llega el label: MAPE + MAE/WAPE por variedad y ventana;
- cobertura y ancho de intervalos;
- staleness: días desde último entrenamiento aprobado.

**Negocio**

- volumen de predicciones;
- porcentaje de requests rechazados por contrato;
- sesgo sistemático por variedad;
- costo por training aprobado, no solo costo mensual de infraestructura.

Cada alarma tiene `owner`, severidad, umbral, ventana, acción y enlace a
runbook. Una métrica sin respuesta operativa definida es telemetría, no control.

#### 10.6.1 Cerrar el monitoreo con un caso observable

**Entrada:** versión aprobada, referencia de datos asociada a esa versión, ventana de
observación cerrada y responsable. En `/docs`, con Cognito, utiliza la operación de predicción
batch sin persistencia para comparar un lote válido representativo y un lote fuera de la
distribución habitual. Conserva las respuestas y la identidad de versión/run.

El servicio actual devuelve `drift` por fila y `batch_drift` cuando puede estimarlo. El mínimo
implementado para el lote es 30 filas; ese mínimo técnico no garantiza potencia estadística.
Si falta baseline, hay pocas filas o el cálculo falla, puede devolver null sin fallar la
predicción. **null significa no evaluado**, nunca ausencia de drift.

| Señal | Evidencia y regla de avance | Respuesta |
|---|---|---|
| Contrato | Caso con columnas/unidades/categorías válidas y caso inválido rechazado | Corregir origen/schema; no imputar para ocultar una ruptura |
| Freshness | Fecha máxima de observación y demora de etiquetas, por variedad | Pausar decisiones que dependan de datos vencidos |
| Drift de entrada | Baseline del modelo, ventanas, tamaño, PSI/KS/categorías y variables afectadas | Investigar estacionalidad/cambio operativo; no promover automáticamente |
| Calidad con labels | Unir prediction_id con observación real disponible después de predecir, sin duplicados y en la misma unidad | Comparar MAE/WAPE/MAPE y sesgo por variedad/versión |
| Intervalos | Cobertura empírica y ancho en etiquetas maduras, por segmento | Revisar calibración si cobertura cae o amplitud deja de ser útil |
| Disponibilidad | Petición autenticada válida, fallos, p95 y réplica/modelo observados | Aplicar runbook de servicio antes de atribuirlo al modelo |

Define umbrales, ventanas y cantidad mínima con el baseline **antes** de examinar resultados.
No confundas un p-value aislado con impacto operativo ni el MAPE OOF con error en producción.
La ingesta de etiquetas depende de tu sistema de negocio: documenta origen, clave, frecuencia,
fecha disponible y responsable. Sin etiquetas maduras registra `calidad no evaluable`.

Para cerrar la alarma existente MAPE, publica un valor sintético **en una copia de prueba**
de la alarma con otro nombre/dimensión, comprueba transición y recepción SNS y retírala.
No contamines la serie productiva con una degradación inventada. Para cada señal nueva
registra qué produce la métrica, qué alarma la consume, quién recibe y qué acción ejecuta.
Comprueba que falta de datos no se presenta como OK; ninguna lista de alarmas sustituye
la prueba de entrega y respuesta.

✅ **Salida:** evidencia del caso normal, caso rechazado/degradado, caso sin observabilidad,
notificación recibida y decisión del responsable. Puede continuar el desarrollo si falta una
fuente; la aceptación productiva de #10.8 permanece abierta hasta cubrirla.

### 10.7 SLO, RTO y RPO

Definirlos antes de elegir Multi-AZ:

| Objetivo | Perfil económico sugerido |
|---|---|
| Disponibilidad de UI/API en ventana | 99 % mensual durante Mi/Ju 08–16 PET |
| Latencia API | p95 bajo el umbral acordado con negocio |
| RPO metadata MLflow/forecasts | último snapshot verificado |
| RPO artifacts/datasets | 0 para objetos versionados no eliminados |
| RTO de recuperación por pérdida de DB | Objetivo acordado; medir hasta serving correcto con #8.5–#8.6 |
| RTO rollback de modelo | 10 min incluyendo cache + smoke |

Estos valores son ejemplos; se reemplazan por compromisos reales. El punto
experto es medirlos. Un snapshot que nunca se restauró no demuestra DR.

**Ejercicio trimestral**

1. restaurar el snapshot más reciente con otro identifier;
2. verificar primero las credenciales respaldadas; rotar después si procede;
3. comprobar experiments, aliases y tabla `forecasts`;
4. cargar un modelo desde S3 y ejecutar prediction smoke;
5. medir RTO/RPO;
6. destruir el entorno de prueba.

### 10.8 Checklist para declarar release productivo

Una checklist en texto no es un gate: nadie la corre y nada falla si se ignora.
Los ítems marcados **[auto]** abajo son verificables por CLI — viven en
`task ops:release-gate`, que sale con exit code ≠ 0 si alguno falla y es lo que
hay que exigir antes de declarar el release. El resto son juicios humanos y se
firman a mano.

📝 **CREAR/COPIAR `scripts/release_gate.py` antes de agregar su tarea:**

```python
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import boto3


def require(ok, label):
    if not ok:
        raise RuntimeError(label)
    print("OK", label)


def main():
    project = os.environ["PROJECT"]
    tf_dir = os.environ.get("TF_DIR", "infra/envs/prod")

    def output(name):
        return subprocess.check_output(
            ["terraform", "-chdir=" + tf_dir, "output", "-raw", name], text=True
        ).strip()

    manifest = json.loads(Path("release/manifest.json").read_text())
    expected = manifest["release_images"]
    require(set(expected) == {"trainer", "mlflow", "api", "ui"}, "manifest de cuatro imágenes")
    require(
        all(re.search(r"@sha256:[0-9a-f]{64}$", image) for image in expected.values()),
        "digests completos",
    )
    elb = boto3.client("elbv2")
    alb = elb.describe_load_balancers(Names=[project + "-alb"])["LoadBalancers"][0]
    listeners = elb.describe_listeners(LoadBalancerArn=alb["LoadBalancerArn"])["Listeners"]
    secure = [
        listener
        for listener in listeners
        if listener["Protocol"] == "HTTPS" and listener["Port"] == 443
    ]
    require(len(secure) == 1, "listener HTTPS 443")
    plain = [listener for listener in listeners if listener["Port"] == 80]
    require(
        len(plain) == 1
        and plain[0]["DefaultActions"][0]["Type"] == "redirect"
        and plain[0]["DefaultActions"][0]["RedirectConfig"]["Protocol"] == "HTTPS",
        "HTTP redirige a HTTPS",
    )
    rules = elb.describe_rules(ListenerArn=secure[0]["ListenerArn"])["Rules"]
    protected = set()
    for rule in rules:
        paths = [
            p
            for condition in rule.get("Conditions", [])
            if condition["Field"] == "path-pattern"
            for p in condition.get("PathPatternConfig", {}).get(
                "Values", condition.get("Values", [])
            )
        ]
        require(not any(p.startswith("/artifacts") for p in paths), "sin regla de artifacts crudos")
        if any(
            p.startswith(("/app", "/api/health", "/api/forecasts", "/api/varieties", "/docs"))
            for p in paths
        ):
            require(
                any(a["Type"] == "authenticate-cognito" for a in rule["Actions"]),
                "ruta de aplicación con Cognito",
            )
            protected.update(paths)
    require(
        any(p.startswith("/app") for p in protected)
        and any(p.startswith("/api/forecasts") for p in protected),
        "rutas UI/API protegidas presentes",
    )
    db = boto3.client("rds").describe_db_instances(DBInstanceIdentifier=project + "-mlflow")[
        "DBInstances"
    ][0]
    require(not db["PubliclyAccessible"], "RDS privado")
    ecs = boto3.client("ecs")
    services = ecs.describe_services(
        cluster=output("ecs_cluster_name"), services=["mlflow", "api", "ui"]
    )
    require(
        not services.get("failures") and len(services["services"]) == 3,
        "tres servicios observables",
    )
    for service in services["services"]:
        name = service["serviceName"]
        require(
            service["desiredCount"] == 1
            and service["runningCount"] == 1
            and service["pendingCount"] == 0,
            name + " estable",
        )
        require(
            service["networkConfiguration"]["awsvpcConfiguration"]["assignPublicIp"] == "DISABLED",
            name + " sin IP pública",
        )
        definition = ecs.describe_task_definition(taskDefinition=service["taskDefinition"])[
            "taskDefinition"
        ]
        images = [
            c["image"] for c in definition["containerDefinitions"] if c.get("essential", True)
        ]
        require(images == [expected[name]], name + " usa digest del manifest")
    batch = boto3.client("batch").describe_job_definitions(
        jobDefinitions=[output("job_definition_arn")]
    )["jobDefinitions"]
    require(
        len(batch) == 1 and batch[0]["containerProperties"]["image"] == expected["trainer"],
        "Batch usa digest y revisión aprobados",
    )
    require(batch[0]["retryStrategy"]["attempts"] == 1, "un intento por solicitud")
    print(
        "Gate técnico OK; adjuntar además auth negativa, serving, calidad, restore y SLO de #10.8"
    )


if __name__ == "__main__":
    main()
```

➕ **AGREGAR al final del `tasks:` existente en `tasks/ops.yml` (#4.1.6)**. Es la capa de aceptación; no reemplaza las tareas operativas anteriores.

```yaml
# tasks/ops.yml — gate de release productivo (#10.8)
  release-gate:
    desc: "Verificar recursos desplegados contra el manifest aprobado"
    cmds:
      - PROJECT={{.PROJECT}} TF_DIR={{.TF_DIR}} python -m scripts.release_gate
```

Este gate comprueba únicamente los controles técnicos expresados en su código. No certifica
restore, autenticación de todas las rutas, calidad del modelo ni aceptación productiva. La
comparación que siempre pasaba al contar snapshots fue retirada: la recuperación se acredita
con el ensayo y sus resultados de #10.7. Un `GATE OK` no permite omitir los ítems humanos.

```text
[ ] [auto] HTTPS activo y :80 solo redirige
[ ] autenticación en todos los paths públicos
[ ] [auto] /artifacts fuera del listener; autoindex desactivado
[ ] [auto] RDS no publicamente accesible
[ ] roles DB separados; master fuera de aplicaciones
[ ] OIDC restringido; PR sin rol de apply
[ ] lint, Terraform validate (offline y con backend) y smoke verdes
[ ] suite local verde y evidencias de integración de #10.3 registradas
[ ] [auto] cuatro imágenes desplegadas coinciden con los digests del manifest
[ ] SBOM y scan aceptado
[ ] pausa con backup -> vuelta -> pausa repetida sin perder credenciales, aliases ni datos
[ ] dataset key + VersionId + SHA completo registrados
[ ] signature e input example verificados contra API
[ ] gates automáticos + approval + @champion
[ ] rollback ensayado e invalida cache de API
[ ] alarmas de servicio, datos y modelo con owner
[ ] restore de RDS probado y RTO/RPO medidos
[ ] costo recalculado para región y fecha actuales
```

---

## Parte 11 — Troubleshooting (catalogo)

> **En esta Parte: BUSCAR tu error, nada más.** Son 17 errores que ya pasaron, con síntoma, causa y
> fix. **Buscá por fase (dónde rompió), no por el texto literal del error.**

### Mapa del camino — Parte 11

**Antes de abrir la tabla, corré estos 3 comandos** (1 minuto — resuelven la mayoría):

1. `aws sts get-caller-identity` — ¿estás autenticado en la cuenta correcta?
2. `echo "$AWS_REGION $PROJECT $ACCOUNT_SUFFIX"` — ¿tenés las env vars de Capítulo 3, sección 3.5?
3. `aws logs tail /aws/batch/ml-training --follow` (o el log group relevante) — ¿qué dice CloudWatch?

Si los 3 dan info esperada y aún así falla, ir al catálogo:

```mermaid
flowchart TD
    ERR([Algo rompió])

    subgraph TF[Terraform / infra apply]
        T1["#1 init: failed credentials"]
        T1b["#1b init: Missing region (terminal nueva)"]
        T2["#2 apply cuelga en RDS"]
        T3["#3 Lambda 'cannot be assumed' (race AWS)"]
        T10["#10 destroy network DependencyViolation"]
        T12["#12 secret cannot be deleted"]
    end

    subgraph BT[Batch / training]
        B4["#4 Job SUBMITTED 5+ min"]
        B5["#5 Trainer out of memory"]
        B15["#15 dispatcher 500 'variedades no permitidas'"]
        B17["#17 dispatcher jobId=null (IAM SubmitJob/TagResource)"]
        B83["cross-ref Parte 8: 8.3.1, 8.3.4"]
    end

    subgraph ML[MLflow / RDS / reporte]
        M6["#6 mlflow API request failed"]
        M7["#7 la UI no muestra el reporte"]
        M13["#13 RDS arrancó solo tras 7d"]
        M83["cross-ref Parte 8: 8.3.2, 8.3.3, 8.3.7"]
    end

    subgraph CI[CI/CD / ECR / OIDC]
        C8["#8 GHA Could not assume role"]
        C11["#11 ECR token expired"]
        C14["#14 Workflow Unable to locate credentials"]
    end

    subgraph OBS[Observabilidad / costos]
        O9["#9 Alarma mape-pop no dispara"]
        O16["#16 NAT GW caro"]
    end

    ERR --> TF
    ERR --> BT
    ERR --> ML
    ERR --> CI
    ERR --> OBS
```

**Si tu error no está en la tabla, los logs son la verdad**:
`aws logs tail /aws/batch/ml-training --follow` (training),
`/aws/lambda/ml-training-dispatcher` (Lambdas), `/ecs/ml-training/mlflow` (MLflow).
Si matchea también un caso de #8.3, leé ese primero: tiene el "por qué"; esta tabla es lookup rápido.

> **No asumas que el error es de la fase donde aparece.** "ECR push 403" puede ser token expirado
> (fila #11) **o** el rol `gha-deploy` sin `ecr:PutImage` (#3.11.2): mismo síntoma, fix distinto.
> Ante la duda, mirá IAM antes de re-loguear.
> **Agregá una fila** cada vez que un error te cueste más de 30 min:
> `docs: troubleshooting #N — <síntoma corto>`.

| # | Sintoma | Causa | Fix |
|---|---|---|---|
| 1 | `terraform init` falla con `failed to retrieve credentials` | `AWS_PROFILE` no exportado o profile inexistente | `aws sts get-caller-identity` para verificar; `$AWS_PROFILE = "..."`. |
| 1b | `terraform init` falla con `Missing region value` (o `bucket/key/use_lockfile` vacios) | Terminal nueva sin re-exportar sección 3.5; tipico al volver al proyecto despues de cerrar WSL | `echo "$AWS_REGION $PROJECT $ACCOUNT_SUFFIX"` — si alguno esta vacio, re-correr el bloque export de sección 3.5 antes del init. |
| 2 | `terraform apply` cuelga en `aws_db_instance.mlflow: Still creating...` por 15+ min | RDS create normal toma 8-12 min; si > 15 min hay un problema | Re-intentar; chequear subnet group AZs distintas; ver eventos en AWS console RDS |
| 3 | `aws_lambda_function: InvalidParameterValueException: The role defined for the function cannot be assumed by Lambda` | El role recien creado tarda en propagarse | `sleep 10 && terraform apply` (race-condition AWS) |
| 4 | Batch job en `SUBMITTED` por 5+ min | El CE no escalo todavia | Normal; espera. Si > 15 min, revisar quotas (8.3.1) |
| 5 | Trainer en log: `Error 28: out of memory` | OOM al cargar el Excel grande con todas las variedades | Bajar `parallel_varieties` a 1 (default), o subir job-def `memory` |
| 6 | Trainer en log: `mlflow.exceptions.MlflowException: API request failed` | MLflow apagado / cold-start | Esperar 5 min; verificar `aws_ecs_service.mlflow` desired=1 |
| 7 | La UI dice "Sin reporte disponible" / `GET /api/varieties/POP/dashboard` da 404 | La variedad no tiene modelo registrado, o el run no subio el artifact `winner_dashboard/` (p.ej. corrida `--tuning smoke`, que no registra) | Verificar el artifact en la MLflow UI del run campeon; re-entrenar con un tuning que registre |
| 8 | GitHub Actions falla con `Could not assume role` | Trust policy del role no incluye el sub `repo:org/repo:*` | Re-aplicar `module.cicd` con `github_org` + `github_repo` correctos |
| 9 | Alarma `ml-training-mape-pop` no dispara aunque MAPE es alto | El trainer no publica a CloudWatch | Verificar Parte 5 patch aplicado + IAM `cloudwatch:PutMetricData` |
| 10 | `terraform destroy` en `module.network` falla con `DependencyViolation` | Algo en otra capa todavia usa la VPC (ALB, ENI huerfana) | `terraform destroy` modulo por modulo en orden inverso |
| 11 | ECR push falla con `denied: Your authorization token has expired` | Token tiene 12h de validez | `aws ecr get-login-password ... | docker login ...` de nuevo |
| 12 | `aws_secretsmanager_secret`: `cannot be deleted before the recovery window` | AWS deja 7 dias minimum para recovery | Usar `aws secretsmanager delete-secret --force-delete-without-recovery` |
| 13 | RDS arranco solo despues de 7 dias stopped | Hard limit AWS — auto-arranque post-7d | Scheduler keepstop (3.10.2) lo re-para cada 6h |
| 14 | Workflow `training.yml` falla con `Unable to locate credentials` | Permissions `id-token: write` faltante en YAML | Agregar `permissions: { id-token: write, contents: read }` al job |
| 15 | Lambda dispatcher 500: `variedades no permitidas: ['xyz']` | Variety no esta en `varieties_allowed` del terraform | Agregar a `var.varieties_allowed` y `terraform apply -target=module.lambdas` |
| 16 | NAT GW cuesta mas de lo esperado | Casi siempre: te salteaste el `teardown` del jueves y el NAT quedo facturando 24/7 ($32 vs $7). Si el teardown corrio, revisar egress alto (S3 cross-region o ECR pulls grandes) | `task prod:status` + `aws ec2 describe-nat-gateways`; correr `task teardown`. NO migrar a VPC endpoints: con el ciclo semanal salen mas caros (sección 9.4.1) |
| 17 | `task batch:smoke` se cuelga mostrando `POP None`; al invocar la Lambda, `StatusCode=200` pero `body.jobId=null` y `errorMessage: AccessDeniedException ... batch:SubmitJob` (o `batch:TagResource`) | El rol `ml-training-dispatcher` no autoriza el SubmitJob: (a) la Lambda pasa la job-def por NAME, que autoriza contra el ARN **sin** `:revision` y no matchea el patron `...:*`; (b) `submit_job` pasa `tags={...}`, lo cual exige `batch:TagResource` aparte. El `200` es de la *invocacion*, no del resultado — leer `body.errorMessage`, no el StatusCode | Agregar al inline policy (#3.9) el ARN de job-def **sin** revision (junto al `:*`) y la accion `batch:TagResource`. Aplicar: `task infra:apply TARGET='module.lambdas.aws_iam_role_policy.dispatcher'`. Verificar con `aws lambda invoke ... | jq '.body.jobId'` |

---

## Parte 12 — Apendices

> **En esta Parte: CONSULTAR. Nada que ejecutar.** Cuatro apéndices independientes: glosario (A),
> por qué cada herramienta (B), y el árbol de archivos que la guía crea (C) — este último sirve de
> checklist post-stand-up.

### Mapa del camino — Parte 12

```mermaid
flowchart TD
    Q([Tu pregunta])

    Q --> QA{"¿No conozco<br/>un término?"}
    QA -->|AWS/DevOps| A1["Apéndice A.1<br/>ALB, SLR, OIDC, NAT GW..."]
    QA -->|Estadística/EDA| A2["Apéndice A.2<br/>BP, DW, ADF, VIF, MI, PSI"]

    Q --> QB{"¿Defender decisión<br/>ante no-técnico?"}
    QB --> B1["Apéndice B.1<br/>Por qué MLOps"]
    QB --> B2["Apéndice B.2<br/>Por qué Terraform"]
    QB --> B3["Apéndice B.3<br/>Por qué Task"]
    QB --> B4["Apéndice B.4<br/>Por qué GHA + OIDC"]

    Q --> QD{"¿Qué archivos<br/>crea la guía?"}
    QD --> D["Apéndice C<br/>Árbol de ~80 archivos<br/>(checklist post-stand-up)"]

    style D fill:#d1ecf1,stroke:#0c5460
```

Ninguno se lee de corrido. Si sos experto MLOps, **saltá el Apéndice B** — está para pasárselo a
quien pregunta el "por qué".

### Apendice A — Glosario (referencia rapida)

#### A.1 AWS / DevOps

| Termino | Que es en 1 frase |
|---|---|
| **ALB** | Application Load Balancer (L7) de AWS. Aca expone MLflow + API + UI en :80. |
| **AWS Batch** | Servicio que corre jobs ephemeros en EC2. Autoescala 0↔N segun cola. |
| **CE (Compute Environment)** | En Batch, define las EC2 disponibles (tipo, Spot/OD, min/max vCPUs). |
| **ECR** | Elastic Container Registry. Registry Docker privado de AWS. |
| **ECS Fargate** | Elastic Container Service modo serverless. No manejas EC2 subyacentes. |
| **EventBridge** | Bus de eventos de AWS. Cron, eventos de servicios, custom. |
| **IaC** | Infrastructure as Code (Terraform aca). |
| **MLflow** | Tracking + Registry de modelos ML. |
| **NAT GW** | NAT Gateway: permite que subnets privadas salgan a Internet. $32/mes. |
| **OIDC** | OpenID Connect. GitHub Actions lo usa para asumir IAM roles sin secrets. |
| **RDS** | Relational Database Service. Postgres managed (backend de MLflow). |
| **SLR (Service Linked Role)** | IAM role que AWS crea solo para que un servicio funcione. |
| **Spot** | EC2 70% mas barato pero interrumpible con 2 min de aviso. |
| **State (Terraform)** | JSON con mapping HCL ↔ recursos reales. Vive en S3; lock nativo S3 (use_lockfile, sin DynamoDB). |
| **STS** | Security Token Service. Emite credenciales temporales (asume role). |

#### A.2 Estadistica / EDA (usado en `task eda`)

| Termino | Test / metrica que mide | Como leerlo |
|---|---|---|
| **BP** | **Breusch–Pagan** test de heterocedasticidad sobre residuos | `p < 0.05` → varianza no constante; modelo lineal asume lo contrario |
| **DW** | **Durbin–Watson** statistic de autocorrelacion en residuos | Valores cerca de `2` → sin autocorrelacion; `<1.5` o `>2.5` → señal autoregresiva sin modelar |
| **ADF** | **Augmented Dickey–Fuller** test de raiz unitaria (estacionariedad) | `p < 0.05` → serie estacionaria; relevante si features tienen tendencia temporal |
| **VIF** | **Variance Inflation Factor** entre features | `VIF > 10` → multicolinealidad severa; candidato a drop / regularizacion |
| **MI** | **Mutual Information** feature-target | Alto MI con bajo coef linear → no-linealidad capturable por trees (XGB/LGB) |
| **PSI** | **Population Stability Index** entre distribuciones train/test | `PSI > 0.25` → drift severo; el split de validacion no representa training |

> **Cuando se ejecuta cada uno**: el `task eda VARIETIES=POP` los corre
> todos como diagnostico **previo al training**. Si BP o DW disparan,
> la heuristica del proyecto es seguir entrenando — los modelos
> tree-based no asumen homocedasticidad ni residuos i.i.d. —, pero
> registrar el flag en el run de MLflow como tag (`eda_bp_flag=true`).
> PSI alto si justifica abortar: el modelo aprendido sobre training no
> va a generalizar al test.

### Apendice B — Conceptos fundamentales (lectura opcional)

> **Skip si sos experto MLOps.** Este apendice arranca desde nivel
> 101 ("por que MLOps y no un script en CRON") y existe por
> completitud — para un lector con experiencia previa en CI/CD,
> tracking servers, model registries y promotion gates, el contenido
> es redundante. Volver aca solo si necesitas defender la eleccion
> de tooling ante alguien no tecnico.

#### B.1 Por que MLOps y no "el script de Python que corre en CRON"

3 problemas que MLOps resuelve:
1. **Reproducibilidad**: tu modelo no se reproduce desde una notebook
   sin Docker + git SHA + MLflow tag.
2. **Auditabilidad**: cuando un cliente reclama una prediccion mala
   de hace 3 meses, sabes que version del modelo predijo y con que
   data.
3. **Observabilidad**: MAPE silencioso es bug silencioso. Alarmas
   automaticas convierten degradacion en pager.

#### B.2 Por que Terraform y no CDK / Pulumi

- **Terraform**: declarativo, HCL, ecosistema gigante, multi-cloud.
  Estandar de industria.
- **CDK**: TypeScript/Python imperativo que GENERA CloudFormation.
  AWS-only.
- **Pulumi**: TypeScript/Python imperativo nativo multi-cloud.

Terraform gana en V2 porque:
- Tu equipo es mas probable que conozca HCL que CDK.
- El state remoto en S3 + DDB es 50 lineas, no CDK Pipelines de 500.
- La modularidad HCL es mas explicita que CDK constructs.

Si en el futuro queres Pulumi (mejor IDE, types), la migracion del
state es soportada (`pulumi import`).

#### B.3 Por que Task si Terraform ya orquesta

Terraform es declarativo: te dice _que_ infra existe, no _en que orden_
hacer cosas que dependen entre si. Ejemplos donde Task gana:

- "Antes de bajar Fargate, drena Batch" — orden + condicion (pre-check
  con exit 1 si hay jobs RUNNING, en `ops:down`).
- "Push ECR, despues `terraform apply -target=module.batch`" — multi-tool
  encadenado (`task deploy` hace ambos en oleadas A+B+C).
- "Si RDS esta stopped, start; espera available; despues apply" — flujo
  con polling (`ops:up` invoca scheduler.start y chequea ALB hasta 200 con timeout).

**Vs Ansible (V1 deprecated)**: ambos resuelven lo mismo, pero Task es
single-binary 10 MB vs Ansible ~200 MB con Python+pipx, sintaxis
YAML+POSIX shell mas legible que YAML+Jinja+modulos `ansible.builtin.X`,
y corre con un solo binario en Linux/WSL/macOS sin overhead de runtime
Python. (En este proyecto Task se instala dentro de WSL Ubuntu — ver
Capítulo 3.1 — para mantener un unico entorno bash a lo largo de toda la
guia.) Para un stack Docker + AWS managed services (sin
hosts EC2), Ansible es overkill.

**Vs bash/Makefile**: Task da una sola lista descubrible (`task --list`),
namespacing con `includes:`, cache de builds via `sources:` con hash
(no solo timestamps como Make), `prompt:` para destructivos, variables
con scope, y manejo de errores estructurado por task. Bash sirve para
1-2 scripts; Task para 30+ tasks organizadas por dominio.

#### B.4 Por que GitHub Actions con OIDC

OIDC remplaza el caso comun de access keys de larga duracion:

- AWS access keys leakean (PRs maliciosos, dumps de logs accidentales).
- GitHub PAT leakean en clonados.
- OIDC = credenciales de 60 min firmadas por GitHub para tu sub
  (repo:org/repo:ref). Si tu repo se hackea, el atacante NO obtiene
  AWS keys.

### Apendice C — Mapa de archivos creados por la guia

Al terminar las 5 oleadas, tu repo tiene **agregados** (todo lo que
ya estaba se preserva):

```
ml_training/
├── infra/                                       # NUEVO
│   ├── bootstrap.sh                             # Parte 2.2
│   ├── bootstrap-oidc.sh                        # Parte 2.5
│   ├── envs/prod/                               # Parte 3.2 (5 archivos .tf + terraform.tfvars gitignored)
│   ├── modules/
│   │   ├── _shared/                             # 5 trust policies JSON/tftpl + README (dedupe IAM)
│   │   ├── network/                             # variables + main + security_groups + outputs (4)
│   │   ├── storage/                             # variables + main + outputs (3)
│   │   ├── mlflow/                              # split: variables + main + alb + ecs + iam + rds + outputs (7)
│   │   ├── api/                                 # Capa 4.5 — variables + main + outputs (3)
│   │   ├── ui/                                  # Capa 4.5 — variables + main + outputs (3)
│   │   ├── batch/                               # split: variables + main + iam + outputs (4)
│   │   ├── monitoring/                          # variables + main + outputs (3)
│   │   ├── lambdas/                             # split: variables + dispatcher + notifier + outputs (4; sin main.tf)
│   │   ├── scheduler/                           # variables + main + outputs (3)
│   │   ├── cicd/                                # variables + main + outputs (3)
│   │   └── consumer-iam/                        # Patch 13.5 OPCIONAL/LEGACY (variables + main + outputs) — ver #3.11.5
│   └── lambdas/                                 # Codigo Python de las Lambdas (3 .py)
│       ├── dispatcher.py                        # Parte 3.9.5
│       ├── notifier.py                          # Parte 3.9.6
│       └── scheduler.py                         # Parte 3.10.4 (WORKDAYS_CRON + wake secuencial + app stack api/ui)
├── tasks/                                       # NUEVO (orquestacion AWS + helpers)
│   ├── infra.yml                                # Parte 4.1.3   terraform + bootstrap
│   ├── ecr.yml                                  # Parte 4.1.4   build + push 4 imagenes
│   ├── batch.yml                                # Parte 4.1.5   submit via Lambda dispatcher + smoke
│   ├── ops.yml                                  # Parte 4.1.6   lifecycle cluster + MLflow registry (Dia 2)
│   ├── local.yml                                # sección 4.6 Tramo I  helpers dev local (ensure-buckets)
│   └── lib/                                     # Parte 4.1.7   helpers bash sourceables
│       ├── batch_wait.sh                        #               polling de Batch jobs
│       ├── wake.sh                              #               wake idempotente del cluster
│       ├── mlflow_uri.sh                        #               resolver ALB DNS
│       └── nuke.sh                              #               helpers para destroy/nuke
├── Taskfile.yml                                 # MODIFICADO (includes + atajos high-level: deploy/wake/sleep/teardown/destroy/nuke/status)
├── docker/
│   ├── mlflow/Dockerfile                        # Parte 4.5.1 (Tramo I local)
├── docker-compose.yml                           # Parte 4.5.3 (con override-friendly MLFLOW_TRACKING_URI — Patch 13.8)
├── docker-compose.override.yml.example          # Patch 13.8 — template para apuntar trainer local a MLflow prod
├── api/                                         # App stack Capa 4.5: FastAPI (api/app/ + api/Dockerfile #3.12.4 + requirements) — del Tramo I/monorepo
├── ui-react/                                    # App stack Capa 4.5: React 19 + Vite (ui-react/src/ + ui-react/Dockerfile #3.12.8 + nginx/) — del Tramo I/monorepo
├── .github/workflows/                           # PENDIENTE — no existe aun (ver STATUS en Parte 6)
│   ├── deploy.yml                               # Parte 6.3 — por crear
│   ├── training.yml                             # Parte 6.4 — por crear
│   └── operations.yml                              # Parte 6.5 — por crear
├── src/                                         # MODIFICADO
│   ├── orchestration/variety_runner.py          # Parte 5.3 (emit_mape_metric tras quality gate)
│   └── utils/cloudwatch_metrics.py              # Parte 5.2 (archivo nuevo)
├── main.py                                      # OBLIGATORIO (entrypoint del trainer); signal handler en sección 8.4
├── docs/{01-local,02-produccion-aws,03-arquitectura}.md  # las guias
├── docs/adr/                                    # ADR-001..009
└── (resto del proyecto: README.md, pyproject.toml, requirements*.txt, .dockerignore,
    .env.example, .gitignore, .editorconfig, notebooks/, scripts/, .claude/, etc.
    NOTA: docs/adr/ ya existe (ADR-001..009). Lo que sigue faltando es
    .github/workflows/ — ver la Parte 6.)
```

Total agregado: ~80 archivos nuevos, ~3 modificados.
Total LOC agregadas: ~3500 (HCL + Python + YAML + Markdown).

**Notas sobre las customizaciones aplicadas** en este repo:
- `infra/modules/consumer-iam/` ya cableado en `envs/prod/main.tf` como
  Capa 10 (consumer-iam).
- `.github/workflows/auto-train-on-push.yml` **NO existe** como archivo
  separado: la funcionalidad esta absorbida en `training.yml` (jobs
  `detect` + `wake-services` + `train` + `cool-down-and-stop`; ver sección 6.4).
- Modificaciones a `infra/envs/prod/{main,variables,outputs}.tf` y
  `terraform.tfvars` para registrar el modulo `consumer_iam`.

---

> **Cierre Tramo II — guía completa.**
>
> Para usar esta guía desde el día 1:
> 1. Validar prereqs en **Capítulo 3**, luego ejecutar **Capítulo 4** (local).
> 2. Si nunca aplicaste nada en AWS: empezar en **Parte 2** (bootstrap).
> 3. Seguir lineal hasta **Parte 4.6** (smoke test): infra operativa y un
>    job de Batch que entrena POP end-to-end.
> 4. Después **Partes 5-7** para CI/CD + promotion (no son indispensables
>    el día 1 pero conviene activarlos en semana 2).
> 5. **Parte 8** se usa como manual cuando algo falla; **Parte 11** es
>    la primera consulta cuando ves un error.
>
> Mantenimiento de esta guia: cada vez que cambies un modulo
> Terraform o un playbook, actualizar la seccion correspondiente +
> registrar el cambio en el `CHANGELOG.md` o `git log`.


---

## Comparación metodológica con DataOps y cierre documental

Referencia revisada: `pyspark_stack/docs/02-produccion-aws-terraform.md`, especialmente su
contrato de acciones, mapa de etapas, Taskfile incremental y checkpoints de operación.
Se adopta ese método sobre Batch/ECS/MLflow; no se cambia la arquitectura por la de DataOps.

| Diferencia encontrada en MLOps | Corrección aplicada | Verificación documental |
|---|---|---|
| Taskfile completo al inicio | Base mínima y ampliaciones en `01-local.md` #4.6.1.1–#4.6.1.7 | YAML acumulado sin claves duplicadas; cada helper precede a su consumidor |
| ECR y Batch creados antes de necesitarlos | Se incorporan en #4.4 y #4.6 | Módulo guardado antes del include; catálogo por etapa |
| Atajos usados antes de completar sus namespaces | Atajos en #4.6.4, después del smoke | #4.5 usa `ops:status`, que ya existe |
| `vars:` e `includes:` repetidos en fragmentos | Fragmentos internos con instrucción AGREGAR | Claves raíz únicas; QUEUE definida antes de `ops` |
| `prod.env` requerido pero ausente | Bloques completos en #2.0 | Cuenta validada antes del bootstrap; shell comprobable sin ejecutar AWS |
| Snapshots definidos después del primer consumidor | Helper completo en #4.1.7 | Código conservado y `bash -n` antes de usarlo |
| Workflow dependía de un script de una Parte futura | Helper de promoción en #6.0.1 | Archivo definido antes de crear workflows |
| Bloques Terraform sin una acción uniforme | CREAR/AGREGAR con ruta explícita | 51 destinos reconstruibles; contenido HCL preservado |
| Se confundían formatos válidos y recursos creados | Checkpoints por módulo y validación conjunta #4.2 | Se distingue escritura, validación y apply |
| Smoke presentado como modelo servido | Candidato real #7.0 y serving #7.6 | IDs de run/versión y predicción; health no basta |
| CI describía una suite inexistente | `task dev:setup` + `task check` en local y CI | Context real `Deploy / lint`, sin job inventado |
| Contar snapshots se hacía pasar por restore probado | Se retira el check tautológico | Recuperación exige evidencia del ensayo |
| Seguridad aparecía como mejora posterior | Perfil de acceso antes del bootstrap, #1.3 | Exposición productiva condicionada antes de #4.5.2 |
| Anexos competían con el recorrido | Anexos históricos plegados | Un único recorrido principal; no copiar anexos como continuación |

### Condición para dar la guía por ejecutable en producción

Las correcciones estructurales anteriores no cierran los defectos técnicos heredados. Quedan
pendientes de reconciliar y probar dentro de los bloques operativos: TLS/auth y credenciales
separadas; promoción documentada frente a la política actual de `src`; release por digest y
lineage runtime; admisión/reintentos y drenaje; restore y prueba de serving por réplica.
El anexo de revisión conserva el detalle disponible. Los informes externos ausentes no son
una dependencia para entender estas condiciones ni una prueba de cierre.

**No confundir estados:** documentación ensamblable, infraestructura aplicada, smoke pasado,
modelo aprobado y producción aceptada son cinco comprobaciones diferentes. El avance termina
cuando se adjunta la evidencia de cada una, no al ejecutar el último comando de Terraform.


<a id="revision-posterior-conservada"></a>

## Anexo de revisión posterior conservada

Este anexo conserva la edición abreviada que reemplazó la guía completa, para no perder
sus observaciones al recuperar el original. Es un registro de revisión pendiente de integrar
paso a paso, **no una segunda ruta de despliegue**. Sus indicaciones de usar archivos externos
y de no reconstruir bloques quedan supersedidas por el alcance documental indicado al inicio.
Las afirmaciones sobre código versionado deben contrastarse con Git: hay archivos sin seguimiento.
No se dan por resueltos los hallazgos ni por existentes los informes citados que faltan.

<details>
<summary>Consultar íntegra la revisión posterior y sus hallazgos pendientes</summary>

# Guía de producción MLOps en AWS

Esta guía describe el código versionado en [infra](../infra/), [tasks](../tasks/) y
[workflows](../.github/workflows/). No reconstruyas archivos copiando fragmentos de una versión
anterior de la guía. La auditoría original se conserva como evidencia histórica en
[06-auditoria-guia.md](06-auditoria-guia.md); las correcciones y su verificación están en
[08-remediacion-auditoria.md](08-remediacion-auditoria.md).

El código validado localmente no equivale a un despliegue certificado. El primer release exige
plan de la cuenta real, pruebas de permisos, restauración y serving. No se han ejecutado esos
cambios durante esta corrección. El producto admitido es **nowcasting**, condicionado a disponer
de las variables al inferir; el contrato científico está en
[07-contrato-validacion-modelos.md](07-contrato-validacion-modelos.md).

**Revisión documental: 2026-09-05.** Esta edición incorpora las observaciones de la
[reauditoría de 21 hallazgos](09-auditoria-aws-2026-09-05.md). Corrige la guía; no modifica
Terraform, scripts, workflows ni aplicaciones. El informe y sus matrices son fotografías
anteriores a esta edición: sus rangos de líneas ya no identifican el texto actual.

**El recorrido productivo sigue bloqueado por defectos de implementación identificados abajo.**
Los comandos de aplicación, arranque y promoción se presentan como pasos condicionados al cierre
de esos defectos y a la aceptación de la cuenta. Un requisito escrito no significa control implementado.

## Antes de ejecutar comandos

### Contrato de variables

Usa una identidad de la cuenta prevista y región explícita. Las tareas AWS se invocan con
`task -t Taskfile.aws.yml`; las locales siguen usando `task`. No ejecutes operaciones hasta
reconciliar estas entradas:

| Entrada | Consumidor actual | Comprobación obligatoria |
|---|---|---|
| `AWS_PROFILE` / credenciales de sesión | AWS CLI y SDK del operador | Cuenta/rol esperado mediante STS |
| `PROJECT`, `REGION` | Taskfile AWS, nombre/backend y región del SDK | Deben coincidir con `project`, `region` de Terraform |
| `project`, `region` en tfvars | Recursos y provider Terraform | No se heredan automáticamente de `PROJECT`/`REGION` |
| `MLFLOW_TRACKING_URI` | Scripts MLflow y promoción | URI accesible y canónica del Registry previsto |
| `PROMOTION_LOCK_TABLE` | Promoción distribuida | Misma tabla y misma URI exacta en todos los escritores |

Para identidad y región, con las variables de sesión ya configuradas:

```bash
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
aws configure list
```

El operador debe comparar la cuenta con la autorizada. El código no hace hoy esa comparación.
Las variables `TF_VAR_*` tienen menor precedencia que los archivos tfvars: exportarlas no corrige
un archivo contradictorio. Mantén `project` y `region` explícitos en el archivo de configuración
revisado y comprueba también las variables de los GitHub Environments. No imprimas ese archivo.

Las configuraciones reales, secretos, estado, planes y manifests generados están excluidos de Git.
El estado y los planes contienen credenciales aunque Terraform oculte sus valores en pantalla.
No publiques `terraform show -json` ni archivos `.tfplan`. Conserva el lock de proveedores.

### Criterios de entrada

1. Ejecutar `uv run --frozen task check` y verificar el smoke local por identificador de intento según
   [01-local.md](01-local.md#410-verificación-y-cierre-local).
2. Definir cuenta, región, responsables de operación y criterios de aceptación.
3. Revisar cuotas Batch/EC2, conectividad, presupuesto y permisos efectivos; ninguna estimación
   de la guía garantiza capacidad, precio ni duración de entrenamiento.

## Parte 0 — Base del proyecto y primer inicio

### 0.1 Herramientas

Se necesitan Docker, AWS CLI v2, Terraform, Task, uv, Trivy y el cliente PostgreSQL `psql`. Las versiones de herramientas y SHA
completos de Actions usados en CI están en [deploy.yml](../.github/workflows/deploy.yml).
`uv sync --frozen` instala el entorno del lock. El trainer y los consumidores de sus modelos deben
usar dependencias compatibles: un joblib no es un formato independiente de la versión de Python.
Registra versiones, plataforma/arquitectura y CA de RDS usada en cada entorno. El lock de uv
controla el entorno de desarrollo/CI; los Dockerfiles actuales instalan requirements con pip
por separado y no fijan todas las transitivas mediante ese lock. No prometen rebuild idéntico.

### 0.2 Archivos canónicos

[Taskfile.aws.yml](../Taskfile.aws.yml) agrupa infraestructura, imágenes, Batch y operaciones sin
reemplazar [Taskfile.yml](../Taskfile.yml). [terraform.tfvars.example](../infra/envs/prod/terraform.tfvars.example)
es una plantilla, no una configuración de producción. No contiene credenciales operativas.
Su contenido es **HCL**: úsalo como `infra/envs/prod/terraform.tfvars`, nunca como `.json`
sin convertir su sintaxis. Agrega `project` y `region` concordantes con la sesión. Las políticas
del módulo raíz se llaman **`cicd_plan_policy_json` y `cicd_apply_policy_json`**; los nombres
sin prefijo que aún aparecen en el comentario de la plantilla no son válidos en la raíz.
Si se usa `TFVARS_JSON` en CI, debe ser un objeto JSON real, revisado y con esos mismos nombres.

Algunos comentarios del HCL aún describen el lifecycle antiguo: teardown no elimina NAT,
no levanta automáticamente protección RDS y deploy no resuelve snapshots. Las tareas ejecutables
actuales definen esos efectos; no sigas instrucciones antiguas de comentarios o anexos históricos.

### 0.3 Validación previa

```bash
uv run --frozen task check
uv run --frozen python -m scripts.check_guide_contracts
task -t Taskfile.aws.yml infra:validate-offline
task -t Taskfile.aws.yml --list-all
```

`validate-offline` no consulta el backend ni aplica recursos; la primera instalación de providers
sí requiere acceso al registro. `terraform validate` comprueba configuración, no permisos AWS.
Los cuatro perfiles mock actuales prueban composición; no cubren HTTPS/Cognito ni comprueban
las réplicas de cada servicio. `check_guide_contracts` verifica rutas existentes, pero no anchors,
parámetros, permisos ni semántica de comandos. Su resultado verde no cierra esos puntos.
Antes de release hacen falta además build/typecheck de UI, integración API/DB, carga del modelo
entre imágenes, pruebas de scheduler y un apply con artefactos trasladados entre runners.

## Parte 1 — Lifecycle y primer stand-up

### 1.1 Estados operativos

| Operación | Efecto | Condición de éxito |
|---|---|---|
| `wake` / `rebuild` | Inicia RDS y servicios conservados | Bootstrap DB confirmado, RDS disponible y ECS estable |
| `sleep` / `teardown` | Cierra admisión, drena Batch/ECS y detiene RDS | Sin submits inciertos ni jobs activos; RDS detenido |
| `deploy` | Genera plan completo de release | Manifest de digests y plan revisable |
| `release:apply` | Aplica el plan guardado | Aprobación operativa y mismo release |
| `destroy` | Drena, toma backup y solicita plan destructivo | No aplica borrados; protecciones pueden bloquear el plan |

La pausa conserva RDS, ALB, NAT, logs, secretos, ECR, S3 y estado. Sigue generando costos.
`rebuild` ya no destruye/recrea la base semanalmente. No existe un atajo `nuke`.
La pausa es un cambio de estado inmediato, **no un modo mantenimiento persistente**: cron `start`
puede reactivar el stack; `keepstop` puede apagar un arranque manual fuera de horario. Antes de
mantenimiento, el operador debe inventariar y suspender las reglas start/stop/keepstop bajo su
procedimiento de cambios, verificarlo y registrar cuándo se repondrán. Las tareas no lo hacen.

### 1.2 Primer despliegue

El primer plan debe usar `database_bootstrap_complete=false`, `public_access=false` y CIDRs
vacíos. **No aplicar el bootstrap actual como si dejara los tres servicios a cero:** MLflow sí
usa la bandera, pero API/UI tienen `desired_count=1` por defecto y no la aplican a esa cuenta.
Además, exigir cuatro digests solo se activa con `public_access=true`; un perfil privado puede
arrancar sin el release completo. Esos dos contratos necesitan corrección en implementación.

El orden de preparación, con checkpoints antes de cualquier aplicación, es:

1. Identidad, región, configuración, backend y OIDC cuando corresponda (§2.1).
2. Plan inicial sin manifest: inicializar backend y usar directamente `terraform plan`, pues
   `deploy` exige `release/release.auto.tfvars.json` y no resuelve el primer arranque.
3. Revisar que las réplicas de MLflow/API/UI sean cero, la admisión esté cerrada, las reglas
   programadas estén controladas y no haya sustitución de datos. **El código actual no supera
   el checkpoint de réplicas; detenerse aquí hasta corregirlo.**
4. Tras aprobar/aplicar la base corregida, comprobar ECR y preparar las cuatro imágenes (§4.1).
5. Ejecutar bootstrap DB y sus pruebas negativas (§2.2); preparar el segundo plan con digests.
6. Resolver los bloqueos de paquetes/lineage, revisar/aplicar ese plan y verificar serving.

Preparación del plan inicial, solo después de configurar el backend y tfvars:

```bash
task -t Taskfile.aws.yml infra:init
terraform -chdir=infra/envs/prod plan -input=false -out=bootstrap.tfplan
terraform -chdir=infra/envs/prod show -no-color bootstrap.tfplan
```

Este bloque no aplica recursos. Protege el plan como secreto y descártalo del flujo de aprobación
si falla un checkpoint. No uses `-target` para eludir el defecto: dejaría dependencias fuera de revisión.

En una cuenta existente importa recursos bajo control o revisa su adopción antes de aplicar;
no recrees buckets, roles o la base con nombres coincidentes. Conserva la dirección de recursos
Terraform y revisa especialmente reemplazos, migración de credenciales y exposición del ALB.

## Parte 2 — Bootstrap de estado, identidades y base de datos

### 2.1 Backend y OIDC

El backend S3 declarado en [backend.tf](../infra/envs/prod/backend.tf) debe existir previamente:
versionado, cifrado, bloqueo de acceso público y política TLS. El nombre usado por `infra:init` es
`<PROJECT>-tfstate-<sufijo-cuenta>`; [aws-suffix.sh](../scripts/aws-suffix.sh) define el sufijo.
Terraform usa lockfile S3. Separa permisos de estado de permisos de la aplicación.
El repo no aporta una tarea completa de creación de este backend. El responsable de plataforma
debe provisionarlo primero mediante su bootstrap de cuenta revisado y entregar nombre/región,
propietario, política TLS, versionado, cifrado y permisos de bucket/key/lock. No crees un bucket
nuevo para ocultar un backend que no puedes consultar.

Con `STATE_BUCKET` fijado al nombre autorizado, verifica sin modificarlo:

```bash
aws s3api get-bucket-location --bucket "$STATE_BUCKET"
aws s3api get-bucket-versioning --bucket "$STATE_BUCKET"
aws s3api get-bucket-encryption --bucket "$STATE_BUCKET"
aws s3api get-public-access-block --bucket "$STATE_BUCKET"
aws s3api get-bucket-policy-status --bucket "$STATE_BUCKET"
```

Revisa también el documento de política para confirmar Deny de transporte inseguro; estado
«no público» por sí solo no lo demuestra. Ensaya permisos de lectura/escritura de estado y lock
en una key de prueba autorizada. Conserva el procedimiento de recuperación de versiones del estado.

Configura el proveedor OIDC de GitHub en la cuenta si habilitas CI. No dupliques un proveedor
existente. Inventaría su ARN, URL y audiencia `sts.amazonaws.com` antes de habilitar los módulos.
El trust debe restringir repositorio y entorno; el entorno `production` exige revisores
obligatorios y únicamente la rama protegida. Crear el nombre del entorno no configura su protección.

### 2.2 Credenciales de aplicación

[rds_secret.tf](../infra/envs/prod/rds_secret.tf) crea credencial administrativa y contraseñas
independientes para `mlflow_app` y `forecast_app`. Los contenedores reciben únicamente su secreto
de aplicación. El administrador se utiliza en una sesión controlada de bootstrap dentro de la VPC.

[scripts/bootstrap_database_roles.py](../scripts/bootstrap_database_roles.py) crea roles sin
superusuario/creación de roles/bases, asigna cada base a su dueño y migra propiedad de tablas.
Antes de ejecutarlo, verifica backup restaurable y acceso administrativo.
La sesión necesita `psql`, CA de RDS, resolución del endpoint privado, salida a Secrets Manager
y permisos para leer únicamente los secretos previstos. RDS admite actualmente los SG de MLflow
y API: una máquina cualquiera dentro de la VPC no tiene acceso. El responsable Cloud debe definir
una sesión/tarea de administración auditada, su SG y rol, y cómo retirarla; no está provisionada
como herramienta operativa por esta guía. No concedas permisos administrativos a los servicios. Configura `PGHOST`,
`PGUSER`, `PGPASSWORD`, `PGSSLMODE=verify-full`, `PGSSLROOTCERT` y los ARN
`MLFLOW_APP_SECRET_ARN` y `FORECAST_APP_SECRET_ARN` mediante un canal seguro.

```bash
uv run --frozen python -m scripts.bootstrap_database_roles
```

Valida que MLflow pueda migrar/escribir sus tablas y que la API pueda operar `forecasts`.
Comprueba también que cada rol no pueda conectar/escribir en la otra base ni crear roles.
En cada sesión de aplicación confirma `current_user`, `current_database()` y los atributos
`rolsuper`, `rolcreatedb`, `rolcreaterole` en `pg_roles`; los tres deben ser falsos. En una
transacción prueba crear/escribir/leer una tabla temporal de verificación en la base propia y
haz rollback; desde el mismo rol, la conexión a la otra base debe fallar. Registra resultado y
rol sin guardar contraseñas. Un fallo parcial del script exige revisar roles y propietarios
antes de reejecutarlo: no hay transacción única que abarque la creación de ambas bases.

Solo con esos resultados y los bloqueos de bootstrap/release resueltos configura
`database_bootstrap_complete=true`, revisa/aplica el plan de release y usa `wake`. El scheduler rechaza `start` mientras la bandera sea falsa. La bandera registra una
atestación del operador: no sustituye las pruebas de permisos.

### 2.3 Restore explícito

[scripts/rds_backup.py](../scripts/rds_backup.py) distingue base ausente de AccessDenied,
throttling o timeout. Un error de consulta no autoriza bootstrap vacío. Sin base existente ni
snapshot disponible, `resolve` falla salvo que el operador indique explícitamente `none` para
una instalación nueva. Al restaurar, fija el snapshot verificado en `rds_snapshot_identifier`,
revisa el plan y valida datos, secretos y roles antes de reabrir admisión.
`rds_snapshot_identifier` se usa al crear; el recurso ignora cambios posteriores de ese atributo.
Cambiarlo no restaura una instancia existente. El restore se prepara en otra instancia/entorno
con nombre y estado independientes; nunca reutilices la key del estado productivo para el ensayo.
El comando siguiente solo resuelve/verifica un snapshot, no restaura ni aplica:

```bash
uv run --frozen python -m scripts.rds_backup resolve "$RDS_ID" --snapshot "$SNAPSHOT_ID"
```

Una salida vacía puede significar que la base ya existe: no la interpretes como restore completado.
La secuencia de recuperación y sus criterios están en §8.2.

## Parte 3 — Módulos Terraform

### 3.1 Composición y contratos

[main.tf](../infra/envs/prod/main.tf), [variables.tf](../infra/envs/prod/variables.tf),
[versions.tf](../infra/envs/prod/versions.tf) y [outputs.tf](../infra/envs/prod/outputs.tf)
son la composición completa. Las dos capacidades opcionales `enable_cicd` y
`enable_consumer_iam` no deben habilitarse sin identidades y políticas explícitas.
En el plan revisa los recursos resultantes, no solo valores de variables: réplicas, imágenes,
listener/target groups, SG, IAM, regiones y reemplazos. No existe aún un gate que garantice
bootstrap cerrado y digests completos para toda activación privada (§1.2).

### 3.2 Red

[network](../infra/modules/network/) crea VPC, subredes, NAT y grupos de seguridad.
El ALB es privado por defecto; `operator_cidrs=[]` cierra el ingreso. No se permite CIDR universal
para operadores. MLflow/API/DB no se exponen directamente a Internet. Los Flow Logs conservan
tráfico aceptado y rechazado en CloudWatch. Comprueba conectividad DNS, HTTPS saliente y reglas
entre grupos con pruebas positivas y negativas desde las identidades reales.
El ALB actual usa subredes públicas incluso cuando es interno; esas subredes salen por IGW,
mientras NAT sirve las privadas. **El perfil interno con Cognito necesita resolver su ruta de
salida hacia los endpoints IPv4 del IdP antes de usarse.** Tener un NAT en otra tabla de rutas
no lo resuelve. Verifica la ruta efectiva, no solo la existencia del recurso.
[Requisitos de conectividad ALB/IdP](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/listener-authenticate-users.html).

### 3.3 Storage y supply chain

[storage](../infra/modules/storage/) crea buckets versionados/cifrados con bloqueo público/TLS,
ECR con tags inmutables, tabla de admisión y tabla de locks de promoción. PITR/versionado ayudan
a recuperar; no reemplazan un restore probado. PITR está habilitado en admisión, no en la tabla
de promoción; define recuperación de esta última sin restaurar locks huérfanos como escritores activos. Las tablas de locks no usan TTL: un lock vencido
mientras su escritor sigue vivo permitiría dos escritores.

No borres imágenes por antigüedad sin comprobar referencias de job definitions, task definitions,
modelos servidos y rollback. Conserva datasets, versiones S3, artefactos y entornos del modelo durante
su vida útil. Un digest identifica bytes, no acredita por sí solo seguridad ni reproducibilidad.

### 3.4 MLflow y RDS

[mlflow](../infra/modules/mlflow/) contiene ALB, ECS, descubrimiento privado, RDS y acceso S3 del
proxy de artefactos. La exposición pública requiere certificado ACM, hostname y Cognito. HTTP
redirige a HTTPS cuando existe certificado; sin él devuelve 403. El listener HTTPS aplica
Cognito antes de reenviar **si se configura `cognito`**; un certificado en el perfil privado no
lo habilita por sí solo. La precondición de exposición pública sí exige Cognito. Configura ACM y
el user pool en la región correspondiente al ALB, cliente con secret, code grant, scopes compatibles
(incluido `openid`) y callback `https://<hostname>/oauth2/idpresponse`. Registra el flujo de logout
y prueba sesión vencida/AJAX, DNS y acceso sin sesión. El rol que configura la integración necesita
`cognito-idp:DescribeUserPoolClient`.
[Configuración oficial](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/listener-authenticate-users.html).
Los servicios API/UI aún carecen de dependencia explícita de sus listener rules: antes de aceptar
el perfil HTTPS hay que resolver y probar la asociación del target group al crear el servicio.
Las rutas internas privadas de entrenamiento usan el descubrimiento de servicios y no una sesión
interactiva Cognito. Audita quienes pueden acceder a ellas: el bloqueo de promoción coordina
escritores cooperantes, no sustituye autorización del servidor MLflow.
**Bloqueo de autorización pendiente:** el servidor actual no separa permisos de lectura, registro
y cambio de alias por identidad. Batch/API llegan a HTTP interno; Cognito no impone permisos
por operación Registry. No declarar el gate obligatorio frente a esos clientes hasta implementar
y probar autorización efectiva o un control compensatorio formalmente aprobado. El promotor
necesita identidad separada; ni trainer ni lector deben poder mover aliases directamente.
Las URI DB de los servicios tampoco fijan CA/`verify-full`: verificar ese contrato por consumidor;
la configuración estricta del bootstrap no demuestra la de los procesos de aplicación.

ALB registra accesos en un bucket privado protegido contra destrucción. RDS usa backups y
protección de borrado. Single-AZ no ofrece continuidad ante pérdida de AZ; define RTO/RPO antes
de elegirlo. Un snapshot final no asegura pérdida cero. No cambies la contraseña administrativa
solo para hacer coincidir un snapshot sin un procedimiento de recuperación revisado.

### 3.5 Batch e idempotencia

[batch](../infra/modules/batch/) fija recursos y reintentos; su rol lee datasets versionados y
no borra artefactos. [dispatcher.py](../infra/lambdas/dispatcher.py) valida tamaño/tipos, variedad,
modo, tuning y paralelismo antes de enviar. Resuelve `VersionId` y escoge la mayor revisión de
la primera página de definiciones ACTIVE: no pagina ni fija la revisión aprobada por release;
rechaza imágenes sin digest. La clave incluye payload normalizado, versión de datos y definición.

Repetir una solicitud devuelve el mismo job solo si payload normalizado, versión S3 y definición
permanecen idénticos. Cambiar uno genera otra clave. `retrain_token` permite una nueva ejecución
deliberada; no debe usarse para sortear un submit incierto. La respuesta deduplicada no incluye
hoy `request_key`: conserva el resultado original y la relación con `jobId`.

Un resultado incierto deja `SUBMITTING` y bloquea el reenvío desde la aplicación. **Esto no garantiza
un único envío HTTP:** el cliente Batch interno conserva retries del SDK, sin token de idempotencia
en `SubmitJob`. Falta controlar ese transporte y probar respuesta perdida; el mock que lanza
`TimeoutError` por encima del SDK no lo verifica. Fijar la revisión aprobada y controlar esos
retries son correcciones de implementación pendientes.
[Retries Boto3](https://docs.aws.amazon.com/boto3/latest/guide/retries.html),
[SubmitJob](https://docs.aws.amazon.com/batch/latest/APIReference/API_SubmitJob.html).

 Reconcilia el nombre/etiqueta
`request_key` con Batch y registra el job hallado; si no puedes demostrar ausencia, no liberes la
solicitud para reenviarla. Los reintentos internos de Batch conservan versión de entrada e imagen.

### 3.6 Scheduler y drenaje

[scheduler.py](../infra/lambdas/scheduler.py) comparte exclusión mutua con el dispatcher. Cierra
admisión antes de apagar; un job activo o submit incierto impide detener la base. Espera servicios
ECS sin tareas antes de parar RDS y verifica el estado detenido. `start` abre admisión solo después
de verificar DB y ECS. Un timeout no equivale a éxito. Un lock huérfano requiere comprobar que la
invocación terminó y recuperación manual documentada, nunca borrado automático por antigüedad.
El arranque puede agotar los 900 s de Lambda: los máximos de espera suman 480+300+120 s antes
de contar red. Una terminación dura puede omitir `finally`. Se requiere ajustar ese presupuesto
o usar orquestación persistente; no aumentar solo el timeout del cliente y asumir que se corrigió.
En una recuperación registra tabla/key/owner, request ID Lambda, última actividad y estado Batch/ECS/RDS;
comprueba ausencia del escritor y de submits ambiguos antes de una liberación condicional por owner.
El registro actual no contiene toda esa correlación; si no puede reconstruirse, escalar sin liberar.
Mantén la admisión cerrada y aplica el control de cron de §1.1 durante el incidente.

### 3.7 Observabilidad

[monitoring](../infra/modules/monitoring/) y [lambdas](../infra/modules/lambdas/) conectan alarmas,
EventBridge y notificaciones. Confirma la suscripción SNS y provoca un fallo controlado para verificar
entrega. La emisión de métricas del trainer está en [cloudwatch_metrics.py](../src/utils/cloudwatch_metrics.py).
Una alarma sin muestras no demuestra salud. Prueba pérdida de entrega y define escalamiento humano.
La job definition no transmite `PROJECT` al trainer: con proyecto no default, su namespace puede
quedar en `ml-training/Training` y no coincidir con la alarma. `FailedJobs` en `AWS/Batch` no tiene
emisor en este repo; el aviso efectivo procede de EventBridge/notifier y su regla no filtra colas
del stack. No usar esa alarma sin muestras como evidencia de funcionamiento.

El cierre exige transmitir/contrastar namespace y dimensiones, acotar eventos, probar notificación
fallida y disponer de alarmas/DLQ del scheduler, dispatcher y notifier. Define también señal de
modelo obsoleto, locks huérfanos, RDS y latencia API con owner y acción. Esos controles no están
completos hoy. Guarda hora del fallo controlado, recepción, destinatario y tiempo de respuesta.

### 3.8 IAM y aplicación

[cicd](../infra/modules/cicd/) separa roles de build, plan, apply y entrenamiento. Las políticas de
plan/apply se proporcionan explícitamente para la cuenta; no hay fallback administrativo global.
[consumer-iam](../infra/modules/consumer-iam/) es opcional y requiere justificar lectura externa.
[api](../infra/modules/api/) y [ui](../infra/modules/ui/) aceptan las imágenes del manifest o
los tags de bootstrap cuando no hay entrada; los secretos de DB de API/MLflow están separados.
La API busca `@champion` y luego `@production` legacy, pero captura cualquier `MlflowException`,
incluidos errores de autorización. Ese fallback no es seguro ante permisos/timeout: falta limitarlo
a ausencia inequívoca del alias y probarlo antes de aceptar serving (§7.3).

## Parte 4 — Release y smoke

### 4.1 Construir una vez

Este paso publica imágenes y requiere ECR existente, identidad de build y checkout limpio.
La preparación del bootstrap está en §1.2; este bloque no resuelve esa dependencia inicial.

```bash
uv run --frozen task -t Taskfile.aws.yml ecr:build-all
uv run --frozen task -t Taskfile.aws.yml deploy
```

[build_release.py](../scripts/build_release.py) construye/publica trainer, MLflow, API y UI; verifica
repositorios inmutables, bloquea hallazgos HIGH/CRITICAL de Trivy y genera SBOM por imagen.
Reintentar el mismo commit reutiliza el digest publicado. `release/manifest.json` registra los cuatro
digests; `release.auto.tfvars.json` alimenta el plan. Ejecuta desde un checkout limpio del commit
aprobado y conserva evidencia de los escaneos. Revisar `deploy` no ejecuta `apply`.

**Lineage runtime pendiente:** `GIT_SHA` se guarda en una etiqueta OCI, no en el entorno del
trainer; tampoco se fija `GIT_DIRTY=false` ni se copia `.git`. Con la imagen actual, ambos tags
de MLflow quedan `unknown`, bloqueando verificación/promoción estricta. No los edites a mano para
pasar el gate: hay que transportar metadata verificada del build y probarla dentro de la imagen.

Archiva por release commit, cuatro digests, arquitectura, versiones de herramientas y bases,
manifest, SBOM e informes de scan por digest. Hoy los scans se muestran en consola, las bases
usan tags y no hay atestación completa de procedencia. La reutilización de un digest publicado
no equivale a reconstrucción bit a bit. Define retención durante la vida del modelo y rollback;
los siete días de artefactos CI actuales no garantizan esa conservación.

### 4.2 Plan y aplicación

El plan debe mostrar exactamente los digests del manifest y ningún reemplazo inesperado de datos,
red o identidades. Comprueba variables de bootstrap y protección de RDS. Aplica **el plan guardado**,
sin volver a construir imágenes. Si cambian estado/configuración/commit, genera y revisa otro plan.

**Bloqueo entre jobs CI:** `archive_file` crea los ZIP de Lambda durante plan. El workflow actual
solo transporta el plan cifrado a otro runner, no los ZIP referidos por `filename`. Crear/actualizar
Lambdas requiere conservar esos bytes exactos, sus rutas y hashes hasta apply. No ejecutar ese
flujo de CI como si el plan incluyera los paquetes. El contrato del provider requiere
[persistir los archivos del plan al apply](https://raw.githubusercontent.com/hashicorp/terraform-provider-archive/v2.8.0/docs/data-sources/file.md).

El bloque siguiente corresponde únicamente a un release con los bloqueos anteriores resueltos,
plan aprobado y todos sus archivos presentes y verificados. Ejecuta cada paso por separado:
si falla, no continúes al siguiente ni repitas submits sin reconciliar.

```bash
uv run --frozen task -t Taskfile.aws.yml release:apply
uv run --frozen task -t Taskfile.aws.yml wake
uv run --frozen task -t Taskfile.aws.yml batch:smoke
```

### 4.3 Verificación de smoke y serving

El submit espera el `jobId` exacto y falla si Batch falla. Verifica además el identificador de intento
`request_key` con [verify_training_run.py](../scripts/verify_training_run.py) desde una identidad con
acceso privado a MLflow. El script exige exactamente dos runs, uno por backend, y comprueba
signature/input example y hash/predicción de un joblib descargado. No comprueba el hash del dataset
local contra el run ni ejecuta la predicción sobre el `model_uri` de Registry.

Con el ID, variedad y dataset de ese intento explícitamente preparados:

```bash
uv run --frozen python -m scripts.verify_training_run \
  --invocation-id "$REQUEST_KEY" --variety "$VARIETY" --data "$DATA_FILE"
```

Antes, compara SHA-256 y bucket/key/VersionId con los tags del run. Un reintento Batch puede generar
más de dos runs para la misma invocación; el script actual rechazará ese caso. No borres runs para
adaptarlo: falta seleccionar un par completo por job/intento y validar el artefacto realmente servido.
El defecto de lineage de §4.1 también impide certificar hoy la imagen de Batch. **Smoke nunca registra ni habilita serving**. El reporte de entrenamiento
no implica que la UI/API tenga un modelo aprobado. Serving se prueba después de entrenar un
candidato apto y completar la comprobación del objeto usado al predecir. La ficha de la API puede
consultar Registry mientras la cache conserva otro objeto: no demuestra por sí sola la versión
servida. La identidad por predicción aún no está implementada (§7.3).

## Parte 5 — Métricas y evidencia ML

### 5.1 Unidad y procedencia

El modelo predice `KG/JR_H`; las métricas de negocio convierten con `H-EF` a `KG/JR`.
Registra commit, árbol limpio, hash de datos, bucket/key/VersionId, digest, seed, ventanas/folds,
contrato de evaluación y versión de modelo. No compares mejoras sobre datos distintos como si
fueran efecto del algoritmo. EDA es diagnóstico; no existe un gate PSI automático habilitado.
Esta es la evidencia exigida, no una afirmación de que la imagen actual emita todos esos campos
(véase §4.1). Agrega jobId, número de intento Batch y request_key para no confundir reintento con
nuevo dataset. El dueño de datos debe mantener por columna fuente, hora de disponibilidad,
latencia, correcciones retroactivas, transformación y regla de faltantes; el uso queda condicionado
a demostrar que esas entradas existen al decidir.

### 5.2 Validación científica

La evaluación temporal nested usa tuning dentro de cada ventana y mide el ensemble utilizado en
el refit. No hay holdout temporal final independiente demostrado. No afirmes una mejora porcentual
de varianza sin experimento pareado. Consulta el [contrato completo](07-contrato-validacion-modelos.md)
para disponibilidad temporal de features, bandas empíricas y límites de generalización.

El expediente científico por variedad debe fijar antes de evaluar: período futuro independiente,
cohortes fundo/formato/período, mínimo de muestras, baseline, métricas y umbrales aprobados por
producto. Reporta cobertura y anchura de bandas por cohorte y cómo llegan los labels tardíos.
Las bandas son condicionales a las entradas; no propagan el error de `H-EF` estimado.

Con datos nuevos, el hash comparativo puede bloquear promoción frente al incumbent. Prepara una
evaluación pareada de ambos procedimientos en las mismas filas/folds, sin reentrenar sobre el
período reservado ni sobrescribir tags históricos. Archiva runs nuevos y el protocolo. No existe
un comando de reevaluación pareada listo en este repo; automatizarlo y aprobar el protocolo es
trabajo pendiente. Define owner, frecuencia y disparadores de drift/recalibración.

## Parte 6 — CI/CD

### 6.1 Flujo y dependencias

[deploy.yml](../.github/workflows/deploy.yml) ejecuta checks en PR y main. Despliegue requiere
`workflow_dispatch`, `deploy=true` y main: `test → build → plan → infra-apply`. Apply depende
explícitamente del éxito de los tres anteriores. Un build omitido o test fallido no habilita apply.
No hay filtros parciales de rutas que omitan cambios en API, UI, dependencias o Dockerfiles.
La dependencia entre jobs está implementada; la suficiencia de sus pruebas no. El job de PR no
construye UI/imágenes ni prueba integración API/DB, transporte SDK o lifecycle completo. Faltan
perfiles HTTPS, aserciones sobre réplicas y una prueba plan/apply entre runners con los paquetes.
Tampoco hay aceptación post-apply de salud/serving: un workflow verde no es un release aceptado.
El transporte de ZIP sigue bloqueado según §4.2.

### 6.2 Variables, secretos y revisores

Configura `PROJECT`, `AWS_REGION`, `AWS_GHA_BUILD_ROLE_ARN`, `AWS_GHA_PLAN_ROLE_ARN`,
`AWS_GHA_DEPLOY_ROLE_ARN` y `AWS_GHA_TRAIN_ROLE_ARN`. `production-plan` recibe `TFVARS_JSON`
y una clave `PLAN_FERNET_KEY`; `production` recibe la misma clave. Los planes se cifran con
autenticación antes de subir el artefacto y caducan en un día. Se aplica ese plan tras la aprobación.
Limita quién puede leer estos secretos y ejecutar en esos entornos. Nunca uses valores de ejemplo
como políticas de permisos mínimas de una cuenta real.
`TFVARS_JSON` debe incluir `project`/`region` concordantes y políticas `cicd_*`, en JSON válido.
El responsable de secretos debe generar una clave Fernet con su biblioteca oficial, almacenarla
por canal seguro en ambos entornos y comprobar cifrado/descifrado de un archivo sintético.
No imprimirla ni guardarla en Git. Registra custodio, versión y procedimiento de rotación; conserva
la clave anterior mientras haya planes autorizados pendientes o invalídalos y vuelve a planificar.
La retención de un día es la del artefacto CI, no un TTL validado al descifrar por el script.

### 6.3 Entrenamiento y pausa

[training.yml](../.github/workflows/training.yml) inicia infraestructura y espera el job exacto.
No promueve automáticamente. [destroy.yml](../.github/workflows/destroy.yml), pese a conservar su
nombre de archivo por compatibilidad, ejecuta únicamente pausa controlada. Activa branch protection
para exigir el job `test` y revisión; prueba explícitamente que un PR no pueda asumir roles de release.
Configura también restricciones de rama y revisores de los entornos reales. Coordina entrenamiento,
release y pausa con cron: la concurrencia del workflow de training no serializa todos esos flujos.
El polling usa 8 h incluyendo espera en cola, mientras Batch permite dos intentos de hasta 8 h;
un timeout de CI no demuestra que el job haya terminado ni habilita un nuevo envío.

## Parte 7 — Promotion gate

### 7.1 Candidatos

Registro crea versiones `pending`; un run smoke, ex-ante o sin calidad no es candidato servible.
[quality_gate.py](../src/orchestration/quality_gate.py) rechaza valores ausentes, NaN/inf, booleanos,
dominios inválidos y evidencia temporal insuficiente. La política común de
[promotion.py](../src/orchestration/promotion.py) verifica además lineage, producto, estado del run,
presencia de signature/input example y mejora conjunta MAPE/R² respecto al incumbent bajo el
mismo contrato de evaluación. **La verificación de artefactos no carga ni predice el modelo** y
no compara su hash contra el pipeline. Algunas entradas de lineage se validan por formato y otras
solo por presencia. Antes de aceptar promoción falta verificar artefacto íntegro/cargable en el
entorno de API, procedencia y relación entre source, run y versión. No confundir metadata presente
con ejecución verificada ni con autenticidad de la evidencia (§3.4).

### 7.2 Validar y promover

Preparar primero una sesión operativa con acceso privado probado, credenciales del rol promotor,
permisos de lectura de artefactos y GetItem/PutItem/DeleteItem limitados a la tabla de promoción.
El cambio de alias necesita autorización efectiva en MLflow, todavía pendiente (§3.4).
Fija `MLFLOW_TRACKING_URI` y `PROMOTION_LOCK_TABLE` al mismo Registry/tabla que los demás escritores.
No deduzcas que la URI pública protegida con Cognito es utilizable por el SDK sin resolver su
mecanismo de autenticación. No uses las credenciales administrativas de PostgreSQL para promover.

El primer comando valida la política actual. El segundo solo corresponde a un candidato con
los bloqueos de lineage, autorización y artefactos cerrados y aprobación de release:

```bash
uv run --frozen task -t Taskfile.aws.yml ops:validate-candidate MODEL_NAME=rnd-forest-POP VERSION=1
uv run --frozen task -t Taskfile.aws.yml ops:promote MODEL_NAME=rnd-forest-POP VERSION=1
```

Sustituye nombre/versión por el candidato real. `--validate-only` no escribe tags, aliases ni locks.
La promoción distribuida requiere `PROMOTION_LOCK_TABLE`; todos los escritores deben usar la misma
tabla y cadena de URI exacta. El código solo elimina `/` finales; no normaliza aliases DNS,
puertos equivalentes ni URI pública/privada. Usar dos nombres del mismo Registry genera locks distintos. En local, los procesos/contenedores deben compartir `PROMOTION_LOCK_DIR`.
La promoción toma lock, revalida, comprueba que no cambió el alias y mueve solo `@champion`.
Un error de permisos/red del Registry no se interpreta como ausencia de incumbent.

### 7.3 Serving y rollback

Comprueba la versión resuelta por la API, su firma y una predicción de negocio. Si el alias cambia,
verifica también invalidación de cache; no basta con observar el Registry.
La API actual conserva el objeto en cache hasta recarga explícita y no añade versión/run/digest
a cada predicción ni a su persistencia. El fallback de §3.8 puede además ocultar errores de Registry.
Esos defectos requieren cambios en API; una comprobación documental no los corrige.

Existe `POST /api/health/models/reload`: desde un cliente con autenticación prevista, revisa
`summary.failed=0` y la versión de cada variedad. La llamada debe alcanzar cada réplica; una
petición al ALB no garantiza eso. Compara luego una entrada congelada contra el artefacto esperado.
Hasta disponer de identidad capturada junto a cada predicción, esa comparación es una evidencia
parcial, no prueba inequívoca del modelo usado. Conserva explícita esa limitación. Para rollback de modelo,
conserva el candidato anterior, datos y entorno; una versión peor no pasará una política de mejora.
Un rollback de emergencia exige un procedimiento privilegiado revisado y trazado fuera de la
promoción ordinaria, con bloqueo de escritores y prueba de serving antes de reabrir tráfico.
No publiques un comando de alias sin validación como atajo cotidiano.
El procedimiento de emergencia debe identificar versión de origen/destino, motivo, responsable,
compatibilidad de imagen/schema, exclusión de escritores y evidencia pre/post. Separar rollback
de modelo, de imagen de aplicación y de migración DB; volver a una imagen anterior no revierte
datos. Si la versión o la recuperación no pueden verificarse, mantener el servicio cerrado.

## Parte 8 — Runbook operativo

### 8.1 Operación recurrente

Usa `batch:train`, `batch:eda`, `ops:status`, `ops:backup-now`, `ops:backups`, `wake` y `sleep`
del [catálogo](../Taskfile.aws.yml). Los perfiles grandes requieren capacidad y memoria medidas.
Spot admite interrupciones; On-Demand tampoco garantiza ausencia de fallos. Un timeout del cliente
no demuestra que el job no exista: resuelve el ID antes de reintentar.
`ops:status` solo muestra outputs Terraform, no salud en vivo. Las tareas Batch no pasan actualmente
key, token, paralelismo ni timeout personalizados al script; `PARALLEL=...` en Task no los cambia.
Para un envío deliberado, tras cerrar los bloqueos de admisión, usar las opciones reales del script:

```bash
uv run --frozen python -m scripts.submit_batch --help
# Ejemplo condicionado a admisión verificada; TOKEN identifica una ejecución nueva deliberada.
uv run --frozen python -m scripts.submit_batch \
  --varieties "$VARIETIES" --tuning "$TUNING" --s3-data-key "$DATA_KEY" \
  --parallel "$PARALLEL" --timeout "$WAIT_SECONDS" --retrain-token "$TOKEN"
```

Guarda la salida inicial con jobId/request_key. El plazo de espera debe cubrir cola e intentos,
y la sesión del operador/runner debe poder sostenerlo; aumentarlo no modifica el timeout de Batch.

### 8.2 Backup y recuperación

`ops:backup-now` comprueba estado, inicia una base detenida si hace falta, espera snapshot disponible
y valida su identidad. Un fallo detiene el procedimiento. Tomar backup puede dejar RDS encendido;
ejecuta la pausa después si corresponde. Haz restauración en un entorno aislado, compara conteos,
runs/aliases, artefactos y lectura de API; mide RTO y punto recuperado. Un waiter verde solo acredita
estado de snapshot, no recuperabilidad de la aplicación. No borres copias anteriores hasta probarlo.

Secuencia del ensayo, que necesita infraestructura/identidad aisladas preparadas por el owner:

1. Cerrar admisión y escritores, coordinar cron y registrar hora, runs/aliases, conteos, esquema,
   secretos por versión, manifest de imágenes y versiones S3 de artefactos/datos. RDS snapshot
   no captura atómicamente S3/DDB: documentar el corte consistente y reconciliar escrituras.
2. Tomar/verificar snapshot y seleccionar una instancia nueva con estado Terraform independiente
   (§2.3). No reutilizar identificadores/secretos productivos sin un mapa de recuperación revisado.
3. Restaurar DB y mapear credenciales/propietarios; recuperar las versiones S3 necesarias y probar
   lectura de cada artefacto, no solo su existencia. Verificar política de recuperación de DDB.
4. Comparar baseline: conteos, runs, aliases, hashes, signature, predicción y lectura de API.
   Guardar diferencias y rechazarlas si no hay explicación/aprobación.
5. Medir tiempo desde incidente simulado hasta servicio verificado (RTO) y distancia temporal
   al último dato recuperado (RPO). No sustituirlos por tiempo del waiter.
6. El owner aprueba resultado y limpieza del entorno aislado conforme a retención. Solo entonces
   considerar restaurable el backup. Ensayar también pérdida de state/backend y acceso a claves.

No existe una tarea que ejecute y certifique todo ese ensayo; los comandos de backup no lo reemplazan.
Cada paso debe registrar operador, cuenta, timestamps, IDs y evidencia sin secretos.

### 8.3 Incidentes

| Síntoma | Verificación | Acción segura |
|---|---|---|
| Batch RUNNABLE | Cuota, capacidad, requisitos de memoria/vCPU, CE y cola | Corregir capacidad; conservar jobId |
| Submit incierto | DDB `SUBMITTING`, logs y Batch por request_key | Reconciliar; no duplicar |
| Start/stop fallido | Estado RDS/ECS, jobs activos y lock | Mantener admisión cerrada hasta verificar |
| MLflow 403 | Host permitido, DNS, TLS y sesión/autorización | Corregir configuración, no abrir CIDR global |
| S3 AccessDenied | Rol exacto, key y VersionId, política TLS | Dar solo permiso necesario |
| State lock | Operación titular y backend | No forzar unlock de un escritor activo |
| Modelo ausente | Alias, run, signature, dependencias y cache | No sustituir con un artefacto arbitrario |

### 8.4 Retiro definitivo

`destroy` no borra. Un retiro requiere inventario, backups restaurados, política de retención,
revocación de productores y revisión de un plan destructivo específico. El bucket de logs protegido,
RDS y DDB pueden impedir ese plan intencionalmente. No deshabilites protecciones automáticamente.
Antes del retiro, comprobar suspensión de reglas programadas, workflows/productores y sesiones
que puedan reactivar el stack. No elimines primero estado, claves ni el canal de auditoría. Verifica facturación e inventario real
tras el retiro autorizado; un stack vacío no garantiza cuenta sin recursos.

## Parte 9 — Costos y dimensionamiento

### 9.1 Modelo de costos

Presupuesta por región/fecha: horas ALB/NAT, tráfico NAT/Internet/AZ, IPv4, RDS compute/storage/backups,
ECS vCPU/memoria, EC2 Batch, EBS, S3 solicitudes/versiones, ECR, logs, DDB y secretos. Guarda entradas
y resultado del estimador. No se mantienen cifras mensuales ni descuentos Spot sin una cotización
actual y medición de carga. La pausa conserva costos fijos; no equivale a infraestructura destruida.

El responsable FinOps debe completar esta hoja por región y período, con precios fechados:

| Grupo | Cantidad/unidad a medir | Evidencia |
|---|---|---|
| ALB/NAT/IPv4 | Horas, LCU y GB procesados | Inventario, métricas, estimador |
| RDS/ECS/Batch/EBS | Horas por clase, vCPU/GiB, almacenamiento e intentos | Jobs, tareas, factura |
| S3/ECR/backups | GB-mes, versiones, solicitudes, transferencia y retención | Inventario y políticas |
| Logs/DDB/secretos | Ingesta/retención, lecturas/escrituras y secretos | Métricas y factura |

Calcula total como suma de cantidades por tarifa y cargos variables; reporta también costo dividido
por corridas aceptadas, conservando costo de fallos/reintentos. Fija moneda, fecha, fuente, owner,
presupuesto, umbrales de aviso y destinatarios. No hay budgets/alertas de costo implementados en
este repo: deben configurarse y probarse antes de dar ese control por aprobado.

### 9.2 Capacidad y disponibilidad

Mide RSS máximo, duración, reintentos y costo por variedad/perfil. El ensemble aumenta trabajo tanto
en outer CV como refit; `PARALLEL` multiplica consumo y no debe elegirse por CPU solamente.
El HCL de UI usa Fargate On-Demand, no Spot. Compara NAT y endpoints según tráfico real; ninguna
alternativa es universalmente más barata. Define RTO/RPO/SLO antes de elegir Single-AZ y horarios.
La job definition actual fija 8 vCPU y 14000 MiB: contrastar RSS total de todos los procesos,
no solo memoria del estimador. El NAT único concentra salida en una AZ. Por variedad/perfil registra
filas, trials, folds, K, procesos concurrentes, RSS pico, cola, duración, reintentos y costo.
El owner debe aprobar límites de concurrencia/cuotas y una prueba de carga representativa.
Los SLO necesitan ventana de medición, disponibilidad/latencia objetivo, fuente, horario del servicio,
acción ante incumplimiento y responsable; no hay valores de negocio aprobados implícitos en el HCL.

## Parte 10 — Criterios de release productivo

### 10.1 Evidencia requerida

| Área | Evidencia de aceptación |
|---|---|
| Código | Checks verdes y artefacto del commit aprobado |
| Supply chain | Cuatro digests, SBOM, escaneo bloqueante y plan exacto |
| Seguridad | Pruebas negativas IAM/DB/red; TLS/auth de cada ruta; secretos separados |
| Recuperación | Restore aislado, conteos/artefactos consistentes, RTO/RPO medidos |
| Operación | Drain bajo carga, duplicados/timeouts reconciliados, alertas recibidas |
| ML | Contrato temporal, comparación homogénea, disponibilidad de features y aprobación de producto |
| Serving | Versión esperada, firma, predicción válida, cache y rollback comprobados |

Cada evidencia debe incluir release/commit, cuenta/región, fecha, persona responsable, resultado,
ubicación del artefacto y aprobador. Mantener PENDIENTE cuando no existe: no aceptar una casilla
marcada sin prueba. Relación de las correcciones documentales con la reauditoría:

| Hallazgos | Dónde se aclara el contrato | Trabajo que esta edición no implementa |
|---|---|---|
| A-01–A-05 | Variables, §0–2 y §4 | Bootstrap cerrado, lineage runtime, paquetes CI, guard de destino y tooling operador |
| A-06–A-07 | §3.2, §3.4, §3.8 | Rutas/dependencias HTTPS y autorización Registry/TLS de consumidores |
| A-08–A-10 | §1.1, §3.5–3.6, §8.1 | Retries SDK, definición fija, parámetros, mantenimiento y recuperación de locks |
| A-11–A-14 | §3.7–3.8, §4.3, §7.3 | Telemetría conectada, fallback seguro, identidad/cache y verificación por intento |
| A-15–A-18 | §4, §6–8 | Restore/rollback probado, carga de artefactos, cobertura CI y evidencia de supply chain |
| A-19–A-20 | §5, §9 | Aprobaciones de datos/producto, evaluación futura, carga y presupuesto reales |
| A-21 | §0.2, §11–12 | Reconciliar comentarios de otros archivos y ampliar el comprobador de contratos |

### 10.2 Qué no certifican las pruebas locales

Terraform validate y mocks no demuestran cuotas, conectividad, permisos reales, entrega de alertas,
recuperabilidad, costo ni desempeño futuro del modelo. Conserva esos puntos pendientes hasta
adjuntar evidencia de la cuenta y carga previstas; no marques producción apta solo por lint verde.

## Parte 11 — Fuentes y troubleshooting

Las configuraciones de logging siguen los contratos de
[AWS ALB access logs](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/enable-access-logging.html)
y [VPC Flow Logs IAM](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-iam-role.html).
Para errores de providers usa la versión fijada en el lock, no fragmentos HCL de otra versión.
La [guía local](01-local.md) cubre Docker y los [ADRs](adr/README.md) conservan decisiones históricas;
si contradicen este lifecycle, consulta su aviso de sustitución y las salvedades de §0.2.
Para incidentes, prepara los identificadores reales desde outputs y el manifest; estos diagnósticos
son de lectura y no garantizan reparación:

```bash
aws batch describe-jobs --jobs "$JOB_ID"
aws ecs describe-services --cluster "$ECS_CLUSTER" --services mlflow api ui
aws rds describe-db-instances --db-instance-identifier "$RDS_ID"
aws logs tail "/aws/lambda/${PROJECT}-scheduler" --since 1h
```

Revisa `failures` además de `services`, desired/running/pending y deployments; en RDS, estado y
endpoint; en Batch, attempts, statusReason, imagen y timestamps. Los logs pueden contener datos
operativos: conservar evidencia bajo acceso controlado. Para SUBMITTING/locks, seguir §3.5–3.6;
no hay una herramienta de reconciliación completa en este flujo. Ante permisos/timeout, registrar
request ID, identidad y recurso y escalar a Cloud; ante modelo/lineage a MLOps; ante restore a DBA.
Cada incidente debe tener propietario, siguiente acción, plazo y condición verificable de cierre.

## Parte 12 — Mapa de archivos y glosario

`run` identifica ejecución MLflow; `VersionId` identifica entrada S3; digest identifica imagen;
`request_key` identifica admisión; `model version` identifica candidato y alias identifica el puntero
servido. `jobId` identifica el job Batch y el número de intento distingue sus reintentos;
release/commit vinculan código e imágenes. Una invocación lógica puede tener varios runs MLflow.
No son intercambiables. El estado Terraform identifica recursos, no versiones de modelos.

La implementación se reparte entre [infra](../infra/), [tasks](../tasks/),
[scripts](../scripts/), [orchestration](../src/orchestration/) y [API](../api/app/).
| Contrato | Fuente operativa | Evidencia esperada |
|---|---|---|
| Destino y plan | Taskfile AWS, `tasks/infra.yml`, raíz Terraform | STS, tfvars revisados, plan y archivos referidos |
| Release | `scripts/build_release.py`, workflow deploy | Manifest, digests, SBOM, scans y paquetes Lambda |
| Admisión | `dispatcher.py`, `admission.py`, `scripts/submit_batch.py` | request_key, VersionId, definición y jobId/intentos |
| Lifecycle | `scheduler.py`, `scripts/invoke_scheduler.py` | Control de cron, DB/ECS y admisión observados |
| Modelo | `promotion.py`, `scripts/verify_training_run.py` | Runs, hashes, evaluación y artefacto servido |
| Serving | `api/app/services/mlflow_service.py` | Recarga por réplica y predicción; identidad completa pendiente |
| Recuperación | `scripts/rds_backup.py`, §8.2 | Snapshot, baseline, restore verificado y RTO/RPO |

Las referencias reemplazan bloques duplicados. Esta edición corrige únicamente la guía:
las discrepancias del código quedan identificadas y no deben darse por remediadas por este texto.

</details>


## Anexo — Código retirado del proyecto, conservado en la guía

<details>
<summary>Referencia histórica: archivos retirados; no es un recorrido ejecutable</summary>

El 2026-09-05 se retiró la implementación de producción creada fuera del alcance documental.
Los siguientes bloques preservan su contenido completo; no requieren archivos presentes en el
repositorio. Son material de revisión para integrar en las secciones incrementales anteriores.
**REFERENCIA — no ejecutar ni copiar como un segundo recorrido:** estos archivos aún contienen
los defectos identificados en el anexo de revisión. Su conservación no cierra esos hallazgos.
Los estados, cachés y binarios de Terraform no forman parte del contenido documental.

### Archivo conservado: `.github/workflows/deploy.yml`

````yaml
name: Validate and release
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:
    inputs:
      deploy:
        type: boolean
        default: false
        description: Build, plan and request approval to deploy
permissions:
  contents: read
concurrency:
  group: release-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065
        with: {python-version: '3.13'}
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: arduino/setup-task@b91d5d2c96a56797b48ac1e0e89220bf64044611
        with: {version: '3.39.2', repo-token: '${{ secrets.GITHUB_TOKEN }}'}
      - uses: hashicorp/setup-terraform@b9cd54a3c349d3f38e8881555d616ced269862dd
        with: {terraform_version: '1.10.5'}
      - run: uv sync --frozen
      - run: uv run --frozen task check
      - run: uv run --frozen python -m scripts.check_guide_contracts
      - run: uv run --frozen task -t Taskfile.aws.yml infra:validate-offline
  build-and-push:
    needs: [test]
    if: github.event_name == 'workflow_dispatch' && inputs.deploy && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions: {contents: read, id-token: write}
    env:
      PROJECT: ${{ vars.PROJECT }}
      AWS_DEFAULT_REGION: ${{ vars.AWS_REGION }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: aquasecurity/setup-trivy@81e514348e19b6112ce2a7e3ecbafe19c1e1f567
        with: {version: 'v0.58.2'}
      - uses: aws-actions/configure-aws-credentials@ff717079ee2060e4bcee96c4779b553acc87447c
        with:
          role-to-assume: ${{ vars.AWS_GHA_BUILD_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - run: uv run --frozen python -m scripts.build_release
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02
        with: {name: release, path: release/, retention-days: 7, if-no-files-found: error}
  plan:
    needs: [test, build-and-push]
    runs-on: ubuntu-latest
    environment: production-plan
    permissions: {contents: read, id-token: write}
    env:
      PROJECT: ${{ vars.PROJECT }}
      REGION: ${{ vars.AWS_REGION }}
      PLAN_FERNET_KEY: ${{ secrets.PLAN_FERNET_KEY }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: arduino/setup-task@b91d5d2c96a56797b48ac1e0e89220bf64044611
        with: {version: '3.39.2', repo-token: '${{ secrets.GITHUB_TOKEN }}'}
      - uses: hashicorp/setup-terraform@b9cd54a3c349d3f38e8881555d616ced269862dd
        with: {terraform_version: '1.10.5'}
      - uses: aws-actions/configure-aws-credentials@ff717079ee2060e4bcee96c4779b553acc87447c
        with:
          role-to-assume: ${{ vars.AWS_GHA_PLAN_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
        with: {name: release, path: release/}
      - name: Environment configuration (never printed)
        env: {TFVARS_JSON: '${{ secrets.TFVARS_JSON }}'}
        run: |
          test -n "$TFVARS_JSON"
          printf '%s' "$TFVARS_JSON" > infra/envs/prod/environment.auto.tfvars.json
      - run: uv run --frozen task -t Taskfile.aws.yml infra:plan-release
      - run: uv run --frozen python -m scripts.sealed_plan seal infra/envs/prod/release.tfplan release.tfplan.sealed
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02
        with: {name: sealed-plan, path: release.tfplan.sealed, retention-days: 1, if-no-files-found: error}
  infra-apply:
    needs: [test, build-and-push, plan]
    if: needs.test.result == 'success' && needs.build-and-push.result == 'success' && needs.plan.result == 'success'
    runs-on: ubuntu-latest
    environment: production
    permissions: {contents: read, id-token: write}
    env:
      PROJECT: ${{ vars.PROJECT }}
      REGION: ${{ vars.AWS_REGION }}
      PLAN_FERNET_KEY: ${{ secrets.PLAN_FERNET_KEY }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: arduino/setup-task@b91d5d2c96a56797b48ac1e0e89220bf64044611
        with: {version: '3.39.2', repo-token: '${{ secrets.GITHUB_TOKEN }}'}
      - uses: hashicorp/setup-terraform@b9cd54a3c349d3f38e8881555d616ced269862dd
        with: {terraform_version: '1.10.5'}
      - uses: aws-actions/configure-aws-credentials@ff717079ee2060e4bcee96c4779b553acc87447c
        with:
          role-to-assume: ${{ vars.AWS_GHA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
        with: {name: sealed-plan}
      - run: uv run --frozen task -t Taskfile.aws.yml infra:init
      - run: uv run --frozen python -m scripts.sealed_plan open release.tfplan.sealed infra/envs/prod/release.tfplan
      - run: uv run --frozen task -t Taskfile.aws.yml infra:apply-release
````

### Archivo conservado: `.github/workflows/destroy.yml`

````yaml
name: Controlled pause
on:
  workflow_dispatch: {}
permissions: {contents: read}
jobs:
  pause:
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: production
    permissions: {contents: read, id-token: write}
    env: {PROJECT: '${{ vars.PROJECT }}'}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: aws-actions/configure-aws-credentials@ff717079ee2060e4bcee96c4779b553acc87447c
        with:
          role-to-assume: ${{ vars.AWS_GHA_TRAIN_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - run: uv run --frozen python -m scripts.invoke_scheduler stop
````

### Archivo conservado: `.github/workflows/training.yml`

````yaml
name: Training
on:
  workflow_dispatch:
    inputs:
      varieties: {type: string, default: POP, required: true}
      tuning: {type: choice, options: [smoke, dev, prod, prod_xl], default: smoke}
permissions: {contents: read}
concurrency:
  group: training-production
  cancel-in-progress: false
jobs:
  train:
    if: github.ref == 'refs/heads/main'
    environment: production
    runs-on: ubuntu-latest
    permissions: {contents: read, id-token: write}
    env:
      PROJECT: ${{ vars.PROJECT }}
      VARIETIES: ${{ inputs.varieties }}
      TUNING: ${{ inputs.tuning }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - uses: astral-sh/setup-uv@d0d8abe699bfb85fec6de9f7adb5ae17292296ff
      - uses: aws-actions/configure-aws-credentials@ff717079ee2060e4bcee96c4779b553acc87447c
        with:
          role-to-assume: ${{ vars.AWS_GHA_TRAIN_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - run: uv run --frozen python -m scripts.invoke_scheduler start
      - run: uv run --frozen python -m scripts.submit_batch --varieties "$VARIETIES" --tuning "$TUNING"
      # No unconditional stop: an uncertain submit or active job must first be reconciled.
````

### Archivo conservado: `Taskfile.aws.yml`

````yaml
version: '3'
dotenv: ['.env']
vars:
  PROJECT: '{{.PROJECT | default "ml-training"}}'
  REGION: '{{.REGION | default "us-east-1"}}'
  TF_DIR: infra/envs/prod
  RDS_ID: '{{.PROJECT}}-mlflow'
env:
  PROJECT: "{{.PROJECT}}"
  AWS_DEFAULT_REGION: "{{.REGION}}"
includes:
  infra:
    taskfile: tasks/infra.yml
  ecr:
    taskfile: tasks/ecr.yml
  batch:
    taskfile: tasks/batch.yml
  ops:
    taskfile: tasks/ops.yml
tasks:
  prod:help:
    cmds: ['task -t Taskfile.aws.yml --list']
  deploy:
    desc: 'Preparar plan completo de release; revisar antes de release:apply'
    cmds: [{task: infra:plan-release}]
  release:check:
    cmds: ['task -t Taskfile.yml check', {task: infra:validate-offline}, {task: infra:plan-release}]
  release:apply:
    cmds: [{task: infra:apply-release}]
  wake:
    cmds: [{task: ops:up}]
  sleep:
    cmds: [{task: ops:down}]
  teardown:
    desc: 'Pausa segura con drain: conserva red, RDS, logs y storage'
    cmds: [{task: ops:down}]
  rebuild:
    desc: 'Reanudar servicios conservados; recuperación desde snapshot se planifica aparte'
    cmds: [{task: ops:up}]
  destroy:
    desc: 'Preparar plan destructivo tras drain y backup; no aplica borrados'
    cmds: [{task: ops:down}, {task: ops:backup-now}, {task: infra:destroy-plan}]
````

### Archivo conservado: `infra/envs/prod/.terraform.lock.hcl`

````hcl
# This file is maintained automatically by "terraform init".
# Manual edits may be lost in future updates.

provider "registry.terraform.io/hashicorp/archive" {
  version     = "2.8.0"
  constraints = "~> 2.4"
  hashes = [
    "h1:jdmKm+xl6ZcQrijxapnZ94RVuz/G4vk7hsIa1N0VT5Q=",
    "zh:0d14713fdc259fb377d0b899ad3c650a34194bd52194c863303ef22a65a580e2",
    "zh:369b56040c7a8085d04e7e8ffac1e2b321a3170e502f788819bc34b868ec016f",
    "zh:4d1a3b983ed6af5a52bfe12794674ae55cbadfa6021b37106ade68b433ad216a",
    "zh:5c547549e26e083573c78a966ca68ce6d7df6bb8f3948f66a575f07da46b74ea",
    "zh:6de093e62a975eb19a5e3017ce38e6e3cb639c17b79648d2000e0a8348f0e997",
    "zh:7267936c2cdbc448efeb594d73e6b56a53d6a7ae14fe88cdd2a4133adc3302f0",
    "zh:7482f023050ed426b4b45116e1761643bc33b1fd4ce4a6fab207ae2571f35940",
    "zh:76bbd93b234e5a2927d98b511d86565700f549b570871a194c35f944b96cefb7",
    "zh:78d5eefdd9e494defcb3c68d282b8f96630502cac21d1ea161f53cfe9bb483b3",
    "zh:c6afc4bc1f002bac9c173007dd4da05fde788cd14c2916089f958c33fedb0dfa",
    "zh:d3ba40bd806a3a08e9237dece679193c99afb2085de6b45d7f5d1f673cfcd368",
    "zh:e1ad7ded53ecd6f0e5b473a3b44eae2b2e885653a56050ab583d387332be02e4",
    "zh:e93e78575ce82be6084cc153c24ba8f385dc8d6880888ee66e918460c870953d",
  ]
}

provider "registry.terraform.io/hashicorp/aws" {
  version     = "6.63.0"
  constraints = "~> 6.0"
  hashes = [
    "h1:9cre7jh1lSs/9igpgAcENMUAUlYW3HCtkav3up4oit0=",
    "zh:005d56736afd17d963998c405cee6f434dbc23a415109f9435ff1542879ae611",
    "zh:026ef126321a86ad7080b5d858e2527f96f5289678cbcd8856296e229c43339d",
    "zh:06e0b58b2d1eddb5137fc86bee7ad2d07953c0bc3f57cccfc5ae0d2456068a3a",
    "zh:07221735d61ababed84734e5ffcfc5bd59d01f29f029166ba5f2175895dceed1",
    "zh:1a72db00583112bdb8c19b213a78a3f5de754fffc08f07e061f4e326289fab7d",
    "zh:32968e74a53b03e97a084dc7050c22ef661fb5b3ea8a44f5a63e47bc45ad0e7c",
    "zh:4b357dfe4b820e3e4acd2881cff8288b2186491e63416751f0d12692ba478ceb",
    "zh:81e30884d7de686265e7d87bb92527e802878c65a378470ede2a1e9f4e40ccc9",
    "zh:82e137297f6a5a08b9ce2138f7aabea245ad99495d9d9eff502f752d6ca90dbd",
    "zh:8eb83b67099f0ea9df238a979dff933ff50ce06a2e3ff05a48556a10f10dd204",
    "zh:9b12af85486a96aedd8d7984b0ff811a4b42e3d88dad1a3fb4c0b580d04fa425",
    "zh:d0ba30886cbe41850fee689f51ef9088578f323cfd21817bb409951d43c465eb",
    "zh:dd48e7089784454bc03d713e9057f5ca0ea1613bd402125054a51894957b7925",
    "zh:f250fa81e54cf60fcb0e9c0fc4ac043f1ecc2ac24967f628b3609364fcab3d04",
    "zh:f38fc09fc25a8d2cf89a4d4cd6a5ef7cb1aad72798dbdcad58b8876b6a551a54",
    "zh:f7c7380fdf126e1901f2084588dbfd724c76cb131ccfa795a541219111103c06",
  ]
}

provider "registry.terraform.io/hashicorp/random" {
  version     = "3.9.0"
  constraints = "~> 3.6"
  hashes = [
    "h1:UlBuNVuCGJ39tTv2c5gz2NRZnQbXfbIWbTzWcth5o74=",
    "zh:161ad0bd9a75768c82f53fb6e7172a9d8be2d4889b012645a34795031aaf1bf1",
    "zh:19dc9a5b17729725ccfc4f45b0500af0ee5bc6b6b160c7adb8f2bf617d2c80ea",
    "zh:269eda8fe42daa7974d5a34d166c3ba9defe80cde86c01e4dadcfdf2e1f05e5f",
    "zh:373f7c65566f8f2cc7f45d698654feb9d988996957e1266a69ca00c52d6d16d0",
    "zh:5599d16804c41c83009ec621b6d6b6f74e102f5827678a4750f8809055546b61",
    "zh:583be0440469a22bff70dcfa56593b01566860b29607437264adb51060cf46fc",
    "zh:5f211d8ec3f2e1f414870d9584bfe26e6995560ef81c748f8447a48164767398",
    "zh:78d5eefdd9e494defcb3c68d282b8f96630502cac21d1ea161f53cfe9bb483b3",
    "zh:7b547fd16216761ef86efc3ed516ac5ac0c5c42b7c7eb24a08cef2d93f69ed5e",
    "zh:7e7c0679daf2a382151d05068c8c3f0dae6b7b7dccf818827b73dd08638df2ef",
    "zh:8089dec888a8038b9b4fb23b3df7e1057293dbc5b60b42cc47ff690d69d4b61b",
    "zh:c51f15a031edfd6f23ce8ced3446ca7f8d8d647e2499890d7d5d10d5016d7257",
    "zh:c94784f005708890dc6895afd53636ec00ec1e430b15d41e5aebfb1d4b39bd04",
  ]
}
````

### Archivo conservado: `infra/envs/prod/backend.tf`

````hcl
terraform {
  backend "s3" {
    encrypt = true
  }
}
````

### Archivo conservado: `infra/envs/prod/main.tf`

````hcl
data "aws_iam_openid_connect_provider" "github" {
  count = (var.enable_cicd || var.enable_consumer_iam) ? 1 : 0
  url   = "https://token.actions.githubusercontent.com"
}

module "network" {
  source         = "../../modules/network"
  project        = var.project
  vpc_cidr       = var.vpc_cidr
  enable_nat     = var.enable_nat
  operator_cidrs = var.operator_cidrs
}

module "storage" {
  source  = "../../modules/storage"
  project = var.project
}

module "mlflow" {
  public_access               = var.public_access
  operator_cidrs              = var.operator_cidrs
  certificate_arn             = var.certificate_arn
  public_hostname             = var.public_hostname
  cognito                     = var.cognito
  mlflow_app_secret_arn       = aws_secretsmanager_secret.app["mlflow"].arn
  database_bootstrap_complete = var.database_bootstrap_complete
  source                      = "../../modules/mlflow"

  project              = var.project
  vpc_id               = module.network.vpc_id
  public_subnet_ids    = module.network.public_subnet_ids
  private_subnet_ids   = module.network.private_subnet_ids
  sg_alb_id            = module.network.sg_alb_id
  sg_mlflow_id         = module.network.sg_mlflow_id
  sg_rds_id            = module.network.sg_rds_id
  rds_instance_class   = var.rds_instance_class
  mlflow_image         = lookup(var.release_images, "mlflow", "${module.storage.ecr_mlflow_url}:${var.mlflow_image_tag}")
  artifacts_bucket     = module.storage.artifacts_bucket
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  log_retention_days   = var.log_retention_days

  # Credencial: nace en infra/envs/prod/rds_secret.tf (raiz), NO en el modulo.
  rds_password            = random_password.rds.result
  rds_password_secret_arn = aws_secretsmanager_secret.rds.arn

  # Ciclo de vida: los tres defaults son protectivos; teardown/destroy los
  # sobreescriben por -var (#8.5). Sin cablearlos, esos -var son no-op.
  rds_snapshot_identifier       = var.rds_snapshot_identifier
  rds_deletion_protection       = var.rds_deletion_protection
  rds_skip_final_snapshot       = var.rds_skip_final_snapshot
  rds_final_snapshot_identifier = var.rds_final_snapshot_identifier
}

module "batch" {
  source = "../../modules/batch"

  project              = var.project
  private_subnet_ids   = module.network.private_subnet_ids
  sg_batch_id          = module.network.sg_batch_id
  ecr_trainer_url      = module.storage.ecr_trainer_url
  trainer_image_tag    = var.trainer_image_tag
  trainer_image        = lookup(var.release_images, "trainer", "${module.storage.ecr_trainer_url}:${var.trainer_image_tag}")
  spot_max_vcpus       = var.spot_max_vcpus
  ondemand_max_vcpus   = var.ondemand_max_vcpus
  instance_type        = var.batch_instance_type
  tracking_uri         = module.mlflow.internal_tracking_uri
  artifacts_bucket     = module.storage.artifacts_bucket
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  data_bucket_arn      = module.storage.data_bucket_arn
  log_retention_days   = var.log_retention_days
}

module "monitoring" {
  source = "../../modules/monitoring"

  project              = var.project
  alert_email          = var.alert_email
  batch_job_queue_name = module.batch.job_queue_spot
  alb_arn_suffix       = module.mlflow.alb_arn_suffix
  varieties            = var.varieties_allowed
  mape_alarm_threshold = var.mape_alarm_threshold
}

module "lambdas" {
  admission_table_name = module.storage.admission_table_name
  admission_table_arn  = module.storage.admission_table_arn
  source               = "../../modules/lambdas"

  project                 = var.project
  job_queue_spot_arn      = module.batch.job_queue_spot_arn
  job_queue_ondemand_arn  = module.batch.job_queue_ondemand_arn
  job_queue_spot_name     = module.batch.job_queue_spot
  job_queue_ondemand_name = module.batch.job_queue_ondemand
  job_definition_name     = module.batch.job_definition_name
  data_bucket             = module.storage.data_bucket
  varieties_allowed       = var.varieties_allowed
  sns_topic_arn           = module.monitoring.sns_topic_arn
  batch_log_group_name    = module.batch.log_group_name
  log_retention_days      = var.log_retention_days
  lambdas_src_dir         = "${path.module}/../../lambdas"
}

module "scheduler" {
  database_bootstrap_complete = var.database_bootstrap_complete
  admission_table_name        = module.storage.admission_table_name
  admission_table_arn         = module.storage.admission_table_arn
  source                      = "../../modules/scheduler"

  project                 = var.project
  ecs_cluster_name        = module.mlflow.cluster_name
  ecs_service_name_mlflow = module.mlflow.service_name
  ecs_service_name_api    = module.api.service_name
  ecs_service_name_ui     = module.ui.service_name
  rds_instance_id         = module.mlflow.rds_instance_id
  job_queue_spot_name     = module.batch.job_queue_spot
  job_queue_ondemand_name = module.batch.job_queue_ondemand
  work_start_hour_local   = var.work_start_hour_local
  work_end_hour_local     = var.work_end_hour_local
  workdays_cron           = var.workdays_cron
  log_retention_days      = var.log_retention_days
  lambdas_src_dir         = "${path.module}/../../lambdas"
}

module "cicd" {
  apply_policy_json = var.cicd_apply_policy_json
  plan_policy_json  = var.cicd_plan_policy_json
  source            = "../../modules/cicd"
  count             = var.enable_cicd ? 1 : 0

  project           = var.project
  github_org        = var.github_org
  github_repo       = var.github_repo
  oidc_provider_arn = data.aws_iam_openid_connect_provider.github[0].arn
}

module "consumer_iam" {
  source = "../../modules/consumer-iam"
  count  = var.enable_consumer_iam ? 1 : 0

  project              = var.project
  artifacts_bucket_arn = module.storage.artifacts_bucket_arn
  consumer_oidc_arn    = data.aws_iam_openid_connect_provider.github[0].arn
  consumer_org         = var.consumer_org
  consumer_repo        = var.consumer_repo
}

module "api" {
  certificate_arn             = var.certificate_arn
  cognito                     = var.cognito
  database_bootstrap_complete = var.database_bootstrap_complete
  source                      = "../../modules/api"

  project                        = var.project
  vpc_id                         = module.network.vpc_id
  private_subnet_ids             = module.network.private_subnet_ids
  sg_api_id                      = module.network.sg_api_id
  ecs_cluster_id                 = module.mlflow.cluster_id
  alb_listener_arn               = module.mlflow.alb_listener_arn
  service_discovery_namespace_id = module.mlflow.service_discovery_namespace_id
  api_image                      = lookup(var.release_images, "api", "${module.storage.ecr_api_url}:${var.api_image_tag}")
  mlflow_tracking_uri            = "http://mlflow.${var.project}.local:5000"
  model_registry_prefix          = var.model_registry_prefix
  mlflow_preload_models          = var.api_preload_models
  rds_address                    = module.mlflow.rds_address
  # Del recurso de la RAIZ, no de un output de module.mlflow: ese output se
  # removio cuando el secret se movio a rds_secret.tf (#3.5.2.a, ADR-009).
  rds_password_secret_arn = aws_secretsmanager_secret.app["forecast"].arn
  artifacts_bucket        = module.storage.artifacts_bucket
  artifacts_bucket_arn    = module.storage.artifacts_bucket_arn
  cors_origins            = module.mlflow.tracking_uri
  cpu                     = var.api_cpu
  memory                  = var.api_memory
  log_retention_days      = var.log_retention_days
}

module "ui" {
  certificate_arn             = var.certificate_arn
  cognito                     = var.cognito
  database_bootstrap_complete = var.database_bootstrap_complete
  source                      = "../../modules/ui"

  project            = var.project
  vpc_id             = module.network.vpc_id
  private_subnet_ids = module.network.private_subnet_ids
  sg_ui_id           = module.network.sg_ui_id
  ecs_cluster_id     = module.mlflow.cluster_id
  alb_listener_arn   = module.mlflow.alb_listener_arn
  ui_image           = lookup(var.release_images, "ui", "${module.storage.ecr_ui_url}:${var.ui_image_tag}")
  api_internal_url   = module.api.internal_url
  cpu                = var.ui_cpu
  memory             = var.ui_memory
  log_retention_days = var.log_retention_days
}

resource "terraform_data" "release_contract" {
  lifecycle {
    precondition {
      condition     = !var.enable_cicd || (var.cicd_apply_policy_json != null && var.cicd_plan_policy_json != null)
      error_message = "CI requiere políticas plan/apply explícitas y revisadas; no se otorga acceso administrador."
    }
    precondition {
      condition     = !var.public_access || alltrue([for key in ["trainer", "mlflow", "api", "ui"] : contains(keys(var.release_images), key)])
      error_message = "Exposición pública requiere las cuatro imágenes por digest."
    }
  }
}
````

### Archivo conservado: `infra/envs/prod/outputs.tf`

````hcl
output "alb_dns" {
  description = "DNS publico del ALB (MLflow + API + UI)."
  value       = module.mlflow.alb_dns
}

output "tracking_uri" {
  description = "URL completa para MLFLOW_TRACKING_URI."
  value       = module.mlflow.tracking_uri
}

output "ecr_trainer_url" {
  description = "URL del repo ECR del trainer (para docker push)."
  value       = module.storage.ecr_trainer_url
}

output "ecr_mlflow_url" {
  description = "URL del repo ECR del MLflow custom."
  value       = module.storage.ecr_mlflow_url
}

output "ecr_api_url" {
  description = "URL del repo ECR de la API (FastAPI)."
  value       = module.storage.ecr_api_url
}

output "ecr_ui_url" {
  description = "URL del repo ECR de la UI (React + nginx)."
  value       = module.storage.ecr_ui_url
}

output "ui_url" {
  description = "URL publica de la UI (React) detras del ALB."
  value       = "${module.mlflow.tracking_uri}${module.ui.app_path}"
}

output "api_docs_url" {
  description = "URL publica del Swagger de la API."
  value       = "${module.mlflow.tracking_uri}/docs"
}

output "data_bucket" {
  value = module.storage.data_bucket
}

output "artifacts_bucket" {
  value = module.storage.artifacts_bucket
}

output "job_queue_spot" {
  value = module.batch.job_queue_spot
}

output "job_queue_ondemand" {
  value = module.batch.job_queue_ondemand
}

output "job_definition_name" {
  value = module.batch.job_definition_name
}

output "dispatcher_function_name" {
  value = module.lambdas.dispatcher_function_name
}

output "sns_topic_arn" {
  value = module.monitoring.sns_topic_arn
}

output "gha_deploy_role_arn" {
  description = "Role que asume GitHub Actions para `terraform apply`. null si enable_cicd=false."
  value       = var.enable_cicd ? module.cicd[0].gha_deploy_role_arn : null
}

output "gha_train_role_arn" {
  description = "Role que asume GitHub Actions para invocar Lambda dispatcher. null si enable_cicd=false."
  value       = var.enable_cicd ? module.cicd[0].gha_train_role_arn : null
}

output "consumer_role_arn" {
  description = "Role que asume el repo consumer (ml_serving) via OIDC para descargar artifacts."
  value       = var.enable_consumer_iam ? module.consumer_iam[0].consumer_role_arn : null
}

output "gha_build_role_arn" {
  value = var.enable_cicd ? module.cicd[0].build_role_arn : null
}
output "gha_plan_role_arn" {
  value = var.enable_cicd ? module.cicd[0].plan_role_arn : null
}
output "mlflow_app_secret_arn" {
  value = aws_secretsmanager_secret.app["mlflow"].arn
}
output "forecast_app_secret_arn" {
  value = aws_secretsmanager_secret.app["forecast"].arn
}
output "promotion_lock_table" {
  value = module.storage.promotion_table_name
}
````

### Archivo conservado: `infra/envs/prod/rds_secret.tf`

````hcl
# infra/envs/prod/rds_secret.tf
# Vive en la RAIZ para SOBREVIVIR a `task ops:teardown`, que destruye
# module.mlflow (el RDS incluido). Si la password se destruyera con el modulo,
# el rebuild generaria una nueva y no coincidiria con la del snapshot
# restaurado -> el rebuild fallaria hasta rotar la credencial. Ver #8.5.
resource "random_password" "rds" {
  length  = 32
  special = false # algunos chars rompen connection strings -> evitar
}

resource "aws_secretsmanager_secret" "rds" {
  name = "${var.project}-rds-password"
}

resource "aws_secretsmanager_secret_version" "rds" {
  secret_id     = aws_secretsmanager_secret.rds.id
  secret_string = random_password.rds.result
}

resource "random_password" "app" {
  for_each = toset(["mlflow", "forecast"])
  length   = 32
  special  = false
}
resource "aws_secretsmanager_secret" "app" {
  for_each = toset(["mlflow", "forecast"])
  name     = "${var.project}-${each.key}-app-password"
}
resource "aws_secretsmanager_secret_version" "app" {
  for_each      = toset(["mlflow", "forecast"])
  secret_id     = aws_secretsmanager_secret.app[each.key].id
  secret_string = random_password.app[each.key].result
}
````

### Archivo conservado: `infra/envs/prod/terraform.tfvars.example`

````text
# Copiar a environment.auto.tfvars.json o terraform.tfvars; configurar valores propios.
alert_email = "operations@example.com"
public_access = false
operator_cidrs = []
database_bootstrap_complete = false
enable_cicd = false
enable_consumer_iam = false
# Las imágenes del release se generan en release/release.auto.tfvars.json.
# Para acceso público: certificate_arn, public_hostname, cognito y CIDRs explícitos.
# Para CI: github_org, github_repo, plan_policy_json y apply_policy_json propios.
````

### Archivo conservado: `infra/envs/prod/tests/profiles.tftest.hcl`

````hcl
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012", arn = "arn:aws:iam::123456789012:root" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
  mock_data "aws_region" {
    defaults = { region = "us-east-1", name = "us-east-1", id = "us-east-1" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_iam_instance_profile" {
    defaults = { arn = "arn:aws:iam::123456789012:instance-profile/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:mock" }
  }
  mock_resource "aws_lb" {
    defaults = { arn = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/app/mock/1234567890123456" }
  }
}
variables {
  alert_email            = "test@example.com"
  github_org             = "example"
  github_repo            = "training"
  consumer_org           = "example"
  consumer_repo          = "consumer"
  cicd_apply_policy_json = "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Deny\",\"Action\":\"*\",\"Resource\":\"*\"}]}"
  cicd_plan_policy_json  = "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Deny\",\"Action\":\"*\",\"Resource\":\"*\"}]}"
}
run "private_default" {
  command = plan
  assert {
    condition     = var.public_access == false && length(var.operator_cidrs) == 0 && var.database_bootstrap_complete == false
    error_message = "Default must remain closed and services await DB bootstrap."
  }
}
run "ci_only" {
  command = plan
  variables { enable_cicd = true }
}
run "consumer_only" {
  command = plan
  variables { enable_consumer_iam = true }
}
run "ci_and_consumer" {
  command = plan
  variables {
    enable_cicd         = true
    enable_consumer_iam = true
  }
}
````

### Archivo conservado: `infra/envs/prod/variables.tf`

````hcl
variable "project" {
  description = "Slug del proyecto (prefijo de todos los recursos)."
  type        = string
  default     = "ml-training"
}

variable "region" {
  description = "Region AWS para todo el deployment."
  type        = string
  default     = "us-east-1"
}

variable "vpc_cidr" {
  description = "CIDR de la VPC. /16 da espacio para 65k IPs."
  type        = string
  default     = "10.20.0.0/16"
}

variable "alert_email" {
  description = "Email que recibe notificaciones SNS (job FAILED, MAPE high)."
  type        = string
}

variable "enable_cicd" {
  description = "Activa CI/CD (OIDC + module.cicd). Default false: el stand-up completo corre sin bootstrap-oidc.sh ni github_org/repo. Poner true tras #2.5 + re-apply."
  type        = bool
  default     = false
}

variable "github_org" {
  description = "Organizacion / usuario GitHub que aloja el repo (para OIDC trust). Solo requerido con enable_cicd=true."
  type        = string
  default     = ""
}

variable "github_repo" {
  description = "Nombre del repo (sin la org). Para trust policy OIDC. Solo requerido con enable_cicd=true."
  type        = string
  default     = ""
}

variable "enable_nat" {
  description = "Gate del NAT gateway + EIP + ruta privada default (modulo network). Default true. `task teardown` lo pone en false para LIBERAR el NAT (~$33/mes idle) preservando VPC/subnets/SGs; rebuild/deploy lo recrean."
  type        = bool
  default     = true
}

variable "rds_deletion_protection" {
  description = "deletion_protection del RDS MLflow. Default true (protectivo). teardown/destroy lo levantan via AWS CLI antes del destroy."
  type        = bool
  default     = true
}

variable "rds_skip_final_snapshot" {
  description = "skip_final_snapshot del RDS MLflow. Default false (protectivo: un destroy a mano igual deja copia). teardown/destroy lo pasan en TRUE porque ya tomaron un backup verificado ANTES del destroy (ensure_backup, #8.5) y el final_snapshot seria un duplicado de ~8 min."
  type        = bool
  default     = false
}

variable "rds_final_snapshot_identifier" {
  description = "Identificador del snapshot final del RDS (solo si rds_skip_final_snapshot=false). Red de seguridad para destroys manuales; las tareas del repo no lo usan (respaldan antes). Vacio = <project>-mlflow-final."
  type        = string
  default     = ""
}

variable "rds_snapshot_identifier" {
  description = "Backup desde el que RESTAURAR el RDS al crearlo. Vacio (default) = instancia nueva y vacia. Lo inyectan `task deploy` y `task ops:rebuild` via resolve_restore_snapshot(); ver tasks/lib/snapshot.sh y #8.5."
  type        = string
  default     = ""
}

variable "varieties_allowed" {
  description = "Allow-list defensivo para el Lambda dispatcher (rechaza submits con variety no listada). NO define las variedades del modelo: la verdad esta en las hojas del Excel (data/BD_HISTORICO_ACUMULADO.xlsx) y se descubre dinamicamente con src/step_01_load/data_loader.py::list_varieties(). Esta lista solo previene typos en `aws lambda invoke`."
  type        = list(string)
  default     = ["POP", "JUPITER", "VENTURA", "SEKOYA", "ALLISON", "STELLA"]
}

variable "spot_max_vcpus" {
  description = "Maximo de vCPUs simultaneas en la queue Spot."
  type        = number
  default     = 16
}

variable "ondemand_max_vcpus" {
  description = "Maximo de vCPUs simultaneas en la queue On-Demand (solo prod_xl)."
  type        = number
  default     = 16
}

variable "batch_instance_type" {
  description = "Tipo de instancia EC2 que arranca Batch."
  type        = string
  default     = "c6i.2xlarge"
}

variable "rds_instance_class" {
  description = "Clase RDS. Hostea DOS bases: MLflow backend + `forecasts` de la API (Capa 4.5). db.t4g.small da holgura de RAM/conexiones para el stack completo; db.t4g.micro alcanza a muy bajo trafico."
  type        = string
  default     = "db.t4g.small"
}

variable "mlflow_image_tag" {
  description = "Tag de la imagen MLflow en ECR (build manual una vez)."
  type        = string
  default     = "v3.12.0"
}

variable "trainer_image_tag" {
  description = "Tag de la imagen del trainer. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "mape_alarm_threshold" {
  description = "Umbral de MAPE (%) para disparar alarma CloudWatch."
  type        = number
  default     = 25
}

variable "log_retention_days" {
  description = "Dias que CloudWatch retiene logs."
  type        = number
  default     = 14
}

variable "work_start_hour_local" {
  description = "Hora local de arranque del scheduler (PET, UTC-5)."
  type        = number
  default     = 8
}

variable "work_end_hour_local" {
  description = "Hora local de apagado del scheduler."
  type        = number
  default     = 16
}

variable "workdays_cron" {
  description = "Dias con ventana encendida (ciclo miercoles+jueves)."
  type        = string
  default     = "WED,THU"
}

variable "enable_consumer_iam" {
  description = "Activa el consumidor externo legacy; API/UI de este repo no lo necesitan."
  type        = bool
  default     = false
}

variable "consumer_org" {
  description = "OPCIONAL/LEGACY (Patch 13.5): org de GitHub de un repo serving EXTERNO que asume el rol cross-repo via OIDC. La API+UI in-repo (Capa 4.5) NO usan esto."
  type        = string
  default     = ""
}

variable "consumer_repo" {
  description = "Nombre del repo consumer (ej. ml_serving). Junto con consumer_org arma el subject del trust policy."
  type        = string
  default     = ""
  validation {
    condition     = !var.enable_consumer_iam || (trimspace(var.consumer_org) != "" && trimspace(var.consumer_repo) != "")
    error_message = "El consumidor externo requiere consumer_org y consumer_repo."
  }
}

variable "api_image_tag" {
  description = "Tag de la imagen de la API en ECR. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "ui_image_tag" {
  description = "Tag de la imagen de la UI en ECR. CI/CD lo sobreescribe por commit SHA."
  type        = string
  default     = "latest"
}

variable "model_registry_prefix" {
  description = "Prefijo del registered model en MLflow. Debe coincidir con MODEL_REGISTRY_PREFIX del trainer (src/config.py)."
  type        = string
  default     = "rnd-forest-"
}

variable "api_preload_models" {
  description = "Precargar TODOS los modelos al boot de la API. false = lazy (recomendado en prod: arranque rapido y menos RAM)."
  type        = bool
  default     = false
}

variable "api_cpu" {
  type    = number
  default = 1024
}
variable "api_memory" {
  type    = number
  default = 2048
}
variable "ui_cpu" {
  type    = number
  default = 512
}
variable "ui_memory" {
  type    = number
  default = 1024
}

variable "public_access" {
  type    = bool
  default = false
}
variable "operator_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && cidr != "0.0.0.0/0"])
    error_message = "Usar CIDR IPv4 de operadores, nunca 0.0.0.0/0."
  }
}
variable "certificate_arn" {
  type    = string
  default = ""
}
variable "public_hostname" {
  type    = string
  default = ""
}
variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}

variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
variable "release_images" {
  type    = map(string)
  default = {}
  validation {
    condition     = alltrue([for image in values(var.release_images) : can(regex("@sha256:[0-9a-f]{64}$", image))])
    error_message = "release_images debe contener URIs por digest."
  }
}
variable "cicd_apply_policy_json" {
  type        = string
  default     = null
  description = "Política aprobada específica de cuenta/ARN. No existe fallback administrador."
}
variable "cicd_plan_policy_json" {
  type        = string
  default     = null
  description = "Lecturas de recursos/state y locks limitados; sin permisos apply."
}
````

### Archivo conservado: `infra/envs/prod/versions.tf`

````hcl
terraform {
  required_version = ">= 1.10.0, < 2.0.0" # ≥1.10 obligatorio: el backend usa use_lockfile=true (ignorado en silencio en 1.6–1.9)

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "Terraform"
      Env       = "prod"
    }
  }
}
````

### Archivo conservado: `infra/lambdas/admission.py`

````python
"""Shared admission lock for dispatcher and scheduler; no unsafe lease expiry."""
import os
import uuid
from contextlib import contextmanager

import boto3


def table():
    return boto3.resource("dynamodb").Table(os.environ["ADMISSION_TABLE"])


@contextmanager
def locked():
    db = table()
    owner = uuid.uuid4().hex
    db.put_item(Item={"request_key": "__lock", "owner": owner},
                ConditionExpression="attribute_not_exists(request_key)")
    try:
        yield db
    finally:
        db.delete_item(Key={"request_key": "__lock"}, ConditionExpression="#o = :o",
                       ExpressionAttributeNames={"#o": "owner"},
                       ExpressionAttributeValues={":o": owner})


def unresolved(db):
    args = {"ConsistentRead": True}
    while True:
        page = db.scan(**args)
        if any(item.get("state") == "SUBMITTING" for item in page.get("Items", [])):
            return True
        if not page.get("LastEvaluatedKey"):
            return False
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
````

### Archivo conservado: `infra/lambdas/dispatcher.py`

````python
"""Validated, version-pinned, idempotent Batch admission."""
from __future__ import annotations

import hashlib
import json
import os
import re

import boto3
from admission import locked


def normalize_payload(event, allowed):
    if not isinstance(event, dict):
        raise ValueError("event debe ser un objeto")
    payload = event.get("detail", event)
    if not isinstance(payload, dict):
        raise ValueError("detail debe ser un objeto")
    if len(json.dumps(payload).encode()) > 8192:
        raise ValueError("payload demasiado grande")
    raw = payload.get("varieties")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("varieties debe ser texto no vacío")
    varieties = sorted(allowed if raw.strip().lower() == "all" else
                       {v.strip().upper() for v in raw.split(",") if v.strip()})
    if not varieties or not set(varieties) <= allowed:
        raise ValueError("varieties vacío o fuera de allowlist")
    tuning = payload.get("tuning", "prod")
    mode = payload.get("mode", "train")
    if not isinstance(tuning, str) or tuning not in {"smoke", "dev", "prod", "prod_xl"}:
        raise ValueError("tuning inválido")
    if not isinstance(mode, str) or mode not in {"train", "eda"}:
        raise ValueError("mode inválido")
    key = payload.get("s3_data_key", "BD_HISTORICO_ACUMULADO.xlsx")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._/\-]{1,1000}\.xlsx", key):
        raise ValueError("s3_data_key inválido")
    parallel = payload.get("parallel", 1)
    if type(parallel) is not int or not 1 <= parallel <= 32:
        raise ValueError("parallel debe ser entero entre 1 y 32")
    token = payload.get("retrain_token", "")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,64}", token):
        raise ValueError("retrain_token inválido")
    return dict(varieties=varieties, tuning=tuning, mode=mode, key=key,
                parallel=parallel, retrain_token=token)


def handler(event, _context):
    try:
        payload = normalize_payload(event, set(os.environ["VARIETIES_ALLOWED"].split(",")))
    except ValueError as exc:
        return {"statusCode": 400, "body": str(exc)}
    s3, batch = boto3.client("s3"), boto3.client("batch")
    bucket = os.environ["DATA_BUCKET"]
    version = s3.head_object(Bucket=bucket, Key=payload["key"]).get("VersionId")
    if not version or version == "null":
        raise RuntimeError("Dataset debe estar versionado antes de submit")
    definitions = batch.describe_job_definitions(
        jobDefinitionName=os.environ["JOB_DEFINITION"], status="ACTIVE")["jobDefinitions"]
    definition = max(definitions, key=lambda item: item["revision"])
    image = definition["containerProperties"]["image"]
    if not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise RuntimeError("La job definition requiere imagen por digest")
    request_key = hashlib.sha256(json.dumps(
        {**payload, "bucket": bucket, "version": version,
         "definition": definition["jobDefinitionArn"]}, sort_keys=True).encode()).hexdigest()
    with locked() as db:
        control = db.get_item(Key={"request_key": "__control"}, ConsistentRead=True).get("Item", {})
        if not control.get("enabled", False):
            return {"statusCode": 409, "body": "Admisión cerrada; ejecutar start verificado"}
        existing = db.get_item(Key={"request_key": request_key}, ConsistentRead=True).get("Item")
        if existing:
            if existing.get("jobId"):
                return {"statusCode": 200, "body": {"jobId": existing["jobId"], "deduplicated": True}}
            return {"statusCode": 409, "body": "Submit incierto; reconciliar antes de reintentar"}
        db.put_item(Item={"request_key": request_key, "state": "SUBMITTING"},
                    ConditionExpression="attribute_not_exists(request_key)")
        command = ["--varieties", ",".join(payload["varieties"])]
        command += (["--eda"] if payload["mode"] == "eda" else
                    ["--tuning", payload["tuning"], "--parallel-varieties", str(payload["parallel"])])
        result = batch.submit_job(
            jobName=f"{os.environ['PROJECT']}-{request_key[:32]}",
            jobQueue=os.environ["JOB_QUEUE_ONDEMAND" if payload["tuning"] == "prod_xl" else "JOB_QUEUE_SPOT"],
            jobDefinition=definition["jobDefinitionArn"],
            containerOverrides={"command": command, "environment": [
                {"name": "S3_DATA_BUCKET", "value": bucket},
                {"name": "S3_DATA_KEY", "value": payload["key"]},
                {"name": "S3_DATA_VERSION_ID", "value": version},
                {"name": "IMAGE_DIGEST", "value": image.split("@", 1)[1]},
                {"name": "TRAINING_INVOCATION_ID", "value": request_key},
            ]}, tags={"request_key": request_key})
        db.put_item(Item={"request_key": request_key, "state": "SUBMITTED", "jobId": result["jobId"]})
        return {"statusCode": 200, "body": {"jobId": result["jobId"], "request_key": request_key}}
````

### Archivo conservado: `infra/lambdas/notifier.py`

````python
"""Lambda notifier: traduce un evento de Batch FAILED a un email SNS legible."""

from __future__ import annotations

import json
import logging
import os

import boto3

log = logging.getLogger()
log.setLevel(logging.INFO)

sns = boto3.client("sns")

SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
AWS_REGION = os.environ["AWS_REGION"]
BATCH_LOG_GROUP = os.environ["BATCH_LOG_GROUP"]

def _cw_url_encode(s: str) -> str:
    """CloudWatch UI hace doble URL-decode del log group/stream name.

    "/" se vuelve "$252F" (% URL-encoded a %25, luego %25 + 2F = $252F).
    """
    return s.replace("/", "$252F")

def handler(event, _context):
    log.info("event: %s", json.dumps(event)[:1500])

    detail = event.get("detail", {})
    job_id = detail.get("jobId")
    if not job_id:
        return {"statusCode": 400, "body": "no jobId in event"}

    job_name   = detail.get("jobName", "?")
    queue_arn  = detail.get("jobQueue", "?")
    reason     = detail.get("statusReason", "?")
    container  = detail.get("container", {})
    exit_code  = container.get("exitCode", "?")
    log_stream = container.get("logStreamName")

    log_url = "(no log stream)"
    if log_stream:
        log_url = (
            f"https://{AWS_REGION}.console.aws.amazon.com/cloudwatch/home"
            f"?region={AWS_REGION}#logsV2:log-groups/log-group/"
            f"{_cw_url_encode(BATCH_LOG_GROUP)}/log-events/"
            f"{_cw_url_encode(log_stream)}"
        )

    subject = f"[ml-training] Job FAILED: {job_name}"
    body = "\n".join([
        f"Job ID:    {job_id}",
        f"Job name:  {job_name}",
        f"Queue:     {queue_arn.rsplit('/', 1)[-1]}",
        f"Exit code: {exit_code}",
        f"Reason:    {reason}",
        f"Logs:      {log_url}",
    ])

    sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject[:100], Message=body)
    log.info("notified jobId=%s", job_id)
    return {"statusCode": 200, "body": "notified"}
````

### Archivo conservado: `infra/lambdas/scheduler.py`

````python
"""Lambda scheduler: start/stop RDS + Fargate.

Acciones:
- start:    arranca RDS + ECS services secuencialmente (RDS -> MLflow -> API/UI)
- stop:     baja ECS services a 0 + para RDS. Antes chequea Batch jobs RUNNING.
- keepstop: cada 6h. Si RDS quedo RUNNING fuera de ventana, lo re-para.
            Ventana parametrizada via WORKDAYS_CRON + WORK_START_LOCAL +
            WORK_END_LOCAL + TZ_OFFSET_HOURS (se evalua en hora local, no UTC).
"""

from __future__ import annotations

import logging
import os
import time

import boto3
from admission import locked, unresolved

log = logging.getLogger()
log.setLevel(logging.INFO)

ecs   = boto3.client("ecs")
rds   = boto3.client("rds")
batch = boto3.client("batch")

ECS_CLUSTER        = os.environ["ECS_CLUSTER"]
ECS_SVC_MLFLOW     = os.environ["ECS_SVC_MLFLOW"]
ECS_SVC_API        = os.environ.get("ECS_SVC_API", "api")
ECS_SVC_UI         = os.environ.get("ECS_SVC_UI", "ui")
RDS_INSTANCE       = os.environ["RDS_INSTANCE"]
JOB_QUEUE_SPOT     = os.environ["JOB_QUEUE_SPOT"]
JOB_QUEUE_ONDEMAND = os.environ["JOB_QUEUE_ONDEMAND"]

_WEEKDAY_MAP = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}

def _parse_workdays(cron_token: str) -> set[int]:
    """Parsea 'MON,WED,FRI' o 'MON-FRI' a un set de tm_wday (0=lunes)."""
    cron_token = cron_token.strip().upper()
    if "-" in cron_token:
        a, b = cron_token.split("-", 1)
        ia, ib = _WEEKDAY_MAP[a.strip()], _WEEKDAY_MAP[b.strip()]
        return set(range(ia, ib + 1))
    return {_WEEKDAY_MAP[tok.strip()] for tok in cron_token.split(",") if tok.strip()}

def _running_jobs() -> list[str]:
    """Todos los jobs activos; un error de AWS impide continuar el apagado."""
    ids: list[str] = []
    paginator = batch.get_paginator("list_jobs")
    for queue in (JOB_QUEUE_SPOT, JOB_QUEUE_ONDEMAND):
        for status in ("SUBMITTED", "PENDING", "RUNNABLE", "STARTING", "RUNNING"):
            for resp in paginator.paginate(jobQueue=queue, jobStatus=status):
                ids.extend(j["jobId"] for j in resp.get("jobSummaryList", []))
    return ids

def _set_desired(service: str, count: int) -> bool:
    """Solicitar un cambio y reportar servicios ausentes explícitamente."""
    try:
        ecs.update_service(cluster=ECS_CLUSTER, service=service, desiredCount=count)
        log.info("ecs %s -> desiredCount=%d", service, count)
        return True
    except (ecs.exceptions.ServiceNotFoundException,
            ecs.exceptions.ServiceNotActiveException):
        log.warning("ecs %s no existe o esta INACTIVE (stack hibernado?) -> skip", service)
        raise RuntimeError(f"Servicio {service} ausente o inactivo") from None

def _start():
    """Wake secuencial: RDS -> MLflow -> API/UI (Patch 13.3).

    Por que serializar y no lanzar todo en paralelo:
    1. El container MLflow intenta conectar a RDS al arrancar. Si RDS
       no esta available, falla healthcheck startPeriod -> ECS lo
       reinicia. Costoso en tiempo.
    2. La API hace lazy-load de los modelos desde MLflow: si arranca
       antes, la UI muestra el stack vacio. Mejor secuencial.
    """
    log.info("=== START (secuencial: RDS -> MLflow -> API/UI) ===")

    db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
    if db["DBInstanceStatus"] == "stopped":
        rds.start_db_instance(DBInstanceIdentifier=RDS_INSTANCE)
        log.info("rds start_db_instance ack")

    state = db["DBInstanceStatus"]
    for i in range(48):
        db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
        state = db["DBInstanceStatus"]
        log.info("rds[%d]=%s", i, state)
        if state == "available":
            break
        time.sleep(10)
    else:
        raise RuntimeError(f"RDS no available tras 8 min (estado={state})")

    log.info("rds OK -> arrancando MLflow")

    if _set_desired(ECS_SVC_MLFLOW, 1):
        for i in range(30):
            svc = ecs.describe_services(cluster=ECS_CLUSTER, services=[ECS_SVC_MLFLOW])["services"][0]
            running = svc.get("runningCount", 0)
            log.info("mlflow[%d]: running=%d desired=%d", i, running, svc.get("desiredCount", 0))
            if running >= 1:
                break
            time.sleep(10)
        else:
            raise RuntimeError("MLflow no está running tras 5 min")

    for svc in (ECS_SVC_API, ECS_SVC_UI):
        _set_desired(svc, 1)
    log.info("=== START OK ===")

def _stop():
    log.info("=== STOP ===")
    running = _running_jobs()
    if running:
        log.warning(
            "Batch jobs activos (%d): %s. Postponiendo stop hasta proximo cron.",
            len(running), running[:5]
        )
        raise RuntimeError("Drain pendiente: hay jobs Batch activos")

    services = [ECS_SVC_MLFLOW, ECS_SVC_API, ECS_SVC_UI]
    for svc in services:
        _set_desired(svc, 0)
    ecs.get_waiter("services_stable").wait(
        cluster=ECS_CLUSTER, services=services,
        WaiterConfig={"Delay": 10, "MaxAttempts": 30})
    observed = ecs.describe_services(cluster=ECS_CLUSTER, services=services)
    if observed.get("failures") or len(observed.get("services", [])) != len(services):
        raise RuntimeError("No se pudo verificar el drain de ECS")
    if any(s.get("runningCount", 0) or s.get("pendingCount", 0) or s.get("desiredCount", 0)
           for s in observed["services"]):
        raise RuntimeError("ECS aún tiene tareas; no apagar RDS")
    db = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
    state = db["DBInstanceStatus"]
    if state == "available":
        rds.stop_db_instance(DBInstanceIdentifier=RDS_INSTANCE)
    elif state not in {"stopping", "stopped"}:
        raise RuntimeError(f"RDS no puede apagarse desde {state}")
    for _ in range(30):
        current = rds.describe_db_instances(DBInstanceIdentifier=RDS_INSTANCE)["DBInstances"][0]
        if current["DBInstanceStatus"] == "stopped":
            return
        time.sleep(15)
    raise RuntimeError("Timeout esperando RDS stopped; admisión permanece cerrada")

def _handle(event, _context):
    action = (event or {}).get("action", "stop")
    if action == "start":
        _start()
    elif action == "stop":
        _stop()
    else:
        raise ValueError(f"action desconocida: {action}")
    return {"statusCode": 200, "body": action}


def handler(event, context):
    action = (event or {}).get("action", "stop")
    # keepstop delegates to the same drain protocol; no independent DB stop.
    if action == "keepstop":
        now = time.gmtime(time.time() + int(os.environ.get("TZ_OFFSET_HOURS", "-5")) * 3600)
        if (now.tm_wday in _parse_workdays(os.environ.get("WORKDAYS_CRON", "WED,THU"))
                and int(os.environ.get("WORK_START_LOCAL", "8")) <= now.tm_hour
                < int(os.environ.get("WORK_END_LOCAL", "16"))):
            return {"statusCode": 200, "body": "in-window"}
        action = "stop"
    if action not in {"start", "stop"}:
        raise ValueError("Acción inválida")
    if action == "start" and os.environ.get("DATABASE_BOOTSTRAP_COMPLETE") != "true":
        raise RuntimeError("Inicializar y verificar roles de base de datos antes de start")
    with locked() as db:
        db.put_item(Item={"request_key": "__control", "enabled": False})
        if action == "stop" and unresolved(db):
            raise RuntimeError("Submit incierto; no apagar hasta reconciliar")
        result = _handle({"action": action}, context)
        if action == "start":
            ecs.get_waiter("services_stable").wait(
                cluster=ECS_CLUSTER, services=[ECS_SVC_MLFLOW, ECS_SVC_API, ECS_SVC_UI],
                WaiterConfig={"Delay": 10, "MaxAttempts": 12})
            db.put_item(Item={"request_key": "__control", "enabled": True})
        return result
````

### Archivo conservado: `infra/modules/_shared/assume-batch-service.json`

````json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "batch.amazonaws.com"
      }
    }
  ]
}
````

### Archivo conservado: `infra/modules/_shared/assume-ec2.json`

````json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "ec2.amazonaws.com"
      }
    }
  ]
}
````

### Archivo conservado: `infra/modules/_shared/assume-ecs-tasks.json`

````json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "ecs-tasks.amazonaws.com"
      }
    }
  ]
}
````

### Archivo conservado: `infra/modules/_shared/assume-github-oidc.json.tftpl`

````text
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Principal": {
        "Federated": "${provider_arn}"
      },
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": [
            "repo:${org}/${repo}:ref:refs/heads/main",
            "repo:${org}/${repo}:environment:production"
          ]
        }
      }
    }
  ]
}
````

### Archivo conservado: `infra/modules/_shared/assume-lambda.json`

````json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      }
    }
  ]
}
````

### Archivo conservado: `infra/modules/api/main.tf`

````hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "api" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/api"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "api_exec" {
  name               = "${var.project}-api-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "api_exec" {
  role       = aws_iam_role.api_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "api_exec_secret" {
  role = aws_iam_role.api_exec.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = var.rds_password_secret_arn
    }]
  })
}

resource "aws_iam_role" "api_task" {
  name               = "${var.project}-api-task"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_service_discovery_service" "api" {
  name = "api"
  dns_config {
    namespace_id = var.service_discovery_namespace_id
    dns_records {
      ttl  = 10
      type = "A"
    }
    routing_policy = "MULTIVALUE"
  }
}

resource "aws_lb_target_group" "api" {
  name        = "${var.project}-tg-api"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path                = "/api/health"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 5
    matcher             = "200"
  }
  deregistration_delay = 30
}

resource "aws_lb_listener_rule" "api_functional" {
  listener_arn = var.alb_listener_arn
  priority     = 88

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.certificate_arn != "" ? "forward" : "fixed-response"
    target_group_arn = var.certificate_arn != "" ? aws_lb_target_group.api.arn : null
    dynamic "fixed_response" {
      for_each = var.certificate_arn == "" ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/api/health*", "/api/forecasts*", "/api/varieties*", "/api/history*"]
    }
  }
}

resource "aws_lb_listener_rule" "api_docs" {
  listener_arn = var.alb_listener_arn
  priority     = 89

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.certificate_arn != "" ? "forward" : "fixed-response"
    target_group_arn = var.certificate_arn != "" ? aws_lb_target_group.api.arn : null
    dynamic "fixed_response" {
      for_each = var.certificate_arn == "" ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/docs", "/openapi.json", "/redoc"]
    }
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.project}-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = aws_iam_role.api_exec.arn
  task_role_arn            = aws_iam_role.api_task.arn

  container_definitions = jsonencode([
    {
      name         = "api"
      image        = var.api_image
      essential    = true
      portMappings = [{ containerPort = 8000, protocol = "tcp" }]
      command = [
        "sh", "-c",
        "export DATABASE_URL=postgresql://forecast_app:$RDS_PASSWORD@${var.rds_address}:5432/forecasts; exec uvicorn app.main:app --host 0.0.0.0 --port 8000"
      ]
      secrets = [{
        name      = "RDS_PASSWORD"
        valueFrom = var.rds_password_secret_arn
      }]
      environment = [
        { name = "MLFLOW_TRACKING_URI", value = var.mlflow_tracking_uri },
        { name = "EXPERIMENT_PREFIX", value = var.model_registry_prefix },
        { name = "MLFLOW_PRELOAD_MODELS", value = tostring(var.mlflow_preload_models) },
        { name = "CORS_ORIGINS", value = var.cors_origins },
        { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.api.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "api"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS http://localhost:8000/api/health || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 40
      }
    }
  ])
}

resource "aws_ecs_service" "api" {
  name            = "api"
  cluster         = var.ecs_cluster_id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  # Primer boot: crea la DB `forecasts` y puede cargar modelos.
  health_check_grace_period_seconds = 120

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_api_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.certificate_arn != "" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "api"
      container_port   = 8000
    }
  }
  service_registries {
    registry_arn = aws_service_discovery_service.api.arn
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
}
````

### Archivo conservado: `infra/modules/api/outputs.tf`

````hcl
output "service_name" {
  description = "Nombre del servicio ECS (para el scheduler on/off)."
  value       = aws_ecs_service.api.name
}
output "target_group_arn" {
  value = aws_lb_target_group.api.arn
}
output "internal_url" {
  description = "URL interna (service discovery) que usa la UI."
  value       = "http://api.${var.project}.local:8000"
}
````

### Archivo conservado: `infra/modules/api/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "vpc_id" {
  type = string
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "sg_api_id" {
  type = string
}
variable "ecs_cluster_id" {
  type = string
}
variable "alb_listener_arn" {
  type = string
}
variable "service_discovery_namespace_id" {
  type = string
}
variable "api_image" {
  description = "URI completa de la imagen ECR de la API (repo:tag)."
  type        = string
}

variable "mlflow_tracking_uri" {
  description = "URI interna del MLflow (service discovery): http://mlflow.<project>.local:5000."
  type        = string
}
variable "model_registry_prefix" {
  description = "Prefijo del registered model. Debe coincidir con el trainer."
  type        = string
  default     = "rnd-forest-"
}
variable "mlflow_preload_models" {
  description = "Precargar modelos al boot (true) o lazy (false). Lazy acota RAM."
  type        = bool
  default     = false
}

variable "rds_address" {
  type = string
}
variable "rds_password_secret_arn" {
  type = string
}
variable "artifacts_bucket" {
  type = string
}
variable "artifacts_bucket_arn" {
  type = string
}
variable "cors_origins" {
  description = "Origenes CORS permitidos (coma-separados)."
  type        = string
  # La UI React nunca cruza de origen (pide /api/* a su propio host: el ALB en
  # prod, nginx en local), asi que esto solo cubre clientes directos: el
  # contenedor local :3000 y el dev server de Vite :5173.
  default = "http://localhost:3000,http://localhost:5173"
}

variable "cpu" {
  type    = number
  default = 1024
}
variable "memory" {
  type    = number
  default = 2048
}
variable "desired_count" {
  description = "Replicas. El scheduler lo maneja (0 fuera de horario)."
  type        = number
  default     = 1
}

variable "log_retention_days" {
  type = number
}
variable "certificate_arn" {
  type    = string
  default = ""
}
variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}
variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
````

### Archivo conservado: `infra/modules/batch/iam.tf`

````hcl
resource "aws_iam_role" "batch_instance" {
  name               = "${var.project}-batch-instance"
  assume_role_policy = file("${path.module}/../_shared/assume-ec2.json")
}

resource "aws_iam_role_policy_attachment" "batch_instance" {
  role       = aws_iam_role.batch_instance.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEC2ContainerServiceforEC2Role"
}

resource "aws_iam_instance_profile" "batch" {
  name = "${var.project}-batch-instance"
  role = aws_iam_role.batch_instance.name
}

resource "aws_iam_role" "job" {
  name               = "${var.project}-job-role"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy" "job_s3" {
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = [var.data_bucket_arn, "${var.data_bucket_arn}/*"]
      },
    ]
  })
}

resource "aws_iam_role_policy" "job_cloudwatch" {
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["cloudwatch:PutMetricData"]
      Resource = "*"
    }]
  })
}

resource "aws_iam_role" "exec" {
  name               = "${var.project}-job-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "exec" {
  role       = aws_iam_role.exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "batch_service" {
  name               = "${var.project}-batch-service"
  assume_role_policy = file("${path.module}/../_shared/assume-batch-service.json")
}

resource "aws_iam_role_policy_attachment" "batch_service" {
  role       = aws_iam_role.batch_service.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBatchServiceRole"
}
````

### Archivo conservado: `infra/modules/batch/main.tf`

````hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "batch" {
  skip_destroy      = true
  name              = "/aws/batch/${var.project}"
  retention_in_days = var.log_retention_days
}

resource "aws_batch_compute_environment" "spot" {
  # name_prefix, NO name: varios atributos del CE son ForceNew (service_role,
  # subnets, instance_role). Con `name` fijo + create_before_destroy, el reemplazo
  # intenta crear el nuevo CE con un nombre que el viejo todavia ocupa y AWS lo
  # rechaza. Con prefijo, AWS sufija y el swap es limpio.
  name_prefix  = "${var.project}-ce-spot-"
  service_role = aws_iam_role.batch_service.arn
  type         = "MANAGED"
  state        = "ENABLED"

  compute_resources {
    type                = "SPOT"
    bid_percentage      = var.spot_bid_percentage
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    min_vcpus           = 0
    max_vcpus           = var.spot_max_vcpus
    desired_vcpus       = 0
    instance_type       = [var.instance_type]
    subnets             = var.private_subnet_ids
    security_group_ids  = [var.sg_batch_id]
    instance_role       = aws_iam_instance_profile.batch.arn
    tags = { Name = "${var.project}-batch-spot"
    }
  }
  lifecycle {
    create_before_destroy = true
    ignore_changes        = [compute_resources[0].desired_vcpus]
  }
}

resource "aws_batch_compute_environment" "ondemand" {
  name_prefix  = "${var.project}-ce-ondemand-" # ver nota en el bloque "spot"
  service_role = aws_iam_role.batch_service.arn
  type         = "MANAGED"
  state        = "ENABLED"

  compute_resources {
    type                = "EC2"
    allocation_strategy = "BEST_FIT_PROGRESSIVE"
    min_vcpus           = 0
    max_vcpus           = var.ondemand_max_vcpus
    desired_vcpus       = 0
    instance_type       = [var.instance_type]
    subnets             = var.private_subnet_ids
    security_group_ids  = [var.sg_batch_id]
    instance_role       = aws_iam_instance_profile.batch.arn
    tags = { Name = "${var.project}-batch-od"
    }
  }
  lifecycle {
    create_before_destroy = true
    ignore_changes        = [compute_resources[0].desired_vcpus]
  }
}

resource "aws_batch_job_queue" "spot" {
  name     = "${var.project}-job-queue-spot"
  state    = "ENABLED"
  priority = 1

  compute_environment_order {
    order               = 1
    compute_environment = aws_batch_compute_environment.spot.arn
  }
}

resource "aws_batch_job_queue" "ondemand" {
  name     = "${var.project}-job-queue-ondemand"
  state    = "ENABLED"
  priority = 1

  compute_environment_order {
    order               = 1
    compute_environment = aws_batch_compute_environment.ondemand.arn
  }
}

resource "aws_batch_job_definition" "trainer" {
  name = "${var.project}-trainer"
  type = "container"

  retry_strategy {
    attempts = 2
    evaluate_on_exit {
      action           = "RETRY"
      on_status_reason = "Host EC2*"
    }
    evaluate_on_exit {
      action    = "EXIT"
      on_reason = "*"
    }
  }
  timeout {
    attempt_duration_seconds = var.job_attempt_seconds
  }
  container_properties = jsonencode({
    image            = var.trainer_image
    vcpus            = 8
    memory           = 14000
    jobRoleArn       = aws_iam_role.job.arn
    executionRoleArn = aws_iam_role.exec.arn
    command          = ["--varieties", "POP", "--tuning", "smoke"]
    environment = [
      { name = "MLFLOW_TRACKING_URI", value = var.tracking_uri },
      { name = "PRODUCT_MODE", value = "nowcasting" },
      { name = "S3_ARTIFACTS_BUCKET", value = var.artifacts_bucket },
      { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region },
      { name = "PYTHONUNBUFFERED", value = "1"
      }
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.batch.name
        awslogs-region        = data.aws_region.current.region
        awslogs-stream-prefix = "trainer"
      }
    }
  })

  propagate_tags = true
  tags = {
    Project = var.project
  }
}
````

### Archivo conservado: `infra/modules/batch/outputs.tf`

````hcl
output "job_queue_spot" {
  value = aws_batch_job_queue.spot.name
}
output "job_queue_spot_arn" {
  value = aws_batch_job_queue.spot.arn
}
output "job_queue_ondemand" {
  value = aws_batch_job_queue.ondemand.name
}
output "job_queue_ondemand_arn" {
  value = aws_batch_job_queue.ondemand.arn
}
output "job_definition_name" {
  value = aws_batch_job_definition.trainer.name
}
output "log_group_name" {
  value = aws_cloudwatch_log_group.batch.name
}
````

### Archivo conservado: `infra/modules/batch/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "sg_batch_id" {
  type = string
}
variable "ecr_trainer_url" {
  type = string
}
variable "trainer_image_tag" {
  type = string
}
variable "spot_max_vcpus" {
  type = number
}
variable "ondemand_max_vcpus" {
  type = number
}
variable "spot_bid_percentage" {
  type    = number
  default = 70
}
variable "instance_type" {
  type = string
}
variable "tracking_uri" {
  type = string
}
variable "artifacts_bucket" {
  type = string
}
variable "artifacts_bucket_arn" {
  type = string
}
variable "data_bucket_arn" {
  type = string
}
variable "job_attempt_seconds" {
  type    = number
  default = 28800
}

variable "log_retention_days" {
  type = number
}
variable "trainer_image" {
  type = string
}
````

### Archivo conservado: `infra/modules/cicd/main.tf`

````hcl
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  apply_trust = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Federated = var.oidc_provider_arn },
    Action = "sts:AssumeRoleWithWebIdentity", Condition = { StringEquals = {
      "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub" = "repo:${var.github_org}/${var.github_repo}:environment:production"
      }
    }
  }] })
  plan_trust = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Federated = var.oidc_provider_arn },
    Action = "sts:AssumeRoleWithWebIdentity", Condition = { StringEquals = {
      "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub" = "repo:${var.github_org}/${var.github_repo}:environment:production-plan"
      }
    }
  }] })
  gha_oidc_trust = templatefile("${path.module}/../_shared/assume-github-oidc.json.tftpl", {
    provider_arn = var.oidc_provider_arn
    org          = var.github_org
    repo         = var.github_repo
  })
}

resource "aws_iam_role" "deploy" {
  name               = "${var.project}-gha-deploy"
  assume_role_policy = local.apply_trust
}

resource "aws_iam_role_policy" "deploy" {
  role   = aws_iam_role.deploy.id
  policy = var.apply_policy_json
}

resource "aws_iam_role" "build" {
  name               = "${var.project}-gha-build"
  assume_role_policy = local.gha_oidc_trust
}
resource "aws_iam_role_policy" "build" {
  role = aws_iam_role.build.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    { Effect   = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:DescribeImageScanFindings"],
      Resource = [for suffix in ["", "-mlflow", "-api", "-ui"] : "arn:aws:ecr:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:repository/${var.project}${suffix}"]
    }
  ] })
}
resource "aws_iam_role" "plan" {
  name               = "${var.project}-gha-plan"
  assume_role_policy = local.plan_trust
}
resource "aws_iam_role_policy" "plan" {
  role   = aws_iam_role.plan.id
  policy = var.plan_policy_json
}

resource "aws_iam_role" "train" {
  name               = "${var.project}-gha-train"
  assume_role_policy = local.gha_oidc_trust
}

resource "aws_iam_role_policy" "train" {
  role = aws_iam_role.train.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["lambda:InvokeFunction"]
        Resource = [
          "arn:aws:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${var.project}-dispatcher",
          "arn:aws:lambda:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:function:${var.project}-scheduler"
        ]
      },
      {
        # DescribeJobDefinitions: lo necesita el preflight assert_jobdef_image (#4.1.7).
        Effect   = "Allow"
        Action   = ["batch:DescribeJobs", "batch:ListJobs", "batch:DescribeJobDefinitions"]
        Resource = "*"
      },
      {
        # La otra mitad del preflight: la tag existe en ECR.
        Effect   = "Allow"
        Action   = ["ecr:DescribeImages"]
        Resource = "arn:aws:ecr:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:repository/${var.project}"
      },
      {
        Effect   = "Allow"
        Action   = ["rds:DescribeDBInstances"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["ecs:DescribeServices"]
        Resource = "*"
      },
      {
        # `aws logs tail` usa FilterLogEvents; sin ella el tail sale vacio en CI.
        Effect   = "Allow"
        Action   = ["logs:FilterLogEvents", "logs:GetLogEvents", "logs:DescribeLogStreams"]
        Resource = "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/batch/${var.project}*"
      }
    ]
  })
}
````

### Archivo conservado: `infra/modules/cicd/outputs.tf`

````hcl
output "gha_deploy_role_arn" {
  value = aws_iam_role.deploy.arn
}
output "gha_train_role_arn" {
  value = aws_iam_role.train.arn
}
output "build_role_arn" {
  value = aws_iam_role.build.arn
}
output "plan_role_arn" {
  value = aws_iam_role.plan.arn
}
````

### Archivo conservado: `infra/modules/cicd/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "github_org" {
  type = string
}
variable "github_repo" {
  type = string
}
variable "oidc_provider_arn" {
  type = string
}
variable "apply_policy_json" {
  type = string
}
variable "plan_policy_json" {
  type = string
}
````

### Archivo conservado: `infra/modules/consumer-iam/main.tf`

````hcl
resource "aws_iam_role" "consumer" {
  name = "${var.project}-consumer"
  assume_role_policy = templatefile("${path.module}/../_shared/assume-github-oidc.json.tftpl", {
    provider_arn = var.consumer_oidc_arn
    org          = var.consumer_org
    repo         = var.consumer_repo
  })
}

resource "aws_iam_role_policy" "consumer" {
  role = aws_iam_role.consumer.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:ListBucket"]
        Resource = [var.artifacts_bucket_arn, "${var.artifacts_bucket_arn}/*"]
      }
    ]
  })
}
````

### Archivo conservado: `infra/modules/consumer-iam/outputs.tf`

````hcl
output "consumer_role_arn" {
  value = aws_iam_role.consumer.arn
}
````

### Archivo conservado: `infra/modules/consumer-iam/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "artifacts_bucket_arn" {
  type = string
}
variable "consumer_oidc_arn" {
  type = string
}
variable "consumer_org" {
  type = string
}
variable "consumer_repo" {
  type = string
}
````

### Archivo conservado: `infra/modules/lambdas/dispatcher.tf`

````hcl
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

data "archive_file" "dispatcher" {
  type        = "zip"
  source_dir  = var.lambdas_src_dir
  output_path = "${path.module}/dispatcher.zip"
}

resource "aws_iam_role" "dispatcher" {
  name               = "${var.project}-dispatcher"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "dispatcher" {
  role = aws_iam_role.dispatcher.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = "arn:aws:s3:::${var.data_bucket}/*" },
      { Effect = "Allow", Action = ["batch:DescribeJobDefinitions"], Resource = "*" },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:Scan"], Resource = var.admission_table_arn },
      {
        # Sin DescribeJobs: el dispatcher solo encola; el polling lo hace quien invoca.
        Effect = "Allow"
        Action = ["batch:SubmitJob", "batch:TagResource"]
        Resource = [
          var.job_queue_spot_arn,
          var.job_queue_ondemand_arn,
          "arn:aws:batch:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:job-definition/${var.job_definition_name}",
          "arn:aws:batch:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:job-definition/${var.job_definition_name}:*"
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "dispatcher" {
  skip_destroy      = true
  name              = "/aws/lambda/${var.project}-dispatcher"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "dispatcher" {
  function_name    = "${var.project}-dispatcher"
  role             = aws_iam_role.dispatcher.arn
  runtime          = "python3.12"
  handler          = "dispatcher.handler"
  filename         = data.archive_file.dispatcher.output_path
  source_code_hash = data.archive_file.dispatcher.output_base64sha256
  timeout          = 60
  memory_size      = 256

  environment {
    variables = {
      ADMISSION_TABLE    = var.admission_table_name
      PROJECT            = var.project
      JOB_QUEUE_SPOT     = var.job_queue_spot_name
      JOB_QUEUE_ONDEMAND = var.job_queue_ondemand_name
      JOB_DEFINITION     = var.job_definition_name
      DATA_BUCKET        = var.data_bucket
      VARIETIES_ALLOWED  = join(",", var.varieties_allowed)
    }
  }
  depends_on = [aws_cloudwatch_log_group.dispatcher]
}
````

### Archivo conservado: `infra/modules/lambdas/notifier.tf`

````hcl
data "archive_file" "notifier" {
  type        = "zip"
  source_file = "${var.lambdas_src_dir}/notifier.py"
  output_path = "${path.module}/notifier.zip"
}

resource "aws_iam_role" "notifier" {
  name               = "${var.project}-notifier"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "notifier" {
  role = aws_iam_role.notifier.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = var.sns_topic_arn
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "notifier" {
  skip_destroy      = true
  name              = "/aws/lambda/${var.project}-notifier"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "notifier" {
  function_name    = "${var.project}-notifier"
  role             = aws_iam_role.notifier.arn
  runtime          = "python3.12"
  handler          = "notifier.handler"
  filename         = data.archive_file.notifier.output_path
  source_code_hash = data.archive_file.notifier.output_base64sha256
  timeout          = 30
  memory_size      = 128

  environment {
    variables = {
      SNS_TOPIC_ARN   = var.sns_topic_arn
      BATCH_LOG_GROUP = var.batch_log_group_name
    }
  }
  depends_on = [aws_cloudwatch_log_group.notifier]
}

resource "aws_cloudwatch_event_rule" "batch_failed" {
  name        = "${var.project}-batch-failed"
  description = "Captura Batch jobs en estado FAILED"
  event_pattern = jsonencode({
    source        = ["aws.batch"]
    "detail-type" = ["Batch Job State Change"]
    detail = {
      status = ["FAILED"]
    }
  })
}

resource "aws_cloudwatch_event_target" "notifier" {
  rule      = aws_cloudwatch_event_rule.batch_failed.name
  target_id = "notifier"
  arn       = aws_lambda_function.notifier.arn
}

resource "aws_lambda_permission" "notifier_eventbridge" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.notifier.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.batch_failed.arn
}
````

### Archivo conservado: `infra/modules/lambdas/outputs.tf`

````hcl
output "dispatcher_function_name" {
  value = aws_lambda_function.dispatcher.function_name
}
````

### Archivo conservado: `infra/modules/lambdas/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "job_queue_spot_arn" {
  type = string
}
variable "job_queue_ondemand_arn" {
  type = string
}
variable "job_queue_spot_name" {
  type = string
}
variable "job_queue_ondemand_name" {
  type = string
}
variable "job_definition_name" {
  type = string
}
variable "data_bucket" {
  type = string
}
variable "varieties_allowed" {
  type = list(string)
}
variable "sns_topic_arn" {
  type = string
}
variable "batch_log_group_name" {
  type = string
}
variable "log_retention_days" {
  type = number
}
variable "lambdas_src_dir" {
  type = string
}
variable "admission_table_name" {
  type = string
}
variable "admission_table_arn" {
  type = string
}
````

### Archivo conservado: `infra/modules/mlflow/access_logs.tf`

````hcl
data "aws_caller_identity" "logging" {}
resource "aws_s3_bucket" "access_logs" {
  bucket = "${var.project}-alb-logs-${data.aws_caller_identity.logging.account_id}"
  lifecycle {
    prevent_destroy = true
  }
}
resource "aws_s3_bucket_public_access_block" "access_logs" {
  bucket                  = aws_s3_bucket.access_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_server_side_encryption_configuration" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
resource "aws_s3_bucket_policy" "access_logs" {
  bucket = aws_s3_bucket.access_logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "logdelivery.elasticloadbalancing.amazonaws.com" }
      Action    = "s3:PutObject"
      Resource  = "${aws_s3_bucket.access_logs.arn}/alb/AWSLogs/${data.aws_caller_identity.logging.account_id}/*"
      }, {
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.access_logs.arn, "${aws_s3_bucket.access_logs.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}
````

### Archivo conservado: `infra/modules/mlflow/alb.tf`

````hcl
resource "aws_lb" "main" {
  name               = "${var.project}-alb"
  internal           = !var.public_access
  load_balancer_type = "application"
  security_groups    = [var.sg_alb_id]
  subnets            = var.public_subnet_ids
  idle_timeout       = 60
  access_logs {
    bucket  = aws_s3_bucket.access_logs.id
    prefix  = "alb"
    enabled = true
  }
  depends_on = [aws_s3_bucket_policy.access_logs]
  lifecycle {
    precondition {
      condition     = !var.public_access || (var.certificate_arn != "" && var.cognito != null && var.public_hostname != "")
      error_message = "Exposición pública requiere certificado ACM, hostname y Cognito."
    }
    precondition {
      condition     = var.cognito == null || var.certificate_arn != ""
      error_message = "Cognito requiere listener HTTPS."
    }
  }
}

resource "aws_lb_target_group" "mlflow" {
  name        = "${var.project}-tg-mlflow"
  port        = 5000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    enabled             = true
    path                = "/health"
    port                = "5000"
    matcher             = "200"
    interval            = 30
    timeout             = 10
    healthy_threshold   = 2
    unhealthy_threshold = 5
  }
  deregistration_delay = 30
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = "80"
  protocol          = "HTTP"

  default_action {
    type = var.certificate_arn != "" ? "redirect" : "fixed-response"
    dynamic "redirect" {
      for_each = var.certificate_arn != "" ? [1] : []
      content {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
    dynamic "fixed_response" {
      for_each = var.certificate_arn == "" ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
        message_body = "Configure HTTPS and authentication before access"
      }
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = var.certificate_arn != "" ? 1 : 0
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  certificate_arn   = var.certificate_arn
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"

  dynamic "default_action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = default_action.value.user_pool_arn
        user_pool_client_id        = default_action.value.user_pool_client_id
        user_pool_domain           = default_action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  default_action {
    type             = "forward"
    order            = 2
    target_group_arn = aws_lb_target_group.mlflow.arn
  }
}
````

### Archivo conservado: `infra/modules/mlflow/ecs.tf`

````hcl
resource "aws_ecs_cluster" "main" {
  name = "${var.project}-cluster"
  setting {
    name  = "containerInsights"
    value = "disabled" # ahorra ~$2/mes; activar si necesitas tracing detallado
  }
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  name        = "${var.project}.local"
  description = "Service discovery interno"
  vpc         = var.vpc_id
}

resource "aws_service_discovery_service" "mlflow" {
  name = "mlflow"

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main.id
    dns_records {
      ttl  = 10
      type = "A"
    }
    routing_policy = "MULTIVALUE"
  }
}

resource "aws_cloudwatch_log_group" "mlflow" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/mlflow"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_task_definition" "mlflow" {
  family                   = "${var.project}-mlflow"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "1024" # 1 vCPU
  memory                   = "3072" # 3 GB
  execution_role_arn       = aws_iam_role.mlflow_exec.arn
  task_role_arn            = aws_iam_role.mlflow_task.arn

  container_definitions = jsonencode([
    {
      name         = "mlflow"
      image        = var.mlflow_image
      essential    = true
      portMappings = [{ containerPort = 5000, protocol = "tcp" }]
      command = [
        "sh", "-c",
        join(" ", [
          "mlflow server",
          "--host 0.0.0.0 --port 5000",
          # localhost = healthcheck del container; 10.* = healthcheck del ALB (Host = IP de la task).
          "--allowed-hosts ${var.public_hostname != "" ? "${var.public_hostname}," : ""}${aws_lb.main.dns_name},${aws_lb.main.dns_name}:*,mlflow.${var.project}.local,mlflow.${var.project}.local:*,localhost,localhost:*,127.0.0.1,127.0.0.1:*,10.*",
          "--cors-allowed-origins ${var.public_hostname != "" ? "https://${var.public_hostname}" : "http://${aws_lb.main.dns_name}"}",
          "--backend-store-uri postgresql://mlflow_app:$RDS_PASSWORD@${aws_db_instance.mlflow.address}:5432/mlflow",
          "--artifacts-destination s3://${var.artifacts_bucket}/artifacts",
          "--serve-artifacts"
        ])
      ]
      secrets = [{
        name      = "RDS_PASSWORD"
        valueFrom = var.mlflow_app_secret_arn
      }]
      environment = [
        { name = "AWS_DEFAULT_REGION", value = data.aws_region.current.region
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.mlflow.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "mlflow"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "python -c 'import urllib.request,sys; sys.exit(0 if urllib.request.urlopen(\"http://localhost:5000/health\",timeout=3).status==200 else 1)'"]
        interval    = 30
        timeout     = 5
        retries     = 5
        startPeriod = 60
      }
    }
  ])
}

resource "aws_ecs_service" "mlflow" {
  name            = "mlflow"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.mlflow.arn
  desired_count   = var.database_bootstrap_complete ? 1 : 0
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  # El ALB no chequea hasta que MLflow conecto con el RDS (frio tras un rebuild).
  health_check_grace_period_seconds = 120

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_mlflow_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.certificate_arn != "" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.mlflow.arn
      container_name   = "mlflow"
      container_port   = 5000
    }
  }
  service_registries {
    registry_arn = aws_service_discovery_service.mlflow.arn
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
  depends_on = [aws_lb_listener.http, aws_lb_listener.https]
}
````

### Archivo conservado: `infra/modules/mlflow/iam.tf`

````hcl
resource "aws_iam_role" "mlflow_exec" {
  name               = "${var.project}-mlflow-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "mlflow_exec" {
  role       = aws_iam_role.mlflow_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "mlflow_exec_secret" {
  role = aws_iam_role.mlflow_exec.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = var.mlflow_app_secret_arn
    }]
  })
}

resource "aws_iam_role" "mlflow_task" {
  name               = "${var.project}-mlflow-task"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy" "mlflow_task_s3" {
  role = aws_iam_role.mlflow_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "s3:GetObject", "s3:PutObject", "s3:DeleteObject",
        "s3:ListBucket"
      ]
      Resource = [
        var.artifacts_bucket_arn,
        "${var.artifacts_bucket_arn}/*"
      ]
    }]
  })
}
````

### Archivo conservado: `infra/modules/mlflow/outputs.tf`

````hcl
output "tracking_uri" {
  value = var.public_hostname != "" ? "https://${var.public_hostname}" : "http://${aws_lb.main.dns_name}"
}
output "internal_tracking_uri" {
  value = "http://mlflow.${var.project}.local:5000"
}
output "alb_dns" {
  value = aws_lb.main.dns_name
}
output "alb_arn_suffix" {
  value = aws_lb.main.arn_suffix
} # para CloudWatch dimensions
output "alb_listener_arn" {
  value = var.certificate_arn != "" ? aws_lb_listener.https[0].arn : aws_lb_listener.http.arn
}
output "cluster_id" {
  value = aws_ecs_cluster.main.id
}
output "cluster_name" {
  value = aws_ecs_cluster.main.name
}
output "service_name" {
  value = aws_ecs_service.mlflow.name
}
output "rds_instance_id" {
  value = aws_db_instance.mlflow.id
}
output "service_discovery_namespace_id" {
  description = "ID del namespace privado <project>.local para registrar la API."
  value       = aws_service_discovery_private_dns_namespace.main.id
}
output "rds_address" {
  description = "Host del RDS (la API monta su DATABASE_URL hacia la base forecasts)."
  value       = aws_db_instance.mlflow.address
}
````

### Archivo conservado: `infra/modules/mlflow/rds.tf`

````hcl
data "aws_region" "current" {}

resource "aws_db_subnet_group" "mlflow" {
  name       = "${var.project}-rds-subnets"
  subnet_ids = var.private_subnet_ids
}

resource "aws_db_instance" "mlflow" {
  identifier             = "${var.project}-mlflow"
  engine                 = "postgres"
  engine_version         = "15"
  instance_class         = var.rds_instance_class
  allocated_storage      = var.rds_allocated_storage_gb
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "mlflow"
  username               = "mlflow"
  password               = var.rds_password
  db_subnet_group_name   = aws_db_subnet_group.mlflow.name
  vpc_security_group_ids = [var.sg_rds_id]
  publicly_accessible    = false
  apply_immediately      = true

  deletion_protection       = var.rds_deletion_protection
  skip_final_snapshot       = var.rds_skip_final_snapshot
  final_snapshot_identifier = var.rds_skip_final_snapshot ? null : (var.rds_final_snapshot_identifier != "" ? var.rds_final_snapshot_identifier : "${var.project}-mlflow-final")

  snapshot_identifier = var.rds_snapshot_identifier != "" ? var.rds_snapshot_identifier : null

  backup_retention_period = 7
  backup_window           = "06:00-07:00"
  maintenance_window      = "Mon:07:00-Mon:08:00"

  tags = { Name = "${var.project}-mlflow"
  }
  lifecycle {
    ignore_changes = [snapshot_identifier]
  }
}
````

### Archivo conservado: `infra/modules/mlflow/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "vpc_id" {
  type = string
}
variable "public_subnet_ids" {
  type = list(string)
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "sg_alb_id" {
  type = string
}
variable "sg_mlflow_id" {
  type = string
}
variable "sg_rds_id" {
  type = string
}
variable "rds_instance_class" {
  type = string
}
variable "rds_allocated_storage_gb" {
  type    = number
  default = 20
}
variable "mlflow_image" {
  type = string
}
variable "artifacts_bucket" {
  type = string
}
variable "artifacts_bucket_arn" {
  type = string
}
variable "log_retention_days" {
  type = number
}
# --- Credencial + ciclo de vida del RDS -------------------------------------
# La credencial NO se genera aca: nace en `infra/envs/prod/rds_secret.tf` (raiz)
# para sobrevivir a `task teardown`, que destruye este modulo entero. Ver #3.5.2.a
# y ADR-009. El modulo solo la RECIBE.

variable "rds_password" {
  description = "Password master del RDS. Viene de random_password.rds en la raiz."
  type        = string
  sensitive   = true
}

variable "rds_password_secret_arn" {
  description = "ARN del secret de Secrets Manager con la password. Lo consumen el exec role (iam.tf) y el container (ecs.tf)."
  type        = string
}

variable "rds_snapshot_identifier" {
  description = "Backup desde el que RESTAURAR al crear la instancia. Vacio = instancia nueva y vacia. Lo inyectan `task deploy` y `task ops:rebuild` via resolve_restore_snapshot() (#8.5)."
  type        = string
  default     = ""
}

variable "rds_deletion_protection" {
  description = "deletion_protection del RDS. Default true (protectivo). teardown/destroy lo levantan por AWS CLI antes del destroy."
  type        = bool
  default     = true
}

variable "rds_skip_final_snapshot" {
  description = "skip_final_snapshot del RDS. Default false (protectivo). teardown/destroy lo pasan TRUE porque ya tomaron un backup verificado ANTES (#8.5)."
  type        = bool
  default     = false
}

variable "rds_final_snapshot_identifier" {
  description = "Identificador del snapshot final (solo si rds_skip_final_snapshot=false). Vacio = <project>-mlflow-final."
  type        = string
  default     = ""
}

variable "public_access" {
  type    = bool
  default = false
}
variable "operator_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && cidr != "0.0.0.0/0"])
    error_message = "Usar CIDR IPv4 de operadores, nunca 0.0.0.0/0."
  }
}
variable "certificate_arn" {
  type    = string
  default = ""
}
variable "public_hostname" {
  type    = string
  default = ""
}
variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}

variable "mlflow_app_secret_arn" {
  type = string
}
variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
````

### Archivo conservado: `infra/modules/monitoring/main.tf`

````hcl
resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Red de seguridad, NO el canal principal: AWS Batch no publica metricas de job
# nativamente, asi que esta alarma solo vive si vos emitis FailedJobs. Lo que
# realmente avisa de un job caido es la EventBridge rule -> notifier de #3.9.3.
resource "aws_cloudwatch_metric_alarm" "batch_failed" {
  alarm_name          = "${var.project}-batch-job-failed"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "FailedJobs"
  namespace           = "AWS/Batch"
  period              = 300
  statistic           = "Sum"
  threshold           = 1
  alarm_description   = "Al menos un Batch job fallo (no por Spot interrupt)"
  treat_missing_data  = "notBreaching"
  dimensions = {
    JobQueue = var.batch_job_queue_name
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "mape_high" {
  for_each = toset(var.varieties)

  alarm_name          = "${var.project}-mape-${lower(each.value)}"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "MAPE"
  namespace           = "${var.project}/Training"
  period              = 3600
  statistic           = "Maximum"
  threshold           = var.mape_alarm_threshold
  alarm_description   = "MAPE de ${each.value} supero ${var.mape_alarm_threshold}%"
  treat_missing_data  = "notBreaching"
  dimensions = {
    variety = each.value
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "alb_5xx" {
  alarm_name          = "${var.project}-alb-5xx"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "HTTPCode_Target_5XX_Count"
  namespace           = "AWS/ApplicationELB"
  period              = 300
  statistic           = "Sum"
  threshold           = 10
  treat_missing_data  = "notBreaching"
  dimensions = {
    LoadBalancer = var.alb_arn_suffix
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}
````

### Archivo conservado: `infra/modules/monitoring/outputs.tf`

````hcl
output "sns_topic_arn" {
  value = aws_sns_topic.alerts.arn
}
````

### Archivo conservado: `infra/modules/monitoring/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "alert_email" {
  type = string
}
variable "batch_job_queue_name" {
  type = string
}
variable "alb_arn_suffix" {
  type        = string
  description = "Suffix del ALB ARN (formato 'app/<name>/<id>'). Usado por CloudWatch metrics."
}
variable "varieties" {
  type = list(string)
}
variable "mape_alarm_threshold" {
  type = number
}
````

### Archivo conservado: `infra/modules/network/flow_logs.tf`

````hcl
data "aws_caller_identity" "logging" {}
data "aws_region" "logging" {}
resource "aws_cloudwatch_log_group" "flow" {
  name              = "/vpc/${var.project}/flow"
  retention_in_days = 90
  skip_destroy      = true
}
resource "aws_iam_role" "flow" {
  name = "${var.project}-flow-logs"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.logging.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:ec2:${data.aws_region.logging.region}:${data.aws_caller_identity.logging.account_id}:vpc-flow-log/*" }
      }
    }]
  })
}
resource "aws_iam_role_policy" "flow" {
  role = aws_iam_role.flow.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
      Resource = "${aws_cloudwatch_log_group.flow.arn}:*"
      }, {
      Effect   = "Allow"
      Action   = ["logs:DescribeLogGroups"]
      Resource = "*"
    }]
  })
}
resource "aws_flow_log" "main" {
  iam_role_arn    = aws_iam_role.flow.arn
  log_destination = aws_cloudwatch_log_group.flow.arn
  traffic_type    = "ALL"
  vpc_id          = aws_vpc.main.id
  depends_on      = [aws_iam_role_policy.flow]
}
````

### Archivo conservado: `infra/modules/network/main.tf`

````hcl
data "aws_availability_zones" "available" {
  state = "available"
}
locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags = { Name = "${var.project}-vpc"
  }
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true
  tags = { Name = "${var.project}-public-${count.index}"
  }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone = local.azs[count.index]
  tags = { Name = "${var.project}-private-${count.index}"
  }
}

resource "aws_internet_gateway" "igw" {
  vpc_id = aws_vpc.main.id
  tags = { Name = "${var.project}-igw"
  }
}

resource "aws_eip" "nat" {
  count  = var.enable_nat ? 1 : 0
  domain = "vpc"
  tags = { Name = "${var.project}-nat-eip"
  }
}

resource "aws_nat_gateway" "main" {
  count         = var.enable_nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id
  tags = { Name = "${var.project}-nat"
  }
  depends_on = [aws_internet_gateway.igw]
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.igw.id
  }
  tags = { Name = "${var.project}-rt-public"
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  dynamic "route" {
    for_each = var.enable_nat ? [1] : []
    content {
      cidr_block     = "0.0.0.0/0"
      nat_gateway_id = aws_nat_gateway.main[0].id
    }
  }
  tags = { Name = "${var.project}-rt-private"
  }
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
````

### Archivo conservado: `infra/modules/network/outputs.tf`

````hcl
output "vpc_id" {
  value = aws_vpc.main.id
}
output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}
output "private_subnet_ids" {
  value = aws_subnet.private[*].id
}
output "sg_alb_id" {
  value = aws_security_group.alb.id
}
output "sg_mlflow_id" {
  value = aws_security_group.mlflow.id
}
output "sg_batch_id" {
  value = aws_security_group.batch.id
}
output "sg_rds_id" {
  value = aws_security_group.rds.id
}
output "sg_api_id" {
  value = aws_security_group.api.id
}
output "sg_ui_id" {
  value = aws_security_group.ui.id
}
````

### Archivo conservado: `infra/modules/network/security_groups.tf`

````hcl
resource "aws_security_group" "alb" {
  name        = "${var.project}-sg-alb"
  description = "ALB: acceso restringido por CIDR de operador"
  vpc_id      = aws_vpc.main.id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.operator_cidrs
  }
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.operator_cidrs
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "mlflow" {
  name   = "${var.project}-sg-mlflow"
  vpc_id = aws_vpc.main.id

  ingress {
    description     = "MLflow server desde ALB"
    from_port       = 5000
    to_port         = 5000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress {
    description     = "MLflow desde la API (service discovery interno)"
    from_port       = 5000
    to_port         = 5000
    protocol        = "tcp"
    security_groups = [aws_security_group.api.id]
  }
  ingress {
    description     = "MLflow desde AWS Batch (service discovery interno)"
    from_port       = 5000
    to_port         = 5000
    protocol        = "tcp"
    security_groups = [aws_security_group.batch.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "batch" {
  name   = "${var.project}-sg-batch"
  vpc_id = aws_vpc.main.id

  egress {
    description = "Egress libre (S3, ECR, MLflow ALB, CloudWatch Logs)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "rds" {
  name   = "${var.project}-sg-rds"
  vpc_id = aws_vpc.main.id

  ingress {
    description     = "Postgres desde MLflow Fargate"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.mlflow.id]
  }
  ingress {
    description     = "Postgres desde la API (base forecasts en el mismo RDS)"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.api.id]
  }
}

resource "aws_security_group" "api" {
  name        = "${var.project}-sg-api"
  description = "API FastAPI: 8000 desde ALB y desde la UI"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "API desde ALB (/api/* y /docs)"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress {
    description     = "API desde la UI (llamada interna server-side)"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.ui.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "ui" {
  name        = "${var.project}-sg-ui"
  description = "UI React (nginx): 80 desde ALB"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "UI desde ALB (/app/*)"
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
````

### Archivo conservado: `infra/modules/network/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "vpc_cidr" {
  type = string
}
variable "enable_nat" {
  description = "Gate del NAT gateway + EIP + ruta privada default. false LIBERA el NAT (~$33/mes idle) preservando VPC/subnets/SGs. Lo pone en false `task teardown` (#8.5)."
  type        = bool
  default     = true
}

variable "operator_cidrs" {
  type    = list(string)
  default = []
}
````

### Archivo conservado: `infra/modules/scheduler/main.tf`

````hcl
locals {
  start_hour_utc = (var.work_start_hour_local - var.tz_offset_hours + 24) % 24
  stop_hour_utc  = (var.work_end_hour_local - var.tz_offset_hours + 24) % 24

  stop_wraps_day = (var.work_end_hour_local - var.tz_offset_hours) >= 24

  next_day = {
    MON = "TUE", TUE = "WED", WED = "THU", THU = "FRI",
    FRI = "SAT", SAT = "SUN", SUN = "MON"
  }
  stop_days = local.stop_wraps_day ? join(",", [
    for d in split(",", var.workdays_cron) : local.next_day[trimspace(upper(d))]
  ]) : var.workdays_cron
}

data "archive_file" "scheduler" {
  type        = "zip"
  source_dir  = var.lambdas_src_dir
  output_path = "${path.module}/scheduler.zip"
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.project}-scheduler"
  assume_role_policy = file("${path.module}/../_shared/assume-lambda.json")
}

resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:Scan"], Resource = var.admission_table_arn },
      {
        Effect   = "Allow"
        Action   = ["ecs:UpdateService", "ecs:DescribeServices"]
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "rds:StartDBInstance", "rds:StopDBInstance", "rds:DescribeDBInstances"
        ]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["batch:ListJobs", "batch:DescribeJobs"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "scheduler" {
  skip_destroy      = true
  name              = "/aws/lambda/${var.project}-scheduler"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "scheduler" {
  function_name    = "${var.project}-scheduler"
  role             = aws_iam_role.scheduler.arn
  runtime          = "python3.12"
  handler          = "scheduler.handler"
  filename         = data.archive_file.scheduler.output_path
  source_code_hash = data.archive_file.scheduler.output_base64sha256
  timeout          = 900
  memory_size      = 256

  environment {
    variables = {
      ADMISSION_TABLE             = var.admission_table_name
      DATABASE_BOOTSTRAP_COMPLETE = tostring(var.database_bootstrap_complete)
      PROJECT                     = var.project
      ECS_CLUSTER                 = var.ecs_cluster_name
      ECS_SVC_MLFLOW              = var.ecs_service_name_mlflow
      ECS_SVC_API                 = var.ecs_service_name_api
      ECS_SVC_UI                  = var.ecs_service_name_ui
      RDS_INSTANCE                = var.rds_instance_id
      JOB_QUEUE_SPOT              = var.job_queue_spot_name
      JOB_QUEUE_ONDEMAND          = var.job_queue_ondemand_name
      WORKDAYS_CRON               = var.workdays_cron
      WORK_START_LOCAL            = tostring(var.work_start_hour_local)
      WORK_END_LOCAL              = tostring(var.work_end_hour_local)
      TZ_OFFSET_HOURS             = tostring(var.tz_offset_hours)
    }
  }
  depends_on = [aws_cloudwatch_log_group.scheduler]
}

resource "aws_cloudwatch_event_rule" "start" {
  name                = "${var.project}-start"
  description         = "${var.workdays_cron} ${var.work_start_hour_local}:00 PET start RDS+Fargate"
  schedule_expression = "cron(0 ${local.start_hour_utc} ? * ${var.workdays_cron} *)"
}

resource "aws_cloudwatch_event_target" "start" {
  rule      = aws_cloudwatch_event_rule.start.name
  target_id = "scheduler-start"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "start" })
}

resource "aws_cloudwatch_event_rule" "stop" {
  name                = "${var.project}-stop"
  description         = "${var.workdays_cron} ${var.work_end_hour_local}:00 PET stop RDS+Fargate"
  schedule_expression = "cron(0 ${local.stop_hour_utc} ? * ${local.stop_days} *)"
}

resource "aws_cloudwatch_event_target" "stop" {
  rule      = aws_cloudwatch_event_rule.stop.name
  target_id = "scheduler-stop"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "stop" })
}

resource "aws_cloudwatch_event_rule" "rds_keepstop" {
  name                = "${var.project}-rds-keepstop"
  description         = "Cada 6h: re-stop RDS si quedo RUNNING fuera de ventana"
  schedule_expression = "rate(6 hours)"
}

resource "aws_cloudwatch_event_target" "rds_keepstop" {
  rule      = aws_cloudwatch_event_rule.rds_keepstop.name
  target_id = "scheduler-keepstop"
  arn       = aws_lambda_function.scheduler.arn
  input     = jsonencode({ action = "keepstop" })
}

resource "aws_lambda_permission" "start" {
  statement_id  = "AllowStart"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.start.arn
}

resource "aws_lambda_permission" "stop" {
  statement_id  = "AllowStop"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.stop.arn
}

resource "aws_lambda_permission" "keepstop" {
  statement_id  = "AllowKeepstop"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scheduler.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rds_keepstop.arn
}
````

### Archivo conservado: `infra/modules/scheduler/outputs.tf`

````hcl

````

### Archivo conservado: `infra/modules/scheduler/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "ecs_cluster_name" {
  type = string
}
variable "ecs_service_name_mlflow" {
  type = string
}
variable "ecs_service_name_api" {
  type = string
}
variable "ecs_service_name_ui" {
  type = string
}
variable "rds_instance_id" {
  type = string
}
variable "job_queue_spot_name" {
  type = string
}
variable "job_queue_ondemand_name" {
  type = string
}
variable "work_start_hour_local" {
  type = number
}
variable "work_end_hour_local" {
  type = number
}
variable "tz_offset_hours" {
  type    = number
  default = -5
}
variable "workdays_cron" {
  type    = string
  default = "WED,THU" # ciclo miercoles+jueves (antes: "MON,WED,FRI")
}
variable "log_retention_days" {
  type = number
}
variable "lambdas_src_dir" {
  type = string
}
variable "admission_table_name" {
  type = string
}
variable "admission_table_arn" {
  type = string
}
variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
````

### Archivo conservado: `infra/modules/storage/main.tf`

````hcl
data "aws_caller_identity" "current" {}

locals {
  account_suffix = substr(data.aws_caller_identity.current.account_id, 5, 7)
}

resource "aws_s3_bucket" "data" {
  bucket = "${var.project}-data-${local.account_suffix}"
}

resource "aws_s3_bucket_versioning" "data" {
  bucket = aws_s3_bucket.data.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "data_tls_only" {
  bucket = aws_s3_bucket.data.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.data.arn, "${aws_s3_bucket.data.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false"
        }
      }
    }]
  })
}

resource "aws_s3_bucket" "artifacts" {
  bucket = "${var.project}-artifacts-${local.account_suffix}"
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "artifacts_tls_only" {
  bucket = aws_s3_bucket.artifacts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.artifacts.arn,
        "${aws_s3_bucket.artifacts.arn}/*"
      ]
      Condition = { Bool = { "aws:SecureTransport" = "false"
        }
      }
    }]
  })
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_ecr_repository" "trainer" {
  name                 = var.project
  image_tag_mutability = "IMMUTABLE" # tags de release inmutables
  force_delete         = false
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_repository" "mlflow" {
  name                 = "${var.project}-mlflow"
  image_tag_mutability = "IMMUTABLE" # v3.12.0 nunca cambia
  force_delete         = false
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_repository" "api" {
  name                 = "${var.project}-api"
  image_tag_mutability = "IMMUTABLE" # CI/CD reusa "latest" + sha por commit
  force_delete         = false
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_repository" "ui" {
  name                 = "${var.project}-ui"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_dynamodb_table" "admission" {
  name         = "${var.project}-admission"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "request_key"
  attribute {
    name = "request_key"
    type = "S"
  }
  point_in_time_recovery {
    enabled = true
  }
  deletion_protection_enabled = true
}
resource "aws_dynamodb_table" "promotion" {
  name         = "${var.project}-promotion-locks"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "lock_key"
  attribute {
    name = "lock_key"
    type = "S"
  }
  deletion_protection_enabled = true
}
````

### Archivo conservado: `infra/modules/storage/outputs.tf`

````hcl
output "data_bucket" {
  value = aws_s3_bucket.data.bucket
}
output "data_bucket_arn" {
  value = aws_s3_bucket.data.arn
}
output "artifacts_bucket" {
  value = aws_s3_bucket.artifacts.bucket
}
output "artifacts_bucket_arn" {
  value = aws_s3_bucket.artifacts.arn
}
output "ecr_trainer_url" {
  value = aws_ecr_repository.trainer.repository_url
}
output "ecr_mlflow_url" {
  value = aws_ecr_repository.mlflow.repository_url
}
output "ecr_api_url" {
  value = aws_ecr_repository.api.repository_url
}
output "ecr_ui_url" {
  value = aws_ecr_repository.ui.repository_url
}
output "admission_table_name" {
  value = aws_dynamodb_table.admission.name
}
output "admission_table_arn" {
  value = aws_dynamodb_table.admission.arn
}
output "promotion_table_name" {
  value = aws_dynamodb_table.promotion.name
}
output "promotion_table_arn" {
  value = aws_dynamodb_table.promotion.arn
}
````

### Archivo conservado: `infra/modules/storage/variables.tf`

````hcl
variable "project" {
  type = string
}
````

### Archivo conservado: `infra/modules/ui/main.tf`

````hcl
data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "ui" {
  skip_destroy      = true
  name              = "/ecs/${var.project}/ui"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "ui_exec" {
  name               = "${var.project}-ui-exec"
  assume_role_policy = file("${path.module}/../_shared/assume-ecs-tasks.json")
}

resource "aws_iam_role_policy_attachment" "ui_exec" {
  role       = aws_iam_role.ui_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_lb_target_group" "ui" {
  name        = "${var.project}-tg-ui"
  port        = 80
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    # Fuera del base-path: no depende del prefijo horneado en el bundle.
    path                = "/healthz"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 5
    matcher             = "200"
  }
  deregistration_delay = 30
}

resource "aws_lb_listener_rule" "ui" {
  listener_arn = var.alb_listener_arn
  priority     = 70

  dynamic "action" {
    for_each = var.cognito == null ? [] : [var.cognito]
    content {
      type  = "authenticate-cognito"
      order = 1
      authenticate_cognito {
        user_pool_arn              = action.value.user_pool_arn
        user_pool_client_id        = action.value.user_pool_client_id
        user_pool_domain           = action.value.user_pool_domain
        on_unauthenticated_request = "authenticate"
      }
    }
  }
  action {
    order            = 2
    type             = var.certificate_arn != "" ? "forward" : "fixed-response"
    target_group_arn = var.certificate_arn != "" ? aws_lb_target_group.ui.arn : null
    dynamic "fixed_response" {
      for_each = var.certificate_arn == "" ? [1] : []
      content {
        content_type = "text/plain"
        status_code  = "403"
      }
    }
  }
  condition {
    path_pattern {
      values = ["/${var.base_url_path}", "/${var.base_url_path}/*"]
    }
  }
}

resource "aws_ecs_task_definition" "ui" {
  family                   = "${var.project}-ui"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = aws_iam_role.ui_exec.arn

  container_definitions = jsonencode([
    {
      name         = "ui"
      image        = var.ui_image
      essential    = true
      portMappings = [{ containerPort = 80, protocol = "tcp" }]
      environment = [
        { name = "API_URL", value = var.api_internal_url },
        # Prefijo que sirve nginx. Debe coincidir con el UI_BASE_PATH del build.
        { name = "UI_BASE_PATH", value = "/${var.base_url_path}/" },
        { name = "LOG_LEVEL", value = "info"
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.ui.name
          awslogs-region        = data.aws_region.current.region
          awslogs-stream-prefix = "ui"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS http://localhost/healthz || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 30
      }
    }
  ])
}

resource "aws_ecs_service" "ui" {
  name            = "ui"
  cluster         = var.ecs_cluster_id
  task_definition = aws_ecs_task_definition.ui.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"
  propagate_tags  = "SERVICE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.sg_ui_id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = var.certificate_arn != "" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.ui.arn
      container_name   = "ui"
      container_port   = 80
    }
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
}
````

### Archivo conservado: `infra/modules/ui/outputs.tf`

````hcl
output "service_name" {
  description = "Nombre del servicio ECS (para el scheduler on/off)."
  value       = aws_ecs_service.ui.name
}
output "target_group_arn" {
  value = aws_lb_target_group.ui.arn
}
output "app_path" {
  description = "Sub-path publico del ALB donde vive la UI."
  value       = "/${var.base_url_path}/"
}
````

### Archivo conservado: `infra/modules/ui/variables.tf`

````hcl
variable "project" {
  type = string
}
variable "vpc_id" {
  type = string
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "sg_ui_id" {
  type = string
}
variable "ecs_cluster_id" {
  type = string
}
variable "alb_listener_arn" {
  type = string
}
variable "ui_image" {
  description = "URI completa de la imagen ECR de la UI (repo:tag)."
  type        = string
}

variable "api_internal_url" {
  description = "URL interna de la API (service discovery) que consume la UI."
  type        = string
}

variable "base_url_path" {
  description = <<-EOT
    Sub-path del ALB donde vive la UI (sin barras). Tiene que coincidir con el
    build-arg UI_BASE_PATH con el que se construyo la imagen (#4.4): el prefijo
    va horneado en el bundle de Vite, no se puede cambiar solo por env.
  EOT
  type        = string
  default     = "app"
}

variable "cpu" {
  type    = number
  default = 512
}
variable "memory" {
  type    = number
  default = 1024
}
variable "desired_count" {
  type    = number
  default = 1
}

variable "log_retention_days" {
  type = number
}
variable "certificate_arn" {
  type    = string
  default = ""
}
variable "cognito" {
  type    = object({ user_pool_arn = string, user_pool_client_id = string, user_pool_domain = string })
  default = null
}
variable "database_bootstrap_complete" {
  type    = bool
  default = false
}
````

### Archivo conservado: `scripts/bootstrap_database_roles.py`

````python
"""Bootstrap application DB owners using an admin session, never application startup.

Run inside the private network with PGHOST/PGUSER/PGPASSWORD/PGSSLMODE=verify-full
and the RDS CA configured. App passwords are read from separate Secrets Manager ARNs.
"""
from __future__ import annotations

import os
import subprocess

import boto3


def bootstrap():
    client = boto3.client("secretsmanager")
    for database, role, env in [("mlflow", "mlflow_app", "MLFLOW_APP_SECRET_ARN"),
                                 ("forecasts", "forecast_app", "FORECAST_APP_SECRET_ARN")]:
        password = client.get_secret_value(SecretId=os.environ[env])["SecretString"]
        if not password or "\x00" in password:
            raise ValueError("Contraseña de aplicación inválida")
        literal = "'" + password.replace("'", "''") + "'"
        # Fixed identifiers; passwords only travel over stdin, never argv/logs.
        sql = rf"""
SELECT 'CREATE ROLE {role} LOGIN' WHERE NOT EXISTS
 (SELECT 1 FROM pg_roles WHERE rolname = '{role}') \gexec
ALTER ROLE {role} WITH LOGIN PASSWORD {literal} NOSUPERUSER NOCREATEDB NOCREATEROLE;
SELECT 'CREATE DATABASE {database} OWNER {role}' WHERE NOT EXISTS
 (SELECT 1 FROM pg_database WHERE datname = '{database}') \gexec
ALTER DATABASE {database} OWNER TO {role};
REVOKE ALL ON DATABASE {database} FROM PUBLIC;
GRANT CONNECT ON DATABASE {database} TO {role};
"""
        subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", "postgres"],
                       input=sql, text=True, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        # Migrate existing MLflow/application tables owned by the former admin.
        migration = rf"""
GRANT USAGE, CREATE ON SCHEMA public TO {role};
SELECT format('ALTER TABLE %I.%I OWNER TO {role}', schemaname, tablename)
 FROM pg_tables WHERE schemaname = 'public' \gexec
SELECT format('ALTER SEQUENCE %I.%I OWNER TO {role}', sequence_schema, sequence_name)
 FROM information_schema.sequences WHERE sequence_schema = 'public' \gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
"""
        subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", database],
                       input=migration, text=True, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    print("Bootstrap DB completado; verificar permisos negativos antes de iniciar servicios")


if __name__ == "__main__":
    bootstrap()
````

### Archivo conservado: `scripts/build_release.py`

````python
"""Build once, scan, publish, and record four immutable release image digests."""
from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def main():
    import boto3

    project = os.environ["PROJECT"]
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
        raise RuntimeError("Build de release requiere checkout limpio del commit aprobado")
    ecr = boto3.client("ecr")
    auth = ecr.get_authorization_token()["authorizationData"][0]
    username, password = base64.b64decode(auth["authorizationToken"]).decode().split(":", 1)
    registry = auth["proxyEndpoint"].removeprefix("https://")
    run("docker", "login", "--username", username, "--password-stdin", registry, input=password)
    out = Path("release")
    out.mkdir(exist_ok=True)
    images = {}
    for name, dockerfile, context in [("trainer", "Dockerfile", "."),
                                      ("mlflow", "docker/mlflow/Dockerfile", "."),
                                      ("api", "api/Dockerfile", "."),
                                      ("ui", "ui-react/Dockerfile", "ui-react")]:
        repository = project if name == "trainer" else f"{project}-{name}"
        repo = ecr.describe_repositories(repositoryNames=[repository])["repositories"][0]
        if repo["imageTagMutability"] != "IMMUTABLE":
            raise RuntimeError(f"Repositorio {repository} debe ser IMMUTABLE")
        tag = f"sha-{sha}"
        image = f"{registry}/{repository}:{tag}"
        # A retry reuses the published immutable image; it never rebuilds that tag.
        try:
            detail = ecr.describe_images(repositoryName=repository,
                                         imageIds=[{"imageTag": tag}])["imageDetails"][0]
            image = f"{registry}/{repository}@{detail['imageDigest']}"
            run("docker", "pull", image)
        except ecr.exceptions.ImageNotFoundException:
            args = ["docker", "build", "--build-arg", f"GIT_SHA={sha}",
                    "--build-arg", f"VERSION={tag}", "-t", image, "-f", dockerfile]
            if name == "ui":
                args += ["--build-arg", "UI_BASE_PATH=/app/"]
            run(*args, context)
            # Scan before publication; failures abort the whole release.
            run("trivy", "image", "--exit-code", "1", "--severity", "HIGH,CRITICAL", image)
            run("docker", "push", image)
            detail = ecr.describe_images(repositoryName=repository,
                                         imageIds=[{"imageTag": tag}])["imageDetails"][0]
            image = f"{registry}/{repository}@{detail['imageDigest']}"
        run("trivy", "image", "--exit-code", "1", "--severity", "HIGH,CRITICAL", image)
        run("trivy", "image", "--format", "cyclonedx", "--output", str(out/f"{name}.sbom.json"), image)
        images[name] = image
    (out/"manifest.json").write_text(json.dumps({"commit": sha, "release_images": images}, indent=2)+'\n')
    (out/"release.auto.tfvars.json").write_text(json.dumps({"release_images": images}, indent=2)+'\n')


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/check_guide_contracts.py`

````python
"""Check active guide links and executable catalog without contacting AWS."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = ["README.md", "docs/01-local.md", "docs/02-produccion-aws.md",
          "docs/03-arquitectura.md", "docs/07-contrato-validacion-modelos.md",
          "docs/08-remediacion-auditoria.md"]


def check(root: Path = ROOT) -> list[str]:
    errors = []
    for name in ACTIVE:
        path = root / name
        if not path.is_file():
            errors.append(f"Missing guide: {name}")
            continue
        for target in re.findall(r"\[[^\]\n]+\]\(([^)\s]+)\)", path.read_text()):
            target = target.split("#", 1)[0]
            if not target or "://" in target or target.startswith(("mailto:", "<")):
                continue
            if not (path.parent / target).exists():
                errors.append(f"{name}: missing {target}")
    guide = (root / "docs/02-produccion-aws.md").read_text()
    for forbidden in ("|| true", "terraform destroy -auto-approve", "--registry-stage Production"):
        if forbidden in guide:
            errors.append(f"Unsafe obsolete guide instruction: {forbidden}")
    for name in ("infra/envs/prod/main.tf", "infra/envs/prod/.terraform.lock.hcl",
                 "Taskfile.aws.yml", "scripts/promote_model.py", "scripts/rds_backup.py"):
        if not (root / name).is_file():
            errors.append(f"Missing executable contract: {name}")
    return errors


def main():
    errors = check()
    if errors:
        raise SystemExit("\n".join(errors))
    print("Active guide links and executable catalog: OK")


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/invoke_scheduler.py`

````python
"""Invoke scheduler and verify both Lambda and application status."""
import argparse
import json
import os

import boto3
from botocore.config import Config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop"])
    args = parser.parse_args()
    result = boto3.client("lambda", config=Config(read_timeout=910, connect_timeout=10,
                                               retries={"max_attempts": 0})).invoke(
        FunctionName=f"{os.environ.get('PROJECT', 'ml-training')}-scheduler",
        Payload=json.dumps({"action": args.action}).encode())
    payload = json.load(result["Payload"])
    if result.get("FunctionError") or result.get("StatusCode") != 200 or payload.get("statusCode") != 200:
        raise RuntimeError(f"Scheduler no completó {args.action}")
    print("OK", args.action)


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/promote_model.py`

````python
"""python -m scripts.promote_model NAME VERSION [--validate-only]."""
from __future__ import annotations

import argparse
import os


def main() -> None:
    import mlflow

    from src.orchestration.promotion import promote_registered_model

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_name")
    parser.add_argument("version")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        parser.error("MLFLOW_TRACKING_URI obligatorio")
    mlflow.set_tracking_uri(uri)
    promote_registered_model(mlflow.MlflowClient(), args.model_name, args.version, uri,
                             validate_only=args.validate_only)
    print(f"OK {'validado' if args.validate_only else 'promovido'} {args.model_name} v{args.version}")


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/rds_backup.py`

````python
"""RDS backup/restore resolution: AWS errors never mean an absent database."""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import UTC, datetime

from botocore.exceptions import ClientError


def database(client, identifier):
    try:
        return client.describe_db_instances(DBInstanceIdentifier=identifier)["DBInstances"][0]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "DBInstanceNotFound":
            return None
        raise


def snapshots(client, identifier):
    rows = []
    for page in client.get_paginator("describe_db_snapshots").paginate(
            DBInstanceIdentifier=identifier, SnapshotType="manual"):
        rows.extend(s for s in page["DBSnapshots"] if s["Status"] == "available")
    return sorted(rows, key=lambda row: row["SnapshotCreateTime"], reverse=True)


def ensure_backup(client, identifier, label="backup", max_age=0):
    db = database(client, identifier)
    if db is None:
        return ""  # Only a confirmed DBInstanceNotFound permits this branch.
    existing = snapshots(client, identifier)
    if existing and max_age > 0:
        age = (datetime.now(UTC) - existing[0]["SnapshotCreateTime"]).total_seconds() / 60
        if 0 <= age <= max_age:
            return existing[0]["DBSnapshotIdentifier"]
    if db["DBInstanceStatus"] == "stopped":
        client.start_db_instance(DBInstanceIdentifier=identifier)
    client.get_waiter("db_instance_available").wait(DBInstanceIdentifier=identifier)
    name = f"{identifier}-{label}-{datetime.now(UTC):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}"
    client.create_db_snapshot(DBInstanceIdentifier=identifier, DBSnapshotIdentifier=name)
    client.get_waiter("db_snapshot_available").wait(DBSnapshotIdentifier=name)
    snapshot = client.describe_db_snapshots(DBSnapshotIdentifier=name)["DBSnapshots"][0]
    if snapshot["Status"] != "available" or snapshot["DBInstanceIdentifier"] != identifier:
        raise RuntimeError("Snapshot no disponible o de otra instancia")
    return name


def resolve_restore(client, identifier, preference=""):
    if database(client, identifier) is not None:
        return ""
    if preference == "none":
        return ""  # Explicit initial bootstrap; never inferred from an AWS failure.
    if preference:
        snapshot = client.describe_db_snapshots(DBSnapshotIdentifier=preference)["DBSnapshots"][0]
        if snapshot["Status"] != "available" or snapshot["DBInstanceIdentifier"] != identifier:
            raise ValueError("Snapshot no disponible o de otra instancia")
        return preference
    available = snapshots(client, identifier)
    if not available:
        raise RuntimeError("No hay backup recuperable; primer inicio requiere SNAPSHOT=none explícito")
    return available[0]["DBSnapshotIdentifier"]


def main():
    import boto3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ensure", "resolve", "assert", "latest", "list", "prune"])
    parser.add_argument("identifier")
    parser.add_argument("--label", default="backup")
    parser.add_argument("--max-age", type=int, default=0)
    parser.add_argument("--snapshot", default="")
    parser.add_argument("--keep", type=int, default=6)
    args = parser.parse_args()
    client = boto3.client("rds")
    if args.action == "ensure":
        print(ensure_backup(client, args.identifier, args.label, args.max_age))
    elif args.action == "resolve":
        print(resolve_restore(client, args.identifier, args.snapshot))
    else:
        available = snapshots(client, args.identifier)
        if args.action in {"assert", "latest"}:
            if not available:
                raise RuntimeError("No hay snapshots disponibles")
            print(available[0]["DBSnapshotIdentifier"])
        elif args.action == "list":
            for snapshot in available:
                print(snapshot["DBSnapshotIdentifier"], snapshot["SnapshotCreateTime"].isoformat())
        else:
            if args.keep < 1:
                raise ValueError("Retener al menos un snapshot")
            for snapshot in available[args.keep:]:
                client.delete_db_snapshot(DBSnapshotIdentifier=snapshot["DBSnapshotIdentifier"])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR backup/restore: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
````

### Archivo conservado: `scripts/sealed_plan.py`

````python
"""Authenticated encryption of a sensitive Terraform plan for private CI artifacts."""
from __future__ import annotations

import argparse
import os
from pathlib import Path


def main():
    from cryptography.fernet import Fernet

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seal", "open"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    cipher = Fernet(os.environ["PLAN_FERNET_KEY"].encode())
    data = args.source.read_bytes()
    result = cipher.encrypt(data) if args.action == "seal" else cipher.decrypt(data)
    args.destination.write_bytes(result)
    args.destination.chmod(0o600)


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/submit_batch.py`

````python
"""Submit through the admission controller; Lambda failures are never successes."""
import argparse
import json
import os
import time

import boto3
from botocore.config import Config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--varieties", default="POP")
    parser.add_argument("--tuning", default="dev", choices=["smoke", "dev", "prod", "prod_xl"])
    parser.add_argument("--mode", default="train", choices=["train", "eda"])
    parser.add_argument("--timeout", type=int, default=28800)
    parser.add_argument("--retrain-token", default="")
    parser.add_argument("--s3-data-key", default="BD_HISTORICO_ACUMULADO.xlsx")
    parser.add_argument("--parallel", type=int, default=1)
    args = parser.parse_args()
    result = boto3.client("lambda", config=Config(read_timeout=70, connect_timeout=10,
                                               retries={"max_attempts": 0})).invoke(
        FunctionName=f"{os.environ.get('PROJECT', 'ml-training')}-dispatcher",
        Payload=json.dumps({"varieties": args.varieties, "tuning": args.tuning, "mode": args.mode,
                            "retrain_token": args.retrain_token, "s3_data_key": args.s3_data_key,
                            "parallel": args.parallel}).encode())
    payload = json.load(result["Payload"])
    if result.get("FunctionError") or result.get("StatusCode") != 200 or payload.get("statusCode") != 200:
        raise RuntimeError("Submit rechazado o Lambda fallida: " + json.dumps(payload))
    job_id = payload["body"]["jobId"]
    print(json.dumps(payload["body"]), flush=True)
    client = boto3.client("batch")
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        jobs = client.describe_jobs(jobs=[job_id])["jobs"]
        if not jobs:
            raise RuntimeError("Job inexistente")
        if jobs[0]["status"] == "FAILED":
            raise RuntimeError(f"Batch FAILED: {job_id}")
        if jobs[0]["status"] == "SUCCEEDED":
            print("OK", job_id)
            return
        time.sleep(15)
    raise TimeoutError(f"Job aún activo: {job_id}; revisar, no resubmitear")


if __name__ == "__main__":
    main()
````

### Archivo conservado: `scripts/verify_training_run.py`

Fuente vigente: [guía local #4.6.3](01-local.md#463-helpers--crear-antes-de-task-setup-y-task-build).
Conservar el archivo creado allí; no existe una segunda implementación productiva.

### Archivo conservado: `tasks/batch.yml`

````yaml
version: '3'
tasks:
  smoke:
    cmds: ['python -m scripts.submit_batch --varieties {{.VARIETIES | default "POP"}} --tuning smoke']
  train:
    cmds: ['python -m scripts.submit_batch --varieties {{.VARIETIES | default "POP"}} --tuning {{.TUNING | default "prod_xl"}}']
  eda:
    cmds: ['python -m scripts.submit_batch --varieties {{.VARIETIES | default "POP"}} --mode eda']
````

### Archivo conservado: `tasks/ecr.yml`

````yaml
version: '3'
tasks:
  build-all:
    desc: 'Build único + scan bloqueante + SBOM + manifest de cuatro digests'
    cmds: ['python -m scripts.build_release']
````

### Archivo conservado: `tasks/infra.yml`

````yaml
version: '3'
tasks:
  init:
    cmds:
      - |
        set -euo pipefail
        suffix=$(bash scripts/aws-suffix.sh)
        terraform -chdir={{.TF_DIR}} init -input=false -reconfigure \
          -backend-config=bucket={{.PROJECT}}-tfstate-${suffix} \
          -backend-config=key=envs/prod/terraform.tfstate \
          -backend-config=region={{.REGION}} -backend-config=use_lockfile=true
  validate-offline:
    desc: 'Validación local con providers; no consulta backend ni recursos AWS'
    cmds:
      - terraform -chdir={{.TF_DIR}} init -backend=false -input=false
      - terraform fmt -check -recursive infra
      - terraform -chdir={{.TF_DIR}} validate
      - terraform -chdir={{.TF_DIR}} test -no-color
  validate:
    cmds: [{task: validate-offline}]
  validate-docs:
    cmds: ['python -m scripts.check_guide_contracts']
  plan-release:
    desc: 'Plan completo con manifest, sin rebuild ni targeting'
    cmds:
      - task: init
      - test -f release/release.auto.tfvars.json
      - cp release/release.auto.tfvars.json {{.TF_DIR}}/release.auto.tfvars.json
      - terraform -chdir={{.TF_DIR}} plan -input=false -out=release.tfplan
      - terraform -chdir={{.TF_DIR}} show -no-color release.tfplan
  apply-release:
    desc: 'Aplicar exactamente el plan revisado (CI usa Environment production)'
    cmds:
      - test -f {{.TF_DIR}}/release.tfplan
      - terraform -chdir={{.TF_DIR}} apply -input=false release.tfplan
  plan:
    cmds: [{task: plan-release}]
  apply:
    cmds: [{task: apply-release}]
  destroy-plan:
    cmds:
      - task: init
      - terraform -chdir={{.TF_DIR}} plan -destroy -out=destroy.tfplan
  output:
    cmds: ['terraform -chdir={{.TF_DIR}} output']
````

### Archivo conservado: `tasks/lib/snapshot.sh`

````bash
#!/usr/bin/env bash
# Sourced from repository root. Propagate every unexpected SDK error.
latest_snapshot() { python -m scripts.rds_backup latest "$1"; }
list_snapshots() { python -m scripts.rds_backup list "$1"; }
backup_now() { python -m scripts.rds_backup ensure "$1" --label "${2:-backup}"; }
ensure_backup() { python -m scripts.rds_backup ensure "$1" --label "${2:-backup}" --max-age "${3:-0}"; }
assert_backup_exists() { python -m scripts.rds_backup assert "$1"; }
resolve_restore_snapshot() { python -m scripts.rds_backup resolve "$1" --snapshot "${2:-}"; }
prune_snapshots() { python -m scripts.rds_backup prune "$1" --keep "${2:-6}"; }
````

### Archivo conservado: `tasks/ops.yml`

````yaml
version: '3'
tasks:
  up:
    cmds: ['python -m scripts.invoke_scheduler start']
  down:
    cmds: ['python -m scripts.invoke_scheduler stop']
  backup-now:
    cmds: ['python -m scripts.rds_backup ensure {{.RDS_ID}} --label manual']
  backups:
    cmds: ['python -m scripts.rds_backup list {{.RDS_ID}}']
  promote:
    requires: {vars: [MODEL_NAME, VERSION]}
    cmds: ['python -m scripts.promote_model {{.MODEL_NAME}} {{.VERSION}}']
  validate-candidate:
    requires: {vars: [MODEL_NAME, VERSION]}
    cmds: ['python -m scripts.promote_model {{.MODEL_NAME}} {{.VERSION}} --validate-only']
  status:
    cmds: ['terraform -chdir={{.TF_DIR}} output']
````

### Archivo conservado: `tests/test_admission_contract.py`

````python
import importlib
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest


@pytest.fixture
def dispatcher(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "infra/lambdas"))
    return importlib.import_module("dispatcher")


@pytest.mark.parametrize("payload", [None, [], {"varieties": ""}, {"varieties": ",,"},
    {"varieties": "INVALID"}, {"varieties": ["POP"]}, {"detail": []},
    {"varieties": "POP", "parallel": True}, {"varieties": "POP", "parallel": 0},
    {"varieties": "POP", "tuning": []}, {"varieties": "POP", "mode": "delete"}])
def test_bad_payload_rejected(dispatcher, payload):
    with pytest.raises(ValueError):
        dispatcher.normalize_payload(payload, {"POP", "VENTURA"})


def test_semantically_equal_payloads_normalize_identically(dispatcher):
    assert dispatcher.normalize_payload({"varieties": " pop,POP,VENTURA "}, {"POP", "VENTURA"}) == (
        dispatcher.normalize_payload({"varieties": "all"}, {"POP", "VENTURA"}))


@pytest.fixture
def admission(dispatcher, monkeypatch):
    store = {"__control": {"enabled": True}}
    db = Mock()
    db.get_item.side_effect = lambda Key, **kw: {"Item": store[Key["request_key"]]} if Key["request_key"] in store else {}
    def put(Item, **kwargs):
        store[Item["request_key"]] = Item
    db.put_item.side_effect = put
    @contextmanager
    def lock():
        yield db
    monkeypatch.setattr(dispatcher, "locked", lock)
    s3, batch = Mock(), Mock()
    s3.head_object.return_value = {"VersionId": "version1"}
    batch.describe_job_definitions.return_value = {"jobDefinitions": [{"revision": 1,
        "jobDefinitionArn": "arn:job:1", "containerProperties": {"image": "repo@sha256:"+"a"*64}}]}
    batch.submit_job.return_value = {"jobId": "job1"}
    monkeypatch.setattr(dispatcher.boto3, "client", lambda name: {"s3": s3, "batch": batch}[name])
    for key, value in dict(VARIETIES_ALLOWED="POP", DATA_BUCKET="data", JOB_DEFINITION="job",
                           PROJECT="proj", JOB_QUEUE_ONDEMAND="od", JOB_QUEUE_SPOT="spot").items():
        monkeypatch.setenv(key, value)
    return NS(store=store, s3=s3, batch=batch)


def test_duplicate_submission_returns_same_job_with_version_pinned(dispatcher, admission):
    event = {"varieties": "POP"}
    assert dispatcher.handler(event, None)["statusCode"] == 200
    assert dispatcher.handler(event, None)["body"]["deduplicated"] is True
    admission.batch.submit_job.assert_called_once()
    submitted = admission.batch.submit_job.call_args.kwargs
    assert submitted["jobDefinition"] == "arn:job:1"
    env = {x["name"]: x["value"] for x in submitted["containerOverrides"]["environment"]}
    assert env["S3_DATA_VERSION_ID"] == "version1"
    assert env["IMAGE_DIGEST"] == "sha256:" + "a"*64


def test_uncertain_submit_is_never_retried(dispatcher, admission):
    admission.batch.submit_job.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        dispatcher.handler({"varieties": "POP"}, None)
    assert dispatcher.handler({"varieties": "POP"}, None)["statusCode"] == 409
    admission.batch.submit_job.assert_called_once()


def test_closed_admission_does_not_submit(dispatcher, admission):
    admission.store["__control"]["enabled"] = False
    assert dispatcher.handler({"varieties": "POP"}, None)["statusCode"] == 409
    admission.batch.submit_job.assert_not_called()


def test_unversioned_data_never_submits(dispatcher, admission):
    admission.s3.head_object.return_value = {}
    with pytest.raises(RuntimeError, match="versionado"):
        dispatcher.handler({"varieties": "POP"}, None)
    admission.batch.submit_job.assert_not_called()
````

### Archivo conservado: `tests/test_backup_contract.py`

````python
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from scripts.rds_backup import database, ensure_backup, resolve_restore


@pytest.mark.parametrize("code", ["AccessDenied", "Throttling", "RequestTimeout"])
def test_backup_errors_do_not_mean_missing_database(code):
    client = Mock()
    client.describe_db_instances.side_effect = ClientError({"Error": {"Code": code}}, "DescribeDBInstances")
    for action in (database, ensure_backup, resolve_restore):
        with pytest.raises(ClientError):
            action(client, "db")
    client.create_db_snapshot.assert_not_called()
    client.delete_db_snapshot.assert_not_called()


def test_restore_requires_explicit_empty_bootstrap():
    client = Mock()
    client.describe_db_instances.side_effect = ClientError(
        {"Error": {"Code": "DBInstanceNotFound"}}, "DescribeDBInstances")
    client.get_paginator.return_value.paginate.return_value = [{"DBSnapshots": []}]
    with pytest.raises(RuntimeError, match="SNAPSHOT=none"):
        resolve_restore(client, "db")
    assert resolve_restore(client, "db", "none") == ""


def test_snapshot_wait_failure_propagates():
    client = Mock()
    client.describe_db_instances.return_value = {"DBInstances": [{"DBInstanceStatus": "available"}]}
    client.get_paginator.return_value.paginate.return_value = [{"DBSnapshots": []}]
    client.get_waiter.return_value.wait.side_effect = [None, RuntimeError("timeout")]
    with pytest.raises(RuntimeError, match="timeout"):
        ensure_backup(client, "db")
````

</details>


<details>
<summary>Referencia histórica: teardown que destruía módulos completos (sustituido por pausa con backup)</summary>

No copiar en el flujo vigente: incluía recursos de retención y destruía dependencias de autenticación.

```yaml
  teardown:
    desc: "Backup + destroy de modulos volatiles. Preserva storage + network"
    prompt: "Se tomara un backup del RDS y se destruiran los modulos volatiles. Storage (S3+ECR) y network (VPC) quedan. Continuar?"
    cmds:
      - task: down
        vars: { RELEASE_NET: "false" }
      - 'echo ">>> [1/4] Backup del RDS ANTES de destruir (obligatorio)..."'
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        ensure_backup "{{.RDS_ID}}" "backup" "{{.BACKUP_MAX_AGE_MIN}}" >/dev/null
        echo "Backup disponible; la recuperabilidad se prueba mediante restauración aislada (#8.5)."
      - 'echo ">>> [2/4] Destroy de modulos volatiles (orden reverso de apply)..."'
      - |
        set -euo pipefail
        source tasks/lib/nuke.sh
        lift_rds_protection "{{.RDS_ID}}"
        for mod in {{.VOLATILE_MODULES}}; do
          echo ">>> terraform destroy -target=$mod"
          terraform -chdir={{.TF_DIR}} destroy -target=$mod -auto-approve \
            -var "rds_skip_final_snapshot=true" || {
            echo "FAIL destroy de $mod fallo. Revisar manualmente."
            echo "     Tus datos ESTAN a salvo: el backup del paso 1 ya existe."
            exit 1
          }
        done
      - 'echo ">>> [3/4] Liberando NAT gateway (enable_nat=false)..."'
      - terraform -chdir={{.TF_DIR}} apply -target=module.network -var enable_nat=false -auto-approve
      - 'echo ">>> [4/4] Verificando el backup + poda (retencion {{.SNAPSHOT_KEEP}})..."'
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        assert_backup_exists "{{.RDS_ID}}"
        prune_snapshots "{{.RDS_ID}}" "{{.SNAPSHOT_KEEP}}"
      - 'echo "OK teardown completo (NAT liberado). Para volver: task rebuild"'
      - 'echo "     MLflow registry + forecasts viven en el backup; rebuild los restaura."'
      - 'echo "     Los artifacts (modelos, reports) siguen intactos en S3."'

  apply-restore:
    desc: "terraform apply completo restaurando el RDS del ultimo backup si existe. Vars: SNAPSHOT=<id>|none"
    vars:
      SNAPSHOT: '{{.SNAPSHOT | default ""}}'
    cmds:
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        SNAP=$(resolve_restore_snapshot "{{.RDS_ID}}" "{{.SNAPSHOT}}")
        if [ -n "$SNAP" ]; then
          echo ">>> Restaurando RDS desde $SNAP (~5-10 min extra)..."
          terraform -chdir={{.TF_DIR}} apply -auto-approve \
            -var "rds_snapshot_identifier=$SNAP"
        else
          terraform -chdir={{.TF_DIR}} apply -auto-approve
        fi

  rebuild:
    desc: "Re-apply de modulos volatiles + up. RESTAURA el RDS desde el ultimo backup (SNAPSHOT=<id> para fijar uno, SNAPSHOT=none para empezar vacio)"
    vars:
      SNAPSHOT: '{{.SNAPSHOT | default ""}}'
    cmds:
      - 'echo ">>> Apply completo (modulos volatiles se re-crean, resto no-op)..."'
      - task: apply-restore
        vars: { SNAPSHOT: '{{.SNAPSHOT}}' }
      - task: up

```

</details>


<details><summary>Referencia histórica: atajos de purga retirados del flujo activo</summary>

```yaml
  destroy:
    desc: "AWS DESTRUCTIVO: backup del RDS, drena Batch, vacia S3/ECR, terraform destroy total"
    prompt: "Destruira envs/prod (S3 + ECR + RDS + ...). Los artifacts de S3 NO se recuperan. Continuar?"
    vars:
      SUFFIX:
        sh: bash scripts/aws-suffix.sh
    cmds:
      - task: ops:down
      - 'echo ">>> Backup del RDS antes de destruir..."'
      - |
        set -euo pipefail
        source tasks/lib/snapshot.sh
        ensure_backup "{{.RDS_ID}}" "predestroy" "{{.BACKUP_MAX_AGE_MIN}}" >/dev/null \
          || echo "AVISO el RDS no existe -> nada que respaldar."
      - 'echo ">>> Vaciando buckets S3 versionados + purgando ECR..."'
      - |
        set -e
        source tasks/lib/nuke.sh
        for b in {{.S3_BUCKETS}}; do empty_bucket "{{.PROJECT}}-${b}-{{.SUFFIX}}"; done
        for r in {{.ECR_REPOS}}; do purge_ecr "$r"; done
      - 'echo ">>> terraform destroy total..."'
      - task: infra:destroy

  nuke:
    desc: "AWS IRREVERSIBLE: destroy + tfstate bucket + OIDC provider"
    prompt: "NUKE COMPLETO: borra state remoto + OIDC. Despues necesitas re-bootstrap. Continuar?"
    vars:
      SUFFIX:
        sh: bash scripts/aws-suffix.sh
    cmds:
      - task: destroy
      - 'echo ">>> Borrando bucket tfstate + OIDC..."'
      - |
        set -e
        source tasks/lib/nuke.sh
        empty_bucket "{{.PROJECT}}-tfstate-{{.SUFFIX}}" true
        delete_oidc
      - 'echo ""'
      - 'echo "NUKE COMPLETO. Para volver: task infra:bootstrap + task infra:bootstrap-oidc + task deploy"'
```
</details>


<details><summary>Runbook histórico de destrucción semanal (referencia, no ejecutar)</summary>

### 8.5 TEAR-DOWN — apagar todo preservando state + datos

**Usalo cuando**: pausás el proyecto días o semanas. **Un solo comando: `task teardown`.**
Es **reversible** con `task rebuild` (~25-40 min). Deja el costo en ~$1/mes.

> **Para 1-2 noches no uses teardown, usá `task sleep`**: apaga RDS + Fargate sin destruir nada y el
> `task wake` tarda 5 min en vez de 30.

**Que SE PRESERVA** (no se borra):

- S3 `ml-training-tfstate-XXXXXX` (Terraform state + lockfile efimero)
- S3 `ml-training-data-XXXXXX` (Excels de input)
- S3 `ml-training-artifacts-XXXXXX` (modelos serializados + reportes)
- ECR `ml-training`, `ml-training-mlflow`, `ml-training-api`, `ml-training-ui` (todas las tags)
- IAM roles (gha-deploy, batch-execution, lambda-exec, ...)
- OIDC provider de GitHub
- SNS topic + suscripcion email
- EventBridge rules (vacias mientras esten apagadas)

**Que SE APAGA / BORRA temporalmente**:

- ECS Fargate services (MLflow + API + UI): `desired_count = 0`
- RDS instance: **DESTRUIDA** (es parte de `module.mlflow`, uno de los
  VOLATILE_MODULES). Antes de destruir nada se toma un **backup verificado**
  (`<project>-mlflow-backup-YYYYMMDDHHMMSS`), y `task rebuild`/`task deploy`
  **restauran desde ese backup** para recuperar Model Registry + `forecasts`.
  Ver "Ciclo backup → restauración" mas abajo.
  (Quien solo *para* el RDS es `task sleep`, no el teardown.)
- Batch compute environments: `desired_vcpus = 0` (no hay EC2 corriendo)
- ALB + listener: borrados (se recrean en rebuild — el DNS cambia)
- NAT Gateway + EIP: **liberados** vía `enable_nat=false` (~$33/mes ahorro), sin destruir el resto de la red
- Subnets/VPC/SGs: se preservan (el toggle `enable_nat` baja solo el NAT, no `module.network` entero)

**Costo despues del tear-down**: ~$1/mes (S3 + ECR + los backups retenidos; ver matriz #9.3). El tear-down preserva `module.network` (VPC/subnets/SGs) pero **libera el NAT** vía `enable_nat=false` (`terraform apply -target=module.network -var enable_nat=false`), eliminando el ~$33/mes idle. `task rebuild`/`deploy` lo recrean. Al destruirse el RDS tambien desaparece el storage gp3 (~$2.30/mes) y en su lugar se paga solo el backup, facturado sobre datos **usados** (no sobre los 20 GB asignados): centavos para esta base.

#### Comando `task teardown`

```bash
task teardown
```

#### Ciclo backup → restauración

Esta es la pieza que hace que apagar y volver a levantar sea **"como si nada
hubiera pasado"**. Es la sección de referencia del ciclo: #8.6 (rebuild) y #8.7
(destroy) apuntan acá en vez de repetirla.

##### Vocabulario único

La guía, los taskfiles y los mensajes en pantalla usan **estas tres palabras y
no sinónimos**. Antes convivían "snapshot final", "snapshot manual", "backup" y
"restore" para nombrar lo mismo, y eso hacía que dos secciones parecieran
describir mecanismos distintos:

| Palabra | Qué es exactamente | Dónde vive |
|---|---|---|
| **backup** | un snapshot **manual** del RDS | AWS RDS (no es un objeto de S3) |
| **restaurar** | crear el RDS a partir de un backup (`rds_snapshot_identifier`) | `terraform apply` |
| **artifacts** | modelos `.joblib` + reports HTML + Excels de entrada | **S3**, fuera de este ciclo |

> [!IMPORTANT]
> **Los backups de Postgres NO son objetos de S3.** Son snapshots de RDS,
> almacenamiento gestionado por AWS, y se listan con `task backups` (no con
> `aws s3 ls`). Lo que sí vive en S3 son los **artifacts**. Son dos mecanismos
> de persistencia distintos y se pierden por causas distintas — ver la tabla
> "Qué sobrevive a qué" abajo.

##### Qué sobrevive a qué

| Dato | Dónde vive | `sleep` | `teardown` | `destroy` | `nuke` |
|---|---|---|---|---|---|
| MLflow tracking + Model Registry (metadata) | RDS | ✅ vivo | ✅ **backup** | ✅ **backup** (¹) | ✅ backup, pero (²) |
| Tabla `forecasts` de la API | RDS | ✅ vivo | ✅ **backup** | ✅ **backup** (¹) | ✅ backup, pero (²) |
| Modelos `.joblib` + reports HTML | S3 `artifacts` | ✅ | ✅ intacto | ❌ **se vacía** | ❌ se vacía |
| Excels de entrada | S3 `data` | ✅ | ✅ intacto | ❌ **se vacía** | ❌ se vacía |
| Imágenes de contenedor | ECR | ✅ | ✅ intacto | ❌ purgado | ❌ purgado |
| Terraform state | S3 `tfstate` | ✅ | ✅ intacto | ✅ intacto | ❌ borrado |

(¹) El backup del RDS sobrevive al `destroy` — los snapshots no son un recurso
gestionado por Terraform. Pero **el `destroy` sí vacía los buckets de S3**, así
que los artifacts no vuelven. Restaurar el RDS te devuelve el Registry apuntando
a artifacts que ya no existen.
(²) `nuke` corre `purge_secret` de la password master: el backup queda en la
cuenta sin el secret original; puede restaurarse y luego rotarse el password
master, pero ya no es un rebuild automático (ver #8.7).

> **Conclusión operativa**: para el ciclo recurrente usá **`teardown` + `rebuild`**,
> nunca `destroy`. Es el único par que devuelve el sistema completo — metadata y
> artifacts. `destroy` es para cerrar el proyecto, no para ahorrar.

##### El flujo, de punta a punta

```
        ┌──────────────── APAGAR (task teardown / destroy) ────────────────┐
        │  1. ensure_backup    ← backup ANTES de destruir nada, y se       │
        │                        ESPERA a que quede `available`           │
        │  2. terraform destroy  (rds_skip_final_snapshot=true: el backup  │
        │                         ya está tomado y verificado)             │
        │  3. assert_backup_exists  ← falla ruidosamente si no quedó nada  │
        │  4. prune_snapshots       ← retención (SNAPSHOT_KEEP, default 6) │
        └──────────────────────────────────────────────────────────────────┘
                                      │
                          backup manual timestamped
                                      │
        ┌───────────── LEVANTAR (task deploy / rebuild — mismo camino) ────┐
        │  5. resolve_restore_snapshot                                     │
        │       ¿el RDS ya existe?  → no restaura (apply normal)           │
        │       SNAPSHOT=none       → RDS vacío                            │
        │       SNAPSHOT=<id>       → ese backup (se valida `available`)   │
        │       por defecto         → el backup más reciente               │
        │       no hay ninguno      → RDS vacío, y NO es un error          │
        │  6. terraform apply -var rds_snapshot_identifier=<id>            │
        └──────────────────────────────────────────────────────────────────┘
```

**Dos propiedades de este diseño, y por qué importan:**

1. **El backup se toma ANTES del destroy, no durante.** El `final_snapshot` de
   `aws_db_instance` se materializa *en medio* del destroy. Si falla ahí —el caso
   real es el RDS en `stopped` → `InvalidDBInstanceState`— el destroy aborta a la
   mitad y quedás con la infra rota **y sin backup**. Tomándolo antes y
   verificándolo, el peor caso pasa a ser "el teardown falló pero tus datos están
   a salvo". Por eso el destroy corre con `rds_skip_final_snapshot=true`: el
   backup ya existe, duplicarlo sólo agrega 8 min y storage.

2. **`deploy` y `rebuild` resuelven el backup con la MISMA función.** Antes sólo
   `rebuild` restauraba; un `destroy` seguido de `task deploy` levantaba un RDS
   **vacío** aunque el backup estuviera ahí, en silencio. Ahora los dos caminos
   llaman a `resolve_restore_snapshot()` y dan el mismo resultado.

> [!NOTE]
> **La primera vez NO hay backups, y es lo esperado.** En una cuenta virgen el
> `task deploy` inicial crea el RDS **vacío**: nunca hubo un teardown, así que no
> existe ningún backup. `task backups` sale vacío y eso no es un error.
>
> | Momento | Backups en la cuenta | Qué hace `deploy`/`rebuild` |
> |---|---|---|
> | 1er `task deploy` (cuenta virgen) | 0 | RDS **vacío** (no hay nada que restaurar) |
> | 1er `task teardown` | 1 | — |
> | `deploy`/`rebuild` siguiente | 1 | **restaura** desde ese backup |
> | ciclos sucesivos | hasta 6 (poda) | restaura el más reciente |
>
> `latest_snapshot()` maneja el caso vacío devolviendo string vacío (no falla):
> el apply corre sin `-var` y crea la instancia limpia. Por eso las mismas tareas
> sirven para el estreno y para los ciclos posteriores — no hay un "modo primera
> vez" que recordar.

##### Tres detalles de implementación que **no son opcionales**

1. **La credencial master vive en la raíz**, `infra/envs/prod/rds_secret.tf`, no
   dentro de `module.mlflow`. Si viviera dentro, el teardown la destruiría junto
   con el módulo y el rebuild generaría una password NUEVA — que no coincide con
   la del backup restaurado. MLflow y la API no autenticarían hasta rotar el
   password o recuperar el secret. Mantenerlo en la raíz evita esa interrupción
   durante el ciclo normal; no convierte la contraseña en parte del backup. Ver
   [ADR-009](adr/ADR-009-rds-secret-fuera-del-modulo.md).
2. **El RDS debe estar `available` para poder respaldarlo.** `ops:down` (que el
   teardown invoca primero) lo **para**, y AWS rechaza snapshotear una instancia
   detenida. `ensure_rds_available` (`tasks/lib/nuke.sh`) la re-arranca y espera.
   Con el backup movido al *pre*-destroy esto dejó de ser un riesgo de pérdida de
   datos y pasó a ser sólo ~5-10 min de espera.
3. **`snapshot_identifier` lleva `lifecycle { ignore_changes }`** en
   `modules/mlflow/rds.tf`. El argumento es *ForceNew*: sin eso, cualquier apply
   posterior que no repita el mismo `-var` (por ejemplo el apply completo que
   hace `ops:up` cuando el ALB no existe) vería `""` contra el valor del state y
   **destruiría y recrearía el RDS**, perdiendo lo restaurado.

##### Tareas de apoyo

```bash
task backups
task ops:backup-now
task ops:verify-backup
```

##### Implementación

> De los tres bloques de abajo, **solo (a) se pega**: `tasks/lib/snapshot.sh` ya está creado
> en #4.1.7 y no se vuelve a pegar. (b) y (c) ya vienen integrados en
> `tasks/ops.yml` (#4.1.6) y en el `Taskfile.yml` raíz (#4.1.8) — acá quedan como referencia
> de por qué están escritos así.

**(a) Motor de snapshots:** se crea completo en #4.1.7, antes de sus consumidores. Aquí se consulta su comportamiento; no lo vuelvas a copiar.


**(b) `tasks/ops.yml`** — `teardown` respalda antes de destruir y verifica despues;
`rebuild` delega en `apply-restore`, que resuelve el snapshot con `resolve_restore_snapshot`.
Ya esta escrito asi en #4.1.6, junto con la var `BACKUP_MAX_AGE_MIN` — no hay nada que pegar aca.

**(c) `Taskfile.yml`** — la Oleada C de `deploy` llama a `ops:apply-restore` (el raiz no define
`TF_DIR`; duplicar el bloque reintroduciria la divergencia que este diseno elimina) y `destroy`
toma el backup como **primer** paso, antes de vaciar nada. Tambien viene ya integrado en #4.1.8.


#### Periodo de gracia de RDS — por que el teardown lo evita

> Esta limitacion aplica a `task sleep` (que **para** el RDS), no al teardown
> (que lo **destruye**). Se documenta aca porque es la razon principal para
> preferir teardown en idle largo.

RDS auto-arranca despues de **7 dias** de estar stopped (limitacion AWS). Si la
instancia arranca sola y nadie la vuelve a parar, se factura completa sin que
nadie la use. Opciones:

- **Teardown (recomendada para 1+ semana)**: no hay instancia que pueda
  auto-arrancar. El estado queda en el backup y `task rebuild` lo
  restaura. Es el flujo automatizado descrito arriba.
- **Lambda `ml-training-rds-keepstop`** (Parte 3.11): detecta que el RDS
  arranco solo y lo vuelve a parar (cron cada 6h). Sirve mientras el stack esta
  meramente dormido, pero **se destruye con el teardown** (es parte de
  `module.lambdas`), asi que no protege una hibernacion larga hecha con `sleep`
  + liberacion de red. `tasks/ops.yml::down` lo advierte explicitamente.

### 8.6 REBUILD — volver despues de tear-down

Cuando lo uso: vuelvo de vacaciones, retomo el proyecto, necesito la UI
de MLflow para mirar runs viejos.

**Precondicion**: la cuenta tiene los recursos preservados del tear-down
(buckets S3, ECR, IAM, OIDC).

#### Comando `task rebuild`

```bash
task rebuild
SNAPSHOT_ID="reemplazar-con-el-id-real"
task rebuild SNAPSHOT="$SNAPSHOT_ID" # restaura uno específico (ver `task backups`)
task rebuild SNAPSHOT=none
```

> [!IMPORTANT]
> El rebuild restaura **Model Registry + tabla `forecasts`** desde el backup que
> dejó el teardown. Sin ese restore (comportamiento anterior a esta versión) el
> apply creaba un RDS **vacío** y el histórico se perdía en silencio.
> Si el resultado no es el esperado, `task backups` lista los candidatos y
> `task rebuild SNAPSHOT=<id>` permite elegir otro.
>
> **`deploy` y `rebuild` restauran igual.** Comparten `resolve_restore_snapshot()`
> (#8.5), así que no hay un camino "correcto" y otro que pierde datos. La
> diferencia es de alcance, no de seguridad: `deploy` además corre el pre-check
> de drift y re-buildea las 4 imágenes; `rebuild` asume que ya están en ECR.
>
> **Ojo si es tu primera vez**: esta sección presupone que ya hubo un teardown.
> En una cuenta virgen no hay backups y el flujo correcto es `task deploy`
> (#1.1) — ver la nota "la primera vez NO hay backups" en #8.5.

**Tiempo**: 25-40 min, dominado por el restore del snapshot (~5-10 min) + RDS
cold start (5 min) + Fargate task launch (~3 min) + ALB target registration (~2 min).

**Lo unico que cambia respecto al stand-up original**: el DNS del ALB.
Si tenías bookmark, actualizalo. (Si agregaste un dominio custom via Route53 (TLS, hardening),
el dominio sigue igual; sólo el record A apunta al nuevo ALB.)

> [!IMPORTANT]
> **Ese DNS nuevo hay que publicarlo en GitHub o el CI queda apuntando al viejo.** `task rebuild`
> ya lo intenta al final (`ops:publish-alb-var`), pero es best-effort: si `gh` no estaba
> autenticado, imprime el comando y sigue. Verificá con `gh variable get MLFLOW_ALB_DNS` que
> coincida con `terraform -chdir=infra/envs/prod output -raw alb_dns`. El detalle de por qué esa
> variable manda sobre el output está en #6.2.

### 8.7 DESTROY — eliminar TODO de la cuenta AWS

> [!CAUTION]
> **Operación irreversible**. `task destroy` borra buckets S3 (incluido
> `tfstate`), repos ECR (todas las tags), la instancia RDS (Model Registry
> completo), los IAM roles y el OIDC provider. Pide confirmación textual
> **dos veces** (dos prompts y/n de Task). Antes de correrlo: hacer los 3
> backups de la sub-sección siguiente (export Registry → JSON, snapshot
> manual RDS, export tfstate) — sin ellos no hay forma de recuperar.
>
> **Ojo con la credencial**: nunca exportes el password a `/tmp` ni lo subas como
> objeto S3. Para una migración, conserva el secret en un stack de custodia
> independiente con KMS y permisos mínimos, o restaura el snapshot y rota el
> password master con RDS antes de conectar aplicaciones. Un snapshot no queda
> “inservible” por haber eliminado el secret; el password puede restablecerse.

> [!IMPORTANT]
> **`destroy` NO es "teardown pero más".** Es la diferencia entre pausar y
> cerrar, y se confunde justamente porque el RDS se comporta igual en los dos:
>
> | | `teardown` | `destroy` |
> |---|---|---|
> | Backup del RDS antes de destruir | ✅ | ✅ |
> | `deploy`/`rebuild` restauran ese backup | ✅ | ✅ |
> | Artifacts en S3 (modelos, reports) | ✅ **intactos** | ❌ **buckets vaciados** |
> | Excels de entrada en S3 | ✅ intactos | ❌ vaciados |
> | Imágenes en ECR | ✅ intactas | ❌ purgadas |
> | Credencial master del RDS | ✅ se preserva | ❌ `purge_secret` |
>
> O sea: tras un `destroy`, `task deploy` **sí** te devuelve el Model Registry —
> pero apuntando a `.joblib` y reports que ya no existen si no los archivaste.
> La credencial se rota después del restore; los artifacts sí deben copiarse o
> regenerarse.
>
> **Para el ciclo recurrente de prender/apagar usá `teardown` (#8.5), nunca
> `destroy`.**

Cuando lo uso: cierre del proyecto, migracion a otra cuenta, hard reset
para empezar de cero.

> **Nota importante**: esta seccion solo aplica si ya estuviste operando
> el sistema por un tiempo y queres salir. En el stand-up inicial (Parte
> 1.1) no hay nada que respaldar — los backups de abajo presuponen que
> tenes modelos registrados, una RDS poblada y un Terraform state con
> recursos. Si no tenes nada de eso, salta directo al comando.

**ATENCION**: esto borra:

- TODOS los buckets S3 (incluido tfstate — perdes el historial de cambios
  de Terraform; los modelos en `s3://artifacts/`; los Excels en `s3://data/`)
- TODOS los repos ECR (perdes todas las tags / versiones de imagenes)
- RDS instance + snapshots automaticos (perdes el Model Registry entero —
  todas las versiones, transitions, tags)
- IAM roles + OIDC provider (proximo deploy desde GHA va a fallar hasta
  recrear)
- VPC + NAT + ALB + Fargate + Batch + Lambdas + EventBridge + SNS +
  CloudWatch alarms + log groups

**ANTES de destruir, archivar esto fuera del proyecto** (el RDS lo respalda
`task destroy` solo; lo demás no lo respalda nadie):

```bash
export ARCHIVE_BUCKET="${PROJECT}-archive-${ACCOUNT_SUFFIX}"
if ! aws s3api head-bucket --bucket "${ARCHIVE_BUCKET}" 2>/dev/null; then
  aws s3api create-bucket --bucket "${ARCHIVE_BUCKET}" --region "${AWS_DEFAULT_REGION}"
  aws s3api put-bucket-versioning --bucket "${ARCHIVE_BUCKET}" \
    --versioning-configuration Status=Enabled
  aws s3api put-bucket-encryption --bucket "${ARCHIVE_BUCKET}" \
    --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
  aws s3api put-public-access-block --bucket "${ARCHIVE_BUCKET}" \
    --public-access-block-configuration \
    'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'
fi

export MLFLOW_TRACKING_URI="http://$(task infra:output-raw NAME=alb_dns)/"
mlflow models search > artifacts/model-registry-export.json
aws s3 cp artifacts/model-registry-export.json \
  "s3://${ARCHIVE_BUCKET}/ml-training-$(date +%Y-%m-%d)/"

task ops:backup-now       # snapshot del RDS (espera a que quede available)

aws s3 sync "s3://ml-training-artifacts-${ACCOUNT_SUFFIX}/" \
  "s3://${ARCHIVE_BUCKET}/ml-training-$(date +%Y-%m-%d)/artifacts/"
aws s3 sync "s3://ml-training-data-${ACCOUNT_SUFFIX}/" \
  "s3://${ARCHIVE_BUCKET}/ml-training-$(date +%Y-%m-%d)/data/"

cd infra/envs/prod
terraform state pull > /tmp/tfstate-final-backup.json
aws s3 cp /tmp/tfstate-final-backup.json \
  "s3://${ARCHIVE_BUCKET}/ml-training-$(date +%Y-%m-%d)/"
rm -f /tmp/tfstate-final-backup.json
cd ../../..
```

> **Por que un bucket separado**: `task destroy` borra todos los buckets
> del proyecto (`ml-training-data-*`, `ml-training-artifacts-*`,
> `ml-training-tfstate-*`). Si pusieras los backups ahi, se borrarian
> en el mismo apply. El `${PROJECT}-archive-${ACCOUNT_SUFFIX}` queda
> intacto porque Terraform no lo conoce.

#### Comando `task destroy`

```bash
task destroy
```

**Tiempo**: 30-45 min, dominado por el vaciado de buckets versionados
(cada modelo es ~10 MB con N versions).

### 8.8 Verificar que NO quedo nada (post-destroy)

> [!IMPORTANT]
> `terraform destroy` **no deja la cuenta perfectamente limpia**. Hay residuos
> que no viven en el state y que por lo tanto nadie borra. Correr **siempre**:
>
> ```bash
> task infra:verify-clean              # audita 20 categorias; exit 1 si queda algo
> task infra:verify-clean PURGE=true   # ademas borra los residuos borrables
> ```

Que se queda atras y por que:

| Residuo | Por que sobrevive | Cuesta? |
|---|---|---|
| **Task definitions ECS INACTIVE** | `destroy` las *deregistra*, no las borra; quedan listadas para siempre | No, pero ensucian |
| **Snapshots RDS finales** | Sobreviven **a proposito** (`skip_final_snapshot=false`) | Si, por GB usado |
| **Target groups / DB subnet groups** | Solo si un destroy fallo a la mitad: nombre fijo, fuera del state | No, pero **rompen el proximo deploy** con `already exists` |
| **Secrets en pending deletion** | Recovery window de 30 dias | No |

Detalles verificados el **2026-07-20** ejecutando el ciclo completo:

- Borrar task definitions es `aws ecs delete-task-definitions` — **PLURAL**. El
  singular `delete-task-definition` **no existe**; si se ignora el stderr falla
  en silencio y parece que funciono. Acepta hasta 10 ARNs por llamada.
- Tras un `nuke`, los snapshots quedan pero su secret fue purgado -> son
  **irrestaurables**. Si no vas a volver, borralos (`PURGE=true` lo hace).
- Un destroy a medias dejo huerfanos `<project>-tg-api`, `<project>-tg-mlflow`
  y el subnet group `<project>-rds-subnets`; el siguiente `deploy` fallo con
  `already exists` hasta borrarlos.

> **Ojo al auditar a mano**: `task infra:verify-clean` filtra por el prefijo
> `{{.PROJECT}}`. Recursos de **otros** proyectos en la misma cuenta (EIPs,
> instancias EC2, etc.) apareceran en un `aws ec2 describe-*` generico pero **no
> son de este stack** — comprobar el tag `Project` antes de borrar nada.

---


</details>


<details><summary>Workflow histórico de destrucción (reemplazado por operations.yml)</summary>

### 6.5 `destroy.yml` — 3 modos (TEAR-DOWN / DESTROY / NUKE)

**Creá `.github/workflows/destroy.yml`** con el archivo de #6.5.2, pero **no lo ejecutes ahora**:
solo se dispara a mano y el único modo del ciclo semanal es **TEAR-DOWN**. DESTROY y NUKE se corren
cuando terminaste el proyecto.

| Modo | Que destruye | Que preserva | Reversible con |
|---|---|---|---|
| **TEAR-DOWN** | Los 8 de `VOLATILE_MODULES` (mlflow, api, ui, batch, lambdas, monitoring, scheduler, cicd) + libera el NAT (`enable_nat=false`) | S3 + ECR + network (VPC/subnets/SGs, sin NAT) + tfstate + OIDC + `consumer_iam` (IAM, cuesta $0) | `task rebuild` (~25-40 min: restaura el RDS del backup; artifacts intactos en S3). Costo restante: ~$1/mes. |
| **DESTROY** | TODOS los modulos administrados (incluye storage). Vacia buckets versionados + purga ECR antes del `terraform destroy`. | tfstate bucket + OIDC provider | Re-crear via `task deploy`. Costo: $0/mes. |
| **NUKE** | DESTROY + tfstate bucket + OIDC provider. Cuenta limpia. | Nada | Re-bootstrap desde cero (Parte 2). |

#### 6.5.1 Doble salvaguarda

```
┌─ Salvaguarda 1: input textual ────────────────────────────┐
│  El campo "confirmar" requiere escribir literalmente:     │
│                                                           │
│     DESTRUIR-ML-TRAINING                                  │
│                                                           │
│  El `if:` matchea string-exacto. Cualquier variacion      │
│  (lowercase, abreviado, espacios) -> conclusion=skipped.  │
└───────────────────────────────────────────────────────────┘
                        │
                        ▼
┌─ Salvaguarda 2: environment approval ─────────────────────┐
│  `environment: production` requiere que un reviewer       │
│  clickee "Approve and deploy" antes de que arranque.      │
│  Ultima ventana para cancelar si elegiste mal el modo.    │
└───────────────────────────────────────────────────────────┘
```

#### 6.5.2 Archivo completo `.github/workflows/destroy.yml`

```yaml
name: Destroy

on:
  workflow_dispatch:
    inputs:
      confirmar:
        description: 'Escribe exactamente: DESTRUIR-ML-TRAINING'
        required: true
        type: string
      modo:
        description: 'TEAR-DOWN (preserva storage) | DESTROY (borra storage, preserva tfstate+OIDC) | NUKE (borra TODO)'
        required: true
        default: TEAR-DOWN
        type: choice
        options: [TEAR-DOWN, DESTROY, NUKE]

permissions:
  id-token: write
  contents: read

concurrency:
  group: destroy-${{ github.ref }}
  cancel-in-progress: false

jobs:
  destroy:
    if: ${{ inputs.confirmar == 'DESTRUIR-ML-TRAINING' }}
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v4
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_GHA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - uses: hashicorp/setup-terraform@v3
        with: { terraform_version: 1.10.5 }
      - uses: arduino/setup-task@v2
        with: { version: 3.x, repo-token: "${{ secrets.GITHUB_TOKEN }}" }

      - id: lambdas
        run: |
          FNS=$(aws lambda list-functions \
            --query 'Functions[?starts_with(FunctionName, `ml-training-`)].FunctionName' \
            --output text || true)
          echo "fns=${FNS}" >> $GITHUB_OUTPUT

      - name: TEAR-DOWN (volatiles, preserva storage + network)
        if: ${{ inputs.modo == 'TEAR-DOWN' }}
        env:
          AWS_DEFAULT_REGION:   ${{ vars.AWS_REGION }}
          PROJECT:              ${{ vars.PROJECT }}
          TF_VAR_alert_email:   ${{ vars.ALERT_EMAIL }}
          TF_VAR_github_org:    ${{ github.repository_owner }}
          TF_VAR_github_repo:   ${{ github.event.repository.name }}
          TF_VAR_consumer_org:  ${{ vars.CONSUMER_ORG }}
          TF_VAR_consumer_repo: ${{ vars.CONSUMER_REPO }}
        run: task --yes teardown

      - name: DESTROY (todos los modulos, preserva tfstate + OIDC)
        if: ${{ inputs.modo == 'DESTROY' }}
        env:
          AWS_DEFAULT_REGION:   ${{ vars.AWS_REGION }}
          PROJECT:              ${{ vars.PROJECT }}
          TF_VAR_alert_email:   ${{ vars.ALERT_EMAIL }}
          TF_VAR_github_org:    ${{ github.repository_owner }}
          TF_VAR_github_repo:   ${{ github.event.repository.name }}
          TF_VAR_consumer_org:  ${{ vars.CONSUMER_ORG }}
          TF_VAR_consumer_repo: ${{ vars.CONSUMER_REPO }}
        run: task --yes destroy

      - name: NUKE (TODO + tfstate + OIDC)
        if: ${{ inputs.modo == 'NUKE' }}
        env:
          AWS_DEFAULT_REGION:   ${{ vars.AWS_REGION }}
          PROJECT:              ${{ vars.PROJECT }}
          TF_VAR_alert_email:   ${{ vars.ALERT_EMAIL }}
          TF_VAR_github_org:    ${{ github.repository_owner }}
          TF_VAR_github_repo:   ${{ github.event.repository.name }}
          TF_VAR_consumer_org:  ${{ vars.CONSUMER_ORG }}
          TF_VAR_consumer_repo: ${{ vars.CONSUMER_REPO }}
        run: task --yes nuke

      - name: Limpiar log groups Lambda (cleanup post-destroy)
        if: ${{ always() && inputs.modo != 'TEAR-DOWN' && steps.lambdas.outputs.fns != '' }}
        run: |
          for FN in ${{ steps.lambdas.outputs.fns }}; do
            LG="/aws/lambda/${FN}"
            if aws logs describe-log-groups --log-group-name-prefix "$LG" \
                 --query "logGroups[?logGroupName=='$LG'].logGroupName" --output text \
                 | grep -q "$LG"; then
              aws logs delete-log-group --log-group-name "$LG"
              echo "Borrado: $LG"
            fi
          done

      - name: Verificacion post-operacion
        if: ${{ always() }}
        run: |
          echo "=== EC2 con tag Project=ml-training ==="
          aws ec2 describe-instances \
            --filters "Name=tag:Project,Values=ml-training" \
                      "Name=instance-state-name,Values=running,pending,stopping,stopped" \
            --query 'Reservations[].Instances[].InstanceId' --output text || true
          echo ""
          echo "=== RDS ==="
          aws rds describe-db-instances \
            --query "DBInstances[?contains(DBInstanceIdentifier,'ml-training')].DBInstanceIdentifier" \
            --output text || true
          echo ""
          echo "=== Fargate services ==="
          aws ecs list-services --cluster ml-training-cluster \
            --query 'serviceArns' --output text 2>/dev/null || echo "(cluster destruido)"
          echo ""
          echo "=== ALB ==="
          aws elbv2 describe-load-balancers \
            --query "LoadBalancers[?contains(LoadBalancerName,'ml-training')].LoadBalancerName" \
            --output text || true
          echo ""
          echo "=== ECR ==="
          aws ecr describe-repositories \
            --query "repositories[?contains(repositoryName,'ml-training')].repositoryName" \
            --output text 2>/dev/null || echo "(sin repos)"
          echo ""
          echo "=== S3 buckets ==="
          aws s3 ls | grep ml-training || echo "(sin buckets)"
          echo ""
          echo "=== OIDC provider ==="
          aws iam list-open-id-connect-providers \
            --query "OpenIDConnectProviderList[?contains(Arn, 'token.actions.githubusercontent.com')].Arn" \
            --output text || echo "(sin OIDC provider)"
```

> **Errores tipicos del destroy**:
>
> | Sintoma | Causa | Solucion |
> |---|---|---|
> | `BucketNotEmpty` | Bucket S3 con versioning + objetos no vaciados | `task destroy` ya purga con `--all-versions`. Si persiste, re-correr. |
> | `RepositoryHasImages` (ECR) | ECR repo con imagenes y `force_delete=false` | `task destroy` ya borra antes. Verificar `force_delete=true` en `module.storage`. |
> | `DependencyViolation: Network interface in use` | Lambdas con ENIs activos (AWS los libera lento) | Esperar 15 min y re-correr. |
> | Workflow status=skipped sin razon | `confirmar` no matcheo exacto | Texto debe ser `DESTRUIR-ML-TRAINING` (case-sensitive, sin espacios). |

> **Checkpoint**: probar la salvaguarda textual sin destruir nada:
> ```bash
> # Texto incorrecto -> debe skippear
> gh workflow run destroy.yml -f confirmar=destruir -f modo=TEAR-DOWN
> gh run list --workflow=destroy.yml --limit 1   # esperado: skipped
> ```
> NUNCA pruebes DESTROY o NUKE la primera vez salvo que ya hayas terminado el proyecto.


</details>
