"""machine_crunch: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "machine_crunch"
CHECKS = (
    Check("range", "elbow_motion", "outbound", "卷腹去程肘角波动范围",
          "对比躯干转动时肘角改变的大小，发力来源需其他证据。"),
    Check("speed", "trunk_thigh", "return", "躯干大腿夹角回程平均速率",
          "比较参考的躯干回程节奏。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
