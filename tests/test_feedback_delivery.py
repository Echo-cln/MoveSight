"""D delivery tests use real C policy on explicit synthetic fixtures, never audio."""
import tempfile
import unittest
from movesight.application.feedback_delivery import FeedbackDelivery
from movesight.application.storage import Store
from movesight.contracts import models as m
from movesight.coaching import RuleBasedCoachingEngine
from movesight.coaching.demo import build_stream, experimental_config
from movesight.coaching.config import CoachingConfig
from movesight.coaching.io import decode
from movesight.coaching.runtime import FakeClock, SequentialIds

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(self.temp.name)
    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def actual_request(self, config=None, live=True):
        config=config or experimental_config()
        rows=build_stream(config,"squat_shallow",simulate_live=live)
        clock=FakeClock()
        engine=RuleBasedCoachingEngine(config,clock,SequentialIds("delivery-test"),
             expected_config_hash=rows[0].get("session_config_hash",config.digest()))
        broker=None
        for row in rows[1:]:
            clock.set_ns(row["now_ns"])
            if row["kind"]=="context":
                ctx=decode(m.SetContext,row["context"])
                engine.reset(ctx)
                broker=FeedbackDelivery(self.store,ctx.session_id,clock=clock.now_ns)
                broker.open(ctx)
                self.store.save_session(ctx.session_id,dict(status="running",recording={}))
            elif row["kind"]=="frame":
                pose=decode(m.PoseFrame,row["pose"])
                motion=decode(m.MotionResult,row["motion"])
                output=engine.process(pose,motion,ctx)
                self.store.events(ctx.session_id,(*motion.rep_events,*output.quality_events,*output.feedback_events))
                broker.add(output.feedback_events,engine)
                if output.feedback_events:
                    return broker,clock,output.feedback_events[0],ctx
        return broker,clock,None,ctx

    def test_real_c_request_claim_and_canonical_ack_roundtrip(self):
        b,clock,e,ctx=self.actual_request()
        self.assertIsNotNone(e)
        self.assertEqual(set(e.channels),{"text","voice"})
        self.assertEqual(b.offers()[0]["feedback_id"],e.feedback_id)
        self.assertEqual(b.claim(e.feedback_id,"tab-a",ctx.context_rev)["event"]["text"],e.text)
        with self.assertRaises(ValueError): b.claim(e.feedback_id,"tab-b",ctx.context_rev)
        with self.assertRaises(ValueError): b.receive(e.feedback_id,"tab-b","text","displayed",None)
        with self.assertRaises(ValueError): b.receive(e.feedback_id,"tab-a","voice","completed",None)
        b.receive(e.feedback_id,"tab-a","text","displayed",None)
        b.receive(e.feedback_id,"tab-a","voice","started",None)
        clock.advance_ms(100)
        b.receive(e.feedback_id,"tab-a","voice","completed",None)
        b.drain() # actual C on_feedback_ack is called here
        self.assertTrue(b.receive(e.feedback_id,"tab-a","voice","completed",None)["duplicate"])
        record=self.store.record(ctx.session_id)
        self.assertEqual(len(record["feedback_events"]),1)
        self.assertEqual([a["status"] for a in record["feedback_acks"]],["displayed","started","completed"])
        self.assertEqual(record["feedback_events"][0]["rep_id"],e.rep_id)
        self.assertEqual(b.offers(),[])

    def test_expired_offer_cannot_be_claimed(self):
        b,clock,e,ctx=self.actual_request()
        clock.advance_ms(e.ttl_ms)
        with self.assertRaises(ValueError): b.claim(e.feedback_id,"tab",ctx.context_rev)
        b.drain()
        self.assertEqual([a["status"] for a in self.store.record(ctx.session_id)["feedback_acks"]],["cancelled","cancelled"])

    def test_boundary_cancels_started_and_unshown_channels(self):
        b,clock,e,ctx=self.actual_request()
        b.claim(e.feedback_id,"tab",ctx.context_rev)
        b.receive(e.feedback_id,"tab","voice","started",None)
        b.cancel("SWITCH_SET")
        self.assertEqual(b.active_ids(),[])
        with self.assertRaises(ValueError): b.receive(e.feedback_id,"tab","voice","completed",None)
        self.assertEqual([a["status"] for a in self.store.record(ctx.session_id)["feedback_acks"]],["started","cancelled","cancelled"])

    def test_safe_config_does_not_generate_feedback(self):
        b,clock,e,ctx=self.actual_request(CoachingConfig())
        self.assertIsNone(e)
        self.assertEqual(b.offers(),[])

    def test_offline_c_request_is_text_only(self):
        b,clock,e,ctx=self.actual_request(live=False)
        self.assertIsNotNone(e)
        self.assertEqual(e.channels,("text",))
        b.claim(e.feedback_id,"tab",ctx.context_rev)
        b.receive(e.feedback_id,"tab","text","displayed",None)
        b.drain()

    def test_started_delivery_expires_without_completed_receipt(self):
        b,clock,e,ctx=self.actual_request()
        b.claim(e.feedback_id,"tab",ctx.context_rev)
        b.receive(e.feedback_id,"tab","voice","started",None)
        clock.advance_ms(15000)
        b.drain()
        acks=self.store.record(ctx.session_id)["feedback_acks"]
        self.assertEqual([a["status"] for a in acks if a["channel"]=="voice"],["started","cancelled"])
        self.assertEqual(acks[-1]["reason_code"],"DELIVERY_TIMEOUT")

if __name__=="__main__": unittest.main()
