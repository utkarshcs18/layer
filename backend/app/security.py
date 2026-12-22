"""Security utilities: SSRF-safe GitHub URL validation, secret file filtering, and log redaction."""

import hashlib
import hmac
import logging
import re
from pathlib import PurePosixPath
from urllib.parse import urlparse

# Strict owner/repo pattern (GitHub allows alphanumeric, hyphens, underscores, dots)
_OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

# Files and directories that must never be indexed (secrets, credentials, binaries, vendor dirs)
SENSITIVE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.test",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "credentials.json",
    "service-account.json",
    "secrets.yaml",
    "secrets.yml",
    "secrets.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".kdbx",
}

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    "target",
    "vendor",
}

ALLOWED_EXTENSIONS = {
    # Python & JS/TS
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    # Web & Styling
    ".html",
    ".htm",
    ".ejs",
    ".hbs",
    ".pug",
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".vue",
    ".svelte",
    # Systems & Backend Languages
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    # Shell, Data, Config & Docs
    ".sh",
    ".bash",
    ".ps1",
    ".sql",
    ".graphql",
    ".prisma",
    ".yaml",
    ".yml",
    ".toml",
    ".json",
    ".xml",
    ".md",
    ".mdx",
}

ALLOWED_FILENAMES = {
    "dockerfile",
    "makefile",
    "procfile",
}

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"sk-ant-[A-Za-z0-9\-_]{20,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{30,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def parse_github_url(url: str) -> tuple[str, str]:
    """
    Validate and extract (owner, repo) from a GitHub repository URL.

    Prevents SSRF by rejecting non-HTTPS schemes, non-github.com hosts,
    userinfo, ports, query strings, and path traversal.
    """
    raw = url.strip()
    if not raw:
        raise ValueError("Repository URL cannot be empty.")

    parsed = urlparse(raw)
    if parsed.scheme != "https":
        raise ValueError("Only https://github.com URLs are allowed.")
    if parsed.hostname is None or parsed.hostname.lower() != "github.com":
        raise ValueError("Only github.com repositories are supported.")
    if parsed.port is not None or parsed.username is not None or parsed.password is not None:
        raise ValueError("Invalid GitHub URL format.")

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) < 2:
        raise ValueError("URL must include both owner and repository name (e.g. https://github.com/owner/repo).")

    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not _OWNER_REPO_RE.match(owner) or not _OWNER_REPO_RE.match(repo):
        raise ValueError("Invalid GitHub owner or repository name.")
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("Invalid GitHub owner or repository name.")

    return owner, repo


def is_indexable_file(file_path: str) -> bool:
    """Return True if the file path is an allowed source/doc file and not sensitive or ignored."""
    posix = PurePosixPath(file_path)
    parts = posix.parts

    if any(part in IGNORED_DIRS for part in parts):
        return False

    name_lower = posix.name.lower()
    if name_lower in SENSITIVE_FILENAMES or name_lower.startswith(".env."):
        return False

    suffix_lower = posix.suffix.lower()
    if suffix_lower in SENSITIVE_EXTENSIONS:
        return False

    return suffix_lower in ALLOWED_EXTENSIONS or name_lower in ALLOWED_FILENAMES


def contains_secret_pattern(content: str) -> bool:
    """Quick heuristic check to avoid embedding files containing obvious API keys or private keys."""
    return any(pattern.search(content) for pattern in SECRET_PATTERNS)


class RedactingLogFilter(logging.Filter):
    """Logging filter that redacts potential API keys from log messages."""

    _KEY_RE = re.compile(
        r"(sk-[A-Za-z0-9\-_]{12,}|AIza[0-9A-Za-z\-_]{20,}|ghp_[A-Za-z0-9]{20,}|X-LLM-API-Key:\s*\S+)",
        re.IGNORECASE,
    )

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._KEY_RE.sub("[REDACTED]", record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: (self._KEY_RE.sub("[REDACTED]", v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._KEY_RE.sub("[REDACTED]", a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def verify_github_webhook_signature(payload_body: bytes, signature_header: str | None, secret: str | None) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC-SHA256 webhook signature."""
    if not secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def sign_session_id(session_id: str, secret: str) -> str:
    """Create an HMAC-signed session token for HttpOnly cookie authentication."""
    sig = hmac.new(secret.encode("utf-8"), session_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{session_id}.{sig}"


def verify_session_token(token: str | None, secret: str) -> str | None:
    """Verify an HMAC-signed session token and return the session_id if valid."""
    if not token or "." not in token:
        return None
    session_id, sig = token.rsplit(".", 1)
    if not session_id or not sig:
        return None
    expected = hmac.new(secret.encode("utf-8"), session_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return session_id if hmac.compare_digest(expected, sig) else None

