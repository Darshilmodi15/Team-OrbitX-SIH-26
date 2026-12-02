"""Tests for Part E2: Static 'About Matsya' block from a single config source."""
import sys
from types import ModuleType
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.core.brand import build_about_matsya_block, get_about_matsya_facts, get_support_email
from app.main import app
from app.models.agent_models import EvidenceBundle
from app.services.dialogue_synthesizer import DialogueSynthesizer, _model_cooldowns
from app.services.marine_snapshot_service import marine_snapshot_service
from tests.auth_helpers import authenticate_client


def test_about_matsya_block_uses_single_config_and_contains_required_facts(monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    monkeypatch.delenv("EMAIL_REPLY_TO", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)

    assert get_support_email() == "support@matsya.app"
    facts = get_about_matsya_facts("gu")
    assert facts["product_name"] == "Matsya"
    assert "Nakhuda" in str(facts["assistant_name"])
    assert facts["support_email"] == "support@matsya.app"
    assert facts["privacy_url"] == "https://matsya.app/privacy"
    assert facts["terms_url"] == "https://matsya.app/terms"

    block = build_about_matsya_block("en", snapshot_token_mode=False)
    assert "ABOUT MATSYA" in block
    assert "SEPARATE FROM LIVE DATA SNAPSHOT" in block
    assert "Matsya" in block
    assert "Sagar Mitra" in block
    assert "support@matsya.app" in block
    assert "112" in block
    assert "1554" in block
    assert "https://matsya.app/privacy" in block
    assert "https://matsya.app/terms" in block
    assert "does NOT dispatch rescue" in block
    assert "NEVER invent" in block

    # Single config override propagates cleanly
    monkeypatch.setenv("SUPPORT_EMAIL", "help@matsya.app")
    assert get_support_email() == "help@matsya.app"
    assert "help@matsya.app" in build_about_matsya_block("en")


def test_gemini_prompt_keeps_about_matsya_separate_from_live_snapshot(monkeypatch):
    provider = Mock()
    provider.models.generate_content.return_value = Mock(
        text="You can email Matsya support at support@matsya.app. For emergencies, call 112 or Indian Coast Guard 1554."
    )
    import google

    genai = ModuleType("google.genai")
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setattr(google, "genai", genai, raising=False)
    monkeypatch.setattr(genai, "Client", Mock(return_value=provider), raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GEMINI_MODEL", "test-e2-model")
    _model_cooldowns.clear()

    reply = DialogueSynthesizer.synthesize_response(
        user_query="What is Matsya's support email?",
        english_query="What is Matsya's support email?",
        detected_intent="about_matsya",
        evidence=EvidenceBundle(date="2026-12-02"),
        location_title="Static About Matsya product/contact question.",
        target_lang="en",
        history=[],
    )
    assert "support@matsya.app" in reply
    sys_prompt = provider.models.generate_content.call_args.kwargs["config"]["system_instruction"]
    assert "ABOUT MATSYA (STATIC PRODUCT FACTS — SEPARATE FROM LIVE DATA SNAPSHOT):" in sys_prompt
    assert "LIVE DATA CONTEXT (SEPARATE FROM ABOUT MATSYA):" in sys_prompt
    assert sys_prompt.index("ABOUT MATSYA") < sys_prompt.index("LIVE DATA CONTEXT")
    assert "STRICT CONTACT DETAILS RULE" in sys_prompt
    _model_cooldowns.clear()


def test_about_matsya_chat_query_does_not_require_marine_snapshot(monkeypatch):
    client = authenticate_client(TestClient(app))
    monkeypatch.setattr(
        marine_snapshot_service,
        "resolve",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("about_matsya should not resolve marine snapshot")),
    )
    monkeypatch.setattr(
        DialogueSynthesizer,
        "synthesize_response",
        lambda **kw: "Contact support@matsya.app. Matsya does not dispatch rescue; call 112 or 1554.",
    )
    res = client.post("/api/chat", json={"message": "What is Matsya's support email?", "language": "en"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["intent"] == "about_matsya"
    assert data["snapshot_id"] is None
    assert "support@matsya.app" in data["answer"]
