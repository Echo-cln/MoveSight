# 41 · 开合跳

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/jumping_jack.json) · [专项代码](../../../src/movesight/handoff/actions/jumping_jack.py)

> 对应 Excel「动作分类」第 42 行，分类：全身协调。唯一入口：`jumping_jack`。

## 1. 版本与本次实现边界

**采用的参考版本：** 基础双脚跳跃式开合；迈步式、只抬半高或不同手臂目标另建参考。自动分段以完整张开和合拢回到起点为一个候选周期。

Excel 观察要求：正面全身，给双手头顶和脚两侧留出空间。
手臂和脚明显不同步，脚位或手臂幅度明显不足。

Excel 参考原文：基础双脚跳跃式。双脚并立，双臂在身体两侧。跳开双脚时双臂向侧上方抬起，再同步跳回并脚与手臂下落。依次完成开与合，回到稳定起始位算一遍。
迈步式开合单列为低冲击变式。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `front`：** 正面全身，头顶抬手与脚两侧留出足够空间，地面可见；固定镜头、不跟随人物缩放。

**补充机位：** 侧面或高帧率脚部近景用于验证离地/落地，基础版当前按正面比较。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、15 左腕、16 右腕、23 左髋、24 右髋、27 左踝、28 右踝。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左大臂、右大臂、骨盆代理区、躯干代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/jumping_jack` 请使用新路径。

```powershell
python scripts/verify_42.py --action jumping_jack --auto --examples outputs/jumping_jack/inputs --out outputs/jumping_jack/check.json
python run_handoff.py stages --action jumping_jack --trace outputs/jumping_jack/inputs/jumping_jack/user_deviation.trace.json --out outputs/jumping_jack/user.trace.json
python run_handoff.py stages --action jumping_jack --trace outputs/jumping_jack/inputs/jumping_jack/reference.trace.json --out outputs/jumping_jack/reference.trace.json
python run_handoff.py compare --action jumping_jack --user outputs/jumping_jack/user.trace.json --reference outputs/jumping_jack/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/jumping_jack/auto.json
```

打开 `outputs/jumping_jack/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

并拢起点 → 张开至顶点 → 合拢回程 → 并拢完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `closed` | 并拢起点 | 双脚并立、双臂体侧；先人工确认完整起点。 |
| `open_cycle` | 张开至顶点 | 从双臂/双脚开始张开，到两路都达到各自峰值之后；必须完整包含手最高与脚最宽的两个事件。 |
| `return` | 合拢回程 | 手臂下落、双脚合拢直到回到参考起点前。 |
| `finish` | 并拢完成 | 回到双脚并立、手臂体侧并稳定。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `left_arm_height` · 左腕相对肩高度<br>左大臂 | 点：15 左腕、11 左肩。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>h左=(y11-y15)/L，逐阶段比较单侧抬臂高度；不只看左右平均。 | * | 2 | 0.04 / 0.35 torso_length |
| `right_arm_height` · 右腕相对肩高度<br>右大臂 | 点：16 右腕、12 右肩。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>h右=(y12-y16)/L，保留右侧独立证据。 | * | 2 | 0.04 / 0.35 torso_length |
| `foot_spread` · 双脚张开距离<br>骨盆代理区 | 点：27 左踝、28 右踝。d=‖p_a−p_b‖/L，单位为躯干尺度。<br>双踝距离/L表征脚位开合幅度，不能从距离判断是否跳离地面。 | * | 2 | 0.04 / 0.35 torso_length |
| `hand_height_difference` · 左右手高度差<br>躯干代理区 | 点：15 左腕、16 右腕。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>左右腕高度差与参考比，避免两臂一高一低的平均值被掩盖。 | * | 1 | 0.04 / 0.35 torso_length |
| `hand_foot_peak_lag` · 张开阶段手脚峰值时间差<br>躯干代理区 | 点：15 左腕、16 右腕、27 左踝、28 右踝。lag=\|t_peak(平均腕相对肩高度)−t_peak(双踝横向开度\|x27−x28\|/L)\|/阶段秒数；在DTW前计算。<br>在未做DTW的 open_cycle 原始时间轴计算：a(t)=双腕相对双肩平均高度/L，f(t)=\|x27−x28\|/L（双踝横向开度，非欧氏距离），lag=\|argmax(a)−argmax(f)\|/阶段时长；与参考 lag 比较。foot_spread 另用双踝欧氏距离，二者不要混淆。 | open_cycle | 3 | 0.03 / 0.25 phase_fraction |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 左腕相对肩高度 | 左手抬起高度少于参考，查看张开阶段左侧终点。 | 左手相对肩更高，核对本版目标高度。 |
| 右腕相对肩高度 | 右手抬起高度少于参考，查看右侧终点。 | 右手相对肩更高，核对本版目标。 |
| 双脚张开距离 | 张开时双脚距离小于参考，检查开脚幅度。 | 双脚距离大于参考，匹配本版开度。 |
| 左右手高度差 | 左手相对右手更低，注意两臂同高。 | 左手相对右手更高，检查右臂抬起程度。 |
| 张开阶段手脚峰值时间差 | 手脚到达张开峰值的间隔比参考更短；仍按同版节奏比较。 | 手臂最高点与双脚最宽点相隔更久，练习张手与开脚同时到位。 |

