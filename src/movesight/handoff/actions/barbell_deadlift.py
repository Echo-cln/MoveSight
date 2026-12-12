"""barbell_deadlift: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "barbell_deadlift"
CHECKS = (
    Check("lag25", "shoulder_y", "pull", "肩髋起拉四分之一行程时差",
          "正值表示肩较髋晚达到该阶段的四分之一，请核对原帧。",
          pair="hip_y"),
    Check("peak", "hand_shin_proxy", "lower", "回落时腕与小腿轴最大间距",
          "比较手腕路径，避免把腕点直接当作杠铃中心。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
