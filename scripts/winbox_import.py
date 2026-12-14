# -*- coding: utf-8 -*-
"""
把自制配置导入 Win-Box（CatVod 引擎 Windows 桌面版）
================================================================
做法（依据应用内部实现）：
  - 应用把运行期状态存在 <userData>/user-config.json
  - 外层是 {"user-config": "<内层配置的 JSON 字符串>"}
  - 内层结构：
        version / apiUrl / global{spider,flags} / sources / lives / parses
        / ui / profiles[] / activeProfileId / deletedSourceKeys
  - 每个 profile 存一份原始订阅 JSON（字段序：version, spider, flags, sites, lives, parses）
  - 导入 = 新增 profile + 切换 activeProfileId + 重建 sources/lives/global

安全：
  - 强制先备份 user-config.json（带时间戳）
  - 原子写入（临时文件 + os.replace）
  - 不删除任何已有 profile，随时可切回

用法：
    python scripts/winbox_import.py config/tvbox.json "自建源(34站)"
    python scripts/winbox_import.py --restore <备份文件>
"""

import datetime
import json
import os
import shutil
import sys

WINBOX_DATA = r"C:\Users\fanxy\AppData\Local\Programs\Win-Box\data"
USER_CONFIG = os.path.join(WINBOX_DATA, "user-config.json")


# ------------------------------------------------------------------
def load_user_config(path=USER_CONFIG):
    with open(path, "r", encoding="utf-8") as f:
        outer = json.load(f)
    return outer, json.loads(outer["user-config"])


def save_user_config(outer, path=USER_CONFIG):
    """原子写入。先备份，再写临时文件，最后替换。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path + f".bak-{stamp}"
    shutil.copy2(path, backup)

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(outer, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return backup


def normalize(cfg):
    """把标准 TVBox 配置转成 Win-Box 内部 source 条目的字段集。"""
    out = []
    for s in cfg.get("sites") or []:
        if not isinstance(s, dict):
            continue
        out.append({
            "key": s.get("key") or s.get("name") or f"site_{len(out)}",
            "name": s.get("name") or s.get("key") or "未命名",
            "type": int(s.get("type", 1)),
            "api": s.get("api") or "",
            "searchable": int(s.get("searchable", 1)),
            "quickSearch": int(s.get("quickSearch", 1)),
            "filterable": int(s.get("filterable", 1)),
            "changeable": int(s.get("changeable", 1)),
            "playUrl": s.get("playUrl") or "",
            "ext": s.get("ext") or "",
            "jar": s.get("jar") or "",
            "playerType": s.get("playerType", -1),
            "categories": s.get("categories") or [],
            "timeout": int(s.get("timeout", 15)),
            "click": s.get("click") or "",
            "style": s.get("style") or "",
            "homePage": s.get("homePage") or "",
        })
    return out


def normalize_lives(cfg):
    out = []
    for lv in cfg.get("lives") or []:
        if not isinstance(lv, dict):
            continue
        out.append({
            "name": lv.get("name") or "直播",
            "api": lv.get("api") or "",
            "type": str(lv.get("type", 0)),
            "url": lv.get("url") or "",
            "jar": lv.get("jar") or "",
            "ext": lv.get("ext") or "",
            "epg": lv.get("epg") or "",
            "playerType": lv.get("playerType") or "",
            "timeZone": lv.get("timeZone") or "",
            "timeout": int(lv.get("timeout", 15)),
            "ua": lv.get("ua") or "",
        })
    return out


def build_profile_json(cfg):
    """profile 里存的原始订阅 JSON，字段顺序与应用内部 serializeImport 一致。"""
    return json.dumps(
        {
            "version": int(cfg.get("version", 1)),
            "spider": cfg.get("spider") or "",
            "flags": cfg.get("flags") or [],
            "sites": cfg.get("sites") or [],
            "lives": cfg.get("lives") or [],
            "parses": cfg.get("parses") or [],
        },
        ensure_ascii=False,
    )


def slug(url):
    """生成 id 片段。中文等非 ASCII 字符保留（JSON 支持），只清掉路径分隔符等。"""
    import re
    s = url or ""
    s = re.sub(r"[\\/:*?\"<>|\s]+", "-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s[:64] or "default"


# ------------------------------------------------------------------
def do_import(src_path, profile_name=None):
    with open(src_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    if "sites" not in cfg:
        raise SystemExit("配置缺少 'sites' 数组，Win-Box 会直接拒绝导入（见 parseSiteConfigInternal）")

    sites = normalize(cfg)
    lives = normalize_lives(cfg)
    parses = cfg.get("parses") or []
    spider = cfg.get("spider") or ""
    flags = cfg.get("flags") or []

    if not sites:
        raise SystemExit("配置里没有可用源")

    outer, uc = load_user_config()

    profile_name = profile_name or f"自建源 ({len(sites)}站)"
    pid = slug(profile_name) + "-custom"

    profile = {
        "id": pid,
        "name": profile_name,
        "apiUrl": "",
        "json": build_profile_json(cfg),
        "sourceCount": len(sites),
        "importedAt": datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z"),
    }

    # 同 id 的旧 profile 先移除（幂等重跑）
    uc["profiles"] = [p for p in uc.get("profiles") or [] if p.get("id") != pid]
    uc["profiles"].append(profile)

    uc["sources"] = sites
    uc["lives"] = lives
    uc["parses"] = parses
    uc["global"] = {"spider": spider, "flags": flags}
    uc["activeProfileId"] = pid
    uc["apiUrl"] = ""
    uc["version"] = 2
    uc.setdefault("deletedSourceKeys", [])
    uc["ui"] = {**(uc.get("ui") or {}), "activeSourceKey": sites[0]["key"], "activeLiveIndex": 0}

    outer["user-config"] = json.dumps(uc, ensure_ascii=False)
    backup = save_user_config(outer)

    print(f"✅ 已导入：{profile_name}")
    print(f"   源 {len(sites)} 个 / 直播 {len(lives)} 条 / 解析 {len(parses)} 条")
    print(f"   profile id : {pid}")
    print(f"   备份       : {backup}")
    print("   现在启动 Win-Box 即可看到新源（旧配置完整保留，可随时切回）")
    return pid


def do_restore(backup_path):
    shutil.copy2(backup_path, USER_CONFIG)
    print(f"✅ 已回滚到：{backup_path}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--restore":
        do_restore(sys.argv[2])
    else:
        src = sys.argv[1] if len(sys.argv) > 1 else "config/tvbox.json"
        name = sys.argv[2] if len(sys.argv) > 2 else None
        do_import(src, name)
