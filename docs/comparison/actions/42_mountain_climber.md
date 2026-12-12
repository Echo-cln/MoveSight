# 42 · 登山跑

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/mountain_climber.json) · [专项代码](../../../src/movesight/handoff/actions/mountain_climber.py)

> 对应 Excel「动作分类」第 43 行，分类：全身协调。唯一入口：`mountain_climber`。

## 1. 版本与本次实现边界

**采用的参考版本：** 高位平板支撑、交替膝带向同侧胸前；本版先左膝再右膝，左右各一次为一组，交叉提膝另设参考。

Excel 观察要求：侧面看支撑肩、髋和交替屈膝幅度，斜前看左右腿顺序及骨盆转动。

Excel 参考原文：从高位平板支撑开始，交替把单膝带向同侧胸前再伸回。躯干保持相对稳定，左右各完成一次记一组交替。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `oblique`：** 左前斜侧拍高位平板全身，使左右膝可区分，同时看到肩髋腕踝；画面固定，双脚后伸不出画。

**补充机位：** 纯侧面补支撑肩髋关系；斜前补左右顺序和骨盆旋转。主视图按同角度参考比较。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、23 左髋、24 右髋、25 左膝、26 右膝、27 左踝、28 右踝。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左大腿、右大腿、左小腿、右小腿、躯干代理区、骨盆代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个左右交替组。输出目录 `outputs/mountain_climber` 请使用新路径。

```powershell
python scripts/verify_42.py --action mountain_climber --auto --examples outputs/mountain_climber/inputs --out outputs/mountain_climber/check.json
python run_handoff.py stages --action mountain_climber --trace outputs/mountain_climber/inputs/mountain_climber/user_deviation.trace.json --out outputs/mountain_climber/user.trace.json
python run_handoff.py stages --action mountain_climber --trace outputs/mountain_climber/inputs/mountain_climber/reference.trace.json --out outputs/mountain_climber/reference.trace.json
python run_handoff.py compare --action mountain_climber --user outputs/mountain_climber/user.trace.json --reference outputs/mountain_climber/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/mountain_climber/auto.json
```

