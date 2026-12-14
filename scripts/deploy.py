# -*- coding: utf-8 -*-
"""
第六步 · 盒子部署包（deploy）
================================================================
生成一个「电视盒子直接能用」的部署包：

  deploy/
    ├── tvbox.json           全量配置（29 站 + 27 直播）
    ├── tvbox_top.json       精简配置（12 站，低配盒子用）
    ├── tvbox_multi.json     多仓索引
    ├── tvbox_multi_cn.json  多仓降级配置（国内线路自动切换）
    ├── 订阅地址.txt          所有可用订阅地址，按推荐排序，直接抄
    └── README.txt           盒子上的操作说明（纯文本，可在电视上看）

用法：
    python scripts/deploy.py            # 生成部署包
    python scripts/deploy.py --serve    # 生成后顺便起本地服务（8000 端口）
"""

import json
import os
import shutil
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
OUT = os.path.join(ROOT, "deploy")

FILES = [
    "tvbox.json",
    "tvbox_top.json",
    "tvbox_multi.json",
    "tvbox_multi_cn.json",
    "tvbox_clean.json",
    "tvbox_clean_top.json",
    "tvbox_clean_multi_cn.json",
]


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def read_lines(multi="config/tvbox_multi_cn.json"):
    """读取多仓降级配置里的线路列表（这些是各单仓文件的取用地址）。"""
    p = os.path.join(CFG, os.path.basename(multi))
    if not os.path.exists(p):
        return []
    try:
        return json.load(open(p, encoding="utf-8")).get("urls") or []
    except Exception:
        return []


