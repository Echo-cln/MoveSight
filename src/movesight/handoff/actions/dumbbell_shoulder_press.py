"""dumbbell_shoulder_press: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_shoulder_press"
CHECKS = (
    Check("lag25", "left_wrist_y", "press", "左右腕推举四分之一行程时差",
          "比较两腕上升过程，正值表示左腕晚于右腕。",
          pair="right_wrist_y"),
    Check("lag75", "left_wrist_y", "press", "左右腕推举四分之三行程时差",
          "回看接近顶端时两腕的进度，正值表示左腕较晚。",
          pair="right_wrist_y"),
    Check("lag25", "left_wrist_y", "return", "左右腕下放四分之一行程时差",
          "核对左右手回落进度，正值表示左腕较晚。",
          pair="right_wrist_y"),
    Check("gap", "left_elbow", "top", "顶部左右肘角差峰值",
          "对照两侧伸肘程度，正值表示左侧更伸直。",
          pair="right_elbow"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
