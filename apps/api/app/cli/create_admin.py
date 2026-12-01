"""Provision the initial administrator explicitly via environment variables."""
import os
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User


def main() -> None:
    email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    full_name = os.getenv("BOOTSTRAP_ADMIN_NAME", "AppAnonym Administrator").strip()
    if not email or not password:
        sys.exit("Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD explicitly.")
    if len(password) < 12:
        sys.exit("BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters.")

    with SessionLocal.begin() as db:
        if db.scalar(select(User).where(User.email == email)):
            sys.exit(f"An account already exists for {email}. No changes made.")
        db.add(User(
            email=email, password_hash=hash_password(password),
            full_name=full_name or "AppAnonym Administrator", is_active=True,
        ))
    print(f"Administrator account created for {email}.")


if __name__ == "__main__":
    main()
