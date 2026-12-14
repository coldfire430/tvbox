# -*- coding: utf-8 -*-
"""
第二步 · 探活（probe）
================================================================
对候选池里的每个接口做**真实功能探测**，而不是只看 HTTP 200。

采集站三段式验证：
  1) 列表  ?ac=list                 -> 能返回 code=1 且 list 非空
  2) 详情  ?ac=detail&ids=<id>      -> vod_play_url 里有真实播放地址（$ 分隔 + http）
  3) 搜索  ?wd=<关键词>&ac=list      -> 能搜出结果

只有三段全过才算 alive：
  - dead   ：明确返回错误码 / 空列表 / 不是 JSON
  - unknown：超时、403、限流、证书问题 —— 保留，不误杀

直播源验证：能拉到 m3u 且含 #EXTM3U，并统计频道数。

输出：config/probe.json
用法：python scripts/probe.py [数量上限]
"""

import datetime
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get, http_get_json, parallel_map, save_json_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "config", "sources.json")
OUT = os.path.join(ROOT, "config", "probe.json")

KEYWORD = "流浪地球"  # 拿来测搜索的关键词
FALLBACK_KEYWORDS = ["电影", "国语", "三国"]
LIVE_WORKERS = 8

# 主流影视覆盖度检测用的一组热门剧（覆盖电影/剧集/动漫三种类型）
TRENDING_KEYWORDS = ["流浪地球", "庆余年", "三体"]
TRENDING_WEIGHT = 12  # 满命中在评分里的加成（见 build.py）

# 苹果CMS 搜索有几种写法，不同站点实现不一致，逐个试
SEARCH_PATTERNS = [
    "?wd={q}&ac=list",
    "?ac=list&wd={q}",
    "?wd={q}",
    "?ac=videolist&wd={q}",
]


def _try_get(url, timeout=20, attempts=2):
    """带重试的 GET。返回 (对象, 耗时, 是否成功)。"""
    import time as _t

    last_cost = 0.0
    for i in range(attempts):
        obj, cost = http_get_json(url, timeout=timeout)
        last_cost = cost
        if obj is not None:
            return obj, cost, True
        if i + 1 < attempts:
            _t.sleep(0.6)
    return None, last_cost, False


def _cms_ok(obj):
    """判断是否是一个合法的苹果CMS响应（code=1 且 list 是列表）。"""
    return (
        isinstance(obj, dict)
        and int(obj.get("code") or 0) == 1
        and isinstance(obj.get("list"), list)
    )


def probe_cms(base):
    """对单个苹果CMS 接口做三段式探测。"""
    rec = {
        "status": "dead",
        "latency": None,
        "total": 0,
        "classes": [],
        "detail_ok": False,
        "search_ok": False,
        "play_ok": False,
        "trending": 0,
        "sample": "",
        "reason": "",
    }

    # ---- 1) 列表 ----
    obj, cost, ok = _try_get(base + "?ac=list", timeout=20)
    rec["latency"] = round(cost, 3)
    if not ok:
        rec["status"] = "unknown"
        rec["reason"] = "列表请求失败/超时"
        return rec
    if not _cms_ok(obj):
        rec["reason"] = f"code={obj.get('code')} msg={str(obj.get('msg'))[:40]}"
        return rec

    lst = obj.get("list")
    if not lst:
        rec["reason"] = "list 为空"
        return rec

    rec["total"] = int(obj.get("total") or len(lst))
    cls = obj.get("class")
    if isinstance(cls, list):
        names = []
        for c in cls:
            if isinstance(c, dict) and c.get("type_name"):
                names.append(c["type_name"])
            elif isinstance(c, str):
                names.append(c)
        rec["classes"] = names[:40]

    first = lst[0]
    if not isinstance(first, dict):
        rec["reason"] = "list 元素格式异常"
        return rec
    rec["sample"] = str(first.get("vod_name") or "")[:40]
    vod_id = first.get("vod_id")

    # ---- 2) 详情（拿 vod_play_url，确认真有播放地址）----
    if vod_id is not None:
        for ac in ("detail", "videolist"):
            d, _, dok = _try_get(base + f"?ac={ac}&ids={vod_id}", timeout=20)
            if not dok or not _cms_ok(d):
                continue
            dl = d.get("list")
            if not isinstance(dl, list) or not dl:
                continue
            vod = dl[0]
            if not isinstance(vod, dict):
                continue
            play = str(vod.get("vod_play_url") or "")
            if play and "$" in play and "http" in play:
                rec["detail_ok"] = True
                rec["play_ok"] = True
                break
        if not rec["detail_ok"]:
            rec["reason"] = "详情页取不到可播放地址"

    # ---- 3) 搜索（多种参数写法 + 备用关键词）----
    import urllib.parse

    for kw in [KEYWORD] + FALLBACK_KEYWORDS:
        q = urllib.parse.quote(kw)
        for pat in SEARCH_PATTERNS:
            s, _, sok = _try_get(base + pat.format(q=q), timeout=18, attempts=1)
            if not sok or not _cms_ok(s):
                continue
            sl = s.get("list")
            if isinstance(sl, list) and sl:
                rec["search_ok"] = True
                break
        if rec["search_ok"]:
            break

    if rec["detail_ok"] and rec["search_ok"]:
        rec["status"] = "alive"
        rec["reason"] = ""
    else:
        rec["status"] = "unknown"
        rec["reason"] = rec["reason"] or "详情或搜索未通过"

    # ---- 4) 主流影视覆盖度（用于排序，不影响存活判定）----
    # 题材单一的站（只有某一类小众内容）虽然活着，但用户想看热门剧时搜不到，
    # 这类站应该排在后面。
    hits = 0
    for kw in TRENDING_KEYWORDS:
        q = urllib.parse.quote(kw)
        for pat in SEARCH_PATTERNS:
            s, _, sok = _try_get(base + pat.format(q=q), timeout=15, attempts=1)
            if sok and _cms_ok(s) and s.get("list"):
                hits += 1
                break
    rec["trending"] = hits

    return rec


