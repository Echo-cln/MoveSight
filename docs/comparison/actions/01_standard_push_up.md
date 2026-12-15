# 01. 标准俯卧撑

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`standard_push_up`；参考版本：`standard_push_up_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 2 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/standard_push_up.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/standard_push_up.py)。
- 当前状态：`prototype`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

地面，双手与脚尖支撑。双手支撑，双脚脚尖着地，肩—髋—踝大致成一直线。屈肘让胸与髋一同下降。此参考版拍到胸部接近地面，再推回。回到伸臂支撑位，躯干与骨盆同步回到起始姿态。
底部以胸部接近地面为初始示范口径，实际容许范围请老师确认。

**本项判断设计：** 此版是地面标准俯卧撑；高位手撑版另有 incline_push_up。胸接近地面是 Excel 的示范口径，不能把某个肘角直接当成教师深度标准。已有角度和线距提供投影证据，胸地距离、双肘外展和手掌受力仍未实现。

Excel 观察要求：侧面看肩髋踝及深度，斜前看双肘。
塌腰、臀部先抬，或同一目标下下放明显不足。

## 2. 怎么拍，哪些机位不能混比

镜头与身体侧面近似垂直，默认左侧朝镜头；全程看见左肩、肘、腕、髋、踝和地面。镜头固定，头与脚不出画。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前机位另录双肘外展，不能把正侧面看不到的远侧肘记为对称。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘屈伸轨迹、髋偏离肩踝连线、肩腕支撑关系、肩髋相对高度 |
| 13 | 左肘 | 左肘屈伸轨迹 |
| 15 | 左腕 | 左肘屈伸轨迹、肩腕支撑关系 |
| 23 | 左髋 | 髋偏离肩踝连线、肩髋相对高度 |
| 27 | 左踝 | 髋偏离肩踝连线 |

身体区域：左小臂（13—15）；躯干四边形（11、12、24、23）；左大臂（11—13）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/standard_push_up` 请使用新路径。

```powershell
python scripts/verify_42.py --action standard_push_up --auto --examples outputs/standard_push_up/inputs --out outputs/standard_push_up/check.json
python run_handoff.py stages --action standard_push_up --trace outputs/standard_push_up/inputs/standard_push_up/user_deviation.trace.json --out outputs/standard_push_up/user.trace.json
python run_handoff.py stages --action standard_push_up --trace outputs/standard_push_up/inputs/standard_push_up/reference.trace.json --out outputs/standard_push_up/reference.trace.json
python run_handoff.py compare --action standard_push_up --user outputs/standard_push_up/user.trace.json --reference outputs/standard_push_up/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/standard_push_up/auto.json
```

