# -*- coding: utf-8 -*-
"""
用 Win-Box 自己的解析逻辑校验我们的 TVBox 配置。

从 bundle 里按行切出函数：找到 `function NAME(` 所在行，一直收到该行位于
第 0 列的 `}` 为止（bundle 是格式化代码，函数体有缩进，函数尾是顶格 `}`）。

生成 tmp/winbox_validator.mjs，用 node 跑。
"""

import os
import re
import subprocess
import sys

SRC = "tmp/main.cjs.dec"
OUT = "tmp/winbox_validator.mjs"
ASAR = r"C:\Users\fanxy\AppData\Local\Programs\Win-Box\resources\app.asar"

# ------------------------------------------------------------------
# 步骤 1：若缺少解包后的 bundle，先从 app.asar 里抽出来
# ------------------------------------------------------------------
if not os.path.exists(SRC):
    print("未找到解包后的 bundle，正在从 app.asar 抽取 …")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from asar import extract, read_asar, walk

    header, _base = read_asar(ASAR)
    for p, off, size in walk(header["files"]):
        if p == "dist/main.cjs":
            raw = extract(ASAR, off, size).decode("utf-8", "replace")
            # 还原 bundle 里的 \uXXXX 转义，便于阅读和按行切函数
            dec = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw)
            os.makedirs("tmp", exist_ok=True)
            with open(SRC, "w", encoding="utf-8") as f:
                f.write(dec)
            print(f"  已抽取 {p} -> {SRC} ({len(dec)} 字符)")
            break
    else:
        raise SystemExit("在 app.asar 里没找到 dist/main.cjs")

lines = open(SRC, encoding="utf-8").read().split("\n")

NAMES = [
    "stripJsonComments",
    "parseJsonLenient", "safeJsonString", "safeJsonStringList",
    "parseLives", "parseLive", "parseLiveExt", "isLiveSpiderApi",
    "encodeUrlSafeNoWrap", "clampLiveTimeout",
    "parseSite", "parseParses", "parseHosts", "parseRules", "parseProxy",
    "buildImportReport", "trimJsonObject", "fixContentPath",
    "parseApiCollection", "parseSiteConfig", "looksLikeSubscribeJson",
    "parseSiteConfigInternal",
    "EMPTY_CONFIG",
]


def cut_block(start):
    """
    从第 start 行切出一段完整的顶层语句。

    两种情况：
      · `function NAME(...)` → 收到**顶格** `}` 为止（bundle 里函数尾是顶格）
      · `var NAME = {`      → 按**大括号配平**切（对象字面量结尾是 `};`，不是 `}`）

    踩坑记录：EMPTY_CONFIG 是对象字面量，用顶格 `}` 规则会一直切到下一个顶格花括号，
    切出错误的片段 → 报 `EMPTY_CONFIG is not defined`。
    """
    first = lines[start]
    if re.match(r"^(?:var|const|let)\s+\w+\s*=\s*\{", first):
        depth = 0
        started = False
        j = start
        while j < len(lines):
            ln = lines[j]
            for ch in ln:
                if ch == "{":
                    depth += 1
                    started = True
                elif ch == "}":
                    depth -= 1
            if started and depth <= 0:
                return "\n".join(lines[start:j + 1]), j
            j += 1
        return "\n".join(lines[start:]), len(lines) - 1
    # 函数：收到顶格 '}' 为止
    j = start
    while j < len(lines) and lines[j] != "}":
        j += 1
    return "\n".join(lines[start:j + 1]), min(j, len(lines) - 1)


found = {}
for i, ln in enumerate(lines):
    for n in NAMES:
        if n in found:
            continue
        if re.match(r"^(?:async\s+)?function\s+%s\s*\(" % re.escape(n), ln) or \
           re.match(r"^(?:var|const|let)\s+%s\s*=" % re.escape(n), ln):
            found[n], _end = cut_block(i)

missing = [n for n in NAMES if n not in found]
print(f"找到 {len(found)}/{len(NAMES)} 个函数")
if missing:
    print("未找到:", missing)

chunks = [found[n] for n in NAMES if n in found]

