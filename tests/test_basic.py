"""Basic smoke tests for the Python MCP server."""

import pytest
from python_mcp.session import session_manager
from python_mcp.executor import run_python_code, pip_install, get_environment_info


@pytest.mark.asyncio
async def test_session_creation():
    session = await session_manager.get_or_create("test-user", "test-session-1")
    assert session.user_id == "test-user"
    assert session.session_id == "test-session-1"
    assert session.work_dir is not None
    assert session.venv_dir is not None


@pytest.mark.asyncio
async def test_exec_simple():
    session = await session_manager.get_or_create("test-user", "test-exec")
    result = await run_python_code(session, "print(40 + 2)")
    assert result.success
    assert "42" in result.stdout


@pytest.mark.asyncio
async def test_exec_error():
    session = await session_manager.get_or_create("test-user", "test-error")
    result = await run_python_code(session, "raise ValueError('boom')")
    assert not result.success
    assert "ValueError" in result.stderr or "boom" in result.stderr


@pytest.mark.asyncio
async def test_environment_info():
    session = await session_manager.get_or_create("test-user", "test-info")
    info = await get_environment_info(session)
    assert "python_version" in info
    assert info["session_id"] == "test-info"


@pytest.mark.asyncio
async def test_list_installed_packages_tool_does_not_recurse():
    """Regression: the tool used to shadow the executor function and call itself forever."""
    import asyncio

    from python_mcp import server

    out = await asyncio.wait_for(
        server.list_installed_packages(session_id="test-list-pkgs", user_id="test-user"),
        timeout=60,
    )
    assert "Success" in out
    assert "pip" in out.lower()
