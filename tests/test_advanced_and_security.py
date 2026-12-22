import hashlib
import hmac
from datetime import datetime, timezone
import json
import pytest

from app.models import RepositorySummary
from app.security import sign_session_id, verify_github_webhook_signature, verify_session_token
from app.services.agent_tools import execute_readonly_tool
from app.services.architecture import build_architecture_map
from app.services.ingestion import ingest_repository_files
from app.services.llm.base import LLMProviderError
from app.services.llm.custom_provider import _validate_custom_endpoint
from app.store import RepositoryStore


def test_tenant_isolation_and_deletion(tmp_path):
    db = tmp_path / "test_isolation.db"
    isolated_store = RepositoryStore(db_path=db)

    repo_a = RepositorySummary(
        id="repo-a",
        owner_session_id="user-alice",
        owner="alice",
        name="alpha",
        full_name="alice/alpha",
        url="https://github.com/alice/alpha",
        branch="main",
        commit_sha="sha-a",
        status="ready",
        file_count=1,
        chunk_count=1,
        created_at=datetime.now(timezone.utc),
    )
    isolated_store.save_repository(repo_a)

    assert isolated_store.get_repository("repo-a", owner_session_id="user-alice") is not None
    assert isolated_store.get_repository("repo-a", owner_session_id="user-bob") is None
    assert isolated_store.list_repositories(owner_session_id="user-bob") == []
    assert isolated_store.delete_repository("repo-a", owner_session_id="user-bob") is False
    assert isolated_store.delete_repository("repo-a", owner_session_id="user-alice") is True


def test_webhook_hmac_and_session_signing():
    secret = "super-secret-key"
    body = b'{"ref":"refs/heads/main"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    assert verify_github_webhook_signature(body, sig, secret) is True
    assert verify_github_webhook_signature(body, "sha256=bad", secret) is False
    assert verify_github_webhook_signature(body, None, secret) is False

    token = sign_session_id("session-123", secret)
    assert verify_session_token(token, secret) == "session-123"
    assert verify_session_token(token + "x", secret) is None


def test_cross_origin_cookie_behind_https_proxy():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    res = client.get("/api/repos", headers={"X-Forwarded-Proto": "https"})
    assert res.status_code == 200
    set_cookie = res.headers.get("set-cookie", "").lower()
    assert "samesite=none" in set_cookie
    assert "secure" in set_cookie
    assert "httponly" in set_cookie


def test_architecture_map_and_readonly_agent_tools():
    files = {
        "app/main.py": "from app.auth import verify\n\ndef handler():\n    return verify()\n",
        "app/auth.py": "def verify():\n    return True\n",
    }
    _, chunks = ingest_repository_files("arch-repo", "sha1", files)
    arch = build_architecture_map(files, chunks)
    assert arch["file_count"] == 2
    assert {"source": "app/main.py", "target": "app/auth.py"} in arch["edges"]

    # Blocked unsafe tool
    blocked = json.loads(execute_readonly_tool("arch-repo", "sha1", "run_shell", {"cmd": "rm -rf /"}))
    assert "error" in blocked


def test_custom_provider_blocks_ssrf():
    with pytest.raises(LLMProviderError):
        _validate_custom_endpoint("http://api.groq.com/openai/v1")
    with pytest.raises(LLMProviderError):
        _validate_custom_endpoint("https://127.0.0.1:8000/v1")
    assert _validate_custom_endpoint("https://api.groq.com/openai/v1/") == "https://api.groq.com/openai/v1"


def test_cors_origins_env_parsing(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("LAYER_CORS_ORIGINS", "https://layer.vercel.app/,http://localhost:3000")
    s1 = Settings()
    assert s1.cors_origins == ["https://layer.vercel.app", "http://localhost:3000"]

    monkeypatch.setenv("LAYER_CORS_ORIGINS", '["https://layer.vercel.app"]')
    s2 = Settings()
    assert s2.cors_origins == ["https://layer.vercel.app"]

    monkeypatch.setenv("LAYER_CORS_ORIGINS", "")
    s3 = Settings()
    assert s3.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_agent_open_file_handles_null_lines_and_synthesis(tmp_path):
    import asyncio
    from app.services.agent_tools import run_agent_investigation
    from app.services.llm.base import BaseProvider
    from app.store import store

    files = {"app/demo.py": "def hello():\n    return 'world'\n"}
    _, chunks = ingest_repository_files("agent-repo", "sha-agent", files)
    store.save_files_and_chunks("agent-repo", files, chunks)

    # Null/invalid line bounds should not raise TypeError/ValueError
    res = json.loads(
        execute_readonly_tool(
            "agent-repo",
            "sha-agent",
            "open_file",
            {"file_path": "app/demo.py", "start_line": None, "end_line": "bad"},
        )
    )
    assert res["start_line"] == 1
    assert len(res["lines"]) == 2

    class MockAgentProvider(BaseProvider):
        default_model = "mock-model"

        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, api_key, model, system_prompt, messages):
            # Ensure strict user/assistant alternation for Anthropic/Gemini compatibility
            roles = [m["role"] for m in messages]
            for i in range(1, len(roles)):
                assert roles[i] != roles[i - 1], f"Consecutive roles: {roles}"
            self.calls += 1
            if self.calls <= 2:
                return json.dumps({"tool": "open_file", "args": {"file_path": "app/demo.py", "start_line": None}}), "mock-model"
            return "The `hello` function returns `'world'` [app/demo.py:1-2].", "mock-model"

    answer, citations, confidence, model_used, trace = asyncio.run(
        run_agent_investigation(
            repo_id="agent-repo",
            commit_sha="sha-agent",
            question="What does hello return?",
            provider=MockAgentProvider(),
            api_key="test-key",
            model=None,
            max_steps=2,
        )
    )
    assert "hello" in answer
    assert len(trace) == 2
    assert len(citations) == 1
    assert confidence in {"supported", "partial"}
    store.delete_repository("agent-repo")
