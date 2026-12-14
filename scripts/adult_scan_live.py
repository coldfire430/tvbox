# -*- coding: utf-8 -*-
"""
直播源成人内容探测（adult_scan_live）
================================================================
影视源扫完了，直播源同样要扫 —— 实际案例：
  LIVEfl 的 2066 台频道里，频道名全是日文无码片名（「無碼流出」「中出し」…），
  光看「2066 台」这个数字完全看不出来。

判定方式：拉下 m3u，取全部频道名，匹配成人关键词。

产出 config/adult_live_scan.json
用法：python scripts/adult_scan_live.py
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# 日文成人片名特征词。
#
# 分两档，因为有些词在中文里也是常用字：
#   JP_STRICT —— 只可能是日文（人妻、不倫、中出し…），任何时候命中都算
#   JP_KANA   —— 裸、甜心 这类在中文里也成立的词，**只在含假名的频道名里才算**
#                （「裸奔的蜗牛」「甜心少女冲冲冲」都是正规中文台名，不是色情）
JP_STRICT = [
    "無碼", "無码", "中出し", "ご拜見", "ごちそう", "、素人", "人妻", "不倫",
    "偷情", "淫", "エロ", "媚薬", "調教", "凌辱", "乱倫", "痴漢",
    "ナース", "女子大生", "熟女", "裸体", "無修正", "中出", "フェラ",
]

JP_KANA = ["裸", "甜心"]

# 含假名 = 日文频道名的可靠信号
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")

# 中文弱词：主播昵称里太常见（「福利满满」「破解密码」「裸辞写小说」
# 「裸奔的蜗牛」「甜心少女」「一级野钓」都不是色情），攒够量才算。
CN_WEAK_WORDS = [
    "福利", "萝莉", "御姐", "破解", "一级", "裸", "甜心", "少妇", "诱惑",
    "深夜", "重口", "调教", "自慰", "偷窥", "内射",
]

# 中文强词：这些在频道名里出现基本可以确定是成人内容
CN_WORDS = [
    "无码", "有码", "自拍", "成人", "色情", "三级片", "情色片",
    "裸聊", "做爱", "偷拍", "约炮", "裸体", "AV女", "无码流出",
    "调教", "乱伦", "一柱擎天", "無碼", "未删减", "日本女优",
]

# 明显是正规台名的保护词（防止误伤）
SAFE = [
    r"CCTV", r"卫视", r"央视", r"凤凰", r"Channel", r"TV\b", r"新闻",
    r"体育", r"电影", r"剧场", r"戏曲", r"科教", r"少儿", r"纪录",
    r"农业", r"军事", r"城市", r"旅游", r"生活", r"美食", r"动物",
    r"综合", r"国际", r"地方", r"高清", r"直播", r"晚会", r"春晚",
    r"动漫", r"卡通", r"游戏", r"电竞", r"赛事", r"直播dou",
    r"野钓", r"写小说", r"终极密码", r"老粉", r"开播", r"粉丝",
    # 已知正常的中文台名（曾被误判）
    r"裸奔的蜗牛", r"甜心少女", r"冲冲冲", r"福利满满", r"裸辞",
    r"一级野钓", r"破解密码",
]


def _hit(text, words):
    for w in words:
        for m in re.finditer(re.escape(w), text):
            window = text[max(0, m.start() - 8) : m.end() + 8]
            if any(re.search(p, window, re.I) for p in SAFE):
                continue
            return w
    return None


def _jp_hit(name):
    """
    日文词匹配。分两档：
      - JP_STRICT：只可能是日文，直接匹配
      - JP_KANA  ：「裸」「甜心」在中文里也成立，只在含假名的名字里才算
    """
    w = _hit(name, JP_STRICT)
    if w:
        return w
    if _KANA_RE.search(name):
        return _hit(name, JP_KANA)
    return None


def scan_live(url):
    """拉 m3u，取全部频道名做匹配。"""
    res = {
        "url": url,
        "total": 0,
        "hits": [],
        "weak_hits": [],
        "ratio": 0.0,
        "verdict": "clean",
        "error": "",
    }

    text, _ = http_get(url, timeout=25)
    if not text:
        res["error"] = "拉取失败"
        # 拉不到 ≠ 干净。判成 unknown，无成人版会把它整个丢掉，
        # 否则「扫不到」会被误当成「扫过了没问题」。
        res["verdict"] = "unknown"
        return res

    names = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("#EXTINF:"):
            continue
        m = re.search(r",([^,]*)$", line)
        if m:
            nm = m.group(1).strip()
            if nm:
                names.append(nm)

    res["total"] = len(names)
    if not names:
        res["error"] = "没解析到频道名"
        res["verdict"] = "unknown"
        return res

    strong, weak = [], []
    for nm in names:
        w = _jp_hit(nm) or _hit(nm, CN_WORDS)
        if w:
            strong.append({"name": nm[:60], "word": w})
            continue
        w2 = _hit(nm, CN_WEAK_WORDS)
        if w2:
            weak.append({"name": nm[:60], "word": w2})

    res["hits"] = strong
    res["weak_hits"] = weak
    res["ratio"] = round(len(strong) / len(names), 4)
    res["sample"] = names[:10]

    # 判定：
    #   strong ≥ 1        → 明确含成人频道，整个 m3u 不可用
    #   strong == 0 且 weak ≥ 8 → 主播昵称聚集，标记 warn（人工确认）
    if len(strong) >= 1:
        res["verdict"] = "adult"
    elif len(weak) >= 8:
        res["verdict"] = "warn"
    return res

def main():
    with open(os.path.join(CFG, "tvbox.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)

    urls = []
    for l in cfg.get("lives", []):
        u = (l.get("url") or "").strip()
        if u and u not in urls:
            urls.append(u)

    print(f"扫描 {len(urls)} 个直播源…\n")
    data = {}
    for u in urls:
        r = scan_live(u)
        data[u] = r
        mark = {"adult": "🔴成人", "warn": "🟡可疑", "clean": "🟢正常", "unknown": "⚪未知"}[r["verdict"]]
        host = u.split("/")[2] if "//" in u else u
        print(f"{mark:<8}{host:<30}台数 {r['total']:<6}命中 {len(r['hits']):<6}{r['error']}")
        for h in r["hits"][:5]:
            print(f"         {h['name']}  [{h['word']}]")

    out = os.path.join(CFG, "adult_live_scan.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    n_adult = sum(1 for r in data.values() if r["verdict"] == "adult")
    n_warn = sum(1 for r in data.values() if r["verdict"] == "warn")
    n_unk = sum(1 for r in data.values() if r["verdict"] == "unknown")
    print()
    print(f"成人 {n_adult} / 可疑 {n_warn} / 正常 {len(data) - n_adult - n_warn - n_unk} / 未知 {n_unk}")
    print(f"已写入 {out}")


if __name__ == "__main__":
    main()
