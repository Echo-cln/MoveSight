/* D service boundary. Does not modify the V0.11 simulation state machine. */
(()=>{'use strict';
const status=document.getElementById('backendStatus'), output=document.getElementById('backendResult');
const connect=document.getElementById('backendConnect'), test=document.getElementById('backendTest');
if(!status||!output||!connect||!test)return;
async function request(path,options={}){
  if(options.method&&options.method!=='GET'){
    const boot=await fetch('/api/bootstrap',{cache:'no-store'});
    if(boot.ok){const data=await boot.json();options.headers={...(options.headers||{}),'X-MoveSight-Token':data.token};}
  }
  const res=await fetch('/api/v1/'+path,{...options,cache:'no-store',signal:AbortSignal.timeout(15000)});
  if(!res.ok)throw new Error('HTTP '+res.status);
  return await res.json();
}
async function check(){
  connect.disabled=true;
  try{const data=await request('capabilities');if(data.schema_version!=='2.0.0'||data.service!=='movesight-d')throw new Error('协议不兼容');
    status.textContent='已连接 · Schema '+data.schema_version+(data.live?' · 真实训练、保存与回放可用':' · 仅离线诊断，实时识别未启用');return true;
  }catch(e){status.textContent='未连接算法服务 · 仍可使用自主训练与流程演示';return false;}
  finally{connect.disabled=false;}
}
connect.addEventListener('click',check);
test.addEventListener('click',async()=>{
  test.disabled=true;output.hidden=false;output.textContent='正在运行 B/C 联调…';
  try{if(!await check())throw new Error('请通过 Python 应用服务打开网页。');
    const results=[];for(const exercise of ['squat','pushup']){
      const r=await request('diagnostics/bc',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({exercise,scenario:'complete'})});
      if(r.synthetic!==true||r.schema_version!=='2.0.0')throw new Error('联调数据来源不明');
      results.push((exercise==='squat'?'深蹲':'俯卧撑')+'：完整动作 '+r.counts.completed+' 次 · 最终质量 '+r.final_quality.map(q=>q.overall).join('、'));
    }output.textContent='B/C 引擎联调（合成姿态输入）\n'+results.join('\n')+'\n未使用摄像头；未播放语音；不写入训练记录。';
  }catch(e){output.textContent='联调未完成：'+e.message;}
  finally{test.disabled=false;}
});
})();
