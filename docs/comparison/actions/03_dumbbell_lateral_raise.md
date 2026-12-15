# 03. 哑铃侧平举

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_lateral_raise`；参考版本：`dumbbell_lateral_raise_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 4 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_lateral_raise.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_lateral_raise.py)。
- 当前状态：`prototype`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

站姿，双哑铃。站稳，哑铃自然下垂，肘保持微屈。双上臂向两侧抬起至所选参考高度，再缓慢下放。到达这一版本的目标高度，再回到手臂自然下垂位。
本版示范目标为接近肩高，软件角度容差留待标定。

**本项判断设计：** 本版肩高是示范目标，角度容差仍由老师标定。高度比较同时报告左右上臂角、肘高差和腕高差，避免只看一个平均角。左右差应与参考左右差比较；若参考本来不对称，需要先审核参考，而不是把其不对称当优质标准。 已加入左右肘角比较，避免双侧同时明显弯肘时，双肘/双腕仍等高而漏判。肩部耸起和侧倾仍需额外证据。

Excel 观察要求：正面看两侧高度，斜前看抬臂方向。
摆动借力、耸肩代偿、手臂方向转成明显前举。

## 2. 怎么拍，哪些机位不能混比

正面固定机位，双肩、肘、腕、髋同时可见；身体左右两侧留足空间，避免手臂抬到画外。

主配置只接受 `view=front`；用户和参考必须是同版本、同视角、同 `facing`。

另录左斜前片段辨别手臂前后方向；正面投影不能可靠区分侧举与前举。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左上臂抬高角度、左肘微屈投影 |
| 12 | 右肩 | 右上臂抬高角度、右肘微屈投影 |
| 13 | 左肘 | 左上臂抬高角度、左右肘高度差、左肘微屈投影 |
| 14 | 右肘 | 右上臂抬高角度、左右肘高度差、右肘微屈投影 |
| 15 | 左腕 | 左右腕高度差、左肘微屈投影 |
| 16 | 右腕 | 左右腕高度差、右肘微屈投影 |
| 23 | 左髋 | 左上臂抬高角度 |
| 24 | 右髋 | 右上臂抬高角度 |

身体区域：左大臂（11—13）；右大臂（12—14）；躯干四边形（11、12、24、23）；左小臂（13—15）；右小臂（14—16）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_lateral_raise` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_lateral_raise --auto --examples outputs/dumbbell_lateral_raise/inputs --out outputs/dumbbell_lateral_raise/check.json
python run_handoff.py stages --action dumbbell_lateral_raise --trace outputs/dumbbell_lateral_raise/inputs/dumbbell_lateral_raise/user_deviation.trace.json --out outputs/dumbbell_lateral_raise/user.trace.json
python run_handoff.py stages --action dumbbell_lateral_raise --trace outputs/dumbbell_lateral_raise/inputs/dumbbell_lateral_raise/reference.trace.json --out outputs/dumbbell_lateral_raise/reference.trace.json
python run_handoff.py compare --action dumbbell_lateral_raise --user outputs/dumbbell_lateral_raise/user.trace.json --reference outputs/dumbbell_lateral_raise/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_lateral_raise/auto.json
```

