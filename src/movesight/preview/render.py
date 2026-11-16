"""Chinese, image-backed acceptance UI. Rendering never opens a camera."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import os

from PIL import Image, ImageDraw, ImageFont

from .worker import Snapshot

WIDTH, HEIGHT = 1280, 820
INK, MUTED, TEAL = "#203e42", "#587075", "#087d73"
BG, WHITE, LINE = "#eef4f1", "#ffffff", "#dbe6e0"
PHASES = {"ready": "准备 / 顶端", "lowering": "下降", "turning": "底部转向",
          "rising": "上升", "unknown": "无法判断"}
CHECKS = {"squat_depth": "深蹲深度", "squat_torso_control": "躯干控制",
          "pushup_range": "俯卧撑幅度", "pushup_trunk_control": "身体直线"}
REASONS = {
    "RULE_NOT_VALIDATED": "规则尚未验证（默认保留判断）",
    "NO_PERSON": "未检测到人体", "LOW_VISIBILITY": "关键点不清晰或被遮挡",
    "LOW_PRESENCE": "关键点可信度不足", "OUT_OF_FRAME": "请让全身进入画面",
    "JOINT_OUT_OF_FRAME": "关节超出画面", "SMALL_SUBJECT": "人体过小，请靠近一些",
    "LOW_LIGHT": "光线偏暗", "UNSUPPORTED_VIEW": "请确认侧面机位；正面暂不计数",
    "UNCERTAIN_VIEW": "机位不确定", "INITIAL_POSITION_REQUIRED": "请先保持起始伸直姿势约半秒",
    "TRACKING_GAP": "关键点中断，当前尝试已中止", "VIEW_CHANGED": "动作中机位发生变化",
    "INSUFFICIENT_WINDOW": "有效观察不足", "INSUFFICIENT_BASELINE": "缺少稳定的起始姿势",
    "UNSTABLE_BASELINE": "起始姿势不稳定", "INSUFFICIENT_PHASE_EVIDENCE": "阶段证据不足",
    "BORDERLINE_OR_UNSTABLE_EVIDENCE": "接近阈值或证据不稳定",
    "WAITING_FOR_REP_END": "等待动作结束", "EVALUATION_INCOMPLETE": "动作未完整结束",
    "DEGENERATE_GEOMETRY": "关节投影过短，无法测量", "PAUSED": "暂停时中止",
    "STOPPED": "停止时中止", "SOURCE_LOST": "摄像头画面中断",
    "CAMERA_OPEN_FAILED": "摄像头打开失败；请关闭占用它的应用或换设备编号",
    "MODEL_UNAVAILABLE": "姿态模型无法加载，请检查模型文件和依赖",
    "FILE_OPEN_FAILED": "视频无法打开", "TOO_SHORT": "动作过快，未计为完成",
    "CYCLE_TIMEOUT": "动作超时，未计为完成", "SET_CHANGED": "切换分组时中止",
    "TURNING_WINDOW_UNOBSERVED": "未充分观察到底部转向",
    "OBSERVATION_WINDOW_UNOBSERVED": "关键观察窗口缺失",
    "UNRESOLVED_PROJECTED_SEGMENT": "肢段投影不清晰",
    "EXPERIMENTAL_PROJECTION_DEVIATION": "实验规则检测到偏离",
}
EDGES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23),
         (12, 24), (23, 24), (23, 25), (25, 27), (24, 26), (26, 28),
         (27, 29), (29, 31), (27, 31), (28, 30), (30, 32), (28, 32))


@lru_cache(maxsize=24)
def font(size, bold=False):
    candidates = [os.environ.get("MOVESIGHT_FONT", ""),
                  "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
                  "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
    for name in candidates:
        if name and Path(name).is_file():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default(size=size)


def reason_text(code):
    return REASONS.get(code, f"证据不足（{code}）") if code else ""


def quality_label(quality, experimental):
    if quality is None:
        return "尚无完整动作结论"
    if quality.overall == "not_scored":
        return "未评分 · 动作未完成"
    if quality.overall == "unknown":
        return "无法判断"
    # Never silently represent a research proxy as validated form assessment.
    if not experimental:
        return "无法判断 · 规则未验证"
    return "实验性规范" if quality.overall == "pass" else "实验性不规范"


@dataclass(frozen=True)
class Button:
    key: str
    rect: tuple
    label: str
    enabled: bool = True
    selected: bool = False


def buttons(snapshot, alive):
    o = snapshot.options
    return [
        Button("start", (862, 142, 1044, 186), "开始预览", not alive),
        Button("stop", (1056, 142, 1238, 186), "停止", alive),
        Button("pause", (862, 198, 1238, 238), "继续分析" if snapshot.status == "paused" else "暂停分析",
               alive and snapshot.status in ("running", "paused")),
        Button("squat", (862, 278, 1044, 320), "深蹲", not alive, o.exercise == "squat"),
        Button("pushup", (1056, 278, 1238, 320), "俯卧撑", not alive, o.exercise == "pushup"),
        Button("left_side", (862, 362, 1044, 402), "左侧面朝镜头", not alive, o.view == "left_side"),
        Button("right_side", (1056, 362, 1238, 402), "右侧面朝镜头", not alive, o.view == "right_side"),
        Button("unknown", (862, 412, 1044, 450), "机位未确认", not alive, o.view == "unknown"),
        Button("front", (1056, 412, 1238, 450), "正面（不计数）", not alive, o.view == "front"),
        Button("experimental", (862, 486, 1238, 532),
               "实验规则：开启（尚未验证）" if o.experimental else "实验规则：关闭（安全默认）",
               not alive, o.experimental),
    ]


def draw_text(draw, xy, text, size=20, fill=INK, bold=False, max_width=None, max_lines=3):
    face = font(size, bold)
    x, y = xy
    if max_width is None:
        draw.text(xy, text, font=face, fill=fill)
        return
    lines, line = [], ""
    for character in str(text):
        if character == "\n" or (line and draw.textlength(line + character, font=face) > max_width):
            lines.append(line)
            line = "" if character == "\n" else character
        else:
            line += character
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + "…"
    for line in lines:
        draw.text((x, y), line, font=face, fill=fill)
        y += size + 7


def observation(snapshot):
    if snapshot.status == "paused":
        return "分析已暂停；当前不计数、不判断规范性"
    if snapshot.status in ("error", "waiting"):
        return next((reason_text(k) for k in REASONS if k in snapshot.detail), snapshot.detail)
    if snapshot.status not in ("running",):
        return snapshot.detail
    codes = list(snapshot.pose.reason_codes if snapshot.pose else ())
    if snapshot.motion:
        codes.extend(snapshot.motion.reason_codes)
    if snapshot.options.view == "unknown":
        codes.insert(0, "UNSUPPORTED_VIEW")
    if codes:
        return "；".join(dict.fromkeys(reason_text(code) for code in codes))
    return "当前动作进行中，等待结束后给出结论" if snapshot.motion and snapshot.motion.active_rep_id else "观察正常；请保持全身入镜，缓慢完成动作"


def render(snapshot: Snapshot, *, alive=False):
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(image)
    draw_text(d, (30, 20), "MoveSight 动见", 30, TEAL, True)
    draw_text(d, (310, 30), "A 识别  /  B 阶段与计数  /  C 规范性", 19, MUTED)
    draw_text(d, (862, 28), "本地验收预览", 24, TEAL, True)
    draw_text(d, (30, 68), "仅本地处理 · 未录制 · 无音频   |   Esc 退出 · 空格暂停/继续", 17, MUTED)
    for rect in ((24, 110, 828, 588), (24, 602, 828, 794), (844, 110, 1256, 794)):
        d.rounded_rectangle(rect, radius=16, fill=WHITE)
    # Fixed aspect-correct letterbox; all joints use the SAME source image mapping.
    video_box = (38, 124, 814, 560)
    d.rounded_rectangle(video_box, radius=10, fill="#152d32")
    if snapshot.frame is not None:
        rgb = Image.fromarray(snapshot.frame.rgb)
        rgb.thumbnail((776, 436), Image.Resampling.BILINEAR)
        vx, vy = 38 + (776 - rgb.width) // 2, 124 + (436 - rgb.height) // 2
        image.paste(rgb, (vx, vy))
        if snapshot.pose:
            points = {}
            for i, p in enumerate(snapshot.pose.landmarks):
                if (p and p.visibility >= .5 and (p.presence is None or p.presence >= .5)
                        and 0 <= p.x <= 1 and 0 <= p.y <= 1):
                    points[i] = (vx + round(p.x * (rgb.width - 1)), vy + round(p.y * (rgb.height - 1)))
            for a, b in EDGES:
                if a in points and b in points:
                    d.line((points[a], points[b]), fill="#32e4bd", width=3)
            for i, (px, py) in points.items():
                if i >= 11:
                    d.ellipse((px-4, py-4, px+4, py+4), fill="#fff3b2", outline="#173e3b")
        if snapshot.status not in ("running", "paused"):
            d.rounded_rectangle((50, 134, 400, 173), radius=6, fill="#203e42")
            draw_text(d, (62, 138), "保留的最后一帧 · 非实时画面", 18, WHITE)
    else:
        draw_text(d, (160, 260), "准备好后，点击右侧「开始预览」", 24, WHITE)
        draw_text(d, (172, 310), "先选择动作和身体朝向，再让全身入镜", 20, "#add7ce")
    draw_text(d, (42, 565), f"{snapshot.source_label}   ·   {snapshot.processed} 帧   ·   处理 {snapshot.fps:.1f} 帧/秒", 14, MUTED)
    status = {"idle": "待开始", "starting": "加载中", "running": "预览中", "paused": "分析暂停",
              "waiting": "等待画面", "stopped": "已停止", "ended": "视频结束", "error": "无法预览"}[snapshot.status]
    draw_text(d, (862, 112), status, 18, TEAL, True)
    for b in buttons(snapshot, alive):
        fill = TEAL if b.selected or (b.key == "start" and b.enabled) else "#eaf1ed"
        color = WHITE if fill == TEAL else INK
        if not b.enabled and not b.selected:
            color = "#95a49e"
        d.rounded_rectangle(b.rect, radius=8, fill=fill)
        x1, y1, x2, y2 = b.rect
        face = font(18)
        d.text(((x1+x2-d.textlength(b.label, font=face))/2, (y1+y2-25)/2), b.label, font=face, fill=color)
    draw_text(d, (862, 247), "动作（手动选择，不自动切换）", 16, MUTED)
    draw_text(d, (862, 332), "机位（按身体哪一侧面对镜头选择）", 16, MUTED)
    draw_text(d, (862, 459), "规范性模式", 16, MUTED)
    draw_text(d, (862, 545), "切换动作、机位或规则前请先停止。\n重新开始会新开一组，次数清零。", 16, MUTED, max_width=370)
    d.line((862, 608, 1238, 608), fill=LINE, width=2)
    draw_text(d, (862, 621), "最近一次已结束的尝试", 18, MUTED)
    label = quality_label(snapshot.last_quality, snapshot.options.experimental)
    color = "#b44936" if snapshot.last_quality and snapshot.last_quality.overall == "fail" else TEAL
    draw_text(d, (862, 649), label, 24, color, True, max_width=376, max_lines=1)
    if snapshot.last_closed:
        rep = snapshot.last_closed
        draw_text(d, (862, 685), f"尝试 #{rep.attempt_index} · " + ("完整完成" if rep.status == "completed" else reason_text(rep.reason_code)), 16, MUTED, max_width=376, max_lines=1)
    if snapshot.last_quality:
        for i, check in enumerate(snapshot.last_quality.checks[:2]):
            result = {"pass": "实验性规范", "fail": "实验性不规范", "unknown": "无法判断"}[check.verdict]
            draw_text(d, (862, 714 + i*33), f"{CHECKS.get(check.check_id, check.check_id)}：{result}", 17)
    else:
        draw_text(d, (862, 704), "完成一次动作后显示；进行中不提前判定。", 16, MUTED, max_width=376)
    motion = snapshot.motion
    phase = (PHASES[motion.phase] if snapshot.status == "running" and motion else
             "已暂停" if snapshot.status == "paused" else "无法判断")
    draw_text(d, (44, 617), "当前阶段", 16, MUTED)
    draw_text(d, (44, 643), phase, 30, TEAL, True)
    draw_text(d, (320, 617), "完成次数", 16, MUTED)
    draw_text(d, (320, 642), str(snapshot.completed), 34, INK, True)
    draw_text(d, (470, 617), "尝试次数", 16, MUTED)
    draw_text(d, (470, 642), str(snapshot.attempts), 34, INK, True)
    draw_text(d, (620, 617), "实验规则" if snapshot.options.experimental else "安全默认", 16, MUTED)
    draw_text(d, (620, 653), "结论仅供验收" if snapshot.options.experimental else "未验证则不判断", 17, TEAL)
    draw_text(d, (44, 699), observation(snapshot), 18, INK, max_width=754, max_lines=2)
    # Always expose WHY the most recent completed attempt is unknown.
    if snapshot.last_quality and snapshot.last_quality.overall in ("unknown", "not_scored"):
        reasons = list(dict.fromkeys(reason_text(c.reason_code) for c in snapshot.last_quality.checks if c.reason_code))
        draw_text(d, (44, 760), "上次结论原因：" + ("；".join(reasons) or "动作未完整结束"), 15, MUTED, max_width=754, max_lines=1)
    return image
