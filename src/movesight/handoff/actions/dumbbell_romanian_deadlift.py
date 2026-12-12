"""dumbbell_romanian_deadlift: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_romanian_deadlift"
CHECKS = (
    Check("range", "knee", "hinge", "俯身时膝角波动范围",
          "对照屈髋过程中维持微屈膝姿势的变化。"),
    Check("change", "hip", "bottom", "站立至俯身终点髋角变化",
          "使用同练法的个人参考，核对俯身范围。",
          baseline="stand"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
