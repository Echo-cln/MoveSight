"""Training prompts based on counting evidence and observed attempt outcomes."""
from movesight.motion.geometry import JOINTS


COUNT_WITHOUT_CONFIRMED_FAILURE = "completed_without_confirmed_failure"

FRAMING_PROMPTS = {
    "NO_PERSON": "请进入画面，让摄像头看到你。",
    "OUT_OF_FRAME": "请后退一点，让全身完整入镜。",
    "LOW_LIGHT": "画面偏暗，请增加正面光线。",
    "SMALL_SUBJECT": "请靠近一些，保持全身入镜。",
    "LOW_VISIBILITY": "请让关节清晰入镜，移开遮挡。",
    "UNSUPPORTED_VIEW": "请侧身朝向镜头，以便检查动作。",
}

ATTEMPT_PROMPTS = {
    "range-squat": "动作不规范。这次幅度不足，请做完整下蹲，再回到站姿。",
    "range-pushup": "动作不规范。这次幅度不足，请完成下放和撑起。",
    "too-fast": "这次动作太快，请放慢节奏，再完整做一次。",
    "timeout": "这次动作没有完成，请回到起始姿势，再做一次。",
    "tracking-gap": "刚才动作中有关键关节看不清。请调整站位，再做一次。",
}


def framing_code(pose, motion, view_mode):
    if pose is None or motion is None:
        return None
    reasons = set(motion.reason_codes)
    if pose.tracking_status == "no_person":
        return "NO_PERSON"
    if motion.can_count or "INITIAL_POSITION_REQUIRED" in reasons:
        return None
    if "UNSUPPORTED_VIEW" in reasons:
        return "UNSUPPORTED_VIEW"
    if "LOW_VISIBILITY" not in reasons:
        return None
    groups = JOINTS[motion.exercise_id]
    if motion.exercise_id == "squat" and view_mode == "auto":
        groups = {"left": (11, 23, 25), "right": (12, 24, 26)}
    side = {"left_side": "left", "right_side": "right"}.get(pose.view)
    required = (groups[side],) if side and view_mode != "auto" else groups.values()

    def cropped(indices):
        return any(p is not None and p.visibility >= .35 and not (.01 <= p.x <= .99 and .01 <= p.y <= .99)
                   for p in (pose.landmarks[i] for i in indices))

    if all(cropped(group) for group in required):
        return "OUT_OF_FRAME"
    for code in ("LOW_LIGHT", "SMALL_SUBJECT"):
        if code in pose.reason_codes:
            return code
    return "LOW_VISIBILITY"


def attempt_prompt(rep):
    if rep is None:
        return None
    cue_id = {"MOTION_RANGE_TOO_SMALL": f"range-{rep.exercise_id}", "TOO_SHORT": "too-fast",
              "CYCLE_TIMEOUT": "timeout", "TRACKING_GAP": "tracking-gap"}.get(rep.reason_code)
    if cue_id is None:
        return None
    return dict(id=rep.meta.event_id, voice_id=f"attempt-{cue_id}", text=ATTEMPT_PROMPTS[cue_id],
                kind="framing" if cue_id == "tracking-gap" else "correction")
