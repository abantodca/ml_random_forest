"""Capa de presentación del experimento de ruteo de variedades a anclas.

Complemento de `variety_routing.py` (lógica estable, sin dependencias de dibujo):
acá vive todo lo que *renderiza* — paleta, tema matplotlib, los cuatro gráficos
del notebook y el tablero HTML. Separado a propósito para que el módulo de
lógica siga siendo importable y testeable sin arrastrar matplotlib.

    Sistema de diseño   paleta · apply_pro_theme · helpers privados de ejes
    Gráficos            plot_viability_chart · plot_group_composition
                        plot_assignment_chart · plot_k_sweep
    Tablero             render_decision_html
"""
from __future__ import annotations

from datetime import datetime

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
from variety_routing import KSweepResult, classify_viability

# ── Paleta (slate + teal/sky, sobria y de alto contraste) ──
INK = "#0f172a"  # texto principal (slate-900)
MUTED = "#64748b"  # subtítulos, notas, ejes (slate-500)
FAINT = "#94a3b8"  # detalle terciario (slate-400)
GRID = "#eef2f7"  # rejilla horizontal muy tenue
SPINE = "#cbd5e1"  # eje base suave
C_OWN = "#0d9488"  # teal-600 — filas propias del ancla
C_ASSIGN = "#7dd3fc"  # sky-300  — filas heredadas (ruteadas)
C_ANCHOR_EDGE = "#0f766e"  # borde de barras-ancla

# Viabilidad: versión refinada de las zonas de variety_routing (mismos cortes,
# tonos sobrios). La clave es el `label` que devuelve classify_viability().
VIAB_COLOR = {
    "✓ Robusto": "#10b981",  # emerald-500
    "~ Básico": "#f59e0b",  # amber-500
    "⚠ Mínimo": "#fb923c",  # orange-400
    "✗ Insuficiente": "#f43f5e",  # rose-500
}

THRESHOLD_LINES = [
    {"key": "robust", "color": "#059669", "label": "Robusto"},
    {"key": "moderate", "color": "#d97706", "label": "Básico"},
    {"key": "conservative", "color": "#e11d48", "label": "Mínimo absoluto"},
]

# Colores de la columna "decisión" del tablero de ruteo predictivo (#6).
DECISION_COLOR = {
    "ancla": "#0ea5e9",
    "bueno": "#059669",
    "aceptable": "#84cc16",
    "revisar": "#f59e0b",
}


# ── Sistema de diseño ──
def apply_pro_theme() -> None:
    """Tema matplotlib global: tipografía limpia, ejes suaves, sin ruido."""
    plt.rcParams.update(
        {
            "figure.dpi": 120,
            "savefig.dpi": 150,
            "savefig.bbox": "tight",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "font.family": "DejaVu Sans",
            "font.size": 11,
            "axes.titlesize": 15,
            "axes.labelsize": 11,
            "axes.labelcolor": MUTED,
            "axes.edgecolor": SPINE,
            "axes.linewidth": 1.0,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelsize": 10,
            "ytick.labelsize": 10,
            "text.color": INK,
            "axes.grid": False,
            "legend.frameon": False,
            "legend.fontsize": 10,
        }
    )


def _fmt_k(n, _pos=None) -> str:
    """1234 → '1.2k'; <1000 → entero. Para ejes y etiquetas."""
    n = float(n)
    if abs(n) >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return f"{int(round(n))}"


def _despine(ax, left: bool = False) -> None:
    """Quita marco superior/derecho (y opcionalmente izquierdo) y ticks duros."""
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    if not left:
        ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.tick_params(length=0)


def _ygrid(ax, fmt_k: bool = True) -> None:
    """Rejilla horizontal tenue por detrás de las barras."""
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=GRID, linewidth=1.2)
    ax.xaxis.grid(False)
    if fmt_k:
        ax.yaxis.set_major_formatter(FuncFormatter(_fmt_k))


def _titles(ax, title: str, subtitle: str | None = None) -> None:
    """Título en negrita alineado a la izquierda + subtítulo apagado."""
    ax.set_title(title, fontsize=15, fontweight="bold", color=INK, loc="left", pad=26)
    if subtitle:
        ax.annotate(
            subtitle,
            xy=(0, 1),
            xytext=(0, 8),
            xycoords="axes fraction",
            textcoords="offset points",
            fontsize=10.5,
            color=MUTED,
            va="bottom",
            ha="left",
        )


def _footnote(fig, text: str) -> None:
    """Pie de figura tipo 'fuente / N' alineado a la izquierda."""
    fig.text(0.01, 0.005, text, fontsize=8.5, color=FAINT, ha="left", va="bottom")


