from pathlib import Path

from croft_python.extensions import read_extensions


def test_loads_extension_manifests(tmp_path: Path) -> None:
    ext = tmp_path / "lsp-python"
    ext.mkdir()
    (ext / "extension.toml").write_text(
        'id = "lsp-python"\n'
        'name = "Python"\n'
        'description = "Python tools"\n'
        'builtin = true\n'
        '[[languages]]\nid = "python"\n'
        '[[language_servers]]\nname = "ty"\n',
        encoding="utf-8",
    )
    hidden = tmp_path / "internal"
    hidden.mkdir()
    (hidden / "extension.toml").write_text('id = "internal"\nhidden = true\n')
    extensions = read_extensions([tmp_path])
    assert len(extensions) == 1
    assert extensions[0].identifier == "lsp-python"
    assert extensions[0].servers == 1
    assert extensions[0].languages == 1


def test_malformed_manifest_is_skipped(tmp_path: Path) -> None:
    ext = tmp_path / "bad"
    ext.mkdir()
    (ext / "extension.toml").write_text("not valid toml !")
    assert read_extensions([tmp_path]) == []
