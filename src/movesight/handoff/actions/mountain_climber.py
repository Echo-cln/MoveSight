"""mountain_climber: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "mountain_climber"
CHECKS = (
    Check("gap", "left_knee_chest", "left_target", "左驱膝时左膝肩距减右膝肩距",
          "负值表示左膝离同侧肩更近，请核对实际驱膝侧。",
          pair="right_knee_chest"),
    Check("gap", "right_knee_chest", "right_target", "右驱膝时右膝肩距减左膝肩距",
          "负值表示右膝离同侧肩更近，请核对实际驱膝侧。",
          pair="left_knee_chest"),
    Check("speed", "left_knee_chest", "left_drive", "左驱膝时膝肩距离平均变化速率",
          "与右侧原始时刻对比驱膝节奏。"),
    Check("speed", "right_knee_chest", "right_drive", "右驱膝时膝肩距离平均变化速率",
          "与左侧原始时刻对比驱膝节奏。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
