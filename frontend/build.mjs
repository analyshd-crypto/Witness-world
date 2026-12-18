import { readFile, writeFile, mkdir, cp } from 'node:fs/promises';
import { webcrypto } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const outdir = path.join(root, 'dist');
process.env.ESBUILD_WORKER_THREADS = '0';

const buildEntropyHex = process.env.TRION_BUILD_ENTROPY_HEX || '';
let originalWasmRuntime = null;
const wasmRuntimePath = path.join(root, 'node_modules/esbuild-wasm/wasm_exec.js');
if (buildEntropyHex) {
  if (!/^(?:[0-9a-f]{2}){32,}$/i.test(buildEntropyHex)) {
    throw new Error('The Windows build entropy seed must contain at least 32 random bytes.');
  }
  const stockCall = 'crypto.getRandomValues(loadSlice(sp + 8));';
  const seededCall = 'globalThis.__trionBuildGetRandomValues(loadSlice(sp + 8));';
  const seededRuntime = `(() => {
    const seedHex = ${JSON.stringify(buildEntropyHex)};
    if (!/^(?:[0-9a-f]{2}){32,}$/i.test(seedHex)) throw new Error('The Windows build entropy seed is unavailable.');
    const seed = Buffer.from(seedHex, 'hex');
    let counter = 0n;
    let pool = Buffer.alloc(0);
    globalThis.__trionBuildGetRandomValues = view => {
      if (!ArrayBuffer.isView(view)) throw new TypeError('Expected a typed array for secure random bytes.');
      const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
      while (pool.length < bytes.length) {
        const sequence = Buffer.alloc(8);
        sequence.writeBigUInt64BE(counter++);
        pool = Buffer.concat([pool, require('node:crypto').createHmac('sha256', seed).update('witness-world-esbuild-wasm').update(sequence).digest()]);
      }
      bytes.set(pool.subarray(0, bytes.length));
      pool = pool.subarray(bytes.length);
      return view;
    };
  })();
`;
  let wasmRuntime = await readFile(wasmRuntimePath, 'utf8');
  if (wasmRuntime.includes(stockCall)) {
    originalWasmRuntime = wasmRuntime;
    wasmRuntime = seededRuntime + wasmRuntime.replace(stockCall, seededCall);
  } else if (wasmRuntime.includes(seededCall)) {
    originalWasmRuntime = wasmRuntime.replace(seededCall, stockCall).replace(seededRuntime, '');
  } else {
    throw new Error('Could not locate the esbuild WASM runtime random call for the Windows CSPRNG adapter.');
  }
  await writeFile(wasmRuntimePath, wasmRuntime, 'utf8');
} else if (typeof globalThis.crypto?.getRandomValues !== 'function') {
  Object.defineProperty(globalThis, 'crypto', { value: webcrypto, configurable: true });
}
try {
  const esbuild = await import('esbuild-wasm');
  await mkdir(outdir, { recursive: true });
  await esbuild.initialize();
  await esbuild.build({
    absWorkingDir: root,
    entryPoints: ['src/main.jsx'],
    bundle: true,
    minify: true,
    sourcemap: false,
    target: ['es2022'],
    jsx: 'automatic',
    outdir: path.join(outdir, 'assets'),
    entryNames: 'app',
    assetNames: '[name]-[hash]',
    loader: { '.css': 'css' },
    define: { 'process.env.NODE_ENV': '"production"' },
    legalComments: 'none',
    logLevel: 'info',
  });
} finally {
  if (originalWasmRuntime !== null) {
    await writeFile(wasmRuntimePath, originalWasmRuntime, 'utf8');
  }
}

await mkdir(path.join(outdir, 'assets'), { recursive: true });
const publicDir = path.join(root, 'public');
try {
  await cp(publicDir, path.join(outdir, 'assets'), { recursive: true });
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}

const html = await readFile(path.join(root, 'index.html'), 'utf8');
const outputHtml = html
  .replace('<script type="module" src="/src/main.jsx"></script>', '<link rel="stylesheet" href="/assets/app.css" />\n    <script type="module" src="/assets/app.js"></script>');
await writeFile(path.join(outdir, 'index.html'), outputHtml, 'utf8');
console.log(`TRION frontend built to ${outdir}`);