**本动作特别说明：** sync_peak 是明确、可运行的“张开峰值是否同到”指标；手脚同时启动、同时合拢、离地和落地是另外四类证据，不能把一个峰值指标宣传为全部同步能力。

## 6. 专项检查和证据边界

### 可计算的 3 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/jumping_jack.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 张开至顶点 | 张开时手脚四分之一行程时差<br>`wrist_elevation_ankle_separation_lag25_open_cycle` | 正值表示腕部达到四分之一抬升的时刻晚于双踝张开。 |
| 合拢回程 | 合拢时手脚四分之三行程时差<br>`wrist_elevation_ankle_separation_lag75_return` | 核对手臂下落与双脚合拢的进度，实际落地另看接触证据。 |
| 张开至顶点 | 张开时双腕高度差峰值<br>`hand_height_difference_peak_open_cycle` | 正值表示左腕较高，复核动作方向与两腕同步性。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `onset_and_closing_sync` | 检测张开起动、合拢完成和左右肢体是否同步 | 分别提取双臂/双脚起动与结束事件，原始时间差；现有 sync_peak 只覆盖张开峰值，不覆盖所有同步含义。 | `not_implemented`；`src/movesight/handoff/actions/jumping_jack.py` |
| `jump_and_landing` | 确认双脚起跳、离地、落地和左右落地时间 | 地面标定、足底/脚跟轨迹、较高帧率视频或接触传感器；脚距不能区分跳跃与迈步。 | `not_implemented`；`src/movesight/handoff/actions/jumping_jack.py` |
| `repetition_state_machine` | 连续视频自动识别开合周期与不完整次数 | 已有闭合→张开→闭合的候选周期。逐次辨别未完成动作仍需真人标注，并校验迟滞和最短时长。 | `not_implemented`；`src/movesight/handoff/actions/jumping_jack.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/jumping_jack.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/jumping_jack.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/41_jumping_jack.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action jumping_jack --out outputs/jumping_jack/template
python run_handoff.py compare --action jumping_jack --user outputs/jumping_jack/inputs/jumping_jack/user_deviation.trace.json --reference outputs/jumping_jack/inputs/jumping_jack/reference.trace.json --out outputs/jumping_jack/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/jumping_jack/template/user.phases.json` 与 `outputs/jumping_jack/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="jumping_jack"`、`variant_id="jumping_jack_excel_v1"`、`view="front"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `arms_delayed` | 保留所有姿态峰值，仅将双臂最高时间比脚最宽延后0.2个open_cycle | hand_foot_peak_lag 明显下降；DTW 不得把该差异消除。 | synthetic_then_real |
| `left_low` | 只降低左腕张开峰值 | left_arm_height 与 hand_height_difference 变化，右臂高度指标保持。 | synthetic_then_real |
| `feet_narrow` | 只减少张开时双踝间距 | foot_spread 给出脚位幅度差异。 | synthetic_then_real |
| `step_not_jump` | 以迈步达到同样开合脚距 | 现有骨架几何可相近；jump_and_landing 未实现，不能认定已完成跳跃版。 | real_required |
| `wrong_phase_cut` | open_cycle 在手或脚到峰值之前结束 | 应重新人工分段；若仍输入错误范围，峰值同步结果无效，不能作为真实同步结论。 | synthetic_then_real |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 42 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
