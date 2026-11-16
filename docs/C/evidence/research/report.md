# C 多人姿态研究

两人校准、三人保留测试；使用作者动作边界和固定阶段适配器。结果用于检查代理规则，不能当作整机准确率。

| 条件 | 检查 | 样本 | TP | FP | 已判FN | 覆盖率 | 错误召回（含拒判） |
|---|---|---:|---:|---:|---:|---:|---:|
| baseline_calibration | squat_depth | 24 | 1 | 0 | 0 | 0.833 | 0.250 |
| baseline_calibration | squat_knee_alignment | 24 | 4 | 0 | 0 | 0.667 | 1.000 |
| baseline_test | squat_depth | 36 | 0 | 0 | 4 | 0.944 | 0.000 |
| baseline_test | squat_knee_alignment | 37 | 2 | 0 | 3 | 0.838 | 0.286 |
| calibrated_calibration | squat_depth | 24 | 1 | 0 | 0 | 0.875 | 0.250 |
| calibrated_calibration | squat_knee_alignment | 24 | 4 | 0 | 0 | 1.000 | 1.000 |
| calibrated_test | squat_depth | 36 | 0 | 0 | 4 | 0.944 | 0.000 |
| calibrated_test | squat_knee_alignment | 37 | 2 | 0 | 5 | 0.973 | 0.286 |
| minimal_time_gate_test | squat_depth | 36 | 0 | 0 | 4 | 0.944 | 0.000 |
| minimal_time_gate_test | squat_knee_alignment | 37 | 2 | 0 | 5 | 0.973 | 0.286 |
| no_visibility_gate_test | squat_depth | 36 | 0 | 0 | 4 | 0.944 | 0.000 |
| no_visibility_gate_test | squat_knee_alignment | 37 | 2 | 0 | 5 | 0.973 | 0.286 |
| almost_no_unknown_band_test | squat_depth | 36 | 2 | 0 | 4 | 1.000 | 0.333 |
| almost_no_unknown_band_test | squat_knee_alignment | 37 | 4 | 3 | 3 | 1.000 | 0.571 |

阈值选择先最小化校准集误报，再最大化总体错误召回、覆盖率和拒判带宽度。选择结果在加载保留测试姿态前写入 calibration_lock.json。

每人、视角和检查项细分在各条件 evaluation/metrics.json；全部拒判和错例在 diagnostics.jsonl。
每分钟误报分母为已标注且入选的动作时长；不包含未标注时间，也不等于真实播音误报率。
深蹲躯干控制和对称性随同运行，但缺少匹配真值，没有填入分类性能指标。默认安全配置保持拒判。

来源：[REHAB26](https://zenodo.org/records/23018128)。原始数据不随交付包分发。
