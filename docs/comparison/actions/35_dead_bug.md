# 35 · 死虫式

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/dead_bug.json) · [专项代码](../../../src/movesight/handoff/actions/dead_bug.py)

> 对应 Excel「动作分类」第 36 行，分类：躯干 · 腹部。唯一入口：`dead_bug`。

## 1. 版本与本次实现边界

**采用的参考版本：** 仰卧对侧手腿交替伸展，本版固定先左臂+右腿，再右臂+左腿；先做另一侧需显式改阶段顺序及参考版本。

Excel 观察要求：斜侧能见双手双脚，侧面辅助观察躯干。
做成同侧手腿，伸展时骨盆明显旋转或腰部明显拱起。

Excel 参考原文：仰卧，对侧手腿交替伸展。仰卧，双臂向上，双侧髋膝屈曲抬起，躯干稳定。一侧手臂与对侧腿向外伸展，到参考范围后还原并换侧。对侧手腿伸出且稳定返回。完整双侧示范各做一遍。
伸展范围以能维持躯干稳定的参考为准。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `oblique`：** 仰卧斜侧略抬高机位，双手双脚和双髋都能区分，防止远侧肢体被近侧完全挡住；左右点按练习者解剖侧。

**补充机位：** 正侧面补腰部轮廓与垫面，单独核查是否拱腰。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、13 左肘、14 右肘、23 左髋、24 右髋、25 左膝、26 右膝、27 左踝、28 右踝。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 左大臂、右大臂、左小腿、右小腿、骨盆代理区、躯干代理区。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个左右交替组。输出目录 `outputs/dead_bug` 请使用新路径。

```powershell
python scripts/verify_42.py --action dead_bug --auto --examples outputs/dead_bug/inputs --out outputs/dead_bug/check.json
python run_handoff.py stages --action dead_bug --trace outputs/dead_bug/inputs/dead_bug/user_deviation.trace.json --out outputs/dead_bug/user.trace.json
python run_handoff.py stages --action dead_bug --trace outputs/dead_bug/inputs/dead_bug/reference.trace.json --out outputs/dead_bug/reference.trace.json
python run_handoff.py compare --action dead_bug --user outputs/dead_bug/user.trace.json --reference outputs/dead_bug/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dead_bug/auto.json
```

