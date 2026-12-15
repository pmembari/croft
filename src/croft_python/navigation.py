"""VS Code-inspired, dependency-free workbench navigation primitives.

The behavior is modeled after VS Code's quick access and text model APIs, not
by copying its Electron/TypeScript source into the terminal.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import re


SKIP_FOLDERS = frozenset({
    ".git", ".venv", "venv", ".next", "node_modules", "target",
    "__pycache__", ".mypy_cache", ".ruff_cache", "dist", "build",
})


def file_candidates(root: Path, limit: int = 5000) -> list[Path]:
    """Collect up to *limit* local files without following folder symlinks."""
    collected: list[Path] = []
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_FOLDERS and not d.startswith("."))
        for name in sorted(names):
            candidate = Path(folder) / name
            if candidate.is_symlink() or not candidate.is_file():
                continue
            collected.append(candidate)
            if len(collected) >= limit:
                return collected
    return collected


def quick_file_matches(root: Path, query: str, limit: int = 80) -> list[Path]:
    """Rank paths by exact filename, prefix, substring, then fuzzy sequence."""
    query = query.strip().replace("\\", "/").casefold()
    if not query:
        return file_candidates(root, limit=limit)
    ranked: list[tuple[tuple[int, int, str], Path]] = []
    for path in file_candidates(root):
        relative = path.relative_to(root).as_posix()
        label = relative.casefold()
        name = path.name.casefold()
        if label == query or name == query:
            score = 0
        elif name.startswith(query):
            score = 1
        elif query in label:
            score = 2
        else:
            remaining = iter(label)
            if not all(any(char == observed for observed in remaining) for char in query):
                continue
            score = 3
        ranked.append(((score, len(label), label), path))
    ranked.sort(key=lambda result: result[0])
    return [path for _, path in ranked[:limit]]


def parse_goto_line(value: str) -> tuple[int, int]:
    """Parse VS Code's one-based :line[:column] syntax."""
    match = re.fullmatch(r"\s*:?(\d+)(?::(\d+))?\s*", value)
    if not match:
        raise ValueError("Use a line number or line:column (for example 42:5)")
    return max(1, int(match.group(1))), max(1, int(match.group(2) or 1))


@dataclass(frozen=True)
class MatchLocation:
    row: int
    start: int
    end: int


def find_next(text: str, term: str, row: int = 0, col: int = 0) -> MatchLocation | None:
    """Return next case-insensitive, wrap-around occurrence in an editor."""
    if not term:
        return None
    lines = text.split("\n")
    if not lines:
        return None
    positions: list[MatchLocation] = []
    needle = term.casefold()
    for line_no, line in enumerate(lines):
        haystack = line.casefold()
        start = 0
        while (at := haystack.find(needle, start)) >= 0:
            positions.append(MatchLocation(line_no, at, at + len(term)))
            start = at + max(1, len(term))
    if not positions:
        return None
    for hit in positions:
        if (hit.row, hit.start) >= (row, col):
            return hit
    return positions[0]
