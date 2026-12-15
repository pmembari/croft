from pathlib import Path
import json

from croft_python.vscode_source import VSCodeSource, toggle_line_comment


def test_vscode_language_contributions_reused_locally(tmp_path: Path) -> None:
    extension = tmp_path / "extensions" / "python"
    extension.mkdir(parents=True)
    (extension / "package.json").write_text(json.dumps({
        "name": "python",
        "contributes": {
            "languages": [{
                "id": "python", "extensions": [".py", ".pyi"],
                "filenames": ["SConstruct"],
                "configuration": "./language-configuration.json",
            }],
        },
    }))
    (extension / "language-configuration.json").write_text(
        json.dumps({"comments": {"lineComment": "#"}})
    )
    adapter = VSCodeSource(tmp_path)
    assert adapter.language_count == 1
    assert adapter.language_for(Path("main.py")).language_id == "python"
    assert adapter.language_for(Path("main.pyi")).language_id == "python"
    assert adapter.language_for(Path("SConstruct")).language_id == "python"
    assert adapter.line_comment_for(Path("main.py")) == "#"


def test_comment_action_uses_language_marker():
    assert toggle_line_comment("    x = 1", "#") == "    # x = 1"
    assert toggle_line_comment("    # x = 1", "#") == "    x = 1"
    assert toggle_line_comment("", "#") == ""
    assert toggle_line_comment("  code", "//") == "  // code"


def test_language_config_path_does_not_escape_extension(tmp_path: Path):
    extension = tmp_path / "extensions" / "sample"
    extension.mkdir(parents=True)
    (extension / "package.json").write_text(json.dumps({
        "contributes": {"languages": [{
            "id": "sample", "extensions": [".sample"], "configuration": "../../secret.json",
        }]},
    }))
    (tmp_path / "secret.json").write_text('{"comments":{"lineComment":"#"}}')
    adapter = VSCodeSource(tmp_path)
    assert adapter.line_comment_for(Path("a.sample")) is None
