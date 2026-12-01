
(()=>{'use strict';const $=id=>document.getElementById(id);const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const EX={squat:{name:'深蹲',en:'SQUAT',desc:'下肢力量 · 髋膝控制',tips:['双脚稳定支撑，保持自然站距。','髋膝协调下蹲，平稳回到站立。','根据自身活动范围控制深度，不强行追求幅度。'],view:'侧面优先观察髋、膝、踝及躯干；正面可以帮助观察左右对称。',error:'深度不足',cue:'放慢下蹲，保持稳定后再起身。'},pushup:{name:'俯卧撑',en:'PUSH-UP',desc:'上肢力量 · 核心稳定',tips:['双手稳定支撑，身体保持自然直线。','屈肘降低身体，再平稳推起。','避免腰部明显下塌，按自身能力控制动作范围。'],view:'侧面优先观察肩、髋、踝排列及肘部幅度；其他视角适用的检查项另行验证。',error:'身体排列偏离',cue:'保持肩、髋、踝的相对直线，缓慢控制动作。'}};Object.assign(EX,{
 lunge:{name:'反向弓步',en:'REVERSE LUNGE',desc:'下肢力量 · 单侧稳定',type:'bodyweight',tips:['后撤一步，保持前脚稳定。','屈髋屈膝下降，平稳回到站立。','左右交替，保持躯干稳定。'],view:'侧面观察髋膝幅度；正面观察左右稳定。',error:'前膝轨迹偏离',cue:'缩小步幅，保持前膝与脚尖方向一致。'},
 bridge:{name:'臀桥',en:'GLUTE BRIDGE',desc:'臀部 · 髋部伸展',type:'bodyweight',tips:['仰卧屈膝，双脚踩稳。','收紧臀部抬起髋部。','缓慢下降，不用腰部过度代偿。'],view:'侧面观察肩、髋、膝排列。',error:'腰部过度伸展',cue:'收紧核心，抬髋至自然直线即可。'},
 deadbug:{name:'死虫式',en:'DEAD BUG',desc:'核心 · 对侧控制',type:'bodyweight',tips:['仰卧，髋膝保持自然弯曲。','交替伸展对侧手脚。','控制幅度，避免腰部明显离地。'],view:'侧面观察躯干与肢体控制。',error:'躯干失稳',cue:'减小伸展幅度，保持躯干稳定。'},
 calf:{name:'站姿提踵',en:'CALF RAISE',desc:'小腿力量 · 平衡',type:'bodyweight',tips:['双脚稳定站立。','缓慢抬起脚跟，保持平衡。','控制下降，必要时扶稳。'],view:'侧面观察踝关节活动幅度。',error:'下降过快',cue:'放慢下降速度，保持足部稳定。'},
 curl:{name:'哑铃弯举',en:'DUMBBELL CURL',desc:'肱二头肌 · 肘部控制',type:'dumbbell',tips:['选择能够稳定控制的重量。','肘部靠近身体，缓慢屈肘。','控制还原，避免摆动借力。'],view:'侧面观察肘部与躯干运动。',error:'躯干借力摆动',cue:'减轻重量，保持肘部稳定，慢慢弯举。'},
 press:{name:'哑铃肩推',en:'DUMBBELL PRESS',desc:'肩部力量 · 核心稳定',type:'dumbbell',tips:['选择轻量哑铃，保持稳定站姿。','平稳向上推举，不强行锁肘。','控制下降，保持躯干稳定。'],view:'正面观察对称；侧面观察躯干。',error:'腰部代偿',cue:'收紧核心，适当降低重量和推举幅度。'},
 row:{name:'哑铃划船',en:'DUMBBELL ROW',desc:'背部力量 · 肩胛控制',type:'dumbbell',tips:['保持稳定支撑和中立背部。','肘部沿身体向后拉。','控制还原，避免扭转躯干。'],view:'侧面或斜侧面观察背部和肘部。',error:'躯干旋转',cue:'固定躯干，减轻重量，缓慢拉回。'},
 goblet:{name:'高脚杯深蹲',en:'GOBLET SQUAT',desc:'下肢力量 · 负重控制',type:'dumbbell',tips:['双手稳定持哑铃于胸前。','保持足底支撑，控制下蹲。','在可控范围内平稳起身。'],view:'侧面观察深度与躯干；正面观察膝盖轨迹。',error:'躯干前倾过大',cue:'减少负重，保持胸部自然打开。'},
 deadlift:{name:'杠铃硬拉',en:'BARBELL DEADLIFT',desc:'后链力量 · 髋铰链',type:'barbell',tips:['先掌握髋铰链并选择适当重量。','杠铃贴近身体，保持背部稳定。','平稳起身和还原，必要时由教练指导。'],view:'侧面观察髋、肩和杠铃路径。',error:'杠铃远离身体',cue:'降低重量，让杠铃靠近身体并保持稳定。'},
 barbellSquat:{name:'杠铃深蹲',en:'BARBELL SQUAT',desc:'下肢力量 · 负重稳定',type:'barbell',tips:['使用安全架并选择合适重量。','保持稳定站姿，控制髋膝运动。','在安全范围内完成下蹲与起身。'],view:'侧面观察动作幅度，正面观察左右稳定。',error:'躯干稳定不足',cue:'减轻重量，先保持稳定的动作轨迹。'}
});EX.squat.type='bodyweight';EX.pushup.type='bodyweight';
Object.assign(EX, {
  "armCircle": {
    "name": "手臂绕环",
    "en": "ARM CIRCLES",
    "desc": "肩部 · 上肢活动",
    "type": "warmup",
    "tips": [
      "自然站立，双臂向两侧打开",
      "从小圈开始，逐步扩大幅度"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "highKnee": {
    "name": "原地高抬腿",
    "en": "HIGH KNEES",
    "desc": "髋部 · 全身热身",
    "type": "warmup",
    "tips": [
      "交替抬膝，保持身体直立",
      "轻缓落地，按舒适节奏进行"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "legSwing": {
    "name": "扶墙摆腿",
    "en": "LEG SWINGS",
    "desc": "髋部 · 腿部活动",
    "type": "warmup",
    "tips": [
      "扶稳支撑，单腿前后摆动",
      "幅度逐渐增加，保持骨盆稳定"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "crunch": {
    "name": "卷腹",
    "en": "CRUNCH",
    "desc": "腹部 · 核心",
    "type": "bodyweight",
    "tips": [
      "仰卧屈膝，双脚踩稳",
      "收紧腹部抬起肩胛，再缓慢放下"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "birdDog": {
    "name": "鸟狗式",
    "en": "BIRD DOG",
    "desc": "腹部 · 后链稳定",
    "type": "bodyweight",
    "tips": [
      "四点支撑，背部保持自然",
      "伸展对侧手脚后复位，交替进行"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "splitSquat": {
    "name": "分腿蹲",
    "en": "SPLIT SQUAT",
    "desc": "腿部 · 股四头肌与臀部",
    "type": "bodyweight",
    "tips": [
      "前后脚站稳，屈膝垂直下降",
      "前脚保持稳定支撑，再平稳起身"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "lateralRaise": {
    "name": "哑铃侧平举",
    "en": "LATERAL RAISE",
    "desc": "肩部 · 三角肌",
    "type": "dumbbell",
    "tips": [
      "双手持轻重量，手肘微屈",
      "将手臂向两侧抬起，缓慢放回"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "tricepsExtension": {
    "name": "哑铃过顶臂屈伸",
    "en": "TRICEPS EXTENSION",
    "desc": "手臂 · 肱三头肌",
    "type": "dumbbell",
    "tips": [
      "稳定上臂，屈肘将哑铃降到头后",
      "平稳伸肘，控制躯干避免后仰"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "pecDeck": {
    "name": "蝴蝶机夹胸",
    "en": "PEC DECK",
    "desc": "胸部 · 胸大肌",
    "type": "machine",
    "tips": [
      "调节座椅，让握把与胸肩高度匹配",
      "双臂向前合拢后，控制回到起始位置"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "hipAdduction": {
    "name": "坐姿髋内收",
    "en": "HIP ADDUCTION",
    "desc": "腿部 · 大腿内侧",
    "type": "machine",
    "tips": [
      "调整座椅与起始开度，背部靠稳",
      "双腿向内合拢，再控制打开"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "hipAbduction": {
    "name": "坐姿髋外展",
    "en": "HIP ABDUCTION",
    "desc": "臀部 · 大腿外侧",
    "type": "machine",
    "tips": [
      "坐稳并让腿部贴合外侧挡垫",
      "双膝向外打开，再缓慢回收"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "legPress": {
    "name": "腿举机",
    "en": "LEG PRESS",
    "desc": "腿部 · 股四头肌与臀部",
    "type": "machine",
    "tips": [
      "背部贴靠垫，双脚踩实踏板",
      "屈膝回收至可控范围，再平稳推起"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "legExtension": {
    "name": "坐姿腿屈伸",
    "en": "LEG EXTENSION",
    "desc": "腿部 · 股四头肌",
    "type": "machine",
    "tips": [
      "调整座椅使膝关节与机器转轴对齐",
      "平稳伸膝抬起滚垫，再控制放下"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "latPulldown": {
    "name": "高位下拉",
    "en": "LAT PULLDOWN",
    "desc": "背部 · 背阔肌",
    "type": "machine",
    "tips": [
      "固定大腿，握稳横杆",
      "肘部向下带动横杆至上胸附近，控制还原"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "seatedRow": {
    "name": "坐姿划船",
    "en": "SEATED ROW",
    "desc": "背部 · 肩胛控制",
    "type": "machine",
    "tips": [
      "双脚踩稳，躯干保持稳定",
      "沿身体两侧向后拉肘，再缓慢伸臂"
    ],
    "catalogOnly": true,
    "view": ""
  }
});
Object.assign(EX, {
  "machineCrunch": {
    "name": "卷腹机",
    "en": "MACHINE CRUNCH",
    "desc": "腹部 · 腹直肌",
    "type": "machine",
    "tips": [
      "调好座椅，让靠垫贴合肩胸",
      "收紧腹部向前卷曲，缓慢回位"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "cableCrunch": {
    "name": "绳索卷腹",
    "en": "CABLE CRUNCH",
    "desc": "腹部 · 腹直肌",
    "type": "machine",
    "tips": [
      "跪姿握住高位绳索，髋部稳定",
      "用腹部带动躯干卷曲，控制还原"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "preacherCurl": {
    "name": "牧师凳弯举",
    "en": "PREACHER CURL",
    "desc": "手臂 · 肱二头肌",
    "type": "machine",
    "tips": [
      "将上臂贴稳支撑垫",
      "平稳屈肘，再缓慢伸展"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "pushdown": {
    "name": "绳索下压",
    "en": "TRICEPS PUSHDOWN",
    "desc": "手臂 · 肱三头肌",
    "type": "machine",
    "tips": [
      "肘部固定在身体两侧",
      "伸肘将绳索向下压，控制回到起点"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "hamCurl": {
    "name": "俯卧腿弯举",
    "en": "LYING LEG CURL",
    "desc": "腿部 · 大腿后侧",
    "type": "machine",
    "tips": [
      "调整滚垫至脚踝上方，髋部贴稳",
      "屈膝将滚垫向上带，再缓慢放回"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "calfMachine": {
    "name": "器械提踵",
    "en": "MACHINE CALF RAISE",
    "desc": "腿部 · 小腿",
    "type": "machine",
    "tips": [
      "前脚掌踩稳踏板并扶握把手",
      "抬起脚跟，缓慢下降至舒适范围"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "hammerCurl": {
    "name": "哑铃锤式弯举",
    "en": "HAMMER CURL",
    "desc": "手臂 · 肱肌",
    "type": "dumbbell",
    "tips": [
      "双手相对握住哑铃，上臂贴近躯干",
      "屈肘举起哑铃，再平稳还原"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "romanianDeadlift": {
    "name": "杠铃罗马尼亚硬拉",
    "en": "ROMANIAN DEADLIFT",
    "desc": "腿部 · 后侧与臀部",
    "type": "barbell",
    "tips": [
      "微屈膝并向后移髋，让杠铃贴近腿部",
      "保持躯干稳定，伸髋回到站立"
    ],
    "catalogOnly": true,
    "view": ""
  },
  "weightedCrunch": {
    "name": "哑铃负重卷腹",
    "en": "WEIGHTED CRUNCH",
    "desc": "腹部 · 腹直肌",
    "type": "dumbbell",
    "tips": [
      "仰卧屈膝，轻握哑铃于胸前",
      "缓慢卷起肩胛，再控制放回"
    ],
    "catalogOnly": true,
    "view": ""
  }
});
const exerciseRegions={
  "squat": "腿部 臀部",
  "pushup": "胸部 手臂 腹部",
  "lunge": "腿部 臀部",
  "bridge": "臀部 腿部",
  "deadbug": "腹部",
  "calf": "腿部",
  "curl": "手臂",
  "press": "肩部 手臂",
  "row": "背部 手臂",
  "goblet": "腿部 臀部",
  "deadlift": "腿部 臀部 背部",
  "barbellSquat": "腿部 臀部",
  "armCircle": "肩部 手臂",
  "highKnee": "腿部",
  "legSwing": "腿部 臀部",
  "crunch": "腹部",
  "birdDog": "腹部 背部",
  "splitSquat": "腿部 臀部",
  "lateralRaise": "肩部",
  "tricepsExtension": "手臂",
  "pecDeck": "胸部",
  "hipAdduction": "腿部",
  "hipAbduction": "臀部 腿部",
  "legPress": "腿部 臀部",
  "legExtension": "腿部",
  "latPulldown": "背部 手臂",
  "seatedRow": "背部 手臂",
  "machineCrunch": "腹部",
  "cableCrunch": "腹部",
  "preacherCurl": "手臂",
  "pushdown": "手臂",
  "hamCurl": "腿部",
  "calfMachine": "腿部",
  "hammerCurl": "手臂",
  "romanianDeadlift": "腿部",
  "weightedCrunch": "腹部"
};
for(const [id,exercise] of Object.entries(EX))exercise.regions=exerciseRegions[id].split(" ");
const icons={};let selected='squat',libExercise='squat',current=null,activeRecord=null,stream=null,timer=null,replayTimer=null,replayIndex=0,replayPos=0,lastRoute='home';let mode='auto',plan=[{exercise:'squat',sets:2,target:8,view:'side'},{exercise:'pushup',sets:2,target:6,view:'side'}];let settings={text:true,voice:false,theme:'dark'};try{settings={...settings,...JSON.parse(localStorage.getItem('movesight-settings')||'{}')}}catch{};let saved=[];try{saved=JSON.parse(localStorage.getItem('movesight-web-v1')||'[]');if(!Array.isArray(saved))saved=[]}catch{};let planStore=[];try{planStore=JSON.parse(localStorage.getItem('movesight-plans-v1')||'[]');if(!Array.isArray(planStore))planStore=[]}catch{};let calMonth=new Date(),calSelected=new Date(),schedKind='once',schedDays=[1,3,5],schedEdit=null,schedPlan=[{exercise:'squat',sets:3,target:10,view:'side'}],reportFilter='all',libFilter='all',heroPlaying=true,heroPhase=0,correctionUntil=0,forcedQuality=null;const copyPlan=p=>p.map(x=>({...x}));const dateKey=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;const typeLabel=t=>({bodyweight:'徒手',dumbbell:'哑铃',barbell:'杠铃',warmup:'热身',machine:'器械'}[t]||'徒手');function persistPlans(){try{localStorage.setItem('movesight-plans-v1',JSON.stringify(planStore));return true}catch{return false}}function validPlan(p){return p.length>0&&p.every(x=>EX[x.exercise]&&Number.isInteger(+x.sets)&&+x.sets>=1&&+x.sets<=10&&Number.isInteger(+x.target)&&+x.target>=1&&+x.target<=50&&['side','front','oblique'].includes(x.view)&&(x.weight===undefined||Number.isFinite(+x.weight)&&+x.weight>=0&&+x.weight<=500))}function planDesc(p){return p.map(x=>EX[x.exercise].name+' '+x.sets+'×'+x.target+(x.weight>0?' @ '+x.weight+'kg':'')).join(' · ')}function refreshImport(){let el=$('planImport');if(!el)return;let old=el.value;el.innerHTML='<option value="">选择已保存计划</option>'+'<option value="sample-hour-plan">60 分钟综合力量（示例）</option>'+planStore.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');if(old==='sample-hour-plan'||planStore.some(x=>x.id===old))el.value=old}function loadPlan(id){let x=id==='sample-hour-plan'?{name:'60 分钟综合力量（示例）',plan:hourPlan,rest:120,mode:'auto'}:planStore.find(p=>p.id===id);if(!x)return;plan=copyPlan(x.plan);mode=x.mode||'auto';$('restSeconds').value=String(x.rest??60);$('view').value=plan[0].view;route('prepare');toast('已导入 '+x.name)}function savePlanFromPrepare(){let name=$('savePlanName').value.trim();if(!name){toast('请填写计划名称');return}if(!validPlan(plan)){toast('请检查组数和次数');return}planStore.push({id:'plan-'+Date.now(),name,kind:'template',plan:copyPlan(plan),rest:+$('restSeconds').value,mode});let ok=persistPlans();refreshImport();$('savePlanName').value='';toast(ok?'已保存到我的计划':'已保存到本页；浏览器存储不可用')}function matchesDate(x,d){return x.kind==='once'?x.date===dateKey(d):x.kind==='weekly'&&x.days?.includes(d.getDay())&&(!x.date||dateKey(d)>=x.date)}function renderCalendar(){let y=calMonth.getFullYear(),m=calMonth.getMonth(),first=new Date(y,m,1),start=new Date(y,m,1-((first.getDay()+6)%7));$('calendarMonth').textContent=y+' 年 '+(m+1)+' 月';$('calendarGrid').innerHTML=['一','二','三','四','五','六','日'].map(x=>`<div class="cal-week">${x}</div>`).join('')+Array.from({length:42},(_,i)=>{let d=new Date(start.getFullYear(),start.getMonth(),start.getDate()+i),n=planStore.filter(x=>matchesDate(x,d)).length;return `<button class="cal-day ${d.getMonth()!==m?'outside':''} ${dateKey(d)===dateKey(calSelected)?'chosen':''} ${dateKey(d)===dateKey(new Date())?'today':''}" data-cal="${dateKey(d)}" aria-label="${dateKey(d)}${n?' '+n+'项训练':''}">${d.getDate()}${n?`<span class="cal-dot"></span><small>${n} 项</small>`:''}</button>`}).join('');$('scheduleDate').textContent=calSelected.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});function item(x,full=false){return `<div class="schedule-item"><div><b>${esc(x.name)}</b><p>${x.time&&x.kind!=='template'?esc(x.time)+' · ':''}${esc(planDesc(x.plan))}</p>${full?`<p>${x.kind==='weekly'?'每周 '+x.days.map(d=>['日','一','二','三','四','五','六'][d]).join('、'):x.kind==='once'?x.date:'可随时导入'}</p>`:''}</div><div class="schedule-actions"><button class="mini-action" data-loadplan="${esc(x.id)}">开始</button><button class="mini-action" data-editplan="${esc(x.id)}">编辑</button>${full?`<button class="mini-action" data-deleteplan="${esc(x.id)}">删除</button>`:''}</div></div>`}$('dayPlans').innerHTML=planStore.filter(x=>matchesDate(x,calSelected)).map(x=>item(x)).join('')||'<p class="muted" style="padding:16px 0">当天没有安排训练。</p>';$('savedPlans').innerHTML=planStore.map(x=>item(x,true)).join('')||'<p class="muted" style="padding:16px 0">还没有保存的计划。</p>';refreshImport()}function renderSched(){['once','weekly','template'].forEach(k=>$('kind'+k[0].toUpperCase()+k.slice(1)).classList.toggle('active',schedKind===k));$('scheduleDateField').hidden=schedKind==='template';$('weekdayWrap').hidden=schedKind!=='weekly';$('weekdayRow').innerHTML=[1,2,3,4,5,6,0].map(d=>`<button class="weekday-chip ${schedDays.includes(d)?'active':''}" data-weekday="${d}">周${['日','一','二','三','四','五','六'][d]}</button>`).join('');$('scheduleRows').innerHTML=schedPlan.map((x,i)=>`<div class="sched-row"><label>动作<select data-sched="exercise" data-i="${i}">${Object.entries(EX).map(([k,v])=>`<option value="${k}" ${x.exercise===k?'selected':''}>${v.name}</option>`).join('')}</select></label><label>组数<input type="number" min="1" max="10" data-sched="sets" data-i="${i}" value="${x.sets}"></label><label>次数<input type="number" min="1" max="50" data-sched="target" data-i="${i}" value="${x.target}"></label><label>机位<select data-sched="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([k,v])=>`<option value="${k}" ${x.view===k?'selected':''}>${v}</option>`).join('')}</select></label><button data-schedremove="${i}" aria-label="删除动作" ${schedPlan.length===1?'disabled':''}>×</button>${EX[x.exercise].type!=='bodyweight'?`<label class="sched-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-sched="weight" data-i="${i}" value="${x.weight??0}"></label>`:''}</div>`).join('');$('editorTitle').textContent=schedEdit?'编辑训练计划':'新建训练计划'}function newSched(){schedEdit=null;schedKind='once';schedDays=[1,3,5];schedPlan=[{exercise:'squat',sets:3,target:10,view:'side'}];$('scheduleName').value='';$('scheduleInputDate').value=dateKey(calSelected);$('scheduleRest').value='60';$('scheduleMode').value='auto';$('scheduleTime').value='18:00';renderSched()}function editSched(id){let x=planStore.find(p=>p.id===id);if(!x)return;schedEdit=id;schedKind=x.kind;schedDays=[...(x.days||[1,3,5])];schedPlan=copyPlan(x.plan);$('scheduleName').value=x.name;$('scheduleInputDate').value=x.date||dateKey(calSelected);$('scheduleRest').value=String(x.rest??60);$('scheduleMode').value=x.mode||'auto';$('scheduleTime').value=x.time||'18:00';renderSched();$('editorTitle').scrollIntoView({behavior:'smooth',block:'center'})}function saveSched(){let name=$('scheduleName').value.trim(),date=$('scheduleInputDate').value;if(!name||!validPlan(schedPlan)||(schedKind!=='template'&&!date)||(schedKind==='weekly'&&!schedDays.length)){toast('请填写计划名称、日期和有效训练目标');return}let x={id:schedEdit||'plan-'+Date.now(),name,kind:schedKind,date,time:$('scheduleTime').value,days:[...schedDays],plan:copyPlan(schedPlan),rest:+$('scheduleRest').value,mode:$('scheduleMode').value};let i=planStore.findIndex(p=>p.id===x.id);if(i>=0)planStore[i]=x;else planStore.push(x);let ok=persistPlans();renderCalendar();newSched();toast(ok?'计划已保存':'已保存到本页；浏览器存储不可用')} const now=new Date();const dateStr=d=>`${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`;const duration=s=>`${String(Math.floor(s/60)).padStart(2,'0')}:${String(Math.floor(s%60)).padStart(2,'0')}`;const exercisePoses={
  armCircle: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,28],[140,57],[140,105],[144,145],[145,183],[180,57],[217,43]]
  ],
  highKnee: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,28],[140,57],[140,105],[190,104],[185,150],[127,83],[111,77]]
  ],
  legSwing: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,28],[140,57],[140,105],[175,128],[210,148],[164,74],[185,73]]
  ],
  crunch: [
    [[61,145],[87,157],[141,172],[178,125],[218,180],[102,136],[120,141]],
    [[87,111],[105,135],[141,172],[178,125],[218,180],[123,121],[105,108]]
  ],
  birdDog: [
    [[185,101],[160,121],[105,122],[104,180],[61,182],[162,149],[166,182]],
    [[185,98],[160,121],[105,122],[66,124],[29,127],[197,117],[233,114]]
  ],
  splitSquat: [
    [[129,28],[130,57],[131,106],[166,143],[174,183],[142,88],[144,111]],
    [[135,53],[138,81],[138,135],[177,139],[174,183],[153,103],[156,127]]
  ],
  lateralRaise: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,28],[140,57],[140,105],[144,145],[145,183],[181,61],[218,64]]
  ],
  tricepsExtension: [
    [[140,38],[140,68],[140,117],[144,153],[145,183],[157,35],[118,61]],
    [[140,38],[140,68],[140,117],[144,153],[145,183],[156,35],[154,13]]
  ],
  pecDeck: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[152,98],[178,100]],
    [[140,45],[140,72],[140,129],[186,130],[186,180],[174,77],[209,78]]
  ],
  hipAdduction: [
    [[140,45],[140,72],[140,129],[200,138],[223,176],[116,99],[116,127]],
    [[140,45],[140,72],[140,129],[156,145],[157,182],[116,99],[116,127]]
  ],
  hipAbduction: [
    [[140,45],[140,72],[140,129],[156,145],[157,182],[116,99],[116,127]],
    [[140,45],[140,72],[140,129],[200,138],[223,176],[116,99],[116,127]]
  ],
  legPress: [
    [[80,88],[103,108],[132,150],[169,117],[207,107],[126,123],[143,146]],
    [[80,88],[103,108],[132,150],[184,129],[234,108],[126,123],[143,146]]
  ],
  legExtension: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[152,98],[178,100]],
    [[140,45],[140,72],[140,129],[186,130],[237,130],[153,98],[170,126]]
  ],
  latPulldown: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[154,39],[154,14]],
    [[140,45],[140,72],[140,129],[186,130],[186,180],[163,97],[163,67]]
  ],
  seatedRow: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[176,94],[217,102]],
    [[140,45],[140,72],[140,129],[186,130],[186,180],[110,101],[146,104]]
  ],
  machineCrunch: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[152,98],[178,100]],
    [[171,68],[153,91],[140,129],[186,130],[186,180],[181,104],[182,71]]
  ],
  cableCrunch: [
    [[139,43],[141,71],[139,125],[150,178],[108,183],[157,67],[146,46]],
    [[171,104],[153,106],[139,125],[150,178],[108,183],[177,126],[174,104]]
  ],
  preacherCurl: [
    [[140,45],[140,72],[140,129],[186,130],[186,180],[176,110],[216,128]],
    [[140,45],[140,72],[140,129],[186,130],[186,180],[176,110],[155,73]]
  ],
  pushdown: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[155,86],[184,85]],
    [[140,28],[140,57],[140,105],[144,145],[145,183],[155,86],[157,120]]
  ],
  hamCurl: [
    [[60,110],[86,122],[141,129],[179,128],[227,129],[99,141],[74,146]],
    [[60,110],[86,122],[141,129],[179,128],[173,79],[99,141],[74,146]]
  ],
  calfMachine: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,19],[140,48],[140,96],[144,136],[145,174],[149,74],[150,98]]
  ],
  hammerCurl: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[140,28],[140,57],[140,105],[144,145],[145,183],[150,98],[171,63]]
  ],
  romanianDeadlift: [
    [[140,28],[140,57],[140,105],[144,145],[145,183],[149,83],[150,107]],
    [[194,64],[172,80],[105,108],[143,145],[150,183],[175,119],[177,150]]
  ],
  weightedCrunch: [
    [[61,145],[87,157],[141,172],[178,125],[218,180],[102,136],[120,141]],
    [[87,111],[105,135],[141,172],[178,125],[218,180],[131,145],[124,125]]
  ]
};
const machinePaths={
  "pecDeck": "M112 65V135H169M135 135V184 M211 55V113",
  "hipAdduction": "M112 70V134H166M140 134V184 M197 164H232",
  "hipAbduction": "M112 70V134H166M140 134V184 M197 164H232",
  "legPress": "M73 91L132 155H164 M243 84L224 128",
  "legExtension": "M112 82V137H190 M140 138V183 M230 121V147",
  "latPulldown": "M113 184V10H158 M117 139H198",
  "seatedRow": "M113 138H192 M124 139V184 M226 105V181",
  "machineCrunch": "M114 70V135H169 M139 135V184",
  "cableCrunch": "M216 176V18H154",
  "preacherCurl": "M115 140H162 M155 108L204 135 M177 120V183",
  "pushdown": "M216 182V18H170",
  "hamCurl": "M85 137H186 M125 138V184",
  "calfMachine": "M117 182H185 M114 51H169"
};
function poseSVG(ex,phase=0,compact=false){let f=Math.max(0,Math.min(1,Number(phase)||0)),mix=(a,b)=>a.map((v,i)=>v+(b[i]-v)*f),p;const standing=[[140,28],[140,57],[140,105],[150,145],[150,183],[160,91],[165,115]],squat=[[155,43],[150,67],[111,116],[162,139],[150,183],[190,78],[222,83]],pushA=[[207,70],[184,99],[112,130],[66,151],[30,166],[182,142],[182,177]],pushB=[[207,123],[184,134],[112,145],[66,152],[30,166],[155,155],[182,177]];let a=standing,b=squat;if(['pushup'].includes(ex)){a=pushA;b=pushB}else if(ex==='lunge'){b=[[148,35],[144,65],[130,114],[158,145],[159,184],[166,96],[180,113]]}else if(ex==='bridge'){a=[[40,165],[67,159],[132,171],[178,119],[210,181],[80,174],[112,181]];b=[[40,165],[67,159],[132,125],[178,119],[210,181],[80,174],[112,181]]}else if(ex==='deadbug'){a=[[40,163],[67,162],[132,171],[156,117],[203,120],[85,112],[86,69]];b=[[40,163],[67,162],[132,171],[178,159],[235,163],[50,119],[15,94]]}else if(ex==='calf'){b=[[140,17],[140,46],[140,94],[140,134],[145,173],[160,80],[165,104]]}else if(ex==='curl'){b=[[140,28],[140,57],[140,105],[140,145],[140,183],[154,99],[182,62]]}else if(ex==='press'){a=[[140,28],[140,57],[140,105],[140,145],[140,183],[165,78],[180,43]];b=[[140,28],[140,57],[140,105],[140,145],[140,183],[160,32],[163,6]]}else if(ex==='row'||ex==='deadlift'){a=[[140,28],[140,57],[140,105],[140,145],[140,183],[160,91],[165,123]];b=ex==='row'?[[195,67],[172,78],[110,119],[140,149],[150,183],[132,101],[147,125]]:[[194,64],[172,80],[105,118],[143,145],[150,183],[175,120],[178,161]]}else if(ex==='goblet'||ex==='barbellSquat'){a=[[140,28],[140,57],[140,105],[140,145],[140,183],[162,82],[167,61]];b=[[155,43],[150,67],[111,116],[162,139],[150,183],[176,90],[181,69]]}if(exercisePoses[ex])[a,b]=exercisePoses[ex];p=a.map((v,i)=>mix(v,b[i]));let [h,sh,hip,k,ank,el,hand]=p;let light=document.documentElement.dataset.theme==='light',c=compact||light?'#59635c':'#abb5a8',stroke=compact||light?'#648700':'#BCF831',line=(u,v,w,col)=>`<path d="M${u.join(' ')} L${v.join(' ')}" stroke="${col}" stroke-width="${w}" stroke-linecap="round"/>`,joint=q=>`<circle cx="${q[0]}" cy="${q[1]}" r="3.5" fill="${stroke}"/>`;let equipment=EX[ex].type==='dumbbell'?`<path d="M${hand[0]-13} ${hand[1]}h26" stroke="#A69DF9" stroke-width="5"/><rect x="${hand[0]-16}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/><rect x="${hand[0]+10}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/>`:EX[ex].type==='barbell'?`<path d="M${hand[0]-35} ${hand[1]}h70" stroke="#A69DF9" stroke-width="4"/><rect x="${hand[0]-39}" y="${hand[1]-13}" width="9" height="26" rx="3" fill="#A69DF9"/><rect x="${hand[0]+30}" y="${hand[1]-13}" width="9" height="26" rx="3" fill="#A69DF9"/>`:'';return `<svg viewBox="0 0 280 215" role="img" aria-label="${EX[ex].name}动作示意"><path d="M17 194H263" stroke="${stroke}" opacity=".45" stroke-width="1.4"/>${machinePaths[ex]?`<path d="${machinePaths[ex]}" fill="none" stroke="#A69DF9" stroke-opacity=".65" stroke-width="5" stroke-linecap="round"/>`:""}${line(sh,hip,20,c)}${line(hip,k,14,c)}${line(k,ank,11,c)}${line(sh,el,11,c)}${line(el,hand,8,c)}<circle cx="${h[0]}" cy="${h[1]}" r="13" fill="${c}"/>${line(sh,hip,2,stroke)}${line(hip,k,2,stroke)}${line(k,ank,2,stroke)}${line(sh,el,2,stroke)}${line(el,hand,2,stroke)}${[sh,hip,k,ank,el,hand].map(joint).join('')}${line(ank,[ank[0]+15,ank[1]+3],7,c)}${equipment}</svg>`} function exerciseCards(target,library=false){if(library){renderLibraryCards();return}$(target).innerHTML=['squat','pushup'].map((id,i)=>{let x=EX[id];return `<button class="exercise exercise-${id}" data-exercise="${id}"><div class="ex-info"><div class="ex-number">0${i+1}</div><h3>${x.name}</h3><p>${x.desc}</p><span class="text-link">开始练习 <span class="ex-arrow">↗</span></span></div><div class="ex-art ${i?'dark':''}" role="img" aria-label="${x.name}运动主题创意素材"></div></button>`}).join('')}function renderLibraryCards(){let q=($('librarySearch')?.value||'').trim().toLowerCase();$('libraryExercises').innerHTML=Object.entries(EX).filter(([k,x])=>(libFilter==='all'||(libFilter==='machine'?['machine','dumbbell','barbell'].includes(x.type):x.type===libFilter))&&(!$('libraryRegion').value||x.regions.includes($('libraryRegion').value))&&(!q||(x.name+' '+x.desc+' '+x.en+' '+typeLabel(x.type)).toLowerCase().includes(q))).map(([id,x])=>`<button class="library-tile ${id===libExercise?'selected':''}" data-lib="${id}"><div><div class="lib-type">${typeLabel(x.type)} · ${x.regions.join(' / ')}</div><h3>${x.name}</h3><p>${x.desc}</p></div>${poseSVG(id,.75,true)}</button>`).join('')||'<p class="muted">没有符合条件的动作。</p>'} function toast(t){$('toast').textContent=t;$('toast').classList.add('show');clearTimeout(toast.t);toast.t=setTimeout(()=>$('toast').classList.remove('show'),3000)};const CHECKS={squat:[{id:'squat_depth',name:'下蹲幅度不足',cue:'在舒适可控范围内增加下蹲幅度；不要强行追求深度。',basis:'侧面髋、膝、踝关键点与最低点阶段；与个人目标幅度比较。',views:['side','oblique']},{id:'squat_knee',name:'膝部轨迹偏离',cue:'保持足底稳定，让膝盖沿脚尖方向移动。',basis:'正面膝部与足部相对轨迹；仅正面且双腿可见时判断。',views:['front']},{id:'squat_tempo',name:'下降节奏过快',cue:'减慢下降阶段，控制下蹲后平稳起身。',basis:'动作下降阶段时长与计划节奏比较。',views:['side','front','oblique']}],pushup:[{id:'pushup_alignment',name:'髋部下沉',cue:'收紧核心与臀部，保持肩、髋、踝相对直线；必要时降低难度。',basis:'侧面肩、髋、踝排列与连续帧偏移。',views:['side','oblique']},{id:'pushup_depth',name:'屈肘幅度不足',cue:'在肩肘舒适范围内缓慢降低身体，再稳定推起。',basis:'侧面肘部角度与最低点动作阶段。',views:['side','oblique']},{id:'pushup_tempo',name:'下降节奏过快',cue:'控制下降，不依靠快速反弹完成下一次。',basis:'下降阶段时长与目标节奏比较。',views:['side','front','oblique']}]};function checks(ex){if(EX[ex].catalogOnly)return [];return CHECKS[ex]||[{id:ex+'_basic',name:EX[ex].error,cue:EX[ex].cue,basis:'该动作的教学提示；尚无已验证的识别规则。',views:['side','front','oblique']}]}function ruleFor(ex,id,reason){return checks(ex).find(x=>x.id===id||x.name===reason)||{id:ex+'_legacy',name:reason||EX[ex].error,cue:EX[ex].cue,basis:'旧版模拟记录未保存具体检查项。',views:[]}}function attachRule(rep,rule){rep.error_id=rule.id;rep.reason=rule.name;return rep}function ruleOf(rep,ex){return ruleFor(rep.exercise||ex,rep.error_id,rep.reason)}function simRule(ex,i,view='side'){let a=checks(ex).filter(x=>x.views.includes(view));return (a.length?a:checks(ex))[Math.floor(i/4)%(a.length||checks(ex).length)]}let forcedRule=null,lastAdviceRule=null;function adviceHTML(r){return `<div class="advice-item"><b>${esc(r.name)}</b><p>${esc(r.cue)}</p><small>观测依据：${esc(r.basis)}</small></div>`}function reportAdvice(rows,ex){let m=new Map();rows.filter(r=>r.quality==='fail').forEach(r=>{let q=ruleOf(r,ex),k=(r.exercise||ex)+'/'+q.id;if(!m.has(k))m.set(k,{q,ex:r.exercise||ex,n:0,first:r.globalIndex});m.get(k).n++});return `<section class="error-summary"><h2>训练建议</h2><p class="advice-source">基于本次已记录错误；模拟数据不代表实际动作诊断。</p>${[...m.values()].sort((a,b)=>b.n-a.n).map(x=>`<div class="advice-item"><div><b>${esc(EX[x.ex].name)} · ${esc(x.q.name)}</b><span class="advice-count">${x.n} 次</span><p>${esc(x.q.cue)}</p><small>观测依据：${esc(x.q.basis)}</small></div><button class="text-link" data-replay="${x.first}">查看对应动作 →</button></div>`).join('')||'<p class="muted">没有已确认的错误。无法判断的动作不生成纠错建议。</p>'}</section>`}function makeRep(i,ex,base=0,view="side"){let q=i%7===0?'unknown':i%4===0?'fail':'pass';let rep={exercise:ex,rep_id:'rep-'+i,attempt_index:i,completed_index:i,state:'completed',start_ms:base,end_ms:base+2500,quality:q,reason:q==='unknown'?'观测不足':'本检查范围通过'};return q==='fail'?attachRule(rep,simRule(ex,i,view)):rep};const samples=[{id:'sample-1',exercise:'squat',date:'2026/11/14',source:'sample',seconds:42,reps:Array.from({length:12},(_,i)=>makeRep(i+1,'squat',i*3500))},{id:'sample-2',exercise:'pushup',date:'2026/11/12',source:'sample',seconds:29,reps:Array.from({length:8},(_,i)=>makeRep(i+1,'pushup',i*3500))}];const hourPlan=[{exercise:'squat',sets:3,target:12,view:'side'},{exercise:'pushup',sets:3,target:10,view:'side'},{exercise:'lunge',sets:3,target:10,view:'front'},{exercise:'curl',sets:3,target:12,view:'side'},{exercise:'row',sets:3,target:10,view:'oblique'},{exercise:'deadlift',sets:3,target:8,view:'side'}];hourPlan[3].weight=6;hourPlan[4].weight=10;hourPlan[5].weight=30;const hourReps=[];let hourActive=0;hourPlan.forEach((p,pi)=>{for(let set=1;set<=p.sets;set++){let base=pi*600000+60000+(set-1)*180000;for(let j=0;j<p.target;j++){let r=makeRep(hourReps.length+1,p.exercise,base+j*5000,p.view);r.end_ms=r.start_ms+4000;r.set_id='set-'+pi+'-'+set;hourReps.push(r);hourActive+=4}}});samples.unshift({id:'sample-hour',exercise:'squat',date:dateStr(new Date()),source:'sample',seconds:3600,activeSeconds:hourActive,plan:hourPlan,reps:hourReps,completedSets:18,completion:'completed',restSeconds:120});function allRecords(){return [...saved,...samples]};function stats(rec){let a=rec.reps||[];let p=a.filter(r=>r.quality==='pass').length,f=a.filter(r=>r.quality==='fail').length,u=a.filter(r=>r.quality==='unknown').length;return {n:a.length,p,f,u,rate:p+f?Math.round(p/(p+f)*100):null}};function save(){try{localStorage.setItem('movesight-web-v1',JSON.stringify(saved));return true}catch{return false}};function updateHome(){let today=new Date();let todays=planStore.filter(x=>matchesDate(x,today));$('todayPlanEntry').hidden=!todays.length;$('todayPlanEntry').innerHTML=todays.length?`<div><h3>今日训练计划</h3><p>${esc(todays[0].name)} · ${esc(planDesc(todays[0].plan))}</p></div><button class="btn primary" data-loadplan="${esc(todays[0].id)}">导入训练 ↗</button>`:'';$('todayDate').textContent=today.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});let monday=new Date(today.getFullYear(),today.getMonth(),today.getDate()-((today.getDay()+6)%7)),end=new Date(monday.getFullYear(),monday.getMonth(),monday.getDate()+7);let all=allRecords().filter(r=>{let d=new Date(r.date.replace(/\//g,'-')+'T00:00:00');return d>=monday&&d<end}),reps=all.reduce((n,r)=>n+stats(r).n,0),p=all.reduce((n,r)=>n+stats(r).p,0),f=all.reduce((n,r)=>n+stats(r).f,0);$('homeSessions').textContent=all.length;$('homeReps').textContent=reps;$('homeRate').textContent=p+f?Math.round(p/(p+f)*100)+'%':'—';let days=['一','二','三','四','五','六','日'],counts=Array(7).fill(0);all.forEach(r=>{let d=new Date(r.date.replace(/\//g,'-')+'T00:00:00');counts[(d.getDay()+6)%7]+=stats(r).n});let max=Math.max(1,...counts);$('weekBars').innerHTML=days.map((d,i)=>`<div class="day-bar ${i===((today.getDay()+6)%7)?'current':''}" title="周${d} · ${counts[i]} 次"><small>周${d}</small><div class="bar-track ${counts[i]?'has-activity':''}"><span>${counts[i]||'·'}</span></div></div>`).join('')};function planName(r){return r.plan?.length>1?[...new Set(r.plan.map(p=>EX[p.exercise].name))].join(' + '):EX[r.exercise].name}function setMode(m){mode=m;renderChoices();updateInputHint()}function renderChoices(){ $('modeAuto').classList.toggle('selected',mode==='auto');$('modeManual').classList.toggle('selected',mode==='manual');$('modeAuto').setAttribute('aria-pressed',String(mode==='auto'));$('modeManual').setAttribute('aria-pressed',String(mode==='manual'));$('modeDesc').textContent=mode==='auto'?'按计划自动推进，动作不确定时等待确认。':'完成每组后，由你决定何时继续。';$('planModeLabel').textContent=mode==='auto'?'自动推进':'手动推进';$('addExercise').hidden=plan.length>=12;$('planRows').innerHTML=plan.map((p,i)=>`<div class="plan-row"><span class="seq">${String(i+1).padStart(2,'0')}</span><div class="plan-main"><label>动作<select data-plan="exercise" data-i="${i}">${Object.entries(EX).map(([k,e])=>`<option value="${k}" ${p.exercise===k?'selected':''}>${e.name}${['squat','pushup'].includes(k)?'':' · 演示'}</option>`).join('')}</select></label><div class="plan-fields"><label>组数<div class="stepper"><button type="button" data-step="-1" data-key="sets" data-i="${i}" aria-label="减少组数">−</button><input type="number" min="1" max="10" data-plan="sets" data-i="${i}" value="${p.sets}" aria-label="组数"><button type="button" data-step="1" data-key="sets" data-i="${i}" aria-label="增加组数">+</button></div></label><label>每组次数<div class="stepper"><button type="button" data-step="-1" data-key="target" data-i="${i}" aria-label="减少次数">−</button><input type="number" min="1" max="50" data-plan="target" data-i="${i}" value="${p.target}" aria-label="每组次数"><button type="button" data-step="1" data-key="target" data-i="${i}" aria-label="增加次数">+</button></div></label><label>机位<select data-plan="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([v,n])=>`<option value="${v}" ${p.view===v?'selected':''}>${n}</option>`).join('')}</select></label></div>${EX[p.exercise].type!=='bodyweight'?`<label class="plan-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-plan="weight" data-i="${i}" value="${p.weight??0}" aria-label="重量公斤"></label>`:''}</div><div class="plan-actions"><button type="button" data-move="-1" data-i="${i}" aria-label="上移第 ${i+1} 项" ${i===0?'disabled':''}>↑</button><button type="button" data-move="1" data-i="${i}" aria-label="下移第 ${i+1} 项" ${i===plan.length-1?'disabled':''}>↓</button><button type="button" data-remove="${i}" aria-label="删除第 ${i+1} 项" ${plan.length===1?'disabled':''}>×</button></div></div>`).join('');$('prepText').checked=settings.text;$('prepVoice').checked=settings.voice;updatePlanTotal();updateViewAdvice()}function updatePlanTotal(){let n=plan.reduce((a,p)=>a+(Number(p.sets)||0)*(Number(p.target)||0),0);$('planTotal').textContent=plan.length+' 项 · '+n+' 次目标'}function updateViewAdvice(){let v=$('view').value;$('viewAdvice').textContent=v==='front'?'正面适合观察左右对称；深度等检查可能无法判断。':v==='oblique'?'斜侧面可观察部分身体排列；具体检查能力待验证。':'侧面优先观察动作幅度与身体排列。'}function applyTheme(){document.documentElement.dataset.theme=settings.theme==='light'?'light':'dark';$('themeToggle').textContent=settings.theme==='light'?'☾':'☀';$('themeToggle').setAttribute('aria-label',settings.theme==='light'?'切换深色主题':'切换浅色主题');document.querySelector('meta[name=theme-color]').content=settings.theme==='light'?'#FFFFFF':'#050505'}function saveSettings(){try{localStorage.setItem('movesight-settings',JSON.stringify(settings))}catch{}};
let cameraRequest=0,viewMode='demo',demoSpeed=1,demoPlaying=true,demoPhase=0,demoLast=0;
function syncCamera(){let on=!!stream;for(let id of ['cameraVideo','trainVideo','deviceVideo','preflightVideo']){let v=$(id);if(v.srcObject!==(stream||null))v.srcObject=stream||null;v.hidden=!on;if(on&&v.closest('.page.active,dialog[open]'))v.play().catch(()=>{})}$('camPlaceholder').hidden=on;$('selfPlaceholder').hidden=on;$('cameraBtn').textContent=on?'关闭摄像头预览':'开启摄像头预览';$('camStatus').textContent=on?'已连接':'未连接';$('camStatus').className=on?'tag good':'tag';$('trainCamera').textContent=on?'关闭摄像头':'开启摄像头';$('trainVideo').style.transform=$('mirrorView').checked?'scaleX(-1)':'none';$('devicePlaceholder').hidden=on;$('preflightPlaceholder').hidden=on;$('deviceStatus').textContent=on?'预览中':'未连接';$('deviceStatus').className=on?'tag good':'tag';$('devicePreview').textContent=on?'关闭预览':'开启预览';$('preflightPreview').textContent=on?'关闭预览':'开启预览';for(const id of ['cameraVideo','deviceVideo','preflightVideo'])$(id).style.transform=window.MoveSightDevices.get().mirror?'scaleX(-1)':'none'}
function stopCamera(){cameraRequest++;if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}syncCamera()}
async function camera(device=window.MoveSightDevices.get().deviceId,replace=false){if(current?.source==='live'||lastRoute==='settings'&&current){toast('训练正在使用摄像头，请先结束训练。');return}if(stream&&!replace){stopCamera();return}if(!navigator.mediaDevices?.getUserMedia){toast('摄像头需要 HTTPS 或本机 localhost。');return}if(replace&&stream){stopCamera()}let token=++cameraRequest;$('deviceCameraHelp').hidden=true;$('deviceStatus').textContent='正在连接摄像头';$('camStatus').textContent='正在连接摄像头';try{let next=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:1280},height:{ideal:720},...(device?{deviceId:{exact:device}}:{})},audio:false});if(token!==cameraRequest||!(['prepare','training'].includes(lastRoute)||lastRoute==='settings'&&$('settings-camera-panel').classList.contains('active'))){next.getTracks().forEach(t=>t.stop());return}if(stream)stream.getTracks().forEach(t=>t.stop());stream=next;next.getVideoTracks().forEach(t=>t.addEventListener('ended',()=>{if(stream===next)stopCamera()}));syncCamera();if(lastRoute==='training'&&viewMode==='demo')setView('camera');try{let ds=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput'),sel=$('trainDevice');for(const select of [sel,$('deviceCamera')]){select.replaceChildren(new Option('系统默认摄像头',''));ds.forEach((d,i)=>select.add(new Option(d.label||'摄像头 '+(i+1),d.deviceId)));const actual=next.getVideoTracks()[0]?.getSettings().deviceId||'';select.value=select===sel?actual:device;if(select.selectedIndex<0)select.selectedIndex=0}}catch{}}catch(e){if(token===cameraRequest){const message=({NotAllowedError:'摄像头权限未开启',NotFoundError:'未找到可用摄像头',NotReadableError:'摄像头可能正被其他应用使用',OverconstrainedError:'所选摄像头不可用'})[e.name]||'无法连接摄像头';toast(message);$('deviceStatus').textContent=message;$('camStatus').textContent=message;const help=$('deviceCameraHelp');help.hidden=false;help.textContent=e.name==='NotAllowedError'?'在浏览器地址栏的站点权限中允许摄像头，再重试。若内置页面没有权限入口，请用 Edge 或 Chrome 打开这个本机地址，并检查 Windows 的摄像头隐私设置。':message;}}}
function updateInputHint(){let self=$('sessionInput').value==='self';$('modeDesc').textContent=self?'手动记录次数；自动方式按组目标推进，不进行动作识别。':mode==='auto'?'按计划自动推进，动作不确定时等待确认。':'完成每组后，由你决定何时继续。'}
function setView(v){if(current&&v!==viewMode){current.cycleTick=0;current.phase=0;forcedQuality=null;forcedRule=null}viewMode=v;$('trainingStage').dataset.view=v;$('selfView').hidden=v==='demo';$('demoView').hidden=v==='camera';$('cameraOptions').hidden=v==='demo';$('demoOptions').hidden=v==='camera';document.querySelectorAll('[data-view-mode]').forEach(b=>{let on=b.dataset.viewMode===v;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on))});if(current)renderTraining()}
function demoFrame(t){if(lastRoute==='training'&&current&&viewMode!=='camera'&&demoPlaying){if(demoLast)demoPhase=(demoPhase+Math.min(t-demoLast,100)*demoSpeed/4000)%1;let f=demoPhase<.5?demoPhase*2:2-demoPhase*2;if(t-(demoFrame.last||0)>45){$('trainingFigure').innerHTML=poseSVG(current.exercise,f);demoFrame.last=t}}demoLast=t;requestAnimationFrame(demoFrame)}requestAnimationFrame(demoFrame);
let reportScroll=0;function route(r,opts={}){let from=lastRoute;if(from==='analysis'&&r==='replay')reportScroll=window.scrollY;if(!['home','prepare','training','analysis','replay','history','library','settings'].includes(r))r='home';if(r==='training'&&!current)r='prepare';if(lastRoute==='training'&&r!=='training'&&current&&current.state!=='finished'){current.paused=true;current.cycleTick=0;current.phase=0;toast('训练已暂停，返回训练继续。')}if((['prepare','training'].includes(lastRoute)&&!['prepare','training'].includes(r))||(lastRoute==='settings'&&r!=='settings'))stopCamera();if(lastRoute==='settings'&&r!=='settings')stopDeviceMic();if(lastRoute==='replay'&&r!=='replay')stopReplay();document.querySelectorAll('.page').forEach(e=>e.classList.toggle('active',e.id==='page-'+r));document.querySelectorAll('.nav button').forEach(b=>b.classList.toggle('active',b.dataset.route===(r==='training'?'prepare':r==='replay'?'analysis':r)));lastRoute=r;if(location.hash!=='#'+r)history.replaceState(null,'','#'+r);if(r==='home')updateHome();if(r==='prepare'){renderChoices();refreshImport();applyDevicePrefs()}if(r==='settings'){renderCalendar();renderSched();applyDevicePrefs()}if(r==='training')renderTraining();if(r==='history')renderHistory();if(r==='analysis')renderAnalysis();if(r==='replay')renderReplay();if(r==='library'){renderLibrary();renderLibraryCards()}if(from==='replay'&&r==='analysis'){window.scrollTo({top:reportScroll,behavior:'instant'})}else if(from!==r&&opts.scroll!==false)window.scrollTo({top:0,behavior:'instant'})};function start(){if(!validPlan(plan)||plan.some(p=>!Number.isInteger(+p.sets)||+p.sets<1||+p.sets>10||!Number.isInteger(+p.target)||+p.target<1||+p.target>50)){toast('请输入有效的组数（1–10）和次数（1–50）。');return}if(current){route('training');return}forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;settings.text=$('prepText').checked;settings.voice=$('prepVoice').checked;saveSettings();let ps=plan.map(p=>({...p,sets:+p.sets,target:+p.target,view:p.view||'side'}));let first=ps[0];current={id:'demo-'+Date.now(),exercise:first.exercise,sets:first.sets,target:first.target,set:1,setCount:0,reps:[],elapsed:0,paused:false,phase:0,view:first.view,source:$('sessionInput').value==='self'?'self':'demo',groupOutcomes:{},sessionStart:performance.now(),date:dateStr(new Date()),plan:ps,planIndex:0,mode,restSeconds:+$('restSeconds').value,restLeft:0,state:first.view!==$('view').value?'viewcheck':mode==='auto'&&$('sessionInput').value!=='self'?'matching':'active',matchLeft:3,cycleTick:0,activeSeconds:0,restElapsed:0,pausedElapsed:0,completedSets:0};demoPhase=0;demoPlaying=true;route('training');setView(stream?'both':current.source==='self'?'camera':'demo');clearInterval(timer);timer=setInterval(tick,1000)};function nextStep(){let c=current;if(!c)return;c.lastManualEnd=Math.max(c.lastManualEnd||0,Math.round(performance.now()-c.sessionStart));demoPhase=0;$('trainingFigure').innerHTML=poseSVG(c.exercise,0);forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;if(c.set<c.sets){c.set++;c.setCount=0;c.cycleTick=0;c.phase=0;c.state=c.mode==='auto'&&c.source!=='self'?'matching':'active';c.matchLeft=3;c.paused=false;}else if(c.planIndex<c.plan.length-1){c.planIndex++;let p=c.plan[c.planIndex],oldView=c.view;c.exercise=p.exercise;c.sets=p.sets;c.target=p.target;c.view=p.view;c.set=1;c.setCount=0;c.cycleTick=0;c.phase=0;c.state=oldView!==p.view?'viewcheck':c.mode==='auto'&&c.source!=='self'?'matching':'active';c.matchLeft=3;c.paused=false;}else{c.state='finished';c.paused=false}renderTraining()}function setComplete(){let c=current;c.groupOutcomes['set-'+c.planIndex+'-'+c.set]='completed';c.completedSets++;c.phase=0;let last=c.set===c.sets&&c.planIndex===c.plan.length-1;if(last){c.state='finished';return}if(c.mode==='auto'){c.state='rest';c.restLeft=c.restSeconds;if(!c.restLeft)nextStep()}else c.state='between'}function tick(){let c=current;if(!c||c.state==='finished'||$('adviceDialog').open)return;c.elapsed++;if(c.paused){c.pausedElapsed++;renderTraining();return}if(c.state==='matching'){c.matchLeft--;if(c.matchLeft<=0){c.state='active';c.cycleTick=0}renderTraining();return}if(c.state==='uncertain'||c.state==='between'||c.state==='viewcheck'){renderTraining();return}if(c.state==='rest'){c.restElapsed++;c.restLeft--;if(c.restLeft<=0)nextStep();renderTraining();return}if(c.state!=='active')return;c.activeSeconds++;if(c.source==='self'||viewMode==='camera'){renderTraining();return}c.cycleTick++;c.phase=c.cycleTick%4<2?0:1;if(c.cycleTick%4===0&&c.setCount<c.target){c.setCount++;let n=c.reps.length+1,rep=makeRep(n,c.exercise,Math.max(0,(c.elapsed-4)*1000),c.view);rep.end_ms=c.elapsed*1000;rep.set_id='set-'+c.planIndex+'-'+c.set;if(forcedQuality){rep.quality=forcedQuality;rep.reason=forcedQuality==='unknown'?'观测不足':'本检查范围通过';delete rep.error_id;if(forcedQuality==='fail')attachRule(rep,forcedRule||simRule(c.exercise,n,c.view));forcedQuality=null;forcedRule=null}c.reps.push(rep);if(rep.quality==='fail'){showCorrection(rep.exercise,ruleOf(rep,c.exercise))}if(settings.voice&&rep.quality==='fail'&&'speechSynthesis'in window){let u=new SpeechSynthesisUtterance(ruleOf(rep,c.exercise).cue);u.lang='zh-CN';speechSynthesis.speak(u)}if(c.setCount>=c.target)setComplete()}renderTraining()};function showCorrection(ex,rule=checks(ex)[0]){lastAdviceRule=rule;$('correctionTitle').textContent=rule.name;$('correctionText').textContent=rule.cue;correctionUntil=Date.now()+6500;$('correctionAlert').hidden=!settings.text;}function renderTraining(){let c=current;if(!c)return;if(Date.now()>correctionUntil||!['active','rest','between'].includes(c.state)||c.paused)$('correctionAlert').hidden=true;let states={viewcheck:'调整机位',matching:'正在匹配动作',active:'训练中',uncertain:'等待确认',rest:'组间休息',between:'本组完成',finished:'计划已完成'};let stage=c.paused?'已暂停':states[c.state];$('trainTitle').textContent=EX[c.exercise].name+'训练';$('trainClock').textContent=duration(c.elapsed);$('trainModeTag').textContent=c.source==='self'?'自主训练 · 手动记录':(c.mode==='auto'?'自动匹配':'手动选择')+' · 模拟';$('setLabel').textContent=`第 ${c.set} 组 / ${c.sets} 组`;$('repCount').textContent=c.setCount;$('targetCount').textContent='/ '+c.target;$('phaseLabel').textContent=c.paused?'暂停':c.state==='active'?(c.source==='self'?'自行控制节奏':viewMode==='camera'?'模拟计数暂停':(c.phase?'下降 / 屈曲':'上升 / 伸展')):stage;$('phaseDetail').textContent=$('phaseLabel').textContent;$('progressFill').style.width=100*c.setCount/c.target+'%';$('totalRep').textContent=c.reps.length;if(!$('trainingFigure').firstChild)$('trainingFigure').innerHTML=poseSVG(c.exercise,0);let last=c.reps.filter(x=>x.set_id==='set-'+c.planIndex+'-'+c.set).at(-1);$('qualityDetail').textContent=c.source==='self'?'未检测':last?qualityLabel(last.quality):'待完成';let next=c.set<c.sets?EX[c.exercise].name+' · 第 '+(c.set+1)+' 组':c.plan[c.planIndex+1]?EX[c.plan[c.planIndex+1].exercise].name:'训练报告';let totalGoal=c.plan.reduce((n,p)=>n+p.sets*p.target,0);$('sessionProgress').textContent=`${c.reps.length} / ${totalGoal} 次 · ${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组`;$('sessionProgressFill').style.width=100*c.reps.length/totalGoal+'%';$('sessionNext').textContent=next;$('manualTakeover').hidden=c.mode!=='auto'||c.state==='finished';$('feedbackTitle').textContent=c.paused?'已暂停':c.state==='viewcheck'?'调整拍摄机位':c.state==='matching'?'匹配 '+EX[c.exercise].name:c.state==='uncertain'?'需要确认动作':c.state==='rest'?'休息 '+c.restLeft+' 秒':c.state==='finished'?'训练完成':c.state==='between'?'本组完成':c.source==='self'?'自主训练':viewMode==='camera'?'摄像头预览':last?.quality==='fail'?ruleOf(last,c.exercise).name:last?.quality==='unknown'?'无法判断':'保持节奏';$('feedbackText').textContent=c.paused?'继续后开始新的动作周期。':c.state==='viewcheck'?'请调整至'+({side:'侧面',front:'正面',oblique:'斜侧面'}[c.view])+'并确认。':c.state==='matching'?'模拟候选将在 '+Math.max(0,c.matchLeft)+' 秒内稳定；尚未计数。':c.state==='uncertain'?'候选与计划不一致。当前不计数，请确认计划动作或手动继续。':c.state==='rest'?'接下来：'+next:c.state==='finished'?'已达到本次计划，查看报告和逐次记录。':c.state==='between'?'准备好后进入下一组。':last?.quality==='fail'?ruleOf(last,c.exercise).cue:c.source==='self'?'按自己的节奏训练；完成一次后手动记录。':viewMode==='camera'?'切换到示范或双画面继续模拟计数。':last?.quality==='unknown'?'当前观测不足，不形成质量结论。':'按自己的节奏完成动作。';document.querySelector('.feedback-box').hidden=!settings.text&&c.state==='active';$('liveState').textContent=stage;$('pauseBtn').textContent=c.paused?'继续':'暂停';$('pauseBtn').disabled=['finished','uncertain','between','viewcheck'].includes(c.state);$('nextSet').textContent=c.state==='rest'?'跳过休息':c.state==='between'?(c.set<c.sets?'下一组':'下一项'):'下一组';$('nextSet').disabled=c.state==='finished';$('nextExercise').disabled=c.state==='finished'||c.planIndex>=c.plan.length-1;$('selfCounter').hidden=c.source!=='self';$('manualRep').disabled=c.state!=='active'||c.paused;document.querySelector('#page-training .stage-caption').hidden=true;$('stageSource').textContent=c.source==='self'?'手动计数 · 不检测动作质量':viewMode==='camera'?'摄像头预览 · 模拟计数已暂停':'模拟计数 · 非真实检测';$('demoError').disabled=c.source==='self'||viewMode==='camera';$('demoUnknown').disabled=c.source==='self'||viewMode==='camera';$('liveRepStrip').innerHTML=c.reps.filter(x=>x.set_id==='set-'+c.planIndex+'-'+c.set).map(x=>`<span class="rep ${x.quality}">${x.completed_index}</span>`).join('');$('sessionJourney').innerHTML=c.plan.map((p,i)=>`<div class="journey-step ${i===c.planIndex?'active':i<c.planIndex?'done':''}"><span class="j-index">${i<c.planIndex?(Array.from({length:p.sets},(_,j)=>c.groupOutcomes['set-'+i+'-'+(j+1)]).every(x=>x==='completed')?'✓':'—'):String(i+1).padStart(2,'0')}</span><div><b>${EX[p.exercise].name}</b><small>${i===c.planIndex?'第 '+c.set+' / '+p.sets+' 组':p.sets+' 组 × '+p.target+' 次 · '+({side:'侧面',front:'正面',oblique:'斜侧'}[p.view]||'侧面')}</small></div></div>`).join('')+`<div class="journey-step ${c.state==='finished'?'active':''}"><span class="j-index">↗</span><div><b>训练复盘</b><small>${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组</small></div></div>`;$('matchConsole').hidden=!['matching','uncertain','viewcheck'].includes(c.state);$('matchTitle').textContent=c.state==='viewcheck'?'机位切换':c.state==='uncertain'?'候选冲突':c.state==='matching'?'自动匹配':'自动训练';$('matchText').textContent=c.state==='viewcheck'?'下一项需要不同拍摄视角，确认后继续。':c.state==='uncertain'?'模拟候选：'+EX[c.exercise==='squat'?'pushup':'squat'].name+'，计划为 '+EX[c.exercise].name+'。':c.state==='matching'?'模拟匹配：'+EX[c.exercise].name:'按当前计划继续训练。';$('matchActions').innerHTML=c.state==='viewcheck'?'<button class="btn primary" id="confirmView">机位已调整</button>':c.state==='uncertain'?'<button class="btn primary" id="confirmMatch">确认计划动作</button><button class="btn outline" id="manualMatch">改为手动控制</button>':c.state==='matching'?'<button class="btn outline" id="simulateConflict">模拟识别冲突</button>':'';if(c.state==='finished'&&!c.finishedTimer){c.finishedTimer=true;setTimeout(()=>{if(current===c&&c.state==='finished')stop()},1800)}};
function stop(){if(!current)return;if(current.setCount>0)closeGroup(current);stopCamera();forcedQuality=null;$('correctionAlert').hidden=true;clearInterval(timer);if('speechSynthesis'in window)speechSynthesis.cancel();let rec={...current,seconds:Math.max(current.elapsed,Math.ceil((current.reps.at(-1)?.end_ms||0)/1000)),completion:current.state==='finished'&&current.completedSets===current.plan.reduce((n,p)=>n+p.sets,0)?'completed':'ended_early'};delete rec.paused;delete rec.phase;delete rec.setCount;delete rec.finishedTimer;saved.unshift(rec);let persisted=save();activeRecord=rec;reportFilter='all';current=null;route('analysis');toast(persisted?'训练记录已保存':'记录已生成；浏览器存储不可用')};function chooseRecord(id,go='analysis'){reportFilter='all';activeRecord=allRecords().find(x=>x.id===id)||allRecords()[0];route(go)};function qualityLabel(q){return {pass:'通过',fail:'未通过',unknown:'无法判断'}[q]||'待评估'};function renderAnalysis(){let rec=activeRecord||samples[0];activeRecord=rec;let whole=stats(rec), ps=rec.plan||[{exercise:rec.exercise,sets:1,target:rec.reps.length,view:'side'}];if(reportFilter!=='all'&&!ps[+reportFilter])reportFilter='all';let selected=reportFilter==='all'?null:+reportFilter,rows=rec.reps.map((r,i)=>({...r,globalIndex:i})).filter(r=>selected===null||r.set_id?.startsWith('set-'+selected+'-')||(!rec.plan&&selected===0)),s=stats({reps:rows});let label=selected===null?'整场训练':EX[ps[selected].exercise].name,score=s.rate===null?'—':s.rate+'%',cand=rows.filter(r=>r.quality==='fail').slice(0,5);$('analysisSubtitle').textContent=`${rec.date} · ${planName(rec)} · ${rec.source==='sample'?'示例数据':rec.source==='self'?'自主训练 · 手动记录':'模拟记录'}`;$('reportTabs').innerHTML='<button class="report-tab '+(selected===null?'active':'')+'" data-report="all">整场训练</button>'+ps.map((p,i)=>`<button class="report-tab ${selected===i?'active':''}" data-report="${i}">${String(i+1).padStart(2,'0')} ${EX[p.exercise].name}</button>`).join('');let planRows=ps.map((p,i)=>{let rs=rec.reps.filter(r=>r.set_id?.startsWith('set-'+i+'-')||(!rec.plan&&i===0)),st=stats({reps:rs});return `<div class="report-sched-row"><span>${String(i+1).padStart(2,'0')}</span><strong>${EX[p.exercise].name} <span class="muted" style="font-weight:400;font-size:11px">${typeLabel(EX[p.exercise].type)}${p.weight>0?' · '+p.weight+'kg':''}</span></strong><span>${st.n}/${p.sets*p.target} 次</span><span>${st.rate===null?'—':st.rate+'%'}</span><span class="sched-time">${rs.length?duration(rs[0].start_ms/1000)+'–'+duration(rs.at(-1).end_ms/1000):'—'}</span><button data-report="${i}">分析 ↗</button></div>`}).join('');let groups=[];for(let i=0;i<ps.length;i++){if(selected!==null&&i!==selected)continue;for(let g=1;g<=ps[i].sets;g++){let rr=rows.filter(r=>r.set_id==='set-'+i+'-'+g||(!rec.plan&&i===0&&g===1));if(rr.length)groups.push(`<div class="report-group"><div class="report-group-head"><b>${EX[ps[i].exercise].name} · 第 ${g} 组</b><span>${rr.length} 次 · ${duration(rr[0].start_ms/1000)}–${duration(rr.at(-1).end_ms/1000)}</span></div><div class="event-strip review-strip">${rr.map(r=>`<button class="rep ${r.quality}" data-replay="${r.globalIndex}" aria-label="第${r.completed_index}次 ${qualityLabel(r.quality)}"><span>${String(r.completed_index).padStart(2,'0')}</span><small>${qualityLabel(r.quality)}</small></button>`).join('')}</div></div>`)}}$('analysisContent').innerHTML=`<div class="result-board"><div class="result-main"><div class="result-top"><span>${label} · ${rec.completion==='ended_early'?'提前结束':'训练总结'}</span><span class="tag demo">${rec.source==='sample'?'示例':rec.source==='self'?'手动':'模拟'}</span></div><div class="result-number">${s.n}<span>次</span></div><div class="result-main-foot"><span>完成动作</span><span>${selected===null?'训练时长 '+duration(rec.seconds):ps[selected].sets+' 组 × '+ps[selected].target+' 次'}</span></div></div><div class="result-quality"><h2>动作质量</h2><div class="result-rate">${score}</div><p>已判定通过率</p><div class="quality-bar"><span style="width:${s.n?s.p/s.n*100:0}%"></span><span style="width:${s.n?s.f/s.n*100:0}%"></span><span style="width:${s.n?s.u/s.n*100:0}%"></span></div><div class="legend"><span>通过 ${s.p}</span><span>未通过 ${s.f}</span><span>未知 ${s.u}</span></div><button class="help-link" data-help="report">通过率说明 ↗</button></div></div>${selected===null?`<div class="report-summary-meta"><span>${ps.length} 项动作</span><span>${ps.reduce((n,p)=>n+p.sets,0)} 组计划</span><span>${rec.completedSets??'—'} 组完成</span>${rec.groupOutcomes?`<span>${Object.values(rec.groupOutcomes).filter(x=>x==='partial').length} 组部分完成 · ${Object.values(rec.groupOutcomes).filter(x=>x==='skipped').length} 组跳过</span><span>${Math.max(0,ps.reduce((n,p)=>n+p.sets,0)-Object.keys(rec.groupOutcomes).length)} 组未开始</span>`:''}<span>${rec.activeSeconds!==undefined?'动作时间 '+duration(rec.activeSeconds):''}</span></div><h2>训练内容</h2><div class="report-schedule">${planRows}</div>`:`<div class="report-summary-meta"><span>${typeLabel(EX[ps[selected].exercise].type)}</span><span>机位：${({side:'侧面',front:'正面',oblique:'斜侧'})[ps[selected].view]}</span>${ps[selected].weight>0?'<span>训练重量 '+ps[selected].weight+' kg</span>':''}</div>`}${reportAdvice(rows,rec.exercise)}<div class="rep-section"><div class="section-head"><div><h2>${label} · 逐次动作</h2><p>按组查看动作结果，点击单次动作复盘。</p></div></div><div class="${selected===null?'report-overview-groups':''}">${groups.join('')||'<p class="muted">没有完成动作</p>'}</div></div><div class="review-board"><div class="review-lead"><div class="eyebrow">复盘重点</div><h2>${cand.length?'重点错误':'本次回顾'}</h2><p>${cand.length?esc(ruleOf(cand[0],rec.exercise).cue):'没有已确认的失败片段。'}</p></div><div class="review-list">${cand.map(r=>`<div class="list-row"><div><b>第 ${r.completed_index} 次 · ${EX[r.exercise||rec.exercise].name} · ${esc(r.reason)}</b><p>${duration(r.start_ms/1000)}–${duration(r.end_ms/1000)}</p></div><button class="text-link" data-replay="${r.globalIndex}">回放 ↗</button></div>`).join('')||'<div class="empty">没有可推荐的失败动作。</div>'}</div></div><p class="small-print report-disclosure">${rec.source==='self'?'手动记录；未进行姿态检测或质量评价。':'模拟训练报告，非真实动作识别结果。'}</p>`} function renderHistory(){let ex=$('filterExercise').value,source=$('filterSource').value,q=$('searchHistory').value.trim();let rows=allRecords().filter(r=>(ex==='all'||r.exercise===ex||r.plan?.some(p=>p.exercise===ex))&&(source==='all'||r.source===source)&&(!q||`${r.date} ${planName(r)}`.includes(q)));$('historyRows').innerHTML=rows.length?rows.map(r=>{let s=stats(r);return `<tr><td>${esc(r.date)}</td><td><b>${planName(r)}</b></td><td>${s.n} 次</td><td>${s.rate===null?'—':s.rate+'%'}</td><td><span class="tag demo">${r.source==='sample'?'示例':r.source==='self'?'手动':'模拟'}</span></td><td><button class="text-link" data-record="${r.id}">查看报告 →</button></td></tr>`}).join(''):'<tr><td colspan="6" class="empty">没有符合条件的训练记录。</td></tr>'};function renderReplay(){let r=activeRecord||allRecords()[0];activeRecord=r;replayIndex=Math.max(0,Math.min(replayIndex,r.reps.length-1));let rep=r.reps[replayIndex];replayPos=rep?rep.start_ms:0;$('replaySubtitle').textContent=`${r.date} · ${planName(r)} · ${r.source==='sample'?'示例':r.source==='self'?'手动':'模拟'}动作区间`;$('replayCount').textContent=r.reps.length+' 次';let groups=[...new Set(r.reps.map(x=>x.set_id||'legacy'))];let group=rep?.set_id||'legacy';$('replayGroup').innerHTML=groups.map(g=>{let x=r.reps.find(y=>(y.set_id||'legacy')===g),m=g.match(/^set-(\d+)-(\d+)$/);return `<option value="${esc(g)}" ${g===group?'selected':''}>${EX[x.exercise||r.exercise].name}${m?' · 第 '+m[2]+' 组':''}</option>`}).join('');$('replayGroup').disabled=!groups.length;let key=g=>g==='legacy'?'legacy':g.split('-')[1],keys=[...new Set(groups.map(key))],cur=key(group);$('replayExercise').innerHTML=keys.map(k=>{let x=r.reps.find(y=>key(y.set_id||'legacy')===k);return `<option value="${esc(k)}" ${k===cur?'selected':''}>${k==='legacy'?'':String(+k+1).padStart(2,'0')+' · '}${esc(EX[x.exercise||r.exercise].name)}</option>`}).join('');$('replayExercise').disabled=!keys.length;$('replayGroupButtons').innerHTML=groups.filter(g=>key(g)===cur).map(g=>`<button class="${g===group?'active':''}" data-group="${esc(g)}">第 ${g==='legacy'?1:g.split('-')[2]} 组</button>`).join('');$('replaySlider').max=Math.max(1,r.seconds*1000,r.reps.at(-1)?.end_ms||0);$('replayDuration').textContent=duration(Number($('replaySlider').max)/1000);$('replayRepStrip').innerHTML=r.reps.map((x,i)=>(x.set_id||'legacy')===group?`<button class="rep ${x.quality} ${i===replayIndex?'selected':''}" data-replay="${i}">${i+1}</button>`:'').join('');$('replayDetail').innerHTML=rep?`<span class="tag ${rep.quality==='pass'?'good':rep.quality==='fail'?'bad':'unknown'}">${qualityLabel(rep.quality)}</span><h3>第 ${rep.completed_index} 次 · ${EX[rep.exercise||r.exercise].name} · ${esc(rep.reason)}</h3><p>${duration(rep.start_ms/1000)} — ${duration(rep.end_ms/1000)}</p><p style="margin-top:10px">${rep.quality==='fail'?esc(ruleOf(rep,r.exercise).cue):rep.quality==='unknown'?'观测不足，不能形成可靠结论。':'本检查范围内未发现对应错误。'}</p>${rep.quality==='fail'?'<p class="advice-source">观测依据：'+esc(ruleOf(rep,r.exercise).basis)+'</p>':''}`:'<h3>无动作片段</h3><p>本次训练没有已完成动作。</p>';$('prevRep').disabled=replayIndex<=0;$('nextRep').disabled=replayIndex>=r.reps.length-1;$('playReplay').disabled=!rep||r.source==='self';updateReplay()};function updateReplay(){let r=activeRecord||allRecords()[0];$('replaySlider').value=replayPos;$('replayTime').textContent=duration(replayPos/1000)+' / '+duration(Number($('replaySlider').max)/1000);let rep=r.reps[replayIndex],p=rep&&replayPos>=rep.start_ms&&replayPos<rep.end_ms&&((replayPos-rep.start_ms)%(rep.end_ms-rep.start_ms)>(rep.end_ms-rep.start_ms)/2)?1:0;$('replayFigure').innerHTML=r.source==='self'?'<div style="padding:32px;text-align:center;color:var(--muted)">手动记录，无实际录像或动作轨迹</div>':rep&&replayPos>=rep.start_ms&&replayPos<=rep.end_ms?poseSVG(rep.exercise||r.exercise,p):'<div style="padding:32px;text-align:center;color:#a0a3a0">此时间点没有动作片段</div>'};function stopReplay(){clearInterval(replayTimer);replayTimer=null;$('playReplay').textContent='播放示意'};function renderLibrary(){let x=EX[libExercise];$('libraryTitle').textContent=x.name+' · '+x.en;$('libraryType').textContent=typeLabel(x.type)+' · '+x.regions.join(' / ');$('libraryTips').innerHTML=x.tips.map(t=>`<li><span class="dot"></span>${esc(t)}</li>`).join('');$('libraryView').textContent=x.view;$('libraryLogicIntro').textContent='';$('libraryLogicList').innerHTML=(x.catalogOnly?[]:checks(libExercise)).map(r=>`<li><b>${esc(r.name)}</b>${esc(r.cue)}</li>`).join('');$('libraryLogicNote').textContent=x.catalogOnly?'':'仅在相应机位与关键点可见时判断。'};document.addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;if(b.dataset.route){let r=b.dataset.route;if(r==='prepare'&&current)r='training';route(r)}if(b.dataset.exercise){selected=b.dataset.exercise;mode='manual';plan=[{exercise:selected,sets:3,target:10,view:'side'}];route('prepare')}if(b.dataset.select){selected=b.dataset.select;renderChoices()}if(b.dataset.lib){libExercise=b.dataset.lib;renderLibrary();$('exerciseDetail').scrollIntoView({behavior:'smooth',block:'start'})}if(b.dataset.record){chooseRecord(b.dataset.record)}if(b.dataset.replay!==undefined){stopReplay();replayIndex=Number(b.dataset.replay);if(lastRoute==='replay'){let y=window.scrollY;renderReplay();window.scrollTo({top:y,behavior:'instant'})}else{route('replay')}}if(b.dataset.setting){let k=b.dataset.setting;settings[k]=!settings[k];b.classList.toggle('on',settings[k]);b.setAttribute('aria-checked',String(settings[k]));try{localStorage.setItem('movesight-settings',JSON.stringify(settings))}catch{};toast('偏好已更新')}});$('themeToggle').onclick=()=>{settings.theme=settings.theme==='light'?'dark':'light';applyTheme();saveSettings();if(lastRoute==='replay')updateReplay();if(lastRoute==='training')renderTraining()};$('modeAuto').onclick=()=>setMode('auto');$('modeManual').onclick=()=>setMode('manual');$('addExercise').onclick=()=>{if(plan.length<12){plan.push({exercise:plan.at(-1).exercise==='squat'?'pushup':'squat',sets:2,target:6,view:'side'});renderChoices()}};$('planRows').addEventListener('input',e=>{let k=e.target.dataset.plan;if(k){let p=plan[+e.target.dataset.i];p[k]=['exercise','view'].includes(k)?e.target.value:e.target.valueAsNumber;if(k==='exercise'){delete p.weight;if(mode==='manual')selected=p.exercise;renderChoices()}else updatePlanTotal()}});$('prepText').onchange=()=>{settings.text=$('prepText').checked;saveSettings()};$('prepVoice').onchange=()=>{settings.voice=$('prepVoice').checked;saveSettings()};$('planRows').addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;let i=+b.dataset.i;if(b.dataset.step){let k=b.dataset.key,p=plan[i];p[k]=Math.max(1,Math.min(k==='sets'?10:50,(Number(p[k])||1)+Number(b.dataset.step)));renderChoices();return}if(b.dataset.move){let j=i+Number(b.dataset.move);if(j>=0&&j<plan.length){[plan[i],plan[j]]=[plan[j],plan[i]];renderChoices()}return}if(b.dataset.remove!==undefined&&plan.length>1){plan.splice(+b.dataset.remove,1);renderChoices()}});$('view').onchange=updateViewAdvice;$('matchActions').onclick=e=>{if(!current)return;let id=e.target.id;if(id==='confirmView'&&current.state==='viewcheck'){current.state=current.mode==='auto'&&current.source!=='self'?'matching':'active';current.matchLeft=3;current.cycleTick=0}else if(id==='simulateConflict'&&current.state==='matching'){current.state='uncertain'}else if(id==='confirmMatch'&&current.state==='uncertain'){current.state='active';current.cycleTick=0}else if(id==='manualMatch'&&current.state==='uncertain'){current.mode='manual';current.state='active';current.cycleTick=0}renderTraining()};$('manualTakeover').onclick=()=>{let c=current;if(!c||c.state==='finished')return;c.mode='manual';if(c.state==='rest'){c.state='between';c.paused=false}else if(['matching','uncertain'].includes(c.state)){c.state='active';c.cycleTick=0;c.paused=false}renderTraining()};$('cameraBtn').onclick=()=>camera();$('sessionInput').onchange=updateInputHint;$('startDemo').onclick=start;$('pauseBtn').onclick=()=>{if(!current)return;current.paused=!current.paused;if(current.paused&&current.state==='active'){forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;current.cycleTick=0;current.phase=0}renderTraining()};function closeGroup(c){let k='set-'+c.planIndex+'-'+c.set;if(!c.groupOutcomes[k])c.groupOutcomes[k]=c.setCount?'partial':'skipped'}
function manualAdvance(exercise=false){let c=current;if(!c||c.state==='finished'||exercise&&c.planIndex>=c.plan.length-1)return;let remaining=exercise?c.sets-c.set:0,partial=c.setCount<c.target&&!c.groupOutcomes['set-'+c.planIndex+'-'+c.set];if((partial||remaining)&&!confirm((partial?'本组尚未达到目标，已完成 '+c.setCount+' 次将保留。':'')+(remaining?' 将跳过本动作剩余 '+remaining+' 组。':'')+' 确认继续？'))return;closeGroup(c);if(exercise){for(let g=c.set+1;g<=c.sets;g++)c.groupOutcomes['set-'+c.planIndex+'-'+g]='skipped';c.set=c.sets}nextStep();if(c.state==='finished')stop()}
$('nextSet').onclick=()=>manualAdvance();$('nextExercise').onclick=()=>manualAdvance(true);$('stopBtn').onclick=()=>{if(current&&current.state!=='finished'&&!confirm('结束本次训练？已记录次数会保留，未完成组不会计为完成。'))return;stop()};
$('manualRep').onclick=()=>{let c=current;if(!c||c.source!=='self'||c.state!=='active'||c.paused||c.setCount>=c.target)return;let end=Math.max((c.lastManualEnd||0)+1,Math.round(performance.now()-c.sessionStart)),start=c.lastManualEnd??Math.max(0,end-1);let r={exercise:c.exercise,rep_id:'rep-'+(c.reps.length+1),attempt_index:c.reps.length+1,completed_index:c.reps.length+1,state:'completed',quality:'unknown',reason:'手动记录，未检测质量',start_ms:start,end_ms:end,set_id:'set-'+c.planIndex+'-'+c.set,view:c.view};c.lastManualEnd=end;c.reps.push(r);c.setCount++;if(c.setCount>=c.target)setComplete();renderTraining()};
document.querySelectorAll('[data-view-mode]').forEach(b=>b.onclick=()=>setView(b.dataset.viewMode));$('trainCamera').onclick=()=>camera();$('selfOpen').onclick=()=>camera();$('trainDevice').onchange=()=>camera($('trainDevice').value,true);$('mirrorView').onchange=()=>{window.MoveSightDevices.set({mirror:$('mirrorView').checked});applyDevicePrefs();syncCamera()};$('demoSpeed').onchange=()=>{demoSpeed=+$('demoSpeed').value;$('demoTiming').textContent='示范：动作 '+(2/demoSpeed).toFixed(1)+' 秒 · 返回 '+(2/demoSpeed).toFixed(1)+' 秒'};$('demoPlay').onclick=()=>{demoPlaying=!demoPlaying;$('demoPlay').textContent=demoPlaying?'暂停示范':'播放示范'};$('filterSource').add(new Option('手动记录','self'));$('filterExercise').innerHTML='<option value="all">全部动作</option>'+Object.entries(EX).map(([k,v])=>`<option value="${k}">${v.name}</option>`).join('');$('filterExercise').onchange=renderHistory;$('filterSource').onchange=renderHistory;$('searchHistory').oninput=renderHistory;$('prevRep').onclick=()=>{stopReplay();replayIndex--;renderReplay()};$('nextRep').onclick=()=>{stopReplay();replayIndex++;renderReplay()};$('replayExercise').onchange=()=>{let k=$('replayExercise').value,i=activeRecord.reps.findIndex(x=>(x.set_id?x.set_id.split('-')[1]:'legacy')===k);if(i>=0){stopReplay();replayIndex=i;renderReplay()}};$('replayGroupButtons').onclick=e=>{let g=e.target.closest('[data-group]')?.dataset.group;if(g){$('replayGroup').value=g;$('replayGroup').onchange()}};$('replayGroup').onchange=()=>{stopReplay();let i=activeRecord?.reps.findIndex(x=>(x.set_id||'legacy')===$('replayGroup').value);if(i>=0){replayIndex=i;renderReplay()}};$('replaySlider').oninput=()=>{stopReplay();let t=Number($('replaySlider').value),i=activeRecord?.reps.findIndex(x=>t>=x.start_ms&&t<x.end_ms);if(i>=0&&i!==replayIndex){replayIndex=i;renderReplay()}replayPos=t;updateReplay()};$('playReplay').onclick=()=>{if(replayTimer){stopReplay();return}let rep=activeRecord?.reps[replayIndex];if(!rep)return;if(replayPos<rep.start_ms||replayPos>=rep.end_ms)replayPos=rep.start_ms;$('playReplay').textContent='暂停';replayTimer=setInterval(()=>{replayPos+=100;if(replayPos>=rep.end_ms){replayPos=rep.end_ms;stopReplay()}updateReplay()},100)};$('libraryStart').onclick=()=>{selected=libExercise;mode='manual';plan=[{exercise:selected,sets:3,target:10,view:'side'}];if(EX[selected].catalogOnly)$('sessionInput').value='self';route('prepare');$('sessionInput').dispatchEvent(new Event('change'))};$('clearData').onclick=()=>{if(confirm('确定清除本机演示训练记录？')){saved=[];activeRecord=null;let persisted=save();toast(persisted?'本地记录已清除':'已清除本页记录；浏览器存储不可用')}};window.addEventListener('hashchange',()=>route(location.hash.slice(1)));window.addEventListener('beforeunload',stopCamera);document.querySelectorAll('[data-setting]').forEach(b=>{b.classList.toggle('on',settings[b.dataset.setting]);b.setAttribute('aria-checked',String(settings[b.dataset.setting]))});$('importPlan').onclick=()=>{if($('planImport').value)loadPlan($('planImport').value);else toast('请选择一个训练计划')};$('saveCurrentPlan').onclick=savePlanFromPrepare;$('calPrev').onclick=()=>{calMonth=new Date(calMonth.getFullYear(),calMonth.getMonth()-1,1);renderCalendar()};$('calNext').onclick=()=>{calMonth=new Date(calMonth.getFullYear(),calMonth.getMonth()+1,1);renderCalendar()};$('calToday').onclick=()=>{calMonth=new Date();calSelected=new Date();if(!schedEdit)$('scheduleInputDate').value=dateKey(calSelected);renderCalendar()};['once','weekly','template'].forEach(k=>$('kind'+k[0].toUpperCase()+k.slice(1)).onclick=()=>{schedKind=k;renderSched()});$('scheduleAdd').onclick=()=>{if(schedPlan.length<12){schedPlan.push({exercise:'pushup',sets:3,target:10,view:'side'});renderSched()}};$('scheduleNew').onclick=newSched;$('scheduleSave').onclick=saveSched;$('scheduleRows').addEventListener('input',e=>{let k=e.target.dataset.sched;if(k){let p=schedPlan[+e.target.dataset.i];p[k]=['sets','target','weight'].includes(k)?e.target.valueAsNumber:e.target.value;if(k==='exercise'){delete p.weight;renderSched()}}});$('libraryRegion').onchange=renderLibraryCards;$('librarySearch').oninput=renderLibraryCards;document.addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;if(b.dataset.cal){calSelected=new Date(b.dataset.cal+'T00:00:00');calMonth=new Date(calSelected);if(!schedEdit)$('scheduleInputDate').value=dateKey(calSelected);renderCalendar()}if(b.dataset.weekday!==undefined){let d=+b.dataset.weekday;schedDays=schedDays.includes(d)?schedDays.filter(x=>x!==d):[...schedDays,d];renderSched()}if(b.dataset.schedremove!==undefined&&schedPlan.length>1){schedPlan.splice(+b.dataset.schedremove,1);renderSched()}if(b.dataset.loadplan)loadPlan(b.dataset.loadplan);if(b.dataset.editplan)editSched(b.dataset.editplan);if(b.dataset.deleteplan&&confirm('删除此训练计划？')){planStore=planStore.filter(x=>x.id!==b.dataset.deleteplan);persistPlans();if(schedEdit===b.dataset.deleteplan)newSched();renderCalendar()}if(b.dataset.libfilter){libFilter=b.dataset.libfilter;document.querySelectorAll('[data-libfilter]').forEach(x=>x.classList.toggle('active',x===b));renderLibraryCards()}if(b.dataset.lib)renderLibraryCards();if(b.dataset.report!==undefined){reportFilter=b.dataset.report;renderAnalysis()}});function openAdvice(selectMode=false){let ex=current?.exercise||plan[0].exercise,view=current?.view||'side';$('adviceTitle').textContent=EX[ex].name+' · 纠错与调整';$('adviceHint').textContent=selectMode?'选择一项模拟错误，下一次完整动作将记录该问题。':'检查项与建议示例；真实识别尚未接入。';$('adviceBody').innerHTML=checks(ex).map(r=>adviceHTML(r)+(selectMode?`<button class="btn outline small" data-demo-rule="${r.id}" ${r.views.includes(view)?'':'disabled'}>${r.views.includes(view)?'模拟此错误':'当前机位不适用'}</button>`:'')).join('');$('adviceDialog').showModal()};$('demoError').onclick=()=>{if(!current||current.state!=='active'||current.paused){toast('请在训练进行时体验纠错');return}openAdvice(true)};$('adviceBody').onclick=e=>{let id=e.target.closest('[data-demo-rule]')?.dataset.demoRule;if(!id||!current||current.state!=='active'||current.paused)return;forcedRule=checks(current.exercise).find(r=>r.id===id);if(!forcedRule)return;forcedQuality='fail';showCorrection(current.exercise,forcedRule);$('adviceDialog').close();toast('下一次完整动作将记录此模拟错误')};$('adviceClose').onclick=()=>$('adviceDialog').close();$('demoUnknown').onclick=()=>{if(!current||current.state!=='active'||current.paused){toast('请在训练进行时体验');return}forcedQuality='unknown';forcedRule=null;$('correctionAlert').hidden=true;toast('下一次完整动作将记录为无法判断')};$('dismissCorrection').onclick=()=>{$('correctionAlert').hidden=true;correctionUntil=0};$('trainingAdvice').onclick=()=>openAdvice(false);function setSettingsTab(tab){if(tab!=='camera'){if($('settings-camera-panel').classList.contains('active'))stopCamera();stopDeviceMic();}document.querySelectorAll('.settings-tab').forEach(b=>{let on=b.dataset.settingsTab===tab;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on))});document.querySelectorAll('.settings-section').forEach(s=>s.classList.toggle('active',s.id==='settings-'+tab+'-panel'));if(tab==='camera'){applyDevicePrefs();refreshDeviceChoices()}}document.querySelectorAll('[data-settings-tab]').forEach(b=>b.onclick=()=>setSettingsTab(b.dataset.settingsTab));document.querySelectorAll('[data-open-settingstab]').forEach(b=>b.onclick=()=>{route('settings');setSettingsTab(b.dataset.openSettingstab)});function photoUnavailable(){$('heroPhoto').classList.add('failed');}$('heroPhoto').addEventListener('error',photoUnavailable);if($('heroPhoto').complete&&!$('heroPhoto').naturalWidth)photoUnavailable();const originalCover=$('heroPhoto').src;try{let savedCover=localStorage.getItem('movesight-cover');if(savedCover){$('heroPhoto').src=savedCover;$('heroPhoto').alt='个人训练照片'}}catch{};$('coverFile').onchange=()=>{let f=$('coverFile').files[0];if(!f)return;if(!f.type.startsWith('image/')||f.size>10*1024*1024){toast('请选择不超过 10MB 的图片');return}let reader=new FileReader();reader.onload=()=>{let im=new Image();im.onload=()=>{let cv=document.createElement('canvas'),scale=Math.min(1,1600/Math.max(im.width,im.height));cv.width=Math.round(im.width*scale);cv.height=Math.round(im.height*scale);cv.getContext('2d').drawImage(im,0,0,cv.width,cv.height);let data=cv.toDataURL('image/jpeg',.85);$('heroPhoto').src=data;$('heroPhoto').alt='个人训练照片';try{localStorage.setItem('movesight-cover',data);toast('封面已保存')}catch{toast('封面已更换，本次页面有效')}};im.onerror=()=>toast('无法读取该图片');im.src=reader.result};reader.readAsDataURL(f)};  const devicePrefs=window.MoveSightDevices;
function applyDevicePrefs(){
 const d=devicePrefs.get();
 for(const id of ['deviceMirror','mirrorView','livePrepMirror','preflightMirror'])if($(id))$(id).checked=d.mirror;
 for(const id of ['deviceView','liveView','preflightView'])if($(id))$(id).value=d.view;
 for(const id of ['deviceTrainingCamera','liveCamera','preflightCamera'])if($(id))$(id).value='0';
 for(const [id,key] of [['deviceFrameGuide','guide'],['deviceRecording','recording'],['liveRecording','recording'],['deviceFeedbackText','feedbackText'],['liveFeedbackText','feedbackText'],['deviceFeedbackVoice','feedbackVoice'],['liveFeedbackVoice','feedbackVoice'],['deviceFlowVoice','flowVoice'],['liveFlowVoice','flowVoice']])if($(id))$(id).checked=d[key];
 document.querySelectorAll('#cameraPreview .frame-guide,#deviceGuide,#preflightDialog .frame-guide').forEach(e=>e.hidden=!d.guide);
 for(const id of ['cameraVideo','deviceVideo','preflightVideo','trainVideo','cameraExactPreview','deviceExactPreview','preflightExactPreview'])$(id).style.transform=d.mirror?'scaleX(-1)':'none';
 const mic=$('deviceMicSelect');if(d.micId&&!Array.from(mic.options).some(o=>o.value===d.micId))mic.add(new Option('已保存的麦克风',d.micId));mic.value=d.micId;
 const selected=$('deviceCamera');if(d.deviceId&&!Array.from(selected.options).some(o=>o.value===d.deviceId))selected.add(new Option('已保存的摄像头',d.deviceId));selected.value=d.deviceId;
 $('deviceBusy').hidden=!current;$('devicePreview').disabled=!!current;$('deviceMic').disabled=!!current;
}
let deviceMicStream=null,deviceMicCtx=null,deviceMicEpoch=0,deviceMicRAF=0;
async function refreshDeviceChoices(){try{const ds=await navigator.mediaDevices.enumerateDevices(),d=devicePrefs.get();for(const [id,kind,key,label] of [['deviceCamera','videoinput','deviceId','摄像头'],['deviceMicSelect','audioinput','micId','麦克风']]){const select=$(id);select.replaceChildren(new Option('系统默认'+label,''));ds.filter(x=>x.kind===kind&&x.deviceId&&x.deviceId!=='default').forEach((x,i)=>select.add(new Option(x.label||label+' '+(i+1),x.deviceId)));if(d[key]&&!Array.from(select.options).some(o=>o.value===d[key]))select.add(new Option('已保存的'+label,d[key]));select.value=d[key];}}catch{}}
function stopDeviceMic(){deviceMicEpoch++;cancelAnimationFrame(deviceMicRAF);deviceMicStream?.getTracks().forEach(t=>t.stop());deviceMicCtx?.close().catch(()=>{});deviceMicStream=deviceMicCtx=null;$('deviceMicMeter').hidden=true;$('deviceMic').textContent='测试麦克风';$('deviceMicLevel').value=0;}
async function testDeviceMic(){if(current)return;if(deviceMicStream){stopDeviceMic();return}let token=++deviceMicEpoch;try{let m=await navigator.mediaDevices.getUserMedia({audio:devicePrefs.get().micId?{deviceId:{exact:devicePrefs.get().micId}}:true,video:false});if(token!==deviceMicEpoch||lastRoute!=='settings'||!$('settings-camera-panel').classList.contains('active')){m.getTracks().forEach(t=>t.stop());return}deviceMicStream=m;m.getTracks().forEach(t=>t.onended=()=>{if(deviceMicStream===m)stopDeviceMic()});refreshDeviceChoices();let ctx=new AudioContext();deviceMicCtx=ctx;let an=ctx.createAnalyser();an.fftSize=1024;ctx.createMediaStreamSource(m).connect(an);await ctx.resume();if(token!==deviceMicEpoch)return;let samples=new Float32Array(an.fftSize);$('deviceMicMeter').hidden=false;$('deviceMicStatus').textContent='正在检测本机音量';$('deviceMic').textContent='停止测试';function update(){if(token!==deviceMicEpoch)return;an.getFloatTimeDomainData(samples);$('deviceMicLevel').value=Math.min(1,Math.sqrt(samples.reduce((n,x)=>n+x*x,0)/samples.length)*5);deviceMicRAF=requestAnimationFrame(update)}update();}catch(e){if(token===deviceMicEpoch){stopDeviceMic();toast('麦克风不可用，请检查权限。')}}}
function wireDevicePreferences(){
 const pairs=[['deviceView','view','value'],['deviceMirror','mirror','checked'],['deviceFrameGuide','guide','checked'],['deviceRecording','recording','checked'],['deviceFeedbackText','feedbackText','checked'],['deviceFeedbackVoice','feedbackVoice','checked'],['deviceFlowVoice','flowVoice','checked'],['deviceCamera','deviceId','value'],['deviceMicSelect','micId','value']];
 for(const [id] of pairs)$(id).onchange=()=>$('deviceSaved').textContent='有未保存的更改';
 $('deviceSave').onclick=()=>{
  try{devicePrefs.set({...Object.fromEntries(pairs.map(([id,key,field])=>[key,$(id)[field]])),camera:0},true);}
  catch{$('deviceSaved').textContent='保存失败，请检查浏览器存储权限';return;}
  stopDeviceMic();applyDevicePrefs();$('deviceSaved').textContent='偏好已保存';
 };
 $('devicePreview').onclick=()=>camera($('deviceCamera').value);$('deviceMic').onclick=testDeviceMic;
 $('deviceReset').onclick=()=>{stopCamera();stopDeviceMic();devicePrefs.set(devicePrefs.defaults);applyDevicePrefs();$('deviceSaved').textContent='已恢复默认';refreshDeviceChoices()};
 $('prepDeviceSettings').onclick=()=>{$('deviceBackToTraining').hidden=false;route('settings');setSettingsTab('camera');applyDevicePrefs()};
 $('deviceBackToTraining').onclick=e=>{e.preventDefault();$('deviceBackToTraining').hidden=true;route('prepare')};
 $('resetReminders').onclick=()=>{devicePrefs.set({skipPreflight:false});toast('已恢复训练前检查提醒')};
 document.addEventListener('click',e=>{const b=e.target.closest('[data-help]');if(b){e.preventDefault();devicePrefs.help(b.dataset.help)}});
 $('deviceHelpClose').onclick=()=>$('deviceHelpDialog').close();
 window.addEventListener('pagehide',()=>{stopDeviceMic();stopCamera()});
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&lastRoute==='settings'){stopDeviceMic();stopCamera()}});
 applyDevicePrefs();
}
wireDevicePreferences();
heroPlaying=false;$('heroMotion').hidden=true;document.querySelector('.hero-image').hidden=false;newSched();refreshImport();applyTheme();setSettingsTab('prefs');exerciseCards('homeExercises');exerciseCards('libraryExercises',true);// Integration surface: keep D's prototype flow, bind only real sessions to Python.
if(window.MoveSightBridge){
  const bridge=window.MoveSightBridge;
const legacy={renderTraining,renderAnalysis,renderHistory,renderReplay,updateReplay,stopReplay,route,stop,qualityLabel,renderChoices,updateHome,chooseRecord,syncCamera};
  const ui={
    get current(){return current},get activeRecord(){return activeRecord},get plan(){return plan},get mode(){return mode},
    get lastRoute(){return lastRoute},get replayIndex(){return replayIndex},get replayPos(){return replayPos},get reportFilter(){return reportFilter},
    setReplayPos(t){replayPos=t},openRep(i){replayIndex=i;route('replay')},duration,toast,allRecords,deletedRecord(){activeRecord=null;try{sessionStorage.removeItem('movesight-live-report')}catch{};route('history')},
    route(r){route(r)},stopCamera(){stopCamera()},previewCamera(){return camera()},syncCamera(){syncCamera()},devicePrefs(){applyDevicePrefs()},renderTraining(){renderTraining()},
    begin(c){clearInterval(timer);timer=null;stopCamera();current=c;setView('both');route('training')},
    finish(rec){clearInterval(timer);timer=null;current=null;activeRecord=rec;reportFilter='all';try{sessionStorage.setItem('movesight-live-report',rec.id)}catch{};route('analysis')},
    recordsChanged(){
      let preferred;try{preferred=sessionStorage.getItem('movesight-live-report')}catch{}
      const found=(window.MoveSightLiveRecords||[]).find(r=>r.id===(activeRecord?.source==='live'?activeRecord.id:preferred));
      if(found)activeRecord=found;
      if(lastRoute==='history')renderHistory();if(lastRoute==='home')updateHome();if(lastRoute==='analysis')renderAnalysis();if(lastRoute==='replay')renderReplay();
    }
  };
  renderTraining=function(){legacy.renderTraining();bridge.afterTraining()};
  renderAnalysis=function(){legacy.renderAnalysis();bridge.afterAnalysis()};
  renderHistory=function(){legacy.renderHistory();bridge.afterHistory()};
  updateHome=function(){legacy.updateHome();bridge.afterHome()};
  renderReplay=function(){legacy.renderReplay();bridge.afterReplay()};
  updateReplay=function(){if(activeRecord?.source==='live'){bridge.updateReplay()}else legacy.updateReplay()};
  stopReplay=function(){legacy.stopReplay();if(activeRecord?.source==='live')bridge.resetReplay()};
  stop=function(){if(current?.source==='live')return bridge.end();return legacy.stop()};
  route=function(r,opts){bridge.onRoute(lastRoute,r);return legacy.route(r,opts)};
  renderChoices=function(){legacy.renderChoices();bridge.modeChanged()};
  syncCamera=function(){legacy.syncCamera();bridge.afterTraining()};
  chooseRecord=function(id,go){let rec=allRecords().find(x=>x.id===id);try{if(rec?.source==='live')sessionStorage.setItem('movesight-live-report',id);else sessionStorage.removeItem('movesight-live-report')}catch{};legacy.chooseRecord(id,go)};
  qualityLabel=function(q){let r=current?.source==='live'?current:!current&&['analysis','replay'].includes(lastRoute)&&activeRecord?.source==='live'?activeRecord:null;return r?bridge.quality(q,r.experimental):legacy.qualityLabel(q)};
  bridge.attach(ui);
}
route(location.hash.slice(1)||'home')})();
