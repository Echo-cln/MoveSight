# 合成样例与输入流格式

本目录没有真人录像、真实训练记录或人工实验成绩。

| 文件 | 来源与用途 |
|---|---|
| `synthetic_input_stream.jsonl` | V1.0.1：由包内默认实验配置和 13 个合成场景生成，含假 D 回执；可直接 replay |
| `expected_demo_summary.json` | 上述轨迹的工程回归期望，不是准确率报告 |
| `synthetic_labels.csv` | 依据预先定义的合成场景填写，用于检查评测分母；不是预测输出复制 |
| `annotation_template.csv` | 真实标注表的空表头，需要按规则卡片人工标注 |
| `experiment_manifest_template.json` | 数据、参与者划分、参数和版本记录模板；没有预填成绩 |

合成遮挡场景在构造时设定了 145 度的潜在开发角度，随后移除所选侧的膝点。按演示规则，这一隐藏目标属于 fail；C 看到缺点后应 unknown。因此可判子集的表现与把拒判计入漏检后的表现不同。数字只用于学习指标口径。

## JSONL 每行类型

先写一条 header，再按执行顺序写 context、frame、boundary，可选已知可重放的 ack。每个非 header 行都有整数 `now_ns`，表示同一运行时单调时钟，不能回退。

| kind | 必需载荷 |
|---|---|
| `header` | schema_version=1.0.1、synthetic=true/false、coaching_config；可选 session_config_hash、id_prefix |
| `context` | now_ns、完整 SetContext 的 JSON 对象 |
| `frame` | now_ns、完整 PoseFrame、完整 MotionResult |
| `boundary` | now_ns、完整 Boundary、B 提供的 rep_events 关闭数组 |
| `ack` | now_ns、完整 FeedbackAck |

类型的字段不能删减，可空值仍保留为 null；tuple 在 JSON 中是数组。严格解析会拒绝重复 JSON 键、NaN/Infinity、漏字段、未知枚举和配对错误。

`FrameMeta` 已不含 context_rev；`PoseFrame.analysis` 与 `MotionFrame.analysis` 保存同一 `AnalysisContext(set_context)`。质量结果包含检查定义版本、profile 版本与参数指纹。旧 V1.0 轨迹需上游重新导出，不只更改 header 版本。

`coaching_config` 是 C 的配置子集。独立演示的 `session_config_hash` 就是这一子集的 hash；正式 A/B 导出流可放 D 已计算的全队快照 hash，context.config_hash 要与它一致。工具另外保存 C-only 的指纹，不把两种范围强行比较。header 的全队 hash 是来源声明，不能替代 D 保存完整全队配置。

## 真实 A/B 流怎样使用

让 D 的导出适配器记录 header/context/frame/boundary，以相同 DTO 导出。C 质量实验可以不包含反馈回执；此时反馈预留按有效期超时处理，不能把提示请求当实际交付，也不能从这条轨迹评估真实 TTS 时延。

不要把原始运行中随机 UUID 的 D 回执直接附到另一次 C 计算中。回执必须引用本次真实生成的 feedback_id。包内合成轨迹能重放回执，是因为它同时固定了 ID 生成顺序、假时钟与所有输入。要回归反馈调度，可沿用这个 FakeClock/SequentialIds/FakeDelivery 路径，或在新一轮执行时由 D 测试适配器对当前请求生成匹配回执。

本工具的 replay 是开发回归，不是产品的视频历史回放。为对照而保留的原 ID 不应原样并入历史数据库；正式重分析要另建会话身份。