def _add_threshold_lines(ax, thresholds: dict) -> None:
    """Líneas de umbral de viabilidad (tenues; el valor va en la leyenda)."""
    for tl in THRESHOLD_LINES:
        ax.axhline(
            y=thresholds[tl["key"]],
            color=tl["color"],
            linestyle=(0, (5, 4)),
            linewidth=1.3,
            alpha=0.7,
            zorder=2,
        )


def _threshold_handles(thresholds: dict) -> list[Line2D]:
    """Handles de leyenda para los umbrales, con el valor incluido.

    El valor va en la leyenda (y no sobre la línea) para no chocar con las barras.
    """
    return [
        Line2D(
            [0],
            [0],
            color=tl["color"],
            linestyle=(0, (5, 4)),
            linewidth=1.3,
            label=f"Umbral {tl['label'].lower()} · ≥{_fmt_k(thresholds[tl['key']])}",
        )
        for tl in THRESHOLD_LINES
    ]


def _viability_handles() -> list[Patch]:
    """Handles de leyenda para las cuatro zonas de viabilidad."""
    return [Patch(facecolor=color, label=label) for label, color in VIAB_COLOR.items()]


# ── Gráficos ──
def plot_viability_chart(summary_df: pd.DataFrame, thresholds: dict) -> None:
    """Barras: cada variedad frente a los umbrales de modelo individual."""
    df = summary_df.sort_values("n_filas", ascending=False).reset_index(drop=True)
    colors = [VIAB_COLOR[classify_viability(n, thresholds)["label"]] for n in df["n_filas"]]

    fig, ax = plt.subplots(figsize=(15, 7))
    bars = ax.bar(
        range(len(df)),
        df["n_filas"],
        color=colors,
        width=0.74,
        edgecolor="white",
        linewidth=0.6,
        zorder=3,
    )
    ax.set_xticks(range(len(df)))
    ax.set_xticklabels(df["variedad"], rotation=45, ha="right", fontsize=9)
    ax.margins(x=0.01)
    _despine(ax)
    _ygrid(ax)
    _add_threshold_lines(ax, thresholds)
    for rect, n in zip(bars, df["n_filas"], strict=True):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            rect.get_height(),
            _fmt_k(n),
            ha="center",
            va="bottom",
            fontsize=8,
            color=MUTED,
        )
    ax.set_ylabel("Filas disponibles")
    ax.set_ylim(0, df["n_filas"].max() * 1.12)
    _titles(
        ax,
        "Viabilidad de entrenamiento por variedad",
        "Filas por variedad frente a los umbrales de un modelo individual (LightGBM)",
    )
    ax.legend(
        handles=_viability_handles() + _threshold_handles(thresholds),
        loc="upper right",
        ncol=2,
        handlelength=1.4,
        columnspacing=1.4,
        labelcolor=INK,
    )
    _footnote(
        fig,
        f"Fuente: DB-HISTORICA.xlsx  ·  {len(df)} variedades  ·  {df['n_filas'].sum():,} filas",
    )
    plt.tight_layout()
    plt.show()


def plot_group_composition(group_summary: pd.DataFrame) -> None:
    """Barras apiladas: datos propios del ancla + datos heredados de las ruteadas."""
    gs = group_summary.reset_index(drop=True)
    x = range(len(gs))
    fig, ax = plt.subplots(figsize=(16, 8))
    ax.bar(
        x,
        gs["filas_propias"],
        color=C_OWN,
        width=0.70,
        edgecolor="white",
        linewidth=0.7,
        zorder=3,
        label="Datos propios del ancla",
    )
    ax.bar(
        x,
        gs["filas_asignadas"],
        bottom=gs["filas_propias"].values,
        color=C_ASSIGN,
        width=0.70,
        edgecolor="white",
        linewidth=0.7,
        zorder=3,
        label="Datos heredados (variedades ruteadas)",
    )

    ax.set_xticks(list(x))
    ax.set_xticklabels(gs["ancla"], rotation=30, ha="right", fontsize=10.5, color=INK)
    ax.margins(x=0.015)
    _despine(ax)
    _ygrid(ax)
    ax.set_ylim(0, gs["total"].max() * 1.12)

    for i, row in gs.iterrows():
        ax.text(
            i,
            row["total"],
            f"  {row['total']:,}  ",
            ha="center",
            va="bottom",
            fontsize=10,
            fontweight="bold",
            color=INK,
        )
        if row["n_asignadas"] > 0:
            seg_mid = row["filas_propias"] + row["filas_asignadas"] / 2
            big = row["filas_asignadas"] > gs["total"].max() * 0.07
            ax.text(
                i,
                seg_mid if big else row["total"] - gs["total"].max() * 0.04,
                f"+{row['n_asignadas']}",
                ha="center",
                va="center",
                fontsize=8.5,
                fontweight="700",
                color="#075985" if big else MUTED,
            )

    ax.set_ylabel("Filas de entrenamiento")
    _titles(
        ax,
        "Composición de cada grupo de entrenamiento",
        "Verde: datos propios del ancla   ·   Azul: datos heredados de las variedades ruteadas a ella  "
        "(+N = variedades aportadas)",
    )
    ax.legend(loc="upper right", handlelength=1.4, labelcolor=INK)
    _footnote(
        fig,
        f"{len(gs)} anclas  ·  {gs['total'].sum():,} filas de entrenamiento  ·  "
        f"{int(gs['n_asignadas'].sum())} variedades ruteadas",
    )
    plt.tight_layout()
    plt.show()


