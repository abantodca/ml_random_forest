from __future__ import annotations

import hashlib

from src.diagnostics.run_metadata import build_run_key, collect_run_metadata


def test_dataset_lineage_uses_full_sha_and_s3_identity(tmp_path, monkeypatch) -> None:
    dataset = tmp_path / "training.xlsx"
    dataset.write_bytes(b"dataset-contract")
    monkeypatch.setenv("SEED", "17")
    monkeypatch.setenv("DATASET_S3_BUCKET", "data-bucket")
    monkeypatch.setenv("DATASET_S3_KEY", "incoming/training.xlsx")
    monkeypatch.setenv("DATASET_S3_VERSION_ID", "version-123")

    tags = collect_run_metadata(training_file=dataset, n_rows=11, n_cols=9, repo_root=tmp_path)

    assert tags["dataset_sha256"] == hashlib.sha256(b"dataset-contract").hexdigest()
    assert len(tags["dataset_sha256"]) == 64
    assert tags["dataset_s3_bucket"] == "data-bucket"
    assert tags["dataset_s3_key"] == "incoming/training.xlsx"
    assert tags["dataset_s3_version_id"] == "version-123"
    assert tags["seed"] == "17"


def test_run_key_is_deterministic_and_changes_with_version() -> None:
    base = {
        "dataset_sha256": "a" * 64,
        "git_commit": "b" * 40,
        "tuning": "prod",
        "variety": "POP",
        "model_type": "xgb",
        "seed": "42",
    }

    first = build_run_key(dataset_s3_version_id="v1", **base)
    repeated = build_run_key(dataset_s3_version_id="v1", **base)
    changed = build_run_key(dataset_s3_version_id="v2", **base)

    assert first == repeated
    assert len(first) == 64
    assert changed != first
