from types import SimpleNamespace

import mlflow

from src.step_06_track.mlflow_registry import register_model


class _Client:
    def __init__(self) -> None:
        self.aliases: list[str] = []
        self.tags: dict[str, str] = {}

    def update_model_version(self, **kwargs) -> None:
        return None

    def set_model_version_tag(self, name, version, key, value) -> None:
        self.tags[key] = value

    def set_registered_model_alias(self, name, alias, version) -> None:
        self.aliases.append(alias)


def _patch_mlflow(monkeypatch) -> _Client:
    client = _Client()
    monkeypatch.setattr(mlflow, "get_tracking_uri", lambda: "http://mlflow")
    monkeypatch.setattr(
        mlflow,
        "register_model",
        lambda **kwargs: SimpleNamespace(version="7"),
    )
    monkeypatch.setattr(mlflow.tracking, "MlflowClient", lambda: client)
    return client


def test_pending_version_does_not_move_serving_alias(monkeypatch) -> None:
    client = _patch_mlflow(monkeypatch)

    register_model(run_id="run", variety="POP", stage=None)

    assert client.aliases == []
    assert client.tags["validation_status"] == "pending"


def test_explicit_production_delegates_to_shared_policy(monkeypatch) -> None:
    from src.orchestration import promotion

    client = _patch_mlflow(monkeypatch)
    calls = []
    monkeypatch.setattr(promotion, "promote_registered_model", lambda *a, **kw: calls.append((a, kw)))
    register_model(run_id="run", variety="POP", stage="Production")
    assert client.aliases == []
    assert client.tags["validation_status"] == "pending"
    assert calls[0][0][:3] == (client, "rnd-forest-POP", "7")
