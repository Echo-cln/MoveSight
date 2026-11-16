"""Environment checks, the legacy placeholder and the integrated workbench."""
from __future__ import annotations

import argparse
import importlib.util
import platform
import sys


def main() -> int:
    parser = argparse.ArgumentParser(prog="movesight", description="动见工程初始化运行入口")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="检查基础 Python 依赖")
    mode.add_argument("--demo", action="store_true", help="启动明确标记的占位桌面窗口")
    mode.add_argument("--web", action="store_true", help="启动 D 前端与 A/B/C 本地训练工作台")
    args = parser.parse_args()
    if args.web:
        from movesight.application.__main__ import main as web_main
        return web_main([])
    if args.check:
        print("MoveSight V0.1 | environment check")
        print("Python:", sys.version.split()[0], "| OS:", platform.platform())
        for pkg in ["PySide6", "mediapipe", "cv2", "numpy"]:
            found = importlib.util.find_spec(pkg) is not None
            print(f"{pkg}: {'available' if found else 'MISSING'}")
        return 0 if all(importlib.util.find_spec(pkg) for pkg in ["PySide6", "mediapipe", "cv2", "numpy"]) else 1
    try:
        from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget
        from PySide6.QtCore import Qt
    except ImportError as exc:
        print("Missing PySide6. Run: python -m pip install -e .", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle("动见 MoveSight | V0.1 工程初始化")
    body = QWidget()
    layout = QVBoxLayout(body)
    headline = QLabel("动见 · MoveSight")
    headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
    headline.setStyleSheet("font-size: 26px; font-weight: 600; padding: 16px")
    msg = QLabel("项目工程骨架已启动。\n摄像头、动作识别、计数、纠错与回放尚未接入。\n请根据 docs/01-任务看板.md 开始开发。")
    msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
    msg.setStyleSheet("font-size: 14px; color: #60646C; line-height: 1.7")
    layout.addWidget(headline)
    layout.addWidget(msg)
    window.setCentralWidget(body)
    window.resize(660, 360)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
