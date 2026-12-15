# 26 · 坐姿器械髋外展

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md) · [配置](../../../configs/handoff/actions/seated_hip_abduction.json) · [专项代码](../../../src/movesight/handoff/actions/seated_hip_abduction.py)

> 对应 Excel「动作分类」第 27 行，分类：下肢。唯一入口：`seated_hip_abduction`。

## 1. 版本与本次实现边界

**采用的参考版本：** 坐姿器械髋外展，大腿外侧贴垫，从双腿靠近的设定起点向外开；记录机器初始开度和座位。

Excel 观察要求：正面看双膝开合是否同步，斜侧看骨盆和躯干是否随动作摇摆。

Excel 参考原文：坐稳，将大腿外侧贴住衬垫。从双腿靠近的设定起点向外打开至参考范围，停稳后受控合回。

**1.1 已接入**　统一视频点位、自动分段或人工标注、同阶段特征比较、可见性掩码、区域差异、工程演示分与中文提示。第 6 节列出本动作可运行的专项检查。

**验证进度**　原配置的 `configured` 表示通用指标可运行，`prototype` 表示可用 `demo` 生成代表性演示。真实视频准确率、完整扩展判断及教师评分标定仍待验证。

## 2. 从哪个角度拍、看哪些点与区域

**主机位 `front`：** 正面固定机位，双肩、双髋、双膝、双踝可见，避开机器扶手遮挡；镜头高度与骨盆接近。

**补充机位：** 斜侧辅助观察躯干前倾及骨盆离座，不能直接与正面参考计算同一组2D特征。

用户与参考必须使用相同视图、相同画面朝向和同一变式；当前配置只接受主机位。补拍画面用于后续检查，不自动把两个视频合成三维。

**本配置关键点：** 11 左肩、12 右肩、23 左髋、24 右髋、25 左膝、26 右膝。

这些点的“左右”均为练习者自身左右。肩/髋是模型的关节位置估计，不能当成胸骨、肩胛、腰椎或接触面。使用归一距离时，尺度 L 来自可见双肩/双髋中点间距；侧面远侧遮挡时采用可见同侧肩髋长度并记录尺度来源。尺度太小或点置信度不足时输出未知。

**评分区域：** 骨盆代理区、左大腿、右大腿。局部区域由这些骨段生成几何带状/多边形代理；区域 IoU 只提供可视解释，不证明真实人体表面重合，也不默认加入总分。

## 3. 如何分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/seated_hip_abduction` 请使用新路径。

```powershell
python scripts/verify_42.py --action seated_hip_abduction --auto --examples outputs/seated_hip_abduction/inputs --out outputs/seated_hip_abduction/check.json
python run_handoff.py stages --action seated_hip_abduction --trace outputs/seated_hip_abduction/inputs/seated_hip_abduction/user_deviation.trace.json --out outputs/seated_hip_abduction/user.trace.json
python run_handoff.py stages --action seated_hip_abduction --trace outputs/seated_hip_abduction/inputs/seated_hip_abduction/reference.trace.json --out outputs/seated_hip_abduction/reference.trace.json
python run_handoff.py compare --action seated_hip_abduction --user outputs/seated_hip_abduction/user.trace.json --reference outputs/seated_hip_abduction/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/seated_hip_abduction/auto.json
```

