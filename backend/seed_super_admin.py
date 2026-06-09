"""Seed the one-and-only Super Admin account.

Usage:
    cd backend
    python seed_super_admin.py

This script is idempotent — it will not create duplicates.
"""

import os
import sys
from app.database import SessionLocal, engine, Base
from app.models.user import User, UserRole, UserStatus
from app.utils.security import get_password_hash

# ──── Super Admin Credentials ────
SUPER_ADMIN_USERNAME = os.environ.get("SA_USERNAME", "superadmin")
SUPER_ADMIN_EMAIL = os.environ.get("SA_EMAIL", "admin@example.com")
SUPER_ADMIN_PASSWORD = os.environ.get("SA_PASSWORD", "")
# ─────────────────────────────────

if not SUPER_ADMIN_PASSWORD:
    print("[ERROR] SA_PASSWORD environment variable is required.")
    print("  Usage: SA_PASSWORD=YourStrongPassword python seed_super_admin.py")
    sys.exit(1)


def seed():
    # Import all models so create_all knows about every table
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Check if a super_admin already exists
        existing = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        if existing:
            print(f"[OK] Super Admin already exists: {existing.username} (id={existing.id})")
            return

        # Check username / email collision
        collision = db.query(User).filter(
            (User.username == SUPER_ADMIN_USERNAME) | (User.email == SUPER_ADMIN_EMAIL)
        ).first()
        if collision:
            print(f"[ERROR] Username or email already taken by user id={collision.id} "
                  f"(role={collision.role.value}). Cannot create Super Admin.")
            sys.exit(1)

        user = User(
            username=SUPER_ADMIN_USERNAME,
            email=SUPER_ADMIN_EMAIL,
            password_hash=get_password_hash(SUPER_ADMIN_PASSWORD),
            role=UserRole.SUPER_ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        # SQLite stores Enum names (SUPER_ADMIN) instead of values (super_admin).
        # Fix to match what the runtime ORM writes, so login queries work.
        from sqlalchemy import text as sa_text
        db.execute(sa_text(
            "UPDATE users SET role = :role, status = :status WHERE id = :uid"
        ), {"role": UserRole.SUPER_ADMIN.value, "status": UserStatus.ACTIVE.value, "uid": user.id})
        db.commit()

        print("=" * 50)
        print("  Super Admin account created successfully!")
        print("=" * 50)
        print(f"  Username : {SUPER_ADMIN_USERNAME}")
        print(f"  Email    : {SUPER_ADMIN_EMAIL}")
        print(f"  Password : {SUPER_ADMIN_PASSWORD}")
        print(f"  User ID  : {user.id}")
        print("=" * 50)
        print("  IMPORTANT: Change the password after first login!")
        print("=" * 50)

    finally:
        db.close()


if __name__ == "__main__":
    seed()
