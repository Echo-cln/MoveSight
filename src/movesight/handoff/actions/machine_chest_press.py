"""machine_chest_press: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "machine_chest_press"
CHECKS = (
    Check("lag25", "left_reach", "outbound", "双腕相对肩伸出四分之一行程时差",
          "比较左右伸出进度，手柄实际移动需要独立追踪。",
          pair="right_reach"),
    Check("turnback", "left_reach", "return", "左腕与肩距离回程反向行程",
          "检查左臂是否在返回段反复伸出及点位抖动。"),
    Check("turnback", "right_reach", "return", "右腕与肩距离回程反向行程",
          "检查右臂是否在返回段反复伸出及点位抖动。"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
