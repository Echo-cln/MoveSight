# MoveSight Web V0.12 — D 应用接入第一阶段

保留 V0.11 产品界面及功能，拆分 HTML、CSS、JavaScript、图片资源。默认仍为自主训练/流程演示；真实实时识别未启用。

## 启动

在仓库根目录（Python 3.13）：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[vision]'
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt
.\.venv\Scripts\python.exe -m uvicorn movesight.application.web_api:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000/。进入「个人设置 → 数据与设备 → 算法服务」，检查连接；「算法联调」执行现有 B/C 的合成骨架离线测试。安全配置下质量可为 unknown，未调用真实摄像头、未播报音频、未保存训练数据。

也可仅启动静态页面：`py -3.13 -m http.server 8000 --directory web`。此时算法服务未连接，原有自主训练和演示功能不受影响。请勿直接把服务绑定公网。

## 文件

- `index.html`：页面 DOM；`css/app.css`：原有样式；`js/app.js`：原有交互与演示；`js/backend.js`：HTTP 接入及状态；`assets/`：原有图片。封面仍为创意示意图，不是真人实拍。
- `src/movesight/application/web_api.py`：本地 FastAPI 服务、能力查询、B/C 离线诊断。
- `tests/test_d_web_api.py`：HTTP 与现有 B/C 合成测试；执行 `python -m unittest discover -s tests -p test_d_web_api.py -v`（需安装 requirements-web.txt）。

实时摄像头分析、真实反馈回执、SQLite 与录像尚待后续阶段。详见 `docs/16-D前端与算法联调路线.md`。
