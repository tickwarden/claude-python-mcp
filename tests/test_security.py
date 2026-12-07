"""[AI-assisted: Claude]"""

from starlette.testclient import TestClient

from python_mcp import server
from python_mcp.config import settings
from python_mcp.security import child_env


def test_auth_and_ui_routes(monkeypatch):
    monkeypatch.setattr(settings, "require_auth", True)
    monkeypatch.setattr(settings, "api_keys", {"k"})
    monkeypatch.setattr(settings, "host", "0.0.0.0")
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "t", "version": "1"}}}
    accept = {"Accept": "application/json, text/event-stream"}
    with TestClient(server.create_app()) as c:
        assert c.get("/health").status_code == 200
        assert c.post("/mcp", json=init, headers=accept).status_code == 401
        assert c.post("/mcp", json=init, headers={**accept, "X-API-Key": "k"}).status_code == 200
        ui = c.portal.call(lambda: server.ui_manager.create(session_id="s", user_id="u"))
        assert c.get(f"/ui/{ui.ui_id}").status_code == 200
        assert c.post(f"/ui/{ui.ui_id}/submit", json={"a": 1}).status_code == 200


def test_child_env_drops_tokens(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    assert "GITHUB_TOKEN" not in child_env()