def plot_assignment_chart(final_result: pd.DataFrame, thresholds: dict) -> None:
    """Barras por variedad (color = viabilidad) con el ancla destino anotada."""
    plot_df = final_result.sort_values("n_filas", ascending=False).reset_index(drop=True)
    is_anchor = plot_df["variedad"] == plot_df["entrena_con"]
    colors = [VIAB_COLOR[classify_viability(n, thresholds)["label"]] for n in plot_df["n_filas"]]
    edges = [C_ANCHOR_EDGE if a else "white" for a in is_anchor]
    widths = [1.6 if a else 0.6 for a in is_anchor]
    labels = [f"⚓ {v}" if a else v for v, a in zip(plot_df["variedad"], is_anchor, strict=True)]

    fig, ax = plt.subplots(figsize=(18, 8))
    ax.bar(
        range(len(plot_df)),
        plot_df["n_filas"],
        color=colors,
        width=0.74,
        edgecolor=edges,
        linewidth=widths,
        zorder=3,
    )
    ax.set_xticks(range(len(plot_df)))
    ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=8.5)
    ax.margins(x=0.008)
    _despine(ax)
    _ygrid(ax)
    _add_threshold_lines(ax, thresholds)
    ax.set_ylim(0, plot_df["n_filas"].max() * 1.16)

    for i, (_, row) in enumerate(plot_df.iterrows()):
        if row["variedad"] != row["entrena_con"]:
            ax.annotate(
                f"→ {row['entrena_con']}",
                xy=(i, row["n_filas"]),
                xytext=(0, 6),
                textcoords="offset points",
                ha="left",
                va="bottom",
                fontsize=6.8,
                fontweight="700",
                color="#334155",
                rotation=68,
                bbox={
                    "boxstyle": "round,pad=0.18",
                    "facecolor": "#f8fafc",
                    "edgecolor": "#e2e8f0",
                    "linewidth": 0.6,
                },
            )

    ax.set_ylabel("Filas disponibles")
    _titles(
        ax,
        "Asignación de variedades a anclas",
        "Cada variedad por su viabilidad individual · ⚓ = ancla (modelo propio) · → ancla que la entrena",
    )
    anchor_handle = Line2D(
        [0],
        [0],
        marker="s",
        linestyle="none",
        markersize=9,
        markerfacecolor="#e2e8f0",
        markeredgecolor=C_ANCHOR_EDGE,
        markeredgewidth=1.6,
        label="⚓ Ancla (borde teal)",
    )
    ax.legend(
        handles=[*_viability_handles(), anchor_handle, *_threshold_handles(thresholds)],
        loc="upper right",
        ncol=2,
        handlelength=1.4,
        columnspacing=1.4,
        labelcolor=INK,
    )
    n_anchor = int(is_anchor.sum())
    _footnote(
        fig,
        f"{len(plot_df)} variedades  ·  {n_anchor} anclas  ·  {len(plot_df) - n_anchor} ruteadas",
    )
    plt.tight_layout()
    plt.show()


