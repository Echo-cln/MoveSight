# 38 · 坐姿高位下拉

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/lat_pulldown.json) · [专项代码](../../../src/movesight/handoff/actions/lat_pulldown.py)

> 对应 Excel「动作分类」第 39 行，分类：躯干 · 背部。唯一入口：`lat_pulldown`。

## 1. 版本与本次实现边界

**采用的参考版本：** 坐姿正握、胸前高位下拉，固定大腿垫；握宽、握法和落点按同版参考，颈后版不纳入。

Excel 观察要求：斜前看横杆和双肘，侧面补拍躯干。
大幅后仰借力、横杆拉至颈后或快速弹回。

Excel 参考原文：胸前下拉，坐姿，正握。坐稳，大腿垫固定，双手正握，双臂向上接近伸直。肘向下带动横杆拉至上胸前，再受控放回头顶上方。横杆到达胸前参考位置，再还原，躯干保持所选参考角度。
宽度与握法先按同版参考。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `oblique`：** 胸前斜前固定机位，双手双肘和横杆全程入镜，双肩髋可见；上方留足伸臂空间。

**补充机位：** 左侧侧拍核对躯干后仰及横杆在胸前而非颈后。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、13 左肘、14 右肘、15 左腕、16 右腕、23 左髋、24 右髋。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左小臂、右小臂、左大臂、右大臂、躯干代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/lat_pulldown` 请使用新路径。

```powershell
python scripts/verify_42.py --action lat_pulldown --auto --examples outputs/lat_pulldown/inputs --out outputs/lat_pulldown/check.json
python run_handoff.py stages --action lat_pulldown --trace outputs/lat_pulldown/inputs/lat_pulldown/user_deviation.trace.json --out outputs/lat_pulldown/user.trace.json
python run_handoff.py stages --action lat_pulldown --trace outputs/lat_pulldown/inputs/lat_pulldown/reference.trace.json --out outputs/lat_pulldown/reference.trace.json
python run_handoff.py compare --action lat_pulldown --user outputs/lat_pulldown/user.trace.json --reference outputs/lat_pulldown/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/lat_pulldown/auto.json
```

打开 `outputs/lat_pulldown/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 去程 → 目标端 → 回程 → 完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 双臂在头顶上方接近伸直，坐姿稳。 |
| `outbound` | 去程 | 双肘向下带动横杆下降。 |
| `target` | 目标端 | 达到本版上胸前落点。 |
| `return` | 回程 | 受控伸臂把横杆放回。 |
| `finish` | 完成 | 回到头顶伸臂起点。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `left_elbow` · 左肘下拉屈曲<br>左小臂 | 点：11 左肩、13 左肘、15 左腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>比较左侧下拉屈肘与还原伸肘。 | * | 3 | 5.0 / 30.0 degree |
| `right_elbow` · 右肘下拉屈曲<br>右小臂 | 点：12 右肩、14 右肘、16 右腕。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>右侧单独评估。 | * | 3 | 5.0 / 30.0 degree |
| `left_wrist_height` · 左腕相对肩高度<br>左大臂 | 点：15 左腕、11 左肩。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>腕高于肩的归一高度，与本版杆落点相关但不等于杆至胸距离。 | * | 1 | 0.04 / 0.35 torso_length |
| `right_wrist_height` · 右腕相对肩高度<br>右大臂 | 点：16 右腕、12 右肩。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>右腕高度独立于左侧。 | * | 1 | 0.04 / 0.35 torso_length |
| `elbow_asymmetry` · 双肘角度差<br>躯干代理区 | 点：11 左肩、13 左肘、15 左腕、12 右肩、14 右肘、16 右腕。Δθ=∠(a,b,c)−∠(d,e,f)，保留左右符号。<br>左肘角减右肘角，逐阶段追踪不对称。 | * | 2 | 5.0 / 30.0 degree |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 左肘下拉屈曲 | 左肘更屈，核对下拉终点和握宽。 | 目标端左肘仍较伸，左侧拉下幅度较少。 |
| 右肘下拉屈曲 | 右肘更屈，核对右侧终点。 | 目标端右肘较伸，右侧下拉幅度较少。 |
| 左腕相对肩高度 | 左腕相对肩更低，查看下拉是否超过目标落点。 | 目标端左腕仍更高，检查下拉范围。 |
| 右腕相对肩高度 | 右腕相对肩更低，核对目标落点。 | 右腕相对肩更高，查看右侧下拉范围。 |
| 双肘角度差 | 左肘相对右肘更屈，注意两侧动作一致。 | 左肘相对右肘更伸，查看左侧是否落后。 |

**本动作特别说明：** 胸前/颈后的分界涉及深度和横杆位置；不能凭单目肩肘腕角度强行下结论。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/lat_pulldown.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 去程 | 双腕相对肩部下拉四分之一行程时差<br>`left_wrist_height_right_wrist_height_lag25_outbound` | 正值表示左腕较晚达到该进度，核对两侧下拉同步性。 |
| 目标端 | 下拉终点左右肘角差峰值<br>`left_elbow_right_elbow_gap_target` | 检查两侧屈肘是否一致，横杆相对胸部位置需另核验。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `bar_front_or_back` | 横杆是否在胸前及具体触达位置 | 横杆检测、头胸轮廓或同步侧视；单张斜前骨架不能判前后深度。 | `not_implemented`；`src/movesight/handoff/actions/lat_pulldown.py` |
| `trunk_lean` | 躯干明显后仰借力 | 可靠侧面躯干相对大腿角/速度，或可验证3D；当前主视图不将斜前角度当真实后仰。 | `not_implemented`；`src/movesight/handoff/actions/lat_pulldown.py` |
| `seat_thigh_pad` | 坐姿、大腿垫固定和握宽/握法 | 座椅与垫子物体点、手部近景、机器元数据。 | `not_implemented`；`src/movesight/handoff/actions/lat_pulldown.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/lat_pulldown.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/lat_pulldown.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/38_lat_pulldown.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action lat_pulldown --out outputs/lat_pulldown/template
python run_handoff.py compare --action lat_pulldown --user outputs/lat_pulldown/inputs/lat_pulldown/user_deviation.trace.json --reference outputs/lat_pulldown/inputs/lat_pulldown/reference.trace.json --out outputs/lat_pulldown/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/lat_pulldown/template/user.phases.json` 与 `outputs/lat_pulldown/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="lat_pulldown"`、`variant_id="lat_pulldown_excel_v1"`、`view="oblique"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `left_limited` | 左腕目标端偏高，左肘更伸 | 左侧幅度下降并说明目标端手腕/肘差异。 | synthetic_then_real |
| `unequal` | 双侧幅度一侧大一侧小 | 左右指标与差值显示方向，不相互抵消。 | synthetic_then_real |
| `neck_back` | 横杆走颈后但骨架投影近似 | 必须由 bar_front_or_back 补证，现有分数不能证明胸前版本正确。 | real_required |
| `top_cutoff` | 顶部手腕出画 | 关键范围未知，建议增大上方拍摄空间。 | synthetic_then_real |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 39 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
