# 徒手深蹲 · 参考动作比较报告

本报告比较同机位投影骨架。自动阶段需复核，百分制参数仍待老师确认。

- 用户采用自动分段，第 1 次。参考采用自动分段，第 1 次。
- 测量侧为 `left`，动作 `bodyweight_squat`，版本 `bodyweight_squat_excel_v1`。

## 连续动作逐次结果

共检出 2 个用户候选周期。下方详细报告对应首个周期，整段不计算平均分。其余周期的完整结果在 JSON 的 `series.additional_reports` 中。

| 次数 | 用户原始帧 | 起止秒数 | 状态 | 工程试算 | 优先回看 |
|---|---|---|---|---|---|
| 1 | 0–58 | 0.000–2.320 | compared | 75.747 | 优先回看 · 目标深度 · 近侧左膝角。用户第 26 帧与参考第 25 帧相差 +50.929 degree（用户减参考）。膝角大于参考；底部时提示与该版深度有差异。 |
| 2 | 59–119 | 2.360–4.760 | compared | 100.000 | 可见指标在当前示例容差内接近参考；仍需确认参考版本及未观测细节。 |


## 本次比较

- 处理状态 `compared`，评分状态 `provisional_opt_in`。
- 对外显示分 **75.747**，完整证据的工程试算分 75.747。
- 局部诊断分 75.747。缺少核心证据时总分留空。

本次属于70–80（工程示例档），按权重合计扣 24.253 分。99、98、97 分分别代表累计扣 1、2、3 分。不同阶段可能有相同扣分，请按下表回看。所有指标在容差内可得 100 分。

## 给使用者的提示

- 优先回看 · 目标深度 · 近侧左膝角。用户第 26 帧与参考第 25 帧相差 +50.929 degree（用户减参考）。膝角大于参考；底部时提示与该版深度有差异。
- 优先回看 · 目标深度 · 近侧左髋角。用户第 26 帧与参考第 25 帧相差 +43.963 degree（用户减参考）。髋角大于参考；核对髋是否达到同版目标。
- 优先回看 · 目标深度 · 髋膝高度差。用户第 26 帧与参考第 25 帧相差 +0.417 torso_length（用户减参考）。髋相对膝更高；底部可能未到本版目标。
- 优先回看 · 屈髋屈膝下降 · 近侧左膝角。用户第 23 帧与参考第 22 帧相差 +42.326 degree（用户减参考）。膝角大于参考；底部时提示与该版深度有差异。
- 优先回看 · 伸髋伸膝起身 · 近侧左膝角。用户第 35 帧与参考第 36 帧相差 +42.326 degree（用户减参考）。膝角大于参考；底部时提示与该版深度有差异。

## 阶段与原始帧范围

| 阶段 | 用户帧 | 参考帧 | 用户 / 参考时长（毫秒） | 阶段诊断分 |
|---|---|---|---|---|
| 稳定站立 | 0–12 | 0–10 | 480 / 400 | 99.926 |
| 屈髋屈膝下降 | 13–23 | 11–22 | 400 / 440 | 81.959 |
| 目标深度 | 24–34 | 23–35 | 400 / 480 | 15.000 |
| 伸髋伸膝起身 | 35–45 | 36–47 | 400 / 440 | 81.959 |
| 站稳结束 | 46–58 | 48–59 | 480 / 440 | 99.891 |

## 分项与扣分贡献

| 可观测指标 | 区域 | 分项分 | 相对权重 | 对总分的扣分贡献 | 状态 |
|---|---|---|---|---|---|
| 近侧左膝角 | left_shin | 71.235 | 0.400 | 11.506 | complete |
| 近侧左髋角 | left_thigh | 72.049 | 0.250 | 6.988 | complete |
| 髋膝高度差 | left_thigh | 71.204 | 0.200 | 5.759 | complete |
| 脚跟相对前足高度 | left_foot | 100.000 | 0.150 | 0.000 | complete |

```text
100 * clip(1 - max(0, abs(user-reference)-tolerance)/(bad_delta-tolerance), 0, 1)
```

同阶段 DTW 配帧后，先在阶段内平均，再按每项适用阶段平均，最后用指标权重归一化。时序指标在配帧前计算，时序定位帧用于回看整段。

## 阶段差异与原视频定位

差值按用户减参考计算，按对总分的扣分贡献排序。

