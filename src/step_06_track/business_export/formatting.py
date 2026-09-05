"""Formato openpyxl del Excel ejecutivo: paletas + reglas condicionales.

Aplica estilos consistentes a todas las hojas del workbook ya escrito por
los `build_*_df`. Encapsulado aqui para que cuando se ajusten colores o
reglas condicionales, no haya que tocar la logica de DataFrames.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_VERDICT_COLORS = {
    "GREEN": ("C8E6C9", "1B5E20"),
    "GREEN-2": ("DCEDC8", "33691E"),
    "AMBER": ("FFE0B2", "BF360C"),
    "RED": ("FFCDD2", "B71C1C"),
}

_SCORE_COLORS = {
    "ALTO": ("C8E6C9", "1B5E20"),
    "MEDIO": ("FFE0B2", "BF360C"),
    "BAJO": ("FFCDD2", "B71C1C"),
}

_SEVERITY_COLORS = {
    "CRÍTICO": ("FFCDD2", "B71C1C"),
    "ATENCIÓN": ("FFE0B2", "BF360C"),
    "OK": ("C8E6C9", "1B5E20"),
}


@dataclass(frozen=True)
class _Styles:
    header_fill: Any
    header_font: Any
    section_fill: Any
    section_font: Any
    block_fill: Any
    block_font: Any
    thin_border: Any


def _build_styles() -> _Styles:
    from openpyxl.styles import Border, Font, PatternFill, Side

    thin = Side(style="thin", color="E2E8F0")
    return _Styles(
        header_fill=PatternFill("solid", fgColor="0C2A4D"),
        header_font=Font(color="FFFFFF", bold=True, size=11),
        section_fill=PatternFill("solid", fgColor="EEF3FA"),
        section_font=Font(bold=True, color="0C2A4D", size=12),
        block_fill=PatternFill("solid", fgColor="C9A961"),
        block_font=Font(bold=True, color="0C2A4D", size=14),
        thin_border=Border(left=thin, right=thin, top=thin, bottom=thin),
    )


def _format_header_and_columns(ws, sheet_name: str, styles: _Styles) -> None:
    from openpyxl.styles import Alignment

    for cell in ws[1]:
        cell.fill = styles.header_fill
        cell.font = styles.header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"

    cap = 80 if sheet_name in ("Inicio", "Acciones", "Glosario") else 45
    for col_cells in ws.columns:
        max_len = max(
            (len(str(cell.value)) if cell.value is not None else 0 for cell in col_cells),
            default=10,
        )
        ws.column_dimensions[col_cells[0].column_letter].width = min(cap, max(12, max_len + 2))


def _wrap_narrative_rows(ws) -> None:
    from openpyxl.styles import Alignment

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws.row_dimensions[row[0].row].height = None


def _format_prediction_errors(ws) -> None:
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    header = [cell.value for cell in ws[1]]
    error_column = "Error porcentual (%)"
    if error_column not in header:
        return
    column_letter = get_column_letter(header.index(error_column) + 1)
    cell_range = f"{column_letter}2:{column_letter}{ws.max_row}"
    rules = (
        CellIsRule(
            operator="greaterThan",
            formula=["20"],
            fill=PatternFill("solid", fgColor="FCE4E4"),
            font=Font(color="9B1C1C", bold=True),
        ),
        CellIsRule(
            operator="between",
            formula=["10", "20"],
            fill=PatternFill("solid", fgColor="FFF5D6"),
        ),
        CellIsRule(
            operator="lessThan",
            formula=["10"],
            fill=PatternFill("solid", fgColor="E0F2EE"),
        ),
    )
    for rule in rules:
        ws.conditional_formatting.add(cell_range, rule)


def _format_summary(ws, styles: _Styles) -> None:
    for row in ws.iter_rows(min_row=2):
        if isinstance(row[0].value, str) and row[0].value.startswith("##"):
            for cell in row:
                cell.fill = styles.section_fill
                cell.font = styles.section_font


def _format_start_sheet(ws, styles: _Styles) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill

    for row in ws.iter_rows(min_row=2):
        first = row[0].value
        third = row[2].value if len(row) >= 3 else None
        if isinstance(first, str) and first.startswith("◆◆◆"):
            for cell in row[:3]:
                cell.fill = styles.block_fill
                cell.font = styles.block_font
                cell.alignment = Alignment(horizontal="left", vertical="center")
            ws.row_dimensions[row[0].row].height = 28
        if not isinstance(third, str):
            continue
        key = third.upper()
        if key in _VERDICT_COLORS:
            bg, fg = _VERDICT_COLORS[key]
            for cell in row[:3]:
                cell.fill = PatternFill("solid", fgColor=bg)
                cell.font = Font(bold=True, color=fg, size=12)
        elif key in _SCORE_COLORS:
            bg, fg = _SCORE_COLORS[key]
            row[2].fill = PatternFill("solid", fgColor=bg)
            row[2].font = Font(bold=True, color=fg, size=11)
            row[2].alignment = Alignment(horizontal="center")


def _format_actions(ws) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill

    header = [cell.value for cell in ws[1]]
    if "Severidad" not in header:
        return
    severity_index = header.index("Severidad")
    for row in ws.iter_rows(min_row=2):
        cell = row[severity_index]
        value = (cell.value or "").upper()
        color = next((colors for key, colors in _SEVERITY_COLORS.items() if key in value), None)
        if color is None:
            continue
        bg, fg = color
        cell.fill = PatternFill("solid", fgColor=bg)
        cell.font = Font(bold=True, color=fg)
        cell.alignment = Alignment(horizontal="center")


def _apply_cell_borders(ws, border) -> None:
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for cell in row:
            if cell.value not in (None, ""):
                cell.border = border


def apply_formatting(workbook) -> None:
    """Aplica estilos consistentes a todas las hojas del Excel."""
    styles = _build_styles()
    narrative_sheets = {"Inicio", "Acciones", "Glosario"}
    for sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
        if ws.max_row < 1:
            continue
        _format_header_and_columns(ws, sheet_name, styles)
        if sheet_name in narrative_sheets:
            _wrap_narrative_rows(ws)
        if sheet_name.startswith("Predicciones_"):
            _format_prediction_errors(ws)
        if sheet_name == "Resumen":
            _format_summary(ws, styles)
        if sheet_name == "Inicio":
            _format_start_sheet(ws, styles)
        if sheet_name == "Acciones":
            _format_actions(ws)
        if sheet_name != "Inicio":
            _apply_cell_borders(ws, styles.thin_border)
