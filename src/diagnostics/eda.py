"""Entrypoint del modulo EDA.

Uso programatico:
    from src.diagnostics import run_eda
    out_path = run_eda("POP")
    print(out_path)  # reports/EDA_POP_2026-05-09_12-34.html

Uso CLI (dentro del container):
    docker compose run --rm --no-deps --entrypoint python trainer \\
      -m src.diagnostics.eda --variety POP

El proceso:
    1. Carga la data raw via `step_01_load.data_loader.load_data(sheet=variety)`.
    2. Genera profile univariado por cada NUMERIC_FEATURE + TARGET.
    3. Genera profile temporal por TARGET (y opcionalmente top features).
    4. Calcula multivariado (correlation, VIF, MI con target).
    5. Calcula drift PSI por anio para todas las numericas.
    6. Sintetiza hallazgos en regla-based: top 5 con severity.
    7. Renderiza HTML en `reports/EDA_<variety>_<ts>.html`.
    8. Si hay un MLflow run activo, sube el HTML como artifact.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import (
    CATEGORICAL_FEATURES,
    CORRELATION_HIGH_THRESHOLD,
    DATE_COLUMN,
    EDA_KURT_HIGH,
    EDA_KURT_WARN,
    EDA_SKEW_HIGH,
    NUMERIC_FEATURES,
    OUTLIER_FRACTION_WARN,
    RAW_FEATURE_COLUMNS,
    REPORTS_DIR,
    SKEW_THRESHOLD,
    TARGET,
    TRAINING_FILE,
    init_dirs,
)
from src.diagnostics.categorical import (
    CategoricalReport,
    build_categorical_report,
)
from src.diagnostics.distributions import VariableProfile, profile_all_numeric
from src.diagnostics.html_renderer import render_eda_html, write_eda_html
from src.diagnostics.local_variation import local_variation_html, local_variation_report
from src.diagnostics.multivariate import (
    compute_mutual_information,
    compute_vif,
    correlation_matrix,
)
from src.diagnostics.plots import (
    acf_pacf_bars,
    boxplot_by_group,
    correlation_heatmap,
    histogram_with_kde,
    mi_bars,
    psi_heatmap,
    qq_plot,
    vif_bars,
)
from src.diagnostics.temporal import (
    DriftReport,
    TemporalProfile,
    drift_report,
    monthly_temporal_profile,
)
from src.step_01_load.data_loader import load_data

logger = logging.getLogger(__name__)


def _safe_json_key(key):
    if isinstance(key, tuple):
        return "-".join(str(_json_safe(value)) for value in key)
    if isinstance(key, (str, int, float, bool)) or key is None:
        return key
    return str(key)


def _json_safe(obj):
    """Convierte resultados científicos a valores JSON estrictos."""
    if obj is None:
        return None
    if hasattr(obj, "__dataclass_fields__"):
        return {key: _json_safe(value) for key, value in asdict(obj).items()}
    if isinstance(obj, dict):
        return {_safe_json_key(key): _json_safe(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(value) for value in obj]
    if isinstance(obj, np.floating):
        value = float(obj)
        return value if math.isfinite(value) else None
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return _json_safe(obj.tolist())
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    return obj


def _write_eda_sidecar(
    path: Path,
    *,
    variety: str,
    quality: dict,
    var_profiles,
    target_temporal,
    corr,
    vif_results,
    mi_results,
    drift_reports,
    cat_report,
    findings,
    local_variation=None,
    dataset_sha256=None,
) -> None:
    """Emite JSON con todos los stats crudos del EDA.

    Pensado para que el feature engineering posterior consuma datos reales
    (skew, missing %, lags significativos, Cramer's V por categorica, etc)
    sin parsear el HTML. Convierte dataclasses con `asdict`; numpy arrays /
    Series se convierten a listas / floats Python primitivos.
    """
    payload = {
        "variety": variety,
        "dataset_sha256": dataset_sha256,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "quality": _json_safe(quality),
        "local_variation": _json_safe(local_variation),
        "numeric_profiles": [_json_safe(p) for p in var_profiles],
        "target_temporal": _json_safe(target_temporal),
        "categorical": _json_safe(cat_report) if cat_report is not None else None,
        "multivariate": {
            "correlation_method": corr.method,
            "high_corr_pairs": [{"a": a, "b": b, "r": float(r)} for a, b, r in corr.high_pairs],
            "vif": [_json_safe(v) for v in vif_results],
            "mutual_info": [_json_safe(m) for m in mi_results],
        },
        "drift": [_json_safe(d) for d in drift_reports],
        "findings": [{"severity": s, "message": m} for s, m in findings],
    }
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def find_latest_eda_sidecar(variety: str, reports_dir: Path | None = None,
                            *, dataset_sha256: str | None = None) -> Path | None:
    """Devuelve el path del JSON sidecar mas reciente para una variedad.

    Busca en `reports/EDA_<variety>_<ts>.json`. None si no hay ninguno.
    El sidecar tiene drift PSI, findings, stats que MLflow puede tagear.
    """
    rdir = Path(reports_dir) if reports_dir else REPORTS_DIR
    if not rdir.exists():
        return None
    candidates = sorted(
        rdir.glob(f"EDA_{variety}_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    from src.diagnostics.run_metadata import _dataset_hash

    expected = dataset_sha256 if dataset_sha256 is not None else _dataset_hash(TRAINING_FILE)
    for candidate in candidates:
        try:
            payload = json.loads(candidate.read_text())
        except (OSError, ValueError):
            continue
        if (expected != "missing" and payload.get("dataset_sha256") == expected
                and payload.get("variety") == variety):
            return candidate
    return None


def extract_drift_summary(sidecar_path: Path) -> dict:
    """Lee el JSON sidecar y resume drift + findings para tags MLflow.

    Devuelve dict con (todos string para que MLflow lo acepte):
      drift_psi_max         : float "X.XX" — peor PSI entre anios.
      drift_severe_count    : int "N" — vars con PSI>0.25.
      drift_severe_vars     : str "var1,var2" — nombres separados por coma.
      eda_findings_high     : int — cantidad de findings severity=high.
      eda_generated_at      : timestamp del EDA.
      eda_n_rows            : int del dataset al momento del EDA.
    """
    try:
        data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except Exception:
        return {}

    drift = data.get("drift", []) or []
    severe = [d for d in drift if d.get("drift_severity") == "severo"]
    psi_vals = [
        v
        for v in (d.get("max_psi") for d in drift)
        if v is not None and not (isinstance(v, float) and math.isnan(v))
    ]
    max_psi = max(psi_vals, default=0.0)

    findings = data.get("findings", []) or []
    n_high = sum(1 for f in findings if f.get("severity") == "high")

    quality = data.get("quality", {}) or {}

    return {
        "drift_psi_max": f"{max_psi:.4f}",
        "drift_severe_count": str(len(severe)),
        "drift_severe_vars": ",".join(d["variable"] for d in severe),
        "eda_findings_high": str(n_high),
        "eda_generated_at": str(data.get("generated_at", "")),
        "eda_n_rows": str(quality.get("n_rows", "")),
    }


def _quality_metrics(df: pd.DataFrame) -> dict:
    """Metricas top-level de calidad de datos."""
    return {
        "n_rows": len(df),
        "n_cols_raw": df.shape[1],
        "n_duplicates": int(df.duplicated().sum()),
        "n_missing_total": int(df.isna().sum().sum()),
        "missing_ratio_global": f"{df.isna().mean().mean():.2%}",
        "n_unique_FUNDO": int(df["FUNDO"].nunique()) if "FUNDO" in df.columns else 0,
        "n_unique_FORMATO": int(df["FORMATO"].nunique()) if "FORMATO" in df.columns else 0,
        "fecha_min": str(df[DATE_COLUMN].min()) if DATE_COLUMN in df.columns else "—",
        "fecha_max": str(df[DATE_COLUMN].max()) if DATE_COLUMN in df.columns else "—",
    }


def _distribution_findings(var_profiles: list[VariableProfile]) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    for profile in var_profiles:
        if abs(profile.skew) > SKEW_THRESHOLD or abs(profile.kurtosis) > EDA_KURT_WARN:
            severity = (
                "high"
                if abs(profile.skew) > EDA_SKEW_HIGH or abs(profile.kurtosis) > EDA_KURT_HIGH
                else "medium"
            )
            findings.append(
                (
                    severity,
                    f"{profile.name} muestra distribucion fuertemente sesgada "
                    f"(skew={profile.skew:+.2f}, kurt={profile.kurtosis:+.2f}). "
                    f"Recomendacion: {profile.boxcox_recommendation}.",
                )
            )
        if profile.n > 0 and profile.n_outliers_iqr / profile.n > OUTLIER_FRACTION_WARN:
            findings.append(
                (
                    "medium",
                    f"{profile.name} tiene {profile.n_outliers_iqr} outliers IQR "
                    f"({profile.n_outliers_iqr / profile.n:.1%}). "
                    "OutlierCapper actual deberia manejarlos; revisar bounds por FUNDO.",
                )
            )
    return findings


def _temporal_findings(target_temporal: TemporalProfile) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    dw = target_temporal.durbin_watson.statistic
    if dw is not None and dw < 1.5:
        findings.append(
            (
                "high",
                f"Target {TARGET} presenta autocorrelacion positiva fuerte (DW={dw:.2f}). "
                "Sugiere evaluar lags mediante ablación temporal; no demuestra su utilidad.",
            )
        )
    elif dw is not None and dw > 2.5:
        findings.append(
            (
                "medium",
                f"Target {TARGET} presenta autocorrelacion negativa (DW={dw:.2f}). "
                "Posible sobre-dispersion; revisar transformacion del target.",
            )
        )

    adf = target_temporal.adf
    kpss = target_temporal.kpss
    if adf.rejects_h0 and kpss.rejects_h0 is False:
        findings.append(("good", f"Target {TARGET} estacionaria (ADF rechaza, KPSS no rechaza)."))
    elif adf.rejects_h0 is False and kpss.rejects_h0:
        findings.append(
            (
                "high",
                f"Target {TARGET} NO estacionaria (ADF no rechaza, KPSS rechaza). "
                "Considerar diferenciacion o detrending si los lag features no alcanzan.",
            )
        )
    return findings


def _multivariate_findings(high_corr_pairs: list[tuple], vif_results) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    high_vif = [result for result in vif_results if result.severity == "high"]
    if high_vif:
        top = ", ".join(result.feature for result in high_vif[:5])
        findings.append(
            (
                "high",
                f"{len(high_vif)} features con VIF>10 (multicolinealidad severa). Top: {top}.",
            )
        )
    very_high = [(a, b, corr) for a, b, corr in high_corr_pairs if abs(corr) >= 0.95]
    if very_high:
        findings.append(
            (
                "medium",
                f"{len(very_high)} pares de features con |corr| ≥ 0.95 — redundancia casi total.",
            )
        )
    return findings


def _drift_findings(drift_reports: list[DriftReport]) -> list[tuple[str, str]]:
    severe = [report for report in drift_reports if report.drift_severity == "severo"]
    if not severe:
        return []
    names = ", ".join(report.variable for report in severe[:5])
    return [
        (
            "high",
            f"{len(severe)} variables con PSI > 0.25 entre anios consecutivos: {names}. "
            "Inestabilidad temporal — revisar drift / cambio de regimen.",
        )
    ]


def _synthesize_findings(
    var_profiles: list[VariableProfile],
    target_temporal: TemporalProfile,
    high_corr_pairs: list[tuple],
    vif_results,
    drift_reports: list[DriftReport],
) -> list[tuple[str, str]]:
    """Reglas heuristicas que producen los hallazgos top.

    Devuelve [(severity, message)] con severity in {"high", "medium", "low", "good"}.
    """
    findings = _distribution_findings(var_profiles)
    findings.extend(_temporal_findings(target_temporal))
    findings.extend(_multivariate_findings(high_corr_pairs, vif_results))
    findings.extend(_drift_findings(drift_reports))

    if not findings:
        findings.append(
            (
                "good",
                "Sin hallazgos criticos automaticos. Revisar tarjetas detalladas para nuances.",
            )
        )

    severity_order = {"high": 0, "medium": 1, "low": 2, "good": 3}
    findings.sort(key=lambda f: severity_order.get(f[0], 9))
    return findings[:8]


def run_eda(variety: str, out_dir: Path | None = None, *, log_to_mlflow: bool = True) -> Path:
    """Ejecuta el EDA completo para una variedad y devuelve el path al HTML."""
    init_dirs()
    out_dir = out_dir or REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M")
    out_path = out_dir / f"EDA_{variety}_{ts}.html"

    logger.info(f"[EDA/{variety}] cargando data raw...")
    from src.diagnostics.run_metadata import _dataset_hash

    dataset_sha256 = _dataset_hash(TRAINING_FILE)
    X, y = load_data(sheet=variety, collapse_rare_categories=False)
    if _dataset_hash(TRAINING_FILE) != dataset_sha256:
        raise RuntimeError("El dataset cambió durante la carga del EDA")
    df = X.copy()
    df[TARGET] = y.values
    if DATE_COLUMN in df.columns:
        df = df.sort_values(DATE_COLUMN).reset_index(drop=True)

    quality = _quality_metrics(df)

    numeric_cols = [c for c in NUMERIC_FEATURES if c in df.columns] + [TARGET]
    logger.info(f"[EDA/{variety}] univariado sobre {len(numeric_cols)} variables...")
    var_profiles = profile_all_numeric(df, numeric_cols)
    var_profiles_with_figs = [
        (
            p,
            histogram_with_kde(df[p.name], p.name),
            qq_plot(df[p.name], p.name),
            boxplot_by_group(df, p.name, "FUNDO", p.name)
            if "FUNDO" in df.columns
            else boxplot_by_group(df, p.name, CATEGORICAL_FEATURES[0], p.name),
        )
        for p in var_profiles
    ]

    logger.info(f"[EDA/{variety}] temporal sobre target...")
    target_series = df[TARGET]
    target_temporal = monthly_temporal_profile(TARGET, target_series, df[DATE_COLUMN])
    temporal_profiles_with_figs = [
        (
            target_temporal,
            acf_pacf_bars(
                target_temporal.acf,
                target_temporal.pacf,
                n=target_temporal.n_observations,
                name=TARGET,
            ),
        )
    ]
    top_var_cols = sorted(
        [(c, df[c].var()) for c in NUMERIC_FEATURES if c in df.columns],
        key=lambda t: t[1] or 0,
        reverse=True,
    )[:3]
    for c, _ in top_var_cols:
        prof = monthly_temporal_profile(c, df[c], df[DATE_COLUMN])
        temporal_profiles_with_figs.append(
            (
                prof,
                acf_pacf_bars(prof.acf, prof.pacf, n=prof.n_observations, name=c),
            )
        )

    logger.info(f"[EDA/{variety}] multivariado...")
    numeric_only = df[[c for c in numeric_cols if c != TARGET]]
    corr = correlation_matrix(
        numeric_only,
        method="spearman",
        high_threshold=CORRELATION_HIGH_THRESHOLD,
    )
    vif_results = compute_vif(numeric_only)
    mi_columns = [column for column in RAW_FEATURE_COLUMNS if column in df.columns]
    mi_results = compute_mutual_information(df[mi_columns], df[TARGET])

    cat_cols = [c for c in CATEGORICAL_FEATURES if c in df.columns]
    cat_report: CategoricalReport | None = None
    if cat_cols:
        logger.info(f"[EDA/{variety}] categoricas sobre {len(cat_cols)} columnas: {cat_cols}...")
        cat_report = build_categorical_report(df, cat_cols, df[TARGET], top_n=15)

    logger.info(f"[EDA/{variety}] drift entre anios...")
    drift_reports = [
        drift_report(df, c, year_col="ANIO", date_col=DATE_COLUMN)
        for c in numeric_cols
        if c != TARGET
    ]
    drift_reports = [r for r in drift_reports if r.year_pairs]

    findings = _synthesize_findings(
        var_profiles=var_profiles,
        target_temporal=target_temporal,
        high_corr_pairs=corr.high_pairs,
        vif_results=vif_results,
        drift_reports=drift_reports,
    )

    html = render_eda_html(
        variety=variety,
        n_rows=len(df),
        n_cols=df.shape[1],
        quality_metrics=quality,
        findings=findings,
        var_profiles_with_figs=var_profiles_with_figs,
        temporal_profiles_with_figs=temporal_profiles_with_figs,
        corr_fig=correlation_heatmap(corr.columns, corr.matrix, corr.method),
        vif_fig=vif_bars(vif_results),
        mi_fig=mi_bars(mi_results),
        psi_fig=psi_heatmap(drift_reports),
        high_corr_pairs=corr.high_pairs,
        categorical_report=cat_report,
        out_path=out_path,
    )

    variation = local_variation_report(df)
    html = html.replace("</body>", local_variation_html(variation) + "</body>")
    write_eda_html(html, out_path)
    logger.info(f"[EDA/{variety}] HTML generado: {out_path}")

    json_path = out_path.with_suffix(".json")
    _write_eda_sidecar(
        json_path,
        variety=variety,
        quality=quality,
        var_profiles=var_profiles,
        target_temporal=target_temporal,
        corr=corr,
        vif_results=vif_results,
        mi_results=mi_results,
        drift_reports=drift_reports,
        cat_report=cat_report,
        findings=findings,
        local_variation=variation,
        dataset_sha256=dataset_sha256,
    )
    logger.info(f"[EDA/{variety}] JSON sidecar: {json_path}")

    if log_to_mlflow:
        try:
            import mlflow

            from src.config import MLFLOW_EXPERIMENT_PREFIX

            artefactos = [str(out_path), str(json_path)]
            if mlflow.active_run() is not None:
                for p in artefactos:
                    mlflow.log_artifact(p, artifact_path="eda")
            else:
                mlflow.set_experiment(f"{MLFLOW_EXPERIMENT_PREFIX}{variety}")
                with mlflow.start_run(run_name=f"eda_{variety}_{ts}"):
                    mlflow.set_tag("run_type", "eda")
                    for p in artefactos:
                        mlflow.log_artifact(p, artifact_path="eda")
            logger.info(f"[EDA/{variety}] HTML+JSON subidos como artifacts a MLflow")
        except Exception as exc:
            logger.warning(f"[EDA/{variety}] log_artifact MLflow fallo: {exc}")

    try:
        from src.diagnostics.dashboard_index import write_dashboard

        write_dashboard(out_dir)
    except Exception:
        logger.exception(f"[EDA/{variety}] no se pudo regenerar reports/index.html")

    return out_path


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="EDA diagnostico standalone")
    p.add_argument("--variety", required=True, help="Variedad (hoja del Excel)")
    p.add_argument("--out-dir", default=None, help="Override del directorio de salida")
    p.add_argument(
        "--no-mlflow", action="store_true", help="No intenta subir como artifact a MLflow"
    )
    return p.parse_args()


def _main() -> int:
    init_dirs()
    from src.utils.logger import setup_logging

    setup_logging()
    args = _parse_args()
    out_dir = Path(args.out_dir) if args.out_dir else None
    out_path = run_eda(
        args.variety,
        out_dir=out_dir,
        log_to_mlflow=not args.no_mlflow,
    )
    print(f"\nEDA report: {out_path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
