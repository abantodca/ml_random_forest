# Auditoría de integración del proyecto — 2026-09-07

**Conclusión: existe integración funcional entre componentes, pero no una integración completa acreditada de extremo a extremo.** La inferencia API reproduce los pipelines locales y la UI compila y pasa sus pruebas. Persisten desconexiones en datos, seguimiento, ciclo de vida del modelo y trazabilidad. El entorno actual tampoco tiene API/UI en ejecución ni modelos registrados en el MLflow local consultado.

Esta auditoría revisa los límites entre entrenamiento, artefactos, registro, serving, contratos HTTP, persistencia y UI. Complementa la auditoría de `src/` y la validación del balance; no vuelve a demostrar la precisión del modelo ni certifica cada rama de todos los archivos del repositorio. No se modificó código funcional ni se promovieron modelos durante esta auditoría.

## 1. Qué se comprobó

| Recorrido | Evidencia | Resultado y alcance |
|---|---|---|
| Entrenamiento XGBoost con balance | Validación previa: 4.134 predicciones idénticas al experimento aceptado; LightGBM idéntico a referencia | Integrado en nuevos fits; no implica despliegue del modelo |
| Composición y contratos Python | Suite en Docker | 268 pruebas aprobadas |
| UI estática | Node 22 en Docker: lint, typecheck, tests, build | Pasaron; 14 pruebas de contratos; advertencia de tamaño del chunk Plotly |
| Navegador | Chromium/Playwright en Docker | Seis rutas, cuatro anchos, teclado, bandas/ausencia, estado vacío y fallo parcial; cero errores JS |
| API → pipeline local | Endpoints FastAPI mediante TestClient y pipelines v3 guardados de LGB/XGB | HTTP 200 individual y lote; predicciones coinciden con `model.predict`; conversión por horas correcta |
| Catálogos API frente a POP | DataFrame real de 9.990 filas y solicitud HTTP | 27 filas con formato rechazado; ver H2 |
| Seguimiento y edición UI | Funciones TypeScript reales, respuestas de prueba controladas | Reproducidas selección dependiente del orden y omisión de valores borrados |
| Registry local | Consulta HTTP de lectura a MLflow | Respuesta `{}`: sin modelos registrados en esa instancia |
| Servicios locales iniciales | `docker ps` | Solo PostgreSQL y MLflow levantados; API/UI ausentes |

**Límites de las pruebas:** el navegador usa respuestas API simuladas; sus fixtures incluyen `NORTE`, `SUR` y `FRESCO`, que no corresponden al catálogo real actual. Por tanto, pasar esa suite no demuestra compatibilidad con la API real. TestClient usa pipelines reales inyectados en caché, desactiva el acceso al drift remoto y no ejecuta el lifespan con PostgreSQL. Los artefactos utilizados son v3 anteriores al balance, útiles para comprobar compatibilidad de serving; no son un modelo balanceado publicado. No se ejercitó un flujo real navegador → nginx → API → Registry/S3 → PostgreSQL. La imagen de checks requirió añadir `python-multipart` al directorio temporal; el Dockerfile de la API declara `fastapi[standard]`, por lo que no se contabiliza como defecto de sus dependencias.

## 2. Hallazgos prioritarios

### H1 · Alta: Seguimiento elige arbitrariamente una observación real entre varias

**Evidencia:** [trackingService.ts](../ui-react/src/services/trackingService.ts), `buildAccuracy`, línea 168: `new Map(history.map(...))` usa como clave fundo, formato y fecha. Cada observación con la misma clave sobrescribe la anterior. Después compara ese valor con un único pronóstico seleccionado por clave. [historical_observation.py](../api/app/models/historical_observation.py) permite múltiples filas por esa clave; es un índice, no una restricción de unicidad.

