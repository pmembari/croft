# Optional graphical VS Code workbench

Croft's default UI is a Rust terminal editor. `croft vscode` adds a separate,
opt-in graphical launch mode for users who need **the actual VS Code extension
host and supported VS Code APIs**, rather than Croft's native equivalents.

## Usage

```sh
croft vscode                       # open the current workspace
croft vscode ./project             # open a project or file
croft vscode --new-window          # use a new graphical window
croft vscode --wait                # wait until the graphical window closes
croft vscode --program /usr/bin/codium
croft vscode --extensions-dir ~/.local/share/croft/code-extensions
```

Discovery prioritizes `code-oss`, then `codium`, `code`, and
`code-insiders` on PATH. The `--program` flag allows an absolute path or a
different command on PATH. Croft does **not** automatically download or install
the graphical workbench, Chromium, Node.js or VSIX packages.

The extension host, interactive webviews, command palette, custom editors,
debugging UI and other `vscode.*` services belong to the selected external
workbench. Their availability depends on the executable and the installed
extension. Croft's built-in extension manifests still do **not** execute
arbitrary VS Code JavaScript extensions.

This is an external graphical window, **not an embedded Chromium panel inside
the terminal**. Terminal image overlays are not a browser DOM. Embedding the
Code - OSS workbench into Croft or the surrounding TUI Platform requires a
separate compositor/window integration. No 100 FPS claim is made for this mode.

Use the default `croft` command for the original native editor, its low
startup overhead, and remote terminal support.
