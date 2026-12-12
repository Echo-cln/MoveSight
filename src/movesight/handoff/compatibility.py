"""Read-only catalog links for the 42 comparison actions.

Reviewed against main f29adb2, feat/m08-exercise-catalog aedb1a2 and
feat/desktop-electron 4cde0b3. See docs/comparison/动作映射.md.
These links are not accepted as aliases for an action or its reference.
"""
from __future__ import annotations

from typing import NamedTuple


class _Link(NamedTuple):
    m08_id: str | None
    desktop_id: str | None
    notes_zh: str
    live_id: str | None = None
    m08_candidate_id: str | None = None
    desktop_candidate_id: str | None = None
    desktop_conflict_id: str | None = None


# The M08 exampleIds set is smaller than its EX catalog.
_M08_EXAMPLES = frozenset({
    "pushup", "press", "lateralRaise", "row", "curl", "hammerCurl",
    "wristCurl", "wristExtension", "overheadTricepsExtension",
    "machineShoulderPress", "cableTricepsPushdown", "lowCableCurl", "squat", "goblet",
})

# Excel order for review only. All lookups use a complete, canonical action_id.
_LINKS = {
    "standard_push_up": _Link(
        "pushup", "pushup", "复核地面双手、脚尖支撑。高位支撑需单独选动作。", live_id="pushup"),
    "dumbbell_shoulder_press": _Link(
        "press", None, "M08 为靠背坐姿双哑铃，桌面 press 明确为站姿。", desktop_conflict_id="press"),
    "dumbbell_lateral_raise": _Link("lateralRaise", None, "站姿双哑铃，按选定参考高度比较。"),
    "single_arm_dumbbell_row": _Link(
        "row", None, "M08 为同侧手膝撑凳、对侧持铃。桌面 row 未说明支撑及训练侧。",
        desktop_candidate_id="row"),
    "dumbbell_curl": _Link(
        "curl", None, "M08 为站姿掌心向前。桌面 curl 未注明握向。", desktop_candidate_id="curl"),
    "dumbbell_hammer_curl": _Link("hammerCurl", None, "双手中立握，勿套用普通弯举。"),
    "dumbbell_wrist_curl": _Link("wristCurl", None, "掌心向上，前臂撑凳。"),
    "dumbbell_wrist_extension": _Link("wristExtension", None, "掌心向下，前臂撑凳。"),
    "dumbbell_overhead_triceps_extension": _Link(
        "overheadTricepsExtension", None, "坐姿双手持一只哑铃。"),
    "machine_shoulder_press": _Link("machineShoulderPress", None, "核对器械、握把与座椅档位。"),
    "cable_triceps_pushdown": _Link("cableTricepsPushdown", None, "站姿面向高位滑轮，双手握绳。"),
    "low_cable_curl": _Link("lowCableCurl", None, "面向低位滑轮，反握短杆。"),
    "bodyweight_squat": _Link(
        "squat", "squat", "复核徒手练法及目标深度。负重、半程需另选参考。", live_id="squat"),
    "goblet_squat": _Link("goblet", "goblet", "胸前持哑铃，另核对目标深度。"),
    "barbell_back_squat": _Link(
        None, None, "杠铃深蹲未明确杠位。本动作要求上背负杠，记录高杠或低杠。",
        m08_candidate_id="barbellSquat", desktop_candidate_id="barbellSquat"),
    "reverse_lunge": _Link("lunge", "lunge", "徒手交替后撤，复核先后侧及斜拍机位。"),
    "barbell_deadlift": _Link(
        None, None, "目录未明确起拉高度和站距。本动作要求传统站距、从地面起拉。",
        m08_candidate_id="deadlift", desktop_candidate_id="deadlift"),
    "dumbbell_romanian_deadlift": _Link(None, None, "哑铃站姿起始，不能借用杠铃硬拉。"),
    "glute_bridge": _Link("bridge", "bridge", "自重、仰卧双脚踩地，排除单腿和负重版本。"),
    "seated_leg_curl": _Link(None, None, "坐姿器械腿弯举，核对座位和垫位。"),
    "standing_calf_raise": _Link(
        None, None, "目录写明双脚，未明确平地或台阶。本动作要求平地。",
        m08_candidate_id="calf", desktop_candidate_id="calf"),
    "single_leg_calf_raise": _Link(None, None, "单脚支撑，不能借用双脚 calf。"),
    "seated_calf_raise": _Link(None, None, "坐姿，不能借用站姿 calf。"),
    "seated_leg_press": _Link(None, None, "坐姿器械腿举，核对踏板和座位。"),
    "seated_leg_extension": _Link(None, None, "坐姿器械腿屈伸，核对轴位与垫位。"),
    "seated_hip_abduction": _Link(None, None, "双膝向外打开。"),
    "seated_hip_adduction": _Link(None, None, "双膝向内合拢。"),
    "flat_dumbbell_bench_press": _Link(None, None, "平板哑铃卧推，不能借用肩推 press。"),
    "incline_push_up": _Link(None, None, "手撑高位，不能借用地面 pushup。"),
    "machine_chest_press": _Link(None, None, "坐姿器械推胸，核对起始把位。"),
    "machine_chest_fly": _Link(None, None, "坐姿器械夹胸，单独核对行程。"),
    "supine_crunch": _Link(None, None, "仰卧卷腹，复核躯干抬起段。"),
    "reverse_crunch": _Link(None, None, "反向卷腹，复核骨盆运动段。"),
    "forearm_plank": _Link(None, None, "前臂支撑，保持时长与动态计次分开。"),
    "dead_bug": _Link("deadbug", "deadbug", "对侧手脚交替伸展，核对完整左右顺序与斜拍机位。"),
    "machine_crunch": _Link(None, None, "坐姿器械卷腹，核对器械设置。"),
    "seated_cable_row": _Link(None, None, "坐姿绳索划船，不能借用哑铃 row。"),
    "lat_pulldown": _Link(None, None, "坐姿高位下拉，核对握把和器械。"),
    "assisted_pull_up": _Link(None, None, "器械辅助引体向上，记录助力设置。"),
    "cable_face_pull": _Link(None, None, "绳索面拉，核对滑轮高度与绳端。"),
    "jumping_jack": _Link(None, None, "完整张开再合拢为一次候选周期。"),
    "mountain_climber": _Link(None, None, "交替提膝，核对左右和时间顺序。"),
}


def compatibility(action_id: str) -> dict:
    """Return fresh JSON metadata for a canonical ID; never infer a variant."""
    if not isinstance(action_id, str) or action_id not in _LINKS:
        raise ValueError("Unknown canonical comparison action_id")
    link = _LINKS[action_id]
    return {**link._asdict(), "m08_example": link.m08_id in _M08_EXAMPLES}
