# -*- coding: utf-8 -*-
"""
扩大候选池（expand_pool）
================================================================
现有采集器只展开 60 个子仓，候选池 104 个 CMS 源里**绝大多数是成人站**，
无成人版因此只剩 2 个能用 —— 池子太窄。

这里把多仓索引递归展开得更深（默认 3 层），只统计**新出现**的 CMS 接口，
用来判断「再挖一层有没有意义」。

用法：python scripts/expand_pool.py [最大深度]
输出：config/pool_expanded.json（新增候选）、控制台统计
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get_json, is_safe_url, normalize_cms_api, parallel_map  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")


def _fetch(url):
    obj, _ = http_get_json(url, timeout=20)
    return obj


def collect(cfg, cms, subs, depth, max_depth, seen):
    """从一个配置里抽 CMS 接口与子仓地址。"""
    if not isinstance(cfg, dict) or depth > max_depth:
        return
    for u in cfg.get("urls") or []:
        url = u.get("url") if isinstance(u, dict) else u
        if url and url.startswith("http") and url not in seen:
            seen.add(url)
            subs.append(url)
    sites = cfg.get("sites") or []
    if isinstance(sites, dict):
        sites = list(sites.values())
    for s in sites:
        if not isinstance(s, dict):
            continue
        base = normalize_cms_api(s.get("api") or "")
        if base and is_safe_url(base):
            cms[base] = cms.get(base, 0) + 1


def main():
    max_depth = int(sys.argv[1]) if len(sys.argv) > 1 else 3

    with open(os.path.join(CFG, "sources.json"), "r", encoding="utf-8") as f:
        src = json.load(f)
    known = set(src.get("cms_api") or [])
    print(f"现有候选 {len(known)} 个")

    # 从头重新走一遍种子（拿到种子里的 urls 索引）
    from harvest import SEED_CONFIGS  # noqa: E402

    cms = {}
    subs = []
    seen = set()
    level = [("seed", u) for u in SEED_CONFIGS]
    all_seen = set()
    depth = 0
    while level and depth < max_depth:
        depth += 1
        urls = [u for _, u in level if u.startswith("http") and u not in all_seen]
        for u in urls:
            all_seen.add(u)
        print(f"[第 {depth} 层] 拉取 {len(urls)} 个配置 …")
        objs = parallel_map(_fetch, urls, workers=12)
        nxt = []
        for u, (obj, err) in zip(urls, objs):
            if not isinstance(obj, dict):
                continue
            before = len(subs)
            collect(obj, cms, subs, depth, max_depth, seen)
            for i in range(before, len(subs)):
                nxt.append(("sub", subs[i]))
        print(f"      累计子仓 {len(subs)} 个，本层新增 CMS 接口 {len(cms)} 个")
        level = nxt

    new = sorted(set(cms) - known)
    print()
    print(f"展开到第 {depth} 层：共遇到 CMS 接口 {len(cms)} 个，其中**新增** {len(new)} 个")
    print("新增清单：")
    for a in new:
        print("  ", a)

    out = os.path.join(CFG, "pool_expanded.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
    print()
    print("已写入", out)


if __name__ == "__main__":
    main()
