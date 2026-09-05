> **Actualización metodológica:** se comparó la guía de producción con DataOps y se
> corrigieron el Taskfile incremental, orden de helpers/contexto, acciones de pegado y
> separación entre smoke, candidato y serving. La matriz y los controles técnicos pendientes
> están dentro de `docs/02-produccion-aws.md`. No materializar sus bloques en el proyecto.

> **Alcance vigente — 2026-09-05:** el usuario exige una única guía de producción
> incremental de copy-paste. Se retiraron `infra/`, `tasks/`, `.github/`, `Taskfile.aws.yml`
> y los scripts y pruebas exclusivos de esa implementación. Su fuente se conserva en
> `docs/02-produccion-aws.md`. No volver a materializarlos al auditar o corregir documentación.
> Las menciones siguientes a infraestructura implementada son históricas y ya no describen
> el checkout. Se preservaron los cambios independientes del modelo, API y UI.

> Actualización: se implementaron las correcciones de [la remediación](08-remediacion-auditoria.md).
> Los estados anteriores se conservan como historial; no acreditan aceptación en AWS.

# Punto de reanudación de la sesión

## Reanudación del 2026-09-05

Se recuperó el registro de la sesión del 2026-09-04, interrumpida a las 17:23
(America/Bogota). El pedido vigente era corregir los 16 hallazgos de la auditoría
sin romper el comportamiento existente. Ya estaban materializados los cambios
descritos en [08-remediacion-auditoria.md](08-remediacion-auditoria.md).

El último fallo registrado era `terraform test`: el fixture usaba
`apply_policy_json` y `plan_policy_json`, pero el módulo raíz requiere
`cicd_apply_policy_json` y `cicd_plan_policy_json`. Se corrigieron los nombres
conservando las políticas de prueba Deny y las restricciones reales de CI.
Los cuatro perfiles ahora pasan, y `infra:validate-offline`, usado por CI,
incluye esta suite con AWS simulado.

Se añadieron cuatro casos de compatibilidad de incertidumbre: predicción legacy
sin metadata, metadata antigua sin banda, calibración temporal hasta serving
con ajuste cold-start, y rechazo de calibración no temporal. También se corrigió
el docstring que aún describía el fallback legacy retirado.

Validación de esta reanudación:

```text
PATH="$PWD/.venv/bin:$PATH" task check     OK: Ruff, mypy (131 archivos), 181 tests
terraform fmt -check -recursive infra     OK
terraform -chdir=infra/envs/prod validate  OK
terraform -chdir=infra/envs/prod test      OK: 4 perfiles, AWS simulado
python -m scripts.check_guide_contracts   OK (Python del entorno .venv)
task --dry infra:validate-offline         OK (Taskfile.aws.yml)
git diff --check                         OK
```

Terraform necesitó ejecutarse fuera del sandbox para iniciar sus proveedores.
Los 14 warnings de pytest son deprecaciones de Pyparsing en Matplotlib.
Se conservaron los cambios sin commit; no se ejecutaron despliegues, entrenamiento,
promociones ni cambios de datos remotos. Docker build y aceptación en AWS real
siguen sin comprobarse en esta reanudación. Los criterios externos pendientes
están en la remediación; estas pruebas locales no acreditan producción.

## Historial del 2026-08-19

El estado siguiente es histórico: la infraestructura se materializó posteriormente
el 2026-09-04. Para retomar, usar primero la sección del 2026-09-05 y la remediación.

**Fecha:** 2026-08-19  
**Objetivo:** auditar y profesionalizar `docs/` y todos los componentes no relacionados con la
implementación de infraestructura productiva. El owner implementará esa infraestructura.

## Estado alcanzado

- Auditoría DevOps/MLOps completa registrada en
  [`05-readiness-produccion.md`](05-readiness-produccion.md), con 26 hallazgos, severidad,
  responsable y criterio de cierre.
- Todos los cambios no infra acordados están implementados.
- No se creó, modificó ni aplicó infraestructura AWS productiva.
- ADR-010 hace obligatoria la suite de contratos y supersede ADR-008.
- Lineage implementado: SHA-256 completo, commit completo, seed, metadata S3 y `run_key`.
- Descarga S3 fija la versión observada cuando el bucket está versionado.
- Dependencias runtime fijadas y stack de serialización trainer/API alineado.
- Namespace CloudWatch deriva de `PROJECT` o de un override explícito.
- Guías, README, arquitectura y ADRs fueron reconciliados con el estado real.
- Fase I de forecasting/MLOps cerrada en código: outer temporal nested por
  default, promoción fail-closed, lags batch-invariant, fingerprint completo,
  validación algebraica del target y serving exclusivo por alias aprobado.
- Los runs candidatos se retienen por default y las bandas de incertidumbre se
  publican únicamente con calibración OOF temporal nested.

## Última validación

```text
ruff check src tests api/app      OK
pytest -q                          OK: 35 tests
mypy src api/app                   OK: 128 archivos, 0 errores
smoke temporal POP (900 filas)     OK: 2 folds, 360 OOF, ensemble K=5
uv lock --check --offline         OK: 151 paquetes
git diff --check                  OK
enlaces Markdown locales          OK
extracción Terraform de la guía   OK: 51 archivos
terraform fmt -check -recursive   OK
```

