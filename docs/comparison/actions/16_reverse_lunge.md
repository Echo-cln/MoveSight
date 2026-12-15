# 16. 反向弓步

[42 个动作索引](../ACTION_INDEX.md) · [动作 ID 对照](../动作映射.md)

- 稳定动作 ID：`reverse_lunge`；参考版本：`reverse_lunge_excel_v1`。
- 唯一来源：原始 Excel「动作分类」第 17 行；分类：下肢。
- 配置入口：[JSON](../../../configs/handoff/actions/reverse_lunge.json)；专项扩展：[Python](../../../src/movesight/handoff/actions/reverse_lunge.py)。
- 当前状态：`configured`。通用几何指标可计算，支持自动分段和人工标注。真人准确率与评分阈值待验证。

## 1. 参考版本与判断边界

徒手，交替后撤。双脚并立或髋宽站稳。一脚向后撤，前后膝屈曲下降，再推回并脚，换侧。单侧完成后撤、下降和返回站稳。完整双侧示范左右各做一遍。
后膝与地面的距离按该版目标，保持清楚可见。

**本项判断设计：** 必须记左右各一次；单侧只有一次时，不能补齐另一侧后输出完整分。后撤侧与前腿不同：左脚后撤时看前膝应看右膝。双踝投影距离不能同时当成准确步长与步宽。

Excel 观察要求：斜前看前膝和步宽，侧面看后撤与下降。
前脚脚跟明显抬起、前膝明显内移或失去平衡。

## 2. 怎么拍，哪些机位不能混比

左斜前全身拍摄，双髋膝踝与脚尖完整可见，后撤空间充足；左右各一次组成一组。

主配置只接受 `view=oblique`；用户和参考必须是同版本、同视角、同 `facing`。

侧面补后撤步距和后膝离地距离；斜前角度必须与参考接近，避免膝投影变化被误判。

## 3. 看哪些点，覆盖哪些身体区域

| 点号 | 名称 | 在本动作中的用途 |
|---|---|---|
| 23 | 左髋 | 左膝屈伸角 |
| 24 | 右髋 | 右膝屈伸角 |
| 25 | 左膝 | 左膝屈伸角、左膝踝水平关系 |
| 26 | 右膝 | 右膝屈伸角、右膝踝水平关系 |
| 27 | 左踝 | 左膝屈伸角、双踝投影间距、左膝踝水平关系 |
| 28 | 右踝 | 右膝屈伸角、双踝投影间距、右膝踝水平关系 |

身体区域：左小腿（25—27）；右小腿（26—28）；骨盆代理区（23—24 及其固定宽度邻域）。

角度先按图像宽高修正横纵坐标，不能直接把归一化 x/y 当等比例平面。归一化长度 L 优先取肩中点到髋中点长度；侧面远侧不可见时，公共引擎可降级为同侧可见肩—髋长度并记录来源。用户与参考尺度来源应保持一致；没有可靠尺度时，归一化指标未知。

这里的区域是骨架线段/四边形的投影代理。区域重叠只作辅助展示；它不是实际人体皮肤轮廓、肌肉截面积、前后表面或接触力。缺测点不能用对侧复制或零坐标补成正常。

## 4. 怎么分阶段

### 自动分段与复核

在仓库根目录执行下列命令。先生成带已知边界的合成骨架，再用 `stages` 忽略这些边界，分别推算用户和参考的候选阶段。最后按自动分段比较一个左右交替组。输出目录 `outputs/reverse_lunge` 请使用新路径。

```powershell
python scripts/verify_42.py --action reverse_lunge --auto --examples outputs/reverse_lunge/inputs --out outputs/reverse_lunge/check.json
python run_handoff.py stages --action reverse_lunge --trace outputs/reverse_lunge/inputs/reverse_lunge/user_deviation.trace.json --out outputs/reverse_lunge/user.trace.json
python run_handoff.py stages --action reverse_lunge --trace outputs/reverse_lunge/inputs/reverse_lunge/reference.trace.json --out outputs/reverse_lunge/reference.trace.json
python run_handoff.py compare --action reverse_lunge --user outputs/reverse_lunge/user.trace.json --reference outputs/reverse_lunge/reference.trace.json --auto-phases --cycle 1 --reference-cycle 1 --allow-provisional --out outputs/reverse_lunge/auto.json
```

打开 `outputs/reverse_lunge/user.trace.json`，按 `stage_detection.cycles` 中的原帧号和时间核对下列顺序。

双脚站稳 → 左脚后撤并下降 → 左后撤低点 → 左脚返回 → 右脚后撤并下降 → 右后撤低点 → 右脚返回站稳

有多段时编号从 1 开始。用户要逐段和同一参考比较，可将最后一条比较命令中的 `--cycle 1` 换成 `--all-cycles`。若未检出左右交替的一组动作，查看 `reason_codes` 并复查起止画面和遮挡。`compare --auto-phases` 保留已有人工标注，`stages` 单独重算。详见[自动分段与连续周期](../自动分段.md)。

### 人工复核依据

