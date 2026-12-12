# 05. 哑铃弯举

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`dumbbell_curl`；参考版本：`dumbbell_curl_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 6 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/dumbbell_curl.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/dumbbell_curl.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

站姿，双哑铃，掌向前。站稳，上臂自然垂在身体两侧，手腕与前臂对齐。屈肘将哑铃抬近肩部，上臂尽量留在起始位置，再下放。到参考屈肘终点并受控回到接近伸肘的起始位。
旋转握法与掌向内的锤式版单独标记。

**本项判断设计：** 这套参考是站姿、双手掌向前弯举。当前角度核心不具备握法分类能力；用户选择 action_id 只声明动作版本，不证明版本视觉核验已完成。

Excel 观察要求：侧面看肘与躯干，斜前看握法。
身体后仰或摆髋借力，上臂明显前甩，手腕明显折弯。

## 2. 怎么拍，哪些机位不能混比

默认左侧朝镜头，左肩、肘、腕、髋全程可见；站姿双哑铃，参考与用户的镜头朝向保持一致。

主配置只接受 `view=side`；用户和参考必须是同版本、同视角、同 `facing`。

斜前或近景确认掌心向前及双手是否同版本；本侧面核心主要比较近侧，远侧对称尚需扩展。

**同侧比较**　本页点号、区域、方向和示例以练习者自身左侧为例。用户与参考均填 `visible_side="left"` 或均填 `visible_side="right"`。两路同为右侧时，后端[映射点号和区域](../../../src/movesight/handoff/sides.py)，例如肩 11→12、肘 13→14、腕 15→16、髋 23→24、膝 25→26、踝 27→28、脚跟 29→30、前足 31→32。指标 ID 和原始画面不变。`facing` 记录画面朝向，两路也须一致。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘屈伸、上臂相对躯干、肩髋水平关系 |
| 13 | 左肘 | 左肘屈伸、上臂相对躯干 |
| 15 | 左腕 | 左肘屈伸 |
| 23 | 左髋 | 上臂相对躯干、肩髋水平关系 |

身体区域：左小臂（13—15）；左大臂（11—13）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/dumbbell_curl` 请使用新路径。

```powershell
python scripts/verify_42.py --action dumbbell_curl --auto --examples outputs/dumbbell_curl/inputs --out outputs/dumbbell_curl/check.json
python run_handoff.py stages --action dumbbell_curl --trace outputs/dumbbell_curl/inputs/dumbbell_curl/user_deviation.trace.json --out outputs/dumbbell_curl/user.trace.json
python run_handoff.py stages --action dumbbell_curl --trace outputs/dumbbell_curl/inputs/dumbbell_curl/reference.trace.json --out outputs/dumbbell_curl/reference.trace.json
python run_handoff.py compare --action dumbbell_curl --user outputs/dumbbell_curl/user.trace.json --reference outputs/dumbbell_curl/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/dumbbell_curl/auto.json
```

打开 `outputs/dumbbell_curl/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

接近伸肘起点 → 屈肘举起 → 屈肘终点 → 受控下放 → 返回起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `extended` | 接近伸肘起点 | 上臂在身体两侧，掌心向前由人工确认。 |
| `curl` | 屈肘举起 | 肘角减小，腕向肩靠近。 |
| `top` | 屈肘终点 | 到达同版参考上端，上臂不应靠前甩追加行程。 |
| `lower` | 受控下放 | 肘角逐渐增大。 |
| `finish` | 返回起点 | 回到接近伸肘位置。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘屈伸 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.50 | 4 / 35 degree | * |
| 上臂相对躯干 / `left_upper_arm` | `[23, 11, 13]`，`angle` | 0.30 | 4 / 25 degree | * |
| 肩髋水平关系 / `torso` | `[11, 23]`，`horizontal_offset` | 0.20 | 0.025 / 0.2 torso_length | * |

### `elbow` — 左肘屈伸

计算：夹角 ∠ABC（度，0–180）。相同阶段比较角度，起点和终点方向的解释必须不同。
用户数值小于参考时：肘角小于参考；若在起点，可能未充分下放；若在上端，仅说明屈肘更多。
用户数值大于参考时：肘角大于参考；上端可能屈肘幅度不足。

### `upperarm` — 上臂相对躯干

计算：夹角 ∠ABC（度，0–180）。髋肩肘夹角用于上臂离开躯干方向的投影代理。
用户数值小于参考时：上臂相对躯干角偏小；核对上臂是否保持参考位置。
用户数值大于参考时：上臂相对躯干角偏大；检查肘是否前甩。

### `trunk_offset` — 肩髋水平关系

计算：(x_A−x_B) / L（必须同 facing）。有符号水平差依赖镜头朝向；只在相同 facing 下解释，不能硬编码正值等于后仰。
用户数值小于参考时：左肩相对左髋的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左肩相对左髋的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/dumbbell_curl.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 屈肘举起 | 屈肘中上臂相对躯干摆幅<br>`upperarm_range_curl` | 对照弯举过程中上臂朝向是否随前臂一起大幅改变。 |
| 屈肘举起 | 躯干横向偏移范围<br>`trunk_offset_range_curl` | 并排查看肩与髋的相对横移，确认镜头固定。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `supinated_grip` | 确认掌心向前，排除锤式与旋转握法版本。 | 手部关键点、手掌朝向和哑铃近景；全身 33 点不能可靠确认前臂旋前/旋后。 |
| `wrist_bend` | 判断握铃时明显折腕。 | 手腕、掌指关节和哑铃轴线可见的近景。 |
| `body_momentum` | 区分上臂前甩与身体摆髋借力。 | 原始时间上的躯干/上臂速度、参考事件和教师标签，不能由速度配准后的曲线直接判断。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/dumbbell_curl.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/dumbbell_curl.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `dumbbell_curl` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只在 top 增大肘角，应报告上端幅度差；只在 extended 减小肘角应报告起点没回到同版参考。
2. 合成：上臂随屈肘向前移而肘角不变，upperarm 仍应检测到差异。
3. 边界：左右 facing 不同应拒绝直接比较，避免水平差反号。
4. 真实待采：掌向前/锤式同样肘角可得相同几何分，必须在版本未核验提示中明确。
5. 真实待采：稳定、摆髋、折腕分开标注，不将当前几何相似度当成完整技术评价。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action dumbbell_curl --out outputs/dumbbell_curl/template
python run_handoff.py compare --action dumbbell_curl --user outputs/dumbbell_curl/inputs/dumbbell_curl/user_deviation.trace.json --reference outputs/dumbbell_curl/inputs/dumbbell_curl/reference.trace.json --out outputs/dumbbell_curl/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/dumbbell_curl/template/user.phases.json` 与 `outputs/dumbbell_curl/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
