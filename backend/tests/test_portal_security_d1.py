"""Security regression tests for D1: no hardcoded seed credentials in source/docs and env-driven seeding."""
from pathlib import Path
import pytest

from app.db.models import User
from app.db.session import get_db_context
from app.services.auth.auth_service import AuthService, hash_password, verify_password
from app.services.auth.demo_accounts import (
    get_bootstrap_portal_accounts_from_env,
    get_demo_accounts_from_env,
)
from seed.seed_database import seed_database


def test_no_legacy_hardcoded_demo_passwords_remain_in_code_or_docs():
    repo_root = Path(__file__).resolve().parents[2]
    legacy_literals = ("govpassword123", "adminpassword123")
    checked_files = [
        repo_root / "backend" / "seed" / "seed_database.py",
        repo_root / "backend" / "app" / "services" / "auth" / "auth_service.py",
        repo_root / "backend" / "app" / "services" / "auth" / "demo_accounts.py",
        repo_root / "backend" / "test_all_swagger_endpoints.py",
        repo_root / "README.md",
        repo_root / "FIELD_TESTING_GUIDE.md",
        repo_root / "docs" / "PRODUCTION_READINESS.md",
    ]
    for path in checked_files:
        text = path.read_text(encoding="utf-8")
        for literal in legacy_literals:
            assert literal not in text, f"Legacy credential literal {literal!r} found in {path}"
        assert '"password123"' not in text and "'password123'" not in text and "`password123`" not in text, (
            f"Legacy password literal found in {path}"
        )


def test_demo_seeding_requires_explicit_env_passwords_and_never_runs_in_production(monkeypatch):
    for var in (
        "SEED_DEMO_FISHERMAN_PASSWORD",
        "SEED_DEMO_OFFICER_PASSWORD",
        "SEED_DEMO_ADMIN_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setenv("APP_ENV", "development")
    assert get_demo_accounts_from_env("development") == []
    svc = AuthService()
    assert svc._users == {}
    assert svc._lookup == {}

    # Even when passwords ARE set, production must never load demo accounts
    monkeypatch.setenv("SEED_DEMO_ADMIN_PASSWORD", "VeryStrongAdminPass!2026")
    monkeypatch.setenv("APP_ENV", "production")
    assert get_demo_accounts_from_env("production") == []
    prod_svc = AuthService()
    assert prod_svc._users == {}


def test_bootstrap_portal_accounts_enforces_password_strength_in_production(monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "ops-admin@matsya.app")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="at least 12 characters"):
        get_bootstrap_portal_accounts_from_env("production")

    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "StrongBootstrapAdmin!2026")
    monkeypatch.setenv("BOOTSTRAP_OFFICER_EMAIL", "ops-officer@matsya.app")
    monkeypatch.setenv("BOOTSTRAP_OFFICER_PASSWORD", "StrongBootstrapOfficer!2026")
    monkeypatch.setenv("APP_ENV", "production")

    accounts = get_bootstrap_portal_accounts_from_env("production")
    assert {a["role"] for a in accounts} == {"SUPER_ADMIN", "GOVERNMENT"}

    seed_database(skip_init=True)
    with get_db_context() as db:
        admin = db.query(User).filter(User.email == "ops-admin@matsya.app").first()
        officer = db.query(User).filter(User.email == "ops-officer@matsya.app").first()
        assert admin is not None and admin.role == "SUPER_ADMIN" and admin.email_verified is True
        assert officer is not None and officer.role == "GOVERNMENT" and officer.email_verified is True
        # Demo fisherman must NOT exist in production
        assert db.query(User).filter(User.id == "USR-DEMO-01").first() is None


def test_bootstrap_seed_refreshes_existing_portal_password_and_role(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "ops-admin@matsya.app")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "NewStrongBootstrapAdmin!2026")
    monkeypatch.setenv("BOOTSTRAP_OFFICER_EMAIL", "")
    monkeypatch.setenv("BOOTSTRAP_OFFICER_PASSWORD", "")
    old_hash, old_salt = hash_password("OldStrongBootstrapAdmin!2026")

    with get_db_context() as db:
        db.add(
            User(
                id="USR-PORTAL-ADMIN-01",
                name="Existing Admin",
                email="ops-admin@matsya.app",
                password_hash=old_hash,
                password_salt=old_salt,
                role="USER",
                email_verified=False,
            )
        )

    seed_database(skip_init=True)
    with get_db_context() as db:
        admin = db.query(User).filter(User.email == "ops-admin@matsya.app").one()
        assert admin.role == "SUPER_ADMIN"
        assert admin.email_verified is True
        assert verify_password("NewStrongBootstrapAdmin!2026", admin.password_hash, admin.password_salt)
        assert not verify_password("OldStrongBootstrapAdmin!2026", admin.password_hash, admin.password_salt)

    from fastapi.testclient import TestClient
    from app.main import app

    response = TestClient(app).post(
        "/api/auth/login",
        json={
            "email_or_phone": "ops-admin@matsya.app",
            "password": "NewStrongBootstrapAdmin!2026",
        },
    )
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "SUPER_ADMIN"