En POP, **1.740 claves diarias repetidas reúnen 9.028 de las 9.990 filas**. Son múltiples observaciones por día/grupo, no necesariamente duplicados erróneos. Esta medición corresponde al dataset de entrenamiento, no a un conteo de la base PostgreSQL actual.

**Reproducción:** una predicción 10 y dos observaciones reales 8/12 producen error porcentual 16,67 % en un orden y 25 % al invertir el orden. Las funciones reales de la UI confirmaron el cambio. Si esos registros se importan al seguimiento, puede cambiar el resultado sin que cambie el conjunto de observaciones.

**Corrección propuesta:** definir la unidad de evaluación. Si es una operación concreta, persistir y emparejar un identificador de operación/lote; si es productividad agregada diaria, definir la agregación con denominadores de exposición adecuados. No borrar observaciones distintas ni promediar KG/JR_H automáticamente sin justificar el estimando. Ante ambigüedad, marcar el grupo y excluirlo del indicador hasta resolverlo. Añadir prueba de invariancia ante reordenamiento.

### H2 · Alta: un formato presente en entrenamiento no puede llegar al modelo por API

**Evidencia:** [catalogs.py](../api/app/core/catalogs.py), `Formato`, línea 23; [forecast.py](../api/app/schemas/forecast.py), validador de formato. POP contiene **27 filas `CLAMSHELL 6 OZ`**, valor ausente del enum. Una solicitud a `/api/forecasts/POP/predict` con ese formato devolvió **422**. La UI obtiene su catálogo de esa misma API, por lo que tampoco lo ofrece.

**Corrección propuesta:** compartir un catálogo canónico de formatos entre carga de datos y API y admitir explícitamente `CLAMSHELL 6 OZ` si sigue siendo una presentación válida. Conservar su identidad; no convertirlo en `OTROS` solo para superar la validación. Verificar automáticamente que los formatos/fundos del dataset admitido están representados en el contrato de serving.

### H3 · Alta: retirar la aprobación no invalida el modelo en memoria

**Evidencia:** [mlflow_service.py](../api/app/services/mlflow_service.py), `_get_or_load` línea 332 y `_reload_single_variety` línea 490. Si ya existe caché, `_get_or_load` la devuelve sin resolver de nuevo el alias. Si durante reload no hay versión aprobada, se informa `failed`, pero no se elimina el modelo cargado. Si desaparece el registered model, el recorrido de reload por modelos disponibles tampoco elimina necesariamente su caché.

**Reproducción controlada:** modelo previamente cargado, resolución de versión aprobada devuelve `None`; reload devuelve `failed` y la siguiente inferencia sigue obteniendo el mismo objeto.

**Corrección propuesta:** distinguir una revocación confirmada de una caída transitoria de MLflow. Ante ausencia confirmada de aprobación, invalidar modelo, versión, información, dashboard y drift de manera coordinada; responder modelo no disponible. Definir explícitamente la política durante una caída de red. Añadir pruebas de revocación, eliminación y recarga concurrente.

### H4 · Alta: predicción y diagnóstico pueden corresponder a versiones distintas

**Evidencia:** [mlflow_service.py](../api/app/services/mlflow_service.py), `_get_or_load`, usa el modelo cargado hasta reload. [drift_service.py](../api/app/services/drift_service.py), `_get_baseline` línea 151, consulta el alias vigente y carga de forma independiente esa versión. `get_winner_dashboard_html` también consulta el alias vigente. Tras mover el alias y antes de recargar, la predicción puede provenir de v1 y el drift/reporte de v2.

Es una condición identificada por lectura del código; no se cambió un alias real para reproducirla. Las pruebas de inferencia del audit desactivan drift remoto y no cubren esta carrera.

**Corrección propuesta:** resolver una identidad inmutable de modelo para cada solicitud y compartirla con predicción, bandas, drift y metadatos. Diferenciar en la UI «versión aprobada» de «versión cargada» si se conservan ambas. La recarga debe sustituir el conjunto de manera coherente.

