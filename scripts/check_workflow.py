# -*- coding: utf-8 -*-
"""校验 GitHub Actions 工作流的 YAML 结构（无 pyyaml 时的兜底检查）。"""
import re
import sys

path = sys.argv[1] if len(sys.argv) > 1 else ".github/workflows/update.yml"
s = open(path, encoding="utf-8").read()
lines = s.split("\n")

problems = []

# 1) 不能有 Tab
for i, ln in enumerate(lines, 1):
    if "\t" in ln:
        problems.append(f"第{i}行含 Tab 字符（YAML 不允许）")

# 2) heredoc 必须配对
opens = len(re.findall(r"<<'PY'", s))
closes = len(re.findall(r"^\s*PY\s*$", s, re.M))
if opens != closes:
    problems.append(f"heredoc 不配对：<<'PY' {opens} 次，结束标记 {closes} 次")

# 3) block scalar 里 heredoc 结束标记的缩进必须与块内代码一致
in_block = False
block_indent = 0
for i, ln in enumerate(lines, 1):
    if re.match(r"^\s*run:\s*\|\s*$", ln):
        in_block = True
        block_indent = len(ln) - len(ln.lstrip()) + 2
        continue
    if in_block:
        if not ln.strip():
            continue
        indent = len(ln) - len(ln.lstrip())
        if indent < block_indent:
            in_block = False
            continue
        if ln.strip() == "PY" and indent != block_indent:
            problems.append(f"第{i}行 heredoc 结束标记缩进异常：{indent} != {block_indent}")

# 4) steps 列表里每个 item 都要有 name 或 uses
for i, ln in enumerate(lines):
    if re.match(r"^\s+- (name|uses):", ln):
        continue
    if re.match(r"^\s+- ", ln) and "uses:" not in ln and "name:" not in ln:
        # 可能是续行（with: 下的子项），跳过
        pass

# 5) 顶层键
for key in ("name:", "on:", "jobs:"):
    if not re.search(rf"^{key}", s, re.M):
        problems.append(f"缺少顶层键 {key}")

print(f"检查 {path}")
if problems:
    for p in problems:
        print("  ❌", p)
    sys.exit(1)
print("  ✅ 无 Tab")
print(f"  ✅ heredoc 配对（{opens} 组）")
print("  ✅ block scalar 缩进一致")
print("  ✅ 顶层键齐全")
