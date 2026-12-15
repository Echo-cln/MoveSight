# 04. 单臂哑铃划船

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`single_arm_dumbbell_row`；参考版本：`single_arm_dumbbell_row_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 5 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/single_arm_dumbbell_row.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/single_arm_dumbbell_row.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

单手、同侧单膝撑凳，对侧持哑铃。支撑稳，躯干从髋前倾，持铃臂自然下垂。屈肘向后拉，肘贴近身体，哑铃靠近躯干侧，再受控下放。拉至肘靠近躯干侧，躯干保持稳定，最后回到臂自然下垂。
左、右均可示范，记录支撑侧与训练侧。

**本项判断设计：** 本配置以左手训练为示范，右手和右膝在凳上；不要混淆“支撑侧”与“训练侧”。右手训练时按第 2 节填写两条轨迹的工作侧，用同版本右手参考。2D 角度能显示拉肘与躯干变化，但不能证明没有肩胛耸起或躯干旋转。

Excel 观察要求：由工作侧斜后拍，兼见肩髋与哑铃。
用躯干旋转甩起哑铃，耸肩借力或快速掉落。

## 2. 怎么拍，哪些机位不能混比

从训练侧左斜后拍：默认左手持铃、右手和右膝支撑凳；画面同时保留左肩肘腕、髋和支撑凳。

主配置只接受 `view=rear_oblique`；用户和参考必须是同版本、同视角、同 `facing`。

换右手训练时由后端映射点号，须使用右手训练的参考；正侧面补充上臂路径，器械遮挡的关节不可猜测。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

本动作还要声明训练手。右侧版本的两条轨迹须同时设置 `working_side="right"` 和 `visible_side="right"`。提取视频时用 `--working-side right --visible-side right`。左侧版的 `working_side` 默认是 `left`。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 训练侧左肘角、左上臂相对躯干、训练侧髋部姿态、肩髋相对高度 |
| 13 | 左肘 | 训练侧左肘角、左上臂相对躯干 |
| 15 | 左腕 | 训练侧左肘角 |
| 23 | 左髋 | 左上臂相对躯干、训练侧髋部姿态、肩髋相对高度 |
| 25 | 左膝 | 训练侧髋部姿态 |

身体区域：左小臂（13—15）；左大臂（11—13）；骨盆代理区（23—24 及其固定宽度邻域）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/single_arm_dumbbell_row` 请使用新路径。

```powershell
python scripts/verify_42.py --action single_arm_dumbbell_row --auto --examples outputs/single_arm_dumbbell_row/inputs --out outputs/single_arm_dumbbell_row/check.json
python run_handoff.py stages --action single_arm_dumbbell_row --trace outputs/single_arm_dumbbell_row/inputs/single_arm_dumbbell_row/user_deviation.trace.json --out outputs/single_arm_dumbbell_row/user.trace.json
python run_handoff.py stages --action single_arm_dumbbell_row --trace outputs/single_arm_dumbbell_row/inputs/single_arm_dumbbell_row/reference.trace.json --out outputs/single_arm_dumbbell_row/reference.trace.json
python run_handoff.py compare --action single_arm_dumbbell_row --user outputs/single_arm_dumbbell_row/user.trace.json --reference outputs/single_arm_dumbbell_row/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/single_arm_dumbbell_row/auto.json
```

