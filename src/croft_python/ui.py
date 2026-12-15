"""Python Croft workbench with the tui-platform Textual design tokens.

The app never serves HTTP, embeds no external browser, and uses the user's
local filesystem and shell directly.
"""
from __future__ import annotations

import asyncio
import shlex
import sys
from pathlib import Path

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    DataTable,
    DirectoryTree,
    Footer,
    Header,
    Input,
    Label,
    RichLog,
    Static,
    TextArea,
)

from .aoi import AOIError, inspect_path, intersecting_geojson_paths
from .navigation import find_next, parse_goto_line, quick_file_matches
from .extensions import Extension, read_extensions
from .lsp import LanguageClient, server_for
from .extension_host import ExtensionHost
from .vscode_source import VSCodeSource, toggle_line_comment
from .terminal import TerminalPane
from .workspace import SearchHit, Workspace, WorkspaceError


# Directly follows the CSS palette and interaction states of
# pmembari/tui-platform/src/platform_tui/app.py.
PLATFORM_CSS = """
Screen { background: #10151c; color: #e5e7eb; }
Header, Footer { background: #171d25; color: #5eead4; }
Button { background: #24303c; color: #e5e7eb; border: round #475569; }
Button:hover { background: #334155; color: #ffffff; }
Button:focus { border: round #5eead4; }
Button.-primary { background: #164e63; color: #f0fdfa; border: round #5eead4; }
Input { background: #10151c; color: #e5e7eb; border: round #475569; }
Input:focus { border: round #5eead4; }
DataTable { background: #171d25; }
DataTable > .datatable--header { background: #24303c; color: #5eead4; text-style: bold; }
DataTable > .datatable--cursor { background: #244b4b; color: #f1f5f9; }
#workbench { height: 1fr; }
#activity { width: 7; background: #171d25; border-right: solid #334155; }
#activity Button { width: 5; min-width: 5; height: 3; min-height: 3; margin: 0 1; border: none; }
#activity Button.selected { background: #164e63; color: #5eead4; text-style: bold; }
#sidebar { width: 37; min-width: 24; background: #171d25; border-right: solid #334155; }
#sidebar-title { height: 3; padding: 1 1 0 2; color: #5eead4; text-style: bold; }
.side-pane { height: 1fr; display: none; padding: 0 1; }
.side-pane.active { display: block; }
.sidebar-actions { height: auto; }
.sidebar-actions Button { min-width: 8; width: auto; height: 3; margin-right: 1; }
#explorer-tree { height: 1fr; background: #171d25; }
#center { width: 1fr; background: #10151c; }
#file-tabs { height: 3; background: #171d25; border-bottom: solid #334155; }
#file-tabs Button { height: 3; min-width: 10; max-width: 26; border: none; background: #24303c; }
#file-tabs Button.current { background: #10151c; color: #5eead4; }
#editor { height: 1fr; background: #10151c; }
#welcome { height: 1fr; content-align: center middle; color: #a0aab8; text-align: center; }
#bottom { height: 18; border-top: solid #334155; background: #10151c; }
#bottom-title { height: 1; padding-left: 1; color: #5eead4; text-style: bold; }
#shell { height: 1fr; }
#statusbar { height: 1; background: #164e63; color: #e5e7eb; padding: 0 1; }
#git-log, #search-results, #extensions-table { height: 1fr; }
#git-message { height: 3; }
#query-input, #new-path, #extension-filter { height: 3; }
#extensions-note { height: 3; color: #a0aab8; }
#vscode-source-status { height: 3; padding: 0 1; color: #5eead4; }
#quick-command { display: none; height: 3; border: round #5eead4; dock: top; }
#quick-results { display: none; height: 11; border: round #334155; dock: top; }
#aoi-summary { height: 8; color: #e5e7eb; padding: 1 1; background: #171d25; }
#aoi-results { height: 1fr; }
#aoi-path { height: 3; }
#debug-note { height: auto; padding: 1 1; color: #a0aab8; }
#debug-args { height: 3; }
"""


