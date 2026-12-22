"""Persistent SQLite-backed repository, file, and chunk store with strict repo isolation and deletion."""

from datetime import datetime
import json
from pathlib import Path
import sqlite3
from threading import RLock

from app.models import CodeChunk, RepositorySummary

_DB_PATH = Path(__file__).resolve().parent.parent / "layer_data.db"


class RepositoryStore:
    """Thread-safe SQLite-backed store for indexed repositories, source files, and code chunks."""

    def __init__(self, db_path: Path = _DB_PATH) -> None:
        self._lock = RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS repositories (
                    id TEXT PRIMARY KEY,
                    owner_session_id TEXT NOT NULL DEFAULT 'default',
                    owner TEXT NOT NULL,
                    name TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    branch TEXT NOT NULL,
                    commit_sha TEXT NOT NULL,
                    status TEXT NOT NULL,
                    file_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    error_message TEXT
                );
                CREATE TABLE IF NOT EXISTS webhook_deliveries (
                    delivery_id TEXT PRIMARY KEY,
                    received_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS repo_files (
                    repository_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    content TEXT NOT NULL,
                    PRIMARY KEY (repository_id, file_path)
                );
                CREATE TABLE IF NOT EXISTS repo_chunks (
                    id TEXT PRIMARY KEY,
                    repository_id TEXT NOT NULL,
                    commit_sha TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    language TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    chunk_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    content_hash TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_repo_commit
                    ON repo_chunks (repository_id, commit_sha);
                """
            )
            # Migrate existing repositories table if owner_session_id column is missing
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(repositories)").fetchall()}
            if "owner_session_id" not in cols:
                self._conn.execute(
                    "ALTER TABLE repositories ADD COLUMN owner_session_id TEXT NOT NULL DEFAULT 'default'"
                )
            self._conn.commit()

    def save_repository(self, repo: RepositorySummary) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO repositories (
                    id, owner_session_id, owner, name, full_name, url, branch, commit_sha,
                    status, file_count, chunk_count, created_at, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo.id,
                    repo.owner_session_id,
                    repo.owner,
                    repo.name,
                    repo.full_name,
                    repo.url,
                    repo.branch,
                    repo.commit_sha,
                    repo.status,
                    repo.file_count,
                    repo.chunk_count,
                    repo.created_at.isoformat(),
                    repo.error_message,
                ),
            )
            self._conn.commit()

    def _row_to_repo(self, row: sqlite3.Row) -> RepositorySummary:
        return RepositorySummary(
            id=row["id"],
            owner_session_id=row["owner_session_id"],
            owner=row["owner"],
            name=row["name"],
            full_name=row["full_name"],
            url=row["url"],
            branch=row["branch"],
            commit_sha=row["commit_sha"],
            status=row["status"],
            file_count=row["file_count"],
            chunk_count=row["chunk_count"],
            created_at=datetime.fromisoformat(row["created_at"]),
            error_message=row["error_message"],
        )

    def get_repository(self, repo_id: str, owner_session_id: str | None = None) -> RepositorySummary | None:
        with self._lock:
            if owner_session_id is not None:
                row = self._conn.execute(
                    "SELECT * FROM repositories WHERE id = ? AND owner_session_id = ?",
                    (repo_id, owner_session_id),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT * FROM repositories WHERE id = ?", (repo_id,)
                ).fetchone()
            return self._row_to_repo(row) if row else None

    def list_repositories(self, owner_session_id: str | None = None) -> list[RepositorySummary]:
        with self._lock:
            if owner_session_id is not None:
                rows = self._conn.execute(
                    "SELECT * FROM repositories WHERE owner_session_id = ? ORDER BY created_at DESC",
                    (owner_session_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM repositories ORDER BY created_at DESC"
                ).fetchall()
            return [self._row_to_repo(r) for r in rows]

    def record_webhook_delivery(self, delivery_id: str) -> bool:
        """Return True if delivery_id is new, False if already processed (idempotency)."""
        with self._lock:
            existing = self._conn.execute(
                "SELECT 1 FROM webhook_deliveries WHERE delivery_id = ?", (delivery_id,)
            ).fetchone()
            if existing:
                return False
            self._conn.execute(
                "INSERT INTO webhook_deliveries (delivery_id, received_at) VALUES (?, ?)",
                (delivery_id, datetime.utcnow().isoformat()),
            )
            self._conn.commit()
            return True

    def save_files_and_chunks(
        self,
        repo_id: str,
        files: dict[str, str],
        chunks: list[CodeChunk],
    ) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM repo_files WHERE repository_id = ?", (repo_id,))
            self._conn.execute("DELETE FROM repo_chunks WHERE repository_id = ?", (repo_id,))

            self._conn.executemany(
                "INSERT INTO repo_files (repository_id, file_path, content) VALUES (?, ?, ?)",
                [(repo_id, path, content) for path, content in files.items()],
            )
            self._conn.executemany(
                """
                INSERT INTO repo_chunks (
                    id, repository_id, commit_sha, file_path, language,
                    symbol, start_line, end_line, chunk_type, content, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.id,
                        c.repository_id,
                        c.commit_sha,
                        c.file_path,
                        c.language,
                        c.symbol,
                        c.start_line,
                        c.end_line,
                        c.chunk_type,
                        c.content,
                        c.content_hash,
                    )
                    for c in chunks
                ],
            )
            # Migrate existing repositories table if owner_session_id column is missing
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(repositories)").fetchall()}
            if "owner_session_id" not in cols:
                self._conn.execute(
                    "ALTER TABLE repositories ADD COLUMN owner_session_id TEXT NOT NULL DEFAULT 'default'"
                )
            self._conn.commit()

    def get_file_content(self, repo_id: str, file_path: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT content FROM repo_files WHERE repository_id = ? AND file_path = ?",
                (repo_id, file_path),
            ).fetchone()
            return row["content"] if row else None

    def list_file_paths(self, repo_id: str) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT file_path FROM repo_files WHERE repository_id = ? ORDER BY file_path ASC",
                (repo_id,),
            ).fetchall()
            return [r["file_path"] for r in rows]

    def get_chunks(self, repo_id: str, commit_sha: str | None = None) -> list[CodeChunk]:
        with self._lock:
            if commit_sha:
                rows = self._conn.execute(
                    "SELECT * FROM repo_chunks WHERE repository_id = ? AND commit_sha = ?",
                    (repo_id, commit_sha),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM repo_chunks WHERE repository_id = ?",
                    (repo_id,),
                ).fetchall()
            return [
                CodeChunk(
                    id=r["id"],
                    repository_id=r["repository_id"],
                    commit_sha=r["commit_sha"],
                    file_path=r["file_path"],
                    language=r["language"],
                    symbol=r["symbol"],
                    start_line=r["start_line"],
                    end_line=r["end_line"],
                    chunk_type=r["chunk_type"],
                    content=r["content"],
                    content_hash=r["content_hash"],
                )
                for r in rows
            ]

    def delete_repository(self, repo_id: str, owner_session_id: str | None = None) -> bool:
        """Delete repository metadata, source files, and all indexed chunks."""
        with self._lock:
            if owner_session_id is not None:
                cur = self._conn.execute(
                    "DELETE FROM repositories WHERE id = ? AND owner_session_id = ?",
                    (repo_id, owner_session_id),
                )
            else:
                cur = self._conn.execute("DELETE FROM repositories WHERE id = ?", (repo_id,))
            if cur.rowcount == 0:
                return False
            self._conn.execute("DELETE FROM repo_files WHERE repository_id = ?", (repo_id,))
            self._conn.execute("DELETE FROM repo_chunks WHERE repository_id = ?", (repo_id,))
            self._conn.commit()
            return True


store = RepositoryStore()
