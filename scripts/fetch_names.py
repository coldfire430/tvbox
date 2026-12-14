# -*- coding: utf-8 -*-
"""
第四步 · 站点取名（names）
================================================================
把 `bf`、`qlys` 这种域名缩写，换成站点自己的中文名（"非凡资源网"、"麒麟影视"）。

取名策略（按优先级）：
  1. meta[name=site_name] / meta[property=og:site_name]   —— 站点自报，最准
  2. <title> 清洗                                          —— 切掉分隔符后的第一段
  3. meta[name=keywords] 第一项                            —— 长标题时的兜底
  4. **按内容分类特征推断**                                —— 首页无任何标识时
  5. 域名主体                                              —— 全部失败时回退

第 4 步的依据：苹果CMS 接口的 `class` 字段会列出站点的一级分类，
分类名字直接暴露了站点内容类型（"电影片/动作片" = 影视站，
"国产专区/主播视讯" = 三级区，"国产偷拍/黑料" = 二次元方向的站）。
这时给它一个**内容类型名**比域名缩写有用得多。

产出： config/names.json   { 接口URL: {name, source, ok} }

用法：python scripts/fetch_names.py
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get, http_get_json, parallel_values, save_json_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# 命中即为「无意义标题」
_BAD_TITLE = re.compile(
    r"维护中|建设中|Coming\s*Soon|功能模块|系统标签|等等介绍|网站建设中|"
    r"默认首页|请稍候|Comingsoon|404|Not\s*Found|Error",
    re.I,
)

# keywords 里这些词单独出现没有辨识度
_GENERIC_KW = re.compile(
    r"^(免费|高清|在线|观看|电影|电视|剧集|动漫|综艺|视频|影视|资源|资源网|"
    r"资源站|电影网|影视网|追剧|大片|热门|推荐|合集|福利|视频在线"
    r"观看平台|影视资源|在线观看|免费电影|在线视频|看视频)+$"
)

_SEP = re.compile(r"\s*[-–—_|/·、]\s*")
_BRACKET = re.compile(r"[【\[（(][^】\]）)]{0,40}[】\]）)]")

_META_SITE = re.compile(
    r"<meta[^>]+(?:name|property)=[\"'](?:site_name|og:site_name|application-name)[\"'][^>]*"
    r"content=[\"']([^\"']{1,40})[\"']",
    re.I,
)
_META_KEYWORDS = re.compile(
    r"<meta[^>]+name=[\"']keywords[\"'][^>]*content=[\"']([^\"']{0,200})[\"']", re.I
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)

# --------------------------------------------------------------------------
# 内容特征 → 类型名（站点连标题都没有时用）
# --------------------------------------------------------------------------
# 顺序敏感：越靠前越具体
_CONTENT_SIGNATURES = [
    (
        ("国产偷拍", "国产自拍", "国产探花", "黑料", "吃瓜", "偷拍", "自慰", "乱伦"),
        "国产自拍区",
    ),
    (
        ("日本无码", "日本有码", "中字无码", "中文字幕", "无码", "有码", "JAV", "步兵"),
        "日系专区",
    ),
    (
        ("主播视讯", "国产厂商", "传媒厂商", "主播", "视频一区", "视频二区", "精品推荐"),
        "主播视频区",
    ),
    (
        ("电影片", "动作片", "喜剧片", "科幻片", "爱情片", "战争片", "恐怖片", "连续剧"),
        "影视资源站",
    ),
    (
        ("综艺", "动漫", "电影", "电视剧"),
        "影视综合站",
    ),
]


def _first_segment(text):
    """按分隔符切第一段，并去掉括号补充说明。"""
    s = _BRACKET.sub("", text or "")
    parts = [p.strip() for p in _SEP.split(s) if p.strip()]
    if not parts:
        return ""
    return parts[0].strip()


def _keywords_candidate(html):
    """从 meta keywords 里找第一项有辨识度的词。"""
    m = _META_KEYWORDS.search(html)
    if not m:
        return ""
    for item in re.split(r"[,，、;；\s]+", m.group(1)):
        item = item.strip()
        if not item or len(item) < 2 or len(item) > 12:
            continue
        if _GENERIC_KW.match(item):
            continue
        return item
    return ""


def _title_candidate(html):
    """从 <title> 提取站名。"""
    m = _TITLE.search(html)
    if not m:
        return ""
    raw = re.sub(r"\s+", " ", m.group(1)).strip()
    if not raw or _BAD_TITLE.search(raw):
        return ""
    name = _first_segment(raw)
    if not name or _BAD_TITLE.search(name):
        return ""
    # 太长说明是广告语，不适合当名字
    if len(name) > 14:
        return ""
    return name


def _site_meta_candidate(html):
    """从 site_name / og:site_name 里取。"""
    m = _META_SITE.search(html)
    if not m:
        return ""
    name = _first_segment(m.group(1))
    if not name or _BAD_TITLE.search(name) or len(name) > 14:
        return ""
    return name


def _domain_candidate(base):
    """回退：用域名主体。"""
    host = base.split("/")[2] if "//" in base and base.count("/") > 2 else base
    parts = [
        p
        for p in host.split(".")
        if p not in ("com", "cn", "net", "org", "cc", "tv", "top", "xyz", "vip", "co", "me", "info", "site", "fun", "pro", "club", "shop")
    ]
    generic = {"api", "www", "www1", "www2", "m", "tv", "cj", "caiji", "web", "vod", "v"}
    cands = [p for p in parts if p not in generic]
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        return cands[-2]
    return host.split(".")[0]


def _content_candidate(base):
    """
    按苹果CMS 的分类列表推断站点类型。
    返回 (类型名, 内容签名) —— 签名用于判断两个站是不是同一片库。
    """
    obj, _ = http_get_json(base + "?ac=list", timeout=20)
    if not isinstance(obj, dict):
        return "", ""
    names = []
    for c in obj.get("class") or []:
        if isinstance(c, dict) and c.get("type_name"):
            names.append(str(c["type_name"]))
        elif isinstance(c, str):
            names.append(c)
    if not names:
        return "", ""
    hay = " ".join(names[:30])
    for keys, label in _CONTENT_SIGNATURES:
        if any(k in hay for k in keys):
            # 签名 = 分类列表本身，不同片库的分类组合几乎不可能相同
            sig = "|".join(sorted(names[:12]))
            return label, sig
    return "", ""


def fetch_name(base):
    """抓一个站点，返回 (名字, 来源, 内容签名)。"""
    root = base.split("/api.php")[0].rstrip("/")
    html, _ = http_get(root, timeout=12, headers={"User-Agent": UA})
    if html and len(html) > 30:
        for cand, src in (
            (_site_meta_candidate(html), "meta"),
            (_title_candidate(html), "title"),
            (_keywords_candidate(html), "keywords"),
        ):
            if cand:
                # 真实站名已经能区分站点，签名不必再算
                return cand, src, ""
    # 首页啥都没有 → 看接口的分类特征
    cand, sig = _content_candidate(base)
    if cand:
        return cand, "content", sig
    return _domain_candidate(base), "domain", ""


def main():
    with open(os.path.join(CFG, "probe.json"), "r", encoding="utf-8") as f:
        probe = json.load(f)

    alive = [u for u, r in (probe.get("cms") or {}).items() if r.get("status") == "alive"]

    # 干净池的源在主探测里常被限流判成 unknown，所以没进 names.json。
    # 但无成人版要用它们 —— 这里额外补一轮，名字写进同一个文件。
    clean_alive = []
    clean_probe_path = os.path.join(CFG, "probe_clean.json")
    if os.path.exists(clean_probe_path):
        with open(clean_probe_path, "r", encoding="utf-8") as f:
            cp = json.load(f)
        clean_alive = [
            u for u, r in (cp.get("cms") or {}).items() if r.get("status") == "alive"
        ]

    targets = list(alive)
    for u in clean_alive:
        if u not in targets:
            targets.append(u)

    # 已有的名字保留，不重复抓
    names_path = os.path.join(CFG, "names.json")
    names = {}
    if os.path.exists(names_path):
        with open(names_path, "r", encoding="utf-8") as f:
            names = json.load(f)

    todo = [u for u in targets if u not in names]
    print(f"[1/2] 抓取 {len(todo)} 个站点名（共 {len(targets)} 个目标，已有 {len(names)} 个）…")

    if todo:
        results = parallel_values(fetch_name, todo, workers=8, default=("", "domain", ""))
        stat = {}
        for url, (name, src, sig) in zip(todo, results):
            names[url] = {"name": name, "source": src, "ok": src != "domain", "sig": sig}
            stat[src] = stat.get(src, 0) + 1
        print("      来源分布:", stat)

    print("[2/2] 写入 config/names.json")
    save_json_file(names_path, names)

    seen = {}
    for url, info in names.items():
        seen.setdefault(info["name"], []).append(url)

    for url, info in names.items():
        mark = "✓" if info["ok"] else "·"
        dup = f"  (×{len(seen[info['name']])})" if len(seen[info["name"]]) > 1 else ""
        print(f"  {mark} {info['name']:<16} [{info['source']:<8}]{dup}")


if __name__ == "__main__":
    main()
