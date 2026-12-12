# 31 · 坐姿器械夹胸

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/machine_chest_fly.json) · [专项代码](../../../src/movesight/handoff/actions/machine_chest_fly.py)

> 对应 Excel「动作分类」第 32 行，分类：躯干 · 胸部。唯一入口：`machine_chest_fly`。

## 1. 版本与本次实现边界

**采用的参考版本：** 坐靠、手握式器械夹胸，肘保持微屈；肘垫式蝴蝶机另列参考，不直接套用。

Excel 观察要求：正面看两臂合拢是否对称，侧面看肘角是否明显变化及躯干是否前冲。

Excel 参考原文：坐靠稳定，采用手握式夹胸机。双臂从设定的展开位置合向胸前，肘保持微屈，再受控回到展开位。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `front`：** 正面拍双肩双肘双腕、双髋，尽量将展开终点双手留在画面内；避免只拍上半身而丢失尺度点。

**补充机位：** 侧面补躯干前冲、肘角和手握式器械轨迹。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、13 左肘、14 右肘、15 左腕、16 右腕、23 左髋、24 右髋。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 躯干代理区、左小臂、右小臂。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/machine_chest_fly` 请使用新路径。

```powershell
python scripts/verify_42.py --action machine_chest_fly --auto --examples outputs/machine_chest_fly/inputs --out outputs/machine_chest_fly/check.json
python run_handoff.py stages --action machine_chest_fly --trace outputs/machine_chest_fly/inputs/machine_chest_fly/user_deviation.trace.json --out outputs/machine_chest_fly/user.trace.json
python run_handoff.py stages --action machine_chest_fly --trace outputs/machine_chest_fly/inputs/machine_chest_fly/reference.trace.json --out outputs/machine_chest_fly/reference.trace.json
python run_handoff.py compare --action machine_chest_fly --user outputs/machine_chest_fly/user.trace.json --reference outputs/machine_chest_fly/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/machine_chest_fly/auto.json
```

打开 `outputs/machine_chest_fly/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 去程 → 目标端 → 回程 → 完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 双臂在机器设定的展开起点，坐靠稳定。 |
| `outbound` | 去程 | 两侧向胸前合拢。 |
| `target` | 目标端 | 达到本版胸前合拢终点。 |
| `return` | 回程 | 受控回到展开方向。 |
| `finish` | 完成 | 恢复同一展开起点。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `hand_gap` · 双腕合拢距离<br>躯干代理区 | 点：15 左腕、16 右腕。d=‖p_a−p_b‖/L，单位为躯干尺度。<br>双腕距离/L描述合拢程度；不得把手柄接触与腕点接近混淆。 | * | 4 | 0.04 / 0.35 torso_length |
| `left_elbow_hold` · 左肘二维投影夹角<br>左小臂 | 点：11 左肩、13 左肘、15 左腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>仅比较同机位、同阶段肩肘腕二维投影形态。手臂水平内收导致透视缩短，即使真实肘角固定，投影角也可能改变；不能用此项确认真实肘微屈保持。 | * | 2 | 5.0 / 30.0 degree |
| `right_elbow_hold` · 右肘二维投影夹角<br>右小臂 | 点：12 右肩、14 右肘、16 右腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>仅比较同机位、同阶段肩肘腕二维投影形态。手臂水平内收导致透视缩短，即使真实肘角固定，投影角也可能改变；不能用此项确认真实肘微屈保持。 | * | 2 | 5.0 / 30.0 degree |
| `height_difference` · 双腕高度差<br>躯干代理区 | 点：15 左腕、16 右腕。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>同正面机位下检查双侧路径的高低；与参考差值比较。 | * | 2 | 0.04 / 0.35 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 双腕合拢距离 | 双腕间距小于参考，核对合拢终点。 | 合拢端双腕仍较分开，幅度少于参考。 |
| 左肘二维投影夹角 | 左肘的二维投影夹角小于参考；先核对机位和手臂向前深度，不据此直接要求屈肘。 | 左肘的二维投影夹角大于参考；先核对机位和前伸方向，不据此直接要求伸肘。 |
| 右肘二维投影夹角 | 右肘的二维投影夹角小于参考；先核对机位和手臂向前深度，不据此直接要求屈肘。 | 右肘的二维投影夹角大于参考；先核对机位和前伸方向，不据此直接要求伸肘。 |
| 双腕高度差 | 左腕相对右腕更低，检查左侧路径。 | 左腕相对右腕更高，调整两侧合拢高度。 |

