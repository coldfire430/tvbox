# -*- coding: utf-8 -*-
"""
国内线路池（mirror）
================================================================
GitHub 在国内时通时不通，单条线路迟早会挂。解决办法是**线路池**：

  1. 同一个文件放到多个国内可达的位置（Gitee / jsDelivr 国内节点 / GitHub 代理）
  2. 把这些地址写进 TVBox 的**多仓配置**（{"urls":[{name,url},...] }）
  3. 播放器拉多仓时会**逐条尝试，第一条通的自动生效**

所以你在盒子上只需要填**一个地址**，它背后有 8 条线路兜底。

本模块只负责：
  · 定义线路模板
  · 实测每条线路的延迟和可用性
  · 生成多仓配置

依赖：common.py（纯标准库）
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get_status, parallel_map  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# --------------------------------------------------------------------------
# 线路模板
# --------------------------------------------------------------------------
# 同一份文件的不同取用方式。{u}=用户 {r}=仓库 {b}=分支 {p}=仓库内路径
#
# 格式：(显示名, 优先级档位, URL 模板)
#   档 0  Gitee raw        国内原生平台，实测 0.25-0.32s，最稳 → 首选
#   档 1  jsDelivr 官方节点  腾讯持股、缓存随仓库 push 自动失效 → 主力备份
#   档 2  jsDelivr 国内CDN   实测最快（0.1s），但缓存最长 24h 且需手动刷新 → 备用
#   档 3  GitHub 代理        源站挂了还能撑一会 → 再备用
#   档 4  GitHub 直连        时通时不通，但零依赖 → 最后兜底
#
# 排序规则：先按档位，档位内按实测延迟。**测不通的线路也保留**——
# 我的网络 ≠ 电视盒子的网络（不同宽带/运营商），留着才能在盒子那边兜底。
#
# ★ 为什么 raw 直连排第一、jsDelivr 往后挪：
#   jsDelivr 对分支的缓存是**按边缘节点**存的，purge 之后各节点刷新时间不一致，
#   实测会出现同一地址在 29 源 / 40 源之间跳动 —— 盒子可能拉到旧版配置。
#   raw.githubusercontent.com 的边缘缓存几十秒就过期，内容最新、最一致，
#   所以内容线路优先走它，jsDelivr 作为「国内可访问性」的备份。
GITHUB_TEMPLATES = [
    ("GitHub·直连", 1, "https://raw.githubusercontent.com/{u}/{r}/{b}/{p}"),
    ("GitHub代理·gh-proxy", 2, "https://gh-proxy.com/https://raw.githubusercontent.com/{u}/{r}/{b}/{p}"),
    ("GitHub代理·ghproxy", 2, "https://ghproxy.net/https://raw.githubusercontent.com/{u}/{r}/{b}/{p}"),
    ("jsDelivr·主站", 3, "https://cdn.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Fastly", 3, "https://fastly.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Gcore", 3, "https://gcore.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Cloudflare", 3, "https://testingcf.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·国内CDN", 4, "https://jsd.onmicrosoft.cn/gh/{u}/{r}@{b}/{p}"),
]

# Gitee 是国内原生平台，实测 raw 直链最快且最稳。
#
# 注意：这里**不能**再挂一条硬编码 master 的「备用分支」——
# 本仓库固定用 main 分支，raw/master 永远是 404，
# 留在降级列表里只会让播放器白白多试一次。
GITEE_TEMPLATES = [
    ("Gitee·raw", 0, "https://gitee.com/{u}/{r}/raw/{b}/{p}"),
]

# 「入口」线路单独定义 —— 入口是**多仓配置自身**的地址，播放器只填这一条。
# 它和内容线路的取舍正好相反：
#   · 入口文件内容几乎不变（只有线路列表微调），所以要优先「国内一定能打开」
#   · 内容文件（tvbox.json）每天变，所以要优先「拿到的是最新版」
# 因此入口用 jsDelivr 家族（国内可访问性好），内容线路用 raw 直连优先。
ENTRY_TEMPLATES = [
    ("jsDelivr·主站", 0, "https://cdn.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Fastly", 1, "https://fastly.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Cloudflare", 1, "https://testingcf.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("jsDelivr·Gcore", 2, "https://gcore.jsdelivr.net/gh/{u}/{r}@{b}/{p}"),
    ("GitHub·直连", 3, "https://raw.githubusercontent.com/{u}/{r}/{b}/{p}"),
    ("GitHub代理·gh-proxy", 4, "https://gh-proxy.com/https://raw.githubusercontent.com/{u}/{r}/{b}/{p}"),
]

# Gitee 仓库的入口必须用 Gitee 自己的地址。
# 之前这里错用了 ENTRY_TEMPLATES（全是 jsDelivr+GitHub 域名），
# 于是给 Gitee 仓库生成了 jsdelivr.net/gh/<gitee用户名>/… 这种
# 根本不存在的 GitHub 仓库地址 —— 盒子上填进去必然 404。
GITEE_ENTRY_TEMPLATES = [
    ("Gitee·raw", 0, "https://gitee.com/{u}/{r}/raw/{b}/{p}"),
]


class Repo:
    """一个托管后端（GitHub 或 Gitee）。"""

    def __init__(self, kind, user, name, branch="main", path="config/tvbox.json"):
        self.kind = kind
        self.user = user
        self.name = name
        self.branch = branch
        self.path = path

    @property
    def slug(self):
        return f"{self.user}/{self.name}"

    @classmethod
    def parse(cls, spec, path="config/tvbox.json"):
        """
        解析仓库标识。支持：
            github:user/repo[@branch]
            gitee:user/repo[@branch]
            user/repo[@branch]               → 默认按 github 处理
            https://github.com/user/repo.git  → 完整克隆地址
            https://gitee.com/user/repo.git
        """
        spec = (spec or "").strip()
        if not spec:
            return None

        # 1) 拆出平台前缀（如果有）
        kind = "github"
        if ":" in spec.split("/")[0]:
            head = spec.split(":", 1)[0]
            if head.lower() in ("github", "gh"):
                kind, spec = "github", spec.split(":", 1)[1]
            elif head.lower() in ("gitee", "ge"):
                kind, spec = "gitee", spec.split(":", 1)[1]
            # 否则是 http:// 这种，保持原样交给下一步剥协议

        # 2) 剥掉协议和域名（顺带从域名推断平台）
        spec = re.sub(r"^https?://", "", spec.strip())
        m = re.match(r"^(?:www\.)?(github|gh|gitee|ge|gitlab|gitcode)\.com/", spec, flags=re.I)
        if m:
            host = m.group(1).lower()
            if host in ("gitee", "ge"):
                kind = "gitee"
            elif host in ("github", "gh"):
                kind = "github"
            spec = spec[m.end():]

        # 3) 剥掉 .git
        spec = spec.removesuffix(".git").rstrip("/")

        # 4) 分支
        branch = "main"
        if "@" in spec:
            spec, branch = spec.split("@", 1)

        if "/" not in spec:
            return None
        user, name = spec.split("/", 1)
        user, name = user.strip(), name.strip()
        if not user or not name:
            return None
        return cls(kind, user, name, branch, path)

    def templates(self):
        return GITEE_TEMPLATES if self.kind == "gitee" else GITHUB_TEMPLATES

    def lines(self, path=None):
        """展开这个后端的所有取用地址。返回 [(显示名, URL, 优先级档位), ...]"""
        path = path or self.path
        out = []
        for label, tier, tpl in self.templates():
            out.append(
                (
                    label,
                    tpl.format(u=self.user, r=self.name, b=self.branch, p=path),
                    tier,
                )
            )
        return out

    def first(self, path=None):
        """这个后端的首选线路（最高优先级档）。"""
        lines = self.lines(path)
        return min(lines, key=lambda x: x[2]) if lines else None

    def entry_lines(self, path=None):
        """入口线路（多仓配置自身的多条取用地址）。"""
        path = path or self.path
        templates = GITEE_ENTRY_TEMPLATES if self.kind == "gitee" else ENTRY_TEMPLATES
        return [
            (label, tpl.format(u=self.user, r=self.name, b=self.branch, p=path), tier)
            for label, tier, tpl in templates
        ]

    def first_entry(self, path=None):
        """首选入口地址。"""
        lines = self.entry_lines(path)
        return min(lines, key=lambda x: x[2]) if lines else None


def all_lines(repos, path=None):
    """把多个后端的线路汇总成一个列表。返回 [(显示名, URL, 档位), ...]"""
    out = []
    for repo in repos:
        for label, url, tier in repo.lines(path):
            out.append((f"{repo.kind}·{label}", url, tier))
    return out


# --------------------------------------------------------------------------
# 实测
# --------------------------------------------------------------------------

# 各单仓文件的「期望站点数」，用来识别 CDN 的旧版缓存。
#
# 为什么需要：jsDelivr 对分支的缓存是**按边缘节点**存的，
# purge 只清主站，Fastly / Cloudflare / Gcore / 国内CDN 四个节点
# 实测还会继续吐上一版配置（29 源 vs 当前的 51 源）。
# 这类旧版线路照样 HTTP 200、也照样是合法 TVBox 配置，
# 光看「通不通」分不出来 —— 只能比内容。
_REF_COUNTS = {}


def set_ref_counts(mapping=None):
    """
    设置各文件的期望站点数。传 None 则自动从本地 config/ 读取。
    """
    global _REF_COUNTS
    if mapping is None:
        mapping = {}
        for fn in (
            "tvbox.json",
            "tvbox_top.json",
            "tvbox_clean.json",
            "tvbox_clean_top.json",
        ):
            p = os.path.join(CFG, fn)
            if not os.path.exists(p):
                continue
            try:
                with open(p, "r", encoding="utf-8") as fh:
                    obj = json.load(fh)
                n = len(obj.get("sites") or [])
                if n:
                    mapping[fn] = n
            except Exception:  # noqa: BLE001
                pass
    _REF_COUNTS = dict(mapping)
    return _REF_COUNTS


def probe_line(args):
    """
    探测一条线路。返回 (显示名, URL, 档位, 是否可用, 延迟ms, 备注)。

    args = (label, url, tier) 或 (label, url, tier, require_tvbox)
    require_tvbox=True 时额外校验内容是合法的 TVBox 配置；
    基准模式只要求「HTTP 200 且有内容」，用来判断线路本身通不通。
    """
    label, url, tier = args[0], args[1], args[2]
    require_tvbox = args[3] if len(args) > 3 else True

    try:
        status, text, cost = http_get_status(url, timeout=12)
    except Exception as exc:  # noqa: BLE001
        return label, url, tier, False, None, str(exc)[:60]

    ms = int(cost * 1000)

    if status is None:
        return label, url, tier, False, ms, "连不上(超时/DNS/被墙)"
    if status == 451:
        # 平台内容审核拦截（如 Gitee 对含采集站 API 的配置判违规）。
        # 这类是**确定性不可用**，和「我这边网络不通」不同，必须排除，否则盒子会一直踩。
        return label, url, tier, False, ms, "内容被平台拦截(451)"
    if status != 200:
        return label, url, tier, False, ms, f"HTTP {status}"
    if not (text or "").strip():
        return label, url, tier, False, ms, "空响应"

    if not require_tvbox:
        return label, url, tier, True, ms, f"可达({len(text)}B)"

    # 必须是合法的 TVBox 配置，不能是错误页
    head = (text or "").lstrip()[:200]
    if not head.startswith("{"):
        return label, url, tier, False, ms, "返回不是 JSON"
    try:
        obj = json.loads(text)
    except Exception:  # noqa: BLE001
        return label, url, tier, False, ms, "JSON 解析失败"
    if not isinstance(obj, dict):
        return label, url, tier, False, ms, "顶层不是对象"

    # 多仓文件看 urls，单仓文件看 sites
    if isinstance(obj.get("urls"), list):
        return label, url, tier, True, ms, f"多仓 {len(obj['urls'])} 条"
    sites = obj.get("sites")
    if not isinstance(sites, list) or not sites:
        return label, url, tier, False, ms, "没有 sites"

    # 新鲜度检查：站点数比本地当前版本少 → 这是 CDN 的旧版缓存
    fn = url.rsplit("/", 1)[-1].split("?")[0].split("#")[0]
    ref = _REF_COUNTS.get(fn)
    if ref and len(sites) < ref:
        return label, url, tier, True, ms, f"{len(sites)} 源（旧版，应为 {ref}）"
    return label, url, tier, True, ms, f"{len(sites)} 源"


def probe_all(lines, workers=8, require_tvbox=True):
    """
    并发实测所有线路。

    返回 [(显示名, URL, 档位, 是否可用, 延迟ms, 备注), ...]，排序规则：
      · 先看档位（可靠性）
      · 同档位里，**新版优先于旧版**（CDN 边缘节点缓存不一致，实测
        Fastly/Cloudflare/Gcore 还会吐上一版配置）
      · 再看是否可用、延迟
    旧版线路的档位在排序时**上调一级**，等于「降半档」——
    不至于掉到最后（那会牺牲可靠性），但同档位里一定排在新版后面。

    探测失败的线路则整体沉底（档位 +3）。理由：
    本机连不上不代表盒子连不上（不同宽带、不同运营商），
    所以**不能删**，但也没必要让盒子每次刷新都先等它超时 20 秒。
    """
    items = [(l, u, t, require_tvbox) for l, u, t in lines]
    results = parallel_map(probe_line, items, workers=workers)
    rows = []
    for line, (res, err) in zip(lines, results):
        if res is None:
            rows.append((line[0], line[1], line[2], False, None, str(err)[:60] if err else "异常"))
        else:
            rows.append(res)

    def sort_key(r):
        stale = "旧版" in (r[5] or "")
        try:
            tier = int(r[2])
        except (TypeError, ValueError):
            tier = 99
        eff_tier = tier + (1 if stale else 0) + (3 if not r[3] else 0)
        return (eff_tier, r[4] if r[4] is not None else 999999)

    rows.sort(key=sort_key)
    return rows


# --------------------------------------------------------------------------
# 生成多仓配置
# --------------------------------------------------------------------------
def build_multi(lines, probe=None, keep_all=True):
    """
    生成 TVBox 多仓配置。

    lines:  [(显示名, URL, 档位), ...]
    probe:  probe_all() 的结果，用来按实测延迟排序
    keep_all=True 时保留全部线路（测不通的也留）—— 冗余是这里的核心价值，
    我的网络和电视盒子的网络往往不同，盒子那边可能正好通我这边不通的线路。

    例外：被平台内容审核拦截（451）的线路一律剔除。那不是网络问题，
    换个网络环境也照样被拦，留着只会让播放器白白多试几次。
    """
    rank = {}
    blocked = set()
    if probe:
        for i, row in enumerate(probe):
            rank[row[1]] = i
            if "451" in (row[5] or ""):
                blocked.add(row[1])

    urls = []
    for label, url, tier in lines:
        if url in blocked:
            continue
        if not keep_all and probe is not None:
            if not any(r[1] == url and r[3] for r in probe):
                continue
        urls.append({"name": label, "url": url})

    # 排序：优先用实测排序，没有实测就按档位
    if rank:
        urls.sort(key=lambda x: rank.get(x["url"], 99999))
    else:
        urls.sort(key=lambda x: x["url"])
    return {"urls": urls}


def write_multi(path, lines, probe=None, keep_all=True):
    obj = build_multi(lines, probe=probe, keep_all=keep_all)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
    return obj


def build_meta(repos, multi_path="config/tvbox_multi_cn.json"):
    """
    生成「订阅地址元信息」。

    关键区分：
      · 多仓配置**里面**列的是各个 tvbox.json 的取用地址（内容线路）
      · 盒子上要填的是多仓配置**自身**的地址（入口线路）
    两者不是一回事，这里把入口地址单独列出来。

    content_lines 直接读**已生成的多仓配置**，而不是重新用模板推导 ——
    因为 build_multi 会把被平台拦截（451）的线路剔除，
    重新推导会把那些死线路又塞回清单里。
    """
    entries = []
    for repo in repos:
        for label, url, tier in repo.entry_lines(multi_path):
            entries.append(
                {
                    "name": f"{repo.kind}·{label}",
                    "url": url,
                    "tier": tier,
                    "kind": repo.kind,
                }
            )
    entries.sort(key=lambda e: e["tier"])

    content_lines = []
    mp = os.path.join(CFG, os.path.basename(multi_path))
    if os.path.exists(mp):
        try:
            with open(mp, "r", encoding="utf-8") as fh:
                content_lines = json.load(fh).get("urls") or []
        except Exception:  # noqa: BLE001
            content_lines = []
    if not content_lines:
        content_lines = [
            {"name": f"{r.kind}·{lbl}", "url": u}
            for r in repos
            for lbl, u, _t in r.lines("config/tvbox.json")
        ]

    return {
        "primary": entries[0]["url"] if entries else "",
        "entries": entries,
        "content_lines": content_lines,
    }


def write_meta(path, repos, multi_path="config/tvbox_multi_cn.json"):
    obj = build_meta(repos, multi_path=multi_path)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
    return obj


if __name__ == "__main__":
    # 自检：打印线路模板
    for kind, tpls in (("github", GITHUB_TEMPLATES), ("gitee", GITEE_TEMPLATES)):
        print(f"== {kind} ==")
        for label, tier, tpl in tpls:
            print(f"  档{tier}  {label:<24} {tpl}")
