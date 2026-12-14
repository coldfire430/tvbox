# -*- coding: utf-8 -*-
"""
生成「无成人」版配置（build_clean）
================================================================
输入：
  config/clean_apis.json      候选池实测**确认干净**的源（adult_scan_pool 产出）
  config/adult_pool.json       每个源的完整判定明细
  config/adult_live_scan.json  直播源判定明细
  config/probe.json            探活结果（alive / 可播性 / 分类 / 片库量）
  config/names.json            站名

输出：
  config/tvbox_clean.json         无成人版全量单仓
  config/tvbox_clean_top.json     无成人版精简单仓
  config/tvbox_clean_multi_cn.json 无成人版多仓入口（盒子订阅用这一条）

为什么是「从干净池重建」而不是「从现有配置里删」：
------------------------------------------------------------------
苹果CMS 的 list 接口没有「排除某分类」参数，播放器自己去源站拉全部分类。
所以混在综合站里的成人内容，**在配置层删不掉** —— 只能整源不要。
既然要整源不要，就得拿整个候选池里的干净源去重建，而不是在现有 28 个里删几个。

准入条件（全部满足才进无成人版）：
  1. 源本身判定为 clean（0 成人分类 + ≥60 条抽样标题 0 命中）
  2. 探活 status == alive（列表/详情/搜索三段全过）
  3. 直播源判定不为 adult/warn（一个成人频道都不能留）

用法：python scripts/build_clean.py
"""

import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import save_json_file  # noqa: E402
from build import build_sites, build_lives, _host  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

TOP_N = 12  # 精简版保留的站点数

# 兜底：分类名里带这些词的，即便源判定干净也要洗掉（双保险）
ADULT_CLASS_WORDS = [
    "伦理片", "伦理", "里番动漫", "里番", "无码", "有码", "日本无码",
    "国产自拍", "自拍", "福利", "禁忌", "性福", "情色", "色情", "成人",
    "三级", "三級", "18+", "18禁", "黄片", "毛片", "淫", "媚", "爆乳",
    "制服诱惑", "丝袜诱惑", "御姐", "萝莉", "调教", "凌辱", "乱伦",
    "偷拍", "自慰", "做爱", "性爱", "裸", "裸聊", "午夜", "夜半",
]
SAFE_PATTERNS = [r"第三", r"第3季", r"第三部", r"三体", r"第4季", r"第四"]


def is_adult_class(name):
    """判断分类名是否属于成人分类。"""
    for w in ADULT_CLASS_WORDS:
        if w in name:
            for m in re.finditer(re.escape(w), name):
                window = name[max(0, m.start() - 4) : m.end() + 4]
                if any(re.search(p, window) for p in SAFE_PATTERNS):
                    continue
                return True
    return False


def _sig(api):
    """URL 归一化键：(host, path)，忽略协议与尾斜杠。

    探活的 key 带尾斜杠、池扫描的不带，两边必须按同一把尺子比对，
    否则会出现「干净池 ∩ alive = 0」这种荒谬结果。
    """
    try:
        p = urllib.parse.urlsplit(api.strip())
        return (p.netloc.lower(), p.path.rstrip("/"))
    except Exception:
        return (api.lower(), "")


def _scheme(api):
    try:
        return urllib.parse.urlsplit(api.strip()).scheme.lower()
    except Exception:
        return ""


def load_clean_pool():
    """返回 [(api, pool_record), ...]，只取 verdict == clean。"""
    p = os.path.join(CFG, "clean_apis.json")
    with open(p, "r", encoding="utf-8") as f:
        apis = json.load(f)

    pool = {}
    p2 = os.path.join(CFG, "adult_pool.json")
    if os.path.exists(p2):
        with open(p2, "r", encoding="utf-8") as f:
            pool = json.load(f)

    out = []
    for a in apis:
        rec = pool.get(a)
        if rec is None:
            # 池扫描写的是 rstrip 过的地址，清单里可能带尾斜杠
            rec = pool.get((a or "").rstrip("/"))
        if rec and rec.get("verdict") != "clean":
            continue
        out.append((a, rec or {}))
    return out


