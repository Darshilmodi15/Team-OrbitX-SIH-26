"""Tests for Part E3: Different-place query detection, exact message, and switch_location payload."""
from fastapi.testclient import TestClient

from app.main import app
from app.services.dialogue_synthesizer import DialogueSynthesizer
from app.services.marine_snapshot_service import marine_snapshot_service
from tests.auth_helpers import authenticate_client


def test_different_place_query_returns_exact_scope_message_and_switch_payload(monkeypatch):
    client = authenticate_client(TestClient(app))
    # Save Mumbai as selected coastal location
    assert client.post("/api/location/update", json={"lat": 18.922, "lon": 72.8347}).status_code == 200

    # Ensure neither live snapshot nor LLM is called when asking about a different place
    monkeypatch.setattr(
        marine_snapshot_service,
        "resolve",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not fetch snapshot for wrong place")),
    )
    monkeypatch.setattr(
        DialogueSynthesizer,
        "synthesize_response",
        lambda **kw: (_ for _ in ()).throw(AssertionError("should not synthesize wrong place")),
    )

    conv = client.post("/api/conversations", json={"title": "Place Scope"}).json()["id"]
    res = client.post(
        "/api/chat",
        json={
            "message": "What are the wave heights in Kochi today?",
            "language": "en",
            "location_name": "Mumbai",
            "session_id": conv,
            "request_id": "e3-kochi-from-mumbai",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["intent"] == "location_mismatch"
    assert data["snapshot_id"] is None
    assert (
        data["answer"]
        == "I have live data for Mumbai only. Switch the place on the map to ask about Kochi."
    )
    sw = data["switch_location"]
    assert sw["selected_place"] == "Mumbai"
    assert sw["requested_place"] == "Kochi"
    assert sw["is_coastal"] is True
    assert sw["lat"] is not None and sw["lon"] is not None

    # Persisted conversation keeps switch_location in assistant message metadata
    saved_conv = client.get(f"/api/conversations/{conv}").json()
    assert saved_conv["messages"][-1]["metadata"]["switch_location"]["requested_place"] == "Kochi"


def test_same_place_query_proceeds_normally_without_mismatch(monkeypatch):
    client = authenticate_client(TestClient(app))
    assert client.post("/api/location/update", json={"lat": 18.922, "lon": 72.8347}).status_code == 200
    monkeypatch.setattr(DialogueSynthesizer, "synthesize_response", lambda **kw: "Mumbai waves are moderate.")

    res = client.post(
        "/api/chat",
        json={
            "message": "What are the wave heights in Mumbai today?",
            "language": "en",
            "location_name": "Mumbai",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["intent"] != "location_mismatch"
    assert data["switch_location"] is None
    assert "Mumbai waves" in data["answer"]


def test_gujarati_different_place_query_localizes_switch_message(monkeypatch):
    from app.services.bhashini import QueryLanguageDecision, bhashini_service

    client = authenticate_client(TestClient(app))
    assert client.post("/api/location/update", json={"lat": 20.9, "lon": 70.37}).status_code == 200
    monkeypatch.setattr(
        bhashini_service,
        "determine_query_language",
        lambda **kw: QueryLanguageDecision(
            original_transcript=kw["text"],
            detected_languages=["gu"],
            dominant_language="gu",
            response_language="gu",
            english_normalized_query="How are the sea conditions in Goa?",
            language_confidence=0.98,
        ),
    )

    res = client.post(
        "/api/chat",
        json={
            "message": "ગોવામાં દરિયાની સ્થિતિ કેવી છે?",
            "language": "gu",
            "location_name": "Veraval",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["intent"] == "location_mismatch"
    assert data["switch_location"]["selected_place"] == "Veraval"
    assert data["switch_location"]["requested_place"] == "Goa"
    assert "Veraval" in data["answer"]
    assert "Goa" in data["answer"]
    assert "નકશા" in data["answer"]
