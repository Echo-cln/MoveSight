/* Desktop-only local video archive. No network or microphone. */
(() => {
  'use strict';
  let database;

  function db() {
    return database ??= new Promise((resolve, reject) => {
      const r = indexedDB.open('movesight-desktop-recordings', 1);
      r.onupgradeneeded = () => {
        const d = r.result;
        const chunks = d.createObjectStore('chunks', {
          keyPath: ['id', 'segment', 'index']
        });
        chunks.createIndex('session', 'id');
        d.createObjectStore('records', {
          keyPath: 'id'
        });
      };
      r.onsuccess = () => resolve(r.result);
      r.onerror = () => {
        database = null;
        reject(r.error)
      };
    });
  }
  async function tx(store, mode, fn) {
    const d = await db();
    return new Promise((resolve, reject) => {
      const t = d.transaction(store, mode),
        s = t.objectStore(store);
      let req;
      try {
        req = fn(s)
      } catch (e) {
        t.abort();
        reject(e);
        return;
      }
      t.oncomplete = () => resolve(req?.result);
      t.onerror = () => reject(t.error);
      t.onabort = () => reject(t.error || Error('存储已中止'));
    });
  }
  const put = (store, value) => tx(store, 'readwrite', s => s.put(value));
  const all = store => tx(store, 'readonly', s => s.getAll());
  async function listSegments(id, segment) {
    return tx('chunks', 'readonly', s => s.getAll(IDBKeyRange.bound([id, segment, 0], [id, segment, Number.MAX_SAFE_INTEGER])));
  }
  async function remove(id) {
    await tx('chunks', 'readwrite', s => {
      const cursor = s.index('session').openKeyCursor(IDBKeyRange.only(id));
      cursor.onsuccess = () => {
        const c = cursor.result;
        if (c) {
          s.delete(c.primaryKey);
          c.continue()
        }
      };
      return cursor
    });
    await tx('records', 'readwrite', s => s.delete(id));
  }
  async function clear() {
    await tx('chunks', 'readwrite', s => s.clear());
    await tx('records', 'readwrite', s => s.clear());
  }
  let active = null;
  const pending = new Set();

  function stamp(c) {
    return Math.max(0, Math.round(performance.now() - c.sessionStart));
  }

  function status(c) {
    if (c?.recording?.error) return '录像保存异常';
    if (active?.c === c && active.rec.state === 'recording') return '● 正在录像';
    if (c?.recording?.segments?.length) return '录像已保存片段';
    return c?.recording?.enabled ? '等待摄像头' : '未开启录像';
  }

  function start(c, stream) {
    if (!c?.recording?.enabled || c.ending || c.source === 'demo' || !stream?.getVideoTracks().some(t => t.readyState === 'live') || active?.c === c) return;
    if (typeof MediaRecorder === 'undefined') {
      c.recording.error = '设备不支持录像';
      return;
    }
    let rec;
    try {
      const mime = ['video/webm;codecs=vp8', 'video/webm;codecs=vp9', 'video/webm'].find(m => MediaRecorder.isTypeSupported(m));
      rec = new MediaRecorder(new MediaStream(stream.getVideoTracks()), {
        ...(mime ? {
          mimeType: mime
        } : {}),
        videoBitsPerSecond: 1500000
      });
    } catch (e) {
      c.recording.error = '录像初始化失败';
      return;
    }
    const number = c.recording.nextSegment++,
      begin = stamp(c);
    let finish;
    const done = new Promise(r => finish = r);
    pending.add(done);
    done.finally(() => pending.delete(done));
    const item = {
      c,
      rec,
      number,
      begin,
      end: null,
      index: 0,
      bytes: 0,
      chain: Promise.resolve(),
      done,
      finished: false,
      poseIndex: 0,
      poses: [],
      lastPose: -Infinity
    };
    active = item;
    const write = value => {
      item.chain = item.chain.then(() => put('chunks', value)).catch(() => {
        c.recording.error = '本机存储空间不足或不可用';
        item.failed = true;
      });
    };
    item.flushPose = () => {
      if (item.poses.length) {
        write({
          id: c.id,
          segment: -1,
          index: number * 1000000 + item.poseIndex++,
          frames: item.poses
        });
        item.poses = [];
      }
    };
    rec.ondataavailable = e => {
      if (e.data?.size) {
        item.bytes += e.data.size;
        write({
          id: c.id,
          segment: number,
          index: item.index++,
          blob: e.data
        });
      }
    };
    const finalize = async () => {
      if (item.finished) return;
      item.finished = true;
      if (active === item) active = null;
      item.flushPose();
      await item.chain;
      if (item.bytes && !item.failed) {
        c.recording.segments.push({
          number,
          start_ms: begin,
          end_ms: Math.max(begin + 1, item.end ?? stamp(c)),
          bytes: item.bytes,
          mime: rec.mimeType || 'video/webm'
        });
        c.recording.segments.sort((a, b) => a.start_ms - b.start_ms);
      } else if (!item.bytes && !c.recording.error) c.recording.error = '没有录到有效画面';
      finish();
    };
    rec.onerror = () => {
      c.recording.error = '录制中断';
      item.end = stamp(c);
      if (rec.state !== 'inactive') try {
        rec.stop()
      } catch {
        void finalize()
      } else void finalize();
    };
    rec.onstop = () => void finalize();
    try {
      rec.start(1000)
    } catch (e) {
      c.recording.error = '录像启动失败';
      void finalize();
    }
  }

  function stop(c) {
    const x = active;
    if (!x || c && x.c !== c) return Promise.resolve();
    active = null;
    x.end = stamp(x.c);
    if (x.rec.state !== 'inactive') try {
      x.rec.stop()
    } catch (e) {
      x.c.recording.error = '录像停止异常';
      x.rec.onstop?.();
    }
    return x.done;
  }
  async function finish(c) {
    await stop(c);
    await Promise.all([...pending]);
    if (c.recording) {
      delete c.recording.nextSegment;
      c.recording.status = c.recording.segments.length ? (c.recording.error ? 'partial' : 'ready') : (c.recording.error ? 'failed' : 'empty');
    }
  }

  function pose(c, d) {
    const x = active;
    if (!x || x.c !== c || d.video?.id !== 'trainVideo' || !d.points || !Number.isFinite(d.aspect) || d.aspect <= 0) return;
    const t = Math.round(d.at - c.sessionStart);
    if (t < x.begin || t - x.lastPose < 180) return;
    x.lastPose = t;
    const points = Array.from({
      length: 33
    }, (_, i) => {
      const p = d.points[i];
      return p && Number.isFinite(p.x) && Number.isFinite(p.y) && p.x >= 0 && p.x <= 1 && p.y >= 0 && p.y <= 1 && (p.visibility ?? 1) >= (d.engine === 'movenet' ? .3 : .5) ? String.fromCharCode(256 + Math.round(127 * p.x), 256 + Math.round(127 * p.y)) : '  ';
    }).join('');
    x.poses.push([t, Math.round(d.aspect * 1000), points]);
    if (x.poses.length >= 40) x.flushPose();
  }
  async function blob(id, seg) {
    const items = await listSegments(id, seg.number);
    if (!items.length) throw Error('本机录像文件已丢失');
    const data = new Blob(items.map(x => x.blob), {
      type: seg.mime || 'video/webm'
    });
    if (data.size !== seg.bytes) throw Error('录像文件不完整');
    return data;
  }
  async function poses(id) {
    const items = await listSegments(id, -1);
    return items.flatMap(x => x.frames || []).sort((a, b) => a[0] - b[0]);
  }
  async function download(record, seg) {
    const data = await blob(record.id, seg),
      u = URL.createObjectURL(data),
      a = document.createElement('a');
    a.href = u;
    a.download = 'MoveSight-' + record.date.replaceAll('/', '-') + '-' + record.id.replace(/[^a-z0-9-]/gi, '') + '-' + (seg.number + 1) + '.webm';
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 60000);
  }
  window.MoveSightRecordings = {
    start,
    stop,
    finish,
    status,
    pose,
    blob,
    poses,
    download,
    saveRecord: r => put('records', r),
    records: () => all('records'),
    remove,
    clear
  };
})();
