"""Claude-compatible Python MCP Server (Streamable HTTP).

Main entry point. Exposes tools for isolated Python execution,
optional open_ui / get interactive flow, and progress streaming.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context

from .config import settings
from .executor import (
    ExecutionResult,
    get_environment_info,
    pip_install,
    run_python_code,
)
from .executor import list_installed_packages as _list_installed_packages
from .isolation import select_backend
from .session import session_manager
from .ui import ui_manager

logger = logging.getLogger(__name__)

mcp = MCPServer(
    "claude-python-mcp",
    instructions=(
        "This server provides isolated Python code execution hosted on the MCP server "
        "(admin-controlled). Always pass a consistent session_id within the same conversation. "
        "Use allow_internet=true only when the code truly needs network access. "
        "For interactive work set open_ui=true on supported tools; open the returned URL "
        "in a popup/window, then call get with the ui_id to retrieve submitted data. "
        "Isolation backends: local, bwrap, nsjail, docker, fly (ephemeral Machines)."
    ),
)


def _get_identity(
    ctx: Context | None, session_id: str | None, user_id: str | None
) -> tuple[str, str]:
    return user_id or "anonymous", session_id or "default"


def _format_result(result: ExecutionResult) -> str:
    parts: list[str] = []
    parts.append("✅ Success" if result.success else "❌ Failed")
    if result.backend:
        parts.append(f"Backend: {result.backend}")
    if result.exit_code != 0:
        parts.append(f"Exit code: {result.exit_code}")
    if result.duration_ms:
        parts.append(f"Duration: {result.duration_ms:.0f} ms")
    if result.stdout:
        parts.append("\n--- stdout ---\n" + result.stdout.rstrip())
    if result.stderr:
        parts.append("\n--- stderr ---\n" + result.stderr.rstrip())
    if result.error:
        parts.append(f"\nError: {result.error}")
    return "\n".join(parts)


async def _progress(ctx: Context | None, message: str, progress: float | None = None) -> None:
    if not settings.enable_progress or ctx is None:
        return
    try:
        report = getattr(ctx, "report_progress", None) or getattr(ctx, "progress", None)
        if callable(report):
            if progress is not None:
                await report(progress, message)
            else:
                await report(message)
            return
        log = getattr(ctx, "info", None) or getattr(ctx, "log", None)
        if callable(log):
            await log(message)
    except Exception as e:
        logger.debug("Progress report failed: %s", e)


@mcp.tool(name="exec_python", title="Python Kodu Çalıştır")
async def exec_python(
    code: str,
    session_id: str | None = None,
    user_id: str | None = None,
    timeout: int = 30,
    allow_internet: bool = False,
    isolation: str | None = None,
    open_ui: bool = False,
    ui_title: str | None = None,
    ctx: Context | None = None,
) -> str | dict[str, Any]:
    """Execute Python code in an isolated session environment."""
    if not code or not code.strip():
        return "Error: 'code' argument is required and cannot be empty."
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    async def on_progress(msg: str, p: float | None) -> None:
        await _progress(ctx, msg, p)

    result = await run_python_code(
        session, code, timeout=timeout, allow_internet=allow_internet,
        backend=isolation,
        on_progress=on_progress if settings.enable_progress else None,
    )
    text = _format_result(result)
    if open_ui and settings.ui_enabled:
        ui = await ui_manager.create(
            session_id=sess, user_id=user,
            title=ui_title or "exec_python follow-up",
            payload={
                "tool": "exec_python",
                "success": result.success,
                "stdout_preview": (result.stdout or "")[:2000],
                "stderr_preview": (result.stderr or "")[:1000],
            },
        )
        return {
            "result": text,
            "open_ui": True,
            "ui_id": ui.ui_id,
            "ui_url": ui_manager.public_url(ui.ui_id),
            "popup_hint": (
                "Open ui_url in a popup/new window. After the user submits, "
                "call the get tool with action='ui' and this ui_id."
            ),
            "expires_at": ui.expires_at,
        }
    return text


@mcp.tool(name="pip_install_packages", title="Python Paketi Yükle")
async def pip_install_packages(
    packages: list[str],
    session_id: str | None = None,
    user_id: str | None = None,
    timeout: int = 120,
    allow_internet: bool = True,
    open_ui: bool = False,
    ctx: Context | None = None,
) -> str | dict[str, Any]:
    """Install packages into the session virtualenv."""
    if not packages:
        return "Error: at least one package name is required."
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    async def on_progress(msg: str, p: float | None) -> None:
        await _progress(ctx, msg, p)

    result = await pip_install(
        session, packages, timeout=timeout, allow_internet=allow_internet,
        on_progress=on_progress if settings.enable_progress else None,
    )
    text = _format_result(result)
    if open_ui and settings.ui_enabled:
        ui = await ui_manager.create(
            session_id=sess, user_id=user, title="pip install follow-up",
            payload={"tool": "pip_install_packages", "packages": packages, "success": result.success},
        )
        return {
            "result": text,
            "open_ui": True,
            "ui_id": ui.ui_id,
            "ui_url": ui_manager.public_url(ui.ui_id),
            "popup_hint": "Open ui_url in a popup; then call get with action=ui.",
        }
    return text


@mcp.tool(name="list_installed_packages", title="Yüklü Paketleri Listele")
async def list_installed_packages(
    session_id: str | None = None,
    user_id: str | None = None,
    ctx: Context | None = None,
) -> str:
    """List packages in the session virtualenv."""
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)
    return _format_result(await _list_installed_packages(session))


@mcp.tool(name="get_python_environment", title="Python Ortam Bilgisi")
async def get_python_environment(
    session_id: str | None = None,
    user_id: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    """Return environment and session metadata."""
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)
    info = await get_environment_info(session)
    try:
        info["active_isolation_backend"] = (await select_backend()).name
    except Exception:
        pass
    return info


@mcp.tool(name="get", title="Veri / UI Sonucu Al")
async def get(
    action: str = "ui",
    ui_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    key: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any] | str:
    """Retrieve data from an interactive UI or session state."""
    action = (action or "ui").lower()
    if action == "ui":
        if not ui_id:
            return "Error: ui_id is required for action=ui"
        ui = await ui_manager.get(ui_id)
        if ui is None:
            return {"error": "ui_not_found", "ui_id": ui_id}
        out: dict[str, Any] = {
            "ui_id": ui.ui_id,
            "status": ui.status,
            "title": ui.title,
            "result": ui.result,
            "payload": ui.payload,
            "expires_at": ui.expires_at,
            "session_id": ui.session_id,
        }
        if key and isinstance(ui.result, dict):
            out["value"] = ui.result.get(key)
        return out
    if action == "session":
        user, sess = _get_identity(ctx, session_id, user_id)
        session = await session_manager.get_or_create(user, sess)
        return await get_environment_info(session)
    return f"Error: unknown action {action!r}. Use 'ui' or 'session'."


@mcp.tool(name="open_ui", title="Etkileşimli UI Aç")
async def open_ui_tool(
    title: str = "Interactive UI",
    session_id: str | None = None,
    user_id: str | None = None,
    payload: dict[str, Any] | None = None,
    redirect_url: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    """Create a temporary interactive UI page (open in popup / new window)."""
    if not settings.ui_enabled:
        return {"error": "UI is disabled on this server (UI_ENABLED=false)"}
    user, sess = _get_identity(ctx, session_id, user_id)
    ui = await ui_manager.create(
        session_id=sess, user_id=user, title=title,
        payload=payload or {}, redirect_url=redirect_url,
    )
    return {
        "ui_id": ui.ui_id,
        "ui_url": ui_manager.public_url(ui.ui_id),
        "open_as": "popup",
        "popup_hint": (
            "Open ui_url with window.open(ui_url, '_blank', 'popup=yes,width=720,height=800'). "
            "When the user submits, call get(action='ui', ui_id=...)."
        ),
        "expires_at": ui.expires_at,
        "status": ui.status,
    }


def _mount_ui_routes() -> None:
    try:
        from starlette.requests import Request
        from starlette.responses import HTMLResponse, JSONResponse
        from starlette.routing import Route

        async def ui_page(request: Request) -> HTMLResponse:
            ui_id = request.path_params["ui_id"]
            ui = await ui_manager.get(ui_id)
            if ui is None:
                return HTMLResponse("<h1>UI not found or expired</h1>", status_code=404)
            return HTMLResponse(ui_manager.render_html(ui))

        async def ui_submit(request: Request) -> JSONResponse:
            ui_id = request.path_params["ui_id"]
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "invalid_json"}, status_code=400)
            if not isinstance(body, dict):
                body = {"value": body}
            ui = await ui_manager.submit(ui_id, body)
            if ui is None:
                return JSONResponse({"error": "ui_not_found_or_closed"}, status_code=404)
            return JSONResponse({"ok": True, "ui_id": ui_id, "status": ui.status})

        routes = [
            Route("/ui/{ui_id}", ui_page, methods=["GET"]),
            Route("/ui/{ui_id}/submit", ui_submit, methods=["POST"]),
        ]
        app = getattr(mcp, "streamable_http_app", None) or getattr(mcp, "sse_app", None)
        if callable(app):
            asgi = app()
            if hasattr(asgi, "routes"):
                asgi.routes.extend(routes)
                logger.info("Mounted /ui routes on MCP ASGI app")
                return
        mcp._ui_routes = routes  # type: ignore[attr-defined]
        logger.info("UI routes prepared (will attach at runtime if possible)")
    except Exception as e:
        logger.warning("Could not mount UI routes: %s", e)


_mount_ui_routes()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info(
        "Starting claude-python-mcp on %s:%s (path=%s)",
        settings.host, settings.port, settings.mcp_path,
    )
    logger.info(
        "ISOLATION_BACKEND=%s  SESSION_STORE=%s  UI_ENABLED=%s  REQUIRE_AUTH=%s",
        settings.isolation_backend, settings.session_store,
        settings.ui_enabled, settings.require_auth,
    )
    mcp.run(transport="streamable-http", host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
