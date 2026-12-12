# 15. 杠铃背蹲

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`barbell_back_squat`；参考版本：`barbell_back_squat_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 16 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/barbell_back_squat.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/barbell_back_squat.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

双脚站姿，杠铃在上背。出架并站稳后开始，杠铃稳定放在上背。屈髋屈膝降低身体，达到目标深度后站起。目标深度清楚，回到稳定站立，杠铃全程受控。
素材记录高杠或低杠版本以及配重。深度由老师确认。

**本项判断设计：** 动作版本为杠铃背蹲。高杠和低杠不同；先明确此版深度目标，不能混用哑铃/徒手参考。 侧面核心判断近侧角度、髋膝高度和抬跟代理，膝内移、负重路径和局部腰椎形态各需要专门证据。归一化不能消除股骨长度/躯干比例差异，最终容差要按真人样本标定。

Excel 观察要求：侧面取全身和杠铃，斜前补拍膝脚。
侧面可见脚跟明显抬起或杠铃路径明显跑偏，正面可见左右明显失衡。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，近似正侧面固定机位，髋膝踝、脚跟/前足完整可见。全身与整根杠铃都入镜，记录高杠或低杠、配重和站距。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

正面或斜前另拍膝脚方向与双侧失衡；两种视角分别建立比较，不把侧面参考与正面用户强行配准。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 近侧左髋角 |
| 23 | 左髋 | 近侧左膝角、近侧左髋角、髋膝高度差 |
| 25 | 左膝 | 近侧左膝角、近侧左髋角、髋膝高度差 |
| 27 | 左踝 | 近侧左膝角 |
| 29 | 左脚跟 | 脚跟相对前足高度 |
| 31 | 左前足点 | 脚跟相对前足高度 |

身体区域：左小腿（25—27）；左大腿（23—25）；左足（27、29、31）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/barbell_back_squat` 请使用新路径。

```powershell
python scripts/verify_42.py --action barbell_back_squat --auto --examples outputs/barbell_back_squat/inputs --out outputs/barbell_back_squat/check.json
python run_handoff.py stages --action barbell_back_squat --trace outputs/barbell_back_squat/inputs/barbell_back_squat/user_deviation.trace.json --out outputs/barbell_back_squat/user.trace.json
python run_handoff.py stages --action barbell_back_squat --trace outputs/barbell_back_squat/inputs/barbell_back_squat/reference.trace.json --out outputs/barbell_back_squat/reference.trace.json
python run_handoff.py compare --action barbell_back_squat --user outputs/barbell_back_squat/user.trace.json --reference outputs/barbell_back_squat/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/barbell_back_squat/auto.json
```

