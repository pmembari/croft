"""Discover Croft's bundled declarative extension manifests.

This is a registry browser, not a VS Code extension execution host.
"""
from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class Extension:
    identifier: str
    name: str
    description: str
    builtin: bool
    languages: int
    servers: int


def extension_directories() -> list[Path]:
    roots: list[Path] = []
    development = Path(__file__).resolve().parents[2] / "assets" / "extensions"
    if development.is_dir():
        roots.append(development)
    packaged = resources.files("croft_python").joinpath("bundled_extensions")
    if isinstance(packaged, Path) and packaged.is_dir():
        roots.append(packaged)
    home = Path.home() / ".config" / "croft" / "extensions"
    if home.is_dir():
        roots.append(home)
    return roots


def read_extensions(roots: list[Path] | None = None) -> list[Extension]:
    found: dict[str, Extension] = {}
    for root in roots if roots is not None else extension_directories():
        for manifest in sorted(root.glob("*/extension.toml")):
            try:
                with manifest.open("rb") as stream:
                    data = tomllib.load(stream)
                identifier = data.get("id")
                if not isinstance(identifier, str) or not identifier or data.get("hidden", False):
                    continue
                found[identifier] = Extension(
                    identifier=identifier,
                    name=str(data.get("name", identifier)),
                    description=str(data.get("description", "")),
                    builtin=bool(data.get("builtin", False)),
                    languages=len(data.get("languages", [])),
                    servers=len(data.get("language_servers", [])),
                )
            except (OSError, UnicodeError, tomllib.TOMLDecodeError, ValueError):
                continue
    return sorted(found.values(), key=lambda item: (not item.builtin, item.name.casefold()))
