"""Guard: fdroidkit is not on PyPI, so every install hint must use the git URL.

A bare `pip install fdroidkit` / `pip install 'fdroidkit[play]'` fails today ("No matching
distribution") and would install a stranger's package if anyone registered the name (FK-33).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "venv", "build", "dist", "__pycache__", ".pytest_cache"}
SUFFIXES = {".py", ".md", ".yml", ".yaml", ".sh", ".toml", ".txt", ".cfg"}
# `pip install` (or pip3 / python -m pip) naming the fdroidkit package, with or without extras.
HINT = re.compile(r"\bpip3?\s+install\b[^\n]*?(?<![\w./-])fdroidkit(\[[^\]]*\])?(?![\w./-])")


def files():
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel.parts):
            continue
        if p.is_file() and p.suffix in SUFFIXES and p != Path(__file__).resolve():
            yield p


def bare_hints(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if HINT.search(line) and "git+" not in line]


def test_pattern_catches_bare_and_allows_git():
    assert bare_hints("run pip install 'fdroidkit[play]' first")
    assert bare_hints("pip install fdroidkit")
    assert bare_hints("python -m pip install --quiet \"fdroidkit[site]\"")
    assert not bare_hints('pip install "fdroidkit[site] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.10"')
    assert not bare_hints("pip install -e '.[dev]'")
    assert not bare_hints("pip install fdroidserver")


def test_no_bare_pypi_install_hint_in_repo():
    found = []
    for p in files():
        for line in bare_hints(p.read_text(encoding="utf-8", errors="replace")):
            found.append(f"{p.relative_to(ROOT)}: {line}")
    assert not found, "fdroidkit is not on PyPI; use the git+ URL:\n" + "\n".join(found)
