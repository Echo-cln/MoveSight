// Follows one issue across the repetitions of a set. The repetition after a prompted issue
// decides whether the prompt worked: the same issue again extends a run, a clean repetition
// acknowledges the improvement. Three of the same issue in a row bring a specific tip.
// It never changes a count, a quality verdict, or what the rules report.
const acknowledgements={
  depth:'这次动作幅度已经改善，请保持当前节奏。',
  form:'这个问题已经改善，继续保持。'
};
// More concrete than the single-repetition cue, for an issue that keeps coming back.
export const repeatTips={
  squat_depth:'连续三次下蹲幅度不足。先减轻负重，双脚踩稳，向后坐下，蹲到大腿接近水平再起身。',
  squat_torso:'连续三次躯干前倾过多。收紧核心，胸口打开，让髋部向后坐，而不是膝盖往前顶。',
  squat_knee:'连续三次膝盖内扣。起身时让膝盖对准脚尖方向，先减轻负重，必要时原地练习向外顶膝。',
  squat_heel:'连续三次脚跟抬起。重心放在全脚掌，脚尖稍微向外转，或先减小下蹲深度。',
  squat_knees_forward:'连续三次膝盖明显超过脚尖。下蹲时髋部再向后坐一点，或把脚跟垫高少许。',
  pushup_depth:'连续三次下放不足。放慢速度，让胸部降到接近地面后再推起。',
  pushup_alignment:'连续三次髋部偏离。收紧臀部和腹部，让肩、髋、踝保持一线。',
  pushup_high:'连续三次髋部抬高。略微降低髋部，眼睛看向地面前方一点。',
  curl_swing:'连续三次身体借力。减轻重量，让上臂贴住躯干，只活动肘关节。',
  press_lean:'连续三次躯干后仰。减轻重量，收紧腹部，肋骨下沉后再上推。',
  row_swing:'连续三次躯干借力。减轻重量，保持躯干不动，只用手臂把哑铃拉回。',
  lunge_balance:'连续三次失去稳定。缩小步幅，放慢速度，必要时扶稳。',
  deadbug_stability:'连续三次躯干失稳。减小手脚伸展幅度，腰部始终贴住垫面。',
  bridge_stability:'连续三次肩部移动。让肩胛骨稳住，只抬髋，不要用颈部借力。',
  lateralRaise_depth:'连续三次抬臂不足。减轻重量，放慢速度，抬到与肩齐平再放下。',
  lateralRaise_shoulder:'连续三次耸肩。减轻重量，肩膀先向下沉，让脖子离开耳朵后再抬臂。',
  lateralRaise_head:'连续三次头向一侧偏。目视前方，下巴微收，头保持正直。',
  lateralRaise_bent:'连续三次手臂弯曲。减轻重量，手肘只微屈，把小臂伸直一些。',
  shoulderExtension_control:'连续三次躯干不稳。减轻重量，站稳后用肩带动手臂向后伸展，不要向体侧甩。',
  shoulderExtension_bent:'连续三次手臂弯曲。减轻重量，手肘只微屈，想象用手腕把哑铃送到身后。',
  shoulderExtension_torso:'连续三次躯干前倾。收紧核心、胸口挺直，幅度小一点，不要靠前倾借力。',
  shoulderExtension_turn:'连续三次躯干转动。髋部朝正前方站稳，只用肩关节把手臂向后送。',
  shoulderExtension_shoulder:'连续三次耸肩。减轻重量，肩膀先向下沉，让脖子离开耳朵再抬臂。',
  shoulderExtension_side:'连续三次手臂向体侧甩开。减轻重量，想象身后有一面墙，把手臂贴着它向后伸。'
};
const generic={
  depth:'连续三次幅度不足。减轻负重或放慢速度，先把幅度做完整。',
  form:'连续三次姿势偏离。减轻负重，放慢速度，先保证姿势稳定。'
};
// The loaded squats use the tips written for the plain squat.
const tipFor=issue=>repeatTips[issue]??repeatTips[issue.replace(/^(goblet|barbellSquat)_/,'squat_')];

export class CorrectionTracker{
  constructor(){this.issue=undefined;this.run=0}
  reset(){this.issue=undefined;this.run=0}
  // rep is a finished repetition with `error` (a cue id or null) and `manual`.
  // Returns null, {kind:'improved',cue,run}, or {kind:'repeat',cue,run,text}.
  // `cue` of a repeat is the tip's id, so the application can find its rule.
  review(rep){
    if(rep.manual)return null;
    const issue=rep.error||null;
    if(this.issue===undefined){this.issue=issue;this.run=issue?1:0;return null}
    let outcome=null;
    if(issue&&issue===this.issue){
      this.run++;
      if(this.run%3===0){
        const tip=tipFor(issue);
        outcome={kind:'repeat',cue:(tip?issue.replace(/^(goblet|barbellSquat)_/,'squat_'):issue)+'_repeat',issue,run:this.run,text:tip||generic[/_depth$/.test(issue)?'depth':'form']};
      }
    }else{
      if(this.issue&&!issue)outcome={kind:'improved',cue:this.issue,run:this.run,text:acknowledgements[/_depth$/.test(this.issue)?'depth':'form']};
      this.run=issue?1:0;
    }
    this.issue=issue;
    return outcome;
  }
}
