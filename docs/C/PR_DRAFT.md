## 本次任务

- 关联任务：C-W1、C-W2、C-W3；未创建/发布远端 Issue。
- 所属岗位/模块：C，M04/M05/M07；P0。

## 实际修改

原主仓库 C 仅有占位模块，独立原型又使用不同 DTO。本分支增加 canonical schema 2 引擎边界，复用私有状态机实现六项投影检查、三态质量及反馈预约/冷却/回执，提供标准库 demo、重放、质量与反馈评测。修复 30 FPS 躯干基线的采样时长错误。

增加限量公开姿态研究、分人阈值校准/保留测试、失败样例、反馈策略对照和实际 Windows 显示/语音探针。保留真实负面结果：当前深度代理跨人错误召回不足，默认安全配置不启用正式质量评分。

V0.4 补上观测缺口的反例：转折遮挡不能用作幅度不足证据，可能隐藏稳定偏差的缺口不能支持整次通过。修复晚到起始基线、迟到动作关联错误帧、1,100 个重叠反馈目标递归溢出和损坏 CSV 表头；增加证据媒体等待与实际执行延迟的分开统计。六项注册版本升至 1.1.0。

V0.4.1 拒绝晚于 C 当前单调时钟的采集帧和 B 事件，确保 process/flush 在非法输入后保留可重试的状态。另对小份 FitAQA 标注做来源与标签范围审计，列出媒体缺口，未将候选条目计入质量评测。

V0.4.2 为不支持尾部后缀 Range 的来源增加基于已知总长的明确区间读取，并校验响应范围与长度；实测可取得小份 HSiPu² CSV。该探针仅核对格式与缺失定义，没有猜测关节/时间或生成虚假的逐次真值。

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
py -3.13 scripts/fetch_c_data.py --verify-only --with-projection-audit
py -3.13 scripts/verify_rule_revision.py outputs/review_revision
py -3.13 scripts/audit_rehab24.py --out outputs/review_projection
```

当前 175 项测试及完整结果见 `docs/C/evidence/v042/verification.json` 和 `07_V0.4.2取数与剩余验收.md`。V0.4.1 真实输入重放的 73 个最终事件语义不变记录继续保留；V0.4.2 不改质量算法。原始姿态累计 200,047,115 字节留在本地，另有 179,533 字节标注；Git/ZIP 只带派生指标与哈希。V0.3 的 20 分钟和真实冷/热反馈测量保留；V0.4 另测 180 秒、5,400 帧、60/60 final、零异常，P95 1.7318ms。V0.4.1/0.4.2 未重测性能。

新增 9 人 96 次桌边俯卧撑动捕投影研究：固定阈值检出 18/50 次作者标注错误，0/46 次误报，但覆盖率仅 50%。没有细粒度检查标签和姿态可见性，因此这只是整体正确性关联筛查，未运行正式 C 输入链，也不能推广为地面俯卧撑有效性。

## 单元测试、异常与失败案例

覆盖上游协议、内部算法、canonical 边界、schema 2 回放、30 FPS 基线、暂停/恢复/重复 final、反馈 TTL/失败/晚到回执、一对一匹配和时间边界。质量拒判与真实漏检保留原样，无人工伪造标签。

## 联调与回退

- [x] 提供明确标注的合成 schema 2 fixture。
- [x] 摄像头、Qt、SQLite、正式语音执行资源仍归 A/D；C 引擎无此副作用。
- [x] 未把公开论文成绩或合成指标称作本产品真人准确率。
- [x] 看板按待验收/待联调/开发中更新，不提前标全部完成。
- 回退可撤销本 C 分支，或使用 `configs/safe.json`；原主入口/依赖和公共 DTO 不变。

这只是本地可审阅 PR 文本；尚未向 GitHub 发布。
