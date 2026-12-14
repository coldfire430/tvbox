# -*- coding: utf-8 -*-
"""
扫描**整个候选池**的成人内容（adult_scan_pool）
================================================================
为什么要扫全池而不是只扫配置里那 28 个：
->
混合站（只在 1 个「伦理片」分类里有成人内容）在配置层封不住 ——
播放器自己去源站 `ac=list` 拉全部分类，删配置里的 categories 无效；
CMS 的 `ac=list` 也不支持按分类过滤参数。

所以「无成人版」只能靠**换源**：从候选池里挑出实测干净的，
而不是在现有几个里删几个。

判定标准（比 adult_scan.py 更严，因为要拿来当唯一内容来源）：
  clean  —— 0 个成人分类，且 ≥60 条抽样标题 0 命中
  warn   —— 只有 1 个成人分类，其余分类抽样标题全干净（可洗掉分类，
            但仍有搜索泄露风险 → 默认不进干净版）
  adult  —— ≥2 个成人分类，或标题大量命中 → 整源不要
  unknown—— **扫描本身失败**，无法判断 —— 绝不能当成干净！
            （踩过的坑：失败默认判 clean，104 个源里 61 个「假干净」）

按 host 去重：http:// 与 https:// 是同一个站，只扫一次（优先 https），
既省一半请求，也避免同一站被扫出两个不同结论。

用法：python scripts/adult_scan_pool.py [并发]
"""

import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import parallel_values  # noqa: E402
from adult_scan import scan_site, rejudge_record  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")


def _host(api):
    try:
        return urllib.parse.urlsplit(api).netloc.lower()
    except Exception:
        return api


def tcp_reachable(host, timeout=4.0):
    """
    TCP 预检：能不能连上。

    为什么要有这一步 —— 上一轮 53 个源「取分类失败」，实测根因有三个：
      1. **DNS 污染**（okzyw.cc → 31.13.94.7，Facebook 的 IP 段）
      2. **主机已死**（cjhwba.com → AWS 上一个不响应的 IP）
      3. **并发限流**（ffzy.tv 串行能通、并发就空）
    前两种用一次 4 秒的 TCP 连接就能确定，省得每个源重试 3×20 秒。
    """
    import socket

    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    addrs = []
    for fam, _, _, _, sockaddr in infos:
        if fam in (socket.AF_INET, socket.AF_INET6):
            addrs.append(sockaddr[0])
    if not addrs:
        return False

    for port in (443, 80):
        for addr in addrs:
            s = socket.socket()
            s.settimeout(timeout)
            try:
                s.connect((addr, port))
                return True
            except Exception:
                continue
            finally:
                s.close()
    return False


