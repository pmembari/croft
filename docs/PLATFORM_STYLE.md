# Croft Platform style (native, offline)

The visual tokens are adapted from [tui-platform](https://github.com/pmembari/tui-platform),
particularly `src/platform_tui/app.py` and `src/platform_tui/harbor/app.py`.
Croft reuses the palette and interaction states **in Ratatui**, not by running
Textual, a browser or Node.js.

## Try it in Kitty

```bash
cd ~/Desktop/p/P/croft
git switch main
git pull --ff-only origin main
cargo build --profile remote-fast --locked
CROFT_UI_STYLE=platform kitty --hold ./target/remote-fast/croft .
```

This theme is available in **Manage > Color Theme > Croft Platform (Textual-inspired)**.
The environment variable previews it for one launch without modifying preferences.

## Shared color roles

| Purpose | Color |
| --- | --- |
| Canvas | `#10151c` |
| Sidebar/header | `#171d25` |
| Controls | `#24303c` |
| Hover and hairline | `#334155` |
| Focus/accent | `#5eead4` |
| Selected row | `#244b4b` |
| Body text | `#e5e7eb` |
| Muted text | `#a0aab8` |
| Primary button | `#164e63` |

The Rust `PlatformStyle` primitive applies the palette to the native welcome
actions and the Extensions search/toggle/list controls. Other Croft themes are
not changed by this control styling. Kitty SVG icon overlays, the local shell,
extensions, editor and Git actions remain owned by Croft's existing runtime.

This is not a full Chromium/CSS engine and does not provide pixel-perfect
browser typography or graphical shadows.

## Temporarily paused CI

The main CI, macOS, release, crate publishing, version-bump, tagging, and
SonarCloud workflows are manual-only. No automatic app build or release is
expected for a push to main. Repo issue-vetting and conflict-label automation
are deliberately unchanged. To restore normal CI later, restore the original
event triggers under `.github/workflows/`.
