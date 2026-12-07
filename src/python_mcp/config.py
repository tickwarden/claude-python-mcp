"""Configuration for the Python MCP server."""

from __future__ import annotations

import os
from pathlib import Path
from pydantic import BaseModel, Field


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).lower() in ("1", "true", "yes", "on")


def _env_set(name: str, default: str) -> set[str]:
    return {k.strip() for k in os.getenv(name, default).split(",") if k.strip()}


def _codespace_url() -> str:
    name = os.getenv("CODESPACE_NAME")
    domain = os.getenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
    return f"https://{name}-{os.getenv('PORT', '8000')}.{domain}" if name and domain else ""


class Settings(BaseModel):
    """Runtime settings loaded from environment variables."""

    host: str = Field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = Field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    mcp_path: str = Field(default_factory=lambda: os.getenv("MCP_PATH", "/mcp"))

    secret_key: str = Field(
        default_factory=lambda: os.getenv("SECRET_KEY", "change-me-in-production-please")
    )
    require_auth: bool = Field(default_factory=lambda: _env_bool("REQUIRE_AUTH", "true"))
    api_keys: set[str] = Field(
        default_factory=lambda: _env_set("API_KEYS", "")
    )

    work_root: Path = Field(
        default_factory=lambda: Path(os.getenv("WORK_ROOT", "/tmp/python-mcp-sessions"))
    )
    default_timeout: int = Field(default_factory=lambda: int(os.getenv("DEFAULT_TIMEOUT", "30")))
    max_timeout: int = Field(default_factory=lambda: int(os.getenv("MAX_TIMEOUT", "120")))
    max_output_chars: int = Field(
        default_factory=lambda: int(os.getenv("MAX_OUTPUT_CHARS", "100000"))
    )

    isolation_backend: str = Field(
        default_factory=lambda: os.getenv("ISOLATION_BACKEND", "auto")
    )
    use_docker: bool = Field(default_factory=lambda: _env_bool("USE_DOCKER", "false"))
    docker_image: str = Field(
        default_factory=lambda: os.getenv("DOCKER_IMAGE", "python:3.12-slim")
    )
    docker_network: str = Field(
        default_factory=lambda: os.getenv("DOCKER_NETWORK", "none")
    )

    bwrap_bin: str = Field(default_factory=lambda: os.getenv("BWRAP_BIN", "bwrap"))
    nsjail_bin: str = Field(default_factory=lambda: os.getenv("NSJAIL_BIN", "nsjail"))

    fly_api_token: str = Field(default_factory=lambda: os.getenv("FLY_API_TOKEN", ""))
    fly_app_name: str = Field(
        default_factory=lambda: os.getenv("FLY_APP_NAME", "claude-python-mcp")
    )
    fly_org: str = Field(default_factory=lambda: os.getenv("FLY_ORG", "personal"))
    fly_region: str = Field(default_factory=lambda: os.getenv("FLY_REGION", "fra"))
    fly_image: str = Field(
        default_factory=lambda: os.getenv("FLY_IMAGE", "python:3.12-slim")
    )
    fly_machine_cpus: int = Field(
        default_factory=lambda: int(os.getenv("FLY_MACHINE_CPUS", "1"))
    )
    fly_machine_memory_mb: int = Field(
        default_factory=lambda: int(os.getenv("FLY_MACHINE_MEMORY_MB", "512"))
    )
    fly_machine_ttl_seconds: int = Field(
        default_factory=lambda: int(os.getenv("FLY_MACHINE_TTL_SECONDS", "300"))
    )

    session_store: str = Field(
        default_factory=lambda: os.getenv("SESSION_STORE", "memory")
    )
    redis_url: str = Field(
        default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0")
    )
    session_ttl_seconds: int = Field(
        default_factory=lambda: int(os.getenv("SESSION_TTL_SECONDS", "3600"))
    )

    ui_enabled: bool = Field(default_factory=lambda: _env_bool("UI_ENABLED", "true"))
    ui_base_url: str = Field(default_factory=lambda: os.getenv("UI_BASE_URL") or _codespace_url())
    ui_ttl_seconds: int = Field(
        default_factory=lambda: int(os.getenv("UI_TTL_SECONDS", "900"))
    )

    enable_progress: bool = Field(
        default_factory=lambda: _env_bool("ENABLE_PROGRESS", "true")
    )

    class Config:
        arbitrary_types_allowed = True


settings = Settings()
