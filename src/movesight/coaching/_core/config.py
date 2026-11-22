"""Versioned C-only settings. Numerical thresholds below are development examples.

The safe default abstains from experimental judgments. A config hash records
parameters; it is not evidence that those parameters have been validated.
"""
import hashlib
import json
import math
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


from movesight.coaching._core.contracts.checks import PROFILES
from movesight.coaching.version import VERSION

DEFAULT_KNEE_FAIL_FRACTION = 0.825


@dataclass(frozen=True, slots=True)
class KneeSpacingReference:
    session_id: str
    set_id: str
    context_rev: int
    width: int
    height: int
    first_end_frame: int
    second_end_frame: int
    first_spacing: float
    second_spacing: float
    fail_fraction: float = DEFAULT_KNEE_FAIL_FRACTION

    def __post_init__(self):
        if not all(isinstance(v, str) and v.strip() for v in (self.session_id, self.set_id)):
            raise ValueError("Knee references need a session and set identity")
        if type(self.context_rev) is not int or self.context_rev < 0:
            raise ValueError("Invalid knee reference context revision")
        for name in ("width", "height"):
            _positive_int(getattr(self, name), name)
        if (type(self.first_end_frame) is not int or type(self.second_end_frame) is not int
                or not 0 <= self.first_end_frame < self.second_end_frame):
            raise ValueError("Provide two chronologically distinct confirmed repetitions")
        for value in (self.first_spacing, self.second_spacing):
            if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
                raise ValueError("Reference spacing must be positive and finite")
        if type(self.fail_fraction) not in (float, int) or not 0 < self.fail_fraction < 0.90:
            raise ValueError("The narrowing fraction must be positive and below the pass band")


