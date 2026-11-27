from sqlalchemy import text

from app.core.database import engine

# Safe to run more than once: IF NOT EXISTS skips columns that are already there.
COLUMNS = {
    "operator": "VARCHAR(100)",
    "seven_percent_planned": "VARCHAR(50)",
    "in_date_status": "VARCHAR(100)",
    "actual_in_date": "VARCHAR(50)",
    # timers
    "smv_hours": "DOUBLE PRECISION",
    "started_at": "TIMESTAMPTZ",
    "ended_at": "TIMESTAMPTZ",
    "segment_started_at": "TIMESTAMPTZ",
    "work_seconds": "INTEGER NOT NULL DEFAULT 0",
    "down_seconds": "INTEGER NOT NULL DEFAULT 0",
    "is_paused": "BOOLEAN NOT NULL DEFAULT FALSE",
    # Development Sample / Bulk Style. Existing rows become 'development'.
    "style_category": "VARCHAR(20) NOT NULL DEFAULT 'development'",
    # SMV in minutes per piece (smv_hours now holds the planned hours).
    "smv_minutes": "DOUBLE PRECISION",
    # Incentive criticality: 1, 1.5 or 2.
    "criticality": "DOUBLE PRECISION NOT NULL DEFAULT 1",
}


def main() -> None:
    with engine.begin() as conn:
        for name, ddl in COLUMNS.items():
            conn.execute(
                text(f"ALTER TABLE sample_room_trackers ADD COLUMN IF NOT EXISTS {name} {ddl}")
            )
    print("Done. Columns checked: " + ", ".join(COLUMNS))


if __name__ == "__main__":
    main()