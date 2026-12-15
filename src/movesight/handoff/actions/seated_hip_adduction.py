"""seated_hip_adduction: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_hip_adduction"
CHECKS = (
    Check("lag25", "left_adduction", "outbound", "双膝内收四分之一行程时差",
          "正值表示左腿较晚达到该进度，对照两侧时序。",
          pair="right_adduction"),
    Check("turnback", "knee_gap", "return", "双膝回程反向行程",
          "核对回程中膝距意外缩小的变化，同时检查跟踪噪声。"),
    Check("change", "knee_gap", "target", "起始到目标端的双膝距离变化",
          "结合器械设定复核内收目标端。",
          baseline="ready"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
