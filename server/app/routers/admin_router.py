import re
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.core.database import get_db
from app.core.people_sync import MERCHANDISER_ROLE
from app.core.permissions import require_admin
from app.models.tracker_model import SampleRoomTracker
from app.models.user_model import User
from app.schemas.user_schema import PasswordReset, UserAdminOut, UserCreate, UserUpdate

# Every route in this router requires an admin.
router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)],
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean(value: str) -> str:
    return " ".join(value.split())


def check_password_bytes(password: str) -> None:
    # bcrypt only uses the first 72 bytes, so longer passwords are rejected.
    if len(password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password must be at most 72 bytes.")


def get_user_or_404(db: Session, user_id: uuid.UUID) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


def name_in_use(db: Session, name: str, exclude_id: Optional[uuid.UUID] = None) -> bool:
    """Two accounts must not share a name, because styles refer to merchandisers by name."""
    q = db.query(User.id).filter(func.lower(func.trim(User.name)) == name.lower())
    if exclude_id is not None:
        q = q.filter(User.id != exclude_id)
    return db.query(q.exists()).scalar()


def count_users(db: Session, *conditions) -> int:
    return db.query(func.count(User.id)).filter(*conditions).scalar() or 0


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    styles = db.query(func.count(SampleRoomTracker.id)).scalar() or 0
    return {
        "users_total": count_users(db),
        "users_active": count_users(db, User.is_active.is_(True)),
        "admins_active": count_users(db, User.is_active.is_(True), User.role == "admin"),
        "merchandisers_active": count_users(
            db, User.is_active.is_(True), User.role == MERCHANDISER_ROLE
        ),
        "styles_total": styles,
    }


@router.get("/users", response_model=List[UserAdminOut])
def list_users(db: Session = Depends(get_db)):
    return db.query(User).order_by(func.lower(User.name)).all()


@router.post("/users", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    name = clean(data.name)

    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if not name:
        raise HTTPException(status_code=400, detail="Name is required.")
    check_password_bytes(data.password)

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="A user with this email already exists.")
    if name_in_use(db, name):
        raise HTTPException(status_code=409, detail="Another account already uses this name.")

    user = User(
        email=email,
        name=name,
        role=data.role,
        password_hash=hash_password(data.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserAdminOut)
def update_user(
    user_id: uuid.UUID,
    data: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = get_user_or_404(db, user_id)

    # An admin cannot lock themselves out. Because of this rule, at least one
    # active admin (the one making the request) always remains.
    if user.id == admin.id:
        if data.role is not None and data.role != "admin":
            raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
        if data.is_active is False:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")

    if data.name is not None:
        name = clean(data.name)
        if not name:
            raise HTTPException(status_code=400, detail="Name is required.")
        if name_in_use(db, name, exclude_id=user.id):
            raise HTTPException(status_code=409, detail="Another account already uses this name.")

        # Styles store the merchandiser name as text, so they are renamed in the same
        # transaction.
        if user.role == MERCHANDISER_ROLE and user.name != name:
            db.query(SampleRoomTracker).filter(
                func.lower(func.trim(SampleRoomTracker.merch)) == user.name.strip().lower()
            ).update({SampleRoomTracker.merch: name}, synchronize_session=False)
        user.name = name

    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active

    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, data: PasswordReset, db: Session = Depends(get_db)):
    check_password_bytes(data.password)
    user = get_user_or_404(db, user_id)
    user.password_hash = hash_password(data.password)
    db.commit()
    return {"message": "Password updated."}