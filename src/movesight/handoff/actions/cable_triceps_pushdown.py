"""cable_triceps_pushdown: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "cable_triceps_pushdown"
CHECKS = (
    Check("range", "upperarm", "press", "下压阶段上臂摆幅",
          "观察伸肘动作是否伴随上臂相对躯干摆动。"),
    Check("speed", "elbow", "return", "屈肘回程平均角速率",
          "结合视频检查绳索回位阶段的肘部节奏。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