def main():
    with open(os.path.join(CFG, "probe.json"), "r", encoding="utf-8") as f:
        probe = json.load(f)

    # 干净池有专门的低并发探活结果（config/probe_clean.json），
    # 主流程那份 probe.json 是 10 并发跑的，采集站会限流，判定不准。
    clean_probe_path = os.path.join(CFG, "probe_clean.json")
    site_probe = probe
    site_play = probe.get("playable") or {}
    if os.path.exists(clean_probe_path):
        with open(clean_probe_path, "r", encoding="utf-8") as f:
            cp = json.load(f)
        site_probe = cp
        site_play = cp.get("playable") or {}
        print(f"使用干净池探活结果 {clean_probe_path}")
    else:
        print("⚠️ 未找到 probe_clean.json，退回用主 probe.json（并发过高，判定可能不准）")

    with open(os.path.join(CFG, "sources.json"), "r", encoding="utf-8") as f:
        src = json.load(f)

    names_path = os.path.join(CFG, "names.json")
    names = {}
    if os.path.exists(names_path):
        with open(names_path, "r", encoding="utf-8") as f:
            names = json.load(f)

    # ---- 探活结果按归一化键索引 ----
    probe_cms = site_probe.get("cms") or {}
    by_sig = {}
    for url, rec in probe_cms.items():
        by_sig.setdefault(_sig(url), []).append((url, rec))

    clean_pool = load_clean_pool()
    print(f"干净池 {len(clean_pool)} 个源，开始与探活结果对齐 …")

    # ---- 筛选：干净 + alive ----
    selected_probe = {}
    n_no_probe = n_not_alive = 0
    for api, rec in clean_pool:
        cands = by_sig.get(_sig(api)) or []
        if not cands:
            n_no_probe += 1
            continue
        # 同 host+path 的多个协议变体里，优先选协议一致的那个
        sch = _scheme(api)
        pick = None
        for u, r in cands:
            if _scheme(u) == sch:
                pick = (u, r)
                break
        if pick is None:
            pick = cands[0]
        u, r = pick
        if r.get("status") != "alive":
            n_not_alive += 1
            continue
        selected_probe[u] = r

    print(f"  对齐后 alive = {len(selected_probe)}（未探到 {n_no_probe}，探活不通过 {n_not_alive}）")

    # ---- 组装站点（复用 build.py 的评分与去重逻辑）----
    sites = build_sites(selected_probe, site_play, names)

    # 兜底洗分类
    cleaned = 0
    for s in sites:
        cats = s.get("categories") or []
        if cats:
            keep = [c for c in cats if not is_adult_class(c)]
            if len(keep) != len(cats):
                cleaned += len(cats) - len(keep)
                s["categories"] = keep

    # ---- 直播：剔除 adult 和 warn ----
    live_scan = {}
    p2 = os.path.join(CFG, "adult_live_scan.json")
    if os.path.exists(p2):
        with open(p2, "r", encoding="utf-8") as f:
            live_scan = json.load(f)

    # ---- 首页实测闸：播放器首页拉的是 ?ac=list 的 list 部分，
    #      那里出现成人标题的源直接不要（哪怕分类名干净）----
    home_scan = {}
    p3 = os.path.join(CFG, "home_scan.json")
    if os.path.exists(p3):
        with open(p3, "r", encoding="utf-8") as f:
            home_scan = json.load(f)

    probe_live = probe.get("live") or {}
    live_names = src.get("live_name") or {}

    kept_live_probe = {}
    dropped_live = []
    for url, rec in probe_live.items():
        lrec = live_scan.get(url)
        if lrec is None:
            # 没扫过 = 没证据 = 不能算干净
            dropped_live.append((url, "unknown", 0))
            continue
        verdict = lrec.get("verdict") or "unknown"
        if verdict in ("adult", "warn", "unknown"):
            dropped_live.append((url, verdict, len(lrec.get("hits") or [])))
            continue
        kept_live_probe[url] = rec

    lives = build_lives(kept_live_probe, live_names)

    # 站点：先过首页实测，再洗分类
    dropped_home = []
    kept_sites = []
    for s in sites:
        api = (s.get("api") or "").rstrip("/")
        hrec = None
        for cand in (api, api + "/"):
            if cand in home_scan:
                hrec = home_scan[cand]
                break
        if hrec is None:
            # 用 host+path 兜底匹配（协议不同也能对上）
            hk = _sig(api)
            for u, r in home_scan.items():
                if _sig(u) == hk:
                    hrec = r
                    break
        if hrec and hrec.get("verdict") == "adult":
            dropped_home.append((s.get("name") or api, len(hrec.get("hits") or [])))
            continue
        kept_sites.append(s)
    sites = kept_sites

    parses = [
        {"name": "Json聚合", "type": 1, "url": "csp_Json"},
        {"name": "Web聚合", "type": 2, "url": "csp_Web"},
    ]

    clean = {
        "version": 1,
        "spider": "",
        "flags": [],
        "sites": sites,
        "parses": parses,
        "lives": lives,
    }
    top = {
        "version": 1,
        "spider": "",
        "flags": [],
        "sites": sites[:TOP_N],
        "parses": parses,
        "lives": lives[:5],
    }
    multi = {
        "urls": [
            {"name": "自建·无成人·全量", "url": "./tvbox_clean.json"},
            {"name": "自建·无成人·精简", "url": "./tvbox_clean_top.json"},
        ]
    }

    save_json_file(os.path.join(CFG, "tvbox_clean.json"), clean)
    save_json_file(os.path.join(CFG, "tvbox_clean_top.json"), top)
    save_json_file(os.path.join(CFG, "tvbox_clean_multi_cn.json"), multi)

    print()
    print(f"影视源 {len(sites)} 个 / 直播 {len(lives)} 个 / 解析 {len(parses)} 条")
    print(f"兜底洗掉的成人分类：{cleaned} 个")
    if dropped_home:
        print()
        print("首页实测有成人标题而剔除的源：")
        for n, k in dropped_home:
            print(f"  ✂️ {n} —— 首页 {k} 条命中")
    print()
    print("剔除的直播源：")
    for url, verdict, n in dropped_live:
        print(f"  ✂️ {_host(url):<32} {verdict}（{n} 个成人频道）")
    print()
    print("站点顺序（推荐度降序）：")
    for i, s in enumerate(sites):
        print(f"  {i+1:>2}. {s['name']}")
    print()
    print("直播顺序：")
    for i, l in enumerate(lives):
        print(f"  {i+1:>2}. {l['name']}")
    print()
    print("已写入 config/tvbox_clean.json、tvbox_clean_top.json、tvbox_clean_multi_cn.json")


if __name__ == "__main__":
    main()
