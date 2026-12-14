# -*- coding: utf-8 -*-
"""
第一步 · 收集（harvest）
================================================================
从多个**公开的 TVBox 配置仓库**里，把散落的源地址抓下来，汇总成候选池。

抓三类东西：
  1. cms_api  —— 苹果CMS 采集接口（type 0/1），不需要执行任何 JAR，最安全
  2. jar_site —— 爬虫站（type>=2），依赖第三方 JAR，单独收集、默认不启用
  3. live_url —— 直播播放列表（m3u / txt）

输出：config/sources.json
用法：python scripts/harvest.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    http_get_json,
    is_safe_url,
    normalize_cms_api,
    parallel_map,
    save_json_file,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "config", "sources.json")

# ------------------------------------------------------------------
# 公开的聚合配置仓库。jsDelivr 镜像在国内比 raw.githubusercontent 稳。
# 换源就改这里。
# ------------------------------------------------------------------
SEED_CONFIGS = [
    "https://cdn.jsdelivr.net/gh/25175/tvyuan@master/tvbox.json",
    "https://cdn.jsdelivr.net/gh/25175/tvyuan@master/tvbox_full.json",
    "https://cdn.jsdelivr.net/gh/jifeng250/tvbox-sources@main/tvbox.json",
    "https://cdn.jsdelivr.net/gh/jifeng250/tvbox-sources@main/urls.json",
    "https://cdn.jsdelivr.net/gh/y249376764/yangmi2026@main/tvbox.json",
    "https://cdn.jsdelivr.net/gh/y249376764/yangmi2026@main/tvbox_py.json",
    "https://cdn.jsdelivr.net/gh/2hacc/TVBox@main/oktv.json",
    "https://cdn.jsdelivr.net/gh/Lightconer/tvbox-ysc-config@main/tvbox.json",
    "https://fastly.jsdelivr.net/gh/gaotianliuyun/gao@master/js.json",
    "https://cdn.jsdelivr.net/gh/Hululu007/yangmi2026@main/tvbox.json",
]

MAX_SUB_CONFIGS = 60  # 多仓 urls.json 最多再展开多少个子仓，防止无限递归


# ------------------------------------------------------------------
def _collect_from_config(cfg, cms, jars, lives, parses):
    """从一个 TVBox 配置字典里抽取所有可用地址。"""
    if not isinstance(cfg, dict):
        return

    # 多仓格式：{"urls":[{"name":..., "url":...}]}
    for u in cfg.get("urls") or []:
        if isinstance(u, dict) and u.get("url"):
            yields.append((u.get("name") or "", u["url"]))
        elif isinstance(u, str):
            yields.append(("", u))
    sites = cfg.get("sites") or []
    if isinstance(sites, dict):  # 某些老格式 sites 是字典
        sites = list(sites.values())

    for s in sites:
        if not isinstance(s, dict):
            continue
        api = s.get("api") or ""
        stype = s.get("type", 0)
        try:
            stype = int(stype)
        except Exception:
            stype = 0
        base = normalize_cms_api(api)
        if base and is_safe_url(base):
            cms[base] = cms.get(base, 0) + 1
        elif api.lower().endswith((".jar",)) or stype >= 2:
            if is_safe_url(api):
                jars[api] = jars.get(api, 0) + 1

    for p in cfg.get("parses") or []:
        if isinstance(p, dict) and p.get("url") and is_safe_url(p["url"]):
            parses[p["url"]] = p.get("name") or "解析"

    for lv in cfg.get("lives") or []:
        if not isinstance(lv, dict):
            continue
        u = lv.get("url") or ""
        if not u or not u.lower().startswith(("http://", "https://")):
            continue  # 相对路径的直播列表跟着仓库走，本地不收
        if is_safe_url(u):
            lives[u] = lv.get("name") or "live"


yields = []  # 子仓地址（name, url）


def _fetch_config(url):
    """注意：parallel_map 会把返回值包成 (结果, 异常)，这里只返回配置对象。"""
    obj, _cost = http_get_json(url, timeout=20)
    return obj


def main():
    global yields
    yields = []

    cms, jars, lives, parses = {}, {}, {}, {}

    print("[1/3] 拉取种子配置 …")
    seed_objs = parallel_map(_fetch_config, SEED_CONFIGS, workers=10)
    ok_seeds = 0
    for url, (obj, err) in zip(SEED_CONFIGS, seed_objs):
        if isinstance(obj, dict):
            ok_seeds += 1
            _collect_from_config(obj, cms, jars, lives, parses)
        else:
            print("      拉取失败:", url, err or "")
    print(f"      种子成功 {ok_seeds}/{len(SEED_CONFIGS)}")

    print("[2/3] 展开多仓子仓 …")
    subs = [u for _, u in yields[:MAX_SUB_CONFIGS] if u.lower().startswith("http")]
    print(f"      发现 {len(subs)} 个子仓")
    sub_objs = parallel_map(_fetch_config, subs, workers=16)
    ok_subs = 0
    for url, (obj, err) in zip(subs, sub_objs):
        if isinstance(obj, dict):
            ok_subs += 1
            _collect_from_config(obj, cms, jars, lives, parses)
    print(f"      子仓成功 {ok_subs}/{len(subs)}")

    print("[3/3] 汇总 …")
    data = {
        "cms_api": sorted(cms.keys()),
        "jar_api": sorted(jars.keys()),
        "live_url": sorted(lives.keys()),
        "live_name": lives,
        "parse_url": [{"name": n, "url": u} for u, n in sorted(parses.items())],
        "stats": {
            "cms": len(cms),
            "jar": len(jars),
            "live": len(lives),
            "parse": len(parses),
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    save_json_file(OUT, data)
    print(f"      采集站候选 {len(cms)} / 爬虫站 {len(jars)} / 直播 {len(lives)} / 解析 {len(parses)}")
    print("      已写入", OUT)


if __name__ == "__main__":
    main()
