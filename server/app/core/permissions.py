from fastapi import Depends, HTTPException, status

from app.core.auth import get_current_user
from app.core.edit_window import is_window_open, next_window_change
from app.models.user_model import User

ADMIN_ROLE = "admin"
MERCHANDISER_ROLE = "editor"  # change this if your DB uses another value for Merchandiser


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user


def can_modify_styles(user: User, now=None) -> bool:
    """Admin: always. Merchandiser: only inside the Friday window. Others: never."""
    if user.role == ADMIN_ROLE:
        return True
    if user.role == MERCHANDISER_ROLE:
        return is_window_open(now)
    return False


def require_style_write_access(user: User = Depends(get_current_user)) -> User:
    """Use on every route that edits, deletes, or changes the status of a style."""
    if user.role == ADMIN_ROLE:
        return user

    if user.role == MERCHANDISER_ROLE:
        if is_window_open():
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "OUTSIDE_EDIT_WINDOW",
                "message": (
                    "Merchandisers can edit or delete styles only on "
                    "Fridays, 8:00 AM - 5:30 PM."
                ),
                "next_open": next_window_change().isoformat(),
            },
        )

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "FORBIDDEN", "message": "You do not have permission."},
    )