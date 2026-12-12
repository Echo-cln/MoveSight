"""seated_cable_row: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_cable_row"
CHECKS = (
    Check("range", "trunk_angle", "outbound", "后拉时躯干大腿夹角变化范围",
          "对照后拉过程中躯干角度变化，肩胛运动需附加点位。"),
    Check("speed", "elbow_row", "return", "划船回程肘角平均速率",
          "核对伸肘回程节奏，另查器械回弹情况。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
