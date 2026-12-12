"""machine_chest_fly: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "machine_chest_fly"
CHECKS = (
    Check("lag25", "left_hand_reach", "outbound", "左右腕相对肩合拢四分之一行程时差",
          "正值表示左腕较晚达到该进度，对照双腕横向位移。",
          pair="right_hand_reach"),
    Check("lag25", "left_hand_reach", "return", "左右腕相对肩张开四分之一行程时差",
          "核对两侧腕部返回时序。",
          pair="right_hand_reach"),
    Check("gap", "left_elbow_hold", "target", "合拢端左右肘角差峰值",
          "正值表示左肘投影角更大，真实肘角还受透视影响。",
          pair="right_elbow_hold"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
