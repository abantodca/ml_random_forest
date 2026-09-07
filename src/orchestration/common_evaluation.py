"""Comparación de modelos congelados en etiquetas posteriores a ambos fits.

CLI explícita: no reentrena, no promueve y nunca reutiliza OOF de otro dataset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from mlflow.exceptions import MlflowException

from src.step_05_evaluate.metrics import calculate_regression_metrics
from src.step_06_track.business_validation import business_validity


def _last_training_date(model) -> pd.Timestamp:
    members = getattr(model, "models_", [model])
    dates = []
    for member in members:
        pre = member["preprocessor"]
        lag = pre.named_steps.get("lag_features")
        history = getattr(lag, "history_", None)
        if history is None or history.empty:
            raise ValueError("Modelo sin historial verificable: no acreditar holdout independiente")
        dates.append(pd.to_datetime(history["FECHA"]).max())
    return max(dates)


def compare_frozen_models(candidate, incumbent, X, business) -> dict:
    """Solo fechas posteriores al último fit de AMBOS modelos, por años completos."""
    cutoffs = [_last_training_date(model) for model in (candidate, incumbent)]
    # No comparar un tramo de la misma campaña en que alguno fue entrenado.
    first_year = max(date.year for date in cutoffs) + 1
    valid, _ = business_validity(business["H-EF"], business["KG/JR"])
    dates = pd.to_datetime(X["FECHA"], errors="raise")
    keep = valid & (dates.dt.year >= first_year).to_numpy()
    if keep.sum() < 30:
        raise ValueError("Se requieren >=30 observaciones de años posteriores a ambos fits")
    frame = X.loc[keep]
    hours = business.loc[keep, "H-EF"].to_numpy(dtype=float)
    truth = business.loc[keep, "KG/JR"].to_numpy(dtype=float)
    predictions = [
        np.asarray(model.predict(frame), dtype=float) * hours for model in (candidate, incumbent)
    ]
    if any(not np.isfinite(pred).all() for pred in predictions):
        raise ValueError("Predicciones no finitas en la evaluación común")
    return {
        "schema": 1,
        "first_evaluation_year": first_year,
        "training_cutoffs": [date.isoformat() for date in cutoffs],
        "dates": dates.loc[keep].astype(str).tolist(),
        "truth": truth.tolist(),
        "candidate_pred": predictions[0].tolist(),
        "incumbent_pred": predictions[1].tolist(),
        "candidate_metrics": calculate_regression_metrics(truth, predictions[0]),
        "incumbent_metrics": calculate_regression_metrics(truth, predictions[1]),
    }


def common_evaluation_improves(client, candidate_run, incumbent_run) -> bool:
    """Recalcula métricas del artefacto vinculado a los dos pipelines por hash."""
    from src import config

    try:
        path = client.download_artifacts(
            candidate_run.info.run_id, f"comparisons/{incumbent_run.info.run_id}.json"
        )
        proof = json.loads(Path(path).read_text())
        if proof.get("schema") != 1:
            return False
        for role, run in (("candidate", candidate_run), ("incumbent", incumbent_run)):
            if (
                proof.get(f"{role}_run_id") != run.info.run_id
                or not run.data.tags.get("pipeline_sha256")
                or proof.get(f"{role}_pipeline_sha256") != run.data.tags["pipeline_sha256"]
            ):
                return False
        if (
            not isinstance(proof.get("dataset_sha256"), str)
            or len(proof["dataset_sha256"]) != 64
            or proof.get("variety") != candidate_run.data.tags.get("variety")
            or proof.get("variety") != incumbent_run.data.tags.get("variety")
        ):
            return False
        dates = pd.to_datetime(proof["dates"], errors="raise")
        cutoffs = [pd.Timestamp(value) for value in proof["training_cutoffs"]]
        if (
            dates.isna().any()
            or len(cutoffs) != 2
            or any(pd.isna(date) for date in cutoffs)
            or len(dates) < 30
            or dates.year.min() <= max(date.year for date in cutoffs)
        ):
            return False
        for cutoff, run in zip(cutoffs, (candidate_run, incumbent_run), strict=True):
            tagged_cutoff = run.data.tags.get("training_last_date")
            if tagged_cutoff and cutoff != pd.Timestamp(tagged_cutoff):
                return False
        if min(pd.Series(dates.year).value_counts()) < 30:
            return False
        truth = np.asarray(proof["truth"], dtype=float)
        if len(truth) != len(dates) or not (truth > 0).all():
            return False
        candidate = calculate_regression_metrics(truth, proof["candidate_pred"])
        incumbent = calculate_regression_metrics(truth, proof["incumbent_pred"])
        return bool(
            np.isfinite(
                [candidate["mape"], candidate["r2"], incumbent["mape"], incumbent["r2"]]
            ).all()
            and candidate["mape"] <= config.CHAMPION_MAX_MAPE
            and incumbent["mape"] - candidate["mape"] >= config.PROMOTION_MIN_MAPE_IMPROVEMENT_PP
            and candidate["r2"] - incumbent["r2"] >= config.PROMOTION_MIN_R2_IMPROVEMENT
        )
    except (OSError, ValueError, TypeError, KeyError, MlflowException):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-run", required=True)
    parser.add_argument("--incumbent-run", required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--variety", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--publish", action="store_true", help="Adjuntar evidencia al run candidato"
    )
    args = parser.parse_args()
    import joblib
    import mlflow

    from src.step_01_load.data_loader import load_business_columns, load_data

    client = mlflow.MlflowClient()
    runs = [client.get_run(run_id) for run_id in [args.candidate_run, args.incumbent_run]]
    models = []
    for run in runs:
        if (
            run.info.status != "FINISHED"
            or run.info.lifecycle_stage != "active"
            or run.data.tags.get("variety") != args.variety
        ):
            raise ValueError("Runs deben ser activos, terminados y de la misma variedad")
        files = client.list_artifacts(run.info.run_id, "pipeline")
        if len(files) != 1:
            raise ValueError("Se requiere un único pipeline verificable por run")
        path = Path(client.download_artifacts(run.info.run_id, files[0].path))
        if hashlib.sha256(path.read_bytes()).hexdigest() != run.data.tags.get("pipeline_sha256"):
            raise ValueError("Hash del pipeline no coincide")
        models.append(joblib.load(path))
    dataset_sha = hashlib.sha256(args.data.read_bytes()).hexdigest()
    X, _ = load_data(path=args.data, sheet=args.variety, collapse_rare_categories=False)
    business = load_business_columns(path=args.data, sheet=args.variety)
    if hashlib.sha256(args.data.read_bytes()).hexdigest() != dataset_sha:
        raise ValueError("Dataset cambió durante la lectura")
    proof = compare_frozen_models(*models, X, business)
    proof["dataset_sha256"] = dataset_sha
    proof["variety"] = args.variety
    for role, run in zip(["candidate", "incumbent"], runs, strict=True):
        proof[f"{role}_run_id"] = run.info.run_id
        proof[f"{role}_pipeline_sha256"] = run.data.tags["pipeline_sha256"]
    args.output.write_text(json.dumps(proof, indent=2, allow_nan=False))
    if args.publish:
        client.log_dict(runs[0].info.run_id, proof, f"comparisons/{runs[1].info.run_id}.json")


if __name__ == "__main__":
    main()
