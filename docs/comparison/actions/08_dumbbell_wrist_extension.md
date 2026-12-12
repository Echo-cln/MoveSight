# 08. 哑铃腕伸举

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_wrist_extension`；参考版本：`dumbbell_wrist_extension_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 9 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_wrist_extension.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_wrist_extension.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

前臂撑凳，掌心向下。掌心向下，前臂稳定支撑，手腕伸出凳沿并处于中立位。先缓慢屈腕下放，再用腕伸带动手背抬回中立位。手背从低点抬回起始位，前臂保持稳定。

**本项判断设计：** Excel 本版要求掌心向下、前臂撑凳；缓慢屈腕下放后以腕伸回到腕中立，并非任意腕部摆动。当前腕角是 33 点可提供的粗代理，可用于接通框架；可靠的掌屈/背伸分类需要 hand 扩展。不能凭无符号角给出“方向正确”的结论。

Excel 观察要求：侧面近景，补斜上方确认掌向。
抬肘或抬前臂，手腕动作被快甩或借力替代。

## 2. 怎么拍，哪些机位不能混比

默认左侧腕侧面拍摄，掌心向下；高分辨率画面需看清左肘、腕、食指点，还保留肩髋用于尺度。只有手部特写而无躯干时，本版归一化指标不完整。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜上近景确认掌向和手指握持；要实现可靠腕专项，后续接入手部关键点和局部尺度，不必强迫全身入镜。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 肘角稳定关系 |
| 13 | 左肘 | 前臂—手部投影角代理、肘角稳定关系、前臂两端相对高度、肘部垂直稳定性 |
| 15 | 左腕 | 前臂—手部投影角代理、肘角稳定关系、前臂两端相对高度 |
| 19 | 左食指点 | 前臂—手部投影角代理 |
| 23 | 左髋 | 肘部垂直稳定性 |

身体区域：左小臂（13—15）；左大臂（11—13）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_wrist_extension` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_wrist_extension --auto --examples outputs/dumbbell_wrist_extension/inputs --out outputs/dumbbell_wrist_extension/check.json
python run_handoff.py stages --action dumbbell_wrist_extension --trace outputs/dumbbell_wrist_extension/inputs/dumbbell_wrist_extension/user_deviation.trace.json --out outputs/dumbbell_wrist_extension/user.trace.json
python run_handoff.py stages --action dumbbell_wrist_extension --trace outputs/dumbbell_wrist_extension/inputs/dumbbell_wrist_extension/reference.trace.json --out outputs/dumbbell_wrist_extension/reference.trace.json
python run_handoff.py compare --action dumbbell_wrist_extension --user outputs/dumbbell_wrist_extension/user.trace.json --reference outputs/dumbbell_wrist_extension/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_wrist_extension/auto.json
```