Docker build no se ejecutó; no había servicios Compose activos. El smoke se
ejecutó directamente sobre el pipeline, sin registrar ni promover modelos.

## Pendientes deliberados del owner

Todos están marcados `PENDIENTE-OWNER-INFRA` o `PARCIAL` en la matriz R-01…R-26. Los primeros a
resolver son:

1. corregir el plan default de `consumer_iam`/OIDC;
2. materializar y versionar IaC, tasks AWS y workflows;
3. implementar TLS, DNS, autenticación y exposición cerrada;
4. separar identidades de PostgreSQL e IAM de CI/CD;
5. ECR immutable y despliegue por digest;
6. observabilidad persistente y teardown seguro;
7. release gate real, restore probado y evidencia por release.

## Cómo retomar

Abrir este mismo repositorio y pedir:

> Continuar desde `docs/SESSION_HANDOFF.md`. Revisar primero `git status` y
> `docs/05-readiness-produccion.md`; preservar todos los cambios existentes y no aplicar
> infraestructura productiva sin mi instrucción explícita.

Antes de cualquier trabajo nuevo, ejecutar `task check` y verificar que los cambios sin commit
siguen presentes.

## Auditoría src e imputación — 2026-09-05

- Informe: `docs/11-auditoria-src-2026-09-05.md`; inventario y evidencia en `docs/auditoria-src-2026-09-05/`.
- Correcciones defensivas de datos/imputación, aislamiento de preprocesadores, Optuna, CV, métricas/calibración, exportación y persistencia sin overwrite. Warm-start usa alias servido.
- `task check`: 209 pruebas, Ruff aprobado, mypy 132 archivos. No se cambiaron modelos/datos/reportes existentes (50 SHA-256 verificados).
- LGB v7/XGB v1 conservan exactamente sus 9.990 predicciones POP. Fit aislado anterior/corregido, train 2022–2023/test 2024, idéntico para ambos backends.
- Extra Trees imputando P/BAYA mejora reconstrucción 30,63%, pero en ablación temporal K=5 MAPE negocio 27,90917→27,45334 y R² 0,656278→0,655111. Candidato disponible, NO activado ni promovido: no mejora conjuntamente las métricas.
- Scripts reproducibles: `scripts/audit_imputation.py` y `scripts/audit_berry_reconstruction.py`, salidas nuevas en `/tmp`, sin MLflow. Parámetros históricos fijos: diagnóstico post-tuning, no validación nested independiente.
- El workspace ya tenía cambios anteriores; comparación de esta auditoría contra snapshot `/tmp/src-audit-2026-09-05/`, no contra HEAD. No revertir cambios previos.

## Auditoría de diseño del modelo — 2026-09-05

- Informe por fase: [12-auditoria-diseno-modelo-2026-09-05.md](12-auditoria-diseno-modelo-2026-09-05.md); evidencia en `docs/auditoria-diseno-modelo-2026-09-05/`.
- EDA temporal corregido a meses calendario y huecos explícitos; selección de campeón filtra elegibilidad antes del ranking; tuning registra dimensiones y proximidad al límite de estimadores.
- Comparación temporal con 20 trials completos por ventana, dos folds interiores y ensemble K=5: LGB sin lags/grilla estable mejora MAPE 28,7638→24,2805%, MAE 9,1423→7,2907 KG/JR y R² 0,6389→0,7755. Grilla diagnóstica y XGB no superan ese candidato globalmente.
- Hiperparámetros nested, pero familias elegidas después de explorar los mismos datos: falta evaluación con etiquetas independientes para confirmar la selección. En 2026 parcial el R² baja ligeramente. No comparar con el 16,53% histórico de otro protocolo.
- `ENABLE_LAG_FEATURES=0` habilita el candidato; default sigue activo. `SEARCH_SPACE_PROFILE=diagnostic` es optativo y su registro está bloqueado. No se promovió ni reemplazó el modelo servido.
- `task check`: 222 pruebas, Ruff y mypy 132 archivos aprobados. Predicciones exactas preservadas para ambos backends: 9.990 de artefactos existentes y 2.592 del fit de control. 50 archivos protegidos sin cambios.
- Scripts locales: `scripts/audit_feature_families.py`, `scripts/audit_nested_design.py`. Snapshot previo de esta fase: `/tmp/model-design-audit-2026-09-05/src` y `tests`.

## Limpieza final posterior a las auditorías — 2026-09-05

- Retirados `berry_weight.py`, `audit_imputation.py`, `audit_berry_reconstruction.py` y grilla diagnóstica. Las menciones anteriores describen el estado histórico; los resultados JSON se conservan.
- Se mantienen las correcciones, la grilla estable, los scripts de comparación de familias y el código requerido por los modelos serializados.
- `VarietyConfig.enable_lag_features` permite decidir lags por variedad sin afectar otras; precedencia override > entorno > default. Ningún override nuevo activado. No extrapolar mejoras de POP a otras variedades.

Validación de limpieza: 218 pruebas aprobadas (se retiraron cinco pruebas de experimentos eliminados y se añadió una de aislamiento por variedad), Ruff y mypy 131 archivos aprobados. Predicciones de ambos modelos y fits de control idénticas; 50 archivos protegidos sin cambios. Evidencia: `docs/auditoria-diseno-modelo-2026-09-05/cleanup-validation.json`.
