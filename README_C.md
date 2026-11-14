# MoveSight C 模块 0.4.2

已在主仓库 schema **2.0.0** 上实现 M04 质量评价、M05 反馈决策和独立研究工具。六项规则均可执行，默认安全配置仍返回 `unknown`：本轮真实数据发现跨人漏检，尚不满足正式质量评分的有效性要求。

代码基于 `Echo-cln/MoveSight` 的 `4ca2957e8fcb30792ee4483dfd29d035be01aecb`，工作分支 `feat/c-coaching-schema2`。主仓库公共 DTO、主入口和依赖声明保持原样。旧独立 V0.2 包的私有 1.0.1 类型不再作为公共接口。

## 直接运行

在本目录打开终端，使用 **CPython 3.13**。C 演示、重放和测试只需标准库。

```powershell
py -3.13 run_c.py demo --scenario all --out outputs/my_demo
py -3.13 run_c.py replay --input outputs/my_demo/input_stream.jsonl --out outputs/my_replay
py -3.13 run_c.py evaluate --predictions outputs/my_demo/predictions.csv --labels examples/synthetic_labels.csv --out outputs/my_eval
py -3.13 scripts/run_c_tests.py
```

13 个合成场景：12 次完成，其中 4 通过、6 不通过、2 拒判；另有 1 次中止、不评分。它们是分支覆盖，不是真人准确率。再次运行请选择新输出目录。

```powershell
py -3.13 run_c.py demo --scenario all --config configs/safe.json --out outputs/my_safe_demo
```

安全模式对未验证检查返回 `RULE_NOT_VALIDATED`，不会发出动作纠正提示。演示模式只模拟回执，只有以下显式命令会实际显示并播放短提示：

```powershell
py -3.13 run_c.py probe-feedback --suite --repeats 10 --out outputs/my_cold_probe
py -3.13 scripts/probe_warm_feedback.py outputs/my_warm_probe
```

## 本轮交付

| 项目 | 已有证据 | 限制 |
|---|---|---|
| 正式接口 | canonical DTO 输入输出、上游校验/事件账本、schema 2 重放 | A/B/D 真实实现仍需接入 |
| 六条规则 | 深蹲深度/躯干/膝对齐/对称性，俯卧撑幅度/躯干 | 都是实验投影代理，默认关闭评分 |
| 反馈策略 | 模板、优先级、预约去重、全局语音冷却、TTL、失败退避、历史回执 | 正式播放器、切组取消和 UI 由 D 实现 |
| 真实姿态 | 21 个 NPY + 2 个格式核对 CSV，共 **200,047,115 字节**（约 200 MB）；未下载完整视频 | 数据留在本地，不随发布包分发 |
| 多人研究 | 2 人校准 48 条检查记录，3 人保留测试 73 条；阈值和三项消融 | 深度错误召回 0/6；膝对齐 2/7，不能上线宣称准确 |
| 真实俯卧撑 | MM-Fit 6 组、2,529 帧几何检查和 6 个协议探针 | 无细粒度质量标签、置信度和逐次边界；没有伪造准确率 |
| 桌边俯卧撑几何研究 | REHAB24-6，9 人 96 次，固定阈值检出 18/50 次作者标注错误，0/46 次误报 | 覆盖率 50%、总体错误召回 36%；是投影动捕 GT 与整次标签，不能当作地面俯卧撑或 C 摄像头性能 |
| 实际显示/语音 | 冷进程 10 次 + 3 种异常；常驻执行器 10 次 | 测量从请求发出到刷新/SAPI 状态，不是摄像头到声音 |
| 持续运行 | 真实等待 20 分钟，30 FPS、36,000 帧、400 个 final、0 异常 | 仅 C；A/B 输入和 D 回执为合成 |

深度代理另做了髋膝高度探索。它在复用数据中检出错误，但校准集有 8 个误报、复用集覆盖率只有 16.7%，未接入正式规则。详见研究记录。

0.4.0 修复了转折遮挡误判幅度不足、未观察区间被判整次通过、延迟动作事件关联错误来源帧，以及反馈评测递归溢出/标注表头校验问题。反馈评测可用 `--quality-events` 单列证据时长和媒体等待。六项定义与 profile 版本为 1.1.0，公共 schema 仍为 2.0.0。

0.4.1 在修改状态前拒绝未来的采集/B 事件时间，原真实输入的 73 个最终判定语义保持一致；另审计约 180 KB 的 FitAQA 标注，未增加未经配对的评测样本。0.4.2 修复部分服务器的 ZIP 分段读取兼容问题，取得约 19 KB 俯卧撑姿态格式探针；因关节、画幅、时间与标签范围未齐备，没有伪造质量评测。

2026-11-14 已从现有作者标注恢复并使用 121 条深蹲逐项标签与 96 条桌边俯卧撑整体标签，补齐来源、人物与帧区间对应关系，新增下载 0 字节。它们是已有数据的整理与复用；四项缺少匹配真值的检查仍未完成验证。标签包、复现命令及结果见 [现有数据标签恢复](docs/C/08_现有数据标签恢复.md)。

当前 **184 项测试通过**，见 [标签恢复验证](docs/C/evidence/label_recovery_20261114/verification.json)。[取数与剩余验收](docs/C/07_V0.4.2取数与剩余验收.md)、[V0.4.2 验证](docs/C/evidence/v042/verification.json)、[V0.4 审计](docs/C/05_V0.4审计记录.md) 与 [V0.4.1 核对](docs/C/06_V0.4.1时钟与数据核对.md) 保留为历史证据。

## 阅读顺序

1. [当前验收状态与剩余依赖](docs/C/01_交付与验收.md)
2. [六项规则卡片](docs/C/02_规则卡片.md)
3. [A/B/D 对接和配置约定](docs/C/03_联调说明.md)
4. [数据来源、实验复现和结果解释](docs/C/04_研究与复现.md)
5. [多人实验原始汇总](docs/C/evidence/research/report.md)、[完整证据索引](docs/C/evidence/evidence_sha256.json)

![V0.3 历史工程与研究证据；本轮增量见审计记录](docs/C/evidence/overview.png)

任务看板中 C-W1 为待验收、C-W2 为待联调、C-W3 为开发中。交付代码和报告不等于双动作真实闭环、全部规则有效性或整机验收已通过。
