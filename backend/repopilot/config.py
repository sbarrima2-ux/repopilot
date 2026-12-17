"""Application configuration loaded from environment variables with safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
        return value if value > 0 else default
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _default_base_dir() -> Path:
    return Path.home() / ".repopilot"


@dataclass(frozen=True)
class Settings:
    """Runtime settings for RepoPilot backend."""

    db_path: Path = field(default_factory=lambda: _default_base_dir() / "repopilot.db")
    cache_dir: Path = field(default_factory=lambda: _default_base_dir() / "cache")
    max_files: int = 10_000
    max_file_bytes: int = 1_048_576  # 1 MB per file
    max_archive_bytes: int = 157_286_400  # 150 MB uncompressed
    github_token: str | None = field(default=None, repr=False)
    optional_ai_enabled: bool = False
    http_timeout_seconds: float = 30.0
    max_preview_bytes: int = 262_144  # 256 KB preview cap
    allowed_roots: tuple[Path, ...] = ()
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "::1", "testserver")
    max_concurrent_jobs: int = 2
    max_queued_jobs: int = 16
    max_retained_jobs: int = 100
    job_retention_seconds: int = 3600

    @classmethod
    def from_env(cls) -> Settings:
        base = _default_base_dir()
        db_raw = os.environ.get("REPOPILOT_DB_PATH")
        cache_raw = os.environ.get("REPOPILOT_CACHE_DIR")
        db_path = Path(db_raw).expanduser() if db_raw else base / "repopilot.db"
        cache_dir = Path(cache_raw).expanduser() if cache_raw else base / "cache"
        token = os.environ.get("REPOPILOT_GITHUB_TOKEN") or None
        if token is not None:
            token = token.strip() or None
        roots_raw = os.environ.get("REPOPILOT_ALLOWED_ROOTS", "").strip()
        allowed_roots = tuple(
            Path(os.path.realpath(os.path.expanduser(p.strip())))
            for p in roots_raw.split(os.pathsep)
            if p.strip()
        )
        hosts_raw = os.environ.get("REPOPILOT_ALLOWED_HOSTS", "").strip()
        allowed_hosts = (
            tuple(h.strip() for h in hosts_raw.split(",") if h.strip())
            if hosts_raw
            else ("127.0.0.1", "localhost", "::1", "testserver")
        )
        return cls(
            db_path=db_path,
            cache_dir=cache_dir,
            max_files=_env_int("REPOPILOT_MAX_FILES", 10_000),
            max_file_bytes=_env_int("REPOPILOT_MAX_FILE_BYTES", 1_048_576),
            max_archive_bytes=_env_int("REPOPILOT_MAX_ARCHIVE_BYTES", 157_286_400),
            github_token=token,
            optional_ai_enabled=_env_bool("REPOPILOT_OPTIONAL_AI_ENABLED", False),
            allowed_roots=allowed_roots,
            allowed_hosts=allowed_hosts,
            max_concurrent_jobs=_env_int("REPOPILOT_MAX_CONCURRENT_JOBS", 2),
            max_queued_jobs=_env_int("REPOPILOT_MAX_QUEUED_JOBS", 16),
            max_retained_jobs=_env_int("REPOPILOT_MAX_RETAINED_JOBS", 100),
            job_retention_seconds=_env_int("REPOPILOT_JOB_RETENTION_SECONDS", 3600),
        )

    def ensure_dirs(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
