# -*- coding: utf-8 -*-
"""
第五步 · 生成（build）
================================================================
把探活 + 取名结果组装成 TVBox 能直接吃的配置文件。

排序策略（用户可见的「逻辑」）
------------------------------------------------------------------
站点 sites，按 **推荐度分** 降序，分数由 4 个因子加权：

  | 因子       | 权重 | 含义                                   |
  |-----------|------|---------------------------------------|
  | 可播性     | 40   | 验播拿到 m3u8 = 40，拿不到 = 0         |
  | 片库量     | 30   | log 缩放，10 万部 ≈ 30 分（增长递减）  |
  | 响应速度   | 20   | 越快越高，1 秒封顶                     |
  | 分类覆盖   | 10   | 分类越多越好（筛选体验）               |

直播 lives，按 **「央视卫视 → 海外 → 影视解说 → 全部」** 分类，
同类内按频道数降序。名字统一改成中文。

产出三份：
  config/tvbox.json         全量单仓（sites / parses / lives）
  config/tvbox_top.json     精简单仓（只留推荐度最高的 N 个站）
  config/tvbox_multi.json   多仓索引（影视仓「多仓」模式用）

全部站点 type=1（苹果CMS 采集站）——**不需要执行任何第三方 JAR**，
这是自制源最省心、也最安全的选择。

用法：python scripts/build.py
"""

import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import save_json_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

TOP_N = 12  # 精简版保留的站点数

# 解析线路：这些是「嗅探解析」接口，TVBox 播不了直链时用它兜底。
# 用户可自行增删，用不到的删掉不影响。
EXTRA_PARSES = [
    {"name": "Json聚合", "type": 1, "url": "csp_Json"},
    {"name": "Web聚合", "type": 2, "url": "csp_Web"},
]

# --------------------------------------------------------------------------
# 直播源分类
# --------------------------------------------------------------------------
# 判定依据优先级：**上游给的名字 > 频道名内容 > URL**
#
#   档 0 央视卫视   —— CCTV1-17 / 各省卫视 / 咪咕
#   档 1 境外频道   —— 乌克兰 / 俄罗斯 / 各国新闻台 / 中文海外台
#   档 2 游戏直播   —— 虎牙 / 斗鱼 / B站 / YY
#   档 3 影视娱乐   —— 轮播、4K 测试片、混合台
#   档 4 其他直播
LIVE_TIERS = [
    (0, "央视卫视"),
    (1, "境外频道"),
    (2, "游戏直播"),
    (3, "影视娱乐"),
    (4, "其他直播"),
]

# 上游仓库名 → (档位, 显示名)。上游名字最可信，优先用它。
_RAW_NAME_MAP = [
    ("B站", (2, "B站直播")),
    ("虎牙", (2, "虎牙直播")),
    ("斗鱼", (2, "斗鱼直播")),
    ("YY", (2, "YY直播")),
    ("一起看", (2, "游戏直播")),
    ("咪咕", (0, "咪咕直播")),
    ("央视频", (0, "央视频")),
    ("电视狗", (0, "电视狗")),
    ("cntv", (0, "央视网")),
    ("Guovin", (0, "央视卫视")),
    ("guovin", (0, "央视卫视")),
    ("zbds", (3, "影视轮播")),
    ("iptv-org", (1, "境外频道")),
    ("中文", (1, "海外中文台")),
    ("24live", (1, "境外频道")),
    ("LIVEfl", (1, "境外频道")),
    ("LIVE", (1, "境外频道")),
    ("稳定央卫", (0, "央视卫视")),
    ("江苏移动", (0, "江苏移动")),
    ("综合直播", (3, "综合直播")),
    ("超清测试", (3, "综合直播")),
    ("自动更新", (0, "央视卫视")),
    ("有效期", (0, "央视卫视")),
]

# 频道名里的特征词 → 档位
_CCTV_RE = re.compile(r"^CCTV[\s\-_]?\d|卫视|凤凰|纪实|中文国际", re.I)
_OVERSEAS_RE = re.compile(r"Ukraine|Russia|News|USA|UK|Australia|India|Turkey|Arab|Deutschland|France|Spain|Italia|Anhui TV", re.I)
_GAME_RE = re.compile(r"虎牙|斗鱼|B站|哔哩|YY|游戏|电竞|王者|英雄联盟", re.I)
_MOVIE_RE = re.compile(r"4K|测试|片库|影院|电影|解说|剧场|轮播", re.I)


def _host(base):
    return base.split("/")[2] if "//" in base and base.count("/") > 2 else base


