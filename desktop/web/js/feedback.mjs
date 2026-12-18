import {EX} from './library.mjs';
import {variants} from './profiles.mjs';
import {repeatTips} from './coach-tracker.mjs';
const prompts = {
  lateralRaise:['平稳向两侧抬臂，缓慢放回。','轻微屈肘，减少躯干摆动。'],
  shoulderExtension:['手臂伸直向后抬到位，再控制放回体侧。','保持躯干稳定，手臂不要向体侧甩。'],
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
  const rule=(id,name,cue,basis,views=['front','side','oblique'])=>({id,name,cue,basis,views});
  checks.pushup.push(rule('pushup_high','髋部抬高','略微降低髋部，让肩髋脚踝保持一线。','髋点在肩踝连线上方，偏移占比持续超过阈值。'));
  checks.squat.push(rule('squat_torso','躯干前倾较多','放慢下降，保持躯干稳定。','躯干相对起始姿势的倾角变化。'));
  // Squat deviations of the professional taxonomy, each trained on labelled squats
  // (training/form_train.py). Each is visible from part of the viewing range only, and is
  // corrected only when its model is confident; otherwise it stays a review.
  const squatForm=[
    rule('squat_side','躯干侧偏','保持躯干居中，重心落在两脚之间。','正面半圈可见：躯干中线、肩线与骨盆相对本人此前动作的偏移。',['front','oblique']),
    rule('squat_heel','脚跟抬起','重心放在全脚掌，必要时减小下蹲深度。','各角度可见：脚跟相对前脚掌抬高，对照本人此前动作。'),
    rule('squat_knees_forward','膝盖超过脚尖','下蹲时髋部再向后坐，保持脚掌踩实。','侧面半圈可见：膝位于脚尖前方；模型尚不足以纠错，仅作复核。',['side','oblique']),
    rule('squat_return','复位不完整','请完全站直、伸展髋膝后再开始下一次。','转向后长时间停在复位线以上且近乎静止。')
  ];
  checks.squat.push(...squatForm);
  for(const id of Object.keys(EX)){
    const k=variants[id]||id;
    if(!checks[id]&&prompts[k]){
      const [depth,control]=prompts[k];
      checks[id]=[rule(id+'_depth','动作幅度不足',depth,EX[id].phases.join(' → ')),rule(k+'_control','姿势需要调整',control,'关键关节相对位置与偏差帧占比')];
    }
  }
  // The lateral raise's deviations of the same taxonomy, trained on labelled arm abductions
  // (training/form_train.py --exercise lateralRaise). They are corrections only where their
  // model is confident. A folded arm is read from up to 40 degrees, without a reference: the
  // wrist comes closer to the shoulder than the arm is long, for everyone. The shoulder, the
  // head and the swing are read only from the frontal half, where the ear's distance from the
  // shoulder and the tilt of the head still show, each against the person's own earlier raises.
  const raiseForm=[
    rule('lateralRaise_bent','手臂弯曲','手肘微屈即可，向体侧抬臂，小臂不要向耳朵收或向前甩。','40° 内可见：腕到肩的距离短于上臂加前臂之和，不随体型改变；手臂前摆时同样显短，一并提示。手臂指向镜头时不读。',['front','oblique']),
    rule('lateralRaise_shoulder','耸肩','肩膀下沉，让脖子离开耳朵后再抬臂。','正面半圈可见：抬起时耳朵离抬臂侧肩膀比平时近，对照本人此前的动作。',['front','oblique']),
    rule('lateralRaise_head','头向一侧偏','目视前方，头保持正直，不要倒向抬臂的一侧。','正面半圈可见：两耳连线的转角与鼻子偏离两耳中点的距离，对照本人垂臂时的姿势。',['front','oblique']),
    rule('lateralRaise_forward','手臂前摆','向体侧抬臂，不要向前甩。','正面半圈可见：腕部比肩膀更靠近镜头；模型尚不足以纠错，仅作复核。',['front','oblique'])
  ];
  (checks.lateralRaise??=[]).push(...raiseForm);
  // The shoulder extension's deviations, fixed rules read from the picture against the person's
  // own hanging posture (pose-coach.mjs EXTENSION_*). No model was fitted for them: each says
  // where in the viewing range it can be read.
  const extensionForm=[
    rule('shoulderExtension_bent','手臂弯曲','手肘微屈即可，把手臂伸直向后伸展，不要靠屈肘把哑铃提起来。','手臂在画面内时可见：腕到肩的距离短于上臂加前臂之和的 96%，对照本人垂臂时。'),
    rule('shoulderExtension_torso','躯干前倾','保持躯干直立、收紧核心，不要随着手臂前倾借力。','手臂向后的那一侧可见：肩膀向体前移出超过躯干长的 10%，对照本人垂臂时的姿势。'),
    rule('shoulderExtension_turn','躯干转动','髋和肩朝正前方，不要靠转身把手臂带上去。','各角度可见：两肩在画面里比垂臂时分开超出躯干长的 20%；正面半圈（两肩垂臂时显示不窄于 0.7 躯干宽）另读三维坐标：肩线相对髋线转过 15 度，对照本人垂臂时。'),
    rule('shoulderExtension_shoulder','耸肩','肩膀先下沉，让脖子离开耳朵，再用肩带动手臂向后。','耳或鼻到抬起侧肩膀的垂直距离比垂臂时缩短超过大腿长的 15%；躯干前倾时不读。'),
    rule('shoulderExtension_side','手臂向体侧甩开','手臂向正后方伸展，不要向体侧甩开。','正面半圈可见：腕部向体侧移出超过躯干长的一半，对照本人垂臂时的位置。')
  ];
  checks.shoulderExtension.splice(2,0,...extensionForm);
  // The same reminder for every other cyclic exercise, before the variants copy their rules.
  for(const k of ['lunge','pushup','bridge','deadbug','calf','curl','press','row','deadlift','lateralRaise','shoulderExtension'])
    (checks[k]??=[]).push(rule(k+'_return','复位不完整','请回到起始姿势并停稳后再做下一次。','转向后长时间停在复位线以上且近乎静止。'));
  for(const [id,k] of Object.entries(variants)){
    if(!checks[id])checks[id]=checks[k].map(r=>({...r,id:r.id===k+'_depth'?id+'_depth':r.id}));
  }
  // The loaded squat variants share every squat rule; their own depth rule stays first.
  for(const k of ['goblet','barbellSquat'])checks[k].push(...checks.squat.filter(r=>['squat_tempo','squat_torso','squat_knee',...squatForm.map(r=>r.id)].includes(r.id)));
  // The specific tip for an issue that keeps coming back is a rule too, so it has a name and a voice line.
  for(const [id,text] of Object.entries(repeatTips)){
    const exercise=id.slice(0,id.indexOf('_'));
    (checks[exercise]??=[]).push(rule(id+'_repeat','连续出现同一偏差',text,'同一偏差连续三次出现后的具体指导。'));
  }
}
