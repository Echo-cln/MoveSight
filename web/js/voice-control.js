/* Local ASR input. No browser cloud recognition or transcript/audio storage. */
(function(root){
const aliases={
 pause:['暂停','暂停一下','等一下','休息一下'],resume:['继续','继续训练','可以继续了'],
 next_set:['下一组','跳过休息','不休息了下一组','直接下一组','这组不做了'],
 next_exercise:['下一动作','下一个动作','换个动作','换动作'],
 manual_progression:['手动','切换手动','我自己控制','停在这个动作','留在当前动作','保持当前动作'],auto_progression:['恢复自动','恢复自动训练','自动推进'],
 stop:['结束训练','今天练完了','结束'],progress:['我做了多少次','还有几组','训练进度','现在多少次'],
 mute:['别说话了','关闭纠错语音','关闭语音'],mirror:['镜像','切换镜像'],
 confirm:['确认','确定','是的'],cancel:['取消','不用了','否']};
function parseVoice(text){
 const cleaned=String(text||'').normalize('NFKC').replace(/[\s\p{P}]/gu,'');
 if(!cleaned.startsWith('动见'))return null;
 const phrase=cleaned.slice(2).replace(/^(请|帮我)/,'');
 if(!phrase)return 'wake';
 return Object.keys(aliases).find(k=>aliases[k].includes(phrase))||null;
}
function stateKey(s){return s?[s.session_id,s.context_rev,s.status,s.plan_index,s.set,s.mode].join('|'):''}
function decideVoice(action,s,planLength,now,waiting){
 if(!s||!['running','paused','rest','between','waiting'].includes(s.status))return {message:'当前不能执行训练指令'};
 if(action==='cancel')return {message:'已取消确认'};
 if(action==='confirm'){
   if(!waiting||waiting.key!==stateKey(s)||now>waiting.until)return {message:'确认已过期，请重新发出指令'};
   return {execute:waiting.action};
 }
 if(action==='next_exercise'&&s.plan_index>=planLength-1)return {message:'已经是最后一个动作'};
 if(action==='pause'&&s.status==='paused'||action==='resume'&&s.status!=='paused')return {message:'当前状态无需执行此指令'};
 if(action==='stop'||action==='next_exercise'||action==='next_set'&&!['rest','between'].includes(s.status))
   return {confirmation:{action,key:stateKey(s),until:now+12000},message:action==='stop'?'确认结束训练？':action==='next_exercise'?'确认跳过当前动作并进入下一动作？':'确认提前进入下一组？'};
 if(action==='wake')return {message:'请说“动见，下一组”等指令'};
 if(['pause','resume','next_set','manual_progression','auto_progression','progress','mute','mirror'].includes(action))return {execute:action};
 return {message:'未识别到可执行指令'};
}
function pcm16(samples,rate){
 const n=Math.min(96000,Math.floor(samples.length*16000/rate)),out=new ArrayBuffer(n*2),v=new DataView(out);
 for(let i=0;i<n;i++){const a=Math.floor(i*rate/16000),b=Math.max(a+1,Math.floor((i+1)*rate/16000));let sum=0;for(let j=a;j<b&&j<samples.length;j++)sum+=samples[j];const x=Math.max(-1,Math.min(1,sum/(b-a)));v.setInt16(i*2,x<0?x*32768:x*32767,true);}return out;
}
class VoiceInput {
 constructor(opts){this.opts=opts;this.generation=0;this.stream=null;this.context=null;this.node=null;this.source=null;this.busy=false;this.starting=false;this.abort=null;this.reset();}
 reset(){this.parts=[];this.count=0;this.quiet=0;this.loud=0;this.pre=[];this.key='';}
 async start(){
  if(this.stream||this.starting)return;const g=++this.generation;this.starting=true;
  try{
   const status=await this.opts.status();if(g!==this.generation)return;if(!status.available)throw Error('请先安装本地 sherpa-onnx 及中文模型');
   this.opts.message('正在加载本地中文语音模型…');
   if(this.opts.prepare){const abort=new AbortController();this.abort=abort;const timer=setTimeout(()=>abort.abort(),30000);try{await this.opts.prepare(abort.signal);}finally{clearTimeout(timer);if(this.abort===abort)this.abort=null;}}
   if(g!==this.generation)return;
   const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1,...(this.opts.device?.()?{deviceId:{exact:this.opts.device()}}:{})},video:false});
   if(g!==this.generation){stream.getTracks().forEach(t=>t.stop());return;}this.stream=stream;
   const ctx=new AudioContext();this.context=ctx;await ctx.audioWorklet.addModule('/js/voice-worklet.js');await ctx.resume();
   if(g!==this.generation)return;
   this.source=ctx.createMediaStreamSource(stream);this.node=new AudioWorkletNode(ctx,'movesight-voice-capture');
   const mute=ctx.createGain();mute.gain.value=0;this.source.connect(this.node).connect(mute).connect(ctx.destination);
   this.node.port.onmessage=e=>this.consume(e.data,ctx.sampleRate);
   stream.getTracks().forEach(t=>t.onended=()=>this.stop('麦克风已断开'));
   this.opts.message('监听中 · 请说“动见，下一组”');
  }catch(e){if(g===this.generation)this.stop(e.message||'麦克风不可用');}finally{if(g===this.generation)this.starting=false;}
 }
 stop(message='语音控制已关闭'){
  ++this.generation;this.starting=false;this.busy=false;this.abort?.abort();this.abort=null;this.reset();
  this.node?.disconnect();this.source?.disconnect();this.stream?.getTracks().forEach(t=>t.stop());this.context?.close().catch(()=>{});
  this.node=this.source=this.stream=this.context=null;this.opts.message(message);
 }
 consume(x,rate){
  if(!this.stream||this.opts.blocked()||this.busy){this.reset();return;}
  const key=this.opts.key();if(!key){this.reset();return;}
  if(this.key&&this.key!==key)this.reset();
  let sum=0;for(const v of x)sum+=v*v;const voiced=Math.sqrt(sum/x.length)>.014;
  if(!this.count){this.pre.push(x);while(this.pre.reduce((n,a)=>n+a.length,0)>rate*.22)this.pre.shift();if(!voiced)return;this.parts=this.pre.slice();this.count=this.parts.reduce((n,a)=>n+a.length,0);this.key=key;this.loud=x.length;}
  else{this.parts.push(x);this.count+=x.length;if(voiced)this.loud+=x.length;}
  this.quiet=voiced?0:this.quiet+x.length;
  if(this.count>=rate*5.7||this.quiet>=rate*.45){const pieces=this.parts,count=this.count,loud=this.loud,captured=this.key;this.reset();if(loud<rate*.15)return;
   const all=new Float32Array(count);let i=0;for(const a of pieces){all.set(a,i);i+=a.length;}this.send(pcm16(all,rate),captured);}
 }
 async send(bytes,key){
  const g=this.generation;this.busy=true;const abort=new AbortController();this.abort=abort;const timeout=setTimeout(()=>abort.abort(),30000);this.opts.message('正在本地识别…');
  try{const r=await this.opts.recognize(bytes,abort.signal);if(g===this.generation&&!this.opts.blocked()&&key===this.opts.key()){await this.opts.result(r.text,key);}else if(g===this.generation)this.opts.message('训练状态已变化，请重新发出指令');}
  catch(e){if(g===this.generation)this.opts.message(e.message||'语音识别失败');}
  finally{clearTimeout(timeout);if(g===this.generation){this.abort=null;this.busy=false;this.reset();}}
 }
}
const api={parseVoice,stateKey,decideVoice,pcm16,VoiceInput};if(typeof module!=='undefined')module.exports=api;else root.MoveSightVoice=api;
})(typeof window!=='undefined'?window:globalThis);
