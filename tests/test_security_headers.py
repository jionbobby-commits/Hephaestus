"""CSP and browser hardening headers for the application shell."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.security_headers import APP_CSP, DOCS_CSP


def _app_csp(response) -> str:
    values = response.headers.get_list("content-security-policy")
    assert len(values) == 1
    return values[0]


def test_app_shell_gets_strict_csp_and_hardening_headers():
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    csp = _app_csp(response)
    assert csp == APP_CSP
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert "unsafe-eval" not in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "connect-src 'self'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in response.headers["permissions-policy"]
    assert response.headers["cross-origin-opener-policy"] == "same-origin"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"


def test_static_and_api_responses_share_the_app_csp():
    with TestClient(app) as client:
        static = client.get("/static/script.js")
        api = client.get("/api/release")
    assert static.status_code == 200
    assert api.status_code == 200
    assert _app_csp(static) == APP_CSP
    assert _app_csp(api) == APP_CSP


def test_docs_keep_cdn_assets_with_a_narrowly_relaxed_csp():
    with TestClient(app) as client:
        response = client.get("/docs")
    assert response.status_code == 200
    csp = _app_csp(response)
    assert csp == DOCS_CSP
    # FastAPI's Swagger UI HTML needs its inline bootstrap script and the CDN.
    assert "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net" in csp
    assert "unsafe-eval" not in csp
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    # The application shell must never inherit this relaxed policy.
    assert "cdn.jsdelivr.net" not in APP_CSP
    assert "script-src 'self' 'unsafe-inline'" not in APP_CSP


def test_redoc_uses_the_docs_policy():
    with TestClient(app) as client:
        response = client.get("/redoc")
    assert response.status_code == 200
    assert _app_csp(response) == DOCS_CSP