打开 `outputs/barbell_back_squat/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

稳定站立 → 屈髋屈膝下降 → 目标深度 → 伸髋伸膝起身 → 站稳结束

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `stand` | 稳定站立 | 在该版站距和脚尖朝向下站稳，记录参考起始姿势。 |
| `descend` | 屈髋屈膝下降 | 髋膝角逐渐变小，身体向下。 |
| `bottom` | 目标深度 | 到达该版参考低点；大腿接近水平只是示范口径，容许范围待老师确认。 |
| `ascend` | 伸髋伸膝起身 | 髋膝共同伸展返回。 |
| `finish` | 站稳结束 | 回到起始站姿并稳定。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 近侧左膝角 / `left_shin` | `[23, 25, 27]`，`angle` | 0.40 | 4 / 35 degree | * |
| 近侧左髋角 / `left_thigh` | `[11, 23, 25]`，`angle` | 0.25 | 4 / 35 degree | * |
| 髋膝高度差 / `left_thigh` | `[23, 25]`，`vertical_offset` | 0.20 | 0.025 / 0.25 torso_length | * |
| 脚跟相对前足高度 / `left_foot` | `[29, 31]`，`vertical_offset` | 0.15 | 0.02 / 0.2 torso_length | * |

### `knee` — 近侧左膝角

计算：夹角 ∠ABC（度，0–180）。关节角用于同阶段参考比较，不把固定角阈值当作所有人的深蹲深度。
用户数值小于参考时：膝角小于参考；本阶段屈膝更多，不能自动判更好。
用户数值大于参考时：膝角大于参考；底部时提示与该版深度有差异。

### `hip` — 近侧左髋角

计算：夹角 ∠ABC（度，0–180）。肩—髋—膝角显示髋/躯干整体几何，不能测腰椎曲率。
用户数值小于参考时：髋角小于参考；核对躯干前倾与下蹲深度。
用户数值大于参考时：髋角大于参考；核对髋是否达到同版目标。

### `thigh_height` — 髋膝高度差

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。(膝 y−髋 y)/躯干尺度；近零只说明投影髋膝近同高，不证明足底接触或真实大腿水平。
用户数值小于参考时：髋相对膝更低；结合所选幅度判断，不奖励无限加深。
用户数值大于参考时：髋相对膝更高；底部可能未到本版目标。

### `heel_forefoot` — 脚跟相对前足高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。脚跟和前足点的相对竖直差仅是抬跟代理，需要可见地面才能确认离地。
用户数值小于参考时：脚跟相对前足更低；查看鞋底/地面关系是否变化。
用户数值大于参考时：脚跟相对前足更高；核对是否有抬跟，需结合地面原帧。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/barbell_back_squat.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 稳定站立 → 目标深度 | 起始到最低阶段的膝角变化<br>`knee_change_bottom` | 比较站立和底部两帧的膝角，核对相同杠位版本。 |
| 伸髋伸膝起身 | 髋膝伸展四分之一行程时差<br>`hip_knee_lag25_ascend` | 正值表示髋角较晚达到该段变化的四分之一，请回看起身。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `front_knee_tracking` | 检测正面膝部相对脚尖的内移及左右失衡。 | 固定正面/斜前补拍，双膝/踝/前足方向、可信二维投影和人工标签；侧面无法判断内扣。 |
| `ground_contact` | 确认脚跟真正离地与足底支撑。 | 地面线、鞋/足轮廓、脚跟点及必要的压力证据；抬跟代理不是接触测量。 |
| `depth_target` | 将本版深度与教师审核的可接受范围关联。 | 教师审核参考视频、标注目标幅度/版本；不自行设医学安全深度。 |
| `bar_path` | 测量杠铃路径、杠位和左右倾斜。 | 杠铃两端/杠轴的物体关键点、透视和地面标定；肩线不等于杠铃线。 |
| `lumbar_shape` | 判断腰背局部形态是否明显改变。 | 侧面躯干轮廓、更多脊柱点或经验证三维；33 点没有腰椎关键点。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/barbell_back_squat.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/barbell_back_squat.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `barbell_back_squat` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：参考复制为用户应为 100；只在 bottom 减少下降幅度，膝角与髋膝高度指标应降分并定位底部。
2. 合成：在同深度增加脚跟相对前足高度，heel_forefoot 应变化；提示只能说核对抬跟。
3. 边界：脚跟出画时不能以膝角正常代替脚部证据，整次演示分不可用。
4. 真实待采：同目标正常/半程/抬跟，正面膝内移另录；用老师标注检验侧面哪些能判、哪些不能。
5. 版本：高杠和低杠不同；先明确此版深度目标，不能混用哑铃/徒手参考。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action barbell_back_squat --out outputs/barbell_back_squat/template
python run_handoff.py compare --action barbell_back_squat --user outputs/barbell_back_squat/inputs/barbell_back_squat/user_deviation.trace.json --reference outputs/barbell_back_squat/inputs/barbell_back_squat/reference.trace.json --out outputs/barbell_back_squat/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/barbell_back_squat/template/user.phases.json` 与 `outputs/barbell_back_squat/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