### H5 · Alta: las predicciones persistidas carecen de linaje del modelo

**Evidencia:** [forecast.py](../api/app/models/forecast.py), columnas de `Forecast`; [forecast_service.py](../api/app/services/forecast_service.py), `create_one`/`create_batch`; [forecast.py](../api/app/crud/forecast.py), persistencia. Se guardan inputs, resultado y fechas, pero **no model name/version, run_id ni identificador del artefacto**. La UI reconoce esta ausencia en su vista de trazabilidad.

**Consecuencia:** tras adoptar el balance, no se puede determinar de forma fiable qué registros produjo la receta anterior y cuáles la nueva. Una edición que recalcula también reemplaza la salida sin conservar la identidad anterior.

**Corrección propuesta:** devolver la identidad del mismo modelo usado para inferir y persistirla con cada emisión/revisión. Añadir migración compatible y conservar `null/desconocido` en históricos sin evidencia; no asignarles retrospectivamente el campeón actual.

### H6 · Media: las bandas y su significado se pierden entre respuesta, historial y UI

**Evidencia:** [forecast_service.py](../api/app/services/forecast_service.py), `_attach_uncertainty`, añade límites al objeto de respuesta después de persistir. El ORM no tiene columnas para esos límites. [forecasts.py](../api/app/routers/forecasts.py), GET por ID línea 178, reconstruye la respuesta únicamente desde el ORM. Por tanto, guardar y después consultar el mismo registro pierde sus bandas.

Además, la API devuelve `uncertainty_method` y `uncertainty_scope`, pero [models.ts](../ui-react/src/schemas/models.ts), `parseForecast`/`parsePrediction`, los descarta. [ResultsSection.tsx](../ui-react/src/components/forecast/ResultsSection.tsx), línea 32, indica que el método no está disponible aunque la respuesta actual sí lo incluye. La reproducción con la respuesta real de TestClient confirmó la pérdida en el parser. No debe confundirse el semiancho legacy `kghora_std` con una desviación estándar.

**Corrección propuesta:** persistir límites y procedencia de la banda junto con la emisión; exponer y conservar método/alcance en los tipos UI. Los registros antiguos deben seguir mostrando «no disponible», sin recalcular con otro modelo.

### H7 · Media: “modelos disponibles” significa registrados, no aprobados para predecir

**Evidencia:** [mlflow_service.py](../api/app/services/mlflow_service.py), `get_available_models` línea 124, lista nombres por prefijo sin comprobar alias `champion`/`production`. La carga sí exige un alias aprobado. Un modelo con versiones únicamente `pending` puede aparecer en `/varieties/available` y contarse como disponible, aunque no pueda predecir.

**Corrección propuesta:** separar registrados, aprobados y cargados. Las opciones disponibles para pronosticar deben corresponder a modelos servibles. El estado general de health hoy depende de conexión a DB/MLflow, no de la existencia de un modelo; conviene diferenciar salud del proceso y disponibilidad de predicción, sin convertir toda instancia vacía en un error de liveness.

### H8 · Media: la edición UI no puede borrar valores opcionales

**Evidencia:** [EditForecastForm.tsx](../ui-react/src/components/forecast/EditForecastForm.tsx), línea 57, reutiliza [payloadBuilder.ts](../ui-react/src/services/payloadBuilder.ts), línea 32, para PATCH. El builder omite `%INDUS`, `P/BAYA`, horas y external ID cuando se vacían. La API usa `exclude_unset=True`: campo ausente significa conservar el valor anterior.

**Reproducción:** el builder real, al recibir campos opcionales `null` y external ID vacío, no los incluye en el payload. La API permite `null` para esos campos opcionales, pero `ApiPayload` de la UI solo admite `string | number`.

**Corrección propuesta:** construir PATCH con distinción explícita entre «sin cambio» y «borrar»; permitir `null` donde el schema lo admite. No enviar `null` a campos obligatorios. Probar guardar, borrar y volver a consultar.

