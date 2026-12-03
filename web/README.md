# MoveSight 动见 Web V0.14.1

## 静态网页

EdgeOne Pages 从 GitHub 导入时，选择 `feat/tencent-public-web` 分支。`edgeone.json` 已将输出目录设为 `web`，无需构建。直接上传 ZIP 时，`index.html` 与 `assets/`、`css/`、`js/`、`models/` 和 `vendor/` 位于压缩包根层。

本机可从仓库根目录运行 `python -m http.server 8080 --directory web`，再访问 `http://localhost:8080`。手机访问线上网页时使用 HTTPS 并授权摄像头。

- 默认前置摄像头，支持切换后置和独立镜像。手机默认显示自己的画面，也可切换示范或双画面。
- 深蹲与俯卧撑支持浏览器自动计数、绿色骨架、文字与中文语音提示。建议侧拍。支持检测幅度、节奏和适用的身体排列，并回放实测骨架。
- 训练中可切换自动检测与手动计数，组间推进单独设置。可暂停、切组、切换动作或提前结束。
- 训练记录保存在当前浏览器。训练计划与日历、动作库、主题及示例报告仍可使用。

## 姿态兼容识别

默认使用 MediaPipe 33 点。当图形环境无法启动姿态模型，或持续没有检测到人体时，可自动启用纯 CPU 的 MoveNet 兼容识别。兼容模式识别 17 个关键点，自动计数建议使用侧面机位。

## Python A/B/C 工作台

按仓库说明安装依赖，运行 `python scripts/run-web.py --model web/models/pose_landmarker_lite.task`，在记录方式中选择「A/B/C 完整训练」。该模式支持摄像头、视频导入、原有 A/B/C 规范性事件、SQLite 保存、可选 H.264 录像与回放。带 HTTPS 的服务端部署见 [腾讯云公网演示部署](../deploy/tencent/README.md)。
