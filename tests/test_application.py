"""D bridge regression: real B/C engines, explicit fake A/device fixtures."""
from dataclasses import replace
import http.client
import json
from pathlib import Path
import tempfile
from threading import Thread
from time import monotonic, monotonic_ns, sleep
from types import SimpleNamespace
import unittest

import numpy as np
from movesight.contracts import FramePacket, Landmark, ReadResult
from movesight.motion.synthetic import demo_context, demo_poses, synthetic_pose
from movesight.application.runtime import TrainingRun, validate_start
from movesight.application.storage import Store, dumps
from movesight.application.server import LocalServer
from movesight.application.training_feedback import framing_code


def config(**kw):
    return dict(plan=[dict(exercise="squat",sets=1,target=1,view="left_side")],
                input_kind="video",upload_id="fixture",mode="auto",rest_seconds=0,**kw)


class Fixture:
    def __init__(self, exercises=("squat",), scenario="complete", delay=0):
        self.exercises,self.scenario,self.delay=exercises,scenario,delay
        self.poses={}
        self.closed=[]
    def samples(self,context):
        return demo_poses(context,self.scenario)
    def source(self):
        owner=self
        class Source:
            def open(self,spec,sid,origin):
                rows=[]
                for k,ex in enumerate(owner.exercises):
                    context=replace(demo_context(ex),session_id=sid)
                    for pose in owner.samples(context):
                        rows.append(replace(pose,meta=replace(pose.meta,t_ms=pose.meta.t_ms+k*1500,
                            frame_id=pose.meta.frame_id+k*15,captured_mono_ns=monotonic_ns())))
                self.rows=iter(rows)
            def read(self):
                if owner.delay:
                    sleep(owner.delay)
                pose=next(self.rows,None)
                if pose is None:
                    return ReadResult("eof",None)
                pose=replace(pose,meta=replace(pose.meta,captured_mono_ns=monotonic_ns()))
                owner.poses[pose.meta.frame_id]=pose
                rgb=np.full((pose.meta.height,pose.meta.width,3),100,dtype=np.uint8)
                return ReadResult("frame",FramePacket(pose.meta,rgb))
            def close(self):
                owner.closed.append("source")
        return Source()
    def pose(self,model,settings):
        owner=self
        class Pose:
            def process(self,frame):
                return replace(owner.poses[frame.meta.frame_id],view=settings.view)
            def close(self):
                owner.closed.append("pose")
        return Pose()


