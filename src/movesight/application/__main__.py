"""Serve D's frontend and the real A/B/C pipeline on loopback only."""
import argparse
from pathlib import Path
from threading import Thread
import urllib.request
import json
import webbrowser

from movesight.preview.__main__ import default_model
from .server import LocalServer
from .storage import Store


def main(argv=None):
    root=Path(__file__).resolve().parents[3]
    parser=argparse.ArgumentParser(description="MoveSight local training workbench")
    parser.add_argument("--port",type=int,default=8877)
    parser.add_argument("--model",type=Path,default=default_model())
    parser.add_argument("--data-root",type=Path,default=root.parent/"local-data")
    parser.add_argument("--web-root",type=Path,default=root/"web")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--public-host", help="HTTPS 域名，由带密码保护的反向代理转发")
    args=parser.parse_args(argv)
    if not 1<=args.port<=65535:
        parser.error("port must be 1–65535")
    url=f"http://127.0.0.1:{args.port}/"
    # Double-clicking a shortcut twice reopens the existing MoveSight service.
    try:
        direct=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(url+"api/bootstrap",timeout=.4) as response:
            existing=json.load(response)
        if existing.get("service")=="MoveSightLocal":
            if not args.no_browser:
                webbrowser.open(url)
            return 0
    except (OSError,ValueError):
        pass
    store=Store(args.data_root)
    try:
        server=LocalServer(("127.0.0.1",args.port),store,args.model,args.web_root,public_host=args.public_host)
    except OSError as exc:
        store.close()
        raise SystemExit(f"本地端口被其他程序占用：{exc}") from exc
    if not args.no_browser:
        webbrowser.open(url)
    try:
        print(f"MoveSight 本地训练工作台：{url}",flush=True)
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        store.close()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
