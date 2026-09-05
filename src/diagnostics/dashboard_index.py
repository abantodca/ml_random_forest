"""Generador de `reports/index.html` — dashboard global de reportes.

Escanea `reports/` en el momento de escribir y emite HTML estatico
autocontenido — sin fetch en runtime, porque se abre por `file://` (el nginx
que servia `reports/` se retiro; ver ADR-006). Contiene:

  - Topbar con "Latest" callouts (ultimo Winner / EDA por variedad principal).
  - Sidebar 280px AGRUPADO por VARIEDAD -> TIPO (Winner/EDA/Residuals).
    Cada grupo de variedad colapsa/expande; muestra los 3 mas recientes
    por default y "Ver todos N" al pie. Search input filtra in-place.
  - Iframe central que carga el HTML seleccionado al click. Pre-selecciona
    el Winner mas reciente (caso comun: usuario abre dashboard tras un
    training y quiere ver el ultimo).
  - Boton Refresh con cache-buster (regenera la pagina con ?t=<ts>) por si
    el navegador cachea el archivo entre runs.

Categorizacion (regex sobre filename):
    EDA_<variety>_<YYYY-MM-DD_HH-MM>.html        -> EDA
    Winner_<variety>_<YYYY-MM-DD_HH-MM-SS>.html  -> Winner por-run
    Winner_<variety>.html                         -> Winner legacy (sin ts)
    residuals_<variety>_<run>.html                -> Residual diagnostics
    Winner_<variety>_*.xlsx                       -> Excel ejecutivo
    *.xlsx / *.json                               -> grupo "Sin variedad"

Se abre con file:// desde `reports/index.html` (no hay servidor estatico: el
reporte del campeon se consulta en la UI y como artifact del run en MLflow).

Uso manual:
    python -m src.diagnostics.dashboard_index
    docker compose run --rm --no-deps --entrypoint python trainer \\
      -m src.diagnostics.dashboard_index

Llamado automaticamente por `variety_runner.train_variety` al final del
training (despues del register MLflow) para que el index siempre refleje
los runs nuevos sin pasos manuales.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path

from src.diagnostics._dashboard_assets import CSS as _CSS
from src.diagnostics._dashboard_assets import JS as _JS

logger = logging.getLogger(__name__)


@dataclass
class ReportFile:
    filename: str
    kind: str
    variety: str | None
    label: str
    sub: str
    ext: str
    mtime: datetime


_RE_EDA = re.compile(r"^EDA_(.+?)_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})$")
_RE_WINNER_TS = re.compile(r"^Winner_(.+?)_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})(?:-(\d{2}))?$")
_RE_WINNER_LEGACY = re.compile(r"^Winner_(.+?)$")
_RE_RESID = re.compile(r"^residuals_(.+?)_(.+)$")


def _report(
    path: Path,
    *,
    kind: str,
    variety: str | None,
    label: str,
    sub: str = "",
) -> ReportFile:
    return ReportFile(
        filename=path.name,
        kind=kind,
        variety=variety,
        label=label,
        sub=sub,
        ext=path.suffix.lstrip(".").lower(),
        mtime=datetime.fromtimestamp(path.stat().st_mtime),
    )


def _classify_eda(path: Path, base: str) -> ReportFile:
    match = _RE_EDA.match(base)
    if match is None:
        return _report(path, kind="eda", variety=None, label=base)
    label = f"{match.group(2)} {match.group(3)}:{match.group(4)}"
    return _report(path, kind="eda", variety=match.group(1), label=label)


def _classify_winner(path: Path, base: str, *, kind: str) -> ReportFile | None:
    sub = "Excel ejecutivo" if kind == "excel" else ""
    match = _RE_WINNER_TS.match(base)
    if match is not None:
        seconds = match.group(5) or "00"
        label = f"{match.group(2)} {match.group(3)}:{match.group(4)}:{seconds}"
        return _report(path, kind=kind, variety=match.group(1), label=label, sub=sub)

    match = _RE_WINNER_LEGACY.match(base)
    if match is None:
        return None
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    legacy_sub = sub or "Winner sin run-id"
    return _report(
        path,
        kind=kind,
        variety=match.group(1),
        label=mtime.strftime("%Y-%m-%d %H:%M") + " (legacy)",
        sub=legacy_sub,
    )


def _classify_residual(path: Path, base: str) -> ReportFile | None:
    match = _RE_RESID.match(base)
    if match is None:
        return None
    return _report(
        path,
        kind="resid",
        variety=match.group(1),
        label=match.group(2),
        sub="Diagnostico residuales",
    )


def _classify(path: Path) -> ReportFile | None:
    """Devuelve un ReportFile si el archivo encaja en algun grupo, sino None."""
    name = path.name
    if name in ("index.html", "index_static.html") or name.startswith("."):
        return None
    if not path.is_file():
        return None

    base = name.rsplit(".", 1)[0]
    ext = path.suffix.lstrip(".").lower()
    if name.startswith("EDA_") and ext == "html":
        return _classify_eda(path, base)

    if name.startswith("Winner_") and ext == "html":
        return _classify_winner(path, base, kind="winner")

    if name.startswith("Winner_") and ext == "xlsx":
        return _classify_winner(path, base, kind="excel")

    if name.startswith("residuals_") and ext == "html":
        return _classify_residual(path, base)

    return None


@dataclass
class VarietyBucket:
    variety: str
    winners: list[ReportFile] = field(default_factory=list)
    edas: list[ReportFile] = field(default_factory=list)
    resids: list[ReportFile] = field(default_factory=list)
    excels: list[ReportFile] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.winners) + len(self.edas) + len(self.resids) + len(self.excels)


@dataclass
class ScanResult:
    by_variety: dict[str, VarietyBucket]

    @property
    def total(self) -> int:
        return sum(b.total for b in self.by_variety.values())


def scan_reports(reports_dir: Path) -> ScanResult:
    if not reports_dir.exists():
        return ScanResult({})

    by_var: dict[str, VarietyBucket] = {}

    for p in reports_dir.iterdir():
        rf = _classify(p)
        if rf is None or not rf.variety:
            continue
        bucket = by_var.setdefault(rf.variety, VarietyBucket(rf.variety))
        if rf.kind == "winner":
            bucket.winners.append(rf)
        elif rf.kind == "eda":
            bucket.edas.append(rf)
        elif rf.kind == "resid":
            bucket.resids.append(rf)
        elif rf.kind == "excel":
            bucket.excels.append(rf)

    for b in by_var.values():
        for items in (b.winners, b.edas, b.resids, b.excels):
            items.sort(key=lambda x: x.mtime, reverse=True)

    return ScanResult(by_var)


def _render_item(rf: ReportFile, *, hidden: bool = False) -> str:
    ext_class = rf.ext if rf.ext in {"html", "xlsx", "json"} else "other"
    sub_html = ""
    if rf.sub:
        sub_html = f'<div class="item-sub">{escape(rf.sub)}</div>'
    extra_class = " hidden-extra" if hidden else ""
    return (
        f'<div class="item{extra_class}" data-href="{escape(rf.filename)}" '
        f'data-search="{escape((rf.variety or "") + " " + rf.label + " " + rf.sub).lower()}" '
        f'onclick="loadReport(this)">'
        f'<span class="ext {ext_class}">{escape(rf.ext.upper())}</span>'
        f'<div class="item-body">'
        f'<div class="item-name">{escape(rf.label)}</div>'
        f"{sub_html}</div></div>"
    )


def _render_kind_block(
    label: str, icon: str, items: list[ReportFile], *, collapse_after: int = 3
) -> str:
    if not items:
        return ""
    visible = items[:collapse_after]
    extra = items[collapse_after:]
    items_html = "".join(_render_item(it) for it in visible)
    items_html += "".join(_render_item(it, hidden=True) for it in extra)
    show_more = ""
    if extra:
        show_more = (
            f'<div class="show-more expand" onclick="toggleExtra(this)">'
            f"+ Ver {len(extra)} mas &#x25BC;</div>"
            f'<div class="show-more collapse" onclick="toggleExtra(this)">'
            f"- Colapsar &#x25B2;</div>"
        )
    return (
        f'<div class="kind-block">'
        f'<div class="kind-header">'
        f"<span>{icon} {escape(label)}</span>"
        f'<span class="kbadge">{len(items)}</span>'
        f"</div>"
        f"{items_html}"
        f"{show_more}"
        f"</div>"
    )


def _render_variety_block(b: VarietyBucket) -> str:
    body = ""
    body += _render_kind_block("Winners", "&#x1F3C6;", b.winners)
    body += _render_kind_block("EDA", "&#x1F4CA;", b.edas)
    body += _render_kind_block("Residuals", "&#x1F52C;", b.resids)
    body += _render_kind_block("Excel", "&#x1F4D1;", b.excels)
    return (
        f'<div class="variety-block" data-variety="{escape(b.variety)}">'
        f'<div class="variety-header" onclick="toggleVariety(this.parentElement)">'
        f'<span class="name"><span class="icon-folder">&#x1F4C2;</span>'
        f"{escape(b.variety)}</span>"
        f'<span><span class="badge">{b.total}</span> '
        f'<span class="arrow">&#x25BC;</span></span>'
        f"</div>"
        f'<div class="variety-body">{body}</div>'
        f"</div>"
    )


def _latest_pill(scan: ScanResult) -> str:
    """Pill 'Latest' del Winner mas reciente entre todas las variedades."""
    latest: ReportFile | None = None
    for b in scan.by_variety.values():
        if b.winners and (latest is None or b.winners[0].mtime > latest.mtime):
            latest = b.winners[0]
    if not latest:
        return ""
    return (
        f'<a class="latest-pill" href="#" data-href="{escape(latest.filename)}" '
        f'onclick="loadFromTopbar(event, this)">'
        f'<span class="dot"></span>'
        f"<span>Latest: <b>{escape(latest.variety or '?')}</b> &middot; "
        f"{escape(latest.label)}</span></a>"
    )


def _initial_href(scan: ScanResult) -> str:
    """Pre-selecciona el Winner mas reciente. Si no hay, primer EDA."""
    latest_winner: ReportFile | None = None
    for b in scan.by_variety.values():
        if b.winners and (latest_winner is None or b.winners[0].mtime > latest_winner.mtime):
            latest_winner = b.winners[0]
    if latest_winner:
        return latest_winner.filename
    for b in scan.by_variety.values():
        if b.edas:
            return b.edas[0].filename
    return ""


def render_dashboard(scan: ScanResult) -> str:
    ts_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    initial = _initial_href(scan)

    if scan.total == 0:
        sidebar_body = (
            '<div class="empty-sidebar">No hay reportes aun.<br><br>'
            "Corre <code>task train VARIETIES=POP TUNING=smoke</code> "
            "para generar.</div>"
        )
    else:

        def _sort_key(b: VarietyBucket) -> datetime:
            for items in (b.winners, b.edas, b.resids, b.excels):
                if items:
                    return items[0].mtime
            return datetime.min

        ordered = sorted(scan.by_variety.values(), key=_sort_key, reverse=True)
        sidebar_body = "".join(_render_variety_block(b) for b in ordered)

    js = _JS.replace("__INITIAL__", escape(initial)) if initial else _JS

    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<title>ml_training - Reports Dashboard</title>
<style>{_CSS}</style>
</head>
<body>
<header class="topbar">
  <div class="brand">ml_training <small>- Reports Dashboard</small></div>
  <div class="topbar-actions">
    {_latest_pill(scan)}
    <span class="count">{scan.total} reporte{"" if scan.total == 1 else "s"}
      &middot; {escape(ts_now)}</span>
    <button class="refresh-btn" onclick="refreshDashboard()">&#x21BB; Refresh</button>
  </div>
</header>
<main class="layout">
  <aside class="sidebar">
    <div class="search-box">
      <input id="search" type="search" placeholder="Buscar reporte...">
    </div>
    {sidebar_body}
  </aside>
  <section class="content" id="content">
    <div class="placeholder">
      <div class="big">&#x1F4CA;</div>
      <h2>Selecciona un reporte</h2>
      <p>El sidebar agrupa los reportes por <b>variedad</b> y luego por tipo
      (Winners, EDA, Residuals, Excel).</p>
      <p>Cada training acumula un Winner por-run con su timestamp.</p>
    </div>
  </section>
</main>
<script>{js}</script>
</body>
</html>"""


