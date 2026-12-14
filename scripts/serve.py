# -*- coding: utf-8 -*-
"""
本地预览服务器
================================================================
把你的配置用 HTTP 暴露出去，手机 / 电视连同一个 Wi-Fi
就能填 `http://<你的电脑IP>:8000/tvbox.json` 直接测。

用法：
    python scripts/serve.py            # 默认 8000 端口，服务 config/
    python scripts/serve.py 9000       # 指定端口
    python scripts/serve.py 8000 deploy  # 服务 deploy/ 目录（含盒子说明）

提示：Windows 首次运行可能弹出防火墙提示，选「允许专用网络」。
"""

import http.server
import os
import socket
import socketserver
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
DEPLOY = os.path.join(ROOT, "deploy")
SERVE_DIR = CFG


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=SERVE_DIR, **kw)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    global SERVE_DIR

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    # 可选第三个参数指定服务哪个目录：deploy / config
    if len(sys.argv) > 2 and sys.argv[2] == "deploy":
        SERVE_DIR = DEPLOY
    else:
        SERVE_DIR = CFG

    if not os.path.isdir(SERVE_DIR):
        print(f"{os.path.basename(SERVE_DIR)}/ 目录不存在，请先跑 harvest -> probe -> build")
        return
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("0.0.0.0", port), Handler) as httpd:
        ip = local_ip()
        print("=" * 56)
        print(f"  TVBox 配置服务已启动（目录 {os.path.basename(SERVE_DIR)}/）")
        print(f"  本机     : http://127.0.0.1:{port}/tvbox.json")
        print(f"  局域网   : http://{ip}:{port}/tvbox.json")
        print(f"  精简版   : http://{ip}:{port}/tvbox_top.json")
        print("  Ctrl+C 停止")
        print("=" * 56)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止")


if __name__ == "__main__":
    main()
