/* D's design stays in index.html. This adapter binds its UI to real A/B/C results. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const terminal = new Set(['completed','stopped','ended','error','interrupted']);
  const phases = {ready:'准备 / 顶端',lowering:'下降',turning:'底部转向',rising:'上升',unknown:'等待动作信号'};
  const checkNames = {squat_depth:'深蹲深度',squat_torso_control:'躯干控制',pushup_range:'俯卧撑幅度',pushup_trunk_control:'身体直线'};
  const framingCues={NO_PERSON:'请进入画面，让摄像头看到你。',OUT_OF_FRAME:'请后退一点，让全身完整入镜。',
    LOW_LIGHT:'画面偏暗，请增加正面光线。',SMALL_SUBJECT:'请靠近一些，保持全身入镜。',
    LOW_VISIBILITY:'请让关节清晰入镜，移开遮挡。',UNSUPPORTED_VIEW:'请侧身朝向镜头，以便检查动作。'};
  const reasons = {RULE_NOT_VALIDATED:'规则尚未验证，保留判断',NO_PERSON:'未检测到人体',LOW_VISIBILITY:'关键点不清晰或被遮挡',LOW_PRESENCE:'关键点可信度不足',OUT_OF_FRAME:'请让全身进入画面',JOINT_OUT_OF_FRAME:'关节超出画面',SMALL_SUBJECT:'人体过小',LOW_LIGHT:'光线偏暗',UNSUPPORTED_VIEW:'正面或未确认机位暂不计数，请使用确认的身体侧面',INITIAL_POSITION_REQUIRED:'请先保持起始伸直姿势约半秒',TRACKING_GAP:'关键点中断，当前尝试中止',INSUFFICIENT_WINDOW:'有效观察不足',INSUFFICIENT_BASELINE:'缺少稳定的起始姿势',UNSTABLE_BASELINE:'起始姿势不稳定',INSUFFICIENT_PHASE_EVIDENCE:'缺少底部阶段证据',BORDERLINE_OR_UNSTABLE_EVIDENCE:'接近阈值或证据不稳定',PAUSED:'暂停时中止',SET_CHANGED:'切组时中止',STOPPED:'结束时中止',SOURCE_LOST:'输入画面中断',TOO_SHORT:'动作过快，未计为完成',CYCLE_TIMEOUT:'动作超时',QUALITY_PENDING:'最终质量结果尚未生成',CAMERA_OPEN_FAILED:'摄像头打开失败，请检查设备连接、编号或占用',MODEL_UNAVAILABLE:'姿态模型无法加载，请检查模型文件和依赖'};
  const escape = text => String(text ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const reason = code => reasons[code] || (code ? `证据不足（${code}）` : '');
  Object.assign(reasons,{TIMESTAMP_INVALID:'视频时间戳缺失或重复，无法继续分析',SOURCE_DECODE_FAILED:'视频解码失败',FILE_OPEN_FAILED:'视频无法打开',UNSUPPORTED_ROTATION:'此视频的旋转信息暂不支持',DEGENERATE_GEOMETRY:'关节投影过短，无法测量',UNRESOLVED_PROJECTED_SEGMENT:'肢段投影不清晰，无法测量',TURNING_WINDOW_UNOBSERVED:'底部转向观察不足',OBSERVATION_WINDOW_UNOBSERVED:'关键观察窗口缺失',VIEW_CHANGED:'动作中机位发生变化',EVALUATION_INCOMPLETE:'动作没有完整结束'});
  const detailText = text => Object.keys(reasons).find(k=>String(text).includes(k)) ? reason(Object.keys(reasons).find(k=>String(text).includes(k))) : String(text || '');
  const quality = (verdict, experimental) => verdict==='not_scored'?'未评分（未完成）':verdict==='unknown'?'该项证据不足':!experimental?'未启用动作检查':verdict==='pass'?'规则通过':'确认动作偏差';
  let ui, token='', connected=false, syntheticService=false, activeSid=null, snapshot=null, polling=false, pending=null, uploadId=null, uploadFile=null;
  let replaySession=null, replayVideo=null, replayPlaying=false, replayFrame=null, poseRequest=0, lastPoseRequest=0, lost=0;
  let voiceSession=null, speechKind=null, voiceError='', feedbackScope='', displayedFeedback=new Set(), ackQueue=Promise.resolve();
  let spokenAttempts=new Set();
  let framingCode=null, framingSince=0, framingLastSpoken=-Infinity;
  window.MoveSightLiveRecords=[];

  async function api(path,{json,headers:requestHeaders,...options}={}) {
    const headers = {...requestHeaders};
    const mutation=options.method && options.method!=='GET';
    if (mutation) headers['X-MoveSight-Token']=token;
    if (json!==undefined) {headers['Content-Type']='application/json';options.body=JSON.stringify(json);}
    const send=()=>fetch(path,{...options,headers,cache:'no-store'});
    const read=response=>response.json().catch(()=>({error:`本地服务返回 ${response.status}`}));
    let response=await send();
    let value=await read(response);
    // The server rejects an expired token before it can apply the command.
    if (mutation && response.status===403 && value.code==='CONTROL_TOKEN_EXPIRED') {
      headers['X-MoveSight-Token']=(await refreshConnection()).token;
      response=await send();
      value=await read(response);
    }
    if (!response.ok) throw Error(value.error||`本地请求失败（${response.status}）`);
    return value;
  }
  async function refreshConnection() {
    const boot=await api('/api/bootstrap');
    if (boot.service!=='MoveSightLocal' || typeof boot.token!=='string' || !boot.token) {
      throw Error('本地服务版本不匹配');
    }
    token=boot.token;
    return boot;
  }
  async function records() {
    const rows=await api('/api/sessions');
    window.MoveSightLiveRecords=rows;
    ui.recordsChanged();
    return rows;
  }
  function framingCodeFor(s,c) {
    if('framing' in s)return s.framing;
    const codes=s.reasons||[];
    const direct=['NO_PERSON','OUT_OF_FRAME','LOW_LIGHT','SMALL_SUBJECT','LOW_VISIBILITY','UNSUPPORTED_VIEW'];
    const visibleIssue=direct.find(code=>codes.includes(code));
    if(visibleIssue)return visibleIssue;
    if(c.quality_count&&s.view_mode==='auto'&&s.view==='unknown'&&s.motion)return 'UNSUPPORTED_VIEW';
    return null;
  }
  function stopCoachingVoice() {
    window.MoveSightVoice.cancel();
    speechKind=null;
    framingCode=null;
  }
  function feedbackAck(s,event,channel,status,reasonCode) {
    const json={feedback_id:event.feedback_id,channel,status,reason:reasonCode};
    ackQueue=ackQueue.then(()=>api(`/api/sessions/${s.session_id}/feedback`,{method:'POST',json})).catch(()=>{});
  }
  function playLiveVoice(text,kind,s,event,cueId) {
    speechKind=kind;
    window.MoveSightVoice.play(text,{
      start:()=>{voiceError='';if(event)feedbackAck(s,event,'voice','started');},
      end:(status,reasonCode)=>{
        if(event)feedbackAck(s,event,'voice',status,reasonCode);
        if(status==='failed')voiceError='本机中文语音未能播放，仍显示文字提示。可在训练准备页试听。';
        speechKind=null;
      }
    },cueId||event?.template_id);
  }
  function deliverFeedback(s,c) {
    if(voiceSession!==s.session_id)return;
    const scope=`${s.session_id}/${s.context_rev}`;
    if(scope!==feedbackScope){
      stopCoachingVoice();
      feedbackScope=scope;
      displayedFeedback=new Set();
      spokenAttempts=new Set();
      framingLastSpoken=-Infinity;
    }
    if(ui.lastRoute!=='training'||!['running','between','rest'].includes(s.status)){
      stopCoachingVoice();
      return;
    }
    const event=(s.feedback||[]).find(item=>item.meta.context_rev===s.context_rev&&!displayedFeedback.has(item.feedback_id));
    if(event){
      displayedFeedback.add(event.feedback_id);
      if(event.channels.includes('text'))feedbackAck(s,event,'text','displayed');
      if(c.voice&&event.channels.includes('voice')){
        stopCoachingVoice();
        playLiveVoice(`动作不规范。${event.text}`,'correction',s,event,`correction-${event.template_id}`);
        return;
      }
    }
    if(s.status!=='running'||!c.voice||c.input_kind!=='camera'||c.synthetic)return;
    const prompt=s.attempt_prompt;
    if(prompt&&!spokenAttempts.has(prompt.id)&&speechKind!=='correction'){
      if(prompt.kind==='correction'||!window.MoveSightVoice.busy){
        spokenAttempts.add(prompt.id);
        stopCoachingVoice();
        if(prompt.kind==='framing')framingLastSpoken=performance.now();
        playLiveVoice(prompt.text,prompt.kind,s,null,prompt.voice_id);
        return;
      }
    }
    if(voiceError)return;
    const now=performance.now();
    const code=framingCodeFor(s,c);
    if(code!==framingCode){framingCode=code;framingSince=now;}
    if(code&&now-framingSince>=900&&now-framingLastSpoken>=12000&&!window.MoveSightVoice.busy){
      framingLastSpoken=now;
      playLiveVoice(framingCues[code],'framing',s,null,`framing-${code}`);
    }
  }
  function liveSelected(){return $('sessionInput').value==='live';}
  function realCurrent(){return ui.current?.source==='live';}
  function makeCurrent(rec,s) {
    return {...rec,source:'live',exercise:s.exercise||rec.plan[0].exercise,plan:rec.plan,
      sets:s.sets||rec.plan[0].sets,target:s.target||rec.plan[0].target,set:s.set||1,setCount:s.set_count||0,
      planIndex:s.plan_index||0,elapsed:s.elapsed||0,paused:s.status==='paused',phase:0,
      state:s.status==='rest'?'rest':s.status==='between'?'between':'active',view:s.view||rec.plan[0].view,
      groupOutcomes:s.group_outcomes||rec.groupOutcomes||{},completedSets:s.completed_sets||0,
      restLeft:s.rest_left||0,reps:rec.reps||[],_snapshot:s};
  }
  function modeChanged() {
    if(!ui)return;
    const live=liveSelected();
    $('liveBridge').hidden=!live;
    $('prepVoice').disabled=live;
    $('view').disabled=live;
    document.querySelector('.camera-note').textContent=live?(browserCamera?'训练画面发送到服务器分析；是否保存录像由下方开关控制。':'仅本地处理，是否录像以下方开关为准；机位需自行确认。'):'可显示实时绿色关节。摄像头画面在当前设备处理。';
    if(live){
      const chosenView=$('liveView').value;
      $('viewAdvice').textContent=chosenView==='auto'?'深蹲支持正面、背面和左右侧面计数，请让肩、髋、膝入镜。俯卧撑请使用侧面。':chosenView==='front'?'正面预览只显示骨架。正面深蹲计数请选择自动识别。':'请让所选侧的肩、髋、膝和踝保持入镜。';
      $('liveViewHint').textContent=$('viewAdvice').textContent;
    }
    $('modeAuto').textContent='自动推进';$('modeManual').textContent='手动推进';
    document.querySelector('.demo-indicator').innerHTML=live?'<i></i> 真实识别 · 本地服务':$('sessionInput').value==='browser'?'<i></i> 浏览器实时检测':$('sessionInput').value==='self'?'<i></i> 自主训练':'<i></i> 演示模式';
    if(live)$('modeDesc').textContent='完整动作会计入，发现明确偏差时会提示纠正。';
    $('cameraBtn').disabled=live||$('camStatus').textContent==='正在连接';
    $('prepFacing').disabled=live&&!browserCamera;
    if(live)$('cameraBtn').textContent=browserCamera?'开始训练时授权摄像头':'开始训练后由本地服务采集';
    const locked=realCurrent();
    for(const id of ['sessionInput','modeAuto','modeManual','restSeconds'])$(id).disabled=locked;
    document.querySelectorAll('#liveBridge input,#liveBridge select').forEach(e=>e.disabled=locked);
    if(locked)document.querySelectorAll('#planRows input,#planRows select,#planRows button').forEach(e=>e.disabled=true);
    $('liveServiceStatus').textContent=connected?(syntheticService?'仅合成联调服务（非真人效果）':'已连接本机 A/B/C 服务'):'尚未连接本地服务，请使用训练工作台启动入口';
    document.querySelector('.plan-footer .small-print').textContent=live?'真实检测：仅本地处理，结果和约 10Hz 骨架保存到本机，录像需单独勾选。':$('sessionInput').value==='self'?'自主训练显示实时关键点，次数由你记录。':$('sessionInput').value==='browser'?'深蹲和俯卧撑可自动检测，其他动作可手动计数。':'流程演示使用示例动作和模拟计数。';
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
  let browserCamera=false, cameraFeed=null;
  function stopBrowserFeed() {
    const feed=cameraFeed;
    cameraFeed=null;
    if(!feed)return;
    feed.controller.abort();
    feed.stream.getTracks().forEach(track=>track.stop());
    feed.video.srcObject=null;
    feed.video.remove();
  }
  async function openBrowserFeed() {
    let stream;
    try{stream=await window.MoveSightCamera.open(ui.cameraFacing)}
    catch(error){throw Error(window.MoveSightCamera.message(error))}
    const video=document.createElement('video');
    video.muted=true;video.playsInline=true;
    video.style.cssText='position:fixed;left:-2px;top:0;width:1px;height:1px;pointer-events:none';
    video.srcObject=stream;
    document.body.append(video);
    const feed={stream,video,controller:new AbortController()};
    cameraFeed=feed;
    stream.getVideoTracks().forEach(track=>track.addEventListener('ended',()=>{
      if(cameraFeed===feed){stopBrowserFeed();ui.toast('摄像头已断开，请结束并重新开始训练。');}
    }));
    await video.play();
    return feed;
  }
  async function sendBrowserFrames(feed,sid) {
    const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
    const begin=performance.now();
    while(cameraFeed===feed&&activeSid===sid){
      const now=performance.now(),w=feed.video.videoWidth,h=feed.video.videoHeight;
      if(w&&h){
        const scale=Math.min(1,640/Math.max(w,h));
        canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
        ctx.drawImage(feed.video,0,0,canvas.width,canvas.height);
        const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.65));
        if(blob&&cameraFeed===feed){
          try{
            const response=await fetch('/api/sessions/'+encodeURIComponent(sid)+'/frames',{
              method:'POST',signal:feed.controller.signal,body:blob,
              headers:{'X-MoveSight-Token':token,'X-Frame-Time':String(Math.round(now-begin))}
            });
            if(!response.ok&&response.status!==409&&snapshot?.status!=='preparing'){
              stopBrowserFeed();
              ui.toast('摄像头传输停止，请结束训练后重试。');
            }
          }catch(error){
            if(!feed.controller.signal.aborted){stopBrowserFeed();ui.toast('摄像头网络连接中断');}
          }
        }
      }
      await new Promise(resolve=>setTimeout(resolve,Math.max(0,100-(performance.now()-now))));
    }
  }
  async function start() {
    if(ui.current){ui.route('training');return;}
    if(!connected){ui.toast('请先启动本地训练工作台服务');return;}
    const button=$('startDemo');button.disabled=true;
    try{
      if(ui.plan.some(p=>!['squat','pushup'].includes(p.exercise)))throw Error('真实识别仅支持深蹲和俯卧撑。其他动作请选择手动记录。');
      if(!ui.plan.length)throw Error('请先设置训练计划');
      const chosenView=$('liveView').value;
      if(['left_side','right_side'].includes(chosenView)&&ui.plan.some(p=>p.view==='front'||p.view==='oblique')){
        document.querySelector('#planRows select[data-plan="view"] option:checked:is([value="front"],[value="oblique"])')?.parentElement.focus();
        throw Error('计划中有正面或斜侧机位。请将这些动作的机位改为「侧面」，才能开始计数。');
      }
      const input=$('liveInput').value;
      if(input==='video'&&$('liveVideoFile').files[0]&&(!uploadId||uploadFile!==$('liveVideoFile').files[0]))await importVideo();
      const selectedUpload=$('liveUploaded').value||uploadId;
      if(input==='video'&&!selectedUpload)throw Error('请先选择并导入一个本地视频');
      const qualityCount=!syntheticService&&$('liveCountMode').value==='quality';
      if(qualityCount&&chosenView==='front')throw Error('正面预览只显示骨架。请选择自动识别开始计数。');
      const conf={plan:ui.plan.map(p=>({exercise:p.exercise,sets:+p.sets,target:+p.target,view:chosenView})),
        input_kind:input,upload_id:selectedUpload,camera:+$('liveCamera').value,mode:ui.mode,
        rest_seconds:+$('restSeconds').value,experimental:!syntheticService,quality_count:qualityCount,
        voice:$('liveVoice').checked,recording:$('liveRecording').checked};
      ui.stopCamera();
      const feed=browserCamera&&input==='camera'?await openBrowserFeed():null;
      snapshot=await api('/api/sessions/start',{method:'POST',json:conf});activeSid=snapshot.session_id;
      if(feed)void sendBrowserFrames(feed,activeSid);
      voiceSession=activeSid;voiceError='';
      const rec=await api(`/api/sessions/${activeSid}`);
      ui.begin(makeCurrent(rec,snapshot));
      await poll();
    }catch(e){stopBrowserFeed();ui.toast(detailText(e.message));}finally{button.disabled=false;}
  }
  async function command(action,ask=false) {
    if(!realCurrent()||pending)return;
    if(ask&&!confirm(action==='stop'?'结束真实训练并保存实际结果？进行中的半次动作不会算作完成。':'继续将关闭当前尝试，并保留已完成次数。确认切换？'))return;
    if(action!=='resume')stopCoachingVoice();
    const sid=activeSid,id=crypto.randomUUID();pending=id;
    try{
      const result=await api(`/api/sessions/${sid}/control`,{method:'POST',json:{action,command_id:id,expected_context_rev:snapshot.context_rev}});
      if(result.result==='accepted')pending=null;
      afterTraining();
    }catch(e){pending=null;ui.toast(e.message);}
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
      snapshot=s;
      if(pending){const ack=s.control_acks?.find(a=>a.command_id===pending&&a.result!=='pending');if(ack){pending=null;if(ack.result==='rejected')ui.toast(ack.reason);}}
      if(terminal.has(s.status)){
        stopBrowserFeed();
        stopCoachingVoice();
        const sid=activeSid;
        const rec=await api(`/api/sessions/${sid}`);await records();
        rec.status=s.status;rec.detail=s.detail;activeSid=null;pending=null;ui.finish(rec);
        ui.toast(detailText(s.detail));$('liveRunningBar').hidden=true;
        return;
      }
      if(realCurrent()){
        const c=ui.current;
        Object.assign(c,{exercise:s.exercise||c.exercise,sets:s.sets||c.sets,target:s.target||c.target,set:s.set||c.set,
          setCount:s.set_count||0,planIndex:s.plan_index||0,elapsed:s.elapsed||0,paused:s.status==='paused',
          state:s.status==='rest'?'rest':s.status==='between'?'between':'active',view:s.view,
          completedSets:s.completed_sets||0,groupOutcomes:s.group_outcomes||{},restLeft:s.rest_left||0,_snapshot:s});
        if(s.total_completed!==c.reps.length){const rec=await api(`/api/sessions/${activeSid}`);c.reps=rec.reps;}
        ui.renderTraining();
        deliverFeedback(s,c);
      }
      $('liveRunningBar').hidden=ui.lastRoute==='training';
    }catch(e){
      lost++;
      if(lost===3&&realCurrent()){stopCoachingVoice();ui.toast('本地连接中断；不再更新判断。15 秒无连接后服务会结束训练并释放设备。');afterTraining();}
    }finally{polling=false;}
  }
  function afterTraining() {
    if(!realCurrent()){
      if($('liveFrame')){$('liveFrame').hidden=true;$('liveFrame').removeAttribute('src');}
      if($('liveStale'))$('liveStale').hidden=true;
      $('trainDevice').disabled=false;$('trainFacing').disabled=false;$('selfOpen').hidden=false;
      $('selfPlaceholder').querySelector('span').textContent='开启摄像头，查看自己的完整动作。';
      return;
    }
    const c=ui.current,s=c._snapshot||snapshot;
    const stateText={preparing:'加载模型中',running:'真实识别中',paused:'分析暂停',rest:'组间休息',between:'本组完成',waiting:'等待画面',finishing:'正在收尾'};
    const multiView=s.view_mode==='auto'&&s.exercise==='squat';
    const autoView=s.view_mode==='auto' ? (multiView?'多角度计数':({left_side:'自动 · 左侧面',right_side:'自动 · 右侧面'}[s.view]||'正在识别侧面')) : '';
    $('trainModeTag').textContent=`${c.synthetic?'合成验收（非真人）':'真实识别'} · ${c.input_kind==='video'?'本地视频':'摄像头'}${autoView?' · '+autoView:''}${c.experimental?' · 实验规则':' · 安全默认'}`;
    $('trainModeTag').className='tag good';
    const phase=lost>=3?'连接中断':s.status==='running'&&s.motion?phases[s.motion.phase]:stateText[s.status]||'等待画面';
    $('phaseLabel').textContent=phase;$('phaseDetail').textContent=phase;
    $('liveState').textContent=c.synthetic&&s.status==='running'?'合成联调运行中':stateText[s.status]||'无法判断';
    const credited=s.total_credited??(c.quality_count?(s.total_qualified||0):(s.total_completed||0));
    $('repCount').textContent=s.set_count||0;
    $('totalRep').textContent=c.quality_count?`${credited} 已计入 / ${s.total_completed||0} 完整`:credited;
    if(c.quality_count){
      const target=c.plan.reduce((total,p)=>total+p.sets*p.target,0);
      $('sessionProgress').textContent=`${credited} / ${target} 已计入 · ${s.total_completed||0} 次完整动作`;
      $('sessionProgressFill').style.width=Math.min(100,100*credited/target)+'%';
    }
    const q=s.last_quality;
    const accepted=q?.overall==='pass'||(c.count_policy&&q?.overall==='unknown');
    const attempt=s.attempt_prompt;
    $('qualityDetail').textContent=attempt?(attempt.kind==='framing'?'画面中断 · 未计入':'需要调整 · 未计入'):
      accepted?'已计入':q?.overall==='fail'?'有动作偏差':q?'未完成':'等待完成动作';
    const activeCue=(s.feedback||[]).findLast(event=>event.meta.context_rev===s.context_rev);
    const failedCheck=q?.checks?.find(check=>check.verdict==='fail');
    const framing=framingCodeFor(s,c);
    const title=s.status==='rest'?`休息 ${s.rest_left} 秒`:activeCue?'动作纠正':attempt?(attempt.kind==='framing'?'机位提醒':'动作纠正'):
      framing?'机位提醒':failedCheck?'动作纠正':accepted?'最近一次已计入':'当前观察';
    $('feedbackTitle').textContent=title;
    const codes=s.motion?.reason_codes||[];
    const observations=codes.map(code=>{
      if(code==='LOW_VISIBILITY'&&multiView)return '请让肩、髋和膝清晰入镜，避免遮挡。';
      if(code==='UNSUPPORTED_VIEW'&&autoView)return '请侧身朝向镜头，保持全身入镜，等待自动识别。';
      return reason(code);
    });
    let message=detailText(s.detail);
    if(lost>=3)message='连接中断，显示的是最后收到的状态。';
    else if(activeCue)message=`动作不规范。${activeCue.text}`;
    else if(attempt&&s.status==='running')message=attempt.text;
    else if(s.status==='running'){
      if(framing)message=framingCues[framing];
      else if(failedCheck)message=`最近一次需要调整：${checkNames[failedCheck.check_id]||failedCheck.check_id}。`;
      else if(observations.length)message=[...new Set(observations)].join('；');
      else if(s.motion?.active_rep_id)message='动作进行中，完成后检查规范性。';
      else if(accepted)message='上一次动作已计入。';
      else message='请保持全身入镜并完成动作。';
    }
    $('feedbackText').textContent=voiceError?`${message} ${voiceError}`:message;
    document.querySelector('.feedback-box').hidden=false;
    $('stageSource').textContent=`A/B/C 真实链路 · 尝试 ${s.attempts||0} 次 · ${s.recording_status==='recording'?'正在录制到本机':s.recording_status==='failed'?'录像失败，分析继续':'未开启录像'} · 不上传`;
    if(c.synthetic)$('stageSource').textContent='合成 A 输入 → 实际 B/C 逻辑 · 非真人效果';
    $('manualTakeover').hidden=true;$('matchConsole').hidden=true;$('demoError').disabled=true;$('demoUnknown').disabled=true;
    $('trainCamera').disabled=true;$('trainCamera').textContent='输入由本地服务控制';$('trainDevice').disabled=true;$('trainFacing').disabled=true;
    $('pauseBtn').disabled=!!pending||!['running','paused','rest','between','waiting'].includes(s.status);
    $('nextSet').disabled=!!pending||!['running','paused','rest','between','waiting'].includes(s.status);
    $('nextExercise').disabled=$('nextSet').disabled||c.planIndex>=c.plan.length-1;
    $('stopBtn').disabled=!!pending||s.status==='finishing';
    $('liveRunningText').textContent=stateText[s.status]||'真实训练进行中';
    let image=$('liveFrame');
    if(!image){image=document.createElement('img');image.id='liveFrame';image.className='live-frame';image.alt='A 实际识别的原始画面与骨架';$('selfView').append(image);const badge=document.createElement('span');badge.id='liveStale';badge.className='live-stale';$('selfView').append(badge);}
    if(s.jpeg){const value='data:image/jpeg;base64,'+s.jpeg;if(image.src!==value)image.src=value;image.hidden=false;$('selfPlaceholder').hidden=true;}
    else{$('selfPlaceholder').hidden=false;$('selfPlaceholder').querySelector('span').textContent='正在等待真实输入画面';$('selfOpen').hidden=true;}
    $('trainVideo').hidden=true;image.style.transform=$('mirrorView').checked?'scaleX(-1)':'none';
    image.alt=c.synthetic?'合成骨架输入（仅联调）':'A 实际输出的画面与骨架';
    $('liveStale').hidden=s.status==='running'&&lost<3;
    $('liveStale').textContent=lost>=3?'连接中断 · 最后一帧':s.status==='paused'&&c.input_kind==='video'?'视频已暂停':s.status==='paused'?'分析暂停 · 骨架继续预览':s.status==='rest'?'组间休息 · 当前不计数':'当前不计数';
  }
  function checkHTML(check,experimental) {
    const names={squat_depth_minimum_angle_2d:'最小膝角（二维）',squat_depth_maximum_angle_2d:'最大膝角（二维）',pushup_range_minimum_angle_2d:'最小肘角（二维）',pushup_range_maximum_angle_2d:'最大肘角（二维）',squat_torso_control_minimum_feature_2d:'躯干偏离最小值',squat_torso_control_maximum_feature_2d:'躯干偏离最大值',pushup_trunk_control_minimum_angle_2d:'身体夹角最小值',pushup_trunk_control_maximum_angle_2d:'身体夹角最大值',valid_sample_coverage:'有效观测',valid_sample_count:'有效观测帧数',stable_evidence_duration:'稳定观察时长'};
    const metrics=(check.metrics||[]).filter(m=>m.value!==null&&names[m.code]).map(m=>`${names[m.code]}：${m.code==='valid_sample_coverage'?(m.value*100).toFixed(0)+'%':m.code==='valid_sample_count'?Math.round(m.value)+' 帧':Number(m.value).toFixed(1)+(m.unit==='degree'?'°':m.unit==='ms'?' 毫秒':'')}`).join(' · ');
    return `<p><b>${escape(checkNames[check.check_id]||check.check_id)}：${escape(quality(check.verdict,experimental))}</b>${check.reason_code?' · '+escape(reason(check.reason_code)):''}</p>${metrics?'<p class="small-print">'+escape(metrics)+'</p>':''}`;
  }
  function attemptLabel(record,attempt) {
    if(attempt.audit_status==='unclosed')return '未完成收尾';
    if(attempt.status==='aborted')return attempt.reason_code==='TRACKING_GAP'?'画面中断 · 未计入':'中止';
    if(attempt.status!=='completed')return '动作未完成 · 未计入';
    const verdict=attempt.quality_event?.overall||'unknown';
    if(record.count_policy&&verdict!=='fail')return '已计入';
    return quality(verdict,record.experimental);
  }
  function afterAnalysis() {
    const r=ui.activeRecord;if(r?.source!=='live')return;
    $('analysisSubtitle').textContent=`${r.date} · ${r.synthetic?'合成验收（非真人效果）':'真实识别'} · ${r.input_kind==='video'?'本地视频':'摄像头'} · ${r.status==='error'?'输入/分析失败':r.status==='interrupted'?'意外中断':'已保存'}`;
    document.querySelectorAll('#analysisContent .tag.demo').forEach(e=>e.textContent=r.synthetic?'合成验收':'真实检测');
    const disclosure=document.querySelector('.report-disclosure');
    const credited=r.summary.credited??(r.quality_count?r.summary.pass:r.summary.completed);
    disclosure.textContent=`已计入 ${credited} 次，完整动作 ${r.summary.completed} 次，确认偏差 ${r.summary.fail} 次。另有 ${r.summary.aborted} 次中止和 ${r.summary.incomplete} 次未完成。`;
    document.querySelectorAll('#analysisContent .error-summary,#analysisContent .review-board').forEach(e=>e.hidden=true);
    const qualityPanel=document.querySelector('#analysisContent .result-quality');
    if(qualityPanel&&r.count_policy){
      const rows=ui.reportFilter==='all'?r.reps:r.reps.filter(rep=>rep.set_id.startsWith(`set-${ui.reportFilter}-`));
      const counted=rows.filter(rep=>rep.credited).length;
      const errors=rows.length-counted;
      const width=rows.length?100*counted/rows.length:0;
      qualityPanel.innerHTML=`<h2>计数结果</h2><div class="result-rate">${counted}</div><p>次已计入</p><div class="quality-bar"><span style="width:${width}%"></span><span style="width:${rows.length?100-width:0}%"></span></div><div class="legend"><span>计入 ${counted}</span><span>确认偏差 ${errors}</span></div>`;
    }else if(qualityPanel){
      qualityPanel.querySelector('p').textContent=r.experimental?'已判定动作规则通过率':'规则关闭时保留原始计数';
    }
    document.querySelectorAll('#analysisContent .sched-time').forEach(e=>e.title='原始媒体时间');
    let section=$('liveResultDetails');if(section)section.remove();section=document.createElement('section');section.id='liveResultDetails';section.className='live-result-details';
    section.innerHTML=`<h2>真实尝试与检查证据</h2><div class="live-disclosure">${escape(detailText(r.detail))}<br>${r.recording.status==='ready'?'已保存本地录像；支持按原始动作区间定位。':'本次回放可查看保存的骨架。'} 骨架约 10Hz 保存。${r.summary.open?'尚有 '+r.summary.open+' 次尝试未完成收尾。':''}</div><div class="live-actions"><a class="btn outline small" href="/api/sessions/${encodeURIComponent(r.id)}/export" download>导出训练结果 JSON</a><button class="btn outline small" id="liveWholeReplay">回看整场${r.recording.status==='ready'?'录像':'骨架'}</button><button class="btn outline small" id="liveDeleteRecord">删除此本地训练记录</button></div>${r.attempts.map((a,i)=>`<details><summary>尝试 ${i+1} · ${a.exercise_id==='squat'?'深蹲':'俯卧撑'} · ${escape(attemptLabel(r,a))}</summary><p>${(a.start_ms/1000).toFixed(2)}–${a.end_ms===null?'结束时间缺失':(a.end_ms/1000).toFixed(2)+' 秒'}${a.reason_code?' · '+escape(reason(a.reason_code)):''}</p>${(a.quality_event?.checks||[]).map(c=>checkHTML(c,r.experimental)).join('')}</details>`).join('')||'<p>没有已结束的动作尝试。</p>'}`;
    $('analysisContent').append(section);
    if(r.synthetic)section.querySelector('h2').textContent='合成尝试与检查证据（非真人）';
    const observed=Object.entries(r.observation_reasons||{});
    if(observed.length){const p=document.createElement('p');p.className='live-disclosure';p.textContent='观察与计数门控：'+observed.map(([code,n])=>`${reason(code)}（${n} 帧）`).join('；');section.prepend(p);}
    $('liveWholeReplay').onclick=()=>ui.route('replay');
    $('liveDeleteRecord').onclick=async()=>{if(!confirm('永久删除这次本地训练记录、骨架和录像？原始导入视频不会删除。'))return;try{await api(`/api/sessions/${r.id}`,{method:'DELETE'});await records();ui.deletedRecord();ui.toast('本地训练记录已删除');}catch(e){ui.toast(e.message);}};
    if(ui.reportFilter!=='all'){const view=r.plan[+ui.reportFilter]?.view;document.querySelectorAll('#analysisContent .report-summary-meta span').forEach(e=>{if(e.textContent.startsWith('机位：'))e.textContent='机位：'+({auto:'自动识别',left_side:'身体左侧面',right_side:'身体右侧面',front:'正面',unknown:'未确认'}[view]||'未确认');});}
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
    $('replaySubtitle').textContent=`${r.date} · ${r.synthetic?'合成验收（非真人）':'真实检测'} · ${r.recording.status==='ready'?'本地录像':'仅保存骨架（非录像）'}`;
    const tag=document.querySelector('#page-replay .stage-top .tag');tag.textContent=r.recording.status==='ready'?(r.synthetic?'合成录制':'实际录像'):(r.synthetic?'合成骨架 · 约10Hz':'实际骨架 · 约10Hz');
    const rep=r.reps[ui.replayIndex];
    $('replayDetail').innerHTML=rep?`<span class="tag ${rep.quality==='fail'?'bad':rep.quality==='pass'?'good':'unknown'}">${escape(quality(rep.quality,r.experimental))}</span><h3>第 ${rep.completed_index} 次 · ${(rep.start_ms/1000).toFixed(2)}–${(rep.end_ms/1000).toFixed(2)} 秒</h3>${rep.checks.map(c=>checkHTML(c,r.experimental)).join('')}`:'<h3>无完整动作</h3><p>中止和未完成尝试请在报告中查看，不会伪造成完整回放片段。</p>';
    const note=document.querySelector('#page-replay .panel .small-print');if(note)note.textContent=r.recording.status==='ready'?'按实际源帧时间索引定位；未对丢失的源帧补画。':'没有保存录像，仅回放 A 实际输出的稀疏骨架；缺失时刻明确留空。';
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
    $('sessionInput').add(new Option('A/B/C 完整训练（需训练服务）','live'));
    const panel=document.createElement('div');panel.id='liveBridge';panel.className='live-bridge';panel.hidden=true;
    panel.innerHTML=`<h3>真实检测设置</h3><div class="live-bridge-status" id="liveServiceStatus">连接本机服务中…</div><div class="live-bridge-grid"><label>输入<select id="liveInput"><option value="camera">本机摄像头</option><option value="video">本地视频（无需摄像头）</option></select></label><label>机位<select id="liveView" aria-describedby="liveViewHint"><option value="auto">自动识别（推荐）</option><option value="left_side">身体左侧面朝镜头</option><option value="right_side">身体右侧面朝镜头</option><option value="front">正面预览（不计数）</option></select></label><label id="liveCameraLabel">摄像头编号<select id="liveCamera">${[0,1,2,3].map(i=>`<option>${i}</option>`).join('')}</select></label><label id="liveVideoLabel" hidden>选择本地视频<input id="liveVideoFile" type="file" accept="video/*,.mkv,.avi"><select id="liveUploaded" aria-label="已导入本地视频"><option value="">选择已导入视频</option></select></label></div><p id="liveUploadHint"></p><label>计数方式<select id="liveCountMode"><option value="quality">动作计数与纠正</option><option value="cycles">记录完整动作</option></select></label><label class="check-option"><input id="liveVoice" type="checkbox" checked>训练语音提醒</label><button type="button" id="liveVoiceTest" class="btn outline small">试听语音</button><p id="liveVoiceStatus" role="status"></p><label class="check-option"><input id="liveRecording" type="checkbox">保存本地录像，用于真实逐次回放（默认关闭）</label><p id="liveViewHint" aria-live="polite"></p>`;
    document.querySelector('.studio-camera').append(panel);
    const bar=document.createElement('div');bar.id='liveRunningBar';bar.className='live-running-bar';bar.hidden=true;
    bar.innerHTML='<span id="liveRunningText">真实训练进行中</span><button id="liveReturn">返回训练</button><button id="liveEnd">结束并保存</button>';document.body.append(bar);
    $('liveReturn').onclick=()=>ui.route('training');$('liveEnd').onclick=()=>command('stop',true);
    $('liveInput').onchange=()=>{$('liveCameraLabel').hidden=browserCamera||$('liveInput').value==='video';$('liveVideoLabel').hidden=$('liveInput').value!=='video';};
    $('liveView').onchange=modeChanged;
    $('liveVoiceTest').onclick=()=>{
      $('liveVoiceStatus').textContent='正在试听本机中文语音…';
      window.MoveSightVoice.play('动见语音测试。请让全身完整入镜。',{
        end:status=>{$('liveVoiceStatus').textContent=status==='completed'?'试听已播放。':status==='failed'?'无法播放本机中文语音，请检查系统语音和浏览器声音。':'试听已取消。';}
      },'voice_test');
    };
    $('liveVideoFile').onchange=()=>importVideo().catch(e=>ui.toast(e.message));
    $('liveUploaded').onchange=()=>{uploadId=$('liveUploaded').value;uploadFile=null;$('liveVideoFile').value='';};
    $('sessionInput').querySelector('option[value=live]').disabled=true;
    const oldInput=$('sessionInput').onchange;$('sessionInput').onchange=()=>{oldInput?.();modeChanged();};
    const handlers={startDemo:()=>liveSelected()?start():false,pauseBtn:()=>realCurrent()?command(snapshot.status==='paused'?'resume':'pause'):false,
      nextSet:()=>realCurrent()?command('next_set',snapshot.status==='running'||snapshot.status==='paused'):false,
      nextExercise:()=>realCurrent()?command('next_exercise',true):false,stopBtn:()=>realCurrent()?command('stop',true):false,
      playReplay:()=>ui.activeRecord?.source==='live'?playReplay():false,trainingAdvice:()=>realCurrent()?showAdvice():false};
    for(const [id,handler] of Object.entries(handlers)){const old=$(id).onclick;$(id).onclick=e=>{const result=handler();if(result===false)old?.call($(id),e);};}
    $('filterSource').add(new Option('A/B/C 服务检测','live'));
    window.addEventListener('pagehide',()=>{stopBrowserFeed();stopCoachingVoice();if(activeSid&&snapshot)fetch(`/api/sessions/${activeSid}/control`,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-MoveSight-Token':token},body:JSON.stringify({action:'stop',command_id:crypto.randomUUID(),expected_context_rev:snapshot.context_rev})}).catch(()=>{});});
    try{
      const boot=await refreshConnection();connected=true;
      browserCamera=!!boot.browser_camera;
      if(browserCamera){
        $('liveInput').options[0].textContent='本设备摄像头（画面发送到训练服务器）';
        $('liveCameraLabel').hidden=true;
      }
      syntheticService=!!boot.synthetic_fixture;
      if(syntheticService){$('liveInput').value='video';$('liveCountMode').value='cycles';$('liveInput').onchange();}
      boot.uploads.forEach(file=>$('liveUploaded').add(new Option(file.name,file.id)));
      $('sessionInput').querySelector('option[value=live]').disabled=false;
      modeChanged();await records();await poll();
      setInterval(poll,250);
    }catch(e){connected=false;modeChanged();$('sessionInput').querySelector('option[value=live]').disabled=true;}
    afterHome();
  }
  window.MoveSightBridge={attach,modeChanged,afterTraining,afterAnalysis,afterHistory,afterHome,afterReplay,updateReplay,resetReplay,
    end:()=>command('stop',true),quality,realCurrent,onRoute:(from,to)=>{if(realCurrent()&&from==='training'&&to!=='training'&&snapshot?.status==='running')command('pause');if(to==='prepare')modeChanged();if(to!=='replay')resetReplay();if($('liveRunningBar'))$('liveRunningBar').hidden=!realCurrent()||to==='training';}};
})();
