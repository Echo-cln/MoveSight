# 42 个动作的后端入口与验收索引

[动作编号与来源行](../../configs/handoff/action_index.json)覆盖「动作分类」第 2–43 行。选择[对应的复盘 ID](动作映射.md)，点击动作名称进入专项说明，每页都附有可在仓库根目录复现的合成示例、自动分段和标注复核命令。

- [专项指标](专项指标.md) 共 102 项，表中按实际 `CHECKS` 计数。它们提供部位、阶段、帧号、时间与差值，权重均为 0。原扩展项还需外部证据或标定，缺证据时报告保留 `unknown`。
- 26 个默认左侧配置支持两路同为 `visible_side="right"` 的输入。单臂哑铃划船和单脚站姿提踵的右侧版本还需两路都填 `working_side="right"`。两路 `facing` 也须一致。[查看左右映射](../../src/movesight/handoff/sides.py)。
- 42 项均支持自动分段和人工复核。`prototype` 标记 `demo` 演示的 5 个动作，`configured` 标记其余 37 项。两类都需经过实拍检验和教师标定。

|序号|Excel行|分类|动作与方法|稳定ID|主机位|原标签|专项数|配置与专项|
|---:|---:|---|---|---|---|---|---:|---|
|1|2|上肢|[标准俯卧撑](actions/01_standard_push_up.md)|`standard_push_up`|side|prototype|3|[配置](../../configs/handoff/actions/standard_push_up.json) / [Python](../../src/movesight/handoff/actions/standard_push_up.py)|
|2|3|上肢|[哑铃肩推](actions/02_dumbbell_shoulder_press.md)|`dumbbell_shoulder_press`|oblique|configured|4|[配置](../../configs/handoff/actions/dumbbell_shoulder_press.json) / [Python](../../src/movesight/handoff/actions/dumbbell_shoulder_press.py)|
|3|4|上肢|[哑铃侧平举](actions/03_dumbbell_lateral_raise.md)|`dumbbell_lateral_raise`|front|prototype|4|[配置](../../configs/handoff/actions/dumbbell_lateral_raise.json) / [Python](../../src/movesight/handoff/actions/dumbbell_lateral_raise.py)|
|4|5|上肢|[单臂哑铃划船](actions/04_single_arm_dumbbell_row.md)|`single_arm_dumbbell_row`|rear_oblique|configured|2|[配置](../../configs/handoff/actions/single_arm_dumbbell_row.json) / [Python](../../src/movesight/handoff/actions/single_arm_dumbbell_row.py)|
|5|6|上肢|[哑铃弯举](actions/05_dumbbell_curl.md)|`dumbbell_curl`|side|configured|2|[配置](../../configs/handoff/actions/dumbbell_curl.json) / [Python](../../src/movesight/handoff/actions/dumbbell_curl.py)|
|6|7|上肢|[哑铃锤式弯举](actions/06_dumbbell_hammer_curl.md)|`dumbbell_hammer_curl`|oblique|configured|2|[配置](../../configs/handoff/actions/dumbbell_hammer_curl.json) / [Python](../../src/movesight/handoff/actions/dumbbell_hammer_curl.py)|
|7|8|上肢|[哑铃腕屈举](actions/07_dumbbell_wrist_curl.md)|`dumbbell_wrist_curl`|side|configured|2|[配置](../../configs/handoff/actions/dumbbell_wrist_curl.json) / [Python](../../src/movesight/handoff/actions/dumbbell_wrist_curl.py)|
|8|9|上肢|[哑铃腕伸举](actions/08_dumbbell_wrist_extension.md)|`dumbbell_wrist_extension`|side|configured|2|[配置](../../configs/handoff/actions/dumbbell_wrist_extension.json) / [Python](../../src/movesight/handoff/actions/dumbbell_wrist_extension.py)|
|9|10|上肢|[哑铃过头臂屈伸](actions/09_dumbbell_overhead_triceps_extension.md)|`dumbbell_overhead_triceps_extension`|side|configured|2|[配置](../../configs/handoff/actions/dumbbell_overhead_triceps_extension.json) / [Python](../../src/movesight/handoff/actions/dumbbell_overhead_triceps_extension.py)|
|10|11|上肢|[坐姿器械肩推](actions/10_machine_shoulder_press.md)|`machine_shoulder_press`|oblique|configured|2|[配置](../../configs/handoff/actions/machine_shoulder_press.json) / [Python](../../src/movesight/handoff/actions/machine_shoulder_press.py)|
|11|12|上肢|[绳索肱三头肌下压](actions/11_cable_triceps_pushdown.md)|`cable_triceps_pushdown`|side|configured|2|[配置](../../configs/handoff/actions/cable_triceps_pushdown.json) / [Python](../../src/movesight/handoff/actions/cable_triceps_pushdown.py)|
|12|13|上肢|[低位绳索弯举](actions/12_low_cable_curl.md)|`low_cable_curl`|side|configured|2|[配置](../../configs/handoff/actions/low_cable_curl.json) / [Python](../../src/movesight/handoff/actions/low_cable_curl.py)|
|13|14|下肢|[徒手深蹲](actions/13_bodyweight_squat.md)|`bodyweight_squat`|side|prototype|2|[配置](../../configs/handoff/actions/bodyweight_squat.json) / [Python](../../src/movesight/handoff/actions/bodyweight_squat.py)|
|14|15|下肢|[高脚杯深蹲](actions/14_goblet_squat.md)|`goblet_squat`|side|configured|2|[配置](../../configs/handoff/actions/goblet_squat.json) / [Python](../../src/movesight/handoff/actions/goblet_squat.py)|
|15|16|下肢|[杠铃背蹲](actions/15_barbell_back_squat.md)|`barbell_back_squat`|side|configured|2|[配置](../../configs/handoff/actions/barbell_back_squat.json) / [Python](../../src/movesight/handoff/actions/barbell_back_squat.py)|
|16|17|下肢|[反向弓步](actions/16_reverse_lunge.md)|`reverse_lunge`|oblique|configured|4|[配置](../../configs/handoff/actions/reverse_lunge.json) / [Python](../../src/movesight/handoff/actions/reverse_lunge.py)|
|17|18|下肢|[杠铃硬拉](actions/17_barbell_deadlift.md)|`barbell_deadlift`|side|configured|2|[配置](../../configs/handoff/actions/barbell_deadlift.json) / [Python](../../src/movesight/handoff/actions/barbell_deadlift.py)|
|18|19|下肢|[哑铃罗马尼亚硬拉](actions/18_dumbbell_romanian_deadlift.md)|`dumbbell_romanian_deadlift`|side|configured|2|[配置](../../configs/handoff/actions/dumbbell_romanian_deadlift.json) / [Python](../../src/movesight/handoff/actions/dumbbell_romanian_deadlift.py)|
|19|20|下肢|[臀桥](actions/19_glute_bridge.md)|`glute_bridge`|side|configured|2|[配置](../../configs/handoff/actions/glute_bridge.json) / [Python](../../src/movesight/handoff/actions/glute_bridge.py)|
|20|21|下肢|[坐姿器械腿弯举](actions/20_seated_leg_curl.md)|`seated_leg_curl`|side|configured|2|[配置](../../configs/handoff/actions/seated_leg_curl.json) / [Python](../../src/movesight/handoff/actions/seated_leg_curl.py)|
|21|22|下肢|[双脚站姿提踵](actions/21_standing_calf_raise.md)|`standing_calf_raise`|side|configured|2|[配置](../../configs/handoff/actions/standing_calf_raise.json) / [Python](../../src/movesight/handoff/actions/standing_calf_raise.py)|
|22|23|下肢|[单脚站姿提踵](actions/22_single_leg_calf_raise.md)|`single_leg_calf_raise`|side|configured|2|[配置](../../configs/handoff/actions/single_leg_calf_raise.json) / [Python](../../src/movesight/handoff/actions/single_leg_calf_raise.py)|
|23|24|下肢|[坐姿提踵](actions/23_seated_calf_raise.md)|`seated_calf_raise`|side|configured|2|[配置](../../configs/handoff/actions/seated_calf_raise.json) / [Python](../../src/movesight/handoff/actions/seated_calf_raise.py)|
|24|25|下肢|[坐姿器械腿举](actions/24_seated_leg_press.md)|`seated_leg_press`|side|configured|2|[配置](../../configs/handoff/actions/seated_leg_press.json) / [Python](../../src/movesight/handoff/actions/seated_leg_press.py)|
|25|26|下肢|[坐姿器械腿屈伸](actions/25_seated_leg_extension.md)|`seated_leg_extension`|side|configured|2|[配置](../../configs/handoff/actions/seated_leg_extension.json) / [Python](../../src/movesight/handoff/actions/seated_leg_extension.py)|
|26|27|下肢|[坐姿器械髋外展](actions/26_seated_hip_abduction.md)|`seated_hip_abduction`|front|configured|3|[配置](../../configs/handoff/actions/seated_hip_abduction.json) / [Python](../../src/movesight/handoff/actions/seated_hip_abduction.py)|
|27|28|下肢|[坐姿器械髋内收](actions/27_seated_hip_adduction.md)|`seated_hip_adduction`|front|configured|3|[配置](../../configs/handoff/actions/seated_hip_adduction.json) / [Python](../../src/movesight/handoff/actions/seated_hip_adduction.py)|
|28|29|躯干 · 胸部|[平板哑铃卧推](actions/28_flat_dumbbell_bench_press.md)|`flat_dumbbell_bench_press`|oblique|configured|2|[配置](../../configs/handoff/actions/flat_dumbbell_bench_press.json) / [Python](../../src/movesight/handoff/actions/flat_dumbbell_bench_press.py)|
|29|30|躯干 · 胸部|[手撑高位俯卧撑](actions/29_incline_push_up.md)|`incline_push_up`|side|configured|3|[配置](../../configs/handoff/actions/incline_push_up.json) / [Python](../../src/movesight/handoff/actions/incline_push_up.py)|
|30|31|躯干 · 胸部|[坐姿器械推胸](actions/30_machine_chest_press.md)|`machine_chest_press`|oblique|configured|3|[配置](../../configs/handoff/actions/machine_chest_press.json) / [Python](../../src/movesight/handoff/actions/machine_chest_press.py)|
|31|32|躯干 · 胸部|[坐姿器械夹胸](actions/31_machine_chest_fly.md)|`machine_chest_fly`|front|configured|3|[配置](../../configs/handoff/actions/machine_chest_fly.json) / [Python](../../src/movesight/handoff/actions/machine_chest_fly.py)|
|32|33|躯干 · 腹部|[仰卧卷腹](actions/32_supine_crunch.md)|`supine_crunch`|side|configured|2|[配置](../../configs/handoff/actions/supine_crunch.json) / [Python](../../src/movesight/handoff/actions/supine_crunch.py)|
|33|34|躯干 · 腹部|[反向卷腹](actions/33_reverse_crunch.md)|`reverse_crunch`|side|configured|2|[配置](../../configs/handoff/actions/reverse_crunch.json) / [Python](../../src/movesight/handoff/actions/reverse_crunch.py)|
|34|35|躯干 · 腹部|[前臂平板支撑](actions/34_forearm_plank.md)|`forearm_plank`|side|prototype|3|[配置](../../configs/handoff/actions/forearm_plank.json) / [Python](../../src/movesight/handoff/actions/forearm_plank.py)|
|35|36|躯干 · 腹部|[死虫式](actions/35_dead_bug.md)|`dead_bug`|oblique|configured|4|[配置](../../configs/handoff/actions/dead_bug.json) / [Python](../../src/movesight/handoff/actions/dead_bug.py)|
|36|37|躯干 · 腹部|[坐姿器械卷腹](actions/36_machine_crunch.md)|`machine_crunch`|side|configured|2|[配置](../../configs/handoff/actions/machine_crunch.json) / [Python](../../src/movesight/handoff/actions/machine_crunch.py)|
|37|38|躯干 · 背部|[坐姿绳索划船](actions/37_seated_cable_row.md)|`seated_cable_row`|side|configured|2|[配置](../../configs/handoff/actions/seated_cable_row.json) / [Python](../../src/movesight/handoff/actions/seated_cable_row.py)|
|38|39|躯干 · 背部|[坐姿高位下拉](actions/38_lat_pulldown.md)|`lat_pulldown`|oblique|configured|2|[配置](../../configs/handoff/actions/lat_pulldown.json) / [Python](../../src/movesight/handoff/actions/lat_pulldown.py)|
|39|40|躯干 · 背部|[器械辅助引体向上](actions/39_assisted_pull_up.md)|`assisted_pull_up`|front|configured|2|[配置](../../configs/handoff/actions/assisted_pull_up.json) / [Python](../../src/movesight/handoff/actions/assisted_pull_up.py)|
|40|41|躯干 · 背部|[绳索面拉](actions/40_cable_face_pull.md)|`cable_face_pull`|oblique|configured|2|[配置](../../configs/handoff/actions/cable_face_pull.json) / [Python](../../src/movesight/handoff/actions/cable_face_pull.py)|
|41|42|全身协调|[开合跳](actions/41_jumping_jack.md)|`jumping_jack`|front|prototype|3|[配置](../../configs/handoff/actions/jumping_jack.json) / [Python](../../src/movesight/handoff/actions/jumping_jack.py)|
|42|43|全身协调|[登山跑](actions/42_mountain_climber.md)|`mountain_climber`|oblique|configured|4|[配置](../../configs/handoff/actions/mountain_climber.json) / [Python](../../src/movesight/handoff/actions/mountain_climber.py)|

