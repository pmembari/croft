# Python IDE language support

Install a language server explicitly: `uv tool install ty`. Open a Python file and press Ctrl+Space. Select a completion with Enter. Diagnostics appear in the status bar. Existing Croft language-server manifests select installed executables. Completion currently handles plain insertions only, not snippets or server text edits.

Trusted native Python extensions can declare `python_entry = "plugin.py"` in their extension.toml under ~/.config/croft/extensions. The module defines activate(host) and calls host.register_command(name, callback). Select the extension and click Activate trusted extension, then enter its command name. This runs arbitrary trusted Python code in-process. No VS Code JavaScript API compatibility is claimed.
