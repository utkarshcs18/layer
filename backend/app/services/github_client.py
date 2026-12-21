"""SSRF-safe GitHub REST & Git Trees API client with rate-limit backoff and tree truncation fallback."""

import asyncio
import base64
import logging
from dataclasses import dataclass
import httpx

from app.config import settings
from app.security import is_indexable_file

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"


@dataclass
class GitHubRepoData:
    owner: str
    name: str
    default_branch: str
    branch: str
    commit_sha: str
    files: dict[str, str]


class GitHubClientError(Exception):
    """Raised when GitHub API calls fail or hit unrecoverable limits."""


class GitHubClient:
    """Async GitHub REST client restricted strictly to api.github.com."""

    def __init__(self, token: str | None = None) -> None:
        self._token = token or settings.github_token

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Layer-Codebase-RAG/0.1",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def _request_with_backoff(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict[str, str] | None = None,
        max_retries: int = 3,
    ) -> httpx.Response:
        """Perform a GET request with exponential backoff on secondary rate limits."""
        delay = 1.0
        for attempt in range(max_retries + 1):
            resp = await client.get(url, headers=self._headers(), params=params, follow_redirects=False)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (403, 429):
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if remaining == "0" or resp.status_code == 429:
                    if attempt == max_retries:
                        raise GitHubClientError(
                            "GitHub API rate limit exceeded. Configure LAYER_GITHUB_TOKEN for higher limits."
                        )
                    retry_after = resp.headers.get("Retry-After")
                    wait_time = float(retry_after) if retry_after and retry_after.isdigit() else delay
                    await asyncio.sleep(min(wait_time, 10.0))
                    delay *= 2
                    continue
            if resp.status_code == 404:
                raise GitHubClientError("Repository or branch not found (or is private).")
            if 300 <= resp.status_code < 400:
                raise GitHubClientError("Unexpected redirect from GitHub API blocked for security.")
            raise GitHubClientError(f"GitHub API error: HTTP {resp.status_code}")

        raise GitHubClientError("GitHub API request failed after retries.")

    async def _fetch_tree_recursive(
        self,
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        tree_sha: str,
        prefix: str = "",
    ) -> list[dict]:
        """Fetch git tree, falling back to non-recursive subtree traversal if truncated."""
        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/git/trees/{tree_sha}"
        resp = await self._request_with_backoff(client, url, params={"recursive": "1"})
        data = resp.json()

        if not data.get("truncated", False):
            entries = data.get("tree", [])
            if prefix:
                for e in entries:
                    e["path"] = f"{prefix}/{e['path']}"
            return entries

        # Fallback: fetch non-recursive tree and walk subdirectories
        logger.warning("GitHub tree truncated for %s/%s; falling back to subtree traversal", owner, repo)
        resp = await self._request_with_backoff(client, url)
        entries = resp.json().get("tree", [])
        collected: list[dict] = []
        for entry in entries:
            full_path = f"{prefix}/{entry['path']}" if prefix else entry["path"]
            if entry.get("type") == "blob":
                entry_copy = dict(entry)
                entry_copy["path"] = full_path
                collected.append(entry_copy)
            elif entry.get("type") == "tree":
                sub_entries = await self._fetch_tree_recursive(
                    client, owner, repo, entry["sha"], prefix=full_path
                )
                collected.extend(sub_entries)
        return collected

    async def fetch_repository(
        self,
        owner: str,
        repo: str,
        branch: str | None = None,
    ) -> GitHubRepoData:
        """Fetch repository metadata, commit SHA, and indexable source files."""
        async with httpx.AsyncClient(timeout=20.0) as client:
            repo_resp = await self._request_with_backoff(
                client, f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
            )
            repo_meta = repo_resp.json()
            default_branch = repo_meta.get("default_branch", "main")
            target_branch = branch or default_branch

            branch_resp = await self._request_with_backoff(
                client, f"{GITHUB_API_BASE}/repos/{owner}/{repo}/branches/{target_branch}"
            )
            branch_meta = branch_resp.json()
            commit_sha = branch_meta["commit"]["sha"]
            tree_sha = branch_meta["commit"]["commit"]["tree"]["sha"]

            tree_entries = await self._fetch_tree_recursive(client, owner, repo, tree_sha)

            candidate_blobs = [
                e
                for e in tree_entries
                if e.get("type") == "blob"
                and is_indexable_file(e.get("path", ""))
                and (e.get("size") or 0) <= settings.max_file_size_bytes
            ]

            candidate_blobs = candidate_blobs[: settings.max_repo_files]

            semaphore = asyncio.Semaphore(8)
            files: dict[str, str] = {}

            async def _fetch_blob(entry: dict) -> None:
                path = entry["path"]
                sha = entry["sha"]
                async with semaphore:
                    blob_resp = await self._request_with_backoff(
                        client, f"{GITHUB_API_BASE}/repos/{owner}/{repo}/git/blobs/{sha}"
                    )
                    blob_data = blob_resp.json()
                    if blob_data.get("encoding") == "base64":
                        raw_bytes = base64.b64decode(blob_data.get("content", ""))
                        try:
                            text = raw_bytes.decode("utf-8")
                            files[path] = text
                        except UnicodeDecodeError:
                            return

            await asyncio.gather(*[_fetch_blob(b) for b in candidate_blobs])

            return GitHubRepoData(
                owner=owner,
                name=repo,
                default_branch=default_branch,
                branch=target_branch,
                commit_sha=commit_sha,
                files=files,
            )
