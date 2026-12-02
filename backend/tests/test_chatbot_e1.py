"""Tests for Part E1: No repeated greetings; pass conversation id & history on all turns."""
import sys
from types import ModuleType
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.main import app
from app.models.agent_models import EvidenceBundle
from app.services.dialogue_synthesizer import (
    DialogueSynthesizer,
    _model_cooldowns,
    strip_repeated_greeting,
)
from tests.auth_helpers import authenticate_client


def test_strip_repeated_greeting_only_strips_on_continuing_turns():
    # First turn greeting is preserved
    assert (
        strip_repeated_greeting("Namaste! Wave height is calm today.", "What are waves?", False)
        == "Namaste! Wave height is calm today."
    )
    # Follow-up turn strips accidental repeated greeting in English, Hindi, Gujarati
    assert (
        strip_repeated_greeting("Hello! PFZ stands for Potential Fishing Zone.", "What does PFZ mean?", True)
        == "PFZ stands for Potential Fishing Zone."
    )
    assert (
        strip_repeated_greeting("Namaste Captain, wind speed is 18 km/h from SW.", "Wind speed?", True)
        == "wind speed is 18 km/h from SW."
    )
    assert (
        strip_repeated_greeting("નમસ્તે! PFZ એટલે સંભવિત માછીમારી વિસ્તાર.", "PFZ એટલે શું?", True)
        == "PFZ એટલે સંભવિત માછીમારી વિસ્તાર."
    )
    assert (
        strip_repeated_greeting("नमस्ते! तटीय सुरक्षा के लिए 1554 पर कॉल करें।", "हेल्पलाइन नंबर?", True)
        == "तटीय सुरक्षा के लिए 1554 पर कॉल करें।"
    )
    # If the user explicitly greeted again, allow greeting back
    assert (
        strip_repeated_greeting("Namaste! How can I help?", "Namaste", True)
        == "Namaste! How can I help?"
    )


def test_followup_turn_passes_history_and_conversation_id_even_without_snapshot(monkeypatch):
    client = authenticate_client(TestClient(app))
    conv = client.post("/api/conversations", json={"title": "Thread E1"}).json()["id"]

    seen_calls = []

    def fake_synth(**kwargs):
        seen_calls.append(kwargs)
        return "PFZ means Potential Fishing Zone." if len(seen_calls) > 1 else "Hello! I am Sagar Mitra."

    monkeypatch.setattr(DialogueSynthesizer, "synthesize_response", fake_synth)

    r1 = client.post(
        "/api/chat",
        json={"message": "Hello", "language": "en", "session_id": conv, "request_id": "e1-turn-1"},
    )
    assert r1.status_code == 200, r1.text
    assert seen_calls[0]["conversation_id"] == conv
    assert seen_calls[0]["history"] == []

    # Turn 2 is a definition (no marine snapshot resolved) — MUST still receive prior history & conversation_id!
    r2 = client.post(
        "/api/chat",
        json={"message": "What does PFZ mean?", "language": "en", "session_id": conv, "request_id": "e1-turn-2"},
    )
    assert r2.status_code == 200, r2.text
    assert seen_calls[1]["conversation_id"] == conv
    assert len(seen_calls[1]["history"]) == 2
    assert seen_calls[1]["history"][0]["text"] == "Hello"
    assert seen_calls[1]["history"][1]["text"] == "Hello! I am Sagar Mitra."


def test_gemini_prompt_forbids_greeting_on_followup_turns_and_strips_slip(monkeypatch):
    provider = Mock()
    provider.models.generate_content.side_effect = [
        Mock(text="Namaste! I am Sagar Mitra, ready to help."),
        Mock(text="Namaste! PFZ stands for Potential Fishing Zone, issued by INCOIS."),
    ]
    import google

    genai = ModuleType("google.genai")
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setattr(google, "genai", genai, raising=False)
    monkeypatch.setattr(genai, "Client", Mock(return_value=provider), raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GEMINI_MODEL", "test-e1-model")
    _model_cooldowns.clear()

    # Turn 1: no history -> greeting allowed
    ans1 = DialogueSynthesizer.synthesize_response(
        user_query="Hello",
        english_query="Hello",
        detected_intent="general",
        evidence=EvidenceBundle(date="2026-12-02"),
        location_title="Not requested",
        target_lang="en",
        history=[],
        conversation_id="conv-e1",
    )
    assert ans1.startswith("Namaste!")
    turn1_sys = provider.models.generate_content.call_args_list[0].kwargs["config"]["system_instruction"]
    assert "First message in a new thread" in turn1_sys

    # Turn 2: continuing conversation -> system prompt forbids greeting AND guard strips repeated "Namaste! "
    ans2 = DialogueSynthesizer.synthesize_response(
        user_query="What does PFZ mean?",
        english_query="What does PFZ mean?",
        detected_intent="general",
        evidence=EvidenceBundle(date="2026-12-02"),
        location_title="Not requested",
        target_lang="en",
        history=[
            {"role": "user", "text": "Hello"},
            {"role": "assistant", "text": ans1},
        ],
        conversation_id="conv-e1",
    )
    turn2_sys = provider.models.generate_content.call_args_list[1].kwargs["config"]["system_instruction"]
    turn2_prompt = provider.models.generate_content.call_args_list[1].kwargs["contents"]
    assert "DO NOT greet the user" in turn2_sys
    assert "Conversation ID: conv-e1" in turn2_prompt
    assert not ans2.lower().startswith("namaste")
    assert ans2.startswith("PFZ stands for Potential Fishing Zone")
    _model_cooldowns.clear()
