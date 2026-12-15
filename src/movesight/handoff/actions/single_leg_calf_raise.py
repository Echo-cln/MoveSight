"""single_leg_calf_raise: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "single_leg_calf_raise"
CHECKS = (
    Check("change", "heel_lift", "target", "支撑侧抬跟相对高度变化",
          "比较可见侧脚跟和脚尖的相对位置。",
          baseline="ready"),
    Check("range", "support_knee", "outbound", "支撑侧膝角波动范围",
          "核对提踵过程中的膝部稳定性，另一脚接触情况另核验。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