### H9 · Media: el diagnóstico de entrenamiento por fundo no llega a un contrato UI

**Evidencia:** [single_run.py](../src/orchestration/single_run.py), línea 157, guarda `diagnostics/groups_oof.json`. [mlflow_service.py](../api/app/services/mlflow_service.py), `get_latest_version_info`, expone seis métricas agregadas y parámetros; no transporta ese diagnóstico. [ModelsPage.tsx](../ui-react/src/pages/ModelsPage.tsx) remite al reporte y declara que faltan ventanas, folds y trazabilidad tipada.

**Consecuencia:** la vista de modelos no permite seguir directamente el compromiso aceptado de LN frente a C6 ni conocer por campos tipados la receta de balance. Seguimiento usa otra población y no sustituye el diagnóstico OOF del entrenamiento. Los gates existentes son globales/temporales: no equivalen a una garantía de no regresión en cada fundo.

**Corrección propuesta:** exponer un contrato versionado de evaluación por modelo/año/fundo/formato, con soporte y definición de cada métrica, además de su run. Si se añade MAPE de negocio, calcularlo con sus denominadores y filtros correctos; el JSON actual de grupos contiene MAE, RMSE y sesgo horarios. Mantener separado el resultado OOF de las métricas operativas del seguimiento.

### H10 · Media: una respuesta incompleta puede convertirse en una predicción cero en la UI

**Evidencia:** [primitives.ts](../ui-react/src/schemas/primitives.ts), `asNumber` línea 3, usa cero como fallback. `parsePrediction`/`parseForecast` lo aplican a la salida principal. El cliente HTTP verifica que haya un objeto JSON, no que cumpla el schema de predicción.

**Reproducción:** `parsePrediction({}, 'POP', payload)` produce `kghora=0` en vez de rechazar la respuesta. Esto puede ocultar una incompatibilidad de contrato aunque la API normal valide correctamente sus propias respuestas.

**Corrección propuesta:** validar de forma estricta los campos obligatorios de predicciones y registros, y reservar coerciones tolerantes para metadatos opcionales. Un dato ausente debe mostrarse como error/no disponible, no como producción cero.

## 3. Elementos que sí están conectados correctamente

- `FeaturePipeline` de la API construye las nueve columnas raw; no duplica entrenamiento ni recalcula lags con observaciones nuevas de PostgreSQL. El historial de lags viaja en el artefacto.
- `api/Dockerfile` copia el mismo `src/` que usa el entrenamiento. No necesita volver a aplicar el balance en `predict`: los pesos afectan al fit de XGBoost, no son una corrección posterior de la API/UI.
- El frontend usa `/api` por defecto y sus endpoints coinciden con las rutas FastAPI revisadas; Vite y nginx contemplan el proxy correspondiente. No se ejecutó un despliegue AWS/ALB.
- Payloads individuales y de lote tienen los alias esperados, y `KGJN_PRED = KGHORA_PRED × HORAS_EFECTIVAS` coincide en el ensayo de API.
- Las salidas inválidas del modelo se validan antes de persistir. Los PATCH que cambian features recalculan la predicción; cambios administrativos no deberían hacerlo.
- Smoke no registra ni promueve modelos; las versiones pendientes no mueven por sí solas el alias de serving.
- La UI muestra explícitamente límites de sus métricas y la ausencia de intervalos, contempla error/vacío y no dispara una re-predicción automática al abrir Seguimiento.

## 4. Orden recomendado para cerrar la integración

