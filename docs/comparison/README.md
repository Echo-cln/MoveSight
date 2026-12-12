# 训练后动作对比 · 原工作台 8877 接入指南

原工作台仍负责实时训练。新接口复用当前服务的上传文件、训练记录、录像索引和 SQLite 数据库。无需启动 8878 或改变前端。原来的 `squat`、`pushup` 继续负责实时计次。其余动作可用两段上传视频或两份骨架做训练后比较。

[42 个动作及方法](ACTION_INDEX.md) · [M08、桌面和实时 ID 映射](动作映射.md) · [观测点](01_LANDMARKS_REGIONS.md) · [相似度](02_PHASE_SIMILARITY.md) · [评分](03_SCORING_REPORT.md) · [验收记录](ACCEPTANCE.md)

## 运行

从仓库根目录运行。原项目要求标准版 CPython 3.13。使用已有工作台环境时跳过环境安装。只跑骨架算法的命令不依赖视觉 SDK。

```powershell
python -X utf8 run_handoff.py validate
python -X utf8 scripts/verify_42.py --auto --out outputs/verify-01.json
```

新环境启动工作台可执行以下命令。模型沿用原仓库忽略策略，已有文件会校验 SHA-256。桌面分支也可直接运行无参数的准备脚本，从 `web/models` 复制。离线机器把 `--download` 换为 `--source 已有模型的路径`。

```powershell
python -m pip install -e ".[web]"
python scripts/prepare_comparison_model.py --download
python -m movesight.application --no-browser
```

## 从已有工作台调用

启动后再开一个 PowerShell 窗口。下面的请求复用本机工作台令牌，页面刷新或服务重启后可重新获取。不要把令牌写入代码或提交到 Git。

```powershell
$base = 'http://127.0.0.1:8877'
$boot = Invoke-RestMethod "$base/api/bootstrap"
$headers = @{ 'X-MoveSight-Token' = $boot.token }
(Invoke-RestMethod "$base/api/comparisons/actions").actions.Count
Invoke-RestMethod "$base/api/comparisons/actions/bodyweight_squat"
```

先用随仓库的无标注合成轨迹验证两次比较。请求体中的动作 ID 使用 [42 项规范目录](ACTION_INDEX.md)。目录中的其他系统 ID 仅用于检索，不能自动确定变式。

```powershell
function Invoke-MoveSightComparison($payload) {
    $json = ConvertTo-Json -InputObject $payload -Depth 60 -Compress
    Invoke-RestMethod "$base/api/comparisons" -Method Post -Headers $headers -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($json))
}
$reference = Get-Content -Encoding UTF8 -Raw examples/handoff/automatic/reference.trace.json | ConvertFrom-Json
$user = Get-Content -Encoding UTF8 -Raw examples/handoff/automatic/user.trace.json | ConvertFrom-Json
$result = Invoke-MoveSightComparison @{
    action_id = 'bodyweight_squat'
    user = @{ trace = $user }
    reference = @{ trace = $reference }
    auto_phases = $true
    all_cycles = $true
}
$result.report.series.detected_cycles
$reportId = $result.report_id
Invoke-RestMethod "$base/api/comparisons/$reportId.md" -OutFile "$reportId.md"
Invoke-RestMethod "$base/api/comparisons/$reportId.svg" -OutFile "$reportId.svg"
```

## 两段实拍视频

先用原来的上传接口将两个文件导入本机，`upload_id` 取自返回的 `id`。该接口只接受已登记的 ID，不读取客户端传来的本地路径。以下以侧面标准俯卧撑为例，真实视频需换成实际的动作、机位和朝向。正面拍摄用 `view=front`、`facing=front`、`visible_side=both`。单臂划船和单腿提踵的右侧版本另传 `working_side=right`。

```powershell
function Import-MoveSightVideo([string]$file) {
    $uploadHeaders = @{ 'X-MoveSight-Token' = $boot.token; 'X-File-Name' = [Uri]::EscapeDataString([IO.Path]::GetFileName($file)) }
    (Invoke-RestMethod "$base/api/uploads" -Headers $uploadHeaders -Method Post -InFile $file -ContentType 'application/octet-stream').id
}
$uid = Import-MoveSightVideo 'data/user.mp4'
$rid = Import-MoveSightVideo 'data/reference.mp4'
$refVideo = @{ upload_id=$rid; view='side'; visible_side='left'; facing='left' }
$analysis = Invoke-MoveSightComparison @{
    action_id='standard_push_up'
    user=@{ upload_id=$uid; view='side'; visible_side='left'; facing='left' }
    reference=$refVideo
    all_cycles=$true
    reference_cycle=1
}
```

## 关联原训练的一次动作

