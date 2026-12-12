"""flat_dumbbell_bench_press: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "flat_dumbbell_bench_press"
CHECKS = (
    Check("lag75", "left_elbow", "outbound", "双肘下放四分之三行程时差",
          "比较两臂屈肘的先后，正值表示左肘较晚。",
          pair="right_elbow"),
    Check("lag25", "left_elbow", "return", "双肘起推四分之一行程时差",
          "正值表示左臂较晚达到该进度，请比对两腕高度。",
          pair="right_elbow"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
