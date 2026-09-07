import numpy as np
import pandas as pd

from src.diagnostics.local_variation import local_variation_html, local_variation_report


def data():
    return pd.DataFrame({'FUNDO': ['A'] * 8, 'FORMATO': ['G'] * 8,
                         'FECHA': pd.date_range('2024-01-01', periods=8),
                         'KG/HA': [100.] * 8, 'KG/JR_H': np.arange(8.)})


def test_similar_conditions_are_visible_without_mutation():
    df = data()
    before = df.copy(deep=True)
    r = local_variation_report(df)
    assert r['n_supported'] == 8
    assert r['groups'][0]['median_neighbor_iqr'] > 0
    assert 'Variación entre condiciones similares' in local_variation_html(r)
    pd.testing.assert_frame_equal(df, before)
    df['KG/JR_H'] = 1.
    r = local_variation_report(df)
    assert r['n_supported'] == 8
    assert r['groups'][0]['median_neighbor_iqr'] == 0


def test_groups_years_missing_and_self_cannot_supply_support():
    df = data()
    df.loc[4:, 'FUNDO'] = 'B'
    df.loc[3, 'KG/HA'] = np.nan
    df.loc[7, 'FECHA'] = pd.Timestamp('2025-01-01')
    r = local_variation_report(df)
    assert r['n_valid'] == 7
    assert r['n_supported'] == 0
    assert r['status'] == 'insufficient_neighbors'


def test_distant_dates_are_not_forced_neighbors():
    df = data()
    df['FECHA'] = pd.date_range('2024-01-01', periods=8, freq='40D')
    assert local_variation_report(df)['n_supported'] == 0
