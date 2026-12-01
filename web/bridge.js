/* D's design stays in index.html. This adapter binds its UI to real A/B/C results. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const terminal = new Set(['completed','stopped','ended','error','interrupted']);
  const phases = {ready:'准备 / 顶端',lowering:'下降',turning:'底部转向',rising:'上升',unknown:'无法判断'};
  const checkNames = {squat_depth:'深蹲深度',squat_torso_control:'躯干控制',pushup_range:'俯卧撑幅度',pushup_trunk_control:'身体直线'};
  const reasons = {RULE_NOT_VALIDATED:'规则尚未验证，保留判断',NO_PERSON:'未检测到人体',LOW_VISIBILITY:'关键点不清晰或被遮挡',LOW_PRESENCE:'关键点可信度不足',OUT_OF_FRAME:'请让全身进入画面',JOINT_OUT_OF_FRAME:'关节超出画面',SMALL_SUBJECT:'人体过小',LOW_LIGHT:'光线偏暗',UNSUPPORTED_VIEW:'正面或未确认机位暂不计数，请使用确认的身体侧面',INITIAL_POSITION_REQUIRED:'请先保持起始伸直姿势约半秒',TRACKING_GAP:'关键点中断，当前尝试中止',INSUFFICIENT_WINDOW:'有效观察不足',INSUFFICIENT_BASELINE:'缺少稳定的起始姿势',UNSTABLE_BASELINE:'起始姿势不稳定',INSUFFICIENT_PHASE_EVIDENCE:'缺少底部阶段证据',BORDERLINE_OR_UNSTABLE_EVIDENCE:'接近阈值或证据不稳定',PAUSED:'暂停时中止',SET_CHANGED:'切组时中止',STOPPED:'结束时中止',SOURCE_LOST:'输入画面中断',TOO_SHORT:'动作过快，未计为完成',CYCLE_TIMEOUT:'动作超时',QUALITY_PENDING:'最终质量结果尚未生成',CAMERA_OPEN_FAILED:'摄像头打开失败，请检查设备连接、编号或占用',MODEL_UNAVAILABLE:'姿态模型无法加载，请检查模型文件和依赖'};
  const escape = text => String(text ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const reason = code => reasons[code] || (code ? `证据不足（${code}）` : '');
  Object.assign(reasons,{TIMESTAMP_INVALID:'视频时间戳缺失或重复，无法继续分析',SOURCE_DECODE_FAILED:'视频解码失败',FILE_OPEN_FAILED:'视频无法打开',UNSUPPORTED_ROTATION:'此视频的旋转信息暂不支持',DEGENERATE_GEOMETRY:'关节投影过短，无法测量',UNRESOLVED_PROJECTED_SEGMENT:'肢段投影不清晰，无法测量',TURNING_WINDOW_UNOBSERVED:'底部转向观察不足',OBSERVATION_WINDOW_UNOBSERVED:'关键观察窗口缺失',VIEW_CHANGED:'动作中机位发生变化',EVALUATION_INCOMPLETE:'动作没有完整结束'});
  const detailText = text => Object.keys(reasons).find(k=>String(text).includes(k)) ? reason(Object.keys(reasons).find(k=>String(text).includes(k))) : String(text || '');
  const quality = (verdict, experimental) => verdict==='not_scored'?'未评分（未完成）':verdict==='unknown'?'无法判断':!experimental?'无法判断（规则未验证）':verdict==='pass'?'实验性规范':'实验性不规范';
  let ui, token='', connected=false, syntheticService=false, activeSid=null, snapshot=null, polling=false, pending=null, uploadId=null, uploadFile=null;
  let replaySession=null, replayVideo=null, replayPlaying=false, replayFrame=null, poseRequest=0, lastPoseRequest=0, lost=0;
  window.MoveSightLiveRecords=[];
  let voiceInput=null,voiceConfirm=null,voiceCommand=null,voiceTail=0,voiceEpoch=0,voiceReply=null,voiceReplyTimer=null,flowTimer=null,ignoredCandidate='';
  const voiceMessage=text=>{if($('liveVoiceStatus'))$('liveVoiceStatus').textContent=text;};
  function blockVoice(keepConfirmation=false){voiceTail=performance.now()+800;voiceEpoch++;if(!keepConfirmation)voiceConfirm=null;voiceInput?.reset();}
  function stopVoice(text){voiceConfirm=null;voiceCommand=null;if(voiceReply){clearTimeout(voiceReplyTimer);voiceReply=null;window.speechSynthesis?.cancel();blockVoice();}voiceInput?.stop(text);if($('liveMicToggle'))$('liveMicToggle').checked=false;}
  const voiceBlocked=()=>!!(voiceReply||flowUtterance||correctionVoice||window.speechSynthesis?.speaking||performance.now()<voiceTail||document.hidden||pending||lost||!realCurrent()||ui.lastRoute!=='training');
  const voiceKey=()=>snapshot?window.MoveSightVoice.stateKey(snapshot)+'|'+voiceEpoch:'';
  let flowEnabled=false, flowPrevious=null, flowUtterance=null, flowGeneration=0;
  function cancelFlow(){clearTimeout(flowTimer);flowGeneration++;if(flowUtterance&&window.speechSynthesis){blockVoice();window.speechSynthesis.cancel();}flowUtterance=null;}
  function flowVoice(){return window.speechSynthesis?.getVoices().find(v=>v.localService&&/^zh(?:-|_|$)/i.test(v.lang));}
  function flowStatus(text){const el=$('liveFlowStatus');if(el)el.textContent=text;}
  function speakFlow(text, guidance=false){
    if(voiceReply||correctionVoice||(guidance&&flowUtterance))return false; // C correction takes precedence over routine flow
    if((guidance?!correctionEnabled:!flowEnabled)||!text||syntheticService||document.hidden)return false;
    const voice=flowVoice();
    if(!voice||!window.SpeechSynthesisUtterance){flowStatus('未找到本地中文语音，继续使用屏幕提示');return;}
    cancelFlow();const generation=flowGeneration;
    const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.lang=voice.lang;utterance.rate=1;
    blockVoice();flowUtterance=utterance;
    utterance.onstart=()=>{if(generation===flowGeneration)flowStatus('正在播报训练流程');};
    utterance.onend=()=>{if(generation===flowGeneration){clearTimeout(flowTimer);flowUtterance=null;blockVoice();flowStatus('流程语音已开启');}};
    utterance.onerror=()=>{if(generation===flowGeneration){clearTimeout(flowTimer);flowUtterance=null;blockVoice();flowStatus('语音不可用，继续使用屏幕提示');}};
    flowTimer=setTimeout(()=>{if(generation===flowGeneration){cancelFlow();flowStatus('播报超时，继续使用屏幕提示');}},15000);
    try{window.speechSynthesis.speak(utterance);return true;}catch(e){cancelFlow();flowStatus('语音不可用，继续使用屏幕提示');}
  }
  function speakVoiceReply(text,confirming=false){
    voiceMessage(text);
    if(!voiceInput?.stream||!flowEnabled||correctionVoice||!flowVoice()||document.hidden||syntheticService)return;
    const saved=confirming?voiceConfirm:null;cancelFlow();blockVoice(true);voiceConfirm=saved;
    const utterance=new SpeechSynthesisUtterance(text);utterance.voice=flowVoice();utterance.lang=utterance.voice.lang;voiceReply=utterance;
    const finish=()=>{if(voiceReply!==utterance)return;clearTimeout(voiceReplyTimer);voiceReply=null;blockVoice(true);if(saved&&voiceConfirm===saved){if(saved.key===window.MoveSightVoice.stateKey(snapshot))saved.until=performance.now()+12000;else voiceConfirm=null;}};
    utterance.onend=finish;utterance.onerror=finish;voiceReplyTimer=setTimeout(()=>{if(voiceReply===utterance){window.speechSynthesis?.cancel();finish();}},15000);try{window.speechSynthesis.speak(utterance);}catch{finish();}
  }
  function observationCue(s){
    if(s.status!=='running')return '';
    const codes=new Set(s.reasons||[]);
    if(codes.has('NO_PERSON'))return '请回到画面中央。';
    if(codes.has('OUT_OF_FRAME')||codes.has('JOINT_OUT_OF_FRAME'))return '请调整摄像头，让全身入镜。';
    if(codes.has('SMALL_SUBJECT'))return '请稍微靠近，同时保持全身入镜。';
    if(codes.has('LOW_LIGHT'))return '请增加照明，让身体轮廓更清楚。';
    if(codes.has('UNSUPPORTED_VIEW'))return '请侧身，并确认靠近摄像头的一侧。';
    if(['LOW_VISIBILITY','LOW_PRESENCE','TRACKING_GAP'].some(code=>codes.has(code)))
      return s.exercise==='pushup'?'请让侧面的肩、肘、手腕和脚踝清楚入镜。':'请让侧面的髋、膝和脚踝清楚入镜。';
    if(codes.has('INITIAL_POSITION_REQUIRED'))return s.exercise==='pushup'?'请先稳住俯卧撑起始姿势。':'请先站直，稍停一下再开始。';
    return '';
  }
  let guidanceKey='', guidanceSince=0, lastGuidance=-Infinity, lastGuidanceKey='';
  function observeGuidance(s){
    const cue=ui.lastRoute==='training'&&correctionEnabled&&s.feedback_voice&&!s.synthetic?observationCue(s):'';
    const key=cue?s.session_id+'|'+s.context_rev+'|'+cue:'';
    const now=performance.now();
    if(key!==guidanceKey){guidanceKey=key;guidanceSince=now;}
    if(!key||now-guidanceSince<2500||now-lastGuidance<(key===lastGuidanceKey?(s.guidance_repeat_seconds??25)*1000:12000))return;
    if(speakFlow(cue,true)){lastGuidance=now;lastGuidanceKey=key;}
  }
  function observeFlow(s){
    const previous=flowPrevious;flowPrevious=s;
    if(['paused','waiting','error','interrupted','stopped','ended','finishing'].includes(s.status))cancelFlow();
    if(flowEnabled&&ui.lastRoute==='training'&&!s.synthetic)speakFlow(window.MoveSightFlowCue(previous,s));
  }
  function setFlow(enabled){
    flowEnabled=!!enabled&&!syntheticService;
    flowPrevious=snapshot;cancelFlow();
    if($('liveFlowToggle'))$('liveFlowToggle').checked=flowEnabled;
    flowStatus(flowEnabled?(flowVoice()?'流程语音已开启':'等待本地中文语音；无语音时保留屏幕提示'):'流程语音已关闭');
  }

  // Browser receipts report observed DOM/audio callbacks, not estimated playback.
  const feedbackClient=crypto.randomUUID();
  let correctionVoice=null, correctionText=null, correctionEnabled=false, correctionGeneration=0;
  const feedbackPost=(sid,payload)=>api('/api/sessions/'+encodeURIComponent(sid)+'/feedback',{method:'POST',json:{...payload,client_id:feedbackClient}});
  function receipt(item,channel,status,reason_code=null){
    return feedbackPost(item.sid,{action:'ack',feedback_id:item.event.feedback_id,channel,status,reason_code});
  }
  function hideCorrection(){
    correctionText=null;
    if($('liveCorrection'))$('liveCorrection').hidden=true;
  }
  function stopCorrectionVoice(reason='USER_CANCELLED'){
    const v=correctionVoice;if(!v)return;
    correctionVoice=null;blockVoice();clearTimeout(v.timer);window.speechSynthesis?.cancel();
    v.chain=v.chain.catch(()=>{}).then(()=>receipt(v,'voice','cancelled',reason)).catch(()=>{});
  }
  function cancelCorrection(reason='CONTEXT_CHANGED'){
    correctionGeneration++;hideCorrection();stopCorrectionVoice(reason);
  }
  function showCorrection(item){
    const el=$('liveCorrection');
    if(!el||document.hidden||ui.lastRoute!=='training')return false;
    el.querySelector('strong').textContent=item.event.text;
    el.querySelector('small').textContent=ui.current?.synthetic?'合成验收 · 非真人':'动作提示 · 实验规则';
    el.hidden=false;correctionText={fid:item.event.feedback_id,rev:item.event.meta.context_rev,until:performance.now()+5000};
    return el.getClientRects().length>0;
  }
  function playCorrection(item){
    const voice=flowVoice();
    if(!voice||!window.SpeechSynthesisUtterance||!correctionEnabled||document.hidden||syntheticService)
      return receipt(item,'voice','failed','LOCAL_VOICE_UNAVAILABLE').catch(()=>{});
    if(correctionVoice||voiceReply)return receipt(item,'voice','cancelled','VOICE_BUSY').catch(()=>{});
    if(performance.now()>=item.deadline)return receipt(item,'voice','cancelled','EXPIRED').catch(()=>{});
    cancelFlow();
    const u=new SpeechSynthesisUtterance(item.event.text);u.voice=voice;u.lang=voice.lang;
    const v={...item,utterance:u,chain:Promise.resolve(),started:false,timer:null};
    blockVoice();correctionVoice=v;
    function finish(status,reason){
      if(correctionVoice!==v)return;
      correctionVoice=null;blockVoice();clearTimeout(v.timer);
      v.chain=v.chain.then(()=>receipt(v,'voice',status,reason)).catch(()=>{});
    }
    u.onstart=()=>{
      if(correctionVoice!==v)return;
      if(performance.now()>=v.deadline){stopCorrectionVoice('EXPIRED');return;}
      v.started=true;clearTimeout(v.timer);
      v.timer=setTimeout(()=>stopCorrectionVoice('DELIVERY_TIMEOUT'),15000);
      v.chain=v.chain.then(()=>receipt(v,'voice','started'));
      v.chain.catch(()=>{if(correctionVoice===v)stopCorrectionVoice('ACK_REJECTED');});
    };
    u.onend=()=>finish(v.started?'completed':'failed',v.started?null:'NO_START_CALLBACK');
    u.onerror=()=>finish('failed','TTS_FAILED');
    v.timer=setTimeout(()=>stopCorrectionVoice('EXPIRED'),Math.max(0,v.deadline-performance.now()));
    try{window.speechSynthesis.speak(u);}catch(e){finish('failed','TTS_FAILED');}
  }
  async function deliverCorrection(s){
    const active=s.feedback_active||[];
    if(correctionText&&(correctionText.rev!==s.context_rev||performance.now()>=correctionText.until))hideCorrection();
    if(correctionVoice&&(!active.includes(correctionVoice.event.feedback_id)||correctionVoice.event.meta.context_rev!==s.context_rev))stopCorrectionVoice('CONTEXT_CHANGED');
    if(s.status!=='running'||pending||document.hidden||ui.lastRoute!=='training'){cancelCorrection();return;}
    const offer=(s.feedback_offers||[]).filter(e=>e.context_rev===s.context_rev).sort((a,b)=>b.priority-a.priority)[0];
    if(!offer)return;
    const sid=s.session_id, generation=correctionGeneration, sent=performance.now();
    let claim;
    try{claim=await feedbackPost(sid,{action:'claim',feedback_id:offer.feedback_id,context_rev:s.context_rev});}catch(e){return;}
    const item={sid,event:claim.event,deadline:sent+claim.remaining_ms};
    if(generation!==correctionGeneration||snapshot?.context_rev!==s.context_rev||activeSid!==sid||pending||document.hidden||ui.lastRoute!=='training'||performance.now()>=item.deadline){
      for(const channel of item.event.channels)await receipt(item,channel,'cancelled','CONTEXT_CHANGED').catch(()=>{});
      return;
    }
    if(item.event.channels.includes('text')){
      const shown=showCorrection(item);
      await receipt(item,'text',shown?'displayed':'cancelled',shown?null:'NOT_VISIBLE').catch(()=>{hideCorrection();});
    }
    if(item.event.channels.includes('voice')){
      if(generation!==correctionGeneration||pending||document.hidden||ui.lastRoute!=='training'||!correctionEnabled)
        await receipt(item,'voice','cancelled','USER_CANCELLED').catch(()=>{});
      else playCorrection(item);
    }
  }
  async function api(path,options={}) {
    const headers = {...(options.headers||{})};
    if (options.method && options.method!=='GET') headers['X-MoveSight-Token']=token;
    if (options.json!==undefined) {headers['Content-Type']='application/json';options.body=JSON.stringify(options.json);delete options.json;}
    const response=await fetch(path,{...options,headers,cache:'no-store'});
    const value=await response.json().catch(()=>({error:`本地服务返回 ${response.status}`}));
    if (!response.ok) throw Error(value.error||`本地请求失败（${response.status}）`);
    return value;
  }
  async function records() {
    const rows=await api('/api/sessions');
    window.MoveSightLiveRecords=rows;
    ui.recordsChanged();
    return rows;
  }
  const previewLease=crypto.randomUUID();
  let previewGeneration=0,previewActive=false,previewTimer=null,previewState=null;
  let previewQueue=Promise.resolve();
  const previewPost=(action,camera,keepalive=false)=>api('/api/camera-preview',{method:'POST',json:{action,camera,lease:previewLease},keepalive});
  function paintPreview(){
    if(!previewActive)return;
    const s=previewState||{status:'opening',detail:'正在连接摄像头'},ready=!!s.jpeg&&s.status==='ready';
    for(const [img,placeholder] of [['cameraExactPreview','camPlaceholder'],['deviceExactPreview','devicePlaceholder'],['preflightExactPreview','preflightPlaceholder']]){
      const el=$(img);el.hidden=!ready;if(ready){const url='data:image/jpeg;base64,'+s.jpeg;if(el.src!==url)el.src=url;}else el.removeAttribute('src');
      el.style.transform=window.MoveSightDevices.get().mirror?'scaleX(-1)':'none';$(placeholder).hidden=ready;
    }
    $('camStatus').textContent=s.detail;$('deviceStatus').textContent=s.detail;
    $('camStatus').className=ready?'tag good':'tag';$('deviceStatus').className=ready?'tag good':'tag';
    $('cameraBtn').textContent='关闭摄像头预览';$('devicePreview').textContent='关闭预览';$('preflightPreview').textContent='关闭预览';
  }
  function clearPreview(){
    for(const id of ['cameraExactPreview','deviceExactPreview','preflightExactPreview']){$(id).hidden=true;$(id).removeAttribute('src');}
    ui.syncCamera();
  }
  function queuePreview(action,camera){
    const job=previewQueue.catch(()=>{}).then(()=>previewPost(action,camera));
    previewQueue=job;
    return job;
  }
  async function stopExactPreview(){
    ++previewGeneration;clearTimeout(previewTimer);previewTimer=null;const was=previewActive;previewActive=false;previewState=null;
    if(was){clearPreview();await queuePreview('stop').catch(()=>{});}
    else await previewQueue.catch(()=>{});
  }
  async function exactPreview(replace=false){
    if(!connected||ui.current)return;
    if(previewActive&&!replace){await stopExactPreview();return;}
    if(previewActive)await stopExactPreview();
    if(ui.current||!(ui.lastRoute==='prepare'&&liveSelected()&&$('liveInput').value==='camera'||ui.lastRoute==='settings'&&$('settings-camera-panel').classList.contains('active')))return;
    ui.stopCamera();const generation=++previewGeneration;previewActive=true;previewState={status:'opening',detail:'正在连接摄像头'};paintPreview();
    const camera=0;
    try{
      const first=await queuePreview('start',camera);
      if(generation!==previewGeneration)return;
      previewState=first;paintPreview();
      const pollFrame=async()=>{if(generation!==previewGeneration||!previewActive)return;try{
        const state=await previewPost('state');
        if(generation!==previewGeneration)return;
        previewState=state;paintPreview();
        if(['error','closed'].includes(state.status)){const message=state.detail;await stopExactPreview();ui.toast(message);return;}
        previewTimer=setTimeout(pollFrame,150);
      }catch(e){if(generation===previewGeneration){await stopExactPreview();ui.toast(e.message);}}};
      previewTimer=setTimeout(pollFrame,100);
    }catch(e){if(generation===previewGeneration){await stopExactPreview();ui.toast(e.message);}}
  }
  function liveSelected(){return $('sessionInput').value==='live';}
  function realCurrent(){return ui.current?.source==='live';}
  function makeCurrent(rec,s) {
    return {...rec,source:'live',exercise:s.exercise||rec.plan[0].exercise,plan:rec.plan,
      mode:s.mode||rec.mode,sets:s.sets||rec.plan[0].sets,target:s.target||rec.plan[0].target,set:s.set||1,setCount:s.set_count||0,
      planIndex:s.plan_index||0,elapsed:s.elapsed||0,paused:s.status==='paused',phase:0,
      state:s.status==='rest'?'rest':s.status==='between'?'between':'active',view:s.view||rec.plan[0].view,
      groupOutcomes:s.group_outcomes||rec.groupOutcomes||{},completedSets:s.completed_sets||0,
      restLeft:s.rest_left||0,reps:rec.reps||[],_snapshot:s};
  }
  function modeChanged() {
    const live=liveSelected();
    $('liveBridge').hidden=!live;
    $('prepVoice').disabled=live;
    $('view').disabled=live;
    document.querySelector('.camera-note').hidden=true;document.querySelector('.camera-view').hidden=live;
    $('viewAdvice').hidden=true;
    $('modeAuto').textContent=live?'自动推进':'自动匹配';$('modeManual').textContent=live?'手动推进':'手动选择';
    document.querySelector('.demo-indicator').innerHTML=live?'<i></i> 真实识别 · 本地服务':'<i></i> 演示模式';
    if(live){$('prepVoice').checked=false;$('modeDesc').textContent=ui.mode==='auto'?'按计划自动推进组次':'由你决定何时进入下一组';}
    $('cameraBtn').disabled=!!ui.current||(live&&$('liveInput').value==='video');
    if(live)$('cameraBtn').textContent=previewActive?'关闭摄像头预览':$('cameraVideo').srcObject?'关闭机位预览':'开启机位预览';
    const locked=realCurrent();
    for(const id of ['sessionInput','modeAuto','modeManual','restSeconds'])$(id).disabled=locked;
    document.querySelectorAll('#liveBridge input,#liveBridge select').forEach(e=>e.disabled=locked);
    $('liveFeedbackVoice').disabled=locked||$('liveInput').value==='video'||syntheticService;
    if(locked)document.querySelectorAll('#planRows input,#planRows select,#planRows button').forEach(e=>e.disabled=true);
    const capability=window.MoveSightDevices.capability($('liveView').value,ui.plan);$('liveViewCapability').textContent=capability.text;$('liveViewCapability').dataset.count=String(capability.count);
    $('liveServiceStatus').hidden=connected;
    $('liveSampleNotice').hidden=!syntheticService;
    const cameraVoice=!syntheticService&&$('liveInput').value==='camera';
    $('liveVoiceHelp').textContent=syntheticService?'示例训练不播报纠错。真人训练请打开摄像头训练入口。':!cameraVoice?'视频分析提供文字反馈。':!flowVoice()?'未检测到浏览器可用的本地中文语音。可在系统中安装中文语音后重开浏览器。':'语音会提示持续的站位问题。开启幅度检查后，也会播报可判定的动作偏差。';
    $('liveVoiceTest').hidden=!cameraVoice||!flowVoice();
    $('startDemo').textContent=live&&syntheticService&&$('liveUploaded').value!=='synthetic'?'打开摄像头训练 →':live&&syntheticService?'开始示例 →':'开始训练 →';
    $('liveServiceStatus').textContent=connected?'':'识别服务未连接，请从动见启动器打开';
    document.querySelector('.plan-footer .small-print').hidden=true;document.querySelector('.plan-options .option-switch').hidden=live;document.querySelectorAll('.plan-options .option-switch').forEach(el=>el.hidden=live);
  }
  async function importVideo() {
    const file=$('liveVideoFile').files[0];
    if(!file)return;
    if(file===uploadFile && uploadId)return;
    if(file.size>1024*1024*1024){ui.toast('请选择不超过 1GB 的视频');return;}
    $('liveUploadHint').textContent='正在导入视频到本机…';
    try{
      const data=await api('/api/uploads',{method:'POST',body:file,headers:{'Content-Type':'application/octet-stream','X-File-Name':encodeURIComponent(file.name)}});
      uploadId=data.id;uploadFile=file;
      const option=new Option(data.name,data.id);$('liveUploaded').prepend(option);$('liveUploaded').value=data.id;
      $('liveUploadHint').textContent='视频已导入本机，不上传到互联网';
    }catch(e){uploadId=null;$('liveUploadHint').textContent=e.message;throw e;}
  }
  function updatePreflight(){
    const cap=window.MoveSightDevices.capability($('liveView').value,ui.plan);
    $('preflightCapability').textContent=cap.text;$('preflightCapability').dataset.count=String(cap.count);
    $('preflightStart').textContent=cap.count?'确认并开始':'确认，仅观察';
    $('preflightSkip').disabled=!cap.count;
  }
  function preflight(){
    if(!ui.current&&syntheticService&&($('liveInput').value!=='video'||$('liveUploaded').value!=='synthetic')){location.assign('http://127.0.0.1:8877/#prepare');return;}
    if(ui.current||!connected||syntheticService||$('liveInput').value==='video')return start();
    const cap=window.MoveSightDevices.capability($('liveView').value,ui.plan);
    if(cap.count&&window.MoveSightDevices.get().skipPreflight)return start();
    ui.devicePrefs();$('preflightSkip').checked=false;updatePreflight();
    $('preflightDialog').showModal();ui.syncCamera();paintPreview();
  }
  async function start() {
    if(ui.current){ui.route('training');return;}
    if(!connected){ui.toast('请先启动本地训练工作台服务');return;}
    const button=$('startDemo');button.disabled=true;
    try{
      if(ui.plan.some(p=>!['squat','pushup'].includes(p.exercise)))throw Error('真实识别仅支持深蹲和俯卧撑。其他动作请选择手动记录。');
      if(!ui.plan.length)throw Error('请先设置训练计划');
      const input=$('liveInput').value;
      if(syntheticService&&(input!=='video'||$('liveUploaded').value!=='synthetic'))throw Error('请从摄像头训练入口开始真人训练');
      if(input==='video'&&$('liveVideoFile').files[0]&&(!uploadId||uploadFile!==$('liveVideoFile').files[0]))await importVideo();
      const selectedUpload=$('liveUploaded').value||uploadId;
      if(input==='video'&&!selectedUpload)throw Error('请先选择并导入一个本地视频');
      const chosenView=$('liveView').value;
      const profile=$('liveAmplitudeMode').value;
      const angle=id=>$(id).valueAsNumber;
      const amplitude=!$('liveExperimental').checked||profile==='preset'?{mode:'preset'}:
        profile==='personal'?{mode:profile,squat_pass:angle('livePersonalAngle'),margin:angle('livePersonalMargin'),view:$('livePersonalView').value}:
        {mode:profile,squat_pass:angle('liveSquatPass'),squat_fail:angle('liveSquatFail'),pushup_pass:angle('livePushupPass'),pushup_fail:angle('livePushupFail')};
      const conf={amplitude,guidance_repeat_seconds:angle('liveGuidanceRepeat'),plan:ui.plan.map(p=>({exercise:p.exercise,sets:+p.sets,target:+p.target,view:p.view==='front'?'front':p.view==='oblique'?'unknown':chosenView})),
        input_kind:input,upload_id:selectedUpload,camera:+$('liveCamera').value,mode:ui.mode,
        rest_seconds:+$('restSeconds').value,count_mode:$('liveCountMode').value,experimental:$('liveExperimental').checked,recording:$('liveRecording').checked,feedback_text:$('liveFeedbackText').checked,feedback_voice:input==='camera'&&$('liveFeedbackVoice').checked};
      await stopExactPreview();ui.stopCamera();
      snapshot=await api('/api/sessions/start',{method:'POST',json:conf});activeSid=snapshot.session_id;setFlow($('liveFlowVoice').checked);correctionEnabled=!!snapshot.feedback_voice;$('liveCorrectionVoice').checked=correctionEnabled;
      const rec=await api(`/api/sessions/${activeSid}`);
      ui.begin(makeCurrent(rec,snapshot));
      await poll();
    }catch(e){ui.toast(detailText(e.message));}finally{button.disabled=false;}
  }
  async function command(action,ask=false,viaVoice=false,repId=null) {
    if(!realCurrent()||pending)return;
    if(ask&&!confirm(action==='stop'?'结束真实训练并保存实际结果？进行中的半次动作不会算作完成。':'继续将关闭当前尝试，并保留已完成次数。确认切换？'))return;
    const sid=activeSid,id=crypto.randomUUID();pending=id;if(viaVoice)voiceCommand={id,action};voiceConfirm=null;if(voiceReply){clearTimeout(voiceReplyTimer);voiceReply=null;window.speechSynthesis?.cancel();blockVoice();}cancelFlow();cancelCorrection('USER_CONTROL');
    try{
      const result=await api(`/api/sessions/${sid}/control`,{method:'POST',json:{action,command_id:id,expected_context_rev:snapshot.context_rev,rep_id:repId}});
      if(result.result==='accepted'){pending=null;if(viaVoice)voiceMessage('结束请求已接受，等待保存报告');}
      afterTraining();
    }catch(e){pending=null;if(viaVoice){voiceCommand=null;voiceMessage('指令失败：'+e.message);}ui.toast(e.message);}
  }
  async function poll() {
    if(!connected||polling)return;
    polling=true;
    try{
      const s=await api('/api/state');lost=0;
      if(s.status==='idle')return;
      if(!activeSid&&!terminal.has(s.status)&&!ui.current){
        activeSid=s.session_id;snapshot=s;
        ui.begin(makeCurrent(await api(`/api/sessions/${activeSid}`),s));
      }
      if(!activeSid||s.session_id!==activeSid)return;
      const completionCue=terminal.has(s.status)&&ui.lastRoute==='training'&&flowEnabled?window.MoveSightFlowCue(flowPrevious,s):null;
      snapshot=s;if(!terminal.has(s.status))observeFlow(s);else {cancelFlow();cancelCorrection('SESSION_ENDED');stopVoice('训练结束，麦克风已关闭');}
      if(pending){const ack=s.control_acks?.find(a=>a.command_id===pending&&a.result!=='pending');if(ack){pending=null;if(voiceCommand?.id===ack.command_id){speakVoiceReply(ack.result==='applied'?'已执行训练指令':'指令未执行：'+(ack.reason||ack.result));voiceCommand=null;}if(ack.result==='rejected')ui.toast(ack.reason);}}
      if(terminal.has(s.status)){
        const sid=activeSid;
        const rec=await api(`/api/sessions/${sid}`);await records();
        rec.status=s.status;rec.detail=s.detail;activeSid=null;pending=null;ui.finish(rec);
        ui.toast(detailText(s.detail));$('liveRunningBar').hidden=true;
        if(completionCue)speakFlow(completionCue);flowPrevious=null;
        return;
      }
      if(realCurrent()){
        const c=ui.current;
        Object.assign(c,{mode:s.mode||c.mode,exercise:s.exercise||c.exercise,sets:s.sets||c.sets,target:s.target||c.target,set:s.set||c.set,
          setCount:s.set_count||0,planIndex:s.plan_index||0,elapsed:s.elapsed||0,paused:s.status==='paused',
          state:s.status==='rest'?'rest':s.status==='between'?'between':'active',view:s.view,
          completedSets:s.completed_sets||0,groupOutcomes:s.group_outcomes||{},restLeft:s.rest_left||0,_snapshot:s});
        if(s.total_completed!==c.reps.length){const rec=await api(`/api/sessions/${activeSid}`);c.reps=rec.reps;}
        ui.renderTraining();
        await deliverCorrection(s);
        observeGuidance(s);
      }
      $('liveRunningBar').hidden=ui.lastRoute==='training';
    }catch(e){
      lost++;stopVoice('连接中断，麦克风已关闭');cancelFlow();cancelCorrection('CONNECTION_LOST');flowPrevious=null;
      if(lost===3&&realCurrent()){ui.toast('本地连接中断；不再更新判断。15 秒无连接后服务会结束训练并释放设备。');afterTraining();}
    }finally{polling=false;}
  }
  function afterTraining() {
    if(!realCurrent()){
      if(previewActive)paintPreview();
      if(ui?.lastRoute==='prepare'&&$('sessionInput')?.value==='live'&&$('livePrepMirror')){$('cameraVideo').style.transform=$('livePrepMirror').checked?'scaleX(-1)':'none';}
      if($('liveFrame')){$('liveFrame').hidden=true;$('liveFrame').removeAttribute('src');}
      if($('liveStale'))$('liveStale').hidden=true;
      if($('liveCoachControls'))$('liveCoachControls').hidden=true;
      if($('liveMirror'))$('liveMirror').hidden=true;if($('liveDiagnostics'))$('liveDiagnostics').hidden=true;if($('liveCandidate'))$('liveCandidate').hidden=true;
      $('trainCamera').disabled=false;$('trainDevice').disabled=false;$('selfOpen').hidden=false;
      return;
    }
    const c=ui.current,s=c._snapshot||snapshot;
    const stateText={preparing:'加载模型中',running:'真实识别中',paused:'分析暂停',rest:'组间休息',between:'本组完成',waiting:'等待画面',finishing:'正在收尾'};
    $('trainModeTag').textContent=`${c.synthetic?'示例训练':'真实识别'} · ${c.input_kind==='video'?'本地视频':'摄像头'}${c.experimental?' · 实验规则':' · 安全默认'}`;
    $('trainModeTag').className='tag good';
    const phase=lost>=3?'连接中断，无法判断':s.status==='running'&&s.motion?phases[s.motion.phase]:stateText[s.status]||'无法判断';
    $('phaseLabel').textContent=phase;$('phaseDetail').textContent=phase;
    $('liveState').textContent=c.synthetic&&s.status==='running'?'正在播放示例':stateText[s.status]||'无法判断';
    $('totalRep').textContent=s.count_mode==='standard'
      ? `${s.total_targets||0} 达标 / ${s.total_completed||0} 完整` : s.total_completed||0;
    const review=$('liveTargetReview'), ids=s.reviewable_targets||[];
    review.hidden=!ids.length || s.count_mode!=='standard';
    review.disabled=!!pending;
    review.onclick=()=>{if(confirm('根据现场观察或回看，确认最早一条待确认动作达到本组幅度目标？'))command('confirm_target',false,false,ids[0]);};
    $('liveTargetAvailability').textContent=s.count_mode==='standard'&&!s.target_available
      ? (!c.experimental?'本次未开启幅度检查。仍会记录完整周期。下次可选按完整动作计数，或开启幅度检查后按达标次数推进。':'当前机位不支持幅度判定，请用确认的侧面机位。') : '';
    const cue=observationCue(s);
    const q=s.last_quality;
    $('qualityDetail').textContent=q?quality(q.overall,c.experimental):'尚无已结束动作结论';
    $('feedbackTitle').textContent=s.status==='rest'?`休息 ${s.rest_left} 秒`:cue?'调整站位':q?'最近一次尝试：'+quality(q.overall,c.experimental):'当前观察';
    const codes=s.reasons||[];
    const qReason=q?.checks?.map(x=>reason(x.reason_code)).filter(Boolean)||[];
    $('feedbackText').textContent=lost>=3?'连接中断，显示的是最后收到的状态。':s.status==='running'?(cue||(codes.length?[...new Set(codes.map(reason))].join('；'):s.motion?.active_rep_id?'当前动作进行中；规范性为上次已结束尝试的结论。':qReason.length?'上次原因：'+[...new Set(qReason)].join('；'):'请保持全身入镜并缓慢完成动作。')):detailText(s.detail);
    document.querySelector('.feedback-box').hidden=false;
    $('stageSource').textContent=`${s.recording_status==='recording'?'本地录像中':s.recording_status==='failed'?'录像失败，分析继续':'未录像'} · ${s.attempts||0} 次尝试`;
    if(c.synthetic)$('stageSource').textContent='示例画面 · 播放结束后自动生成示例报告';
    $('manualTakeover').hidden=false;$('manualTakeover').textContent=(s.mode||c.mode)==='auto'?'切换手动推进':'恢复自动推进';$('manualTakeover').disabled=!!pending||!['running','paused','rest','between','waiting'].includes(s.status);$('liveCoachControls').hidden=false;$('liveFlowToggle').disabled=!!c.synthetic;$('liveCorrectionVoice').disabled=!s.feedback_voice;$('liveMicToggle').disabled=!!c.synthetic||c.input_kind!=='camera';$('liveCorrectionVoice').checked=correctionEnabled;$('matchConsole').hidden=true;$('demoError').disabled=true;$('demoUnknown').disabled=true;
    $('trainCamera').disabled=true;$('trainCamera').textContent='输入由本地服务控制';$('trainDevice').disabled=true;
    $('pauseBtn').disabled=!!pending||!['running','paused','rest','between','waiting'].includes(s.status);
    $('nextSet').disabled=!!pending||!['running','paused','rest','between','waiting'].includes(s.status);
    $('nextExercise').disabled=$('nextSet').disabled||c.planIndex>=c.plan.length-1;
    $('stopBtn').disabled=!!pending||s.status==='finishing';
    $('liveRunningText').textContent=stateText[s.status]||'真实训练进行中';
    let image=$('liveFrame');
    if(!image){image=document.createElement('img');image.id='liveFrame';image.className='live-frame';image.alt='A 实际识别的原始画面与骨架';$('selfView').append(image);const badge=document.createElement('span');badge.id='liveStale';badge.className='live-stale';$('selfView').append(badge);}
    if(s.jpeg){const value='data:image/jpeg;base64,'+s.jpeg;if(image.src!==value)image.src=value;image.hidden=false;$('selfPlaceholder').hidden=true;}
    else{$('selfPlaceholder').hidden=false;$('selfPlaceholder').querySelector('span').textContent='正在等待真实输入画面';$('selfOpen').hidden=true;}
    $('trainVideo').hidden=true;image.style.transform=$('mirrorView').checked?'scaleX(-1)':'none';$('liveMirror').hidden=false;$('liveMirror').textContent=$('mirrorView').checked?'镜像：开':'镜像：关';$('liveMirror').setAttribute('aria-pressed',String($('mirrorView').checked));
    const diag=$('liveDiagnostics');diag.hidden=false;const m=s.motion;diag.querySelector('strong').textContent=lost?'连接中断':!m?'等待分析':m.can_count?'计数已就绪':'计数暂未就绪';diag.querySelector('p').textContent='机位：'+({left_side:'左侧面',right_side:'右侧面',front:'正面',unknown:'未确认'}[s.view]||s.view)+' · '+(s.reasons||[]).map(reason).join('；')+(m?.candidate_exercise_id?' · 动作候选：'+(m.candidate_exercise_id==='squat'?'深蹲':'俯卧撑'):' · 暂无稳定候选');const obs=s.observation;const jointNames={11:'左肩',12:'右肩',13:'左肘',14:'右肘',15:'左腕',16:'右腕',23:'左髋',24:'右髋',25:'左膝',26:'右膝',27:'左踝',28:'右踝'};const weak=(obs?.joints||[]).filter(j=>j.visibility==null||j.visibility<.5||j.presence!=null&&j.presence<.5).map(j=>jointNames[j.id]||j.id);diag.querySelector('small').textContent=(obs?'A 观测：'+({tracked:'稳定跟踪',low_quality:'质量不足',no_person:'未检测到人'}[obs.tracking_status]||obs.tracking_status)+(weak.length?' · 需改善 '+weak.join('、'):'')+'。':'')+(s.last_attempt?.reason_code?' 最近一次尝试：'+reason(s.last_attempt.reason_code):'');
    const trace=s.observation_trace,metrics=$('liveDiagnosticMetrics');
    if(trace&&!lost&&s.status==='running'&&trace.context_rev===s.context_rev){
      const angle=v=>v==null?'—':v.toFixed(1)+'°';
      const kind=s.exercise==='squat'?'膝角':'肘角';
      metrics.textContent='二维观测 · 左'+kind+' '+angle(trace.angles_deg.left)+' · 右'+kind+' '+angle(trace.angles_deg.right)+' · 源帧间隔 '+(trace.frame_gap_ms==null?'—':trace.frame_gap_ms+' ms');
      if(!m?.can_count&&['left_side','right_side'].includes(s.view)){
        const side=s.view==='left_side'?'left':'right',other=side==='left'?'right':'left';
        if(trace.angles_deg[side]==null&&trace.angles_deg[other]!=null)metrics.textContent+='。已确认侧信号缺失，另一侧可测；请核对实际朝向（镜像不改变身体左右）。';
      }
    }else metrics.textContent='等待当前训练帧；角度仅用于诊断，不参与额外计数。';
    $('liveDiagExport').href='/api/sessions/'+encodeURIComponent(s.session_id)+'/diagnostics';
    const match=$('liveCandidate');const candidate=m?.candidate_exercise_id;const key=[s.session_id,s.context_rev,candidate].join('|');const conflict=!lost&&s.status==='running'&&candidate&&candidate!==s.exercise&&key!==ignoredCandidate;match.hidden=!conflict; if(conflict){const next=c.plan[s.plan_index+1];match.querySelector('strong').textContent='动作候选：'+(candidate==='squat'?'深蹲':'俯卧撑')+' · 与当前计划不同';match.querySelector('p').textContent=next?.exercise===candidate?'候选与下一项计划一致；可切换，也可继续当前训练。':'候选不匹配下一项计划，先保持当前计划；如有误识别可忽略。';$('liveMatchNext').hidden=next?.exercise!==candidate;$('liveMatchNext').disabled=!!pending;$('liveMatchKeep').onclick=()=>{ignoredCandidate=key;match.hidden=true;};}
    image.alt=c.synthetic?'合成骨架输入（仅联调）':'A 实际输出的画面与骨架';
    $('liveStale').hidden=s.status==='running'&&lost<3;
    $('liveStale').textContent=lost>=3?'连接中断 · 最后一帧':s.status==='paused'&&c.input_kind==='video'?'视频已暂停':s.status==='paused'?'分析暂停 · 骨架继续预览':s.status==='rest'?'组间休息 · 当前不计数':'当前不计数';
  }
  function checkHTML(check,experimental) {
    const names={squat_depth_minimum_angle_2d:'最小膝角（二维）',squat_depth_maximum_angle_2d:'最大膝角（二维）',pushup_range_minimum_angle_2d:'最小肘角（二维）',pushup_range_maximum_angle_2d:'最大肘角（二维）',squat_torso_control_minimum_feature_2d:'躯干偏离最小值',squat_torso_control_maximum_feature_2d:'躯干偏离最大值',pushup_trunk_control_minimum_angle_2d:'身体夹角最小值',pushup_trunk_control_maximum_angle_2d:'身体夹角最大值',valid_sample_coverage:'有效观测',valid_sample_count:'有效观测帧数',stable_evidence_duration:'稳定观察时长'};
    const metrics=(check.metrics||[]).filter(m=>m.value!==null&&names[m.code]).map(m=>`${names[m.code]}：${m.code==='valid_sample_coverage'?(m.value*100).toFixed(0)+'%':m.code==='valid_sample_count'?Math.round(m.value)+' 帧':Number(m.value).toFixed(1)+(m.unit==='degree'?'°':m.unit==='ms'?' 毫秒':'')}`).join(' · ');
    return `<p><b>${escape(checkNames[check.check_id]||check.check_id)}：${escape(quality(check.verdict,experimental))}</b>${check.reason_code?' · '+escape(reason(check.reason_code)):''}</p>${metrics?'<p class="small-print">'+escape(metrics)+'</p>':''}`;
  }
  function afterAnalysis() {
    const r=ui.activeRecord;if(r?.source!=='live')return;
    $('analysisSubtitle').textContent=`${r.date} · ${r.synthetic?'合成验收（非真人效果）':'真实识别'} · ${r.input_kind==='video'?'本地视频':'摄像头'} · ${r.status==='error'?'输入/分析失败':r.status==='interrupted'?'意外中断':'已保存'}`;
    document.querySelectorAll('#analysisContent .tag.demo').forEach(e=>e.textContent=r.synthetic?'合成验收':'真实检测');
    const disclosure=document.querySelector('.report-disclosure');
    disclosure.textContent=`${r.experimental?'幅度检查（试用）':'幅度检查未启用'} · ${r.summary.attempts} 次尝试${r.summary.targets===undefined?'':` · ${r.summary.completed} 次完整 · ${r.summary.targets} 次幅度达标（含人工确认）`}`;const explain=document.createElement('button');explain.className='help-link';explain.dataset.help='report';explain.textContent=' 统计与证据说明 ↗';disclosure.append(explain);
    document.querySelectorAll('#analysisContent .error-summary,#analysisContent .review-board').forEach(e=>e.hidden=true);
    const rate=document.querySelector('#analysisContent .result-quality p');if(rate)rate.textContent=r.experimental?'实验规则已判定通过率':'已判定通过率（未验证则不判断）';
    document.querySelectorAll('#analysisContent .sched-time').forEach(e=>e.title='原始媒体时间');
    let section=$('liveResultDetails');if(section)section.remove();section=document.createElement('section');section.id='liveResultDetails';section.className='live-result-details';
    section.innerHTML=`<h2>真实尝试与检查证据</h2><div class="live-disclosure">${escape(detailText(r.detail))}<br>${r.recording.status==='ready'?'本地录像已保存':'仅骨架回放（未保存录像）'}${r.summary.open?'尚有 '+r.summary.open+' 次尝试未完成收尾，不能算作完整动作。':''}</div><div class="live-actions"><a class="btn outline small" href="/api/sessions/${encodeURIComponent(r.id)}/export" download>导出训练结果 JSON</a>${r.diagnostics_available?`<a class="btn outline small" href="/api/sessions/${encodeURIComponent(r.id)}/diagnostics" download>导出识别诊断</a>`:''}<button class="btn outline small" id="liveWholeReplay">${r.recording.status==='ready'?'播放训练录像':'查看骨架回放'}</button><button class="btn outline small" id="liveDeleteRecord">删除此本地训练记录</button></div>${r.attempts.map((a,i)=>`<details><summary>尝试 ${i+1} · ${escape(a.exercise_id==='squat'?'深蹲':'俯卧撑')} · ${a.audit_status==='unclosed'?'未完成收尾':a.status==='completed'?'完整完成':a.status==='aborted'?'中止':'未完成'} · ${escape(quality(a.quality_event?.overall||'unknown',r.experimental))}</summary><p>${(a.start_ms/1000).toFixed(2)}–${a.end_ms===null?'结束时间缺失':(a.end_ms/1000).toFixed(2)+' 秒'}${a.reason_code?' · '+escape(reason(a.reason_code)):''}</p>${a.target_decision?`<p>幅度计数：${a.target_decision.override?'人工确认计入':a.target_decision.credited?'实验检查通过':'未计入'} · ${escape(quality(a.target_decision.verdict,r.experimental))}</p>`:''}${(a.quality_event?.checks||[]).map(c=>checkHTML(c,r.experimental)).join('')}</details>`).join('')||'<p>没有已结束的动作尝试。输入失败或未满足计数条件不会生成虚假动作。</p>'}`;
    $('analysisContent').append(section);
    renderFeedbackAudit(section,r);
    const insight=document.createElement('section');insight.className='live-feedback-audit';const head=document.createElement('h3');head.textContent='动作质量趋势与下一次训练重点';insight.append(head);const note=document.createElement('p');note.innerHTML='<button class="help-link" data-help="report">统计方法 ↗</button>';insight.append(note);const rows=window.MoveSightReview.reviewInsights(r);for(const row of rows){if(ui.reportFilter!=='all'&&r.plan[+ui.reportFilter]?.exercise!==row.exercise)continue;const item=document.createElement('details');const sum=document.createElement('summary');sum.textContent=(row.exercise==='squat'?'深蹲':'俯卧撑')+' · '+(checkNames[row.check_id]||row.check_id)+' · '+row.fail+' 次未通过 / '+row.unknown+' 次未知';item.append(sum);const text=document.createElement('p');text.textContent='已判定 '+(row.pass+row.fail)+' 次；'+(row.pass+row.fail?'通过率 '+Math.round(row.pass/(row.pass+row.fail)*100)+'%':'证据不足')+'。连续可比失败→通过 '+row.transitions.filter(t=>t.verdict==='pass').length+' / '+row.transitions.length+' 对；其中下一动作开始前有投递回执 '+row.transitions.filter(t=>t.deliveryBeforeNext).length+' 对，随后通过 '+row.transitions.filter(t=>t.deliveryBeforeNext&&t.verdict==='pass').length+' 对。';item.append(text);const tip=document.createElement('p');tip.textContent=row.fail?'下次重点复核该检查项，优先回看实际未通过的动作；不把实验规则当成医学建议。':'若未知较多，优先改善机位和可见度。';item.append(tip);insight.append(item);}if(!rows.length){const empty=document.createElement('p');empty.textContent='没有可比较的完整动作检查。';insight.append(empty);}section.append(insight);
    renderHistoryTrends(section,r);
    if(r.synthetic)section.querySelector('h2').textContent='合成尝试与检查证据（非真人）';
    const observed=Object.entries(r.observation_reasons||{});
    if(observed.length){const details=document.createElement('details');const title=document.createElement('summary');title.textContent='观察与计数诊断';details.append(title);const p=document.createElement('p');p.textContent=observed.map(([code,n])=>`${reason(code)}（${n} 帧）`).join('；');details.append(p);section.append(details);}
    const training=r.configuration?.training;
    if(training?.amplitude){
      const settings=training.amplitude;
      const summary=document.createElement('p');
      summary.className='muted';
      const ranges=settings.mode==='preset'?'预设幅度':
        `深蹲 ≤ ${settings.squat_pass}° 达标，≥ ${settings.squat_fail}° 不足`+
        (settings.mode==='personal'?'（个人参考）':`；俯卧撑 ≤ ${settings.pushup_pass}° 达标，≥ ${settings.pushup_fail}° 不足`);
      summary.textContent=(training.experimental?ranges:'幅度检查关闭')+' · 相同站位提示间隔 '+training.guidance_repeat_seconds+' 秒';
      section.querySelector('.live-disclosure').after(summary);
    }
    $('liveWholeReplay').onclick=()=>ui.route('replay');
    $('liveDeleteRecord').onclick=async()=>{if(!confirm('永久删除这次本地训练记录、骨架和录像？原始导入视频不会删除。'))return;try{await api(`/api/sessions/${r.id}`,{method:'DELETE'});await records();ui.deletedRecord();ui.toast('本地训练记录已删除');}catch(e){ui.toast(e.message);}};
    if(ui.reportFilter!=='all'){const view=r.plan[+ui.reportFilter]?.view;document.querySelectorAll('#analysisContent .report-summary-meta span').forEach(e=>{if(e.textContent.startsWith('机位：'))e.textContent='机位：'+({left_side:'身体左侧面',right_side:'身体右侧面',front:'正面',unknown:'未确认'}[view]||'未确认');});}
  }
  function renderHistoryTrends(section,r){
    const block=document.createElement('section');block.className='live-feedback-audit';
    const heading=document.createElement('h3');heading.textContent='同配置历史对照与重点回看';block.append(heading);
    const note=document.createElement('p');note.textContent='仅比较本机真实记录中相同动作、检查、确认侧面、输入类型与规则/运动配置；最近最多 5 场。通过率只包含已判定样本，未知另列。历史关联不代表因果或医学结论。';block.append(note);
    const rows=window.MoveSightReview.historyTrends(r,window.MoveSightLiveRecords,ui.reportFilter==='all'?null:+ui.reportFilter);
    for(const row of rows){
      const item=document.createElement('details');const title=document.createElement('summary');
      title.textContent=(row.exercise==='squat'?'深蹲':'俯卧撑')+' · '+(checkNames[row.check_id]||row.check_id)+' · '+(row.view==='left_side'?'左侧面':'右侧面');
      item.append(title);
      if(row.sessions.length<2){const hint=document.createElement('p');hint.textContent='尚无同配置可比历史；不生成跨次改善结论。';item.append(hint);}
      const table=document.createElement('table');table.className='live-trend-table';
      const head=document.createElement('thead');const hr=document.createElement('tr');
      for(const label of ['训练','通过率','已判定','未知']){const th=document.createElement('th');th.textContent=label;hr.append(th);}head.append(hr);table.append(head);
      const body=document.createElement('tbody');
      for(const s of row.sessions){const tr=document.createElement('tr'),n=s.pass+s.fail;
        for(const value of [s.id===r.id?'本次':(s.date||s.created_at.slice(0,10)),n?Math.round(s.pass/n*100)+'%':'—',n+' 次',s.unknown+' 次']){const td=document.createElement('td');td.textContent=value;tr.append(td);}body.append(tr);
      }table.append(body);item.append(table);
      if(row.representative){const idx=r.reps.findIndex(x=>x.rep_id===row.representative.rep_id);if(idx>=0){const btn=document.createElement('button');btn.className='btn outline small';btn.textContent='回看代表性未通过动作 ↗';btn.onclick=()=>ui.openRep(idx);item.append(btn);const detail=document.createElement('p');detail.textContent='选择规则：最终检查为 fail；优先更高严重度，同级选择最早完整动作。';item.append(detail);}}
      block.append(item);
    }
    if(!rows.length){const empty=document.createElement('p');empty.textContent='没有满足同配置对照条件的真实完整动作；示例、合成验收、缺少配置或最终检查的记录不参与。';block.append(empty);}
    section.append(block);
  }
  function renderFeedbackAudit(section,r){
    const label={displayed:'已显示',started:'已开始播放',completed:'浏览器报告播放完成',cancelled:'已取消',failed:'执行失败'};
    const rows=r.feedback_events||[],acks=r.feedback_acks||[];
    const audit=document.createElement('section');audit.className='live-feedback-audit';
    const heading=document.createElement('h3');heading.textContent='纠错反馈记录';audit.append(heading);
    const note=document.createElement('p');note.textContent=rows.length?'共 '+rows.length+' 条反馈请求':'本次没有纠错请求';const link=document.createElement('button');link.className='help-link';link.dataset.help='report';link.textContent=' 回执说明 ↗';note.append(link);audit.append(note);
    for(const event of rows){
      if(ui.reportFilter!=='all'&&!event.meta.set_id?.startsWith('set-'+ui.reportFilter+'-'))continue;
      const entry=document.createElement('details');
      const title=document.createElement('summary');title.textContent=ui.duration(event.meta.source_t_ms/1000)+' · '+event.text;entry.append(title);
      const evidence=document.createElement('p');evidence.textContent='动作证据：'+(event.rep_id||'无单次关联')+' · '+event.template_id;entry.append(evidence);
      for(const ch of event.channels){
        const line=document.createElement('p');const history=acks.filter(a=>a.feedback_id===event.feedback_id&&a.channel===ch);
        line.textContent=(ch==='text'?'文字':'语音')+'：'+(history.length?history.map(a=>label[a.status]+(a.reason_code?'（'+a.reason_code+'）':'')).join(' → '):'无执行回执');entry.append(line);
      }
      const idx=r.reps.findIndex(rep=>rep.rep_id===event.rep_id);
      if(idx>=0){const btn=document.createElement('button');btn.className='btn outline small';btn.textContent='回看对应动作';btn.onclick=()=>ui.openRep(idx);entry.append(btn);}
      audit.append(entry);
    }
    section.append(audit);
  }
  function afterHistory() {
    const rows=$('historyRows');
    for(const button of rows.querySelectorAll('[data-record]')){
      const record=window.MoveSightLiveRecords.find(r=>r.id===button.dataset.record);
      if(record){const tag=button.closest('tr').querySelector('.tag');tag.textContent=record.synthetic?'合成验收':'真实检测';tag.className='tag good';}
    }
  }
  function afterHome() {
    const today=new Date(),monday=new Date(today.getFullYear(),today.getMonth(),today.getDate()-((today.getDay()+6)%7));
    const end=new Date(monday);end.setDate(end.getDate()+7);
    const rows=ui.allRecords().filter(r=>!r.synthetic&&['live','self'].includes(r.source)&&new Date(r.date.replaceAll('/','-')+'T00:00:00')>=monday&&new Date(r.date.replaceAll('/','-')+'T00:00:00')<end);
    const reps=rows.flatMap(r=>r.reps||[]),pass=reps.filter(r=>r.quality==='pass').length,fail=reps.filter(r=>r.quality==='fail').length;
    $('homeSessions').textContent=rows.length;$('homeReps').textContent=reps.length;$('homeRate').textContent=pass+fail?Math.round(pass/(pass+fail)*100)+'%':'—';
    const counts=Array(7).fill(0);rows.forEach(r=>counts[(new Date(r.date.replaceAll('/','-')+'T00:00:00').getDay()+6)%7]+=(r.reps||[]).length);
    $('weekBars').innerHTML=['一','二','三','四','五','六','日'].map((day,i)=>`<div class="day-bar ${i===(today.getDay()+6)%7?'current':''}" title="真实检测与手动记录 · ${counts[i]} 次"><small>周${day}</small><div class="bar-track ${counts[i]?'has-activity':''}"><span>${counts[i]||'·'}</span></div></div>`).join('');
    document.querySelectorAll('#page-home .small-print').forEach(e=>{if(e.textContent==='含示例及本地演示记录。')e.textContent='统计真实检测及手动记录；示例、模拟记录不计入。';});
  }
  function resetReplay() {
    replayPlaying=false;cancelAnimationFrame(replayFrame);replayFrame=null;
    if(replayVideo)replayVideo.pause();
    $('playReplay').textContent='播放回放';
  }
  function replayTime(ms,seek=false) {
    const r=ui.activeRecord;ui.setReplayPos(ms);
    $('replaySlider').value=ms;$('replayTime').textContent=ui.duration(ms/1000)+' / '+ui.duration(r.seconds);
    if(replayVideo&&seek&&Math.abs(replayVideo.currentTime-(ms-(r.recording.source_origin_ms||0))/1000)>.15)replayVideo.currentTime=Math.max(0,(ms-(r.recording.source_origin_ms||0))/1000);
  }
  async function drawPose(ms) {
    const serial=++poseRequest,r=ui.activeRecord;
    const result=await api(`/api/sessions/${r.id}/pose?t=${Math.round(ms)}`).catch(()=>({pose:null}));
    if(serial!==poseRequest||ui.lastRoute!=='replay'||ui.activeRecord?.id!==r.id)return;
    const canvas=$('liveReplayCanvas');if(!canvas)return;
    const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#111';ctx.fillRect(0,0,canvas.width,canvas.height);
    const pose=result.pose;
    if(!pose){ctx.fillStyle='#ddd';ctx.font='18px sans-serif';ctx.fillText('此时刻没有可用骨架观测',24,50);return;}
    const w=pose.meta.width,h=pose.meta.height,scale=Math.min(canvas.width/w,canvas.height/h),ox=(canvas.width-w*scale)/2,oy=(canvas.height-h*scale)/2;
    const points=pose.landmarks.map(p=>p&&p.visibility>=.5&&(p.presence===null||p.presence>=.5)&&p.x>=0&&p.x<=1&&p.y>=0&&p.y<=1?[ox+p.x*w*scale,oy+p.y*h*scale]:null);
    ctx.strokeStyle='#bcf831';ctx.lineWidth=3;
    for(const [a,b] of [[11,12],[11,13],[13,15],[12,14],[14,16],[11,23],[12,24],[23,24],[23,25],[25,27],[24,26],[26,28],[27,31],[28,32]])if(points[a]&&points[b]){ctx.beginPath();ctx.moveTo(...points[a]);ctx.lineTo(...points[b]);ctx.stroke();}
    ctx.fillStyle='#fff3b2';points.forEach((p,i)=>{if(p&&i>=11){ctx.beginPath();ctx.arc(...p,4,0,Math.PI*2);ctx.fill();}});
  }
  function updateReplay() {
    const r=ui.activeRecord;if(r?.source!=='live')return false;
    const rep=r.reps[ui.replayIndex],figure=$('replayFigure'),hasVideo=r.recording.status==='ready';
    if(replaySession!==r.id||!figure.querySelector('[data-live-replay]')){
      resetReplay();replaySession=r.id;replayVideo=null;
      figure.innerHTML=hasVideo?'<video data-live-replay class="live-replay-video" id="liveReplayVideo" playsinline preload="metadata"></video>':'<canvas data-live-replay class="live-replay-canvas" id="liveReplayCanvas" width="960" height="540"></canvas>';
      if(hasVideo){
        replayVideo=$('liveReplayVideo');replayVideo.src=`/api/sessions/${encodeURIComponent(r.id)}/media.mp4`;
        replayVideo.addEventListener('timeupdate',()=>{const clip=ui.activeRecord?.reps[ui.replayIndex]||{end_ms:r.seconds*1000};const t=replayVideo.currentTime*1000+(r.recording.source_origin_ms||0);replayTime(t);if(replayPlaying&&t>=clip.end_ms){replayTime(clip.end_ms);resetReplay();}});
        replayVideo.addEventListener('ended',resetReplay);
        replayVideo.addEventListener('error',()=>ui.toast('录像无法播放；可导出结果，或检查本机视频解码支持'));
        replayVideo.addEventListener('loadedmetadata',()=>replayTime(ui.replayPos,true),{once:true});
      }
    }
    replayTime(ui.replayPos,true);if(!hasVideo)drawPose(ui.replayPos);
    $('playReplay').disabled=!rep&&r.seconds<=0;$('playReplay').textContent=replayPlaying?'暂停回放':'播放回放';
    return true;
  }
  function afterReplay() {
    const r=ui.activeRecord;if(r?.source!=='live')return;
    $('replaySubtitle').textContent=`${r.date} · ${r.synthetic?'示例训练':'真实检测'} · ${r.recording.status==='ready'?'本地录像':'仅保存骨架（非录像）'}`;
    const tag=document.querySelector('#page-replay .stage-top .tag');tag.textContent=r.recording.status==='ready'?(r.synthetic?'示例录像':'训练录像'):(r.synthetic?'合成骨架 · 约10Hz':'实际骨架 · 约10Hz');
    const rep=r.reps[ui.replayIndex];
    $('replayDetail').innerHTML=rep?`<span class="tag ${rep.quality==='fail'?'bad':rep.quality==='pass'?'good':'unknown'}">${escape(quality(rep.quality,r.experimental))}</span><h3>第 ${rep.completed_index} 次 · ${(rep.start_ms/1000).toFixed(2)}–${(rep.end_ms/1000).toFixed(2)} 秒</h3>${rep.checks.map(c=>checkHTML(c,r.experimental)).join('')}`:'<h3>无完整动作</h3><p>中止和未完成尝试请在报告中查看，不会伪造成完整回放片段。</p>';
    const note=document.querySelector('#page-replay .panel .small-print');if(note)note.textContent=r.synthetic?'示例回放':r.recording.status==='ready'?'训练录像':'骨架回放';
    updateReplay();
  }
  function playReplay() {
    const r=ui.activeRecord,rep=r?.reps[ui.replayIndex]||{start_ms:0,end_ms:r.seconds*1000};if(!r||rep.end_ms<=0)return;
    if(replayPlaying){resetReplay();return;}
    if(ui.replayPos<rep.start_ms||ui.replayPos>=rep.end_ms)replayTime(rep.start_ms,true);
    replayPlaying=true;$('playReplay').textContent='暂停回放';
    if(replayVideo){replayVideo.play().catch(e=>{resetReplay();ui.toast(e.message);});return;}
    let last=performance.now();
    const step=now=>{if(!replayPlaying||ui.lastRoute!=='replay')return;const pos=Math.min(rep.end_ms,ui.replayPos+now-last);last=now;replayTime(pos);if(now-lastPoseRequest>100){lastPoseRequest=now;drawPose(pos);}if(pos>=rep.end_ms){resetReplay();return;}replayFrame=requestAnimationFrame(step);};
    replayFrame=requestAnimationFrame(step);
  }
  function showAdvice() {
    const q=ui.current?._snapshot?.last_quality;
    $('adviceTitle').textContent='最近一次尝试的真实检查结果';
    $('adviceHint').textContent='仅展示 C 的实际检查结果；进行中的动作不提前给出最终结论。';
    $('adviceBody').innerHTML=q?q.checks.map(c=>checkHTML(c,ui.current.experimental)).join(''):'<p>尚无已结束尝试；无法判断时不会生成虚假纠错。</p>';
    $('adviceDialog').showModal();
  }
  async function attach(apiUI) {
    ui=apiUI;
    $('sessionInput').add(new Option('动作识别','live'),0);
    const panel=document.createElement('div');panel.id='liveBridge';panel.className='live-bridge';panel.hidden=true;
    panel.innerHTML=`<div class="section-line"><h3>识别与反馈</h3><button type="button" class="help-icon" data-help="modes" aria-label="识别模式说明">?</button></div><div class="live-bridge-status" id="liveServiceStatus">连接本机服务中…</div><div id="liveSampleNotice" class="live-disclosure" hidden>当前是示例页。<a href="http://127.0.0.1:8877/#prepare">打开摄像头训练</a>，随你的动作实时计数。要看示例，请在视频下拉中选择示例片段。</div><div class="live-bridge-grid"><label>输入<select id="liveInput"><option value="camera">本机摄像头</option><option value="video">本地视频（无需摄像头）</option></select></label><label>身体朝向（人工确认）<select id="liveView"><option value="unknown">未确认 · 仅观察</option><option value="left_side">左侧面 · 自动计次</option><option value="right_side">右侧面 · 自动计次</option><option value="front">正面 · 可看骨架</option></select></label><label id="liveCameraLabel">摄像头<select id="liveCamera">${['默认摄像头'].map((label,i)=>`<option value="${i}">${label}</option>`).join('')}</select></label><label id="liveVideoLabel" hidden>选择本地视频<input id="liveVideoFile" type="file" accept="video/*,.mkv,.avi"><select id="liveUploaded" aria-label="已导入本地视频"><option value="">选择已导入视频</option></select></label></div><p id="liveUploadHint"></p><label class="check-option"><input id="livePrepMirror" type="checkbox" checked>镜像画面</label><label>计数方式<select id="liveCountMode"><option value="standard">标准训练 · 按幅度达标计数</option><option value="cycles">周期练习 · 按完整动作计数</option></select></label><label class="check-option"><input id="liveExperimental" type="checkbox">幅度检查（试用）</label><details id="liveExperiment"><summary>幅度试验台</summary><label>幅度目标<select id="liveAmplitudeMode"><option value="preset">预设</option><option value="custom">自定义试验</option><option value="personal">个人深蹲目标</option></select></label><div id="liveCustomRules" hidden class="live-live-rules"><label>深蹲达标 ≤（°）<input id="liveSquatPass" type="number" value="115" min="30" max="165"></label><label>深蹲不足 ≥（°）<input id="liveSquatFail" type="number" value="130" min="35" max="175"></label><label>俯卧撑达标 ≤（°）<input id="livePushupPass" type="number" value="100" min="30" max="165"></label><label>俯卧撑不足 ≥（°）<input id="livePushupFail" type="number" value="120" min="35" max="175"></label></div><div id="livePersonalRules" hidden><p>先用同一侧面机位录制一次舒适的完整深蹲，从报告查看底部二维膝角，确认后填写参考角。参考角加临界区宽度为不足线。</p><label>参考膝角（°）<input id="livePersonalAngle" type="number" min="30" max="155" placeholder="填写已复核的角度"></label><label>临界区宽度（°）<input id="livePersonalMargin" type="number" value="15" min="5" max="25"></label><label>参考机位<select id="livePersonalView"><option value="left_side">身体左侧</option><option value="right_side">身体右侧</option></select></label></div><p class="muted">两条角度线之间保留未知。下场训练生效，完整周期和观测要求仍适用。</p></details><label class="check-option"><input id="liveRecording" type="checkbox">保存训练录像</label><label class="check-option"><input id="liveFeedbackText" type="checkbox" checked>动作纠错文字</label><label class="check-option"><input id="liveFeedbackVoice" type="checkbox">动作纠错语音</label><label>相同站位提示间隔（秒）<input id="liveGuidanceRepeat" type="number" value="25" min="10" max="120"></label><p id="liveVoiceHelp" class="muted" role="status"></p><button type="button" id="liveVoiceTest" class="btn outline small" hidden>试听中文语音</button><label class="check-option"><input id="liveFlowVoice" type="checkbox">训练流程语音</label><div class="device-capability" id="liveViewCapability" role="status"></div><div class="device-actions"><button type="button" class="help-link" data-help="voice">语音说明 ↗</button><button type="button" class="help-link" data-help="privacy">录像与隐私 ↗</button></div>`;
    document.querySelector('.studio-camera').append(panel);
    const mirror=document.createElement('button');mirror.id='liveMirror';mirror.className='btn outline small';mirror.hidden=true;mirror.type='button';mirror.textContent='镜像：开';$('trainCamera').after(mirror);mirror.onclick=()=>{$('mirrorView').checked=!$('mirrorView').checked;$('mirrorView').dispatchEvent(new Event('change'));afterTraining();};
    const targetControls=document.createElement('div');
    targetControls.innerHTML='<p id="liveTargetAvailability" role="status"></p><button type="button" class="btn outline small" id="liveTargetReview" hidden>人工确认最早的待确认动作</button>';
    document.querySelector('#page-training .visual-options').after(targetControls);
    const diag=document.createElement('div');diag.id='liveDiagnostics';diag.className='live-disclosure';diag.hidden=true;diag.innerHTML='<strong></strong><p></p><small></small><div class="live-diagnostic-metrics" id="liveDiagnosticMetrics"></div><details class="diagnostic-expand"><summary>详细识别数据</summary><div id="liveDiagnosticExtra"></div><a id="liveDiagExport" class="btn outline small" download>导出识别诊断</a></details>';document.querySelector('#page-training .visual-options').after(diag);$('liveDiagnosticExtra').append($('liveDiagnosticMetrics'),diag.querySelector('small'));
    const match=document.createElement('div');match.id='liveCandidate';match.className='live-disclosure';match.hidden=true;match.innerHTML='<strong></strong><p></p><div class="live-actions"><button class="btn outline small" id="liveMatchKeep">继续当前计划</button><button class="btn outline small" id="liveMatchNext">切换下一动作</button></div>';diag.after(match);$('liveMatchNext').onclick=()=>command('next_exercise',true);
    const coach=document.createElement('div');coach.id='liveCoachControls';coach.className='visual-options';coach.hidden=true;
    coach.innerHTML='<label class="check-option"><input type="checkbox" id="liveFlowToggle">流程语音</label><label class="check-option"><input type="checkbox" id="liveCorrectionVoice">动作纠错语音</label><label class="check-option"><input type="checkbox" id="liveMicToggle">本地语音控制</label><span id="liveVoiceStatus" class="small-print" role="status">麦克风已关闭</span><span id="liveFlowStatus" class="small-print" role="status">流程语音已关闭</span>';
    document.querySelector('#page-training .visual-options').after(coach);
    voiceInput=new window.MoveSightVoice.VoiceInput({device:()=>window.MoveSightDevices.get().micId,status:()=>api('/api/voice/status'),prepare:signal=>api('/api/voice/prepare',{method:'POST',json:{},signal}),recognize:(body,signal)=>api('/api/voice/recognize',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body,signal}),blocked:voiceBlocked,key:voiceKey,message:text=>{voiceMessage(text);if(!voiceInput?.stream&&!voiceInput?.starting)$('liveMicToggle').checked=false;},result:async(text,key)=>{
      if(key!==voiceKey()||voiceBlocked())return;
      const action=window.MoveSightVoice.parseVoice(text);
      if(!action){voiceMessage('未识别到唤醒指令，请说“动见，下一组”');return;}
      const decision=window.MoveSightVoice.decideVoice(action,snapshot,ui.current.plan.length,performance.now(),voiceConfirm);
      voiceConfirm=decision.confirmation||null;
      if(decision.message){speakVoiceReply(decision.message+(voiceConfirm?' 请说“动见，确认”或“动见，取消”。':''),!!voiceConfirm);return;}
      const cmd=decision.execute;
      if(cmd==='progress'){speakVoiceReply('本组已完成 '+snapshot.set_count+' 次，目标 '+snapshot.target+' 次，累计 '+(snapshot.count_mode==='standard'?(snapshot.total_targets||0)+' 次幅度达标，'+snapshot.total_completed+' 次完整动作':snapshot.total_completed+' 次完整动作'));return;}
      if(cmd==='mute'){setFlow(false);correctionEnabled=false;stopCorrectionVoice();afterTraining();voiceMessage('已关闭播报');return;}
      if(cmd==='mirror'){$('liveMirror').click();speakVoiceReply('已切换镜像');return;}
      await command(cmd,false,true);
    }});
    $('liveMicToggle').onchange=()=>{if($('liveMicToggle').checked){if(!realCurrent()||ui.current.synthetic||ui.current.input_kind!=='camera'){stopVoice('仅真人摄像头训练支持麦克风控制');return;}voiceInput.start();}else stopVoice();};
    $('liveFlowToggle').onchange=()=>setFlow($('liveFlowToggle').checked);
    $('liveCorrectionVoice').onchange=()=>{correctionEnabled=$('liveCorrectionVoice').checked;if(!correctionEnabled)stopCorrectionVoice('USER_CANCELLED');};
    const correction=document.createElement('div');correction.id='liveCorrection';correction.className='live-correction';correction.hidden=true;correction.setAttribute('role','status');correction.innerHTML='<small>动作提示</small><strong></strong><button type="button" aria-label="收起动作提示">×</button>';coach.after(correction);correction.querySelector('button').onclick=hideCorrection;
    document.addEventListener('visibilitychange',()=>{if(document.hidden){stopExactPreview();stopVoice('页面隐藏，麦克风已关闭');cancelFlow();cancelCorrection('PAGE_HIDDEN');flowPrevious=null;}});

    const bar=document.createElement('div');bar.id='liveRunningBar';bar.className='live-running-bar';bar.hidden=true;
    bar.innerHTML='<span id="liveRunningText">真实训练进行中</span><button id="liveReturn">返回训练</button><button id="liveEnd">结束并保存</button>';document.body.append(bar);
    $('liveReturn').onclick=()=>ui.route('training');$('liveEnd').onclick=()=>command('stop',true);
    const experimentFields=['liveAmplitudeMode','liveSquatPass','liveSquatFail','livePushupPass','livePushupFail','livePersonalAngle','livePersonalMargin','livePersonalView','liveGuidanceRepeat'];
    try{const saved=JSON.parse(localStorage.getItem('movesight-experiment-v1')||'{}');for(const id of experimentFields)if(typeof saved[id]==='string')$(id).value=saved[id];}catch{}
    const renderExperiment=()=>{const mode=$('liveAmplitudeMode').value;$('liveCustomRules').hidden=mode!=='custom';$('livePersonalRules').hidden=mode!=='personal';};
    for(const id of experimentFields)$(id).addEventListener('change',()=>{
      renderExperiment();
      try{localStorage.setItem('movesight-experiment-v1',JSON.stringify(Object.fromEntries(experimentFields.map(key=>[key,$(key).value]))));}catch{}
    });
    renderExperiment();
    $('liveVoiceTest').onclick=()=>{const voice=flowVoice();if(!voice)return;try{const sample=new SpeechSynthesisUtterance('动见语音测试');sample.voice=voice;sample.lang=voice.lang;sample.onerror=()=>ui.toast('浏览器未能播放语音，请检查本地语音与音量');window.speechSynthesis.speak(sample);}catch{ui.toast('浏览器未能播放语音');}};
    window.speechSynthesis?.addEventListener('voiceschanged',modeChanged);
    $('liveUploaded').addEventListener('change',modeChanged);
    $('liveInput').onchange=()=>{if($('liveInput').value==='video'){stopExactPreview();ui.stopCamera();}$('liveCameraLabel').hidden=$('liveInput').value==='video';$('liveVideoLabel').hidden=$('liveInput').value!=='video';$('liveFeedbackVoice').disabled=$('liveInput').value==='video'||syntheticService;modeChanged();};
    $('liveView').onchange=()=>{window.MoveSightDevices.set({view:$('liveView').value});ui.devicePrefs();modeChanged();};
    $('liveCamera').onchange=()=>{window.MoveSightDevices.set({camera:+$('liveCamera').value});ui.devicePrefs();if(previewActive)exactPreview(true);};
    for(const [id,key] of [['liveRecording','recording'],['liveFeedbackText','feedbackText'],['liveFeedbackVoice','feedbackVoice'],['liveFlowVoice','flowVoice']])$(id).onchange=()=>{window.MoveSightDevices.set({[key]:$(id).checked});ui.devicePrefs();};
    $('livePrepMirror').onchange=()=>{window.MoveSightDevices.set({mirror:$('livePrepMirror').checked});ui.devicePrefs();ui.syncCamera();};
    ui.devicePrefs();
    $('liveVideoFile').onchange=()=>importVideo().catch(e=>ui.toast(e.message));
    $('liveUploaded').onchange=()=>{uploadId=$('liveUploaded').value;uploadFile=null;$('liveVideoFile').value='';};
    $('preflightClose').onclick=()=>$('preflightDialog').close();
    $('preflightPreview').onclick=()=>syntheticService?ui.previewCamera():exactPreview();
    const originalCamera=$('cameraBtn').onclick;$('cameraBtn').onclick=()=>liveSelected()&&connected&&!syntheticService?exactPreview():originalCamera?.();
    const originalDevice=$('devicePreview').onclick;$('devicePreview').onclick=()=>connected&&!syntheticService?exactPreview():originalDevice?.();
    $('deviceSave').addEventListener('click',()=>{if(previewActive&&$('deviceSaved').textContent==='偏好已保存')exactPreview(true)});
    $('deviceMirror').addEventListener('change',paintPreview);$('deviceReset').addEventListener('click',()=>stopExactPreview());
    document.querySelectorAll('[data-settings-tab]').forEach(el=>el.addEventListener('click',()=>{if(el.dataset.settingsTab!=='camera')stopExactPreview()}));
    $('preflightView').onchange=()=>{$('liveView').value=$('preflightView').value;$('liveView').dispatchEvent(new Event('change'));updatePreflight();};
    $('preflightCamera').onchange=()=>{$('liveCamera').value=$('preflightCamera').value;$('liveCamera').dispatchEvent(new Event('change'));};
    $('preflightMirror').onchange=()=>{window.MoveSightDevices.set({mirror:$('preflightMirror').checked});ui.devicePrefs();ui.syncCamera();};
    $('preflightStart').onclick=()=>{if($('preflightSkip').checked&&!$('preflightSkip').disabled)window.MoveSightDevices.set({skipPreflight:true});$('preflightDialog').close();start();};
    const oldInput=$('sessionInput').onchange;$('sessionInput').onchange=()=>{stopExactPreview();oldInput?.();modeChanged();};
    const handlers={startDemo:()=>liveSelected()?preflight():false,pauseBtn:()=>realCurrent()?command(snapshot.status==='paused'?'resume':'pause'):false,
      manualTakeover:()=>realCurrent()?command((snapshot.mode||ui.current.mode)==='auto'?'manual_progression':'auto_progression'):false,
      nextSet:()=>realCurrent()?command('next_set',snapshot.status==='running'||snapshot.status==='paused'):false,
      nextExercise:()=>realCurrent()?command('next_exercise',true):false,stopBtn:()=>realCurrent()?command('stop',true):false,
      playReplay:()=>ui.activeRecord?.source==='live'?playReplay():false,trainingAdvice:()=>realCurrent()?showAdvice():false};
    for(const [id,handler] of Object.entries(handlers)){const old=$(id).onclick;$(id).onclick=e=>{const result=handler();if(result===false)old?.call($(id),e);};}
    $('filterSource').add(new Option('真实检测','live'));
    window.addEventListener('pagehide',()=>{if(previewActive)previewPost('stop',null,true).catch(()=>{});stopVoice();cancelFlow();cancelCorrection('PAGE_HIDDEN');if(activeSid&&snapshot)fetch(`/api/sessions/${activeSid}/control`,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-MoveSight-Token':token},body:JSON.stringify({action:'stop',command_id:crypto.randomUUID(),expected_context_rev:snapshot.context_rev})}).catch(()=>{});});
    try{
      const boot=await api('/api/bootstrap');token=boot.token;connected=boot.service==='MoveSightLocal';
      if(!connected)throw Error('本地服务版本不匹配');
      syntheticService=!!boot.synthetic_fixture;
      if(syntheticService){$('liveInput').value='video';$('liveInput').onchange();}
      boot.uploads.forEach(file=>$('liveUploaded').add(new Option(file.name,file.id)));
      $('sessionInput').value='live';modeChanged();await records();await poll();
      setInterval(poll,250);
    }catch(e){connected=false;modeChanged();$('sessionInput').querySelector('option[value=live]').disabled=true;}
    afterHome();
  }
  window.MoveSightBridge={attach,modeChanged,afterTraining,afterAnalysis,afterHistory,afterHome,afterReplay,updateReplay,resetReplay,
    end:()=>command('stop',true),quality,realCurrent,onRoute:(from,to)=>{if(from!==to)stopExactPreview();if(to!=='training'){stopVoice();cancelFlow();cancelCorrection('PAGE_CHANGED');flowPrevious=null;}if(realCurrent()&&from==='training'&&to!=='training'&&snapshot?.status==='running')command('pause');if(to==='prepare')modeChanged();if(to!=='replay')resetReplay();if($('liveRunningBar'))$('liveRunningBar').hidden=!realCurrent()||to==='training';}};
})();
