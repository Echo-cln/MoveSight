# 02. 哑铃肩推

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_shoulder_press`；参考版本：`dumbbell_shoulder_press_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 3 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_shoulder_press.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_shoulder_press.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

坐姿，双哑铃，有靠背。双脚踏地，哑铃在肩侧，肘屈，手腕与前臂大致对齐。双手将哑铃向上推，再受控降回肩侧。顶端两臂在头部两侧接近伸直，随后回到肩侧起点。
站姿肩推和借膝发力的推举各自建参考。

**本项判断设计：** 动作版本严格为有靠背的坐姿双哑铃肩推。站姿肩推、借膝推举、单臂肩推不得复用本参考。双侧角度与高度分数只是几何相似度；实际负重、靠背接触和腰椎过伸尚不能由此确认。

Excel 观察要求：斜前看双手及肘，侧面查看躯干。
推起时腰背明显后仰，两手高低或节奏明显不一。

## 2. 怎么拍，哪些机位不能混比

左斜前拍摄坐姿双哑铃肩推，双肩、肘、腕和头顶完整入镜；保持同样的椅子朝向、机位与参考版本。

主配置只接受 `view=oblique`；用户和参考必须是同版本、同视角、同 `facing`。

正侧面补拍躯干后仰；双臂在主视角重叠时，应调整角度或把相应指标记为未知。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘伸展、左上臂相对躯干角度 |
| 12 | 右肩 | 右肘伸展、右上臂相对躯干角度 |
| 13 | 左肘 | 左肘伸展、左上臂相对躯干角度 |
| 14 | 右肘 | 右肘伸展、右上臂相对躯干角度 |
| 15 | 左腕 | 左肘伸展、左右腕高度差 |
| 16 | 右腕 | 右肘伸展、左右腕高度差 |
| 23 | 左髋 | 左上臂相对躯干角度 |
| 24 | 右髋 | 右上臂相对躯干角度 |

身体区域：左小臂（13—15）；右小臂（14—16）；左大臂（11—13）；右大臂（12—14）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_shoulder_press` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_shoulder_press --auto --examples outputs/dumbbell_shoulder_press/inputs --out outputs/dumbbell_shoulder_press/check.json
python run_handoff.py stages --action dumbbell_shoulder_press --trace outputs/dumbbell_shoulder_press/inputs/dumbbell_shoulder_press/user_deviation.trace.json --out outputs/dumbbell_shoulder_press/user.trace.json
python run_handoff.py stages --action dumbbell_shoulder_press --trace outputs/dumbbell_shoulder_press/inputs/dumbbell_shoulder_press/reference.trace.json --out outputs/dumbbell_shoulder_press/reference.trace.json
python run_handoff.py compare --action dumbbell_shoulder_press --user outputs/dumbbell_shoulder_press/user.trace.json --reference outputs/dumbbell_shoulder_press/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_shoulder_press/auto.json
```

