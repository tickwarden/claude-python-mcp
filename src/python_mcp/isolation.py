"""Execution isolation backends: local, bubblewrap, nsjail, Docker, Fly Machines."""

from __future__ import annotations

import asyncio
import logging
import shutil
import textwrap
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

from .config import settings

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, float | None], Awaitable[None]]


@dataclass
class IsolationResult:
    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    error: str | None = None
    duration_ms: float = 0.0
    backend: str = "local"
    meta: dict[str, Any] = field(default_factory=dict)


class IsolationBackend(ABC):
    name: str = "base"

    @abstractmethod
    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult: ...

    async def available(self) -> bool:
        return True


class LocalBackend(IsolationBackend):
    name = "local"

    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult:
        code = textwrap.dedent(code).strip()
        start = asyncio.get_event_loop().time()
        if on_progress:
            await on_progress("Starting local Python process…", 0.05)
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
            if on_progress:
                await on_progress("Running…", 0.3)
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return IsolationResult(
                    success=False,
                    error=f"Execution timed out after {timeout}s",
                    exit_code=-1,
                    duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                    backend=self.name,
                )
            duration = (asyncio.get_event_loop().time() - start) * 1000
            if on_progress:
                await on_progress("Finished", 1.0)
            return IsolationResult(
                success=proc.returncode == 0,
                stdout=stdout_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                stderr=stderr_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                exit_code=proc.returncode or 0,
                duration_ms=duration,
                backend=self.name,
            )
        except Exception as e:
            return IsolationResult(
                success=False,
                error=str(e),
                exit_code=-1,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )


class BubblewrapBackend(IsolationBackend):
    name = "bwrap"

    async def available(self) -> bool:
        return shutil.which(settings.bwrap_bin) is not None

    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult:
        code = textwrap.dedent(code).strip()
        start = asyncio.get_event_loop().time()
        work = cwd or "/tmp"
        cmd = [
            settings.bwrap_bin,
            "--ro-bind", "/", "/",
            "--bind", work, work,
            "--tmpfs", "/tmp",
            "--proc", "/proc",
            "--dev", "/dev",
            "--unshare-pid",
            "--die-with-parent",
            "--chdir", work,
        ]
        if not allow_internet:
            cmd += ["--unshare-net"]
        for k, v in env.items():
            if k in ("PATH", "HOME", "LANG", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE"):
                cmd += ["--setenv", k, v]
        cmd += [python_bin, "-c", code]

        if on_progress:
            await on_progress("Starting bubblewrap sandbox…", 0.1)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=settings.max_output_chars * 2,
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return IsolationResult(
                    success=False,
                    error=f"bwrap timed out after {timeout}s",
                    exit_code=-1,
                    duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                    backend=self.name,
                )
            if on_progress:
                await on_progress("Finished", 1.0)
            return IsolationResult(
                success=proc.returncode == 0,
                stdout=stdout_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                stderr=stderr_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                exit_code=proc.returncode or 0,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )
        except Exception as e:
            return IsolationResult(
                success=False,
                error=str(e),
                exit_code=-1,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )


class NsjailBackend(IsolationBackend):
    name = "nsjail"

    async def available(self) -> bool:
        return shutil.which(settings.nsjail_bin) is not None

    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult:
        code = textwrap.dedent(code).strip()
        start = asyncio.get_event_loop().time()
        work = cwd or "/tmp"
        cmd = [
            settings.nsjail_bin,
            "-Mo",
            "--time_limit", str(timeout),
            "--cwd", work,
            "--bindmount_ro", "/",
            "--bindmount", f"{work}:{work}",
            "--disable_proc",
            "--quiet",
            "--",
            python_bin,
            "-c",
            code,
        ]
        if on_progress:
            await on_progress("Starting nsjail…", 0.1)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={k: env.get(k, "") for k in ("PATH", "HOME", "LANG", "PYTHONUNBUFFERED")},
                limit=settings.max_output_chars * 2,
            )
            stdout_b, stderr_b = await proc.communicate()
            if on_progress:
                await on_progress("Finished", 1.0)
            return IsolationResult(
                success=proc.returncode == 0,
                stdout=stdout_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                stderr=stderr_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                exit_code=proc.returncode or 0,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )
        except Exception as e:
            return IsolationResult(
                success=False,
                error=str(e),
                exit_code=-1,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )


class DockerBackend(IsolationBackend):
    name = "docker"

    async def available(self) -> bool:
        if not shutil.which("docker"):
            return False
        proc = await asyncio.create_subprocess_exec(
            "docker", "info",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        return proc.returncode == 0

    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult:
        code = textwrap.dedent(code).strip()
        start = asyncio.get_event_loop().time()
        network = settings.docker_network if allow_internet else "none"
        work = cwd or "/tmp"
        cmd = [
            "docker", "run", "--rm",
            "--network", network,
            "--cpus", "1",
            "--memory", "512m",
            "-v", f"{work}:/work:rw",
            "-w", "/work",
            "-e", "PYTHONUNBUFFERED=1",
            settings.docker_image,
            "python", "-c", code,
        ]
        if on_progress:
            await on_progress("Starting Docker container…", 0.1)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=settings.max_output_chars * 2,
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout + 30)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return IsolationResult(
                    success=False,
                    error=f"Docker run timed out after {timeout}s",
                    exit_code=-1,
                    duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                    backend=self.name,
                )
            if on_progress:
                await on_progress("Finished", 1.0)
            return IsolationResult(
                success=proc.returncode == 0,
                stdout=stdout_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                stderr=stderr_b.decode("utf-8", errors="replace")[: settings.max_output_chars],
                exit_code=proc.returncode or 0,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )
        except Exception as e:
            return IsolationResult(
                success=False,
                error=str(e),
                exit_code=-1,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
            )


