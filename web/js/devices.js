/* One shared browser preview; stored preferences are not camera calibration. */
(function(root){
const defaults=Object.freeze({deviceId:'',micId:'',camera:0,view:'unknown',mirror:true,guide:true,recording:false,feedbackText:true,feedbackVoice:false,flowVoice:false,skipPreflight:false});
function normalize(value){const v={...defaults,...value};return {...defaults,deviceId:typeof v.deviceId==='string'?v.deviceId.slice(0,512):'',micId:typeof v.micId==='string'?v.micId.slice(0,512):'',camera:[0,1,2,3].includes(+v.camera)?+v.camera:0,view:['unknown','left_side','right_side','front'].includes(v.view)?v.view:'unknown',...Object.fromEntries(Object.keys(defaults).filter(k=>typeof defaults[k]==='boolean').map(k=>[k,typeof v[k]==='boolean'?v[k]:defaults[k]]))};}
let prefs=defaults;
try{prefs=normalize(JSON.parse(localStorage.getItem('movesight-devices-v1')||'{}'));}catch{}
const get=()=>prefs;
function set(patch,requireStorage=false){const next=normalize({...prefs,...patch});try{localStorage.setItem('movesight-devices-v1',JSON.stringify(next));}catch(error){if(requireStorage)throw error;}prefs=next;return prefs;}
const topics={
 camera:['摄像头与机位','<p>先开启预览，确认全身入镜、光线均匀、周围空间充足。预览不是自动检测，不会计数或录像。</p><h3>选对视角</h3><p>当前深蹲和俯卧撑使用确认的身体侧面自动计次。正面可查看画面与骨架，但当前深蹲和俯卧撑的正面画面暂不支持自动计数；斜侧或未确认机位同样不计数。镜像仅翻转显示，不改变身体左右。</p><h3>选择设备</h3><p>动作识别使用本机默认摄像头。浏览器预览可以选择已识别的外接设备。若浏览器拒绝访问，请检查站点权限和 Windows 的摄像头隐私设置。正式训练会先释放预览，再由算法服务唯一采集。</p>'],
 modes:['动作识别与计数','<p>真实识别目前仅支持深蹲、俯卧撑。其他动作可使用手动记录；流程演示使用模拟数据。</p><p>自动推进按计划切组和休息，动作候选只提供确认式匹配建议。选择手动推进可随时接管。正面或不可观测时保留拒判；看见骨架不代表能够计数。</p><p>实验规范性规则尚未完成人体验证，默认关闭；它们不等同于医学或健身专业评估。</p>'],
 voice:['语音与反馈','<p>流程语音和动作纠错语音可独立开启。纠错语音使用本地中文语音；本地视频分析只提供文字纠错。</p><p>训练中可开启本地语音控制，安装 sherpa-onnx 模型后说“动见，下一组”“动见，暂停”“动见，下一动作”。跳过未完成训练及结束需要再次确认。系统播报期间暂时暂停监听，避免回声误触发。</p><p>设备中心可选择麦克风；测试仅显示本机音量，不进行转写或保存。训练语音控制沿用所选麦克风。</p>'],
 privacy:['隐私与本地记录','<p>摄像头、麦克风和识别在本机处理。预览不保存画面或音频。真实训练的事件与约 10Hz 骨架写入本机，只有主动开启录像才保存视频。</p><p>关闭预览、离开设备页面或开始真实训练时释放预览设备。训练中退出或断开服务按会话规则收尾。真实记录可在报告中单次删除；清除浏览器记录不删除 SQLite 数据。</p>'],
 report:['训练报告与回放','<p>首页本周统计只包含真实和手动训练，示例及模拟记录不计入。手动、模拟、示例与真实数据有明确来源。已判定通过率 = 通过次数 ÷（通过 + 未通过），未知不计入分母。实验规则结果不是动作规范性的医学结论。</p><p>真实录像须在训练前启用；未录制时可查看已保存的实际骨架。纠错前后变化属于时序关联，不证明因果。反馈请求与回执分开记录；语音完成是浏览器回调，不是实际听觉验证。缺少回执不代表已播报。完整证据、回执和原始事件可在报告中展开或导出。</p>'],
 about:['关于动见','<p>MoveSight V0.16 · 本地智能训练工作台。</p><p>支持训练计划、动作记录、深蹲与俯卧撑识别及训练回放。</p>']};
const $=id=>document.getElementById(id);
function help(key){const t=topics[key];if(!t)return;$('deviceHelpTitle').textContent=t[0];$('deviceHelpBody').innerHTML=t[1];if(!$('deviceHelpDialog').open)$('deviceHelpDialog').showModal();}
function capability(view,plan=[]){const unsupported=plan.some(p=>['front','oblique'].includes(p.view));if(unsupported)return {count:false,text:'计划含正面或斜侧机位，该组仅观察，不自动计次。'};if(view==='front')return {count:false,text:'正面观察 · 当前不自动计次'};if(!['left_side','right_side'].includes(view))return {count:false,text:'机位未确认 · 当前不自动计次'};return {count:true,text:'已选择侧面 · 支持自动计次'};}
const api={defaults,normalize,get,set,help,capability};if(typeof module!=='undefined')module.exports=api;else root.MoveSightDevices=api;
})(typeof window!=='undefined'?window:globalThis);