| 阶段 ID | 中文阶段 | 进入/完成依据 |
|---|---|---|
| `start` | 双脚站稳 | 并立或髋宽站姿，与参考一致。 |
| `left_back` | 左脚后撤并下降 | 左脚向后，右腿成为前腿；记录后撤与下降过程。 |
| `left_bottom` | 左后撤低点 | 左腿在后、右腿在前的参考低点。 |
| `left_return` | 左脚返回 | 推回并站稳后再换侧。 |
| `right_back` | 右脚后撤并下降 | 右脚向后，左腿成为前腿。 |
| `right_bottom` | 右后撤低点 | 右腿在后、左腿在前的参考低点。 |
| `right_return` | 右脚返回站稳 | 右脚返回，完成左右各一次。 |

**人工标注和复核。** 两段视频各自按原始帧号写 `phases`，同名阶段内再做配准。每段开始/结束帧必须存在，阶段按表中顺序且不重叠；允许用户与参考用时不同。阶段窗口不要只有一帧来假装运动或稳定性。不能把整段按百分比机械切开，也不能把一次的一半与另一次的一半拼为完整动作。

## 5. 拿什么和参考比较，差异怎么影响分数

| 指标 / 区域 | 点号与算子 | 权重 | 演示容差 / 零分误差 | 适用阶段 |
|---|---|---:|---|---|
| 左膝屈伸角 / `left_shin` | `[23, 25, 27]`，`angle` | 0.30 | 5 / 35 degree | * |
| 右膝屈伸角 / `right_shin` | `[24, 26, 28]`，`angle` | 0.30 | 5 / 35 degree | * |
| 双踝投影间距 / `pelvis` | `[27, 28]`，`distance` | 0.20 | 0.05 / 0.45 torso_length | * |
| 左膝踝水平关系 / `left_shin` | `[25, 27]`，`horizontal_offset` | 0.10 | 0.03 / 0.25 torso_length | * |
| 右膝踝水平关系 / `right_shin` | `[26, 28]`，`horizontal_offset` | 0.10 | 0.03 / 0.25 torso_length | * |

### `left_knee` — 左膝屈伸角

计算：夹角 ∠ABC（度，0–180）。左腿在 left_back 时是后腿、right_back 时是前腿，提示必须附阶段，不能固定称左腿为前腿。
用户数值小于参考时：左膝屈曲多于参考；请按当前前/后腿角色查看。
用户数值大于参考时：左膝更伸；对应低点可能幅度不足。

### `right_knee` — 右膝屈伸角

计算：夹角 ∠ABC（度，0–180）。右腿角色与左腿相反，分别匹配同侧后撤阶段。
用户数值小于参考时：右膝屈曲多于参考，按阶段核对角色。
用户数值大于参考时：右膝更伸，核对该侧低点。

### `stance_span` — 双踝投影间距

计算：‖A−B‖ / L。斜前 2D 距离混合步距与步宽，不能单独断言横向步宽。
用户数值小于参考时：双踝投影间距小于参考；核对后撤步距和步宽。
用户数值大于参考时：双踝投影间距大于参考；核对步幅是否改变。

### `left_knee_ankle` — 左膝踝水平关系

计算：(x_A−x_B) / L（必须同 facing）。斜前投影代理，不直接使用正负定义膝内扣。
用户数值小于参考时：左膝相对左踝的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：左膝相对左踝的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### `right_knee_ankle` — 右膝踝水平关系

计算：(x_A−x_B) / L（必须同 facing）。与同机位参考比较，真实膝脚方向需前足点和更合适机位。
用户数值小于参考时：右膝相对右踝的位置比参考更偏图像左侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。
用户数值大于参考时：右膝相对右踝的位置比参考更偏图像右侧；结合画面朝向和本阶段，查看前后位置是否偏离目标。

### 共用评分规则及待确认项

**上表权重、容差、零分误差全部是工程演示参数，状态为 `pending_teacher_confirmation`。** 它们用于验证差异能影响分数，不是老师已定阈值。每个指标保留有符号差 δ=u−r 供提示，计分使用误差 e=|δ|。演示隶属度为：

`m(e) = 100 × clip(1 − max(0, e−tolerance)/(bad_delta−tolerance), 0, 1)`。

普通逐帧指标在同阶段 DTW 的共同配对上求 m 的均值；同一指标跨其适用阶段等权平均，再按指标 weight 归一加权。稳定性等阶段统计在原阶段内先求值再比较。误差方向用于解释，误差大小用于相似度；比参考数值大不一定更差的生理结论，不能由该公式推出。

原样复制参考应得到演示相似度 100；这只表明算法可重复。缺关键阶段、必需指标缺测或镜头/版本不匹配时，不产出完整演示总分，保留可用诊断。默认正式 `score=null`；显式允许演示分也必须显示待校准。低于 60 是否不显示、60–70/70–80/80–90/90–100 如何分档、97/98/99 的刻度，均需老师确认，不能把邻近数分成已有验证的技术等级。

## 6. 专项检查和证据边界

### 可计算的 4 项检查