class FlyMachinesBackend(IsolationBackend):
    name = "fly"
    API = "https://api.machines.dev/v1"

    async def available(self) -> bool:
        return bool(settings.fly_api_token and settings.fly_app_name)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {settings.fly_api_token}",
            "Content-Type": "application/json",
        }

    async def run(
        self,
        *,
        python_bin: str,
        code: str,
        cwd: str | None,
        env: dict[str, str],
        timeout: int,
        allow_internet: bool,
        on_progress: ProgressCallback | None = None,
    ) -> IsolationResult:
        import base64
        import httpx

        code = textwrap.dedent(code).strip()
        start = asyncio.get_event_loop().time()
        app = settings.fly_app_name
        machine_id: str | None = None
        b64 = base64.b64encode(code.encode()).decode()
        guest_cmd = (
            f"python -c \"import base64; exec(base64.b64decode('{b64}').decode())\""
        )
        config = {
            "name": f"mcp-ephemeral-{int(start)}",
            "region": settings.fly_region,
            "config": {
                "image": settings.fly_image,
                "guest": {
                    "cpu_kind": "shared",
                    "cpus": settings.fly_machine_cpus,
                    "memory_mb": settings.fly_machine_memory_mb,
                },
                "auto_destroy": True,
                "restart": {"policy": "no"},
                "env": {"PYTHONUNBUFFERED": "1"},
                "init": {"cmd": ["/bin/sh", "-c", guest_cmd]},
            },
        }
        if not allow_internet:
            logger.warning(
                "Fly Machines cannot fully disable network; allow_internet=false is best-effort"
            )
        try:
            async with httpx.AsyncClient(timeout=timeout + 60) as client:
                if on_progress:
                    await on_progress("Creating ephemeral Fly Machine…", 0.1)
                r = await client.post(
                    f"{self.API}/apps/{app}/machines",
                    headers=self._headers(),
                    json=config,
                )
                if r.status_code >= 400:
                    return IsolationResult(
                        success=False,
                        error=f"Fly API create failed: {r.status_code} {r.text}",
                        exit_code=-1,
                        duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                        backend=self.name,
                    )
                data = r.json()
                machine_id = data.get("id")
                if on_progress:
                    await on_progress(f"Machine {machine_id} started, waiting for exit…", 0.4)
                deadline = asyncio.get_event_loop().time() + timeout + 30
                stdout, stderr, exit_code = "", "", -1
                while asyncio.get_event_loop().time() < deadline:
                    await asyncio.sleep(1.5)
                    sr = await client.get(
                        f"{self.API}/apps/{app}/machines/{machine_id}",
                        headers=self._headers(),
                    )
                    if sr.status_code >= 400:
                        continue
                    sdata = sr.json()
                    state = sdata.get("state") or sdata.get("status")
                    if state in ("stopped", "destroyed", "failed"):
                        exit_code = 0 if state == "stopped" else 1
                        if on_progress:
                            await on_progress(f"Machine {state}", 0.9)
                        break
                if machine_id:
                    try:
                        await client.delete(
                            f"{self.API}/apps/{app}/machines/{machine_id}",
                            headers=self._headers(),
                        )
                    except Exception:
                        pass
                if on_progress:
                    await on_progress("Finished", 1.0)
                return IsolationResult(
                    success=exit_code == 0,
                    stdout=stdout,
                    stderr=stderr or f"Machine state terminal (id={machine_id})",
                    exit_code=exit_code,
                    duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                    backend=self.name,
                    meta={"machine_id": machine_id},
                )
        except Exception as e:
            if machine_id:
                try:
                    async with httpx.AsyncClient(timeout=15) as client:
                        await client.delete(
                            f"{self.API}/apps/{app}/machines/{machine_id}",
                            headers=self._headers(),
                        )
                except Exception:
                    pass
            return IsolationResult(
                success=False,
                error=str(e),
                exit_code=-1,
                duration_ms=(asyncio.get_event_loop().time() - start) * 1000,
                backend=self.name,
                meta={"machine_id": machine_id},
            )


_BACKENDS: dict[str, IsolationBackend] = {
    "local": LocalBackend(),
    "bwrap": BubblewrapBackend(),
    "nsjail": NsjailBackend(),
    "docker": DockerBackend(),
    "fly": FlyMachinesBackend(),
}


async def select_backend(preferred: str | None = None) -> IsolationBackend:
    name = (preferred or settings.isolation_backend or "auto").lower()
    if settings.use_docker and name == "auto":
        name = "docker"
    if name != "auto":
        backend = _BACKENDS.get(name)
        if backend and await backend.available():
            return backend
        logger.warning("Requested backend %s unavailable, falling back to auto", name)
    for candidate in ("bwrap", "nsjail", "docker", "local"):
        b = _BACKENDS[candidate]
        if await b.available():
            logger.info("Isolation backend selected: %s", b.name)
            return b
    return _BACKENDS["local"]


async def run_isolated(
    *,
    python_bin: str,
    code: str,
    cwd: str | None,
    env: dict[str, str],
    timeout: int,
    allow_internet: bool,
    backend_name: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> IsolationResult:
    backend = await select_backend(backend_name)
    return await backend.run(
        python_bin=python_bin,
        code=code,
        cwd=cwd,
        env=env,
        timeout=timeout,
        allow_internet=allow_internet,
        on_progress=on_progress,
    )
