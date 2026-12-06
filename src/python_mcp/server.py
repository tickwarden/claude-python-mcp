"""Claude-compatible Python MCP Server (Streamable HTTP).

Main entry point. Exposes tools for isolated Python execution.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from .config import settings
from .executor import (
    ExecutionResult,
    get_environment_info,
    pip_install,
    run_python_code,
)
# Aliased on purpose: the MCP tool below is also named `list_installed_packages`.
# Importing it under the same name made the tool shadow it and call itself forever.
from .executor import list_installed_packages as _list_installed_packages
from .session import session_manager

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

mcp = MCPServer(
    "claude-python-mcp",
    instructions=(
        "This server provides isolated Python code execution. "
        "Always pass a consistent session_id within the same conversation "
        "so that installed packages and state are preserved. "
        "Use allow_internet=true only when the code truly needs network access."
    ),
)


# ---------------------------------------------------------------------------
# Helper: extract identity from context / arguments
# ---------------------------------------------------------------------------

def _get_identity(ctx: Context | None, session_id: str | None, user_id: str | None) -> tuple[str, str]:
    """
    Resolve user_id and session_id.

    Priority:
    1. Explicit tool arguments
    2. Headers / meta from transport (future)
    3. Generated defaults
    """
    # For now we use arguments. Later we can read Authorization header or MCP meta.
    resolved_user = user_id or "anonymous"
    resolved_session = session_id or "default"
    return resolved_user, resolved_session


def _format_result(result: ExecutionResult) -> str:
    """Turn ExecutionResult into a readable string for Claude."""
    parts: list[str] = []
    if result.success:
        parts.append("✅ Success")
    else:
        parts.append("❌ Failed")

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


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool(name="exec_python", title="Python Kodu Çalıştır")
async def exec_python(
    code: str,
    session_id: str | None = None,
    user_id: str | None = None,
    timeout: int = 30,
    allow_internet: bool = False,
    ctx: Context | None = None,
) -> str:
    """
    Execute Python code in an isolated session environment.

    The same session_id keeps the virtualenv and installed packages across calls.
    Use a unique session_id per conversation for proper isolation.

    Args:
        code: The Python source code to execute (required).
        session_id: Session identifier. Keep the same value in one conversation.
        user_id: Optional user identifier for multi-tenant isolation.
        timeout: Maximum execution time in seconds (default 30, max 120).
        allow_internet: Whether the code is allowed to make network requests.
    """
    if not code or not code.strip():
        return "Error: 'code' argument is required and cannot be empty."

    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    result = await run_python_code(
        session,
        code,
        timeout=timeout,
        allow_internet=allow_internet,
    )
    return _format_result(result)


@mcp.tool(name="pip_install_packages", title="Python Paketi Yükle")
async def pip_install_packages(
    packages: list[str],
    session_id: str | None = None,
    user_id: str | None = None,
    timeout: int = 120,
    allow_internet: bool = True,
    ctx: Context | None = None,
) -> str:
    """
    Install Python packages into the current session's virtual environment.

    Packages persist for the lifetime of the session (same session_id).

    Args:
        packages: List of package names (e.g. ["requests", "numpy==1.26"]).
        session_id: Session identifier (keep consistent).
        user_id: Optional user identifier.
        timeout: Install timeout in seconds.
        allow_internet: Must be true to download packages.
    """
    if not packages:
        return "Error: at least one package name is required."

    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    result = await pip_install(
        session,
        packages,
        timeout=timeout,
        allow_internet=allow_internet,
    )
    return _format_result(result)


@mcp.tool(name="list_installed_packages", title="Yüklü Paketleri Listele")
async def list_installed_packages(
    session_id: str | None = None,
    user_id: str | None = None,
    ctx: Context | None = None,
) -> str:
    """
    List packages currently installed in the session's virtual environment.

    Args:
        session_id: Session identifier.
        user_id: Optional user identifier.
    """
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    result = await _list_installed_packages(session)
    return _format_result(result)


@mcp.tool(name="get_python_environment", title="Python Ortam Bilgisi")
async def get_python_environment(
    session_id: str | None = None,
    user_id: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    """
    Return information about the current Python environment and session.

    Args:
        session_id: Session identifier.
        user_id: Optional user identifier.
    """
    user, sess = _get_identity(ctx, session_id, user_id)
    session = await session_manager.get_or_create(user, sess)

    return await get_environment_info(session)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Run the MCP server over Streamable HTTP."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info(
        "Starting claude-python-mcp on %s:%s (path=%s)",
        settings.host,
        settings.port,
        settings.mcp_path,
    )
    logger.info("USE_DOCKER=%s  REQUIRE_AUTH=%s", settings.use_docker, settings.require_auth)

    mcp.run(
        transport="streamable-http",
        host=settings.host,
        port=settings.port,
        # streamable_http_path can be customized if needed
    )


if __name__ == "__main__":
    main()
