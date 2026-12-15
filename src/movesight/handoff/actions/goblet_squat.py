"""goblet_squat: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "goblet_squat"
CHECKS = (
    Check("change", "knee", "bottom", "起始到最低阶段的膝角变化",
          "正负表示该投影下伸膝或屈膝，请与同版参考对照。",
          baseline="stand"),
    Check("range", "hand_shoulder_distance", "descend", "下蹲时腕肩距离的波动范围",
          "检查手腕与肩的相对距离，哑铃位置另需物体关键点。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
