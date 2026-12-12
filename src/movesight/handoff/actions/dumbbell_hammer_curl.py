"""dumbbell_hammer_curl: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dumbbell_hammer_curl"
CHECKS = (
    Check("gap", "left_upperarm", "curl", "左右上臂投影角差峰值",
          "看两侧上臂是否同时向前移动，握向另需手部证据。",
          pair="right_upperarm_proxy"),
    Check("lag25", "left_elbow", "curl", "双肘弯举四分之一行程时差",
          "正值表示左肘较晚达到该进度，请比对两个时间点。",
          pair="right_elbow"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
