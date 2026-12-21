"""Syntax-aware code ingestion using Tree-sitter for Python, JS/TS, and section-based Markdown."""

import hashlib
from pathlib import PurePosixPath
from typing import Literal

import tree_sitter_javascript as ts_javascript
import tree_sitter_python as ts_python
import tree_sitter_typescript as ts_typescript
from tree_sitter import Language, Parser

from app.config import settings
from app.models import CodeChunk
from app.security import contains_secret_pattern

_PY_LANGUAGE = Language(ts_python.language())
_JS_LANGUAGE = Language(ts_javascript.language())
_TS_LANGUAGE = Language(ts_typescript.language_typescript())
_TSX_LANGUAGE = Language(ts_typescript.language_tsx())

_LANG_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".html": "html",
    ".htm": "html",
    ".ejs": "ejs",
    ".hbs": "handlebars",
    ".pug": "pug",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".less": "less",
    ".vue": "vue",
    ".svelte": "svelte",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".sql": "sql",
    ".graphql": "graphql",
    ".prisma": "prisma",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".xml": "xml",
    ".md": "markdown",
    ".mdx": "markdown",
}


def detect_language(file_path: str) -> str:
    posix = PurePosixPath(file_path)
    name_lower = posix.name.lower()
    if name_lower == "dockerfile":
        return "dockerfile"
    if name_lower == "makefile":
        return "makefile"
    return _LANG_MAP.get(posix.suffix.lower(), "text")


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _get_parser(language: str) -> Parser | None:
    if language == "python":
        return Parser(_PY_LANGUAGE)
    if language == "javascript":
        return Parser(_JS_LANGUAGE)
    if language == "typescript":
        return Parser(_TS_LANGUAGE)
    if language == "tsx":
        return Parser(_TSX_LANGUAGE)
    return None


def _split_oversized_text(
    text: str,
    start_line: int,
    max_chars: int,
    overlap_lines: int,
) -> list[tuple[int, int, str]]:
    """Split an oversized symbol or module into line-bounded windows with accurate 1-based line numbers."""
    lines = text.splitlines()
    if not lines:
        return []

    windows: list[tuple[int, int, str]] = []
    idx = 0
    total = len(lines)

    while idx < total:
        char_count = 0
        end_idx = idx
        while end_idx < total:
            line_len = len(lines[end_idx]) + 1
            if end_idx > idx and char_count + line_len > max_chars:
                break
            char_count += line_len
            end_idx += 1

        chunk_text = "\n".join(lines[idx:end_idx])
        windows.append((start_line + idx, start_line + end_idx - 1, chunk_text))

        if end_idx >= total:
            break
        idx = max(idx + 1, end_idx - overlap_lines)

    return windows


def _extract_symbol_name(node, source_bytes: bytes) -> str:
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return source_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="replace")
    return node.type


def _chunk_tree_sitter(
    repository_id: str,
    commit_sha: str,
    file_path: str,
    language: str,
    content: str,
) -> list[CodeChunk]:
    parser = _get_parser(language)
    if parser is None:
        return []

    source_bytes = content.encode("utf-8")
    tree = parser.parse(source_bytes)
    root = tree.root_node

    target_types: dict[str, Literal["function", "class", "method"]] = {
        "function_definition": "function",
        "class_definition": "class",
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
        "arrow_function": "function",
    }

    chunks: list[CodeChunk] = []
    captured_ranges: list[tuple[int, int]] = []

    def visit(node, parent_class: str | None = None) -> None:
        node_type = node.type

        if node_type in target_types:
            chunk_type = target_types[node_type]
            symbol = _extract_symbol_name(node, source_bytes)

            if parent_class and chunk_type == "function":
                chunk_type = "method"
                symbol = f"{parent_class}.{symbol}"
            elif parent_class and chunk_type == "method":
                symbol = f"{parent_class}.{symbol}"

            start_line = node.start_point[0] + 1
            end_line = node.end_point[0] + 1
            node_text = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

            # Skip tiny anonymous arrow functions (< 3 lines) to avoid noise
            if node_type == "arrow_function" and (end_line - start_line) < 2:
                return

            captured_ranges.append((start_line, end_line))

            if len(node_text) <= settings.max_chunk_chars:
                chunks.append(
                    CodeChunk(
                        id=f"{repository_id}:{commit_sha[:8]}:{file_path}:{start_line}-{end_line}",
                        repository_id=repository_id,
                        commit_sha=commit_sha,
                        file_path=file_path,
                        language=language,
                        symbol=symbol,
                        start_line=start_line,
                        end_line=end_line,
                        chunk_type=chunk_type,
                        content=node_text,
                        content_hash=_hash_text(node_text),
                    )
                )
            else:
                for idx, (w_start, w_end, w_text) in enumerate(
                    _split_oversized_text(
                        node_text, start_line, settings.max_chunk_chars, settings.chunk_overlap_lines
                    )
                ):
                    chunks.append(
                        CodeChunk(
                            id=f"{repository_id}:{commit_sha[:8]}:{file_path}:{w_start}-{w_end}#p{idx}",
                            repository_id=repository_id,
                            commit_sha=commit_sha,
                            file_path=file_path,
                            language=language,
                            symbol=f"{symbol} (part {idx + 1})",
                            start_line=w_start,
                            end_line=w_end,
                            chunk_type=chunk_type,
                            content=w_text,
                            content_hash=_hash_text(w_text),
                        )
                    )

            if chunk_type == "class":
                for child in node.children:
                    visit(child, parent_class=symbol)
            return

        for child in node.children:
            visit(child, parent_class=parent_class)

    visit(root)

    # If no functions/classes were extracted (e.g. config/module-level script), index module windows
    if not chunks and content.strip():
        for idx, (w_start, w_end, w_text) in enumerate(
            _split_oversized_text(content, 1, settings.max_chunk_chars, settings.chunk_overlap_lines)
        ):
            chunks.append(
                CodeChunk(
                    id=f"{repository_id}:{commit_sha[:8]}:{file_path}:{w_start}-{w_end}",
                    repository_id=repository_id,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language=language,
                    symbol=PurePosixPath(file_path).name,
                    start_line=w_start,
                    end_line=w_end,
                    chunk_type="module",
                    content=w_text,
                    content_hash=_hash_text(w_text),
                )
            )

    return chunks


