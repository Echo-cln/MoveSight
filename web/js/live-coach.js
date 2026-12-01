/* D: local training-flow prompts only, not C quality feedback. */
function flowCue(previous,next){
  if(!previous||!next||previous.session_id!==next.session_id||next.synthetic)return null;
  if(["paused","waiting","error","interrupted","preparing"].includes(next.status))return null;
  const name=next.exercise==="pushup"?"俯卧撑":"深蹲";
  if(next.status==="completed")return previous.status==="completed"?null:"本次训练已结束，报告已保存。";
  if(["stopped","ended","finishing"].includes(next.status))return null;
  if(next.status==="rest"&&previous.status!=="rest"&&previous.status!=="paused"&&previous.status!=="waiting")
    return next.next_exercise
      ? `本组完成，休息${next.rest_left}秒后进入${next.next_exercise==="pushup"?"俯卧撑":"深蹲"}。想停留可切换手动推进。`
      : next.rest_left>0?`本组完成，休息${next.rest_left}秒。`:"本组完成，准备下一组。";
  if(next.status==="between"&&previous.status!=="between"&&previous.status!=="paused"&&previous.status!=="waiting")
    return previous.status==="rest"?"已切换手动推进，准备好后进入下一组。":"本组完成，准备好后进入下一组。";
  if(next.status==="running"&&(previous.status==="preparing"||previous.context_rev!==next.context_rev&&(
    previous.plan_index!==next.plan_index||previous.set!==next.set)))return `开始${name}，第${next.set||1}组。`;
  return null;
}
if(typeof module!=="undefined")module.exports={flowCue};
if(typeof window!=="undefined")window.MoveSightFlowCue=flowCue;
