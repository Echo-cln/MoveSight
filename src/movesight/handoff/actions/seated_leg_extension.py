"""seated_leg_extension: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_leg_extension"
CHECKS = (
    Check("range", "thigh_height", "outbound", "伸膝时大腿两端高度差波动范围",
          "对照伸膝时膝与髋的相对高度。"),
    Check("speed", "knee_extension", "return", "腿屈伸回程平均膝角速率",
          "对照屈膝回程速度，配重撞击另核验。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
