"""standing_calf_raise: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "standing_calf_raise"
CHECKS = (
    Check("change", "heel_lift", "top", "平脚至顶端脚跟相对前足高度变化",
          "对比可见抬跟幅度，平台高度与负重需另外记录。",
          baseline="flat"),
    Check("range", "knee", "rise", "抬跟阶段膝角波动范围",
          "回看提踵时的膝角是否也随之改变。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
