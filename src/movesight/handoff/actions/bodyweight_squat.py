"""bodyweight_squat: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "bodyweight_squat"
CHECKS = (
    Check("change", "knee", "bottom", "起始到最低阶段的膝角变化",
          "膝角变化越负代表该投影下屈膝幅度越大，请核对同一练法。",
          baseline="stand"),
    Check("range", "heel_forefoot", "descend", "下蹲时脚跟相对前足高度波动",
          "回看脚跟与前足的相对变化，支撑状态需要地面证据。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
