"""Configuration for the Python MCP server."""

from __future__ import annotations

import os
from pathlib import Path
from pydantic import BaseModel, Field


class Settings(BaseModel):
    """Runtime settings loaded from environment variables."""

    # Server
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    mcp_path: str = Field(default="/mcp")

    # Security / Auth
    secret_key: str = Field(
        default_factory=lambda: os.getenv("SECRET_KEY", "change-me-in-production-please")
    )
    require_auth: bool = Field(
        default_factory=lambda: os.getenv("REQUIRE_AUTH", "false").lower() == "true"
    )
    # Simple API key for first version (replace with full GitHub OAuth later)
    api_keys: set[str] = Field(
        default_factory=lambda: {
            k.strip() for k in os.getenv("API_KEYS", "dev-key-change-me").split(",") if k.strip()
        }
    )

    # Execution isolation
    work_root: Path = Field(
        default_factory=lambda: Path(os.getenv("WORK_ROOT", "/tmp/python-mcp-sessions"))
    )
    default_timeout: int = Field(default=30)  # seconds
    max_timeout: int = Field(default=120)
    max_output_chars: int = Field(default=100_000)

    # Docker (optional, disabled by default on Fly.io)
    use_docker: bool = Field(
        default_factory=lambda: os.getenv("USE_DOCKER", "false").lower() == "true"
    )
    docker_image: str = Field(default="python:3.12-slim")
    docker_network: str = Field(default="none")  # none = no internet by default

    # Session lifetime
    session_ttl_seconds: int = Field(default=3600)  # 1 hour idle

    class Config:
        arbitrary_types_allowed = True


settings = Settings()
