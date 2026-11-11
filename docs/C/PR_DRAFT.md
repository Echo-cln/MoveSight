## 本次任务

- 关联任务：C-W1、C-W2、C-W3；未创建/发布远端 Issue。
- 所属岗位/模块：C，M04/M05/M07；P0。

## 实际修改

原主仓库 C 仅有占位模块，独立原型又使用不同 DTO。本分支增加 canonical schema 2 引擎边界，复用私有状态机实现六项投影检查、三态质量及反馈预约/冷却/回执，提供标准库 demo、重放、质量与反馈评测。修复 30 FPS 躯干基线的采样时长错误。

增加限量公开姿态研究、分人阈值校准/保留测试、失败样例、反馈策略对照和实际 Windows 显示/语音探针。保留真实负面结果：当前深度代理跨人错误召回不足，默认安全配置不启用正式质量评分。

## 公共合同影响

- [x] 没有改动公共数据合同。
- [x] schema 2.0.0 输入输出及上游验证通过；旧 wire trace 被拒绝。
- 定义版本/配置指纹在注册表/会话快照，不向 QualityEvent 增加私有字段。
- 私有 `_core/contracts` 仅供内部兼容，不能由 A/B/D 导入。

## 可复现运行与结果

```text
py -3.13 scripts/run_c_tests.py
py -3.13 run_c.py demo --scenario all --out outputs/review_demo
py -3.13 run_c.py replay --input outputs/review_demo/input_stream.jsonl --out outputs/review_replay
py -3.13 scripts/fetch_c_data.py --verify-only
py -3.13 scripts/run_c_research.py --out outputs/review_research
```

完整结果见 `docs/C/evidence/verification.json`、研究报告和 `01_交付与验收.md`。真实姿态 192,562,576 字节留在本地；Git/ZIP 只带派生指标与哈希。20 分钟 C 持续运行通过，真实冷/热反馈均测量；不是全应用端到端验收。

## 单元测试、异常与失败案例

覆盖上游协议、内部算法、canonical 边界、schema 2 回放、30 FPS 基线、暂停/恢复/重复 final、反馈 TTL/失败/晚到回执、一对一匹配和时间边界。质量拒判与真实漏检保留原样，无人工伪造标签。

## 联调与回退

- [x] 提供明确标注的合成 schema 2 fixture。
- [x] 摄像头、Qt、SQLite、正式语音执行资源仍归 A/D；C 引擎无此副作用。
- [x] 未把公开论文成绩或合成指标称作本产品真人准确率。
- [x] 看板按待验收/待联调/开发中更新，不提前标全部完成。
- 回退可撤销本 C 分支，或使用 `configs/safe.json`；原主入口/依赖和公共 DTO 不变。

这只是本地可审阅 PR 文本；尚未向 GitHub 发布。
