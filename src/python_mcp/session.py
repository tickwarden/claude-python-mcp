"""Session and environment isolation management."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import settings
from .state import get_state_store

logger = logging.getLogger(__name__)


@dataclass
class Session:
    session_id: str
    user_id: str
    created_at: float = field(default_factory=time.time)
    last_used: float = field(default_factory=time.time)
    work_dir: Path | None = None
    venv_dir: Path | None = None
    installed_packages: set[str] = field(default_factory=set)
    docker_container_id: str | None = None
    fly_machine_id: str | None = None
    isolation_backend: str | None = None

    def touch(self) -> None:
        self.last_used = time.time()

    @property
    def is_expired(self) -> bool:
        return (time.time() - self.last_used) > settings.session_ttl_seconds

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "last_used": self.last_used,
            "work_dir": str(self.work_dir) if self.work_dir else None,
            "venv_dir": str(self.venv_dir) if self.venv_dir else None,
            "installed_packages": sorted(self.installed_packages),
            "docker_container_id": self.docker_container_id,
            "fly_machine_id": self.fly_machine_id,
            "isolation_backend": self.isolation_backend,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Session":
        return cls(
            session_id=d["session_id"],
            user_id=d["user_id"],
            created_at=float(d.get("created_at", time.time())),
            last_used=float(d.get("last_used", time.time())),
            work_dir=Path(d["work_dir"]) if d.get("work_dir") else None,
            venv_dir=Path(d["venv_dir"]) if d.get("venv_dir") else None,
            installed_packages=set(d.get("installed_packages") or []),
            docker_container_id=d.get("docker_container_id"),
            fly_machine_id=d.get("fly_machine_id"),
            isolation_backend=d.get("isolation_backend"),
        )


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()
        settings.work_root.mkdir(parents=True, exist_ok=True)

    def _key(self, user_id: str, session_id: str) -> str:
        return f"{user_id}:{session_id}"

    def _store_key(self, user_id: str, session_id: str) -> str:
        return f"session:{user_id}:{session_id}"

    async def get_or_create(self, user_id: str, session_id: str | None = None) -> Session:
        async with self._lock:
            if not session_id:
                session_id = str(uuid.uuid4())
            key = self._key(user_id, session_id)
            session = self._sessions.get(key)
            if session is None:
                stored = await get_state_store().get(self._store_key(user_id, session_id))
                if stored:
                    session = Session.from_dict(stored)
                    if session.work_dir and not session.work_dir.exists():
                        session.work_dir.mkdir(parents=True, exist_ok=True)
                    if session.venv_dir and not session.venv_dir.exists():
                        await self._create_venv(session)
                    self._sessions[key] = session
            if session is None or session.is_expired:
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
                if not venv_dir.exists():
                    await self._create_venv(session)
            session.touch()
            await self._persist(session)
            return session

    async def _persist(self, session: Session) -> None:
        try:
            await get_state_store().set(
                self._store_key(session.user_id, session.session_id),
                session.to_dict(),
                ttl=settings.session_ttl_seconds,
            )
        except Exception as e:
            logger.warning("Failed to persist session state: %s", e)

    async def _create_venv(self, session: Session) -> None:
        assert session.venv_dir is not None
        proc = await asyncio.create_subprocess_exec(
            "python", "-m", "venv", str(session.venv_dir),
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
        try:
            await get_state_store().delete(self._store_key(session.user_id, session.session_id))
        except Exception:
            pass

    async def cleanup_expired(self) -> int:
        async with self._lock:
            expired = [k for k, s in self._sessions.items() if s.is_expired]
            for k in expired:
                session = self._sessions.pop(k)
                await self._cleanup(session)
            return len(expired)

    def get_python_bin(self, session: Session) -> str:
        assert session.venv_dir is not None
        return str(session.venv_dir / "bin" / "python")


session_manager = SessionManager()
