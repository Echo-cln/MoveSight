"""incline_push_up: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "incline_push_up"
CHECKS = (
    Check("lag25", "shoulder_y", "outbound", "下放阶段肩髋四分之一行程时差",
          "正值表示肩较髋晚达到该进度，请核对台面高度。",
          pair="hip_y"),
    Check("lag25", "shoulder_y", "return", "推起阶段肩髋四分之一行程时差",
          "正值表示肩较髋晚达到该进度，请对照肩髋轨迹。",
          pair="hip_y"),
    Check("peak", "hip_sag", "target", "低点髋部有符号偏移峰值",
          "正值表示髋在肩踝连线的画面下方。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
