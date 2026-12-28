from uuid import uuid4
import pytest
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.crud import session
from app.main import app
from app.request_errors import install_error_handling
from app import ai


def test_missing_database_schema_returns_correlated_json():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    def empty_db():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[session] = empty_db
    try:
        with TestClient(app) as client:
            correlation = str(uuid4())
            response = client.get("/conversations?user_id=1", headers={"X-Request-ID": correlation})
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "database_unavailable"
            assert response.headers["X-Request-ID"] == correlation
            assert response.json()["error"]["request_id"] == correlation
    finally:
        app.dependency_overrides.pop(session, None)
        engine.dispose()


def test_unexpected_exception_and_validation_are_json():
    test_app = FastAPI()
    install_error_handling(test_app)
    @test_app.get("/broken")
    def broken():
        raise RuntimeError("original diagnostic")
    @test_app.get("/number")
    def number(value: int):
        return value
    with TestClient(test_app) as client:
        response = client.get("/broken")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert "original diagnostic" not in response.text
        response = client.get("/number?value=invalid")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_provider_failure_preserves_attempt_and_falls_back():
    # HTTP timeouts are the actual exception type raised by the provider client.
    def timeout(model, prompt, schema):
        raise httpx.ReadTimeout("provider timed out")
    result = ai.generate("agent_route", "Classify", {}, transport=timeout, available={"groq", "gemini"})
    assert result["status"] == "failed"
    assert [a["error"] for a in result["attempts"]] == ["ReadTimeout", "ReadTimeout"]


def test_provider_rejects_plain_text_and_invalid_json():
    request = httpx.Request("POST", "https://provider.example/test")
    with pytest.raises(ValueError, match="non-JSON"):
        ai.provider_json(httpx.Response(200, text="unexpected", request=request))
    with pytest.raises(httpx.HTTPStatusError):
        ai.provider_json(httpx.Response(500, text="Internal Server Error", request=request))
    with pytest.raises(ValueError):
        ai.provider_json(httpx.Response(200, content=b"{bad", headers={"content-type": "application/json"}, request=request))
