from src.utils.cloudwatch_metrics import _metric_namespace


def test_metric_namespace_follows_project(monkeypatch) -> None:
    monkeypatch.delenv("CLOUDWATCH_METRIC_NAMESPACE", raising=False)
    monkeypatch.setenv("PROJECT", "forecast-prod")

    assert _metric_namespace() == "forecast-prod/Training"


def test_explicit_metric_namespace_wins(monkeypatch) -> None:
    monkeypatch.setenv("PROJECT", "ignored")
    monkeypatch.setenv("CLOUDWATCH_METRIC_NAMESPACE", "company/ml/forecast")

    assert _metric_namespace() == "company/ml/forecast"
