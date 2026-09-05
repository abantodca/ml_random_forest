from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook

from src.diagnostics.dashboard_index import _classify
from src.step_01_load.data_loader import load_business_columns, load_data
from src.step_06_track.business_export.formatting import apply_formatting
from src.utils.model_registry import registered_model_name


def test_registry_name_has_one_shared_canonical_builder(monkeypatch) -> None:
    from src import config

    monkeypatch.setattr(config, "MODEL_REGISTRY_PREFIX", "_custom-")

    assert registered_model_name("POP") == "custom-POP"


def test_report_classification_preserves_timestamp_and_kind(tmp_path: Path) -> None:
    winner = tmp_path / "Winner_POP_2026-08-19_14-30-05.html"
    winner.touch()

    report = _classify(winner)

    assert report is not None
    assert (report.kind, report.variety, report.label) == (
        "winner",
        "POP",
        "2026-08-19 14:30:05",
    )


def test_loader_and_business_columns_keep_identical_row_alignment(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "KG/JR_H": [2.0, 2.0, "bad", 3.0],
            "KG/JR": [16.0, 16.0, 16.0, 30.0],
            "H-EF": [8.0, 8.0, 8.0, 10.0],
            "KG/HA": [100.0, 100.0, 110.0, 120.0],
            "%INDUS": [10.0, 10.0, 20.0, 30.0],
            "DPC": [1.0, 1.0, 2.0, 3.0],
            "P/BAYA": [1.0, 1.0, 2.0, 3.0],
            "HA": [1.0, 1.0, 1.0, 1.0],
            "DIA_COSECHA": [1, 1, 2, 3],
            "FORMATO": ["A", "A", "B", "C"],
            "FUNDO": ["F1", "F1", "F2", "F3"],
            "FECHA": ["2024-01-01", "2024-01-01", "2024-01-02", "not-a-date"],
        }
    )
    path = tmp_path / "training.xlsx"
    frame.to_excel(path, sheet_name="POP", index=False)

    features, target = load_data(path, "POP", collapse_rare_categories=False)
    business = load_business_columns(path, "POP")

    assert len(features) == len(target) == len(business) == 1
    assert target.iloc[0] == 2.0
    assert business.iloc[0].to_dict() == {"KG/JR": 16.0, "H-EF": 8.0}


def test_excel_formatting_keeps_operational_rules() -> None:
    workbook = Workbook()
    start = workbook.active
    start.title = "Inicio"
    start.append(["Bloque", "Detalle", "Estado"])
    start.append(["◆◆◆ Resultado", "Modelo", "GREEN"])
    actions = workbook.create_sheet("Acciones")
    actions.append(["Acción", "Severidad"])
    actions.append(["Revisar", "CRÍTICO"])
    predictions = workbook.create_sheet("Predicciones_OOF")
    predictions.append(["ID", "Error porcentual (%)"])
    predictions.append([1, 25.0])

    apply_formatting(workbook)

    assert start.freeze_panes == "A2"
    assert actions["B2"].fill.fgColor.rgb.endswith("FFCDD2")
    assert len(predictions.conditional_formatting) == 1
