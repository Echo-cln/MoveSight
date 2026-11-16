# B 0.2：A 接入与 C 交接

> 本页保留 2026-11-15 的历史交接证据。2026-11-16 经用户授权整合 A/B/C，并增加实验性动作候选；当前运行与限制见 [ABC 主线整合](../15-ABC主线整合.md)。下面的“C 未合入”描述指历史验证时点。

2026-11-15；公共 schema 2.0.0 不变。基于 main 的 A 提交 `204a5f7082172f9529c9b53399192e780c75c081`，C 对接对象为 contributor-c 的 `4f96b7f1a54b290cc7ea8da36f7e2b8678da3186`。C 代码未被私自合入本分支。

## 可直接使用的交接

1. A 导出的 PoseFrame JSONL 可直接输入 B；必须提供匹配 session_id 的 SetContext。手动机位决定身体侧，B 不以另一侧的平均可见度替换已确认侧。
2. D/调用方串行调用 `BaselineMotionEngine.reset/process/flush`；C 消费同帧 PoseFrame 和 MotionResult。暂停时先 B flush，再 C flush，然后发布新上下文。
3. C 的正式检查范围为深蹲 `squat_depth,squat_torso_control` 或俯卧撑 `pushup_range,pushup_trunk_control`。B 不进行质量评分，不生成假的自动分类置信度。
4. `--format c-replay` 输出 C 已支持的 header/context/frame/boundary 结构，包含 C 配置与会话 hash。B 配置同时入头部，供 D 保存版本。

```powershell
.\scripts\run-b.ps1 -Test
.\scripts\run-b.ps1 -Poses D:\data\a.jsonl -Context D:\data\context.json -Format c-replay -CoachingConfig D:\c-checkout\configs\safe.json -Output D:\data\b-for-c.jsonl
```

时钟规则：C 重放使用一套明确标记的离线模拟接收时钟；B 输出中的采集时钟与事件时钟被映射到该域。原始 frame_id/t_ms/session 身份不变，原 captured_mono_ns 在每行 `original_captured_mono_ns` 留档。**该时钟不能计算摄像头或声音实际延迟**。实时同进程调用不做此重映射。

## 已执行的 C 对接

```powershell
..\tools\python-3.13.17\python.exe scripts/check-c-handoff.py --c-root D:\Projects\MoveSight\work\c-review --out D:\data\fresh-c-handoff
```

`evidence/c-handoff/` 保存了 8 例实际由 C 分支执行的合成线流与结果：双动作完整、浅完整、中途停止各一例，以及暂停恢复和切组。预期完成事件计数分别为 1/1/0；生命周期场景完成—中止—完成，恢复后完成序号延续、切组重新计序。所有关闭动作都取得 C final，中止为 not_scored，safe 配置的已完成动作是 unknown。无真实播音、无真人评分宣称。

这是程序互操作验证及交接材料，不表示队友已人工签收或认可参数。C 可在自己的分支重新运行同一脚本/文件核对。

## A 的验证边界

新增测试调用 A 的实际 `MediaPipePoseEngine`，只用受控 SDK 观测模拟输入，覆盖两个动作×左右机位，并核对帧身份与 B 计数。A 原有 PyAV 实际变帧时间视频测试和全部原有回归同时执行。真实 SDK/视频检查单独记录，不能把 SDK 模拟称为真人推理。

## 计数与边界评测入口

```powershell
.\scripts\run-b.ps1 -Evaluate -Events D:\data\b-for-c.jsonl -Labels D:\data\labels.json -Output D:\data\evaluation.json
```

标签格式：`{"synthetic":false,"sets":[{"session_id":"与输入一致","set_id":"与输入一致","exercise_id":"squat","source":"人工标注者/视频版本/划分","reps":[[1000,3000]]}]}`。每一组须显式列出，包括零次组。区间为源媒体毫秒、左闭右开、排序且不重叠。

报告分开计算每组 MAE_count、误差不超过一次的 OBO、非零真值组的 NMAE、IoU≥0.3 的一对一匹配及匹配起止边界 MAE(ms)。未匹配预测/真值单列，不删失败样本或零分母组；零分母 NMAE 为 null。重复投递去重；未关闭周期、未知容器、未标注组、合成数据伪装真人均拒绝。

## 本版补强与限制

本机验证环境：Windows 10 x64、CPython 3.13.17、MediaPipe 1.2.3、OpenCV 4.14.0、NumPy 2.5.4、PyAV 19.0.2。58 项 unittest 无跳过通过，C 分支 8 个合成互操作场景通过；详见 evidence/validation.json、tests.txt 和 c-handoff/。

官方 Lite 模型下载完成并按 A 文档 SHA-256 校验一致。实际 A 推理处理 WorkoutVision 公开正面视频全部 830 帧，再经 B 和 C 重放。B 对 830 帧均给出 UNSUPPORTED_VIEW，未产生动作事件；这是实际 SDK 链路与机位拒判验证，不是侧面计数准确率实验。视频和逐帧姿态保留在仓库外，仅提交来源、哈希及汇总 evidence/real-front-rejection.json。未播放声音。

- 稳定起始位、最短动作持续和转向滞回保留；缺测后不跨间断补次数。
- 新增短投影线段拒判，默认至少画面最大尺寸的 2%；这是保守工程门控，仍需真实数据定标。
- 文件输出先写临时文件，仅成功后发布；不覆盖已存在或并发写入的目标。坏行、重复 JSON 键和非有限数值不产生完整结果文件。
- 目前仍是侧面、已确认动作的规则基线；不把正面/未知机位强行改标为侧面。自动分类与跨人精度评测需要另外的真实数据，不能用这 8 个合成用例冒充。
