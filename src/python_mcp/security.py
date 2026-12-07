"""API key check and child-process environment filtering. [AI-assisted: Claude]"""

from __future__ import annotations

import os
import secrets

from starlette.responses import JSONResponse

from .config import settings

# Only these reach executed code; tokens such as GITHUB_TOKEN are left out.
_SAFE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE", "SSL_CERT_DIR")
_PLACEHOLDER_KEY = "dev-key-change-me"


def child_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _SAFE_ENV if k in os.environ}
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def check_config() -> None:
    if settings.require_auth and (not settings.api_keys or _PLACEHOLDER_KEY in settings.api_keys):
        raise SystemExit(
            "Set API_KEYS to a long random value, e.g. "
            "export API_KEYS=$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
        )


class ApiKeyMiddleware:
    """Require a key on every HTTP path except /health and /ui/<unguessable id>."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and settings.require_auth:
            path = scope["path"]
            if path != "/health" and not path.startswith("/ui/"):
                headers = dict(scope["headers"])
                given = headers.get(b"x-api-key", b"")
                auth = headers.get(b"authorization", b"")
                if not given and auth.lower().startswith(b"bearer "):
                    given = auth[7:]
                if not any(secrets.compare_digest(given, k.encode()) for k in settings.api_keys):
                    await JSONResponse({"error": "unauthorized"}, status_code=401)(
                        scope, receive, send
                    )
                    return
        await self.app(scope, receive, send)