HEADER = """// 由 make_winbox_validator.py 从 Win-Box 主进程 bundle 原样抽取生成。
// 用 Win-Box 自己的 parseSiteConfig 逻辑校验 TVBox 配置。
import fs from "node:fs";

"""


def extract_constants():
    """
    src/shared/constants.ts 被打包成 __esm({...}) 包装，
    这里把 var 声明行留下、把 __esm 包装拆掉、赋值内联。
    """
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("var LOCAL_PROXY_HOST"):
            start = i
            break
    if start is None:
        return None
    # var 声明可能跨行
    j = start
    while ";" not in lines[j]:
        j += 1
    var_decl = "\n".join(lines[start:j + 1])
    # 找 __esm 块
    k = j
    while k < len(lines) and not lines[k].startswith("var init_constants = __esm("):
        k += 1
    if k >= len(lines):
        return var_decl
    end = k
    while end < len(lines) and lines[end].strip() != "});":
        end += 1
    body = lines[k + 1:end]
    # 去掉模块包装行
    body = [b for b in body if "src/shared/constants.ts" not in b and b.strip() != '"use strict";']
    # 去掉 __esm 内层函数的收尾花括号（包装拆掉后它会多出来）
    while body and body[-1].strip() in ("}", "})", "});"):
        body.pop()
    return var_decl + "\n" + "\n".join(body)


CONSTANTS = extract_constants()

FOOTER = """
const file = process.argv[2];
const raw = fs.readFileSync(file, "utf8");
console.log("文件:", file);
console.log("looksLikeSubscribeJson:", looksLikeSubscribeJson(raw));
try {
  const r = parseSiteConfig(raw);
  console.log("✅ parseSiteConfig 通过");
  console.log("   sites  :", r.config.sites.length);
  console.log("   lives  :", r.config.lives.length);
  console.log("   parses :", r.config.parses.length);
  console.log("   flags  :", r.config.flags.length);
  console.log("   spider :", JSON.stringify(r.config.spider));
  console.log("   warns  :", JSON.stringify(r.warnings));
  const bad = r.config.sites.filter((s) => !s || !s.api);
  if (bad.length) {
    console.log("❌ 有源缺少 api 字段:", bad.length);
    process.exit(2);
  }
  console.log("");
  console.log("--- 应用解析后的前 3 个源 ---");
  for (const s of r.config.sites.slice(0, 3)) console.log("  ", JSON.stringify(s));
} catch (e) {
  console.log("❌ parseSiteConfig 抛错:", e.message);
  process.exit(1);
}
"""


def build(names):
    found = {}
    for i, ln in enumerate(lines):
        for n in names:
            if n in found:
                continue
            if re.match(r"^(?:async\s+)?function\s+%s\s*\(" % re.escape(n), ln) or \
               re.match(r"^(?:var|const|let)\s+%s\s*=" % re.escape(n), ln):
                found[n], _end = cut_block(i)
    missing = [n for n in names if n not in found]
    chunks = [found[n] for n in names if n in found]
    if CONSTANTS:
        chunks.insert(0, CONSTANTS)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(HEADER + "\n\n".join(chunks) + FOOTER)
    return found, missing


os.makedirs("tmp", exist_ok=True)
names = list(NAMES)
for attempt in range(15):
    found, missing = build(names)
    r = subprocess.run(["node", "--check", OUT], capture_output=True, text=True)
    if r.returncode != 0:
        print("语法错误:", r.stderr[:800])
        break
    # 跑一遍看还有哪些依赖缺失
    r2 = subprocess.run(["node", OUT, "config/tvbox.json"], capture_output=True, text=True)
    m = re.search(r"(\w+) is not defined", r2.stdout + r2.stderr)
    if not m:
        print(f"依赖齐了（第 {attempt+1} 轮），共 {len(found)} 个函数")
        print(r2.stdout)
        break
    dep = m.group(1)
    if dep in names:
        print(f"依赖 {dep} 已在列表但仍缺失，说明它在 bundle 里不是顶层声明")
        print(r2.stdout[:600])
        break
    print(f"  + 补依赖 {dep}")
    names.append(dep)
else:
    print("达到最大轮次")

print(f"\n共抽取 {len(found)} 个函数 -> {OUT} ({os.path.getsize(OUT)} 字节)")
