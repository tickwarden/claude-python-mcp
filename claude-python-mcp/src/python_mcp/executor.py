"""Python code execution engine with isolation."""

from __future__ import annotations

import asyncio
import os
import textwrap
from dataclasses import dataclass
from typing import Any

from .config import settings
from .session import Session, session_manager


@dataclass
class ExecutionResult:
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    error: str | None = None
    duration_ms: float = 0.0


async def run_python_code(
    session: Session,
    code: str,
    *,
    timeout: int | None = None,
    allow_internet: bool = False,
    extra_env: dict[str, str] | None = None,
) -> ExecutionResult:
    """
    Execute Python code inside the session's isolated environment.

    Uses `python -c` for simplicity and reliability.
    Future: can switch to Docker exec or Fly Machine when USE_DOCKER=true.
    """
    timeout = min(timeout or settings.default_timeout, settings.max_timeout)
    python_bin = session_manager.get_python_bin(session)

    # Prepare environment
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    # Restrict internet if requested (best-effort via env; real isolation needs network namespace)
    if not allow_internet:
        # Common pattern to discourage accidental network use
        env["NO_PROXY"] = "*"
        env["http_proxy"] = ""
        env["https_proxy"] = ""
        env["HTTP_PROXY"] = ""
        env["HTTPS_PROXY"] = ""

    if extra_env:
        env.update(extra_env)

    # Working directory = session work dir
    cwd = str(session.work_dir) if session.work_dir else None

    # Normalize code (strip common indentation)
    code = textwrap.dedent(code).strip()

    start = asyncio.get_event_loop().time()

    try:
        proc = await asyncio.create_subprocess_exec(
            python_bin,
            "-c",
            code,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=env,
            limit=settings.max_output_chars * 2,
        )

        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            duration = (asyncio.get_event_loop().time() - start) * 1000
            return ExecutionResult(
                success=False,
                error=f"Execution timed out after {timeout} seconds",
                exit_code=-1,
                duration_ms=duration,
            )

        duration = (asyncio.get_event_loop().time() - start) * 1000
        stdout = stdout_b.decode("utf-8", errors="replace")[: settings.max_output_chars]
        stderr = stderr_b.decode("utf-8", errors="replace")[: settings.max_output_chars]

        return ExecutionResult(
            success=proc.returncode == 0,
            stdout=stdout,
            stderr=stderr,
            exit_code=proc.returncode or 0,
            duration_ms=duration,
        )

    except Exception as e:
        duration = (asyncio.get_event_loop().time() - start) * 1000
        return ExecutionResult(
            success=False,
            error=str(e),
            exit_code=-1,
            duration_ms=duration,
        )


async def pip_install(
    session: Session,
    packages: list[str],
    *,
    timeout: int = 120,
    allow_internet: bool = True,
) -> ExecutionResult:
    """Install packages into the session's virtualenv."""
    if not packages:
        return ExecutionResult(success=True, stdout="No packages specified")

    # Basic sanitization
    clean = []
    for p in packages:
        p = p.strip()
        if not p or any(c in p for c in [";", "|", "&", "`", "$", "(", ")", "<", ">"]):
            return ExecutionResult(
                success=False,
                error=f"Invalid package name: {p!r}",
            )
        clean.append(p)

    python_bin = session_manager.get_python_bin(session)
    cmd = [python_bin, "-m", "pip", "install", "--disable-pip-version-check", *clean]

    env = os.environ.copy()
    if not allow_internet:
        return ExecutionResult(
            success=False,
            error="Internet is required for pip install. Set allow_internet=true.",
        )

    start = asyncio.get_event_loop().time()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(session.work_dir) if session.work_dir else None,
            env=env,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return ExecutionResult(
                success=False,
                error=f"pip install timed out after {timeout}s",
            )

        duration = (asyncio.get_event_loop().time() - start) * 1000
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")

        if proc.returncode == 0:
            session.installed_packages.update(clean)

        return ExecutionResult(
            success=proc.returncode == 0,
            stdout=stdout,
            stderr=stderr,
            exit_code=proc.returncode or 0,
            duration_ms=duration,
        )
    except Exception as e:
        return ExecutionResult(success=False, error=str(e))


async def list_installed_packages(session: Session) -> ExecutionResult:
    """List packages installed in the session venv."""
    python_bin = session_manager.get_python_bin(session)
    proc = await asyncio.create_subprocess_exec(
        python_bin,
        "-m",
        "pip",
        "list",
        "--format=freeze",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, stderr_b = await proc.communicate()
    return ExecutionResult(
        success=proc.returncode == 0,
        stdout=stdout_b.decode("utf-8", errors="replace"),
        stderr=stderr_b.decode("utf-8", errors="replace"),
        exit_code=proc.returncode or 0,
    )


async def get_environment_info(session: Session) -> dict[str, Any]:
    """Return basic environment information."""
    python_bin = session_manager.get_python_bin(session)

    # Python version
    proc = await asyncio.create_subprocess_exec(
        python_bin,
        "-c",
        "import sys, platform; print(sys.version); print(platform.platform())",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, _ = await proc.communicate()
    lines = stdout_b.decode().strip().splitlines()

    return {
        "session_id": session.session_id,
        "user_id": session.user_id,
        "python_version": lines[0] if lines else "unknown",
        "platform": lines[1] if len(lines) > 1 else "unknown",
        "work_dir": str(session.work_dir),
        "installed_packages_count": len(session.installed_packages),
        "created_at": session.created_at,
        "last_used": session.last_used,
    }