打开 `outputs/mountain_climber/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

高位支撑 → 左膝前驱 → 左侧目标 → 还原换侧 → 右膝前驱 → 右侧目标 → 伸回完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出左右交替的一组动作，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 高位支撑 | 双腿后伸、支撑稳定。 |
| `left_drive` | 左膝前驱 | 左膝带向左胸侧，右腿维持后伸。 |
| `left_target` | 左侧目标 | 左膝到本版前驱终点。 |
| `switch` | 还原换侧 | 左腿伸回并准备右腿前驱。 |
| `right_drive` | 右膝前驱 | 右膝带向右胸侧，左腿后伸。 |
| `right_target` | 右侧目标 | 右膝到本版终点。 |
| `finish` | 伸回完成 | 右腿伸回高位支撑，完整一组交替结束。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `left_knee_chest` · 左膝距左肩代理<br>左大腿 | 点：25 左膝、11 左肩。d=‖p_a−p_b‖/L，单位为躯干尺度。<br>左膝到左肩/L代替“到同侧胸前”的粗尺度；胸部不在Pose33中，不是膝胸接触测量。 | * | 2 | 0.04 / 0.35 torso_length |
| `right_knee_chest` · 右膝距右肩代理<br>右大腿 | 点：26 右膝、12 右肩。d=‖p_a−p_b‖/L，单位为躯干尺度。<br>右膝独立按 right_drive/right_target 对比，保留非工作腿保持的证据。 | * | 2 | 0.04 / 0.35 torso_length |
| `left_knee_angle` · 左膝屈伸曲线<br>左小腿 | 点：23 左髋、25 左膝、27 左踝。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>核对左侧屈膝前驱和后伸还原，不能只评最近胸的一帧。 | * | 1 | 5.0 / 30.0 degree |
| `right_knee_angle` · 右膝屈伸曲线<br>右小腿 | 点：24 右髋、26 右膝、28 右踝。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>右腿单独比较。 | * | 1 | 5.0 / 30.0 degree |
| `support_trunk` · 肩髋支撑线代理<br>躯干代理区 | 点：11 左肩、23 左髋、27 左踝。d=dist(p_b,line(p_a,p_c))/L，非负；仅表示偏离大小。<br>左侧肩髋踝折线的偏离；工作腿前驱时本来会改变，因此只能与同名阶段参考比较，不能用站立直线阈值。 | * | 2 | 0.04 / 0.35 torso_length |
| `pelvis_level` · 双髋高度差<br>骨盆代理区 | 点：23 左髋、24 右髋。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>同斜侧机位下的髋高差作为旋转/摇摆的有限代理，不是骨盆真实旋转角。 | * | 2 | 0.04 / 0.35 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 左膝距左肩代理 | 左膝更接近左肩，核对本版前驱范围。 | 左膝距左肩更远，左侧前驱范围较少。 |
| 右膝距右肩代理 | 右膝更接近右肩，核对终点。 | 右膝距右肩更远，右侧前驱范围较少。 |
| 左膝屈伸曲线 | 左膝较参考更屈，核对动作阶段。 | 左膝更伸，查看是否前驱不足或已提前还原。 |
| 右膝屈伸曲线 | 右膝比参考更屈，核对本阶段。 | 右膝比参考更伸，查看右侧驱膝范围。 |
| 肩髋支撑线代理 | 左侧肩髋踝折线的偏离小于参考；先核对本阶段工作腿位置，不能单凭该值判断髋部更稳定。 | 左侧肩髋踝折线的偏离大于参考；先核对工作腿前驱位置，再看髋部原帧，不能仅据此认定抬臀或下沉。 |
| 双髋高度差 | 左髋相对右髋更低，查看左右驱膝时的骨盆偏移。 | 左髋相对右髋更高，注意保持参考支撑姿态。 |

**本动作特别说明：** 自动分段可按左驱膝、还原、右驱膝、还原查找连续组。每侧距离变化速率见第 6 节。高速漏帧和完整节奏标准仍需真人标定。

## 6. 专项检查和证据边界

### 可计算的 4 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/mountain_climber.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 左侧目标 | 左驱膝时左膝肩距减右膝肩距<br>`left_knee_chest_right_knee_chest_gap_left_target` | 负值表示左膝离同侧肩更近，请核对实际驱膝侧。 |
| 右侧目标 | 右驱膝时右膝肩距减左膝肩距<br>`right_knee_chest_left_knee_chest_gap_right_target` | 负值表示右膝离同侧肩更近，请核对实际驱膝侧。 |
| 左膝前驱 | 左驱膝时膝肩距离平均变化速率<br>`left_knee_chest_speed_left_drive` | 与右侧原始时刻对比驱膝节奏。 |
| 右膝前驱 | 右驱膝时膝肩距离平均变化速率<br>`right_knee_chest_speed_right_drive` | 与左侧原始时刻对比驱膝节奏。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `alternation_state_machine` | 自动判断左→还原→右顺序、重复同侧和一组计数 | 已有基于左右膝肩距离与膝角的候选组和顺序核查。重复同侧的错误分类及漏计率须用人工标注验证。 | `not_implemented`；`src/movesight/handoff/actions/mountain_climber.py` |
| `crossbody_detection` | 区分同侧驱膝与交叉驱膝 | 正面膝相对髋/胸中线轨迹或可靠3D，斜侧距离不足。 | `not_implemented`；`src/movesight/handoff/actions/mountain_climber.py` |
| `support_and_rotation` | 双手支撑、真实骨盆旋转和支撑肩前后位置 | 同步侧面/斜前视频、地面/手接触证据及标定。 | `not_implemented`；`src/movesight/handoff/actions/mountain_climber.py` |
| `cadence` | 节奏、左右周期时长和高速漏帧控制 | 原始毫秒时间、左右事件；DTW 相似度不会自动惩罚快慢。 | `not_implemented`；`src/movesight/handoff/actions/mountain_climber.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/mountain_climber.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/mountain_climber.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/42_mountain_climber.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action mountain_climber --out outputs/mountain_climber/template
python run_handoff.py compare --action mountain_climber --user outputs/mountain_climber/inputs/mountain_climber/user_deviation.trace.json --reference outputs/mountain_climber/inputs/mountain_climber/reference.trace.json --out outputs/mountain_climber/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/mountain_climber/template/user.phases.json` 与 `outputs/mountain_climber/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="mountain_climber"`、`variant_id="mountain_climber_excel_v1"`、`view="oblique"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `same_leg_twice` | right_drive 仍驱左膝，阶段标签保持 | 人工标注路径检查左右膝肩距离、膝角是否偏离。自动路径应核查顺序异常，不能把重复同侧计为完整交替。 | synthetic_then_real |
| `short_right` | 只减少右膝前驱幅度 | right_knee_chest 在右阶段下降，定位右大腿。 | synthetic_then_real |
| `hips_up` | 两侧前驱时均抬髋 | support_trunk 与髋高差给出该阶段偏离，不泛化为全程错误。 | synthetic_then_real |
| `crossbody` | 膝改向对侧胸但二维距离近似 | crossbody_detection 需要正面或3D补证，不声称现有距离已经区分。 | real_required |
| `working_ankle_moves` | 左膝前驱时仅改变左踝位置而髋位置保持相同 | support_trunk 可改变，但提示必须指出工作腿移动的混杂因素，不得直接把差异说成抬臀/塌腰。 | synthetic_then_real |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 43 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
