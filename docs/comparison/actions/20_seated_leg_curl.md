# 20. 坐姿器械腿弯举

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`seated_leg_curl`；参考版本：`seated_leg_curl_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 21 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/seated_leg_curl.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/seated_leg_curl.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

坐姿腿弯举机。坐稳，膝与器械转轴对齐，大腿固定，腿垫在小腿下端。屈膝把滚垫向下和向后带，随后受控还原至接近伸膝。到达机器设定的屈膝终点，再完整返回起始位。
滑垫腿弯举放在居家参考变式。

**本项判断设计：** 这是坐姿腿弯举机，不是腿屈伸机，也不是居家滑垫腿弯举。大腿固定与转轴对齐属于器械设置证据，人体骨架相似不能替代这一检查。

Excel 观察要求：正侧面看膝、滚垫和座面，避免器械挡住膝。
臀部离座、躯干借力或配重片快速撞击。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，完整看到膝、滚垫与座面，尽量避开器械遮挡；记录器械设置和转轴位置。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补双侧对称，确保左右腿可分别观测。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 坐姿肩髋膝角、坐姿躯干稳定性 |
| 23 | 左髋 | 近侧膝屈曲角、坐姿肩髋膝角、坐姿躯干稳定性 |
| 25 | 左膝 | 近侧膝屈曲角、坐姿肩髋膝角 |
| 27 | 左踝 | 近侧膝屈曲角 |

身体区域：左小腿（25—27）；骨盆代理区（23—24 及其固定宽度邻域）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/seated_leg_curl` 请使用新路径。

```powershell
python scripts/verify_42.py --action seated_leg_curl --auto --examples outputs/seated_leg_curl/inputs --out outputs/seated_leg_curl/check.json
python run_handoff.py stages --action seated_leg_curl --trace outputs/seated_leg_curl/inputs/seated_leg_curl/user_deviation.trace.json --out outputs/seated_leg_curl/user.trace.json
python run_handoff.py stages --action seated_leg_curl --trace outputs/seated_leg_curl/inputs/seated_leg_curl/reference.trace.json --out outputs/seated_leg_curl/reference.trace.json
python run_handoff.py compare --action seated_leg_curl --user outputs/seated_leg_curl/user.trace.json --reference outputs/seated_leg_curl/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/seated_leg_curl/auto.json
```

打开 `outputs/seated_leg_curl/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

接近伸膝起点 → 屈膝带动滚垫 → 机器设定终点 → 受控伸膝还原 → 回到起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `extended_start` | 接近伸膝起点 | 坐稳，大腿固定，腿垫在小腿下端。 |
| `curl` | 屈膝带动滚垫 | 膝角减小，脚向下和向后移动。 |
| `terminal` | 机器设定终点 | 到该器械允许且参考给出的屈膝终点。 |
| `return` | 受控伸膝还原 | 膝角增大，不能任配重片快速撞击。 |
| `finish` | 回到起点 | 回到接近伸膝的位置。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 近侧膝屈曲角 / `left_shin` | `[23, 25, 27]`，`angle` | 0.55 | 4 / 35 degree | * |
| 坐姿肩髋膝角 / `pelvis` | `[11, 23, 25]`，`angle` | 0.25 | 4 / 25 degree | * |
| 坐姿躯干稳定性 / `torso` | `[11, 23]`，`stability` | 0.20 | 0.01 / 0.12 torso_length | curl, return |

### `knee` — 近侧膝屈曲角

计算：夹角 ∠ABC（度，0–180）。机器轨道中的主要可观测运动为膝屈伸，需同一设置的参考。
用户数值小于参考时：膝角更小；本阶段屈曲更多，核对机器终点。
用户数值大于参考时：膝角更大；屈曲终点可能未到参考幅度。

### `hip` — 坐姿肩髋膝角

计算：夹角 ∠ABC（度，0–180）。坐姿整体几何代理，不直接判断臀部接触。
用户数值小于参考时：髋角变小；检查是否身体前倾或座姿改变。
用户数值大于参考时：髋角变大；检查是否后仰/抬身借力。

### `torso_stability` — 坐姿躯干稳定性

计算：阶段内 std[(y_B−y_A)/L]（至少多个有效帧）。在 curl 与 return 阶段测高度差标准差，不能仅用单帧或少于稳定窗口的片段。
用户数值小于参考时：肩髋相对高度波动少于参考。
用户数值大于参考时：肩髋相对高度波动较大；查看是否借躯干带动器械。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/seated_leg_curl.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 屈膝带动滚垫 | 屈膝阶段髋角波动范围<br>`hip_range_curl` | 检查大腿与躯干夹角随屈膝改变的程度。 |
| 受控伸膝还原 | 膝部伸展回程平均角速率<br>`knee_speed_return` | 对照伸膝回程节奏，配重碰撞另需器械证据。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `machine_axis_pad` | 核验膝与转轴、滚垫位于小腿下端和大腿固定。 | 器械轴点/滚垫/座面检测，或人工标定位置与设置。 |
| `seat_contact` | 检测臀部离座、抬大腿借力。 | 座面与臀/大腿轮廓及相对位置，不能由髋点一个像素判断。 |
| `weight_stack_impact` | 检测配重片撞击与快速回弹。 | 配重片视频/声音、原始时间轨迹；人体骨架不包含配重片。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/seated_leg_curl.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/seated_leg_curl.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `seated_leg_curl` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只在 terminal 保持更大膝角，应报告屈膝终点幅度差。
2. 合成：膝角相同但躯干摇摆，hip/torso_stability 应变化。
3. 边界：器械遮住膝点时，不能用滚垫位置伪造膝坐标。
4. 真实待采：臀部离座、正常稳定、配重片撞击，分别验证对应扩展。
5. 版本：机器转轴/座椅设置变化需要新参考元数据；腿屈伸不可混入。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action seated_leg_curl --out outputs/seated_leg_curl/template
python run_handoff.py compare --action seated_leg_curl --user outputs/seated_leg_curl/inputs/seated_leg_curl/user_deviation.trace.json --reference outputs/seated_leg_curl/inputs/seated_leg_curl/reference.trace.json --out outputs/seated_leg_curl/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/seated_leg_curl/template/user.phases.json` 与 `outputs/seated_leg_curl/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
