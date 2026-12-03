import {browser, loadGraphModel, ready, reshape, setBackend, setThreadsCount, setWasmPaths, tidy} from '../vendor/movenet/runtime.mjs';

const root = new URL('../vendor/movenet/', import.meta.url);
const inputSize = 192;
const jointIndices = [0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28];

function trackRegion(points, width, height) {
  const usable = points.filter(point => point && point.visibility >= 0.26);
  if (usable.length < 5 ||
      Math.max(points[11]?.visibility ?? 0, points[12]?.visibility ?? 0) < 0.34 ||
      Math.max(points[23]?.visibility ?? 0, points[24]?.visibility ?? 0) < 0.34) return null;
  const xs = usable.map(point => point.x * width);
  const ys = usable.map(point => point.y * height);
  const left = Math.min(...xs), right = Math.max(...xs);
  const top = Math.min(...ys), bottom = Math.max(...ys);
  const size = Math.max(right - left, bottom - top, Math.min(width, height) * 0.4) * 1.38;
  return {x: (left + right - size) / 2, y: (top + bottom - size) / 2, size};
}

function decode(value) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(value);
  const decoded = atob(value);
  return Uint8Array.from(decoded, char => char.charCodeAt(0));
}

async function openModel(embedded) {
  const payload = embedded && JSON.parse(embedded.textContent);
  const urls = payload && Object.fromEntries(Object.entries(payload.wasm).map(([name, value]) =>
    [name, URL.createObjectURL(new Blob([decode(value)], {type: 'application/wasm'}))]));
  setWasmPaths(urls ?? root.href);
  setThreadsCount(1);
  try {
    if (!await setBackend('wasm')) throw new Error('The CPU pose runtime could not start');
    await ready();
  } finally {
    for (const url of Object.values(urls ?? {})) URL.revokeObjectURL(url);
  }
  if (!payload) return loadGraphModel(new URL('model.json', root).href);
  return loadGraphModel({load: async () => ({
    ...payload.model,
    weightSpecs: payload.model.weightsManifest.flatMap(group => group.weights),
    weightData: decode(payload.weights).buffer,
  })});
}

export async function createBackupDetector(embedded) {
  const graph = await openModel(embedded);
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = inputSize;
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  let previousVideo;
  let previousStream;
  let region;

  return {
    async detect(video) {
      if (video !== previousVideo || video.srcObject !== previousStream) {
        previousVideo = video;
        previousStream = video.srcObject;
        region = null;
      }
      const {videoWidth: width, videoHeight: height} = video;
      const full = Math.max(width, height);
      const {x, y, size} = region ?? {x: (width - full) / 2, y: (height - full) / 2, size: full};
      const scale = inputSize / size;
      ctx.fillStyle = '#000';
      ctx.fillRect(0, 0, inputSize, inputSize);
      ctx.drawImage(video, -x * scale, -y * scale, width * scale, height * scale);
      const pixels = ctx.getImageData(0, 0, inputSize, inputSize);
      const tensor = tidy(() => graph.execute(reshape(browser.fromPixels(pixels), [1, inputSize, inputSize, 3])));
      try {
        const values = await tensor.data();
        const points = Array(33).fill(null);
        for (const [index, joint] of jointIndices.entries()) {
          const offset = index * 3;
          const px = (values[offset + 1] * size + x) / width;
          const py = (values[offset] * size + y) / height;
          if (px >= 0 && px <= 1 && py >= 0 && py <= 1) {
            points[joint] = {x: px, y: py, visibility: values[offset + 2]};
          }
        }
        region = trackRegion(points, width, height);
        return region ? {landmarks: [points]} : null;
      } finally {
        tensor.dispose();
      }
    },
    close() { graph.dispose(); },
  };
}
