"""reverse_crunch: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "reverse_crunch"
CHECKS = (
    Check("range", "knee_hold", "outbound", "臀部卷起时膝角波动范围",
          "核对两帧中屈膝幅度变化，查看有无摆腿。"),
    Check("speed", "hip_thigh", "return", "回程髋角平均速率",
          "对比回落的髋膝变化，局部腰椎和接触状态需另核验。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
