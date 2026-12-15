"""Local command-line entry point. Never starts an HTTP or Node server."""
from __future__ import annotations

import argparse
from pathlib import Path

from .__about__ import __version__


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="croft", description="Python Croft local terminal workbench"
    )
    parser.add_argument("workspace", nargs="?", default=".", help="Local workspace directory")
    parser.add_argument("--version", action="version", version=f"croft-python {__version__}")
    ns = parser.parse_args(argv)
    workspace = Path(ns.workspace).expanduser().resolve()
    if not workspace.is_dir():
        parser.error(f"not a directory: {workspace}")
    from .ui import CroftApp

    CroftApp(workspace).run()


if __name__ == "__main__":
    main()
