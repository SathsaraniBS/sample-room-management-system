"""Loads data/incentive_slabs.csv into the incentive_slabs table.

Run from the server folder:   python seed_incentive_slabs.py

Safe to run again: it replaces the whole scheme with what is in the CSV.
It checks the CSV first, and changes nothing if the bands have a gap or an overlap.
"""
import csv
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import engine
from app.models.incentive_slab_model import IncentiveSlab
from app.services.incentive_report import parse_slab_rows, validate_slabs

CSV_PATH = Path(__file__).parent / "data" / "incentive_slabs.csv"


def main() -> None:
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        slabs = parse_slab_rows(csv.DictReader(f))
    validate_slabs(slabs)  # raises with a clear message if the CSV is wrong

    IncentiveSlab.__table__.create(bind=engine, checkfirst=True)
    with Session(engine) as db:
        db.query(IncentiveSlab).delete()
        db.add_all(
            IncentiveSlab(
                category=s.category,
                min_eff=s.min_eff,
                max_eff=s.max_eff,
                rate_crit_1=s.rate_crit_1,
                rate_crit_1_5=s.rate_crit_1_5,
                rate_crit_2=s.rate_crit_2,
                rating_label=s.rating_label,
            )
            for s in slabs
        )
        db.commit()
    print(f"Done. {len(slabs)} slabs loaded from {CSV_PATH.name}.")


if __name__ == "__main__":
    main()