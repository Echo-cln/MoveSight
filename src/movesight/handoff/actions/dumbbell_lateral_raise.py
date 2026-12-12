"""dumbbell_lateral_raise: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_lateral_raise"
CHECKS = (
    Check("gap", "left_arm_elevation", "top", "顶端左右抬臂角差峰值",
          "正值表示左臂投影角较大，对照两侧上臂与躯干的位置。",
          pair="right_arm_elevation"),
    Check("lag25", "left_arm_elevation", "raise", "左右臂抬起四分之一行程时差",
          "回看两侧抬臂先后，正值表示左臂较晚。",
          pair="right_arm_elevation"),
    Check("speed", "right_arm_elevation", "lower", "右臂下放平均角速率",
          "对照参考的下放节奏，结合相邻帧检查是否有突变。"),
    Check("speed", "left_arm_elevation", "lower", "左臂下放平均角速率",
          "对照参考的下放节奏，结合相邻帧检查是否有突变。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
