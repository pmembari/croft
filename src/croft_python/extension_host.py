"""Explicitly activated trusted Python extensions; no automatic code execution."""
import importlib.util
import tomllib
from .extensions import extension_directories


class ExtensionHost:
    def __init__(self):
        self.active = {}
        self.commands = {}

    def activate(self, identifier):
        if identifier in self.active:
            return
        for root in reversed(extension_directories()):
            for manifest in root.glob("*/extension.toml"):
                data = tomllib.loads(manifest.read_text())
                if data.get("id") != identifier:
                    continue
                entry = data.get("python_entry")
                if not entry:
                    raise ValueError("Declarative extension: language servers activate through LSP")
                path = (manifest.parent / entry).resolve()
                if not path.is_relative_to(manifest.parent.resolve()) or path.suffix != ".py":
                    raise ValueError("Invalid Python extension entry")
                spec = importlib.util.spec_from_file_location("croft_ext_" + identifier, path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.activate(self)
                self.active[identifier] = module
                return
        raise ValueError("Extension not found")

    def register_command(self, name, callback):
        if not callable(callback):
            raise TypeError("Command must be callable")
        self.commands[name] = callback

    def execute(self, name):
        return self.commands[name]()
