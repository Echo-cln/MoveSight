# 腾讯云公网演示部署

这是受密码保护的单会话演示站。持有同一站点凭证的访问者可以访问同一套训练记录。请使用专用实例目录和空的数据目录。

1. 准备腾讯云 Linux 实例（x86-64），创建 movesight 系统用户。把应用放在 /opt/movesight，并保证该用户可以读取源码、网页、模型和 Python 环境。准备 Python 3.13 和 Caddy 2.8 或以上。
2. 在应用目录运行 `python3.13 -m venv .venv`，然后运行 `.venv/bin/python -m pip install -e '.[vision,web]'`。Linux 若缺少 OpenCV 或 Qt 的系统动态库，先按启动报错补齐。服务单元使用 web/models/pose_landmarker_lite.task 随附的模型。
3. 把域名指向实例公网地址。云防火墙允许访问 TCP 80/443。将 Caddyfile 和 systemd 单元里的 movesight.example.com 都替换为实际域名。运行 `caddy hash-password` 并用生成的哈希替换 Caddyfile 的占位文本。保留 Caddy 对全部路径的认证。Python 服务仅绑定 127.0.0.1。
4. 安装 systemd 单元到 /etc/systemd/system/movesight.service，运行 `sudo systemctl daemon-reload` 和 `sudo systemctl enable --now movesight`。将 Caddyfile 放到 /etc/caddy/Caddyfile，运行 `sudo caddy validate --config /etc/caddy/Caddyfile`，再执行 `sudo systemctl reload caddy`。
5. 用手机通过 HTTPS 打开域名并登录。选择「A/B/C 完整训练」和本设备摄像头，点击开始后授权，检查骨架画面、深蹲计数、纠错提示及结束后的回放。再用俯卧撑验证侧面机位。使用未登录窗口确认网页和 /api/bootstrap 都需要认证。

诊断命令：`systemctl status movesight caddy`、`journalctl -u movesight -u caddy -n 100 --no-pager`。录像开启时由服务器保存，记录也写入服务器。中文提示音随网页部署，可在训练准备页试听。
