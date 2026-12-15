"""Local pseudo-terminal panel.

A real shell runs under a PTY; pyte interprets ANSI output. The command input
sends lines to that PTY. Full raw-key terminal emulation is not yet implemented.
"""
from __future__ import annotations

import os
from pathlib import Path
import pty
import select
import signal
import threading
import fcntl
import struct
import termios

import pyte
from textual import on
from textual.containers import Vertical
from textual.widgets import Input, Static


class TerminalPane(Vertical):
    DEFAULT_CSS = """
    TerminalPane { height: 100%; background: #10151c; }
    #terminal-output { height: 1fr; overflow: hidden; background: #10151c; color: #e5e7eb; }
    #terminal-command { height: 3; background: #10151c; border: round #334155; }
    #terminal-command:focus { border: round #5eead4; }
    """

    def __init__(self, workspace: Path, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.workspace = workspace
        self.master: int | None = None
        self.child_pid: int | None = None
        self.terminal_screen = pyte.Screen(100, 25)
        self.terminal_stream = pyte.Stream(self.terminal_screen)
        self.terminal_dirty = True

    def compose(self):
        yield Static("Starting local shell...", id="terminal-output", markup=False)
        yield Input(placeholder="Shell command (Enter to send)", id="terminal-command")

    def on_mount(self) -> None:
        self.start()
        self.set_interval(0.075, self.refresh_screen)

    def start(self) -> None:
        if os.name != "posix":
            self.query_one("#terminal-output", Static).update("PTY needs Linux/macOS")
            return
        try:
            pid, master = pty.fork()
        except OSError as exc:
            self.query_one("#terminal-output", Static).update(f"PTY failed: {exc}")
            return
        if pid == 0:
            try:
                os.chdir(self.workspace)
                os.environ["TERM"] = "xterm-256color"
                os.environ["COLUMNS"] = "100"
                os.environ["LINES"] = "25"
                shell = os.environ.get("SHELL", "/bin/sh")
                os.execvp(shell, [shell, "-i"])
            except OSError:
                os._exit(127)
        self.child_pid = pid
        self.master = master
        self.resize_pty(100, 25)
        threading.Thread(target=self._reader, name="croft-pty", daemon=True).start()

    def resize_pty(self, cols: int, rows: int) -> None:
        if self.master is None:
            return
        cols, rows = max(cols, 20), max(rows, 5)
        self.terminal_screen.resize(lines=rows, columns=cols)
        try:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass
        self.terminal_dirty = True

    def on_resize(self, _event) -> None:
        self.resize_pty(self.size.width - 2, self.size.height - 4)

    def _reader(self) -> None:
        fd = self.master
        if fd is None:
            return
        while self.master == fd:
            try:
                ready, _, _ = select.select([fd], [], [], 0.25)
                if not ready:
                    continue
                chunk = os.read(fd, 16384)
                if not chunk:
                    break
                self.app.call_from_thread(self._feed, chunk.decode("utf-8", "replace"))
            except (OSError, RuntimeError):
                break

    def _feed(self, output: str) -> None:
        self.terminal_stream.feed(output)
        self.terminal_dirty = True

    def refresh_screen(self) -> None:
        if not self.terminal_dirty:
            return
        self.terminal_dirty = False
        display = "\n".join(self.terminal_screen.display)
        self.query_one("#terminal-output", Static).update(display)

    def send(self, content: str) -> None:
        if self.master is None:
            return
        try:
            os.write(self.master, content.encode("utf-8"))
        except OSError:
            self.query_one("#terminal-output", Static).update("Shell disconnected")

    @on(Input.Submitted, "#terminal-command")
    def command_submitted(self, event: Input.Submitted) -> None:
        self.send(event.value + "\n")
        event.input.value = ""

    def on_unmount(self) -> None:
        if self.child_pid is not None:
            try:
                os.kill(self.child_pid, signal.SIGHUP)
            except ProcessLookupError:
                pass
        if self.master is not None:
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = None
