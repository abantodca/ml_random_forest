"""Dispersión descriptiva entre condiciones similares; nunca modifica etiquetas."""
from __future__ import annotations

from html import escape

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

from src.config import DATE_COLUMN, NUMERIC_FEATURES, TARGET


def local_variation_report(df: pd.DataFrame) -> dict:
    """Vecinos por fundo/formato/año, sin usar Y para elegirlos.

    Cinco vecinos más todos sus empates, al menos tres, distancia Chebyshev <=1:
    cada X difiere <=25% del IQR anual (rango si IQR=0), fecha <=30 días.
    Filas incompletas se excluyen, no se imputan similitudes artificiales.
    Estadísticas descriptivas del histórico, no estimación causal ni OOF.
    """
    columns = [c for c in NUMERIC_FEATURES if c in df]
    report: dict = {"n_total": len(df), "n_valid": 0, "n_supported": 0,
                    "features": columns, "groups": [],
                    "method": "5 vecinos y empates; mínimo 3; 0.25 IQR anual por X; 30 días",
                    "interpretation": "Descriptivo: no identifica efecto persona ni corrige Y."}
    required = {DATE_COLUMN, TARGET, "FUNDO", "FORMATO"}
    if not columns or not required.issubset(df.columns):
        report["status"] = "missing_columns"
        return report
    frame = df.copy().reset_index(drop=True)
    frame[DATE_COLUMN] = pd.to_datetime(frame[DATE_COLUMN], errors="coerce")
    frame[columns + [TARGET]] = frame[columns + [TARGET]].apply(pd.to_numeric, errors="coerce")
    valid = np.isfinite(frame[columns + [TARGET]]).all(axis=1)
    frame = frame.loc[valid].dropna(subset=[DATE_COLUMN, "FUNDO", "FORMATO"]).copy()
    frame["_year"] = frame[DATE_COLUMN].dt.year
    report["n_valid"] = len(frame)
    for year, annual in frame.groupby("_year", sort=True):
        values = annual[columns]
        scale = values.quantile(.75) - values.quantile(.25)
        scale = scale.where(scale > 0, values.max() - values.min())
        scale = (scale * .25).where(scale > 0, 1.)
        for (fundo, formato), group in annual.groupby(["FUNDO", "FORMATO"], sort=True):
            row = {"year": int(year), "FUNDO": str(fundo), "FORMATO": str(formato),
                   "n": len(group), "n_supported": 0, "median_neighbor_iqr": None,
                   "median_absolute_difference": None}
            if len(group) >= 4:
                numeric = ((group[columns] - values.median()) / scale).to_numpy()
                days = (group[DATE_COLUMN] - annual[DATE_COLUMN].min()).dt.total_seconds().to_numpy() / 86400
                matrix = np.column_stack([numeric, days / 30.])
                nn = NearestNeighbors(n_neighbors=min(6, len(group)), metric="chebyshev", algorithm="kd_tree").fit(matrix)
                distances, indices = nn.kneighbors(matrix)
                target = group[TARGET].to_numpy()
                spreads, differences = [], []
                for i, (dist, idx) in enumerate(zip(distances, indices, strict=True)):
                    eligible = dist[idx != i]
                    radius = min(1., float(eligible[min(4, len(eligible) - 1)]))
                    # Incluir TODOS los empates, sin desempatar con el target/orden.
                    peers = nn.radius_neighbors(
                        matrix[i:i + 1], radius=np.nextafter(radius, np.inf),
                        return_distance=False,
                    )[0]
                    peers = peers[peers != i]
                    if len(peers) >= 3:
                        peer_y = target[peers]
                        spreads.append(float(np.quantile(peer_y, .75) - np.quantile(peer_y, .25)))
                        differences.append(float(abs(target[i] - np.median(peer_y))))
                row["n_supported"] = len(spreads)
                if spreads:
                    row["median_neighbor_iqr"] = float(np.median(spreads))
                    row["median_absolute_difference"] = float(np.median(differences))
            report["groups"].append(row)
            report["n_supported"] += row["n_supported"]
    report["status"] = "ok" if report["n_supported"] else "insufficient_neighbors"
    return report


def local_variation_html(report: dict) -> str:
    """Tabla visible del diagnóstico, también cuando falta soporte."""
    table = pd.DataFrame(report["groups"]).to_html(index=False, escape=True) if report["groups"] else "<p>Sin grupos comparables.</p>"
    return ('<section id="local-variation"><h2>Variación entre condiciones similares</h2>'
            f'<p>{escape(report["method"])}. Filas con soporte: {report["n_supported"]}'
            f' / {report["n_total"]}; completas: {report["n_valid"]}.</p>'
            '<p>IQR y diferencias expresados en KG/JR_H. La similitud depende de las '
            'variables observadas; no equivale a condiciones idénticas. Sin soporte '
            'no se concluye que haya poca variación. No se alteran etiquetas ni pesos.</p>'
            + table + '</section>')