| 阶段 | 部位 / 指标 | 差异均值 | 最大绝对差异 | 用户帧 / 秒 | 参考帧 / 秒 | 本阶段此项扣分 | 提示 |
|---|---|---|---|---|---|---|---|
| 目标深度 | left_shin / 近侧左膝角 | 49.017 degree | 50.929 | 26 / 1.040s | 25 / 1.000s | 8.000 | 膝角大于参考；底部时提示与该版深度有差异。 |
| 目标深度 | left_thigh / 近侧左髋角 | 42.432 degree | 43.963 | 26 / 1.040s | 25 / 1.000s | 5.000 | 髋角大于参考；核对髋是否达到同版目标。 |
| 目标深度 | left_thigh / 髋膝高度差 | 0.395 torso_length | 0.417 | 26 / 1.040s | 25 / 1.000s | 4.000 | 髋相对膝更高；底部可能未到本版目标。 |
| 屈髋屈膝下降 | left_shin / 近侧左膝角 | 8.332 degree | 42.326 | 23 / 0.920s | 22 / 0.880s | 1.753 | 膝角大于参考；底部时提示与该版深度有差异。 |
| 伸髋伸膝起身 | left_shin / 近侧左膝角 | 8.332 degree | 42.326 | 35 / 1.400s | 36 / 1.440s | 1.753 | 膝角大于参考；底部时提示与该版深度有差异。 |
| 屈髋屈膝下降 | left_thigh / 近侧左髋角 | 7.395 degree | 37.343 | 23 / 0.920s | 22 / 0.880s | 0.994 | 髋角大于参考；核对髋是否达到同版目标。 |
| 伸髋伸膝起身 | left_thigh / 近侧左髋角 | 7.395 degree | 37.343 | 35 / 1.400s | 36 / 1.440s | 0.994 | 髋角大于参考；核对髋是否达到同版目标。 |
| 屈髋屈膝下降 | left_thigh / 髋膝高度差 | 0.058 torso_length | 0.307 | 23 / 0.920s | 22 / 0.880s | 0.861 | 髋相对膝更高；底部可能未到本版目标。 |
| 伸髋伸膝起身 | left_thigh / 髋膝高度差 | 0.058 torso_length | 0.307 | 35 / 1.400s | 36 / 1.440s | 0.861 | 髋相对膝更高；底部可能未到本版目标。 |
| 站稳结束 | left_thigh / 髋膝高度差 | -0.005 torso_length | 0.036 | 46 / 1.840s | 48 / 1.920s | 0.022 | 髋相对膝更低；结合所选幅度判断，不奖励无限加深。 |
| 稳定站立 | left_thigh / 髋膝高度差 | -0.001 torso_length | 0.036 | 12 / 0.480s | 10 / 0.400s | 0.015 | 髋相对膝更低；结合所选幅度判断，不奖励无限加深。 |

## 专项观察（不重复扣分）

时差、速度等数据需结合整段回看。

| 阶段 | 专项 | 用户值 | 参考值 | 差值 | 单位 | 用户帧 / 秒 | 参考帧 / 秒 | 解读或缺测原因 |
|---|---|---|---|---|---|---|---|---|
| 目标深度 | 起始到最低阶段的膝角变化 | -65.636 | -116.565 | 50.929 | degree | 25 / 1.000s | 25 / 1.000s | 膝角变化越负代表该投影下屈膝幅度越大，请核对同一练法。 |
| 屈髋屈膝下降 | 下蹲时脚跟相对前足高度波动 | 0.000 | 0.000 | 0.000 | torso_length | 13 / 0.520s | 11 / 0.440s | 回看脚跟与前足的相对变化，支撑状态需要地面证据。 |

## 区域形状解释（不计入默认总分）

| 阶段 | 骨架代理区域 | 均值 IoU | 有效配帧 / 全部配帧 |
|---|---|---|---|
| 稳定站立 | left_shin | 0.933 | 13 / 13 |
| 稳定站立 | left_thigh | 0.952 | 13 / 13 |
| 稳定站立 | left_foot | 0.915 | 13 / 13 |
| 屈髋屈膝下降 | left_shin | 0.611 | 16 / 16 |
| 屈髋屈膝下降 | left_thigh | 0.632 | 16 / 16 |
| 屈髋屈膝下降 | left_foot | 0.515 | 16 / 16 |
| 目标深度 | left_shin | 0.002 | 13 / 13 |
| 目标深度 | left_thigh | 0.058 | 13 / 13 |
| 目标深度 | left_foot | 0.000 | 13 / 13 |
| 伸髋伸膝起身 | left_shin | 0.611 | 16 / 16 |
| 伸髋伸膝起身 | left_thigh | 0.632 | 16 / 16 |
| 伸髋伸膝起身 | left_foot | 0.515 | 16 / 16 |
| 站稳结束 | left_shin | 0.928 | 13 / 13 |
| 站稳结束 | left_thigh | 0.949 | 13 / 13 |
| 站稳结束 | left_foot | 0.910 | 13 / 13 |

