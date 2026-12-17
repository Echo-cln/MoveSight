# MoveSight 0.17.0 本地训练说明

本目录为非商业研究版。预训练的 Pose Landmarker Lite 和 MoveNet 保持原权重。新生成的模型在 web/js/learned/ 下，运行时只使用本地 JavaScript。程序不上传录像，也不在使用期间更新权重。每组的本人基准只保留在内存。

## 数据和权限

- [MM-Fit 项目及原始数据](https://mmfit.github.io/) · David Strömbäck, Sangxia Huang, Valentin Radu, MM-Fit: Multimodal Deep Learning for Automatic Exercise Logging across Sensing Devices. 本次只处理 21 场的二维骨架与动作区间，按[论文](https://vradu.uk/publications/UbiComp2020.pdf)中的场次划分。数据、论文、模型的使用请分别遵循来源条款。
- [REHAB26-ViewAngles](https://zenodo.org/records/23018128) · 数据许可 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。数据说明限学术或非营利机构开展非商业研究。0.16 用 Ex6 徒手深蹲相机 1、3 的 10 份录像训练相对幅度模型；0.17 用全部 5 人 × 3 机位的 15 份录像（1662 次标注）训练深蹲偏差模型。商用前请联系数据提供方并另获授权。发表成果须引用 Jánosová, M., Lang, A., Budikova, P., & Sedmidubsky, J. (2026). [Impact of Patient Orientation in Single- and Multi-View Camera Environments for AI-based Rehabilitation Monitoring](https://doi.org/10.48550/arXiv.2609.35726)。
- 本地自有录像 A、B 的动作起止为 AI 目视标注。C、D 不参与权重拟合。私人图像、原始姿态、个人标注不随源码分发。录像有可能来源于同一人，不能据此声称跨人泛化。
- 原始数据不进仓库。`data/`、`work/` 下的 npy、ndjson 和导出的标定文件都应在 `.gitignore` 里；仓库只保存训练脚本、模型权重和汇总报告。

## 如何复现

在 desktop 目录执行。使用 Node.js 22 以上、Python 3.12、NumPy，运行已打包软件无需上述开发环境。将 ROOT 改为授权素材目录，WORK 改为新建输出目录。训练会写入所选的模型输出目录，如需保留交付结果请在工程副本运行。

- ROOT/mm/ 下依次放 w00_pose_2d.npy、w00_labels.csv 至 w20 对应文件。保留原始帧号列。
- ROOT/Segmentation.csv 保留原始分号格式。ROOT/rehab/ex6/ 放 ex6_{person}_cam{1,2,3}_{2d,3d}.npy 共 30 份。不要把同一动作的三路视角拆到训练和测试中。
- 可选的 ROOT/events.csv 使用 clip,start_ms,turn_ms,end_ms,label 字段，A、B 对应同目录 A.ndjson、B.ndjson，每行一帧，字段 at 为毫秒，aspect 为宽高比，points 为 MediaPipe 标准顺序的 33 个 x、y、visibility 坐标对象。只有 label=cycle 进入训练。不提供私有素材时仍可跑公开数据版，数值会变化。

### 0.16 已有：动作类别与相对幅度

```powershell
python training/prepare.py ROOT/mm WORK
python training/extend.py ROOT WORK
python training/learn.py WORK web/js/learned
python training/depth.py ROOT WORK web/js/learned
python training/crosscheck.py WORK
node training/verify.mjs WORK
node tests/temporal.mjs
```

### 0.17 新增：深蹲偏差模型与计数回放

```powershell
python training/rehab_export.py ROOT/rehab WORK/replay15 --fps 15     # 也导出 30、10
node training/form_features.mjs WORK/replay15 --out WORK/features15.json
python training/form_train.py WORK/features15.json --ceiling .03     # 写 web/js/learned/form-weights.mjs 与 training/form-report.json
node tests/form_evaluate.mjs WORK/replay15 WORK/features15.json WORK/lopo --ceiling .03 [--view truth]
node training/calibration_export.mjs WORK/replay15 --calibrate Honza,Mima,Vasil --review Petra,Terka --set cut=50
node tests/replay.mjs WORK/replay15 --variants base,release
node tests/six_metrics.mjs WORK/replay15 --form WORK/lopo/form-evaluate.json
node training/profile.mjs --form training/form-report.json           # 生成 standard-profiles.md / .json
```

## 代码和评估

### 0.16 模型

1. prepare.py 与 windows.mjs 把 MM-Fit 已标明动作类别的活动段约每 3 帧取样，20 帧窗口、10 帧步长。使用 12 个上肢、躯干及下肢关节。每帧对身体尺度归一化后提取 39 个特征，分别计算分位数及标准差，合成 156 维向量。窗口会重叠，因此先按整场归组。训练场次 01、02、03、04、06、07、08、16、17、18，选轮次用 14、15、19，已见参与者的剩余场次为 09、10、11，未见参与者场次为 00、05、12、13、20。
2. extend.py 将 REHAB26 参与者映射为内部编号 21 至 25。只用 21、22 和本地 A、B（编号 26）增强深蹲，包含相同动作的不同裁剪。编号 23–25 仅评价。两个机位只有深蹲类别，单独报告召回。learn.py 训练 64 单元隐藏层、十类动作输出和 18 个参考部位的多标签输出。后者为动作库弱监督，缺少直接的肌电或发力真值。线上只对 9 项对应动作复核，仰卧起坐不与卷腹混用。时序特征是窗口统计量，运动顺序由计数状态机判断。
3. depth.py 从同一受试者同一机位的前 3 至 10 次已分段动作计算中位数基线。仅使用当前及过去坐标，评估时不向模型提供此前动作的正误。用类别平衡的正则逻辑回归检测 ERR_SHALLOW_SQUAT。其他偏差属于该二分类的负例，不代表动作整体合格。训练使用前两人，后 3 人分机位评价。在线需单独满足画面质量和周期条件。换组、长时间丢点会重建基线。持续偏浅可能不会触发相对幅度下降提醒。0.17 里这个复核只在深蹲偏差模型尚未评分的前几次动作上出现（form-review 接管后 `evidence.review` 为空）。
4. metrics.json 保存当前实际导出的混淆矩阵和按人交叉检查。verify.mjs 在应用端推理函数上逐条重跑，核对导出的矩阵并打乱标签做对照。crosscheck.py 轮流留出每人，不改产品权重。选型时已参考留出表现，需新数据才能独立验收。

### 0.17 深蹲偏差模型

数据是 REHAB26-ViewAngles 的 Ex6 徒手深蹲，5 人（Honza、Mima、Petra、Terka、Vasil）× 3 机位，每个机位一段连续录像：每段 10 个朝向组、每组 11 次，先 2 次合格，再每种偏差（膝内扣、躯干侧偏、幅度不足、膝盖过脚尖、脚跟抬起）各 2 次。三路机位相对人的朝向分别为 −o、45−o、90−o 度（o 为该组人的朝向），所以同一次动作在不同机位看到的角度不同。

1. **rehab_export.py** 读取 2D/3D 关节坐标，按固定帧率写成逐帧 ndjson（33 个归一化关键点、33 个世界坐标关键点、时间戳）。标注的结束帧比人真正回正晚中位 533 毫秒，所以导出时用髋高回到站立高度 95% 的时刻作为 `return_ms`，回放延迟从这里起算。
2. **form_features.mjs** 用应用的默认发布配置回放每段录像，把每次检出与标注一对一匹配（1654 / 1662），为每次匹配的动作算 9 个几何特征：膝内扣（膝向内偏移 / 腿长、膝相对自身脚踝内移、膝距相对站姿缩窄）、躯干（侧倾角、肩线倾角、骨盆倾角、骨盆相对脚踝中点侧移）、脚跟抬高、膝盖超过脚尖、髋部下降比例。每个特征同时给出原值和“相对本人此前动作”的标准化值。
3. **form_train.py** 为每种偏差拟合一个 L2 正则逻辑回归（牛顿法），轮流留出一人（LOPO）选正则强度与阈值。阈值取“谨慎”档：在留出的人身上，把合格动作误判为偏差的比例不超过 3%。特征是否相对本人、在哪个角度范围内评分，都写在权重文件里。
4. **运行时**（web/js/form-review.mjs、form-calibration.mjs、pose-coach.mjs）：每个训练会话保留一个 `SessionReference`，前 8 次动作只收集、不评分；之后每个特征按 (x − 中位数) / max(1.4826·MAD, 5%·|中位数|, 1e-3) 标准化后送入模型。模型判“可能”且该模型允许纠错、机位落在其角度范围内时，这一次动作计为纠错；其余只出现在复核里。机位角由世界坐标的骨盆朝向估计，比真实角度约小 5–7 度，所以角度范围按估计值导出（分界 38 度）。没有世界坐标时没有确认机位，只有各角度都可见的偏差（脚跟抬起、幅度不足）会纠错。
5. **评估**：form_evaluate.mjs 对每个人用“其余四人”拟合的模型回放该人的录像。以标注机位计，合格动作误报 4.7%，偏差漏报 44.7%，平均 24.7%；以应用估计的机位计，误报 4.2%，漏报 46.8%，平均 25.5%。按偏差分的“检出且纠错名称正确”比例：幅度不足 75.8%、脚跟抬起 74.4%、膝内扣 39.9%、躯干侧偏 33.3%、膝盖过脚尖 0%（该模型不参与纠错）。这是答辩口径的“规范性误判率”，目标 6%，目前未达标，主要缺口在躯干侧偏与膝内扣。

生成的文件：`web/js/learned/form-weights.mjs`（权重）、`training/form-report.json`（留出验证）、`standard-profiles.md`（42 项动作的标准档案，由 profile.mjs 生成；同目录的 .json 是同一份内容的机器可读版，不进仓库）。

### 标准动作档案与阈值

`web/js/thresholds.mjs` 只放经过独立复核组检验的阈值。深蹲幅度：标定组（Honza、Mima、Vasil）单独拟合得 102.28，但在复核组（Petra、Terka）上把 85.5% 的合格动作判为幅度不足；规则默认值 70 仍误报 34.5%。固定阈值不能跨人。写入 50：标定组三人误报均为 0.0%，复核组 4.4%，即只判“对谁都太浅”的动作（约三分之一的标注浅蹲）。前 8 次之后改由本人基准判断。`node training/profile.mjs` 会检查每个阈值键能否被应用读到、每个模型的纠错是否有对应规则，并生成档案。

### 肌群识别（方向 04）

TransM3E 的骨骼分支（图卷积）、视频分支（MViTv2）、跨模态蒸馏（MCTKD）与融合（MCTF）本轮没有训练，原因是没有带肌群标注的数据：论文使用的 MuscleMap 需向作者申请授权，MM-Fit 与 REHAB26 都没有肌群标签。仓库里保留的接口是 `web/js/muscle.mjs`：`fuseRegions` 把两路各 20 个区域的得分取平均并按各自阈值筛选，`estimateParticipation` 负责按次截取关节序列并调用模型；`localEstimator` 为 `null`，表示没有可合法分发的训练权重。应用当前显示的肌群来自动作库的预期参与部位，不是模型实测。拿到授权后的最小实验路线：用 33 点骨架连接和逐帧对应关系建时空图，先只训练骨骼分支，按人留出验证，并与现有 156 维窗口统计量基线比较，确认图结构是否带来增益，再决定是否投入视频分支。