**本动作特别说明：** 只凭骨架不能区分手柄式与肘垫式器械；入口由动作选择和参考元数据约束。 正面水平内收的透视缩短较明显；二维肘角分只作投影比较，真实肘微屈保持须补侧面或多视角证据。

## 6. 专项检查和证据边界

### 可计算的 3 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/machine_chest_fly.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 去程 | 左右腕相对肩合拢四分之一行程时差<br>`left_hand_reach_right_hand_reach_lag25_outbound` | 正值表示左腕较晚达到该进度，对照双腕横向位移。 |
| 回程 | 左右腕相对肩张开四分之一行程时差<br>`left_hand_reach_right_hand_reach_lag25_return` | 核对两侧腕部返回时序。 |
| 目标端 | 合拢端左右肘角差峰值<br>`left_elbow_hold_right_elbow_hold_gap_target` | 正值表示左肘投影角更大，真实肘角还受透视影响。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `trunk_lunge` | 躯干前冲及背部离开靠垫 | 正侧视频、靠垫平面/身体分割；正面肩髋可见不等于靠住。 | `not_implemented`；`src/movesight/handoff/actions/machine_chest_fly.py` |
| `horizontal_adduction` | 真实肩水平内收与手柄运动平面 | 多视角或可验证3D数据、器械结构；正面腕距不是肩三维角。 | `not_implemented`；`src/movesight/handoff/actions/machine_chest_fly.py` |
| `bilateral_timing` | 两侧同时合拢和回位 | 左右事件时间检测，不在 DTW 后评估同步。 | `not_implemented`；`src/movesight/handoff/actions/machine_chest_fly.py` |
| `true_elbow_hold` | 核验肘是否在水平内收中保持真实微屈角 | 同步侧面/多视角或可验证3D数据；正面2D肘角受透视缩短影响，不可当真实关节角。 | `not_implemented`；`src/movesight/handoff/actions/machine_chest_fly.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/machine_chest_fly.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/machine_chest_fly.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/31_machine_chest_fly.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action machine_chest_fly --out outputs/machine_chest_fly/template
python run_handoff.py compare --action machine_chest_fly --user outputs/machine_chest_fly/inputs/machine_chest_fly/user_deviation.trace.json --reference outputs/machine_chest_fly/inputs/machine_chest_fly/reference.trace.json --out outputs/machine_chest_fly/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/machine_chest_fly/template/user.phases.json` 与 `outputs/machine_chest_fly/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="machine_chest_fly"`、`variant_id="machine_chest_fly_excel_v1"`、`view="front"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `wide_finish` | 目标端腕距更大 | hand_gap 指出合拢范围少。 | synthetic_then_real |
| `elbow_flex` | 保持腕距但将左肘大幅屈曲 | left_elbow_hold 降低，不能只靠腕距获得满分。 | synthetic_then_real |
| `one_wrist_high` | 左腕全过程偏高 | height_difference 给出左侧高低证据。 | synthetic_then_real |
| `out_of_frame` | 展开端一个手腕出画 | 关键指标未知；应重新拍更宽画面。 | synthetic_then_real |
| `projection_change` | 保持真实3D肘角固定，仅改变手臂向前深度或机位 | 二维肘角可能变化，应报告投影差和需复核机位；不得生成要求屈伸肘的确定纠正。 | real_required |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 32 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
