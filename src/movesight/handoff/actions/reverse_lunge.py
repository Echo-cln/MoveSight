"""reverse_lunge: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "reverse_lunge"
CHECKS = (
    Check("change", "right_knee", "left_bottom", "左腿后撤时右前腿膝角变化",
          "对照右前腿下蹲幅度，结合脚部画面确认腿的角色。",
          baseline="start"),
    Check("change", "left_knee", "right_bottom", "右腿后撤时左前腿膝角变化",
          "对照左前腿下蹲幅度，结合脚部画面确认腿的角色。",
          baseline="left_return"),
    Check("range", "stance_span", "left_back", "左后撤双踝距离范围",
          "对照左脚后撤过程中的双踝间距投影。"),
    Check("range", "stance_span", "right_back", "右后撤双踝距离范围",
          "对照右脚后撤过程中的双踝间距投影。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
