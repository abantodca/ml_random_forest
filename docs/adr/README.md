# Architecture Decision Records

Decisiones estructurales del sistema, con su contexto y sus consecuencias. Cada una está
referenciada desde el código (`src/config.py`, `champion.py`, `mlflow_registry.py`), desde
`CLAUDE.md` y desde las guías de despliegue.

**Cambiar una decisión ratificada acá implica un ADR nuevo que la supersede, no un parche local.**

## Gobernanza

- **Owner por defecto:** owner técnico del repositorio. Si otra persona/equipo acepta el riesgo,
  debe figurar explícitamente en el ADR.
- **Fecha:** cada ADR nuevo incluye fecha de decisión; las decisiones 001–009 quedaron
  materializadas en la reorganización del 2026-07-20 y su historia previa se consulta con
  `git log --follow -- <archivo>`.
- **Estados permitidos:** `proposed`, `accepted`, `deprecated`, `superseded` y `rejected`.
- **Supersesión:** nunca se reescribe la decisión histórica como si nunca hubiera existido; el ADR
  nuevo enlaza al anterior y el anterior enlaza al nuevo.
- **Aceptación de riesgo:** debe incluir owner, vencimiento y condición de revisión. No equivale a
  cerrar un control de [`../05-readiness-produccion.md`](../05-readiness-produccion.md).

| # | Decisión | Estado |
|---|---|---|
| [001](ADR-001-mlflow-backend-postgres-s3.md) | El backend de MLflow es siempre Postgres + S3 | accepted |
| [002](ADR-002-campeon-automatico.md) | El sistema elige el campeón; no hay flag para forzar un backend | accepted |
| [003](ADR-003-s3-real-sin-localstack.md) | S3 real también en local; nunca LocalStack | accepted |
| [004](ADR-004-diagnostics-standalone.md) | Diagnostics/EDA/drift son standalone y no bloquean el training | accepted |
| [005](ADR-005-nombres-step-xx-contrato-serializacion.md) | Los nombres `step_XX_verbo/` son un contrato de serialización | accepted † |
| [006](ADR-006-ruteo-alb-por-prefijos.md) | El ALB rutea por prefijos específicos, nunca `/api/*` genérico | accepted † (enmendado 2026-08-11: se retira el servicio `reports`) |
| [007](ADR-007-lags-dentro-del-pipeline.md) | Los lags se computan dentro del sklearn Pipeline | accepted † |
| [008](ADR-008-ci-sin-tests-todavia.md) | CI sin job `test` mientras no exista `tests/` | superseded por ADR-010 |
| [009](ADR-009-rds-secret-fuera-del-modulo.md) | El secreto del RDS vive fuera del módulo que se destruye | accepted |
| [010](ADR-010-suite-contratos-obligatoria.md) | Suite de contratos versionada y requerida por CI | accepted |

† **Número asignado en la reorganización documental de 2026-07-20.** La decisión y su rationale ya
existían y estaban citados en el repo (`CLAUDE.md`, `CONTRIBUTING.md`, `README.md`, comentarios de
código); lo que no existía era el número de ADR. Antes de esta fecha el repo solo mencionaba
ADR-001..004 y ADR-008, y `docs/adr/` no existía — todos los links eran placeholders rotos.

## Documentos citados que ya no están en el árbol

Varias ADR citan como evidencia tres documentos retirados del repo en `c289abd` (el texto
ratificado no se reescribe). Se recuperan desde el historial:

```bash
git show c289abd^:docs/PLAN_REFACTOR_2026-06-12.md          # inventario de la suite de tests P0 (ADR-008)
git show c289abd^:docs/REFACTOR_ARQUITECTURA_2026-06-23.md  # qué se puede mover y qué no (ADR-002/005/008)
git show c289abd^:docs/05-auditoria-ml-2026-08-07.md        # auditoría ML + plan de experimentos
```

## Formato

Cada ADR tiene: **Contexto** (qué problema resolvía, con citas del repo), **Decisión** (qué se
decidió exactamente), **Consecuencias** (qué se gana, qué se pierde, qué queda prohibido),
**Alternativas descartadas** (con el porqué del descarte) y **Dónde vive en el código**.

Las referencias operativas usan archivo + símbolo/sección estable. Los números de línea solo se
admiten en evidencia histórica fijada a un commit, porque cambian con cualquier edición. Donde hubo
que inferir, se marca explícitamente.
