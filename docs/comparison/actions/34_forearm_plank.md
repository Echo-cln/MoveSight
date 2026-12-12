# 34 · 前臂平板支撑

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/forearm_plank.json) · [专项代码](../../../src/movesight/handoff/actions/forearm_plank.py)

> 对应 Excel「动作分类」第 35 行，分类：躯干 · 腹部。唯一入口：`forearm_plank`。

## 1. 版本与本次实现边界

**采用的参考版本：** 前臂和脚尖支撑的等长保持；高位直臂平板另列参考。以一个稳定保持窗口为记录单位，自动记录候选保持时长，实际有效性须人工复核。

Excel 观察要求：正侧面全身，双肩、髋、脚踝和地面可见。
髋持续下沉或抬高，或支撑姿态失稳。

Excel 参考原文：俯卧位，前臂与脚尖支撑。双肘大致位于双肩下方，以前臂与脚尖支撑。进入肩—髋—踝大致成线的姿势并保持。任务结束后受控退出。有效保持从姿态稳定开始记录。
属于保持动作，以稳定时段为记录单位。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `side`：** 左侧正侧全身，肩、肘、腕、髋、膝、踝和脚尖完整入镜；地面可见且相机固定。

**补充机位：** 斜前补左右支撑与骨盆旋转；侧面报告不能推断正面旋转。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

**本配置关键点：** 11 左肩、13 左肘、23 左髋、27 左踝。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 躯干代理区、骨盆代理区、左大臂。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个保持时段。输出目录 `outputs/forearm_plank` 请使用新路径。

```powershell
python scripts/verify_42.py --action forearm_plank --auto --examples outputs/forearm_plank/inputs --out outputs/forearm_plank/check.json
python run_handoff.py stages --action forearm_plank --trace outputs/forearm_plank/inputs/forearm_plank/user_deviation.trace.json --out outputs/forearm_plank/user.trace.json
python run_handoff.py stages --action forearm_plank --trace outputs/forearm_plank/inputs/forearm_plank/reference.trace.json --out outputs/forearm_plank/reference.trace.json
python run_handoff.py compare --action forearm_plank --user outputs/forearm_plank/user.trace.json --reference outputs/forearm_plank/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/forearm_plank/auto.json
```

打开 `outputs/forearm_plank/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

进入 → 稳定保持 → 退出

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出稳定保持窗口，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `enter` | 进入 | 从准备姿势进入前臂支撑；人工标至稳定姿势之前，不计稳定评分。 |
| `hold` | 稳定保持 | 人工选择稳定开始到姿态结束的连续窗口；所有当前数值指标仅在此阶段比较。 |
| `exit` | 退出 | 受控退出；用于完整记录，不与保持段混算。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `body_line` · 髋到肩踝连线偏离<br>躯干代理区 | 点：11 左肩、23 左髋、27 左踝。d=dist(p_b,line(p_a,p_c))/L，非负；仅表示偏离大小。<br>保持段每帧的髋到肩踝线垂距/L；平均偏差外必须保留最差帧，不能只看首帧。 | hold | 4 | 0.04 / 0.35 torso_length |
| `hip_height` · 髋相对肩高度<br>骨盆代理区 | 点：23 左髋、11 左肩。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>结合 body_line 区分可见髋高低，保留有符号差值。 | hold | 2 | 0.04 / 0.35 torso_length |
| `shoulder_elbow` · 肩肘水平对位<br>左大臂 | 点：11 左肩、13 左肘。x=(x_a−x_b)/L；正号表示a比b更靠图像右侧。<br>肩和肘的水平偏差/L，与相同图像朝向的参考比较；不能自动解释为前/后，需看朝向。 | hold | 2 | 0.04 / 0.35 torso_length |
| `hip_stability` · 保持段髋高波动<br>骨盆代理区 | 点：23 左髋、11 左肩。σ=std((y_b−y_a)/L)，对整个适用阶段的原始帧计算。<br>计算整个 hold 段髋相对肩高度的标准差，与参考波动比较；独立于逐帧时间对齐。 | hold | 2 | 0.015 / 0.15 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 髋到肩踝连线偏离 | 髋偏离参考基准线更少，继续保持与所选参考一致的姿态。 | 保持段髋偏离肩踝线更大，查看该帧是否下沉或抬高。 |
| 髋相对肩高度 | 髋相对肩比参考更低，尝试恢复参考身体排列。 | 髋相对肩比参考更高，核对是否抬臀。 |
| 肩肘水平对位 | 肩相对肘的水平位置偏向图像左侧，核对支撑点。 | 肩相对肘的水平位置偏向图像右侧，核对支撑点。 |
| 保持段髋高波动 | 保持段髋高波动较小，继续稳定保持；不据此增加额外奖励。 | 保持段髋高波动较大，先稳定支撑再延长时间。 |

**本动作特别说明：** 平板支撑看稳定保持秒数和姿态变化。自动分段可检出候选保持窗，进入和退出不计入保持时长。实际失稳中断判据仍需教师标定。

## 6. 专项检查和证据边界

### 可计算的 3 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/forearm_plank.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 稳定保持 | 保持段髋部有符号偏移峰值<br>`hip_sag_peak_hold` | 正值表示髋位于肩踝连线下方，负值表示在上方。 |
| 稳定保持 | 保持段髋肩相对高度波动范围<br>`hip_height_range_hold` | 回看髋部相对肩最高和最低的两帧。 |
| 稳定保持 | 保持段肩肘水平间距波动范围<br>`shoulder_elbow_range_hold` | 对比保持时肩相对肘的位置变化。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `valid_hold_duration` | 从连续视频自动识别有效保持起止、失稳中断与秒数 | 自动分段已提供 hold 边界及候选时长。失稳、中断及恢复的有效性仍需稳定阈值、迟滞规则和教师标注。 | `not_implemented`；`src/movesight/handoff/actions/forearm_plank.py` |
| `ground_contact` | 确认前臂和脚尖真实接触、膝未落地 | 地面/身体轮廓与接触事件，必要时压力证据。 | `not_implemented`；`src/movesight/handoff/actions/forearm_plank.py` |
| `pelvis_rotation` | 识别正面骨盆旋转及左右支撑不均 | 斜前/正面同步视频，不能由单侧直线得出。 | `not_implemented`；`src/movesight/handoff/actions/forearm_plank.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/forearm_plank.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/forearm_plank.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/34_forearm_plank.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action forearm_plank --out outputs/forearm_plank/template
python run_handoff.py compare --action forearm_plank --user outputs/forearm_plank/inputs/forearm_plank/user_deviation.trace.json --reference outputs/forearm_plank/inputs/forearm_plank/reference.trace.json --out outputs/forearm_plank/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/forearm_plank/template/user.phases.json` 与 `outputs/forearm_plank/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="forearm_plank"`、`variant_id="forearm_plank_excel_v1"`、`view="side"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `sag_midway` | 只在 hold 中间部分降低髋23 | body_line/hip_height 下降并保留中段最差帧，不能因首尾标准而漏报。 | synthetic_then_real |
| `sway` | 髋高周期波动但平均位置相同 | hip_stability 明显下降。 | synthetic_then_real |
| `short_hold` | 同一姿态保持2秒对比10秒 | 姿态相似度可能一致；不得声称有效时长同样达标，时长单独报告。 | synthetic_then_real |
| `no_hold` | 只有 enter 和 exit 无 hold | 关键阶段缺失，拒绝发出保持分。 | synthetic_then_real |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 35 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
