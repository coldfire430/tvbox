# -*- coding: utf-8 -*-
"""
校验我们生成的 TVBox 配置是否符合 Win-Box 的导入要求。

依据：resources/app.asar.unpacked/resources/config.example.json
规则（官方注释原文）：
  type=0 → 苹果 CMS（XML）
  type=1 → 苹果 CMS（JSON）
  type=3 → Spider：api 以 .js 结尾走 JS 沙箱；api 形如 csp_ 走 JVM 桥；api 以 .py 结尾桌面版不支持
  顶层：version / spider / flags / sites / lives
"""
import json
import sys

EX = r"C:\Users\fanxy\AppData\Local\Programs\Win-Box\resources\app.asar.unpacked\resources\config.example.json"

errors, warns = [], []

with open(EX, "r", encoding="utf-8") as f:
    raw = f.read()
# 示例文件带 // 注释，先去掉
raw = "\n".join(l for l in raw.splitlines() if not l.strip().startswith("//"))
ex = json.loads(raw)

cfg = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "config/tvbox.json", encoding="utf-8"))

print("=== 官方示例顶层字段 ===", list(ex.keys()))
print("=== 我们的顶层字段   ===", list(cfg.keys()))
print()

# 1. 顶层字段
for k in ex.keys():
    if k not in cfg:
        errors.append(f"缺少顶层字段 {k}")
for k in cfg.keys():
    if k not in ex.keys():
        warns.append(f"额外顶层字段 {k}（官方示例未列出，但 profiles 里有 parses，可接受）")

# 2. site 字段
site_fields = set()
for s in ex.get("sites", []):
    site_fields |= set(s.keys())
print("官方示例 site 字段:", sorted(site_fields))
print()

allowed_type = {0, 1, 3}
for s in cfg.get("sites", []):
    key = s.get("key") or s.get("name")
    if "key" not in s:
        errors.append(f"site {key}: 缺少 key")
    if "name" not in s:
        errors.append(f"site {key}: 缺少 name")
    if "api" not in s or not s["api"]:
        errors.append(f"site {key}: 缺少 api")
    t = s.get("type")
    if t not in allowed_type:
        errors.append(f"site {key}: type={t} 不在允许值 {sorted(allowed_type)}")
    api = str(s.get("api", ""))
    if t == 3 and api.endswith(".py"):
        errors.append(f"site {key}: type=3 且 api 以 .py 结尾，桌面版不支持")
    if t == 3 and not (api.endswith(".js") or api.startswith("csp_")):
        warns.append(f"site {key}: type=3 但 api 既非 .js 也非 csp_ 前缀")
    if t in (0, 1) and not api.startswith("http"):
        errors.append(f"site {key}: type={t} 的 api 应为 http(s) 地址")
    for f_ in site_fields:
        if f_ not in s:
            warns.append(f"site {key}: 缺字段 {f_}（非必填，app 会补默认值）")

# 3. lives
for lv in cfg.get("lives", []):
    if "url" not in lv or not lv["url"]:
        errors.append(f"live {lv.get('name')}: 缺少 url")

# 4. spider
sp = cfg.get("spider")
if sp:
    warns.append("spider 非空：会触发 JAR 下载与 JVM 执行，安全上不建议")

print("=== 校验结果 ===")
print(f"sites={len(cfg.get('sites', []))} lives={len(cfg.get('lives', []))} parses={len(cfg.get('parses', []))}")
print()
if errors:
    print("❌ 错误（会导致导入失败）：")
    for e in errors:
        print("   -", e)
else:
    print("✅ 无阻断性错误，格式与官方示例兼容")
if warns:
    print()
    print("⚠ 提示：")
    from collections import Counter
    cnt = Counter(warns)
    for w, c in cnt.most_common(12):
        print(f"   - {w}" + (f"  (×{c})" if c > 1 else ""))
sys.exit(1 if errors else 0)
