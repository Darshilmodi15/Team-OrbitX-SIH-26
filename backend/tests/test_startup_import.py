"""Cold-process import regression tests matching uvicorn startup on Render.

Pytest's conftest pre-imports ``app.services.auth.auth_service`` before test
modules import ``app.main``, which can mask circular import bugs that only fail
when ``uvicorn app.main:app`` starts in a clean interpreter.
"""
import os
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _run_cold_import(module_name: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("PYTEST_CURRENT_TEST", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-c", f"import {module_name}; print('COLD_IMPORT_OK')"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_cold_import_app_main_succeeds_without_conftest():
    """uvicorn app.main:app must import cleanly in a fresh Python interpreter."""
    proc = _run_cold_import(
        "app.main",
        extra_env={
            "APP_ENV": "development",
            "SKIP_RUNTIME_MIGRATIONS": "true",
            "DATABASE_URL": "sqlite:///:memory:",
        },
    )
    assert proc.returncode == 0, f"Cold import failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "COLD_IMPORT_OK" in proc.stdout


def test_cold_import_app_main_in_production_env_succeeds():
    """Production env (Render) cold import must not fail on circular imports."""
    proc = _run_cold_import(
        "app.main",
        extra_env={
            "APP_ENV": "production",
            "SKIP_RUNTIME_MIGRATIONS": "true",
            "JWT_SECRET_KEY": "test-production-cold-import-secret-key-at-least-32-chars",
            "DATABASE_URL": "sqlite:///:memory:",
        },
    )
    assert proc.returncode == 0, f"Production cold import failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "COLD_IMPORT_OK" in proc.stdout


def test_cold_import_user_models_does_not_trigger_circular_import():
    """Importing app.models.user_models first must succeed cleanly."""
    proc = _run_cold_import("app.models.user_models")
    assert proc.returncode == 0, f"user_models cold import failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "COLD_IMPORT_OK" in proc.stdout