def _chunk_markdown(
    repository_id: str,
    commit_sha: str,
    file_path: str,
    content: str,
) -> list[CodeChunk]:
    lines = content.splitlines()
    if not lines:
        return []

    sections: list[tuple[str, int, int, str]] = []
    current_heading = PurePosixPath(file_path).name
    section_start = 1
    buffer: list[str] = []

    for line_no, line in enumerate(lines, start=1):
        if line.startswith("#") and buffer:
            sections.append((current_heading, section_start, line_no - 1, "\n".join(buffer)))
            current_heading = line.lstrip("#").strip() or current_heading
            section_start = line_no
            buffer = [line]
        else:
            if line.startswith("#") and not buffer:
                current_heading = line.lstrip("#").strip() or current_heading
            buffer.append(line)

    if buffer:
        sections.append((current_heading, section_start, len(lines), "\n".join(buffer)))

    chunks: list[CodeChunk] = []
    for heading, s_start, s_end, s_text in sections:
        if not s_text.strip():
            continue
        for idx, (w_start, w_end, w_text) in enumerate(
            _split_oversized_text(s_text, s_start, settings.max_chunk_chars, settings.chunk_overlap_lines)
        ):
            chunks.append(
                CodeChunk(
                    id=f"{repository_id}:{commit_sha[:8]}:{file_path}:{w_start}-{w_end}",
                    repository_id=repository_id,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language="markdown",
                    symbol=heading if idx == 0 else f"{heading} (part {idx + 1})",
                    start_line=w_start,
                    end_line=w_end,
                    chunk_type="section",
                    content=w_text,
                    content_hash=_hash_text(w_text),
                )
            )
    return chunks


def _chunk_generic_file(
    repository_id: str,
    commit_sha: str,
    file_path: str,
    language: str,
    content: str,
) -> list[CodeChunk]:
    """Chunk HTML, CSS, SQL, Go, Rust, Java, config, and other source files into line-bounded windows."""
    if not content.strip():
        return []
    name = PurePosixPath(file_path).name
    chunks: list[CodeChunk] = []
    for idx, (w_start, w_end, w_text) in enumerate(
        _split_oversized_text(content, 1, settings.max_chunk_chars, settings.chunk_overlap_lines)
    ):
        chunks.append(
            CodeChunk(
                id=f"{repository_id}:{commit_sha[:8]}:{file_path}:{w_start}-{w_end}",
                repository_id=repository_id,
                commit_sha=commit_sha,
                file_path=file_path,
                language=language,
                symbol=name if idx == 0 else f"{name} (part {idx + 1})",
                start_line=w_start,
                end_line=w_end,
                chunk_type="module",
                content=w_text,
                content_hash=_hash_text(w_text),
            )
        )
    return chunks


def ingest_repository_files(
    repository_id: str,
    commit_sha: str,
    files: dict[str, str],
) -> tuple[dict[str, str], list[CodeChunk]]:
    """Filter out secret-bearing files and parse remaining files into syntax-aware CodeChunks."""
    safe_files: dict[str, str] = {}
    all_chunks: list[CodeChunk] = []

    for file_path, content in files.items():
        if contains_secret_pattern(content):
            continue

        safe_files[file_path] = content
        language = detect_language(file_path)

        if language in {"python", "javascript", "typescript", "tsx"}:
            all_chunks.extend(_chunk_tree_sitter(repository_id, commit_sha, file_path, language, content))
        elif language == "markdown":
            all_chunks.extend(_chunk_markdown(repository_id, commit_sha, file_path, content))
        else:
            all_chunks.extend(_chunk_generic_file(repository_id, commit_sha, file_path, language, content))

    return safe_files, all_chunks