## 尚未实现或本视频无法确认的检查

- **front_knee_tracking** 检测正面膝部相对脚尖的内移及左右失衡。。需要 固定正面/斜前补拍，双膝/踝/前足方向、可信二维投影和人工标签；侧面无法判断内扣。。入口 `src/movesight/handoff/actions/bodyweight_squat.py`。
- **ground_contact** 确认脚跟真正离地与足底支撑。。需要 地面线、鞋/足轮廓、脚跟点及必要的压力证据；抬跟代理不是接触测量。。入口 `src/movesight/handoff/actions/bodyweight_squat.py`。
- **depth_target** 将本版深度与教师审核的可接受范围关联。。需要 教师审核参考视频、标注目标幅度/版本；不自行设医学安全深度。。入口 `src/movesight/handoff/actions/bodyweight_squat.py`。

## 适用范围

- 百分制、容差、权重和档位均为待老师确认的工程示例；相似度不是正确率或安全概率。
- 仅比较同动作、同变式、同机位和同朝向；输入的阶段边界和参考动作正确性需人工审核。
- 投影骨架不能直接确认握法、负重、器械接触、肌肉发力、肩胛或脊柱细节。
- 区域 IoU 来自固定宽度骨架代理区域，不是真实人体面积，不参与默认总分。
- 只在同一阶段内配帧，每阶段最多 160 个采样帧，瞬时细节须回看原视频。
- 每份分项结果对应一个周期或保持时段，自动阶段边界需要复核。

## 证据完整性

```json
{
  "complete_metric_phase_pairs": 20,
  "expected_metric_phase_pairs": 20,
  "observed_metric_phase_pairs": 20,
  "complete_fraction": 1.0,
  "all_core_evidence_complete": true,
  "required_fraction_for_full_score": 1.0,
  "metric_weight_total": 1.0,
  "metric_weight_observed": 1.0
}
```


## 复算来源

