# 17. 杠铃硬拉

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`barbell_deadlift`；参考版本：`barbell_deadlift_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 18 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/barbell_deadlift.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/barbell_deadlift.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

传统站距，杠铃从地面起。杠铃在地面，站稳，双手握杠，髋膝预屈。用髋膝伸展站起，杠铃贴近身体，随后屈髋屈膝受控回地。站直并稳定，杠铃受控回到地面，完成一遍。
以地面起拉定义本版，和站姿开始的罗马尼亚硬拉分别比对。

**本项判断设计：** 杠铃硬拉定义为从地面起，和站姿开始的哑铃罗马尼亚硬拉不同。只见腕与膝的距离可作为提示证据，不能给出“杠铃路径已正确”的结论。终点应和参考站直一致，不鼓励靠后仰追求更大角度。

Excel 观察要求：侧面取全身和杠铃，斜前补拍手位。
杠铃明显远离身体、顶端过度后仰或起杠时姿势突变。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，全身与地面杠铃完整入镜，固定正侧机位；起点必须是地面起拉。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补双手握杠与站距；传统站距和相扑版本不得混用。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 肩髋膝夹角、顶端髋偏离肩踝线 |
| 15 | 左腕 | 腕相对小腿线距离代理 |
| 23 | 左髋 | 近侧膝角、肩髋膝夹角、顶端髋偏离肩踝线 |
| 25 | 左膝 | 近侧膝角、肩髋膝夹角、腕相对小腿线距离代理 |
| 27 | 左踝 | 近侧膝角、顶端髋偏离肩踝线、腕相对小腿线距离代理 |

身体区域：左小腿（25—27）；左大腿（23—25）；躯干四边形（11、12、24、23）；左小臂（13—15）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/barbell_deadlift` 请使用新路径。

```powershell
python scripts/verify_42.py --action barbell_deadlift --auto --examples outputs/barbell_deadlift/inputs --out outputs/barbell_deadlift/check.json
python run_handoff.py stages --action barbell_deadlift --trace outputs/barbell_deadlift/inputs/barbell_deadlift/user_deviation.trace.json --out outputs/barbell_deadlift/user.trace.json
python run_handoff.py stages --action barbell_deadlift --trace outputs/barbell_deadlift/inputs/barbell_deadlift/reference.trace.json --out outputs/barbell_deadlift/reference.trace.json
python run_handoff.py compare --action barbell_deadlift --user outputs/barbell_deadlift/user.trace.json --reference outputs/barbell_deadlift/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/barbell_deadlift/auto.json
```

打开 `outputs/barbell_deadlift/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

地面准备 → 伸髋伸膝起拉 → 站直稳定 → 屈髋屈膝回落 → 杠铃回地

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `floor_start` | 地面准备 | 杠铃在地面，髋膝预屈且握杠稳定。 |
| `pull` | 伸髋伸膝起拉 | 肩髋随起拉上升，腕随杠向上。 |
| `lockout` | 站直稳定 | 到参考站直位置，不用过度后仰增加终点。 |
| `lower` | 屈髋屈膝回落 | 受控回地，不能与起拉混合配帧。 |
| `floor_finish` | 杠铃回地 | 回到地面参考起点后完成一次。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 近侧膝角 / `left_shin` | `[23, 25, 27]`，`angle` | 0.35 | 4 / 35 degree | * |
| 肩髋膝夹角 / `left_thigh` | `[11, 23, 25]`，`angle` | 0.35 | 4 / 35 degree | * |
| 顶端髋偏离肩踝线 / `torso` | `[11, 23, 27]`，`line_offset` | 0.15 | 0.02 / 0.2 torso_length | lockout |
| 腕相对小腿线距离代理 / `left_forearm` | `[25, 15, 27]`，`line_offset` | 0.15 | 0.03 / 0.3 torso_length | * |

### `knee` — 近侧膝角

计算：夹角 ∠ABC（度，0–180）。比较起拉和回落的同阶段关节轨迹；不依据单帧判断关节受力。
用户数值小于参考时：膝比参考更屈；查看是否起拉时髋膝配合不同。
用户数值大于参考时：膝比参考更伸；查看是否过早伸膝。

### `hip` — 肩髋膝夹角

计算：夹角 ∠ABC（度，0–180）。躯干与大腿投影夹角是整体姿态指标，不是腰椎角度。
用户数值小于参考时：髋部夹角更小；核对躯干前倾和髋伸时机。
用户数值大于参考时：髋部夹角更大；核对是否提前抬身或终点改变。

### `top_line` — 顶端髋偏离肩踝线

计算：dist(B, line(A,C)) / L（无符号）。只在 lockout 比较无符号偏离，后仰方向需有符号扩展。
用户数值小于参考时：顶端肩髋踝更接近直线，但不代表负重控制更好。
用户数值大于参考时：顶端髋偏离肩踝线更多；核对站直姿态与后仰。

### `hand_shin_proxy` — 腕相对小腿线距离代理

计算：dist(B, line(A,C)) / L（无符号）。腕到膝—踝线的归一垂距；手部不等于杠铃圆盘/杠轴，实际杠距需物体检测。
用户数值小于参考时：腕更靠近小腿投影线；仅说明持杠手位置变化。
用户数值大于参考时：腕更远离小腿投影线；请查看杠铃是否远离身体。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/barbell_deadlift.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 伸髋伸膝起拉 | 肩髋起拉四分之一行程时差<br>`shoulder_y_hip_y_lag25_pull` | 正值表示肩较髋晚达到该阶段的四分之一，请核对原帧。 |
| 屈髋屈膝回落 | 回落时腕与小腿轴最大间距<br>`hand_shin_proxy_peak_lower` | 比较手腕路径，避免把腕点直接当作杠铃中心。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `barbell_tracking` | 测量杠铃贴近身体、起落轨迹和实际地面接触。 | 杠铃轴/圆盘检测、地面标定；不能用腕点直接代替杠铃。 |
| `spine_shape` | 识别起杠时局部背部姿态突变。 | 躯干轮廓或更密集脊柱点、人工标注；33 点不能测腰椎弧度。 |
| `hip_shoulder_timing` | 识别髋先蹿、肩髋起拉失配和快速落杠。 | 原始时间上的肩髋速度及杠铃事件，不能用 DTW 消除后的时差判定。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/barbell_deadlift.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/barbell_deadlift.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `barbell_deadlift` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只在 pull 提前伸膝，膝轨迹降分，证据定位起拉阶段。
2. 合成：lockout 髋偏离肩踝线，top_line 降分；不能由绝对线距直接判断偏向哪侧。
3. 边界：起点截掉地面准备或末尾无回地段，不能算完整本版一次。
4. 真实待采：杠远离身体、髋先抬、顶端后仰、局部背形变化分别标注扩展。
5. 版本：把 RDL 从站姿开始的轨迹输入本版应缺少真实 floor_start，需退回版本核验。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action barbell_deadlift --out outputs/barbell_deadlift/template
python run_handoff.py compare --action barbell_deadlift --user outputs/barbell_deadlift/inputs/barbell_deadlift/user_deviation.trace.json --reference outputs/barbell_deadlift/inputs/barbell_deadlift/reference.trace.json --out outputs/barbell_deadlift/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/barbell_deadlift/template/user.phases.json` 与 `outputs/barbell_deadlift/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
