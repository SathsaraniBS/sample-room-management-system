from typing import List

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.person_model import Person
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User

# Merchandisers are the active login accounts that have the "editor" role.
MERCHANDISER_ROLE = "editor"

# people kind -> name of the tracker column that holds that person's name
FIELD_NAMES = {
    "merchandiser": "merch",
    "garment_tech": "garment_tech",
    "operator": "operator",
}
PERSON_FIELDS = FIELD_NAMES  # old name, kept so older imports do not break


def clean(value: str) -> str:
    return " ".join(value.split())


def tracker_column(kind: str):
    """The SampleRoomTracker column for a kind, or None when it does not exist."""
    field = FIELD_NAMES.get(kind)
    return getattr(SampleRoomTracker, field, None) if field else None


def list_names(db: Session, kind: str) -> List[str]:
    """Names that are allowed for a kind. Merchandisers come from the user accounts,
    garment techs and operators come from the people list."""
    if kind == "merchandiser":
        rows = (
            db.query(User.name)
            .filter(User.is_active.is_(True), User.role == MERCHANDISER_ROLE)
            .all()
        )
    else:
        rows = db.query(Person.name).filter(Person.kind == kind).all()
    return [name for (name,) in rows if name]


def canonicalize_names(db: Session, values: dict) -> dict:
    """Returns a copy of `values` where merch / GT / operator names use the official
    spelling (case-insensitive match). Names that are not in a list are kept as typed,
    with extra spaces removed."""
    result = dict(values)
    for kind, field in FIELD_NAMES.items():
        raw = result.get(field)
        if not raw or not str(raw).strip():
            continue
        cleaned = clean(str(raw))
        lookup = {clean(n).lower(): n for n in list_names(db, kind)}
        result[field] = lookup.get(cleaned.lower(), cleaned)
    return result


def fix_style_spelling(db: Session) -> int:
    """Rewrites the merch / GT / operator text in existing styles to the official spelling.
    Returns how many styles were changed."""
    updated = 0
    for kind in FIELD_NAMES:
        column = tracker_column(kind)
        if column is None:
            continue
        for name in list_names(db, kind):
            updated += (
                db.query(SampleRoomTracker)
                .filter(
                    func.lower(func.trim(column)) == clean(name).lower(),
                    column != name,
                )
                .update({column: name}, synchronize_session=False)
            )
    db.commit()
    return updated