@dataclass(frozen=True, slots=True)
class RuleSettings:
    experimental_rules_enabled: bool = False
    min_visibility: float = 0.6
    min_presence: float = 0.5
    min_view_confidence: float = 0.6
    min_valid_samples: int = 3
    min_valid_coverage: float = 0.75
    max_gap_ms: int = 300
    stable_window_ms: int = 100
    squat_depth_pass_max_deg: float = 115.0
    squat_depth_fail_min_deg: float = 130.0
    squat_depth_mode: str = "knee_angle"
    squat_depth_reference_ratio: float | None = None
    squat_depth_reference_id: str | None = None
    squat_depth_reference_view: str | None = None
    squat_depth_reference_aspect_ratio: float | None = None
    squat_depth_deficit_pass_max: float = 0.1
    squat_depth_deficit_fail_min: float = 0.4
    pushup_range_pass_max_deg: float = 100.0
    pushup_range_fail_min_deg: float = 120.0
    pushup_trunk_pass_min_deg: float = 165.0
    pushup_trunk_fail_max_deg: float = 150.0
    squat_torso_pass_max_deg: float = 25.0
    squat_torso_fail_min_deg: float = 40.0
    baseline_max_spread_deg: float = 5.0
    squat_knee_pass_max_ratio: float = 0.08
    squat_knee_fail_min_ratio: float = 0.18
    squat_knee_conservative_pass: bool = False
    squat_knee_reference: KneeSpacingReference | None = None
    squat_symmetry_pass_max_deg: float = 8.0
    squat_symmetry_fail_min_deg: float = 15.0
    baseline_window_ms: int = 500
    min_reference_length_px: float = 5.0
    min_hip_width_ratio: float = 0.02
    projection_observability_enabled: bool = False
    min_angle_segment_ratio: float = 0.25
    pushup_trunk_max_shoulder_span_ratio: float | None = None
    squat_symmetry_mode: str = "projected_knee_angles"
    pushup_trunk_sag_min_ratio: float | None = None
    pushup_floor_caution_enabled: bool = False
    pushup_range_conflict_travel_ratio: float | None = None
    pushup_range_grouped_supplement: bool = False
    pushup_trunk_grouped_supplement: bool = False
    pushup_trunk_phase_correction: bool = False
    pushup_trunk_chain_agreement: bool = False

    def __post_init__(self) -> None:
        _bool(self.experimental_rules_enabled, "experimental_rules_enabled")
        if isinstance(self.squat_knee_reference, dict):
            try:
                reference = KneeSpacingReference(**self.squat_knee_reference)
            except TypeError as exc:
                raise ValueError("Invalid knee reference fields") from exc
            object.__setattr__(self, "squat_knee_reference", reference)
        if self.squat_knee_reference is not None and not isinstance(self.squat_knee_reference, KneeSpacingReference):
            raise ValueError("Invalid knee reference")
        _bool(self.squat_knee_conservative_pass, "squat_knee_conservative_pass")
        _bool(self.projection_observability_enabled, "projection_observability_enabled")
        _bool(self.pushup_floor_caution_enabled, "pushup_floor_caution_enabled")
        _bool(self.pushup_range_grouped_supplement, "pushup_range_grouped_supplement")
        _bool(self.pushup_trunk_grouped_supplement, "pushup_trunk_grouped_supplement")
        _bool(self.pushup_trunk_phase_correction, "pushup_trunk_phase_correction")
        _bool(self.pushup_trunk_chain_agreement, "pushup_trunk_chain_agreement")
        if self.pushup_trunk_chain_agreement and not self.pushup_trunk_phase_correction:
            raise ValueError("pushup_trunk_chain_agreement requires the floor phase correction")
        if self.pushup_trunk_phase_correction and not self.pushup_trunk_grouped_supplement:
            raise ValueError("pushup_trunk_phase_correction requires the grouped floor trunk rule")
        if self.pushup_trunk_grouped_supplement and self.pushup_trunk_sag_min_ratio is None:
            raise ValueError("pushup_trunk_grouped_supplement requires directional hip observations")
        if self.pushup_range_conflict_travel_ratio is not None:
            _number(self.pushup_range_conflict_travel_ratio, "pushup_range_conflict_travel_ratio", .05, 1.)
        if self.pushup_floor_caution_enabled and self.pushup_trunk_sag_min_ratio is None:
            raise ValueError("pushup_floor_caution_enabled requires a directional trunk threshold")
        if self.squat_symmetry_mode not in ("projected_knee_angles", "bilateral_shortening"):
            raise ValueError("unsupported squat_symmetry_mode")
        _number(self.min_angle_segment_ratio, "min_angle_segment_ratio", .001, 1)
        if self.pushup_trunk_sag_min_ratio is not None:
            _number(self.pushup_trunk_sag_min_ratio, "pushup_trunk_sag_min_ratio", .01, .25)
        if self.pushup_trunk_max_shoulder_span_ratio is not None:
            _number(self.pushup_trunk_max_shoulder_span_ratio, "pushup_trunk_max_shoulder_span_ratio", .01, 10)
        if self.squat_depth_mode not in ("knee_angle", "personal_excursion", "expert_thigh_height"):
            raise ValueError("unsupported squat_depth_mode")
        if self.squat_depth_reference_ratio is not None:
            _number(self.squat_depth_reference_ratio, "squat_depth_reference_ratio", .03, 1)
        if self.squat_depth_reference_id is not None and (
            not isinstance(self.squat_depth_reference_id, str) or not self.squat_depth_reference_id.strip()
        ):
            raise ValueError("squat_depth_reference_id must identify the confirmed calibration source")
        if self.squat_depth_reference_view not in (None, "left_side", "right_side"):
            raise ValueError("personal depth reference needs a side view")
        if self.squat_depth_reference_aspect_ratio is not None:
            _number(self.squat_depth_reference_aspect_ratio, "squat_depth_reference_aspect_ratio", .01, 100)
        for name in ("squat_depth_deficit_pass_max", "squat_depth_deficit_fail_min"):
            _number(getattr(self, name), name, -1, 1)
        if self.squat_depth_deficit_pass_max >= self.squat_depth_deficit_fail_min:
            raise ValueError("personal depth thresholds need an unknown band")
        for name in ("min_visibility", "min_presence", "min_view_confidence",
                     "min_valid_coverage"):
            _number(getattr(self, name), name, 0, 1)
        if self.min_valid_coverage <= 0:
            raise ValueError("min_valid_coverage must be positive")
        for name in ("min_valid_samples", "max_gap_ms", "stable_window_ms"):
            _positive_int(getattr(self, name), name)
        if self.min_valid_samples < 2:
            raise ValueError("min_valid_samples must be at least two")
        for name in ("squat_depth_pass_max_deg", "squat_depth_fail_min_deg",
                     "pushup_range_pass_max_deg", "pushup_range_fail_min_deg",
                     "pushup_trunk_pass_min_deg", "pushup_trunk_fail_max_deg"):
            _number(getattr(self, name), name, 0, 180)
        if not self.squat_depth_pass_max_deg < self.squat_depth_fail_min_deg:
            raise ValueError("squat pass/fail thresholds need an unknown band")
        if not self.pushup_range_pass_max_deg < self.pushup_range_fail_min_deg:
            raise ValueError("pushup range thresholds need an unknown band")
        if not self.pushup_trunk_fail_max_deg < self.pushup_trunk_pass_min_deg:
            raise ValueError("trunk thresholds need an unknown band")
        for prefix in ("squat_torso", "squat_symmetry"):
            low, high = getattr(self, prefix+"_pass_max_deg"), getattr(self, prefix+"_fail_min_deg")
            _number(low, prefix, 0, 180)
            _number(high, prefix, 0, 180)
            if low >= high:
                raise ValueError(prefix+" thresholds need an unknown band")
        _number(self.baseline_max_spread_deg, "baseline_max_spread_deg", 0, 45)
        _number(self.squat_knee_pass_max_ratio, "squat_knee_pass_max_ratio", 0, 2)
        _number(self.squat_knee_fail_min_ratio, "squat_knee_fail_min_ratio", 0, 2)
        if self.squat_knee_pass_max_ratio >= self.squat_knee_fail_min_ratio:
            raise ValueError("knee thresholds need an unknown band")
        _positive_int(self.baseline_window_ms,"baseline_window_ms")
        if self.baseline_window_ms < self.stable_window_ms:
            raise ValueError("baseline window must contain the stability window")
        _number(self.min_reference_length_px,"min_reference_length_px",0.1,100)
        _number(self.min_hip_width_ratio,"min_hip_width_ratio",0.001,0.5)