class CroftApp(App):
    TITLE = "Croft"
    SUB_TITLE = "Local Python workbench"
    CSS = PLATFORM_CSS
    BINDINGS = [
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+n", "focus_new", "New file"),
        Binding("ctrl+j", "toggle_terminal", "Terminal"),
        Binding("ctrl+space", "complete_code", "Complete", priority=True),
        Binding("ctrl+slash", "toggle_comment", "Toggle Comment", priority=True),
        Binding("ctrl+underscore", "toggle_comment", show=False, priority=True),
        Binding("ctrl+p", "quick_open", "Quick Open", priority=True),
        Binding("ctrl+g", "goto_line", "Go to Line", priority=True),
        Binding("ctrl+f", "find_editor", "Find", priority=True),
        Binding("ctrl+h", "replace_editor", "Replace", priority=True),
        Binding("ctrl+w", "close_tab", "Close Editor", priority=True),
        Binding("escape", "dismiss_quick", "Dismiss", show=False),
        Binding("ctrl+shift+f", "show_search", "Search"),
        Binding("ctrl+shift+g", "show_git", "Git"),
        Binding("ctrl+b", "toggle_sidebar", "Sidebar"),
        Binding("f5", "refresh", "Refresh"),
        Binding("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, root: Path) -> None:
        super().__init__()
        self.workspace = Workspace(root)
        self.buffers: dict[Path, str] = {}
        self.saved: dict[Path, str] = {}
        self.current: Path | None = None
        self.loading_editor = False
        self.active_section = "explorer"
        self.search_hits: list[SearchHit] = []
        self.extension_by_id: dict[str, Extension] = {}
        self.show_terminal = True
        self.lsp_clients = {}
        self.lsp_lock = asyncio.Lock()
        self.extension_host = ExtensionHost()
        self.vscode_source = VSCodeSource()
        self.selected_extension = None
        self.quick_mode = ""
        self.quick_paths: list[Path] = []
        self.aoi_bounds = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="workbench"):
            with Vertical(id="activity"):
                yield Button("▤", id="nav-explorer", tooltip="Explorer")
                yield Button("⌕", id="nav-search", tooltip="Search")
                yield Button("⑂", id="nav-git", tooltip="Source Control")
                yield Button("▶", id="nav-debug", tooltip="Run and Debug")
                yield Button("▦", id="nav-extensions", tooltip="Extensions")

            with Vertical(id="sidebar"):
                yield Static("EXPLORER", id="sidebar-title")
                with Vertical(id="pane-explorer", classes="side-pane active"):
                    with Horizontal(classes="sidebar-actions"):
                        yield Button("New file", id="new-focus", variant="primary")
                        yield Button("Refresh", id="tree-refresh")
                    yield Input(placeholder="New relative file path", id="new-path")
                    yield DirectoryTree(str(self.workspace.root), id="explorer-tree")
                with Vertical(id="pane-search", classes="side-pane"):
                    yield Input(placeholder="Search workspace text", id="query-input")
                    yield Button("Find in files", id="find", variant="primary")
                    yield DataTable(id="search-results", cursor_type="row")
                with Vertical(id="pane-git", classes="side-pane"):
                    with Horizontal(classes="sidebar-actions"):
                        yield Button("Refresh", id="git-refresh")
                        yield Button("Stage all", id="git-stage")
                        yield Button("Unstage", id="git-unstage")
                    yield Input(placeholder="Commit message", id="git-message")
                    with Horizontal(classes="sidebar-actions"):
                        yield Button("Commit", id="git-commit", variant="primary")
                        yield Button("Diff", id="git-diff")
                        yield Button("Staged diff", id="git-staged")
                    yield RichLog(id="git-log", wrap=True, markup=False)
                with Vertical(id="pane-debug", classes="side-pane"):
                    yield Static(
                        "Run the active Python, Bash or JavaScript file in the local PTY.\n"
                        "DAP debugging and breakpoints are not yet implemented.",
                        id="debug-note",
                    )
                    yield Input(placeholder="Optional command arguments", id="debug-args")
                    yield Button("Run active file", id="run-file", variant="primary")
                with Vertical(id="pane-extensions", classes="side-pane"):
                    yield Static(
                        "Select an extension; activate only trusted Python code",
                        id="extensions-note",
                    )
                    yield Static(
                        f"VS Code source: {self.vscode_source.root or 'not found'} "
                        f"({self.vscode_source.language_count} language entries)",
                        id="vscode-source-status",
                    )
                    yield Input(placeholder="Filter extensions", id="extension-filter")
                    yield DataTable(id="extensions-table", cursor_type="row")
                    yield Button("Activate trusted extension", id="activate-extension")
                    yield Input(placeholder="Extension command name", id="extension-command")
                with Vertical(id="pane-aoi", classes="side-pane"):
                    yield Static(
                        "Local GeoJSON AOI · WGS84 bounds and candidate footprint search",
                        id="aoi-intro",
                    )
                    yield Input(
                        placeholder="AOI relative path, e.g. examples/aoi.geojson",
                        id="aoi-path",
                    )
                    yield Button("Inspect AOI", id="inspect-aoi", variant="primary")
                    yield Static("Select a GeoJSON Polygon or MultiPolygon.", id="aoi-summary")
                    yield Button("Find overlapping GeoJSON", id="aoi-scan")
                    yield DataTable(id="aoi-results", cursor_type="row")
            with Vertical(id="center"):
                yield Input(placeholder="Quick Open", id="quick-command")
                yield DataTable(id="quick-results", cursor_type="row")
                with Horizontal(id="file-tabs"):
                    yield Label("Start", id="tabs-placeholder")
                yield Static(
                    "[bold #5eead4]Croft[/bold #5eead4]\n\n"
                    "Local Python + Textual workbench\n"
                    "Select a file from Explorer to begin.\n"
                    "No HTTP server. No browser. No Rust build.",
                    id="welcome",
                    markup=True,
                )
                yield TextArea.code_editor(id="editor", theme="vscode_dark")
                with Vertical(id="bottom"):
                    yield Static("TERMINAL  ·  local interactive shell", id="bottom-title")
                    yield TerminalPane(self.workspace.root, id="shell")
        yield Static(str(self.workspace.root), id="statusbar")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#editor", TextArea).display = False
        self.query_one("#nav-explorer", Button).add_class("selected")
        self.query_one("#search-results", DataTable).add_columns("File", "Line", "Text")
        self.query_one("#extensions-table", DataTable).add_columns("Extension", "Type")
        self.query_one("#quick-results", DataTable).add_column("File")
        self.query_one("#aoi-results", DataTable).add_column("GeoJSON candidate (bbox)")
        self._refresh_extensions()
        self.run_worker(self._refresh_git(), group="git-status", exclusive=True)

    def _status(self, message: str) -> None:
        self.query_one("#statusbar", Static).update(message)

    def show_section(self, section: str) -> None:
        for name in ("explorer", "search", "git", "debug", "extensions"):
            self.query_one(f"#pane-{name}").set_class(name == section, "active")
            self.query_one(f"#nav-{name}", Button).set_class(name == section, "selected")
        self.active_section = section
        self.query_one("#sidebar-title", Static).update(
            {"explorer": "EXPLORER", "search": "SEARCH", "git": "SOURCE CONTROL",
             "debug": "RUN AND DEBUG", "extensions": "EXTENSIONS",
             "aoi": "AREA OF INTEREST"}[section]
        )
        if section == "git":
            self.run_worker(self._refresh_git(), group="git-status", exclusive=True)
        if section == "search":
            self.query_one("#query-input", Input).focus()
        elif section == "aoi":
            self.query_one("#aoi-path", Input).focus()

    def action_show_search(self) -> None:
        self.show_section("search")

    def action_show_git(self) -> None:
        self.show_section("git")

    def action_toggle_sidebar(self) -> None:
        sidebar = self.query_one("#sidebar")
        sidebar.display = not sidebar.display

    def action_toggle_terminal(self) -> None:
        self.show_terminal = not self.show_terminal
        self.query_one("#bottom").display = self.show_terminal

    def action_focus_new(self) -> None:
        self.show_section("explorer")
        self.query_one("#new-path", Input).focus()


    # VS Code-inspired quick access, Go to Line, editor Find/Replace, and
    # multi-editor tab lifecycle. All actions keep the existing TextArea
    # buffer as the single source of unsaved edits.
    def _open_quick(self, mode: str, placeholder: str) -> None:
        self.quick_mode = mode
        control = self.query_one("#quick-command", Input)
        control.display = True
        control.placeholder = placeholder
        control.value = ""
        self.query_one("#quick-results", DataTable).display = mode == "open"
        control.focus()
        if mode == "open":
            self.run_worker(
                self._refresh_quick_files(""), group="quick-files", exclusive=True
            )

    def action_quick_open(self) -> None:
        self._open_quick("open", "Quick Open · file name or relative path")

    def action_goto_line(self) -> None:
        if self.current is not None:
            self._open_quick("goto", "Go to Line · 42 or 42:5")

    def action_find_editor(self) -> None:
        if self.current is not None:
            self._open_quick("find", "Find in active file")

    def action_replace_editor(self) -> None:
        if self.current is not None:
            self._open_quick("replace", "Replace next · FIND => REPLACEMENT")

    def action_dismiss_quick(self) -> None:
        if not self.quick_mode:
            return
        self.quick_mode = ""
        self.query_one("#quick-command", Input).display = False
        self.query_one("#quick-results", DataTable).display = False
        if self.current:
            self.query_one("#editor", TextArea).focus()

    def _editor_line(self, line: int, column: int = 1) -> None:
        editor = self.query_one("#editor", TextArea)
        lines = editor.text.split("\n")
        row = min(max(0, line - 1), len(lines) - 1)
        col = min(max(0, column - 1), len(lines[row]))
        editor.move_cursor((row, col), center=True)
        editor.focus()
        self._status(f"{self.current.name if self.current else 'Editor'} · Ln {row + 1}, Col {col + 1}")

    async def _refresh_quick_files(self, query: str) -> None:
        matches = await asyncio.to_thread(quick_file_matches, self.workspace.root, query)
        # Discard stale async results if the user has switched input modes.
        if self.quick_mode != "open" or query != self.query_one("#quick-command", Input).value:
            return
        self.quick_paths = matches
        table = self.query_one("#quick-results", DataTable)
        table.clear()
        for index, path in enumerate(matches):
            table.add_row(self.workspace.relative(path), key=str(index))

    @on(Input.Changed, "#quick-command")
    def quick_changed(self, event: Input.Changed) -> None:
        if self.quick_mode == "open":
            self.run_worker(
                self._refresh_quick_files(event.value),
                group="quick-files",
                exclusive=True,
            )

    @on(Input.Submitted, "#quick-command")
    async def quick_submitted(self, event: Input.Submitted) -> None:
        mode = self.quick_mode
        value = event.value.strip()
        if not value:
            self.action_dismiss_quick()
            return
        if mode == "open":
            matches = await asyncio.to_thread(quick_file_matches, self.workspace.root, value)
            if matches:
                self.action_dismiss_quick()
                await self.open_path(matches[0])
            else:
                self.notify("No matching workspace file", severity="warning")
            return
        if mode == "goto":
            try:
                line, column = parse_goto_line(value)
            except ValueError as exc:
                self.notify(str(exc), severity="error")
                return
            self.action_dismiss_quick()
            self._editor_line(line, column)
            return
        if self.current is None:
            self.action_dismiss_quick()
            return
        editor = self.query_one("#editor", TextArea)
        if mode == "replace":
            if "=>" not in value:
                self.notify("Use FIND => REPLACEMENT", severity="warning")
                return
            term, replacement = value.split("=>", 1)
            term, replacement = term.strip(), replacement.lstrip()
        else:
            term, replacement = value, ""
        row, column = editor.cursor_location
        match = find_next(editor.text, term, row, column)
        if match is None:
            self.notify(f"No match for {term!r}", severity="warning")
            return
        if mode == "replace":
            editor.replace(replacement, (match.row, match.start), (match.row, match.end))
            self._status(f"Replaced next occurrence of {term!r}")
        else:
            from textual.widgets.text_area import Selection
            editor.selection = Selection(
                start=(match.row, match.start),
                end=(match.row, match.end),
            )
            self._status(f"Found {term!r} at line {match.row + 1}")
        self.action_dismiss_quick()

    @on(DataTable.RowSelected, "#quick-results")
    async def quick_selected(self, event: DataTable.RowSelected) -> None:
        if self.quick_mode == "completion":
            editor = self.query_one("#editor", TextArea)
            if (self.current, editor.text, editor.cursor_location) == self.completion_snapshot:
                item = self.completion_items[int(event.row_key.value)]
                row, col = editor.cursor_location
                import re
                prefix = re.search(r"\w*$", editor.text.split("\n")[row][:col])
                start = prefix.start() if prefix else col
                editor.replace(item.get("insertText", item.get("label", "")), (row, start), (row, col))
            self.action_dismiss_quick()
            return
        try:
            path = self.quick_paths[int(event.row_key.value)]
        except (ValueError, IndexError, TypeError):
            return
        self.action_dismiss_quick()
        await self.open_path(path)

    async def action_close_tab(self) -> None:
        if self.current is None:
            return
        editor = self.query_one("#editor", TextArea)
        self.buffers[self.current] = editor.text
        if self.buffers[self.current] != self.saved.get(self.current):
            self.notify("Save changes before closing the editor (Ctrl+S)", severity="warning")
            return
        closed = self.current
        self.buffers.pop(closed, None)
        self.saved.pop(closed, None)
        self.current = None
        if self.buffers:
            await self.open_path(list(self.buffers)[-1])
        else:
            editor.display = False
            self.query_one("#welcome").display = True
            await self._update_tabs()

    async def _inspect_aoi(self) -> None:
        text = self.query_one("#aoi-path", Input).value.strip()
        if not text:
            self.notify("Enter a relative path to a GeoJSON polygon", severity="warning")
            return
        try:
            path = self.workspace.resolve(text)
            summary = await asyncio.to_thread(inspect_path, path)
        except (AOIError, WorkspaceError, OSError) as exc:
            self.notify(str(exc), severity="error")
            return
        self.aoi_bounds = summary.bounds
        bbox = summary.bounds
        lon, lat = bbox.center
        self.query_one("#aoi-summary", Static).update(
            f"Features: {summary.feature_count}  ·  Vertices: {summary.vertex_count}\n"
            f"WGS84 bbox: {bbox.west:.6f}, {bbox.south:.6f}, "
            f"{bbox.east:.6f}, {bbox.north:.6f}\n"
            f"Center (lon, lat): {lon:.6f}, {lat:.6f}\n"
            "BBox prefilter only; holes and antimeridian are not modeled."
        )
        self._status(f"AOI inspected: {self.workspace.relative(path)}")

    async def _scan_aoi(self) -> None:
        if self.aoi_bounds is None:
            self.notify("Inspect an AOI first", severity="warning")
            return
        matches = await asyncio.to_thread(
            intersecting_geojson_paths, self.workspace.root, self.aoi_bounds
        )
        table = self.query_one("#aoi-results", DataTable)
        table.clear()
        for i, path in enumerate(matches):
            table.add_row(self.workspace.relative(path), key=str(i))
        self._aoi_matches = matches
        self._status(f"{len(matches)} local GeoJSON bbox candidates")

    @on(DataTable.RowSelected, "#aoi-results")
    async def aoi_result_selected(self, event: DataTable.RowSelected) -> None:
        try:
            path = self._aoi_matches[int(event.row_key.value)]
        except (AttributeError, ValueError, IndexError, TypeError):
            return
        await self.open_path(path)

    @on(Input.Submitted, "#aoi-path")
    async def aoi_path_submitted(self, _event: Input.Submitted) -> None:
        await self._inspect_aoi()

    def _run_active_file(self) -> None:
        if self.current is None:
            self.notify("Open a file in the editor first", severity="warning")
            return
        if self.buffers.get(self.current) != self.saved.get(self.current):
            self.notify("Save the file first (Ctrl+S)", severity="warning")
            return
        extension = self.current.suffix.casefold()
        if extension == ".py":
            command = [sys.executable, "-u", str(self.current)]
        elif extension == ".sh":
            command = ["sh", str(self.current)]
        elif extension in {".js", ".mjs", ".cjs"}:
            command = ["node", str(self.current)]
        else:
            self.notify("Run supports .py, .sh and .js files", severity="warning")
            return
        raw_args = self.query_one("#debug-args", Input).value
        try:
            command.extend(shlex.split(raw_args))
        except ValueError as exc:
            self.notify(f"Invalid arguments: {exc}", severity="error")
            return
        self.show_terminal = True
        self.query_one("#bottom").display = True
        self.query_one("#shell", TerminalPane).send(shlex.join(command) + "\n")
        self._status(f"Running {self.current.name} in local terminal")

    @on(Input.Submitted, "#extension-command")
    def execute_extension_command(self, event):
        try:
            result = self.extension_host.execute(event.value)
            self.notify(str(result) if result is not None else "Command executed")
        except Exception as exc:
            self.notify(str(exc), severity="error")

    def _diagnostics(self, params):
        if self.current and params.get("uri") == self.current.as_uri():
            items = params.get("diagnostics", [])
            self._status(f"LSP: {len(items)} diagnostics" + (f" · {items[0].get('message', '')}" if items else ""))

    async def _sync_lsp(self):
        path = self.current
        if path is None:
            return None
        text = self.query_one("#editor", TextArea).text
        config = server_for(path)
        if not config:
            return None
        language, command = config
        key = tuple(command)
        async with self.lsp_lock:
            client = self.lsp_clients.get(key)
            if client is None:
                client = LanguageClient(self.workspace.root, command, self._diagnostics)
                try:
                    await client.start()
                except Exception:
                    await client.close()
                    return None
                self.lsp_clients[key] = client
            try:
                await client.sync(path, language, text)
            except Exception:
                return None
        return client

    async def action_complete_code(self):
        path = self.current
        if path is None:
            return
        editor = self.query_one("#editor", TextArea)
        text, cursor = editor.text, editor.cursor_location
        client = await self._sync_lsp()
        if client is None:
            self.notify("No language server available. Install ty for Python with uv tool install ty.")
            return
        try:
            items = await client.complete(path, *cursor, text)
        except Exception as exc:
            self.notify(str(exc), severity="error")
            return
        if self.current != path or editor.text != text or editor.cursor_location != cursor:
            return
        self.completion_items = [item for item in items if item.get("insertTextFormat", 1) == 1][:80]
        self.completion_snapshot = (path, text, cursor)
        self.quick_mode = "completion"
        table = self.query_one("#quick-results", DataTable)
        table.clear()
        for i, item in enumerate(self.completion_items):
            table.add_row(str(item.get("label", "")), key=str(i))
        table.display = True
        table.focus()

    async def on_unmount(self):
        for client in self.lsp_clients.values():
            await client.close()

    def action_toggle_comment(self) -> None:
        """Use the comment marker from the actual VS Code built-in language config."""
        if self.current is None:
            return
        marker = self.vscode_source.line_comment_for(self.current)
        if marker is None:
            self.notify(
                "No VS Code line-comment configuration for this file. "
                "Set CROFT_VSCODE_ROOT to a local pmembari/vscode checkout.",
                severity="warning",
            )
            return
        editor = self.query_one("#editor", TextArea)
        row, column = editor.cursor_location
        lines = editor.text.split("\n")
        if row >= len(lines):
            return
        original = lines[row]
        replacement = toggle_line_comment(original, marker)
        if replacement == original:
            return
        editor.replace(replacement, (row, 0), (row, len(original)))
        editor.move_cursor((row, max(0, min(column + len(replacement) - len(original), len(replacement)))))
        self._status(
            f"VS Code {self.vscode_source.language_for(self.current).language_id}"
            f" · toggle comment ({marker})"
        )

    def action_save(self) -> None:
        if self.current is None:
            self.notify("Open or create a file first")
            return
        try:
            content = self.query_one("#editor", TextArea).text
            self.workspace.write(self.current, content)
            self.buffers[self.current] = content
            self.saved[self.current] = content
            self._status(f"Saved · {self.workspace.relative(self.current)}")
            self.run_worker(self._update_tabs(), group="tabs", exclusive=True)
        except (OSError, WorkspaceError) as exc:
            self.notify(str(exc), severity="error")

    def action_refresh(self) -> None:
        self.run_worker(self._refresh_tree(), group="explorer-refresh", exclusive=True)
        self.run_worker(self._refresh_git(), group="git-status", exclusive=True)
        self._refresh_extensions()

    async def open_path(self, path: Path) -> None:
        try:
            resolved = self.workspace.resolve(path)
            if resolved not in self.buffers:
                self.buffers[resolved] = await asyncio.to_thread(self.workspace.read, resolved)
                self.saved[resolved] = self.buffers[resolved]
        except (OSError, WorkspaceError) as exc:
            self.notify(str(exc), severity="error")
            return
        if self.current is not None:
            self.buffers[self.current] = self.query_one("#editor", TextArea).text
        self.current = resolved
        editor = self.query_one("#editor", TextArea)
        self.loading_editor = True
        # Textual's native Tree-sitter highlighting works without Rust Croft.
        # Only known built-in languages are selected; unsupported suffixes
        # use the plain editor instead of failing to open local files.
        languages = {
            ".py": "python",
            ".pyi": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".json": "json",
            ".css": "css",
            ".html": "html",
            ".md": "markdown",
            ".toml": "toml",
        }
        contributed = self.vscode_source.language_for(resolved)
        source_language = contributed.language_id if contributed else None
        # Textual's native Tree-sitter list differs from VS Code's language
        # registry; use contributed IDs wherever supported, falling back to
        # the previous known language mapping for other suffixes.
        if source_language in {
            "python", "javascript", "json", "css", "html", "markdown", "toml"
        }:
            language = source_language
        elif source_language in {"typescript", "typescriptreact", "javascriptreact"}:
            language = "javascript"
        else:
            language = languages.get(resolved.suffix.casefold())
        if language is not None:
            try:
                editor.language = language
            except Exception:
                editor.language = None
        else:
            editor.language = None
        editor.load_text(self.buffers[resolved])
        self.loading_editor = False
        editor.display = True
        self.query_one("#welcome").display = False
        await self._update_tabs()
        editor.focus()
        self._status(self.workspace.relative(resolved))
        self.run_worker(self._sync_lsp(), group="lsp-sync")

    async def _update_tabs(self) -> None:
        tabs = self.query_one("#file-tabs", Horizontal)
        await tabs.remove_children()
        if not self.buffers:
            await tabs.mount(Label("Start", id="tabs-placeholder"))
            return
        for index, path in enumerate(self.buffers):
            dirty = self.buffers[path] != self.saved.get(path)
            label = path.name + (" ●" if dirty else "")
            button = Button(label, id=f"tab-{index}")
            if path == self.current:
                button.add_class("current")
            await tabs.mount(button)

    @on(TextArea.Changed, "#editor")
    def editor_changed(self, event: TextArea.Changed) -> None:
        if not self.loading_editor and self.current is not None:
            self.buffers[self.current] = event.text_area.text
            self.run_worker(self._sync_lsp(), group="lsp-sync")
            self.run_worker(self._update_tabs(), group="tabs", exclusive=True)

    @on(DirectoryTree.FileSelected, "#explorer-tree")
    async def file_selected(self, event: DirectoryTree.FileSelected) -> None:
        await self.open_path(event.path)

    async def _refresh_tree(self) -> None:
        await self.query_one("#explorer-tree", DirectoryTree).reload()

    async def _refresh_git(self) -> None:
        log = self.query_one("#git-log", RichLog)
        try:
            value = await asyncio.to_thread(self.workspace.status)
        except WorkspaceError as exc:
            value = str(exc)
        log.clear()
        log.write(value if value.strip() else "Working tree clean")

    async def _git_action(self, operation: str) -> None:
        try:
            if operation == "stage":
                await asyncio.to_thread(self.workspace.stage_all)
                message = "Staged changes"
            elif operation == "unstage":
                await asyncio.to_thread(self.workspace.unstage_all)
                message = "Unstaged changes"
            elif operation == "commit":
                commit_message = self.query_one("#git-message", Input).value
                message = await asyncio.to_thread(self.workspace.commit, commit_message)
                self.query_one("#git-message", Input).value = ""
            else:
                value = await asyncio.to_thread(self.workspace.diff, operation == "staged")
                log = self.query_one("#git-log", RichLog)
                log.clear()
                log.write(value or "No diff")
                return
            self._status(message.strip())
        except WorkspaceError as exc:
            self.notify(str(exc), severity="error")
        await self._refresh_git()

    async def _search(self) -> None:
        query = self.query_one("#query-input", Input).value
        self._status(f"Searching for {query!r}...")
        hits = await asyncio.to_thread(self.workspace.search, query)
        self.search_hits = hits
        table = self.query_one("#search-results", DataTable)
        table.clear()
        for index, hit in enumerate(hits):
            table.add_row(self.workspace.relative(hit.path), str(hit.line), hit.preview, key=str(index))
        self._status(f"{len(hits)} matching lines")

    def _refresh_extensions(self) -> None:
        table = self.query_one("#extensions-table", DataTable)
        table.clear()
        value = self.query_one("#extension-filter", Input).value.casefold()
        extensions = read_extensions()
        self.extension_by_id = {ext.identifier: ext for ext in extensions}
        for ext in extensions:
            if value and value not in (ext.name + " " + ext.description).casefold():
                continue
            table.add_row(ext.name, "Built-in" if ext.builtin else "Local", key=ext.identifier)

    @on(DataTable.RowSelected, "#search-results")
    async def search_selected(self, event: DataTable.RowSelected) -> None:
        try:
            hit = self.search_hits[int(event.row_key.value)]
        except (ValueError, IndexError, TypeError):
            return
        await self.open_path(hit.path)
        self._editor_line(hit.line)

    @on(DataTable.RowSelected, "#extensions-table")
    def extension_selected(self, event: DataTable.RowSelected) -> None:
        ext = self.extension_by_id.get(str(event.row_key.value))
        if ext:
            self.selected_extension = ext.identifier
            self._status(f"{ext.name}: {ext.description}")

    @on(Input.Changed, "#extension-filter")
    def extensions_filtered(self, _event: Input.Changed) -> None:
        self._refresh_extensions()

    @on(Input.Submitted, "#new-path")
    async def new_file_submitted(self, event: Input.Submitted) -> None:
        await self._new_file(event.value)

    async def _new_file(self, text: str) -> None:
        if not text.strip():
            self.query_one("#new-path", Input).focus()
            return
        try:
            path = await asyncio.to_thread(self.workspace.write, text.strip(), "", create=True)
        except (OSError, WorkspaceError) as exc:
            self.notify(str(exc), severity="error")
            return
        self.query_one("#new-path", Input).value = ""
        await self._refresh_tree()
        await self.open_path(path)

    @on(Button.Pressed)
    async def button_pressed(self, event: Button.Pressed) -> None:
        identifier = event.button.id or ""
        if identifier == "activate-extension":
            try:
                self.extension_host.activate(self.selected_extension)
                self.notify("Extension activated")
            except Exception as exc:
                self.notify(str(exc), severity="error")
        elif identifier.startswith("nav-"):
            self.show_section(identifier[4:])
        elif identifier.startswith("tab-"):
            index = int(identifier[4:])
            if index < len(self.buffers):
                await self.open_path(list(self.buffers)[index])
        elif identifier == "new-focus":
            self.action_focus_new()
        elif identifier == "tree-refresh":
            await self._refresh_tree()
        elif identifier == "find":
            await self._search()
        elif identifier == "git-refresh":
            await self._refresh_git()
        elif identifier == "git-stage":
            await self._git_action("stage")
        elif identifier == "git-unstage":
            await self._git_action("unstage")
        elif identifier == "git-commit":
            await self._git_action("commit")
        elif identifier == "git-diff":
            await self._git_action("diff")
        elif identifier == "git-staged":
            await self._git_action("staged")
        elif identifier == "inspect-aoi":
            await self._inspect_aoi()
        elif identifier == "aoi-scan":
            await self._scan_aoi()
        elif identifier == "run-file":
            self._run_active_file()

    @on(Input.Submitted, "#query-input")
    async def query_submitted(self, _event: Input.Submitted) -> None:
        await self._search()

    @on(Input.Submitted, "#git-message")
    async def git_commit_submitted(self, _event: Input.Submitted) -> None:
        await self._git_action("commit")
