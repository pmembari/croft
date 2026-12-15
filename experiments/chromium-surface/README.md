# Experimental Chromium surface

This opt-in experiment measures Chromium screenshot capture and Kitty graphics
transport. It is not yet embedded in the Croft editor event loop.

From the repository root, with Node.js and Kitty installed:

```sh
cd experiments/chromium-surface
npm install
npx playwright install chromium
node surface.mjs demo.html 120
```

The experiment opens a temporary alternate terminal screen, captures a trusted
local HTML page at 800 × 480, sends changed PNG frames using Kitty graphics,
and restores the terminal when finished. Network requests are blocked by the
page route; do not use untrusted HTML. It requires no changes to the native
Rust runtime. The reported capture-loop and transmitted FPS are not displayed
FPS: terminal presentation acknowledgements and GPU timing are not measured.

Next integration gates: route Croft pane geometry and input into Chromium,
manage image placement and teardown in the existing overlay lifecycle, then
implement a separately isolated extension host and test actual GPU presentation.
The prototype does not implement VS Code APIs, input forwarding, zero-copy GPU
sharing or a verified 100 FPS target.