打开 `outputs/dead_bug/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 左臂右腿伸出 → 左臂右腿终点 → 回中 → 右臂左腿伸出 → 右臂左腿终点 → 还原

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出左右交替的一组动作，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 双臂向上、双髋膝屈曲抬起，人工确认左右。 |
| `extend_lr` | 左臂右腿伸出 | 左臂向头侧伸展，右腿伸远；右臂左腿保留起始姿势。 |
| `target_lr` | 左臂右腿终点 | 对侧组合达到本版范围，躯干稳定。 |
| `reset` | 回中 | 左臂右腿回到起始，准备换侧。 |
| `extend_rl` | 右臂左腿伸出 | 右臂与左腿伸远，另外一对留在起点。 |
| `target_rl` | 右臂左腿终点 | 第二个对侧组合达到本版范围。 |
| `finish` | 还原 | 右臂左腿受控返回，双侧循环完成。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `left_arm` · 左上臂相对躯干角<br>左大臂 | 点：23 左髋、11 左肩、13 左肘。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>同名阶段比较左上臂轨迹，extend_lr 应变化、extend_rl 应较稳定；不把左右自动互换。 | * | 2 | 5.0 / 30.0 degree |
| `right_arm` · 右上臂相对躯干角<br>右大臂 | 点：24 右髋、12 右肩、14 右肘。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>右侧与 extend_rl/target_rl 对应；时序标签不能替代实际轨迹。 | * | 2 | 5.0 / 30.0 degree |
| `left_knee` · 左腿伸展代理<br>左小腿 | 点：23 左髋、25 左膝、27 左踝。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>左腿在右臂动作阶段伸展，左膝角随伸腿改变；屈膝版本仍以参考为准。 | * | 2 | 5.0 / 30.0 degree |
| `right_knee` · 右腿伸展代理<br>右小腿 | 点：24 右髋、26 右膝、28 右踝。θ=∠(a,b,c)，二维角，单位°；坐标先按画幅宽高校正。<br>右腿与左臂组合，分别保留阶段证据。 | * | 2 | 5.0 / 30.0 degree |
| `pelvis_level` · 左右髋投影高度差<br>骨盆代理区 | 点：23 左髋、24 右髋。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>髋点高度差作为整体晃动/旋转的有限代理，不能证明腰背贴垫。 | * | 1 | 0.04 / 0.35 torso_length |
| `torso_stability` · 阶段内肩髋相对高度波动<br>躯干代理区 | 点：11 左肩、23 左髋。σ=std((y_b−y_a)/L)，对整个适用阶段的原始帧计算。<br>每个手腿伸展段检查肩髋相对高度的波动；因尺度归一只描述投影变化。 | extend_lr, extend_rl | 1 | 0.02 / 0.18 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 左上臂相对躯干角 | 左臂与参考角度较小，核对是否该在这一阶段伸出左臂。 | 左臂与参考角度较大，检查伸展方向和幅度。 |
| 右上臂相对躯干角 | 右臂角度小于参考，检查本阶段的伸展侧。 | 右臂角度大于参考，核对右侧伸展范围。 |
| 左腿伸展代理 | 左膝比参考更屈，查看是否应伸出左腿。 | 左膝比参考更伸，检查是否在不该伸腿的阶段伸出了左腿。 |
| 右腿伸展代理 | 右膝比参考更屈，查看左臂伸出时右腿的范围。 | 右膝比参考更伸，检查是否伸错侧或超出范围。 |
| 左右髋投影高度差 | 左髋相对右髋更低，检查伸展时骨盆是否偏移。 | 左髋相对右髋更高，先缩小伸展范围并稳定姿态。 |
| 阶段内肩髋相对高度波动 | 肩髋高度波动较小，保持当前控制。 | 肩髋相对高度波动较大，检查是否伴随身体摇晃。 |

**本动作特别说明：** 可定位对侧臂腿伸展、回中及换侧，比较 25% 行程时差。错误配对的完整分类和节奏标准还需标注，脊柱贴垫需补拍或提供接触证据。

## 6. 专项检查和证据边界

### 可计算的 4 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dead_bug.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 左臂右腿伸出 | 左上臂与右膝伸展四分之一行程时差<br>`left_arm_right_knee_lag25_extend_lr` | 正值表示左臂落后右膝，结合原帧核对对侧关系。 |
| 右臂左腿伸出 | 右上臂与左膝伸展四分之一行程时差<br>`right_arm_left_knee_lag25_extend_rl` | 正值表示右臂落后左膝，结合原帧核对对侧关系。 |
| 左臂右腿终点 | 左臂伸出终点右膝角减左膝角<br>`right_knee_left_knee_gap_target_lr` | 核实左臂伸展时右膝是否相对更伸展。 |
| 右臂左腿终点 | 右臂伸出终点左膝角减右膝角<br>`left_knee_right_knee_gap_target_rl` | 核实右臂伸展时左膝是否相对更伸展。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `contralateral_sequence` | 自动判定“左臂右腿→回中→右臂左腿”的顺序及同侧错误 | 自动分段已查找左臂右腿、回中、右臂左腿的顺序。还需左右腕踝事件与同侧错误样本，核验各类错误的判别。 | `not_implemented`；`src/movesight/handoff/actions/dead_bug.py` |
| `lumbar_arch` | 判断腰部拱起及背部贴垫 | 侧面腰背轮廓、垫面和额外腰部点；33点没有腰椎曲线。 | `not_implemented`；`src/movesight/handoff/actions/dead_bug.py` |
| `limb_reach` | 真正的全臂/全腿伸展范围与离地间隙 | 清晰手腕脚踝、地面标定和多视角；当前上臂/膝角只覆盖部分伸展特征。 | `not_implemented`；`src/movesight/handoff/actions/dead_bug.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/dead_bug.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/dead_bug.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/35_dead_bug.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dead_bug --out outputs/dead_bug/template
python run_handoff.py compare --action dead_bug --user outputs/dead_bug/inputs/dead_bug/user_deviation.trace.json --reference outputs/dead_bug/inputs/dead_bug/reference.trace.json --out outputs/dead_bug/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dead_bug/template/user.phases.json` 与 `outputs/dead_bug/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="dead_bug"`、`variant_id="dead_bug_excel_v1"`、`view="oblique"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `same_side` | extend_lr 中改成左臂+左腿，其他标签保持 | 左/右膝指标与参考不符；不能把阶段名当作已正确配对的证明。 | synthetic_then_real |
| `swap_order` | 先右臂左腿却沿用现有阶段名 | 对应侧轨迹下降；不允许自动镜像换侧凑分。 | synthetic_then_real |
| `pelvis_shift` | 只改变伸出阶段双髋高度差 | pelvis_level 定位该伸展阶段。 | synthetic_then_real |
| `arch_without_joint_change` | 腰部拱起但肩髋点接近 | 当前可能同分，lumbar_arch 必须写为无法由现有证据确认。 | real_required |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 36 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
