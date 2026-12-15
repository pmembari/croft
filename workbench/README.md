# Croft graphical workbench (prototype)

Run with Node.js 20+:
```sh
cd workbench
npm install
CROFT_WORKSPACE="$(cd .. && pwd)" npm run dev
```
Open http://127.0.0.1:3000. Use a trusted workspace only. The local Next.js server lists files, reads and saves existing UTF-8 files, and displays Git status. Monaco loads via its default CDN loader. No Rust bridge, terminal, extension host, embedded Chromium, or GPU benchmark yet. Native Croft is unchanged. Do not expose this development server to the network. Dependencies are not locked or tested yet.