[本动作的 CHECKS](../../../src/movesight/handoff/actions/reverse_lunge.py) 逐项比较原始帧。可在报告 `extension_findings` 中搜索下表的 `check_id`，核对 `user_value`、`reference_value`、`signed_delta`（用户减参考）和两路帧号。检查权重为 0，缺点或事件证据不够时返回 `unknown`。详见[专项计算方法和单位](../专项指标.md)。

| 阶段 | 检查及报告 ID | 用途 |
|---|---|---|
| 双脚站稳 → 左后撤低点 | 左腿后撤时右前腿膝角变化<br>`right_knee_change_left_bottom` | 对照右前腿下蹲幅度，结合脚部画面确认腿的角色。 |
| 左脚返回 → 右后撤低点 | 右腿后撤时左前腿膝角变化<br>`left_knee_change_right_bottom` | 对照左前腿下蹲幅度，结合脚部画面确认腿的角色。 |
| 左脚后撤并下降 | 左后撤双踝距离范围<br>`stance_span_range_left_back` | 对照左脚后撤过程中的双踝间距投影。 |
| 右脚后撤并下降 | 右后撤双踝距离范围<br>`stance_span_range_right_back` | 对照右脚后撤过程中的双踝间距投影。 |

### 仍需补充的证据

下表保留原配置 `extensions` 的完整判断目标。`not_implemented` 是这些完整判断在配置中的状态。已能测到的投影或时差列在上表。缺少必要的外部证据、事件标注或真人标定时，完整判断在报告中保留 `unknown` 并说明补证要求，不计入分数。

| 扩展 ID | 待外部证据或标定的完整判断 | 补充证据 / 实施条件 |
|---|---|---|
| `front_foot_contact` | 判断前脚脚跟抬起及后膝距离地面。 | 侧面可见地面、足轮廓/脚跟、前后腿角色标签。 |
| `knee_tracking` | 区分膝内移、身体转动与相机透视。 | 固定正面或标定斜前、前足方向、骨盆方向以及教师标签。 |
| `alternation_and_balance` | 自动识别左右后撤顺序及失衡。 | 自动分段已核对两侧运动顺序。还需双脚接触事件、脚踝速度和人工标注，确认实际后撤方向与失衡。 |

## 7. 维护与补充验证

1. 改 `configs/handoff/actions/reverse_lunge.json`：机位、阶段定义、指标点号/作用阶段、演示权重、容差。保留 Excel 名称与来源行号；改动作版本时新增 variant_id。
2. 在 `src/movesight/handoff/actions/reverse_lunge.py` 中维护 `CHECKS`，由 `additional_checks(...)` 输出阶段、部位、两路原帧及时间、测量和提示。共用计算在 `special.py`，新增外部证据时须同时增加验证样本。
3. 共用算法位于 `src/movesight/handoff/features.py`、`alignment.py`、`scoring.py`、`pipeline.py`。只有多动作共用的算子才放这里；不同动作的目标和提示保持在各自配置。
4. 在 `tests/handoff/` 为 `reverse_lunge` 添加明确行为测试，用真实带标注样例验证后再更新本页实施状态。原始阶段标注、参考版本和预期差异必须一同保存。

## 8. 如何验证这个动作

1. 合成：只降低 left_bottom 幅度，左后撤阶段应降分，right_bottom 保持。
2. 合成：左右运动镜像但阶段标签交换，应在标注审核中查出，不能随意跨侧 DTW 匹配。
3. 边界：缺少 right_back/right_bottom/right_return，整组演示分不可用。
4. 真实待采：前脚抬跟、膝内移、失衡分别标事件；明确对应的是当次前腿。
5. 真实待采：相同动作换斜前角度的敏感性测试，不以透视差当训练错误。

下面的 `template` 命令生成两份空白标注及参考清单。第二条命令沿用上面生成的已知阶段，便于把 `annotated.json` 和 `auto.json` 中的边界与差值逐项核对。

```powershell
python run_handoff.py template --action reverse_lunge --out outputs/reverse_lunge/template
python run_handoff.py compare --action reverse_lunge --user outputs/reverse_lunge/inputs/reverse_lunge/user_deviation.trace.json --reference outputs/reverse_lunge/inputs/reverse_lunge/reference.trace.json --out outputs/reverse_lunge/annotated.json --allow-provisional
```

换成实拍时，请先确认两路的动作、变式、机位、可见侧和朝向一致。分别按原视频填写 `outputs/reverse_lunge/template/user.phases.json` 与 `outputs/reverse_lunge/template/reference.phases.json`，用 `annotate` 将边界写入各自的轨迹副本，再把这两份副本传给 `compare`。空白模板不能直接打分。
验收至少核对：报告动作 ID/版本正确；阶段齐全且顺序一致；差异对应真实部位和原帧/时间；调整一个局部变量只影响相关指标；缺证据不会得到 100；证据不足的扩展项需保留 `unknown` 及原因。真实准确率另用经教师标注、与调参集分离的视频评测，不能用合成测试的通过率替代。
