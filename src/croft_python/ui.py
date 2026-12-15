"""Python Croft workbench with the tui-platform Textual design tokens.

The app never serves HTTP, embeds no external browser, and uses the user's
local filesystem and shell directly.
"""
from __future__ import annotations

import asyncio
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

from .extensions import Extension, read_extensions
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
"""


class CroftApp(App):
    TITLE = "Croft"
    SUB_TITLE = "Local Python workbench"
    CSS = PLATFORM_CSS
    BINDINGS = [
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+n", "focus_new", "New file"),
        Binding("ctrl+j", "toggle_terminal", "Terminal"),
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
                        "Debug adapters are not yet ported to Python.\n"
                        "Use the local terminal to run your program."
                    )
                with Vertical(id="pane-extensions", classes="side-pane"):
                    yield Static(
                        "Bundled extension registry (execution host not yet ported)",
                        id="extensions-note",
                    )
                    yield Input(placeholder="Filter extensions", id="extension-filter")
                    yield DataTable(id="extensions-table", cursor_type="row")
            with Vertical(id="center"):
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
             "debug": "RUN AND DEBUG", "extensions": "EXTENSIONS"}[section]
        )
        if section == "git":
            self.run_worker(self._refresh_git(), group="git-status", exclusive=True)
        if section == "search":
            self.query_one("#query-input", Input).focus()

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

    async def _update_tabs(self) -> None:
        tabs = self.query_one("#file-tabs", Horizontal)
        await tabs.remove_children()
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

    @on(DataTable.RowSelected, "#extensions-table")
    def extension_selected(self, event: DataTable.RowSelected) -> None:
        ext = self.extension_by_id.get(str(event.row_key.value))
        if ext:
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
        if identifier.startswith("nav-"):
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

    @on(Input.Submitted, "#query-input")
    async def query_submitted(self, _event: Input.Submitted) -> None:
        await self._search()

    @on(Input.Submitted, "#git-message")
    async def git_commit_submitted(self, _event: Input.Submitted) -> None:
        await self._git_action("commit")
