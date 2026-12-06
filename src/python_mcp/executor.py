"""Python code execution engine with isolation backends and progress."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from .config import settings
from .isolation import IsolationResult, run_isolated
from .session import Session, session_manager

ProgressCallback = Callable[[str, float | None], Awaitable[None]]


@dataclass
class ExecutionResult:
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    error: str | None = None
    duration_ms: float = 0.0
    backend: str = "local"


def _to_execution(r: IsolationResult) -> ExecutionResult:
    return ExecutionResult(
        success=r.success,
        stdout=r.stdout,
        stderr=r.stderr,
        exit_code=r.exit_code,
        error=r.error,
        duration_ms=r.duration_ms,
        backend=r.backend,
    )


async def run_python_code(
    session: Session,
    code: str,
    *,
    timeout: int | None = None,
    allow_internet: bool = False,
    extra_env: dict[str, str] | None = None,
    backend: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> ExecutionResult:
    timeout = min(timeout or settings.default_timeout, settings.max_timeout)
    python_bin = session_manager.get_python_bin(session)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if not allow_internet:
        env["NO_PROXY"] = "*"
        env["http_proxy"] = ""
        env["https_proxy"] = ""
        env["HTTP_PROXY"] = ""
        env["HTTPS_PROXY"] = ""
    if extra_env:
        env.update(extra_env)
    cwd = str(session.work_dir) if session.work_dir else None
    result = await run_isolated(
        python_bin=python_bin,
        code=code,
        cwd=cwd,
        env=env,
        timeout=timeout,
        allow_internet=allow_internet,
        backend_name=backend or session.isolation_backend,
        on_progress=on_progress,
    )
    session.isolation_backend = result.backend
    if result.meta.get("machine_id"):
        session.fly_machine_id = result.meta["machine_id"]
    return _to_execution(result)


async def pip_install(
    session: Session,
    packages: list[str],
    *,
    timeout: int = 120,
    allow_internet: bool = True,
    on_progress: ProgressCallback | None = None,
) -> ExecutionResult:
    if not packages:
        return ExecutionResult(success=True, stdout="No packages specified")
    clean = []
    for p in packages:
        p = p.strip()
        if not p or any(c in p for c in [";", "|", "&", "`", "$", "(", ")", "<", ">"]):
            return ExecutionResult(success=False, error=f"Invalid package name: {p!r}")
        clean.append(p)
    if not allow_internet:
        return ExecutionResult(
            success=False,
            error="Internet is required for pip install. Set allow_internet=true.",
        )
    python_bin = session_manager.get_python_bin(session)
    cmd = [python_bin, "-m", "pip", "install", "--disable-pip-version-check", *clean]
    env = os.environ.copy()
    start = asyncio.get_event_loop().time()
    if on_progress:
        await on_progress(f"Installing {', '.join(clean)}…", 0.1)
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
            return ExecutionResult(success=False, error=f"pip install timed out after {timeout}s")
        duration = (asyncio.get_event_loop().time() - start) * 1000
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")
        if proc.returncode == 0:
            session.installed_packages.update(clean)
        if on_progress:
            await on_progress("Install finished", 1.0)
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
    python_bin = session_manager.get_python_bin(session)
    proc = await asyncio.create_subprocess_exec(
        python_bin, "-m", "pip", "list", "--format=freeze",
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
    python_bin = session_manager.get_python_bin(session)
    proc = await asyncio.create_subprocess_exec(
        python_bin, "-c",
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
        "isolation_backend": session.isolation_backend,
        "fly_machine_id": session.fly_machine_id,
        "session_store": settings.session_store,
    }
