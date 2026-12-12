"""supine_crunch: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "supine_crunch"
CHECKS = (
    Check("range", "head_trunk", "outbound", "卷起时头肩髋角波动范围",
          "对照头部相对肩部姿势，手部拉力需其他证据。"),
    Check("speed", "shoulder_rise", "return", "回落时肩髋相对高度平均速率",
          "查看卷腹回落节奏和肩点跟踪是否平稳。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
