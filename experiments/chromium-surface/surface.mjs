// Experimental Chromium surface for Kitty. Not yet wired into Croft's event loop.
import { chromium } from 'playwright';
import { performance } from 'node:perf_hooks';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { once } from 'node:events';

const [file, countArg = '120'] = process.argv.slice(2);
const count = Number(countArg);
if (!file || !Number.isInteger(count) || count < 1 || count > 10000) {
  console.error('Usage: node surface.mjs local.html [frames: 1..10000]');
  process.exit(2);
}
if (!process.stdout.isTTY) throw new Error('Run inside Kitty, not a redirected stream');
const browser = await chromium.launch({ headless: true });
const id = 78231;
const write = async (data) => {
  if (!process.stdout.write(data)) await once(process.stdout, 'drain');
};
let previous;
let sent = 0;
let bytes = 0;
const times = [];
try {
  const page = await browser.newPage({ viewport: { width: 800, height: 480 } });
  // This prototype is for trusted local HTML only; block remote network requests.
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return ['file:', 'data:', 'blob:'].includes(url.protocol)
      ? route.continue() : route.abort();
  });
  await page.goto(pathToFileURL(resolve(file)).href);
  await write('\x1b[?1049h\x1b[?25l');
  for (let i = 0; i < count; i++) {
    const start = performance.now();
    const png = await page.screenshot({ type: 'png' });
    if (!previous || !png.equals(previous)) {
      const encoded = png.toString('base64');
      await write('\x1b[H');
      for (let offset = 0; offset < encoded.length; offset += 4096) {
        const chunk = encoded.slice(offset, offset + 4096);
        const more = offset + 4096 < encoded.length ? 1 : 0;
        const header = offset === 0 ? 'a=T,f=100,q=2,i=' + id + ',m=' + more : 'm=' + more;
        const packet = '\x1b_G' + header + ';' + chunk + '\x1b\\';
        await write(packet);
        bytes += Buffer.byteLength(packet);
      }
      previous = png;
      sent++;
    }
    times.push(performance.now() - start);
  }
} finally {
  await write('\x1b_Ga=d,d=I,i=' + id + ',q=2;\x1b\\\x1b[?25h\x1b[?1049l');
  await browser.close();
}
const elapsed = times.reduce((a,b) => a+b, 0);
const sorted = [...times].sort((a,b) => a-b);
console.log(JSON.stringify({ samples: times.length, transmittedFrames: sent,
  transmittedBytes: bytes, captureLoopFps: times.length * 1000 / elapsed,
  transmittedFps: sent * 1000 / elapsed,
  p95LoopMs: sorted[Math.ceil(sorted.length * .95)-1],
  displayedFps: null, gpuVerified: false }, null, 2));
