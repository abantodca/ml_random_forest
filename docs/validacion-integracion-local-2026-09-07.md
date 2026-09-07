# Validación de integración local — 2026-09-07

Se corrigieron los diez hallazgos de la [auditoría de integración](auditoria-integracion-2026-09-07.md).
La integración local funcionó con servicios reales; no se desplegó ni promovió ningún modelo de producción.

## Entorno comprobado

- UI/nginx: http://localhost:3000, contenedor `integration-local-ui`.
- API: http://localhost:8000/docs, contenedor `integration-local-api`.
- MLflow: http://localhost:5000, servicio local existente.
- PostgreSQL: base aislada `integration_forecasts`.
- Registro: `integration-local-POP`, versión 1, run `037437d473a14466a8dce8cfae862cb4`.
- Artefactos: `s3://ml-training-local-artifacts-0749415/artifacts`, paquete autorizado de 16.066.311 bytes.

El artefacto de prueba es XGBoost POP con el balance por fundo aceptado. Su entrenamiento
incluye historial cerrado; no es una nueva validación de rendimiento. Se preparó sin red y se
subió después de autorización explícita del paquete y bucket. El alias `champion` existe solo
en el nombre de prueba; la API aislada usa `EXPERIMENT_PREFIX=integration-local-`.
No se modificó el prefijo normal de modelos.

## Resultados

| Verificación | Resultado |
| --- | --- |
| Python | 274 pruebas aprobadas; mypy sobre 138 archivos y lint aprobados |
| UI | 16 pruebas aprobadas; lint, TypeScript y build aprobados |
| Carga de artefacto | API descargó el modelo mediante MLflow y S3; una versión cargada, cero fallos |
| Persistencia real | Crear, leer, editar features, vaciar opcionales y consultar dos revisiones anteriores |
| Bandas y linaje | Nombre/versión/run y bandas conservados en GET individual y por lote |
| Diagnósticos | Artefacto OOF del run aprobado accesible por API y visible en UI |
| Revocación | Modelo previamente cargado dejó de predecir (503) y desapareció de disponibles; restaurar alias recuperó servicio (200) |
| Chromium real | Seis rutas sin errores JS/HTTP; guardado de predicción con banda y consulta del diagnóstico OOF |
| Diff | `git diff --check` sin errores |

Las pruebas HTTP de persistencia se ejecutaron primero con el modelo desde disco y después
con la API en ejecución, atravesando nginx, Registry y S3. El navegador final **no interceptó
ni simuló respuestas de la API**. Los casos de contratos ambiguos, respuestas inválidas y
PATCH se cubrieron además con pruebas automatizadas. La revocación se restauró al finalizar.

## Límites y continuidad

- Seguimiento excluye y cuenta claves con más de una observación real. Se necesita una clave
  compartida de cosecha para recuperar esos emparejamientos; no se inventó una agregación.
- Los registros antiguos conservan NULL en bandas/linaje. La migración es aditiva; no recupera
  metadatos que nunca se guardaron. Las revisiones comienzan con las nuevas ediciones.
- El artefacto OOF conserva MAE/RMSE/sesgo y soporte: no equivale al MAPE operativo.
- El build conserva una advertencia de tamaño de Plotly. Compila correctamente.
- Esta prueba no certifica calidad predictiva, seguridad de un despliegue público ni infraestructura
  de producción. Tampoco representa un ensayo con datos de todas las variedades.
- Los contenedores de comprobación usan la imagen local `ml-tuning-checks:local`; no se validó
  un despliegue binario de producción. `requirements-dev.txt` incluye las dependencias de API.

Los servicios locales quedan disponibles en las direcciones anteriores. La configuración y
artefactos de prueba están en `/tmp/integration-complete/`; son temporales y no sustituyen
la automatización reproducible de [la guía local](01-local.md). La base de prueba contiene
las predicciones creadas por el smoke, separadas de las bases habituales.

Evidencia: `payload-manifest.json`, `upload-fixture.log`, `fixture.json`,
`persistence-smoke.json`, `network-smoke.json`, `revocation-smoke.json`,
`browser-real.json`, capturas PNG, `python-checks.log` y `ui-final.log` en ese directorio.
El archivo `api.env` contiene configuración sensible; no debe publicarse.
