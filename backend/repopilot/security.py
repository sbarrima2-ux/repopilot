"""Security validation, path sanitization, safe tarball extraction, and git sandboxing."""

from __future__ import annotations

import io
import ipaddress
import os
import re
import subprocess
import tarfile
from pathlib import Path
from urllib.parse import urlparse


class SecurityValidationError(ValueError):
    """Raised when user input or repository content violates a security invariant."""


_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/~^-]{1,128}$")
_SHELL_META_RE = re.compile(r"[;&|`$<>()\\\n\r\t'\"]")

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{10,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{10,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)\btoken\s+[A-Za-z0-9._\-+/=]{8,}"), "token [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(https?://)([^:@/\s]+):([^@/\s]+)@"), r"\1[REDACTED]:[REDACTED]@"),
]


def redact_secrets(text: str) -> str:
    """Redact credentials and API tokens from logs, warnings, and error messages."""
    if not text:
        return text
    sanitized = text
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def validate_github_url(url: str) -> tuple[str, str]:
    """Validate and parse a public GitHub repository URL into (owner, repo).

    Strictly allows only https://github.com/<owner>/<repo> (with optional .git or
    trailing slash). Rejects SSRF hosts, IP literals, non-HTTPS schemes, userinfo,
    ports, query strings, path traversal, and shell metacharacters.
    """
    if not isinstance(url, str) or not url.strip():
        raise SecurityValidationError("GitHub URL must be a non-empty string.")
    cleaned = url.strip()
    if "\x00" in cleaned or _SHELL_META_RE.search(cleaned):
        raise SecurityValidationError("GitHub URL contains disallowed characters.")
    if any(ch.isspace() for ch in cleaned):
        raise SecurityValidationError("GitHub URL must not contain whitespace.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise SecurityValidationError("Only https:// GitHub URLs are permitted.")
    if parsed.username or parsed.password:
        raise SecurityValidationError("Credentials in GitHub URLs are not permitted.")
    if parsed.port is not None:
        raise SecurityValidationError("Custom ports in GitHub URLs are not permitted.")
    if parsed.query or parsed.fragment or parsed.params:
        raise SecurityValidationError("Query strings and fragments are not permitted in GitHub URLs.")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise SecurityValidationError("Missing hostname in GitHub URL.")

    # Explicitly reject IP literals (IPv4/IPv6) and non-github.com hosts.
    try:
        ipaddress.ip_address(hostname)
        raise SecurityValidationError("IP literal hosts are not permitted.")
    except ValueError:
        pass

    if hostname != "github.com":
        raise SecurityValidationError("Only https://github.com/<owner>/<repo> URLs are allowed.")

    raw_path = parsed.path
    if ".." in raw_path or "\\" in raw_path or "//" in raw_path:
        raise SecurityValidationError("Path traversal segments are not permitted in GitHub URL.")

    segments = [seg for seg in raw_path.strip("/").split("/") if seg]
    if len(segments) != 2:
        raise SecurityValidationError("GitHub URL must match https://github.com/<owner>/<repo>.")

    owner, repo = segments
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not _OWNER_RE.match(owner) or owner in {".", ".."}:
        raise SecurityValidationError("Invalid GitHub owner identifier.")
    if (
        not _REPO_RE.match(repo)
        or repo in {".", ".."}
        or ".." in repo
        or repo.startswith("-")
    ):
        raise SecurityValidationError("Invalid GitHub repository identifier.")

    return owner, repo


def validate_local_path(path_str: str, allowed_roots: tuple[Path, ...] = ()) -> Path:
    """Validate and resolve a local repository directory path."""
    if not isinstance(path_str, str) or not path_str.strip():
        raise SecurityValidationError("Local path must be a non-empty string.")
    if "\x00" in path_str:
        raise SecurityValidationError("Local path must not contain null bytes.")

    expanded = os.path.expanduser(path_str.strip())
    resolved = Path(os.path.realpath(expanded))
    if not resolved.exists():
        raise SecurityValidationError(f"Local path does not exist: {path_str}")
    if not resolved.is_dir():
        raise SecurityValidationError(f"Local path is not a directory: {path_str}")
    if allowed_roots:
        permitted = False
        for root in allowed_roots:
            root_real = Path(os.path.realpath(root))
            try:
                resolved.relative_to(root_real)
                permitted = True
                break
            except ValueError:
                continue
        if not permitted:
            raise SecurityValidationError(
                "Local path is outside configured REPOPILOT_ALLOWED_ROOTS."
            )
    return resolved


def safe_resolve_repo_file(repo_root: Path, rel_path: str) -> Path:
    """Safely resolve a relative file path inside repo_root, blocking traversal and symlink escapes."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise SecurityValidationError("File path must be a non-empty string.")
    if "\x00" in rel_path:
        raise SecurityValidationError("File path must not contain null bytes.")

    normalized = rel_path.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise SecurityValidationError("Absolute file paths are not permitted.")

    parts = [p for p in normalized.split("/") if p]
    if not parts or any(part in {".", ".."} for part in parts):
        raise SecurityValidationError("Path traversal segments are not permitted.")

    root_real = Path(os.path.realpath(repo_root))
    candidate = root_real.joinpath(*parts)
    resolved = Path(os.path.realpath(candidate))

    try:
        resolved.relative_to(root_real)
    except ValueError as exc:
        raise SecurityValidationError("Resolved path escapes repository root.") from exc

    if resolved == root_real:
        raise SecurityValidationError("Path must refer to a file inside the repository root.")
    return resolved


def validate_git_ref(ref: str) -> str:
    """Validate a Git reference (SHA, branch, tag, HEAD~N) against flag injection and ranges."""
    if not isinstance(ref, str) or not ref.strip():
        raise SecurityValidationError("Git ref must be a non-empty string.")
    cleaned = ref.strip()
    if "\x00" in cleaned:
        raise SecurityValidationError("Git ref must not contain null bytes.")
    if cleaned.startswith("-"):
        raise SecurityValidationError("Git ref must not start with '-'.")
    if ".." in cleaned or "@{" in cleaned or cleaned.endswith(".lock") or cleaned.endswith("/"):
        raise SecurityValidationError("Git ref contains disallowed sequence.")
    if not _GIT_REF_RE.match(cleaned):
        raise SecurityValidationError("Git ref contains disallowed characters.")
    return cleaned


def safe_git_command(
    args: list[str],
    cwd: Path,
    timeout: int = 20,
    text: bool = True,
) -> subprocess.CompletedProcess:
    """Execute a read-only git command safely without hooks, fsmonitor, or shell expansion."""
    if not args:
        raise SecurityValidationError("Git command arguments must not be empty.")
    for arg in args:
        if "\x00" in arg:
            raise SecurityValidationError("Git argument contains null byte.")

    cmd = [
        "git",
        "--no-pager",
        "-c",
        "core.pager=cat",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.attributesFile=/dev/null",
        "-c",
        "diff.external=",
        "-c",
        "safe.bareRepository=explicit",
        "-c",
        "protocol.ext.allow=never",
        *args,
    ]
    safe_env: dict[str, str] = {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "LC_ALL": "C",
    }
    for key in ("PATH", "HOME", "SystemRoot", "WINDIR", "TMPDIR", "TEMP", "TMP"):
        val = os.environ.get(key)
        if val is not None:
            safe_env[key] = val

    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=safe_env,
        shell=False,
        capture_output=True,
        text=text,
        timeout=timeout,
        check=False,
    )


def safe_git_archive_bytes(
    repo_root: Path,
    ref: str,
    max_bytes: int = 157_286_400,
    timeout: int = 30,
) -> bytes:
    """Stream `git archive --format=tar <ref> --` with a strict uncompressed byte cap."""
    clean_ref = validate_git_ref(ref)
    cmd = [
        "git",
        "--no-pager",
        "-c",
        "core.pager=cat",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.attributesFile=/dev/null",
        "-c",
        "diff.external=",
        "-c",
        "safe.bareRepository=explicit",
        "-c",
        "protocol.ext.allow=never",
        "archive",
        "--format=tar",
        clean_ref,
        "--",
    ]
    safe_env: dict[str, str] = {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "LC_ALL": "C",
    }
    for key in ("PATH", "HOME", "SystemRoot", "WINDIR", "TMPDIR", "TEMP", "TMP"):
        val = os.environ.get(key)
        if val is not None:
            safe_env[key] = val

    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_root),
        env=safe_env,
        shell=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    chunks: list[bytes] = []
    total = 0
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                proc.kill()
                proc.wait(timeout=5)
                raise SecurityValidationError(
                    f"Git archive for '{clean_ref}' exceeds maximum size limit ({max_bytes} bytes)."
                )
            chunks.append(chunk)
        _, stderr_bytes = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait(timeout=5)
        raise SecurityValidationError(f"Git archive for '{clean_ref}' timed out.") from exc
    except Exception:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        raise

    if proc.returncode != 0:
        err_msg = redact_secrets((stderr_bytes or b"").decode("utf-8", errors="replace").strip())
        raise SecurityValidationError(f"Failed to archive Git ref '{clean_ref}': {err_msg or 'git error'}")
    return b"".join(chunks)


def safe_extract_tarball(
    tar_bytes: bytes,
    dest_dir: Path,
    max_files: int = 10_000,
    max_total_bytes: int = 157_286_400,
    max_file_bytes: int = 1_048_576,
    strip_top_level: bool = True,
) -> Path:
    """Safely extract a gzip/tar archive into dest_dir with strict anti-traversal and size limits.

    Rejects symlinks, hardlinks, device nodes, FIFOs, path traversal (zip-slip),
    and enforces file count, single-file size, and total uncompressed byte limits.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_real = Path(os.path.realpath(dest_dir))

    try:
        tf = tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*")
    except (tarfile.TarError, OSError) as exc:
        raise SecurityValidationError(f"Invalid or corrupted tarball archive: {exc}") from exc

    with tf:
        members: list[tarfile.TarInfo] = []
        max_entries = max_files * 3 + 500
        for member in tf:
            members.append(member)
            if len(members) > max_entries:
                raise SecurityValidationError(
                    f"Archive exceeds maximum entry limit ({max_entries} entries)."
                )

        # Detect single common top-level directory (GitHub tarballs wrap files in owner-repo-sha/)
        common_prefix: str | None = None
        if strip_top_level and members:
            top_segments: set[str] = set()
            for m in members:
                if m.name in {".", "./", ""}:
                    continue
                if m.type == tarfile.XGLTYPE or m.name == "pax_global_header":
                    continue
                clean_name = re.sub(r"^(\./)+", "", m.name.replace("\\", "/")).lstrip("/")
                if not clean_name:
                    continue
                first = clean_name.split("/", 1)[0]
                if first:
                    top_segments.add(first)
            if len(top_segments) == 1:
                only_top = next(iter(top_segments))
                if only_top not in {".", ".."}:
                    common_prefix = only_top

        file_count = 0
        dir_count = 0
        total_bytes = 0

        for member in members:
            if member.type in (tarfile.XGLTYPE, tarfile.XHDTYPE) or member.name == "pax_global_header":
                continue

            if member.issym() or member.islnk():
                raise SecurityValidationError(
                    f"Archive contains disallowed link entry: {member.name}"
                )
            if member.isdev() or member.ischr() or member.isblk() or member.isfifo():
                raise SecurityValidationError(
                    f"Archive contains disallowed special device/FIFO entry: {member.name}"
                )

            raw_name = member.name.replace("\\", "/")
            if "\x00" in raw_name:
                raise SecurityValidationError("Archive entry contains null byte.")
            if raw_name.startswith("/") or re.match(r"^[A-Za-z]:", raw_name):
                raise SecurityValidationError(f"Archive contains absolute path entry: {member.name}")

            parts = [p for p in raw_name.split("/") if p not in {"", "."}]
            if any(p == ".." for p in parts):
                raise SecurityValidationError(f"Archive contains path traversal entry: {member.name}")

            if common_prefix and parts and parts[0] == common_prefix:
                parts = parts[1:]
            if not parts:
                continue

            target_path = dest_real.joinpath(*parts)
            resolved_parent = Path(os.path.realpath(target_path.parent))
            try:
                resolved_parent.relative_to(dest_real)
            except ValueError as exc:
                raise SecurityValidationError(
                    f"Archive entry escapes destination directory: {member.name}"
                ) from exc

            if member.isdir():
                dir_count += 1
                if dir_count > max_files:
                    raise SecurityValidationError(
                        f"Archive exceeds maximum directory limit ({max_files} directories)."
                    )
                target_path.mkdir(parents=True, exist_ok=True)
                continue

            if not member.isfile():
                continue

            file_count += 1
            if file_count > max_files:
                raise SecurityValidationError(
                    f"Archive exceeds maximum file limit ({max_files} files)."
                )

            if member.size < 0 or member.size > max_file_bytes:
                raise SecurityValidationError(
                    f"Archive file '{'/'.join(parts)}' exceeds single-file limit ({max_file_bytes} bytes)."
                )

            extracted = tf.extractfile(member)
            if extracted is None:
                continue

            target_path.parent.mkdir(parents=True, exist_ok=True)
            written_for_file = 0
            with open(target_path, "wb") as out_f:
                while True:
                    chunk = extracted.read(65536)
                    if not chunk:
                        break
                    written_for_file += len(chunk)
                    total_bytes += len(chunk)
                    if written_for_file > max_file_bytes:
                        out_f.close()
                        target_path.unlink(missing_ok=True)
                        raise SecurityValidationError(
                            f"Archive file '{'/'.join(parts)}' exceeded single-file limit during extraction."
                        )
                    if total_bytes > max_total_bytes:
                        out_f.close()
                        target_path.unlink(missing_ok=True)
                        raise SecurityValidationError(
                            f"Archive exceeded total uncompressed byte limit ({max_total_bytes} bytes)."
                        )
                    out_f.write(chunk)

    return dest_real
