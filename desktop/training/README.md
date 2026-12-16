# MoveSight 0.16.0 本地训练说明

本目录为非商业研究版。预训练的 Pose Landmarker Lite 和 MoveNet 保持原权重。新生成的两个模型在 web/js/learned/ 下，运行时只使用本地 JavaScript。程序不上传录像，也不在使用期间更新权重。每组更新的幅度基线只保留在内存。

## 数据和权限

- [MM-Fit 项目及原始数据](https://mmfit.github.io/) · David Strömbäck, Sangxia Huang, Valentin Radu, MM-Fit: Multimodal Deep Learning for Automatic Exercise Logging across Sensing Devices. 本次只处理 21 场的二维骨架与动作区间，按[论文](https://vradu.uk/publications/UbiComp2020.pdf)中的场次划分。数据、论文、模型的使用请分别遵循来源条款。
- [REHAB26-ViewAngles](https://zenodo.org/records/23018128) · 数据许可 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。数据说明限学术或非营利机构开展非商业研究。取 Ex6 徒手深蹲的相机 1、3，提取归一化相对幅度特征，训练分类器。商用前请联系数据提供方并另获授权。发表成果须引用 Jánosová, M., Lang, A., Budikova, P., & Sedmidubsky, J. (2026). [Impact of Patient Orientation in Single- and Multi-View Camera Environments for AI-based Rehabilitation Monitoring](https://doi.org/10.48550/arXiv.2609.35726)。
- 本地自有录像 A、B 的动作起止为 AI 目视标注。C、D 不参与权重拟合。私人图像、原始姿态、个人标注不随源码分发。录像有可能来源于同一人，不能据此声称跨人泛化。

## 如何复现

在 desktop 目录执行。使用 Node.js 24、Python 3.12、NumPy，运行已打包软件无需上述开发环境。将 ROOT 改为授权素材目录，WORK 改为新建输出目录。训练会写入所选的模型输出目录，如需保留交付结果请在工程副本运行。

- ROOT/mm/ 下依次放 w00_pose_2d.npy、w00_labels.csv 至 w20 对应文件。保留原始帧号列。
- ROOT/Segmentation.csv 保留原始分号格式。ROOT/rehab/ 放 ex6_{person}_cam{1或3}_2d.npy 共 10 份。不要把同一动作的两路视角拆到训练和测试中。
- 可选的 ROOT/events.csv 使用 clip,start_ms,turn_ms,end_ms,label 字段，A、B 对应同目录 A.ndjson、B.ndjson，每行一帧，字段 at 为毫秒，aspect 为宽高比，points 为 MediaPipe 标准顺序的 33 个 x、y、visibility 坐标对象。只有 label=cycle 进入训练。不提供私有素材时仍可跑公开数据版，数值会变化。

```powershell
python training/prepare.py ROOT/mm WORK
python training/extend.py ROOT WORK
python training/learn.py WORK web/js/learned
python training/depth.py ROOT WORK web/js/learned
python training/crosscheck.py WORK
node training/verify.mjs WORK
node tests/temporal.mjs
```

## 代码和评估

1. prepare.py 与 windows.mjs 把 MM-Fit 已标明动作类别的活动段约每 3 帧取样，20 帧窗口、10 帧步长。使用 12 个上肢、躯干及下肢关节。每帧对身体尺度归一化后提取 39 个特征，分别计算分位数及标准差，合成 156 维向量。窗口会重叠，因此先按整场归组。训练场次 01、02、03、04、06、07、08、16、17、18，选轮次用 14、15、19，已见参与者的剩余场次为 09、10、11，未见参与者场次为 00、05、12、13、20。
2. extend.py 将 REHAB26 参与者映射为内部编号 21 至 25。只用 21、22 和本地 A、B（编号 26）增强深蹲，包含相同动作的不同裁剪。编号 23–25 仅评价。两个机位只有深蹲类别，单独报告召回。learn.py 训练 64 单元隐藏层、十类动作输出和 18 个参考部位的多标签输出。后者为动作库弱监督，缺少直接的肌电或发力真值。线上只对 9 项对应动作复核，仰卧起坐不与卷腹混用。时序特征是窗口统计量，运动顺序由计数状态机判断。
3. depth.py 从同一受试者同一机位的前 3 至 10 次已分段动作计算中位数基线。仅使用当前及过去坐标，评估时不向模型提供此前动作的正误。用类别平衡的正则逻辑回归检测 ERR_SHALLOW_SQUAT。其他偏差属于该二分类的负例，不代表动作整体合格。训练使用前两人，后 3 人分机位评价。在线需单独满足画面质量和周期条件。换组、长时间丢点会重建基线。持续偏浅可能不会触发相对幅度下降提醒。
4. metrics.json 保存当前实际导出的混淆矩阵和按人交叉检查。verify.mjs 在应用端推理函数上逐条重跑，核对导出的矩阵并打乱标签做对照。crosscheck.py 轮流留出每人，不改产品权重。选型时已参考留出表现，需新数据才能独立验收。
