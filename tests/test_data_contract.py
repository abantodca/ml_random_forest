import pandas as pd
import pytest

from src.step_01_load.validation import validate_dataset


def _valid_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "KG/JR_H": [2.0, 3.0],
            "KG/JR": [16.0, 30.0],
            "H-EF": [8.0, 10.0],
            "KG/HA": [100.0, 120.0],
            "%INDUS": [10.0, 20.0],
            "DPC": [1.0, 2.0],
            "P/BAYA": [1.0, 2.0],
            "HA": [1.0, 1.0],
            "DIA_COSECHA": [1, 2],
            "FORMATO": ["A", "B"],
            "FUNDO": ["F1", "F2"],
            "FECHA": pd.to_datetime(["2024-01-01", "2024-01-02"]),
        }
    )


def test_target_business_identity_is_enforced_in_strict_mode() -> None:
    frame = _valid_frame()
    frame.loc[1, "KG/JR_H"] = 99.0

    with pytest.raises(ValueError, match="identidad"):
        validate_dataset(frame, strict=True)


def test_business_only_range_warning_does_not_block_training() -> None:
    frame = _valid_frame()
    frame.loc[1, "H-EF"] = 30.0
    frame.loc[1, "KG/JR"] = frame.loc[1, "KG/JR_H"] * 30.0

    issues = validate_dataset(frame, strict=True)

    assert any("H-EF" in issue for issue in issues)
