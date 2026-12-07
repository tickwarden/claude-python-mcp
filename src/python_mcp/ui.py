"""Temporary web UI for interactive tool work (open_ui + get).

When a tool is called with open_ui=true, the server creates a short-lived
page that the client can open in a popup / new window. The user (or page
scripts) can POST results back; the MCP `get` action retrieves them.

Hosting stays on the MCP server so the admin controls auth, TTL, and data.
"""

from __future__ import annotations

import asyncio
import html
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from .config import settings
from .state import get_state_store

logger = logging.getLogger(__name__)

UI_PREFIX = "ui:"


@dataclass
class UISession:
    ui_id: str
    session_id: str
    user_id: str
    title: str
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0
    status: str = "open"
    payload: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    redirect_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ui_id": self.ui_id,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "title": self.title,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "status": self.status,
            "payload": self.payload,
            "result": self.result,
            "redirect_url": self.redirect_url,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "UISession":
        return cls(
            ui_id=d["ui_id"],
            session_id=d.get("session_id", ""),
            user_id=d.get("user_id", ""),
            title=d.get("title", "Interactive UI"),
            created_at=float(d.get("created_at", time.time())),
            expires_at=float(d.get("expires_at", 0)),
            status=d.get("status", "open"),
            payload=d.get("payload") or {},
            result=d.get("result"),
            redirect_url=d.get("redirect_url"),
        )


class UIManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    def _key(self, ui_id: str) -> str:
        return f"{UI_PREFIX}{ui_id}"

    async def create(
        self,
        *,
        session_id: str,
        user_id: str,
        title: str = "Interactive UI",
        payload: dict[str, Any] | None = None,
        redirect_url: str | None = None,
        ttl: int | None = None,
    ) -> UISession:
        ttl = ttl or settings.ui_ttl_seconds
        ui_id = secrets.token_urlsafe(16)
        now = time.time()
        ui = UISession(
            ui_id=ui_id,
            session_id=session_id,
            user_id=user_id,
            title=title,
            created_at=now,
            expires_at=now + ttl,
            payload=payload or {},
            redirect_url=redirect_url,
        )
        store = get_state_store()
        await store.set(self._key(ui_id), ui.to_dict(), ttl=ttl)
        logger.info("Created UI session %s for %s:%s", ui_id, user_id, session_id)
        return ui

    async def get(self, ui_id: str) -> UISession | None:
        store = get_state_store()
        data = await store.get(self._key(ui_id))
        if not data:
            return None
        ui = UISession.from_dict(data)
        if ui.expires_at and time.time() > ui.expires_at:
            ui.status = "expired"
            await store.set(self._key(ui_id), ui.to_dict(), ttl=60)
        return ui

    async def submit(self, ui_id: str, result: dict[str, Any]) -> UISession | None:
        async with self._lock:
            ui = await self.get(ui_id)
            if ui is None or ui.status in ("expired", "closed"):
                return None
            ui.result = result
            ui.status = "submitted"
            remaining = max(60, int(ui.expires_at - time.time()))
            await get_state_store().set(self._key(ui_id), ui.to_dict(), ttl=remaining)
            return ui

    async def close(self, ui_id: str) -> None:
        ui = await self.get(ui_id)
        if ui:
            ui.status = "closed"
            await get_state_store().set(self._key(ui_id), ui.to_dict(), ttl=60)

    def public_url(self, ui_id: str, base: str | None = None) -> str:
        base = (base or settings.ui_base_url or "").rstrip("/")
        if not base:
            return f"/ui/{ui_id}"
        return f"{base}/ui/{ui_id}"

    def render_html(self, ui: UISession) -> str:
        import json
        title = html.escape(ui.title)
        payload_json = html.escape(json.dumps(ui.payload, ensure_ascii=False, indent=2))
        status = html.escape(ui.status)
        result_block = ""
        if ui.result is not None:
            result_block = (
                f"<pre class='result'>{html.escape(json.dumps(ui.result, ensure_ascii=False, indent=2))}</pre>"
            )
        redirect = ui.redirect_url or ""
        if not redirect.startswith(("https://", "http://")):
            redirect = ""
        return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{title}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; }}
    textarea {{ width: 100%; min-height: 160px; font-family: ui-monospace, monospace; }}
    button {{ padding: 0.6rem 1.2rem; font-size: 1rem; cursor: pointer; }}
    .meta {{ color: #666; font-size: 0.9rem; }}
    pre {{ background: #f4f4f5; padding: 1rem; overflow: auto; }}
    .ok {{ color: #16a34a; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  <p class="meta">UI id: <code>{html.escape(ui.ui_id)}</code> · status: <strong>{status}</strong></p>
  <h2>Bağlam (payload)</h2>
  <pre>{payload_json}</pre>
  {result_block}
  <h2>Sonuç gönder</h2>
  <form id="f">
    <label>JSON sonuç</label>
    <textarea id="data" placeholder='{{"value": "..."}}'>{{}}</textarea>
    <p><button type="submit">Gönder ve kapat</button></p>
  </form>
  <script>
    const uiId = {json.dumps(ui.ui_id)};
    const redirect = {json.dumps(redirect).replace("<", chr(92) + "u003c")};
    document.getElementById('f').addEventListener('submit', async (e) => {{
      e.preventDefault();
      let body;
      try {{ body = JSON.parse(document.getElementById('data').value || '{{}}'); }}
      catch (err) {{ alert('Geçersiz JSON'); return; }}
      const r = await fetch('/ui/' + uiId + '/submit', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify(body),
      }});
      if (!r.ok) {{ alert('Gönderilemedi: ' + r.status); return; }}
      if (redirect) {{ window.location = redirect; return; }}
      if (window.opener) {{ window.opener.postMessage({{ type: 'mcp-ui-result', ui_id: uiId, result: body }}, '*'); }}
      document.body.innerHTML = '<p class="ok">Gönderildi. Bu pencereyi kapatabilirsiniz.</p>';
      setTimeout(() => window.close(), 800);
    }});
  </script>
</body>
</html>
"""


ui_manager = UIManager()
