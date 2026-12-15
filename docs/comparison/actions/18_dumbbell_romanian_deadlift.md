# 18. 哑铃罗马尼亚硬拉

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_romanian_deadlift`；参考版本：`dumbbell_romanian_deadlift_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 19 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_romanian_deadlift.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_romanian_deadlift.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

双脚站姿，双哑铃。站直，哑铃在大腿附近，膝微屈。髋向后移，躯干前倾，哑铃靠腿下降，再以伸髋站起。下降至能维持所选姿态和膝微屈的范围，再回到站立。
底部随版本和个体范围确定，示范记录终点。

**本项判断设计：** RDL 的区别是从站姿起始、以髋后移为主、膝保持该版微屈，不以触地为完成条件。向更深下放并不自动更高分；与目标终点不同的两个人应使用相应参考或允许范围。

Excel 观察要求：侧面优先，露出髋膝和哑铃。
屈膝幅度越来越大而变成下蹲，哑铃离腿明显，顶端后仰。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，全身、髋膝与双哑铃完整入镜；从站直开始，记录个人/版本底部终点。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补双铃是否对称靠腿；侧面不能直接测双侧负重。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 髋铰链角度 |
| 15 | 左腕 | 腕到小腿线代理 |
| 23 | 左髋 | 髋铰链角度、膝微屈轨迹 |
| 25 | 左膝 | 髋铰链角度、膝微屈轨迹、腕到小腿线代理、膝踝水平关系 |
| 27 | 左踝 | 膝微屈轨迹、腕到小腿线代理、膝踝水平关系 |

身体区域：左大腿（23—25）；左小腿（25—27）；左小臂（13—15）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_romanian_deadlift` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_romanian_deadlift --auto --examples outputs/dumbbell_romanian_deadlift/inputs --out outputs/dumbbell_romanian_deadlift/check.json
python run_handoff.py stages --action dumbbell_romanian_deadlift --trace outputs/dumbbell_romanian_deadlift/inputs/dumbbell_romanian_deadlift/user_deviation.trace.json --out outputs/dumbbell_romanian_deadlift/user.trace.json
python run_handoff.py stages --action dumbbell_romanian_deadlift --trace outputs/dumbbell_romanian_deadlift/inputs/dumbbell_romanian_deadlift/reference.trace.json --out outputs/dumbbell_romanian_deadlift/reference.trace.json
python run_handoff.py compare --action dumbbell_romanian_deadlift --user outputs/dumbbell_romanian_deadlift/user.trace.json --reference outputs/dumbbell_romanian_deadlift/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_romanian_deadlift/auto.json
```

打开 `outputs/dumbbell_romanian_deadlift/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

站直持铃 → 髋后移前倾 → 参考下放终点 → 伸髋回站 → 站直结束

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `stand` | 站直持铃 | 双铃在大腿附近，膝微屈。 |
| `hinge` | 髋后移前倾 | 髋屈曲增加，膝角相对保持所选微屈范围。 |
| `bottom` | 参考下放终点 | 到能维持本版姿态的参考范围，不强制触地。 |
| `extend` | 伸髋回站 | 髋角增大，哑铃随手靠腿上移。 |
| `finish` | 站直结束 | 回到原站姿，不靠后仰追加高度。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 髋铰链角度 / `left_thigh` | `[11, 23, 25]`，`angle` | 0.40 | 4 / 35 degree | * |
| 膝微屈轨迹 / `left_shin` | `[23, 25, 27]`，`angle` | 0.30 | 4 / 25 degree | * |
| 腕到小腿线代理 / `left_forearm` | `[25, 15, 27]`，`line_offset` | 0.15 | 0.03 / 0.3 torso_length | * |
| 膝踝水平关系 / `left_shin` | `[25, 27]`，`horizontal_offset` | 0.15 | 0.025 / 0.22 torso_length | * |

### `hip` — 髋铰链角度

计算：夹角 ∠ABC（度，0–180）。主要比较髋屈伸，不把哑铃接近地面作为统一目标。
用户数值小于参考时：髋角比参考小；下放更多，是否适合目标需由参考/老师判断。
用户数值大于参考时：髋角比参考大；底部可能前倾幅度不足。

### `knee` — 膝微屈轨迹

计算：夹角 ∠ABC（度，0–180）。膝角需要与同版轨迹比较，不能任意要求完全锁直。
用户数值小于参考时：膝屈曲多于参考；核对是否逐渐变成下蹲。
用户数值大于参考时：膝更伸；核对是否离开本版微屈姿态。

### `hand_shin_proxy` — 腕到小腿线代理

计算：dist(B, line(A,C)) / L（无符号）。判断手部轨迹相对腿的位置；哑铃实体仍需要检测。
用户数值小于参考时：手更贴近小腿投影线；仅说明手部位置。
用户数值大于参考时：手偏离小腿线更多；查看哑铃是否离腿。

### `knee_ankle_shift` — 膝踝水平关系

计算：(x_A−x_B) / L（必须同 facing）。与同朝向参考比较，不能用此值单独定义膝前移危险。
用户数值小于参考时：左膝相对左踝的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左膝相对左踝的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_romanian_deadlift.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 髋后移前倾 | 俯身时膝角波动范围<br>`knee_range_hinge` | 对照屈髋过程中维持微屈膝姿势的变化。 |
| 站直持铃 → 参考下放终点 | 站立至俯身终点髋角变化<br>`hip_change_bottom` | 使用同练法的个人参考，核对俯身范围。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `dumbbell_path` | 比较两只哑铃与腿的实际距离、终点和不同步。 | 双哑铃物体跟踪及双侧清晰机位。 |
| `personal_range` | 将个人可维持姿态的终点设成单独参考。 | 老师审核的参考范围/动作版本，必要时多段示范；不是软件自行决定训练极限。 |
| `lumbar_and_lockout` | 判断腰背局部形态以及顶端后仰。 | 侧面躯干轮廓、更多点和有符号身体角度；肩髋两点不足以测局部脊柱。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_romanian_deadlift.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_romanian_deadlift.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_romanian_deadlift` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：髋角相同但底部膝更屈，应由 knee 指标识别“更像下蹲”的几何差。
2. 合成：膝轨迹相同而底部髋角更大，应报告幅度差。
3. 边界：哑铃不可见仍可给骨架诊断，但必须保留器械路径未判断。
4. 真实待采：同目标 RDL、明显屈膝下蹲、铃离腿、顶端后仰分别标注。
5. 版本：不同底部终点分别审核，不能用另一人的最长幅度作为所有人的标准。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_romanian_deadlift --out outputs/dumbbell_romanian_deadlift/template
python run_handoff.py compare --action dumbbell_romanian_deadlift --user outputs/dumbbell_romanian_deadlift/inputs/dumbbell_romanian_deadlift/user_deviation.trace.json --reference outputs/dumbbell_romanian_deadlift/inputs/dumbbell_romanian_deadlift/reference.trace.json --out outputs/dumbbell_romanian_deadlift/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_romanian_deadlift/template/user.phases.json` 与 `outputs/dumbbell_romanian_deadlift/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