打开 `outputs/dumbbell_shoulder_press/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

肩侧起点 → 向上推举 → 顶端伸展 → 受控下放 → 返回肩侧

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `rack` | 肩侧起点 | 坐稳且哑铃在肩侧；上臂与肘清楚可见。 |
| `press` | 向上推举 | 双侧肘角增大、腕上移。 |
| `top` | 顶端伸展 | 到达参考的头部两侧近伸臂位，不用耸肩或伸颈强行增加高度。 |
| `return` | 受控下放 | 腕下降、双肘屈曲回肩侧。 |
| `finish` | 返回肩侧 | 两手回到同一起点并稳定。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘伸展 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.25 | 5 / 35 degree | * |
| 右肘伸展 / `right_forearm` | `[12, 14, 16]`，`angle` | 0.25 | 5 / 35 degree | * |
| 左上臂相对躯干角度 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.15 | 5 / 30 degree | * |
| 右上臂相对躯干角度 / `right_upper_arm` | `[24, 12, 14]`，`angle` | 0.15 | 5 / 30 degree | * |
| 左右腕高度差 / `torso` | `[15, 16]`，`vertical_offset` | 0.20 | 0.03 / 0.25 torso_length | * |

### `left_elbow` — 左肘伸展

计算：夹角 ∠ABC（度，0–180）。比较左侧肘角在推、顶、回程中的轨迹。
用户数值小于参考时：左肘比参考更屈；顶端时核对是否到达参考伸展位置。
用户数值大于参考时：左肘比参考更伸；下放阶段核对是否还未回到肩侧起点。

### `right_elbow` — 右肘伸展

计算：夹角 ∠ABC（度，0–180）。右侧独立比较，不能以左侧良好覆盖右侧缺测。
用户数值小于参考时：右肘比参考更屈；顶端时核对参考终点。
用户数值大于参考时：右肘比参考更伸；回程时核对是否充分返回。

### `left_upperarm` — 左上臂相对躯干角度

计算：夹角 ∠ABC（度，0–180）。髋—肩—肘夹角表示投影上臂举起程度，不据此断言肩关节旋转。
用户数值小于参考时：左上臂抬起角度小于参考；核对肘是否留在较低位置。
用户数值大于参考时：左上臂抬起角度大于参考；检查是否改变了原参考运动平面。

### `right_upperarm` — 右上臂相对躯干角度

计算：夹角 ∠ABC（度，0–180）。右侧上臂投影角与同相位参考比较。
用户数值小于参考时：右上臂抬起角度小于参考。
用户数值大于参考时：右上臂抬起角度大于参考；请核对运动平面。

### `hand_height_balance` — 左右腕高度差

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。比较有符号左右腕高度差；这表示同帧高度关系。第 6 节另用原始时间比较两腕达到特定行程的时差。
用户数值小于参考时：左腕相对右腕偏低；两手按参考一起到达顶端。
用户数值大于参考时：左腕相对右腕偏高；查看右手是否落后或幅度偏小。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 4 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_shoulder_press.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 向上推举 | 左右腕推举四分之一行程时差<br>`left_wrist_y_right_wrist_y_lag25_press` | 比较两腕上升过程，正值表示左腕晚于右腕。 |
| 向上推举 | 左右腕推举四分之三行程时差<br>`left_wrist_y_right_wrist_y_lag75_press` | 回看接近顶端时两腕的进度，正值表示左腕较晚。 |
| 受控下放 | 左右腕下放四分之一行程时差<br>`left_wrist_y_right_wrist_y_lag25_return` | 核对左右手回落进度，正值表示左腕较晚。 |
| 顶端伸展 | 顶部左右肘角差峰值<br>`left_elbow_right_elbow_gap_top` | 对照两侧伸肘程度，正值表示左侧更伸直。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `back_lean_and_seat` | 识别推举时躯干明显后仰、臀部离座。 | 侧面肩髋轨迹、靠背/座面位置，必要时躯干或人体分割。 |
| `dumbbell_wrist_alignment` | 核对哑铃、手腕与前臂的对应关系。 | 手部关键点和哑铃检测，近景保留手腕；仅 wrist 不可判定折腕。 |
| `bilateral_timing` | 比较两手启动、到顶和回程时差。 | 原始时间序列上的左右事件检测与平稳窗口，独立于 DTW。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_shoulder_press.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_shoulder_press.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_shoulder_press` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：复制参考应为 100；仅降低左腕/左肘，左侧及高度差指标变化，右侧指标可保持。
2. 合成：顶端只让右肘保持更大屈曲，差异应归在右前臂和 top。
3. 边界：一侧腕不可见，不能输出双侧完整总分。
4. 真实待采：单手晚到顶与单手幅度不足分开标注，验证事件时差扩展能区分二者。
5. 真实待采：坐姿后仰、站姿借膝版必须由版本/侧面证据识别，不能靠当前高分证明无代偿。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_shoulder_press --out outputs/dumbbell_shoulder_press/template
python run_handoff.py compare --action dumbbell_shoulder_press --user outputs/dumbbell_shoulder_press/inputs/dumbbell_shoulder_press/user_deviation.trace.json --reference outputs/dumbbell_shoulder_press/inputs/dumbbell_shoulder_press/reference.trace.json --out outputs/dumbbell_shoulder_press/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_shoulder_press/template/user.phases.json` 与 `outputs/dumbbell_shoulder_press/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
