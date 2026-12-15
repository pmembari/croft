# Croft Python migration

This migration uses the same conventions as
[pmembari/tui-platform](https://github.com/pmembari/tui-platform):

- **Hatchling + uv** for packaging and environment installation, a `src/` Python package, version from `__about__.py`,
  test environment scripts and an installable console command.
- **Textual** for local CSS-styled TUI widgets (matching tui-platform's
  background, panel, controls, hover, focus and accent colors).
- **Rocky Linux 9 minimal**, Python 3.12, a multi-stage wheel build and a
  non-root runtime user in `Dockerfile`.
- **No HTTP server, browser, localhost, Node.js or Rust compiler** to run
  the new Python entry point.
- The existing Rust implementation remains available in the repository
  until critical editor capabilities have Python equivalents.

## Install locally

Python 3.12–3.14 is required (Rocky Linux build uses Python 3.12).

```sh
cd ~/Desktop/p/P/croft
uv tool install hatch --with uv
hatch env create
hatch run croft .
```

For a Hatch-managed environment:

```sh
hatch run test:test
hatch run lint:check
hatch run croft .
```

The default development environment uses Hatch’s normal user-writable location; the production environment uses `/app/envs/env_croft` inside Rocky Linux. Both use `installer = "uv"`. Existing pytest tests are retained rather than switching test runners.

For the Rocky container build:

```sh
docker build -t croft-python .
docker run --rm -it -v "$PWD:/workspace" croft-python .
```

The bind mount is the only way this example container accesses the host
workspace. Without it, the container filesystem is isolated.

## Functional Python components

| Component | State |
| --- | --- |
| Local file explorer | Implemented with Textual DirectoryTree |
| UTF-8 editor | Implemented with TextArea.code_editor, line numbers, syntax highlighting for bundled supported languages, save and file tabs |
| File creation | Implemented (relative to workspace) |
| Project-wide content search | Implemented (bounded Python scanner); selecting a hit jumps to its line |
| Quick Open (Ctrl+P) | Fuzzy file navigation from the current workspace |
| Go to Line (Ctrl+G) | VS Code-style :line[:column] parser |
| Find/Replace (Ctrl+F/Ctrl+H) | Case-insensitive next-match, single replacement; full replace-all pending |
| Editor tabs (Ctrl+W) | Active-tab close with unsaved-change protection |
| Run current file | Local shell runner for Python, Bash, JavaScript |
| AOI inspector | Local WGS84 GeoJSON Polygon/MultiPolygon validation, bbox and center |
| AOI spatial search | Candidate GeoJSON files with overlapping bounding boxes; not exact intersection |
| Git status / diff / staging / commit | Implemented via local Git executable |
| Integrated shell | Implemented with a local PTY + pyte, line-entry input |
| Extension catalog | Reads bundled and user `extension.toml` manifests |
| Theming | Textual CSS ported from TUI Platform |
| Keyboard | Ctrl+S, Ctrl+N, Ctrl+B, Ctrl+J, Ctrl+Shift+F/G |
| VS Code extension API execution | Not implemented |
| LSP / language diagnostics / autocomplete | Not implemented (VS Code-inspired quick access is not LSP) |
| DAP debugging | Not implemented |
| Python notebook kernel integration | Not implemented |
| Native PDF / raster and remote collaboration viewers | Not implemented |
| Full-screen raw-key terminal applications (vim, htop) | Not yet supported |
| Graphical Chromium/CEF surfaces and 100 FPS measurement | Not implemented |

The Extensions page is intentionally labeled a **registry**, not a working
VS Code extension host. The Run and Debug panel explains that adapters are
still to be ported.

## What to test

1. Launch `croft .` and open a UTF-8 file in Explorer.
2. Edit it, press Ctrl+S and confirm the file changed on disk.
3. Create a file in the new-file input and inspect the file tree.
4. Use Search to locate text in the workspace.
5. Check Source Control, stage a change and commit to a test repository.
6. Enter `pwd` in the integrated terminal and confirm the shell uses your
   current workspace directory.
7. Open Extensions to inspect Croft's bundled manifests.
8. Exit with Ctrl+Q.

Tests are local by design. Automatic GitHub Actions build workflows remain
manual-only as requested. The Rust source is **not** removed prematurely,
because deleting it today would erase functionality still awaiting a Python
port. A later parity-gated migration can retire those sources after tests.

## VS Code and AOI integration scope

The navigation and file-buffer behavior takes architectural inspiration from
Microsoft VS Code's MIT-licensed open-source workbench, including text models,
Quick Open and Go to Line. It does **not** embed the Electron application or
execute unmodified VS Code extensions. VS Code's extension host and Monaco
editor need a separate compatibility layer in a future migration stage.

The Area-of-Interest (AOI) pane is intentionally local and offline. It supports
WGS84 GeoJSON Polygon, MultiPolygon, Feature and FeatureCollection geometries,
validates coordinate ranges and closed rings, and calculates a bounding box.
The local catalog button finds GeoJSON files with intersecting **bounding
boxes**, not precise geometry intersections. It does not download STAC items,
perform map rendering, or implement auth providers yet.

### Editor shortcuts

- Ctrl+P: Quick Open files by relative path, name, or fuzzy characters.
- Ctrl+G: Go to Line (enter `:42:5` for line 42, column 5).
- Ctrl+F: Find next match in the active file.
- Ctrl+H: Replace next using `old => new`.
- Ctrl+W: Close current file (refuses to discard unsaved changes).
- Ctrl+S: Save current file.
- Ctrl+J: Toggle terminal.

CI build workflows remain manually triggered only, at the user's request.

## VS Code fork source integration

Croft's Textual editor now reads real language registrations and language
configuration files from **pmembari/vscode** instead of requiring a hardcoded
reimplementation of all file extensions. Install the fork alongside Croft:

```bash
cd ~/Desktop/p/P
git clone --filter=blob:none --sparse https://github.com/pmembari/vscode.git
cd vscode
git sparse-checkout set extensions
cd ../croft
CROFT_VSCODE_ROOT=../vscode hatch run croft .
```

The Python adapter reads `extensions/*/package.json` and the contributed
`language-configuration.json` files from the local VS Code fork.
`Ctrl+/` toggles the current line comment using the **actual contributed
language marker**. The Extensions sidebar reports the detected source
checkout and number of registered language entries.

The VS Code source is read as data; Croft does not compile Electron, run
a browser server or import VS Code's TypeScript text model into Python.
A full JavaScript VS Code extension host is a separate, significant project:
VS Code's extension host depends on its workbench IPC/RPC services and API
implementations. This implementation deliberately makes no claim to run
ordinary VS Code marketplace extensions yet. Trusted Croft-native Python
extensions and its local LSP client continue to work independently.

This source integration reads only local files and does not download the
large fork automatically. The application still works without the fork,
using its original Textual syntax language mappings.
