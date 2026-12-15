"""Local asynchronous LSP transport and manifest-based server activation."""
import asyncio
import json
import shutil
import sys
import tomllib
from pathlib import Path
from .extensions import extension_directories


def server_for(path):
    for root in reversed(extension_directories()):
        for manifest in sorted(root.glob("*/extension.toml")):
            try:
                data = tomllib.loads(manifest.read_text())
                languages = {x["id"] for x in data.get("languages", [])
                             if path.suffix.lstrip(".") in x.get("extensions", [])}
                for server in sorted(data.get("language_servers", []), key=lambda x: x.get("priority", 0)):
                    if server.get("language") not in languages:
                        continue
                    command = server.get("command", "")
                    local = Path(sys.executable).parent / command
                    executable = str(local) if local.is_file() else shutil.which(command)
                    if executable:
                        return server["language"], [executable, *server.get("args", [])]
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return None


class LanguageClient:
    def __init__(self, root, command, diagnostics):
        self.root, self.command, self.diagnostics = root, command, diagnostics
        self.process = None
        self.pending = {}
        self.sequence = 0
        self.documents = {}
        self.lock = asyncio.Lock()

    async def send(self, payload):
        data = json.dumps({"jsonrpc": "2.0", **payload}).encode()
        self.process.stdin.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
        await self.process.stdin.drain()

    async def request(self, method, params):
        self.sequence += 1
        identifier = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.pending[identifier] = future
        try:
            await self.send({"id": identifier, "method": method, "params": params})
            return await asyncio.wait_for(future, 15)
        finally:
            self.pending.pop(identifier, None)

    async def notify(self, method, params):
        await self.send({"method": method, "params": params})

    async def read(self):
        try:
            while True:
                headers = {}
                while True:
                    line = await self.process.stdout.readline()
                    if not line:
                        return
                    if not line.strip():
                        break
                    key, value = line.decode().split(":", 1)
                    headers[key.lower()] = value.strip()
                size = int(headers["content-length"])
                if not 0 < size <= 32_000_000:
                    raise ValueError("Invalid LSP frame size")
                message = json.loads(await self.process.stdout.readexactly(size))
                if "method" in message and "id" in message:
                    await self.send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported client request"}})
                elif message.get("method") == "textDocument/publishDiagnostics":
                    self.diagnostics(message.get("params", {}))
                elif message.get("id") in self.pending:
                    future = self.pending[message["id"]]
                    if not future.done():
                        if "error" in message:
                            future.set_exception(RuntimeError(str(message["error"])))
                        else:
                            future.set_result(message.get("result"))
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(RuntimeError("Language server disconnected"))

    async def start(self):
        self.process = await asyncio.create_subprocess_exec(*self.command, cwd=self.root,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        self.reader = asyncio.create_task(self.read())
        result = await self.request("initialize", {"processId": None,
            "rootUri": self.root.as_uri(), "capabilities": {
                "general": {"positionEncodings": ["utf-16"]},
                "textDocument": {"completion": {"completionItem": {"snippetSupport": False}}}},
            "workspaceFolders": [{"uri": self.root.as_uri(), "name": self.root.name}]})
        self.capabilities = result.get("capabilities", {})
        await self.notify("initialized", {})

    async def sync(self, path, language, text):
        uri = path.as_uri()
        async with self.lock:
            if uri not in self.documents:
                await self.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": language, "version": 1, "text": text}})
                self.documents[uri] = (1, text)
            elif self.documents[uri][1] != text:
                version, old = self.documents[uri]
                change = {"text": text}
                sync = self.capabilities.get("textDocumentSync", 1)
                if (sync.get("change") if isinstance(sync, dict) else sync) == 2:
                    lines = old.split("\n")
                    change["range"] = {"start": {"line": 0, "character": 0},
                        "end": {"line": len(lines)-1, "character": utf16(lines[-1])}}
                await self.notify("textDocument/didChange", {"textDocument": {
                    "uri": uri, "version": version+1}, "contentChanges": [change]})
                self.documents[uri] = (version+1, text)

    async def complete(self, path, row, column, text):
        result = await self.request("textDocument/completion", {
            "textDocument": {"uri": path.as_uri()}, "position": {
                "line": row, "character": utf16(text.split("\n")[row][:column])}})
        return result.get("items", []) if isinstance(result, dict) else result or []

    async def close(self):
        if self.process and self.process.returncode is None:
            self.process.terminate()
            await self.process.wait()


def utf16(text):
    return len(text.encode("utf-16-le")) // 2
