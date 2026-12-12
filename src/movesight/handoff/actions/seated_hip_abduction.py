"""seated_hip_abduction: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_hip_abduction"
CHECKS = (
    Check("lag25", "left_open", "outbound", "双膝外开四分之一行程时差",
          "正值表示左膝相对髋点较晚到达该行程，请复核左右机位。",
          pair="right_open"),
    Check("lag75", "left_open", "outbound", "双膝外开四分之三行程时差",
          "比较接近目标处的两侧进度。",
          pair="right_open"),
    Check("change", "knee_spread", "target", "起始到目标端的双膝距离变化",
          "对照正面投影的开度，核对同版起始设置。",
          baseline="ready"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
