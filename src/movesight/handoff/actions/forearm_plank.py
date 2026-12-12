"""forearm_plank: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "forearm_plank"
CHECKS = (
    Check("peak", "hip_sag", "hold", "保持段髋部有符号偏移峰值",
          "正值表示髋位于肩踝连线下方，负值表示在上方。"),
    Check("range", "hip_height", "hold", "保持段髋肩相对高度波动范围",
          "回看髋部相对肩最高和最低的两帧。"),
    Check("range", "shoulder_elbow", "hold", "保持段肩肘水平间距波动范围",
          "对比保持时肩相对肘的位置变化。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