打开 `outputs/dumbbell_lateral_raise/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

手臂下垂 → 向两侧抬臂 → 目标高度 → 缓慢下放 → 回到下垂

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `rest` | 手臂下垂 | 站稳，双臂自然下垂，肘保持该版微屈。 |
| `raise` | 向两侧抬臂 | 左右肩部上臂外展投影角逐渐增加。 |
| `top` | 目标高度 | 达到此参考接近肩高的位置；由人工标出顶端窗口。 |
| `lower` | 缓慢下放 | 双侧上臂回落，避免把回程与抬升阶段配在一起。 |
| `finish` | 回到下垂 | 两臂返回同一起点。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左上臂抬高角度 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.20 | 4 / 30 degree | * |
| 右上臂抬高角度 / `right_upper_arm` | `[24, 12, 14]`，`angle` | 0.20 | 4 / 30 degree | * |
| 左右肘高度差 / `torso` | `[13, 14]`，`vertical_offset` | 0.25 | 0.025 / 0.22 torso_length | * |
| 左右腕高度差 / `left_forearm` | `[15, 16]`，`vertical_offset` | 0.15 | 0.03 / 0.25 torso_length | * |
| 左肘微屈投影 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.10 | 4 / 30 degree | * |
| 右肘微屈投影 / `right_forearm` | `[12, 14, 16]`，`angle` | 0.10 | 4 / 30 degree | * |

### `left_arm_elevation` — 左上臂抬高角度

计算：夹角 ∠ABC（度，0–180）。角∠左髋—左肩—左肘：手臂下垂较小、横向举起接近直角；按同阶段参考比较。
用户数值小于参考时：左上臂在本阶段低于参考；顶端可提示左臂尚未达到参考高度。
用户数值大于参考时：左上臂抬起超过参考；按所选高度返回，不要求越高越好。

### `right_arm_elevation` — 右上臂抬高角度

计算：夹角 ∠ABC（度，0–180）。右臂独立角度，可指出哪一侧低，不能只用双腕平均高度。
用户数值小于参考时：右上臂低于参考；顶端核对右臂幅度。
用户数值大于参考时：右上臂高于参考目标；不把越高自动计为更好。

### `elbow_height_balance` — 左右肘高度差

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。(右肘 y−左肘 y)/躯干尺度；正值表示左肘较高。上臂高度以肘而非手腕为主，避免屈肘改变造成误判。
用户数值小于参考时：左肘相对右肘比参考更低；让两侧上臂按同版目标抬起。
用户数值大于参考时：左肘相对右肘比参考更高；核对右上臂是否较低。

### `wrist_height_balance` — 左右腕高度差

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。作为肘高之外的辅助，若双肘一样高但腕不同，高度差可能来自肘弯曲，不能直接说某肩没抬够。
用户数值小于参考时：左腕相对右腕偏低；结合肘高度查看是否肘屈曲差异。
用户数值大于参考时：左腕相对右腕偏高；结合双肘高度判断前臂姿态。

### `left_elbow_hold` — 左肘微屈投影

计算：夹角 ∠ABC（度，0–180）。正面侧平举平面内，肩肘腕夹角用于近似比较肘微屈；若手臂明显转到前方，此投影不足以确认真实肘角，需额外机位。
用户数值小于参考时：左肘投影夹角比参考更小；核对本版微屈姿态，避免用大幅屈肘缩短力臂。
用户数值大于参考时：左肘投影夹角比参考更大；按同版参考保持，不需要为追分强行伸直。

### `right_elbow_hold` — 右肘微屈投影

计算：夹角 ∠ABC（度，0–180）。右侧独立比较，双侧同时过度屈肘也必须显示差异，不能因为左右对称就通过。
用户数值小于参考时：右肘投影夹角比参考更小；核对微屈参考，避免大幅弯肘代替本版长臂动作。
用户数值大于参考时：右肘投影夹角比参考更大；按参考匹配，不要求强行伸直。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 4 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_lateral_raise.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 目标高度 | 顶端左右抬臂角差峰值<br>`left_arm_elevation_right_arm_elevation_gap_top` | 正值表示左臂投影角较大，对照两侧上臂与躯干的位置。 |
| 向两侧抬臂 | 左右臂抬起四分之一行程时差<br>`left_arm_elevation_right_arm_elevation_lag25_raise` | 回看两侧抬臂先后，正值表示左臂较晚。 |
| 缓慢下放 | 右臂下放平均角速率<br>`right_arm_elevation_speed_lower` | 对照参考的下放节奏，结合相邻帧检查是否有突变。 |
| 缓慢下放 | 左臂下放平均角速率<br>`left_arm_elevation_speed_lower` | 对照参考的下放节奏，结合相邻帧检查是否有突变。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `raise_direction` | 区分侧平举与明显前举。 | 斜前或侧面第二机位、经校准多视角，或经过验证的三维轨迹；单一正面 2D 不够。 |
| `shrug` | 检测双侧耸肩、避免把耳肩距离缩短直接等同斜方肌用力。 | 清晰耳/颈部与肩部轨迹，头颈姿态控制和人工耸肩标注；肌肉受力需独立证据。 |
| `swing_timing` | 检测摆髋借力以及异常快的上抛/下坠。 | 原始躯干角速度、手腕速度、配重及时间标注，不能用配准后的时间曲线计算速度。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_lateral_raise.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_lateral_raise.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_lateral_raise` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：左右都与参考一致应为 100；所有点整体平移/等比例缩放且画幅比例一致，几何结果应保持。
2. 合成：顶端只降低左肘，left_arm_elevation 与 elbow_height_balance 降分，提示明确左侧/top。
3. 合成：双肘同高但只弯左肘改变左腕，不能把腕高度差解释为左上臂没有抬到肩高。
4. 边界：一只腕出画时保留可见上臂诊断，但完整演示分不可用。
5. 真实待采：前举、对称耸肩、摆髋各单独标注，确认当前核心不能声称已覆盖这些错误。
6. 合成与真实待采：双侧肘同时明显弯曲，保持上臂抬平且左右对称；左右肘角仍须下降，不能只因左右高度一致就得满分。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_lateral_raise --out outputs/dumbbell_lateral_raise/template
python run_handoff.py compare --action dumbbell_lateral_raise --user outputs/dumbbell_lateral_raise/inputs/dumbbell_lateral_raise/user_deviation.trace.json --reference outputs/dumbbell_lateral_raise/inputs/dumbbell_lateral_raise/reference.trace.json --out outputs/dumbbell_lateral_raise/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_lateral_raise/template/user.phases.json` 与 `outputs/dumbbell_lateral_raise/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
