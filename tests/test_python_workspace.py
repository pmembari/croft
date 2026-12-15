from pathlib import Path
import subprocess

import pytest

from croft_python.workspace import Workspace, WorkspaceError


def test_local_read_write_create_and_escape(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path)
    created = workspace.write("hello.py", "print('hi')\n", create=True)
    assert workspace.relative(created) == "hello.py"
    assert workspace.read("hello.py") == "print('hi')\n"
    workspace.write(created, "print('bye')\n")
    assert workspace.read("hello.py") == "print('bye')\n"
    with pytest.raises(WorkspaceError, match="leaves"):
        workspace.write("../outside.txt", "no", create=True)
    with pytest.raises(WorkspaceError, match="already exists"):
        workspace.write("hello.py", "no", create=True)


def test_symlink_cannot_escape_workspace(tmp_path: Path) -> None:
    external = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    external.write_text("outside")
    link = tmp_path / "unsafe.txt"
    link.symlink_to(external)
    try:
        with pytest.raises(WorkspaceError, match="leaves"):
            Workspace(tmp_path).read(link)
    finally:
        external.unlink()


def test_utf8_search_ignores_hidden_vendor_paths(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path)
    workspace.write("main.py", "line1\nhello world\nhello again\n", create=True)
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "lib.py").write_text("hello")
    hits = workspace.search("HELLO")
    assert [hit.line for hit in hits] == [2, 3]
    assert all(hit.path.name == "main.py" for hit in hits)


def test_git_status_stage_commit(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Croft test"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.invalid"], check=True)
    workspace = Workspace(tmp_path)
    workspace.write("file.txt", "hello\n", create=True)
    assert "file.txt" in workspace.status()
    workspace.stage_all()
    assert "file.txt" in workspace.diff(staged=True)
    assert "file.txt" in workspace.commit("Add sample")
    assert "file.txt" not in workspace.status()
