"""Session and environment isolation management."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import settings


@dataclass
class Session:
    """Represents an isolated execution environment for a user + chat."""

    session_id: str
    user_id: str
    created_at: float = field(default_factory=time.time)
    last_used: float = field(default_factory=time.time)
    work_dir: Path | None = None
    venv_dir: Path | None = None
    installed_packages: set[str] = field(default_factory=set)
    # Future: docker_container_id, fly_machine_id, etc.

    def touch(self) -> None:
        self.last_used = time.time()

    @property
    def is_expired(self) -> bool:
        return (time.time() - self.last_used) > settings.session_ttl_seconds


class SessionManager:
    """In-memory session manager with filesystem isolation.

    Key = f"{user_id}:{session_id}"
    Each session gets its own working directory + virtualenv.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()
        settings.work_root.mkdir(parents=True, exist_ok=True)

    def _key(self, user_id: str, session_id: str) -> str:
        return f"{user_id}:{session_id}"

    async def get_or_create(self, user_id: str, session_id: str | None = None) -> Session:
        async with self._lock:
            if not session_id:
                session_id = str(uuid.uuid4())

            key = self._key(user_id, session_id)
            session = self._sessions.get(key)

            if session is None or session.is_expired:
                # Clean up old one if present
                if session is not None:
                    await self._cleanup(session)

                work_dir = settings.work_root / hashlib.sha256(key.encode()).hexdigest()[:16]
                work_dir.mkdir(parents=True, exist_ok=True)
                venv_dir = work_dir / ".venv"

                session = Session(
                    session_id=session_id,
                    user_id=user_id,
                    work_dir=work_dir,
                    venv_dir=venv_dir,
                )
                self._sessions[key] = session

                # Create venv if missing
                if not venv_dir.exists():
                    await self._create_venv(session)

            session.touch()
            return session

    async def _create_venv(self, session: Session) -> None:
        """Create a fresh virtual environment for the session."""
        assert session.venv_dir is not None
        proc = await asyncio.create_subprocess_exec(
            "python",
            "-m",
            "venv",
            str(session.venv_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.wait()

    async def _cleanup(self, session: Session) -> None:
        if session.work_dir and session.work_dir.exists():
            try:
                shutil.rmtree(session.work_dir, ignore_errors=True)
            except Exception:
                pass

    async def cleanup_expired(self) -> int:
        """Remove expired sessions. Returns number of cleaned sessions."""
        async with self._lock:
            expired = [k for k, s in self._sessions.items() if s.is_expired]
            for k in expired:
                session = self._sessions.pop(k)
                await self._cleanup(session)
            return len(expired)

    def get_python_bin(self, session: Session) -> str:
        """Return path to the session's python executable."""
        assert session.venv_dir is not None
        return str(session.venv_dir / "bin" / "python")


# Global instance
session_manager = SessionManager()
