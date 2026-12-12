"""standard_push_up: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "standard_push_up"
CHECKS = (
    Check("peak", "hip_sag", "bottom", "低点髋相对肩踝线的有符号峰值",
          "对照髋与肩踝连线的距离，正值朝画面下方，负值朝上。"),
    Check("lag25", "shoulder_y", "push", "肩与髋完成四分之一上升行程的时差",
          "正值表示肩较晚到达各自行程的四分之一处，请回看起撑阶段。",
          pair="hip_y"),
    Check("change", "elbow_flexion", "bottom", "从支撑到低点的屈肘变化",
          "对照低点和起始两帧，负值表示屈肘加深。",
          baseline="support"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
