"""glute_bridge: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "glute_bridge"
CHECKS = (
    Check("change", "hip_extension", "top", "从仰卧到抬髋顶端的髋角变化",
          "核对肩髋膝的相对位置，参考投影无法独立确认腰椎形态。",
          baseline="ground"),
    Check("speed", "hip_shoulder_height", "lower", "回落时髋肩相对高度平均速率",
          "对照髋部落下的节奏，另看原片确认接触情况。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
