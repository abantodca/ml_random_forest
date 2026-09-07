"""Contratos de serving y metadatos sin conexiones externas."""
# ruff: noqa: E402 -- la API requiere entorno y path antes de importar Settings.
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://test:test@localhost/test')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))

import numpy as np
import pytest
from app.core import ModelNotAvailableError
from app.main import create_app
from app.schemas.forecast import ForecastCreate
from app.services.drift_service import DriftService
from app.services.forecast_service import ForecastService
from app.services.mlflow_service import MLflowService, ServingSnapshot
from fastapi.testclient import TestClient


class Predictor:
    def predict(self, X):
        return np.full(len(X), 3.)


def serving(monkeypatch):
    service = MLflowService('http://localhost:5000', preload=False)
    model = SimpleNamespace(_model_impl=SimpleNamespace(sklearn_model=Predictor()))
    service._model_cache['POP'] = model
    service._model_versions['POP'] = '1'
    monkeypatch.setattr(service, 'get_latest_version_info', lambda *a, **kw: {
        'version': '1', 'run_id': 'run-1', 'params': {},
    })
    return service


def test_revocation_invalidates_cached_model(monkeypatch):
    service = serving(monkeypatch)
    assert service.get_snapshot('POP').model_run_id == 'run-1'
    monkeypatch.setattr(service, 'get_latest_version_info', lambda *a, **kw: None)
    assert service._reload_single_variety('POP')['status'] == 'failed'
    with pytest.raises(ModelNotAvailableError):
        service.get_snapshot('POP')
    assert not service.is_loaded('POP')


def test_registry_outage_does_not_authorize_cached_serving(monkeypatch):
    service = serving(monkeypatch)
    def unavailable(*args, **kwargs):
        raise ConnectionError('offline')
    monkeypatch.setattr(service, 'get_latest_version_info', unavailable)
    with pytest.raises(ModelNotAvailableError):
        service.get_snapshot('POP')
    assert service.is_loaded('POP')  # Conservado, pero no servido durante la caída.


def test_available_requires_approval(monkeypatch):
    import mlflow

    service = serving(monkeypatch)
    monkeypatch.setattr(mlflow.tracking, 'MlflowClient', lambda: SimpleNamespace(
        search_registered_models=lambda **kw: [SimpleNamespace(name='rnd-forest-POP')],
    ))
    monkeypatch.setattr(service, 'get_latest_version_info', lambda *a, **kw: None)
    assert service.get_available_models() == []


def test_drift_uses_snapshot_object_not_current_alias(monkeypatch):
    service = serving(monkeypatch)
    drift = DriftService(service)
    seen = []
    monkeypatch.setattr(drift._extractor, 'extract', lambda variety, run, model: seen.append((run, model)))
    monkeypatch.setattr(service, 'get_latest_version_info', lambda *a, **kw: pytest.fail('alias reread'))
    target = Predictor()
    snapshot = ServingSnapshot(target, target, 'model', '1', 'original-run')
    import pandas as pd
    rows, batch = drift.compute_snapshot('POP', pd.DataFrame({'x': [1]}), snapshot)
    assert seen == [('original-run', target)] and rows == [None] and batch is None


def test_http_prediction_has_lineage_and_accepts_six_oz(monkeypatch):
    service = serving(monkeypatch)
    app = create_app()
    app.state.mlflow_service = service
    app.state.drift_service = DriftService(service)
    client = TestClient(app)
    payload = {'FECHA': '2026-02-02', 'KG/HA': 1000, 'DPC': 10, 'HA': 1,
               'DIA_COSECHA': 1, 'FORMATO': 'CLAMSHELL 6 OZ', 'FUNDO': 'LN',
               'HORAS_EFECTIVAS': 6}
    assert ForecastCreate.model_validate(payload).formato == 'CLAMSHELL 6 OZ'
    response = client.post('/api/forecasts/POP/predict', json=payload)
    assert response.status_code == 200, response.text
    out = response.json()
    assert (out['model_version'], out['model_run_id']) == ('1', 'run-1')
    assert out['kghora_pred'] == 3 and out['kgjn_pred'] == 18
    assert out['kghora_lo'] is None


def test_emission_metadata_includes_nulls_to_clear_previous_bands():
    metadata = ForecastService._prediction_metadata(3, 1, {'model_version': '1'})
    assert metadata['kghora_lo'] == 2 and metadata['kghora_hi'] == 4
    assert metadata['uncertainty_method'] == 'empirical_temporal_backtest'
    replacement = ForecastService._prediction_metadata(3, None, {'model_version': '2'})
    assert replacement['kghora_lo'] is None and replacement['model_version'] == '2'
