/** Package the browser app and its CPU pose fallback in one HTML entry point. */
import {cpSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, extname, relative, resolve} from 'node:path';

const [bundlePath, source = 'web', output = 'dist/web'] = process.argv.slice(2);
if (!bundlePath || !existsSync(bundlePath)) throw new Error('Provide the bundled pose-preview.js path');
const destination = relative(resolve(source), resolve(output));
if (!destination || !destination.startsWith('..')) throw new Error('Use a separate output directory');

const mime = {
  '.jpg': 'image/jpeg',
  '.mp3': 'audio/mpeg',
  '.png': 'image/png',
};
const dataUrls = new Map();
function dataUrl(path) {
  if (!dataUrls.has(path)) dataUrls.set(path, `data:${mime[extname(path)]};base64,${readFileSync(path).toString('base64')}`);
  return dataUrls.get(path);
}

let html = readFileSync(resolve(source, 'index.html'), 'utf8');
html = html.replace(/<link rel="stylesheet" href="([^"]+)">/g, (_, href) => {
  const file = resolve(source, href.split('?')[0]);
  const css = readFileSync(file, 'utf8').replace(
    /url\(['"]?((?:\.\.\/)?assets\/[^)'"]+)['"]?\)/g,
    (_, asset) => `url('${dataUrl(resolve(dirname(file), asset))}')`,
  );
  return `<style>${css}</style>`;
});
html = html.replace(/(src|href)="(assets\/[^"]+)"/g, (_, attr, path) =>
  `${attr}="${dataUrl(resolve(source, path))}"`);
html = html.replace(/<script(.*?) src="([^"]+)"><\/script>/g, (_, attr, path) => {
  const name = path.split('?')[0];
  const content = readFileSync(name === 'js/pose-preview.js' ? bundlePath : resolve(source, name), 'utf8');
  if (/<\/script/i.test(content)) throw new Error(`Closing script tag in ${name}`);
  return `<script${attr} data-source="${path}">${content}</script>`;
});

const vendor = resolve(source, 'vendor/movenet');
const model = JSON.parse(readFileSync(resolve(vendor, 'model.json'), 'utf8'));
const weights = Buffer.concat(model.weightsManifest.flatMap(group =>
  group.paths.map(path => readFileSync(resolve(vendor, path))))).toString('base64');
const wasm = Object.fromEntries(readdirSync(vendor).filter(path => path.endsWith('.wasm')).map(path =>
  [path, readFileSync(resolve(vendor, path)).toString('base64')]));
if (Object.keys(wasm).length !== 3) throw new Error('Expected all three CPU runtime binaries');

const audioDir = resolve(source, 'assets/voice');
const clips = readdirSync(audioDir).filter(path => path.endsWith('.mp3')).map(path =>
  `<a data-clip="${path.slice(0, -4)}" href="${dataUrl(resolve(audioDir, path))}"></a>`).join('');
const payload = `<script type="application/json" id="embedded-pose">${JSON.stringify({model, weights, wasm})}</script>` +
  `<template id="embedded-audio">${clips}</template>`;
html = html.replace('<script data-source="voice.js', () => payload + '<script data-source="voice.js');

mkdirSync(output, {recursive: true});
cpSync(source, output, {recursive: true, filter: path =>
  dirname(resolve(path)) !== vendor || /(?:LICENSE|NOTICE\.txt|\.LEGAL\.txt)$/.test(path),
});
writeFileSync(resolve(output, 'index.html'), html);
console.log(`${resolve(output, 'index.html')} (${Buffer.byteLength(html)} bytes)`);