class FormFixture(Fixture):
    def samples(self, context):
        shallow = [170]*7 + [147,143,140,138,137,136,137,138,143,150,160,170]
        good = [170]*7 + [146,141,130,100,90,87,89,92,105,120,148,165,170]
        for i, angle in enumerate(shallow + good):
            pose = synthetic_pose(angle, i*100, i, context)
            points = list(pose.landmarks)
            for shoulder, hip in ((11,23), (12,24)):
                points[shoulder] = Landmark(points[hip].x, .19, 0., 1., 1.)
            yield replace(pose, landmarks=tuple(points))


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(self.temp.name)
        self.store.add_upload("fixture","fixture.mp4","uploads/fixture.mp4")
    def tearDown(self):
        self.store.close()
        self.temp.cleanup()
    def run_fixture(self,fixture=None,conf=None):
        fixture=fixture or Fixture()
        run=TrainingRun(self.store,"unused",conf or config(),source_factory=fixture.source,
                        pose_factory=fixture.pose,realtime=False)
        run.start()
        run.thread.join(5)
        self.assertFalse(run.thread.is_alive())
        record=self.store.record(run.sid)
        self.assertNotEqual(record["status"],"error",record.get("detail"))
        return run,record,fixture
    def test_two_exercises_persist_exact_counts_finals_and_source_identity(self):
        conf=config()
        conf["plan"].append(dict(exercise="pushup",sets=1,target=1,view="left_side"))
        run,record,fixture=self.run_fixture(Fixture(("squat","pushup")),conf)
        self.assertEqual(record["summary"]["completed"],2)
        self.assertEqual(record["summary"]["unknown"],2)
        self.assertEqual(record["completedSets"],2)
        self.assertEqual(record["status"],"completed")
        self.assertEqual([r["set_id"] for r in record["reps"]],["set-0-1","set-1-1"])
        self.assertEqual([c["context_rev"] for c in record["contexts"]],[1,2])
        self.assertTrue(all(r["quality_event"]["overall"]=="unknown" for r in record["attempts"]))
        self.assertEqual(record["recording"]["status"],"disabled")
        self.assertEqual(fixture.closed.count("source"),1)
        self.assertEqual(fixture.closed.count("pose"),2)
        self.assertIsNotNone(self.store.nearest_pose(run.sid,1300))
    def test_eof_closes_half_rep_without_fabricating_completion(self):
        run,record,_=self.run_fixture(Fixture(scenario="stop_midway"))
        self.assertEqual(record["status"],"ended")
        self.assertEqual(record["summary"]["completed"],0)
        self.assertEqual(record["summary"]["aborted"],1)
        self.assertEqual(record["attempts"][0]["quality_event"]["overall"],"not_scored")
    def test_front_view_remains_unknown_and_does_not_count(self):
        conf=config()
        conf["plan"][0]["view"]="front"
        run,record,_=self.run_fixture(conf=conf)
        self.assertEqual(record["summary"]["completed"],0)
        self.assertIn("UNSUPPORTED_VIEW",run.snapshot["reasons"])
        self.assertEqual(record["observation_reasons"]["UNSUPPORTED_VIEW"],14)

    def test_quality_goal_waits_for_pass_and_shallow_cycle_requests_correction(self):
        run,record,_=self.run_fixture(FormFixture(),config(quality_count=True,experimental=True))
        self.assertEqual(record["status"],"completed")
        self.assertEqual([rep["quality"] for rep in record["reps"]],["fail","pass"])
        self.assertEqual((record["summary"]["completed"],run.snapshot["total_qualified"]),(2,1))
        event=next(e for e in run.snapshot["feedback"] if e["template_id"]=="squat_depth_next_v1")
        self.assertEqual(event["channels"],("text",))  # Offline analysis never sends a voice request.

    def test_observable_cycle_counts_when_one_rule_has_insufficient_evidence(self):
        run,record,_=self.run_fixture(conf=config(quality_count=True,experimental=True))
        self.assertEqual(record["status"],"completed")
        self.assertEqual(record["reps"][0]["quality"],"unknown")
        self.assertTrue(record["reps"][0]["credited"])
        self.assertEqual((run.snapshot["total_qualified"],run.snapshot["total_credited"]),(0,1))
        self.assertEqual(record["summary"]["credited"],1)

        # Older reports keep the count policy that applied when they were recorded.
        record.pop("count_policy")
        self.store.save_session(run.sid,record)
        self.assertEqual(self.store.record(run.sid)["summary"]["credited"],0)

    def test_framing_prompt_uses_required_joint_visibility(self):
        pose=synthetic_pose(170,0,0,demo_context())
        pts=list(pose.landmarks)
        pts[0]=Landmark(.5,-.1,0.,1.,1.)
        trimmed=replace(pose,landmarks=tuple(pts),reason_codes=("OUT_OF_FRAME",))
        valid=SimpleNamespace(can_count=True,reason_codes=(),exercise_id="squat")
        self.assertIsNone(framing_code(trimmed,valid,"left_side"))
        blocked=SimpleNamespace(can_count=False,reason_codes=("LOW_VISIBILITY",),exercise_id="squat")
        self.assertEqual(framing_code(trimmed,blocked,"left_side"),"LOW_VISIBILITY")
        pts[25]=replace(pts[25],y=1.04)
        cropped=replace(trimmed,landmarks=tuple(pts))
        self.assertEqual(framing_code(cropped,blocked,"left_side"),"OUT_OF_FRAME")

    def test_pause_resume_preserves_completed_count_and_aborts_only_open_attempt(self):
        fixture=Fixture(("squat","squat","squat"),delay=.012)
        conf=config()
        conf["plan"][0]["target"]=2
        run=TrainingRun(self.store,"unused",conf,source_factory=fixture.source,pose_factory=fixture.pose,realtime=False)
        run.start()
        deadline=monotonic()+4
        while run.get_snapshot()["processed"]<22 and monotonic()<deadline:
            sleep(.003)
        run.command("pause","pause-once",run.get_snapshot()["context_rev"])
        while run.command_results["pause-once"]["result"]=="pending" and monotonic()<deadline:
            sleep(.003)
        count=run.get_snapshot()["processed"]
        sleep(.06)
        self.assertEqual(run.get_snapshot()["processed"],count)
        self.assertEqual(run.snapshot["total_completed"],1)
        run.command("resume","resume-once",run.get_snapshot()["context_rev"])
        run.thread.join(5)
        self.assertFalse(run.thread.is_alive())
        record=self.store.record(run.sid)
        self.assertEqual(record["summary"]["completed"],2)
        self.assertEqual(record["summary"]["aborted"],1)
        self.assertEqual([c["context_rev"] for c in record["contexts"]],[1,2])

    def test_orphan_start_is_exposed_as_unclosed_on_reopen(self):
        from movesight.preview.session import PreviewSession,Options
        session=PreviewSession("orphan",Options(view="left_side"),event_sink=lambda rows:self.store.events("orphan",rows))
        self.store.save_session("orphan",dict(status="running",created_at="2026-11-16",recording={}))
        for pose in demo_poses(session.context,"stop_midway"):
            session.process(replace(pose,meta=replace(pose.meta,captured_mono_ns=monotonic_ns())))
        self.store.close()
        self.store=Store(self.temp.name)
        record=self.store.record("orphan")
        self.assertEqual(record["status"],"interrupted")
        self.assertEqual(record["summary"]["open"],1)
        self.assertEqual(record["summary"]["completed"],0)
        self.assertEqual(record["attempts"][0]["audit_status"],"unclosed")

    def test_single_record_delete_keeps_imported_source(self):
        run,record,_=self.run_fixture(conf=config(recording=True))
        path=self.store.safe_path(record["recording"]["video_relative_path"])
        imported=self.store.upload_path("fixture")
        imported.write_bytes(b"original-import")
        self.store.delete_session(run.sid)
        self.assertIsNone(self.store.record(run.sid))
        self.assertFalse(path.exists())
        self.assertEqual(imported.read_bytes(),b"original-import")
        self.assertEqual(self.store.recording_index(run.sid),[])

    def test_lost_web_client_aborts_open_attempt_and_releases_input(self):
        fixture=Fixture(("squat",),delay=.02)
        conf=config()
        conf["plan"][0]["target"]=20
        run=TrainingRun(self.store,"unused",conf,source_factory=fixture.source,pose_factory=fixture.pose,realtime=False)
        run.start()
        deadline=monotonic()+3
        while run.get_snapshot()["processed"]<8 and monotonic()<deadline:
            sleep(.003)
        run.last_client_seen=monotonic()-20
        run.thread.join(3)
        self.assertFalse(run.thread.is_alive())
        record=self.store.record(run.sid)
        self.assertEqual(record["status"],"interrupted")
        self.assertEqual(record["summary"]["completed"],0)
        self.assertEqual(record["attempts"][0]["reason_code"],"SOURCE_LOST")
        self.assertEqual(fixture.closed,["source","pose"])
    def test_actual_video_recording_has_h264_and_exact_index(self):
        import av
        run,record,_=self.run_fixture(conf=config(recording=True))
        manifest=record["recording"]
        self.assertEqual(manifest["status"],"ready",manifest)
        rows=self.store.recording_index(run.sid)
        self.assertEqual(len(rows),14)
        self.assertEqual([r["source_frame_id"] for r in rows],list(range(14)))
        with av.open(str(self.store.safe_path(manifest["video_relative_path"]))) as media:
            self.assertEqual(media.streams.video[0].codec_context.name,"h264")
            frames=list(media.decode(video=0))
            self.assertEqual(len(frames),14)
            times=[round(f.pts*f.time_base*1000) for f in frames]
            self.assertEqual(times,[r["video_pts_ms"] for r in rows])
    def test_canonical_config_hash_matches_saved_configuration(self):
        from hashlib import sha256
        _,record,_=self.run_fixture()
        self.assertEqual(record["config_hash"],sha256(dumps(record["configuration"]).encode()).hexdigest())
        self.assertTrue(all(c["config_hash"]==record["config_hash"] for c in record["contexts"]))
    def test_reopen_preserves_results_and_marks_unfinished_session(self):
        _,record,_=self.run_fixture()
        self.store.save_session("interrupted",dict(status="running",created_at="2026-11-16",recording={}))
        self.store.close()
        self.store=Store(self.temp.name)
        self.assertEqual(self.store.record(record["id"])["summary"],record["summary"])
        self.assertEqual(self.store.record("interrupted")["status"],"interrupted")
    def test_paths_and_unsupported_exercises_are_rejected(self):
        with self.assertRaises(ValueError):
            self.store.safe_path("../outside.mp4")
        invalid=config()
        invalid["plan"][0]["exercise"]="lunge"
        with self.assertRaises(ValueError):
            validate_start(invalid)
        with self.assertRaises(ValueError):
            validate_start(dict(config(),camera=True))
    def test_controls_are_idempotent_and_flush_mid_rep_on_group_change(self):
        fixture=Fixture(("squat","squat"),delay=.015)
        conf=config()
        conf["plan"][0]["sets"]=2
        conf["plan"][0]["target"]=20
        run=TrainingRun(self.store,"unused",conf,source_factory=fixture.source,pose_factory=fixture.pose,realtime=False)
        run.start()
        deadline=monotonic()+3
        while run.snapshot["processed"]<8 and monotonic()<deadline:
            sleep(.005)
        rev=run.get_snapshot()["context_rev"]
        run.command("next_set","unique",rev)
        while run.command_results["unique"]["result"]=="pending" and monotonic()<deadline:
            sleep(.005)
        run.command("next_set","unique",rev)  # cannot skip another group on retry
        run.thread.join(5)
        record=self.store.record(run.sid)
        aborted=[r for r in record["attempts"] if r["status"]=="aborted"]
        self.assertEqual(len([r for r in aborted if r["reason_code"]=="SET_CHANGED"]),1)
        self.assertEqual(len(record["contexts"]),2)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(self.temp.name)
        web=Path(__file__).resolve().parents[1]/"web"
        self.server=LocalServer(("127.0.0.1",0),self.store,"missing",web)
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
    def tearDown(self):
        self.server.shutdown()
        self.server.close()
        self.store.close()
        self.temp.cleanup()
    def request(self,path,method="GET",body=None,headers=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        conn.request(method,path,body,headers or {})
        response=conn.getresponse()
        result=response.status,dict(response.getheaders()),response.read()
        conn.close()
        return result
    def test_static_frontend_and_bootstrap(self):
        status,headers,body=self.request("/")
        self.assertEqual(status,200)
        self.assertIn("MoveSight".encode(),body)
        self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
        status,_,body=self.request("/api/bootstrap")
        self.assertEqual(json.loads(body)["service"],"MoveSightLocal")
        for path in ("/css/app.css","/js/app.js","/js/backend.js","/bridge.js","/assets/hero.jpg"):
            self.assertEqual(self.request(path)[0],200,path)

    def test_d_diagnostic_api_works_on_the_real_workbench_without_persisting_fake_results(self):
        status,_,body=self.request("/api/v1/capabilities")
        self.assertEqual(status,200)
        self.assertTrue(json.loads(body)["live"])
        before=len(self.store.records())
        headers={"Content-Type":"application/json","X-MoveSight-Token":self.server.token}
        for exercise in ("squat","pushup"):
            status,_,body=self.request("/api/v1/diagnostics/bc","POST",json.dumps(dict(exercise=exercise)),headers)
            self.assertEqual(status,200)
            data=json.loads(body)
            self.assertTrue(data["synthetic"])
            self.assertEqual(data["counts"]["completed"],1)
            self.assertFalse(data["actual_audio_played"])
        self.assertEqual(len(self.store.records()),before)
    def test_cross_origin_and_missing_control_token_are_rejected(self):
        self.assertEqual(self.request("/api/bootstrap",headers={"Origin":"https://example.com"})[0],403)
        self.assertEqual(self.request("/api/bootstrap",headers={"Host":"attacker.invalid"})[0],403)
        self.assertEqual(self.request("/api/sessions/start","POST","{}")[0],403)

    def test_stale_control_token_is_rejected_before_start(self):
        headers={"Content-Type":"application/json","X-MoveSight-Token":"previous-service-token"}
        status,_,body=self.request("/api/sessions/start","POST",json.dumps(config()),headers)
        self.assertEqual(status,403)
        self.assertEqual(json.loads(body)["code"],"CONTROL_TOKEN_EXPIRED")
        self.assertEqual(self.server.controller.snapshot()["status"],"idle")
        self.assertEqual(self.store.records(),[])

        headers["X-MoveSight-Token"]=json.loads(self.request("/api/bootstrap")[2])["token"]
        headers["Origin"]="https://example.com"
        self.assertEqual(self.request("/api/sessions/start","POST",json.dumps(config()),headers)[0],403)
        self.assertEqual(self.store.records(),[])

    def test_not_found_and_traversal_never_serve_private_files(self):
        self.assertEqual(self.request("/../training.sqlite3")[0],404)
        self.assertEqual(self.request("/api/sessions/missing")[0],404)
    def test_media_ranges_allow_browser_seeking_and_reject_invalid_ranges(self):
        sid="test-media"
        path=self.store.safe_path("media/test.mp4")
        path.write_bytes(b"0123456789")
        self.store.save_session(sid,dict(status="ended",recording={"status":"ready","video_relative_path":"media/test.mp4"}))
        status,headers,body=self.request(f"/api/sessions/{sid}/media.mp4",headers={"Range":"bytes=2-5"})
        self.assertEqual((status,body),(206,b"2345"))
        self.assertEqual(headers["Content-Range"],"bytes 2-5/10")
        self.assertEqual(self.request(f"/api/sessions/{sid}/media.mp4",headers={"Range":"bytes=99-"})[0],416)


if __name__=="__main__":
    unittest.main()
