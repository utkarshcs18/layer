from app.services.citations import build_context_block, build_repo_overview, verify_citations
from app.services.ingestion import ingest_repository_files
from app.services.retrieval import retriever


def test_hybrid_retrieval_and_citation_verification():
    files = {
        "backend/auth.py": (
            "def authenticate_user(token: str) -> bool:\n"
            "    return token.startswith('Bearer ')\n"
        ),
        "backend/db.py": (
            "def connect_postgres(dsn: str):\n"
            "    return {'dsn': dsn}\n"
        ),
    }
    _, chunks = ingest_repository_files("repo1", "commit1", files)

    retrieved = retriever.retrieve(chunks, "Where is authenticate_user implemented?", top_k=2, commit_sha="commit1")
    assert retrieved
    assert retrieved[0].chunk.file_path == "backend/auth.py"

    # Simulated LLM response with one real citation and one hallucinated citation
    answer = (
        "Authentication is handled in [backend/auth.py:1-2]. "
        "It also calls [backend/nonexistent.py:99-120]."
    )
    citations, confidence = verify_citations(answer, chunks, retrieved)
    assert len(citations) == 1
    assert citations[0].file_path == "backend/auth.py"
    assert citations[0].verified is True
    assert confidence == "supported"


def test_broad_query_file_diversity_and_repo_overview():
    files = {
        "README.md": "# App\nFull stack app.\n",
        "backend/routes.py": "def get_users():\n    return []\n\ndef create_user():\n    return {}\n",
        "backend/db.py": "def save_user(u):\n    return u\n",
        "backend/helpers.py": "def h1():\n    return 1\n\ndef h2():\n    return 2\n\ndef h3():\n    return 3\n",
    }
    _, chunks = ingest_repository_files("repo2", "commit2", files)
    retrieved = retriever.retrieve(
        chunks,
        "List the key API routes, services, and trace flow across files",
        top_k=4,
        commit_sha="commit2",
    )
    returned_files = [r.chunk.file_path for r in retrieved]
    # File diversity ensures multiple distinct files are returned instead of all chunks from one file
    assert len(set(returned_files)) >= 3

    overview = build_repo_overview(sorted(files.keys()), chunks)
    ctx = build_context_block(retrieved, repo_overview=overview)
    assert "Repository File Index" in ctx
    assert "backend/routes.py" in ctx
    assert "backend/db.py" in ctx
