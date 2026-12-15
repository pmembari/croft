"""Read built-in VS Code language contributions from a local Code-OSS checkout.

This adapter consumes the genuine extension manifests and language configurations
from pmembari/vscode. It does not import VS Code's Electron editor or claim that
its TypeScript workbench can execute inside Python's Textual event loop.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VSCodeLanguage:
    language_id: str
    extension_name: str
    configuration: Path | None


class VSCodeSource:
    """Lazy, local-only VS Code source adapter with no Node or HTTP requirement."""

    def __init__(self, source_root: Path | None = None) -> None:
        self.root = source_root.resolve() if source_root else self.find_checkout()
        self.by_suffix: dict[str, VSCodeLanguage] = {}
        self.by_name: dict[str, VSCodeLanguage] = {}
        self.language_count = 0
        self._configuration_cache: dict[Path, dict[str, Any]] = {}
        if self.root is not None:
            self._read_languages()

    @staticmethod
    def find_checkout() -> Path | None:
        explicit = os.environ.get("CROFT_VSCODE_ROOT", "").strip()
        if explicit:
            path = Path(explicit).expanduser().resolve()
            return path if (path / "extensions").is_dir() else None
        # A sibling checkout is natural for croft and vscode in the same
        # development directory; never clone or download a large repository.
        source = Path(__file__).resolve()
        candidates = [
            source.parents[3] / "vscode",
            Path.cwd().parent / "vscode",
            Path.home() / "Desktop" / "p" / "P" / "vscode",
        ]
        for candidate in candidates:
            if (candidate / "extensions").is_dir():
                return candidate.resolve()
        return None

    def _read_languages(self) -> None:
        # Keep every file read underneath the chosen checkout; a language
        # manifest is data, never executed by this adapter.
        for package in sorted((self.root / "extensions").glob("*/package.json")):
            try:
                payload = json.loads(package.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            contributions = payload.get("contributes") or {}
            for entry in contributions.get("languages", []):
                if not isinstance(entry, dict):
                    continue
                language_id = entry.get("id")
                if not isinstance(language_id, str) or not language_id:
                    continue
                config_name = entry.get("configuration")
                config_path = None
                if isinstance(config_name, str):
                    potential = (package.parent / config_name).resolve()
                    if potential.is_relative_to(package.parent.resolve()) and potential.is_file():
                        config_path = potential
                language = VSCodeLanguage(language_id, package.parent.name, config_path)
                self.language_count += 1
                for extension in entry.get("extensions", []):
                    if isinstance(extension, str) and extension.startswith("."):
                        self.by_suffix[extension.casefold()] = language
                for filename in entry.get("filenames", []):
                    if isinstance(filename, str):
                        self.by_name[filename.casefold()] = language

    def language_for(self, path: Path) -> VSCodeLanguage | None:
        match = self.by_name.get(path.name.casefold())
        if match:
            return match
        name = path.name.casefold()
        for suffix in sorted(self.by_suffix, key=len, reverse=True):
            if name.endswith(suffix):
                return self.by_suffix[suffix]
        return None

    def configuration_for(self, path: Path) -> dict[str, Any]:
        language = self.language_for(path)
        if language is None or language.configuration is None:
            return {}
        config_path = language.configuration
        if config_path not in self._configuration_cache:
            try:
                self._configuration_cache[config_path] = json.loads(
                    config_path.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeError, json.JSONDecodeError):
                self._configuration_cache[config_path] = {}
        return self._configuration_cache[config_path]

    def line_comment_for(self, path: Path) -> str | None:
        comments = self.configuration_for(path).get("comments") or {}
        line_comment = comments.get("lineComment") if isinstance(comments, dict) else None
        return line_comment if isinstance(line_comment, str) and line_comment else None


def toggle_line_comment(line: str, marker: str) -> str:
    """Apply VS Code's contributed line-comment marker to one editor line."""
    if not marker or not line.strip():
        return line
    indent_size = len(line) - len(line.lstrip(" \t"))
    indentation, content = line[:indent_size], line[indent_size:]
    if content.startswith(marker):
        tail = content[len(marker):]
        if tail.startswith(" "):
            tail = tail[1:]
        return indentation + tail
    return indentation + marker + " " + content
