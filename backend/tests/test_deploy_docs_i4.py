"""I4 guardrail test: verify docs/DEPLOY.md covers all required deploy checks and contains zero secrets."""
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_DOC = REPO_ROOT / "docs" / "DEPLOY.md"


def test_deploy_checklist_contains_required_steps_and_no_secrets():
    assert DEPLOY_DOC.exists(), "docs/DEPLOY.md must exist"
    text = DEPLOY_DOC.read_text(encoding="utf-8")

    # Required checklist steps from I4
    assert re.search(r"secret|rotate", text, re.IGNORECASE)
    assert re.search(r"redeploy", text, re.IGNORECASE)
    assert re.search(r"test account", text, re.IGNORECASE)
    assert re.search(r"Google", text)
    assert re.search(r"OTP", text)
    assert "/health" in text

    # Ensure zero real secrets or credentials were accidentally written into docs/DEPLOY.md
    forbidden_patterns = [
        r"\bre_[A-Za-z0-9]{16,}\b",          # Resend API key
        r"\bwhsec_[A-Za-z0-9+/=]{16,}\b",    # Resend/Svix webhook secret
        r"\bAIza[0-9A-Za-z_-]{20,}\b",       # Google API key
        r"\bsk-[A-Za-z0-9]{20,}\b",          # OpenAI-style key
        r"postgresql://[^:\s]+:[^@\s]+@",    # Postgres URL with embedded password
        r"npg_[A-Za-z0-9]{12,}",             # Neon password token
    ]
    for pattern in forbidden_patterns:
        assert not re.search(pattern, text), f"Possible secret matched in docs/DEPLOY.md: {pattern}"
