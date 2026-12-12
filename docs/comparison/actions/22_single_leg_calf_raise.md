# 22 · 单脚站姿提踵

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/single_leg_calf_raise.json) · [专项代码](../../../src/movesight/handoff/actions/single_leg_calf_raise.py)

> 对应 Excel「动作分类」第 23 行，分类：下肢。唯一入口：`single_leg_calf_raise`。

## 1. 版本与本次实现边界

**采用的参考版本：** 平地、左脚支撑、可轻扶版；记录扶物方式。右脚、台阶、负重版本分别登记参考。

Excel 观察要求：支撑侧低机位侧拍，脚跟、膝及另一脚同时可见。
另一脚触地借力、支撑膝反复屈伸、躯干明显侧摆。

Excel 参考原文：平地、单脚站姿，可轻扶。一脚支撑，另一脚离地，支撑膝保持接近伸直。抬起支撑脚脚跟，再受控放下。支撑脚跟完成抬起及回落，全程保持单脚支撑。
记录支撑侧和是否扶物，方便与同版比较。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `side`：** 支撑侧低机位正侧拍，完整保留支撑腿、脚跟、前脚掌及离地的另一脚；镜头固定、地面水平。本页以左脚支撑为例，支撑侧点需清楚可见。

**补充机位：** 斜前视频用于确认另一脚是否触地和躯干侧摆，不与侧面参考混算。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

本动作还要声明支撑脚。右侧版本的两条轨迹须同时设置 `working_side="right"` 和 `visible_side="right"`。提取视频时用 `--working-side right --visible-side right`。左侧版的 `working_side` 默认是 `left`。

**本配置关键点：** 11 左肩、23 左髋、25 左膝、27 左踝、29 左脚跟、31 左足前端（foot_index）。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左足、左小腿、躯干代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/single_leg_calf_raise` 请使用新路径。

```powershell
python scripts/verify_42.py --action single_leg_calf_raise --auto --examples outputs/single_leg_calf_raise/inputs --out outputs/single_leg_calf_raise/check.json
python run_handoff.py stages --action single_leg_calf_raise --trace outputs/single_leg_calf_raise/inputs/single_leg_calf_raise/user_deviation.trace.json --out outputs/single_leg_calf_raise/user.trace.json
python run_handoff.py stages --action single_leg_calf_raise --trace outputs/single_leg_calf_raise/inputs/single_leg_calf_raise/reference.trace.json --out outputs/single_leg_calf_raise/reference.trace.json
python run_handoff.py compare --action single_leg_calf_raise --user outputs/single_leg_calf_raise/user.trace.json --reference outputs/single_leg_calf_raise/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/single_leg_calf_raise/auto.json
```

打开 `outputs/single_leg_calf_raise/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 去程 → 目标端 → 回程 → 完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 前脚掌与脚跟处于本次起始高度，另一脚已离地。 |
| `outbound` | 去程 | 支撑脚跟上升，膝保持与起始近似角度。 |
| `target` | 目标端 | 脚跟达到本版参考高点并有可见稳定时刻。 |
| `return` | 回程 | 脚跟受控下降，前脚掌位置基本稳定。 |
| `finish` | 完成 | 脚跟回到起始高度且仍为单脚支撑。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `heel_lift` · 支撑脚跟相对前脚掌高度<br>左足 | 点：29 左脚跟、31 左足前端（foot_index）。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>h=(y31-y29)/L；比较去程曲线、顶点和回程。正值越大表示脚跟相对前脚掌越高。 | * | 4 | 0.04 / 0.35 torso_length |
| `ankle_shape` · 支撑踝投影角<br>左足 | 点：25 左膝、27 左踝、31 左足前端（foot_index）。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>∠膝–踝–前脚掌为踝运动二维代理；与同一机位参考逐阶段比，不能视作真实踝关节三维角。 | * | 2 | 5.0 / 30.0 degree |
| `support_knee` · 支撑膝保持程度<br>左小腿 | 点：23 左髋、25 左膝、27 左踝。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>支撑膝屈伸若代替踝运动，其角度轨迹会偏离参考；只描述可见膝变化。 | * | 3 | 5.0 / 30.0 degree |
| `body_alignment` · 躯干与支撑腿对线<br>躯干代理区 | 点：11 左肩、23 左髋、27 左踝。d=dist(p_b,line(p_a,p_c))/L，非负；仅表示偏离大小。<br>髋到肩–踝直线距离/L，反映侧面整体折线偏离，不证明正面侧摆。 | * | 1 | 0.04 / 0.35 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 支撑脚跟相对前脚掌高度 | 顶点左脚跟相对前脚掌抬起较少；查看脚部特写并对照本版幅度。 | 左脚跟相对高度高于参考；确认平台/拍摄版本一致，再匹配目标幅度。 |
| 支撑踝投影角 | 这一阶段左踝投影角小于参考，结合脚跟高度检查提踵路径。 | 这一阶段左踝投影角大于参考，结合脚跟高度检查提踵路径。 |
| 支撑膝保持程度 | 提踵时左膝比参考弯曲；尝试减少伴随屈膝。 | 左膝角比参考更大；按本版起始角保持，勿为追分强行锁膝。 |
| 躯干与支撑腿对线 | 侧面髋偏离肩踝连线较少；确认站位版本一致。 | 左髋相对肩踝连线偏离更大，先稳定身体再提踵。 |

