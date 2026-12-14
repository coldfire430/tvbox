# -*- coding: utf-8 -*-
"""
给采集器补充更多种子仓（extra_seeds）
================================================================
原来 10 个种子仓展开到底只有 104 个 CMS 源，且绝大多数是成人站 ——
无成人版因此只剩 2 个能用。池子太窄，必须扩。

这里通过 GitHub API 探测一批新仓的配置文件路径，验证能不能拉到、
是不是 TVBox 配置（顶层有 sites 或 urls），把能用的写进
config/extra_seeds.json，供 harvest.py 追加。

用法：python scripts/find_seeds.py [仓库数]
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get, http_get_json  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

CANDIDATE_REPOS = [
    "qist/tvbox",
    "jinenge/tvbox",
    "Zhou-Li-Bin/Tvbox-QingNing",
    "lubin776/tvbox-api-backup",
    "YuanZiFuShengRuoMeng/TVBOX-CHAOJU",
    "khw934/TV",
    "mrgaoshuiquan/tvbox-config",
    "hebijunge/tvbox-config",
    "FanchangWang/tvbox_config",
    "hkuc/tvbox-config",
    "jovian-zhibai/tvbox-sync-config",
    "evenbsies/tvbox-harvest",
    "WuQi0430/TVBox_code_tvbox-_tvbox-",
    "Warqiz/tvbox-config",
    "huxuanming/tvbox-config",
    "13855863735/myTvBox18",
    "xixu-me/tvbox-json-monitor",
    "eastar23/tvbox-manager",
    "anaer/Meow",
    "adminouyang/231006",
    "ne7359/tvurl",
    "25175/tvyuan",
    "y249376764/yangmi2026",
    "2hacc/TVBox",
    "Hululu007/yangmi2026",
    "Lightconer/tvbox-ysc-config",
]

# 常见配置文件名（大小写敏感，按仓库实际结构再补）
COMMON_NAMES = [
    "tvbox.json",
    "tvbox_full.json",
    "tvbox_py.json",
    "urls.json",
    "config.json",
    "oktv.json",
    "tvbox_api.json",
    "接口.json",
    "tv.json",
    "source.json",
    "sources.json",
    "json/tvbox.json",
    "json/urls.json",
]


def list_root(repo):
    obj, _ = http_get_json(f"https://api.github.com/repos/{repo}/contents/", timeout=20)
    if not isinstance(obj, list):
        return []
    return [x.get("name") for x in obj if isinstance(x, dict)]


def try_cfg(url):
    """拉一个配置并判断是不是 TVBox 配置。"""
    obj, _ = http_get_json(url, timeout=20)
    if not isinstance(obj, dict):
        return None
    if "sites" in obj or "urls" in obj:
        return obj
    return None


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(CANDIDATE_REPOS)
    found = []

    for repo in CANDIDATE_REPOS[:limit]:
        names = list_root(repo)
        if not names:
            print(f"  ✗ {repo:<40} 仓库列表拿不到")
            continue

        # 候选文件名 = 仓库里存在的常见名 + 根目录所有 .json
        cands = [n for n in COMMON_NAMES if n in names]
        cands += [n for n in names if n.endswith(".json") and n not in cands]

        hit = None
        for name in cands[:14]:
            for url in (
                f"https://cdn.jsdelivr.net/gh/{repo}@main/{name}",
                f"https://cdn.jsdelivr.net/gh/{repo}@master/{name}",
                f"https://raw.githubusercontent.com/{repo}/main/{name}",
                f"https://raw.githubusercontent.com/{repo}/master/{name}",
            ):
                cfg = try_cfg(url)
                if cfg is not None:
                    n_sites = len(cfg.get("sites") or []) if isinstance(cfg.get("sites"), list) else 0
                    n_urls = len(cfg.get("urls") or []) if isinstance(cfg.get("urls"), list) else 0
                    hit = {"repo": repo, "url": url, "name": name, "sites": n_sites, "urls": n_urls}
                    break
            if hit:
                break

        if hit:
            found.append(hit)
            print(
                f"  ✓ {repo:<40} {hit['name']:<22} "
                f"sites={hit['sites']:<4} urls={hit['urls']:<4}"
            )
        else:
            print(f"  ✗ {repo:<40} 没找到可用配置（根目录: {', '.join(names[:6])}）")

    out = os.path.join(CFG, "extra_seeds.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False, indent=2)
    print()
    print(f"可用新种子 {len(found)} 个 → {out}")


if __name__ == "__main__":
    main()