## 每项的验收路径

1. 打开动作说明，核对两路练法、机位、可见侧及朝向。点配置可查通用指标的点号、权重、阶段和反馈模板。
2. 按动作页的 `stages` 命令核对分段，再以 `compare --auto-phases` 比较。使用人工标注时按下方命令生成模板，分别填写用户和参考的真实原始帧号。模板中的 `null` 只作占位。
3. 点 Python 可查该动作的 `CHECKS` 和 `additional_checks(...)`。按第 6 节的检查 ID 复核报告 `extension_findings`，逐条回看两路原帧并核对差值、提示和缺证据原因。
4. 逐项保存合成回归和实拍评测的结果。可对照[点位与分区](01_LANDMARKS_REGIONS.md)、[自动分段](自动分段.md)、[阶段比较](02_PHASE_SIMILARITY.md)和[评分说明](03_SCORING_REPORT.md)。

## 在仓库根目录运行

以下命令分别复核 42 个动作、生成 5 个带标注的演示和一套深蹲人工标注模板。可以将 `bodyweight_squat` 替换成表中的任一稳定 ID。每次请指定新的输出路径。

```powershell
python run_handoff.py validate
python scripts/verify_42.py --auto --out outputs/comparison/check.json
python run_handoff.py demo --out outputs/comparison/demo
python run_handoff.py template --action bodyweight_squat --out outputs/comparison/squat-template
```

无需运行命令也可打开[双周期报告](../../examples/handoff/automatic/report.md)和[骨架叠加图](../../examples/handoff/automatic/report.svg)。合成示例仅展示计算过程，不能用作真人参考标准。
