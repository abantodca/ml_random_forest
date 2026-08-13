# Guía de validación estadística y mejora del modelo

> **Esto es la política de validación: leela antes de interpretar una métrica o promover un modelo.**
> No cambia el flujo ni pide comandos nuevos.
> **La regla que más se viola**: nowcasting y forecast ex-ante son **dos problemas distintos** y sus
> MAPE **no se comparan** (#1).
> **Antes de promover** revisá #6 (criterio de ganador) y #3 (qué métricas se leen juntas).

## 1. Definir qué se predice

- **Nowcasting/interpolación**: al predecir ya se conocen variables del evento
  como `KG/HA` y `%INDUS`. La CV estratificada por `FUNDO+FORMATO` mide este
  caso, pero mezcla años.
- **Forecast ex-ante**: al predecir todavía no se conocen variables del día de
  cosecha. Debe usarse `EXANTE_MODE=1`, lags construidos solo con pasado y CV
  temporal. Es experimental: con el flag activo, `apply_quality_gate` **bloquea el registro** —
  no es un olvido, es deliberado.

**No compares sus MAPE**: responden preguntas distintas y el de nowcasting siempre va a verse mejor.

## 2. Validación recomendada

Esto es lo que el pipeline **ya hace** (validación dual):

1. Nested CV estratificada para tuning y comparación histórica.
2. `TemporalYearSplit` expanding-window como backtest de años no vistos.
3. `PurgedDateSplit` en el inner CV temporal, manteniendo fechas iguales en un
   solo lado y dejando un gap entre train y validación.
4. Baseline jerárquico `FUNDO+FORMATO → FUNDO → FORMATO → global`, ajustado
   únicamente con el train de cada fold.
5. El último año del expanding-window se publica además como `final_holdout_*`.
   **No es un holdout virgen** (corrección de la auditoría 2026-08-07): los
   `best_params` con los que se evalúa salen de la ronda final de Optuna, que
   optimiza sobre el dataset completo —ese año incluido— y puede venir sembrada
   por warm-start del campeón registrado. Mide **drift temporal** con
   hiperparámetros dados, no generalización virgen; leerlo como lo segundo lo
   vuelve optimista. Ver #2.3 de la auditoría ML, retirada del árbol en `c289abd`
   (`git show c289abd^:docs/05-auditoria-ml-2026-08-07.md`).

**El reporte dual ya viene activado** (`DUAL_CV_REPORT=1` es el default en `src/config.py`): no
hace falta que lo pases. Solo desactivalo a conciencia — sin él no hay métricas temporales y el
gate de abajo falla cerrado.

Para que un modelo de forecast **no** llegue al Registry solo por interpolar bien, activá el gate
temporal. **Alcanza con una variable**; las otras tres ya valen eso por default
(`MIN_TEMPORAL_FOLDS=2`, `CHAMPION_MAX_TEMPORAL_MAPE=35`,
`CHAMPION_MIN_TEMPORAL_BASELINE_SKILL=0`), pasalas solo si vas a cambiarlas:

```bash
REQUIRE_TEMPORAL_GATE=1 python main.py --tuning prod --varieties POP
```

El gate **falla cerrado**: sin folds ni métricas temporales, no registra. **No lo actives en
producción sin calibrar antes `CHAMPION_MAX_TEMPORAL_MAPE` con varios backtests** — elegir el umbral
mirando una sola corrida no sirve. Se puede calibrar **por variedad** en `src/variety_config.py`
(`max_temporal_mape`, `min_temporal_baseline_skill`, `min_temporal_folds`); en `None` mandan los
globales.

## 3. Métricas que deben leerse juntas

- **MAE**: error en unidad física y métrica principal para el skill frente al
  baseline.
- **WAPE**: error relativo agregado, estable cuando existen targets pequeños.
- **MAPE con piso físico** (`MAPE_MIN_DENOM`): interpretable por fila. Mirá siempre
  `mape_n_excluded` al lado: si excluyó muchas filas, ese MAPE describe otro dataset.
- **sMAPE**: vista porcentual simétrica complementaria.
- **R²**: capacidad explicativa; no sustituye una métrica de error.
- **Bias**: signo y magnitud del sesgo sistemático.
- **Skill MAE**: `1 - MAE_modelo / MAE_baseline`; debe ser mayor que cero para
  justificar el modelo complejo.

**Mirá siempre media y dispersión por fold, y el desglose por año, `FUNDO` y `FORMATO`.** Un
promedio global puede ocultar un segmento inaceptable.

## 4. Tuning sin fuga

- Optuna solo puede observar folds del inner CV.
- El outer fold estima generalización y no participa en la elección de
  hiperparámetros.
- Imputación, categorías raras, outliers, features y lags permanecen dentro del
  `Pipeline`; moverlos antes del split produciría leakage.
- El holdout de early stopping debe ser la cola temporal del train.
- La ronda final puede reutilizar la región de parámetros de un campeón previo,
  pero nunca sembrar los outer folds.

Más trials no corrigen una validación incorrecta. Primero se estabilizan folds,
baseline y definición ex-ante; después se aumenta `dev → prod → prod_xl`.

## 5. Series de tiempo + machine learning

La combinación apropiada ya es un modelo global de árboles con:

- calendario cíclico y temporadas;
- lags y estadísticas móviles por jerarquía;
- expanding-window para medir extrapolación;
- ventana reciente opcional por variedad cuando el backtest demuestra drift;
- intervalos conformales calibrados con residuos OOF y énfasis reciente.

Un modelo mixto estadístico puede añadirse como candidato, no como reemplazo
directo: pronóstico de nivel/tendencia estacional por grupo más un booster sobre
los residuos. Debe usar exactamente los mismos outer folds y superar tanto al
baseline jerárquico como a XGB/LGB en backtest temporal. No conviene incorporarlo
sin evidencia de mejora consistente en varios años y grupos.

El repositorio incluye `ResidualHybridRegressor` como candidato experimental:
Ridge captura la estructura suave y `HistGradientBoostingRegressor` corrige sus
residuos. Está fuera del flujo normal y solo se agrega al registry al definir
`ENABLE_EXPERIMENTAL_MIXED_BACKEND=1`. Durante evaluación debe combinarse con
`--no-register` y `REGISTER_ENABLED=0`.

## 6. Criterio de modelo ganador

Son **dos decisiones distintas** y conviene no confundirlas: elegir el mejor candidato no es
autorizar su registro.

**Elegir campeón** (`select_champion`), lex-order estricto:

1. pasa el gate de gap relativo;
2. minimiza MAPE OOF de negocio;
3. ante empate técnico, minimiza tiempo.

> **Ojo con el paso 1: es un desempate, no un veto.** Si **ningún** candidato pasa el gate de gap,
> `select_champion` elige igual entre todos (`eligible = passing_gap or results`). Siempre hay
> campeón; lo que decide si se registra es el paso siguiente.

**Autorizar el registro** (`apply_quality_gate`): exige MAPE operativo bajo `CHAMPION_MAX_MAPE`,
gap bajo `CHAMPION_MAX_GAP_REL` y skill sobre el baseline. Con `REQUIRE_TEMPORAL_GATE=1` suma
evidencia temporal mínima, MAPE temporal y skill temporal. Este es el que bloquea.

## 7. Secuencia segura de adopción

**Los 5 pasos van en orden. No los saltees:**

1. Ejecutar `dev` con validación dual y revisar diferencias entre CV
   estratificada y temporal.
2. Calibrar umbrales por variedad con backtests históricos, nunca con el test
   más reciente solamente.
3. Activar el gate temporal en staging y observar al menos un ciclo con etiquetas
   futuras.
4. Probar ventanas recientes y flags de features mediante ablación: una sola
   modificación por experimento.
5. Promover solo mejoras repetibles en MAE/WAPE, skill temporal y sesgo, no una
   ganancia aislada de MAPE.

## 8. Compatibilidad y producción

**Con los defaults no cambia nada** de lo que ya hacía el sistema:
`REQUIRE_TEMPORAL_GATE=0` (el gate no altera promociones existentes),
`ENABLE_EXPERIMENTAL_MIXED_BACKEND=0` (solo XGB y LGB) y umbrales por variedad en `None` (se usan los
globales).

> **Nunca actives un flag experimental directo en producción.** Corré primero en local o staging con
> `--no-register`, guardá los resultados por fold y esperá a ver etiquetas futuras. Promover es una
> acción aparte.
