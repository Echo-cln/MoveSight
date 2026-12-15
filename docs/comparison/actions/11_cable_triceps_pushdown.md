# 11. 绳索肱三头肌下压

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`cable_triceps_pushdown`；参考版本：`cable_triceps_pushdown_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 12 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/cable_triceps_pushdown.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/cable_triceps_pushdown.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

站稳并握高位绳索，上臂靠近身体。从屈肘位下压至肘接近伸直，再受控屈肘回到起点。

**本项判断设计：** 本版目标是肘屈伸，上臂贴近身体并相对稳定。整体下蹲会同时移动肩髋，当前肩髋差可能不变，因此“借身体下压”不能只靠这个代理排除。

Excel 观察要求：侧面看上臂是否前后摆动、肘角变化，以及是否靠身体下压。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，看到肩肘腕和髋，画面包含高位绳索和手柄；保持站姿与参考一致。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补拍握法和双手分绳情况；侧面核心只测近侧上臂/前臂。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 下压肘角、上臂相对躯干、躯干水平偏移 |
| 13 | 左肘 | 下压肘角、上臂相对躯干 |
| 15 | 左腕 | 下压肘角 |
| 23 | 左髋 | 上臂相对躯干、躯干水平偏移 |

身体区域：左小臂（13—15）；左大臂（11—13）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/cable_triceps_pushdown` 请使用新路径。

```powershell
python scripts/verify_42.py --action cable_triceps_pushdown --auto --examples outputs/cable_triceps_pushdown/inputs --out outputs/cable_triceps_pushdown/check.json
python run_handoff.py stages --action cable_triceps_pushdown --trace outputs/cable_triceps_pushdown/inputs/cable_triceps_pushdown/user_deviation.trace.json --out outputs/cable_triceps_pushdown/user.trace.json
python run_handoff.py stages --action cable_triceps_pushdown --trace outputs/cable_triceps_pushdown/inputs/cable_triceps_pushdown/reference.trace.json --out outputs/cable_triceps_pushdown/reference.trace.json
python run_handoff.py compare --action cable_triceps_pushdown --user outputs/cable_triceps_pushdown/user.trace.json --reference outputs/cable_triceps_pushdown/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/cable_triceps_pushdown/auto.json
```

打开 `outputs/cable_triceps_pushdown/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

屈肘起点 → 向下伸肘 → 下压终点 → 屈肘回程 → 回到屈肘位

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `flexed_start` | 屈肘起点 | 站稳，上臂在躯干侧。 |
| `press` | 向下伸肘 | 腕下移，肘角增加。 |
| `bottom` | 下压终点 | 到参考近伸肘位置；不是靠整个人下蹲压低绳索。 |
| `return` | 屈肘回程 | 肘角减少，上臂仍在参考位置附近。 |
| `finish` | 回到屈肘位 | 回到同一起点。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 下压肘角 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.50 | 4 / 35 degree | * |
| 上臂相对躯干 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.30 | 4 / 25 degree | * |
| 躯干水平偏移 / `torso` | `[11, 23]`，`horizontal_offset` | 0.20 | 0.025 / 0.2 torso_length | * |

### `elbow` — 下压肘角

计算：夹角 ∠ABC（度，0–180）。伸肘轨迹是主指标，底端与回程分别解释。
用户数值小于参考时：本阶段肘角偏小；下压终点核对是否伸到参考位置。
用户数值大于参考时：本阶段肘角偏大；回程核对是否回到参考屈肘位。

### `upperarm` — 上臂相对躯干

计算：夹角 ∠ABC（度，0–180）。反映肘关节位置相对肩髋方向变化；不把所有小幅移动绝对判错。
用户数值小于参考时：上臂角小于参考；核对起始姿势是否不同。
用户数值大于参考时：上臂角大于参考；检查上臂是否随下压大幅摆动。

### `trunk_shift` — 躯干水平偏移

计算：(x_A−x_B) / L（必须同 facing）。同一 facing 下比较，固定幅度的合理前倾需由对应参考定义。
用户数值小于参考时：左肩相对左髋的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左肩相对左髋的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/cable_triceps_pushdown.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 向下伸肘 | 下压阶段上臂摆幅<br>`upperarm_range_press` | 观察伸肘动作是否伴随上臂相对躯干摆动。 |
| 屈肘回程 | 屈肘回程平均角速率<br>`elbow_speed_return` | 结合视频检查绳索回位阶段的肘部节奏。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `body_downward_drive` | 检测屈膝下沉和身体重量带动绳索。 | 完整髋膝踝轨迹、原始时序与绳索运动，单纯肩髋差不足以分辨整体下移。 |
| `rope_and_grip` | 核验高位绳索、握法及手腕折弯。 | 绳索/握柄跟踪和手部近景。 |
| `tempo` | 识别回弹失控与正常受控回程。 | 原始帧时间的绳索/腕速度、停顿和人工标签。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/cable_triceps_pushdown.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/cable_triceps_pushdown.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `cable_triceps_pushdown` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：下压终点肘更屈，肘指标下降。
2. 合成：肘伸展相同但肩肘位置前后变化，上臂指标下降。
3. 边界：整体肩髋一起平移不应被归一几何误当额外伸肘；借力需时序扩展验证。
4. 真实待采：受控返回与快速回弹标原始时间，检验速度扩展。
5. 真实待采：双膝下沉借身体下压必须采到全身，避免只拍上肢导致漏判。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action cable_triceps_pushdown --out outputs/cable_triceps_pushdown/template
python run_handoff.py compare --action cable_triceps_pushdown --user outputs/cable_triceps_pushdown/inputs/cable_triceps_pushdown/user_deviation.trace.json --reference outputs/cable_triceps_pushdown/inputs/cable_triceps_pushdown/reference.trace.json --out outputs/cable_triceps_pushdown/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/cable_triceps_pushdown/template/user.phases.json` 与 `outputs/cable_triceps_pushdown/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