从 `GET /api/sessions` 找到已结束记录，再从其 `reps` 中指定**同一组的已完成动作**。确认动作确实为徒手深蹲或地面标准俯卧撑，并确认参考版本、器械、可见侧和画面朝向。例子沿用上一节的参考视频。

```powershell
$records = Invoke-RestMethod "$base/api/sessions"
$records | Select-Object id, status, exercise
# 将下行的会话 ID 换为所选记录，按实际需要选择对应组与次数
$sid = '替换为所选会话ID'
$record = Invoke-RestMethod "$base/api/sessions/$sid"
$rep = $record.reps | Where-Object { $_.exercise -eq 'pushup' } | Select-Object -First 1
$review = Invoke-MoveSightComparison @{
    action_id='standard_push_up'
    user=@{ session_id=$sid; set_id=$rep.set_id; rep_id=$rep.rep_id; view='side'; visible_side='left'; facing='left' }
    reference=$refVideo
}
$review.report.post_training.link
Invoke-RestMethod "$base/api/sessions/$sid/comparisons"
```

按原 `rep.closed` 中的会话、组、次数、动作、源时间与帧号定位。只有逐次训练接口可产生会话关联，不能把任意上传或自制骨架的报告挂到旧记录。未完成、中止、多个候选、冲突机位和错误变式都不能用来替换原有成绩。

1. 优先复用已登记的原视频，其次从录像的 `recording_index` 还原源帧和时间。检查录像帧号、相对时钟及单调性，避免将编码视频的第 N 帧误当源帧。
2. 先对原计次窗口自动分段。若缺少起始或结束的静止姿势，仅在视频路径向前后各查最多 600 毫秒，遇到相邻动作就停止。候选须唯一，峰值帧和时间都须落在原计次区间，且覆盖该区间至少一半时长。补充范围保存在 `rest_context`。手工阶段不扩窗。
3. 原视频与录像均缺失时才查 SQLite 抽样骨架。沿用原 schema 2.0.0 和机位置信度校验，严格保留源帧号。少于 7 帧、含无法观测帧或最大时间缺口超过 250 毫秒时不给总分。完全没有证据时返回原因，不新建假记录。这些门槛和 600 毫秒窗口为可复核的工程参数。

## 协议与兼容边界

| 请求 | 返回与副作用 |
|---|---|
| `GET /api/bootstrap` | 新增 `comparison` 入口，原 `supported_exercises` 保持双动作 |
| `GET /api/comparisons/actions` 或其后加 `/{action_id}` | 42 项复盘能力、目录对应关系、变式与详细配置 |
| `POST /api/comparisons` | 201，返回 `report_id` 和 `report`。以报告的 `status`、`score_status` 和 `reason_codes` 判断能否计分 |
| `GET /api/comparisons` | 最近 100 项本地复盘摘要 |
| `GET /api/comparisons/{report_id}` | 完整 JSON，可加 `.json`、`.md`、`.svg` |
| `GET /api/sessions/{session_id}/comparisons` | 该训练的复盘摘要，原会话详情和导出也在有报告时增加 `reference_comparisons` |
| `DELETE /api/comparisons/{report_id}` | 删除指定报告。原训练删除时会同步清理关联报告，独立对比及独立上传的素材单独管理 |

- 修改请求沿用原同源与 `X-MoveSight-Token` 校验。比较请求的 JSON 上限为 16 MiB，较大的视频走原上传接口。400 表示参数、会话证据或输入不符合要求，403 为本机认证失败，409 表示训练或复盘仍在进行，503 表示视频处理环境不可用。其余旧接口保持原限制。
- 独立分析的两侧可分别传 `trace` 或 `upload_id` 配机位。已有复核阶段时优先采用连续且不重叠的原帧边界 `phases`。默认 `auto_phases=true`。单次选择用 `cycle` 与 `reference_cycle`，从 1 开始。设 `all_cycles=true` 时仅限独立自动分段的用户输入，首个周期在顶层，其他在 `series.additional_reports`。已关联的训练固定使用所选的那一次。
- `score` 默认留空。证据完整时可查看 `provisional_score`。显式传入 `allow_provisional=true` 才按工程试算规则显示分数，低于 60 暂时隐藏。数值与正式档位仍待标定。原训练 `credited`、`quality.updated`、`summary` 和语音队列均不受影响。
- 该模块在本机同步执行，训练后由调用方发起。当前会对选定的原视频重新推理，长视频耗时受机器配置影响，单个视频默认上限 18000 帧。录像或原片已存在但损坏、索引冲突时需要核查来源，不能用抽样数据掩盖错误。
- `run_handoff.py serve` 提供的 8878 Bearer 服务供独立调试。原工作台始终走 8877。桌面分支默认的纯浏览器姿态路径不会自动调用 Python。页面按钮、Electron 打包与线上部署未改动。
