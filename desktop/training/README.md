# MoveSight 0.18.0 本地训练说明

本目录为非商业研究版。预训练的 Pose Landmarker Lite 和 MoveNet 保持原权重。新生成的模型在 web/js/learned/ 下，运行时只使用本地 JavaScript。程序不上传录像，也不在使用期间更新权重。每组的本人基准只保留在内存。

## 数据和权限

- [MM-Fit 项目及原始数据](https://mmfit.github.io/) · David Strömbäck, Sangxia Huang, Valentin Radu, MM-Fit: Multimodal Deep Learning for Automatic Exercise Logging across Sensing Devices. 本次只处理 21 场的二维骨架与动作区间，按[论文](https://vradu.uk/publications/UbiComp2020.pdf)中的场次划分。数据、论文、模型的使用请分别遵循来源条款。
- [REHAB26-ViewAngles](https://zenodo.org/records/23018128) · 数据许可 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。数据说明限学术或非营利机构开展非商业研究。0.16 用 Ex6 徒手深蹲相机 1、3 的 10 份录像训练相对幅度模型；0.17 用全部 5 人 × 3 机位的 15 份录像（1662 次标注）训练深蹲偏差模型，并用 Ex1 哑铃侧平举（右臂外展）同样 5 人 × 3 机位的 15 份录像（1668 次标注）训练抬臂偏差模型；0.18 用 Ex7 哑铃肩后伸（右臂后伸）同样 15 份录像（555 次标注，二维与三维关键点）回放校正肩后伸的计数与五种偏差的固定规则，其中三维（世界坐标）只用于躯干转动的一项读数，不训练模型。商用前请联系数据提供方并另获授权。发表成果须引用 Jánosová, M., Lang, A., Budikova, P., & Sedmidubsky, J. (2026). [Impact of Patient Orientation in Single- and Multi-View Camera Environments for AI-based Rehabilitation Monitoring](https://doi.org/10.48550/arXiv.2609.35726)。
- 本地自有录像 A、B 的动作起止为 AI 目视标注。C、D 不参与权重拟合。私人图像、原始姿态、个人标注不随源码分发。录像有可能来源于同一人，不能据此声称跨人泛化。
- 原始数据不进仓库。`data/`、`work/` 下的 npy、ndjson 和导出的标定文件都应在 `.gitignore` 里；仓库只保存训练脚本、模型权重和汇总报告。

## 如何复现

在 desktop 目录执行。使用 Node.js 22 以上、Python 3.12、NumPy，运行已打包软件无需上述开发环境。将 ROOT 改为授权素材目录，WORK 改为新建输出目录。训练会写入所选的模型输出目录，如需保留交付结果请在工程副本运行。

- ROOT/mm/ 下依次放 w00_pose_2d.npy、w00_labels.csv 至 w20 对应文件。保留原始帧号列。
- ROOT/Segmentation.csv 保留原始分号格式。ROOT/rehab/ex6/ 放 ex6_{person}_cam{1,2,3}_{2d,3d}.npy，ROOT/rehab/ex1/ 放 ex1_{person}_cam{1,2,3}_{2d,3d}.npy，ROOT/rehab/ex7/ 放 ex7_{person}_cam{1,2,3}_{2d,3d}.npy，各共 30 份。不要把同一动作的三路视角拆到训练和测试中。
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

### 0.17 新增：深蹲与抬臂的偏差模型、计数回放

```powershell
python training/rehab_export.py ROOT/rehab WORK/replay15 --fps 15     # 也导出 30、10
node training/form_features.mjs WORK/replay15 --out WORK/features15.json
python training/form_train.py WORK/features15.json --ceiling .03     # 写 web/js/learned/form-weights.mjs 与 training/form-report.json
node tests/form_evaluate.mjs WORK/replay15 WORK/features15.json WORK/lopo --ceiling .03 [--view truth]
node training/calibration_export.mjs WORK/replay15 --calibrate Honza,Mima,Vasil --review Petra,Terka --set cut=50
node tests/replay.mjs WORK/replay15 --variants base,release
node tests/six_metrics.mjs WORK/replay15 --form WORK/lopo/form-evaluate.json
python training/rehab_export.py ROOT/rehab WORK/replay_ex1 --exercise 1 --fps 15
node training/form_features.mjs WORK/replay_ex1 --exercise lateralRaise --out WORK/features_ex1.json
python training/form_train.py WORK/features_ex1.json --exercise lateralRaise    # 写 raise-weights.mjs 与 raise-report.json
node tests/form_evaluate.mjs WORK/replay_ex1 WORK/features_ex1.json WORK/lopo_raise --exercise lateralRaise [--view truth]
node tests/six_metrics.mjs WORK/replay_ex1 --exercise lateralRaise --form WORK/lopo_raise/raise-evaluate.json
node training/profile.mjs --form training/form-report.json --raise-form training/raise-report.json   # 生成 standard-profiles.md / .json
```

### 0.18 新增：肩后伸的计数与固定纠错规则（只回放，不训练）

```powershell
python training/rehab_export.py ROOT/rehab WORK/replay_ex7 --exercise 7 --fps 15 [--no-world]
node tests/replay.mjs WORK/replay_ex7 --variants release --exercise shoulderExtension --view side
node tests/replay.mjs WORK/replay_ex7 --variants release --exercise shoulderExtension --view side --set extensionFace=true   # 未启用的开关：读面部朝向判“后方”
node tests/six_metrics.mjs WORK/replay_ex7 --exercise shoulderExtension --cam 3          # 手臂一侧的机位；--cam 2 为 45° 机位，不加为全部
node training/profile.mjs --form training/form-report.json --raise-form training/raise-report.json
```

数据是 Ex7：右臂持哑铃向后伸直抬起并停留，5 人 × 3 机位，每段 11 个朝向组，每组先 2 次合格，再屈肘、躯干前倾、躯干转动、耸肩、手臂向体侧甩开各 2 次。相机 3 始终在抬起手臂的一侧。`--no-world` 不写入世界坐标。文档里的数字带世界坐标（有三维文件时脚本默认写入）；不带时只有躯干转动一项读法不同，计数与延迟不变。

1. **计数信号**：读手腕相对同侧肩膀的高度，再减去垂臂水平（两次动作之间最近 3 秒、落在下半段的中位数），以躯干长计。规则是抬升 .06 开始一次、.12 起算一次、回到垂臂停稳后确认，最小时长 800 毫秒。没用“行程”：一次动作之后手臂向前回摆最多 .35 躯干长，会把行程读乱。手臂在身体另一侧的机位被躯干挡住，周期等 2 秒后放下并提示换机位。
2. **不回摆、不换错手**：从手臂一侧看，一次动作把手腕带向后方，紧随其后的回摆带向前方。与已确认方向相反、且不到平时幅度一半的周期是回摆，不计；方向相反但幅度相当、或在另一只手臂上的周期先暂存，10 秒内紧接的同类周期确认后一并计入。另一只手手腕高过肩线视为手势。“哪边是后方”只从此前的动作学，人换了站法之后它在画面里的方向会反过来；开关 `extensionFace`（发布配置未启用）另读鼻尖相对两肩中点的横向偏移，手腕远离面部朝向的周期不按回摆丢弃，代价与数字见 `docs/优化记录_V0.18.md`“试过的做法”之三。
3. **固定规则**：每周期记录上半程的读数（腕到肩距离 / 臂长、肩相对髋的前移、两肩在画面里的分开量、耳或鼻到抬起侧肩膀的垂直距离、手腕相对垂臂处的侧移，以及世界坐标里肩线相对髋线的转角），取上半程的中位数，对照本人垂臂时的姿势。顺序是屈肘（< 0.96）、躯干转动（分开 > 0.20 躯干长；或两肩垂臂时显示 ≥ 0.7 躯干宽而转角变化 > 15 度）、躯干前倾（前移 > 0.10 躯干长，要知道哪边是前方）、手臂向体侧甩开（两肩显示 ≥ 0.6 躯干宽时侧移 > 0.50）、耸肩（靠近 > 0.15 大腿长，前倾时不读），第一条成立的就是本次纠错。阈值在 `pose-coach.mjs` 的 `EXTENSION_*`，按这批标注回放的读数分布定（每次动作的读数随记录导出，`evaluate.mjs` 的 `ext` 字段），没有拟合模型，也不对照本人基准。
4. **评估**：`tests/replay.mjs` 的配对对肩后伸缩短起始容差到 1500 毫秒（`START_TOLERANCE`），因为手腕常在动作开始前约 1 秒先离开垂臂位置（调整握法），计次时刻不受影响。结果见 `docs/优化记录_V0.18.md`。
5. **导出时的手臂**：回放文件头记做动作的是哪只手臂，延迟从它回到起始位置起算。`arm_side` 按“手腕离开常在位置的距离”在两只手臂里挑，现在取 90 分位数；原来取 97 分位数，Petra 相机 3 的两段录像（Ex1、Ex7）里被躯干挡住的左腕偶尔跳得很远，被错当成做动作的手臂，回正时刻和延迟跟着错。改正后 30 段录像都认对；肩后伸相机 3 的延迟 P95 由 134 毫秒更正为 34 毫秒，计数和误判率不变。
6. **世界坐标与学习模型**：Ex7 的 15 个三维文件放齐后，`rehab_export.py` 默认把世界坐标写进回放。躯干转动在正面半圈（两肩垂臂时显示 ≥ 0.7 躯干宽）另读世界坐标里肩线相对髋线的转角（`profiles.mjs` 的 `shoulderTurn`，阈值 `EXTENSION_TURNED` 15 度），相机 3 的误判率由 13.6% 降到 12.8%，相机 2 由 20.4% 降到 18.3%，误报不变；`--no-world` 导出的回放里规则退回只读两肩分开。每种偏差一个学习模型、世界坐标的其余读数都按留一人验证过，没有采用，数字和原因见 `docs/优化记录_V0.18.md` 的“试过的做法”。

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
3. **form_train.py** 为每种偏差拟合一个 L2 正则逻辑回归（牛顿法），轮流留出一人（LOPO）选正则强度与阈值。阈值取“谨慎”档：在留出的人身上，把合格动作误判为偏差的比例不超过 3%（每个模型可以给自己的上限）。阈值在“其余人轮流留出”的得分上选；只有一种特征的模型直接在这种特征上选阈值，因为它的得分对每次拟合都是单调的，而不同拟合的得分在 0 和 1 附近的刻度并不一致。标准化时每个特征截断在均值上下 4 个标准差内，与应用（form-review.mjs）一致。特征是否相对本人、在哪个角度范围内评分，都写在权重文件里。
4. **运行时**（web/js/form-review.mjs、form-calibration.mjs、pose-coach.mjs）：每个训练会话保留一个 `SessionReference`，前 3 次动作只收集、不评分；之后每个特征按 (x − 中位数) / max(1.4826·MAD, 5%·|中位数|, 1e-3) 标准化后送入模型。模型判“可能”且该模型允许纠错、机位落在其角度范围内时，这一次动作计为纠错；其余只出现在复核里。机位角由世界坐标的骨盆朝向估计，比真实角度约小 5–7 度，所以角度范围按估计值导出（45 度按 38 度计）。没有世界坐标时没有确认机位，只有各角度都可见的偏差（脚跟抬起、幅度不足）会纠错。
5. **评估**：form_evaluate.mjs 对每个人用“其余四人”拟合的模型回放该人的录像。以标注机位计，合格动作误报 3.3%，偏差漏报 40.9%，平均 22.1%；以应用估计的机位计，误报 3.1%，漏报 41.7%，平均 22.4%。按偏差分的“检出且纠错名称正确”比例：幅度不足 72.7%、脚跟抬起 75.6%、膝内扣 47.0%、躯干侧偏 33.9%、膝盖过脚尖 0%（该模型不参与纠错）。这是答辩口径的“规范性误判率”，目标 6%，目前未达标，主要缺口在躯干侧偏与膝内扣。

生成的文件：`web/js/learned/form-weights.mjs`（权重）、`training/form-report.json`（留出验证）、`standard-profiles.md`（43 项动作的标准档案，由 profile.mjs 生成；同目录的 .json 是同一份内容的机器可读版，不进仓库）。

### 0.17 抬臂偏差模型（哑铃侧平举）

数据是 REHAB26-ViewAngles 的 Ex1：右臂向体侧抬起并停留，与深蹲同一批 5 人 × 3 机位，每段 11 个朝向组（人与正面的夹角 0–90 度），每组约 11 次。标注的错误有手臂弯曲、耸肩、头向一侧偏、手臂前摆、幅度不足，合格与偏差各约一半（1668 次里匹配上 1534 次）。

1. **计数信号**：0.16 用肩–肘的投影角，正面机位下手臂在图像里横向伸出、角度几乎不变，规则又跟着看得更清楚的那条手臂走，而那往往是还垂着的手臂，所以召回只有 40.6%。0.17 改读腕部相对肩的抬起量（`pose-coach.mjs` 的 `armSignal:'rise'`）：垂臂约为 −1 个躯干长、与肩齐平为 0，换算成行程（0 垂臂、250 与肩齐平）。垂臂水平取两次动作之间最近 3 秒的 10 分位数，停留再久也不会被当成垂臂。起步 18%、最小行程 30%，目标是与肩齐平（94% ± 6%）。
2. **form_features.mjs --exercise lateralRaise** 为每次匹配的动作算 9 个量（`web/js/arm-form.mjs`）：折臂量（腕到肩的距离比上臂加前臂短了多少，取动作中最大值）、肘向体侧伸出、耳朵到抬臂侧肩的距离（停留段的均值）、肩线相对另一只耳朵的抬升、腕比肩更靠近镜头的深度、两耳连线的转角、鼻子偏离两耳中点的距离、头相对两肩的侧向偏移、腕部行程。除头的侧向偏移外都按垂臂姿势归一，单位是躯干长，与离镜头的远近无关。头的侧向偏移是两耳中点超过两肩中点、沿两髋连线的距离占肩宽，读自世界坐标（三维关节位置），不随拍摄方向变化。
3. **form_train.py --exercise lateralRaise** 拟合 5 个模型。幅度不足、耸肩、头向一侧偏、手臂前摆都相对本人此前动作评分；手臂弯曲在 40 度以内直接读折臂量，因为伸直的手臂对谁都是伸直的。手臂前摆会让腕在图像里同样显短，关节点分不开“弯臂”和“前摆”，所以折臂模型的误报上限放宽到 5%（它误点的多数是本身就偏差的前摆动作，留出验证里合格抬臂被点名约 0.8%），提示里也一并说到“不要向前甩”。手臂前摆模型留出误报过高，只作复核。
4. **运行时**：与深蹲同一套 `SessionReference` 和 `formReview`。另外，抬臂的通用“姿势需要调整”规则（肘角小于 118 庘）要由折臂量确认：从侧面看，肘角的投影随拍摄方向变化，斜侧与侧面的合格抬臂有 5% 被它点名；要求同一动作里折臂量不低于 0.2 后降到 2%，69 次弯臂里少检出 4 次。模型能点名的偏差优先于这条通用规则。
5. **评估**（按人留出，机位由应用用世界坐标自己估计）：合格动作误报 5.1%，偏差漏报 40.6%，平均 22.9%；把标注的真实角度告诉模型时是 4.7%、38.5%、21.6%。检出且名称正确：幅度不足 62.9%、头向一侧偏 50.0%、手臂弯曲 35.7%、耸肩 26.6%、手臂前摆 0%（不纠错）。头向一侧偏原先只读图像里的两耳连线转角和鼻子偏移，这两个量随拍摄方向变化，留出 AUC 只有 0.769；加入世界坐标里的侧向偏移后是 0.946，留出召回从 50.0% 升到 74.8%，误报不变（3.2%）。回放文件没有世界坐标时没有确认机位，只有幅度不足模型参与纠错：误报 2.0%、漏报 69.8%。
6. **计数与遮挡**：15 段录像 1668 次标注检出 1534 次，另有 71 次检出落在两次标注之间，是标注没有记录的手臂动作（三路机位同一时刻都出现），多数被判为幅度不足、不计入有效次数。相机 2、3 的 1112 次全部检出（F1 98.1%）；相机 1 在抬臂的对侧，朝向 50 度以内 354 次里只漏 5 次，60 度检出 69%，70 度 54%，80 度 16%，90 度 6%，因为手腕被身体挡住。全部 15 段合计 F1 93.7%。这是单目 2D 关节点的固有限制，应用在机位不可见时提示换机位。
7. **进一步试验**（数字见 `docs/优化记录_V0.17.md`，都没有采用）。把每个模型的误报上限从 3% 放宽，深蹲的误判平均值最低只到 20.0%（现在是 22.4%），合格误报却涨到 11.4%；阈值因此保持谨慎档。降低计数读腕的可见度门槛（`wristVisibility`，默认 0.35）想多检出被挡住的手腕，多检出的和误计的一样多，F1 最多 94.0%。用世界坐标另算与拍摄方向无关的量：对深蹲的五种偏差都不比图像特征好，对抬臂只有头向一侧偏有帮助。复现：`node tests/form_evaluate.mjs <回放目录> <特征> <工作目录> --exercise squat --ceiling 0.06`、`node tests/replay.mjs <抬臂回放目录> --variants release --exercise lateralRaise --view front --set wristVisibility=0.2`；世界坐标的量与图像模型的区分度比较见 `python training/world_measures.py ROOT`。

生成的文件：`web/js/learned/raise-weights.mjs`、`training/raise-report.json`。

### 标准动作档案与阈值

`web/js/thresholds.mjs` 只放经过独立复核组检验的阈值。深蹲幅度：标定组（Honza、Mima、Vasil）单独拟合得 102.28，但在复核组（Petra、Terka）上把 85.5% 的合格动作判为幅度不足；规则默认值 70 仍误报 34.5%。固定阈值不能跨人。写入 50：标定组三人误报均为 0.0%，复核组 4.4%，即只判“对谁都太浅”的动作（约三分之一的标注浅蹲）。前 3 次之后改由本人基准判断。抬臂不写入阈值：在标定组三人上拟合出的行程阈值 385，到三人自己身上就分别误报 0.7%、39.9%、10.2%，复核组 11.2%（幅度不足检出 28/28），固定阈值同样不能跨人；目标保持“与肩齐平”，低多少由本人基准判断。`node training/profile.mjs` 会检查每个阈值键能否被应用读到、每个模型的纠错是否有对应规则，并生成档案。

### 肌群识别（方向 04）

TransM3E 的骨骼分支（图卷积）、视频分支（MViTv2）、跨模态蒸馏（MCTKD）与融合（MCTF）本轮没有训练，原因是没有带肌群标注的数据：论文使用的 MuscleMap 需向作者申请授权，MM-Fit 与 REHAB26 都没有肌群标签。仓库里保留的接口是 `web/js/muscle.mjs`：`fuseRegions` 把两路各 20 个区域的得分取平均并按各自阈值筛选，`estimateParticipation` 负责按次截取关节序列并调用模型；`localEstimator` 为 `null`，表示没有可合法分发的训练权重。应用当前显示的肌群来自动作库的预期参与部位，不是模型实测。拿到授权后的最小实验路线：用 33 点骨架连接和逐帧对应关系建时空图，先只训练骨骼分支，按人留出验证，并与现有 156 维窗口统计量基线比较，确认图结构是否带来增益，再决定是否投入视频分支。
