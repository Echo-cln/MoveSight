"""cable_face_pull: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "cable_face_pull"
CHECKS = (
    Check("gap", "left_face_reach", "target", "面拉终点双腕与鼻尖投影距离差峰值",
          "比较左右手靠近面部的投影差，真实前后间距需其他机位。",
          pair="right_face_reach"),
    Check("lag25", "left_elbow", "outbound", "面拉时双肘四分之一行程时差",
          "核对两臂屈曲时序，实际旋转需更多视角。",
          pair="right_elbow"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