打开 `outputs/dumbbell_wrist_extension/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

腕中立起点 → 向低点下放 → 低点转折 → 回到中立 → 腕回起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `neutral_start` | 腕中立起点 | 前臂稳定撑凳，掌心向下；手伸出凳沿，腕位中立。 |
| `lower` | 向低点下放 | 缓慢屈腕下放，不要用肘带动整条前臂。 |
| `bottom` | 低点转折 | 按照参考腕部活动终点标帧；不是让哑铃达到固定地面高度。 |
| `return` | 回到中立 | 以腕伸带动手/手背返回；不是继续抬到未定义的极端角度。 |
| `finish` | 腕回起点 | 回到与初始相同的腕中立位，前臂仍有支撑。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 前臂—手部投影角代理 / `left_forearm` | `[13, 15, 19]`，`angle` | 0.50 | 5 / 30 degree | * |
| 肘角稳定关系 / `left_upper_arm` | `[11, 13, 15]`，`angle` | 0.20 | 4 / 25 degree | * |
| 前臂两端相对高度 / `left_forearm` | `[13, 15]`，`vertical_offset` | 0.15 | 0.02 / 0.2 torso_length | * |
| 肘部垂直稳定性 / `left_upper_arm` | `[13, 23]`，`stability` | 0.15 | 0.01 / 0.1 torso_length | lower, return |

### `wrist_proxy` — 前臂—手部投影角代理

计算：夹角 ∠ABC（度，0–180）。∠肘—腕—食指是粗略手腕弯曲代理，只有一个远端点；0..180 的无符号角不能独立区分掌屈/背伸。
用户数值小于参考时：前臂与手部夹角小于参考；结合掌向和所处阶段确认偏差方向。
用户数值大于参考时：前臂与手部夹角大于参考；结合掌向和阶段核对是否只动前臂。

### `elbow_angle` — 肘角稳定关系

计算：夹角 ∠ABC（度，0–180）。腕练习里肘角应接近所选参考轨迹；它不证明接触面仍承重。
用户数值小于参考时：肘角比参考更小；检查是否用屈肘参与动作。
用户数值大于参考时：肘角比参考更大；检查前臂是否离开原支撑位置。

### `forearm_height` — 前臂两端相对高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。比较肘腕竖直差/躯干尺度；前臂整体平移可能不改变这个量。
用户数值小于参考时：肘相对腕更低；核对前臂倾斜和拍摄方向。
用户数值大于参考时：肘相对腕更高；核对是否抬肘改变前臂位置。

### `elbow_stability` — 肘部垂直稳定性

计算：阶段内 std[(y_B−y_A)/L]（至少多个有效帧）。阶段内肘髋归一高度差的标准差；必须多个原始帧，不能用单帧假装稳定性。
用户数值小于参考时：本阶段肘部相对髋的垂直波动小于参考；仅说明代理更稳定。
用户数值大于参考时：肘部相对髋的垂直波动大于参考；请固定前臂后完成腕部动作。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_wrist_extension.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 腕中立起点 → 低点转折 | 掌心向下版本的手腕投影转角变化<br>`wrist_turn_change_bottom` | 画面顺时针方向为正，实际腕伸方向需由手背和掌面确认。 |
| 向低点下放 | 前臂竖向高度差波动范围<br>`forearm_height_range_lower` | 核对下放过程是否伴随前臂抬起，支撑接触要另行验证。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `signed_wrist_flexion` | 可靠区分腕屈与腕伸方向，并使用局部前臂/手掌尺度。 | 至少肘、腕、多个掌指关键点、掌面法向/侧面朝向；手部近景与置信度校验。 |
| `palm_orientation` | 核验掌心向下，排除相反握向动作。 | 手掌/手背可视证据与人工标注，普通全身点不够。 |
| `support_and_grip` | 确认前臂贴凳、手指未松开导致哑铃滚动。 | 凳面和前臂分割/接触线、手指关节及哑铃跟踪；握力大小还需力传感。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_wrist_extension.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_wrist_extension.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_wrist_extension` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：保持前臂不动，只改变腕—食指方向，wrist_proxy 应变化，肘角指标保持。
2. 合成：只抬动前臂，elbow_angle/forearm_height/elbow_stability 至少对应发生变化；不能把整臂移动算作完整腕动作。
3. 边界：食指点不可见、手过小或帧里无肩髋，不能输出完整演示分。
4. 真实待采：掌心向上与向下、腕屈与腕伸的成对近景；验证无符号角歧义与 hand 扩展。
5. 真实待采：前臂离凳、手指松铃各有独立标签；当前核心必须标未判断。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_wrist_extension --out outputs/dumbbell_wrist_extension/template
python run_handoff.py compare --action dumbbell_wrist_extension --user outputs/dumbbell_wrist_extension/inputs/dumbbell_wrist_extension/user_deviation.trace.json --reference outputs/dumbbell_wrist_extension/inputs/dumbbell_wrist_extension/reference.trace.json --out outputs/dumbbell_wrist_extension/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_wrist_extension/template/user.phases.json` 与 `outputs/dumbbell_wrist_extension/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
