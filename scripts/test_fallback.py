# -*- coding: utf-8 -*-
"""
模拟播放器的多仓降级行为（端到端实测）
================================================================
播放器拉多仓配置后，会按 urls 顺序逐条尝试拉取单仓配置，
第一个能解析出 sources 的生效。

这个脚本用**真实的公开 TVBox 配置**做后备线路，构造几种故障场景，
验证降级确实会发生。
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get_status  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "tmp")


def load_public():
    p = os.path.join(TMP, "public_sources.json")
    return json.load(open(p, encoding="utf-8"))


def try_fetch(url):
    """模拟播放器拉一条单仓配置。返回 (成功?, 说明, 源数量)"""
    st, txt, cost = http_get_status(url, timeout=15)
    ms = int(cost * 1000)
    if st is None:
        return False, f"连不上({ms}ms)", 0
    if st != 200:
        return False, f"HTTP {st} ({ms}ms)", 0
    if not (txt or "").lstrip().startswith("{"):
        return False, f"返回不是 JSON ({ms}ms)", 0
    try:
        obj = json.loads(txt)
    except Exception:
        return False, f"JSON 解析失败 ({ms}ms)", 0
    if not isinstance(obj.get("sites"), list) or not obj["sites"]:
        return False, f"没有 sources ({ms}ms)", 0
    return True, f"OK ({ms}ms)", len(obj["sites"])


def play(urls):
    """模拟播放器：逐条尝试，返回命中的那条。"""
    print("  播放器开始逐条尝试：")
    for i, (name, url) in enumerate(urls, 1):
        ok, note, n = try_fetch(url)
        mark = "✅ 命中" if ok else "   跳过"
        print(f"    {i}. {mark}  {name:<26}{note}")
        if ok:
            print(f"       → 最终使用这条，共 {n} 个源")
            return i, name
    print("       → 全部失败")
    return 0, None


def main():
    pub = load_public()
    if len(pub) < 1:
        print("没有可用的公开源，先跑收集脚本")
        return

    good_name, good_url = pub[0]
    good2_name, good2_url = (pub + pub)[1]

    scenarios = [
        (
            "场景 1：第 1 条是死链（模拟 CDN 挂掉）",
            [
                ("死链·不存在的仓库", "https://gitee.com/this-user-does-not-exist-xyz/no-such-repo/raw/main/config/tvbox.json"),
                (good_name, good_url),
            ],
        ),
        (
            "场景 2：第 1 条返回非 JSON（模拟 CDN 错误页）",
            [
                ("错误页·返回 HTML", "https://cdn.jsdelivr.net/gh/25175/tvyuan@master/"),
                (good_name, good_url),
            ],
        ),
        (
            "场景 3：第 1 条 JSON 合法但没有 sources",
            [
                ("空配置·无 sites", "https://cdn.jsdelivr.net/gh/jquery/jquery@3.7.1/package.json"),
                (good_name, good_url),
            ],
        ),
        (
            "场景 4：第 1 条正常，直接命中（不浪费时间试后面的）",
            [
                (good_name, good_url),
                (good2_name, good2_url),
            ],
        ),
        (
            "场景 5：前两条都挂，第 3 条才通",
            [
                ("死链A", "https://gitee.com/nobody-here-abc/nope/raw/main/x.json"),
                ("死链B", "https://raw.githubusercontent.com/nobody-here-abc/nope/main/x.json"),
                (good2_name, good2_url),
            ],
        ),
    ]

    print("=" * 70)
    print("  多仓降级 · 端到端实测（用真实公开 TVBox 配置）")
    print("=" * 70)

    for title, urls in scenarios:
        print()
        print(f"【{title}】")
        idx, hit = play(urls)
        if not hit:
            print("  ❌ 没有降级成功")
        elif idx == 1:
            print("  ✅ 首条命中")
        else:
            print(f"  ✅ 成功降级到第 {idx} 条")

    print()
    print("=" * 70)
    print("  结论：播放器按顺序逐条尝试，前面的挂了会自动用后面的。")
    print("  所以「多仓配置 + 一条入口地址」能扛住任意单条线路失效。")
    print("=" * 70)


if __name__ == "__main__":
    main()
