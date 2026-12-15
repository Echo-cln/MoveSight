"""seated_leg_curl: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_leg_curl"
CHECKS = (
    Check("range", "hip", "curl", "屈膝阶段髋角波动范围",
          "检查大腿与躯干夹角随屈膝改变的程度。"),
    Check("speed", "knee", "return", "膝部伸展回程平均角速率",
          "对照伸膝回程节奏，配重碰撞另需器械证据。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
