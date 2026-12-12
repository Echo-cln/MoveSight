"""seated_leg_press: compare original-frame observations with a matching reference."""
from ..special import Check, evaluate

ACTION_ID = "seated_leg_press"
CHECKS = (
    Check("change", "knee_flexion", "target", "双腿回收时近侧膝角变化",
          "对照踏板靠近时的屈膝幅度。",
          baseline="ready"),
    Check("change", "hip_flexion", "target", "双腿回收时近侧髋角变化",
          "对照同机型的躯干与大腿夹角，靠垫接触需其他证据。",
          baseline="ready"),
)


def additional_checks(user_trace, reference_trace, context):
    return evaluate(CHECKS, user_trace, reference_trace, context["action"])
