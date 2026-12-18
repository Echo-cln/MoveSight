import assert from 'node:assert/strict';
import {qualityReport,weekly,evidenceText} from '../web/js/report.mjs';
import {exportMetrics} from '../web/js/evaluate.mjs';
// Stored-record fixtures only. These check the arithmetic of the weekly report, not what any
// person's training looks like.
const rep=(exercise,quality,extra={})=>({exercise,set_id:'set-0-1',quality,error_id:quality==='fail'?'squat_depth':null,reason:quality==='fail'?'下蹲幅度不足':null,guidance:quality==='fail'?'增加下蹲幅度':null,start_ms:0,end_ms:1000,manual:false,...extra});
const session=(id,date,reps,source='browser')=>({id,date,source,plan:[{exercise:'squat'}],groupOutcomes:{'set-0-1':'completed'},reps});
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const near=(a,b,t=1e-9)=>a!==null&&a!==undefined&&Math.abs(a-b)<t;

// This week: 8 pass, 2 shallow, 2 manual, plus a unilateral exercise with both sides.
const curlPass=side=>rep('curl','pass',{error_id:null,evidence:{side,peak:side?120:100}});
const many=(n,make)=>Array.from({length:n},make);
const thisWeek=[
  session(1,'2026/12/14',[...many(8,()=>rep('squat','pass')),rep('squat','fail'),rep('squat','fail'),rep('squat','pass',{manual:true}),rep('squat','pass',{manual:true})]),
  session(2,'2026/12/16',[curlPass(0),curlPass(0),curlPass(0),curlPass(1),curlPass(1),curlPass(1)])
];
const lastWeek=[session(0,'2026/12/08',[...many(6,()=>rep('squat','pass')),rep('squat','fail'),rep('squat','fail'),rep('squat','fail')])];
const sample=session(9,'2026/12/15',[rep('squat','pass')],'sample');
const rec=thisWeek[1];
const rows=rec.reps.map((r,i)=>({...r,globalIndex:i,completed_index:i+1}));
const q=qualityReport([...thisWeek,...lastWeek,sample,{...thisWeek[0],id:1}],rec,rows);
check('form rate counts only judged repetitions',near(q.now.form,14/16)&&q.now.judged===16,'form '+q.now.form?.toFixed(3)+' judged '+q.now.judged);
check('valid repetitions include manual ones',q.now.valid===18,'valid '+q.now.valid+' (16 judged + 2 manual)');
check('shallow repetitions are counted',q.now.shallow===2&&q.before.shallow===3);
check('last week is a separate week',near(q.before.form,6/9)&&q.before.judged===9);
check('duplicate records and samples are ignored',q.now.judged===16&&!(q.top.some(x=>x.count>2)));
check('left-right gap is the relative peak difference',near(q.now.sideGap,20/110),'sideGap '+q.now.sideGap?.toFixed(4));
check('deviations are ranked by count',q.top.length===1&&q.top[0].id==='squat_depth'&&q.top[0].count===2);
check('the ranking carries its guidance',/增加下蹲幅度/.test(q.top[0].guidance)&&/下蹲幅度不足/.test(q.top[0].name));
check('the daily trend lists each training day',q.trend[0].exercise==='curl'&&q.trend[0].days.length===1&&near(q.trend[0].days[0].form,1));
const squatRows=thisWeek[0].reps.map((r,i)=>({...r,globalIndex:i,completed_index:i+1}));
const squat=qualityReport(thisWeek,thisWeek[0],squatRows);
check('a long set gets a first-half second-half comparison',squat.decline!==null&&near(squat.decline,1-.6),'decline '+squat.decline);
check('problem clips point at their repetitions',squat.clips.length===2&&squat.clips[0].globalIndex===8);
check('a suggestion names the repeated deviation',/下蹲幅度不足/.test(squat.suggestions[0])&&/下蹲幅度不足/.test(q.suggestions[0]));
check('a side gap of ten percent or more is mentioned',/左右两侧/.test(q.suggestions.join(' ')));
// The correction a prompt brought: the next judged repetition of the same record. The two
// shallow repetitions are followed by each other and then by manual records: nothing to read.
check('a correction needs a judged repetition after it',squat.followUps.length===1&&squat.followUps[0].prompted===1&&squat.followUps[0].corrected===0&&squat.followUps[0].id==='squat_depth');
const knee=extra=>rep('squat','fail',{error_id:'squat_knee',reason:'膝内扣',guidance:'膝盖对准脚尖'});
const kneeSession=session(3,'2026/12/16',[knee(),knee(),rep('squat','pass'),knee(),rep('squat','pass'),knee()]);
const followed=qualityReport([kneeSession],kneeSession,kneeSession.reps.map((r,i)=>({...r,globalIndex:i,completed_index:i+1})));
check('the repetition after a prompt decides',followed.followUps[0].prompted===3&&followed.followUps[0].corrected===2,'3 prompts, '+followed.followUps[0].corrected+' followed by a clean repetition');
check('a deviation that is mostly corrected is not dwelt on',!followed.suggestions.some(s=>/提示后纠正率/.test(s)),followed.suggestions.join(' | '));
const stubbornSession=session(4,'2026/12/16',[knee(),knee(),rep('squat','pass'),knee(),knee(),knee(),knee(),rep('squat','pass')]);
const stubborn=qualityReport([stubbornSession],stubbornSession,[]);
check('a deviation that mostly returns is named with its guidance',/「膝内扣」提示后纠正率 33%/.test(stubborn.suggestions[1])&&/膝盖对准脚尖/.test(stubborn.suggestions[1])&&/减轻负荷/.test(stubborn.suggestions[1]),stubborn.suggestions[1]);
const empty=qualityReport([],session(3,'2026/12/15',[]),[]);
check('no records leaves the figures empty',empty.now.form===null&&empty.now.judged===0&&empty.top.length===0&&empty.clips.length===0);
check('little data gives a cautious suggestion',/还少/.test(empty.suggestions[0]));
const both=qualityReport([...thisWeek,...lastWeek],rec,rows);
check('clean weeks without deviations do not invent a ranking',both.top.length===1);
assert.equal(weekly([...thisWeek,...lastWeek,sample,{...thisWeek[0],id:1}],rec.date)['股四头肌'].primary,2);
check('the weekly muscle totals ignore sample, duplicate and last-week sessions',true);

const text=evidenceText({peak:80,target:70,metric:'world_flexion',confirmMs:66,bridgedFrames:2,form:{valgus:.05,sideLean:2,heelRaise:null,kneeAhead:null,viewAngle:12,review:{checks:[{error:'ERR_KNEES_INSIDE',status:'unscored'},{error:'ERR_LIFTED_HEELS',status:'unscored'}]}}});
check('evidence names unscored deviations as untrained',/深蹲偏差复核/.test(text)&&/暂无已训练模型/.test(text)&&/机位约 12°/.test(text)&&/复位确认用时 66 ms/.test(text)&&/桥接 2 帧/.test(text));
const event=exportMetrics({id:5,reps:[{exercise:'squat',set_id:'set-0-1',start_ms:0,end_ms:900,quality:'fail',error_id:'squat_depth',prompt:{cue:'squat_depth_repeat',start_ms:40},evidence:{peak:60,confirmMs:70,bridgedFrames:1,viewAngle:20,form:{valgus:.1}}}],lowConfidence:[]}).events[0];
check('evaluation export keeps the new fields and maps a tip back to its issue',event.prompt.cue==='squat_depth'&&event.confirm_ms===70&&event.bridged_frames===1&&event.view_angle===20&&event.form.valgus===.1);
console.log('PASS',passed,'report checks');
