# Croft Graphite — local Kitty UI preview

This mode changes the **existing Rust Croft** appearance. It does not open the
experimental Next.js workbench, start a Node.js process, or listen on localhost.

## Run

```sh
cd ~/Desktop/p/P/croft
git switch main
git pull --ff-only origin main
cargo build --profile remote-fast --locked
CROFT_UI_STYLE=graphite kitty --hold ./target/remote-fast/croft .
```

The `CROFT_UI_STYLE=graphite` environment variable selects the charcoal
Graphite theme for **this launch only**; it does not overwrite your preferences.
You can also select **Croft Graphite (VS Code)** from the application's color
theme menu to persist it. The environment variable selects the preview again
on the next launch, even if a different theme was previously saved.

## What to verify

1. The welcome screen is **minimal**, without a large release notes card.
2. **New File**, **Open File**, and **Commands** respond to clicks.
3. **Extensions** still shows the installed/built-in extension list and
   the enable/disable switches work.
4. **Explorer** can open, edit and save local files.
5. The terminal runs shell commands and Git Source Control remains usable.
6. If Kitty graphics are supported, the existing Croft logo and activity SVG
   images render without launching an external browser.

## Scope

This is **not** a Chromium widget engine or a CSS/HTML rewrite. It preserves
Ratatui and Croft's native Kitty image overlays, so proportional UI fonts,
pixel-perfect CSS controls, and GPU-accelerated Chromium surfaces are not yet
implemented. The separate `workbench/` browser prototype remains independent
and is not part of this preview.

To revert instantly, launch without `CROFT_UI_STYLE` and select your preferred
theme in the Manage menu.
