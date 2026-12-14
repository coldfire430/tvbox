# -*- coding: utf-8 -*-
"""
把「第三方现成配置」(如 http://pandown.pro/tvbox/tvbox.json) 做成一份
**镜像订阅**：配置本体托管到自己的 GitHub/Gitee，播放器从国内 CDN 拉，
彻底绕开那个又慢又不稳的源站；配置内部的 GitHub/jsdelivr/加速器地址
也一并换成实测最快的通道。

用法:
    python scripts/pandown_mirror.py --src <配置地址或本地文件> [--name pandown]
    python scripts/pandown_mirror.py --src <地址> --publish     # 生成后直接推 GitHub/Gitee

产物:
    config/<name>.json            镜像后的单份配置（内部通道已择优）
    config/<name>_multi_cn.json   多线路入口（播放器只填这一条）
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# ---------------------------------------------------------------- 通道择优表
# 同一份 GitHub 文件的国内可达通道，按实测稳定性排序（实测见 README）
GH_RAW = [
    "https://raw.githubusercontent.com/{u}/{r}/{b}/{p}",
    "https://gh-proxy.com/https://raw.githubusercontent.com/{u}/{r}/{b}/{p}",
    "https://ghproxy.net/https://raw.githubusercontent.com/{u}/{r}/{b}/{p}",
]
JS_DELIVR = [
    "https://cdn.jsdelivr.net/gh/{u}/{r}@{b}/{p}",
    "https://fastly.jsdelivr.net/gh/{u}/{r}@{b}/{p}",
    "https://testingcf.jsdelivr.net/gh/{u}/{r}@{b}/{p}",
    "https://gcore.jsdelivr.net/gh/{u}/{r}@{b}/{p}",
    "https://jsd.onmicrosoft.cn/gh/{u}/{r}@{b}/{p}",
]

RE_GH_RAW = re.compile(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$")
RE_GH_RAW_MD5 = re.compile(r"^(https?://raw\.githubusercontent\.com/[^;]+);md5;([0-9a-fA-F]+)$")
RE_GH_RAW_SUFFIX = re.compile(r"^(https?://raw\.githubusercontent\.com/[^;]+);(.+)$")
RE_GH_FILE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/raw/([^/]+)/(.+)$")
RE_GH_PROXY = re.compile(r"^https?://(?:gh-proxy\.com|ghproxy\.net|ghproxy\.cc|gh-proxy\.net)/(?P<inner>https?://.+)$")
RE_JSD = re.compile(r"^https?://(?:cdn|fastly|testingcf|gcore)\.jsdelivr\.net/gh/([^/]+)/([^/]+)@([^/]+)/(.+)$")
RE_JSD_MIRROR = re.compile(r"^https?://cdn\.jsdmirror\.com/gh/([^/]+)/([^/]+)@([^/]+)/(.+)$")
RE_GITEE_RAW = re.compile(r"^https?://gitee\.com/([^/]+)/([^/]+)/raw/([^/]+)/(.+)$")


def split_suffix(url):
    """拆出 ';' 后面的校验/参数尾巴，如 ;md5;xxxx 或 ;token"""
    if ";" in url:
        head, _, tail = url.partition(";")
        return head, ";" + tail
    return url, ""


def gh_variants(url):
    """GitHub raw 地址 → 候选通道列表（raw 直连 / gh 代理 / jsDelivr 全家）"""
    m = RE_GH_RAW.match(url) or RE_GH_FILE.match(url)
    if m:
        u, r, b, p = m.groups()
        out = [t.format(u=u, r=r, b=b, p=p) for t in GH_RAW]
        out += [t.format(u=u, r=r, b=b, p=p) for t in JS_DELIVR]
        return out
    return []


def jsd_variants(url):
    m = RE_JSD.match(url)
    if m:
        u, r, b, p = m.groups()
        return [t.format(u=u, r=r, b=b, p=p) for t in JS_DELIVR]
    m = RE_JSD_MIRROR.match(url)
    if m:
        u, r, b, p = m.groups()
        return [t.format(u=u, r=r, b=b, p=p) for t in JS_DELIVR]
    return []

def gitee_variants(url):
    m = RE_GITEE_RAW.match(url)
    if m:
        u, r, b, p = m.groups()
        return [f"https://gitee.com/{u}/{r}/raw/{b}/{p}"]
    return []


def expand(url):
    """
    返回 (最佳单条, 备选列表)。
    - 加速器前缀（gh-proxy/ghproxy）→ 拆出内层地址再择优
    - GitHub raw / GitHub raw 路径 → 多通道
    - jsDelivr → 多通道（国内 CDN 优先放前面）
    """
    raw = url.strip()
    if not raw.startswith("http"):
        return url, []

    m = RE_GH_PROXY.match(raw)
    if m:
        inner = m.group("inner")
        best, alts = expand(inner)
        return best, alts

    head, suffix = split_suffix(raw)
    variants = gh_variants(head) or jsd_variants(head) or gitee_variants(head)
    if not variants:
        return url, []
    variants = [v + suffix for v in variants]
    def prio(v):
        if "cdn.jsdelivr.net" in v: return 0
        if "fastly.jsdelivr.net" in v: return 1
        if "testingcf.jsdelivr.net" in v: return 2
        if "gcore.jsdelivr.net" in v: return 3
        if "jsd.onmicrosoft.cn" in v: return 4
        if "raw.githubusercontent.com" in v: return 5
        if "gitee.com" in v: return 5
        return 6
    variants.sort(key=prio)
    return variants[0], variants[1:]


URL_FIELDS = ("api", "jar", "playUrl", "ext", "url", "urls")


def walk(node, stats):
    """递归改写配置里的所有 URL 字段（含 ext 内嵌 JSON 里的 URL）"""
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if k in ("ext", "playUrl") and isinstance(v, str) and v.strip().startswith("{"):
                try:
                    inner = json.loads(v)
                except Exception:
                    inner = None
                if inner is not None:
                    walk(inner, stats)
                    node[k] = json.dumps(inner, ensure_ascii=False, separators=(",", ":"))
                continue
            if isinstance(v, str) and v.startswith("http"):
                best, alts = expand(v)
                if best != v:
                    node[k] = best
                    stats["replaced"] += 1
                    if alts:
                        stats["alts"].append((k, v, best, alts))
            elif k in ("urls",) and isinstance(v, list):
                for i, item in enumerate(v):
                    if isinstance(item, str) and item.startswith("http"):
                        best, _ = expand(item)
                        if best != item:
                            v[i] = best
                            stats["replaced"] += 1
            else:
                walk(v, stats)
    elif isinstance(node, list):
        for item in node:
            walk(item, stats)


def add_site_fallbacks(cfg, stats):
    """
    1) 站点 api 若能镜像 → api 取最快那条，其余通道写进 ext.urls（播放器自动降级）
    2) 站点本来就有 ext.urls → 保持原语义，只把每条换算成最快通道并去重
    3) ext.jar 等文件地址 → 同样换成最快通道
    """
    n = 0
    for site in cfg.get("sites", []) or []:
        if not isinstance(site, dict):
            continue
        api = site.get("api")
        ext = site.get("ext")
        d = {}
        if isinstance(ext, str) and ext.strip().startswith("{"):
            try:
                d = json.loads(ext)
            except Exception:
                d = {}
        elif isinstance(ext, dict):
            d = dict(ext)
        elif isinstance(ext, str) and ext.strip():
            d = None      # ext 不是 JSON，不动它

        if d is not None:
            # ext 里的文件地址（jar 等）
            for key in ("jar", "playUrl", "spider"):
                v = d.get(key)
                if isinstance(v, str) and v.startswith("http"):
                    best, _ = expand(v)
                    if best != v:
                        d[key] = best
                        stats["replaced"] += 1
            # ext.urls：每条换算成最快通道并去重（保持原有语义与顺序）
            urls = d.get("urls")
            if isinstance(urls, list) and urls:
                newurls = []
                for u in urls:
                    if not isinstance(u, str):
                        newurls.append(u); continue
                    best, _ = expand(u)
                    stats["replaced"] += 1 if best != u else 0
                    if best not in newurls:
                        newurls.append(best)
                d["urls"] = newurls
                if isinstance(api, str) and api.startswith("http"):
                    best_api, _ = expand(api)
                    site["api"] = best_api
            elif isinstance(api, str) and api.startswith("http"):
                # 原本没有 urls：把 api 的多通道写进去，播放器自动降级
                best, alts = expand(api)
                if alts:
                    merged = []
                    for u in [best] + alts + [api]:
                        if u and u not in merged:
                            merged.append(u)
                    d["urls"] = merged
                    site["api"] = best
                    n += 1
            if d:
                site["ext"] = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    stats["sites_with_fallback"] = n


def fetch(src):
    if src.startswith("http"):
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    with open(src, encoding="utf-8") as f:
        return f.read()


def build_multi_cn(name, repos):
    """多线路入口：播放器只填这一条，内部按顺序自动降级"""
    urls = []
    for kind, user, repo, branch, path in repos:
        if kind == "gitee":
            urls.append(("Gitee·raw", 0, f"https://gitee.com/{user}/{repo}/raw/{branch}/{path}"))
        else:
            urls.append(("jsDelivr·主站", 1, f"https://cdn.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}"))
            urls.append(("jsDelivr·Fastly", 2, f"https://fastly.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}"))
            urls.append(("jsDelivr·Cloudflare", 2, f"https://testingcf.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}"))
            urls.append(("jsDelivr·Gcore", 3, f"https://gcore.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}"))
            urls.append(("GitHub·直连", 4, f"https://raw.githubusercontent.com/{user}/{repo}/{branch}/{path}"))
            urls.append(("GitHub代理·gh-proxy", 5, f"https://gh-proxy.com/https://raw.githubusercontent.com/{user}/{repo}/{branch}/{path}"))
    obj = {"urls": [u for _, _, u in sorted(urls, key=lambda t: t[1])]}
    p = os.path.join(CFG, f"{name}_multi_cn.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="原始配置地址（本地文件或 http(s) 地址）")
    ap.add_argument("--name", default="pandown", help="产物文件名主干")
    ap.add_argument("--publish", action="store_true", help="生成后推送到 GitHub/Gitee")
    args = ap.parse_args()

    text = fetch(args.src)
    cfg = json.loads(text)
    stats = {"replaced": 0, "alts": []}

    add_site_fallbacks(cfg, stats)   # 先按原始 api 生成多线路备选
    walk(cfg, stats)                 # 再统一改写（含 ext 内嵌 URL）

    os.makedirs(CFG, exist_ok=True)
    p = os.path.join(CFG, f"{args.name}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, separators=(",", ":"))
    print(f"✅ 镜像配置：{p}  ({os.path.getsize(p)} 字节)")
    print(f"   替换通道 {stats['replaced']} 处；带多线路备选的站点 {stats.get('sites_with_fallback', 0)} 个")

    repos = [
        ("gitee", "fanxy430", "tvbox", "main", f"config/{args.name}.json"),
        ("github", "coldfire430", "tvbox", "main", f"config/{args.name}.json"),
    ]
    mp = build_multi_cn(args.name, repos)
    print(f"✅ 多线路入口：{mp}")
    print(json.dumps(json.load(open(mp, encoding="utf-8")), ensure_ascii=False, indent=2))

    if args.publish:
        import subprocess
        subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
        subprocess.run(["git", "commit", "-m", f"feat: 镜像 {args.name} 配置并生成多线路入口"], cwd=ROOT, check=True)
        for remote in ("origin", "gitee"):
            subprocess.run(["git", "push", remote, "main"], cwd=ROOT, check=True)
        print("✅ 已推送到 GitHub 与 Gitee")


if __name__ == "__main__":
    main()
