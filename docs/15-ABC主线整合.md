# ABC 主线整合｜2026-11-16

> 后续进展：D 的本地 Web 训练工作台已接入 A/B/C，并提供结果保存、可选录像和实际回放。见 [D 前端联调与本地数据](17-D前端联调与本地数据.md)。下文保留原 A/B/C 合并记录，不代表真人有效性验证已经完成。

用户已授权将 A、B、C 代码整合到 main。本次基于 A 的 204a5f7、B 的 54953be、C 的 4f96b7f。公共 schema 2.0.0 保持不变，C 实验规则未被擅自设为正式可靠评分。

## B 新增动作候选提示

`MotionConfig(suggest_actions=True)` 或命令行 `--suggest` 开启实验性双动作候选。使用侧面躯干方向、膝/肘角时序变化，以及最少观测时长和连续三次投票；缺测和长间断清除候选。默认关闭，未训练分类模型、未验证跨人分类准确率，candidate_confidence 保留 null。

候选只写入 `MotionFrame.candidate_exercise_id`，不会改写本组 exercise_id，也不会切换计数策略。用户确认后，由 D 先 flush 旧组，再以新 set_id 发布动作配置。C 继续按本组已确认策略判断，不能把候选提示当作动作已切换。

```powershell
cd D:\Projects\MoveSight\repo
.\scripts\run-b.ps1 -Test
.\scripts\run-b.ps1 -Demo squat
.\scripts\run-b.ps1 -Demo pushup
# A 导出的完整骨架文件可开启候选提示：
.\scripts\run-b.ps1 -Poses D:\data\a.jsonl -Context D:\data\set.json -Suggest -Output D:\data\motion.jsonl
```

合成 Demo 只有驱动计数的最小关节，不具备候选所需的完整上下身证据，因此候选可为 null；不要把它当作自动分类视频演示。

## 同一份代码完成 B→C 重放

```powershell
# 在本仓库直接使用已整合的 C，不再依赖仓库外的 C 检出：
..\tools\python-3.13.17\python.exe scripts/check-c-handoff.py --out D:\data\fresh-abc-handoff

# 使用 A 的真实输出；SetContext 必须匹配 A 的 session，并明确 mode=offline：
.\scripts\run-b.ps1 -Poses D:\data\a.jsonl -Context D:\data\set.json -Format c-replay -CoachingConfig configs/safe.json -Output D:\data\for-c.jsonl
py -3.13 run_c.py replay --input D:\data\for-c.jsonl --out D:\data\fresh-quality
```

离线时钟映射和原始采集时钟留档规则沿用 [B 交接说明](B/HANDOFF.md)，不能用模拟时钟计算摄像头到反馈的真实延迟。以上重放不播放语音，不写训练数据库。

## 合并检查

- 保留 B 与 C 各自最新任务状态，未将待真人验收项目改成已完成。
- 修复 C 回归夹具在标准 unittest 发现与其旧直接导入方式下的路径兼容问题；未修改 C 规则数值或质量结论。
- 保留 C 冻结研究证据字节与来源声明；合并既有研究不代表新增人体实验。
- 完整 A/B/C 回归、动作候选隔离、同仓库 C 重放和 Windows/Linux CI 在合并前执行。

本次没有建设 D 的完整桌面窗口。真人侧面计数/边界精度和六项规范性判断的独立有效性仍需验收；安全模式 unknown 是诚实拒判，不是判定合格。
