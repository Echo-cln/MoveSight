# 09. 哑铃过头臂屈伸

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_overhead_triceps_extension`；参考版本：`dumbbell_overhead_triceps_extension_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 10 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_overhead_triceps_extension.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_overhead_triceps_extension.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

坐姿，双手持一只哑铃。坐稳，哑铃在头后上方，上臂大体向上，肘已屈曲。伸肘将哑铃举至头顶，再受控屈肘回到头后。到达参考伸肘终点后回到起始屈肘位置，上臂保持相对稳定。
参考采用坐姿双手版，拍摄时尽量看清上臂。站姿和单手版另标。

**本项判断设计：** 起点是头后屈肘，不能套用从伸肘开始的完整循环而把首尾颠倒。双手一铃与单手版本的遮挡/握法不同，必须记录参考版本。

Excel 观察要求：正侧面优先，斜前补拍两肘。
腰背明显过伸、上臂大幅前后摆动或肘明显向外散开。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，坐姿双手持一只哑铃；头后、上臂、肘、腕与髋完整入镜，不能让头遮住左肘。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补拍两肘外张及双手共握；站姿和单手版本分别建立参考。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘屈伸角、上臂相对躯干方向、肩髋水平偏移 |
| 13 | 左肘 | 左肘屈伸角、上臂相对躯干方向 |
| 15 | 左腕 | 左肘屈伸角 |
| 23 | 左髋 | 上臂相对躯干方向、肩髋水平偏移 |

身体区域：左小臂（13—15）；左大臂（11—13）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_overhead_triceps_extension` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_overhead_triceps_extension --auto --examples outputs/dumbbell_overhead_triceps_extension/inputs --out outputs/dumbbell_overhead_triceps_extension/check.json
python run_handoff.py stages --action dumbbell_overhead_triceps_extension --trace outputs/dumbbell_overhead_triceps_extension/inputs/dumbbell_overhead_triceps_extension/user_deviation.trace.json --out outputs/dumbbell_overhead_triceps_extension/user.trace.json
python run_handoff.py stages --action dumbbell_overhead_triceps_extension --trace outputs/dumbbell_overhead_triceps_extension/inputs/dumbbell_overhead_triceps_extension/reference.trace.json --out outputs/dumbbell_overhead_triceps_extension/reference.trace.json
python run_handoff.py compare --action dumbbell_overhead_triceps_extension --user outputs/dumbbell_overhead_triceps_extension/user.trace.json --reference outputs/dumbbell_overhead_triceps_extension/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_overhead_triceps_extension/auto.json
```

打开 `outputs/dumbbell_overhead_triceps_extension/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

头后屈肘起点 → 伸肘举起 → 参考伸肘终点 → 屈肘回头后 → 回到屈肘位

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `bent_start` | 头后屈肘起点 | 坐稳，上臂大体朝上，哑铃在头后上方。 |
| `extend` | 伸肘举起 | 肘角增大，腕上移；上臂保持相对原方向。 |
| `top` | 参考伸肘终点 | 到达参考头顶上方的位置。 |
| `return` | 屈肘回头后 | 肘角减小，腕受控回落。 |
| `finish` | 回到屈肘位 | 回到同一起始位置，躯干稳定。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘屈伸角 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.45 | 4 / 35 degree | * |
| 上臂相对躯干方向 / `left_upper_arm` | `[13, 11, 23]`，`angle` | 0.35 | 4 / 25 degree | * |
| 肩髋水平偏移 / `torso` | `[11, 23]`，`horizontal_offset` | 0.20 | 0.025 / 0.2 torso_length | * |

### `elbow` — 左肘屈伸角

计算：夹角 ∠ABC（度，0–180）。主要活动发生于肘，分别比较伸出与还原。
用户数值小于参考时：肘角比参考小；顶端时核对是否达到伸展终点。
用户数值大于参考时：肘角比参考大；回程时核对是否回到头后屈肘位。

### `upperarm` — 上臂相对躯干方向

计算：夹角 ∠ABC（度，0–180）。只有方向角差，正负解释还依赖头朝向；最终提示应附原帧。
用户数值小于参考时：上臂方向较参考偏移；检查是否向前落下。
用户数值大于参考时：上臂方向较参考偏移；检查是否后摆借力。

### `trunk_shift` — 肩髋水平偏移

计算：(x_A−x_B) / L（必须同 facing）。在同一 facing 下比较躯干投影，不声称检测局部腰椎过伸。
用户数值小于参考时：左肩相对左髋的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左肩相对左髋的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_overhead_triceps_extension.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 伸肘举起 | 伸肘阶段上臂相对躯干角幅度<br>`upperarm_range_extend` | 对照上臂位置，区分肘角改变与整个上臂摆动。 |
| 伸肘举起 | 伸肘阶段肩髋横向变化范围<br>`trunk_shift_range_extend` | 核对上举时肩髋相对位置，腰椎局部形态需其他证据。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `elbow_flare` | 检查双肘明显向外散开。 | 斜前双肩肘可见、上臂运动平面标注。 |
| `lumbar_extension` | 识别局部腰背过伸与座面支撑。 | 侧面躯干轮廓/更密集脊柱点、座面位置；肩髋两点不能测腰椎曲率。 |
| `single_dumbbell` | 核验双手握一只哑铃且不碰头。 | 手部及哑铃/头部近景，物体分割或人工核验。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_overhead_triceps_extension.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_overhead_triceps_extension.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_overhead_triceps_extension` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只在 top 缩小肘角，肘指标下降并提示顶端伸展差。
2. 合成：肘角不变但上臂随之大幅摆动，upperarm 应下降。
3. 边界：头遮住近侧肘，不能以腕高度替代肘角给满分。
4. 真实待采：双肘外散与正常轨迹用斜前标注验证扩展。
5. 版本：站姿/单手视频需不同参考，不应冒充坐姿双手版。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_overhead_triceps_extension --out outputs/dumbbell_overhead_triceps_extension/template
python run_handoff.py compare --action dumbbell_overhead_triceps_extension --user outputs/dumbbell_overhead_triceps_extension/inputs/dumbbell_overhead_triceps_extension/user_deviation.trace.json --reference outputs/dumbbell_overhead_triceps_extension/inputs/dumbbell_overhead_triceps_extension/reference.trace.json --out outputs/dumbbell_overhead_triceps_extension/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_overhead_triceps_extension/template/user.phases.json` 与 `outputs/dumbbell_overhead_triceps_extension/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
