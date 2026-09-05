from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIALIZATION_DEPENDENCIES = {
    "pandas",
    "numpy",
    "scikit-learn",
    "joblib",
    "lightgbm",
    "xgboost",
    "mlflow",
}


def _exact_requirements(path: Path) -> dict[str, str]:
    pinned: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "-r ")) or "==" not in line:
            continue
        name, version = line.split("==", maxsplit=1)
        pinned[name.lower()] = version
    return pinned


def test_trainer_and_api_pin_same_serialization_stack() -> None:
    trainer = _exact_requirements(ROOT / "requirements.txt")
    api = _exact_requirements(ROOT / "api" / "requirements.txt")

    assert trainer.keys() >= SERIALIZATION_DEPENDENCIES
    assert api.keys() >= SERIALIZATION_DEPENDENCIES
    assert {name: trainer[name] for name in SERIALIZATION_DEPENDENCIES} == {
        name: api[name] for name in SERIALIZATION_DEPENDENCIES
    }
