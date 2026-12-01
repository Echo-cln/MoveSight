"""Thread-confined A/B/C training controller for D's local web frontend."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import base64
from queue import Empty, Queue
from threading import Event, RLock, Thread
from time import monotonic, monotonic_ns
from uuid import uuid4

from movesight.contracts import SourceSpec
from movesight.motion.engine import MotionConfig
from movesight.coaching.config import CoachingConfig
from dataclasses import replace
from movesight.preview.session import Options, PreviewSession
from movesight.vision import RGBFrameSource, MediaPipePoseEngine, PoseSettings
from .recording import LocalRecording
from .feedback_delivery import FeedbackDelivery
from .observation import ObservationTrace
from .camera_preview import CameraPreview
from .storage import dumps, utc_now
from .target_count import target_decision


MIN_TAKEOVER_SECONDS = 5


def integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} 必须是 {low}–{high} 的整数")
    return value


def amplitude_settings(data, plan):
    options = data.get("amplitude", {})
    if not isinstance(options, dict):
        raise ValueError("幅度参数必须是对象")
    mode = options.get("mode", "preset")
    if mode == "preset":
        return {"mode": mode}
    if mode not in ("custom", "personal") or not data.get("experimental"):
        raise ValueError("自定义或个人目标需要开启幅度检查")
    if mode == "personal":
        angle = integer(options.get("squat_pass"), 30, 155, "个人深蹲参考角度")
        margin = integer(options.get("margin", 15), 5, 25, "个人临界区宽度")
        view = options.get("view")
        squat_views = {item["view"] for item in plan if item["exercise"] == "squat"}
        if view not in ("left_side", "right_side") or squat_views != {view}:
            raise ValueError("个人深蹲参考需使用与训练计划一致的侧面")
        return dict(mode=mode, squat_pass=angle, squat_fail=angle + margin, margin=margin, view=view)

    settings = {"mode": mode}
    for move, defaults in (("squat", (115, 130)), ("pushup", (100, 120))):
        passed = integer(options.get(move + "_pass", defaults[0]), 30, 165, "达标角度")
        failed = integer(options.get(move + "_fail", defaults[1]), 35, 175, "不足角度")
        if failed - passed < 5:
            raise ValueError("不足角度必须至少高于达标角度 5°，用来保留未知区间")
        settings.update({move + "_pass": passed, move + "_fail": failed})
    return settings


def validate_start(data):
    if not isinstance(data, dict):
        raise ValueError("训练配置必须是对象")
    plan = data.get("plan")
    if not isinstance(plan, list) or not 1 <= len(plan) <= 12:
        raise ValueError("训练计划需要 1–12 项动作")
    out = []
    for p in plan:
        if not isinstance(p, dict) or p.get("exercise") not in ("squat", "pushup"):
            raise ValueError("真实识别目前仅支持深蹲和俯卧撑；其他动作请选择手动记录")
        view = p.get("view", "unknown")
        if view not in ("left_side", "right_side", "front", "unknown"):
            raise ValueError("请选择身体左侧面、右侧面、正面或未确认机位")
        out.append(dict(exercise=p["exercise"], view=view,
                        sets=integer(p.get("sets"),1,10,"组数"), target=integer(p.get("target"),1,50,"目标次数")))
    source = data.get("input_kind", "camera")
    if source not in ("camera", "video"):
        raise ValueError("请选择摄像头或本地视频")
    for key in ("experimental", "recording", "feedback_text", "feedback_voice"):
        if type(data.get(key, False)) is not bool:
            raise ValueError(f"{key} 必须为布尔值")
    count_mode = data.get("count_mode", "standard")
    if count_mode not in ("standard", "cycles"):
        raise ValueError("不支持的计数方式")
    mode = data.get("mode", "manual")
    if mode not in ("manual", "auto"):
        raise ValueError("不支持的组间推进方式")
    upload = data.get("upload_id")
    if source == "video" and (not isinstance(upload, str) or not upload or len(upload)>100):
        raise ValueError("请先导入本地视频")
    return dict(plan=out, input_kind=source, upload_id=upload,
                camera=integer(data.get("camera",0),0,15,"摄像头编号"), mode=mode,
                rest_seconds=integer(data.get("rest_seconds",15),0,300,"休息秒数"),
                amplitude=amplitude_settings(data, out),
                guidance_repeat_seconds=integer(data.get("guidance_repeat_seconds", 25), 10, 120, "相同语音提示间隔"),
                count_mode=count_mode, experimental=data.get("experimental",False), recording=data.get("recording",False),
                feedback_text=data.get("feedback_text",False), feedback_voice=data.get("feedback_voice",False))


def frame_jpeg(frame, pose):
    from PIL import Image, ImageDraw
    from movesight.preview.render import EDGES
    image = Image.fromarray(frame.rgb)
    image.thumbnail((960,540))
    draw = ImageDraw.Draw(image)
    points = {}
    for i, p in enumerate(pose.landmarks):
        if p and p.visibility>=.5 and (p.presence is None or p.presence>=.5) and 0<=p.x<=1 and 0<=p.y<=1:
            points[i] = (round(p.x*(image.width-1)),round(p.y*(image.height-1)))
    for a,b in EDGES:
        if a in points and b in points:
            draw.line((points[a],points[b]),fill="#bcf831",width=3)
    for i,(x,y) in points.items():
        if i>=11:
            draw.ellipse((x-3,y-3,x+3,y+3),fill="#fff3b2")
    output = BytesIO()
    image.save(output,format="JPEG",quality=75)
    return base64.b64encode(output.getvalue()).decode("ascii")


class TrainingRun:
    def __init__(self, store, model, config, *, source_factory=RGBFrameSource,
                 pose_factory=MediaPipePoseEngine, realtime=True, synthetic=False):
        self.store, self.model, self.config = store, model, validate_start(config)
        self.source_factory, self.pose_factory, self.realtime = source_factory, pose_factory, realtime
        self.sid = str(uuid4())
        self.source_path = store.upload_path(self.config["upload_id"]) if self.config["input_kind"]=="video" else None
        self.stop_event = Event()
        self.lock = RLock()
        self.commands = Queue(maxsize=16)
        self.command_results = {}
        self.thread = Thread(target=self._run, name="MoveSight-training", daemon=True)
        self.snapshot = dict(session_id=self.sid,status="preparing",detail="正在加载模型",context_rev=0,
                             jpeg=None,frame_id=None,motion=None,last_quality=None,processed=0,synthetic=synthetic)
        now = utc_now()
        self.motion_config=MotionConfig(suggest_actions=True)
        self.data = dict(id=self.sid, created_at=now, date=datetime.now(timezone(timedelta(hours=8))).strftime("%Y/%m/%d"), status="running",
            input_kind=self.config["input_kind"], synthetic=synthetic, exercise=self.config["plan"][0]["exercise"],
            plan=self.config["plan"], count_mode=self.config["count_mode"], target_overrides={}, experimental=self.config["experimental"], recording={"status":"preparing" if self.config["recording"] else "disabled"},
            mode=self.config["mode"], restSeconds=self.config["rest_seconds"], completedSets=0, groupOutcomes={},
            seconds=0, activeSeconds=0, pausedSeconds=0, restElapsed=0, contexts=[],
            completion="ended_early", configuration={"motion":asdict(self.motion_config),"training":self.config})
        self.data["observation_reasons"]={}
        self.observation_trace=ObservationTrace()
        coaching=CoachingConfig()
        amplitude = self.config["amplitude"]
        thresholds = {}
        for exercise, rule in (("squat", "squat_depth"), ("pushup", "pushup_range")):
            if exercise + "_pass" in amplitude:
                thresholds[rule + "_pass_max_deg"] = amplitude[exercise + "_pass"]
                thresholds[rule + "_fail_min_deg"] = amplitude[exercise + "_fail"]
        coaching=replace(coaching,rules=replace(coaching.rules,
                         experimental_rules_enabled=self.config["experimental"], **thresholds),
                         feedback=replace(coaching.feedback,enabled=self.config["feedback_text"] or self.config["feedback_voice"],
                            text_enabled=self.config["feedback_text"],
                            voice_enabled=self.config["feedback_voice"] and self.config["input_kind"]=="camera" and not synthetic))
        self.coaching_config=coaching
        self.feedback=FeedbackDelivery(store,self.sid,timeout_ms=coaching.feedback.delivery_timeout_ms)
        self.data["configuration"]["coaching"]=coaching.to_dict()
        self.data["config_hash"] = sha256(dumps(self.data["configuration"]).encode()).hexdigest()
        self.store.save_session(self.sid,self.data)
        self.active = None
        self.pose_engine = None
        self.source = None
        self.pi, self.group, self.rev = 0, 1, 0
        self.state = "active"
        self.progression_mode = self.config["mode"]
        self.data["mode_history"] = []
        self.paused = False
        self.closed_completed = self.closed_attempts = self.closed_targets = 0
        self.decisions = {}
        self.last_meta = self.last_pose = None
        self.last_jpeg_at = self.last_save = -1
        self.last_pose_ms = -100
        self.rest_left = 0.
        self.last_client_seen=monotonic()
        self.recorder = LocalRecording(store,self.sid,self.config["recording"])

    def start(self):
        self.thread.start()

    def get_snapshot(self):
        with self.lock:
            self.last_client_seen=monotonic()
            return dict(deepcopy(self.snapshot),control_acks=deepcopy(list(self.command_results.values())[-8:]),
                        feedback_offers=self.feedback.offers(), feedback_active=self.feedback.active_ids(), feedback_voice=self.coaching_config.feedback.voice_enabled,
                        feedback_text=self.coaching_config.feedback.text_enabled)

    def command(self, action, command_id, expected_rev, rep_id=None):
        if action not in ("pause","resume","next_set","next_exercise","stop","manual_progression","auto_progression","confirm_target"):
            raise ValueError("不支持的训练控制")
        if not isinstance(command_id,str) or not 1<=len(command_id)<=100:
            raise ValueError("command_id 缺失")
        if action == "confirm_target" and (not isinstance(rep_id, str) or not 1 <= len(rep_id) <= 100):
            raise ValueError("缺少待确认的动作编号")
        with self.lock:
            if command_id in self.command_results:
                return dict(self.command_results[command_id])
            if not self.thread.is_alive():
                raise ValueError("训练已结束")
            if type(expected_rev) is not int or expected_rev!=self.snapshot["context_rev"]:
                raise ValueError("训练上下文已变化，请刷新后重试")
            if len(self.command_results)>=128:
                completed = [key for key,r in self.command_results.items() if r["result"]!="pending"]
                for key in completed[:64]:
                    del self.command_results[key]
            result = dict(command_id=command_id,result="pending")
            if action=="stop":
                self.stop_event.set()
                result["result"]="accepted"
            else:
                from queue import Full
                try:
                    self.commands.put_nowait((action,command_id,expected_rev,rep_id))
                except Full as exc:
                    raise ValueError("控制请求过多，请稍后重试") from exc
            self.command_results[command_id]=result
            return dict(result)

    def _record_events(self, events):
        self.store.events(self.sid, events)
        for event in events:
            if event.event_type == "rep.closed" and event.status == "completed":
                self.decisions.setdefault(event.rep_id, target_decision(
                    event.exercise_id, self.config["experimental"], None))
            elif event.event_type == "quality.updated" and event.stage == "final":
                if event.rep_id in self.decisions:
                    self.decisions[event.rep_id] = target_decision(
                        self.config["plan"][self.pi]["exercise"],
                        self.config["experimental"], asdict(event))

    def _target_count(self):
        overrides = self.data["target_overrides"]
        return sum(decision["verdict"] == "pass" or rep_id in overrides
                   for rep_id, decision in self.decisions.items())

    def _progress_count(self):
        if self.config["count_mode"] == "cycles":
            return len(self.decisions)
        return self._target_count()

    def _check_set_target(self):
        p = self.config["plan"][self.pi]
        if self.state != "active" or self.paused or self._progress_count() < p["target"]:
            return
        self.data["groupOutcomes"][self.active.context.set_id] = "completed"
        self.data["completedSets"] += 1
        self.feedback.cancel("SET_COMPLETED")
        self.active.pause()
        last = self.pi == len(self.config["plan"])-1 and self.group == p["sets"]
        self.state = "completed" if last else "rest" if self.progression_mode == "auto" else "between"
        self.rest_left = max(MIN_TAKEOVER_SECONDS, self.config["rest_seconds"])

    def _publish(self, **extra):
        a = self.active
        p = self.config["plan"][self.pi]
        motion = asdict(a.state) if a and a.state and self.state=="active" and not self.paused else None
        quality = asdict(a.last_quality) if a and a.last_quality else None
        reasons = list(self.last_pose.reason_codes) if self.last_pose else []
        if motion:
            reasons.extend(motion["reason_codes"])
        observation=None
        if self.last_pose:
            pose=self.last_pose
            joints=(11,23,25,27) if p['exercise']=='squat' else (11,13,15,23,27)
            if p['view']=='right_side': joints=tuple(i+1 for i in joints)
            observation=dict(tracking_status=pose.tracking_status,view=pose.view,view_source=pose.view_source,
                frame_id=pose.meta.frame_id,source_t_ms=pose.meta.t_ms,
                joints=[dict(id=i,visibility=pose.landmarks[i].visibility if pose.landmarks[i] else None,
                             presence=pose.landmarks[i].presence if pose.landmarks[i] else None) for i in joints]
                if p['view'] in ('left_side','right_side') else [])
        with self.lock:
            pending_targets = [
                rep_id for rep_id, decision in self.decisions.items()
                if decision["reviewable"] and rep_id not in self.data["target_overrides"]
            ]
            changes=dict(count_mode=self.config["count_mode"],
                guidance_repeat_seconds=self.config["guidance_repeat_seconds"],
                target_available=self.config["experimental"] and p["view"] in ("left_side", "right_side"),
                set_cycles=len(self.decisions), set_targets=self._target_count(),
                total_targets=self.closed_targets+self._target_count(),
                reviewable_targets=pending_targets if self.state == "active" else [],
                status="paused" if self.paused else {"active":"running","completed":"finishing"}.get(self.state,self.state),
                context_rev=a.context.context_rev if a else self.rev, mode=self.progression_mode,
                plan_index=self.pi,set=self.group,target=p["target"],sets=p["sets"],exercise=p["exercise"],view=p["view"],
                set_count=self._progress_count(),total_completed=self.closed_completed+len(self.decisions),
                attempts=self.closed_attempts+(a.attempts if a else 0),motion=motion,observation=observation,observation_trace=self.observation_trace.latest(),last_quality=quality,last_attempt=asdict(a.last_closed) if a and a.last_closed else None,
                reasons=list(dict.fromkeys(reasons)),rest_left=max(0,round(self.rest_left)),
                next_exercise=(p["exercise"] if self.group < p["sets"] else
                    self.config["plan"][self.pi + 1]["exercise"] if self.pi + 1 < len(self.config["plan"]) else None),
                elapsed=self.data["seconds"],completed_sets=self.data["completedSets"],group_outcomes=dict(self.data["groupOutcomes"]),
                recording_status="failed" if self.recorder.error else "recording" if self.config["recording"] else "disabled")
            changes.update(extra)
            self.snapshot.update(changes)

    def _new_group(self):
        p = self.config["plan"][self.pi]
        self.rev += 1
        self.active = PreviewSession(self.sid,Options(p["exercise"],p["view"],self.config["experimental"]),
            mode="offline" if self.source_path else "live",context_rev=self.rev,
            set_id=f"set-{self.pi}-{self.group}",config_hash=self.data["config_hash"],
            event_sink=self._record_events,coaching_config=self.coaching_config,
            feedback_sink=self.feedback.add,motion_config=self.motion_config)
        self.feedback.open(self.active.context)
        self.data["contexts"].append(asdict(self.active.context))
        if self.pose_engine:
            self.pose_engine.close()
            self.pose_engine=None
        self.pose_engine = self.pose_factory(self.model,PoseSettings(exercise=p["exercise"],view=p["view"]))
        self.state,self.paused="active",False

    def _close_group(self, reason="switch_set"):
        if self.active:
            self.feedback.cancel(reason.upper())
            self.active.close(reason)
            key=self.active.context.set_id
            if key not in self.data["groupOutcomes"]:
                self.data["groupOutcomes"][key]="partial" if self.decisions else "skipped"
            self.closed_completed+=len(self.decisions)
            self.closed_targets+=self._target_count()
            self.decisions.clear()
            self.closed_attempts+=self.active.attempts
            self.rev=max(self.rev,self.active.context.context_rev)
            self.active=None

    def _advance(self, exercise=False):
        p=self.config["plan"][self.pi]
        self._close_group()
        if exercise:
            for group in range(self.group+1,p["sets"]+1):
                self.data["groupOutcomes"][f"set-{self.pi}-{group}"]="skipped"
            self.group=p["sets"]
        if self.group<p["sets"]:
            self.group+=1
        elif self.pi<len(self.config["plan"])-1:
            self.pi+=1
            self.group=1
        else:
            self.state="completed"
            return
        self._new_group()

    def _controls(self):
        while True:
            try:
                action,cid,rev,rep_id=self.commands.get_nowait()
            except Empty:
                return
            result=dict(command_id=cid,result="applied")
            current_rev=self.active.context.context_rev if self.active else self.rev
            if rev!=current_rev:
                result.update(result="rejected",reason="训练上下文已变化")
            elif action=="pause" and not self.paused:
                if self.active and self.state=="active":
                    self.feedback.cancel("PAUSED")
                    self.active.pause()
                self.paused=True
            elif action=="resume" and self.paused:
                if self.active and self.active.paused and self.state=="active":
                    self.active.resume()
                    self.feedback.open(self.active.context)
                    self.rev=self.active.context.context_rev
                    self.data["contexts"].append(asdict(self.active.context))
                self.paused=False
                self._check_set_target()
            elif action == "confirm_target":
                decision = self.decisions.get(rep_id)
                overrides = self.data["target_overrides"]
                if (self.state != "active" or not decision or not decision["reviewable"]
                        or rep_id in overrides):
                    result.update(result="rejected", reason="该动作当前无法人工确认")
                else:
                    overrides[rep_id] = dict(command_id=cid, context_rev=current_rev,
                        set_id=self.active.context.set_id, confirmed_at=utc_now())
                    self.store.save_session(self.sid, self.data)
                    self._check_set_target()
            elif action in ("manual_progression","auto_progression"):
                new_mode = "manual" if action == "manual_progression" else "auto"
                if new_mode != self.progression_mode:
                    self.progression_mode = new_mode
                    self.data["mode"] = new_mode
                    self.data["mode_history"].append(dict(command_id=cid, mode=new_mode,
                        context_rev=current_rev, source_t_ms=self.last_meta.t_ms if self.last_meta else None))
                    if new_mode == "manual" and self.state == "rest":
                        self.state, self.rest_left = "between", 0.
                    elif new_mode == "auto" and self.state == "between":
                        self.state, self.rest_left = "rest", max(MIN_TAKEOVER_SECONDS, self.config["rest_seconds"])
            elif action in ("next_set","next_exercise"):
                self._advance(action=="next_exercise")
            self._publish()
            self.store.save_session(self.sid,self.data)
            with self.lock:
                self.command_results[cid]=result

    def _run(self):
        terminal,detail="stopped","训练已结束，结果已保存"
        last_wall=monotonic()
        video_anchor=last_wall
        was_file_paused=False
        try:
            self._new_group()  # load model before opening the camera
            self.source=self.source_factory()
            self.source.open(SourceSpec("file",file_path=str(self.source_path)) if self.source_path
                             else SourceSpec("camera",device_index=self.config["camera"]),self.sid,monotonic_ns())
            video_anchor=last_wall=monotonic()
            self._publish(detail="正在本地识别")
            while not self.stop_event.is_set():
                if monotonic()-self.last_client_seen>15:
                    terminal,detail="interrupted","网页连接中断，已结束训练并释放设备"
                    break
                self.feedback.drain()
                self._controls()
                if self.state=="completed":
                    terminal,detail="completed","计划结束，结果已保存"
                    break
                now=monotonic()
                delta=now-last_wall
                last_wall=now
                key="pausedSeconds" if self.paused else "restElapsed" if self.state=="rest" else "activeSeconds" if self.state=="active" else None
                if key:
                    self.data[key]+=delta
                if self.state=="rest" and not self.paused:
                    self.rest_left-=delta
                    if self.rest_left<=0:
                        self._advance()
                        if self.state=="completed":
                            terminal="completed"
                            break
                if self.source_path and (self.paused or self.state in ("rest", "between")):
                    was_file_paused=True
                    self.stop_event.wait(.03)
                    self._publish(detail="视频与分析已暂停" if self.paused else "视频已暂停，等待下一组")
                    continue
                read=self.source.read()
                if read.status=="waiting":
                    self.feedback.cancel("SOURCE_WAITING")
                    self._publish(detail="等待摄像头画面，当前无法判断",status="waiting",motion=None)
                    self.stop_event.wait(.02)
                    continue
                if read.status!="frame":
                    terminal="ended" if read.status=="eof" else "error"
                    detail="视频结束，已保存实际识别结果" if terminal=="ended" else read.reason_code or "SOURCE_LOST"
                    break
                frame=read.frame
                if was_file_paused:
                    video_anchor=monotonic()-frame.meta.t_ms/1000
                    was_file_paused=False
                if self.source_path and self.realtime:
                    delay=video_anchor+frame.meta.t_ms/1000-monotonic()
                    if delay>0 and self.stop_event.wait(delay):
                        break
                pose=self.pose_engine.process(frame)
                self.last_meta,self.last_pose=frame.meta,pose
                self.data["seconds"]=frame.meta.t_ms/1000
                self.recorder.submit(frame)
                observed_motion=None
                observed_status="paused" if self.paused else self.state
                if self.state=="active" and not self.paused:
                    self.feedback.open(self.active.context)
                    self.active.process(pose, world_landmarks=getattr(self.pose_engine, "world_landmarks", ()))
                    observed_motion=self.active.state
                    self._check_set_target()
                self.observation_trace.observe(pose,observed_motion,self.motion_config,
                    self.config["plan"][self.pi]["exercise"],self.active.context.context_rev if self.active else self.rev,observed_status)
                codes=set(pose.reason_codes)
                if self.active and self.active.state:
                    codes.update(self.active.state.reason_codes)
                for code in codes:
                    self.data["observation_reasons"][code]=self.data["observation_reasons"].get(code,0)+1
                if frame.meta.t_ms-self.last_pose_ms>=100:
                    self.store.pose(self.sid,pose)
                    self.last_pose_ms=frame.meta.t_ms
                jpeg={}
                if monotonic()-self.last_jpeg_at>=.1:
                    jpeg=dict(jpeg=frame_jpeg(frame,pose),jpeg_frame_id=frame.meta.frame_id)
                    self.last_jpeg_at=monotonic()
                self._publish(detail="组间休息" if self.state=="rest" else "本组完成，请进入下一组" if self.state=="between" else "正在本地识别",
                              frame_id=frame.meta.frame_id,source_t_ms=frame.meta.t_ms,
                              processed=self.snapshot["processed"]+1,**jpeg)
                if monotonic()-self.last_save>=1:
                    self.store.save_session(self.sid,self.data)
                    self.last_save=monotonic()
        except Exception as exc:
            terminal,detail="error",str(exc)
        finally:
            try:
                self._close_group("source_lost" if terminal in ("error","interrupted") else "stop")
            except Exception as exc:
                terminal,detail="error",f"动作收尾失败：{exc}"
            for resource in (self.source,self.pose_engine):
                if resource:
                    try:
                        resource.close()
                    except Exception as exc:
                        terminal,detail="error",f"释放设备失败：{exc}"
            self.data.update(status=terminal,detail=detail,ended_at=utc_now(),recording=self.recorder.close(),
                completion="completed" if self.data["completedSets"]==sum(p["sets"] for p in self.config["plan"]) else "ended_early")
            try:
                self.store.save_diagnostics(self.sid,self.observation_trace.export())
                self.data["diagnostics_available"]=True
                self.store.save_session(self.sid,self.data)
            except Exception as exc:
                terminal,detail="error",f"结果未完整保存：{exc}"
            with self.lock:
                self.snapshot.update(status=terminal,detail=detail,motion=None,
                    total_completed=self.closed_completed,total_targets=self.closed_targets,reviewable_targets=[],attempts=self.closed_attempts,
                    recording_status=self.data["recording"]["status"])


class TrainingController:
    def __init__(self,store,model,**run_options):
        self.store,self.model,self.run_options=store,model,run_options
        self.lock=RLock()
        self.current=None
        self.preview=None

    def _stop_preview(self):
        if self.preview and not self.preview.stop():
            raise ValueError('摄像头预览仍在释放，请稍后重试')
        self.preview=None

    def preview_action(self,data):
        with self.lock:
            lease=data.get('lease')
            if not isinstance(lease,str) or not 1<=len(lease)<=100:
                raise ValueError('无效预览会话')
            action=data.get('action')
            if action=='start':
                if self.current and self.current.thread.is_alive():
                    raise ValueError('训练正在使用摄像头，请先结束训练')
                camera=integer(data.get('camera'),0,15,'摄像头编号')
                if self.preview and self.preview.thread.is_alive() and self.preview.lease!=lease:
                    raise ValueError('另一页面正在预览摄像头，请先关闭预览')
                self._stop_preview()
                self.preview=CameraPreview(self.run_options.get('source_factory',RGBFrameSource),camera,lease)
                self.preview.start()
                return self.preview.snapshot()
            if not self.preview or self.preview.lease!=lease:
                return {'status':'closed','jpeg':None,'detail':'预览已关闭'}
            if action=='state': return self.preview.snapshot()
            if action=='stop':
                self._stop_preview()
                return {'status':'closed','jpeg':None,'detail':'预览已关闭'}
            raise ValueError('无效预览操作')

    def start(self,config):
        with self.lock:
            if self.current and self.current.thread.is_alive():
                raise ValueError("已有训练正在进行，请先结束当前训练")
            self._stop_preview()
            run=TrainingRun(self.store,self.model,config,**self.run_options)
            self.current=run
            run.start()
            return run.get_snapshot()

    def snapshot(self):
        with self.lock:
            return self.current.get_snapshot() if self.current else {"status":"idle"}

    def diagnostics(self,sid):
        with self.lock:
            if self.current and self.current.sid==sid:
                return self.current.observation_trace.export()
        return self.store.diagnostics(sid)

    def command(self,sid,data):
        with self.lock:
            if not self.current or self.current.sid!=sid:
                raise ValueError("训练会话不存在或已更换")
            return self.current.command(data.get("action"),data.get("command_id"),data.get("expected_context_rev"), data.get("rep_id"))

    def feedback_action(self,sid,data):
        with self.lock:
            run=self.current
            if not run or run.sid!=sid or not run.thread.is_alive():
                raise ValueError("Feedback session is not active")
            owner=data.get("client_id")
            fid=data.get("feedback_id")
            if not isinstance(owner,str) or not 1<=len(owner)<=100 or not isinstance(fid,str) or not 1<=len(fid)<=100:
                raise ValueError("Invalid feedback identity")
            if data.get("action")=="claim":
                if run.stop_event.is_set() or not run.commands.empty():
                    raise ValueError("Training control pending")
                return run.feedback.claim(fid,owner,data.get("context_rev"))
            if data.get("action")=="ack":
                return run.feedback.receive(fid,owner,data.get("channel"),data.get("status"),data.get("reason_code"))
            raise ValueError("Invalid feedback action")

    def close(self):
        with self.lock:
            if self.preview:
                self.preview.stop()
            run=self.current
        if run:
            run.stop_event.set()
            run.thread.join(5)
