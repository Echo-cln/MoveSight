"""low_cable_curl: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "low_cable_curl"
CHECKS = (
    Check("range", "trunk_shift", "curl", "向上拉动时肩髋横向差范围",
          "回看肩点相对髋点的位移和镜头稳定性。"),
    Check("range", "upperarm", "curl", "拉杆阶段上臂摆动范围",
          "区分屈肘与上臂向前移动，握法仍需另外确认。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
