# ADR-010 — Suite de contratos obligatoria en el repositorio

**Estado:** accepted  
**Fecha:** 2026-08-17  
**Supersede:** [ADR-008](ADR-008-ci-sin-tests-todavia.md)

## Contexto

Lint y un smoke end-to-end prueban el camino feliz, pero no protegen decisiones silenciosas del
sistema: orden del selector de campeón, serialización del pipeline, lineage ni coherencia de
configuración. La auditoría de readiness determinó que aceptar releases sin tests contradice el
objetivo de una guía profesional.

## Decisión

- `tests/` es código de primera clase y no se retira para simplificar mantenimiento.
- `task test` debe fallar si pytest falla o no recolecta pruebas.
- `task check` ejecuta lint, mypy y tests antes del smoke.
- CI y branch protection productivos deben exigir un context `test` real.
- La cobertura crece por riesgo, no por un porcentaje arbitrario.

La suite mínima protege:

1. SHA-256 completo y metadata S3 del dataset;
2. namespace de métricas alineado con `PROJECT`;
3. lex-order del selector de campeón;
4. roundtrip serializado de `LagFeatureTransformer` sin depender de flags runtime;
5. dependencias de serialización idénticas entre trainer y API;
6. guards de registro para smoke, ex-ante y evidencia temporal insuficiente.
7. invariancia fila-sola frente a batch en lags de inferencia;
8. MAPE no finito y gap fail-closed;
9. identidad algebraica `KG/JR_H = KG/JR / H-EF`;
10. fingerprint de Optuna sensible al target.

## Consecuencias

Los cambios estructurales reciben feedback rápido y reproducible. A cambio, fixtures y pruebas se
mantienen junto con los contratos. Un smoke sigue siendo obligatorio: la suite unitaria no prueba
Docker, MLflow, AWS ni permisos reales.

## Criterio de ampliación

Antes de producción se agregan los contratos pendientes de la Parte 10 de
[`02-produccion-aws.md`](../02-produccion-aws.md) y R-05 de
[`05-readiness-produccion.md`](../05-readiness-produccion.md): schema Excel, anti-leakage temporal,
API/model signature, promoción, restore e integración.