打开 `outputs/single_arm_dumbbell_row/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

持铃臂下垂 → 屈肘后拉 → 肘靠躯干侧 → 伸臂下放 → 返回下垂

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `hang` | 持铃臂下垂 | 支撑稳定，左臂自然下垂；不要把拿起哑铃算进一次。 |
| `pull` | 屈肘后拉 | 左肘屈曲并向躯干侧后方移动。 |
| `top` | 肘靠躯干侧 | 到达所选参考拉起终点，身体不靠明显旋转追加行程。 |
| `lower` | 伸臂下放 | 左肘逐渐伸展、腕受控下降。 |
| `finish` | 返回下垂 | 左臂返回起点，支撑关系稳定。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 训练侧左肘角 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.40 | 5 / 35 degree | * |
| 左上臂相对躯干 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.25 | 5 / 35 degree | * |
| 训练侧髋部姿态 / `pelvis` | `[11, 23, 25]`，`angle` | 0.20 | 4 / 25 degree | * |
| 肩髋相对高度 / `torso` | `[11, 23]`，`vertical_offset` | 0.15 | 0.03 / 0.25 torso_length | * |

### `working_elbow` — 训练侧左肘角

计算：夹角 ∠ABC（度，0–180）。只比较明确训练侧肘角，支撑手的肘不能作为训练动作指标。
用户数值小于参考时：左肘比参考更屈；核对是否靠过度收肘改变参考路径。
用户数值大于参考时：左肘比参考更伸；拉起终点可能尚未达到参考。

### `working_upperarm` — 左上臂相对躯干

计算：夹角 ∠ABC（度，0–180）。髋肩肘夹角仅表示该斜后视角投影，不直接等价于真实肩伸角。
用户数值小于参考时：上臂相对躯干角度偏小；结合终点图核对拉肘路径。
用户数值大于参考时：上臂相对躯干角度偏大；可能路径偏离，需查看训练侧原帧。

### `hip_posture` — 训练侧髋部姿态

计算：夹角 ∠ABC（度，0–180）。固定参考支撑布置后比较躯干与训练侧大腿关系。
用户数值小于参考时：肩髋膝夹角小于参考；检查是否随着拉起明显折叠躯干。
用户数值大于参考时：肩髋膝夹角大于参考；检查是否抬起躯干借力。

### `torso_vertical` — 肩髋相对高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。以归一高度差观察躯干前倾变化，不把它当作躯干轴向旋转指标。
用户数值小于参考时：肩相对髋低于参考；核对前倾程度是否变化。
用户数值大于参考时：肩相对髋高于参考；核对是否在拉起时抬胸借力。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/single_arm_dumbbell_row.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 屈肘后拉 | 后拉时髋角波动范围<br>`hip_posture_range_pull` | 对照上臂后拉过程中躯干与大腿的位置变化。 |
| 伸臂下放 | 工作臂下放伸肘平均角速率<br>`working_elbow_speed_lower` | 核对工作侧伸肘回程速度，腕肘位置无法给出哑铃轨迹。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `trunk_rotation` | 识别甩转躯干而不是正常训练侧上臂运动。 | 双肩、双髋清楚可见的多帧轨迹与稳定机位；轴向旋转优先补第二机位/可信三维。 |
| `dumbbell_path` | 测量哑铃是否靠躯干侧以及快速掉落。 | 哑铃检测/跟踪和原始时间，腕点只表示手臂末端，不是哑铃实体。 |
| `support_contact` | 确认同侧手膝支撑凳与训练侧相反，支撑未移动。 | 凳面检测、接触点或人工标注；不能凭关节点距离推断实际承重。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/single_arm_dumbbell_row.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/single_arm_dumbbell_row.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `single_arm_dumbbell_row` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只改变训练侧左肘，working_elbow 应变化；支撑侧右肘不应作为相同训练指标。
2. 合成：top 将左肩明显抬高，躯干相关指标变化，不能仅因哑铃手到高位就得高分。
3. 边界：左腕被凳/躯干遮住，拉肘全量比较不可用。
4. 真实待采：稳定划船、甩转划船、快速掉落分别标注，重点验证新增旋转和速度扩展。
5. 版本：右手视频不可直接冒充本左手参考，需先实现并测试左右映射。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action single_arm_dumbbell_row --out outputs/single_arm_dumbbell_row/template
python run_handoff.py compare --action single_arm_dumbbell_row --user outputs/single_arm_dumbbell_row/inputs/single_arm_dumbbell_row/user_deviation.trace.json --reference outputs/single_arm_dumbbell_row/inputs/single_arm_dumbbell_row/reference.trace.json --out outputs/single_arm_dumbbell_row/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/single_arm_dumbbell_row/template/user.phases.json` 与 `outputs/single_arm_dumbbell_row/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
