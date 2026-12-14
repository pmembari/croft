# TUI Platform native workbench UI for Croft

This fork carries an upstream-friendly workbench design implementation
for the Code Space app inside TUI Platform.

## Native visual architecture

The UI reuses Croft's Rust + ratatui workbench and its existing Codicon SVG
and Kitty/iTerm2 graphical-image pipeline. It does NOT embed Chromium or
Electron and does not stream browser screenshots. That preserves direct
keyboard/mouse events and terminal-native frame rates.

The shared module at src/widgets/chromium_ui.rs provides compact rounded
icon buttons with primary, secondary, quiet and destructive tones, responsive
hover/disabled states, stable click regions, and 3x3 colored icon tiles
with text-glyph fallbacks for terminals without graphics support.

The Remote Explorer uses compact icon-first actions rather than oversized
three-row buttons. Extensions uses three-line icon cards with readable
descriptions, provenance and compact settings controls. All existing
mouse and keyboard actions remain Croft-native.

The assets/extensions/themes/extension.toml manifest bundles the
TUI Platform Chromium palette (theme id: tui-platform-chromium), designed
to align with the Harbor/S3/STAC workspace. Other themes remain selectable.

## Building and consuming in TUI Platform

Source of truth: https://github.com/pmembari/croft/tree/develop

The Code Space installer pins a reviewed fork commit rather than a moving
branch. The TUI Platform workflow builds and tests the fork in GitHub Actions:

https://github.com/pmembari/tui-platform/actions/workflows/croft-native-extensions.yml

It publishes a versioned checksum-protected Linux x86_64 binary. Code Space
downloads the binary only when the user clicks Code Space; it persists without
sudo or a local Rust toolchain. If the build is unavailable, Code Space keeps
using the previous Croft binary.

To test the source directly:

    cargo test --locked --bin croft chromium_ui::tests
    cargo test --locked --bin croft widgets::extensions::tests
    cargo test --locked --bin croft widgets::remote::tests

## Scope and limitations

These native controls are modeled on Chromium-style widgets, not an actual
Chromium DOM engine. Rendering web DOM inside Croft would require a distinct
browser process and an explicit mouse/keyboard/snapshot bridge; it should be
optional for maps or rich web content, not core editor chrome.

Marketplace publisher logos are not yet painted as pixel image overlays in
the Extensions list. Current cards use native, colorful language icon tiles.
Arbitrary VS Code JavaScript extensions still require an extension host.
