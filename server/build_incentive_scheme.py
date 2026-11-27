"""
Regenerate data/incentive_scheme.json and data/operators.json
from the real Excel files.  Run whenever management publishes a new scheme:

    python build_incentive_scheme.py "Incentive_Scheme_-_28-01-2025.xlsx" september.xlsx
"""
import json
import sys
from pathlib import Path

from openpyxl import load_workbook

DATA = Path(__file__).resolve().parent / "data"
SCHEME_SHEET = "Sampleroom - 1-28 2025-"   # latest sample-room sheet (updated 28/01/2025)


def read_table(ws, first_row: int, last_row: int):
    """Columns: B rating | C criticality | D eff band label | E Rs/day | F eff floor."""
    rows = []
    for r in range(first_row, last_row + 1):
        rating, crit, label, rs, floor = (ws.cell(r, c).value for c in (2, 3, 4, 5, 6))
        if crit is None or rs is None or floor is None:   # skips R0 "current" row
            continue
        rows.append({"rating": rating, "criticality": float(crit), "band": str(label).strip(),
                     "eff_floor": float(floor), "daily_rate": float(rs)})
    return rows


def build_scheme(xlsx: Path):
    wb = load_workbook(xlsx, data_only=True)
    ws = wb[SCHEME_SHEET]
    scheme = {
        "source": xlsx.name,
        "sheet": SCHEME_SHEET,
        "regular": read_table(ws, 4, 22),   # normal sample styles  (5 % ... 10 %+)
        "bulk": read_table(ws, 29, 49),     # "Bulk Styles" table   (10 % ... 40 %+)
    }
    (DATA / "incentive_scheme.json").write_text(json.dumps(scheme, indent=2), encoding="utf-8")
    print("scheme:", len(scheme["regular"]), "regular rows,", len(scheme["bulk"]), "bulk rows")


def build_roster(xlsx: Path):
    """EPF <-> name roster from the 'sample room' sheet (A=EPF, B=NAME)."""
    wb = load_workbook(xlsx, data_only=True)
    ws = wb["sample room"]
    roster = {}
    for r in range(5, ws.max_row + 1):
        epf, name = ws.cell(r, 1).value, ws.cell(r, 2).value
        if epf and name:
            roster[str(name).strip().lower()] = {"epf": int(epf), "name": str(name).strip().title()}
    (DATA / "operators.json").write_text(json.dumps(roster, indent=2), encoding="utf-8")
    print("roster:", len(roster), "operators")


if __name__ == "__main__":
    build_scheme(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        build_roster(Path(sys.argv[2]))