def read_meta(name="订阅地址.json"):
    """
    读取订阅地址元信息。
    区分两种地址：
      · 入口地址（primary）= 多仓配置**自身**的地址 → 盒子上填这个
      · 内容线路（content_lines）= 多仓配置**里面**列的各单仓地址
    """
    p = os.path.join(CFG, name)
    if not os.path.exists(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


README = """\
================== 电视盒子使用说明 ==================

第一步：装播放器
  在电视盒子上安装任意一款 TVBox 系播放器（影视仓 / FongMi TV / OK影视 均可）。
  装的时候注意：
    - 架构选 arm64-v8a（大部分盒子）或 armeabi-v7a（旧盒子）
    - 系统设置里允许「安装未知来源应用」

第二步：填订阅地址
  打开播放器 → 设置 → 找到「配置地址 / 订阅地址 / 仓库」→ 粘贴下面这行 → 保存

  ▶ 推荐用国内线路（不依赖电脑开机，自动降级）

{LAN_CN}

    这条地址背后有多条线路（{N_LINES} 条），
    播放器会按顺序自动尝试，第一条通的自动生效，不用管 GitHub 通不通。

  ▶ 给家里孩子看 / 不想要成人内容，用「无成人版」（源站实测零成人内容）

{CLEAN_CN}

    这条背后有 {N_CLEAN_LINES} 条线路，同样自动降级。
    无成人版的源会少一些（{N_CLEAN_SITES} 个站），但每个都逐条验过：
    分类名、首页标题、搜索结果、直播频道名，全零命中。

  ▶ 临时用（同一 Wi-Fi，电脑开机时有效）

{LAN_URL}

第三步：开始看
  - 首页左侧选片源（推荐从第 1 个开始）
  - 搜索想看的片子
  - 进详情选集播放
  - 播放页可以「换源」——同一个源失效了换下一个

第四步：直播
  切换到「直播」页，里面有 {N_LIVES} 个直播线路，按分类排好了：
  央视卫视 → 境外频道 → 游戏直播 → 影视娱乐

--------------------------------------------------
关于「国内线路」是怎么解决的
--------------------------------------------------
GitHub 在国内时通时不通，但**取文件的通道不止 GitHub 一条**：

  档 0  Gitee raw        国内原生平台，实测 0.25-0.4s，最稳
  档 1  jsDelivr 四个官方节点   腾讯持股，缓存随仓库推送自动刷新
  档 2  jsDelivr 国内CDN       实测最快 0.1s，但缓存最长 24 小时
  档 3  GitHub 代理（两条）    源站挂了还能撑一会
  档 4  GitHub 直连        时通时不通，零依赖兜底

这些地址被写进一个「多仓配置」里，播放器拉取时会逐条尝试。
所以你只填**一条地址**，哪条通就用哪条。

--------------------------------------------------
注意事项
--------------------------------------------------
1. 片源是公共接口，随时可能失效。每天自动巡检一次，
   失效的会被自动剔除、新的自动补上。

2. 播放卡顿时，在播放页「设置」里换解码方式（软解/硬解）试试。

3. 只需要少量片源的话，用精简版，配置更轻：
{TOP_URL}

4. 换网络/换播放器后如果拉不到内容，先确认网络能打开上面那条订阅地址
   （电视浏览器直接输地址，能显示一大串 JSON 就说明没问题）。
"""


def main():
    for f in ("tvbox.json", "tvbox_top.json"):
        if not os.path.exists(os.path.join(CFG, f)):
            print(f"缺少 config/{f}，请先跑 build.py")
            return

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT, exist_ok=True)

    for f in FILES:
        src = os.path.join(CFG, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(OUT, f))

    lines = read_lines()
    meta = read_meta()
    clean_meta = read_meta("订阅地址-无成人版.json")
    ip = local_ip()
    port = 8000
    lan_url = f"http://{ip}:{port}/tvbox.json"
    top_url = f"http://{ip}:{port}/tvbox_top.json"
    lan_cn = f"http://{ip}:{port}/tvbox_multi_cn.json"

    # 入口地址：优先用云端的多仓配置地址（自动降级）
    entries = meta.get("entries") or []
    entry_url = meta.get("primary") or (entries[0]["url"] if entries else "")

    clean_entries = clean_meta.get("entries") or []
    clean_entry_url = clean_meta.get("primary") or (
        clean_entries[0]["url"] if clean_entries else ""
    )

    d = json.load(open(os.path.join(CFG, "tvbox.json"), encoding="utf-8"))
    n_lives = len(d.get("lives", []))
    clean_file = os.path.join(CFG, "tvbox_clean.json")
    n_clean_sites = 0
    if os.path.exists(clean_file):
        n_clean_sites = len(
            json.load(open(clean_file, encoding="utf-8")).get("sites", [])
        )

    with open(os.path.join(OUT, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(
            README.format(
                LAN_URL=lan_url,
                LAN_CN=entry_url or lan_cn,
                CLEAN_CN=clean_entry_url or "（还没跑 publish.py）",
                N_CLEAN_LINES=len(clean_entries) or len(read_lines("config/tvbox_clean_multi_cn.json")),
                N_CLEAN_SITES=n_clean_sites,
                TOP_URL=top_url,
                N_LINES=len(entries) or len(lines),
                N_LIVES=n_lives,
            )
        )

    # 订阅地址清单：所有线路，按推荐排序
    with open(os.path.join(OUT, "订阅地址.txt"), "w", encoding="utf-8") as fh:
        fh.write("=" * 68 + "\n")
        fh.write("  TVBox 订阅地址清单\n")
        fh.write("=" * 68 + "\n\n")
        fh.write("【最省事】填下面这一条，播放器自动降级挑通的线路：\n\n")
        for i, e in enumerate(entries, 1):
            fh.write(f"  {i:>2}. {e['name']}\n      {e['url']}\n")
        if not entries:
            fh.write("  （还没跑 publish.py，先跑一次就有云端地址了）\n")
        fh.write("\n\n【多仓配置内部的内容线路】—— 上面那条拉下来后，播放器自己会试这些：\n\n")
        for i, u in enumerate(lines, 1):
            fh.write(f"  {i:>2}. {u['name']}\n      {u['url']}\n")

        if clean_entries:
            fh.write("\n\n" + "=" * 68 + "\n")
            fh.write("  无成人版订阅地址（源站实测零成人内容）\n")
            fh.write("=" * 68 + "\n\n")
            fh.write("  给家里孩子看用这条，和上面那条**分开填**：\n\n")
            for i, e in enumerate(clean_entries, 1):
                fh.write(f"  {i:>2}. {e['name']}\n      {e['url']}\n")
            fh.write("\n  内部内容线路：\n\n")
            for i, u in enumerate(read_lines("config/tvbox_clean_multi_cn.json"), 1):
                fh.write(f"  {i:>2}. {u['name']}\n      {u['url']}\n")

        fh.write("\n\n【局域网】电脑和盒子连同一个 Wi-Fi 时用（电脑要开着）：\n\n")
        fh.write(f"  全量  {lan_url}\n")
        fh.write(f"  精简  {top_url}\n")
        fh.write(f"  降级  {lan_cn}\n")

    print("=" * 64)
    print("  部署包已生成：", OUT)
    for f in sorted(os.listdir(OUT)):
        print("    ", f)
    print()
    print(f"  片源 {len(d.get('sites', []))} 个 / 直播 {n_lives} 条 / 入口线路 {len(entries)} 条")
    print()
    print("  电视盒子填这个地址（自动降级，不依赖电脑开机）：")
    print(f"    {entry_url or lan_cn}")
    if not entry_url:
        print("    （提示：先跑 publish.py 推到 GitHub/Gitee 生成云端地址）")
    print()
    print("  局域网临时用：")
    print(f"    {lan_url}")
    print()
    print("  前提：手机/电视和这台电脑连同一个 Wi-Fi。")
    print("  电脑关机后局域网地址失效，长期用请跑 publish.py 传到云端。")

    if "--serve" in sys.argv:
        import http.server
        import socketserver

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **kw):
                super().__init__(*a, directory=OUT, **kw)

            def end_headers(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                super().end_headers()

            def log_message(self, fmt, *args):
                sys.stderr.write("  %s\n" % (fmt % args))

        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.ThreadingTCPServer(("0.0.0.0", port), H) as httpd:
            print()
            print(f"  服务已启动：http://{ip}:{port}/tvbox.json   (Ctrl+C 停止)")
            httpd.serve_forever()


if __name__ == "__main__":
    main()
