# 10. 坐姿器械肩推

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`machine_shoulder_press`；参考版本：`machine_shoulder_press_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 11 行；分类：上肢。
- 配置入口：[JSON](../../../configs/handoff/actions/machine_shoulder_press.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/machine_shoulder_press.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

按器械说明调整座椅，使手柄起点接近肩高。双脚踩稳，背部有支撑。将手柄向上推至手臂接近伸直，再受控回到肩侧。

**本项判断设计：** 坐姿器械肩推与哑铃肩推分别记录。器械限制轨迹，腕点不能代替手柄轨道；座椅高度和型号须写入参考元数据以防跨器械误评分。

Excel 观察要求：斜前看手柄和双肘是否同步，侧面看躯干后仰或臀部离座。

## 2. 怎么拍，哪些机位不能混比

左斜前拍坐姿器械肩推，双肩肘腕、手柄与靠背完整入镜；记录座椅高度及器械型号。

主配置只接受 `view=oblique`；用户和参考必须是同版本、同视角、同 `facing`。

侧面补拍躯干与臀部是否离座。不同器械轨道不能仅按动作名称混用参考。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 11 | 左肩 | 左肘伸展、肩髋高度稳定性 |
| 12 | 右肩 | 右肘伸展 |
| 13 | 左肘 | 左肘伸展 |
| 14 | 右肘 | 右肘伸展 |
| 15 | 左腕 | 左肘伸展、双腕高度关系 |
| 16 | 右腕 | 右肘伸展、双腕高度关系 |
| 23 | 左髋 | 肩髋高度稳定性 |

身体区域：左小臂（13—15）；右小臂（14—16）；躯干四边形（11、12、24、23）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个完整周期。输出目录 `outputs/machine_shoulder_press` 请使用新路径。

```powershell
python scripts/verify_42.py --action machine_shoulder_press --auto --examples outputs/machine_shoulder_press/inputs --out outputs/machine_shoulder_press/check.json
python run_handoff.py stages --action machine_shoulder_press --trace outputs/machine_shoulder_press/inputs/machine_shoulder_press/user_deviation.trace.json --out outputs/machine_shoulder_press/user.trace.json
python run_handoff.py stages --action machine_shoulder_press --trace outputs/machine_shoulder_press/inputs/machine_shoulder_press/reference.trace.json --out outputs/machine_shoulder_press/reference.trace.json
python run_handoff.py compare --action machine_shoulder_press --user outputs/machine_shoulder_press/user.trace.json --reference outputs/machine_shoulder_press/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/machine_shoulder_press/auto.json
```

打开 `outputs/machine_shoulder_press/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

肩侧手柄起点 → 推起手柄 → 近伸臂顶端 → 受控回落 → 回到起点

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出完整周期，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `start` | 肩侧手柄起点 | 调座后坐稳，手柄起点接近肩高。 |
| `press` | 推起手柄 | 双肘逐渐伸展，腕随手柄上移。 |
| `top` | 近伸臂顶端 | 到达器械允许且参考定义的终点。 |
| `return` | 受控回落 | 双肘屈曲回到肩侧。 |
| `finish` | 回到起点 | 回到同一手柄位置，不借反弹进入下次。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左肘伸展 / `left_forearm` | `[11, 13, 15]`，`angle` | 0.30 | 5 / 35 degree | * |
| 右肘伸展 / `right_forearm` | `[12, 14, 16]`，`angle` | 0.30 | 5 / 35 degree | * |
| 双腕高度关系 / `torso` | `[15, 16]`，`vertical_offset` | 0.20 | 0.03 / 0.25 torso_length | * |
| 肩髋高度稳定性 / `torso` | `[11, 23]`，`stability` | 0.20 | 0.01 / 0.12 torso_length | press, return |

### `left_elbow` — 左肘伸展

计算：夹角 ∠ABC（度，0–180）。左肘角与同器械参考比较。
用户数值小于参考时：左肘在本阶段更屈，顶端时核对参考伸展。
用户数值大于参考时：左肘在本阶段更伸，回程时核对起点。

### `right_elbow` — 右肘伸展

计算：夹角 ∠ABC（度，0–180）。右肘独立比较，腕点只代理手柄运动。
用户数值小于参考时：右肘更屈，顶端时核对参考伸展。
用户数值大于参考时：右肘更伸，回程时核对起点。

### `wrist_balance` — 双腕高度关系

计算：(y_B−y_A) / L（图像 y 向下，正值表示 A 更高）。同帧高度关系，器械联动并不自动证明人体两侧承重相等。
用户数值小于参考时：左腕相对右腕偏低；检查左侧是否未同步到位。
用户数值大于参考时：左腕相对右腕偏高；检查右侧是否未同步到位。

### `torso_stability` — 肩髋高度稳定性

计算：阶段内 std[(y_B−y_A)/L]（至少多个有效帧）。阶段内归一肩髋高度差标准差，仅作躯干变化代理。
用户数值小于参考时：肩髋相对高度波动小于参考。
用户数值大于参考时：躯干高度关系波动较大；请检查是否随推举抬身。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 2 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/machine_shoulder_press.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 推起手柄 | 左右肘伸展四分之一行程时差<br>`left_elbow_right_elbow_lag25_press` | 观察伸肘时序，器械手柄需通过额外标记单独追踪。 |
| 近伸臂顶端 | 推举顶部双腕高度差峰值<br>`wrist_balance_peak_top` | 正值表示左腕较高，请核对双手位置和拍摄角度。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `machine_setup` | 核验座椅、起始手柄高度和器械轨道。 | 器械型号/座椅设置元数据、手柄和靠背检测或人工标定。 |
| `seat_contact` | 检查臀部离座、背部离靠背或后仰。 | 侧面座面/人体轮廓和接触关系，不能只凭髋点高度断言。 |
| `handle_timing` | 识别双手柄真实启动/到顶时差。 | 独立器械端点跟踪和原始时间事件。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/machine_shoulder_press.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/machine_shoulder_press.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `machine_shoulder_press` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只让一侧顶端伸展不足，对应肘和腕高差指标定位该侧。
2. 合成：双腕同高但两肘均弯曲，不能因对称就高分；两个肘指标仍下降。
3. 边界：手柄遮挡腕点，完整演示分不可用。
4. 真实待采：臀离座、背离靠背及正常坐稳录像，接触判断需额外标注。
5. 版本：不同座椅高度/器械型号应分参考，不把差异全部归咎于用户。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action machine_shoulder_press --out outputs/machine_shoulder_press/template
python run_handoff.py compare --action machine_shoulder_press --user outputs/machine_shoulder_press/inputs/machine_shoulder_press/user_deviation.trace.json --reference outputs/machine_shoulder_press/inputs/machine_shoulder_press/reference.trace.json --out outputs/machine_shoulder_press/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/machine_shoulder_press/template/user.phases.json` 与 `outputs/machine_shoulder_press/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
