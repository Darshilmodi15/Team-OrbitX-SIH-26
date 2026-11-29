"""Regression tests for A2: bcrypt work factor, single-transaction register/login, and latency."""
from contextlib import contextmanager
import time
import bcrypt

from app.db.session import get_db_context as real_get_db_context
from app.models.user_models import RegisterRequest
from app.services.auth.auth_service import AuthService, hash_password, verify_password


def test_bcrypt_defaults_to_10_rounds_and_still_verifies_legacy_12_round_hashes(monkeypatch):
    monkeypatch.delenv("BCRYPT_ROUNDS", raising=False)
    hashed, salt = hash_password("CoastalSafe!2026")
    assert hashed.startswith("$2b$10$")
    assert verify_password("CoastalSafe!2026", hashed, salt)
    assert not verify_password("WrongPass", hashed, salt)

    # Legacy 12-round hashes created before A2 must still verify
    legacy_salt = bcrypt.gensalt(rounds=12)
    legacy_hash = bcrypt.hashpw(b"LegacyFisher99", legacy_salt).decode("utf-8")
    assert legacy_hash.startswith("$2b$12$")
    assert verify_password("LegacyFisher99", legacy_hash, legacy_salt.decode("utf-8"))


def test_register_and_login_each_use_single_db_transaction(monkeypatch):
    import app.db.session as session_mod

    db_entries = 0

    @contextmanager
    def counted_db_context():
        nonlocal db_entries
        db_entries += 1
        with real_get_db_context() as db:
            yield db

    monkeypatch.setattr(session_mod, "get_db_context", counted_db_context)
    svc = AuthService()
    email = f"a2-speed-{int(time.time() * 1000)}@matsya.app"

    db_entries = 0
    t0 = time.perf_counter()
    profile, token = svc.register(
        RegisterRequest(name="Speed Test Fisher", email=email, password="password123")
    )
    reg_ms = (time.perf_counter() - t0) * 1000
    assert profile.email == email
    assert token
    assert db_entries == 1, f"Expected 1 DB transaction on register, saw {db_entries}"
    assert reg_ms < 2000, f"Register took {reg_ms:.1f}ms (target <2000ms)"

    db_entries = 0
    t1 = time.perf_counter()
    profile2, token2 = svc.login(email, "password123")
    login_ms = (time.perf_counter() - t1) * 1000
    assert profile2.id == profile.id
    assert token2
    assert db_entries == 1, f"Expected 1 DB transaction on login, saw {db_entries}"
    assert login_ms < 2000, f"Login took {login_ms:.1f}ms (target <2000ms)"
