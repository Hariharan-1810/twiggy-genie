"""The rules we give the browser for our pages."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.mark.parametrize("path", ["/healthz", "/api/profile", "/", "/no-such-page"])
def test_the_browser_runs_only_our_own_scripts(path: str) -> None:
    headers = client.get(path).headers
    rules = headers["content-security-policy"]
    assert "default-src 'self'" in rules
    assert "unsafe" not in rules
    assert "frame-ancestors 'none'" in rules, "no other website may show our page inside its own"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["strict-transport-security"] == "max-age=31536000", "always over https"


@pytest.mark.parametrize(("body", "status"), [(b"not json", 422), (b"x" * (64 * 1024 + 1), 413)])
def test_refusals_carry_the_rules_too(body: bytes, status: int) -> None:
    reply = client.post("/api/signup", content=body, headers={"Content-Type": "application/json"})
    assert reply.status_code == status
    assert "default-src 'self'" in reply.headers["content-security-policy"]


def test_the_api_docs_still_work() -> None:
    """Their scripts come from another website, so the rules leave that one page out."""
    page = client.get("/docs")
    assert page.status_code == 200
    assert "content-security-policy" not in page.headers