def _hostlabel(url):
    """从直播源 URL 里提取一个像样的标识，用于判断内容类型。"""
    p = url.lower()
    p = re.sub(r"^https?://", "", p)
    p = re.sub(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?", "ip", p)
    return p


def classify_live(url, raw_name, chan_names):
    """
    给直播源定档 + 起中文名。
    返回 (tier, label)。
    """
    names = [n for n in (chan_names or []) if n and not n.strip().isdigit()]
    # 时间戳之类的噪声行（形如 2026-07-24 21:20:55）
    names = [n for n in names if not re.match(r"^\d{4}-\d{2}-\d{2}", n)]
    raw = (raw_name or "").strip()

    # ---- 1) 上游给的名字最可信 ----
    for key, val in _RAW_NAME_MAP:
        if key in raw:
            return val

    # ---- 2) 用频道名内容判定 ----
    if names:
        hay = " ".join(names[:40])
        if _GAME_RE.search(hay):
            return 2, "游戏直播"
        if _CCTV_RE.search(hay):
            return 0, "央视卫视"
        if _OVERSEAS_RE.search(hay):
            return 1, "境外频道"
        if _MOVIE_RE.search(hay):
            return 3, "影视娱乐"

    # ---- 3) 用 URL 兜底 ----
    known = {
        "guovin": (0, "央视卫视"),
        "cntv": (0, "央视网"),
        "zbds": (3, "影视轮播"),
        "iptv-org": (1, "境外频道"),
        "epg.pw": (1, "境外频道"),
        "24live": (1, "境外频道"),
        "bili": (2, "B站直播"),
        "huya": (2, "虎牙直播"),
        "douyu": (2, "斗鱼直播"),
        "yy": (2, "YY直播"),
        "migu": (0, "咪咕直播"),
        "52top": (0, "央视卫视"),
        "szyyds": (0, "央视卫视"),
        "starlink": (0, "央视卫视"),
        "ottiptv": (2, "游戏直播"),
        "icve": (2, "游戏直播"),
        "peterhchina": (0, "央视网"),
    }
    probe = _hostlabel(url).lower()
    for key, val in known.items():
        if key in probe:
            return val

    return 4, "其他直播"


def live_display_name(raw_name, tier, label):
    """直播源显示名：分类名 + 上游原始名（有意义时）。"""
    parts = []
    if label and label != "其他直播":
        parts.append(label)
    raw = (raw_name or "").strip()
    # 原始名如果就是通用词/英文缩写，就不重复显示了
    noise = ("live", "fl", "ip", "tv", "iptv", "auto", "test")
    if raw and raw.lower() not in noise and raw not in parts:
        parts.append(raw)
    return "·".join(parts) if parts else "其他直播"


# --------------------------------------------------------------------------
# 站点评分
# --------------------------------------------------------------------------
def score_site(rec, playable):
    """
    给一个站点打推荐度分（0~100）。
    可播 > 片库 > 速度 > 分类 > 主流覆盖度，用户看到的顺序就是「最值得用的在最上面」。
    """
    # 1) 可播性：验播能直接拿到 m3u8 是最硬的指标
    s = 40.0 if playable else 0.0

    # 2) 片库量：对数缩放，避免大站碾压一切
    total = rec.get("total") or 0
    if total > 0:
        s += min(24.0, 24.0 * math.log10(total) / math.log10(500000))

    # 3) 响应速度：1 秒封顶，之后不再扣分
    lat = rec.get("latency")
    if lat is not None:
        s += max(0.0, 16.0 * (1.0 - min(lat, 1.0)))

    # 4) 分类覆盖：筛选体验
    classes = rec.get("classes") or []
    s += min(8.0, len(classes) * 0.4)

    # 5) 主流影视覆盖：题材单一的站搜不到热门剧，要排在后面
    #    （命中 3/3 得满分，2/3 得 2/3 分，0/3 不得分）
    trending = rec.get("trending")
    if trending is None:
        trending = 0
    s += 12.0 * (trending / 3.0)

    return s


def build_sites(probe_cms, probe_play, names):
    """
    生成 sites 数组，按推荐度分降序。

    去重判据（按可靠性排序）：
      1. 同一域名 → 只留最快那条
      2. **片库量 + 分类数完全一致** → 同一片库的多个域名镜像（实测有效：
         非凡资源网 ×3、魔都资源网 ×2、暴风资源 ×2 都是这样）
      3. 站点自报名字相同 → 也视为同一片库
    """
    rows = []
    for base, rec in probe_cms.items():
        if rec.get("status") != "alive":
            continue
        playable = bool((probe_play or {}).get(base, {}).get("playable"))
        score = score_site(rec, playable)
        info = (names or {}).get(base, {})
        rows.append(
            (
                score,
                base,
                rec,
                playable,
                info.get("name") or "",
                info.get("source") or "domain",
                (rec.get("total") or 0, len(rec.get("classes") or [])),
            )
        )

    # 先按分数降序，分数相同按延迟升序
    rows.sort(key=lambda x: (-x[0], x[2].get("latency") or 99))

    sites, seen_host, seen_lib, seen_name = [], set(), set(), set()
    used_display, used_keys, name_count = set(), set(), {}

    for score, base, rec, playable, nm, src, lib_sig in rows:
        host = _host(base)
        name = nm or _domain_name(base, host)

        # 1) 同一域名
        if host in seen_host:
            continue
        # 2) 片库量 + 分类数一致 → 同一片库
        if lib_sig[0] > 0 and lib_sig in seen_lib:
            continue
        # 3) 站点自报名字一致 → 同一片库
        if src in ("title", "meta", "keywords") and name in seen_name:
            continue

        seen_host.add(host)
        if lib_sig[0] > 0:
            seen_lib.add(lib_sig)
        if src in ("title", "meta", "keywords"):
            seen_name.add(name)

        # 类型推断出来的名字可能撞车（不同片库都叫"影视资源站"），
        # 用域名主体做区分，比加序号好认
        name_count[name] = name_count.get(name, 0) + 1
        if name_count[name] == 1:
            display = name
        else:
            stem = _domain_name(base, host)
            display = f"{name}({stem})"
            if display in used_display:
                display = f"{display}{name_count[name]}"
        used_display.add(display)

        key = _safe_key(display, base)
        i = 2
        while key in used_keys:
            key = f"{key}{i}"
            i += 1
        used_keys.add(key)

        tag = "直连" if playable else "转码"
        site = {
            "key": key,
            "name": f"{display}·{tag}",
            "type": 1,
            "api": base,
            "searchable": 1,
            "quickSearch": 1,
            "filterable": 1,
            "changeable": 1,
            "playUrl": "",
            "ext": "",
            "jar": "",
            "timeout": 15,
        }
        cats = [c for c in (rec.get("classes") or []) if isinstance(c, str) and c.strip()]
        if cats:
            site["categories"] = cats[:30]
        sites.append(site)
    return sites


def _domain_name(base, host):
    """取名失败时的域名回退。"""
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


def _safe_key(name, base=""):
    """
    TVBox 的 key 用 ASCII 更稳（有些播放器对中文 key 处理不好）。
    中文名 → 用域名派生，保证唯一。
    """
    ascii_part = re.sub(r"[^A-Za-z0-9]+", "", name)
    if ascii_part:
        return ascii_part.lower()[:24]
    # 纯中文名 → 从域名派生
    host = base.split("/")[2] if "//" in base and base.count("/") > 2 else base
    generic = {"api", "www", "www1", "www2", "m", "tv", "cj", "caiji", "web", "vod", "v"}
    parts = [p for p in host.split(".") if p not in generic]
    stem = (parts[-1] if len(parts) == 1 else (parts[-2] if len(parts) > 1 else host.split(".")[0]))
    return re.sub(r"[^A-Za-z0-9]+", "", stem).lower()[:24] or "site"


def build_lives(probe_live, source_names):
    """
    生成 lives 数组：先按分类档位，再按频道数降序。

    去重：**分类 + 台数完全相同** = 同一个源的多个镜像（不同 CDN/仓库转载），
    只留一条，优先留响应快、台数多的那个。
    """
    rows = []
    for url, rec in (probe_live or {}).items():
        if rec.get("status") != "alive":
            continue
        raw = (source_names or {}).get(url, "")
        tier, label = classify_live(url, raw, rec.get("names") or [])
        rows.append((tier, -(rec.get("channels") or 0), url, rec, raw, label))

    rows.sort(key=lambda x: (x[0], x[1]))

    lives, seen_sig = [], set()
    for tier, negch, url, rec, raw, label in rows:
        ch = rec.get("channels") or 0
        sig = (label, ch)
        if sig in seen_sig:
            continue  # 同一源的镜像
        seen_sig.add(sig)

        display = live_display_name(raw, tier, label)
        lives.append(
            {
                "name": f"{display} ({ch}台)",
                "type": 0,
                "url": url,
                "playerType": 1,
                "ua": "okhttp/3.8.1",
                "timeout": 20,
            }
        )
    return lives


def main():
    with open(os.path.join(CFG, "probe.json"), "r", encoding="utf-8") as f:
        probe = json.load(f)
    with open(os.path.join(CFG, "sources.json"), "r", encoding="utf-8") as f:
        src = json.load(f)

    names_path = os.path.join(CFG, "names.json")
    names = {}
    if os.path.exists(names_path):
        with open(names_path, "r", encoding="utf-8") as f:
            names = json.load(f)

    live_names = src.get("live_name") or {}
    probe_play = probe.get("playable") or {}

    sites = build_sites(probe.get("cms") or {}, probe_play, names)
    lives = build_lives(probe.get("live") or {}, live_names)
    parses = list(EXTRA_PARSES)

    full = {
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
            {"name": "自建·全量单仓", "url": "./tvbox.json"},
            {"name": "自建·精简单仓", "url": "./tvbox_top.json"},
        ]
    }

    save_json_file(os.path.join(CFG, "tvbox.json"), full)
    save_json_file(os.path.join(CFG, "tvbox_top.json"), top)
    save_json_file(os.path.join(CFG, "tvbox_multi.json"), multi)

    print(f"站点 {len(sites)} 个 / 直播 {len(lives)} 个 / 解析 {len(parses)} 条")
    print()
    print("站点顺序（推荐度降序）：")
    for i, s in enumerate(sites):
        print(f"  {i+1:>2}. {s['name']}")
    print()
    print("直播顺序（分类 → 台数）：")
    for i, l in enumerate(lives):
        print(f"  {i+1:>2}. {l['name']}")
    print()
    print("已写入 config/tvbox.json、tvbox_top.json、tvbox_multi.json")


if __name__ == "__main__":
    main()
