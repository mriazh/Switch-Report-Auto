"""Audit xlsx workbooks for theme=1 white borders, typos, and bad CPU/Mem fills."""
from __future__ import annotations
import re
import sys
from pathlib import Path

from openpyxl import load_workbook


def _is_white_border_side(side):
    if side is None or not side.style:
        return False
    c = side.color
    if c is None:
        return False
    if getattr(c, "type", None) == "theme" and getattr(c, "theme", None) == 1:
        return True
    rgb = getattr(c, "rgb", None)
    if isinstance(rgb, str) and rgb.upper() in {"FFFFFFFF", "FFFFFF"}:
        return True
    return False


def audit_file(p: Path):
    wb = load_workbook(p)
    white_borders = 0
    typos = 0
    wrong_fills = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                b = cell.border
                for side in (b.left, b.right, b.top, b.bottom, b.diagonal):
                    if _is_white_border_side(side):
                        white_borders += 1
                if isinstance(cell.value, str):
                    if re.search(r"hight|mediur", cell.value, re.I):
                        typos += 1
    if p.name == "Top Utilization CPU dan Memory.xlsx":
        fills = {"low": "FF92D050", "medium": "FFFFFF00", "high": "FFFF0000"}
        band_cols = {5: "low", 6: "medium", 7: "high", 13: "low", 14: "medium", 15: "high"}
        for ws in wb.worksheets:
            for r in range(7, 17):
                for col, band in band_cols.items():
                    cell = ws.cell(row=r, column=col)
                    f = cell.fill
                    fg = getattr(f.fgColor, "rgb", None)
                    if isinstance(fg, str):
                        fg = fg.upper()
                    if cell.value == "✓":
                        if fg != fills[band] or f.patternType != "solid":
                            wrong_fills += 1
                    else:
                        if f.patternType not in (None,):
                            wrong_fills += 1
                        if fg not in (None, "00000000"):
                            wrong_fills += 1
    return white_borders, typos, wrong_fills


def main():
    targets = []
    for arg in sys.argv[1:]:
        d = Path(arg)
        if d.is_dir():
            targets.extend(sorted(d.glob("*.xlsx")))
        elif d.is_file():
            targets.append(d)
    if not targets:
        targets = sorted(Path("config/templates").glob("*.xlsx"))
    total_wb = 0
    total_ty = 0
    total_wf = 0
    files = 0
    for p in targets:
        wb, ty, wf = audit_file(p)
        files += 1
        total_wb += wb
        total_ty += ty
        total_wf += wf
        status = "OK" if (wb == 0 and ty == 0 and wf == 0) else "FAIL"
        print(f"{status}  {p}: white_borders={wb} typos={ty} wrong_fills={wf}")
    print(f"\nFiles={files} total_white_borders={total_wb} total_typos={total_ty} total_wrong_fills={total_wf}")
    if total_wb or total_ty or total_wf:
        sys.exit(1)


if __name__ == "__main__":
    main()
