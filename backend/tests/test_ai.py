import httpx
from app.ai import generate, relevant_context, select_models


def test_selection_and_context():
    models = select_models("schedule", {"groq", "gemini"})
    assert {m.provider for m in models} == {"groq", "gemini"}
    assert select_models("assistant", set()) == []
    assert relevant_context("schedule", {"availability": [1], "restrictions": [2]}) == {"availability": [1]}


def test_fallback_and_validation():
    calls = []
    def transport(model, prompt, schema):
        calls.append(model.provider)
        return ('{"wrong":true}', {}) if len(calls) == 1 else ('{"answer":"Hello"}', {"tokens": 3})
    result = generate("assistant", "Hello", {}, transport, {"groq", "gemini"})
    assert result["status"] == "proposed"
    assert len(calls) == 2
    assert result["attempts"][0]["error"] is not None
    assert result["attempts"][1]["usage"] == {"tokens": 3}


def test_provider_failure():
    def transport(*args):
        raise httpx.ConnectError("unavailable")
    result = generate("assistant", "Hello", {}, transport, {"groq", "gemini"})
    assert result["status"] == "failed"
    assert len(result["attempts"]) == 2
