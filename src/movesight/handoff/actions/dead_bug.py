"""dead_bug: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "dead_bug"
CHECKS = (
    Check("lag25", "left_arm", "extend_lr", "左上臂与右膝伸展四分之一行程时差",
          "正值表示左臂落后右膝，结合原帧核对对侧关系。",
          pair="right_knee"),
    Check("lag25", "right_arm", "extend_rl", "右上臂与左膝伸展四分之一行程时差",
          "正值表示右臂落后左膝，结合原帧核对对侧关系。",
          pair="left_knee"),
    Check("gap", "right_knee", "target_lr", "左臂伸出终点右膝角减左膝角",
          "核实左臂伸展时右膝是否相对更伸展。",
          pair="left_knee"),
    Check("gap", "left_knee", "target_rl", "右臂伸出终点左膝角减右膝角",
          "核实右臂伸展时左膝是否相对更伸展。",
          pair="right_knee"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