def probe_live(url):
    """直播播放列表探测。顺带抓一批频道名样本，用于后续分类。"""
    rec = {"status": "dead", "channels": 0, "reason": "", "names": []}
    text, _ = http_get(url, timeout=20)
    if text is None:
        rec["status"] = "unknown"
        rec["reason"] = "拉取失败/超时"
        return rec
    head = text.lstrip()[:200].upper()
    if "#EXTM3U" not in head and "<tv>" not in text[:2000].lower():
        rec["reason"] = "不是 m3u/xml 播放列表"
        return rec
    rec["channels"] = sum(1 for ln in text.splitlines() if ln.strip().startswith("#EXTINF"))
    if rec["channels"] == 0:
        rec["channels"] = sum(1 for ln in text.splitlines() if ln.strip().lower().startswith("<channel"))
    rec["status"] = "alive" if rec["channels"] > 0 else "unknown"
    if rec["channels"] == 0:
        rec["reason"] = "列表里没有频道"

    # 抓频道名样本（m3u 用 tvg-name / EXTINF 后的逗号；xml 用 <display-name>）
    names = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("#EXTINF"):
            m = re.search(r'tvg-name="([^"]*)"', ln)
            if m and m.group(1).strip():
                names.append(m.group(1).strip())
            elif "," in ln:
                tail = ln.split(",", 1)[1].strip()
                if tail:
                    names.append(tail)
        elif ln.lower().startswith("<display-name>"):
            m = re.match(r"<display-name>(.*?)</display-name>", ln, re.I)
            if m and m.group(1).strip():
                names.append(m.group(1).strip())
    # 去重保序
    seen = set()
    uniq = []
    for n in names:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    rec["names"] = uniq[:60]
    return rec


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    # 直播源单独限量：m3u 文件动辄上千台，一次下载几十兆，
    # 全部拉一遍太慢也没必要，取前 N 个够用了
    live_limit = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    with open(SRC, "r", encoding="utf-8") as f:
        src = json.load(f)

    cms_list = src.get("cms_api") or []
    live_list = src.get("live_url") or []
    cms_list = cms_list[:limit]
    live_list = live_list[:live_limit]

    print(f"[1/2] 探测采集站 {len(cms_list)} 个 …")
    cms_workers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    cms_res = parallel_map(probe_cms, cms_list, workers=cms_workers)

    print(f"[2/2] 探测直播源 {len(live_list)} 个 …")
    live_res = parallel_map(probe_live, live_list, workers=LIVE_WORKERS)

    now = datetime.datetime.now().isoformat(timespec="seconds")
    out = {"checked_at": now, "cms": {}, "live": {}}
    alive = dead = unknown = 0
    for url, (rec, err) in zip(cms_list, cms_res):
        if rec is None:
            rec = {"status": "unknown", "reason": str(err)}
        rec["checked_at"] = now
        out["cms"][url] = rec
        if rec["status"] == "alive":
            alive += 1
        elif rec["status"] == "dead":
            dead += 1
        else:
            unknown += 1
    l_alive = sum(1 for _, (r, _) in zip(live_list, live_res) if r and r["status"] == "alive")
    for url, (rec, err) in zip(live_list, live_res):
        if rec is None:
            rec = {"status": "unknown", "reason": str(err)}
        rec["checked_at"] = now
        out["live"][url] = rec

    out["stats"] = {
        "cms_total": len(cms_list),
        "cms_alive": alive,
        "cms_dead": dead,
        "cms_unknown": unknown,
        "live_total": len(live_list),
        "live_alive": l_alive,
    }
    save_json_file(OUT, out)
    print(f"      采集站 alive={alive} dead={dead} unknown={unknown}")
    print(f"      直播源 alive={l_alive}/{len(live_list)}")
    print("      已写入", OUT)


if __name__ == "__main__":
    main()
