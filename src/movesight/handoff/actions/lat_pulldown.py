"""lat_pulldown: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "lat_pulldown"
CHECKS = (
    Check("lag25", "left_wrist_height", "outbound", "双腕相对肩部下拉四分之一行程时差",
          "正值表示左腕较晚达到该进度，核对两侧下拉同步性。",
          pair="right_wrist_height"),
    Check("gap", "left_elbow", "target", "下拉终点左右肘角差峰值",
          "检查两侧屈肘是否一致，横杆相对胸部位置需另核验。",
          pair="right_elbow"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
