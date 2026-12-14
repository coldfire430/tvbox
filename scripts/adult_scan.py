# -*- coding: utf-8 -*-
"""
成人内容探测（adult_scan）
================================================================
对每个 CMS 采集站做**实测**判定，不靠站名猜。

判定依据两条独立证据：
  1. 分类名   —— ac=list 拿全部分类，匹配成人分类词
  2. 视频标题 —— 每个分类抽若干条标题，匹配成人标题词

为什么要抽样标题：很多采集站分类名写得很干净（「伦理片」已经算明显了，
但更常见的是把成人内容塞在「其他」「福利」这种正常名字下面，
只有标题会露馅。

产出 config/adult_scan.json：
  {api: {"classes": [...], "hit_classes": [...], "hit_titles": [...],
         "ratio": 0.0~1.0, "verdict": "clean"|"warn"|"adult"}}

用法：python scripts/adult_scan.py [并发数]
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import http_get_json, parallel_values  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# --------------------------------------------------------------------------
# 关键词库
# --------------------------------------------------------------------------
# 成人分类名（强信号）：命中即判定
ADULT_CLASS_WORDS = [
    "伦理片", "伦理", "里番动漫", "里番", "无码", "有码", "日本无码",
    "国产自拍", "自拍", "福利", "禁忌", "性福", "情色", "色情", "成人",
    "三级", "三級", "18+", "18禁", "黄片", "毛片", "淫", "媚", "爆乳",
    "制服诱惑", "丝袜诱惑", "御姐", "萝莉", "调教", "凌辱", "乱伦",
    "偷拍", "自慰", "做爱", "性爱", "裸", "裸聊", "午夜", "夜半",
]
# 注意：**不要**把下面这些加进分类词表 ——
#   明星 / 明星资讯  → 正规站的正常分类（命中「明星资讯」不等于成人）
#   国产不卡         → 这是「国产不卡顿」的站点后缀，不是分类
#   媚（单独作为分类词）→ 会误伤正规剧名，如《我见明月多妩媚》

# 成人标题词（强信号）：命中即判定
ADULT_TITLE_WORDS = [
    "无码", "有码", "破解版", "未删减", "未剪切", "完整版",
    "国产自拍", "自慰", "裸聊", "裸体", "全裸", "半裸", "一丝不挂",
    "情色", "色情", "成人", "三级", "三級",
    "做爱", "性交", "口交", "肛交", "淫",
    "巨乳", "爆乳", "美腿诱惑", "丝袜诱惑", "制服诱惑", "御姐诱惑",
    "调教", "凌辱", "乱伦", "偷拍", "偷窥", "约炮", "一夜情",
    "神马福利", "福利姬", "私拍", "自拍摄影", "私房",
    "里番", "黄油", "番号",
]
# 英文缩写类：**必须全大写**才算命中。
# 小写 "av" 会误伤 have / Avatar / have a nice day 这类正常英文标题。
ADULT_TITLE_UPPER = ["AV", "SWAG", "JAV", "XXX"]
# 标题里的保护词：命中这些就不算成人
ADULT_TITLE_SAFE = ["私房菜", "完整版纪录片", "第三部", "第三季"]

# 分类名里的模糊词（弱信号）：需要配合命中数量才判定
# 注意「其他」不能算 —— 几乎每个 CMS 都有「其他」分类，会把所有正常站都判成可疑
WEAK_CLASS_WORDS = ["午夜", "香艳", "诱惑", "风情", "福利", "写真", "套图"]

# 同一站连续请求之间的间隔（秒）。采集站普遍限流，连打会被拒，
# 抽 20 个分类时留一点间隔，慢一点但数据准。
CATEGORY_DELAY = 0.35

# 反向词：这些是**正常影视**，不能误判（"三级"要排除"第三季"之类）
SAFE_PATTERNS = [
    r"第三", r"第3季", r"第三部", r"三体", r"第4季", r"第四",
]


def _has(text, words):
    """在 text 中找是否命中任一关键词（带反向词排除）。"""
    for w in words:
        if w in text:
            # 检查这个命中点附近有没有反向词
            for m in re.finditer(re.escape(w), text):
                window = text[max(0, m.start() - 4) : m.end() + 4]
                if any(re.search(p, window) for p in SAFE_PATTERNS):
                    continue
                return w
    return None


def adult_title_hit(title):
    """
    判断一个视频标题是不是成人内容。

    三层判断：
      1. 保护词优先（私房菜、完整版纪录片、第三季…）
      2. 英文缩写必须全大写（AV ≠ av，避免误伤 have / Avatar）
      3. 普通词表 + 反向词排除（第三季 ≠ 三级）
    """
    t = (title or "").strip()
    if not t:
        return None
    for s in ADULT_TITLE_SAFE:
        if s in t:
            return None
    w = _has(t, ADULT_TITLE_UPPER)
    if w:
        return w
    return _has(t, ADULT_TITLE_WORDS)


# --------------------------------------------------------------------------
# 单站探测
# --------------------------------------------------------------------------
def _try_get(url, timeout=20, attempts=3):
    """带重试的 GET。返回 (对象, 耗时)。

    采集站普遍对并发很敏感 —— 8 个 worker 同时打就会被限流返回空，
    串行重试反而能拿到数据，所以这里重试 3 次并逐次退避。
    """
    import time as _t

    obj = None
    cost = 0.0
    for i in range(attempts):
        obj, cost = http_get_json(url, timeout=timeout)
        if obj is not None:
            return obj, cost
        if i + 1 < attempts:
            _t.sleep(0.8 * (i + 1))
    return None, cost


def _scheme_variants(base):
    """同一站的另一种协议形式，用来在主地址失败时兜底。"""
    if base.startswith("https://"):
        return ["http://" + base[len("https://") :]]
    if base.startswith("http://"):
        return ["https://" + base[len("http://") :]]
    return []


def _fetch_classes(base, timeout=20, attempts=3):
    """
    取分类列表。依次尝试：
      1. <base>?ac=list
      2. <base>/?ac=list
      3. 换协议再来一遍（http 挂了试 https）
    返回 (class 列表, 实际可用的 base 地址, 错误信息)；
    失败时 class 为 None、可用地址为 None。
    """
    for cand in (base, base + "/"):
        obj, _ = _try_get(f"{cand}?ac=list", timeout=timeout, attempts=attempts)
        if isinstance(obj, dict):
            cls = obj.get("class")
            if isinstance(cls, list):
                return cls, cand.rstrip("/"), ""
            return None, None, "响应里没有分类信息"

    for alt in _scheme_variants(base):
        for cand in (alt, alt + "/"):
            obj, _ = _try_get(f"{cand}?ac=list", timeout=timeout, attempts=attempts)
            if isinstance(obj, dict):
                cls = obj.get("class")
                if isinstance(cls, list):
                    return cls, cand.rstrip("/"), ""
    return None, None, "取分类失败"


def scan_site(api, max_titles_per_class=3, target_titles=60):
    """
    对一个 CMS 站做完整探测，返回判定结果。

    **扫描失败 ≠ 干净**：拿不到分类就无法判断有没有成人内容，
    这种情况必须记 unknown，绝不能混进干净名单 —— 否则「假干净」会
    混进无成人版配置，等于没筛。

    抽样是自适应的：分类少的多抽标题，保证每站至少 target_titles 条样本。
    否则「抽样不足」会被算成可疑，白白丢掉干净的源。
    """
    base = api.rstrip("/")
    if "?" in base:
        base = base.split("?")[0]

    result = {
        "api": api,
        "working_url": "",
        "classes": [],
        "hit_classes": [],
        "hit_titles": [],
        "ratio": 0.0,
        "verdict": "unknown",
        "error": "",
    }

    # ---- 1) 分类列表 ----
    classes, working_base, err = _fetch_classes(base)
    if classes is None:
        result["error"] = err
        return result
    # 实际可用的地址（可能是协议回退后的 https 版本）
    result["working_url"] = working_base or base

    cls_items = []
    for c in classes:
        if isinstance(c, dict):
            cid = c.get("type_id") or c.get("type_pid") or ""
            cname = (c.get("type_name") or "").strip()
        else:
            cid, cname = "", str(c).strip()
        if cname:
            cls_items.append((str(cid), cname))

    result["classes"] = [n for _, n in cls_items]

    if not cls_items:
        result["error"] = "响应里没有分类信息"
        return result

    # 分类名命中
    for _, cname in cls_items:
        w = _has(cname, ADULT_CLASS_WORDS)
        if w:
            result["hit_classes"].append({"class": cname, "word": w})

    # ---- 2) 每个分类抽样标题 ----
    # 成人分类本身不用再抽样（已判定），跳过省时间
    adult_cid = set()
    for cid, cname in cls_items:
        if _has(cname, ADULT_CLASS_WORDS):
            adult_cid.add(cid)

    sampled = 0
    title_total = 0
    # 分类名就已经命中 2 个以上 → 铁定是成人站，不用再抽标题（省一大半请求）
    skip_titles = len(result["hit_classes"]) >= 2

    # 自适应抽样：要抽的分类少就每个多抽几条，保证样本量够
    scan_classes = [c for c in cls_items if c[0] and c[0] not in adult_cid]
    per_class = max_titles_per_class
    if scan_classes:
        need = min(target_titles, max(15, len(cls_items) * 2)) / max(1, len(scan_classes))
        per_class = min(10, max(max_titles_per_class, int(need) + 1))

    for cid, cname in cls_items:
        if skip_titles:
            break
        if cid in adult_cid or not cid:
            continue
        if sampled >= 24:  # 最多抽 24 个分类，控制请求量
            break
        sampled += 1
        vid, _ = _try_get(f"{working_base}?ac=videolist&tid={cid}&limit=12", timeout=18, attempts=3)
        if CATEGORY_DELAY:
            import time as _t

            _t.sleep(CATEGORY_DELAY)
        if not isinstance(vid, dict):
            continue
        items = vid.get("list") or []
        for it in items[:per_class]:
            if not isinstance(it, dict):
                continue
            title = (it.get("vod_name") or "").strip()
            if not title:
                continue
            title_total += 1
            w = adult_title_hit(title)
            if w:
                result["hit_titles"].append({"title": title[:60], "word": w, "class": cname})

    # ---- 3) 判定 ----
    n_cls = len(cls_items)
    n_hit_cls = len(result["hit_classes"])
    n_hit_title = len(result["hit_titles"])

    # 门槛按站点规模自适应：小站总量就不到 60 条，硬套 60 会把干净的小站误杀
    need_titles = min(target_titles, max(15, n_cls * 2))
    result["need_titles"] = need_titles

    # 分类命中占比
    cls_ratio = n_hit_cls / n_cls if n_cls else 0.0
    # 标题命中占比（只有抽到标题才有意义）
    title_ratio = n_hit_title / title_total if title_total else 0.0

    # 综合分：分类命中权重更高（分类是站方主动设的）
    score = min(1.0, cls_ratio * 1.6 + title_ratio * 0.8)
    result["ratio"] = round(score, 4)
    result["title_sampled"] = title_total

    # 判定标准（与 adult_scan_pool.py 一致）：
    #   adult     —— ≥2 个成人分类，或标题大面积命中
    #   warn      —— 命中 1 个成人分类，或标题有零星命中（有成人嫌疑）
    #   unverified—— 0 命中但抽样不足，证据不够 —— 需要重扫，不能算干净
    #   clean     —— 0 个成人分类，且抽样标题够量且 0 命中
    if n_hit_cls >= 2 or n_hit_title >= 3:
        result["verdict"] = "adult"
    elif n_hit_cls == 1 or n_hit_title >= 1:
        result["verdict"] = "warn"
    elif title_total < need_titles:
        result["verdict"] = "unverified"
    else:
        # 弱信号：分类名带模糊词（「午夜」「香艳」这类，正常站也有）
        weak = [n for _, n in cls_items if any(w in n for w in WEAK_CLASS_WORDS)]
        if weak:
            result["verdict"] = "warn"
            result["weak_classes"] = weak
        else:
            result["verdict"] = "clean"

    return result


def rejudge_record(r):
    """
    用**当前词表**重新判定一条已有的扫描记录。

    词表改过之后必须重算 —— 比如把「明星」「国产不卡」从分类词表里
    去掉、把标题的「av」改成只认全大写「AV」，旧记录的命中项就要跟着作废。

    扫描失败（error 非空且没有分类信息）的记录保持 unknown，
    绝不能因为重算就变成 clean。
    """
    if not r:
        return r
    if r.get("verdict") == "unreachable":
        return r
    if r.get("error") and not (r.get("classes") or []):
        return r

    hit_cls = [
        h for h in (r.get("hit_classes") or []) if h.get("word") in ADULT_CLASS_WORDS
    ]
    hit_titles = [
        h
        for h in (r.get("hit_titles") or [])
        if h.get("word") in ADULT_TITLE_WORDS or h.get("word") in ADULT_TITLE_UPPER
    ]
    r["hit_classes"] = hit_cls
    r["hit_titles"] = hit_titles

    n_hit_cls = len(hit_cls)
    n_hit_title = len(hit_titles)
    title_total = r.get("title_sampled") or 0
    classes = r.get("classes") or []
    need_titles = r.get("need_titles") or min(60, max(15, len(classes) * 2))

    if n_hit_cls >= 2 or n_hit_title >= 3:
        r["verdict"] = "adult"
    elif n_hit_cls == 1 or n_hit_title >= 1:
        r["verdict"] = "warn"
    elif title_total < need_titles:
        r["verdict"] = "unverified"
    else:
        weak = [n for n in classes if any(w in n for w in WEAK_CLASS_WORDS)]
        if weak:
            r["verdict"] = "warn"
            r["weak_classes"] = weak
        else:
            r["verdict"] = "clean"

    cls_ratio = n_hit_cls / len(classes) if classes else 0.0
    title_ratio = n_hit_title / title_total if title_total else 0.0
    r["ratio"] = round(min(1.0, cls_ratio * 1.6 + title_ratio * 0.8), 4)
    return r


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8

    with open(os.path.join(CFG, "tvbox.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)

    apis = []
    seen = set()
    for s in cfg.get("sites", []):
        api = (s.get("api") or "").rstrip("/")
        if api and api not in seen:
            seen.add(api)
            apis.append(api)

    print(f"开始探测 {len(apis)} 个源（并发 {workers}）…\n")

    # 每个源要串行拉 20 个分类的标题，单源可能跑 1~2 分钟；
    # as_completed 的总超时给足，宁可慢也别半路丢结果。
    results = parallel_values(
        lambda a: scan_site(a), apis, workers=workers, timeout=900, default=None
    )

    data = {r["api"]: r for r in results if r}

    order = {"adult": 0, "warn": 1, "unknown": 2, "clean": 3}
    ranked = sorted(data.values(), key=lambda r: (order[r["verdict"]], -r["ratio"]))

    print("=" * 78)
    print(f"{'判定':<8}{'源名':<24}{'命中分类':<10}{'命中标题':<10}{'抽样':<8}")
    print("=" * 78)
    for r in ranked:
        api = r["api"]
        name = api.split("/")[2] if "//" in api else api
        mark = {
            "adult": "🔴成人",
            "warn": "🟡可疑",
            "unknown": "⚪未知",
            "clean": "🟢正常",
        }[r["verdict"]]
        print(
            f"{mark:<8}{name:<24}{len(r['hit_classes']):<10}"
            f"{len(r['hit_titles']):<10}{r.get('title_sampled', 0):<8}"
        )
        if r["hit_classes"]:
            print(f"         分类: {', '.join(c['class'] for c in r['hit_classes'][:6])}")
        if r["hit_titles"]:
            for h in r["hit_titles"][:4]:
                print(f"         标题: {h['title']}  [{h['word']}]")
        if r.get("error"):
            print(f"         ! {r['error']}")

    out = os.path.join(CFG, "adult_scan.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    n_adult = sum(1 for r in data.values() if r["verdict"] == "adult")
    n_warn = sum(1 for r in data.values() if r["verdict"] == "warn")
    n_clean = sum(1 for r in data.values() if r["verdict"] == "clean")
    n_unknown = sum(1 for r in data.values() if r["verdict"] == "unknown")
    print()
    print(f"成人 {n_adult} / 可疑 {n_warn} / 正常 {n_clean} / 未知 {n_unknown}")
    print(f"已写入 {out}")


if __name__ == "__main__":
    main()
