"""single_arm_dumbbell_row: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "single_arm_dumbbell_row"
CHECKS = (
    Check("range", "hip_posture", "pull", "后拉时髋角波动范围",
          "对照上臂后拉过程中躯干与大腿的位置变化。"),
    Check("speed", "working_elbow", "lower", "工作臂下放伸肘平均角速率",
          "核对工作侧伸肘回程速度，腕肘位置无法给出哑铃轨迹。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
