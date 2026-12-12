"""machine_shoulder_press: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "machine_shoulder_press"
CHECKS = (
    Check("lag25", "left_elbow", "press", "左右肘伸展四分之一行程时差",
          "观察伸肘时序，器械手柄需通过额外标记单独追踪。",
          pair="right_elbow"),
    Check("peak", "wrist_balance", "top", "推举顶部双腕高度差峰值",
          "正值表示左腕较高，请核对双手位置和拍摄角度。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