**本动作特别说明：** 不能从“脚跟抬得更高”推出小腿发力更强；此分数只衡量相同目标下的可见轨迹。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/single_leg_calf_raise.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 起始 → 目标端 | 支撑侧抬跟相对高度变化<br>`heel_lift_change_target` | 比较可见侧脚跟和脚尖的相对位置。 |
| 去程 | 支撑侧膝角波动范围<br>`support_knee_range_outbound` | 核对提踵过程中的膝部稳定性，另一脚接触情况另核验。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `other_foot_contact` | 确认非支撑脚是否落地或借力 | 另一只脚完整视频、地面标线/分割；若需支撑力须力板，骨架高度不能证明是否受力。 | `not_implemented`；`src/movesight/handoff/actions/single_leg_calf_raise.py` |
| `support_and_platform` | 确认轻扶方式、平地/台阶及真实脚跟离地高度 | 扶物、平台/地面标注，标尺或相机标定。 | `not_implemented`；`src/movesight/handoff/actions/single_leg_calf_raise.py` |
| `frontal_sway` | 判断躯干左右侧摆 | 正面/斜前同步视频或可靠多视角重建。 | `not_implemented`；`src/movesight/handoff/actions/single_leg_calf_raise.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/single_leg_calf_raise.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/single_leg_calf_raise.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/22_single_leg_calf_raise.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action single_leg_calf_raise --out outputs/single_leg_calf_raise/template
python run_handoff.py compare --action single_leg_calf_raise --user outputs/single_leg_calf_raise/inputs/single_leg_calf_raise/user_deviation.trace.json --reference outputs/single_leg_calf_raise/inputs/single_leg_calf_raise/reference.trace.json --out outputs/single_leg_calf_raise/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/single_leg_calf_raise/template/user.phases.json` 与 `outputs/single_leg_calf_raise/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="single_leg_calf_raise"`、`variant_id="single_leg_calf_raise_excel_v1"`、`view="side"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `heel_low` | 仅降低顶端脚跟点29高度，其他点保持 | heel_lift 顶端相似分下降，提示脚跟抬起较少。 | synthetic_then_real |
| `knee_bounce` | 上升期加入明显屈膝再伸膝 | support_knee 产生去程差异；不把弹起当更高质量。 | synthetic_then_real |
| `foot_hidden` | 脚跟29在顶端低可见度 | 该指标为未知；不得把零高度或零误差计入总分。 | synthetic_then_real |
| `other_foot` | 另一脚触地但支撑腿轨迹相同 | 现有可见特征可能同分；报告保留 other_foot_contact 未实现，不宣称已查出借力。 | real_required |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 23 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
