import {PoseCoach, releaseOptions, isVisible} from './pose-coach.mjs?v=0170';

window.MoveSightPoseCoach = PoseCoach;
window.MoveSightPoseOptions = releaseOptions;

const appRoot = new URL('.', document.baseURI);
const wasmRoot = new URL('vendor/mediapipe/wasm/', appRoot).href.replace(/\/$/, '');
const modelPath = new URL('models/pose_landmarker_lite.task', appRoot).href;
const embedded = document.getElementById('embedded-pose');
const backupLinks = [[0,2],[0,5],[2,7],[5,8],[11,12],[11,13],[13,15],[12,14],[14,16],
  [11,23],[12,24],[23,24],[23,25],[25,27],[24,26],[26,28]].map(([start,end]) => ({start,end}));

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

let primaryPromise;
let primaryLinks;
let backupPromise;
let streamState;
let previousOverlay;
let previousTime = -1;
let rendered;

function setStatus(overlay, message) {
  overlay.status.hidden = !message;
  if (overlay.status.textContent !== message) overlay.status.textContent = message;
}

function draw(overlay, points, engine) {
  const {video, canvas} = overlay;
  const ratio = Math.min(devicePixelRatio || 1, 2);
  const width = Math.round(canvas.clientWidth * ratio);
  const height = Math.round(canvas.clientHeight * ratio);
  if (!width || !height || !video.videoWidth || !video.videoHeight) return;
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, width, height);
  if (!points) return;

  const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
  const frameWidth = scale * video.videoWidth;
  const frameHeight = scale * video.videoHeight;
  const mirrored = video.style.transform === 'scaleX(-1)';
  const mapped = points.map(p => isVisible(p, 0.35)
    ? [(width - frameWidth) / 2 + (mirrored ? 1 - p.x : p.x) * frameWidth,
       (height - frameHeight) / 2 + p.y * frameHeight]
    : null);

  ctx.lineWidth = 2.5 * ratio;
  ctx.strokeStyle = '#baff39';
  ctx.lineCap = 'round';
  const connections = engine === 'movenet' ? backupLinks : primaryLinks;
  for (const {start, end} of connections) {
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
}

async function createPrimaryDetector(signal) {
  const probe = document.createElement('canvas');
  const gl = probe.getContext('webgl2') || probe.getContext('webgl');
  if (!gl) throw new Error('WebGL is unavailable');
  gl.getExtension('WEBGL_lose_context')?.loseContext();

  const {FilesetResolver, PoseLandmarker} = await import(new URL('vendor/mediapipe/vision_bundle.mjs', appRoot).href);
  primaryLinks = PoseLandmarker.POSE_CONNECTIONS;
  const files = await FilesetResolver.forVisionTasks(wasmRoot);
  const response = await fetch(files.wasmBinaryPath + '.bin', {signal});
  if (!response.ok) throw new Error('WASM download failed: ' + response.status);
  let bytes;
  if (typeof DecompressionStream === 'function' && response.body) {
    bytes = await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  } else {
    const {gunzipSync} = await import(new URL('vendor/fflate/browser.mjs', appRoot).href);
    bytes = gunzipSync(new Uint8Array(await response.arrayBuffer()));
  }
  const binary = URL.createObjectURL(new Blob([bytes], {type: 'application/wasm'}));
  try {
    signal.throwIfAborted();
    const detector = await PoseLandmarker.createFromOptions({...files, wasmBinaryPath: binary}, {
      baseOptions: {modelAssetPath: modelPath, delegate: 'CPU'},
      runningMode: 'VIDEO',
      numPoses: 1,
      minPoseDetectionConfidence: 0.4,
      minPosePresenceConfidence: 0.45,
      minTrackingConfidence: 0.5,
    });
    if (signal.aborted) {
      detector.close();
      signal.throwIfAborted();
    }
    return detector;
  } finally {
    URL.revokeObjectURL(binary);
  }
}

async function startPrimaryDetector() {
  const controller = new AbortController();
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      const reason = new Error('Primary pose model did not load within 12 seconds');
      controller.abort(reason);
      reject(reason);
    }, 12000);
  });
  try {
    return await Promise.race([createPrimaryDetector(controller.signal), timeout]);
  } finally {
    clearTimeout(timer);
  }
}

function publish(overlay, status, result, engine) {
  const {video} = overlay;
  window.dispatchEvent(new CustomEvent('movesight:pose', {
    detail: {video, status, engine, frameStart:overlay.frameStart, points: result?.landmarks?.[0], world: result?.worldLandmarks?.[0],
      aspect: video.videoWidth / video.videoHeight, at: performance.now()},
  }));
}

