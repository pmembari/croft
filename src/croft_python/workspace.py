"""Local filesystem, Git and search primitives; no HTTP/network service."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess


class WorkspaceError(Exception):
    """A local workspace operation failed."""


@dataclass(frozen=True)
class SearchHit:
    path: Path
    line: int
    preview: str


class Workspace:
    """Confine editor writes and searches to the selected workspace root."""

    MAX_EDIT_BYTES = 8 * 1024 * 1024

    def __init__(self, path: Path) -> None:
        self.root = path.expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise WorkspaceError(f"not a directory: {self.root}")

    def resolve(self, path: str | Path, *, must_exist: bool = True) -> Path:
        requested = Path(path).expanduser()
        candidate = requested if requested.is_absolute() else self.root / requested
        resolved = candidate.resolve(strict=must_exist)
        if not resolved.is_relative_to(self.root):
            raise WorkspaceError("Path leaves the workspace")
        return resolved

    def relative(self, path: Path) -> str:
        return str(self.resolve(path).relative_to(self.root))

    def read(self, path: str | Path) -> str:
        file = self.resolve(path)
        if not file.is_file():
            raise WorkspaceError("Not a regular file")
        if file.stat().st_size > self.MAX_EDIT_BYTES:
            raise WorkspaceError("File is too large for the text editor")
        data = file.read_bytes()
        if b"\0" in data:
            raise WorkspaceError("Binary files cannot be opened in the text editor")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("This editor currently supports UTF-8 files") from exc

    def write(self, path: str | Path, text: str, *, create: bool = False) -> Path:
        resolved = self.resolve(path, must_exist=not create)
        if create and resolved.exists():
            raise WorkspaceError("File already exists")
        if resolved.exists() and not resolved.is_file():
            raise WorkspaceError("Not a regular file")
        data = text.encode("utf-8")
        if len(data) > self.MAX_EDIT_BYTES:
            raise WorkspaceError("File exceeds editor size limit")
        if not resolved.parent.is_dir():
            raise WorkspaceError("Parent directory does not exist")
        if create:
            with resolved.open("xb") as stream:
                stream.write(data)
        else:
            resolved.write_bytes(data)
        return resolved

    def git(self, *arguments: str) -> str:
        try:
            proc = subprocess.run(
                ["git", "-C", str(self.root), *arguments],
                text=True,
                errors="replace",
                capture_output=True,
                check=False,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkspaceError(f"Git failed: {exc}") from exc
        if proc.returncode:
            raise WorkspaceError((proc.stderr or proc.stdout).strip() or "Git command failed")
        return proc.stdout

    def status(self) -> str:
        return self.git("status", "--short", "--branch")

    def diff(self, staged: bool = False) -> str:
        args = ["diff", "--no-ext-diff"]
        if staged:
            args.append("--cached")
        return self.git(*args)

    def stage_all(self) -> None:
        self.git("add", "--all")

    def unstage_all(self) -> None:
        self.git("reset", "--")

    def commit(self, message: str) -> str:
        message = message.strip()
        if not message:
            raise WorkspaceError("Commit message cannot be empty")
        return self.git("commit", "-m", message)

    def search(self, query: str, max_hits: int = 250) -> list[SearchHit]:
        query = query.strip().casefold()
        if not query:
            return []
        hits: list[SearchHit] = []
        ignored = {".git", ".venv", "venv", "node_modules", "target", "__pycache__", ".next"}
        for path in self.root.rglob("*"):
            if len(hits) >= max_hits:
                break
            if any(part in ignored for part in path.relative_to(self.root).parts):
                continue
            if not path.is_file() or path.is_symlink():
                continue
            try:
                if path.stat().st_size > 1024 * 1024:
                    continue
                with path.open("r", encoding="utf-8") as stream:
                    for number, line in enumerate(stream, 1):
                        if query in line.casefold():
                            hits.append(SearchHit(path, number, line.strip()[:160]))
                            if len(hits) >= max_hits:
                                return hits
            except (OSError, UnicodeError):
                continue
        return hits
