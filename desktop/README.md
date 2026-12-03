# 动见 MoveSight 桌面版

## Windows x64 使用

1. 解压整个 `MoveSight-Desktop-Windows-x64.zip`。
2. 打开解压后的 `MoveSight` 文件夹，双击 `MoveSight.exe`。程序会从同目录读取运行库，请保留目录结构。
3. 进入「开始训练」，选择「自动检测」或「手动计数」。桌面版使用当前电脑的内置或 USB 摄像头。可以开关镜像，在训练中切换计数、组间推进、文字与语音。
4. 建议先试听中文语音，再用侧面机位演示深蹲或俯卧撑。结束后从报告打开实测骨架回放。

此包随带 Electron、姿态模型和音频，运行时无需安装 Node.js 或 PyQt，也无需部署服务器。支持浏览器版的实时姿态检测和骨架回放，训练记录保存在本机。服务端 A/B/C 视频导入、录像功能仍使用项目原来的 Python 工作台。

摄像头画面上会叠加绿色关键点。主引擎无法启动时，应用会自动切换到入口页内置的 CPU 姿态检测，画面提示「兼容识别」。兼容识别时使用侧面机位，并让肩、髋、膝和脚踝完整入镜。

## 从源码构建

在仓库根目录执行以下命令。构建时可用 `--runtime` 指定已下载的官方 Windows x64 Electron 归档，`--output` 可指定输出路径。

```sh
npm ci --prefix desktop
npx --yes esbuild@0.28.2 web/js/pose-preview.js --bundle --format=esm --platform=browser --minify --legal-comments=none --outfile=dist/pose-preview.js
node scripts/build-resilient-web.mjs dist/pose-preview.js
python desktop/build_windows.py --web dist/web
```