@dataclass(frozen=True, slots=True)
class FeedbackSettings:
    enabled: bool = True
    text_enabled: bool = True
    voice_enabled: bool = False
    text_cooldown_ms: int = 1500
    voice_cooldown_ms: int = 6000
    retry_backoff_ms: int = 1000
    ttl_ms: int = 2500
    delivery_timeout_ms: int = 15000
    max_history: int = 1024
    text_once_per_rep: bool = False

    def __post_init__(self) -> None:
        for name in ("enabled", "text_enabled", "voice_enabled", "text_once_per_rep"):
            _bool(getattr(self, name), name)
        for name in ("text_cooldown_ms", "voice_cooldown_ms", "retry_backoff_ms",
                     "ttl_ms", "delivery_timeout_ms", "max_history"):
            _positive_int(getattr(self, name), name)


@dataclass(frozen=True, slots=True)
class EngineSettings:
    provisional_interval_ms: int = 200
    max_samples_per_rep: int = 2048
    max_rep_duration_ms: int = 60000
    max_seen_events: int = 20000

    def __post_init__(self) -> None:
        for item in fields(self):
            _positive_int(getattr(self, item.name), item.name)


@dataclass(frozen=True, slots=True)
class CoachingConfig:
    schema_version: str = "1.0.0"
    config_version: str = "c-coaching-"+VERSION
    rules: RuleSettings = field(default_factory=RuleSettings)
    feedback: FeedbackSettings = field(default_factory=FeedbackSettings)
    engine: EngineSettings = field(default_factory=EngineSettings)

    def __post_init__(self) -> None:
        if self.schema_version != "1.0.0":
            raise ValueError("unsupported coaching config schema")
        if not isinstance(self.config_version, str) or not self.config_version:
            raise ValueError("config_version is required")

    def to_dict(self) -> dict:
        data = asdict(self)
        if self.rules.squat_knee_reference is None:
            del data["rules"]["squat_knee_reference"]
        elif self.rules.squat_knee_reference.fail_fraction == DEFAULT_KNEE_FAIL_FRACTION:
            del data["rules"]["squat_knee_reference"]["fail_fraction"]
        if not self.rules.pushup_range_grouped_supplement:
            del data["rules"]["pushup_range_grouped_supplement"]
        if not self.rules.pushup_trunk_grouped_supplement:
            del data["rules"]["pushup_trunk_grouped_supplement"]
        if not self.rules.pushup_trunk_phase_correction:
            del data["rules"]["pushup_trunk_phase_correction"]
        if not self.rules.pushup_trunk_chain_agreement:
            del data["rules"]["pushup_trunk_chain_agreement"]
        # Archived schema-1 configs predate this optional measurement. Preserve
        # their exact wire snapshot and digest when it is not requested.
        if self.rules.pushup_trunk_max_shoulder_span_ratio is None:
            del data["rules"]["pushup_trunk_max_shoulder_span_ratio"]
        if self.rules.squat_symmetry_mode == "projected_knee_angles":
            del data["rules"]["squat_symmetry_mode"]
        if self.rules.pushup_trunk_sag_min_ratio is None:
            del data["rules"]["pushup_trunk_sag_min_ratio"]
        if not self.rules.pushup_floor_caution_enabled:
            del data["rules"]["pushup_floor_caution_enabled"]
        if self.rules.pushup_range_conflict_travel_ratio is None:
            del data["rules"]["pushup_range_conflict_travel_ratio"]
        if not self.feedback.text_once_per_rep:
            del data["feedback"]["text_once_per_rep"]
        return data

    def digest(self) -> str:
        data = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
        return hashlib.sha256(data).hexdigest()


def _bool(value, name: str) -> None:
    if type(value) is not bool:
        raise ValueError(f"{name} must be boolean")


def _positive_int(value, name: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _number(value, name: str, low: float, high: float) -> None:
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not low <= value <= high):
        raise ValueError(f"{name} must be finite in [{low}, {high}]")


def _settings(cls, data):
    if type(data) is not dict:
        raise ValueError(f"{cls.__name__} must be a JSON object")
    unknown = set(data) - {f.name for f in fields(cls)}
    if unknown:
        raise ValueError(f"unknown {cls.__name__} keys: {sorted(unknown)}")
    return cls(**data)


def config_from_dict(data: dict) -> CoachingConfig:
    if type(data) is not dict:
        raise ValueError("config must be a JSON object")
    allowed = {f.name for f in fields(CoachingConfig)}
    if set(data) - allowed:
        raise ValueError(f"unknown config keys: {sorted(set(data)-allowed)}")
    return CoachingConfig(
        schema_version=data.get("schema_version", "1.0.0"),
        config_version=data.get("config_version", "c-coaching-"+VERSION),
        rules=_settings(RuleSettings, data.get("rules", {})),
        feedback=_settings(FeedbackSettings, data.get("feedback", {})),
        engine=_settings(EngineSettings, data.get("engine", {})),
    )


def load_config(path: str | Path) -> CoachingConfig:
    return config_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
