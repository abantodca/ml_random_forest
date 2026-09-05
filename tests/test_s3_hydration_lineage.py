from __future__ import annotations

import logging
import sys
from types import SimpleNamespace

import main
from scripts import prepare_data


def test_hydrate_downloads_observed_s3_version(tmp_path, monkeypatch) -> None:
    accumulated = tmp_path / "accumulated.xlsx"
    training = tmp_path / "training.xlsx"
    calls: dict[str, object] = {}

    class FakeS3:
        def head_object(self, **kwargs):
            calls["head"] = kwargs
            return {"VersionId": "version-7", "ETag": '"etag-1"', "ContentLength": 8}

        def download_file(self, bucket, key, filename, ExtraArgs=None):
            calls["download"] = (bucket, key, ExtraArgs)
            accumulated.write_bytes(b"workbook")

    fake_s3 = FakeS3()
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda service: fake_s3))
    monkeypatch.setattr(main, "ACCUMULATED_FILE", accumulated)
    monkeypatch.setattr(main, "TRAINING_FILE", training)
    monkeypatch.setenv("S3_DATA_BUCKET", "data-bucket")
    monkeypatch.setenv("S3_DATA_KEY", "incoming.xlsx")
    monkeypatch.setenv("S3_DATA_VERSION_ID", "version-7")

    def fake_split_workbook(**kwargs):
        training.write_bytes(b"training")
        return {
            "varieties_written": 1,
            "rows_written": 100,
            "varieties_skipped": 0,
            "min_rows": 100,
        }

    monkeypatch.setattr(prepare_data, "split_workbook", fake_split_workbook)

    assert main._hydrate_data_from_s3(logging.getLogger("test")) is True
    assert calls["head"] == {
        "Bucket": "data-bucket",
        "Key": "incoming.xlsx",
        "VersionId": "version-7",
    }
    assert calls["download"] == (
        "data-bucket",
        "incoming.xlsx",
        {"VersionId": "version-7"},
    )
    assert main.os.environ["DATASET_S3_VERSION_ID"] == "version-7"
    assert main.os.environ["DATASET_S3_ETAG"] == "etag-1"
