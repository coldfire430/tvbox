# -*- coding: utf-8 -*-
"""
第四步 · 可播性验证（playtest）
================================================================
探活只证明「接口活着」，这个脚本证明「片真的放得出来」。

流程：搜索 → 详情 → 取 vod_play_url 第一条 → 实际拉一次流
      → 判断是 m3u8 播放列表还是直链 mp4。

结果写进 config/probe.json 的 playable 段，build.py 会据此排序。

用法：python scripts/playtest.py [测试数量]
"""

import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get, http_get_json, parallel_map  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
PROBE = os.path.join(CFG, "probe.json")

KEYWORD = "流浪地球"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"


def playtest(base):
    """对一个 CMS 接口做完整播放链路验证。"""
    rec = {"playable": False, "kind": "", "sample": "", "reason": ""}
    q = urllib.parse.quote(KEYWORD)

    s, _ = http_get_json(base + f"?wd={q}&ac=list", timeout=20)
    if not s or not s.get("list"):
        # 换个关键词再试
        for kw in ("庆余年", "斗罗大陆", "西游记"):
            q2 = urllib.parse.quote(kw)
            s, _ = http_get_json(base + f"?wd={q2}&ac=list", timeout=20)
            if s and s.get("list"):
                q = q2
                break
    if not s or not s.get("list"):
        rec["reason"] = "搜不到片"
        return rec

    vid = s["list"][0].get("vod_id")
    d, _ = http_get_json(base + f"?ac=detail&ids={vid}", timeout=20)
    if not d or not d.get("list"):
        rec["reason"] = "取不到详情"
        return rec
    play = str(d["list"][0].get("vod_play_url") or "")
    if not play:
        rec["reason"] = "无播放地址"
        return rec

    # vod_play_url 形如  "第1集$http://xxx.m3u8#第2集$http://yyy.m3u8"
    first = None
    for seg in play.split("#"):
        if "$" in seg:
            first = seg.split("$", 1)[1].strip()
            break
    if not first or not first.startswith("http"):
        rec["reason"] = "播放地址格式异常"
        return rec

    rec["sample"] = first[:120]
    txt, _ = http_get(first, timeout=20, headers={"User-Agent": UA, "Range": "bytes=0-4096"})
    if not txt:
        rec["reason"] = "播放地址拉不到"
        return rec
    head = txt.lstrip()[:80]
    if head.startswith("#EXTM3U"):
        rec["playable"] = True
        rec["kind"] = "m3u8"
    elif "video" in head.lower() or "ftyp" in head[:24].lower() or len(txt) > 1000:
        rec["playable"] = True
        rec["kind"] = "direct"
    else:
        rec["reason"] = "返回的不是视频流"
    return rec


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    with open(PROBE, "r", encoding="utf-8") as f:
        probe = json.load(f)

    alive = [u for u, r in (probe.get("cms") or {}).items() if r.get("status") == "alive"]
    alive = alive[:limit]
    print(f"端到端可播性验证：{len(alive)} 个站 …")
    res = parallel_map(playtest, alive, workers=8)

    out = {}
    ok = 0
    for url, (rec, err) in zip(alive, res):
        if rec is None:
            rec = {"playable": False, "kind": "", "sample": "", "reason": str(err)}
        out[url] = rec
        if rec.get("playable"):
            ok += 1

    probe["playable"] = out
    with open(PROBE, "w", encoding="utf-8") as f:
        json.dump(probe, f, ensure_ascii=False, indent=2)

    print(f"可播 {ok}/{len(alive)}")
    for url, r in out.items():
        if r.get("playable"):
            print(f"  [{r['kind']:<6}] {url}")


if __name__ == "__main__":
    main()
