# -*- coding: utf-8 -*-
"""
无成人版成品复检（verify_clean）
================================================================
为什么还要再扫一遍：
------------------------------------------------------------------
前面的扫描（adult_scan_pool / adult_scan_home / adult_scan_live）是
**分段**做的：分类名扫一遍、首页扫一遍、直播再扫一遍。每段各扫各的，
中间可能出现「A 段用的是旧名单、B 段用的是新名单」这种错位。

这个脚本直接对着**最终产物** config/tvbox_clean.json 复检：
  · 逐个站点拉 ?ac=list（分类 + 首页列表），再拉一次搜索结果
  · 逐个直播源拉 m3u，扫全部频道名
  · 每个站点的分类名、首页标题、搜索标题，一处不过就整源判死

判定口径（比建配置时更严）：
  · 分类名命中成人词 → adult
  · 首页 / 搜索标题命中成人词 → adult
  · 三处都拉不到内容 → unknown（拉不到不等于干净，单独列出来）
  · 其余 → clean

产出 config/verify_clean.json
用法：python scripts/verify_clean.py [并发]
"""

import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get, http_get_json, parallel_map, save_json_file  # noqa: E402
from adult_scan import adult_title_hit, ADULT_CLASS_WORDS, _has  # noqa: E402
from adult_scan_live import scan_live  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
TARGET = os.path.join(CFG, "tvbox_clean.json")
OUT = os.path.join(CFG, "verify_clean.json")

# 分类名判定复用 adult_scan 的词表，但分类名里允许一部分无害词
# （如「午夜」「写真」这类在正经站也可能是分类名），
# 只有强词才直接判死。
STRONG_CLASS = [w for w in ADULT_CLASS_WORDS if w not in ("午夜", "夜半", "写真")]


def class_hit(name):
    for w in STRONG_CLASS:
        if _has(name, [w]):
            return w
    return None


def check_site(site):
    """对单个站点做三段复检：分类 / 首页 / 搜索。"""
    api = (site.get("api") or "").rstrip("/")
    res = {
        "name": site.get("name") or api,
        "api": api,
        "class_hits": [],
        "home_hits": [],
        "search_hits": [],
        "n_class": 0,
        "n_home": 0,
        "n_search": 0,
        "verdict": "clean",
        "error": "",
    }

    obj, _ = http_get_json(f"{api}?ac=list", timeout=20)
    if not isinstance(obj, dict):
        res["verdict"] = "unknown"
        res["error"] = "列表接口拉不到"
        return res

    classes = []
    for c in obj.get("class") or []:
        if isinstance(c, dict) and c.get("type_name"):
            classes.append(str(c["type_name"]))
        elif isinstance(c, str):
            classes.append(c)
    res["n_class"] = len(classes)
    for cn in classes:
        w = class_hit(cn)
        if w:
            res["class_hits"].append({"name": cn[:60], "word": w})

    home = []
    for it in obj.get("list") or []:
        if isinstance(it, dict):
            t = (it.get("vod_name") or "").strip()
            if t:
                home.append(t)
    res["n_home"] = len(home)
    for t in home:
        w = adult_title_hit(t)
        if w:
            res["home_hits"].append({"title": t[:60], "word": w})

    # 搜索段：播放器搜片时走的就是这条
    try:
        sobj, _ = http_get_json(f"{api}?ac=videolist&wd=%E7%88%B1%E6%83%85", timeout=20)
        if isinstance(sobj, dict):
            for it in sobj.get("list") or []:
                if isinstance(it, dict):
                    t = (it.get("vod_name") or "").strip()
                    if t:
                        res["n_search"] += 1
                        w = adult_title_hit(t)
                        if w:
                            res["search_hits"].append({"title": t[:60], "word": w})
    except Exception:  # noqa: BLE001
        pass

    if res["class_hits"] or res["home_hits"] or res["search_hits"]:
        res["verdict"] = "adult"
    elif res["n_home"] == 0 and res["n_search"] == 0:
        res["verdict"] = "unknown"
        res["error"] = "首页和搜索都取不到内容"

    res["sample"] = home[:8]
    return res