def write_dashboard(reports_dir: Path, *, filename: str = "index.html") -> Path:
    """Escanea reports_dir y escribe reports_dir/<filename>. Devuelve el path.

    Default `filename='index.html'`: es el index que se abre por `file://`.
    Pasar un filename distinto si se quiere cohabitar con otro index
    (ej. 'index_static.html' para snapshot archivable).
    """
    scan = scan_reports(reports_dir)
    html = render_dashboard(scan)
    out = reports_dir / filename
    tmp = reports_dir / f"{filename}.tmp.{os.getpid()}"
    tmp.write_text(html, encoding="utf-8")
    os.replace(tmp, out)
    logger.info(f"Dashboard regenerado: {out} ({scan.total} reportes indexados)")
    return out


def _main() -> int:
    parser = argparse.ArgumentParser(description="Genera reports/index.html")
    parser.add_argument(
        "--reports-dir",
        default=None,
        help="Override del directorio reports/ (default: config.REPORTS_DIR)",
    )
    parser.add_argument(
        "--filename",
        default="index.html",
        help="Nombre del archivo de salida (default: index.html)",
    )
    args = parser.parse_args()

    if args.reports_dir:
        reports_dir = Path(args.reports_dir)
    else:
        from src.config import REPORTS_DIR

        reports_dir = REPORTS_DIR

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = write_dashboard(reports_dir, filename=args.filename)
    print(f"\n  Dashboard: file://{out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
