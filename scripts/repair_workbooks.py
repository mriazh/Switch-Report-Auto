"""Repair historical output workbooks: blacken theme=1 borders, fix typos,
and re-apply dynamic CPU/Mem checkmark fills."""
from __future__ import annotations
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from openpyxl import load_workbook
from openpyxl.styles import Side, Border, PatternFill
from switch_report.excel_writer import _LOW_FILL, _MEDIUM_FILL, _HIGH_FILL, _NO_FILL

_LOW, _MEDIUM = 0.35, 0.65


def _is_theme1(color):
    return color is not None and getattr(color, "type", None) == "theme" and getattr(color, "theme", None) == 1


def _blacken_borders(wb):
    n = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                b = cell.border
                new = {}
                changed = False
                for name in ("left", "right", "top", "bottom", "diagonal"):
                    side = getattr(b, name)
                    if side is not None and side.style and _is_theme1(side.color):
                        new[name] = Side(style=side.style, color="FF000000")
                        changed = True
                    else:
                        new[name] = side
                if changed:
                    cell.border = Border(**new)
                    n += 1
    return n


def _fix_typos(value):
    if not isinstance(value, str):
        return value
    def repl(m):
        word = m.group(0)
        # preserve leading capitalization
        if word and word[0].isupper():
            return word[0] + word[1:].lower().replace("hight", "high").replace("mediur", "medium")
        return word.lower().replace("hight", "high").replace("mediur", "medium")
    # simpler targeted replacements preserving case
    out = value
    out = out.replace("Hight", "High").replace("hight", "high")
    out = out.replace("Mediur", "Medium").replace("mediur", "medium")
    return out


def _fix_typos_wb(wb):
    n = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    new = _fix_typos(cell.value)
                    if new != cell.value:
                        cell.value = new
                        n += 1
    return n


def _tick_col(frac):
    if frac > _MEDIUM:
        return "high"
    if frac >= _LOW:
        return "medium"
    return "low"


def _fix_top_util(wb):
    name = "Top Utilization CPU dan Memory.xlsx"
    # identify by sheet content; apply to any workbook passed if caller filters
    n = 0
    for ws in wb.worksheets:
        for r in range(7, 17):
            # CPU utilization in col D (4), mem in col L (12)
            cpu_raw = ws.cell(row=r, column=4).value
            mem_raw = ws.cell(row=r, column=12).value
            cpu_has = isinstance(cpu_raw, (int, float)) and not isinstance(cpu_raw, bool)
            mem_has = isinstance(mem_raw, (int, float)) and not isinstance(mem_raw, bool)
            cpu_frac = cpu_raw if cpu_has else None
            mem_frac = mem_raw if mem_has else None
            cpu_band = _tick_col(cpu_frac) if cpu_has else None
            mem_band = _tick_col(mem_frac) if mem_has else None
            # CPU band cols: low=5, med=6, high=7
            cpu_cols = {"low": 5, "medium": 6, "high": 7}
            mem_cols = {"low": 13, "medium": 14, "high": 15}
            fills = {"low": _LOW_FILL, "medium": _MEDIUM_FILL, "high": _HIGH_FILL}
            for band, col in cpu_cols.items():
                cell = ws.cell(row=r, column=col)
                if cpu_band is not None and band == cpu_band:
                    cell.value = "✓"
                    cell.fill = fills[band]
                else:
                    cell.value = None
                    cell.fill = _NO_FILL
                n += 1
            for band, col in mem_cols.items():
                cell = ws.cell(row=r, column=col)
                if mem_band is not None and band == mem_band:
                    cell.value = "✓"
                    cell.fill = fills[band]
                else:
                    cell.value = None
                    cell.fill = _NO_FILL
                n += 1
    return n


def repair_dir(d: Path, is_top: bool = False):
    total_borders = 0
    total_typos = 0
    total_fills = 0
    for p in sorted(d.glob("*.xlsx")):
        wb = load_workbook(p)
        total_borders += _blacken_borders(wb)
        total_typos += _fix_typos_wb(wb)
        if p.name == "Top Utilization CPU dan Memory.xlsx":
            total_fills += _fix_top_util(wb)
        wb.save(p)
        print(f"  repaired {p.name}: borders={total_borders} (cumulative) typos/fills done")
    print(f"DIR {d}: borders_cells={total_borders} typo_cells={total_typos} fill_cells={total_fills}")


def main():
    if len(sys.argv) < 2:
        print("usage: repair_workbooks.py <dir> [<dir>...]")
        sys.exit(2)
    for arg in sys.argv[1:]:
        d = Path(arg)
        print(f"== Repairing {d} ==")
        repair_dir(d)


if __name__ == "__main__":
    main()
