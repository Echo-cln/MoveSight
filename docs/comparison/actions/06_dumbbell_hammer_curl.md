# 06. 哑铃锤式弯举

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_hammer_curl`；参考版本：`dumbbell_hammer_curl_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 7 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_hammer_curl.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_hammer_curl.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

站姿，双哑铃，掌相对。双臂自然下垂，保持中立握，掌向身体。保持握向，以屈肘举起哑铃，再受控下放。回到双臂自然下垂，抬起和放下时两侧握向保持一致。
中立握用于区分版本，远景握向不清时标记无法判断。

**本项判断设计：** 锤式与普通弯举的核心差异是中立握，不是肘角。现有四个指标比较弯举几何，绝不将其相似度解释为“锤式握向正确率”；握向尚未验证必须出现在报告限制中。

Excel 观察要求：斜前近景同时看肘、腕和哑铃。
变成掌向前的弯举，躯干摆动，或肘明显前移。

## 2. 怎么拍，哪些机位不能混比

左斜前中近景同时看双肩、肘、腕和哑铃；还要保留髋以估计躯干尺度，不要只拍手。

主配置只接受 `view=oblique`；用户和参考必须是同版本、同视角、同 `facing`。

额外近景确认双掌相对；手被哑铃遮挡时，握向标记无法判断，不能以动作名称补全。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘弯举角、左右屈肘差、近侧上臂稳定 |
| 12 | 右肩 | 右肘弯举角、左右屈肘差 |
| 13 | 左肘 | 左肘弯举角、左右屈肘差、近侧上臂稳定 |
| 14 | 右肘 | 右肘弯举角、左右屈肘差 |
| 15 | 左腕 | 左肘弯举角、左右屈肘差 |
| 16 | 右腕 | 右肘弯举角、左右屈肘差 |
| 23 | 左髋 | 近侧上臂稳定 |

身体区域：左小臂（13—15）；右小臂（14—16）；躯干四边形（11、12、24、23）；左大臂（11—13）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_hammer_curl` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_hammer_curl --auto --examples outputs/dumbbell_hammer_curl/inputs --out outputs/dumbbell_hammer_curl/check.json
python run_handoff.py stages --action dumbbell_hammer_curl --trace outputs/dumbbell_hammer_curl/inputs/dumbbell_hammer_curl/user_deviation.trace.json --out outputs/dumbbell_hammer_curl/user.trace.json
python run_handoff.py stages --action dumbbell_hammer_curl --trace outputs/dumbbell_hammer_curl/inputs/dumbbell_hammer_curl/reference.trace.json --out outputs/dumbbell_hammer_curl/reference.trace.json
python run_handoff.py compare --action dumbbell_hammer_curl --user outputs/dumbbell_hammer_curl/user.trace.json --reference outputs/dumbbell_hammer_curl/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_hammer_curl/auto.json
```

打开 `outputs/dumbbell_hammer_curl/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

中立握起点 → 保持握向屈肘 → 屈肘终点 → 受控下放 → 返回下垂

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `neutral_start` | 中立握起点 | 双臂自然下垂，掌相对由清晰手部或人工确认。 |
| `curl` | 保持握向屈肘 | 双腕向肩靠近、双肘屈曲。 |
| `top` | 屈肘终点 | 到参考上端，仍保持中立握。 |
| `lower` | 受控下放 | 双肘伸展，握向保持。 |
| `finish` | 返回下垂 | 双臂回到同一起点。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘弯举角 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.35 | 4 / 35 degree | * |
| 右肘弯举角 / `right_forearm` | `[12, 14, 16]`，`angle` | 0.35 | 4 / 35 degree | * |
| 左右屈肘差 / `torso` | `[11, 13, 15, 12, 14, 16]`，`angle_difference` | 0.15 | 3 / 25 degree | * |
| 近侧上臂稳定 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.15 | 4 / 25 degree | * |

### `left_elbow` — 左肘弯举角

计算：夹角 ∠ABC（度，0–180）。屈肘轨迹可测，握向不能由这一角度推断。
用户数值小于参考时：左肘比参考更屈，按阶段核对起止位置。
用户数值大于参考时：左肘比参考更伸，上端时核对幅度。

### `right_elbow` — 右肘弯举角

计算：夹角 ∠ABC（度，0–180）。右侧独立角度检测。
用户数值小于参考时：右肘比参考更屈，核对起止位置。
用户数值大于参考时：右肘比参考更伸，上端时核对幅度。

### `elbow_balance` — 左右屈肘差

计算：∠ABC − ∠DEF（度，有符号）。左右肘角之差与参考同阶段差比较，不能直接把同帧差称为启动时差。
用户数值小于参考时：左肘相对右肘更屈；检查右侧是否落后。
用户数值大于参考时：左肘相对右肘更伸；检查左侧是否落后。

### `left_upperarm` — 近侧上臂稳定

计算：夹角 ∠ABC（度，0–180）。使用近侧髋肩肘角检查近侧上臂；远侧稳定需相应扩展。
用户数值小于参考时：近侧上臂方向比参考更贴近躯干。
用户数值大于参考时：近侧上臂离开参考位置，核对是否前甩。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_hammer_curl.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 保持握向屈肘 | 左右上臂投影角差峰值<br>`left_upperarm_right_upperarm_proxy_gap_curl` | 看两侧上臂是否同时向前移动，握向另需手部证据。 |
| 保持握向屈肘 | 双肘弯举四分之一行程时差<br>`left_elbow_right_elbow_lag25_curl` | 正值表示左肘较晚达到该进度，请比对两个时间点。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `neutral_grip_verification` | 区分锤式中立握与掌向前普通弯举。 | Hand Landmarker/手掌朝向、器械轴线、近景人工标签；远景只有腕点时输出未知。 |
| `bilateral_upperarm_and_swing` | 补全两上臂及躯干代偿检查。 | 左右上臂轨迹、侧面补拍、原时间速度和人工标注。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_hammer_curl.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_hammer_curl.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_hammer_curl` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：单侧在 top 未屈到位，对应肘指标和角差指标应下降。
2. 合成：两侧一起改成同样幅度不足，左右差可以仍为零，但双侧肘角指标必须下降。
3. 边界：双腕可见却手掌遮挡，应保留几何输出并标注握向未验证。
4. 真实待采：相同肘轨迹、不同掌向的成对视频，验证当前核心不会伪报识别握法。
5. 真实待采：近侧肘前移而远侧不动，新增双侧上臂检查应定位不同侧。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_hammer_curl --out outputs/dumbbell_hammer_curl/template
python run_handoff.py compare --action dumbbell_hammer_curl --user outputs/dumbbell_hammer_curl/inputs/dumbbell_hammer_curl/user_deviation.trace.json --reference outputs/dumbbell_hammer_curl/inputs/dumbbell_hammer_curl/reference.trace.json --out outputs/dumbbell_hammer_curl/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_hammer_curl/template/user.phases.json` 与 `outputs/dumbbell_hammer_curl/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
