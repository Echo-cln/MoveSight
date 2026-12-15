# 21. 双脚站姿提踵

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`standing_calf_raise`；参考版本：`standing_calf_raise_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 22 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/standing_calf_raise.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/standing_calf_raise.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

平地、双脚站姿，可轻扶。双脚前脚掌和脚跟都着地，身体站稳。通过前脚掌支撑抬起双脚跟，再受控回落。双脚跟在参考幅度内抬起并稳定落回起始位。
平地、台阶版分别记录。

**本项判断设计：** 此版是平地双脚站姿提踵，台阶版和单脚版另建参考。近侧脚跟抬高是已实现的代理，但“双脚是否同步”仍需让双脚完整可见并接入独立事件比较。低机位裁掉肩髋会使本版尺度/躯干指标不足；腕足局部尺度是后续扩展方向。

Excel 观察要求：低机位侧面看膝踝脚跟，脚跟保持完整入镜。
借屈膝弹起、身体前后摇摆，双脚跟明显不同步。

## 2. 怎么拍，哪些机位不能混比

低机位正侧面默认左侧朝镜头，但保持全身、近侧膝踝、脚跟和前足同时可见；平地双脚站姿，可轻扶。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

正面或后侧补拍两脚跟同步；单侧 2D 不足以验证双脚均匀承重。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 肩髋水平关系 |
| 23 | 左髋 | 近侧膝角、肩髋水平关系 |
| 25 | 左膝 | 近侧膝角、膝踝前足夹角 |
| 27 | 左踝 | 近侧膝角、膝踝前足夹角 |
| 29 | 左脚跟 | 脚跟相对前足高度 |
| 31 | 左前足点 | 脚跟相对前足高度、膝踝前足夹角 |

身体区域：左足（27、29、31）；左小腿（25—27）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/standing_calf_raise` 请使用新路径。

```powershell
python scripts/verify_42.py --action standing_calf_raise --auto --examples outputs/standing_calf_raise/inputs --out outputs/standing_calf_raise/check.json
python run_handoff.py stages --action standing_calf_raise --trace outputs/standing_calf_raise/inputs/standing_calf_raise/user_deviation.trace.json --out outputs/standing_calf_raise/user.trace.json
python run_handoff.py stages --action standing_calf_raise --trace outputs/standing_calf_raise/inputs/standing_calf_raise/reference.trace.json --out outputs/standing_calf_raise/reference.trace.json
python run_handoff.py compare --action standing_calf_raise --user outputs/standing_calf_raise/user.trace.json --reference outputs/standing_calf_raise/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/standing_calf_raise/auto.json
```

打开 `outputs/standing_calf_raise/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

双脚平放 → 双脚提踵 → 参考最高点 → 受控落跟 → 平地回到起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `flat` | 双脚平放 | 前足和脚跟着地、身体站稳。 |
| `rise` | 双脚提踵 | 脚跟相对前足上升，膝保持参考接近伸直状态。 |
| `top` | 参考最高点 | 达到该版幅度并停稳。 |
| `lower` | 受控落跟 | 脚跟下降，避免弹跳回弹。 |
| `finish` | 平地回到起点 | 脚跟回到原起始高度。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 脚跟相对前足高度 / `left_foot` | `[29, 31]`，`vertical_offset` | 0.45 | 0.015 / 0.16 torso_length | * |
| 近侧膝角 / `left_shin` | `[23, 25, 27]`，`angle` | 0.30 | 3 / 22 degree | * |
| 膝踝前足夹角 / `left_foot` | `[25, 27, 31]`，`angle` | 0.15 | 4 / 28 degree | * |
| 肩髋水平关系 / `torso` | `[11, 23]`，`horizontal_offset` | 0.10 | 0.02 / 0.18 torso_length | * |

### `heel_lift` — 脚跟相对前足高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。以脚跟—前足有符号高度差/躯干尺度表示提踵，必须鞋/脚跟清楚；地面接触仍要确认。
用户数值小于参考时：近侧脚跟比参考低；顶端核对提踵幅度。
用户数值大于参考时：近侧脚跟比参考高；与目标幅度比较，不要求越高越好。

### `knee` — 近侧膝角

计算：夹角 ∠ABC（度，0–180）。将膝屈伸代偿与脚跟抬高分开；下蹲再弹起不能只凭脚跟高度得高分。
用户数值小于参考时：膝比参考更屈；核对是否屈膝借力。
用户数值大于参考时：膝比参考更伸；核对本版起始姿态，不鼓励强行锁膝。

### `ankle_proxy` — 膝踝前足夹角

计算：夹角 ∠ABC（度，0–180）。粗略足踝投影角，受鞋和前足点质量影响；不能测真实踝关节扭矩。
用户数值小于参考时：踝部投影夹角小于参考；核对足部摆位。
用户数值大于参考时：踝部投影夹角大于参考；核对提踵过程中足部方向。

### `trunk_sway` — 肩髋水平关系

计算：(x_A−x_B) / L（必须同 facing）。同一 facing 的躯干倾斜代理，整个人平移不会由此完全检测。
用户数值小于参考时：左肩相对左髋的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左肩相对左髋的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/standing_calf_raise.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 双脚平放 → 参考最高点 | 平脚至顶端脚跟相对前足高度变化<br>`heel_lift_change_top` | 对比可见抬跟幅度，平台高度与负重需另外记录。 |
| 双脚提踵 | 抬跟阶段膝角波动范围<br>`knee_range_rise` | 回看提踵时的膝角是否也随之改变。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `bilateral_heel_timing` | 识别左右脚跟高度与原始起落时差。 | 同时看清双脚跟/前足的正面或后斜机位，独立时间事件；当前配置只核心比较近侧。 |
| `foot_contact` | 确认前足持续支撑与脚跟落地，区分弹跳。 | 地面线、足部轮廓、原始脚部速度；压力大小需足底传感。 |
| `support_and_load` | 记录轻扶、负重与平地/台阶版本。 | 参考元数据及扶物/负重证据；不能从骨架估计负重量。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/standing_calf_raise.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/standing_calf_raise.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `standing_calf_raise` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只减小 top 的脚跟高度，heel_lift 应降分。
2. 合成：脚跟到同高度但同时显著屈膝，knee 指标必须下降。
3. 边界：鞋跟/前足出画或躯干尺度不可用，完整分不可用。
4. 真实待采：两脚不同步、屈膝弹跳、正常受控落跟分别标注，不用单侧结果证明双侧一致。
5. 版本：台阶下沉起点不能和此平地回落起点直接比较。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action standing_calf_raise --out outputs/standing_calf_raise/template
python run_handoff.py compare --action standing_calf_raise --user outputs/standing_calf_raise/inputs/standing_calf_raise/user_deviation.trace.json --reference outputs/standing_calf_raise/inputs/standing_calf_raise/reference.trace.json --out outputs/standing_calf_raise/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/standing_calf_raise/template/user.phases.json` 与 `outputs/standing_calf_raise/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