def check_live(live):
    url = (live.get("url") or "").strip()
    r = scan_live(url)
    return {
        "name": live.get("name") or url,
        "url": url,
        "total": r.get("total", 0),
        "hits": r.get("hits", []),
        "weak_hits": r.get("weak_hits", []),
        "verdict": r.get("verdict", "unknown"),
        "error": r.get("error", ""),
    }


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4

    with open(TARGET, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    sites = cfg.get("sites") or []
    lives = cfg.get("lives") or []
    print(f"复检目标 {TARGET}")
    print(f"  站点 {len(sites)} 个 / 直播 {len(lives)} 个\n")

    print(f"[1/2] 站点三段复检（并发 {workers}）…")
    sres = parallel_map(check_site, sites, workers=workers)

    site_rows = []
    for s, (r, err) in zip(sites, sres):
        if r is None:
            row = {
                "name": s.get("name"),
                "api": s.get("api"),
                "verdict": "unknown",
                "error": str(err),
                "class_hits": [],
                "home_hits": [],
                "search_hits": [],
                "n_class": 0,
                "n_home": 0,
                "n_search": 0,
            }
        else:
            row = r
        site_rows.append(row)
        mark = {"clean": "🟢", "adult": "🔴", "unknown": "⚪"}.get(row["verdict"], "?")
        print(
            f"  {mark} {row['name'][:26]:<28} 分类 {row['n_class']:>3} "
            f"首页 {row['n_home']:>3} 搜索 {row['n_search']:>3} "
            f"命中 {len(row['class_hits'])}/{len(row['home_hits'])}/{len(row['search_hits'])}"
            + (f"  ! {row['error']}" if row.get("error") else "")
        )
        for h in (row["class_hits"] + row["home_hits"] + row["search_hits"])[:4]:
            print(f"        {h.get('name') or h.get('title')}  [{h.get('word')}]")

    print(f"\n[2/2] 直播复检（{len(lives)} 个）…")
    lres = parallel_map(check_live, lives, workers=2)

    live_rows = []
    for l, (r, err) in zip(lives, lres):
        if r is None:
            row = {
                "name": l.get("name"), "url": l.get("url"), "verdict": "unknown",
                "error": str(err), "total": 0, "hits": [], "weak_hits": [],
            }
        else:
            row = r
        live_rows.append(row)
        mark = {"clean": "🟢", "adult": "🔴", "warn": "🟡", "unknown": "⚪"}.get(row["verdict"], "?")
        print(
            f"  {mark} {row['name'][:30]:<32} 台数 {row['total']:>6} "
            f"强命中 {len(row['hits']):>4} 弱命中 {len(row['weak_hits']):>4}"
            + (f"  ! {row['error']}" if row.get("error") else "")
        )
        for h in row["hits"][:3]:
            print(f"        {h.get('name')}  [{h.get('word')}]")

    now = datetime.datetime.now().isoformat(timespec="seconds")
    out = {
        "checked_at": now,
        "target": TARGET,
        "sites": site_rows,
        "lives": live_rows,
        "summary": {
            "site_clean": sum(1 for r in site_rows if r["verdict"] == "clean"),
            "site_adult": sum(1 for r in site_rows if r["verdict"] == "adult"),
            "site_unknown": sum(1 for r in site_rows if r["verdict"] == "unknown"),
            "live_clean": sum(1 for r in live_rows if r["verdict"] == "clean"),
            "live_adult": sum(1 for r in live_rows if r["verdict"] == "adult"),
            "live_warn": sum(1 for r in live_rows if r["verdict"] == "warn"),
            "live_unknown": sum(1 for r in live_rows if r["verdict"] == "unknown"),
        },
    }
    save_json_file(OUT, out)

    s = out["summary"]
    print()
    print("=" * 60)
    print(
        f"  站点：干净 {s['site_clean']} / 有成人 {s['site_adult']} / 未知 {s['site_unknown']}"
    )
    print(
        f"  直播：干净 {s['live_clean']} / 有成人 {s['live_adult']} "
        f"/ 可疑 {s['live_warn']} / 未知 {s['live_unknown']}"
    )
    print(f"  已写入 {OUT}")
    print("=" * 60)


if __name__ == "__main__":
    main()
