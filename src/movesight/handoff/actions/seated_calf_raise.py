"""seated_calf_raise: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_calf_raise"
CHECKS = (
    Check("change", "heel_lift", "target", "坐姿提踵相对高度变化",
          "比较同版本台面和座高下的抬跟幅度。",
          baseline="ready"),
    Check("turnback", "heel_lift", "return", "脚跟回落反向行程",
          "对照回落中反向移动的总量，并检查点位抖动。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
