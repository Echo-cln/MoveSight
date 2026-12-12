# 19. 臀桥

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`glute_bridge`；参考版本：`glute_bridge_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 20 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/glute_bridge.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/glute_bridge.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

仰卧，双脚踩地，自重。仰卧屈膝，双脚平放，肩背与上臂在垫上。脚掌支撑，抬髋至肩—髋—膝大致成线，再受控降下。达到参考抬髋位置后回到地面起始位。
单腿臀桥和负重臀桥另建参考。

**本项判断设计：** 三项核心比较抬髋幅度和近侧腿位。不能因为肩髋膝角接近直线就声称腰椎没有过伸；也不能从单侧视频认定双侧骨盆平衡。

Excel 观察要求：正侧面看肩髋膝，斜前补拍双膝。
顶端靠腰明显拱起，左右骨盆高度不同，或回落失控。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，肩髋膝踝和垫面完整入镜；仰卧双脚踩地，采用自重双腿版。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前补双髋、双膝及足部；单腿/负重臀桥另建参考。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 肩髋膝夹角、髋相对肩高度 |
| 23 | 左髋 | 肩髋膝夹角、髋相对肩高度、近侧屈膝关系 |
| 25 | 左膝 | 肩髋膝夹角、近侧屈膝关系 |
| 27 | 左踝 | 近侧屈膝关系 |

身体区域：骨盆代理区（23—24 及其固定宽度邻域）；躯干四边形（11、12、24、23）；左小腿（25—27）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/glute_bridge` 请使用新路径。

```powershell
python scripts/verify_42.py --action glute_bridge --auto --examples outputs/glute_bridge/inputs --out outputs/glute_bridge/check.json
python run_handoff.py stages --action glute_bridge --trace outputs/glute_bridge/inputs/glute_bridge/user_deviation.trace.json --out outputs/glute_bridge/user.trace.json
python run_handoff.py stages --action glute_bridge --trace outputs/glute_bridge/inputs/glute_bridge/reference.trace.json --out outputs/glute_bridge/reference.trace.json
python run_handoff.py compare --action glute_bridge --user outputs/glute_bridge/user.trace.json --reference outputs/glute_bridge/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/glute_bridge/auto.json
```

打开 `outputs/glute_bridge/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

仰卧起点 → 抬髋 → 参考抬髋终点 → 受控降髋 → 回到起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `ground` | 仰卧起点 | 屈膝踩地，肩背与上臂有支撑。 |
| `raise` | 抬髋 | 骨盆上移，肩髋膝关系接近参考伸展。 |
| `top` | 参考抬髋终点 | 肩—髋—膝大致成线的所选参考顶端。 |
| `lower` | 受控降髋 | 髋下降，不能快速直接落回。 |
| `finish` | 回到起点 | 回到垫面起始位置。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 肩髋膝夹角 / `pelvis` | `[11, 23, 25]`，`angle` | 0.45 | 4 / 30 degree | * |
| 髋相对肩高度 / `torso` | `[23, 11]`，`vertical_offset` | 0.35 | 0.025 / 0.25 torso_length | * |
| 近侧屈膝关系 / `left_shin` | `[23, 25, 27]`，`angle` | 0.20 | 4 / 25 degree | * |

### `hip_extension` — 肩髋膝夹角

计算：夹角 ∠ABC（度，0–180）。接近直线时角度趋近 180°，但这不是腰椎曲率或骨盆真实倾角。
用户数值小于参考时：髋角比参考小；顶端可能抬髋幅度不足。
用户数值大于参考时：髋角比参考大；核对是否改变参考顶端姿态，不奖励过度拱腰。

### `hip_shoulder_height` — 髋相对肩高度

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。用归一高度差定位抬髋范围，起点和顶端分别比较。
用户数值小于参考时：髋相对肩低于参考；顶端核对是否抬到目标。
用户数值大于参考时：髋相对肩高于参考；查看顶端是否偏离所选姿态。

### `knee` — 近侧屈膝关系

计算：夹角 ∠ABC（度，0–180）。膝角可反映脚距/动作几何变化，不直接给脚的理想绝对距离。
用户数值小于参考时：膝角比参考小；核对脚距和起始摆位。
用户数值大于参考时：膝角比参考大；核对脚是否离臀更远或摆位变化。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/glute_bridge.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 仰卧起点 → 参考抬髋终点 | 从仰卧到抬髋顶端的髋角变化<br>`hip_extension_change_top` | 核对肩髋膝的相对位置，参考投影无法独立确认腰椎形态。 |
| 受控降髋 | 回落时髋肩相对高度平均速率<br>`hip_shoulder_height_speed_lower` | 对照髋部落下的节奏，另看原片确认接触情况。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `pelvis_symmetry` | 检测左右骨盆高度不同和双膝内外偏移。 | 斜前双侧髋膝可见，避免侧拍远侧点遮挡。 |
| `lumbar_arch` | 区分伸髋与明显拱腰。 | 躯干/腰部轮廓、骨盆方向或额外关键点与人工标签；肩髋膝共线不能排除腰拱。 |
| `floor_contact_tempo` | 判断足底支撑、肩背接触和回落失控。 | 垫面/足部接触证据与原始时间速度，必要时人工标注。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/glute_bridge.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/glute_bridge.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `glute_bridge` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只降低 top 的髋高度，髋角和髋肩高度指标应降分。
2. 合成：改变脚距但保持髋高，膝角指标应出现差异。
3. 边界：髋被宽松衣物/身体遮挡、或未拍到脚，完整分不可用。
4. 真实待采：抬髋不足、明显拱腰、单侧偏高、快速落髋分别标注。
5. 版本：单腿/负重版不能和自重双脚版直接打分。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action glute_bridge --out outputs/glute_bridge/template
python run_handoff.py compare --action glute_bridge --user outputs/glute_bridge/inputs/glute_bridge/user_deviation.trace.json --reference outputs/glute_bridge/inputs/glute_bridge/reference.trace.json --out outputs/glute_bridge/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/glute_bridge/template/user.phases.json` 与 `outputs/glute_bridge/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
