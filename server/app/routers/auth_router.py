from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import (
    COOKIE_NAME,
    COOKIE_SECURE,
    DUMMY_HASH,
    create_token,
    get_current_user,
    verify_password,
)
from app.core.database import get_db
from app.models.user_model import User

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=72)
    remember: bool = False


class UserOut(BaseModel):
    email: str
    name: str
    role: str


def to_out(user: User) -> UserOut:
    return UserOut(email=user.email, name=user.name, role=user.role)


@router.post("/login")
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()

    valid = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if not (user and valid and user.is_active):
        # Same message for every failure, so it does not reveal which emails exist.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )

    token, max_age = create_token(user, data.remember)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )
    return {"user": to_out(user)}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"message": "Logged out"}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return to_out(user)