def pick_representative(apis):
    """
    同一个 host 只留一条代表（优先 https，其次路径最短），
    返回 [(host, api), ...]，保持原顺序。
    """
    best = {}
    order = []
    for a in apis:
        h = _host(a)
        if h not in best:
            best[h] = a
            order.append(h)
            continue
        cur = best[h]
        # https 优先；同为 https 时取更短的路径
        if (not cur.startswith("https://") and a.startswith("https://")) or (
            cur.startswith("https://") == a.startswith("https://") and len(a) < len(cur)
        ):
            best[h] = a
    return [(h, best[h]) for h in order]


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    resume = "--retry" in sys.argv

    with open(os.path.join(CFG, "sources.json"), "r", encoding="utf-8") as f:
        src = json.load(f)

    raw = []
    seen = set()
    for a in src.get("cms_api") or []:
        a = (a or "").rstrip("/")
        if a and a not in seen:
            seen.add(a)
            raw.append(a)

    reps = pick_representative(raw)

    # ---- 断点续扫：已判定过的直接复用，只补未知的 ----
    prev = {}
    pool_path = os.path.join(CFG, "adult_pool.json")
    if resume and os.path.exists(pool_path):
        with open(pool_path, "r", encoding="utf-8") as f:
            prev = json.load(f)
        # 已经明确判定过的（clean/warn/adult/unreachable）不再重扫；
        # 没出现过的（新候选）、unknown（扫失败）、unverified（抽样不足）要扫
        done = {"clean", "warn", "adult", "unreachable"}
        todo = [
            p
            for p in reps
            if (prev.get(p[1]) or {}).get("verdict") not in done
        ]
        print(
            f"续扫模式：{len(reps)} 个站里 {len(todo)} 个待扫，"
            f"{len(reps) - len(todo)} 个复用上次结果"
        )
    else:
        todo = reps

    # 只重算判定、不重新发请求（改了词表之后用）
    if "--rejudge" in sys.argv:
        todo = []
        print("仅重算判定模式：不发新请求")

    print(f"候选池 {len(raw)} 条 → 去重后 {len(reps)} 个站，本次扫描 {len(todo)} 个（并发 {workers}）…\n")

    # ---- TCP 预检：连不上的直接判「不可达」，不再浪费重试 ----
    reachable = []
    unreachable = []
    for host, api in todo:
        if tcp_reachable(host):
            reachable.append((host, api))
        else:
            unreachable.append((host, api))
    if unreachable:
        print(f"TCP 预检：{len(unreachable)} 个站连不上（DNS 污染/已下线），直接跳过")
        for host, api in unreachable:
            prev[api] = {
                "api": api,
                "working_url": "",
                "classes": [],
                "hit_classes": [],
                "hit_titles": [],
                "ratio": 0.0,
                "verdict": "unreachable",
                "error": "TCP 连不上（DNS 污染或已下线）",
                "title_sampled": 0,
            }

    results = parallel_values(
        lambda pair: scan_site(pair[1]), reachable, workers=workers, timeout=3600, default=None
    )
    data = dict(prev)
    for r in results:
        if r:
            data[r["api"]] = r

    # 词表可能改过，所有记录用当前词表重算一遍
    data = {k: rejudge_record(v) for k, v in data.items()}

    order = {
        "adult": 0,
        "warn": 1,
        "unknown": 2,
        "unverified": 3,
        "unreachable": 4,
        "clean": 5,
    }
    ranked = sorted(data.values(), key=lambda r: (order.get(r["verdict"], 9), -r["ratio"]))

    n_clean = n_warn = n_adult = n_unknown = n_unreachable = n_unver = 0
    clean_list = []
    for r in ranked:
        v = r["verdict"]
        if v == "clean":
            n_clean += 1
            # 用**实际能连通**的地址（可能是协议回退后的 https 版本）
            clean_list.append(r.get("working_url") or r["api"])
        elif v == "warn":
            n_warn += 1
        elif v == "adult":
            n_adult += 1
        elif v == "unreachable":
            n_unreachable += 1
        elif v == "unverified":
            n_unver += 1
        else:
            n_unknown += 1

    # 打印成人源（明细），干净源只给名单
    print("=" * 70)
    print("成人源明细：")
    for r in ranked:
        if r["verdict"] != "adult":
            continue
        host = _host(r["api"])
        print(
            f"  🔴 {host:<30}分类命中 {len(r['hit_classes']):<3}"
            f"标题命中 {len(r['hit_titles']):<4}"
        )
        if r["hit_classes"]:
            print(f"       {', '.join(c['class'] for c in r['hit_classes'][:5])}")
    print()
    print("=" * 70)
    print(
        f"干净 {n_clean} / 可疑 {n_warn} / 成人 {n_adult} / "
        f"抽样不足 {n_unver} / 未知 {n_unknown} / 不可达 {n_unreachable}"
    )
    print()
    print("干净源清单：")
    for a in clean_list:
        print("  ", a)
    if n_unver:
        print()
        print(f"⚠️ {n_unver} 个源抽样不足（证据不够，未计入干净名单）：")
        for r in ranked:
            if r["verdict"] == "unverified":
                print(f"   {_host(r['api']):<32} 只抽到 {r.get('title_sampled', 0)} 条标题")
    if n_unknown:
        print()
        print(f"⚠️ {n_unknown} 个源扫描失败（判定为未知），未计入干净名单：")
        for r in ranked:
            if r["verdict"] == "unknown":
                print(f"   {_host(r['api']):<32} {r.get('error')}")

    out = os.path.join(CFG, "adult_pool.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    clean_out = os.path.join(CFG, "clean_apis.json")
    with open(clean_out, "w", encoding="utf-8") as f:
        json.dump(clean_list, f, ensure_ascii=False, indent=2)

    print()
    print(f"已写入 {out}")
    print(f"已写入 {clean_out}")


if __name__ == "__main__":
    main()
