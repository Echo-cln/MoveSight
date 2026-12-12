"""dumbbell_wrist_extension: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_wrist_extension"
CHECKS = (
    Check("change", "wrist_turn", "bottom", "掌心向下版本的手腕投影转角变化",
          "画面顺时针方向为正，实际腕伸方向需由手背和掌面确认。",
          baseline="neutral_start"),
    Check("range", "forearm_height", "lower", "前臂竖向高度差波动范围",
          "核对下放过程是否伴随前臂抬起，支撑接触要另行验证。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
