# GitHub 协作规范｜四人团队

## 一、仓库设置

- 推荐仓库：`MoveSight`；首页标题：`动见 · MoveSight`。初期建议 **Private**，待核验参赛提交要求、数据授权和第三方许可证后再决定是否公开。
- 默认分支 `main`，必须可运行。建议保护 main：禁止直接推送，所有功能经过 PR；至少1名其他岗位成员审核（具体 GitHub 权限按仓库所有者可用配置执行）。
- 若项目未确定统一开源许可证，**暂不添加 LICENSE**；公开可查看不等于获得任何人复制/修改权限。
- README 首页只做导航，任务进度由 Issue/Projects 更新，决策留在 docs；避免同一状态在五个文件出现互相矛盾的版本。

## 二、分支和 Issue

建议每一项独立任务关联一个 Issue；Issue 标题示例：

- `[A][M01][P0] 摄像头视频与帧时间戳`；分支 `feat/m01-camera-timestamps`
- `[B][M03][P0] 深蹲 FSM 重复计数`；分支 `feat/m03-squat-counter`
- `[C][M04][P0] 深蹲质量规则`；分支 `feat/m04-squat-form`
- `[D][M08][P0] 训练界面与时间轴`；分支 `feat/m08-session-ui`

分支命名：`feat/mXX-task-name`、`fix/mXX-bug-name`、`docs/topic`、`test/topic`。**不要长期在同一个 feature 分支积累所有任务**；大任务切成一至两个可验证功能点。

## 三、普通每日开发流程（PowerShell）

```powershell
git switch main
git pull --ff-only origin main
git switch -c feat/m03-squat-counter
# 编写代码、测试、文档
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
git status
git add src tests docs
git commit -m "feat(m03): add squat repetition state machine"
git push -u origin feat/m03-squat-counter
```

到 GitHub 发起 Pull Request，填写复现步骤、证据与影响，再由其他成员复核。合并后：

```powershell
git switch main
git pull --ff-only origin main
```

如需调整别人负责的公共行为，先在 Issue 沟通，避免自行改动造成冲突。

## 四、合并规则

| 修改类型 | 最低检查 |
|---|---|
| 文档更新 | 无断链、版本和日期一致 |
| 独立算法 | 单元测试 + 输入/输出样本 + 错例 |
| 跨模块行为 | 受影响的下游负责人实际重跑联调样本 |
| 相机/视频/时间戳 | 回放同步、断流、旧会话回归 |
| SQLite 变更 | 新旧数据库迁移和重开验证 |
| UI 变更 | 不能阻塞主线程，视频/语音资源正确释放 |
| 性能提升宣称 | 同视频、同硬件、同参数的前后对照 |

**不得强制推送重写共享历史**，不得将密钥、私人录像、公开数据集的大文件上传到 main。机器学习模型和公开数据应建立**文件来源+许可+哈希索引**，而不是直接用大文件塞满 git 仓库。

## 五、状态和 PR 描述标准

每条 PR 必须写：

1. 关联任务与负责模块。
2. 改了什么、为什么改、哪些没有实现。
3. 复现命令、运行环境、测试结果（真实数量）。
4. 指标前后变化（如果有），以及分母和测试素材。
5. 对其他岗位的影响、回退办法、已知问题。

不要用“优化成功”“准确率很高”等不可检验词句替代数据。

## 六、数据与开源版权

- 任何真人视频或用户健康/训练记录不得默认上传远端。授权、存储期限和删除条件要写清。
- 研究仓库的开源许可证与**训练数据许可证**分别检查。例如某代码可 MIT 复用，不代表数据集就能商业再分发。
- 对来自 GPL/AGPL 的功能或源码，不要未经审查直接复制入打算采用不同许可证的项目；可以研究设计思路、独立实现。
