'use strict';

const {app, BrowserWindow, Menu, net, protocol, session, dialog} = require('electron');
const {createHash} = require('node:crypto');
const {existsSync, readFileSync} = require('node:fs');
const {extname, isAbsolute, relative, resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

const scheme = 'movesight';
const site = scheme + '://app';
const embeddedWeb = resolve(__dirname, 'web');
const webRoot = existsSync(embeddedWeb) ? embeddedWeb : resolve(__dirname, '../web');
const entryHtml = readFileSync(resolve(webRoot, 'index.html'), 'utf8').replace(/\r\n?/g, '\n');
const embeddedScripts = [...entryHtml.matchAll(/<script[^>]*\sdata-source="[^"]+"[^>]*>([\s\S]*?)<\/script>/g)]
  .map(([, script]) => "'sha256-" + createHash('sha256').update(script).digest('base64') + "'");
const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.jpg': 'image/jpeg',
  '.png': 'image/png',
  '.wav': 'audio/wav',
  '.mp3': 'audio/mpeg',
  '.bin': 'application/octet-stream',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.task': 'application/octet-stream',
};
const policy = [
  "default-src 'self'",
  ["script-src 'self' 'wasm-unsafe-eval'", ...embeddedScripts].join(' '),
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "media-src 'self' blob: data:",
  "connect-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "frame-ancestors 'none'",
].join('; ');

// The bundled renderer also needs WebGL on machines without a working GPU driver.
app.commandLine.appendSwitch("enable-unsafe-swiftshader");

protocol.registerSchemesAsPrivileged([{
  scheme,
  privileges: {standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true},
}]);

function appUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === scheme + ':' && url.host === 'app' && !url.username && !url.password;
  } catch {
    return false;
  }
}

async function loadAsset(request) {
  if (!appUrl(request.url) || !['GET', 'HEAD'].includes(request.method)) return new Response(null, {status: 403});
  try {
    const path = decodeURIComponent(new URL(request.url).pathname).replace(/^[/]+/, '');
    const file = resolve(webRoot, path || 'index.html');
    const local = relative(webRoot, file);
    if (local === '..' || /^[.][.][/\\]/.test(local) || isAbsolute(local)) return new Response(null, {status: 403});
    const contentType = types[extname(file)];
    if (!contentType) return new Response(null, {status: 404});
    const response = await net.fetch(pathToFileURL(file).href, {
      method: request.method,
      headers: request.headers.has('range') ? {Range: request.headers.get('range')} : {},
    });
    const headers = new Headers(response.headers);
    headers.set('Content-Type', contentType);
    headers.set('X-Content-Type-Options', 'nosniff');
    if (file.endsWith('.html')) headers.set('Content-Security-Policy', policy);
    return new Response(response.body, {status: response.status, headers});
  } catch {
    return new Response(null, {status: 404});
  }
}

let window;
function createWindow() {
  window = new BrowserWindow({
    title: '动见 MoveSight',
    width: 1280,
    height: 900,
    minWidth: 700,
    minHeight: 540,
    backgroundColor: '#0a0a0a',
    icon: resolve(webRoot, 'assets/movesight-run.png'),
    webPreferences: {contextIsolation: true, sandbox: true, nodeIntegration: false},
  });
  window.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  window.webContents.on('will-navigate', (event, url) => {
    if (!appUrl(url)) event.preventDefault();
  });
  window.webContents.on('will-prevent-unload', event => {
    const choice = dialog.showMessageBoxSync(window, {type:'warning', title:'训练尚未保存', message:'正在录制训练。建议返回并点击结束训练，保存视频及报告。', buttons:['返回训练','仍然退出'], defaultId:0, cancelId:0});
    if (choice === 1) event.preventDefault();
  });
  window.on('closed', () => { window = undefined; });
  window.loadURL(site + '/index.html');
}

app.whenReady().then(() => {
  protocol.handle(scheme, loadAsset);
  session.defaultSession.setPermissionCheckHandler((contents, permission, origin, details) =>
    !!contents && appUrl(contents.getURL()) && appUrl(origin) &&
    permission === 'media' && details.mediaType === 'video');
  session.defaultSession.setPermissionRequestHandler((contents, permission, callback, details) =>
    callback(!!contents && appUrl(contents.getURL()) && appUrl(details.requestingUrl) &&
      permission === 'media' && details.mediaTypes?.length === 1 && details.mediaTypes[0] === 'video'));
  session.defaultSession.on('will-download', (event,item,contents) => {
    if (!contents || !appUrl(contents.getURL())) {event.preventDefault();return;}
    item.setSaveDialogOptions({title:'保存训练文件', buttonLabel:'保存', defaultPath:item.getFilename()});
  });
  Menu.setApplicationMenu(null);
  createWindow();
});
app.on('window-all-closed', () => app.quit());
