import {EX} from './library.mjs';
import {variants} from './profiles.mjs';
const prompts = {
  lateralRaise:['平稳向两侧抬臂，缓慢放回。','轻微屈肘，减少躯干摆动。'],
  wristCurl:['前臂保持固定，小幅活动手腕后还原。','请保持前臂稳定，让手腕带动动作。'],
  overheadTricepsExtension:['控制伸肘幅度，缓慢回到起点。','上臂保持稳定，避免来回晃动。'],
  cableTricepsPushdown:['平稳下压，再控制手臂回位。','上臂靠近身体，避免前后摆动。'],
  legCurl:['在可控范围内屈膝，缓慢还原。','保持坐姿稳定，避免身体前后晃动。'],
  seatedCalf:['前脚掌稳定，平稳抬起脚跟。','保持膝部稳定，减少身体晃动。'],
  legExtend:['在舒适范围内伸膝，再缓慢回位。','保持坐姿稳定，避免借力摆动。'],
  hipOut:['平稳向两侧打开膝盖，再慢慢合拢。','保持身体稳定，两侧膝盖同步移动。'],
  hipIn:['膝盖平稳内收，再缓慢还原。','保持身体稳定，两侧膝盖同步移动。'],
  bench:['在可控范围内推起，缓慢下放。','保持躯干稳定，减小晃动。'],
  machineChestFly:['平稳合拢双臂，再受控打开。','保持两侧手臂同高，减少身体晃动。'],
  supineCrunch:['缓慢卷起上背，控制还原。','收紧腹部，保持动作平稳。'],
  reverseCrunch:['控制骨盆卷起，慢慢回位。','减少双腿摆动，控制回落。'],
  forearmPlank:['调整支撑姿势后继续。','肘部放在肩下，保持肩髋脚踝成一线。'],
  machineCrunch:['缓慢向前卷腹，再平稳回位。','保持骨盆稳定，减少借力。'],
  seatedCableRow:['将手柄拉向躯干，再缓慢回位。','保持躯干稳定，避免后仰借力。'],
  latPulldown:['控制屈肘幅度，再缓慢还原。','保持躯干稳定，避免前后摆动。'],
  cableFacePull:['平稳向面部拉回，再控制还原。','手腕保持在面部附近，控制身体晃动。'],
  jumpingJack:['手臂上举时双脚同步打开，再回到起点。','两臂同步抬起，配合双脚开合。'],
  mountainClimber:['保持支撑，交替向前提膝再还原。','肩部稳定，控制髋部起伏。']
};
export function expandRules(checks){
  const rule=(id,name,cue,basis)=>({id,name,cue,basis,views:['front','side','oblique']});
  checks.pushup.push(rule('pushup_high','髋部抬高','略微降低髋部，让肩髋脚踝保持一线。','髋点在肩踝连线上方，偏移占比持续超过阈值。'));
  checks.squat.push(rule('squat_torso','躯干前倾较多','放慢下降，保持躯干稳定。','躯干相对起始姿势的倾角变化。'));
  for(const [id,x] of Object.entries(EX)){
    const k=variants[id]||id;
    if(!checks[id]&&prompts[k]){
      const [depth,control]=prompts[k];
      checks[id]=[rule(id+'_depth','动作幅度不足',depth,x.phases.join(' → ')),rule(k+'_control','姿势需要调整',control,'关键关节相对位置与偏差帧占比')];
    }
  }
  for(const [id,k] of Object.entries(variants)){
    if(!checks[id])checks[id]=checks[k].map(r=>({...r,id:r.id===k+'_depth'?id+'_depth':r.id}));
  }
  for(const k of ['goblet','barbellSquat'])checks[k].push(...checks.squat.filter(r=>['squat_tempo','squat_torso'].includes(r.id)));
}
