import {localEstimator,estimateParticipation} from './muscle.mjs';
import {EX} from './library.mjs';
import {diagram} from './illustrations.mjs';
import {expandRules} from './feedback.mjs';
import {CorrectionTracker} from './coach-tracker.mjs';
import {mountReport,evidenceText,credited,quantity} from './report.mjs';
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  } [c]));
  const icons = {};
  let selected = 'squat',
    libExercise = 'squat',
    current = null,
    activeRecord = null,
    stream = null,
    timer = null,
    replayTimer = null,
    replayIndex = 0,
    replayPos = 0,
    lastRoute = 'home';
  let mode = 'auto',
    plan = [{
      exercise: 'squat',
      sets: 2,
      target: 8,
      view: 'side'
    }, {
      exercise: 'pushup',
      sets: 2,
      target: 6,
      view: 'side'
    }];
  let settings = {
    text: true,
    voice: true,
    theme: 'dark',
    facing: 'user',
    mirror: true,
    recording: false
  };
  try {
    settings = {
      ...settings,
      ...JSON.parse(localStorage.getItem('movesight-settings') || '{}')
    }
  } catch {};
  let saved = [];
  try {
    saved = JSON.parse(localStorage.getItem('movesight-web-v1') || '[]');
    if (!Array.isArray(saved)) saved = []
  } catch {};
  let planStore = [];
  try {
    planStore = JSON.parse(localStorage.getItem('movesight-plans-v1') || '[]');
    if (!Array.isArray(planStore)) planStore = []
  } catch {};
  let calMonth = new Date(),
    calSelected = new Date(),
    schedKind = 'once',
    schedDays = [1, 3, 5],
    schedEdit = null,
    schedPlan = [{
      exercise: 'squat',
      sets: 3,
      target: 10,
      view: 'side'
    }],
    reportFilter = 'all',
    libFilter = 'all',
    heroPlaying = true,
    heroPhase = 0,
    correctionUntil = 0,
    forcedQuality = null;
  const copyPlan = p => p.map(x => ({
    ...x
  }));
  const dateKey = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  const typeLabel = t => ({
    bodyweight: '徒手',
    dumbbell: '哑铃',
    barbell: '杠铃',machine:'器械',cable:'绳索'
  } [t] || '徒手');

  function persistPlans() {
    try {
      localStorage.setItem('movesight-plans-v1', JSON.stringify(planStore));
      return true
    } catch {
      return false
    }
  }

  function validPlan(p) {
    return p.length > 0 && p.every(x => EX[x.exercise] && Number.isInteger(+x.sets) && +x.sets >= 1 && +x.sets <= 10 && Number.isInteger(+x.target) && +x.target >= 1 && +x.target <= 50 && ['side', 'front', 'oblique'].includes(x.view) && (x.weight === undefined || Number.isFinite(+x.weight) && +x.weight >= 0 && +x.weight <= 500))
  }

  function planDesc(p) {
    return p.map(x => EX[x.exercise].name + ' ' + x.sets + '×' + x.target + (x.weight > 0 ? ' @ ' + x.weight + 'kg' : '')).join(' · ')
  }

  function refreshImport() {
    let el = $('planImport');
    if (!el) return;
    let old = el.value;
    el.innerHTML = '<option value="">选择已保存计划</option>' + '<option value="sample-hour-plan">60 分钟综合力量（示例）</option>' + planStore.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');
    if (old === 'sample-hour-plan' || planStore.some(x => x.id === old)) el.value = old
  }

  function loadPlan(id) {
    let x = id === 'sample-hour-plan' ? {
      name: '60 分钟综合力量（示例）',
      plan: hourPlan,
      rest: 120,
      mode: 'auto'
    } : planStore.find(p => p.id === id);
    if (!x) return;
    plan = copyPlan(x.plan);
    mode = x.mode || 'auto';
    $('restSeconds').value = String(x.rest ?? 60);
    $('view').value = plan[0].view;
    route('prepare');
    toast('已导入 ' + x.name)
  }

  function savePlanFromPrepare() {
    let name = $('savePlanName').value.trim();
    if (!name) {
      toast('请填写计划名称');
      return
    }
    if (!validPlan(plan)) {
      toast('请检查组数和次数');
      return
    }
    planStore.push({
      id: 'plan-' + Date.now(),
      name,
      kind: 'template',
      plan: copyPlan(plan),
      rest: +$('restSeconds').value,
      mode
    });
    let ok = persistPlans();
    refreshImport();
    $('savePlanName').value = '';
    toast(ok ? '已保存到我的计划' : '已保存到本页；浏览器存储不可用')
  }

  function matchesDate(x, d) {
    return x.kind === 'once' ? x.date === dateKey(d) : x.kind === 'weekly' && x.days?.includes(d.getDay()) && (!x.date || dateKey(d) >= x.date)
  }

  function renderCalendar() {
    let y = calMonth.getFullYear(),
      m = calMonth.getMonth(),
      first = new Date(y, m, 1),
      start = new Date(y, m, 1 - ((first.getDay() + 6) % 7));
    $('calendarMonth').textContent = y + ' 年 ' + (m + 1) + ' 月';
    $('calendarGrid').innerHTML = ['一', '二', '三', '四', '五', '六', '日'].map(x => `<div class="cal-week">${x}</div>`).join('') + Array.from({
      length: 42
    }, (_, i) => {
      let d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i),
        n = planStore.filter(x => matchesDate(x, d)).length;
      return `<button class="cal-day ${d.getMonth()!==m?'outside':''} ${dateKey(d)===dateKey(calSelected)?'chosen':''} ${dateKey(d)===dateKey(new Date())?'today':''}" data-cal="${dateKey(d)}" aria-label="${dateKey(d)}${n?' '+n+'项训练':''}">${d.getDate()}${n?`<span class="cal-dot"></span><small>${n} 项</small>`:''}</button>`
    }).join('');
    $('scheduleDate').textContent = calSelected.toLocaleDateString('zh-CN', {
      month: 'long',
      day: 'numeric',
      weekday: 'long'
    });

    function item(x, full = false) {
      return `<div class="schedule-item"><div><b>${esc(x.name)}</b><p>${x.time&&x.kind!=='template'?esc(x.time)+' · ':''}${esc(planDesc(x.plan))}</p>${full?`<p>${x.kind==='weekly'?'每周 '+x.days.map(d=>['日','一','二','三','四','五','六'][d]).join('、'):x.kind==='once'?x.date:'可随时导入'}</p>`:''}</div><div class="schedule-actions"><button class="mini-action" data-loadplan="${esc(x.id)}">开始</button><button class="mini-action" data-editplan="${esc(x.id)}">编辑</button>${full?`<button class="mini-action" data-deleteplan="${esc(x.id)}">删除</button>`:''}</div></div>`
    }
    $('dayPlans').innerHTML = planStore.filter(x => matchesDate(x, calSelected)).map(x => item(x)).join('') || '<p class="muted" style="padding:16px 0">当天没有安排训练。</p>';
    $('savedPlans').innerHTML = planStore.map(x => item(x, true)).join('') || '<p class="muted" style="padding:16px 0">还没有保存的计划。</p>';
    refreshImport()
  }

  function renderSched() {
    ['once', 'weekly', 'template'].forEach(k => $('kind' + k[0].toUpperCase() + k.slice(1)).classList.toggle('active', schedKind === k));
    $('scheduleDateField').hidden = schedKind === 'template';
    $('weekdayWrap').hidden = schedKind !== 'weekly';
    $('weekdayRow').innerHTML = [1, 2, 3, 4, 5, 6, 0].map(d => `<button class="weekday-chip ${schedDays.includes(d)?'active':''}" data-weekday="${d}">周${['日','一','二','三','四','五','六'][d]}</button>`).join('');
    $('scheduleRows').innerHTML = schedPlan.map((x, i) => `<div class="sched-row"><label>动作<select data-sched="exercise" data-i="${i}">${Object.entries(EX).map(([k,v])=>`<option value="${k}" ${x.exercise===k?'selected':''}>${v.name}</option>`).join('')}</select></label><label>组数<input type="number" min="1" max="10" data-sched="sets" data-i="${i}" value="${x.sets}"></label><label>次数<input type="number" min="1" max="50" data-sched="target" data-i="${i}" value="${x.target}"></label><label>机位<select data-sched="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([k,v])=>`<option value="${k}" ${x.view===k?'selected':''}>${v}</option>`).join('')}</select></label><button data-schedremove="${i}" aria-label="删除动作" ${schedPlan.length===1?'disabled':''}>×</button>${EX[x.exercise].type!=='bodyweight'?`<label class="sched-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-sched="weight" data-i="${i}" value="${x.weight??0}"></label>`:''}</div>`).join('');
    $('editorTitle').textContent = schedEdit ? '编辑训练计划' : '新建训练计划'
  }

  function newSched() {
    schedEdit = null;
    schedKind = 'once';
    schedDays = [1, 3, 5];
    schedPlan = [{
      exercise: 'squat',
      sets: 3,
      target: 10,
      view: 'side'
    }];
    $('scheduleName').value = '';
    $('scheduleInputDate').value = dateKey(calSelected);
    $('scheduleRest').value = '60';
    $('scheduleMode').value = 'auto';
    $('scheduleTime').value = '18:00';
    renderSched()
  }

  function editSched(id) {
    let x = planStore.find(p => p.id === id);
    if (!x) return;
    schedEdit = id;
    schedKind = x.kind;
    schedDays = [...(x.days || [1, 3, 5])];
    schedPlan = copyPlan(x.plan);
    $('scheduleName').value = x.name;
    $('scheduleInputDate').value = x.date || dateKey(calSelected);
    $('scheduleRest').value = String(x.rest ?? 60);
    $('scheduleMode').value = x.mode || 'auto';
    $('scheduleTime').value = x.time || '18:00';
    renderSched();
    $('editorTitle').scrollIntoView({
      behavior: 'smooth',
      block: 'center'
    })
  }

  function saveSched() {
    let name = $('scheduleName').value.trim(),
      date = $('scheduleInputDate').value;
    if (!name || !validPlan(schedPlan) || (schedKind !== 'template' && !date) || (schedKind === 'weekly' && !schedDays.length)) {
      toast('请填写计划名称、日期和有效训练目标');
      return
    }
    let x = {
      id: schedEdit || 'plan-' + Date.now(),
      name,
      kind: schedKind,
      date,
      time: $('scheduleTime').value,
      days: [...schedDays],
      plan: copyPlan(schedPlan),
      rest: +$('scheduleRest').value,
      mode: $('scheduleMode').value
    };
    let i = planStore.findIndex(p => p.id === x.id);
    if (i >= 0) planStore[i] = x;
    else planStore.push(x);
    let ok = persistPlans();
    renderCalendar();
    newSched();
    toast(ok ? '计划已保存' : '已保存到本页；浏览器存储不可用')
  }
  const now = new Date();
  const dateStr = d => `${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`;
  const duration = s => `${String(Math.floor(s/60)).padStart(2,'0')}:${String(Math.floor(s%60)).padStart(2,'0')}`;

  function poseSVG(ex, phase = 0, compact = false) {
    const art=diagram(ex,Math.max(0,Math.min(1,Number(phase)||0)),compact);
    if(art)return art;
    let f = Math.max(0, Math.min(1, Number(phase) || 0)),
      mix = (a, b) => a.map((v, i) => v + (b[i] - v) * f),
      p;
    const standing = [
        [140, 28],
        [140, 57],
        [140, 105],
        [150, 145],
        [150, 183],
        [160, 91],
        [165, 115]
      ],
      squat = [
        [155, 43],
        [150, 67],
        [111, 116],
        [162, 139],
        [150, 183],
        [190, 78],
        [222, 83]
      ],
      pushA = [
        [207, 70],
        [184, 99],
        [112, 130],
        [66, 151],
        [30, 166],
        [182, 142],
        [182, 177]
      ],
      pushB = [
        [207, 123],
        [184, 134],
        [112, 145],
        [66, 152],
        [30, 166],
        [155, 155],
        [182, 177]
      ];
    let a = standing,
      b = squat;
    if (['pushup'].includes(ex)) {
      a = pushA;
      b = pushB
    } else if (ex === 'lunge') {
      b = [
        [148, 35],
        [144, 65],
        [130, 114],
        [158, 145],
        [159, 184],
        [166, 96],
        [180, 113]
      ]
    } else if (ex === 'bridge') {
      a = [
        [40, 165],
        [67, 159],
        [132, 171],
        [178, 119],
        [210, 181],
        [80, 174],
        [112, 181]
      ];
      b = [
        [40, 165],
        [67, 159],
        [132, 125],
        [178, 119],
        [210, 181],
        [80, 174],
        [112, 181]
      ]
    } else if (ex === 'deadbug') {
      a = [
        [40, 163],
        [67, 162],
        [132, 171],
        [156, 117],
        [203, 120],
        [85, 112],
        [86, 69]
      ];
      b = [
        [40, 163],
        [67, 162],
        [132, 171],
        [178, 159],
        [235, 163],
        [50, 119],
        [15, 94]
      ]
    } else if (ex === 'calf') {
      b = [
        [140, 17],
        [140, 46],
        [140, 94],
        [140, 134],
        [145, 173],
        [160, 80],
        [165, 104]
      ]
    } else if (ex === 'curl') {
      b = [
        [140, 28],
        [140, 57],
        [140, 105],
        [140, 145],
        [140, 183],
        [154, 99],
        [182, 62]
      ]
    } else if (ex === 'press') {
      a = [
        [140, 28],
        [140, 57],
        [140, 105],
        [140, 145],
        [140, 183],
        [165, 78],
        [180, 43]
      ];
      b = [
        [140, 28],
        [140, 57],
        [140, 105],
        [140, 145],
        [140, 183],
        [160, 32],
        [163, 6]
      ]
    } else if (ex === 'row' || ex === 'deadlift') {
      a = [
        [140, 28],
        [140, 57],
        [140, 105],
        [140, 145],
        [140, 183],
        [160, 91],
        [165, 123]
      ];
      b = ex === 'row' ? [
        [195, 67],
        [172, 78],
        [110, 119],
        [140, 149],
        [150, 183],
        [132, 101],
        [147, 125]
      ] : [
        [194, 64],
        [172, 80],
        [105, 118],
        [143, 145],
        [150, 183],
        [175, 120],
        [178, 161]
      ]
    } else if (ex === 'goblet' || ex === 'barbellSquat') {
      a = [
        [140, 28],
        [140, 57],
        [140, 105],
        [140, 145],
        [140, 183],
        [162, 82],
        [167, 61]
      ];
      b = [
        [155, 43],
        [150, 67],
        [111, 116],
        [162, 139],
        [150, 183],
        [176, 90],
        [181, 69]
      ]
    }
    p = a.map((v, i) => mix(v, b[i]));
    let [h, sh, hip, k, ank, el, hand] = p;
    let light = document.documentElement.dataset.theme === 'light',
      c = compact || light ? '#59635c' : '#abb5a8',
      stroke = compact || light ? '#648700' : '#BCF831',
      line = (u, v, w, col) => `<path d="M${u.join(' ')} L${v.join(' ')}" stroke="${col}" stroke-width="${w}" stroke-linecap="round"/>`,
      joint = q => `<circle cx="${q[0]}" cy="${q[1]}" r="3.5" fill="${stroke}"/>`;
    let equipment = EX[ex].type === 'dumbbell' ? `<path d="M${hand[0]-13} ${hand[1]}h26" stroke="#A69DF9" stroke-width="5"/><rect x="${hand[0]-16}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/><rect x="${hand[0]+10}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/>` : EX[ex].type === 'barbell' ? `<path d="M${hand[0]-35} ${hand[1]}h70" stroke="#A69DF9" stroke-width="4"/><rect x="${hand[0]-39}" y="${hand[1]-13}" width="9" height="26" rx="3" fill="#A69DF9"/><rect x="${hand[0]+30}" y="${hand[1]-13}" width="9" height="26" rx="3" fill="#A69DF9"/>` : '';
    return `<svg viewBox="0 0 280 215" role="img" aria-label="${EX[ex].name}动作示意"><path d="M17 194H263" stroke="${stroke}" opacity=".45" stroke-width="1.4"/>${line(sh,hip,20,c)}${line(hip,k,14,c)}${line(k,ank,11,c)}${line(sh,el,11,c)}${line(el,hand,8,c)}<circle cx="${h[0]}" cy="${h[1]}" r="13" fill="${c}"/>${line(sh,hip,2,stroke)}${line(hip,k,2,stroke)}${line(k,ank,2,stroke)}${line(sh,el,2,stroke)}${line(el,hand,2,stroke)}${[sh,hip,k,ank,el,hand].map(joint).join('')}${line(ank,[ank[0]+15,ank[1]+3],7,c)}${equipment}</svg>`
  }

  function exerciseCards(target, library = false) {
    if (library) {
      renderLibraryCards();
      return
    }
    $(target).innerHTML = ['squat', 'pushup'].map((id, i) => {
      let x = EX[id];
      return `<button class="exercise exercise-${id}" data-exercise="${id}"><div class="ex-info"><div class="ex-number">0${i+1}</div><h3>${x.name}</h3><p>${x.desc}</p><span class="text-link">开始练习 <span class="ex-arrow">↗</span></span></div><div class="ex-art ${i?'dark':''}" role="img" aria-label="${x.name}运动主题创意素材"></div></button>`
    }).join('')
  }

  function renderLibraryCards() {
    let q = ($('librarySearch')?.value || '').trim().toLowerCase();
    $('libraryExercises').innerHTML = Object.entries(EX).filter(([k, x]) => (libFilter === 'all' || x.category === libFilter) && (!q || (x.name + ' ' + x.desc + ' ' + x.en + ' ' + typeLabel(x.type)).toLowerCase().includes(q))).map(([id, x]) => `<button class="library-tile ${id===libExercise?'selected':''}" data-lib="${id}"><div><div class="lib-type">${x.category} · ${typeLabel(x.type)}</div><h3>${x.name}</h3><p>${x.desc}</p></div>${poseSVG(id,.75,true)}</button>`).join('') || '<p class="muted">没有符合条件的动作。</p>'
  }

  // How many exercises the library holds, counted where the page says so: the filter tabs, the
  // recording hint and the automatic-detection choice of the input. They are counted from the
  // library, so an exercise added to it is counted without the page being edited.
  function libraryCounts() {
    let n = 0,
      by = {};
    Object.values(EX).forEach(x => { n++; by[x.category] = (by[x.category] || 0) + 1; });
    document.querySelectorAll('[data-libfilter]').forEach(b => {
      let k = b.dataset.libfilter;
      b.textContent = (k === 'all' ? '全部' : k) + ' ' + (k === 'all' ? n : by[k] || 0);
    });
    $('recordingSupportHint').textContent = n + ' 项动作已配置检测规则。按动作推荐机位入镜，平板支撑按秒记录。';
    $('sessionInput').querySelector('option[value="browser"]').textContent = '自动检测（' + n + ' 项动作）';
  }

  function toast(t) {
    $('toast').textContent = t;
    $('toast').classList.add('show');
    clearTimeout(toast.t);
    toast.t = setTimeout(() => $('toast').classList.remove('show'), 3000)
  };
  const CHECKS = {
    squat: [{
      id: 'squat_depth',
      name: '下蹲幅度不足',
      cue: '在舒适可控范围内增加下蹲幅度；不要强行追求深度。',
      basis: '髋部相对踝部的下降量，各角度可见；完成 8 次后对照本人已完成的动作判断。',
      views: ['side', 'front', 'oblique']
    }, {
      id: 'squat_knee',
      name: '膝内扣（膝部轨迹偏离）',
      cue: '保持足底稳定，让膝盖沿脚尖方向移动。',
      basis: '正面半圈可见：膝盖相对髋踝连线和自身脚踝的内移，对照本人已完成的动作。',
      views: ['front', 'oblique']
    }, {
      id: 'squat_tempo',
      name: '下降节奏过快',
      cue: '减慢下降阶段，控制下蹲后平稳起身。',
      basis: '动作下降阶段时长与计划节奏比较。',
      views: ['side', 'front', 'oblique']
    }],
    pushup: [{
      id: 'pushup_alignment',
      name: '髋部下沉',
      cue: '收紧核心与臀部，保持肩、髋、踝相对直线；必要时降低难度。',
      basis: '侧面肩、髋、踝排列与连续帧偏移。',
      views: ['side', 'oblique']
    }, {
      id: 'pushup_depth',
      name: '屈肘幅度不足',
      cue: '在肩肘舒适范围内缓慢降低身体，再稳定推起。',
      basis: '侧面肘部角度与最低点动作阶段。',
      views: ['side', 'oblique']
    }, {
      id: 'pushup_tempo',
      name: '下降节奏过快',
      cue: '控制下降，不依靠快速反弹完成下一次。',
      basis: '下降阶段时长与目标节奏比较。',
      views: ['side', 'front', 'oblique']
    }]
  };
  Object.assign(CHECKS, {
    "lunge": [{
      "id": "lunge_depth",
      "name": "弓步幅度不足",
      "cue": "保持前脚稳定，在舒适范围内控制后撤和下降。",
      "basis": "二维姿态实验规则：膝角、脚间距与髋部下降量",
      "views": ["side", "oblique"]
    }, {
      "id": "lunge_balance",
      "name": "躯干倾斜变化较大",
      "cue": "保持躯干稳定，适当缩小步幅。",
      "basis": "二维姿态实验规则：躯干倾角相对起始变化",
      "views": ["side", "oblique"]
    }],
    "bridge": [{
      "id": "bridge_depth",
      "name": "抬髋幅度不足",
      "cue": "在舒适范围内平稳抬髋，不要过度伸展腰部。",
      "basis": "二维姿态实验规则：肩髋膝夹角与髋部上升量",
      "views": ["side", "oblique"]
    }, {
      "id": "bridge_stability",
      "name": "肩部移动较大",
      "cue": "保持肩部稳定，控制抬髋。",
      "basis": "二维姿态实验规则：肩部相对起始位移",
      "views": ["side", "oblique"]
    }],
    "deadbug": [{
      "id": "deadbug_depth",
      "name": "对侧伸展幅度不足",
      "cue": "缓慢伸展对侧手脚，保持可控范围。",
      "basis": "二维姿态实验规则：对侧肩部与膝部伸展角度",
      "views": ["side", "oblique"]
    }, {
      "id": "deadbug_stability",
      "name": "躯干位置变化较大",
      "cue": "减小伸展幅度，保持躯干稳定。",
      "basis": "二维姿态实验规则：髋部位移和躯干倾角",
      "views": ["side", "oblique"]
    }],
    "calf": [{
      "id": "calf_depth",
      "name": "提踵幅度不足",
      "cue": "保持前脚掌稳定，在舒适范围内抬起脚跟。",
      "basis": "二维姿态实验规则：足跟与脚尖的相对高度",
      "views": ["side", "oblique"]
    }, {
      "id": "calf_balance",
      "name": "身体倾斜变化较大",
      "cue": "放慢节奏，必要时扶稳。",
      "basis": "二维姿态实验规则：躯干倾角相对起始变化",
      "views": ["side", "oblique"]
    }],
    "curl": [{
      "id": "curl_depth",
      "name": "弯举幅度不足",
      "cue": "控制屈肘幅度，缓慢还原。",
      "basis": "二维姿态实验规则：肘部屈曲角度",
      "views": ["side", "oblique", "front"]
    }, {
      "id": "curl_swing",
      "name": "上臂或躯干摆动较大",
      "cue": "适当减轻重量，让上臂保持稳定。",
      "basis": "二维姿态实验规则：上臂方向及躯干倾角变化",
      "views": ["side", "oblique", "front"]
    }],
    "press": [{
      "id": "press_depth",
      "name": "推举幅度不足",
      "cue": "在舒适范围内平稳推举，不强行锁肘。",
      "basis": "二维姿态实验规则：肘部伸展角度与手腕高度",
      "views": ["side", "oblique", "front"]
    }, {
      "id": "press_lean",
      "name": "躯干倾斜变化较大",
      "cue": "保持躯干稳定，适当减轻重量。",
      "basis": "二维姿态实验规则：躯干倾角相对起始变化",
      "views": ["side", "oblique", "front"]
    }],
    "row": [{
      "id": "row_depth",
      "name": "划船幅度不足",
      "cue": "保持躯干稳定，缓慢拉回手臂。",
      "basis": "二维姿态实验规则：肘部屈曲角度与腕部位移",
      "views": ["side", "oblique"]
    }, {
      "id": "row_swing",
      "name": "躯干摆动较大",
      "cue": "适当减轻重量，减少躯干借力。",
      "basis": "二维姿态实验规则：躯干倾角相对起始变化",
      "views": ["side", "oblique"]
    }],
    "goblet": [{
      "id": "goblet_depth",
      "name": "下蹲幅度不足",
      "cue": "在舒适范围内增加下蹲幅度，必要时减轻重量。",
      "basis": "二维姿态实验规则：膝角与髋部下降量",
      "views": ["side", "oblique"]
    }],
    "deadlift": [{
      "id": "deadlift_depth",
      "name": "髋铰链幅度不足",
      "cue": "选择适合的重量，在舒适范围内控制髋部运动。",
      "basis": "二维姿态实验规则：肩髋膝夹角与躯干倾角变化",
      "views": ["side", "oblique"]
    }, {
      "id": "deadlift_knee",
      "name": "膝部屈曲幅度较大",
      "cue": "核对所选硬拉方式，保持可控的髋膝协调。",
      "basis": "二维姿态实验规则：最低点附近的膝角（非杠铃路径）",
      "views": ["side", "oblique"]
    }],
    "barbellSquat": [{
      "id": "barbellSquat_depth",
      "name": "下蹲幅度不足",
      "cue": "在安全可控范围内下蹲，必要时减轻重量。",
      "basis": "二维姿态实验规则：膝角与髋部下降量",
      "views": ["side", "oblique"]
    }]
  });

  expandRules(CHECKS);
  function checks(ex) {
    return CHECKS[ex] || [{
      id: ex + '_basic',
      name: EX[ex].error,
      cue: EX[ex].cue,
      basis: '该动作的教学提示；尚无已验证的识别规则。',
      views: ['side', 'front', 'oblique']
    }]
  }

  function ruleFor(ex, id, reason) {
    if(id==='coordination')return {id,name:'关节协同需复看',cue:'请放慢节奏，保持关节同步运动。',basis:'分阶段对齐后多通道相关系数低于参考线。',views:[]};
    return checks(ex).find(x => x.id === id || x.name === reason) || {
      id: ex + '_legacy',
      name: reason || EX[ex].error,
      cue: EX[ex].cue,
      basis: '旧版模拟记录未保存具体检查项。',
      views: []
    }
  }
  // The tip for a repeated issue is stored under the plain exercise, whatever variant was trained.
  function ruleForTip(id) {
    for (const list of Object.values(CHECKS)) {
      const rule = list.find(x => x.id === id);
      if (rule) return rule;
    }
    return ruleFor('squat', id);
  }

  function attachRule(rep, rule) {
    rep.error_id = rule.id;rep.guidance=rule.cue;
    rep.reason = rule.name;
    return rep
  }

  function ruleOf(rep, ex) {
    return ruleFor(rep.exercise || ex, rep.error_id, rep.reason)
  }

  function simRule(ex, i, view = 'side') {
    let a = checks(ex).filter(x => x.views.includes(view));
    return (a.length ? a : checks(ex))[Math.floor(i / 4) % (a.length || checks(ex).length)]
  }
  let forcedRule = null,
    lastAdviceRule = null;

  function adviceHTML(r) {
    return `<div class="advice-item"><b>${esc(r.name)}</b><p>${esc(r.cue)}</p><small>观测依据：${esc(r.basis)}</small></div>`
  }

  function reportAdvice(rows, ex) {
    let m = new Map();
    rows.filter(r => r.quality === 'fail').forEach(r => {
      let q = ruleOf(r, ex),
        k = (r.exercise || ex) + '/' + q.id;
      if (!m.has(k)) m.set(k, {
        q,
        ex: r.exercise || ex,
        n: 0,
        first: r.globalIndex
      });
      m.get(k).n++
    });
    return `<section class="error-summary"><h2>训练建议</h2><p class="advice-source">基于本次已记录错误；模拟数据不代表实际动作诊断。</p>${[...m.values()].sort((a,b)=>b.n-a.n).map(x=>`<div class="advice-item"><div><b>${esc(EX[x.ex].name)} · ${esc(x.q.name)}</b><span class="advice-count">${x.n} 次</span><p>${esc(x.q.cue)}</p><small>观测依据：${esc(x.q.basis)}</small></div><button class="text-link" data-replay="${x.first}">查看对应动作 →</button></div>`).join('')||'<p class="muted">没有已确认的错误。无法判断的动作不生成纠错建议。</p>'}</section>`
  }

  function makeRep(i, ex, base = 0, view = "side") {
    let q = i % 7 === 0 ? 'unknown' : i % 4 === 0 ? 'fail' : 'pass';
    let rep = {
      exercise: ex,
      rep_id: 'rep-' + i,
      attempt_index: i,
      completed_index: i,
      state: 'completed',
      start_ms: base,
      end_ms: base + 2500,
      quality: q,
      reason: q === 'unknown' ? '观测不足' : '本检查范围通过'
    };
    return q === 'fail' ? attachRule(rep, simRule(ex, i, view)) : rep
  };
  const samples = [{
    id: 'sample-1',
    exercise: 'squat',
    date: '2026/11/14',
    source: 'sample',
    seconds: 42,
    reps: Array.from({
      length: 12
    }, (_, i) => makeRep(i + 1, 'squat', i * 3500))
  }, {
    id: 'sample-2',
    exercise: 'pushup',
    date: '2026/11/12',
    source: 'sample',
    seconds: 29,
    reps: Array.from({
      length: 8
    }, (_, i) => makeRep(i + 1, 'pushup', i * 3500))
  }];
  const hourPlan = [{
    exercise: 'squat',
    sets: 3,
    target: 12,
    view: 'side'
  }, {
    exercise: 'pushup',
    sets: 3,
    target: 10,
    view: 'side'
  }, {
    exercise: 'lunge',
    sets: 3,
    target: 10,
    view: 'side'
  }, {
    exercise: 'curl',
    sets: 3,
    target: 12,
    view: 'side'
  }, {
    exercise: 'row',
    sets: 3,
    target: 10,
    view: 'oblique'
  }, {
    exercise: 'deadlift',
    sets: 3,
    target: 8,
    view: 'side'
  }];
  hourPlan[3].weight = 6;
  hourPlan[4].weight = 10;
  hourPlan[5].weight = 30;
  const hourReps = [];
  let hourActive = 0;
  hourPlan.forEach((p, pi) => {
    for (let set = 1; set <= p.sets; set++) {
      let base = pi * 600000 + 60000 + (set - 1) * 180000;
      for (let j = 0; j < p.target; j++) {
        let r = makeRep(hourReps.length + 1, p.exercise, base + j * 5000, p.view);
        r.end_ms = r.start_ms + 4000;
        r.set_id = 'set-' + pi + '-' + set;
        hourReps.push(r);
        hourActive += 4
      }
    }
  });
  samples.unshift({
    id: 'sample-hour',
    exercise: 'squat',
    date: dateStr(new Date()),
    source: 'sample',
    seconds: 3600,
    activeSeconds: hourActive,
    plan: hourPlan,
    reps: hourReps,
    completedSets: 18,
    completion: 'completed',
    restSeconds: 120
  });

  function allRecords() {
    return [...saved, ...samples]
  };

  function stats(rec) {
    let a = rec.reps || [];
    let p = a.filter(r => r.quality === 'pass').length,
      f = a.filter(r => r.quality === 'fail').length,
      u = a.filter(r => r.quality === 'unknown').length;
    return {
      n: a.length,
      p,
      f,
      u,
      rate: p + f ? Math.round(p / (p + f) * 100) : null
    }
  };

  function save() {
    try {
      localStorage.setItem('movesight-web-v1', JSON.stringify(saved));
      return true
    } catch {
      return false
    }
  };

  function updateHome() {
    let today = new Date();
    let todays = planStore.filter(x => matchesDate(x, today));
    $('todayPlanEntry').hidden = !todays.length;
    $('todayPlanEntry').innerHTML = todays.length ? `<div><h3>今日训练计划</h3><p>${esc(todays[0].name)} · ${esc(planDesc(todays[0].plan))}</p></div><button class="btn primary" data-loadplan="${esc(todays[0].id)}">导入训练 ↗</button>` : '';
    $('todayDate').textContent = today.toLocaleDateString('zh-CN', {
      month: 'long',
      day: 'numeric',
      weekday: 'long'
    });
    let monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7)),
      end = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 7);
    let all = allRecords().filter(r => {
        let d = new Date(r.date.replace(/\//g, '-') + 'T00:00:00');
        return d >= monday && d < end
      }),
      reps = all.reduce((n, r) => n + stats(r).n, 0),
      p = all.reduce((n, r) => n + stats(r).p, 0),
      f = all.reduce((n, r) => n + stats(r).f, 0);
    $('homeSessions').textContent = all.length;
    $('homeReps').textContent = reps;
    $('homeRate').textContent = p + f ? Math.round(p / (p + f) * 100) + '%' : '—';
    let days = ['一', '二', '三', '四', '五', '六', '日'],
      counts = Array(7).fill(0);
    all.forEach(r => {
      let d = new Date(r.date.replace(/\//g, '-') + 'T00:00:00');
      counts[(d.getDay() + 6) % 7] += stats(r).n
    });
    let max = Math.max(1, ...counts);
    $('weekBars').innerHTML = days.map((d, i) => `<div class="day-bar ${i===((today.getDay()+6)%7)?'current':''}" title="周${d} · ${counts[i]} 次"><small>周${d}</small><div class="bar-track ${counts[i]?'has-activity':''}"><span>${counts[i]||'·'}</span></div></div>`).join('')
  };

  function planName(r) {
    return r.plan?.length > 1 ? [...new Set(r.plan.map(p => EX[p.exercise].name))].join(' + ') : EX[r.exercise].name
  }

  function setMode(m) {
    mode = m;
    renderChoices();
    updateInputHint()
  }

  function renderChoices() {
    $('modeAuto').classList.toggle('selected', mode === 'auto');
    $('modeManual').classList.toggle('selected', mode === 'manual');
    $('modeAuto').setAttribute('aria-pressed', String(mode === 'auto'));
    $('modeManual').setAttribute('aria-pressed', String(mode === 'manual'));
    $('modeDesc').textContent = mode === 'auto' ? '按计划自动推进，动作不确定时等待确认。' : '完成每组后，由你决定何时继续。';
    $('planModeLabel').textContent = mode === 'auto' ? '自动推进' : '手动推进';
    $('addExercise').hidden = plan.length >= 12;
    $('planRows').innerHTML = plan.map((p, i) => `<div class="plan-row"><span class="seq">${String(i+1).padStart(2,'0')}</span><div class="plan-main"><label>动作<select data-plan="exercise" data-i="${i}">${Object.entries(EX).map(([k,e])=>`<option value="${k}" ${p.exercise===k?'selected':''}>${e.name}</option>`).join('')}</select></label><div class="plan-fields"><label>组数<div class="stepper"><button type="button" data-step="-1" data-key="sets" data-i="${i}" aria-label="减少组数">−</button><input type="number" min="1" max="10" data-plan="sets" data-i="${i}" value="${p.sets}" aria-label="组数"><button type="button" data-step="1" data-key="sets" data-i="${i}" aria-label="增加组数">+</button></div></label><label>每组${p.exercise==='forearmPlank'?'秒数':'次数'}<div class="stepper"><button type="button" data-step="-1" data-key="target" data-i="${i}" aria-label="减少次数">−</button><input type="number" min="1" max="50" data-plan="target" data-i="${i}" value="${p.target}" aria-label="每组次数"><button type="button" data-step="1" data-key="target" data-i="${i}" aria-label="增加次数">+</button></div></label><label>机位<select data-plan="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([v,n])=>`<option value="${v}" ${p.view===v?'selected':''}>${n}</option>`).join('')}</select></label></div>${EX[p.exercise].type!=='bodyweight'?`<label class="plan-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-plan="weight" data-i="${i}" value="${p.weight??0}" aria-label="重量公斤"></label>`:''}</div><div class="plan-actions"><button type="button" data-move="-1" data-i="${i}" aria-label="上移第 ${i+1} 项" ${i===0?'disabled':''}>↑</button><button type="button" data-move="1" data-i="${i}" aria-label="下移第 ${i+1} 项" ${i===plan.length-1?'disabled':''}>↓</button><button type="button" data-remove="${i}" aria-label="删除第 ${i+1} 项" ${plan.length===1?'disabled':''}>×</button></div></div>`).join('');
    $('prepText').checked = settings.text;
    $('prepVoice').checked = settings.voice;
    if(plan[0])$('view').value=plan[0].view;
    updatePlanTotal();
    updateViewAdvice()
  }

  function updatePlanTotal() {
    $('planTotal').textContent = plan.length + ' 项 · ' + plan.map(p=>p.sets+'×'+p.target+(p.exercise==='forearmPlank'?' 秒':' 次')).join(' + ')
  }

  function updateViewAdvice() {
    const x=EX[plan[0]?.exercise||'squat'];
    $('viewAdvice').textContent=x.name+' · '+(['squat','goblet','barbellSquat'].includes(plan[0]?.exercise)?'主模型自动使用三维膝角。无需指定左右方向。':x.view.split('\n')[0]);
  }

  function applyTheme() {
    document.documentElement.dataset.theme = settings.theme === 'light' ? 'light' : 'dark';
    $('themeToggle').textContent = settings.theme === 'light' ? '☾' : '☀';
    $('themeToggle').setAttribute('aria-label', settings.theme === 'light' ? '切换深色主题' : '切换浅色主题');
    document.querySelector('meta[name=theme-color]').content = settings.theme === 'light' ? '#FFFFFF' : '#050505'
  }

  function saveSettings() {
    try {
      localStorage.setItem('movesight-settings', JSON.stringify(settings))
    } catch {}
  };
  let cameraRequest = 0,
    viewMode = 'demo',
    demoSpeed = 1,
    demoPlaying = true,
    demoPhase = 0,
    demoLast = 0;
  const cameraUI = window.MoveSightCamera;
  const preferredView = () => matchMedia('(max-width: 760px)').matches ? 'camera' : 'both';
  let cameraPending = false;

  function syncCamera() {
    for (const id of ['cameraVideo', 'trainVideo']) {
      const video = $(id);
      if (video.srcObject !== stream) {
        video.srcObject = stream;
        if (stream) video.play().catch(() => {});
      }
      video.hidden = !stream;
      video.style.transform = settings.mirror ? 'scaleX(-1)' : 'none';
    }
    for (const id of ['prepMirror', 'mirrorView']) $(id).checked = settings.mirror;
    for (const id of ['prepFacing', 'trainFacing']) $(id).value = settings.facing;
    $('camPlaceholder').hidden = !!stream;
    $('selfPlaceholder').hidden = !!stream;
    $('cameraBtn').textContent = stream ? '关闭摄像头预览' : '开启摄像头预览';
    const facing = stream?.getVideoTracks()[0]?.getSettings().facingMode;
    $('camStatus').textContent = cameraPending ? '正在连接' : !stream ? '未连接' : facing === 'environment' ? '后置摄像头' : facing === 'user' ? '前置摄像头' : '已连接';
    $('camStatus').className = stream ? 'tag good' : 'tag';
    $('trainCamera').textContent = stream ? '关闭摄像头' : '开启摄像头';
    $('cameraBtn').disabled = cameraPending;
    $('trainCamera').disabled = cameraPending;
    $('trainDeviceLabel').hidden = $('trainDevice').options.length < 3;
  }

  function mirror(value) {
    settings.mirror = value;
    saveSettings();
    syncCamera();
    window.MoveSightPoseDisplay?.redraw();
  }

  function stopCamera() {
    void window.MoveSightRecordings.stop(current);
    cameraRequest++;
    cameraPending = false;
    const old = stream;
    stream = null;
    old?.getTracks().forEach(track => track.stop());
    resetBrowserPose('camera');
    syncCamera();
  }
  async function camera(device = '', replace = false, facing = settings.facing) {
    if (cameraPending) return false;
    if (stream && !replace) {
      stopCamera();
      return false
    }
    if (stream) stopCamera();
    const token = ++cameraRequest;
    cameraPending = true;
    syncCamera();
    try {
      const next = await cameraUI.open(facing, device);
      if (token !== cameraRequest || !['prepare', 'training'].includes(lastRoute)) {
        next.getTracks().forEach(track => track.stop());
        return false;
      }
      stream = next;
      if (current && lastRoute === 'training') window.MoveSightRecordings.start(current, next);
      settings.facing = facing;
      saveSettings();
      resetBrowserPose('loading');
      next.getVideoTracks().forEach(track => track.addEventListener('ended', () => {
        if (stream === next) {
          stopCamera();
          toast('摄像头已断开，可以重开或切换手动计数。')
        }
      }));
      syncCamera();
      if (lastRoute === 'training' && viewMode === 'demo') setView(preferredView());
      try {
        const devices = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput');
        if (token === cameraRequest) {
          const select = $('trainDevice');
          select.replaceChildren(new Option('按方向选择', ''));
          devices.forEach((d, i) => select.add(new Option(d.label || '摄像头 ' + (i + 1), d.deviceId)));
          select.value = next.getVideoTracks()[0]?.getSettings().deviceId || '';
          if (select.selectedIndex < 0) select.selectedIndex = 0;
        }
      } catch {}
      return true;
    } catch (error) {
      if (token === cameraRequest) toast(cameraUI.message(error));
      return false;
    } finally {
      if (token === cameraRequest) {
        cameraPending = false;
        syncCamera();
        if (lastRoute === 'training') renderTraining();
      }
    }
  }
  async function changeFacing(facing) {
    if (cameraPending) {
      syncCamera();
      return
    }
    const previous = settings.facing;
    if (stream) {
      if (!await camera('', true, facing) && ['prepare', 'training'].includes(lastRoute) && !stream) {
        await camera('', true, previous);
      }
    } else {
      settings.facing = facing;
      saveSettings();
      syncCamera();
    }
  }

  function updateInputHint() {
    if ($('sessionInput').value === 'live') return;
    updateViewAdvice();
    $('modeDesc').textContent = mode === 'auto' ? '达到本组目标后，按休息设置推进。' : '达到本组目标后，由你决定何时继续。';
    $('recordingSupportHint').hidden = $('sessionInput').value !== 'browser';
    $('prepRecording').disabled = $('sessionInput').value === 'demo';
  }

  function setView(v) {
    if (current?.source === 'demo' && v !== viewMode) {
      current.cycleTick = 0;
      current.phase = 0;
      forcedQuality = null;
      forcedRule = null
    }
    viewMode = v;
    $('trainingStage').dataset.view = v;
    $('selfView').hidden = v === 'demo';
    $('demoView').hidden = v === 'camera';
    $('cameraOptions').hidden = v === 'demo';
    $('demoOptions').hidden = v === 'camera';
    document.querySelectorAll('[data-view-mode]').forEach(b => {
      let on = b.dataset.viewMode === v;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', String(on))
    });
    if (current) renderTraining()
  }

  function demoFrame(t) {
    if (lastRoute === 'training' && current && viewMode !== 'camera' && demoPlaying) {
      if (demoLast) demoPhase = (demoPhase + Math.min(t - demoLast, 100) * demoSpeed / 4000) % 1;
      let f = demoPhase < .5 ? demoPhase * 2 : 2 - demoPhase * 2;
      if (t - (demoFrame.last || 0) > 45) {
        $('trainingFigure').innerHTML = poseSVG(current.exercise, f);
        demoFrame.last = t
      }
    }
    demoLast = t;
    requestAnimationFrame(demoFrame)
  }
  requestAnimationFrame(demoFrame);
  let reportScroll = 0;

  function route(r, opts = {}) {
    let from = lastRoute;
    if (from === 'analysis' && r === 'replay') reportScroll = window.scrollY;
    if (!['home', 'prepare', 'training', 'analysis', 'replay', 'history', 'library', 'settings'].includes(r)) r = 'home';
    if (r === 'training' && !current) r = 'prepare';
    if (lastRoute === 'training' && r !== 'training' && current && current.state !== 'finished') {
      current.paused = true;
      current.cycleTick = 0;
      current.phase = 0;
      toast('训练已暂停，返回训练继续。')
    }
    if (['prepare', 'training'].includes(lastRoute) && !['prepare', 'training'].includes(r)) stopCamera();
    if (lastRoute === 'replay' && r !== 'replay') {
      stopReplay();
      releaseDesktopReplay()
    }
    document.querySelectorAll('.page').forEach(e => e.classList.toggle('active', e.id === 'page-' + r));
    document.querySelectorAll('.nav button').forEach(b => b.classList.toggle('active', b.dataset.route === (r === 'training' ? 'prepare' : r === 'replay' ? 'analysis' : r)));
    lastRoute = r;
    if (from === 'training' && r !== 'training') resetBrowserPose('camera');
    if (location.hash !== '#' + r) history.replaceState(null, '', '#' + r);
    if (r === 'home') updateHome();
    if (r === 'prepare') {
      renderChoices();
      refreshImport();
      syncCamera();
      updateInputHint();
      window.MoveSightBridge?.modeChanged()
    }
    if (r === 'settings') {
      renderCalendar();
      renderSched()
    }
    if (r === 'training') renderTraining();
    if (r === 'history') renderHistory();
    if (r === 'analysis') renderAnalysis();
    if (r === 'replay') renderReplay();
    if (r === 'library') {
      renderLibrary();
      renderLibraryCards()
    }
    if (from === 'replay' && r === 'analysis') {
      window.scrollTo({
        top: reportScroll,
        behavior: 'instant'
      })
    } else if (from !== r && opts.scroll !== false) window.scrollTo({
      top: 0,
      behavior: 'instant'
    })
  };

  function start() {
    if (!validPlan(plan) || plan.some(p => !Number.isInteger(+p.sets) || +p.sets < 1 || +p.sets > 10 || !Number.isInteger(+p.target) || +p.target < 1 || +p.target > 50)) {
      toast('请输入有效的组数（1–10）和次数（1–50）。');
      return
    }
    if (current) {
      route('training');
      return
    }
    forcedQuality = null;
    correctionUntil = 0;
    $('correctionAlert').hidden = true;
    settings.text = $('prepText').checked;
    settings.voice = $('prepVoice').checked;
    settings.recording = $('prepRecording').checked;
    saveSettings();
    let ps = plan.map(p => ({
      ...p,
      sets: +p.sets,
      target: +p.target,
      view: p.view || 'side'
    }));
    let first = ps[0],
      input = $('sessionInput').value;
    current = {
      quality_count: input === 'browser',
      count_policy: input === 'browser' ? 'quality' : null,
      id: input+'-' + Date.now(),
      exercise: first.exercise,
      sets: first.sets,
      target: first.target,
      set: 1,
      setCount: 0,
      reps: [],
      elapsed: 0,
      paused: false,
      phase: 0,
      view: first.view,
      source: input === 'demo' ? 'demo' : input === 'self' ? 'self' : 'browser',
      recordMode: input === 'browser' ? 'auto' : 'manual',
      groupOutcomes: {},
      sessionStart: performance.now(),
      recording: {
        enabled: input !== 'demo' && settings.recording,
        segments: [],
        nextSegment: 0
      },
      date: dateStr(new Date()),
      plan: ps,
      planIndex: 0,
      mode,
      restSeconds: +$('restSeconds').value,
      restLeft: 0,
      state: first.view !== $('view').value ? 'viewcheck' : mode === 'auto' && input === 'demo' ? 'matching' : 'active',
      matchLeft: 3,
      cycleTick: 0,
      activeSeconds: 0,
      restElapsed: 0,
      pausedElapsed: 0,
      completedSets: 0
    };
    demoPhase = 0;
    demoPlaying = true;
    route('training');
    setView(input === 'demo' ? (stream ? 'both' : 'demo') : preferredView());
    resetBrowserPose(stream ? 'loading' : 'camera');
    if (stream) window.MoveSightRecordings.start(current, stream);
    clearInterval(timer);
    timer = setInterval(tick, 1000);
    browserLastVoice = -Infinity;
    if (input !== 'demo' && settings.voice) browserSpeak('training_start', true);
    if ((input === 'browser' || current.recording.enabled) && !stream) void camera();
  };

  function nextStep() {
    let c = current;
    if (!c) return;
    resetBrowserPose(stream ? 'loading' : 'camera');
    delete c.holdCheckpoint;
    c.lastManualEnd = Math.max(c.lastManualEnd || 0, Math.round(performance.now() - c.sessionStart));
    demoPhase = 0;
    $('trainingFigure').innerHTML = poseSVG(c.exercise, 0);
    forcedQuality = null;
    correctionUntil = 0;
    $('correctionAlert').hidden = true;
    if (c.set < c.sets) {
      c.set++;
      c.setCount = 0;
      c.cycleTick = 0;
      c.phase = 0;
      c.state = c.mode === 'auto' && c.source === 'demo' ? 'matching' : 'active';
      c.matchLeft = 3;
      c.paused = false;
    } else if (c.planIndex < c.plan.length - 1) {
      c.planIndex++;
      let p = c.plan[c.planIndex],
        oldView = c.view;
      c.exercise = p.exercise;
      c.sets = p.sets;
      c.target = p.target;
      c.view = p.view;
      c.set = 1;
      c.setCount = 0;
      c.cycleTick = 0;
      c.phase = 0;
      c.state = oldView !== p.view ? 'viewcheck' : c.mode === 'auto' && c.source === 'demo' ? 'matching' : 'active';
      c.matchLeft = 3;
      c.paused = false;
    } else {
      c.state = 'finished';
      c.paused = false
    }
    renderTraining()
  }

  function setComplete() {
    let c = current;
    c.groupOutcomes['set-' + c.planIndex + '-' + c.set] = 'completed';
    c.completedSets++;
    c.phase = 0;
    let last = c.set === c.sets && c.planIndex === c.plan.length - 1;
    if (last) {
      c.state = 'finished';
      return
    }
    if (c.mode === 'auto') {
      c.state = 'rest';
      c.restLeft = c.restSeconds;
      if (browserSession(c) && c.set === c.sets && c.planIndex < c.plan.length - 1) c.restLeft = Math.max(8, c.restLeft);
      if (!c.restLeft) nextStep()
    } else c.state = 'between'
  }

  function tick() {
    let c = current;
    if (!c || c.state === 'finished' || $('adviceDialog').open) return;
    c.elapsed++;
    if (c.paused) {
      c.pausedElapsed++;
      renderTraining();
      return
    }
    if (c.state === 'matching') {
      c.matchLeft--;
      if (c.matchLeft <= 0) {
        c.state = 'active';
        c.cycleTick = 0
      }
      renderTraining();
      return
    }
    if (c.state === 'uncertain' || c.state === 'between' || c.state === 'viewcheck') {
      renderTraining();
      return
    }
    if (c.state === 'rest') {
      c.restElapsed++;
      c.restLeft--;
      if (c.restLeft <= 0) nextStep();
      renderTraining();
      return
    }
    if (c.state !== 'active') return;
    c.activeSeconds++;
    if (c.source !== 'demo' || viewMode === 'camera') {
      renderTraining();
      return
    }
    c.cycleTick++;
    c.phase = c.cycleTick % 4 < 2 ? 0 : 1;
    if (c.cycleTick % 4 === 0 && c.setCount < c.target) {
      c.setCount++;
      let n = c.reps.length + 1,
        rep = makeRep(n, c.exercise, Math.max(0, (c.elapsed - 4) * 1000), c.view);
      rep.end_ms = c.elapsed * 1000;
      rep.set_id = 'set-' + c.planIndex + '-' + c.set;
      if (forcedQuality) {
        rep.quality = forcedQuality;
        rep.reason = forcedQuality === 'unknown' ? '观测不足' : '本检查范围通过';
        delete rep.error_id;
        if (forcedQuality === 'fail') attachRule(rep, forcedRule || simRule(c.exercise, n, c.view));
        forcedQuality = null;
        forcedRule = null
      }
      c.reps.push(rep);
      if (rep.quality === 'fail') {
        showCorrection(rep.exercise, ruleOf(rep, c.exercise))
      }
      if (settings.voice && rep.quality === 'fail') {
        if (browserVoiceText[rep.error_id]) browserSpeak(rep.error_id, true);
        else window.MoveSightVoice?.play(ruleOf(rep, c.exercise).cue)
      }
      if (c.setCount >= c.target) setComplete()
    }
    renderTraining()
  };

  function showCorrection(ex, rule = checks(ex)[0]) {
    lastAdviceRule = rule;
    $('correctionTitle').textContent = rule.name;
    $('correctionText').textContent = rule.cue;
    correctionUntil = Date.now() + 6500;
    $('correctionAlert').hidden = !settings.text;
  }

  function renderTraining() {
    let c = current;
    if (!c) return;
    $('recordingStatus').hidden = !c.recording?.enabled;
    $('recordingStatus').textContent = window.MoveSightRecordings.status(c);
    if (Date.now() > correctionUntil || !['active', 'rest', 'between'].includes(c.state) || c.paused) $('correctionAlert').hidden = true;
    let states = {
      viewcheck: '调整机位',
      matching: '正在匹配动作',
      active: '训练中',
      uncertain: '等待确认',
      rest: '组间休息',
      between: '本组完成',
      finished: '计划已完成'
    };
    let stage = c.paused ? '已暂停' : states[c.state];
    $('trainTitle').textContent = EX[c.exercise].name + '训练';
    $('trainClock').textContent = duration(c.elapsed);
    $('trainModeTag').textContent = c.source === 'self' ? '自主训练 · 手动记录' : (c.mode === 'auto' ? '自动匹配' : '手动选择') + ' · 模拟';
    $('setLabel').textContent = `第 ${c.set} 组 / ${c.sets} 组`;
    $('repCount').textContent = c.setCount;
    $('targetCount').textContent = '/ ' + c.target+(c.exercise==='forearmPlank'?' 秒':'');
    $('phaseLabel').textContent = c.paused ? '暂停' : c.state === 'active' ? (c.source === 'self' ? '自行控制节奏' : viewMode === 'camera' ? '模拟计数暂停' : (c.phase ? '下降 / 屈曲' : '上升 / 伸展')) : stage;
    $('phaseDetail').textContent = $('phaseLabel').textContent;
    $('progressFill').style.width = 100 * c.setCount / c.target + '%';
    $('totalRep').textContent = c.reps.length;
    if (!$('trainingFigure').firstChild) $('trainingFigure').innerHTML = poseSVG(c.exercise, 0);
    let last = c.reps.filter(x => x.set_id === 'set-' + c.planIndex + '-' + c.set).at(-1);
    $('qualityDetail').textContent = c.source === 'self' ? '未检测' : last ? qualityLabel(last.quality) : '待完成';
    let next = c.set < c.sets ? EX[c.exercise].name + ' · 第 ' + (c.set + 1) + ' 组' : c.plan[c.planIndex + 1] ? EX[c.plan[c.planIndex + 1].exercise].name : '训练报告';
    let totalGoal = c.plan.reduce((n, p) => n + p.sets * p.target, 0);
    const creditedTotal = credited(c.reps,c);
    $('sessionProgress').textContent = `${quantity(c.reps,c)}${c.exercise==='forearmPlank'&&c.state==='active'?' + 本组 '+c.setCount+' 秒':''} · ${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组`;
    $('sessionProgressFill').style.width = Math.min(100, 100 * creditedTotal / totalGoal) + '%';
    $('sessionNext').textContent = next;
    $('manualTakeover').hidden = c.mode !== 'auto' || c.state === 'finished';
    $('feedbackTitle').textContent = c.paused ? '已暂停' : c.state === 'viewcheck' ? '调整拍摄机位' : c.state === 'matching' ? '匹配 ' + EX[c.exercise].name : c.state === 'uncertain' ? '需要确认动作' : c.state === 'rest' ? '休息 ' + c.restLeft + ' 秒' : c.state === 'finished' ? '训练完成' : c.state === 'between' ? '本组完成' : c.source === 'self' ? '自主训练' : viewMode === 'camera' ? '摄像头预览' : last?.quality === 'fail' ? ruleOf(last, c.exercise).name : last?.quality === 'unknown' ? '无法判断' : '保持节奏';
    $('feedbackText').textContent = c.paused ? '继续后开始新的动作周期。' : c.state === 'viewcheck' ? '请调整至' + ({
      side: '侧面',
      front: '正面',
      oblique: '斜侧面'
    } [c.view]) + '并确认。' : c.state === 'matching' ? '模拟候选将在 ' + Math.max(0, c.matchLeft) + ' 秒内稳定；尚未计数。' : c.state === 'uncertain' ? '候选与计划不一致。当前不计数，请确认计划动作或手动继续。' : c.state === 'rest' ? '接下来：' + next : c.state === 'finished' ? '已达到本次计划，查看报告和逐次记录。' : c.state === 'between' ? '准备好后进入下一组。' : last?.quality === 'fail' ? ruleOf(last, c.exercise).cue : c.source === 'self' ? '按自己的节奏训练；完成一次后手动记录。' : viewMode === 'camera' ? '切换到示范或双画面继续模拟计数。' : last?.quality === 'unknown' ? '当前观测不足，不形成质量结论。' : '按自己的节奏完成动作。';
    document.querySelector('.feedback-box').hidden = !settings.text && c.state === 'active';
    $('liveState').textContent = stage;
    $('pauseBtn').textContent = c.paused ? '继续' : '暂停';
    $('pauseBtn').disabled = ['finished', 'uncertain', 'between', 'viewcheck'].includes(c.state);
    $('nextSet').textContent = c.state === 'rest' ? '跳过休息' : c.state === 'between' ? (c.set < c.sets ? '下一组' : '下一项') : '下一组';
    $('nextSet').disabled = c.state === 'finished';
    $('nextExercise').disabled = c.state === 'finished' || c.planIndex >= c.plan.length - 1;
    $('selfCounter').hidden = c.source !== 'self';
    $('manualRep').disabled = c.state !== 'active' || c.paused;
    document.querySelector('#page-training .stage-caption').hidden = true;
    $('demoError').disabled = c.source === 'self' || viewMode === 'camera';
    $('demoUnknown').disabled = c.source === 'self' || viewMode === 'camera';
    $('liveRepStrip').innerHTML = c.reps.filter(x => x.set_id === 'set-' + c.planIndex + '-' + c.set).map(x => `<span class="rep ${x.quality}">${x.completed_index}</span>`).join('');
    $('sessionJourney').innerHTML = c.plan.map((p, i) => `<div class="journey-step ${i===c.planIndex?'active':i<c.planIndex?'done':''}"><span class="j-index">${i<c.planIndex?(Array.from({length:p.sets},(_,j)=>c.groupOutcomes['set-'+i+'-'+(j+1)]).every(x=>x==='completed')?'✓':'—'):String(i+1).padStart(2,'0')}</span><div><b>${EX[p.exercise].name}</b><small>${i===c.planIndex?'第 '+c.set+' / '+p.sets+' 组':p.sets+' 组 × '+p.target+' 次 · '+({side:'侧面',front:'正面',oblique:'斜侧'}[p.view]||'侧面')}</small></div></div>`).join('') + `<div class="journey-step ${c.state==='finished'?'active':''}"><span class="j-index">↗</span><div><b>训练复盘</b><small>${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组</small></div></div>`;
    $('matchConsole').hidden = !['matching', 'uncertain', 'viewcheck'].includes(c.state);
    $('matchTitle').textContent = c.state === 'viewcheck' ? '机位切换' : c.state === 'uncertain' ? '候选冲突' : c.state === 'matching' ? '自动匹配' : '自动训练';
    $('matchText').textContent = c.state === 'viewcheck' ? '下一项需要不同拍摄视角，确认后继续。' : c.state === 'uncertain' ? '模拟候选：' + EX[c.exercise === 'squat' ? 'pushup' : 'squat'].name + '，计划为 ' + EX[c.exercise].name + '。' : c.state === 'matching' ? '模拟匹配：' + EX[c.exercise].name : '按当前计划继续训练。';
    $('matchActions').innerHTML = c.state === 'viewcheck' ? '<button class="btn primary" id="confirmView">机位已调整</button>' : c.state === 'uncertain' ? '<button class="btn primary" id="confirmMatch">确认计划动作</button><button class="btn outline" id="manualMatch">改为手动控制</button>' : c.state === 'matching' ? '<button class="btn outline" id="simulateConflict">模拟识别冲突</button>' : '';
    renderBrowserTraining(c);
    if (c.state === 'finished' && !c.finishedTimer) {
      c.finishedTimer = true;
      setTimeout(() => {
        if (current === c && c.state === 'finished') stop()
      }, browserSession(c) && settings.voice ? 3500 : 1800)
    }
  };
  async function stop() {
    if (!current || current.ending) return;
    const finishing = current;
    finishing.ending = true;
    finishing.paused = true;
    clearInterval(timer);
    $('stopBtn').disabled = true;
    $('stopBtn').textContent = '正在保存…';
    window.MoveSightVoice?.cancel();
    await window.MoveSightRecordings.finish(finishing);
    if (current !== finishing) return;
    if (current.setCount > 0) closeGroup(current);
    stopCamera();
    forcedQuality = null;
    $('correctionAlert').hidden = true;
    clearInterval(timer);
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    let rec = {
      ...current,
      seconds: Math.max(current.elapsed, Math.ceil((current.reps.at(-1)?.end_ms || 0) / 1000)),
      completion: current.state === 'finished' && current.completedSets === current.plan.reduce((n, p) => n + p.sets, 0) ? 'completed' : 'ended_early'
    };
    delete rec.pendingPrompt;
    delete rec.holdCheckpoint;
    delete rec.paused;
    delete rec.phase;
    delete rec.setCount;
    delete rec.finishedTimer;
    delete rec.ending;
    if(localEstimator&&rec.source==='browser'){
      for(const rep of rec.reps){
        try{rep.participation=await estimateParticipation(localEstimator,rec,rep,(id,s)=>media.blob(id,s))}
        catch{rep.participation=null}
      }
    }
    saved.unshift(rec);
    let persisted = save();
    try {
      await window.MoveSightRecordings.saveRecord(rec);
      persisted = true
    } catch {}
    activeRecord = rec;
    reportFilter = 'all';
    current = null;
    $('stopBtn').disabled = false;
    $('stopBtn').textContent = '结束训练';
    route('analysis');
    toast(persisted ? (rec.recording?.error ? '训练已保存，录像有异常' : '训练记录已保存') : '记录已生成；本机存储不可用')
  };

  function chooseRecord(id, go = 'analysis') {
    reportFilter = 'all';
    activeRecord = allRecords().find(x => x.id === id) || allRecords()[0];
    route(go)
  };

  function qualityLabel(q) {
    return {
      pass: '通过',
      fail: '未通过',
      unknown: '无法判断'
    } [q] || '待评估'
  };

  function renderAnalysis() {
    let rec = activeRecord || saved[0] || samples[0];
    activeRecord = rec;
    renderReportRecording(rec);
    let whole = stats(rec),
      ps = rec.plan || [{
        exercise: rec.exercise,
        sets: 1,
        target: rec.reps.length,
        view: 'side'
      }];
    if (reportFilter !== 'all' && !ps[+reportFilter]) reportFilter = 'all';
    let selected = reportFilter === 'all' ? null : +reportFilter,
      rows = rec.reps.map((r, i) => ({
        ...r,
        globalIndex: i
      })).filter(r => selected === null || r.set_id?.startsWith('set-' + selected + '-') || (!rec.plan && selected === 0)),
      s = stats({
        reps: rows
      });
    let label = selected === null ? '整场训练' : EX[ps[selected].exercise].name,
      score = s.rate === null ? '—' : s.rate + '%',
      cand = rows.filter(r => r.quality === 'fail').slice(0, 5);
    $('analysisSubtitle').textContent = `${rec.date} · ${planName(rec)} · ${rec.source==='sample'?'示例数据':rec.source==='self'?'自主训练 · 手动记录':rec.source==='browser'?'自动检测':'模拟记录'}`;
    $('reportTabs').innerHTML = '<button class="report-tab ' + (selected === null ? 'active' : '') + '" data-report="all">整场训练</button>' + ps.map((p, i) => `<button class="report-tab ${selected===i?'active':''}" data-report="${i}">${String(i+1).padStart(2,'0')} ${EX[p.exercise].name}</button>`).join('');
    let planRows = ps.map((p, i) => {
      let rs = rec.reps.filter(r => r.set_id?.startsWith('set-' + i + '-') || (!rec.plan && i === 0)),
        st = stats({
          reps: rs
        });
      return `<div class="report-sched-row"><span>${String(i+1).padStart(2,'0')}</span><strong>${EX[p.exercise].name} <span class="muted" style="font-weight:400;font-size:11px">${typeLabel(EX[p.exercise].type)}${p.weight>0?' · '+p.weight+'kg':''}</span></strong><span>${credited(rs,rec)}/${p.sets*p.target} ${p.exercise==="forearmPlank"?"秒":"次"}</span><span>${st.rate===null?'—':st.rate+'%'}</span><span class="sched-time">${rs.length?duration(rs[0].start_ms/1000)+'–'+duration(rs.at(-1).end_ms/1000):'—'}</span><button data-report="${i}">分析 ↗</button></div>`
    }).join('');
    let groups = [];
    for (let i = 0; i < ps.length; i++) {
      if (selected !== null && i !== selected) continue;
      for (let g = 1; g <= ps[i].sets; g++) {
        let rr = rows.filter(r => r.set_id === 'set-' + i + '-' + g || (!rec.plan && i === 0 && g === 1));
        if (rr.length) groups.push(`<div class="report-group"><div class="report-group-head"><b>${EX[ps[i].exercise].name} · 第 ${g} 组</b><span>${rr.length} 次 · ${duration(rr[0].start_ms/1000)}–${duration(rr.at(-1).end_ms/1000)}</span></div><div class="event-strip review-strip">${rr.map(r=>`<button class="rep ${r.quality}" data-replay="${r.globalIndex}" aria-label="第${r.completed_index}次 ${rec.count_policy&&r.credited?"已计入":qualityLabel(r.quality)}"><span>${String(r.completed_index).padStart(2,'0')}</span><small>${rec.count_policy&&r.credited?"已计入":qualityLabel(r.quality)}</small></button>`).join('')}</div></div>`)
      }
    }
    $('analysisContent').innerHTML = `<div class="result-board"><div class="result-main"><div class="result-top"><span>${label} · ${rec.completion==='ended_early'?'提前结束':'训练总结'}</span><span class="tag demo">${rec.source==='sample'?'示例':rec.source==='self'?'手动':rec.source==='browser'?'自动检测':'模拟'}</span></div><div class="result-number"><span class="vision-total">${quantity(rows,rec)}</span></div><div class="result-main-foot"><span>${rec.quality_count?"已计入 · "+s.n+" 次完整动作":"完成动作"}</span><span>${selected===null?'训练时长 '+duration(rec.seconds):ps[selected].sets+' 组 × '+ps[selected].target+(ps[selected].exercise==='forearmPlank'?' 秒':' 次')}</span></div></div><div class="result-quality"><h2>动作质量</h2><div class="result-rate">${score}</div><p>已判定通过率</p><div class="quality-bar"><span style="width:${s.n?s.p/s.n*100:0}%"></span><span style="width:${s.n?s.f/s.n*100:0}%"></span><span style="width:${s.n?s.u/s.n*100:0}%"></span></div><div class="legend"><span>通过 ${s.p}</span><span>未通过 ${s.f}</span><span>未知 ${s.u}</span></div><p class="small-print">通过 ÷（通过 + 未通过）；未知不计入分母。</p></div></div>${selected===null?`<div class="report-summary-meta"><span>${ps.length} 项动作</span><span>${ps.reduce((n,p)=>n+p.sets,0)} 组计划</span><span>${rec.completedSets??'—'} 组完成</span>${rec.groupOutcomes?`<span>${Object.values(rec.groupOutcomes).filter(x=>x==='partial').length} 组部分完成 · ${Object.values(rec.groupOutcomes).filter(x=>x==='skipped').length} 组跳过</span><span>${Math.max(0,ps.reduce((n,p)=>n+p.sets,0)-Object.keys(rec.groupOutcomes).length)} 组未开始</span>`:''}<span>${rec.activeSeconds!==undefined?'动作时间 '+duration(rec.activeSeconds):''}</span></div><h2>训练内容</h2><div class="report-schedule">${planRows}</div>`:`<div class="report-summary-meta"><span>${typeLabel(EX[ps[selected].exercise].type)}</span><span>机位：${({side:'侧面',front:'正面',oblique:'斜侧'})[ps[selected].view]}</span>${ps[selected].weight>0?'<span>训练重量 '+ps[selected].weight+' kg</span>':''}</div>`}${reportAdvice(rows,rec.exercise)}<div class="rep-section"><div class="section-head"><div><h2>${label} · 逐次动作</h2><p>按组查看动作结果，点击单次动作复盘。</p></div></div><div class="${selected===null?'report-overview-groups':''}">${groups.join('')||'<p class="muted">没有完成动作</p>'}</div></div><div class="review-board"><div class="review-lead"><div class="eyebrow">复盘重点</div><h2>${cand.length?'重点错误':'本次回顾'}</h2><p>${cand.length?esc(ruleOf(cand[0],rec.exercise).cue):'没有已确认的失败片段。'}</p></div><div class="review-list">${cand.map(r=>`<div class="list-row"><div><b>第 ${r.completed_index} 次 · ${EX[r.exercise||rec.exercise].name} · ${esc(r.reason)}</b><p>${duration(r.start_ms/1000)}–${duration(r.end_ms/1000)}</p></div><button class="text-link" data-replay="${r.globalIndex}">回放 ↗</button></div>`).join('')||'<div class="empty">没有可推荐的失败动作。</div>'}</div></div><p class="small-print report-disclosure">${rec.source==='self'?'手动记录可查看次数和时间。':rec.source==='browser'?'本机姿态估计与动作规则联合判断，只有通过质量检查的动作自动计入目标。':'模拟训练报告，非真实动作识别结果。'}</p>`
    mountReport($('analysisContent'),rec,rows,saved,selected);
  }

  function renderHistory() {
    let ex = $('filterExercise').value,
      source = $('filterSource').value,
      q = $('searchHistory').value.trim();
    let rows = allRecords().filter(r => (ex === 'all' || r.exercise === ex || r.plan?.some(p => p.exercise === ex)) && (source === 'all' || r.source === source) && (!q || `${r.date} ${planName(r)}`.includes(q)));
    $('historyRows').innerHTML = rows.length ? rows.map(r => {
      let s = stats(r);
      return `<tr><td>${esc(r.date)}</td><td><b>${planName(r)}</b></td><td>${r.quality_count?r.reps.filter(x=>x.credited===true||x.manual).length+' / '+s.n+' 次':s.n+' 次'}</td><td>${s.rate===null?'—':s.rate+'%'}</td><td><span class="tag demo">${r.source==='sample'?'示例':r.source==='self'?'手动':r.source==='browser'?'自动检测':'模拟'}</span></td><td>${recordingCell(r)}</td><td><button class="text-link" data-record="${esc(r.id)}">查看报告 →</button></td></tr>`
    }).join('') : '<tr><td colspan="7" class="empty">没有符合条件的训练记录。</td></tr>';
    renderVideoArchive(rows)
  };

  function renderReplay(preservePosition = false) {
    let r = activeRecord || allRecords()[0];
    activeRecord = r;
    prepareDesktopReplay(r);
    replayIndex = Math.max(0, Math.min(replayIndex, r.reps.length - 1));
    let rep = r.reps[replayIndex];
    if (!preservePosition) replayPos = rep ? rep.start_ms : 0;
    $('replaySubtitle').textContent = `${r.date} · ${planName(r)} · ${r.source==='sample'?'示例':r.source==='self'?'手动':r.source==='browser'?'自动检测':'模拟'}动作区间`;
    $('replayCount').textContent=quantity(r.reps,r);
    let groups = [...new Set(r.reps.map(x => x.set_id || 'legacy'))];
    let group = rep?.set_id || 'legacy';
    $('replayGroup').innerHTML = groups.map(g => {
      let x = r.reps.find(y => (y.set_id || 'legacy') === g),
        m = g.match(/^set-(\d+)-(\d+)$/);
      return `<option value="${esc(g)}" ${g===group?'selected':''}>${EX[x.exercise||r.exercise].name}${m?' · 第 '+m[2]+' 组':''}</option>`
    }).join('');
    $('replayGroup').disabled = !groups.length;
    let key = g => g === 'legacy' ? 'legacy' : g.split('-')[1],
      keys = [...new Set(groups.map(key))],
      cur = key(group);
    $('replayExercise').innerHTML = keys.map(k => {
      let x = r.reps.find(y => key(y.set_id || 'legacy') === k);
      return `<option value="${esc(k)}" ${k===cur?'selected':''}>${k==='legacy'?'':String(+k+1).padStart(2,'0')+' · '}${esc(EX[x.exercise||r.exercise].name)}</option>`
    }).join('');
    $('replayExercise').disabled = !keys.length;
    $('replayGroupButtons').innerHTML = groups.filter(g => key(g) === cur).map(g => `<button class="${g===group?'active':''}" data-group="${esc(g)}">第 ${g==='legacy'?1:g.split('-')[2]} 组</button>`).join('');
    $('replaySlider').max = Math.max(1, r.seconds * 1000, r.reps.at(-1)?.end_ms || 0, ...(r.recording?.segments || []).map(s => s.end_ms));
    $('replayDuration').textContent = duration(Number($('replaySlider').max) / 1000);
    $('replayRepStrip').innerHTML = r.reps.map((x, i) => (x.set_id || 'legacy') === group ? `<button class="rep ${x.quality} ${i===replayIndex?'selected':''}" data-replay="${i}">${i+1}</button>` : '').join('');
    $('replayDetail').innerHTML = rep ? `<span class="tag ${rep.quality==='pass'?'good':rep.quality==='fail'?'bad':'unknown'}">${qualityLabel(rep.quality)}</span><h3>第 ${rep.completed_index} 次 · ${EX[rep.exercise||r.exercise].name} · ${esc(rep.reason)}</h3><p>${duration(rep.start_ms/1000)} — ${duration(rep.end_ms/1000)}</p><p style="margin-top:10px">${rep.quality==='fail'?esc(ruleOf(rep,r.exercise).cue):rep.quality==='unknown'?'观测不足，不能形成可靠结论。':'本检查范围内未发现对应错误。'}</p>${rep.quality==='fail'?'<p class="advice-source">观测依据：'+esc(ruleOf(rep,r.exercise).basis)+'</p>':''}` : '<h3>无动作片段</h3><p>本次训练没有已完成动作。</p>';
    if(rep?.participation?.regions?.length){
      const label=document.createElement('p');
      label.textContent='模型估计的可能参与部位 · '+rep.participation.regions.map(r=>r.region).join('、');
      $('replayDetail').append(label);
    }
    if(rep?.evidence)$('replayDetail').insertAdjacentHTML('beforeend',evidenceText(rep.evidence));
    if(Number.isFinite(rep?.evidence?.issueMs)){
      const jump=document.createElement('button');
      jump.textContent='定位偏差 · '+(rep.evidence.issueMs/1000).toFixed(2)+' 秒';
      jump.className='btn outline small';
      jump.onclick=()=>{
        stopReplay();replayPos=rep.evidence.issueMs;
        if(rep.trace?.length)replayView='compare';
        updateDesktopReplay();
      };
      $('replayDetail').append(jump);
    }
    $('prevRep').disabled = replayIndex <= 0;
    $('nextRep').disabled = replayIndex >= r.reps.length - 1;
    if (!replayTimer) $('playReplay').textContent = r.source === 'browser' ? '播放实测骨架' : '播放示意';
    $('replayCaption').textContent = r.source === 'browser' ? (rep?.trace?.length ? '实测骨架' : '手动记录') : '动作示意';
    $('playReplay').disabled = !rep && !r.recording?.segments?.length;
    updateReplay()
  };

  function updateReplay() {
    updateDesktopReplay()
  };

  function stopReplay() {
    clearInterval(replayTimer);
    replayTimer = null;
    $('playReplay').textContent = '播放';
    $('recordedVideo').pause()
  };

  function renderLibrary() {
    let x = EX[libExercise];
    $('libraryTitle').textContent = x.name + ' · ' + x.en;
    $('libraryType').textContent = x.category+' · '+typeLabel(x.type);
    $('visionStages').innerHTML='<b>'+esc(x.desc)+'</b><div>'+x.phases.map(t=>'<span>'+esc(t)+'</span>').join(' → ')+'</div>';
    $('libraryTips').innerHTML = x.tips.map(t => `<li><span class="dot"></span>${esc(t)}</li>`).join('');
    $('libraryView').textContent = x.view;
    $('libraryLogicIntro').textContent='主练部位与动作幅度以本动作的教学要领为准。';

    $('libraryLogicList').innerHTML = checks(libExercise).filter(r => r.id!=='squat_knee' && !(libExercise==='forearmPlank'&&r.id.endsWith('_depth'))).map(r => `<li><b>${esc(r.name)}</b>${esc(r.cue)}</li>`).join('');
    $('libraryLogicNote').textContent = '按所选动作评估。阈值为工程预设，关节遮挡时暂停判断。'
  };
  document.addEventListener('click', e => {
    let b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.route) {
      let r = b.dataset.route;
      if (r === 'prepare' && current) r = 'training';
      route(r)
    }
    if (b.dataset.exercise) {
      selected = b.dataset.exercise;
      mode = 'manual';
      plan = [{
        exercise: selected,
        sets: 3,
        target: 10,
        view: EX[selected].camera
      }];
      route('prepare')
    }
    if (b.dataset.select) {
      selected = b.dataset.select;
      renderChoices()
    }
    if (b.dataset.lib) {
      libExercise = b.dataset.lib;
      renderLibrary();
      $('exerciseDetail').scrollIntoView({
        behavior: 'smooth',
        block: 'start'
      })
    }
    if (b.dataset.record) {
      chooseRecord(b.dataset.record)
    }
    if (b.dataset.videoRecord) {
      openVideoRecord(b.dataset.videoRecord)
    }
    if (b.dataset.downloadRecord) {
      const r = allRecords().find(x => x.id === b.dataset.downloadRecord);
      if (r) void exportRecording(r)
    }
    if (b.dataset.replay !== undefined) {
      stopReplay();
      $('replayWhole').checked = false;
      replayIndex = Number(b.dataset.replay);
      if (lastRoute === 'replay') {
        let y = window.scrollY;
        renderReplay();
        window.scrollTo({
          top: y,
          behavior: 'instant'
        })
      } else {
        route('replay')
      }
    }
    if (b.dataset.setting) {
      let k = b.dataset.setting;
      settings[k] = !settings[k];
      b.classList.toggle('on', settings[k]);
      b.setAttribute('aria-checked', String(settings[k]));
      try {
        localStorage.setItem('movesight-settings', JSON.stringify(settings))
      } catch {};
      toast('偏好已更新')
    }
  });
  $('themeToggle').onclick = () => {
    settings.theme = settings.theme === 'light' ? 'dark' : 'light';
    applyTheme();
    saveSettings();
    if (lastRoute === 'replay') updateReplay();
    if (lastRoute === 'training') renderTraining()
  };
  $('modeAuto').onclick = () => setMode('auto');
  $('modeManual').onclick = () => setMode('manual');
  $('addExercise').onclick = () => {
    if (plan.length < 12) {
      plan.push({
        exercise: plan.at(-1).exercise === 'squat' ? 'pushup' : 'squat',
        sets: 2,
        target: 6,
        view: 'side'
      });
      renderChoices()
    }
  };
  $('planRows').addEventListener('input', e => {
    let k = e.target.dataset.plan;
    if (k) {
      let p = plan[+e.target.dataset.i];
      p[k] = ['exercise', 'view'].includes(k) ? e.target.value : e.target.valueAsNumber;
      if (k === 'exercise') {
        p.view=EX[p.exercise].camera;
        delete p.weight;
        if (mode === 'manual') selected = p.exercise;
        renderChoices()
      } else {
        if(k==='view'&&+e.target.dataset.i===0){$('view').value=p.view;updateViewAdvice()}
        updatePlanTotal();
      }
    }
  });
  $('prepText').onchange = () => {
    settings.text = $('prepText').checked;
    saveSettings()
  };
  $('prepVoice').onchange = () => {
    settings.voice = $('prepVoice').checked;
    saveSettings()
  };
  $('planRows').addEventListener('click', e => {
    let b = e.target.closest('button');
    if (!b) return;
    let i = +b.dataset.i;
    if (b.dataset.step) {
      let k = b.dataset.key,
        p = plan[i];
      p[k] = Math.max(1, Math.min(k === 'sets' ? 10 : 50, (Number(p[k]) || 1) + Number(b.dataset.step)));
      renderChoices();
      return
    }
    if (b.dataset.move) {
      let j = i + Number(b.dataset.move);
      if (j >= 0 && j < plan.length) {
        [plan[i], plan[j]] = [plan[j], plan[i]];
        renderChoices()
      }
      return
    }
    if (b.dataset.remove !== undefined && plan.length > 1) {
      plan.splice(+b.dataset.remove, 1);
      renderChoices()
    }
  });
  $('view').onchange = ()=>{
    if(plan[0])plan[0].view=$('view').value;
    const first=$('planRows').querySelector('[data-plan=view]');
    if(first)first.value=$('view').value;
    updateViewAdvice();
  };
  $('matchActions').onclick = e => {
    if (!current) return;
    let id = e.target.id;
    if (id === 'confirmView' && current.state === 'viewcheck') {
      current.state = current.mode === 'auto' && current.source === 'demo' ? 'matching' : 'active';
      current.matchLeft = 3;
      current.cycleTick = 0
    } else if (id === 'simulateConflict' && current.state === 'matching') {
      current.state = 'uncertain'
    } else if (id === 'confirmMatch' && current.state === 'uncertain') {
      current.state = 'active';
      current.cycleTick = 0
    } else if (id === 'manualMatch' && current.state === 'uncertain') {
      current.mode = 'manual';
      current.state = 'active';
      current.cycleTick = 0
    }
    renderTraining()
  };
  $('manualTakeover').onclick = () => {
    let c = current;
    if (!c || c.state === 'finished') return;
    c.mode = 'manual';
    if (c.state === 'rest') {
      c.state = 'between';
      c.paused = false
    } else if (['matching', 'uncertain'].includes(c.state)) {
      c.state = 'active';
      c.cycleTick = 0;
      c.paused = false
    }
    renderTraining()
  };
  $('cameraBtn').onclick = () => camera();
  $('sessionInput').onchange = updateInputHint;
  $('startDemo').onclick = start;
  $('pauseBtn').onclick = () => {
    if (!current) return;
    current.paused = !current.paused;
    resetBrowserPose(stream ? 'loading' : 'camera');
    if (current.paused && current.state === 'active') {
      window.MoveSightVoice?.cancel();
      forcedQuality = null;
      correctionUntil = 0;
      $('correctionAlert').hidden = true;
      current.cycleTick = 0;
      current.phase = 0
    }
    renderTraining()
  };

  function closeGroup(c) {
    let k = 'set-' + c.planIndex + '-' + c.set;
    if (!c.groupOutcomes[k]) c.groupOutcomes[k] = c.setCount ? 'partial' : 'skipped'
  }

  function manualAdvance(exercise = false) {
    let c = current;
    if (!c || c.state === 'finished' || exercise && c.planIndex >= c.plan.length - 1) return;
    let remaining = exercise ? c.sets - c.set : 0,
      partial = c.setCount < c.target && !c.groupOutcomes['set-' + c.planIndex + '-' + c.set];
    if ((partial || remaining) && !confirm((partial ? '本组尚未达到目标，已完成 ' + c.setCount + ' 次将保留。' : '') + (remaining ? ' 将跳过本动作剩余 ' + remaining + ' 组。' : '') + ' 确认继续？')) return;
    closeGroup(c);
    if (exercise) {
      for (let g = c.set + 1; g <= c.sets; g++) c.groupOutcomes['set-' + c.planIndex + '-' + g] = 'skipped';
      c.set = c.sets
    }
    nextStep();
    if (c.state === 'finished') stop()
  }
  $('nextSet').onclick = () => manualAdvance();
  $('nextExercise').onclick = () => manualAdvance(true);
  $('stopBtn').onclick = () => {
    if (current && current.state !== 'finished' && !confirm('结束本次训练？已记录次数会保留，未完成组不会计为完成。')) return;
    stop()
  };
  $('manualRep').onclick = () => {
    let c = current;
    if (!c || !browserSession(c) || effectiveCount(c) !== 'manual' || c.state !== 'active' || c.paused || c.setCount >= c.target) return;
    let end = Math.max((c.lastManualEnd || 0) + 1, Math.round(performance.now() - c.sessionStart)),
      start = c.lastManualEnd ?? Math.max(0, end - 1);
    let r = {
      exercise: c.exercise,
      rep_id: 'rep-' + (c.reps.length + 1),
      attempt_index: c.reps.length + 1,
      completed_index: c.reps.length + 1,
      state: 'completed',
      quality: 'unknown',
      reason: '手动记录，未检测质量',
      manual: true,
      start_ms: start,
      end_ms: end,
      set_id: 'set-' + c.planIndex + '-' + c.set,
      view: c.view
    };
    c.lastManualEnd = end;
    c.reps.push(r);
    c.setCount++;
    const done = c.setCount >= c.target;
    if (done) setComplete();
    browserSpeak(done ? (c.state === 'finished' ? 'session_complete' : 'group_complete') : 'complete');
    renderTraining()
  };
  document.querySelectorAll('[data-view-mode]').forEach(b => b.onclick = () => setView(b.dataset.viewMode));
  $('trainCamera').onclick = () => camera();
  $('selfOpen').onclick = () => camera();
  $('trainDevice').onchange = () => camera($('trainDevice').value, true);
  $('demoSpeed').onchange = () => {
    demoSpeed = +$('demoSpeed').value;
    $('demoTiming').textContent = '示范：动作 ' + (2 / demoSpeed).toFixed(1) + ' 秒 · 返回 ' + (2 / demoSpeed).toFixed(1) + ' 秒'
  };
  $('demoPlay').onclick = () => {
    demoPlaying = !demoPlaying;
    $('demoPlay').textContent = demoPlaying ? '暂停示范' : '播放示范'
  };
  $('filterSource').add(new Option('手动记录', 'self'));
  $('filterSource').add(new Option('自动检测', 'browser'));
  $('filterExercise').innerHTML = '<option value="all">全部动作</option>' + Object.entries(EX).map(([k, v]) => `<option value="${k}">${v.name}</option>`).join('');
  $('filterExercise').onchange = renderHistory;
  $('filterSource').onchange = renderHistory;
  $('searchHistory').oninput = renderHistory;
  $('prevRep').onclick = () => {
    stopReplay();
    replayIndex--;
    renderReplay()
  };
  $('nextRep').onclick = () => {
    stopReplay();
    replayIndex++;
    renderReplay()
  };
  $('replayExercise').onchange = () => {
    let k = $('replayExercise').value,
      i = activeRecord.reps.findIndex(x => (x.set_id ? x.set_id.split('-')[1] : 'legacy') === k);
    if (i >= 0) {
      stopReplay();
      replayIndex = i;
      renderReplay()
    }
  };
  $('replayGroupButtons').onclick = e => {
    let g = e.target.closest('[data-group]')?.dataset.group;
    if (g) {
      $('replayGroup').value = g;
      $('replayGroup').onchange()
    }
  };
  $('replayGroup').onchange = () => {
    stopReplay();
    let i = activeRecord?.reps.findIndex(x => (x.set_id || 'legacy') === $('replayGroup').value);
    if (i >= 0) {
      replayIndex = i;
      renderReplay()
    }
  };
  $('replaySlider').oninput = () => {
    stopReplay();
    let t = Number($('replaySlider').value),
      i = activeRecord?.reps.findIndex(x => t >= x.start_ms && t < x.end_ms);
    if (i >= 0 && i !== replayIndex) {
      replayIndex = i;
      renderReplay()
    }
    replayPos = t;
    updateReplay()
  };
  $('playReplay').onclick = playDesktopReplay;
  $('libraryStart').onclick = () => {
    selected = libExercise;
    mode = 'manual';
    plan = [{
      exercise: selected,
      sets: 3,
      target: 10,
      view: EX[selected].camera
    }];
    route('prepare')
  };
  $('clearData').onclick = () => {
    if (current) {
      toast('请先结束训练');
      return
    }
    if (confirm('永久清除本机训练记录及训练视频？')) {
      void window.MoveSightRecordings.clear().then(() => {
        saved = [];
        activeRecord = null;
        save();
        toast('本地记录及视频已清除')
      }).catch(() => toast('清除失败，请重试'))
    }
  };
  window.addEventListener('hashchange', () => route(location.hash.slice(1)));
  window.addEventListener('beforeunload', e => {
    if (current?.recording?.enabled && !current.ending) {
      e.preventDefault();
      e.returnValue = false;
      return
    }
    stopCamera()
  });
  document.querySelectorAll('[data-setting]').forEach(b => {
    b.classList.toggle('on', settings[b.dataset.setting]);
    b.setAttribute('aria-checked', String(settings[b.dataset.setting]))
  });
  $('importPlan').onclick = () => {
    if ($('planImport').value) loadPlan($('planImport').value);
    else toast('请选择一个训练计划')
  };
  $('saveCurrentPlan').onclick = savePlanFromPrepare;
  $('calPrev').onclick = () => {
    calMonth = new Date(calMonth.getFullYear(), calMonth.getMonth() - 1, 1);
    renderCalendar()
  };
  $('calNext').onclick = () => {
    calMonth = new Date(calMonth.getFullYear(), calMonth.getMonth() + 1, 1);
    renderCalendar()
  };
  $('calToday').onclick = () => {
    calMonth = new Date();
    calSelected = new Date();
    if (!schedEdit) $('scheduleInputDate').value = dateKey(calSelected);
    renderCalendar()
  };
  ['once', 'weekly', 'template'].forEach(k => $('kind' + k[0].toUpperCase() + k.slice(1)).onclick = () => {
    schedKind = k;
    renderSched()
  });
  $('scheduleAdd').onclick = () => {
    if (schedPlan.length < 12) {
      schedPlan.push({
        exercise: 'pushup',
        sets: 3,
        target: 10,
        view: 'side'
      });
      renderSched()
    }
  };
  $('scheduleNew').onclick = newSched;
  $('scheduleSave').onclick = saveSched;
  $('scheduleRows').addEventListener('input', e => {
    let k = e.target.dataset.sched;
    if (k) {
      let p = schedPlan[+e.target.dataset.i];
      p[k] = ['sets', 'target', 'weight'].includes(k) ? e.target.valueAsNumber : e.target.value;
      if (k === 'exercise') {
        p.view=EX[p.exercise].camera;
        delete p.weight;
        renderSched()
      }
    }
  });
  $('librarySearch').oninput = renderLibraryCards;
  document.addEventListener('click', e => {
    let b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.cal) {
      calSelected = new Date(b.dataset.cal + 'T00:00:00');
      calMonth = new Date(calSelected);
      if (!schedEdit) $('scheduleInputDate').value = dateKey(calSelected);
      renderCalendar()
    }
    if (b.dataset.weekday !== undefined) {
      let d = +b.dataset.weekday;
      schedDays = schedDays.includes(d) ? schedDays.filter(x => x !== d) : [...schedDays, d];
      renderSched()
    }
    if (b.dataset.schedremove !== undefined && schedPlan.length > 1) {
      schedPlan.splice(+b.dataset.schedremove, 1);
      renderSched()
    }
    if (b.dataset.loadplan) loadPlan(b.dataset.loadplan);
    if (b.dataset.editplan) editSched(b.dataset.editplan);
    if (b.dataset.deleteplan && confirm('删除此训练计划？')) {
      planStore = planStore.filter(x => x.id !== b.dataset.deleteplan);
      persistPlans();
      if (schedEdit === b.dataset.deleteplan) newSched();
      renderCalendar()
    }
    if (b.dataset.libfilter) {
      libFilter = b.dataset.libfilter;
      document.querySelectorAll('[data-libfilter]').forEach(x => x.classList.toggle('active', x === b));
      renderLibraryCards()
    }
    if (b.dataset.lib) renderLibraryCards();
    if (b.dataset.report !== undefined) {
      reportFilter = b.dataset.report;
      renderAnalysis()
    }
  });

  function openAdvice(selectMode = false) {
    let ex = current?.exercise || plan[0].exercise,
      view = current?.view || 'side';
    $('adviceTitle').textContent = EX[ex].name + ' · 纠错与调整';
    $('adviceHint').textContent = selectMode ? '选择一项模拟错误，下一次完整动作将记录该问题。' : browserSession(current) ? '浏览器检测适用于深蹲和俯卧撑。侧面更便于观察幅度。' : '本页显示各项观察依据和调整建议。';
    $('adviceBody').innerHTML = checks(ex).map(r => adviceHTML(r) + (selectMode ? `<button class="btn outline small" data-demo-rule="${r.id}" ${r.views.includes(view)?'':'disabled'}>${r.views.includes(view)?'模拟此错误':'当前机位不适用'}</button>` : '')).join('');
    $('adviceDialog').showModal()
  };
  $('demoError').onclick = () => {
    if (!current || current.state !== 'active' || current.paused) {
      toast('请在训练进行时体验纠错');
      return
    }
    openAdvice(true)
  };
  $('adviceBody').onclick = e => {
    let id = e.target.closest('[data-demo-rule]')?.dataset.demoRule;
    if (!id || !current || current.state !== 'active' || current.paused) return;
    forcedRule = checks(current.exercise).find(r => r.id === id);
    if (!forcedRule) return;
    forcedQuality = 'fail';
    showCorrection(current.exercise, forcedRule);
    $('adviceDialog').close();
    toast('下一次完整动作将记录此模拟错误')
  };
  $('adviceClose').onclick = () => $('adviceDialog').close();
  $('demoUnknown').onclick = () => {
    if (!current || current.state !== 'active' || current.paused) {
      toast('请在训练进行时体验');
      return
    }
    forcedQuality = 'unknown';
    forcedRule = null;
    $('correctionAlert').hidden = true;
    toast('下一次完整动作将记录为无法判断')
  };
  $('dismissCorrection').onclick = () => {
    $('correctionAlert').hidden = true;
    correctionUntil = 0
  };
  $('trainingAdvice').onclick = () => openAdvice(false);

  function setSettingsTab(tab) {
    document.querySelectorAll('.settings-tab').forEach(b => {
      let on = b.dataset.settingsTab === tab;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', String(on))
    });
    document.querySelectorAll('.settings-section').forEach(s => s.classList.toggle('active', s.id === 'settings-' + tab + '-panel'))
  }
  document.querySelectorAll('[data-settings-tab]').forEach(b => b.onclick = () => setSettingsTab(b.dataset.settingsTab));
  document.querySelectorAll('[data-open-settingstab]').forEach(b => b.onclick = () => {
    route('settings');
    setSettingsTab(b.dataset.openSettingstab)
  });

  function photoUnavailable() {
    $('heroPhoto').classList.add('failed');
    document.getElementById('coverCredit').textContent = '封面示意'
  }
  $('heroPhoto').addEventListener('error', photoUnavailable);
  if ($('heroPhoto').complete && !$('heroPhoto').naturalWidth) photoUnavailable();
  const originalCover = $('heroPhoto').src;
  try {
    let savedCover = localStorage.getItem('movesight-cover');
    if (savedCover) {
      $('heroPhoto').src = savedCover;
      $('coverCredit').textContent = '个人封面';
      $('heroPhoto').alt = '个人训练照片'
    }
  } catch {};
  $('coverFile').onchange = () => {
    let f = $('coverFile').files[0];
    if (!f) return;
    if (!f.type.startsWith('image/') || f.size > 10 * 1024 * 1024) {
      toast('请选择不超过 10MB 的图片');
      return
    }
    let reader = new FileReader();
    reader.onload = () => {
      let im = new Image();
      im.onload = () => {
        let cv = document.createElement('canvas'),
          scale = Math.min(1, 1600 / Math.max(im.width, im.height));
        cv.width = Math.round(im.width * scale);
        cv.height = Math.round(im.height * scale);
        cv.getContext('2d').drawImage(im, 0, 0, cv.width, cv.height);
        let data = cv.toDataURL('image/jpeg', .85);
        $('heroPhoto').src = data;
        $('heroPhoto').alt = '个人训练照片';
        $('coverCredit').textContent = '个人封面';
        try {
          localStorage.setItem('movesight-cover', data);
          toast('封面已保存')
        } catch {
          toast('封面已更换，本次页面有效')
        }
      };
      im.onerror = () => toast('无法读取该图片');
      im.src = reader.result
    };
    reader.readAsDataURL(f)
  };
  heroPlaying = false;
  $('heroMotion').hidden = true;
  document.querySelector('.hero-image').hidden = false;
  newSched();
  refreshImport();
  applyTheme();
  setSettingsTab('prefs');
  exerciseCards('homeExercises');
  libraryCounts();
  exerciseCards('libraryExercises', true); // Integration surface: keep D's prototype flow, bind only real sessions to Python.
  const browserExercises = new Set(Object.keys(EX));
  const browserIssues = {
    camera: ['等待摄像头', '开启摄像头后，机器会从绿色关节开始分析动作。'],
    loading: ['加载姿态模型', '请让肩、髋、膝和脚保持在画面内。'],
    unavailable: ['姿态引擎启动失败', '摄像头画面仍可使用。请重新开启摄像头重试。'],
    person: ['未检测到人体', '请退后几步，让全身进入镜头并增加光线。'],
    framing: ['调整拍摄角度', '请让全身入镜，避免遮挡关键关节。'],
    backup_side: ['兼容模式需要侧面机位', '请将训练机位设为侧面，或用手动计数。'],
    side: ['请调整侧面机位', '切换侧面或斜侧面后继续自动检测。'],
    borderline: ['幅度接近目标', '本次保留为临界结果，暂不计入达标次数；可人工确认。'],
    start: ['等待起始姿势', '先回到当前动作的起始姿势，再缓慢开始。'],
    ready: ['可以开始', '保持全身入镜，完整做完动作并回到起始姿势。'],
    moving: ['正在检测动作', '控制幅度和速度，完成后回到起始位置。'],
    complete: ['已记录一次', '可以开始下一次动作。'],
  };
  let browserCoach = null,
    browserContext = '',
    browserPhase = '等待摄像头';
  let browserCue = 'camera',
    browserCueSince = 0,
    browserLastVoice = -Infinity,
    browserSpokenCue = null,
    browserLastRender = 0;

  function browserSession(c) {
    return c?.source === 'browser' || c?.source === 'self'
  }

  function effectiveCount(c) {
    return c.recordMode === 'auto' && browserExercises.has(c.exercise) ? 'auto' : 'manual'
  }

  function resetBrowserPose(cue) {
    if(current?.exercise==='forearmPlank'&&browserCoach?.exercise==='forearmPlank'){
      current.holdCheckpoint={ms:browserCoach.holdMs,start:browserCoach.holdStart,frames:browserCoach.holdFrames};
    }
    browserCoach = null;
    browserContext = '';
    browserCue = cue;
    browserCueSince = performance.now();
    browserSpokenCue = null;
    browserLastRender = 0;
    browserPhase = browserIssues[cue]?.[0] || '等待关键点';
  }

  const browserVoiceText = {
    coordination:'请放慢节奏，保持关节同步运动。',
    borderline: '本次动作幅度接近目标，暂未计入达标次数。',
    voice_test: '动见语音试听。请让全身完整入镜。',
    training_start: '训练开始。请让全身保持在镜头内。',
    person: '请让全身进入镜头。',
    framing: '请调整机位，让全身和关节清晰入镜。',
    side: '请调整到侧面机位。',
    start: '请返回起始姿势，再开始动作。',
    squat_depth: '请在舒适范围内增加下蹲幅度。',
    squat_knee: '请保持足底稳定，让膝盖沿脚尖方向移动。',
    pushup_depth: '请在舒适范围内增加屈肘幅度。',
    squat_tempo: '请减慢下降速度，平稳起身。',
    pushup_tempo: '请放慢下降，控制节奏。',
    pushup_alignment: '请收紧核心，让肩、髋和脚踝保持相对直线。',
    complete: '已记录一次。',
    improved_depth: '这次动作幅度已经改善，请保持当前节奏。',
    improved_form: '这个问题已经改善，继续保持。',
    group_complete: '本组完成。',
    session_complete: '训练完成。现在可以查看训练报告。',
  };
  Object.assign(browserVoiceText, {
    "lunge_depth": "保持前脚稳定，在舒适范围内控制后撤和下降。",
    "lunge_balance": "保持躯干稳定，适当缩小步幅。",
    "bridge_depth": "在舒适范围内平稳抬髋，不要过度伸展腰部。",
    "bridge_stability": "保持肩部稳定，控制抬髋。",
    "deadbug_depth": "缓慢伸展对侧手脚，保持可控范围。",
    "deadbug_stability": "减小伸展幅度，保持躯干稳定。",
    "calf_depth": "保持前脚掌稳定，在舒适范围内抬起脚跟。",
    "calf_balance": "放慢节奏，必要时扶稳。",
    "curl_depth": "控制屈肘幅度，缓慢还原。",
    "curl_swing": "适当减轻重量，让上臂保持稳定。",
    "press_depth": "在舒适范围内平稳推举，不强行锁肘。",
    "press_lean": "保持躯干稳定，适当减轻重量。",
    "row_depth": "保持躯干稳定，缓慢拉回手臂。",
    "row_swing": "适当减轻重量，减少躯干借力。",
    "goblet_depth": "在舒适范围内增加下蹲幅度，必要时减轻重量。",
    "deadlift_depth": "选择适合的重量，在舒适范围内控制髋部运动。",
    "deadlift_knee": "核对所选硬拉方式，保持可控的髋膝协调。",
    "barbellSquat_depth": "在安全可控范围内下蹲，必要时减轻重量。"
  });

  Object.values(CHECKS).flat().forEach(r=>browserVoiceText[r.id]??=r.cue);
  function browserSpeak(cue, force = false, done, record) {
    const voice = window.MoveSightVoice;
    if (!voice || !browserVoiceText[cue] || (!force && (!settings.voice || voice.busy))) return;
    const trigger=performance.now();
    if(record)record.prompt={cue,trigger_ms:Math.round(trigger-current.sessionStart),status:'queued'};
    voice.play(browserVoiceText[cue], {
      start(){if(record){record.prompt.start_ms=Math.round(performance.now()-trigger);record.prompt.status='playing'}},
      end(status){if(record)record.prompt.status=status;done?.(status)}
    }, 'browser_' + cue);
  }

  function browserFrame({
    points,
    world,
    aspect,
    at,
    status,
    video,
    engine,frameStart
  }) {
    const c = current;
    if (!browserSession(c) || lastRoute !== 'training' || video?.id !== 'trainVideo' ||
      c.paused || c.state !== 'active' || $('adviceDialog').open || document.hidden ||
      effectiveCount(c) !== 'auto' || c.setCount >= c.target) return;
    const context = [c.id, c.planIndex, c.set, c.exercise, c.view, engine].join(':');
    if (context !== browserContext) {
      if(browserCoach&&c.exercise==='forearmPlank')c.holdCheckpoint={ms:browserCoach.holdMs,start:browserCoach.holdStart,frames:browserCoach.holdFrames};
      browserCoach = null;
      // A new set or exercise starts the cross-repetition tracking over.
      c.tracker = null;
      browserContext = context;
    }
    let state;
    if (status === 'loading' || status === 'unavailable') state = {
      phase: browserIssues[status][0],
      cue: status
    };
    else if (engine === 'movenet' && ['calf','singleCalf','seatedCalf','wristCurl','wristExtension'].includes(c.exercise)) state = {
      phase: '需要主模型的手足关键点，可切换手动记录',
      cue: 'framing'
    };
    else if (!window.MoveSightPoseCoach) return;
    else {
      if (!browserCoach){
        browserCoach=new window.MoveSightPoseCoach(c.exercise,c.view,engine,c.target,window.MoveSightPoseOptions||{});
        if(c.exercise==='forearmPlank'&&c.holdCheckpoint){
          browserCoach.holdMs=c.holdCheckpoint.ms;
          browserCoach.holdFrames=c.holdCheckpoint.frames;
          browserCoach.holdStart=c.holdCheckpoint.start;
        }
      }
      state = browserCoach.update({
        points,
        world,
        aspect,
        video,at: at - c.sessionStart
      });
    }
    if(Number.isFinite(state.hold))c.setCount=Math.min(c.target-1,Math.floor(state.hold/1000));
    if(state.low && (c.lowConfidence?.length||0)<4000){
      (c.lowConfidence??=[]).push({at:Math.round(at-c.sessionStart),exercise:c.exercise,set_id:'set-'+c.planIndex+'-'+c.set,off:'丢点',on:state.flow||'丢点',truth:''});
    }
    browserPhase = state.phase;
    if (state.cue !== browserCue) {
      browserCue = state.cue;
      browserCueSince = at;
      browserSpokenCue = null;
    }
    if(['person','framing','side','loading','camera'].includes(state.cue)){
      $('correctionAlert').hidden=true;
    }else if(!state.rep&&settings.text&&Date.now()<correctionUntil)$('correctionAlert').hidden=false;
    if (state.rep) {
      const result = state.rep,
        n = c.reps.length + 1;
      const record = {
        exercise: c.exercise,
        rep_id: 'rep-' + n,
        attempt_index: n,
        completed_index: n,
        state: 'completed',
        quality: result.quality,
        amplitude: result.amplitude,
        credited: result.quality === 'pass',seconds:result.seconds,engine,
        evidence: result.evidence,
        reason: result.amplitude === 'unknown' ? '幅度临界 · 暂不计入' : result.quality === 'pass' ? '完整周期 · 幅度达标' : '完整周期 · 存在质量问题',
        start_ms: Math.round(result.start),
        end_ms: Math.round(result.end),
        set_id: 'set-' + c.planIndex + '-' + c.set,
        view: c.view,
        trace: result.frames,
        manual: false
      };
      c.lastManualEnd = record.end_ms;
      c.reps.push(record);
      // Follow one issue across repetitions: a fixed one is acknowledged, a repeated one gets a specific tip.
      const followUp=(c.tracker??=new CorrectionTracker()).review(result);
      if(followUp)record.correction={kind:followUp.kind,issue:followUp.issue??followUp.cue,run:followUp.run};
      if(record.credited)c.setCount+=result.seconds?c.target-c.setCount:1;
      const tick=frameStart??performance.now();
      requestAnimationFrame(()=>requestAnimationFrame(()=>record.display_ms=Math.max(0,Math.round(performance.now()-tick))));
      if(!result.error&&!result.warning&&result.quality==='pass'){
        correctionUntil=0;$('correctionAlert').hidden=true;
      }
      if(c.pendingPrompt&&c.pendingPrompt.startAt>=record.start_ms&&c.pendingPrompt.cue===result.error){
        record.prompt=c.pendingPrompt;
      }
      delete c.pendingPrompt;
      if(result.warning){
        record.warning=result.warning;record.guidance=ruleFor(c.exercise,result.warning).cue;
        showCorrection(c.exercise,ruleFor(c.exercise,result.warning));
      }
      if (result.error) {
        const rule = ruleFor(c.exercise, result.error);
        attachRule(record, rule);
        showCorrection(c.exercise, rule);
      }
      const groupDone = c.setCount >= c.target;
      const sessionDone = groupDone && c.set === c.sets && c.planIndex === c.plan.length - 1;
      if (groupDone) setComplete();
      const repeated=followUp?.kind==='repeat'?ruleForTip(followUp.cue):null;
      if(repeated){
        record.reason=repeated.name;record.guidance=repeated.cue;
        showCorrection(c.exercise,repeated);
      } else if(followUp?.kind==='improved'&&!result.error&&!result.warning){
        correctionUntil=0;$('correctionAlert').hidden=true;
      }
      if (settings.voice) {
        // A repeated issue is spoken as its specific tip, not as the single-repetition cue again.
        const cue = repeated?followUp.cue:followUp?.kind==='improved'&&!result.error&&!result.warning?
          (/_depth$/.test(followUp.issue)?'improved_depth':'improved_form'):
          result.error || result.warning || (result.amplitude==='unknown'?'borderline':null);
        if(cue && (c.lastCue!==cue||at-c.lastCueAt>=3000)){
          c.lastCue=cue;c.lastCueAt=at;
          browserSpeak(cue,true,null,record);
        } else if(groupDone&&!cue&&!window.MoveSightVoice?.busy)browserSpeak(sessionDone?'session_complete':'group_complete',true);
      }
      browserLastRender = 0;
    } else if (state.incomplete) {
      if(state.cue!=='framing')showCorrection(c.exercise,ruleFor(c.exercise,state.cue));
      browserSpeak(state.cue);
      browserLastRender = 0;
    } else if(!browserIssues[state.cue] && browserVoiceText[state.cue] && at-browserCueSince>=320 && (c.lastCue!==state.cue||at-c.lastCueAt>4500)){
      c.lastCue=state.cue;c.lastCueAt=at;
      showCorrection(c.exercise,ruleFor(c.exercise,state.cue));
      if(settings.voice){
        const holder={};browserSpeak(state.cue,true,null,holder);
        c.pendingPrompt=holder.prompt;
        if(holder.prompt)holder.prompt.startAt=Math.round(at-c.sessionStart);
      }
    } else if (['person', 'framing', 'side', 'start'].includes(state.cue) &&
      browserSpokenCue !== state.cue && at - browserCueSince >= 800 && at - browserLastVoice >= 6000 && settings.voice && !window.MoveSightVoice?.busy) {
      browserSpeak(state.cue);
      browserSpokenCue = state.cue;
      browserLastVoice = at;
    }
    if (state.rep || at - browserLastRender >= 125) {
      browserLastRender = at;
      renderTraining();
    }
  }

  function renderBrowserTraining(c) {
    const enabled = browserSession(c);
    $('manualRep').textContent=c.exercise==='forearmPlank'?'记录一秒':'记录一次';
    $('browserTrainOptions').hidden = !enabled;
    $('demoError').hidden = c.source !== 'demo';
    $('demoUnknown').hidden = c.source !== 'demo';
    if (!enabled) return;
    const manual = effectiveCount(c) === 'manual';
    $('confirmAmplitude').hidden = manual || c.paused || c.state !== 'active' || !c.reps.some(r => r.set_id === 'set-' + c.planIndex + '-' + c.set && r.quality === 'unknown' && !r.credited);
    $('changeSide').hidden = manual || c.view !== 'front' || ['curl', 'press'].includes(c.exercise);
    $('manualTakeover').hidden = true;
    $('trainCountMode').value = manual ? 'manual' : 'auto';
    $('trainCountMode').options[0].disabled = !browserExercises.has(c.exercise);
    $('advanceMode').value = c.mode;
    $('trainText').checked = settings.text;
    $('trainVoice').checked = settings.voice;
    $('selfCounter').hidden = !manual;
    $('trainModeTag').textContent = (manual ? '手动计数' : '实时检测') + ' · ' + (c.mode === 'auto' ? '自动推进' : '手动推进');
    $('trainModeTag').className = manual ? 'tag demo' : 'tag good';

    const last = c.reps.filter(r => r.set_id === 'set-' + c.planIndex + '-' + c.set).at(-1);
    $('qualityDetail').textContent = last?.manual ? '手动记录' : last ? qualityLabel(last.quality) : manual ? '待记录' : '待检测';
    if (c.paused || c.state !== 'active') return;
    const correction = Date.now() < correctionUntil ? lastAdviceRule : null;
    let [title, message] = manual
      ?
      ['手动计数', '完成一次后点「记录一次」。'] :
      browserIssues[browserCue] || ['动作调整', ruleFor(c.exercise, browserCue).cue];
    if (correction && !['person','camera','framing','side','loading'].includes(browserCue)) {
      title = correction.name;
      message = correction.cue;
    }
    if(!manual&&c.exercise==='forearmPlank'&&browserCue==='moving'){
      title='有效支撑计时';message='保持稳定支撑，姿势偏离或关节丢失时暂停计时。';
    }
    const phase = manual ? '等待手动记录' : browserPhase;
    $('phaseLabel').textContent = phase;
    $('phaseDetail').textContent = phase;
    $('liveState').textContent = phase;
    $('feedbackTitle').textContent = title;
    $('feedbackText').textContent = message;
  }

  const replayLinks = [
    [11, 12],
    [11, 13],
    [13, 15],
    [12, 14],
    [14, 16],
    [11, 23],
    [12, 24],
    [23, 24],
    [23, 25],
    [25, 27],
    [27, 29],
    [29, 31],
    [24, 26],
    [26, 28],
    [28, 30],
    [30, 32],
    [0, 7],
    [0, 8]
  ];

  function browserReplay(rep, at) {
    if (!rep?.trace?.length) return '<p class="small-print" style="padding:24px">这次是手动计数，无实测骨架回放。</p>';
    if (at < rep.start_ms || at > rep.end_ms) return '<p class="small-print" style="padding:24px">此时间点没有动作片段。</p>';
    const [, ratio, data] = rep.trace.reduce((best, item) => Math.abs(item[0] - at) < Math.abs(best[0] - at) ? item : best);
    const width = 240 * ratio / 1000;
    const points = Array.from({
      length: 33
    }, (_, i) => {
      const x = data.charCodeAt(i * 2) - 256,
        y = data.charCodeAt(i * 2 + 1) - 256;
      return x >= 0 && x <= 127 && y >= 0 && y <= 127 ? [x * width / 127, y * 240 / 127] : null;
    });
    const lines = replayLinks.filter(([i, j]) => points[i] && points[j]).map(([i, j]) =>
      '<path d="M' + points[i].join(' ') + ' L' + points[j].join(' ') + '"/>').join('');
    const joints = points.filter(Boolean).map(([x, y]) => '<circle cx="' + x + '" cy="' + y + '" r="2.7"/>').join('');
    return '<svg class="observed-replay" role="img" aria-label="本次动作实测骨架" viewBox="0 0 ' + width + ' 240"><g fill="none" stroke="#baff39" stroke-width="2" stroke-linecap="round">' + lines + '</g><g fill="#d8ff86">' + joints + '</g></svg>';
  }
  $('mirrorView').onchange = () => mirror($('mirrorView').checked);
  $('prepMirror').onchange = () => mirror($('prepMirror').checked);
  $('prepFacing').onchange = () => void changeFacing($('prepFacing').value);
  $('trainFacing').onchange = () => void changeFacing($('trainFacing').value);
  $('confirmAmplitude').onclick = () => {
    const c = current;
    if (!c || c.paused || c.state !== 'active' || effectiveCount(c) !== 'auto') return;
    const r = c.reps.filter(r => r.set_id === 'set-' + c.planIndex + '-' + c.set && r.quality === 'unknown' && !r.credited).at(-1);
    if (!r || !confirm('确认将最近一次临界动作计入训练目标？算法原始判定仍保留。')) return;
    r.credited = true;r.confirmed=true;
    r.manual_confirmation = true;
    c.setCount++;
    if (c.setCount >= c.target) setComplete();
    renderTraining()
  };
  $('changeSide').onclick = () => {
    if (!current) return;
    current.view = 'side';
    current.plan[current.planIndex].view = 'side';
    resetBrowserPose('start');
    renderTraining();
    toast('请从身体侧面拍摄')
  };
  $('trainCountMode').onchange = () => {
    if (!browserSession(current)) return;
    current.recordMode = $('trainCountMode').value;
    if (current.recordMode === 'auto') {
      current.source = 'browser';
      current.quality_count = true;
      current.count_policy = 'quality';
    }
    correctionUntil = 0;
    $('correctionAlert').hidden = true;
    resetBrowserPose(stream ? 'loading' : 'camera');
    renderTraining();
    if (current.recordMode === 'auto' && !stream) void camera();
  };
  $('advanceMode').onchange = () => {
    const c = current;
    if (!browserSession(c)) return;
    c.mode = $('advanceMode').value;
    if (c.mode === 'manual' && c.state === 'rest') c.state = 'between';
    else if (c.mode === 'auto' && c.state === 'between') {
      c.state = 'rest';
      c.restLeft = c.restSeconds;
      if (!c.restLeft) nextStep();
    }
    renderTraining();
  };
  $('trainText').onchange = () => {
    settings.text = $('trainText').checked;
    saveSettings();
    renderTraining()
  };
  $('trainVoice').onchange = () => {
    settings.voice = $('trainVoice').checked;
    saveSettings();
    if (settings.voice) browserSpeak('voice_test', true);
    else window.MoveSightVoice?.cancel();
  };
  $('browserVoiceTest').onclick = () => {
    $('browserVoiceStatus').textContent = '正在试听…';
    browserSpeak('voice_test', true, status => {
      $('browserVoiceStatus').textContent = status === 'completed' ? '试听已完成。' : status === 'cancelled' ? '试听已停止。' : '未能播放，请检查浏览器的声音权限。';
    });
  };
  window.addEventListener('movesight:pose', event => {
    window.MoveSightRecordings.pose(current, event.detail);
    browserFrame(event.detail)
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      resetBrowserPose(stream ? 'loading' : 'camera');
      if (browserSession(current)) window.MoveSightVoice?.cancel()
    }
  });
  syncCamera();

  if (window.MoveSightBridge) {
    const bridge = window.MoveSightBridge;
    const legacy = {
      renderTraining,
      renderAnalysis,
      renderHistory,
      renderReplay,
      updateReplay,
      stopReplay,
      route,
      stop,
      qualityLabel,
      renderChoices,
      updateHome,
      chooseRecord,
      syncCamera
    };
    const ui = {
      get current() {
        return current
      },
      get activeRecord() {
        return activeRecord
      },
      get plan() {
        return plan
      },
      get mode() {
        return mode
      },
      get lastRoute() {
        return lastRoute
      },
      get replayIndex() {
        return replayIndex
      },
      get replayPos() {
        return replayPos
      },
      get reportFilter() {
        return reportFilter
      },
      setReplayPos(t) {
        replayPos = t
      },
      duration,
      toast,
      allRecords,
      deletedRecord() {
        activeRecord = null;
        try {
          sessionStorage.removeItem('movesight-live-report')
        } catch {};
        route('history')
      },
      route(r) {
        route(r)
      },
      stopCamera() {
        stopCamera()
      },
      renderTraining() {
        renderTraining()
      },
      get cameraFacing() {
        return settings.facing
      },
      begin(c) {
        clearInterval(timer);
        timer = null;
        stopCamera();
        current = c;
        setView('both');
        route('training')
      },
      finish(rec) {
        clearInterval(timer);
        timer = null;
        current = null;
        activeRecord = rec;
        reportFilter = 'all';
        try {
          sessionStorage.setItem('movesight-live-report', rec.id)
        } catch {};
        route('analysis')
      },
      recordsChanged() {
        let preferred;
        try {
          preferred = sessionStorage.getItem('movesight-live-report')
        } catch {}
        const found = (window.MoveSightLiveRecords || []).find(r => r.id === (activeRecord?.source === 'live' ? activeRecord.id : preferred));
        if (found) activeRecord = found;
        if (lastRoute === 'history') renderHistory();
        if (lastRoute === 'home') updateHome();
        if (lastRoute === 'analysis') renderAnalysis();
        if (lastRoute === 'replay') renderReplay();
      }
    };
    renderTraining = function() {
      legacy.renderTraining();
      bridge.afterTraining()
    };
    renderAnalysis = function() {
      legacy.renderAnalysis();
      bridge.afterAnalysis()
    };
    renderHistory = function() {
      legacy.renderHistory();
      bridge.afterHistory()
    };
    updateHome = function() {
      legacy.updateHome();
      bridge.afterHome()
    };
    renderReplay = function() {
      legacy.renderReplay();
      bridge.afterReplay()
    };
    updateReplay = function() {
      if (activeRecord?.source === 'live') {
        bridge.updateReplay()
      } else legacy.updateReplay()
    };
    stopReplay = function() {
      legacy.stopReplay();
      if (activeRecord?.source === 'live') bridge.resetReplay()
    };
    stop = function() {
      if (current?.source === 'live') return bridge.end();
      return legacy.stop()
    };
    route = function(r, opts) {
      bridge.onRoute(lastRoute, r);
      return legacy.route(r, opts)
    };
    renderChoices = function() {
      legacy.renderChoices();
      bridge.modeChanged()
    };
    syncCamera = function() {
      legacy.syncCamera();
      bridge.afterTraining()
    };
    chooseRecord = function(id, go) {
      let rec = allRecords().find(x => x.id === id);
      try {
        if (rec?.source === 'live') sessionStorage.setItem('movesight-live-report', id);
        else sessionStorage.removeItem('movesight-live-report')
      } catch {};
      legacy.chooseRecord(id, go)
    };
    qualityLabel = function(q) {
      let r = current?.source === 'live' ? current : !current && ['analysis', 'replay'].includes(lastRoute) && activeRecord?.source === 'live' ? activeRecord : null;
      return r ? bridge.quality(q, r.experimental) : legacy.qualityLabel(q)
    };
    bridge.attach(ui);
  }
  // Desktop archive and synchronized review. Reference is an illustration, not captured evidence.
  let reviewRequest = 0,
    replayView = 'skeleton',
    replayRecordId = null,
    reviewPoses = [],
    reviewGeneration = 0,
    reviewSegment = null,
    reviewURL = null,
    reviewLoading = false,
    reviewPlaybackAt = 0,
    reviewPlaybackFrom = 0,
    reviewMirror = false;
  const media = window.MoveSightRecordings;
  const segmentsOf = r => r?.recording?.segments || [];
  const formatVideoSize = n => n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB';

  function recordingCell(r) {
    const segs = segmentsOf(r);
    return segs.length ? `<button class="text-link" data-video-record="${esc(r.id)}">回看录像 ↗</button>` : r.recording?.error ? '保存异常' : '<span class="muted">未录像</span>'
  }

  function renderVideoArchive(rows) {
    const videos = rows.filter(r => segmentsOf(r).length);
    $('videoArchiveCount').textContent = videos.reduce((n, r) => n + segmentsOf(r).length, 0) + ' 段';
    $('videoArchiveRows').innerHTML = videos.length ? videos.map(r => {
      const segs = segmentsOf(r),
        seconds = segs.reduce((n, s) => n + (s.end_ms - s.start_ms) / 1000, 0);
      return `<div class="video-archive-row"><div class="video-archive-icon" aria-hidden="true">▷</div><div class="video-archive-meta"><strong>${esc(planName(r))}</strong><span>${esc(r.date)} · ${duration(seconds)} · ${segs.length} 段 · ${formatVideoSize(segs.reduce((n,s)=>n+s.bytes,0))}</span></div><button class="btn outline small" data-video-record="${esc(r.id)}">回看</button><button class="btn outline small" data-download-record="${esc(r.id)}">保存视频</button></div>`
    }).join('') : '<div class="video-empty">还没有训练视频。开始训练前开启「保存训练视频」，结束后即可在这里回看。</div>';
  }

  function renderReportRecording(r) {
    const el = $('reportRecording'),
      has = segmentsOf(r).length,
      trace = r.reps.some(x => x.trace?.length);
    el.hidden = !has && !trace && !r.recording?.enabled;
    if (el.hidden) return;
    el.innerHTML = `<div><h3>训练影像与动作复盘</h3><p>${has?'本机录像已保存 · '+has+' 段'+(r.recording?.error?'（部分保存）':''):trace?'实测骨架可回看':r.recording?.error?'录像未保存成功':'本次未录到画面'}</p></div><div class="record-actions">${has||trace?`<button class="btn primary small" data-video-record="${esc(r.id)}">打开回放 ↗</button>`:''}${has?`<button class="btn outline small" data-download-record="${esc(r.id)}">保存视频</button>`:''}</div>`;
  }
  async function exportRecording(r) {
    const segs = segmentsOf(r);
    if (!segs.length) return;
    try {
      if (segs.length === 1) await media.download(r, segs[0]);
      else {
        const dlg = $('exportVideoDialog'),
          rows = $('exportVideoRows');
        rows.replaceChildren();
        segs.forEach((s, i) => {
          const b = document.createElement('button');
          b.className = 'btn outline';
          b.textContent = '片段 ' + (i + 1) + ' · ' + duration(s.start_ms / 1000) + '–' + duration(s.end_ms / 1000);
          b.onclick = () => {
            dlg.close();
            void media.download(r, s).catch(e => toast(e.message || '保存失败'))
          };
          rows.append(b)
        });
        dlg.showModal();
      }
    } catch (e) {
      toast(e.message || '视频保存失败')
    }
  }

  function openVideoRecord(id) {
    const r = allRecords().find(x => x.id === id);
    if (!r) return;
    stopReplay();
    releaseDesktopReplay();
    activeRecord = r;
    replayIndex = 0;
    replayView = segmentsOf(r).length ? 'compare' : 'skeleton';
    route('replay');
    $('replayWhole').checked = true;
    replayPos = segmentsOf(r)[0]?.start_ms || 0;
    updateReplay();
  }

  function releaseVideo() {
    reviewRequest++;
    const v = $('recordedVideo');
    v.pause();
    v.removeAttribute('src');
    v.load();
    v.hidden = true;
    $('recordedVideoEmpty').hidden = false;
    if (reviewURL) URL.revokeObjectURL(reviewURL);
    reviewURL = null;
    reviewSegment = null;
    reviewLoading = false;
  }

  function releaseDesktopReplay() {
    reviewGeneration++;
    releaseVideo();
    replayRecordId = null;
    reviewPoses = [];
  }

  function prepareDesktopReplay(r) {
    if (replayRecordId === r.id) return;
    releaseDesktopReplay();
    replayRecordId = r.id;
    reviewMirror = settings.mirror;
    $('replayMirror').checked = reviewMirror;
    $('replayWhole').checked = !r.reps.length;
    const has = segmentsOf(r).length;
    if (!has && ['video', 'compare'].includes(replayView)) replayView = 'skeleton';
    if (r.source === 'sample' || r.source === 'demo') replayView = 'reference';
    else if (replayView === 'reference') replayView = has ? 'compare' : 'skeleton';
    const gen = reviewGeneration;
    if (has) void media.poses(r.id).then(frames => {
      if (gen === reviewGeneration) {
        reviewPoses = frames;
        updateReplay()
      }
    }).catch(() => {});
  }

  function closestPose(frames, t) {
    let lo = 0,
      hi = frames.length;
    while (lo < hi) {
      const m = (lo + hi) >> 1;
      if (frames[m][0] < t) lo = m + 1;
      else hi = m;
    }
    const x = [frames[lo], frames[lo - 1]].filter(Boolean).sort((a, b) => Math.abs(a[0] - t) - Math.abs(b[0] - t))[0];
    return x && Math.abs(x[0] - t) <= 300 ? x : null;
  }

  function actualSkeleton(r, rep, t) {
    const s = closestPose(reviewPoses, t) || closestPose(rep?.trace || [], t);
    if (!s) return '<div class="replay-empty">此时刻无实测骨架</div>';
    return browserReplay({
      start_ms: s[0] - 300,
      end_ms: s[0] + 300,
      trace: [s]
    }, t);
  }

  function activeSegment(r, t) {
    return segmentsOf(r).find(s => t >= s.start_ms && t <= s.end_ms);
  }

  function syncRecordedVideo(r, t, visible) {
    const v = $('recordedVideo'),
      empty = $('recordedVideoEmpty'),
      s = visible ? activeSegment(r, t) : null;
    if (!s) {
      if (reviewSegment !== null) releaseVideo();
      empty.textContent = segmentsOf(r).length ? '本时段没有录像' : '本次没有保存录像';
      return;
    }
    if (reviewSegment !== s.number) {
      releaseVideo();
      reviewSegment = s.number;
      reviewLoading = true;
      const gen = reviewGeneration,
        request = reviewRequest;
      empty.textContent = '正在读取本机录像…';
      void media.blob(r.id, s).then(blob => {
        if (gen !== reviewGeneration || request !== reviewRequest || reviewSegment !== s.number) return;
        reviewURL = URL.createObjectURL(blob);
        v.src = reviewURL;
        v.load();
      }).catch(e => {
        if (gen === reviewGeneration && request === reviewRequest && reviewSegment === s.number) {
          reviewLoading = false;
          empty.textContent = e.message;
        }
      });
    }
    if (!reviewURL || v.readyState < 1) return;
    reviewLoading = false;
    v.hidden = false;
    empty.hidden = true;
    v.style.transform = reviewMirror ? 'scaleX(-1)' : 'none';
    let offset = Math.max(0, (t - s.start_ms) / 1000);
    if (Number.isFinite(v.duration)) offset = Math.min(offset, Math.max(0, v.duration - .02));
    if (Math.abs(v.currentTime - offset) > (replayTimer ? 0.4 : .035)) {
      try {
        v.currentTime = offset
      } catch {}
    }
    if (replayTimer && v.paused && !v.ended) v.play().catch(() => {});
    else if (!replayTimer && !v.paused) v.pause();
  }
  $('recordedVideo').addEventListener('loadedmetadata', () => {
    if (lastRoute === 'replay' && activeRecord) {
      const s = activeSegment(activeRecord, replayPos);
      if (s && reviewSegment === s.number) {
        const v = $('recordedVideo');
        try {
          v.currentTime = Math.max(0, (replayPos - s.start_ms) / 1000)
        } catch {}
        updateReplay();
      }
    }
  });
  $('recordedVideo').addEventListener('error', () => {
    if (!reviewURL) return;
    reviewLoading = false;
    $('recordedVideo').hidden = true;
    $('recordedVideoEmpty').hidden = false;
    $('recordedVideoEmpty').textContent = '录像无法解码，请尝试保存到文件。';
  });

  function updateDesktopReplay() {
    const r = activeRecord || allRecords()[0];
    if (!r) return;
    if ($('replayWhole').checked) {
      const index = r.reps.findIndex(x => replayPos >= x.start_ms && replayPos < x.end_ms);
      if (index >= 0 && index !== replayIndex) {
        replayIndex = index;
        renderReplay(true);
        return;
      }
    }
    const has = segmentsOf(r).length > 0,
      rep = r.reps.find(x => replayPos >= x.start_ms && replayPos <= x.end_ms) || null,
      selected = r.reps[replayIndex];
    $('replaySlider').value = replayPos;
    $('replayTime').textContent = duration(replayPos / 1000) + ' / ' + duration(Number($('replaySlider').max) / 1000);
    for (const b of document.querySelectorAll('[data-replay-view]')) {
      const on = b.dataset.replayView === replayView;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', String(on));
      b.disabled = (b.dataset.replayView === 'video' && !has) || (b.dataset.replayView === 'compare' && !has && !r.reps.some(x => x.trace?.length));
    }
    const videoMode = replayView === 'video' || replayView === 'compare' && has,
      skeletonMode = replayView === 'skeleton' || replayView === 'compare',
      referenceMode = replayView === 'reference' || replayView === 'compare';
    $('desktopReplayStage').dataset.replayMode = replayView;
    $('desktopReplayStage').dataset.panes = String([videoMode, skeletonMode, referenceMode].filter(Boolean).length);
    $('replayVideoPane').hidden = !videoMode;
    $('replaySkeletonPane').hidden = !skeletonMode;
    $('replayReferencePane').hidden = !referenceMode;
    $('replayCaption').textContent = ({
      video: '本机录像',
      skeleton: '实测骨架',
      reference: '参考动作',
      compare: '同步对比'
    })[replayView];
    $('replayFigure').style.transform = reviewMirror ? 'scaleX(-1)' : 'none';
    if (skeletonMode) $('replayFigure').innerHTML = actualSkeleton(r, rep, replayPos);
    const pivot=rep?.evidence?.turnMs??(rep?(rep.start_ms+rep.end_ms)/2:0);
    const phase=!rep?0:replayPos<=pivot ? .5*(replayPos-rep.start_ms)/Math.max(1,pivot-rep.start_ms):
      .5+.5*(replayPos-pivot)/Math.max(1,rep.end_ms-pivot);
    if (referenceMode) $('replayReference').innerHTML = poseSVG(rep?.exercise || selected?.exercise || r.exercise, phase < .5 ? phase * 2 : 2 - phase * 2);
    syncRecordedVideo(r, replayPos, videoMode);
    $('downloadReplay').hidden = !has;
    $('replayMediaStatus').textContent = has ? (activeSegment(r, replayPos) ? '本机录像' : '此时段无录像') : '';
    const playable = $('replayWhole').checked ? Number($('replaySlider').max) > 0 && (has || r.reps.length > 0) : !!selected;
    $('playReplay').disabled = !playable;
    if (!replayTimer) $('playReplay').textContent = '播放';
  }

  function playDesktopReplay() {
    if (replayTimer) {
      stopReplay();
      return
    }
    const r = activeRecord,
      rep = r?.reps[replayIndex],
      whole = $('replayWhole').checked;
    if (!r || !whole && !rep) return;
    const start = whole ? 0 : rep.start_ms,
      end = whole ? Number($('replaySlider').max) : rep.end_ms;
    if (replayPos < start || replayPos >= end) replayPos = start;
    reviewPlaybackAt = performance.now();
    reviewPlaybackFrom = replayPos;
    $('playReplay').textContent = '暂停';
    replayTimer = setInterval(() => {
      if (reviewLoading && ['video', 'compare'].includes(replayView)) {
        reviewPlaybackAt = performance.now();
        reviewPlaybackFrom = replayPos;
        return;
      }
      replayPos = Math.min(end, Math.round(reviewPlaybackFrom + performance.now() - reviewPlaybackAt));
      if (replayPos >= end) stopReplay();
      updateReplay()
    }, 100);
    updateReplay();
  }
  for (const b of document.querySelectorAll('[data-replay-view]')) b.onclick = () => {
    replayView = b.dataset.replayView;
    updateReplay()
  };
  $('replayWhole').onchange = () => {
    stopReplay();
    if (!$('replayWhole').checked && activeRecord?.reps[replayIndex]) replayPos = activeRecord.reps[replayIndex].start_ms;
    updateReplay()
  };
  $('replayMirror').onchange = () => {
    reviewMirror = $('replayMirror').checked;
    updateReplay()
  };
  $('downloadReplay').onclick = () => {
    if (activeRecord) void exportRecording(activeRecord)
  };
  $('exportVideoClose').onclick = () => $('exportVideoDialog').close();
  $('prepRecording').checked = !!settings.recording;
  $('prepRecording').onchange = () => {
    settings.recording = $('prepRecording').checked;
    saveSettings()
  };
  // IndexedDB is the durable copy of records, including large sessions that exceed localStorage.
  void media.records().then(rows => {
    const known = new Set(saved.map(r => r.id));
    for (const r of rows)
      if (!known.has(r.id)) saved.push(r);
    saved.sort((a,b)=>Number(String(b.id).split('-').at(-1))-Number(String(a.id).split('-').at(-1)));
    if (lastRoute === 'history') renderHistory();
    if (lastRoute === 'home') updateHome()
  }).catch(() => {});

  route(location.hash.slice(1) || 'home')
})();