```json
{
  "engine": "movesight.handoff",
  "engine_version": "1.1.0",
  "action_config_sha256": "c89a91ffdf35937d895d2e9822cca0216e850399f0484bea7bae8d583ca6a51d",
  "user_trace_sha256": "06945a9d0ad31893593e6e828297f54f959346fc5bbe8f2bf48d751606502b4f",
  "reference_trace_sha256": "bb0e6acc864085e230feb46ac21d950e317fc28f6add8bd1c6b0f3b0a57767f8",
  "user_source": {
    "kind": "synthetic",
    "description": "Two cycles, first reduced then full, generated with fixtures42."
  },
  "reference_source": {
    "kind": "synthetic",
    "generator": "movesight.handoff.fixtures42.make_trace",
    "deviation": false,
    "description": "Analytic test poses only, no human performance labels."
  },
  "reference_approval": "synthetic_test_only_not_teacher_approved",
  "calibration_status": "pending_teacher_confirmation",
  "phase_source": {
    "user": "automatic",
    "reference": "automatic"
  },
  "measured_landmarks": [
    11,
    23,
    25,
    27,
    29,
    31
  ],
  "anatomical_side": "left",
  "projection": "aspect_corrected_2d_no_camera_rotation_or_mirroring",
  "normalization_sources": {
    "user": {
      "bilateral_midpoints": 59
    },
    "reference": {
      "bilateral_midpoints": 60
    }
  },
  "visibility_threshold": 0.5,
  "required_coverage_for_total": 1.0,
  "max_dtw_samples_per_phase": 160,
  "score_interpretation": "projected_skeleton_similarity_to_selected_reference_not_accuracy_or_safety_probability",
  "user_camera": {
    "view": "side",
    "facing": "left",
    "visible_side": "left"
  },
  "reference_camera": {
    "view": "side",
    "facing": "left",
    "visible_side": "left"
  },
  "base_config_sha256": "c89a91ffdf35937d895d2e9822cca0216e850399f0484bea7bae8d583ca6a51d",
  "right_side_mapping": false,
  "action_hook_status": "invoked",
  "extension_score_weight": 0,
  "input_sha256": {
    "user": "a2a42cca107e314694992e7dd025e47fd526aeeea7e8b9ca4551271ee1e77653",
    "reference": "efe079ef8f52468d6d5fd73a5d8056173fe91eee3d21de707c731aa5ca21b75c"
  },
  "trace_hash_scope": "selected_window_for_auto_full_trace_for_manual",
  "user_stages": {
    "action_id": "bodyweight_squat",
    "variant_id": "bodyweight_squat_excel_v1",
    "mode": "auto",
    "detector_version": "pose33-cycle-1.0",
    "parameter_version": "provisional-2026-12",
    "calibration_status": "pending_teacher_confirmation",
    "family": "excursion",
    "signal": [
      "knee"
    ],
    "frame_count": 120,
    "valid_frames": 120,
    "status": "detected",
    "reason_codes": [],
    "cycle_count": 2,
    "signal_units": [
      "degree"
    ],
    "parameters": {
      "min_excursion": 20,
      "signal_direction": -1,
      "max_gap_ms": 200,
      "median_window_frames": 3
    },
    "selected": {
      "index": 1,
      "phases": [
        {
          "id": "stand",
          "start_frame": 0,
          "end_frame": 12,
          "start_t_ms": 0,
          "end_t_ms": 480
        },
        {
          "id": "descend",
          "start_frame": 13,
          "end_frame": 23,
          "start_t_ms": 520,
          "end_t_ms": 920
        },
        {
          "id": "bottom",
          "start_frame": 24,
          "end_frame": 34,
          "start_t_ms": 960,
          "end_t_ms": 1360
        },
        {
          "id": "ascend",
          "start_frame": 35,
          "end_frame": 45,
          "start_t_ms": 1400,
          "end_t_ms": 1800
        },
        {
          "id": "finish",
          "start_frame": 46,
          "end_frame": 58,
          "start_t_ms": 1840,
          "end_t_ms": 2320
        }
      ],
      "evidence": {
        "excursion": 65.635581,
        "peak_t_ms": 1000,
        "channel_peak_t_ms": [
          1000
        ],
        "channel_changes": [
          56.190261
        ],
        "peak_frame": 25,
        "channel_peak_frames": [
          25
        ]
      },
      "start_frame": 0,
      "end_frame": 58,
      "start_t_ms": 0,
      "end_t_ms": 2320
    },
    "source": "automatic"
  },
  "reference_stages": {
    "action_id": "bodyweight_squat",
    "variant_id": "bodyweight_squat_excel_v1",
    "mode": "auto",
    "detector_version": "pose33-cycle-1.0",
    "parameter_version": "provisional-2026-12",
    "calibration_status": "pending_teacher_confirmation",
    "family": "excursion",
    "signal": [
      "knee"
    ],
    "frame_count": 60,
    "valid_frames": 60,
    "status": "detected",
    "reason_codes": [],
    "cycle_count": 1,
    "signal_units": [
      "degree"
    ],
    "parameters": {
      "min_excursion": 20,
      "signal_direction": -1,
      "max_gap_ms": 200,
      "median_window_frames": 3
    },
    "selected": {
      "index": 1,
      "phases": [
        {
          "id": "stand",
          "start_frame": 0,
          "end_frame": 10,
          "start_t_ms": 0,
          "end_t_ms": 400
        },
        {
          "id": "descend",
          "start_frame": 11,
          "end_frame": 22,
          "start_t_ms": 440,
          "end_t_ms": 880
        },
        {
          "id": "bottom",
          "start_frame": 23,
          "end_frame": 35,
          "start_t_ms": 920,
          "end_t_ms": 1400
        },
        {
          "id": "ascend",
          "start_frame": 36,
          "end_frame": 47,
          "start_t_ms": 1440,
          "end_t_ms": 1880
        },
        {
          "id": "finish",
          "start_frame": 48,
          "end_frame": 59,
          "start_t_ms": 1920,
          "end_t_ms": 2360
        }
      ],
      "evidence": {
        "excursion": 116.565051,
        "peak_t_ms": 1000,
        "channel_peak_t_ms": [
          1000
        ],
        "channel_changes": [
          111.012166
        ],
        "peak_frame": 25,
        "channel_peak_frames": [
          25
        ]
      },
      "start_frame": 0,
      "end_frame": 59,
      "start_t_ms": 0,
      "end_t_ms": 2360
    },
    "source": "automatic"
  }
}
```
