"""Environment-driven account seeding for local demo and initial portal bootstrap.

No hardcoded passwords are stored in source code:
- Non-production demo accounts are seeded ONLY when their SEED_DEMO_*_PASSWORD env var is set
  and APP_ENV is not production.
- Production/staging admin or officer bootstrap accounts are seeded via seed_database.py ONLY
  when BOOTSTRAP_ADMIN_EMAIL + BOOTSTRAP_ADMIN_PASSWORD (or BOOTSTRAP_OFFICER_*) are set.
"""
import os
from typing import Any, Dict, List

from app.core.brand import DEMO_ADMIN_EMAIL, DEMO_FISHERMAN_EMAIL, DEMO_OFFICER_EMAIL


def _env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def get_demo_accounts_from_env(app_env: str) -> List[Dict[str, Any]]:
    """Return non-production demo account definitions configured via environment variables."""
    if app_env.lower() in {"production", "prod"}:
        return []

    specs = [
        {
            "id": "USR-DEMO-01",
            "name": _env_str("SEED_DEMO_FISHERMAN_NAME", "Captain Ramesh Koli"),
            "email": _env_str("SEED_DEMO_FISHERMAN_EMAIL", DEMO_FISHERMAN_EMAIL).lower(),
            "phone": _env_str("SEED_DEMO_FISHERMAN_PHONE", "+919876543210"),
            "password": _env_str("SEED_DEMO_FISHERMAN_PASSWORD"),
            "role": "USER",
            "preferred_language": "gu",
        },
        {
            "id": "USR-DEMO-02",
            "name": _env_str("SEED_DEMO_OFFICER_NAME", "Officer Priya Sharma (Matsya Coastal Desk)"),
            "email": _env_str("SEED_DEMO_OFFICER_EMAIL", DEMO_OFFICER_EMAIL).lower(),
            "phone": _env_str("SEED_DEMO_OFFICER_PHONE", "+919123456780"),
            "password": _env_str("SEED_DEMO_OFFICER_PASSWORD"),
            "role": "GOVERNMENT",
            "preferred_language": "hi",
            "dept": _env_str("SEED_DEMO_OFFICER_DEPT", "Directorate of Fisheries, Ministry of Fisheries"),
            "designation": _env_str("SEED_DEMO_OFFICER_DESIGNATION", "Assistant Director (Marine Enforcement)"),
            "region": _env_str("SEED_DEMO_OFFICER_REGION", "All India Coastal Belt"),
        },
        {
            "id": "USR-DEMO-03",
            "name": _env_str("SEED_DEMO_ADMIN_NAME", "Matsya Platform Admin"),
            "email": _env_str("SEED_DEMO_ADMIN_EMAIL", DEMO_ADMIN_EMAIL).lower(),
            "phone": _env_str("SEED_DEMO_ADMIN_PHONE", "+919999999999"),
            "password": _env_str("SEED_DEMO_ADMIN_PASSWORD"),
            "role": "SUPER_ADMIN",
            "preferred_language": "en",
        },
    ]
    return [acc for acc in specs if acc["email"] and acc["password"]]


def get_bootstrap_portal_accounts_from_env(app_env: str) -> List[Dict[str, Any]]:
    """Return optional production/staging admin & officer bootstrap accounts from env vars.

    In production, passwords shorter than 12 characters are refused.
    """
    is_prod = app_env.lower() in {"production", "prod"}
    accounts: List[Dict[str, Any]] = []

    admin_email = _env_str("BOOTSTRAP_ADMIN_EMAIL").lower()
    admin_password = _env_str("BOOTSTRAP_ADMIN_PASSWORD")
    if admin_email and admin_password:
        if is_prod and len(admin_password) < 12:
            raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters in production.")
        accounts.append(
            {
                "id": "USR-PORTAL-ADMIN-01",
                "name": _env_str("BOOTSTRAP_ADMIN_NAME", "Matsya Administrator"),
                "email": admin_email,
                "phone": _env_str("BOOTSTRAP_ADMIN_PHONE") or None,
                "password": admin_password,
                "role": "SUPER_ADMIN",
                "preferred_language": "en",
            }
        )

    officer_email = _env_str("BOOTSTRAP_OFFICER_EMAIL").lower()
    officer_password = _env_str("BOOTSTRAP_OFFICER_PASSWORD")
    if officer_email and officer_password:
        if is_prod and len(officer_password) < 12:
            raise RuntimeError("BOOTSTRAP_OFFICER_PASSWORD must be at least 12 characters in production.")
        accounts.append(
            {
                "id": "USR-PORTAL-OFFICER-01",
                "name": _env_str("BOOTSTRAP_OFFICER_NAME", "Matsya Coastal Officer"),
                "email": officer_email,
                "phone": _env_str("BOOTSTRAP_OFFICER_PHONE") or None,
                "password": officer_password,
                "role": "GOVERNMENT",
                "preferred_language": "en",
                "dept": _env_str("BOOTSTRAP_OFFICER_DEPT", "Coastal Fisheries Department"),
                "designation": _env_str("BOOTSTRAP_OFFICER_DESIGNATION", "Marine Safety Officer"),
                "region": _env_str("BOOTSTRAP_OFFICER_REGION", "All India Coastal Belt"),
            }
        )

    return accounts