def plot_k_sweep(sweep: KSweepResult) -> None:
    """Curva silhouette vs k: ¿hay estructura de clusters natural?"""
    ks, sils = sweep.k_range, sweep.silhouettes
    fig, ax = plt.subplots(figsize=(11, 4.8))

    # Zona "sin estructura de clusters" (silhouette ≤ 0) sombreada muy tenue
    ax.axhspan(min(min(sils), -0.02) - 0.02, 0.0, color="#fef2f2", zorder=0)
    ax.axhline(0.0, color=SPINE, linewidth=1.0, zorder=1)

    ax.plot(ks, sils, color="#0f766e", linewidth=2.4, zorder=4)
    ax.fill_between(ks, sils, 0, color="#0d9488", alpha=0.08, zorder=2)
    ax.scatter(ks, sils, s=42, color="white", edgecolor="#0f766e", linewidth=1.8, zorder=5)

    # Resaltar k óptimo y k actual
    ax.scatter(
        [sweep.best_k],
        [sweep.best_silhouette],
        s=130,
        color="#10b981",
        edgecolor="white",
        linewidth=1.6,
        zorder=6,
    )
    ax.annotate(
        f"óptimo · k={sweep.best_k}  ({sweep.best_silhouette:+.3f})",
        xy=(sweep.best_k, sweep.best_silhouette),
        xytext=(0, 12),
        textcoords="offset points",
        ha="center",
        fontsize=9,
        fontweight="700",
        color="#047857",
    )
    ax.axvline(sweep.k_current, color="#f59e0b", linestyle=(0, (4, 4)), linewidth=1.4, zorder=3)
    ax.annotate(
        f"k actual = {sweep.k_current}",
        xy=(sweep.k_current, ax.get_ylim()[0]),
        xytext=(4, 6),
        textcoords="offset points",
        ha="left",
        va="bottom",
        fontsize=9,
        fontweight="700",
        color="#b45309",
    )

    ax.set_xlabel("k (número de grupos)")
    ax.set_ylabel("Silhouette global")
    ax.set_xticks(ks)
    _despine(ax, left=True)
    _ygrid(ax, fmt_k=False)
    _titles(
        ax,
        "Barrido de k — ¿hay estructura de clusters natural?",
        "Silhouette sobre todas las observaciones · zona roja = sin estructura (≤ 0) → es ruteo a donante, no clustering",
    )
    _footnote(
        fig,
        f"KMeans (n_init=10) sobre {sweep.n_observations:,} observaciones escaladas  ·  "
        f"k = {ks[0]}..{ks[-1]}",
    )
    plt.tight_layout()
    plt.show()


# ── Tablero HTML ──
_HTML_CSS = """
 * { box-sizing:border-box } body { font-family:-apple-system,Segoe UI,Roboto,sans-serif; margin:0; background:#f8fafc; color:#0f172a }
 .wrap { max-width:1200px; margin:0 auto; padding:32px 24px }
 h1 { margin:0 0 4px; font-size:25px } .sub { color:#64748b; margin-bottom:22px; font-size:13px }
 .kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:24px }
 .kpi { background:white; border:1px solid #e2e8f0; border-radius:10px; padding:16px; text-align:center }
 .kpi-v { font-size:20px; font-weight:700 } .kpi-l { font-size:11px; color:#64748b; text-transform:uppercase; letter-spacing:.04em; margin-top:4px }
 .card { background:white; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:22px }
 h2 { font-size:17px; margin:0 0 10px } table { width:100%; border-collapse:collapse; font-size:14px }
 th,td { text-align:left; padding:8px 10px; border-bottom:1px solid #e2e8f0 }
 th { background:#f1f5f9; font-size:12px; text-transform:uppercase; letter-spacing:.03em }
 .pill { color:white; padding:2px 10px; border-radius:999px; font-size:12px; font-weight:600; text-transform:capitalize }
 code { background:#f1f5f9; padding:1px 6px; border-radius:4px; font-size:12px } small { color:#64748b }
 .foot { color:#64748b; font-size:12px; margin-top:18px; line-height:1.7 }
"""


def _gain_cell(row) -> str:
    """Celda 'ganancia': ▲ verde si heredar mejora, ▼ rojo si empeora."""
    if row["decision"] == "ancla":
        return "<small>—</small>"
    gain = row["ganancia"]
    if pd.isna(gain):
        return "<small>sin data propia</small>"
    if gain > 0:
        return f"<span style='color:#059669;font-weight:600'>▲ {gain:.1f} pp</span>"
    return f"<span style='color:#dc2626;font-weight:600'>▼ {abs(gain):.1f} pp</span>"


def _routing_row_html(row, cliff_by_variety: dict) -> str:
    is_anchor = row["decision"] == "ancla"
    ratio = "—" if is_anchor else f"{row['ratio']:.2f}×"
    own = "—"
    if not is_anchor and pd.notna(row["mape_propio"]):
        own = f"{row['mape_propio']:.1f}%"
    cliff_val = cliff_by_variety.get(row["variedad"])
    cliff = f"{cliff_val:.2f}" if cliff_val is not None and pd.notna(cliff_val) else "—"
    pill = f"<span class='pill' style='background:{DECISION_COLOR[row['decision']]}'>{row['decision']}</span>"
    return (
        f"<tr><td><code>{row['variedad']}</code></td><td><code>{row['entrena_con']}</code></td>"
        f"<td>{int(row['n'])}</td><td>{row['mape_oos']:.1f}%</td><td>{own}</td>"
        f"<td>{_gain_cell(row)}</td><td>{ratio}</td><td><small>{cliff}</small></td>"
        f"<td>{pill}</td></tr>"
    )