打开 `outputs/seated_hip_abduction/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

起始 → 去程 → 目标端 → 回程 → 完成

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

如使用人工标注，请选择一次完整动作或一个保持窗口。每段写原始 `start_frame` / `end_frame`，闭区间、依次排列、互不重叠；两个视频分别标注，不照抄帧号、不以固定百分比假设动作已发生。

| 阶段 ID | 中文含义 | 可见起止/事件口径 |
|---|---|---|
| `ready` | 起始 | 双腿位于本版靠近起点且坐稳。 |
| `outbound` | 去程 | 双膝向外分开。 |
| `target` | 目标端 | 到达参考分开幅度并短暂停稳。 |
| `return` | 回程 | 双膝受控向内合回。 |
| `finish` | 完成 | 回到同一初始开度。 |

人工应先看参考和用户画面确认这些事件。缺阶段、阶段顺序错、关键点不可见时保留无法判断原因；不能把未完成去程的视频压缩成完整动作。相邻段边界使用下一帧开始，避免重复计入同一原始帧。

## 4. 拿什么和参考比，差异如何影响分数

设同阶段的用户指标为 u、参考指标为 r，保留有符号差值 δ=u−r，并用 |δ| 衡量对该参考的偏离。不是越大越好，也不是越小越好。阶段内按共用引擎对齐，阶段之间禁止跨越配对；同步峰值和稳定性使用整段原始时间计算。

| 指标 ID / 身体区域 | 计算与判断方法 | 适用阶段 | 演示权重 | 演示容差 / 严重偏差尺度 |
|---|---|---|---:|---|
| `knee_spread` · 双膝分开幅度<br>骨盆代理区 | 点：25 左膝、26 右膝。d=‖p_a−p_b‖/L，单位为躯干尺度。<br>双膝距离/L 是正面开合代理；不要把它称作真实髋外展角。 | * | 4 | 0.04 / 0.35 torso_length |
| `left_open` · 左膝相对同侧髋的横向位移<br>左大腿 | 点：25 左膝、23 左髋。x=(x_a−x_b)/L；正号表示a比b更靠图像右侧。<br>(x_25−x_23)/L，独立比较左侧膝相对髋的有符号横向位移。正面坐姿下大腿与骨盆横线的夹角容易接近0/180度并失去分辨力，因此不使用该投影夹角判断单侧开合。当前量只是投影开度，不是真实髋外展/内收角。 | * | 2 | 0.04 / 0.35 torso_length |
| `right_open` · 右膝相对同侧髋的横向位移<br>右大腿 | 点：26 右膝、24 右髋。x=(x_a−x_b)/L；正号表示a比b更靠图像右侧。<br>(x_26−x_24)/L，独立比较右侧膝相对髋的有符号横向位移。正面坐姿下大腿与骨盆横线的夹角容易接近0/180度并失去分辨力，因此不使用该投影夹角判断单侧开合。当前量只是投影开度，不是真实髋外展/内收角。 | * | 2 | 0.04 / 0.35 torso_length |
| `pelvis_level` · 左右髋高度差<br>骨盆代理区 | 点：23 左髋、24 右髋。h=(y_b−y_a)/L；图像y向下，h>0表示a高于b。<br>(y24-y23)/L；比较左右髋投影高度差的有符号变化。 | * | 2 | 0.04 / 0.35 torso_length |

**表内所有权重、容差和严重偏差尺度都标为 `pending_teacher_confirmation`。它们只是使接口、错误方向和评分链路可复现的工程演示值，不能作为老师定稿或已验证的健身标准。**

共用映射：`metric_score = 100 × clip(1 − max(0, |δ| − tolerance) / (bad_delta − tolerance), 0, 1)`。阶段内按证据聚合，指标跨适用阶段等权，再按上表相对权重归一汇总。误差在容差内不扣分，超过容差后连续下降，达到严重偏差尺度时该项为 0；因此不能直接把总分解读为“百分之多少正确”。

已观察指标不完整时只保留诊断结果，不把缺项当零误差或悄悄移除权重发出完整分。默认不发布正式百分制；显式 `--allow-provisional` 才允许显示带待标定标记的演示结果。60/70/80/90 的档位、低于60是否隐藏和97–99分的容差解释均须老师确认。

## 5. 给用户的提示与定位

输出应包含原始用户帧号/时间、参考帧号/时间、阶段、区域、指标值和差值。下表是配置中的提示模板；“比参考更高/更低”先描述观察，不自动升级成病理、损伤或发力结论。

| 指标 | 用户值较低时 | 用户值较高时 |
|---|---|---|
| 双膝分开幅度 | 双膝分开距离小于参考，目标端开度较少。 | 双膝开度大于参考，确认与本版目标一致。 |
| 左膝相对同侧髋的横向位移 | 左膝相对同侧髋的位置比参考更靠图像左侧；结合本阶段开/合方向核对该侧幅度。 | 左膝相对同侧髋的位置比参考更靠图像右侧；结合本阶段开/合方向核对该侧幅度。 |
| 右膝相对同侧髋的横向位移 | 右膝相对同侧髋的位置比参考更靠图像左侧；结合本阶段开/合方向核对该侧幅度。 | 右膝相对同侧髋的位置比参考更靠图像右侧；结合本阶段开/合方向核对该侧幅度。 |
| 左右髋高度差 | 左髋相对右髋比参考更低，先调整坐姿。 | 左髋相对右髋比参考更高，检查是否向一侧抬髋。 |

**本动作特别说明：** 当前“左右分别比较”已配置，精确的同时启动/同时到顶判据列在扩展入口，不能与对称幅度混为一项。 正面坐姿的大腿与髋横线可能几乎共线；本配置已用左右同侧膝髋横向位移代替退化角度。两段视频必须同为正面且保持一致的镜像约定。

## 6. 专项检查和证据边界

### 可计算的 3 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/seated_hip_abduction.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 去程 | 双膝外开四分之一行程时差<br>`left_open_right_open_lag25_outbound` | 正值表示左膝相对髋点较晚到达该行程，请复核左右机位。 |
| 去程 | 双膝外开四分之三行程时差<br>`left_open_right_open_lag75_outbound` | 比较接近目标处的两侧进度。 |
| 起始 → 目标端 | 起始到目标端的双膝距离变化<br>`knee_spread_change_target` | 对照正面投影的开度，核对同版起始设置。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待验证的完整判断 | 必须补充的证据 | 配置状态与修改位置 |
|---|---|---|
| `bilateral_onset` | 双膝开始外开和到达终点的真实时间差 | 第 6 节比较 25% 和 75% 行程的时差。确切起止时刻还需对齐前的双膝径向速度、变点事件及人工真值。 | `not_implemented`；`src/movesight/handoff/actions/seated_hip_abduction.py` |
| `seat_and_pads` | 臀部是否离座、大腿是否与外侧衬垫接触 | 座面/衬垫定位、人体轮廓与辅助侧面视频。 | `not_implemented`；`src/movesight/handoff/actions/seated_hip_abduction.py` |
| `trunk_compensation` | 前倾/后仰借力与器械弹回 | 斜侧视频和未归一化真实时间速度，不由正面髋点判断。 | `not_implemented`；`src/movesight/handoff/actions/seated_hip_abduction.py` |
| `true_hip_abduction_angle` | 测量真实髋外展/内收角并区分透视缩短 | 可靠俯视/多视角或可验证3D数据、骨盆坐标系；正面同侧膝髋水平位移只是投影开度。 | `not_implemented`；`src/movesight/handoff/actions/seated_hip_abduction.py` |

新增检查应返回结构化证据（检查ID、可判定性、输入证据、阶段、原始帧/时间、值与原因）。证据不足返回 unknown；不得伪造检测结果或对空结果加分。若未来纳入分数，先新增配置字段、老师标定和独立验证，不能只在提示里暗中扣分。

## 7. 维护与补充验证

| 文件 | 现有作用 | 下一步修改 |
|---|---|---|
| `configs/handoff/actions/seated_hip_abduction.json` | 动作元数据、机位、阶段、可计算指标与提示 | 老师确认后更新版本、阈值和权重；增指标须与引擎能力一致 |
| `src/movesight/handoff/actions/seated_hip_abduction.py` | `CHECKS` 定义与 `additional_checks(...)` 实际调用 | 在 `CHECKS` 中维护观测项。第 6 节的完整判断需补证据并验证后再启用 |
| `docs/comparison/actions/26_seated_hip_abduction.md` | 本动作方法、局限、验收依据 | 实现后同步“已完成/未完成”和证据来源 |
| `src/movesight/handoff/pipeline.py` | 共用验证、阶段配对、特征/评分和报告 | 通用能力在这里或对应共享模块扩展，避免为每个动作复制整条流程 |
| `tests/handoff/` | 框架验证入口 | 为本动作加真实/合成场景断言，先证明差异方向与未知处理正确 |

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action seated_hip_abduction --out outputs/seated_hip_abduction/template
python run_handoff.py compare --action seated_hip_abduction --user outputs/seated_hip_abduction/inputs/seated_hip_abduction/user_deviation.trace.json --reference outputs/seated_hip_abduction/inputs/seated_hip_abduction/reference.trace.json --out outputs/seated_hip_abduction/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/seated_hip_abduction/template/user.phases.json` 与 `outputs/seated_hip_abduction/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
两个 trace 都填 `action_id="seated_hip_abduction"`、`variant_id="seated_hip_abduction_excel_v1"`、`view="front"`，并使用相同 `facing`。每个原始帧保留33个点位槽，遮挡点用 null 或低可见度，不删槽位、不把0坐标当缺失。

应逐项完成的验收场景：

| 场景 | 修改或采样方法 | 应出现的结果 | 证据类型 |
|---|---|---|
| identity | 用同一份合法 trace 同时作为用户和参考 | 几何差为0；在完整证据及允许演示时应为100。不是动作正确性验证。 | synthetic |
| `left_short` | 仅左侧外开终点减少 | left_open（左膝髋横向位移）和 knee_spread 产生差异，右侧不应被对称平均抹平。 | synthetic_then_real |
| `hip_hike` | 抬高左髋23 | pelvis_level 提示左侧髋高差。 | synthetic_then_real |
| `timing_only` | 左腿晚0.3秒但两侧幅度相同 | 当前阶段曲线可能给出差异，但不能宣称已完成 onset 同步检测。 | synthetic_then_real |
| `far_leg_missing` | 右膝26在顶点丢失 | 右侧和双膝指标未知；不得用左腿结果代替。 | synthetic_then_real |
| `same_total_gap_asymmetric` | 固定骨盆，左膝比参考多向外0.1L，右膝比参考少向外0.1L，使总膝距保持相同 | 双膝间距指标可相同，但左/右膝相对髋横向位移都应产生非零差异，不能被总膝距或退化的180度投影角掩盖。 | synthetic_then_real |

真人验收至少包含：老师认可参考、同目标合格用户、每种典型偏差、遮挡/出画、机位不匹配。按人划分校准与验证，记录原始视频/参考版本及人工阶段；不能用同一条合成轨迹生成器同时证明准确率。验收只记录实际运行的结果，未测项保持未测。

### 已运行的退化投影回归检查

`tests/handoff/test_seated_hip_projection.py` 构造正面髋、膝近乎共线的样本：左侧多开、右侧少开，总膝距不变。旧的左右投影角仍为180°，新指标分别保留非零差异并降低对应相似分。该测试已通过，只证明几何分辨力，不表示真人动作准确率已验证。

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests/handoff -p test_seated_hip_projection.py -v
```

采集与元数据约定：两段视频都是正面，`facing="front"`、`visible_side="both"`，镜像约定一致。

## 8. 来源与判断性质

- 动作名称、练法和观察要求：用户 Excel「动作分类」第 27 行；原始文字保留在本配置的 `source` 字段。
- 点位索引：MediaPipe Pose Landmarker 官方33点约定；见[点位与人体区域说明](../01_LANDMARKS_REGIONS.md)。共用方法见[阶段比较](../02_PHASE_SIMILARITY.md)与[评分报告](../03_SCORING_REPORT.md)。
- 本页阶段标注口径、投影特征、权重、阈值和提示映射：比较模块的工程方案，尚未经老师确认或真人数据标定。
