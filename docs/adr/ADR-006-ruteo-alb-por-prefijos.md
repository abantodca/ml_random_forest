# ADR-006 — El ALB rutea por prefijos específicos, nunca `/api/*` genérico

**Estado:** accepted (enmendado el 2026-08-11: se retira el servicio `reports`)

**Número asignado:** 2026-07-20, en la reorganización documental. El rationale ya estaba escrito dos
veces —en prosa y como comentario dentro del HCL— pero sin número de ADR.

## Contexto

Un solo ALB sirve en producción: MLflow (default), la API FastAPI y la UI React —y hasta el
2026-08-11 también un nginx Fargate que servía `/reports/*` y `/artifacts/*` desde S3. La forma
obvia de rutear la API sería una regla `/api/*` → target group de la API.

Eso rompe MLflow, y el motivo está documentado literalmente dos veces. En prosa:

> "**Por que ruteo por prefijos especificos (no `/api/*` a secas)**: MLflow es el default del ALB y
> con `--serve-artifacts` expone `/api/2.0/mlflow-artifacts/*`. Un `/api/*` generico le robaria esa
> ruta y rompe el preview de artifacts del MLflow UI. Por eso listamos solo los prefijos reales del
> FastAPI."

Y como comentario dentro del `aws_lb_listener_rule.api_functional`, para que nadie lo "simplifique"
al editar el Terraform sin leer la guía.

## Decisión

Las listener rules enumeran **los prefijos reales de la API**, nunca un comodín:

| Priority | Patrones | Destino |
|---|---|---|
| 88 | `/api/health*`, `/api/forecasts*`, `/api/varieties*`, `/api/history*` | API FastAPI |
| 89 | `/docs`, `/openapi.json`, `/redoc` | API (Swagger público, showcase) |
| — | `/app/*` | UI React (nginx) |
| default | todo lo demás, incluido `/api/2.0/mlflow-artifacts/*` | **MLflow** |

Regla de orden: *"el ALB evalúa de menor a mayor; las reglas corren antes del default action
(siempre último)"*.

### Enmienda 2026-08-11 — se retira el servicio `reports`

La prioridad 100 (`/reports/*`, `/artifacts/*` → nginx Fargate Spot) **se elimina**, junto con el
módulo Terraform `infra/modules/reports/`, su repo ECR, sus dos IAM roles, su log group y las
imágenes `docker/reports/`. El nginx servía HTML que ya estaba duplicado:

- El reporte gerencial del campeón se loguea como artifact del run
  (`winner_dashboard/Winner_<VARIETY>.html`), lo mismo que `residuals/`, `eda/` y `champion/`.
- La UI ya lo consume por esa vía: `ModelReportPage` → `GET /api/varieties/{v}/dashboard` →
  `MLflowService.get_winner_dashboard_html`, que descarga el artifact del run y lo cachea.
- MLflow, que corre con `--serve-artifacts` en este mismo ALB, ya expone los artifacts de
  cualquier run.

Consecuencia operativa: **no hay ruta pública `/reports/` ni `/artifacts/`** — el check
"`/artifacts` fuera del listener" del hardening (#10) pasa a ser trivialmente cierto y queda como
guarda contra reintroducirla. En local desaparece el servicio nginx del `:8080`; los HTML siguen
escribiéndose en `reports/` y `artifacts/` del repo y se abren con `file://` desde
`reports/index.html`, que el trainer regenera al final de cada variedad.

Complemento — **cambió con la UI React (2026-08-07)**: la UI Streamlit llamaba a la API desde el
servidor por service discovery interno (`http://api.ml-training.local:8000`), así que su tráfico ni
siquiera entraba en este árbol. La React llama desde el **navegador**, siempre a `/api/*` de su
propio origen: en local lo reenvía el nginx del contenedor
(`ui-react/nginx/default.conf.template`, `location /api/` → service discovery), pero **en producción
ese origen es el ALB** y las llamadas caen en la regla 88. Los cuatro prefijos listados cubren toda
la superficie que consume la UI (`client/endpoints.ts`: `/health*`, `/varieties*`, `/forecasts*`,
`/history*`); agregar un router nuevo a la API ahora rompe la UI en prod, no solo a los clientes
externos.

## Consecuencias

**Se gana:**

- El preview de artifacts del MLflow UI funciona. Es la funcionalidad que un `/api/*` genérico rompe
  de forma silenciosa: el UI carga, la lista de runs carga, y solo revienta al abrir un artifact.
- Las rutas expuestas son explícitas y auditables: se ve de un vistazo qué hay publicado.

**Se pierde:**

- **Agregar un router nuevo a la API exige tocar Terraform.** Un `POST /api/reportes` que funcione en
  local va a dar 404 en producción hasta que se agregue el prefijo a la regla 88. Es el costo directo
  de esta decisión y la trampa número uno para quien agrega endpoints.

## Alternativas descartadas

| Alternativa | Por qué no |
|---|---|
| `/api/*` genérico a la API | Roba `/api/2.0/mlflow-artifacts/*` y rompe el preview de artifacts de MLflow |
| Montar la API bajo otro prefijo (`/svc/*`) | Cambiaría el contrato con la UI y con los clientes; además `/docs` y `/openapi.json` seguirían fuera |
| Un ALB por servicio | ~$16/mes cada uno, para un beneficio nulo a esta escala |
| Sacar `--serve-artifacts` de MLflow | Obligaría a que cada cliente tenga credenciales de S3 directas |

## Dónde vive en el código

- `infra/modules/api/` — `aws_lb_listener_rule.api_functional` (priority 88) y la de Swagger (89)
- `infra/modules/ui/` — regla de `/app/*`
- `infra/modules/mlflow/` — default action del listener
- `ui-react/nginx/default.conf.template` — el `location /api/` que proxea al service discovery
  interno; el navegador nunca sale al ALB para hablar con la API
