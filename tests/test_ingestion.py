from app.services.ingestion import ingest_repository_files


def test_python_tree_sitter_chunking_preserves_symbols_and_lines():
    sample_py = (
        "def authenticate_user(token: str) -> bool:\n"
        "    if not token:\n"
        "        return False\n"
        "    return token == 'valid'\n\n"
        "class AuthService:\n"
        "    def verify(self, user_id: str) -> bool:\n"
        "        return bool(user_id)\n"
    )
    safe_files, chunks = ingest_repository_files(
        repository_id="repo1",
        commit_sha="abc123456789",
        files={"backend/auth.py": sample_py, "secrets.py": "API_KEY = 'sk-abcdefghijklmnopqrstuvwxyz1234'"},
    )

    assert "backend/auth.py" in safe_files
    assert "secrets.py" not in safe_files

    symbols = {c.symbol for c in chunks}
    assert "authenticate_user" in symbols
    assert "AuthService" in symbols
    assert "AuthService.verify" in symbols

    auth_fn = next(c for c in chunks if c.symbol == "authenticate_user")
    assert auth_fn.start_line == 1
    assert auth_fn.end_line == 4
    assert auth_fn.commit_sha == "abc123456789"


def test_typescript_and_markdown_chunking():
    sample_ts = (
        "export function formatCitation(path: string, line: number): string {\n"
        "  return `${path}:${line}`;\n"
        "}\n"
    )
    sample_md = "# Overview\nLayer indexes code.\n\n## Security\nNever store keys.\n"

    _, chunks = ingest_repository_files(
        repository_id="repo1",
        commit_sha="def987654",
        files={"src/utils.ts": sample_ts, "README.md": sample_md},
    )

    ts_chunk = next(c for c in chunks if c.file_path == "src/utils.ts")
    assert ts_chunk.symbol == "formatCitation"
    assert ts_chunk.start_line == 1
    assert ts_chunk.end_line == 3

    md_sections = [c.symbol for c in chunks if c.file_path == "README.md"]
    assert "Overview" in md_sections
    assert "Security" in md_sections


def test_html_css_sql_ingestion():
    files = {
        "index.html": "<html><body><h1>App</h1><script src='app.js'></script></body></html>",
        "views/home.ejs": "<html><body><%= user.name %></body></html>",
        "styles.css": "body { background: #fff; }\n",
        "schema.sql": "CREATE TABLE users (id INT PRIMARY KEY);\n",
    }
    safe, chunks = ingest_repository_files("repo2", "sha222", files)
    assert len(safe) == 4
    langs = {c.language for c in chunks}
    assert {"html", "ejs", "css", "sql"}.issubset(langs)
