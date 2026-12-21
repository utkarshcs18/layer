"""Static architecture & dependency mapper for Python and JS/TS repositories (zero code execution)."""

from dataclasses import dataclass
import re
from pathlib import PurePosixPath

from app.models import CodeChunk

_PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_.]+))", re.MULTILINE)
_JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]""")
_HTML_ASSET_RE = re.compile(r"""(?:src|href)\s*=\s*['"]([^'"]+)['"]""", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"""@import\s+(?:url\()?['"]([^'"]+)['"]\)?""", re.IGNORECASE)


@dataclass
class ModuleEdge:
    source: str
    target: str


def extract_file_imports(file_path: str, content: str, all_paths: set[str]) -> list[str]:
    """Resolve static imports from a file to other indexed files in the repository."""
    suffix = PurePosixPath(file_path).suffix.lower()
    targets: list[str] = []

    if suffix == ".py":
        for m in _PY_IMPORT_RE.finditer(content):
            mod = (m.group(1) or m.group(2) or "").strip(".")
            if not mod:
                continue
            rel_as_path = mod.replace(".", "/")
            for candidate in (f"{rel_as_path}.py", f"{rel_as_path}/__init__.py"):
                if candidate in all_paths and candidate != file_path:
                    targets.append(candidate)
            # Also match suffix (e.g. backend/app/security.py for app.security)
            for p in all_paths:
                if (p.endswith(f"/{rel_as_path}.py") or p.endswith(f"/{rel_as_path}/__init__.py")) and p != file_path:
                    targets.append(p)

    elif suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        parent = PurePosixPath(file_path).parent
        for m in _JS_IMPORT_RE.finditer(content):
            imp = m.group(1)
            if imp.startswith("@/"):
                base = imp[2:]
                candidates = [f"src/{base}", f"frontend/src/{base}", base]
            elif imp.startswith("."):
                resolved = PurePosixPath(parent / imp).as_posix()
                # Normalize .. segments
                parts: list[str] = []
                for part in resolved.split("/"):
                    if part == "..":
                        if parts:
                            parts.pop()
                    elif part and part != ".":
                        parts.append(part)
                candidates = ["/".join(parts)]
            else:
                continue

            for cand in candidates:
                for ext in ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js"):
                    full = f"{cand}{ext}"
                    if full in all_paths and full != file_path:
                        targets.append(full)

    elif suffix in {".html", ".htm", ".ejs", ".css", ".scss"}:
        parent = PurePosixPath(file_path).parent
        pattern = _HTML_ASSET_RE if suffix in {".html", ".htm", ".ejs"} else _CSS_IMPORT_RE
        for m in pattern.finditer(content):
            ref = m.group(1).lstrip("./")
            if ref.startswith("http"):
                continue
            for candidate in (ref, PurePosixPath(parent / m.group(1)).as_posix()):
                if candidate in all_paths and candidate != file_path:
                    targets.append(candidate)

    # Deduplicate preserving order
    return list(dict.fromkeys(targets))


def build_architecture_map(files: dict[str, str], chunks: list[CodeChunk]) -> dict:
    """Build a structured module, symbol, and dependency summary for the repository."""
    all_paths = set(files.keys())
    symbols_by_file: dict[str, list[str]] = {}
    for c in chunks:
        symbols_by_file.setdefault(c.file_path, [])
        if c.symbol not in symbols_by_file[c.file_path]:
            symbols_by_file[c.file_path].append(c.symbol)

    nodes = []
    edges: list[dict[str, str]] = []
    in_degree: dict[str, int] = {p: 0 for p in all_paths}

    for path in sorted(all_paths):
        imports = extract_file_imports(path, files[path], all_paths)
        for tgt in imports:
            edges.append({"source": path, "target": tgt})
            in_degree[tgt] = in_degree.get(tgt, 0) + 1

        nodes.append(
            {
                "path": path,
                "symbols": symbols_by_file.get(path, [])[:10],
                "imports": imports,
            }
        )

    entry_points = [
        n["path"]
        for n in nodes
        if any(
            k in n["path"].lower()
            for k in ("main.py", "app.py", "index.ts", "index.js", "page.tsx", "server.")
        )
        or (in_degree.get(n["path"], 0) == 0 and len(n["imports"]) > 0)
    ]

    return {
        "file_count": len(nodes),
        "edge_count": len(edges),
        "entry_points": entry_points[:10],
        "nodes": nodes,
        "edges": edges,
    }
