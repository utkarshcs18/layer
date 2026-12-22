"""Layer FastAPI backend: repository connection, syntax-aware ingestion, hybrid RAG, and BYOK chat."""

from collections import defaultdict, deque
from datetime import datetime, timezone
import logging
from pathlib import PurePosixPath
import time
import uuid

from fastapi import Cookie, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.models import (
    ChatRequest,
    ChatResponse,
    ConnectRepoRequest,
    FileContentResponse,
    RepoFileNode,
    RepositorySummary,
)
from app.security import (
    RedactingLogFilter,
    parse_github_url,
    sign_session_id,
    verify_github_webhook_signature,
    verify_session_token,
)
from app.services.agent_tools import run_agent_investigation
from app.services.architecture import build_architecture_map
from app.services.citations import SYSTEM_PROMPT, build_context_block, build_repo_overview, verify_citations
from app.services.github_client import GitHubClient, GitHubClientError
from app.services.ingestion import detect_language, ingest_repository_files
from app.services.llm.base import LLMProviderError
from app.services.llm.provider_factory import get_provider
from app.services.retrieval import retriever
from app.store import store

# Ensure all logs redact potential API keys
logging.basicConfig(level=logging.INFO)
for handler in logging.getLogger().handlers:
    handler.addFilter(RedactingLogFilter())

app = FastAPI(title=settings.app_name, version=settings.app_version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-LLM-API-Key"],
)

_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path != "/health":
        forwarded_for = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = forwarded_for or (request.client.host if request.client else "unknown")
        now = time.monotonic()
        bucket = _rate_buckets[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= settings.rate_limit_requests_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Try again shortly."},
            )
        bucket.append(now)
    return await call_next(request)


def _resolve_session_id(
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
) -> str:
    """Resolve or issue a signed HttpOnly session cookie for tenant isolation."""
    # Allow explicit test/API session header or signed cookie; issue a unique ID per new visitor
    verified = verify_session_token(layer_session, settings.session_secret)
    if verified:
        return verified
    session_id = uuid.uuid4().hex
    signed = sign_session_id(session_id, settings.session_secret)
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    is_https = request.url.scheme == "https" or forwarded_proto == "https"
    response.set_cookie(
        key="layer_session",
        value=signed,
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
    )
    return session_id


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


