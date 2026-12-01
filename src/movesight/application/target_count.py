"""D's target count consumes C's final amplitude check without changing C rules."""


def target_decision(exercise, experimental, quality):
    check_id = {"squat": "squat_depth", "pushup": "pushup_range"}[exercise]
    if not experimental:
        return dict(verdict="unknown", reason="RULE_NOT_VALIDATED", reviewable=False)
    if not quality or quality["stage"] != "final":
        return dict(verdict="unknown", reason="QUALITY_PENDING", reviewable=False)
    for check in quality["checks"]:
        if check["check_id"] == check_id:
            verdict = check["verdict"]
            reason = check["reason_code"]
            return dict(verdict=verdict, reason=reason, reviewable=(
                verdict == "unknown" and reason == "BORDERLINE_OR_UNSTABLE_EVIDENCE"))
    return dict(verdict="unknown", reason="AMPLITUDE_CHECK_MISSING", reviewable=False)
