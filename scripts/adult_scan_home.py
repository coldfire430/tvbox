# -*- coding: utf-8 -*-
"""
首页内容体检（adult_scan_home）
================================================================
为什么还要单独测首页：
------------------------------------------------------------------
「分类名干净」不等于「用户看到的内容干净」。播放器打开一个源时，
首页拉的是 `?ac=list`（苹果CMS 会同时返回 class 和第一页 list），
这个 list 就是用户**第一眼看到**的东西。

对综合站来说，最新的更新往往就来自成人分类 —— 所以必须实测首页。

输出 config/home_scan.json：
  {api: {"total": 标题数, "hits": [{title, word}], "verdict": "clean"|"adult"}}

用法：python scripts/adult_scan_home.py [api1 api2 ...]
     不带参数则扫描 config/clean_apis.json + adult_pool.json 里所有 warn 源
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get_json  # noqa: E402
from adult_scan import adult_title_hit  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")


def scan_home(api, delay=1.2):
    """拉一次 ?ac=list，检查首页 list 里的标题。"""
    base = api.rstrip("/")
    obj = None
    for cand in (base, base + "/"):
        obj, _ = http_get_json(f"{cand}?ac=list", timeout=25)
        if isinstance(obj, dict):
            break
        time.sleep(1.0)

    res = {"api": api, "total": 0, "hits": [], "verdict": "clean", "error": ""}
    if not isinstance(obj, dict):
        res["error"] = "取首页失败"
        res["verdict"] = "unknown"
        return res

    items = obj.get("list") or []
    titles = []
    for it in items:
        if isinstance(it, dict):
            t = (it.get("vod_name") or "").strip()
            if t:
                titles.append(t)

    res["total"] = len(titles)
    for t in titles:
        w = adult_title_hit(t)
        if w:
            res["hits"].append({"title": t[:60], "word": w})

    res["sample"] = titles[:8]
    if res["hits"]:
        res["verdict"] = "adult"
    elif not titles:
        res["verdict"] = "unknown"
        res["error"] = "首页没解析到标题"
    time.sleep(delay)
    return res


def main():
    apis = [a for a in sys.argv[1:] if a.startswith("http")]
    if not apis:
        pool_path = os.path.join(CFG, "adult_pool.json")
        with open(pool_path, "r", encoding="utf-8") as f:
            pool = json.load(f)
        apis = [
            r.get("working_url") or r["api"]
            for r in pool.values()
            if r.get("verdict") in ("clean", "warn")
        ]

    print(f"首页体检 {len(apis)} 个源 …\n")
    data = {}
    for i, api in enumerate(apis, 1):
        r = scan_home(api)
        data[api] = r
        mark = {"clean": "🟢", "adult": "🔴", "unknown": "⚪"}.get(r["verdict"], "?")
        print(f"[{i}/{len(apis)}] {mark} {api[:56]:<58} 首页 {r['total']:>3} 条  命中 {len(r['hits'])}")
        for h in r["hits"][:5]:
            print(f"          {h['title'][:48]}  [{h['word']}]")
        if r.get("error"):
            print(f"          ! {r['error']}")

    out = os.path.join(CFG, "home_scan.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    n_clean = sum(1 for r in data.values() if r["verdict"] == "clean")
    n_adult = sum(1 for r in data.values() if r["verdict"] == "adult")
    n_unk = sum(1 for r in data.values() if r["verdict"] == "unknown")
    print()
    print(f"首页干净 {n_clean} / 首页有成人 {n_adult} / 未知 {n_unk}")
    print(f"已写入 {out}")


if __name__ == "__main__":
    main()
