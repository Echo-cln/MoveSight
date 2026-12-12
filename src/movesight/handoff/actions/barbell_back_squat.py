"""barbell_back_squat: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "barbell_back_squat"
CHECKS = (
    Check("change", "knee", "bottom", "起始到最低阶段的膝角变化",
          "比较站立和底部两帧的膝角，核对相同杠位版本。",
          baseline="stand"),
    Check("lag25", "hip", "ascend", "髋膝伸展四分之一行程时差",
          "正值表示髋角较晚达到该段变化的四分之一，请回看起身。",
          pair="knee"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
