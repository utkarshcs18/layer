import pytest
from app.security import contains_secret_pattern, is_indexable_file, parse_github_url


def test_parse_github_url_valid():
    assert parse_github_url("https://github.com/fastapi/fastapi") == ("fastapi", "fastapi")
    assert parse_github_url("https://github.com/vercel/next.js.git") == ("vercel", "next.js")


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://github.com/owner/repo",
        "https://localhost:8080/owner/repo",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.com/github.com/owner/repo",
        "https://user:pass@github.com/owner/repo",
        "https://github.com/owner",
        "https://github.com/../repo",
    ],
)
def test_parse_github_url_rejects_ssrf_and_invalid(bad_url: str):
    with pytest.raises(ValueError):
        parse_github_url(bad_url)


def test_sensitive_files_are_excluded():
    assert not is_indexable_file(".env")
    assert not is_indexable_file("backend/.env.local")
    assert not is_indexable_file("certs/server.pem")
    assert not is_indexable_file("node_modules/react/index.js")
    assert not is_indexable_file(".git/config")
    assert is_indexable_file("backend/app/main.py")
    assert is_indexable_file("src/components/Chat.tsx")
    assert is_indexable_file("README.md")


def test_secret_pattern_detection():
    assert contains_secret_pattern("OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz1234")
    assert contains_secret_pattern("-----BEGIN RSA PRIVATE KEY-----")
    assert not contains_secret_pattern("def authenticate_user(username: str) -> bool:\n    return True\n")
