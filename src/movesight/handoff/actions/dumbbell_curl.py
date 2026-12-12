"""dumbbell_curl: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_curl"
CHECKS = (
    Check("range", "upperarm", "curl", "屈肘中上臂相对躯干摆幅",
          "对照弯举过程中上臂朝向是否随前臂一起大幅改变。"),
    Check("range", "trunk_offset", "curl", "躯干横向偏移范围",
          "并排查看肩与髋的相对横移，确认镜头固定。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