def render_decision_html(
    routing_df: pd.DataFrame,
    stats: dict,
    *,
    anchors: list,
    baseline: float,
    cliff_by_variety: dict,
    silhouette_obs: float,
    n_observations: int,
    generated_at: str | None = None,
) -> str:
    """Tablero HTML de la decisión de ruteo (KPIs + tabla variedad → ancla).

    `stats` es la salida de `variety_routing.summarize_routing`; `cliff_by_variety`
    mapea variedad → max|Cliff's delta| (diagnóstico distribucional de #5.1).
    """
    now = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    total = stats["n_total"]
    kpis = [
        ("Variedades", f"{total}"),
        ("Anclas (modelo propio)", f"{stats['n_anchor']}"),
        ("Ruteadas", f"{stats['n_routed']}"),
        ("Confiables", f"{stats['n_reliable']}/{total}"),
        ("A revisar", f"{stats['n_review']}"),
        ("Ganancia media al heredar", f"{stats['mean_gain']:+.1f} pp"),
        ("MAPE típico ancla (proxy)", f"{baseline:.1f}%"),
        ("Estructura (diagnóstico)", "sin clusters" if silhouette_obs <= 0.25 else "clusters"),
    ]
    kpi_html = "".join(
        f"<div class='kpi'><div class='kpi-v'>{value}</div><div class='kpi-l'>{label}</div></div>"
        for label, value in kpis
    )
    rows_html = "".join(
        _routing_row_html(row, cliff_by_variety) for _, row in routing_df.iterrows()
    )

    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Ruteo a anclas — {now}</title><style>{_HTML_CSS}</style></head><body><div class="wrap">
 <h1>Decisión de ruteo a anclas (donante)</h1>
 <div class="sub">Generado el {now} · <b>metodología: transferencia / ruteo a donante</b> (no clustering) ·
  decisión por <b>MAPE out-of-sample</b> · {len(anchors)} anclas · features proxy (sin lags)</div>
 <div class="kpis">{kpi_html}</div>
 <div class="card">
  <h2>Ruteo variedad → ancla (decisión por error de pronóstico)</h2>
  <p style="color:#64748b;font-size:13px;margin:0 0 10px">
   <b>MAPE OOS</b>: error del modelo del ancla sobre la variedad · <b>MAPE propio</b>: error de su modelo
   individual (CV) · <b>Ganancia</b>: puntos de MAPE que se ahorran al heredar (▲ = heredar mejora) ·
   <b>×baseline</b>: veces el MAPE típico de un ancla ({baseline:.1f}%) · <b>|Cliff|</b>: diagnóstico distribucional</p>
  <table><thead><tr><th>Variedad</th><th>Entrena con</th><th>n</th><th>MAPE OOS</th>
   <th>MAPE propio</th><th>Ganancia</th><th>×baseline</th><th>|Cliff|</th><th>Decisión</th></tr></thead>
   <tbody>{rows_html}</tbody></table>
 </div>
 <div class="foot">
  <b>Qué se gana (columna Ganancia):</b> cuánto baja el error al usar el modelo del ancla en vez del
  modelo propio de la variedad. Las chicas casi siempre ganan porque su data sola no alcanza para un
  modelo bueno.<br><br>
  <b>Leyenda:</b>
  <span class='pill' style='background:{DECISION_COLOR["ancla"]}'>ancla</span> modelo propio ·
  <span class='pill' style='background:{DECISION_COLOR["bueno"]}'>bueno</span> MAPE ≤ 1.5× baseline ·
  <span class='pill' style='background:{DECISION_COLOR["aceptable"]}'>aceptable</span> ≤ 2.0× ·
  <span class='pill' style='background:{DECISION_COLOR["revisar"]}'>revisar</span> &gt; 2.0× (distinta + poca data → mejores features / más datos)
  <br><br><b>Estructura:</b> silhouette {silhouette_obs:+.3f} sobre {n_observations:,} obs → no hay clusters naturales
  (esperado: es ruteo a donante, no clustering). MAPE proxy (sin lag features); con el pipeline real baja.
 </div>
</div></body></html>"""
