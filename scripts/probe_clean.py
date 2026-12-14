# -*- coding: utf-8 -*-
"""
干净池专用探活 + 验播（probe_clean）
================================================================
为什么要有单独一份探活结果：
------------------------------------------------------------------
主流程的 probe.json 是对**全部 104 个候选**跑的，10 并发，采集站在并发下
会限流 —— 很多站被判成 unknown，其实是能用的。而无成人版只需要
干净池那几十个源，重新用低并发跑一遍，数据准，也快。

流程：
  1. 读 config/clean_apis.json（实测确认干净的源）
  2. 三段式探活（列表 / 详情 / 搜索），带重试
  3. 对 alive 的源做端到端验播（搜索→详情→拉流）
  4. 写 config/probe_clean.json

用法：python scripts/probe_clean.py [并发]
"""

import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import parallel_map, save_json_file  # noqa: E402
from probe import probe_cms  # noqa: E402
from playtest import playtest  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
OUT = os.path.join(CFG, "probe_clean.json")


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4

    with open(os.path.join(CFG, "clean_apis.json"), "r", encoding="utf-8") as f:
        apis = json.load(f)

    print(f"[1/2] 低并发探活 {len(apis)} 个干净源（并发 {workers}）…")
    res = parallel_map(probe_cms, apis, workers=workers)

    now = datetime.datetime.now().isoformat(timespec="seconds")
    cms = {}
    alive = []
    for url, (rec, err) in zip(apis, res):
        if rec is None:
            rec = {"status": "unknown", "reason": str(err)}
        rec["checked_at"] = now
        cms[url] = rec
        if rec.get("status") == "alive":
            alive.append(url)

    n_alive = len(alive)
    print(f"      alive {n_alive}/{len(apis)}")
    print(f"[2/2] 端到端验播 {n_alive} 个 …")
    pres = parallel_map(playtest, alive, workers=max(2, workers // 2))

    playable = {}
    ok = 0
    for url, (rec, err) in zip(alive, pres):
        if rec is None:
            rec = {"playable": False, "reason": str(err)}
        playable[url] = rec
        if rec.get("playable"):
            ok += 1

    out = {
        "checked_at": now,
        "cms": cms,
        "playable": playable,
        "stats": {
            "total": len(apis),
            "alive": n_alive,
            "playable": ok,
        },
    }
    save_json_file(OUT, out)

    print()
    print(f"干净池 {len(apis)} → alive {n_alive} → 可播 {ok}")
    for url, r in playable.items():
        mark = "✅" if r.get("playable") else "❌"
        print(f"  {mark} {url:<52} {r.get('kind') or r.get('reason', '')[:30]}")
    print()
    print("已写入", OUT)


if __name__ == "__main__":
    main()
