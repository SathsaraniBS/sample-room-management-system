import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.people_sync import MERCHANDISER_ROLE
from app.core.permissions import require_admin
from app.models.person_model import Person
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User

router = APIRouter(prefix="/api/v1/people", tags=["People"])

# URL name -> (value stored in people.kind, tracker column that holds the name, label)
# The kind values must match FIELD_NAMES in app/core/people_sync.py.
KIND_MAP = {
    "merchandisers": ("merchandiser", SampleRoomTracker.merch, "Merchandiser"),
    "garment-techs": ("garment_tech", SampleRoomTracker.garment_tech, "Garment tech"),
    "operators": ("operator", SampleRoomTracker.operator, "Operator"),
}


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str
    styles_count: int
    created_at: Optional[datetime] = None


def resolve(kind: str):
    if kind not in KIND_MAP:
        raise HTTPException(status_code=404, detail="Unknown list.")
    return KIND_MAP[kind]


def ensure_editable(code: str) -> None:
    # Merchandisers are the login accounts, so they are managed in Admin > Team > Users.
    if code == "merchandiser":
        raise HTTPException(
            status_code=400,
            detail="Merchandisers are managed in Admin > Team > Users.",
        )


def clean(value: str) -> str:
    return " ".join(value.split())


def style_counts(db: Session, column) -> dict:
    """How many styles use each name (case-insensitive)."""
    key = func.lower(func.trim(column))
    rows = db.query(key, func.count(SampleRoomTracker.id)).group_by(key).all()
    return {k: c for k, c in rows if k}


def to_out(person: Person, counts: dict) -> PersonOut:
    return PersonOut(
        id=person.id,
        name=person.name,
        styles_count=counts.get(person.name.strip().lower(), 0),
        created_at=person.created_at,
    )


def name_taken(db: Session, code: str, name: str, exclude_id: Optional[uuid.UUID] = None) -> bool:
    q = db.query(Person.id).filter(Person.kind == code, func.lower(Person.name) == name.lower())
    if exclude_id is not None:
        q = q.filter(Person.id != exclude_id)
    return db.query(q.exists()).scalar()


def get_person(db: Session, code: str, person_id: uuid.UUID) -> Person:
    person = db.query(Person).filter(Person.id == person_id, Person.kind == code).first()
    if not person:
        raise HTTPException(status_code=404, detail="Not found.")
    return person


@router.get("/{kind}", response_model=List[PersonOut], dependencies=[Depends(get_current_user)])
def list_people(kind: str, db: Session = Depends(get_db)):
    code, column, _ = resolve(kind)
    counts = style_counts(db, column)

    if code == "merchandiser":
        users = (
            db.query(User)
            .filter(User.is_active.is_(True), User.role == MERCHANDISER_ROLE)
            .order_by(func.lower(User.name))
            .all()
        )
        return [
            PersonOut(
                id=u.id,
                name=u.name,
                styles_count=counts.get(u.name.strip().lower(), 0),
                created_at=u.created_at,
            )
            for u in users
        ]

    people = db.query(Person).filter(Person.kind == code).order_by(func.lower(Person.name)).all()
    return [to_out(p, counts) for p in people]


@router.post(
    "/{kind}",
    response_model=PersonOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_person(kind: str, data: PersonIn, db: Session = Depends(get_db)):
    code, column, label = resolve(kind)
    ensure_editable(code)
    name = clean(data.name)
    if not name:
        raise HTTPException(status_code=400, detail="Name is required.")
    if name_taken(db, code, name):
        raise HTTPException(status_code=409, detail=f"{label} '{name}' already exists.")

    person = Person(kind=code, name=name)
    db.add(person)
    db.commit()
    db.refresh(person)
    return to_out(person, style_counts(db, column))


@router.post("/{kind}/import", dependencies=[Depends(require_admin)])
def import_from_styles(kind: str, db: Session = Depends(get_db)):
    """Adds every name already used in styles that is not in the list yet."""
    code, column, _ = resolve(kind)
    ensure_editable(code)
    existing = {n.lower() for (n,) in db.query(Person.name).filter(Person.kind == code).all()}
    raw_names = sorted({clean(n) for (n,) in db.query(func.trim(column)).distinct().all() if n})

    added = 0
    for name in raw_names:
        if not name or name.lower() in existing:
            continue
        db.add(Person(kind=code, name=name))
        existing.add(name.lower())
        added += 1
    db.commit()
    return {"added": added}


@router.patch("/{kind}/{person_id}", response_model=PersonOut, dependencies=[Depends(require_admin)])
def rename_person(kind: str, person_id: uuid.UUID, data: PersonIn, db: Session = Depends(get_db)):
    code, column, label = resolve(kind)
    ensure_editable(code)
    person = get_person(db, code, person_id)

    new_name = clean(data.name)
    if not new_name:
        raise HTTPException(status_code=400, detail="Name is required.")
    if name_taken(db, code, new_name, exclude_id=person.id):
        raise HTTPException(status_code=409, detail=f"{label} '{new_name}' already exists.")

    if person.name != new_name:
        # Styles store the name as text, so they are renamed in the same transaction.
        old_key = person.name.strip().lower()
        db.query(SampleRoomTracker).filter(
            func.lower(func.trim(column)) == old_key
        ).update({column: new_name}, synchronize_session=False)
        person.name = new_name

    db.commit()
    db.refresh(person)
    return to_out(person, style_counts(db, column))


@router.delete("/{kind}/{person_id}", dependencies=[Depends(require_admin)])
def delete_person(kind: str, person_id: uuid.UUID, db: Session = Depends(get_db)):
    code, _, _ = resolve(kind)
    ensure_editable(code)
    person = get_person(db, code, person_id)
    # Styles keep the name as plain text. Only the list entry is removed.
    db.delete(person)
    db.commit()
    return {"message": "Deleted"}