1. Definir la unidad de observación de Seguimiento y resolver H1; no interpretar sus métricas por fundo como fiables mientras haya emparejamientos ambiguos.
2. Corregir el catálogo H2 y la coherencia/revocación de versiones H3–H4.
3. Incorporar linaje y bandas persistidas H5–H6, con migración compatible de PostgreSQL.
4. Corregir disponibilidad, PATCH y validación de contratos H7–H8–H10.
5. Exponer diagnóstico por grupo H9 con el compromiso de balance ya aceptado.
6. Ejecutar un smoke completo con navegador y API reales, PostgreSQL aislado de prueba y un artefacto autorizado en Registry/S3: emitir → guardar → consultar → editar → revisar modelo/banda → recargar/revocar. Los mocks no deben sustituir ese recorrido.

La ausencia actual de modelos aprobados es coherente con no haber promovido los experimentos; no se debe eliminar ese control solo para que el smoke aparezca verde.

## 5. Evidencia local

Directorio temporal `/tmp/full-integration-audit/`:

- `python-tests.log`: 268 pruebas.
- `ui-checks.log`: lint, tipos, 14 pruebas y build.
- `browser.log`, `browser/checks.json`, capturas PNG: seis rutas y cuatro tamaños; API simulada.
- `api_audit.py`, `api-audit.json`, `api-audit.log`, `openapi.json`: endpoints reales con modelos locales, formato 422, estado de caché y columnas de persistencia.
- `frontend-audit.ts`, `frontend-audit.json`: emparejamiento dependiente del orden, campos borrados omitidos, metadatos de incertidumbre descartados y predicción vacía convertida en cero.

Los temporales pueden eliminarse al reiniciar. Este informe conserva los hallazgos y resultados principales. No se afirmaron pruebas de persistencia real, publicación del modelo balanceado ni una auditoría de infraestructura AWS desplegada.

## 6. Correcciones aplicadas y validación local

Los apartados anteriores describen el estado **antes** de las correcciones. Se aplicaron:

| Hallazgo | Corrección |
| --- | --- |
| H1 | Seguimiento excluye y cuenta claves con varias observaciones reales; el orden de carga deja de decidir el resultado. No se promedian cosechas distintas. |
| H2 | El catálogo API admite `CLAMSHELL 6 OZ`, compartido con la UI. |
| H3 | Cada petición confirma una versión aprobada. La revocación invalida la caché; una caída del registro bloquea la inferencia. |
| H4 | Predicción, incertidumbre y drift usan una misma instantánea del modelo y run. |
| H5 | Se persisten nombre, versión y run; las ediciones guardan la emisión anterior en `forecast_revisions`. |
| H6 | Bandas, método y alcance se persisten y se muestran al consultar el historial. Los registros antiguos conservan NULL. |
| H7 | La lista disponible exige aprobación; la UI distingue aprobación y carga en memoria. |
| H8 | El PATCH transmite NULL al vaciar campos opcionales, sin confundirlo con omisión. |
| H9 | La API y la UI exponen `diagnostics/groups_oof.json` del run aprobado, con unidad, soporte y política de pesos. |
| H10 | Una predicción ausente, no numérica o no finita falla la validación de UI; ya no se convierte en cero. |

El smoke de red real pasó mediante nginx → API → PostgreSQL y MLflow Registry → S3.
Incluyó crear, consultar, editar, borrar opcionales, consultar revisiones, predecir por lote,
leer diagnósticos y revocar/restaurar un modelo cargado. El artefacto autorizado se registró
exclusivamente como `integration-local-POP` versión 1, run
`037437d473a14466a8dce8cfae862cb4`, en el bucket `ml-training-local-artifacts-0749415`.
La base aislada es `integration_forecasts`. No se promovieron modelos de producción.

Validación de código: 274 pruebas Python, mypy (138 archivos), lint; 16 pruebas UI,
lint, TypeScript y build. Evidencia temporal: `/tmp/integration-complete/`.
El build avisa del tamaño del bundle de Plotly; no bloquea la compilación.

H1 evita métricas falsas, pero no recupera emparejamientos sin un identificador de cosecha
compartido. Aprobar un modelo de prueba local no demuestra calidad predictiva ni elimina
las regresiones por segmento. Consulte también la validación local adjunta.
