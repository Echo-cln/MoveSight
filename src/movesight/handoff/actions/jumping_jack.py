"""jumping_jack: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "jumping_jack"
CHECKS = (
    Check("lag25", "wrist_elevation", "open_cycle", "张开时手脚四分之一行程时差",
          "正值表示腕部达到四分之一抬升的时刻晚于双踝张开。",
          pair="ankle_separation"),
    Check("lag75", "wrist_elevation", "return", "合拢时手脚四分之三行程时差",
          "核对手臂下落与双脚合拢的进度，实际落地另看接触证据。",
          pair="ankle_separation"),
    Check("peak", "hand_height_difference", "open_cycle", "张开时双腕高度差峰值",
          "正值表示左腕较高，复核动作方向与两腕同步性。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
