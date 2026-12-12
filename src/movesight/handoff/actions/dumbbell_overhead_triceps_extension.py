"""dumbbell_overhead_triceps_extension: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_overhead_triceps_extension"
CHECKS = (
    Check("range", "upperarm", "extend", "伸肘阶段上臂相对躯干角幅度",
          "对照上臂位置，区分肘角改变与整个上臂摆动。"),
    Check("range", "trunk_shift", "extend", "伸肘阶段肩髋横向变化范围",
          "核对上举时肩髋相对位置，腰椎局部形态需其他证据。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
