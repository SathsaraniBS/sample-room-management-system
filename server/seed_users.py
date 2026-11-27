import getpass
import sys

from app.core.auth import hash_password
from app.core.database import Base, SessionLocal, engine
from app.models import user_model  # noqa: F401
from app.models.user_model import User


def main() -> None:
    Base.metadata.create_all(bind=engine)

    email = input("Email: ").strip().lower()
    name = input("Display name: ").strip()
    role = input("Role (admin/editor) [editor]: ").strip().lower() or "editor"

    if "@" not in email or not name:
        sys.exit("Email and display name are required.")
    if role not in ("admin", "editor"):
        sys.exit("Role must be 'admin' or 'editor'.")

    password = getpass.getpass("Password (min 8 characters): ")
    if getpass.getpass("Repeat password: ") != password:
        sys.exit("Passwords do not match.")
    if len(password) < 8:
        sys.exit("Password must be at least 8 characters.")
    if len(password.encode("utf-8")) > 72:
        sys.exit("Password must be at most 72 bytes.")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user:
            if input("This email already exists. Reset its password? (y/N): ").strip().lower() != "y":
                sys.exit("Nothing changed.")
            user.password_hash = hash_password(password)
            user.name = name
            user.role = role
            user.is_active = True
        else:
            db.add(User(email=email, name=name, role=role, password_hash=hash_password(password)))
        db.commit()
        print(f"Done. {email} can now log in as {role}.")
    finally:
        db.close()


if __name__ == "__main__":
    main()