# 39 · 器械辅助引体向上

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/assisted_pull_up.json) · [专项代码](../../../src/movesight/handoff/actions/assisted_pull_up.py)

> 对应 Excel「动作分类」第 40 行，分类：躯干 · 背部。唯一入口：`assisted_pull_up`。

## 1. 版本与本次实现边界

**采用的参考版本：** 器械辅助引体向上，正握；记录膝托/脚踏支撑和辅助重量，辅助量不计入姿态相似分。

Excel 观察要求：正面看左右是否同步，侧面看身体摆动及顶部位置。画面保留握杆和辅助平台。

Excel 参考原文：双手正握，按器械使用膝托或脚踏。从伸臂位拉起至下巴接近或越过横杆，避免靠伸颈补高度，再受控回到伸臂位。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `front`：** 正面拍握杆、双手双肘、头肩髋以及辅助平台，顶部不切掉头，底部不切掉手臂伸展。

**补充机位：** 侧面补身体摆动、头颈伸展和下巴相对横杆高度。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、13 左肘、14 右肘、15 左腕、16 右腕、23 左髋、24 右髋。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左小臂、右小臂、左大臂、躯干代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/assisted_pull_up` 请使用新路径。

```powershell
python scripts/verify_42.py --action assisted_pull_up --auto --examples outputs/assisted_pull_up/inputs --out outputs/assisted_pull_up/check.json
python run_handoff.py stages --action assisted_pull_up --trace outputs/assisted_pull_up/inputs/assisted_pull_up/user_deviation.trace.json --out outputs/assisted_pull_up/user.trace.json
python run_handoff.py stages --action assisted_pull_up --trace outputs/assisted_pull_up/inputs/assisted_pull_up/reference.trace.json --out outputs/assisted_pull_up/reference.trace.json
python run_handoff.py compare --action assisted_pull_up --user outputs/assisted_pull_up/user.trace.json --reference outputs/assisted_pull_up/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/assisted_pull_up/auto.json
```

打开 `outputs/assisted_pull_up/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 去程 → 目标端 → 回程 → 完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 在器械支撑下处于伸臂低点。 |
| `outbound` | 去程 | 屈肘上拉身体，左右同步。 |
| `target` | 目标端 | 达到本版下巴接近或超过横杆的目标。 |
| `return` | 回程 | 受控下降伸臂。 |
| `finish` | 完成 | 回到参考低点。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `left_elbow` · 左肘上拉幅度<br>左小臂 | 点：11 左肩、13 左肘、15 左腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>左肘角说明上拉到何种屈肘形态，不能独立证明下巴越杆。 | * | 3 | 5.0 / 30.0 degree |
| `right_elbow` · 右肘上拉幅度<br>右小臂 | 点：12 右肩、14 右肘、16 右腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>右肘独立比较。 | * | 3 | 5.0 / 30.0 degree |
| `shoulder_wrist_height` · 左肩相对握持腕高度<br>左大臂 | 点：11 左肩、15 左腕。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>肩相对固定握持腕的高度变化是身体升高代理，不是下巴高度。 | * | 2 | 0.04 / 0.35 torso_length |
| `elbow_difference` · 双肘角差<br>躯干代理区 | 点：11 左肩、13 左肘、15 左腕、12 右肩、14 右肘、16 右腕。Δθ=∠(a,b,c)−∠(d,e,f)，保留左右符号。<br>比较左右上拉/下放的形态差异。 | * | 2 | 5.0 / 30.0 degree |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 左肘上拉幅度 | 左肘更屈，核对上拉范围。 | 目标端左肘更伸，上拉范围小于参考。 |
| 右肘上拉幅度 | 右肘更屈，核对右侧范围。 | 目标端右肘较伸，查看右侧上拉程度。 |
| 左肩相对握持腕高度 | 肩相对腕更低，上拉身体高度少于参考。 | 肩相对腕更高，核对本版上拉终点。 |
| 双肘角差 | 左肘相对右肘更屈，检查是否一侧先拉起。 | 左肘相对右肘更伸，查看左侧是否落后。 |

**本动作特别说明：** 这套入口比较动作姿态与范围，不比较力量水平或辅助负荷的训练难度。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/assisted_pull_up.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 去程 | 引体时左右肘四分之一行程时差<br>`left_elbow_right_elbow_lag25_outbound` | 核对双肘屈曲进度，正值表示左肘较晚。 |
| 起始 → 目标端 | 肩部与腕部相对高度变化<br>`shoulder_wrist_height_change_target` | 核对上拉目标位置，下巴相对横杆仍需独立器械证据。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `chin_bar` | 确认下巴接近或越过横杆，排除伸颈凑高度 | Face/下巴点、横杆关键点、侧面颈部姿态；Pose33无下巴。 | `not_implemented`；`src/movesight/handoff/actions/assisted_pull_up.py` |
| `platform_assistance` | 辅助平台位置、膝托/脚踏方式和辅助量 | 机器元数据、平台检测；无法由骨架推算实际辅助力。 | `not_implemented`；`src/movesight/handoff/actions/assisted_pull_up.py` |
| `body_swing` | 前后摆动与借摆上拉 | 侧面髋/肩真实时间轨迹，机位固定与摆幅阈值标定。 | `not_implemented`；`src/movesight/handoff/actions/assisted_pull_up.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/assisted_pull_up.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/assisted_pull_up.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/39_assisted_pull_up.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action assisted_pull_up --out outputs/assisted_pull_up/template
python run_handoff.py compare --action assisted_pull_up --user outputs/assisted_pull_up/inputs/assisted_pull_up/user_deviation.trace.json --reference outputs/assisted_pull_up/inputs/assisted_pull_up/reference.trace.json --out outputs/assisted_pull_up/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/assisted_pull_up/template/user.phases.json` 与 `outputs/assisted_pull_up/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="assisted_pull_up"`、`variant_id="assisted_pull_up_excel_v1"`、`view="front"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `half_range` | 目标端双肘更伸、肩更低 | 上拉幅度指标下降，定位目标端。 | synthetic_then_real |
| `one_arm_early` | 左侧先屈肘而右侧未跟随 | 角差和 25% 行程时差可提示左侧先行。精确起动时间仍需单独标注。 | synthetic_then_real |
| `neck_reach` | 只伸脖子让下巴靠杆 | 肩腕和肘角不应因伸颈获得额外分；chin_bar 仍需补证。 | synthetic_then_real |
| `assist_weight` | 辅助重量不同但姿态一样 | 姿态相似分可相同，绝不能据此说力量相同。 | real_required |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 40 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
