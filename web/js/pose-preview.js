import { PoseCoach, isVisible } from './pose-coach.mjs';
import { FilesetResolver, PoseLandmarker } from '../vendor/mediapipe/vision_bundle.mjs';

window.MoveSightPoseCoach = PoseCoach;

const wasmRoot = new URL('../vendor/mediapipe/wasm/', import.meta.url).href.replace(/\/$/, '');
const modelPath = new URL('../models/pose_landmarker_lite.task', import.meta.url).href;
const overlays = ['cameraVideo', 'trainVideo'].map(id => {
  const video = document.getElementById(id);
  const canvas = document.createElement('canvas');
  canvas.className = 'pose-preview-overlay';
  canvas.hidden = true;
  canvas.setAttribute('aria-hidden', 'true');
  const status = document.createElement('span');
  status.className = 'pose-preview-status';
  status.hidden = true;
  status.setAttribute('role', 'status');
  video.parentElement.append(canvas, status);
  return {video, canvas, status};
});

let model;
let initialization;
let failedStream;
let previousOverlay;
let previousTime = -1;
let previousStream;
let rendered;

function setStatus(overlay, message) {
  overlay.status.hidden = !message;
  if (overlay.status.textContent !== message) overlay.status.textContent = message;
}

function clear(overlay) {
  const {canvas} = overlay;
  canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
}

function draw(overlay, points) {
  const {video, canvas} = overlay;
  if (!points) {
    clear(overlay);
    return 0;
  }
  const ratio = Math.min(devicePixelRatio || 1, 2);
  const width = Math.round(video.clientWidth * ratio);
  const height = Math.round(video.clientHeight * ratio);
  if (!width || !height) return 0;
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;

  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, width, height);
  const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
  const frameWidth = scale * video.videoWidth;
  const frameHeight = scale * video.videoHeight;
  const transform = getComputedStyle(video).transform;
  const mirrored = transform !== 'none' && new DOMMatrixReadOnly(transform).a < 0;
  const mapped = points.map(p => isVisible(p)
    ? [(width - frameWidth) / 2 + (mirrored ? 1 - p.x : p.x) * frameWidth,
       (height - frameHeight) / 2 + p.y * frameHeight]
    : null);

  ctx.lineWidth = 2.5 * ratio;
  ctx.strokeStyle = '#baff39';
  ctx.lineCap = 'round';
  for (const {start, end} of PoseLandmarker.POSE_CONNECTIONS) {
    if (!mapped[start] || !mapped[end]) continue;
    ctx.beginPath();
    ctx.moveTo(...mapped[start]);
    ctx.lineTo(...mapped[end]);
    ctx.stroke();
  }
  ctx.fillStyle = '#d8ff86';
  for (const point of mapped) {
    if (!point) continue;
    ctx.beginPath();
    ctx.arc(...point, 3.2 * ratio, 0, Math.PI * 2);
    ctx.fill();
  }
  return mapped.filter(Boolean).length;
}

async function getModel() {
  const files = await FilesetResolver.forVisionTasks(wasmRoot);
  const response = await fetch(files.wasmBinaryPath + '.bin');
  if (!response.ok) throw Error('WASM download failed: ' + response.status);
  let bytes;
  if (typeof DecompressionStream === 'function' && response.body) {
    bytes = await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  } else {
    const {gunzipSync} = await import('../vendor/fflate/browser.mjs');
    bytes = gunzipSync(new Uint8Array(await response.arrayBuffer()));
  }
  const binary = URL.createObjectURL(new Blob([bytes], {type: 'application/wasm'}));
  try {
    return await PoseLandmarker.createFromOptions({...files, wasmBinaryPath: binary}, {
      baseOptions: {modelAssetPath: modelPath, delegate: 'CPU'},
      runningMode: 'VIDEO',
      numPoses: 1,
      minPoseDetectionConfidence: 0.5,
      minPosePresenceConfidence: 0.5,
      minTrackingConfidence: 0.5,
    });
  } finally {
    URL.revokeObjectURL(binary);
  }
}
function publish(overlay, status, result) {
  const {video} = overlay;
  window.dispatchEvent(new CustomEvent('movesight:pose', {
    detail: {video, status, points: result?.landmarks[0], world: result?.worldLandmarks[0],
      aspect: video.videoWidth / video.videoHeight, at: performance.now()},
  }));
}
function redraw() {
  if (rendered?.points && rendered.overlay.video.srcObject === rendered.stream) draw(rendered.overlay, rendered.points);
}
window.MoveSightPoseDisplay = {redraw};
window.addEventListener('resize', redraw);

async function tick() {
  const active = !document.hidden && overlays.find(({video}) =>
    video.srcObject && video.readyState >= 2 && video.closest('.page.active'));
  for (const overlay of overlays) {
    if (overlay !== active) {
      overlay.canvas.hidden = true;
      setStatus(overlay, '');
    }
  }
  if (!active) {
    previousOverlay = undefined;
    rendered = undefined;
    return;
  }
  const stream = active.video.srcObject;
  if (failedStream === stream) {
    setStatus(active, '关键点检测不可用 · 可重开摄像头或手动计数');
    publish(active, 'unavailable');
    return;
  }
  if (!model) {
    setStatus(active, '正在加载姿态模型…');
    publish(active, 'loading');
    initialization ??= getModel();
    try {
      model = await initialization;
    } catch (error) {
      console.warn('MoveSight pose model:', error);
      failedStream = stream;
      initialization = undefined;
    }
    return;
  }
  if (previousOverlay === active && previousStream === stream && previousTime === active.video.currentTime) return;
  previousOverlay = active;
  previousStream = stream;
  previousTime = active.video.currentTime;
  try {
    active.canvas.hidden = false;
    const result = model.detectForVideo(active.video, performance.now());
    const points = result.landmarks[0];
    rendered = {overlay: active, stream, points};
    const visible = points?.filter(p => isVisible(p)).length ?? 0;
    draw(active, points);
    setStatus(active, visible ? '实时关键点 · ' + visible + ' 点可见' : '未识别到人体 · 请让全身入镜');
    publish(active, 'ready', result);
  } catch (error) {
    console.warn('MoveSight pose detection:', error);
    active.canvas.hidden = true;
    failedStream = stream;
    model.close();
    model = undefined;
    initialization = undefined;
    publish(active, 'unavailable');
  }
}
async function schedule() {
  await tick();
  window.setTimeout(schedule, document.hidden ? 200 : 65);
}
schedule();
