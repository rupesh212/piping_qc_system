"""Shared pytest fixtures for Piping QA/QC backend tests."""
import os
import sys
import uuid

import pytest

# Ensure backend root is importable
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Provide safe defaults for unit-test runs where env vars aren't pre-set
os.environ.setdefault("SECRET_KEY", "pytest-secret-key-at-least-32-characters")
os.environ.setdefault("UPLOAD_DIR", "/tmp/piping_qc_pytest_uploads")


def has_database_url() -> bool:
    return bool(os.environ.get("DATABASE_URL"))


@pytest.fixture()
def admin_headers(client):
    """Create a fresh admin user for API tests and return Bearer auth headers."""
    from app.core.security import create_access_token, hash_password
    from app.database import SessionLocal
    from app.models.user import User, UserRole

    db = SessionLocal()
    try:
        suffix = uuid.uuid4().hex[:8]
        user = User(
            username=f"test_admin_{suffix}",
            email=f"admin_{suffix}@example.com",
            hashed_password=hash_password("TestPass123!"),
            role=UserRole.admin,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token({"sub": str(user.id), "role": user.role.value})
        yield {"Authorization": f"Bearer {token}"}, user.id, user.username
    finally:
        # Clean up test user records via cascading delete where safe
        try:
            from app.models.audit_log import AuditLog
            from app.models.iso import ISODrawing
            from app.models.validation import ValidationResult

            iso_ids = [
                row[0] for row in db.query(ISODrawing.id).filter(ISODrawing.uploaded_by == user.id).all()
            ]
            if iso_ids:
                db.query(ValidationResult).filter(ValidationResult.iso_id.in_(iso_ids)).delete(synchronize_session=False)
                db.query(ISODrawing).filter(ISODrawing.id.in_(iso_ids)).delete(synchronize_session=False)
            db.query(AuditLog).filter(AuditLog.user_id == user.id).delete(synchronize_session=False)
            db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
            db.commit()
        except Exception:
            db.rollback()
        db.close()


@pytest.fixture()
def client():
    if not has_database_url():
        pytest.skip("DATABASE_URL not set; skipping database-backed API test")
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)