打开 `outputs/standard_push_up/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

伸臂支撑 → 整体下降 → 参考低点 → 同步撑起 → 回到支撑

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `support` | 伸臂支撑 | 进入稳定伸臂位后记起始；肩髋踝排列稳定，不能从走入画面的帧开始。 |
| `lower` | 整体下降 | 肘角持续减小、肩与髋一起下移。 |
| `bottom` | 参考低点 | 肘角或肩高度到达该次最低附近；胸接近地面的事实需要地面和胸部证据。 |
| `push` | 同步撑起 | 肘角增大，肩和髋共同返回。 |
| `finish` | 回到支撑 | 回到同一伸臂姿态并稳定，和下次重复分开。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘屈伸轨迹 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.40 | 4 / 35 degree | * |
| 髋偏离肩踝连线 / `torso` | `[11, 23, 27]`，`line_offset` | 0.30 | 0.02 / 0.22 torso_length | * |
| 肩腕支撑关系 / `left_upper_arm` | `[11, 15]`，`distance` | 0.15 | 0.04 / 0.4 torso_length | * |
| 肩髋相对高度 / `torso` | `[11, 23]`，`vertical_offset` | 0.15 | 0.03 / 0.25 torso_length | * |

### `elbow_flexion` — 左肘屈伸轨迹

计算：夹角 ∠ABC（度，0–180）。逐阶段比较肩—肘—腕夹角；底部与顶端分别解释，不能只凭同一方向的角差给统一提示。
用户数值小于参考时：本阶段屈肘比参考更多；核对是否下放过深或结束时未回到参考伸臂位。
用户数值大于参考时：本阶段肘角比参考大；若出现在底部，请按所选参考完成下降幅度。

### `body_line` — 髋偏离肩踝连线

计算：dist(B, line(A,C)) / L（无符号）。计算髋到肩—踝直线的垂距/躯干长度，绝对值只描述偏离大小。方向由第 6 节的有符号髋偏移补充，尚需真人验证。
用户数值小于参考时：髋偏离连线比参考更少；只陈述更接近该连线，不称为必然更优。
用户数值大于参考时：髋偏离肩踝连线更明显；让肩和骨盆一起移动，并核对是抬臀还是下沉。

### `shoulder_wrist_span` — 肩腕支撑关系

计算：‖A−B‖ / L。比较肩腕距离轨迹；它受屈肘影响，作为支撑几何辅助，不等价于手部接地压力。
用户数值小于参考时：肩腕距离小于参考；核对底部支撑姿态及手的位置。
用户数值大于参考时：肩腕距离大于参考；核对上肢支撑位置，保持与同版参考一致。

### `shoulder_hip_height` — 肩髋相对高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。按相同阶段比较肩与髋的有符号竖直差，帮助区分整体下降与先抬臀；不是跨帧严格同步检测。
用户数值小于参考时：肩相对髋的高度比参考低；观察是否髋先抬起。
用户数值大于参考时：肩相对髋的高度比参考高；观察是否骨盆下沉或肩先撑起。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 3 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/standard_push_up.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 参考低点 | 低点髋相对肩踝线的有符号峰值<br>`hip_sag_peak_bottom` | 对照髋与肩踝连线的距离，正值朝画面下方，负值朝上。 |
| 同步撑起 | 肩与髋完成四分之一上升行程的时差<br>`shoulder_y_hip_y_lag25_push` | 正值表示肩较晚到达各自行程的四分之一处，请回看起撑阶段。 |
| 伸臂支撑 → 参考低点 | 从支撑到低点的屈肘变化<br>`elbow_flexion_change_bottom` | 对照低点和起始两帧，负值表示屈肘加深。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `chest_ground_depth` | 判断胸部接近地面的真实距离与最低点。 | 胸廓轮廓或人工胸部点、可见地面/标尺；肩点不能替代胸底面。 |
| `bilateral_elbow_flare` | 检查双肘外展与左右差异。 | 同版本斜前/正面视频和双侧可见点，必要时同步多机位。 |
| `signed_sag_and_timing` | 区别塌腰/抬臀，并对肩髋起升时差判定。 | 有符号线距、镜头方向和原始时间上的起升事件；不要用 DTW 后时间判断同步。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/standard_push_up.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/standard_push_up.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `standard_push_up` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：参考复制为用户，各阶段相同，应得到完整演示相似度 100；这不证明真实动作识别准确率。
2. 合成：只在 bottom 增大左肘角，底部肘指标降分，提示应定位到 bottom，而不是误报起始位。
3. 合成：只在 push 提高髋点，body_line 与 shoulder_hip_height 变化，证据保留原帧号。
4. 边界：左肘/左髋遮挡或缺少 bottom，整次演示分不可用；不能把 missing 当 0 差异。
5. 真实待采：完整下降、半程下降、先抬臀、塌腰各多名受试者；老师标底部与误差类别后核验。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action standard_push_up --out outputs/standard_push_up/template
python run_handoff.py compare --action standard_push_up --user outputs/standard_push_up/inputs/standard_push_up/user_deviation.trace.json --reference outputs/standard_push_up/inputs/standard_push_up/reference.trace.json --out outputs/standard_push_up/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/standard_push_up/template/user.phases.json` 与 `outputs/standard_push_up/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
