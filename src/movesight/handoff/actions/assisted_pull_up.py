"""assisted_pull_up: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "assisted_pull_up"
CHECKS = (
    Check("lag25", "left_elbow", "outbound", "引体时左右肘四分之一行程时差",
          "核对双肘屈曲进度，正值表示左肘较晚。",
          pair="right_elbow"),
    Check("change", "shoulder_wrist_height", "target", "肩部与腕部相对高度变化",
          "核对上拉目标位置，下巴相对横杆仍需独立器械证据。",
          baseline="ready"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
