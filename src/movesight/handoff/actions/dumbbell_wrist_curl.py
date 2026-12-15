"""dumbbell_wrist_curl: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_wrist_curl"
CHECKS = (
    Check("change", "wrist_turn", "bottom", "掌心向上版本的手腕投影转角变化",
          "画面顺时针方向为正，需先由掌面证据确认握向。",
          baseline="neutral_start"),
    Check("range", "elbow_angle", "lower", "下放时肘角波动范围",
          "对照腕部运动中肘关节位置能否保持稳定。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
