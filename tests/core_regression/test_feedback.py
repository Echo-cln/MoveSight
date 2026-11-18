"""Feedback lifecycle tests with synthetic events and a fake clock only."""
import unittest
from dataclasses import replace

from movesight.coaching._core.contracts.reference import CheckResult, EventMeta, FeedbackAck, QualityEvent, SetContext
from movesight.coaching._core.config import FeedbackSettings
from movesight.coaching._core.errors import ContractError
from movesight.coaching._core.feedback import FeedbackPolicy
from movesight.coaching._core.runtime import FakeClock, SequentialIds


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.ids = SequentialIds("feedback-test")
        self.context = SetContext("session", "set", 1, "squat", "manual",
                                  "squat_side_demo_v1", ("squat_depth",), "demo", "live")
        self.policy = self.make_policy(text_enabled=False, voice_enabled=True)

    def make_policy(self, **kwargs):
        policy = FeedbackPolicy(FeedbackSettings(**kwargs), self.clock, self.ids)
        policy.reset(self.context)
        return policy

    def quality(self, *, check="squat_depth", verdict="fail", overall="fail", stage="final"):
        checks = [CheckResult(check, verdict, "LOW_VISIBILITY" if verdict == "unknown" else "TEST_ERROR" if verdict=="fail" else None,
                              100, 1000, None, "medium" if verdict == "fail" else None, ())]
        if stage == "final":
            checks.extend(CheckResult(name, "unknown", "LOW_VISIBILITY", 100, 1000, None, None, ())
                          for name in self.context.required_check_ids if name != check)
        return QualityEvent(
            EventMeta("1.0.1", self.ids.new("event"), self.context.session_id,
                      self.context.set_id, self.context.context_rev, 1000,
                      self.clock.now_ns(), "coaching"),
            "rep", self.context.assessment_profile_id, stage, 1, overall,
            tuple(checks), config_hash=self.context.config_hash, coaching_config_hash="test-c-config",
        )

    def propose(self, policy=None, **kwargs):
        return (policy or self.policy).propose(self.quality(**kwargs), self.context)

    def ack(self, request, status, *, channel="voice", reason=None, delivered=None):
        return FeedbackAck(
            EventMeta("1.0.1", self.ids.new("ack"), request.meta.session_id,
                      request.meta.set_id, request.meta.context_rev, 1000,
                      self.clock.now_ns(), "application"),
            request.feedback_id, channel, status, reason,
            self.clock.now_ns() if delivered is None else delivered,
        )

    def test_request_reserves_before_actual_playback(self):
        first, = self.propose()
        self.assertEqual(first.channels, ("voice",))
        self.assertEqual(self.propose(), ())

    def test_directional_trunk_cue_respects_reason_and_abstention(self):
        self.context = replace(self.context,exercise_id="pushup",assessment_profile_id="pushup_side_v1",
                               required_check_ids=("pushup_range","pushup_trunk_control"))
        for reason,template in (("EXPERIMENTAL_PROJECTED_PELVIS_DROP","pushup_pelvis_drop_v1"),
                                ("EXPERIMENTAL_PROJECTION_DEVIATION","pushup_alignment_v1")):
            policy = self.make_policy(text_enabled=True,voice_enabled=False)
            q = self.quality(check="pushup_trunk_control")
            q = replace(q,checks=(replace(q.checks[0],reason_code=reason),*q.checks[1:]))
            event, = policy.propose(q,self.context)
            self.assertEqual(event.template_id,template)
            self.assertEqual(policy.propose(q,self.context),())
        policy = self.make_policy(text_enabled=True,voice_enabled=False)
        self.assertEqual(policy.propose(self.quality(check="pushup_trunk_control",verdict="unknown",
                                                    overall="unknown"),self.context),())

    def test_voice_reservation_and_cooldown_apply_across_different_errors(self):
        self.context=replace(self.context,exercise_id="pushup",assessment_profile_id="pushup_side_v1",
                             required_check_ids=("pushup_range","pushup_trunk_control"))
        policy=self.make_policy(text_enabled=False,voice_enabled=True)
        first,=policy.propose(self.quality(check="pushup_range"),self.context)
        self.assertEqual(policy.propose(self.quality(check="pushup_trunk_control"),self.context),())
        self.clock.advance_ms(100)
        policy.on_ack(self.ack(first,"started"))
        self.clock.advance_ms(100)
        policy.on_ack(self.ack(first,"completed"))
        self.assertEqual(policy.propose(self.quality(check="pushup_trunk_control"),self.context),())
        self.clock.advance_ms(6000)
        self.assertEqual(len(policy.propose(self.quality(check="pushup_trunk_control"),self.context)),1)

    def test_cooldown_starts_on_started_and_retransmission_does_not_extend(self):
        request, = self.propose()
        self.clock.advance_ms(1000)
        started = self.ack(request, "started")
        self.policy.on_ack(started)
        self.clock.advance_ms(100)
        self.policy.on_ack(self.ack(request, "completed"))
        self.clock.advance_ms(900)
        self.policy.on_ack(started)  # Same event ID, same payload.
        self.policy.on_ack(replace(started, meta=replace(
            started.meta, event_id=self.ids.new("ack"), emitted_mono_ns=self.clock.now_ns())))
        self.clock.advance_ms(4900)
        self.assertEqual(self.propose(), ())  # 6.9 s; start was at 1.0 s.
        self.clock.advance_ms(100)
        self.assertEqual(len(self.propose()), 1)

    def test_successful_text_terminal_releases_reservation(self):
        policy = self.make_policy(text_enabled=True, voice_enabled=False)
        request, = self.propose(policy)
        policy.on_ack(self.ack(request, "displayed", channel="text"))
        self.assertEqual(self.propose(policy), ())
        self.clock.advance_ms(1500)
        self.assertEqual(len(self.propose(policy)), 1)

    def test_text_once_per_rep_needs_display_and_keeps_voice_independent(self):
        policy = self.make_policy(text_once_per_rep=True, text_enabled=True, voice_enabled=True)
        first, = self.propose(policy)
        policy.on_ack(self.ack(first, "failed", channel="text", reason="DISPLAY_FAILED"))
        self.clock.advance_ms(1000)
        retry, = self.propose(policy)
        self.assertEqual(retry.channels, ("text",))
        policy.on_ack(self.ack(retry, "displayed", channel="text"))
        policy.on_ack(self.ack(first, "failed", channel="voice", reason="TTS_FAILED"))
        self.clock.advance_ms(1510)
        voice, = self.propose(policy)
        self.assertEqual(voice.channels, ("voice",))
        following = replace(self.quality(), rep_id="next-rep")
        next_event, = policy.propose(following, self.context)
        self.assertEqual(next_event.channels, ("text",))

    def test_displayed_trunk_template_can_change_with_evidence(self):
        self.context = replace(self.context, exercise_id="pushup", assessment_profile_id="pushup_side_v1",
                               required_check_ids=("pushup_range", "pushup_trunk_control"))
        policy = self.make_policy(text_once_per_rep=True)
        q = self.quality(check="pushup_trunk_control", stage="provisional", overall="unknown")
        first, = policy.propose(q, self.context)
        policy.on_ack(self.ack(first, "displayed", channel="text"))
        self.clock.advance_ms(1600)
        final = self.quality(check="pushup_trunk_control")
        self.assertEqual(policy.propose(final, self.context), ())
        q = self.quality(check="pushup_trunk_control")
        changed = replace(q, checks=(replace(q.checks[0], reason_code="EXPERIMENTAL_PROJECTED_PELVIS_DROP"), *q.checks[1:]))
        specific, = policy.propose(changed, self.context)
        self.assertNotEqual(specific.template_id, first.template_id)

    def test_channel_reservations_are_independent(self):
        policy = self.make_policy(text_enabled=True, voice_enabled=True)
        request, = self.propose(policy)
        policy.on_ack(self.ack(request, "displayed", channel="text"))
        self.clock.advance_ms(1500)
        text_only, = self.propose(policy)
        self.assertEqual(text_only.channels, ("text",))

    def test_ttl_without_receipt_expires_then_retries_after_backoff(self):
        self.propose()
        self.clock.advance_ms(2500)
        self.policy.expire()
        self.assertEqual(self.propose(), ())
        self.clock.advance_ms(1000)
        self.assertEqual(len(self.propose()), 1)

    def test_started_request_uses_delivery_timeout_instead_of_queue_ttl(self):
        request, = self.propose()
        self.policy.on_ack(self.ack(request, "started"))
        self.clock.advance_ms(7000)
        self.assertEqual(self.propose(), ())  # Cooldown ended; still awaiting completion.
        self.clock.advance_ms(8000)
        self.policy.expire()
        self.clock.advance_ms(1000)
        self.assertEqual(len(self.propose()), 1)

    def test_failure_releases_with_backoff(self):
        request, = self.propose()
        self.policy.on_ack(self.ack(request, "failed", reason="TTS_FAILED"))
        self.assertEqual(self.propose(), ())
        self.clock.advance_ms(1000)
        self.assertEqual(len(self.propose()), 1)

    def test_cancel_after_started_does_not_remove_cooldown(self):
        request, = self.propose()
        self.policy.on_ack(self.ack(request, "started"))
        self.clock.advance_ms(100)
        self.policy.on_ack(self.ack(request, "cancelled", reason="USER_CANCELLED"))
        self.clock.advance_ms(1000)
        self.assertEqual(self.propose(), ())
        self.clock.advance_ms(4900)
        self.assertEqual(len(self.propose()), 1)

    def test_late_old_context_ack_does_not_suppress_new_context(self):
        old, = self.propose()
        self.context = replace(self.context, context_rev=2)
        self.policy.reset(self.context)
        self.clock.advance_ms(10)
        self.policy.on_ack(self.ack(old, "started"))
        self.assertEqual(len(self.propose()), 1)

    def test_offline_never_requests_voice(self):
        self.context = replace(self.context, mode="offline")
        policy = self.make_policy(text_enabled=True, voice_enabled=True)
        request, = self.propose(policy)
        self.assertEqual(request.channels, ("text",))

    def test_unknown_pass_and_not_scored_do_not_emit_correction(self):
        for verdict, overall in (("unknown", "unknown"), ("pass", "pass"), ("fail", "not_scored")):
            self.assertEqual(self.propose(verdict=verdict, overall=overall), ())

    def test_only_trunk_check_can_speak_from_provisional_failure(self):
        self.assertEqual(self.propose(stage="provisional", overall="unknown"), ())
        self.context = replace(self.context, set_id="pushup-set", exercise_id="pushup",
                               assessment_profile_id="pushup_side_v1",
                               required_check_ids=("pushup_range", "pushup_trunk_control"))
        self.policy.reset(self.context)
        self.assertEqual(len(self.propose(check="pushup_trunk_control",
                                         stage="provisional", overall="unknown")), 1)

    def test_quality_replay_is_not_a_new_request(self):
        quality = self.quality()
        request, = self.policy.propose(quality, self.context)
        self.policy.on_ack(self.ack(request, "started"))
        self.policy.on_ack(self.ack(request, "completed"))
        self.clock.advance_ms(10000)
        self.assertEqual(self.policy.propose(quality, self.context), ())
        with self.assertRaises(ContractError):
            self.policy.propose(replace(quality, overall="pass"), self.context)

    def test_invalid_ack_does_not_release_or_start_reservation(self):
        request, = self.propose()
        invalids = [self.ack(request, "completed"),
                    self.ack(request, "displayed", channel="text"),
                    self.ack(request, "failed"),
                    replace(self.ack(request, "started"), delivered_mono_ns=1),
                    replace(self.ack(request, "started"), meta=replace(request.meta,
                            event_id=self.ids.new("ack"), producer="application", set_id="wrong"))]
        for invalid in invalids:
            with self.assertRaises(ContractError):
                self.policy.on_ack(invalid)
        self.assertEqual(self.propose(), ())
        self.policy.on_ack(self.ack(request, "started"))
        self.policy.on_ack(self.ack(request, "completed"))

    def test_conflicting_ack_id_rejected_before_mutating_state(self):
        request, = self.propose()
        started = self.ack(request, "started")
        self.policy.on_ack(started)
        with self.assertRaises(ContractError):
            self.policy.on_ack(replace(started, status="failed", reason_code="TTS_FAILED"))
        self.clock.advance_ms(100)
        self.policy.on_ack(self.ack(request, "completed"))

    def test_expired_execution_is_rejected(self):
        request, = self.propose()
        self.clock.advance_ms(2500)
        with self.assertRaises(ContractError):
            self.policy.on_ack(self.ack(request, "started"))

    def test_terminal_ack_cannot_be_followed_by_started(self):
        request, = self.propose()
        self.policy.on_ack(self.ack(request, "failed", reason="TTS_FAILED"))
        with self.assertRaises(ContractError):
            self.policy.on_ack(self.ack(request, "started"))

    def test_history_limit_never_evicts_reserved_request(self):
        self.context = replace(self.context, set_id="pushup-set", exercise_id="pushup",
                               assessment_profile_id="pushup_side_v1",
                               required_check_ids=("pushup_range", "pushup_trunk_control"))
        policy = self.make_policy(text_enabled=True, voice_enabled=False, max_history=1)
        request, = self.propose(policy, check="pushup_range")
        self.assertEqual(self.propose(policy, check="pushup_trunk_control"), ())
        policy.on_ack(self.ack(request, "failed", channel="text", reason="DISPLAY_FAILED"))
        self.assertEqual(len(self.propose(policy, check="pushup_trunk_control")), 1)

    def test_voice_failure_backoff_also_blocks_different_errors(self):
        self.context=replace(self.context,exercise_id="pushup",assessment_profile_id="pushup_side_v1",
                             required_check_ids=("pushup_range","pushup_trunk_control"))
        policy=self.make_policy(text_enabled=False,voice_enabled=True)
        request,=self.propose(policy,check="pushup_range")
        policy.on_ack(self.ack(request,"failed",reason="TTS_FAILED"))
        self.assertEqual(self.propose(policy,check="pushup_trunk_control"),())
        self.clock.advance_ms(1000)
        self.assertEqual(len(self.propose(policy,check="pushup_trunk_control")),1)

    def test_check_outside_profile_is_rejected(self):
        with self.assertRaises(ContractError):
            self.propose(check="pushup_trunk_control", stage="provisional", overall="unknown")


if __name__ == "__main__":
    unittest.main()