@app.get("/api/repos", response_model=list[RepositorySummary])
def list_repositories(
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> list[RepositorySummary]:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    return store.list_repositories(owner_session_id=tenant)


@app.post("/api/repos", response_model=RepositorySummary, status_code=201)
async def connect_repository(
    payload: ConnectRepoRequest,
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> RepositorySummary:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    try:
        owner, repo_name = parse_github_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    client = GitHubClient()
    try:
        repo_data = await client.fetch_repository(owner, repo_name, branch=payload.branch)
    except GitHubClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    repo_id = uuid.uuid4().hex[:12]
    safe_files, chunks = ingest_repository_files(repo_id, repo_data.commit_sha, repo_data.files)

    summary = RepositorySummary(
        id=repo_id,
        owner_session_id=tenant,
        owner=repo_data.owner,
        name=repo_data.name,
        full_name=f"{repo_data.owner}/{repo_data.name}",
        url=f"https://github.com/{repo_data.owner}/{repo_data.name}",
        branch=repo_data.branch,
        commit_sha=repo_data.commit_sha,
        status="ready",
        file_count=len(safe_files),
        chunk_count=len(chunks),
        created_at=datetime.now(timezone.utc),
    )
    store.save_repository(summary)
    store.save_files_and_chunks(repo_id, safe_files, chunks)
    return summary


@app.post("/api/repos/{repo_id}/reindex", response_model=RepositorySummary)
async def reindex_repository(
    repo_id: str,
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> RepositorySummary:
    """Re-fetch and re-index a repository (uses 0 LLM tokens) to pick up new commits or file types."""
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    existing = store.get_repository(repo_id, owner_session_id=tenant)
    if existing is None:
        raise HTTPException(status_code=404, detail="Repository not found.")

    client = GitHubClient()
    try:
        repo_data = await client.fetch_repository(existing.owner, existing.name, branch=existing.branch)
    except GitHubClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_files, chunks = ingest_repository_files(repo_id, repo_data.commit_sha, repo_data.files)
    updated = existing.model_copy(
        update={
            "commit_sha": repo_data.commit_sha,
            "file_count": len(safe_files),
            "chunk_count": len(chunks),
            "status": "ready",
            "error_message": None,
        }
    )
    store.save_repository(updated)
    store.save_files_and_chunks(repo_id, safe_files, chunks)
    return updated


@app.delete("/api/repos/{repo_id}")
def delete_repository(
    repo_id: str,
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict[str, str]:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    if not store.delete_repository(repo_id, owner_session_id=tenant):
        raise HTTPException(status_code=404, detail="Repository not found.")
    return {"status": "deleted", "repository_id": repo_id}


def _build_file_tree(paths: list[str], chunk_counts: dict[str, int]) -> list[RepoFileNode]:
    root_children: dict[str, dict] = {}

    for path in paths:
        parts = PurePosixPath(path).parts
        cursor = root_children
        for idx, part in enumerate(parts):
            is_file = idx == len(parts) - 1
            if part not in cursor:
                cursor[part] = {
                    "_name": part,
                    "_path": "/".join(parts[: idx + 1]),
                    "_type": "file" if is_file else "dir",
                    "_children": {},
                }
            cursor = cursor[part]["_children"]

    def to_nodes(mapping: dict[str, dict]) -> list[RepoFileNode]:
        items = sorted(
            mapping.values(),
            key=lambda item: (0 if item["_type"] == "dir" else 1, item["_name"].lower()),
        )
        nodes: list[RepoFileNode] = []
        for item in items:
            if item["_type"] == "dir":
                nodes.append(
                    RepoFileNode(
                        path=item["_path"],
                        name=item["_name"],
                        type="dir",
                        children=to_nodes(item["_children"]),
                    )
                )
            else:
                p = item["_path"]
                nodes.append(
                    RepoFileNode(
                        path=p,
                        name=item["_name"],
                        type="file",
                        language=detect_language(p),
                        chunk_count=chunk_counts.get(p, 0),
                    )
                )
        return nodes

    return to_nodes(root_children)


@app.get("/api/repos/{repo_id}/tree", response_model=list[RepoFileNode])
def get_repository_tree(
    repo_id: str,
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> list[RepoFileNode]:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    repo = store.get_repository(repo_id, owner_session_id=tenant)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    paths = store.list_file_paths(repo_id)
    chunks = store.get_chunks(repo_id, commit_sha=repo.commit_sha)
    chunk_counts: dict[str, int] = defaultdict(int)
    for chunk in chunks:
        chunk_counts[chunk.file_path] += 1
    return _build_file_tree(paths, chunk_counts)


@app.get("/api/repos/{repo_id}/architecture")
def get_repository_architecture(
    repo_id: str,
    request: Request,
    response: Response,
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    repo = store.get_repository(repo_id, owner_session_id=tenant)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    paths = store.list_file_paths(repo_id)
    files = {p: (store.get_file_content(repo_id, p) or "") for p in paths}
    chunks = store.get_chunks(repo_id, commit_sha=repo.commit_sha)
    return build_architecture_map(files, chunks)


@app.get("/api/repos/{repo_id}/file", response_model=FileContentResponse)
def get_repository_file(
    repo_id: str,
    request: Request,
    response: Response,
    path: str = Query(..., min_length=1),
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> FileContentResponse:
    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    repo = store.get_repository(repo_id, owner_session_id=tenant)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    content = store.get_file_content(repo_id, path)
    if content is None:
        raise HTTPException(status_code=404, detail="File not found in indexed repository.")
    return FileContentResponse(
        repository_id=repo_id,
        file_path=path,
        commit_sha=repo.commit_sha,
        language=detect_language(path),
        content=content,
        line_count=len(content.splitlines()),
    )


@app.post("/api/chat", response_model=ChatResponse)
async def chat_with_repository(
    payload: ChatRequest,
    request: Request,
    response: Response,
    x_llm_api_key: str | None = Header(default=None, alias="X-LLM-API-Key"),
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> ChatResponse:
    if not x_llm_api_key or not x_llm_api_key.strip():
        raise HTTPException(
            status_code=400,
            detail="Missing X-LLM-API-Key header. Layer uses BYOK and never stores your API key.",
        )

    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    repo = store.get_repository(payload.repository_id, owner_session_id=tenant)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")

    target_sha = payload.commit_sha or repo.commit_sha
    chunks = store.get_chunks(repo.id, commit_sha=target_sha)
    retrieved = retriever.retrieve(chunks, payload.question, top_k=8, commit_sha=target_sha)
    repo_overview = build_repo_overview(store.list_file_paths(repo.id), chunks)

    context_block = build_context_block(
        retrieved,
        max_total_chars=settings.max_context_chars,
        repo_overview=repo_overview,
    )
    messages = [
        {
            "role": m.role,
            "content": (m.content[:600] + " ...[truncated]") if len(m.content) > 600 else m.content,
        }
        for m in payload.history[-4:]
    ]
    messages.append(
        {
            "role": "user",
            "content": f"{context_block}\n\nQuestion: {payload.question}",
        }
    )

    try:
        provider = get_provider(payload.provider)
        if payload.provider == "custom":
            answer_text, model_used = await provider.generate(  # type: ignore[call-arg]
                api_key=x_llm_api_key.strip(),
                model=payload.model,
                system_prompt=SYSTEM_PROMPT,
                messages=messages,
                base_url=payload.custom_base_url,
                provider_name=payload.custom_provider_name,
            )
        else:
            answer_text, model_used = await provider.generate(
                api_key=x_llm_api_key.strip(),
                model=payload.model,
                system_prompt=SYSTEM_PROMPT,
                messages=messages,
            )
    except LLMProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    citations, confidence = verify_citations(answer_text, chunks, retrieved)

    return ChatResponse(
        answer=answer_text,
        citations=citations,
        confidence=confidence,
        repository_id=repo.id,
        commit_sha=target_sha,
        provider=payload.provider,
        model=model_used,
    )


@app.post("/api/agent/investigate", response_model=ChatResponse)
async def agent_investigate_repository(
    payload: ChatRequest,
    request: Request,
    response: Response,
    x_llm_api_key: str | None = Header(default=None, alias="X-LLM-API-Key"),
    layer_session: str | None = Cookie(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> ChatResponse:
    """Layer 3.0 read-only agentic investigation endpoint."""
    if not x_llm_api_key or not x_llm_api_key.strip():
        raise HTTPException(
            status_code=400,
            detail="Missing X-LLM-API-Key header. Layer uses BYOK and never stores your API key.",
        )

    tenant = x_tenant_id or _resolve_session_id(request, response, layer_session)
    repo = store.get_repository(payload.repository_id, owner_session_id=tenant)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")

    target_sha = payload.commit_sha or repo.commit_sha
    try:
        provider = get_provider(payload.provider)
        custom_kwargs = (
            {"base_url": payload.custom_base_url, "provider_name": payload.custom_provider_name}
            if payload.provider == "custom"
            else None
        )
        answer_text, citations, confidence, model_used, _trace = await run_agent_investigation(
            repo_id=repo.id,
            commit_sha=target_sha,
            question=payload.question,
            provider=provider,
            api_key=x_llm_api_key.strip(),
            model=payload.model,
            custom_kwargs=custom_kwargs,
        )
    except LLMProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return ChatResponse(
        answer=answer_text,
        citations=citations,
        confidence=confidence,
        repository_id=repo.id,
        commit_sha=target_sha,
        provider=payload.provider,
        model=model_used,
    )


@app.post("/api/webhooks/github")
async def github_push_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    x_github_delivery: str | None = Header(default=None, alias="X-GitHub-Delivery"),
) -> dict[str, str]:
    """Verify GitHub webhook HMAC-SHA256 signature and handle idempotent push notifications."""
    raw_body = await request.body()
    if not verify_github_webhook_signature(
        raw_body, x_hub_signature_256, settings.github_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing GitHub webhook signature.")

    if x_github_delivery and not store.record_webhook_delivery(x_github_delivery):
        return {"status": "duplicate_ignored", "delivery_id": x_github_delivery}

    return {"status": "accepted", "delivery_id": x_github_delivery or "none"}