function redraw() {
  if (rendered && rendered.overlay.video.srcObject === rendered.stream) {
    draw(rendered.overlay, rendered.points, rendered.engine);
  }
}
window.MoveSightPoseDisplay = {redraw};
window.addEventListener('resize', redraw);

function stillActive(overlay, state) {
  return !document.hidden && overlay.video.srcObject === state.stream && !!overlay.video.closest('.page.active');
}

async function runPrimary(overlay, state, now) {
  let detector;
  try {
    if (!primaryPromise) {
      setStatus(overlay, '正在加载姿态模型…');
      publish(overlay, 'loading', null, 'mediapipe');
      primaryPromise = startPrimaryDetector();
    }
    detector = await primaryPromise;
    if (!stillActive(overlay, state)) return;
    overlay.frameStart=performance.now();
    return detector.detectForVideo(overlay.video, now);
  } catch (error) {
    console.warn('MoveSight primary pose:', error);
    primaryPromise = undefined;
    state.primaryFailed = true;
    try { detector?.close(); } catch {}
  }
}

async function runBackup(overlay, state) {
  if (state.backupFailed) return;
  let detector;
  try {
    if (!backupPromise) {
      setStatus(overlay, '正在启动兼容识别…');
      publish(overlay, 'loading', null, 'movenet');
      backupPromise = import('./pose-backup.mjs').then(({createBackupDetector}) =>
        createBackupDetector(embedded));
    }
    detector = await backupPromise;
    if (!stillActive(overlay, state)) return;
    overlay.frameStart=performance.now();
    return await detector.detect(overlay.video);
  } catch (error) {
    console.warn('MoveSight backup pose:', error);
    backupPromise = undefined;
    state.backupFailed = true;
    try { detector?.close(); } catch {}
  }
}

function visiblePoints(result) {
  return result?.landmarks?.[0]?.filter(p => isVisible(p, 0.35)).length ?? 0;
}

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
  if (streamState?.stream !== stream) {
    streamState = {stream, primaryFailed: false, backupFailed: false, preferBackup: false,
      missingSince: undefined, lastBackupProbe: -Infinity};
    previousOverlay = undefined;
  }
  const state = streamState;
  if (previousOverlay === active && previousTime === active.video.currentTime) return;
  previousOverlay = active;
  previousTime = active.video.currentTime;

  const now = performance.now();
  let engine = 'mediapipe';
  let result;
  if (!state.primaryFailed && !state.preferBackup) {
    result = await runPrimary(active, state, now);
    if (!stillActive(active, state)) return;
    if (visiblePoints(result) >= 5) state.missingSince = undefined;
    else state.missingSince ??= now;
  }
  const missingTooLong = state.missingSince !== undefined && now - state.missingSince >= 1250;
  if (state.primaryFailed || state.preferBackup ||
      (missingTooLong && now - state.lastBackupProbe >= 1200)) {
    state.lastBackupProbe = now;
    const alternative = await runBackup(active, state);
    if (!stillActive(active, state)) return;
    if (alternative || state.primaryFailed || state.preferBackup) {
      if (alternative) state.preferBackup = true;
      else if (state.preferBackup && !state.primaryFailed) state.preferBackup = false;
      result = alternative;
      engine = 'movenet';
    }
  }

  const points = result?.landmarks?.[0];
  const visible = visiblePoints(result);
  rendered = {overlay: active, stream, points, engine};
  active.canvas.hidden = false;
  active.status.dataset.poseEngine = engine;

  if (state.primaryFailed && state.backupFailed) {
    setStatus(active, '画面已连接 · 姿态引擎加载失败。请重新开启摄像头重试');
    publish(active, 'unavailable', null, engine);
  } else if (visible) {
    setStatus(active, (engine==='movenet'?'MoveNet · 兼容':'MediaPipe')+' · '+visible+'/'+(engine==='movenet'?17:33)+' 点可见');
    publish(active, 'ready', result, engine);
  } else {
    setStatus(active, '未识别到人体 · 请让全身入镜');
    publish(active, 'ready', null, engine);
  }
  draw(active, points, engine);
}

async function schedule() {
  const started=performance.now();
  try { await tick(); }
  catch (error) { console.warn('MoveSight pose preview:', error); }
  finally {
    // Budget for inference within the frame period. Never overlap two detections.
    const wait=Math.max(8,60-(performance.now()-started));
    window.setTimeout(schedule,document.hidden?200:wait);
  }
}
schedule();
